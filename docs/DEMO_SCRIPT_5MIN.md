# 5-Minute Live Demo Script (Local Zero-Spend Environment)

> **Launch Command:** `python scripts/run_local_demo.py` (seeds 520 realistic synthetic incident documents + Phase 4 replay/action/contradiction records into the Demo Workspace).

## Minute-by-Minute Walkthrough

### 0:00 - 0:45 | Instant Demo Login & Knowledge Base (`/login` -> `/documents`)
1. Open `http://127.0.0.1:3000` and click **Explore Demo Workspace** (server-side demo sign-in; zero password stored in browser).
2. Open **Knowledge Base** (`/documents`) -> highlight 520+ indexed demo records, source badges, DLP masking telemetry, and **Restricted ACL** guards.

### 0:45 - 1:45 | Incident Timeline & Visual Intelligence (`/visuals`)
1. Open **Visual Intel -> Incident Timeline** -> show chronological reconstruction (`Trigger` -> `Detection` -> `Mitigation` -> `Resolution`) with missing-owner warnings and time gaps. Click an event to open its source chunk drawer.
2. Switch to **Risk Heatmap** & **Action Tracker** -> click a hot cell (`payments-api`) and mark a postmortem follow-up action status.

### 1:45 - 3:00 | War Room Mode & Incident Replay (`/incident-studio`)
1. Open **Incident Studio -> Incident Replay** -> click **Play Scrub** to step frame-by-frame through alerts, decisions, and mitigations.
2. Switch to **War Room** -> click **Assemble War Room** for `"database connection pool timeout latency"` -> show ranked likely causes (evidence strength badge), expert finder, and cited-facts stakeholder draft.

### 3:00 - 4:00 | Change Risk Radar & Confidence Board
1. Click **Change Risk Radar** -> score a proposed diff modifying `max_connections` & `retry_backoff_ms` against incident history + stale runbooks.
2. Switch to **Visual Intel -> Confidence Board** -> inspect per-claim strength (`strong` vs `no_evidence` for ungrounded dollar figures).

### 4:00 - 5:00 | Grounded Evaluation & Cost Governance (`/evaluation` & `/admin`)
1. Open **Evaluation** (`/evaluation`) -> show 150-question golden benchmark metrics (explicitly labelled offline/FakeLLM mode) and user helpful/not-helpful feedback queue exportable to JSONL.
2. Open **Admin & ACLs -> Ops & Cost** -> show per-tenant token/cost budget meter, latency SLO alerts, and audit log JSONL export.
