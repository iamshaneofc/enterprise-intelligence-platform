# Connectors, Pre-Retrieval ACLs & Identity Architecture (Phase 2)

> **Design Status:** Architecture & Security Spec for EIP Phase 2  
> **Spend Mode:** Zero-spend by default — every connector is behind an explicit feature flag (`false` by default) and runs in deterministic fixture/mock mode for local verification and CI without live third-party API calls.

---

## 1. Connector Framework

### 1.1 Supported Sources (Implementation Order)
| Priority | Source Key | Synced Artifacts | Feature Flag (Default) |
| :--- | :--- | :--- | :--- |
| 1 | `github` | Pull requests, issues, ADRs & markdown docs | `CONNECTOR_GITHUB_ENABLED=false` |
| 2 | `slack` | Selected incident channels & resolved thread transcripts | `CONNECTOR_SLACK_ENABLED=false` |
| 3 | `jira` | Incident tickets, timelines, postmortem records | `CONNECTOR_JIRA_ENABLED=false` |
| 4 | `confluence` | Engineering spaces, architecture specs, runbook pages | `CONNECTOR_CONFLUENCE_ENABLED=false` |
| 5 | `google_drive` | Selected postmortem/runbook folders & shared docs | `CONNECTOR_GOOGLE_DRIVE_ENABLED=false` |

### 1.2 OAuth Flow & Encrypted Token Storage
1. **Authorize (`GET /api/v1/workspaces/{ws_id}/connectors/{provider}/oauth/start`):** Generates a signed short-lived CSRF `state` payload (`workspace_id`, `user_id`, `provider`, `nonce`) and returns the provider authorization URL (or simulated callback URL in mock mode).
2. **Callback (`POST /api/v1/workspaces/{ws_id}/connectors/{provider}/oauth/callback`):** Validates CSRF `state`, exchanges the authorization `code` for access/refresh tokens (using mock OAuth exchange when live credentials are not configured), and persists credentials encrypted at rest.
3. **Encryption at Rest (`backend/app/connectors/crypto.py`):**
   - Uses **Fernet** authenticated symmetric encryption (AES-128-CBC + HMAC-SHA256) keyed via SHA-256 KDF over `CONNECTOR_ENCRYPTION_KEY` (falling back to `SECRET_KEY` in dev/test).
   - Plaintext tokens are **never** stored in the database, never returned in API responses (`has_token: true` + redacted fingerprint only), and never written to logs.

### 1.3 Incremental Sync, Rate-Limit Backoff, Idempotency & Deletions
- **Connector Config (`ConnectorConnection`):** Stores `workspace_id`, `provider`, `name`, `is_enabled`, `auth_mode`, `encrypted_credentials`, `config_json` (selected repos, channels, projects, spaces, or folder IDs), `sync_cursor` (ISO timestamp / opaque token), `status` (`idle | syncing | error | disconnected`), `last_sync_at`, and `last_error`.
- **Rate-Limit / Transient Failure Backoff:** Per-connector retry wrapper with bounded exponential backoff (`backoff_base_seconds * 2**attempt`, respecting `Retry-After` headers when present) inside `BaseConnector.sync_with_backoff()`.
- **Idempotent Upserts:** Synced records carry `(connector_id, external_id, source_version)`.
  - If `(connector_id, external_id)` does not exist yet → ingest document, chunk, embed, and assign mirrored ACLs.
  - If `(connector_id, external_id)` exists with a **matching** `source_version` → skip re-embedding/re-chunking, **but always refresh ACLs** (`acl_visibility`, `acl_allowed_users`, `acl_allowed_groups`) in case only permissions changed.
  - If `(connector_id, external_id)` exists with a **newer** `source_version` → replace document content/chunks/embeddings atomically, update `source_version` and `doc_metadata`, and refresh mirrored ACLs.
- **Deletion Propagation:** When a connector returns `deleted=True` tombstones (or omits tracked `external_id`s on a full reconciliation pass), EIP soft/hard-deletes the corresponding `Document` and cascading `Chunk` rows so deleted source records immediately vanish from search, visuals, citations, and exports.
- **Sync Ledger (`ConnectorSyncRun`):** Records every sync attempt (`status`, `items_fetched`, `items_upserted`, `items_deleted`, `acl_updates`, `error_message`, `started_at`, `finished_at`) to power the Admin Sync Health Dashboard.

---

## 2. Pre-Retrieval Per-Document ACL Architecture

### 2.1 Mirrored Source ACL Model
Every `Document` stores mirrored source permissions populated at sync time (or defaulted to `"workspace"` for manual uploads unless restricted):
- `acl_visibility`: `"workspace"` (all authenticated workspace members) or `"restricted"` (explicit user/group allowlist enforced).
- `acl_allowed_users`: normalized lowercase user identifiers / emails permitted to access the document (e.g., `["alice@acme.io", "sre.lead@acme.io"]`).
- `acl_allowed_groups`: normalized lowercase group slugs mirrored from source/IdP (e.g., `["sre-oncall", "security-response", "payments-eng"]`).

