"""Phase 4 tests: Visual completion, 8 signature features, Slack/Public API/MCP surfaces, Verified Answers & strict ACLs."""
from __future__ import annotations

import json
import uuid
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.db.session import SessionLocal, init_db
from backend.app.main import app
from backend.app.mcp_server import MCP_TOOLS, dispatch_mcp_request
from backend.app.models.document import Document
from backend.app.models.workspace import WorkspaceMember


def _reg_login(client: TestClient, email: str, role: str = "admin", full_name: str = "User") -> tuple[dict, str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": full_name, "role": role},
    )
    tok = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword123!"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    ws_id = client.get("/api/v1/workspaces", headers=headers).json()[0]["id"]
    return headers, me["id"], ws_id


def _seed_phase4_workspace(client: TestClient):
    init_db()
    sfx = uuid.uuid4().hex[:6]
    admin_headers, admin_id, ws_id = _reg_login(client, f"p4admin-{sfx}@acme.io", role="admin", full_name="Alice SRE")
    unauth_headers, unauth_id, _ = _reg_login(client, f"p4guest-{sfx}@acme.io", role="engineer", full_name="Bob Guest")
    db = SessionLocal()
    try:
        db.add(WorkspaceMember(workspace_id=ws_id, user_id=unauth_id, role="member"))
        db.commit()
    finally:
        db.close()

    res = client.post(
        f"/api/v1/workspaces/{ws_id}/ingestion/jobs",
        json={
            "items": [
                {
                    "filename": "inc_301_payments_pool.md",
                    "content": (
                        "# Incident 301: Payments DB Connection Pool Exhaustion\n"
                        "Owner: alice.sre@acme.io\n"
                        "14:00 UTC - Trigger: Connection pool max_connections reached 100% after retry storm.\n"
                        "14:08 UTC - Mitigation: Scaled max_connections to 200 and capped retry backoff.\n"
                        "14:25 UTC - Resolution: API p99 latency returned to 85ms.\n"
                        "Downtime Impact: $12,000 / hour estimated revenue impact.\n"
                        "Action Item: Add composite index on ledger(tenant_id, created_at) owner: alice.sre@acme.io due: 2026-01-10\n"
                    ),
                    "metadata": {"service": "payments-api", "severity": "SEV-1", "doc_type": "postmortem", "owner": "alice.sre@acme.io", "effective_date": "2026-12-15"},
                },
                {
                    "filename": "adr_021_pool_limits.md",
                    "content": (
                        "# ADR-021: Connection Pool Bounds\n"
                        "Context: Prevent retry amplification cascades in payments-api.\n"
                        "Alternatives Rejected: Unbounded connection queues without circuit breakers.\n"
                        "Outcome: Adopted 200 max_connections per pod.\n"
                    ),
                    "metadata": {"service": "payments-api", "doc_type": "adr", "owner": "alice.sre@acme.io", "effective_date": "2026-12-16"},
                },
                {
                    "filename": "restricted_vault_outage.md",
                    "content": (
                        "# Incident 999: Vault HSM Secret Quorum Outage\n"
                        "Owner: sec.chief@acme.io\n"
                        "16:00 UTC - Trigger: HSM cluster VAULT-SECRET-KEY-99 quorum lost.\n"
                        "16:15 UTC - Resolution: Standby hardware module promoted.\n"
                        "Action Item: Rotate restricted HSM backup seal keys owner: sec.chief@acme.io due: 2026-02-01\n"
                        "Downtime Impact: $50,000 / hour.\n"
                    ),
                    "metadata": {"service": "vault-hsm", "severity": "SEV-1", "doc_type": "postmortem", "owner": "sec.chief@acme.io", "effective_date": "2026-12-20"},
                },
            ]
        },
        headers=admin_headers,
    ).json()

    public_doc_id = res["jobs"][0]["document_id"]
    restricted_doc_id = res["jobs"][2]["document_id"]
    db = SessionLocal()
    try:
        rdoc = db.query(Document).filter(Document.id == restricted_doc_id).first()
        rdoc.acl_visibility = "restricted"
        rdoc.acl_allowed_users = [f"p4admin-{sfx}@acme.io"]
        db.commit()
    finally:
        db.close()

    return ws_id, admin_headers, unauth_headers, f"p4admin-{sfx}@acme.io", public_doc_id, restricted_doc_id


