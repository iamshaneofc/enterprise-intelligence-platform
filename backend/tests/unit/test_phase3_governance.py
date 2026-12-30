"""Phase 3 tests: Ingestion queue/DLQ, DLP masking, freshness alerts, retention/residency, tenant export/delete, and visual maps."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from backend.app.db.session import SessionLocal, init_db
from backend.app.main import app
from backend.app.models.document import Chunk, Document
from backend.app.models.workspace import WorkspaceMember
from backend.app.security.dlp import scan_and_mask_text


def _reg_login_ws(client: TestClient, email: str, role: str = "admin", full_name: str = "Gov Admin") -> tuple[dict, str, str, str]:
    client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": full_name, "role": role},
    )
    tok = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword123!"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {tok}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    ws = client.get("/api/v1/workspaces", headers=headers).json()[0]
    return headers, me["id"], ws["id"], ws["slug"]


def test_dlp_scanner_masks_secrets_and_pii_without_corrupting_tech_identifiers():
    aws_dummy = "AKIA" + "IOSFODNN7EXAMPLE"
    sample = (
        "Incident runbook owned by sre.lead@acme.io for INC-1042. "
        f"AWS key {aws_dummy} leaked along with SSN 123-45-6789 "
        "and phone (415) 555-0199 or user.test@gmail.com."
    )
    res = scan_and_mask_text(sample)
    assert res.findings_count == 4
    assert aws_dummy not in res.sanitized_text
    assert "123-45-6789" not in res.sanitized_text
    assert "(415) 555-0199" not in res.sanitized_text
    assert "user.test@gmail.com" not in res.sanitized_text
    # Technical owner & incident identifiers remain searchable
    assert "sre.lead@acme.io" in res.sanitized_text
    assert "INC-1042" in res.sanitized_text


def test_ingestion_queue_retries_dlq_manifests_and_dlp_masking():
    init_db()
    client = TestClient(app)
    sfx = uuid.uuid4().hex[:6]
    headers, _uid, ws_id, _slug = _reg_login_ws(client, f"queue-{sfx}@acme.io")

    # Configure residency & DLP
    pol = client.put(
        f"/api/v1/workspaces/{ws_id}/governance/policies",
        json={"data_residency": "eu-central-local", "retention_days": 180, "freshness_sla_days": 60, "dlp_enabled": True},
        headers=headers,
    )
    assert pol.status_code == 200
    assert pol.json()["data_residency"] == "eu-central-local"

    # Invalid residency rejected cleanly
    bad_pol = client.put(
        f"/api/v1/workspaces/{ws_id}/governance/policies",
        json={"data_residency": "mars-region-1"},
        headers=headers,
    )
    assert bad_pol.status_code == 400

    # Enqueue 3 jobs: (1) succeeds with DLP redaction, (2) retries once & succeeds, (3) moves to dead_letter
    aws_dummy = "AKIA" + "IOSFODNN7EXAMPLE"
    res = client.post(
        f"/api/v1/workspaces/{ws_id}/ingestion/jobs",
        json={
            "run_type": "nightly_sync",
            "process_immediately": True,
            "items": [
                {
                    "filename": "leaked_postmortem.md",
                    "content": f"Postmortem INC-555 leaked {aws_dummy} and SSN 123-45-6789 in logs.",
                    "metadata": {"service": "auth-api", "doc_type": "postmortem", "owner": "sec-team"},
                },
                {
                    "filename": "transient_retry.md",
                    "content": "Payments runbook v1: pool limit is 80 connections.",
                    "fail_until_attempt": 1,
                    "metadata": {"service": "payments-api", "doc_type": "runbook", "owner": "payments-eng"},
                },
                {
                    "filename": "broken_payload.md",
                    "content": "Valid fallback text once recovered.",
                    "always_fail": True,
                },
            ],
        },
        headers=headers,
    )
    assert res.status_code == 201, res.text
    manifest = res.json()["manifest"]
    jobs = res.json()["jobs"]
    assert manifest["total_items"] == 3
    assert manifest["succeeded_items"] == 2
    assert manifest["dead_letter_items"] == 1
    assert manifest["dlp_redactions"] >= 2

    retry_job = next(j for j in jobs if j["filename"] == "transient_retry.md")
    assert retry_job["status"] == "completed"
    assert retry_job["attempt_count"] == 2

    dlq_job = next(j for j in jobs if j["filename"] == "broken_payload.md")
    assert dlq_job["status"] == "dead_letter"

    # Verify stored chunk text NEVER contains unmasked secret
    dlp_doc_id = next(j for j in jobs if j["filename"] == "leaked_postmortem.md")["document_id"]
    chunks = client.get(f"/api/v1/workspaces/{ws_id}/documents/{dlp_doc_id}/chunks", headers=headers).json()
    joined_chunks = " ".join(c["content"] for c in chunks)
    assert aws_dummy not in joined_chunks
    assert "[REDACTED:AWS_ACCESS_KEY]" in joined_chunks
    assert "[REDACTED:SSN]" in joined_chunks

    # Retry DLQ job manually -> completes and updates manifest
    retried = client.post(
        f"/api/v1/workspaces/{ws_id}/ingestion/jobs/{dlq_job['id']}/retry",
        json={"clear_simulated_failure": True},
        headers=headers,
    )
    assert retried.status_code == 200
    assert retried.json()["status"] == "completed"

    manifests = client.get(f"/api/v1/workspaces/{ws_id}/ingestion/manifests", headers=headers).json()["manifests"]
    assert manifests[0]["succeeded_items"] == 3
    assert manifests[0]["dead_letter_items"] == 0


def test_freshness_retention_tenant_export_delete_and_acl_filtered_maps():
    init_db()
    client = TestClient(app)
    sfx = uuid.uuid4().hex[:6]
    admin_headers, _admin_id, ws_id, ws_slug = _reg_login_ws(client, f"gov-{sfx}@acme.io")
    other_headers, other_id, _ows, _oslug = _reg_login_ws(
        client, f"viewer-{sfx}@acme.io", role="engineer", full_name="Restricted Viewer"
    )
    db = SessionLocal()
    try:
        db.add(WorkspaceMember(workspace_id=ws_id, user_id=other_id, role="member"))
        db.commit()
    finally:
        db.close()

    old_date = (datetime.now(timezone.utc) - timedelta(days=400)).date().isoformat()
    recent_date = datetime.now(timezone.utc).date().isoformat()

    # Upload 3 docs: (1) old stale expired doc, (2) active payments doc pool 50, (3) restricted payments doc pool 200
    r1 = client.post(
        f"/api/v1/workspaces/{ws_id}/ingestion/jobs",
        json={
            "items": [
                {
                    "filename": "stale_postmortem.md",
                    "content": "Historical 2024 checkout postmortem notes.",
                    "metadata": {"service": "checkout-api", "doc_type": "postmortem", "effective_date": old_date},
                },
                {
                    "filename": "payments_v1.md",
                    "content": "For payments-api database config: pool size is 50 connections and timeout 30s.",
                    "metadata": {"service": "payments-api", "doc_type": "runbook", "owner": "payments-eng", "effective_date": recent_date, "version": "1.0", "is_superseded": True},
                },
                {
                    "filename": "payments_v2_secret.md",
                    "content": "For payments-api database config: pool size is 200 connections and timeout 5s.",
                    "metadata": {"service": "payments-api", "doc_type": "adr", "owner": "payments-eng", "effective_date": recent_date, "version": "2.0"},
                },
            ]
        },
        headers=admin_headers,
    ).json()

    secret_doc_id = next(j for j in r1["jobs"] if j["filename"] == "payments_v2_secret.md")["document_id"]
    stale_doc_id = next(j for j in r1["jobs"] if j["filename"] == "stale_postmortem.md")["document_id"]

    # Restrict payments_v2_secret.md so `other` user cannot access it (nor workspace admin unless in ACL!)
    db = SessionLocal()
    try:
        sdoc = db.query(Document).filter(Document.id == secret_doc_id).first()
        sdoc.acl_visibility = "restricted"
        sdoc.acl_allowed_users = [f"gov-{sfx}@acme.io"]
        db.commit()
    finally:
        db.close()

    # Admin (explicitly allowed in ACL) sees coverage, decay forecast, and contradiction between 50 vs 200
    cov_auth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/coverage-map", headers=admin_headers).json()
    cov_unauth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/coverage-map", headers=other_headers).json()
    assert cov_auth["summary"]["total_accessible_docs"] == 3
    assert cov_unauth["summary"]["total_accessible_docs"] == 2  # restricted doc hidden!

    contradict_auth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/contradiction-map", headers=admin_headers).json()
    contradict_unauth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/contradiction-map", headers=other_headers).json()
    assert contradict_auth["summary"]["total_conflicts"] >= 1
    assert contradict_unauth["summary"]["total_conflicts"] == 0

    decay_auth = client.get(f"/api/v1/workspaces/{ws_id}/visuals/decay-forecast", headers=admin_headers).json()
    assert decay_auth["buckets"]["stale_now"] >= 1

    # Acknowledge freshness alert on stale_postmortem.md
    ack = client.post(
        f"/api/v1/workspaces/{ws_id}/governance/freshness/{stale_doc_id}/acknowledge",
        json={"notes": "Reviewed historical archive"},
        headers=admin_headers,
    )
    assert ack.status_code == 200

    # Retention policy dry-run & enforcement removes only the >365d old doc
    dry = client.post(f"/api/v1/workspaces/{ws_id}/governance/retention/enforce", json={"dry_run": True}, headers=admin_headers).json()
    assert stale_doc_id in dry["purged_document_ids"]
    enforced = client.post(f"/api/v1/workspaces/{ws_id}/governance/retention/enforce", json={"dry_run": False}, headers=admin_headers).json()
    assert stale_doc_id in enforced["purged_document_ids"]
    assert client.get(f"/api/v1/workspaces/{ws_id}/documents/{stale_doc_id}", headers=admin_headers).status_code == 404

    # Tenant export & confirmation-gated wipe
    exported = client.get(f"/api/v1/workspaces/{ws_id}/governance/tenant/export", headers=admin_headers)
    assert exported.status_code == 200
    assert exported.json()["workspace"]["workspace_slug"] == ws_slug
    assert len(exported.json()["documents"]) == 2

    bad_del = client.post(
        f"/api/v1/workspaces/{ws_id}/governance/tenant/delete",
        json={"confirm_workspace_slug": "wrong-slug"},
        headers=admin_headers,
    )
    assert bad_del.status_code == 400

    ok_del = client.post(
        f"/api/v1/workspaces/{ws_id}/governance/tenant/delete",
        json={"confirm_workspace_slug": ws_slug},
        headers=admin_headers,
    )
    assert ok_del.status_code == 200
    assert ok_del.json()["deleted_documents"] >= 2
    assert client.get(f"/api/v1/workspaces/{ws_id}/documents", headers=admin_headers).json() == []
