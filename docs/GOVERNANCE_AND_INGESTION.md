# Phase 3: Ingestion Scale, Data Governance & Analytical Maps

> **Mode:** Zero-spend, offline-deterministic defaults (`DLP` regex/Luhn, SQL-backed async queue + DLQ, deterministic coverage/decay/contradiction analytics). All analytics strictly enforce pre-retrieval per-document ACLs.

---

## 1. Async Ingestion Job Queue, Retries, DLQ & Manifests

- **Queue Lifecycle (`IngestionJob`):** `queued -> running -> completed` or `retrying -> dead_letter` once `attempt_count >= max_attempts`.
- **Retries & Dead-Letter Queue (DLQ):** Failed jobs record full error context and increment `attempt_count`. Persistent failures move to `dead_letter` for visibility in the Ingestion Failure Dashboard and manual replay via `POST /api/v1/workspaces/{ws_id}/ingestion/jobs/{job_id}/retry`.
- **Per-Run Manifests (`IngestionManifest`):** Every queued batch, connector run, or reindex pass emits an immutable manifest capturing total/succeeded/failed/DLQ counts, SHA-256 document hashes, and DLP redaction summaries.

---

## 2. Content Privacy, Retention & Sovereignty

- **DLP / Secret & PII Masking (`backend/app/security/dlp.py`):** Pre-chunking scanner detects and masks API keys (`sk-proj-...`, `sk-ant-...`, `ghp_...`, `xoxb-...`), AWS access keys (`AKIA...`), PEM private keys, SSNs, Luhn-valid credit cards, phone numbers, and bearer tokens as `[REDACTED:<TYPE>]` before chunks or embeddings are persisted.
- **Content Freshness Ownership & Stale-Doc Alerts:** Evaluates ACL-accessible documents against `workspace.freshness_sla_days` (default `90`), flagging missing `owner` metadata, superseded versions, and upcoming SLA expirations (`healthy | expiring_soon | stale | superseded`).
- **Retention & Data Residency:** Workspace policy (`retention_days`, `data_residency` in `us-east-local | eu-central-local | ap-south-local`, `dlp_enabled`, `freshness_sla_days`). Retention enforcement purges expired docs/chunks and records `AuditLog(action="retention_enforce")`.
- **Tenant Export & Delete:** Full JSON tenant archive export and confirmation-gated tenant wipe (`confirm_workspace_slug` required).

---

## 3. Knowledge Analytical Maps (ACL-Enforced, Click-to-Source)

1. **Knowledge Coverage Map (`/visuals/coverage-map`):** `service × doc_type` matrix over ACL-visible docs highlighting coverage holes (e.g. postmortems without runbooks or ADRs).
2. **Knowledge Decay Forecast (`/visuals/decay-forecast`):** Projects 30/60/90-day SLA decay buckets factoring age, owner presence, and superseded state.
3. **Contradiction Map (`/visuals/contradiction-map`):** Pairs conflicting numerical/metric assertions across active and superseded docs for the same service/metric, linking both conflicting passages directly to citations.
