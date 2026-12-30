"""Phase 2 tests: Connectors, encrypted tokens, backoff sync, pre-retrieval ACLs, OIDC SSO & audit log."""
from __future__ import annotations

import json
import uuid
import pytest
from fastapi.testclient import TestClient

from backend.app.connectors.crypto import decrypt_credentials, encrypt_credentials
from backend.app.connectors.providers import CONNECTOR_ORDER
from backend.app.core.config import settings
from backend.app.db.session import SessionLocal, init_db
from backend.app.main import app
from backend.app.models.connector import ConnectorConnection
from backend.app.models.document import Document
from backend.app.models.user import User
from backend.app.models.workspace import Workspace, WorkspaceMember


def _register_and_login(client: TestClient, email: str, role: str = "engineer", full_name: str = "Test User") -> tuple[dict, str, str]:
    reg = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": "StrongPassword123!", "full_name": full_name, "role": role},
    )
    assert reg.status_code in (201, 409), reg.text
    login = client.post("/api/v1/auth/login", json={"email": email, "password": "StrongPassword123!"})
    assert login.status_code == 200, login.text
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/v1/auth/me", headers=headers).json()
    wss = client.get("/api/v1/workspaces", headers=headers).json()
    return headers, me["id"], wss[0]["id"]


def _add_workspace_member(workspace_id: str, user_id: str, role: str = "member", acl_groups: list[str] | None = None):
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if user and acl_groups is not None:
            user.acl_groups = acl_groups
        existing = (
            db.query(WorkspaceMember)
            .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id)
            .first()
        )
        if not existing:
            db.add(WorkspaceMember(workspace_id=workspace_id, user_id=user_id, role=role))
        db.commit()
    finally:
        db.close()


def test_connectors_disabled_by_default_and_encryption_roundtrip():
    init_db()
    client = TestClient(app)
    headers, _uid, ws_id = _register_and_login(
        client, f"conn-default-{uuid.uuid4().hex[:6]}@acme.io", role="admin", full_name="Conn Admin"
    )

    res = client.get(f"/api/v1/workspaces/{ws_id}/connectors", headers=headers)
    assert res.status_code == 200
    items = res.json()["connectors"]
    assert [c["provider"] for c in items] == CONNECTOR_ORDER
    assert all(c["feature_enabled"] is False for c in items)

    # Attempting OAuth start when feature flag is OFF fails cleanly with 403
    blocked = client.post(
        f"/api/v1/workspaces/{ws_id}/connectors/github/oauth/start",
        json={},
        headers=headers,
    )
    assert blocked.status_code == 403

    # Token encryption at rest roundtrip
    raw_secret = {"access_token": "tok_top_secret_abc123", "refresh_token": "ref_xyz789"}
    cipher = encrypt_credentials(raw_secret)
    assert "tok_top_secret_abc123" not in cipher
    assert decrypt_credentials(cipher) == raw_secret


