# Engineering Intelligence Platform (EIP)

![CI](https://github.com/iamshaneofc/enterprise-intelligence-platform/actions/workflows/ci.yml/badge.svg)

> **Engineering Incident Intelligence for Engineering Organisations (50–500 engineers)**  
> Grounded answers with clickable citations · Honest abstention · Visual intelligence over postmortems, runbooks, and incident records  
> **Mode:** Works fully offline with zero paid API keys (`FakeLLMClient` / `FakeEmbeddings` / local deterministic reranker); flips to live providers via environment variables.

---

## 1. What This Is

**Engineering Intelligence Platform (EIP)** helps engineering, SRE, and DevOps teams stop digging through scattered postmortems, runbooks, ADRs, and incident threads during outages and architecture reviews.

- **Cited answers, never guesswork:** Every claim links to its source passage (`[c_0]`, `[c_1]`) with a strength label (`strong`, `partial`, `contradicted`, `no evidence`).
- **Honest abstention:** The `EvidenceSufficiencyGate` short-circuits weak or missing evidence instead of fabricating root causes or metrics.
- **Visual intelligence (zero visual without evidence):** Incident Timeline, Causal Chain Graph, and Evidence Confidence Board — every node and event opens its cited source chunk.
- **Evaluation-first:** A 150-question golden benchmark (offline deterministic default, optional live LLM judge via env key) acts as a CI regression gate.

> **Status disclaimer:** Current benchmarks and demo workflows run in **offline / demo mode** using synthetic engineering records (`FakeLLMClient`, `FakeEmbeddings`, and local deterministic reranking). Production deployment with live customer connectors, OAuth/ACLs, and custom TLS domains follows the roadmap in [`docs/FINAL_UPGRADE_PLAN.md`](docs/FINAL_UPGRADE_PLAN.md).

---

## 2. Product Surface (Phase 0 + Phase 1 Complete)

| Area | Status | Capabilities |
| :--- | :---: | :--- |
| **Document Ingestion** | `IMPLEMENTED (demo/offline)` | PDF, MD, TXT, CSV, JSON, **DOCX, XLSX, PPTX, HTML** parsers with table-aware extraction (preserving column headers) and feature-flagged OCR hook (off by default). SHA-256 deduplication and semantic chunking. |
| **Retrieval Pipeline** | `IMPLEMENTED (offline default)` | Hybrid dense + BM25 search fused with RRF ($k=60$), **reranker stage** (default: deterministic **local lexical** cross-term/bigram scorer via `RERANKER_PROVIDER=local_lexical`; optional local/free **cross-encoder** via `RERANKER_PROVIDER=cross_encoder` config), **query rewriting + multi-hop decomposition**, **metadata filters** (source, date range, service, severity, owner, doc type), and **freshness/version-aware ranking**. |
| **Evidence Gate & Grounding** | `IMPLEMENTED` | Per-claim strength verification, contradiction detection using version dates, `< 25%` coverage abstention gate, and `<untrusted_document_context>` prompt-injection isolation. |
| **Visual Intelligence (Slice 1)** | `IMPLEMENTED (demo/offline)` | **Incident Timeline**, **Causal Chain Graph** (solid cited edges vs dashed inferred edges), and **Evidence Confidence Board** — click-to-source citation drawer on every element. |
| **Answer Feedback Loop** | `IMPLEMENTED` | Helpful / Not-helpful + reason captured on chat and agent outputs, persisted in DB, viewable in Evaluation UI, and exportable as JSONL for the eval queue. |
| **Evaluation Benchmark** | `IMPLEMENTED (offline/fake-provider)` | **150-question golden dataset** spanning factoid, multi-doc synthesis, timeline, conflict, unanswerable, and hard-negative queries, with CI regression gating and reranker on/off A/B comparison. |
| **Demo Auth (One-Click)** | `IMPLEMENTED` | Server-side `POST /api/v1/auth/demo-login` using a seeded demo workspace. No demo passwords appear in the repository, docs, or frontend bundle. |

---

## 3. Architecture & Documentation

- [Target Architecture (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)
- [Visual Intelligence Specification (`docs/VISUAL_INTELLIGENCE.md`)](docs/VISUAL_INTELLIGENCE.md)
- [Final Upgrade Plan (`docs/FINAL_UPGRADE_PLAN.md`)](docs/FINAL_UPGRADE_PLAN.md)
- [Paid Keys Flip-to-Live Checklist (`docs/PAID_KEYS_CHECKLIST.md`)](docs/PAID_KEYS_CHECKLIST.md)
- [Database Schema (`docs/database/DATABASE_SCHEMA.md`)](docs/database/DATABASE_SCHEMA.md)
- [API Documentation (`docs/api/API_DOCUMENTATION.md`)](docs/api/API_DOCUMENTATION.md)

---

## 4. Local Quickstart (Zero Spend)

### Prerequisites
- Python 3.11+
- Node.js 18+ and npm
- PostgreSQL 16 + `pgvector` optional (SQLite is used by default for fast local runs)

### Backend Setup
```bash
python -m venv venv
# Windows: venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r backend/requirements.txt

cp backend/.env.example .env
python -m alembic -c backend/alembic.ini upgrade head

# Seed 500+ synthetic engineering incident documents (idempotent, labelled demo data)
python scripts/seed_realistic_corpus.py

python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Frontend Setup
```bash
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 3000
```

Open `http://127.0.0.1:3000` and click **Explore Demo Workspace** (server-side demo sign-in — no password required in the browser or codebase).

---

## 5. Offline Evaluation & Testing

All checks run deterministically with zero paid API calls:

```bash
# Backend unit, integration & security tests
python -m pytest backend/tests/unit backend/tests/integration backend/tests/security/test_security_suite.py

# 150-question golden benchmark (offline / FakeLLM + FakeEmbeddings) with reranker A/B delta
python -m backend.evaluation.runner --ab-reranker

# Frontend unit tests & production build
cd frontend && npm test -- --run && npm run build
```

> **Note on benchmark numbers:** Reported Recall@5, MRR, NDCG@5, faithfulness, and abstention metrics are produced in **offline mode** (`FakeLLMClient` + `FakeEmbeddings` + local deterministic reranker). Flip `USE_FAKE_LLM=false`, `USE_FAKE_EMBEDDINGS=false`, and supply provider keys per [`docs/PAID_KEYS_CHECKLIST.md`](docs/PAID_KEYS_CHECKLIST.md) to run against live models.

---

## 6. Security Model (Phase 0 Scrub)

- Zero committed secrets, API keys, cloud IP addresses, instance IDs, or tunnel URLs.
- Automated secret scanning runs in GitHub Actions CI on every push and pull request.
- Demo credentials are resolved strictly server-side (`DEMO_MODE_ENABLED=true`, optional `DEMO_ACCOUNT_PASSWORD` env var or ephemeral CSPRNG secret at seed time) — never embedded in README, docs, or frontend bundles.
- All retrieved document text is wrapped inside `<untrusted_document_context>` delimiters to reduce prompt-injection risk.

---

## 7. Roadmap

See [`docs/FINAL_UPGRADE_PLAN.md`](docs/FINAL_UPGRADE_PLAN.md) for Phases 2–5:
- **Phase 2:** GitHub, Slack, Jira, Confluence, Google Drive connectors + pre-retrieval per-document ACLs + SSO OIDC/SCIM + audit log.
- **Phase 3:** Async ingestion queue, DLP/PII masking, retention policies, Knowledge Coverage Map, Knowledge Decay Forecast, Contradiction Map.
- **Phase 4:** Service Risk Heatmap, Recurrence Radar, Action Tracker, Comparison Matrix, Executive Brief, Incident Replay, War Room Mode, Change Risk Radar, Pre-Mortem Generator, Decision Ledger, Downtime Cost Estimator.
- **Phase 5:** Custom domain + TLS IaC, staging CI/CD, load tests/SLOs, SOC 2 control mapping, pilot onboarding runbook.
