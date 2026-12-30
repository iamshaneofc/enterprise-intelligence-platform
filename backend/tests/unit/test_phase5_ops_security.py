"""Phase 5 tests: Security headers, malware hook, tenant isolation, ops budget/SLO alerts, rate limits & backup drill."""
from __future__ import annotations

import uuid
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.core.rate_limit import auth_rate_limiter, general_rate_limiter
from backend.app.db.session import SessionLocal, init_db
from backend.app.main import app
from backend.app.models.audit import AuditLog
from backend.app.models.workspace import WorkspaceMember
from scripts.backup_restore_drill import run_drill


def _reg_login(client: TestClient, email: str, role: str = "admin", full_name: str = "User"):
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": full_name, "role": role},
    )
    res = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword123!"})
    tok = res.json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]
    return headers, me["id"], ws_id


def test_security_headers_and_public_pricing():
    init_db()
    client = TestClient(app)
    res = client.get("/api/v1/public/pricing")
    assert res.status_code == 200
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert "geolocation=()" in (res.headers.get("Permissions-Policy") or "")

    body = res.json()
    assert body["pilot_offer"]["duration"] == "6-10 weeks"
    assert len(body["tiers"]) >= 3
    statuses = {row["feature"]: row["status"] for row in body["feature_matrix"]}
    assert statuses["SCIM 2.0 Automated Sync"] == "design_spec_only"


def test_malware_scan_hook_flagged_and_audit_logged():
    init_db()
    client = TestClient(app)
    sfx = uuid.uuid4().hex[:6]
    headers, _, ws_id = _reg_login(client, f"mal-{sfx}@acme.io", role="admin")
    eicar = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"

    orig_flag = settings.ENABLE_MALWARE_SCAN
    try:
        settings.ENABLE_MALWARE_SCAN = True
        bad = client.post(
            f"/api/v1/workspaces/{ws_id}/documents/upload",
            files={"file": ("eicar.txt", eicar, "text/plain")},
            headers=headers,
        )
        assert bad.status_code == 422
        assert "malware" in bad.json()["detail"].lower()

        db = SessionLocal()
        try:
            audit = (
                db.query(AuditLog)
                .filter(AuditLog.workspace_id == ws_id, AuditLog.action == "malware_blocked")
                .first()
            )
            assert audit is not None
        finally:
            db.close()

        settings.ENABLE_MALWARE_SCAN = False
        ok = client.post(
            f"/api/v1/workspaces/{ws_id}/documents/upload",
            files={"file": ("safe_note.md", b"# Incident Safe Note\nAll systems normal.\n", "text/markdown")},
            headers=headers,
        )
        assert ok.status_code == 201
    finally:
        settings.ENABLE_MALWARE_SCAN = orig_flag


def test_ops_budget_alerts_and_tenant_isolation():
    init_db()
    client = TestClient(app)
    sfx = uuid.uuid4().hex[:6]
    admin_a_headers, _, ws_a = _reg_login(client, f"tenantA-{sfx}@acme.io", role="admin", full_name="Tenant A")
    member_a_headers, member_a_id, _ = _reg_login(client, f"memberA-{sfx}@acme.io", role="engineer", full_name="Member A")
    other_headers, _, _ = _reg_login(client, f"tenantB-{sfx}@other.io", role="admin", full_name="Tenant B")

    db = SessionLocal()
    try:
        db.add(WorkspaceMember(workspace_id=ws_a, user_id=member_a_id, role="member"))
        db.commit()
    finally:
        db.close()

    # Cross-tenant isolation: Tenant B blocked from Tenant A ops, documents, and actions
    assert client.get(f"/api/v1/workspaces/{ws_a}/ops/observability", headers=other_headers).status_code == 403
    assert client.put(
        f"/api/v1/workspaces/{ws_a}/ops/budget",
        json={"monthly_cost_limit_usd": 10.0},
        headers=other_headers,
    ).status_code == 403
    assert client.get(f"/api/v1/workspaces/{ws_a}/documents", headers=other_headers).status_code == 403
    assert client.get(f"/api/v1/workspaces/{ws_a}/visuals/actions", headers=other_headers).status_code == 403
    assert client.get(f"/api/v1/workspaces/{ws_a}/visuals/risk-heatmap", headers=other_headers).status_code == 403

    # Member A can read observability but cannot modify budget
    obs_ok = client.get(f"/api/v1/workspaces/{ws_a}/ops/observability", headers=member_a_headers)
    assert obs_ok.status_code == 200
    assert obs_ok.json()["alerts"] == []
    assert (
        client.put(
            f"/api/v1/workspaces/{ws_a}/ops/budget",
            json={"monthly_cost_limit_usd": 10.0},
            headers=member_a_headers,
        ).status_code
        == 403
    )

    # Admin triggers warning alert (85% of $20 = $17)
    warn = client.put(
        f"/api/v1/workspaces/{ws_a}/ops/budget",
        json={"monthly_cost_limit_usd": 20.0, "alert_threshold_pct": 80, "simulated_cost_usd": 17.0},
        headers=admin_a_headers,
    )
    assert warn.status_code == 200
    warn_rules = {a["rule"] for a in warn.json()["alerts"]}
    assert "budget_warning" in warn_rules

    # Admin triggers exceeded + latency SLO breach
    breach = client.put(
        f"/api/v1/workspaces/{ws_a}/ops/budget",
        json={"simulated_cost_usd": 25.0, "p95_latency_threshold_ms": 500, "simulated_p95_latency_ms": 920},
        headers=admin_a_headers,
    )
    assert breach.status_code == 200
    breach_rules = {a["rule"] for a in breach.json()["alerts"]}
    assert "budget_exceeded" in breach_rules
    assert "latency_slo_breach" in breach_rules


def test_auth_rate_limit_middleware_enforces_429_cleanly():
    init_db()
    client = TestClient(app)
    orig_limit = settings.RATE_LIMIT_AUTH
    auth_rate_limiter.requests.clear()
    general_rate_limiter.requests.clear()
    try:
        settings.RATE_LIMIT_AUTH = 2
        r1 = client.post("/api/v1/auth/login", json={"email": "nobody@acme.io", "password": "wrong"})
        r2 = client.post("/api/v1/auth/login", json={"email": "nobody@acme.io", "password": "wrong"})
        r3 = client.post("/api/v1/auth/login", json={"email": "nobody@acme.io", "password": "wrong"})
        assert r1.status_code == 401
        assert r2.status_code == 401
        assert r3.status_code == 429
        assert r3.headers.get("Retry-After") is not None
    finally:
        settings.RATE_LIMIT_AUTH = orig_limit
        auth_rate_limiter.requests.clear()
        general_rate_limiter.requests.clear()


def test_backup_restore_drill_parity():
    report = run_drill()
    assert report["drill_status"] == "PASS"
    assert report["tables_verified"] >= 20
    assert report["total_rows_restored"] >= 8
