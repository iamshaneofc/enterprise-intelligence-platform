# Security Overview, Data Processing Addendum (DPA) & Retention Policy Summary

## 1. Security Overview
- **Evidence-Only Synthesis:** Grounded RAG responses cite source chunk IDs; `EvidenceSufficiencyGate` abstains when evidence coverage or confidence falls below threshold rather than fabricating facts.
- **Zero-Trust Context Wrapping:** Untrusted retrieved passages are delimited cleanly and never bypass source ACLs (`ALLOW_ADMIN_ACL_BYPASS=False` by default).
- **Pre-Index DLP Masking:** Secrets (AWS access keys, API tokens, PEM keys, Bearer tokens) and sensitive PII (SSNs, Luhn-validated payment cards, personal phone/email patterns) are redacted before chunk storage or embedding generation when `dlp_enabled=true`.

## 2. Retention & Tenant Portability Statement
- **Configurable Retention Window:** Each workspace defines `retention_days` (default `365`) and `freshness_sla_days` (default `90`). Dry-run and enforced retention purges remove expired documents, chunks, and files with audit trail entries (`retention_enforce`).
- **Right to Export & Erasure:** Workspace admins can export a full JSON tenant archive (`/governance/tenant/export`) or execute a slug-confirmed tenant wipe (`/governance/tenant/delete`).

## 3. Data Residency Statement
- Workspaces select an explicit residency tag (`us-east-local`, `eu-central-local`, `ap-south-local`). Deployment IaC (`deploy/terraform/`) pins S3 and RDS PostgreSQL storage into the corresponding cloud region prior to customer data ingestion.

## 4. Subprocessor List (Applicable Only When Live Keys / Managed Hosting Are Enabled)
| Subprocessor | Purpose | Offline / Local-First Status |
| :--- | :--- | :--- |
| **OpenAI (`api.openai.com`)** | Chat completion & 1536-dim embeddings | Disabled when `USE_FAKE_LLM=true` / `USE_FAKE_EMBEDDINGS=true` |
| **Anthropic (`api.anthropic.com`)** | Fallback chat synthesis | Disabled in offline mode |
| **Langfuse (`cloud.langfuse.com`)** | Optional trace observability | Disabled when `LANGFUSE_ENABLED=false` |
| **Hosting Provider (AWS / Fly / Render / Vercel)** | Managed compute, TLS proxy & Postgres | Deferred / local host only |
