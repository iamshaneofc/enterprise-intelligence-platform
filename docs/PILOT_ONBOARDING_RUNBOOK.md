# Enterprise Pilot Onboarding Runbook (6-10 Weeks)

## Pilot Scope
- **Target Customer:** 50–500 engineer software/SRE organization.
- **Initial Connectors:** **1–2 sources** (recommended: **GitHub** PRs/ADRs + **Slack** `#inc-*` channels or **Jira/Confluence**).
- **Duration:** 6–10 weeks across 4 structured milestones.

## 6-10 Week Phased Schedule
| Weeks | Milestone | Deliverable & Owner |
| :--- | :--- | :--- |
| **Weeks 1–2** | Provisioning & Security Sign-Off | Provision isolated workspace, residency tag, retention policy, OIDC group mapping, and confirm DLP rules. |
| **Weeks 3–4** | Connector Sync & ACL Parity Audit | Connect GitHub + Slack via read-only OAuth; ingest initial corpus; run ACL verification checklist across restricted channels/repos. |
| **Weeks 5–6** | Customer-Corpus Eval Baseline | Curate 50–100 historical incident questions from customer postmortems; run `backend.evaluation.runner`; tune metadata filters & Verified Answers. |
| **Weeks 7–10** | Live SRE Triage Pilot & Review | Enable War Room Mode, Change Risk Radar, Action Tracker & Weekly Executive Brief; measure helpfulness feedback rate and triage time reduction. |

## Mandatory Pre-Go-Live ACL Verification Checklist
1. Identify 3 public/team engineering documents and 2 restricted documents (e.g., private Slack `#sec-*` channel or restricted Jira incident).
2. Authenticate as an unauthorized engineer -> confirm restricted docs return `0` search hits, trigger abstention in `/chat`, `403` on `/documents/{id}`, and are absent from Heatmap / Radar / Actions / Agent runs.
3. Authenticate as a workspace admin **without** the source security group -> confirm `ALLOW_ADMIN_ACL_BYPASS=False` hides restricted docs identically.
4. Revoke access at source, trigger incremental sync -> confirm immediate access loss and retroactive `[Access Revoked]` citation redaction in conversation history.

## Pilot Success Criteria
- **Zero ACL leaks** across search, chat, agent, visuals, Slack, Public API, and MCP tools.
- **Abstention accuracy >= 90%** on unanswerable / out-of-scope pilot queries.
- **Recall@5 >= 0.70** (with live embeddings enabled) on customer's 50+ question evaluation baseline.
- **Weekly Executive Brief** adopted in engineering leadership / SRE ops review.
