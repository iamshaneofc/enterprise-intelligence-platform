# Visual Intelligence Layer Specification

**Golden rule:** *No visual without evidence.* Every node, event, edge, and score opens its cited source chunk. Weak or inferred evidence looks visually weak (dashed borders, amber/slate tint, explicit labels).

## Phase 1 — Visual Slice 1 (Implemented)

| Visual | Data Source | Evidence Contract | Visual Cue for Weak Evidence |
| :--- | :--- | :--- | :--- |
| **Incident Timeline** | Retrieved & parsed postmortem/incident passages | Chronological events typed as `trigger`, `detection`, `escalation`, `mitigation`, `resolution`; each event carries `document_id`, `chunk_id`, `timestamp`, `owner` | **Time gaps** (`> 30 min`) highlighted as dashed amber intervals; **missing owner** explicitly badged `Owner Unassigned`. |
| **Causal Chain Graph** | Agent investigation + grounded evidence passages | Directed graph `cause → effect → blast_radius` nodes & edges | **Cited edges** are solid with citation badge; **inferred edges** are dashed and explicitly labelled `inferred`. Clicking any node/edge opens the citation drawer. |
| **Evidence Confidence Board** | `ClaimGroundingVerifier` + `EvidenceSufficiencyGate` | Per-claim classification: `strong`, `partial`, `contradicted`, `no_evidence` with score and supporting/conflicting chunks | `strong` (emerald solid), `partial` (amber), `contradicted` (rose with competing sources), `no_evidence` (muted slate dashed). |

## Phase 3–4 — Planned Visual & Signature Views

- **Phase 3:** Knowledge Coverage Map, Knowledge Decay Forecast, Contradiction Map.
- **Phase 4:** Service Risk Heatmap, Recurrence Radar, Action Tracker, Comparison Matrix, Executive Brief, Incident Replay, War Room Mode, Change Risk Radar, Pre-Mortem Generator, Decision Ledger, Customer Impact Translator, Downtime Cost Estimator (evidence ranges).