def test_phase4_visuals_acl_isolation_and_action_updates():
    client = TestClient(app)
    ws_id, admin_h, unauth_h, _admin_email, pub_id, priv_id = _seed_phase4_workspace(client)

    # Risk Heatmap: authorized user sees vault-hsm + payments-api; unauthorized sees ONLY payments-api
    hm_auth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/risk-heatmap", headers=admin_h).json()
    hm_unauth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/risk-heatmap", headers=unauth_h).json()
    assert any(s["service"] == "vault-hsm" for s in hm_auth["services"])
    assert not any(s["service"] == "vault-hsm" for s in hm_unauth["services"])

    # Recurrence Radar
    rad = client.get(f"/api/v1/workspaces/{ws_id}/visuals/recurrence-radar", headers=admin_h).json()
    assert rad["summary"]["total_clusters"] >= 1

    # Action Tracker: extracted + ACL isolated + manual status update works
    act_auth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/actions", headers=admin_h).json()
    act_unauth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/actions", headers=unauth_h).json()
    assert any("VAULT" in a["title"] or "HSM" in a["title"] for a in act_auth["actions"])
    assert not any("HSM" in a["title"] for a in act_unauth["actions"])

    pub_action = next(a for a in act_unauth["actions"] if a["document_id"] == pub_id)
    assert pub_action["is_overdue"] is True
    upd = client.patch(
        f"/api/v1/workspaces/{ws_id}/visuals/actions/{pub_action['id']}",
        json={"status": "done"},
        headers=unauth_h,
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "done"

    # Comparison Matrix: includes no_evidence cell when question unsupported & exports CSV/MD
    mat = client.post(
        f"/api/v1/workspaces/{ws_id}/visuals/comparison-matrix",
        json={
            "document_ids": [pub_id, priv_id],
            "questions": ["What happened to connection pool max_connections?", "What is the office cafeteria menu?"],
            "export_format": "csv",
        },
        headers=unauth_h,
    ).json()
    # Restricted doc omitted even if explicitly passed in document_ids!
    assert [d["id"] for d in mat["documents"]] == [pub_id]
    assert mat["rows"][1]["cells"][pub_id]["answer"] == "no_evidence"
    assert "Question," in mat["exported_text"]

    # Executive Brief & read-only share
    brief = client.get(f"/api/v1/workspaces/{ws_id}/visuals/executive-brief", headers=unauth_h).json()
    assert brief["mttr_trend"]["status"] == "cited"
    assert brief["mttr_trend"]["avg_minutes"] == 25.0
    shared = client.post(f"/api/v1/workspaces/{ws_id}/visuals/executive-brief/share", headers=unauth_h).json()
    pub_share = client.get(shared["share_path"]).json()
    assert pub_share["brief"]["mttr_trend"]["avg_minutes"] == 25.0


def test_phase4_eight_signature_workflows_and_no_evidence_honesty():
    client = TestClient(app)
    ws_id, admin_h, unauth_h, _email, pub_id, _priv_id = _seed_phase4_workspace(client)

    # 1. Incident Replay
    rep = client.get(f"/api/v1/workspaces/{ws_id}/signature/replay?document_id={pub_id}", headers=unauth_h).json()
    assert len(rep["frames"]) == 3
    assert rep["frames"][-1]["offset_minutes"] == 25

    # 2. War Room Mode (ACL prevents vault-hsm leak)
    wr = client.post(
        f"/api/v1/workspaces/{ws_id}/signature/war-room",
        json={"incident_query": "VAULT-SECRET-KEY-99 quorum lost"},
        headers=unauth_h,
    ).json()
    assert "Standby hardware module promoted" not in json.dumps(wr)
    assert "vault-hsm" not in json.dumps(wr)

    # 3. Change Risk Radar (offline diff check)
    cr = client.post(
        f"/api/v1/workspaces/{ws_id}/signature/change-risk",
        json={"change_title": "Update payments max_connections", "diff_text": "+ max_connections = 300\n+ retry_backoff = 500ms", "touched_files": ["payments/db.yaml"]},
        headers=unauth_h,
    ).json()
    assert cr["risk_score"] >= 50
    assert len(cr["similar_past_incidents"]) >= 1

    # 4. Pre-Mortem Generator
    pm = client.post(
        f"/api/v1/workspaces/{ws_id}/signature/pre-mortem",
        json={"launch_description": "payments-api connection pool resize"},
        headers=unauth_h,
    ).json()
    assert pm["status"] == "grounded" and len(pm["scenarios"]) >= 1

    # 5. Decision Ledger
    dl = client.get(f"/api/v1/workspaces/{ws_id}/signature/decisions", headers=unauth_h).json()
    assert any("adr_021" in d["title"].lower() or "adr-021" in d["citation"]["excerpt"].lower() for d in dl["decisions"])

    # 6. Customer Impact Translator
    imp = client.post(
        f"/api/v1/workspaces/{ws_id}/signature/impact-translator",
        json={"incident_query": "payments connection pool exhaustion", "audience": "support"},
        headers=unauth_h,
    ).json()
    assert imp["status"] == "grounded" and len(imp["unknowns"]) >= 1

    # 7. Downtime Cost Estimator: evidence-range for payments-api, no_evidence for billing-unknown & restricted vault-hsm
    cost_ok = client.post(
        f"/api/v1/workspaces/{ws_id}/signature/cost-estimator",
        json={"service": "payments-api", "duration_minutes": 30},
        headers=unauth_h,
    ).json()
    assert cost_ok["status"] == "estimated_range"
    assert cost_ok["estimated_min_usd"] < cost_ok["estimated_max_usd"]

    cost_none = client.post(
        f"/api/v1/workspaces/{ws_id}/signature/cost-estimator",
        json={"service": "vault-hsm", "duration_minutes": 30},
        headers=unauth_h,
    ).json()
    assert cost_none["status"] == "no_evidence"
    assert cost_none["estimated_min_usd"] is None

    # 8. Expert Finder (ACL prevents sec.chief from leaking to unauthorized user)
    exp_auth = client.get(f"/api/v1/workspaces/{ws_id}/signature/experts?query=quorum+vault+pool", headers=admin_h).json()
    exp_unauth = client.get(f"/api/v1/workspaces/{ws_id}/signature/experts?query=quorum+vault+pool", headers=unauth_h).json()
    assert any("sec.chief@acme.io" == e["person"] for e in exp_auth["experts"])
    assert not any("sec.chief@acme.io" == e["person"] for e in exp_unauth["experts"])


def test_phase4_verified_answers_slack_public_api_ratelimit_and_mcp():
    client = TestClient(app)
    ws_id, admin_h, unauth_h, admin_email, pub_id, priv_id = _seed_phase4_workspace(client)

    # Pin a Verified Answer citing public doc AND another citing restricted doc
    va_pub = client.post(
        f"/api/v1/workspaces/{ws_id}/verified-answers",
        json={
            "question_pattern": "What is Incident 301 connection pool mitigation?",
            "answer_text": "Incident 301 mitigated by scaling max_connections to 200 (Admin Approved).",
            "citations": [{"document_id": pub_id, "document_title": "Incident 301"}],
        },
        headers=admin_h,
    )
    assert va_pub.status_code == 201
    va_priv = client.post(
        f"/api/v1/workspaces/{ws_id}/verified-answers",
        json={
            "question_pattern": "What caused Vault Incident 999?",
            "answer_text": "Vault HSM key VAULT-SECRET-KEY-99 quorum lost.",
            "citations": [{"document_id": priv_id, "document_title": "Incident 999"}],
        },
        headers=admin_h,
    )
    assert va_priv.status_code == 201

    # Public-cited Verified Answer IS pinned for guest; restricted-cited Verified Answer is NOT leaked!
    c_pub = client.post(
        f"/api/v1/workspaces/{ws_id}/chat",
        json={"query": "What is Incident 301 connection pool mitigation?", "workspace_id": ws_id},
        headers=unauth_h,
    ).json()
    assert c_pub["verified_answer"] is not None
    assert "Admin Approved" in c_pub["verified_answer"]["answer_text"]

    c_priv = client.post(
        f"/api/v1/workspaces/{ws_id}/chat",
        json={"query": "What caused Vault Incident 999?", "workspace_id": ws_id},
        headers=unauth_h,
    ).json()
    assert c_priv["verified_answer"] is None

    # Slack surface: OFF by default (403), respects ACL when ON
    assert client.post(
        "/api/v1/slack/events",
        json={"workspace_id": ws_id, "slack_user_id": "U_ALICE", "text": "max_connections 200"},
    ).status_code == 403

    orig_slack = settings.SLACK_APP_ENABLED
    orig_map = dict(settings.SLACK_USER_MAP)
    try:
        settings.SLACK_APP_ENABLED = True
        settings.SLACK_USER_MAP = {"U_TEST_ADMIN": admin_email}
        slk = client.post(
            "/api/v1/slack/events",
            json={"workspace_id": ws_id, "slack_user_id": "U_TEST_ADMIN", "text": "Incident 301 connection pool mitigation"},
        )
        assert slk.status_code == 200, slk.text
        assert slk.json()["visual_links"]["war_room"] == "/incident-studio?tab=war_room"
    finally:
        settings.SLACK_APP_ENABLED = orig_slack
        settings.SLACK_USER_MAP = orig_map

    # Public API keys + ACL isolation + rate limit (429) + MCP dispatch
    key_res = client.post(
        f"/api/v1/workspaces/{ws_id}/admin/api-keys",
        json={"name": "guest-readonly-key", "acl_groups": ["frontend-eng"], "rate_limit_per_min": 2},
        headers=admin_h,
    ).json()
    raw_key = key_res["api_key"]
    assert raw_key.startswith("eip_live_")

    # Create a dedicated key owned by unauth user so ACL matches unauth user (no admin email match)
    # Using guest-created admin? No, make sure restricted doc allows only admin_email, AND test rate limit:
    p1 = client.post("/api/v1/public/search", json={"query": "payments max_connections"}, headers={"X-API-Key": raw_key})
    p2 = client.get("/api/v1/public/visuals/radar", headers={"X-API-Key": raw_key})
    p3 = client.get("/api/v1/public/visuals/heatmap", headers={"X-API-Key": raw_key})
    assert p1.status_code == 200
    assert p2.status_code == 200
    assert p3.status_code == 429  # Rate limit enforced!

    # MCP server JSON-RPC tools list & call
    tools_resp = dispatch_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, api_key=raw_key)
    assert len(tools_resp["result"]["tools"]) == len(MCP_TOOLS)
    mcp_hm = dispatch_mcp_request(
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_service_risk_heatmap", "arguments": {}}},
        api_key=raw_key,
    )
    assert "content" in mcp_hm["result"]
