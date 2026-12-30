# Enterprise Intelligence Platform (EIP)

**Engineering Incident Intelligence for teams of 50–500 engineers.**

[![CI Pipeline](https://github.com/iamshaneofc/enterprise-intelligence-platform/actions/workflows/ci.yml/badge.svg)](https://github.com/iamshaneofc/enterprise-intelligence-platform/actions/workflows/ci.yml)

Enterprise Intelligence Platform unifies postmortems, incident timelines, runbooks, ADRs, and architecture specs into a single cited workspace. Every answer, visual widget, and executive brief is constrained by a **strict evidence gate** (*no visual without evidence*) and **pre-retrieval document ACLs**, abstaining transparently whenever verified source passages are missing or outdated.

---

## Key Capabilities

### 1. Grounded Investigation & Two-Stage Retrieval
- **Hybrid Retrieval + Reranking:** Combines dense vector similarity and BM25 lexical matching via Reciprocal Rank Fusion (RRF), followed by pluggable reranking (`local_lexical` default zero-spend offline mode; `cross_encoder` configurable).
- **Multi-Hop Query Rewriting & Freshness Ranking:** Decomposes complex incident questions into sub-queries visible in trace diagnostics and weights newer canonical doc versions above superseded ones.
- **Metadata Filters & Multi-Format Ingestion:** Filter by source, date range, service, severity, owner, and doc type across Markdown, PDF, DOCX, XLSX, PPTX, HTML, CSV, and JSON (table-aware chunking + flagged OCR hook).
- **Evidence Confidence & Abstention:** Separates strongly cited facts (`strong` / `partial` / `contradicted`) from missing evidence before presenting claims.

### 2. Visual Intelligence Layer (`docs/VISUAL_INTELLIGENCE.md`)
- **Slice 1 (Core Evidence):** *Incident Timeline* (chronological trigger → detection → mitigation → resolution), *Causal Chain Graph* (solid cited edges vs dashed inferred edges), and *Evidence Confidence Board* + Answer Feedback loop.
- **Analytical Governance & Ops Visuals:** *Knowledge Coverage Map*, *Knowledge Decay Forecast*, *Contradiction Map*, *Service Risk Heatmap*, *Recurrence Radar*, *Action Tracker* (with overdue flags), *Comparison Matrix* (CSV/Markdown export), and weekly *Executive Brief* (shareable read-only snapshot).

### 3. Signature Incident Workflows & Enterprise Surfaces
- **Incident Studio (8 workflows):** *Incident Replay* (minute-by-minute scrubber), *War Room Mode* (causes + similar incidents + runbook + expert finder + stakeholder update draft), *Change Risk Radar* (diff/PR risk vs incident history), *Pre-Mortem Generator*, *Decision Ledger*, *Customer Impact Translator*, *Downtime Cost Estimator* (evidence ranges only), and *Expert Finder*.
- **Enterprise Connectors & Pre-Retrieval ACLs:** GitHub, Slack, Jira, Confluence, and Google Drive (each feature-flagged `OFF` by default with fixture/mock sync parity tests), encrypted OAuth token storage, OIDC SSO toggle, and workspace-isolated ACL enforcement before vector/BM25 scoring.
- **Surfaces & Governance:** Slack mock channel surface (`ENABLE_SLACK_SURFACE`), Public API keys with per-key rate limits, MCP server tool dispatch (`backend/app/mcp_server.py`), human-pinned *Verified Answers*, async ingestion queue + Dead Letter Queue, regex DLP secret/PII masking, tenant export/wipe, and Admin *Ops & Cost* budget/SLO alerting.

---

## Architecture & Product Docs

| Document | Focus |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | System layers: Sources → Ingestion/DLP → Store/ACLs → Retrieval/Rerank → Agent/Visuals |
| [Visual Intelligence](docs/VISUAL_INTELLIGENCE.md) | No-visual-without-evidence contract and widget specifications |
| [Connectors & ACLs](docs/CONNECTORS_AND_ACL.md) | OAuth storage, cursor sync, deletion propagation, OIDC/SCIM, pre-retrieval ACLs |
| [Governance & Ingestion](docs/GOVERNANCE_AND_INGESTION.md) | Async job queue, DLQ, regex DLP masking, freshness ownership, retention |
| [Phase 4 Studio & Surfaces](docs/PHASE4_VISUALS_AND_SURFACES.md) | Signature workflows, Slack surface, Public API, MCP tools, Verified Answers |
| [Evidence Pack](docs/EVIDENCE_PACK.md) | Architecture tradeoffs, commit/CI history, offline eval notes, honest limitations |

---

## Offline Retrieval Evaluation & Local Benchmarks

> **Offline Provider Notice:** All retrieval metrics below were measured locally with `USE_FAKE_LLM=true`, `USE_FAKE_EMBEDDINGS=true`, and `RERANKER_PROVIDER=local_lexical` across the 150-question golden dataset (`evals/golden_set.json`) over a synthetic 520-document corpus.

| Check | Offline Result / CI Gate | Reference |
|---|---|---|
| **150-Question CI Regression Gate** | `Recall@5 >= 0.62`, `MRR >= 0.56`, `Abstention >= 0.95` | `scripts/run_evaluation.py --ab-reranker --gate` |
| **520-Doc SQLite Concurrency Bench** | `p95 <= 812ms` (`0` errors) across all 4 workloads at 10 concurrency; Public API burst `5x 200`, `7x 429` | [Load Benchmark Report](docs/reports/LOAD_BENCHMARK_REPORT.md) |
| **Backup & Restore Parity Drill** | Restored 23 tables cleanly into fresh SQLite DB with exact row counts | `scripts/backup_restore_drill.py` |

Live LLM (`OPENAI_API_KEY` / compatible), cross-encoder reranking, and managed hosting remain configuration-driven so teams can test and audit everything at zero API spend first.

---

## Pricing & Pilot Offer (Target Commercial Model)

| Tier | Target Team | Sources Included | Build Readiness |
|---|---|---|---|
| **Local Sandbox / OSS** (`$0`) | Single local node | Uploads + mock fixtures | Verified in current build |
| **Team Growth** (`Target Pilot`) | Up to 100 engineers | Up to 3 connectors (GitHub, Slack, Jira/Confluence) | Connectors flagged/mock until OAuth keys added |
| **Enterprise VPC** (`Custom Annual`) | 100–500+ engineers | All 5 connectors + OIDC SSO + MCP + BYOC Terraform | Terraform plan-ready scaffolding; IdP config required |

- **6–10 Week Engineering Pilot:** Starts with 1–2 sources, pre-retrieval ACL parity verification, and a baseline 150-question evaluation run on your engineering corpus. See [Pilot Onboarding Runbook](docs/PILOT_ONBOARDING_RUNBOOK.md).

---

## Security, Compliance & Ops Pack

- **Controls & Compliance:** [SOC 2 Control Mapping (Honest Gaps)](docs/compliance/SOC2_CONTROL_MAPPING.md), [Security, DPA & Retention](docs/compliance/SECURITY_AND_DPA_RETENTION.md), [Pen-Test Checklist](docs/security/PENETRATION_TEST_CHECKLIST.md)
- **Operations & Deployment Scaffolding:** [SLO & Error Budget](docs/ops/SLO_AND_ERROR_BUDGET.md), [Migration & Rollback Runbook](docs/ops/MIGRATION_AND_ROLLBACK.md), [`deploy/terraform/`](deploy/terraform/main.tf) (review-only), [`deploy/nginx/`](deploy/nginx/eip.conf), [`deploy/caddy/`](deploy/caddy/Caddyfile)

---

## One-Command Local Demo (Zero Spend)

Seed the 520-document realistic incident corpus, sign in via the server-side `demo-login` account (no credentials committed in source), and launch the API + UI:

```bash
# 1. Start backend API + seed 520 realistic engineering documents automatically
python scripts/run_local_demo.py

# 2. In a second terminal, launch the frontend UI
cd frontend && npm install && npm run dev
```

Open `http://localhost:5173`, click the single-click demo workspace login, and follow the [5-Minute Guided Demo Script](docs/DEMO_SCRIPT_5MIN.md) (Timeline → War Room → Change Risk → Confidence Board → Evaluation).