### 2.2 Evaluation Policy (`backend/app/security/acl.py`)
```text
Given requesting User U (email, acl_groups, role) and Workspace Admin Bypass flag B (default False):
1. If B is True AND U.role == "admin":
     -> ALLOW (recorded in AuditLog as admin_acl_bypass=True)
2. If doc.acl_visibility == "workspace" and no user/group allowlist is set:
     -> ALLOW (after workspace membership check already passed)
3. Normalize u_id = U.email.lower(), u_groups = {g.lower() for g in U.acl_groups}.
4. If u_id in doc.acl_allowed_users OR (u_groups & doc.acl_allowed_groups):
     -> ALLOW
5. Otherwise:
     -> DENY (document is completely invisible)
```

**Non-Bypass Guarantee:** Workspace admins and workspace owners do **not** bypass source ACLs by default (`ALLOW_ADMIN_ACL_BYPASS=False`). Even a workspace admin cannot read, count, search, cite, or graph a `restricted` source document unless their user email or mapped ACL group is in that document's mirrored ACL (or the deployment explicitly sets `ALLOW_ADMIN_ACL_BYPASS=true`).

### 2.3 Pre-Retrieval Enforcement Across Every Surface
ACLs are applied **before** vector similarity search, sparse BM25 matching, RRF fusion, reranking, and prompt assembly — never as a post-generation filter:

| Surface | Pre-Retrieval / Pre-Render Enforcement |
| :--- | :--- |
| **Vector & Sparse Retrieval** (`HybridRetriever.retrieve_with_trace`) | Computes `accessible_doc_ids` via `filter_accessible_documents(docs, user)` **before** scanning dense/sparse chunks; restricts RRF, reranker candidates, trace counts (`allowed_docs_count`, `total_docs_count`), and snippets exclusively to `accessible_doc_ids`. |
| **RAG Chat & Answers** (`RAGService`) | Passes `current_user` down to `HybridRetriever`; unauthorized docs never reach evidence gate, citation resolution, confidence scoring, or LLM context. |
| **Autonomous Agent** (`AgentTools`, `AgentOrchestrator`) | Tool search (`search_knowledge_base`) and document inspection (`analyze_document`) require `user` context and refuse/omit restricted documents. |
| **Visual Intelligence** (`/visuals/timeline`, `/causal-graph`, `/confidence-board`) | Timeline reconstruction, causal graph evidence retrieval, and confidence claims operate strictly on ACL-filtered documents/chunks. |
| **Document Catalog & Download** (`routes/documents.py`) | `GET /documents` returns only ACL-permitted documents; `GET /documents/{id}`, `/chunks`, `/download`, `DELETE` enforce `acl_allows_user` (returning HTTP `403` if denied). |

---

## 3. Identity: OIDC SSO, Group Mapping, SCIM Plan & Audit Log

### 3.1 OIDC SSO (Config-Driven, OFF by Default)
- Gated behind `OIDC_ENABLED=false` (plus `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URI`, `OIDC_GROUP_ACL_MAP`).
- Endpoints:
  - `GET /api/v1/auth/oidc/config` — informs frontend if OIDC SSO button is active (zero secrets returned).
  - `GET /api/v1/auth/oidc/login` — returns OIDC authorization redirect URL + signed `state` / `nonce`.
  - `POST /api/v1/auth/oidc/callback` — validates `state`, verifies ID token / claims (using configured OIDC JWKS or deterministic offline mock claim payload when testing without external IdP), creates/updates the `User`, maps IdP `groups` via `OIDC_GROUP_ACL_MAP` onto `User.acl_groups`, ensures workspace membership, and issues an EIP JWT session token.

### 3.2 SCIM 2.0 Provisioning Plan
Full SCIM v2 provisioning endpoints (`GET/POST /scim/v2/Users`, `PATCH /scim/v2/Users/{id}`, `GET/POST/PATCH /scim/v2/Groups`) will reuse the same `User.external_idp_id`, `User.is_active`, and `User.acl_groups` columns added in Phase 2:
- **Authentication:** Dedicated workspace/org SCIM Bearer token stored hashed (SHA-256) in configuration/DB.
- **Deprovisioning:** SCIM `PATCH {active: false}` immediately flips `User.is_active = False` (blocking JWT/API access on next request) and strips `acl_groups`.
- **Group Sync:** SCIM `/Groups` updates directly mutate `User.acl_groups` normalized slugs, taking effect instantaneously on the very next pre-retrieval ACL evaluation without requiring document re-sync.
- *(Phase 2 implements group storage, mapping, and admin inspection immediately; full live SCIM HTTP sync triggers in Phase 3/5 with external IdP tests.)*

### 3.3 Audit Log & Admin Console
- **AuditLog (`audit_logs`):** Append-only ledger recording `workspace_id`, `user_id`, `user_email`, `action` (`rag_query | agent_investigation | document_access | connector_sync | acl_denied | feedback_submit | auth_oidc`), `query_text`, `accessed_document_ids` (only documents that informed the answer/action), `denied_document_ids`, `metadata_json`, and `created_at`.
- **Export (`GET /api/v1/workspaces/{ws_id}/admin/audit-logs/export`):** Exports JSONL/CSV audit logs for compliance review.
- **Admin Console UI (`/admin`):** Admin console exposing Workspace Users & ACL Groups, Connector Setup & OAuth Status, Sync Run Health / Errors, and Searchable Exportable Audit Logs.
