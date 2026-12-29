# Enterprise Intelligence Platform — Final Upgrade Plan (29 Dec 2026)

**Positioning:** Engineering Incident Intelligence for organisations (50–500 engineers). Serious work product: cited answers, honest abstention, visual intelligence over postmortems, runbooks, and incident records. No gimmicks. Zero paid API keys until Shane decides; every phase works in demo/offline mode and flips to live by config.

---

## Product Surface (Final)

- **Core:** Grounded chat + investigation agent + evaluation (exists).
- **Visual intelligence layer:** Incident Timeline, Causal Chain Graph, Service Risk Heatmap, Recurrence Radar, Evidence Confidence Board, Contradiction Map, Knowledge Coverage Map, Action Tracker, Comparison Matrix, Executive Brief.
- **Signature features:** Incident Replay (time-scrub reconstruction), Change Risk Radar (pre-deploy check vs incident history), War Room Mode (live incident screen), Pre-Mortem Generator, Knowledge Decay Forecast, Expert Finder, Decision Ledger, Customer Impact Translator, Downtime Cost Estimator.
- **Rule:** No visual without evidence — every element clicks to cited source; weak evidence looks weak.

---

## Phase 0 — Credibility & Security Scrub (First, Days)

- Remove from public README/repo: demo password, EC2 IP/instance ID, tunnel URL, raw endpoints. Rotate demo credentials; demo access via one-click button with server-side seeded account, password never published.
- Claims audit: every "production/verified" claim matched to proof or softened to demo/pilot language. `CLAUDE.md` and AI-tool artefacts out of public root (or clearly labelled dev docs).
- CI: GitHub Actions green (backend tests, frontend build, lint), badge in README. Secret scan in CI.
- Architecture + visual-layer docs added (target architecture diagram, feature map).

---

## Phase 1 — Retrieval Seniority + First Visuals (Zero Spend)

- Cross-encoder reranker (local/free model, provider-abstracted), query rewriting + multi-hop decomposition, metadata filters (source/date/service/severity/owner), freshness/version-aware ranking.
- Realistic corpus: 500+ seeded docs incl. tables, scanned-style PDFs, contradictions, stale versions; ingestion handles DOCX/XLSX/PPTX/HTML + table-aware parsing + OCR path (flagged).
- Eval: golden set 46 → 150 questions (realistic incident questions, hard negatives, contradiction + unanswerable cases); CI regression gate on retrieval metrics; live-judge optional behind key, offline deterministic default.
- Visual slice 1: Incident Timeline, Causal Chain Graph, Evidence Confidence Board — built on existing citations/evidence gate, click-to-source everywhere.
- Feedback: helpful/not-helpful + reason on every answer, routed to eval queue.

---

## Phase 2 — Connectors & Permissions (Production-Defining)

- Connectors: GitHub (PRs/issues/ADRs), Slack (incident channels), Jira + Confluence, Google Drive. OAuth, incremental sync, deletion propagation, sync status dashboard, per-connector error handling.
- Per-document ACLs mirrored from source, enforced BEFORE retrieval (counts/snippets/citations filtered too); permission-change + revocation tests.
- SSO OIDC, SCIM provisioning path, audit log (who asked, which docs informed answer), admin console v1 (users, sources, sync health).

---

## Phase 3 — Ingestion Scale & Governance

- Async job queue (retries, dead-letter, manifest per run), ingestion failure dashboard, content freshness ownership + stale-doc alerts.
- PII/secret detection + masking (DLP), retention policies, data-residency config, export/delete tenant data.
- Knowledge Coverage Map + Knowledge Decay Forecast + Contradiction Map on top of metadata/versioning.

---

## Phase 4 — Visual & Signature Completion

- Service Risk Heatmap, Recurrence Radar, Action Tracker (postmortem follow-ups extracted, overdue alerts), Comparison Matrix, Executive Brief (weekly, cited, shareable).
- Incident Replay (scrub reconstruction), War Room Mode (live incident: timeline, similar incidents, ranked causes, runbook, expert finder, stakeholder update draft), Change Risk Radar (PR/deploy check vs history, GitHub check integration), Pre-Mortem Generator, Decision Ledger, Customer Impact Translator, Downtime Cost Estimator (evidence ranges).
- Surfaces: Slack app, public API + MCP server, verified-answer workflow (human-approved answers pinned).

---

## Phase 5 — Ops, Scale, Pitch Readiness

- Deployment: custom domain + TLS (no tunnels), IaC, CI/CD with staging, backups + restore drill, rate limiting, tenant isolation tests.
- Load test: p95 latency + concurrent users documented; SLOs + error budget; cost dashboards + per-tenant budgets; quality/latency/cost alerts.
- Compliance-ready: SOC 2 control mapping doc, security page, DPA/retention docs, pilot onboarding runbook (1–2 sources, 6–10 week pilot), pricing/packaging page, demo environment with seeded realistic data, 5-minute demo script.

---

## Working Loop

1. Devina writes Antigravity prompt per phase → Shane runs in Antigravity → report back → Devina audits proof + live-verifies → next phase.
2. No phase called done on summary alone; tests + screenshots + rendered-output checks required.
3. Paid keys (live LLM/embeddings/judge, hosting) flip by config when Shane decides; [`PAID_KEYS_CHECKLIST.md`](PAID_KEYS_CHECKLIST.md) maintained alongside deployment docs.

---

## Immediate Next Step

- Execute **Phase 0 + Phase 1** (credibility & security scrub + reranker/query-rewrite/filters + 500+ corpus / 150-q eval + Timeline/Causal/Confidence visuals + feedback).
