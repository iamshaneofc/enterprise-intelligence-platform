# Enterprise Intelligence Platform — Technical & Commercial Evidence Pack

> Last verified against `main` after Phase 4 (`e57e94a`, CI run `52757425336`) and updated with Phase 5 local-first artifacts.
> Zero fabricated customer counts, revenue, or external testimonials are included in this document.

## 1. Product Positioning
- **Target Buyer / User:** Engineering & Platform teams of **50–500 engineers** managing recurring incidents, postmortems, ADRs, and distributed service runbooks.
- **Core Rule:** *No visual without evidence.* Every answer, timeline event, causal edge, risk score, and action item links directly to source document chunks filtered by pre-retrieval ACLs, and unsupported claims trigger structured abstention rather than silent fabrication.

## 2. Key Architecture Decisions
1. **Local-First Provider Abstraction (`FakeLLMClient` / `FakeEmbeddingProvider` -> OpenAI/vLLM via config):** Keeps CI, demos, and pilot baselines deterministic and zero-spend until live API keys are explicitly supplied.
2. **Two-Stage Hybrid Retrieval + Reranking:** Dense vector + BM25 lexical fusion via RRF, followed by pluggable reranking (`local_lexical` default zero-spend; `cross_encoder` configurable), query rewriting/multi-hop decomposition, and version/freshness decay.
3. **Pre-Retrieval ACL Enforcement:** `allowed_users` / `allowed_groups` synced from source connectors are filtered *before* vector/BM25 scoring, visual aggregations, public API/MCP responses, and Slack summaries. Workspace admins do not bypass source ACLs unless `ALLOW_ADMIN_ACL_BYPASS=true` is explicitly enabled.
4. **Evidence Gate + Grounding Verifier:** Separates supported claims (`strong`/`partial`/`contradicted`) from missing evidence before displaying results.
5. **Async Ingestion & Governance:** Persistent `IngestionJob` queue with retries and Dead Letter Queue (`failed`), regex DLP masking prior to indexing, retention sweep, regional data-residency tag, and tenant GDPR-style JSON export/wipe.

## 3. Retrieval Evaluation Methodology & Offline Numbers
> **Important Disclosure:** All evaluation numbers below were measured **offline** against `FakeLLMClient` + `FakeEmbeddingProvider` + `local_lexical` reranker on the 150-question seeded engineering corpus (`evals/golden_set.json`).

| Metric | Baseline (Reranker OFF) | Local Lexical Reranker ON | A/B Delta | CI Gate Floor | Status |
|---|---|---|---|---|---|
| **Recall@5** | `0.6400` | `0.6600` | `+0.0200` | `>= 0.62` | Enforced in GitHub Actions (`PASS`) |
| **MRR** | `0.4682` | `0.6019` | `+0.1337` | `>= 0.56` | Enforced in GitHub Actions (`PASS`) |
| **nDCG@5** | `0.5022` | `0.5913` | `+0.0891` | `—` | Logged in `runner.py` |
| **Abstention Accuracy** | `0.9533` | `0.9933` | `+0.0400` | `>= 0.95` | Enforced in GitHub Actions (`PASS`) |

*See `docs/reports/LOAD_BENCHMARK_REPORT.md` for local SQLite latency percentiles across 10/50/100 concurrent simulated users on the 520-document corpus.*

## 4. Security & ACL Controls Summary
- **Pre-retrieval ACL filtering:** Applied across search, chat, agent, all Phase 1–4 visuals, Verified Answers, Slack mock surface, and Public API / MCP endpoints.
- **Transport & App Hardening:** TLS reverse-proxy templates (`deploy/nginx/eip.conf`, `deploy/caddy/Caddyfile`), HTTP security headers (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`), sliding-window rate limits (`auth`, `upload`, `general`, plus per-API-key RPM), Fernet/AES token encryption at rest for connector tokens, and flagged upload malware hook (`ENABLE_MALWARE_SCAN`).
- **Auditability:** Append-only `AuditLog` records every filtered query, denied document ID, ACL bypass flag, ingestion governance change, verified answer pin, and budget threshold modification.

## 5. Verified Delivery History (Phases 0–4)

| Phase | Scope Delivered | Verified Commit | GitHub Actions Run |
|---|---|---|---|
| **Phase 0** | Security scrub, `demo-login` rotation, `ARCHITECTURE.md`, `VISUAL_INTELLIGENCE.md`, CI + gitleaks | `535c8f7` / `f09478a` / `b18f3b8` | `52726868896` (green) |
| **Phase 1** | Reranker A/B, multi-hop rewrite, metadata filters, 520-doc seed, 150-q eval, Timeline / Causal / Confidence visuals, feedback | `42cb0c9` / `68ba28e` | `52726868896` (green) |
| **Phase 2** | 5 Connectors (mock/flagged), pre-retrieval ACLs, OIDC SSO flag, Audit Log, Admin Console | `a151d8e` | `52729005256` (green) |
| **Phase 3** | Async Queue & DLQ, DLP masking, freshness ownership, retention/residency, export/wipe, Coverage/Decay/Contradiction maps | `da8ec85` | `52739489646` (green) |
| **Phase 4** | Service Risk Heatmap, Recurrence Radar, Action Tracker, Comparison Matrix, Executive Brief, 8 Signature workflows, Slack/API/MCP, Verified Answers | `e57e94a` | `52757425336` (green) |
| **Phase 5** | Local load bench, backup/restore drill, TLS/Terraform scaffolding, Cost/SLO dashboard, SOC 2/DPA/Pilot/Pricing/Demo pack | *Current PR* | *Pending push* |

## 6. Honest Limitations & Open Readiness Gaps
1. **Offline Providers Default:** Default repository mode uses `FakeLLMClient`, `FakeEmbeddingProvider`, and `local_lexical` reranking; production quality requires supplying live LLM, embedding, and cross-encoder/Cohere configuration and re-running the 150-q baseline on customer data.
2. **Connectors & Slack in Mock/Flagged Mode:** GitHub, Slack, Jira, Confluence, Google Drive, OIDC SSO, and Malware Scan are disabled by default behind config flags (`ENABLE_*`) and verified locally via realistic fixtures rather than live SaaS tenants.
3. **Cloud Hosting & Managed DB Deferred:** Managed cloud hosting (`Render/Fly + Neon/Supabase` preferred for demo/pilot when funded; `AWS` on client demand) is deferred; `deploy/terraform/` files are validated via `terraform validate` in CI (`ci.yml`) and remain un-applied; local Docker Postgres+pgvector benchmark is blocked locally (`dockerDesktopLinuxEngine` named pipe unavailable). Legacy published demo passwords must be rotated on RDS if AWS RDS returns.
4. **SCIM 2.0 Automated Sync:** Documented as a design plan (`docs/CONNECTORS_AND_ACL.md`); not yet implemented as a live SCIM server endpoint.
5. **External Compliance Audits:** `docs/compliance/SOC2_CONTROL_MAPPING.md` is an engineering readiness map, not an attested CPA Type II report.