def test_all_five_connectors_sync_backoff_version_upsert_deletion_and_acl_revocation():
    init_db()
    client = TestClient(app)
    sfx = uuid.uuid4().hex[:6]
    admin_headers, _admin_id, ws_id = _register_and_login(
        client, f"ws-admin-{sfx}@acme.io", role="admin", full_name="Workspace Admin"
    )
    sre_headers, sre_id, _ = _register_and_login(
        client, f"sre-member-{sfx}@acme.io", role="engineer", full_name="SRE Member"
    )
    unauth_headers, unauth_id, _ = _register_and_login(
        client, f"unauth-{sfx}@acme.io", role="engineer", full_name="Unauth Engineer"
    )
    sec_lead_headers, sec_lead_id, _ = _register_and_login(
        client, "sec.lead@acme.io", role="engineer", full_name="Security Lead"
    )

    _add_workspace_member(ws_id, sre_id, role="member", acl_groups=["security-response", "sre-oncall"])
    _add_workspace_member(ws_id, unauth_id, role="member", acl_groups=["frontend-eng"])
    _add_workspace_member(ws_id, sec_lead_id, role="member", acl_groups=[])

    orig_flags = {
        "CONNECTOR_GITHUB_ENABLED": settings.CONNECTOR_GITHUB_ENABLED,
        "CONNECTOR_SLACK_ENABLED": settings.CONNECTOR_SLACK_ENABLED,
        "CONNECTOR_JIRA_ENABLED": settings.CONNECTOR_JIRA_ENABLED,
        "CONNECTOR_CONFLUENCE_ENABLED": settings.CONNECTOR_CONFLUENCE_ENABLED,
        "CONNECTOR_GOOGLE_DRIVE_ENABLED": settings.CONNECTOR_GOOGLE_DRIVE_ENABLED,
        "CONNECTOR_MOCK_MODE": settings.CONNECTOR_MOCK_MODE,
        "ALLOW_ADMIN_ACL_BYPASS": settings.ALLOW_ADMIN_ACL_BYPASS,
    }
    try:
        settings.CONNECTOR_GITHUB_ENABLED = True
        settings.CONNECTOR_SLACK_ENABLED = True
        settings.CONNECTOR_JIRA_ENABLED = True
        settings.CONNECTOR_CONFLUENCE_ENABLED = True
        settings.CONNECTOR_GOOGLE_DRIVE_ENABLED = True
        settings.CONNECTOR_MOCK_MODE = True
        settings.ALLOW_ADMIN_ACL_BYPASS = False

        # Connect & sync all 5 connectors in order
        for idx, provider in enumerate(CONNECTOR_ORDER):
            oauth_start = client.post(
                f"/api/v1/workspaces/{ws_id}/connectors/{provider}/oauth/start",
                json={"config_json": {"scope": "incident-test"}},
                headers=admin_headers,
            )
            assert oauth_start.status_code == 200, oauth_start.text
            state = oauth_start.json()["state"]

            oauth_cb = client.post(
                f"/api/v1/workspaces/{ws_id}/connectors/{provider}/oauth/callback",
                json={"code": f"mock-{provider}-code", "state": state},
                headers=admin_headers,
            )
            assert oauth_cb.status_code == 200, oauth_cb.text
            assert oauth_cb.json()["has_credentials"] is True

            # Verify stored DB credentials are encrypted (not plaintext)
            db = SessionLocal()
            try:
                conn_row = db.query(ConnectorConnection).filter(
                    ConnectorConnection.workspace_id == ws_id,
                    ConnectorConnection.provider == provider,
                ).first()
                assert conn_row is not None and conn_row.encrypted_credentials
                assert f"mock-{provider}-code" not in conn_row.encrypted_credentials
            finally:
                db.close()

            sync_res = client.post(
                f"/api/v1/workspaces/{ws_id}/connectors/{provider}/sync",
                json={"simulate_rate_limit": idx == 0},
                headers=admin_headers,
            )
            assert sync_res.status_code == 200, sync_res.text
            sdata = sync_res.json()
            assert sdata["status"] == "completed"
            assert sdata["items_upserted"] >= 1
            if idx == 0:
                assert sdata["retries_attempted"] == 1

        # Restricted doc ADR-019 ("HSM-QUORUM-77") must be:
        # 1) VISIBLE to sre_member (via group 'security-response')
        sre_search = client.post(
            f"/api/v1/workspaces/{ws_id}/search/filtered",
            json={"query": "HSM-QUORUM-77 dual-custody quorum rotation"},
            headers=sre_headers,
        )
        assert sre_search.status_code == 200
        sre_titles = [r["document_title"] for r in sre_search.json()["results"]]
        assert any("ADR-019" in t for t in sre_titles)
        adr_doc_id = next(r["document_id"] for r in sre_search.json()["results"] if "ADR-019" in r["document_title"])

        # 2) INVISIBLE to unauthorized user across EVERY surface (search, chat, agent, visuals, documents)
        unauth_search = client.post(
            f"/api/v1/workspaces/{ws_id}/search/filtered",
            json={"query": "HSM-QUORUM-77 dual-custody quorum rotation"},
            headers=unauth_headers,
        )
        assert unauth_search.status_code == 200
        assert not any(
            r["document_id"] == adr_doc_id or "HSM-QUORUM-77" in r["content"]
            for r in unauth_search.json()["results"]
        )
        # Hidden restricted doc counts must not be leaked
        assert unauth_search.json()["trace"]["total_docs_count"] < sre_search.json()["trace"]["total_docs_count"]

        unauth_chat = client.post(
            f"/api/v1/workspaces/{ws_id}/chat",
            json={"query": "What is the HSM-QUORUM-77 rotation cadence?", "workspace_id": ws_id},
            headers=unauth_headers,
        )
        assert unauth_chat.status_code == 200
        assert unauth_chat.json()["is_abstention"] is True
        assert unauth_chat.json()["citations"] == []
        assert "dual-custody" not in unauth_chat.json()["answer"]
        assert "30 days" not in unauth_chat.json()["answer"]

        unauth_docs = client.get(f"/api/v1/workspaces/{ws_id}/documents", headers=unauth_headers).json()
        assert not any(d["id"] == adr_doc_id for d in unauth_docs)
        assert client.get(f"/api/v1/workspaces/{ws_id}/documents/{adr_doc_id}", headers=unauth_headers).status_code == 403
        assert client.get(f"/api/v1/workspaces/{ws_id}/documents/{adr_doc_id}/chunks", headers=unauth_headers).status_code == 403
        assert client.get(f"/api/v1/workspaces/{ws_id}/documents/{adr_doc_id}/download", headers=unauth_headers).status_code == 403

        unauth_graph = client.get(
            f"/api/v1/workspaces/{ws_id}/visuals/causal-graph?query=HSM-QUORUM-77",
            headers=unauth_headers,
        )
        assert unauth_graph.status_code == 200
        assert "dual-custody" not in json.dumps(unauth_graph.json())
        assert "30 days" not in json.dumps(unauth_graph.json())

        unauth_timeline = client.get(
            f"/api/v1/workspaces/{ws_id}/visuals/timeline?document_id={adr_doc_id}",
            headers=unauth_headers,
        )
        assert unauth_timeline.status_code == 200
        assert unauth_timeline.json()["events"] == []

        unauth_agent = client.post(
            f"/api/v1/workspaces/{ws_id}/agent/investigate",
            json={"task": "Find HSM-QUORUM-77 rotation details", "workspace_id": ws_id, "max_steps": 2},
            headers=unauth_headers,
        )
        assert unauth_agent.status_code == 201
        assert "dual-custody" not in json.dumps(unauth_agent.json())
        assert "30 days" not in json.dumps(unauth_agent.json())

        # 3) Workspace ADMIN WITHOUT source group must NOT bypass ACL when ALLOW_ADMIN_ACL_BYPASS=False
        admin_search = client.post(
            f"/api/v1/workspaces/{ws_id}/search/filtered",
            json={"query": "HSM-QUORUM-77 dual-custody quorum rotation"},
            headers=admin_headers,
        )
        assert admin_search.status_code == 200
        assert not any("HSM-QUORUM-77" in r["content"] for r in admin_search.json()["results"])
        assert client.get(f"/api/v1/workspaces/{ws_id}/documents/{adr_doc_id}", headers=admin_headers).status_code == 403

        # Conversation created while SRE HAD access -> citations redact after permission revocation
        sre_chat = client.post(
            f"/api/v1/workspaces/{ws_id}/chat",
            json={"query": "What is HSM-QUORUM-77 rotation cadence in ADR-019?", "workspace_id": ws_id},
            headers=sre_headers,
        )
        assert sre_chat.status_code == 200
        sre_conv_id = sre_chat.json()["conversation_id"]

        # Re-sync GitHub at cursor v1 -> updates PR #412, deletes Issue #188, REVOKES security-response from ADR-019
        sync_v2 = client.post(f"/api/v1/workspaces/{ws_id}/connectors/github/sync", json={}, headers=admin_headers)
        assert sync_v2.status_code == 200
        assert sync_v2.json()["items_upserted"] == 1  # PR #412 updated to v2
        assert sync_v2.json()["items_deleted"] == 1   # Issue #188 deleted
        assert sync_v2.json()["acl_updates"] >= 1    # ADR-019 ACL updated

        # Deleted Issue #188 vanished from search & doc list
        deleted_search = client.post(
            f"/api/v1/workspaces/{ws_id}/search/filtered",
            json={"query": "drain_v1.sh SQS FIFO migration"},
            headers=sre_headers,
        )
        assert not any("Issue #188" in r["document_title"] for r in deleted_search.json()["results"])

        # PR #412 shows updated v2 content (82ms latency) without duplicating documents
        pr_docs = [
            d for d in client.get(f"/api/v1/workspaces/{ws_id}/documents", headers=sre_headers).json()
            if d.get("external_id") == "gh:pr:payments-api#412"
        ]
        assert len(pr_docs) == 1
        assert pr_docs[0]["source_version"] == "sha-412-v2"

        # Permission revocation: SRE can NO LONGER see ADR-019, while sec.lead@acme.io still CAN
        sre_post_revoke = client.post(
            f"/api/v1/workspaces/{ws_id}/search/filtered",
            json={"query": "HSM-QUORUM-77 dual-custody quorum rotation"},
            headers=sre_headers,
        )
        assert not any("ADR-019" in r["document_title"] for r in sre_post_revoke.json()["results"])
        sec_lead_search = client.post(
            f"/api/v1/workspaces/{ws_id}/search/filtered",
            json={"query": "HSM-QUORUM-77 dual-custody quorum rotation"},
            headers=sec_lead_headers,
        )
        assert any("ADR-019" in r["document_title"] for r in sec_lead_search.json()["results"])

        # Historical conversation redacts revoked citation
        revoked_conv = client.get(
            f"/api/v1/workspaces/{ws_id}/conversations/{sre_conv_id}",
            headers=sre_headers,
        ).json()
        for msg in revoked_conv["messages"]:
            for cit in msg["citations"]:
                if cit["document_id"] == adr_doc_id:
                    assert cit["document_title"] == "[Access Revoked]"

        # Audit log captured queries, connector syncs, and acl_denied events, and exports JSONL
        audit_res = client.get(
            f"/api/v1/workspaces/{ws_id}/admin/audit-logs?action=acl_denied",
            headers=admin_headers,
        )
        assert audit_res.status_code == 200
        assert audit_res.json()["total"] >= 1
        export_res = client.get(f"/api/v1/workspaces/{ws_id}/admin/audit-logs/export", headers=admin_headers)
        assert export_res.status_code == 200
        assert "application/x-ndjson" in export_res.headers["content-type"]
        assert "connector_sync" in export_res.text

        sync_runs_res = client.get(f"/api/v1/workspaces/{ws_id}/connectors/sync-runs", headers=admin_headers)
        assert sync_runs_res.status_code == 200
        assert len(sync_runs_res.json()["sync_runs"]) >= 6
    finally:
        for k, v in orig_flags.items():
            setattr(settings, k, v)


