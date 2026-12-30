# Phase 4: Visual Completion, Signature Workflows, Slack/API/MCP Surfaces & Verified Answers

> **Zero-Spend Mode:** 100% deterministic offline analytics, fixture-mode Slack & GitHub diff analysis, local MCP JSON-RPC tool registry, and `FakeLLM` synthesis. Paid LLM/Slack tokens flip by env configuration without changing API contracts.

---

## 1. Visual Completion Layer (ACL-Filtered, Click-to-Source)

All analytics compute strictly over documents permitted by `filter_accessible_documents(docs, user_acl)`:
1. **Service Risk Heatmap (`/visuals/risk-heatmap`):** `service × ISO-week` incident frequency weighted by severity (`SEV-1=3, SEV-2=2, SEV-3=1`) and recency decay; every hot cell links directly to cited incident chunks.
2. **Recurrence Radar (`/visuals/recurrence-radar`):** Clusters repeated root causes (connection pool saturation, retry storm, timeout/latency spike, TLS/certificate expiry, index/migration lag) with occurrence counts and clickable incident excerpts.
3. **Action Tracker (`/visuals/actions`, `PATCH /visuals/actions/{id}`):** Extracts postmortem action items (`Action Item:`, `- [ ]`, `Follow-up:`), owner, due date, and overdue flag (`due_date < today`), persisting manual workflow state (`open | in_progress | done`) scoped to accessible docs.
4. **Comparison Matrix (`/visuals/comparison-matrix`, CSV/Markdown export):** Evaluates selected accessible documents across multiple questions, hydrating each cell with cited excerpt + score or explicit `no_evidence`.
5. **Executive Brief (`/visuals/executive-brief`, shareable read-only `/shared/briefs/{token}`):** Weekly one-screen brief summarizing top service risks, repeat root causes, MTTR trend (only when cited), overdue actions, stale docs, and unanswered questions, with Markdown export and read-only share snapshots.

---

## 2. Signature Workflows

1. **Incident Replay (`/signature/replay`):** Minute-by-minute ordered event reconstruction (`alerts`, `messages`, `decisions`, `mitigations`, `resolutions`) with scrub slider, play/pause state, and source chunk citations.
2. **War Room Mode (`/signature/war-room`):** Live-incident workspace assembling auto-timeline, similar past incidents, ranked likely causes (`strong | partial | weak`), suggested runbooks, expert responders, and cited stakeholder update draft.
3. **Change Risk Radar (`/signature/change-risk`):** Evaluates proposed PR diffs / file paths / descriptions against accessible incident history & stale runbooks to emit a cited risk brief (`low | medium | high | critical`) with zero live GitHub calls in tests.
4. **Pre-Mortem Generator (`/signature/pre-mortem`):** Generates cited failure scenarios + mitigation checklist grounded in workspace postmortems/architecture docs (explicit `no_precedent` state when unsupported).
5. **Decision Ledger (`/signature/decisions`):** Searchable ADR decision log (`context`, `alternatives_rejected`, `outcome` or `Unknown — not documented`) with citations.
6. **Customer Impact Translator (`/signature/impact-translator`):** Produces audience-tuned (`support | sales | customer`) drafts strictly separating cited facts from explicit `unknowns`.
7. **Downtime Cost Estimator (`/signature/cost-estimator`):** Computes `duration_minutes × service_tier_range` strictly as documented min–max ranges showing assumptions, returning `no_evidence` when cost rates are absent from accessible docs.
8. **Expert Finder (`/signature/experts`):** Ranks engineers/owners/responders from cited authorship and incident resolution participation.

---

## 3. Surfaces: Slack App, Public API, MCP Server & Verified Answers

- **Slack App Surface (`POST /api/v1/slack/events`):** Gated by `SLACK_APP_ENABLED=false`. Resolves mapped Slack user → EIP `User` & `UserACLContext`, returns cited RAG answer + deep links to visual views (zero leakage of restricted docs).
- **Public API (`/api/v1/public/search`, `/chat`, `/visuals/heatmap`, `/visuals/radar`):** Authenticated via `X-API-Key` (`WorkspaceAPIKey` SHA-256 hash), enforces workspace scoping, per-key `rate_limit_per_min` (HTTP 429), audit logging, and strict source ACL filtering.
- **MCP Server (`backend/app/mcp_server.py`):** Exposes tools (`search_knowledge_base`, `ask_verified_rag`, `get_service_risk_heatmap`, `get_war_room_brief`, `analyze_change_risk`) over JSON-RPC / stdio using an authenticated workspace API key or user context.
- **Verified Answers (`/verified-answers`):** Human-approved answers pinned above generated answers in `/chat` when matching normalized question + **all underlying cited documents pass the requester's ACL check**, showing approver, approval date, expiry date, and audit logging.

---

## 4. Updated ACL Bypass Audit List

Every Phase 0–4 retrieval and analytics surface enforces `acl_allows_document` / `filter_accessible_documents` / `user_acl` with `ALLOW_ADMIN_ACL_BYPASS=False` default:
- `VectorRepository.{similarity_search,sparse_search}`
- `HybridRetriever.retrieve_with_trace` / `retrieve`
- `RAGService.{search,generate_rag_response}` + Verified Answer citation ACL check
- `DocumentService` & `/documents` (`list`, `get`, `chunks`, `download`, `reindex`, `delete`)
- `AgentToolRegistry.{knowledge_base_search,document_analysis}`
- `Conversations` retroactive citation redaction
- Phase 3 Analytical Maps (`coverage-map`, `decay-forecast`, `contradiction-map`, `freshness`)
- Phase 4 Visuals (`risk-heatmap`, `recurrence-radar`, `actions`, `comparison-matrix`, `executive-brief`)
- Phase 4 Signatures (`replay`, `war-room`, `change-risk`, `pre-mortem`, `decisions`, `impact-translator`, `cost-estimator`, `experts`)
- Phase 4 Surfaces (`/slack/events`, `/public/*`, `mcp_server.py`)