def test_oidc_sso_disabled_by_default_and_maps_groups_when_enabled():
    init_db()
    client = TestClient(app)

    cfg_off = client.get("/api/v1/auth/oidc/config")
    assert cfg_off.status_code == 200
    assert cfg_off.json()["enabled"] is False
    assert client.get("/api/v1/auth/oidc/login").status_code == 403

    orig_oidc = settings.OIDC_ENABLED
    orig_issuer = settings.OIDC_ISSUER
    orig_cid = settings.OIDC_CLIENT_ID
    try:
        settings.OIDC_ENABLED = True
        settings.OIDC_ISSUER = "https://sso.acme.example"
        settings.OIDC_CLIENT_ID = "eip-oidc-client"

        login_init = client.get("/api/v1/auth/oidc/login")
        assert login_init.status_code == 200
        state = login_init.json()["state"]

        sfx = uuid.uuid4().hex[:6]
        cb = client.post(
            "/api/v1/auth/oidc/callback",
            json={
                "code": "oidc-auth-code",
                "state": state,
                "email": f"sso.user-{sfx}@acme.io",
                "full_name": "SSO Engineer",
                "sub": f"idp-{sfx}",
                "groups": ["idp-sre", "idp-security"],
            },
        )
        assert cb.status_code == 200, cb.text
        token = cb.json()["access_token"]
        me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert me["auth_provider"] == "oidc"
        assert "sre-oncall" in me["acl_groups"]
        assert "security-response" in me["acl_groups"]
    finally:
        settings.OIDC_ENABLED = orig_oidc
        settings.OIDC_ISSUER = orig_issuer
        settings.OIDC_CLIENT_ID = orig_cid
