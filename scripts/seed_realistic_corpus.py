"""Idempotent seed script generating 520 synthetic-but-realistic engineering incident docs.

Includes:
    - Postmortems (with timelines, gaps, missing owners, causal chains, markdown tables)
    - Runbooks (with versioned v1 superseded / v2 canonical pairs)
    - ADRs (architecture decision records)
    - Incident threads
    - Contradictory metrics (e.g. differing SLA/timeout/pool limits across versions)
    - Scanned-style PDF placeholder markers (flagged needs_ocr)

Usage:
    python scripts/seed_realistic_corpus.py [--count 520] [--workspace-slug eip-demo]
All seeded documents are explicitly labelled ``is_demo_data: True``.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, os.path.abspath("."))

from backend.app.core.config import settings
from backend.app.core.security import hash_password
from backend.app.db.session import SessionLocal, init_db
from backend.app.embeddings.provider import FakeEmbeddingProvider
from backend.app.models.chunk import Chunk
from backend.app.models.document import Document
from backend.app.models.user import User
from backend.app.models.workspace import Workspace, WorkspaceMember

SERVICES = [
    "payments-api",
    "checkout-service",
    "auth-gateway",
    "order-db",
    "notification-worker",
    "search-indexer",
    "inventory-service",
    "cdn-edge",
    "billing-cron",
    "analytics-pipeline",
]
SEVERITIES = ["SEV-1", "SEV-2", "SEV-3"]
OWNERS = ["oncall-platform", "sre-payments", "db-reliability", "infra-core", "security-eng", ""]
SOURCES = ["confluence", "github", "slack", "jira", "gdrive"]
DOC_TYPES = ["postmortem", "runbook", "adr", "incident_thread", "spec"]


def build_corpus_docs(count: int = 520) -> List[Dict[str, object]]:
    """Deterministically synthesize `count` realistic engineering records."""
    base_date = datetime(2025, 1, 15, tzinfo=timezone.utc)
    docs: List[Dict[str, object]] = []

    for i in range(1, count + 1):
        svc = SERVICES[i % len(SERVICES)]
        sev = SEVERITIES[i % len(SEVERITIES)]
        owner = OWNERS[i % len(OWNERS)]
        src = SOURCES[i % len(SOURCES)]
        dtype = DOC_TYPES[i % len(DOC_TYPES)]
        dt = base_date + timedelta(days=(i * 2) % 650)
        eff_date = dt.strftime("%Y-%m-%d")

        # Every 10th doc has a superseded v1 copy and canonical v2 copy with contradictory threshold
        is_v1_stale = (i % 10 == 1)
        is_v2_canon = (i % 10 == 2)
        version = "1.0" if is_v1_stale else ("2.0" if is_v2_canon else "1.0")
        is_superseded = is_v1_stale
        pool_limit = 50 if is_v1_stale else (200 if is_v2_canon else 120 + (i % 40))
        p95_ms = 420 + (i % 180)
        inc_num = 1000 + i

        # Deliberate time gap (>30m) and missing owner cases for Visual Intelligence testing
        gap_hour = "11:40" if i % 3 == 0 else "10:22"
        mitigation_owner = owner or "unassigned"

        if dtype == "postmortem":
            title = f"INC-{inc_num} {svc} Postmortem (v{version})"
            body = f"""# {title}

Service: {svc} | Severity: {sev} | Owner: {mitigation_owner} | Effective Date: {eff_date} | Version: {version}

## Summary
During peak traffic, `{svc}` experienced elevated 5xx error rates and p95 latency spiking to {p95_ms}ms after connection pool exhaustion (configured limit: {pool_limit} connections).

## Timeline
- 10:00 UTC — Trigger: Deploy v{version} reduced retry backoff on `{svc}`, causing connection storm.
- 10:07 UTC — Detection: PagerDuty alert fired on 5xx > 2% for `{svc}`.
- 10:14 UTC — Escalation: Paged {mitigation_owner} and opened war room channel `#inc-{inc_num}`.
- {gap_hour} UTC — Mitigation: Rolled back deployment and increased pool max to {pool_limit} connections.
- 12:05 UTC — Resolution: Error rate returned below 0.1%, p95 latency stabilized at 118ms.

## Metrics Table
| Metric | Before Change | Peak Incident | Post-Mitigation |
| --- | --- | --- | --- |
| p95 Latency | 112ms | {p95_ms}ms | 118ms |
| Pool Limit | {pool_limit} | {pool_limit} | {pool_limit + 50} |
| Error Rate | 0.08% | 6.4% | 0.07% |

## Root Cause & Blast Radius
Root cause was unbounded retry amplification on `{svc}` exhausting upstream database connections, which degraded checkout latency and delayed webhook delivery.
"""
        elif dtype == "runbook":
            title = f"{svc} Incident Runbook (v{version})"
            body = f"""# {title}

Service: {svc} | Owner: {mitigation_owner} | Version: {version} | Effective Date: {eff_date} | Status: {'SUPERSEDED' if is_superseded else 'ACTIVE'}

## Operational Thresholds
| Parameter | Value | Owner |
| --- | --- | --- |
| Max Pool Connections | {pool_limit} | {mitigation_owner} |
| Timeout Budget | {250 if is_v1_stale else 800}ms | {mitigation_owner} |
| Alert Threshold (p95) | {p95_ms}ms | {mitigation_owner} |

## Recovery Steps
1. Verify pod health and saturation metrics for `{svc}`.
2. Check recent config diffs affecting connection pool limit ({pool_limit}).
3. Scale replicas +2 if queue lag exceeds 15s.
4. Confirm rollback with on-call lead before closing ticket.
"""
        elif dtype == "adr":
            title = f"ADR-{inc_num}: {svc} Resilience Architecture (v{version})"
            body = f"""# {title}

Service: {svc} | Owner: {mitigation_owner} | Effective Date: {eff_date} | Version: {version}

## Decision
Adopt circuit breakers and a baseline connection pool of {pool_limit} connections for `{svc}` to bound tail latency under {p95_ms}ms during partial outages.

## Consequences
- Reduces cascading failures across downstream consumers.
- Supersedes previous ad-hoc retry configurations.
"""
        elif dtype == "incident_thread":
            title = f"Slack Thread #inc-{inc_num}: {svc} Triage"
            body = f"""# {title}

Service: {svc} | Severity: {sev} | Effective Date: {eff_date}

- **10:08 UTC** `@oncall`: Seeing spike on `{svc}` p95={p95_ms}ms.
- **10:15 UTC** `@lead`: Suspecting pool exhaustion ({pool_limit} max). Checking latest deploy.
- **10:42 UTC** `@sre`: Rollback initiated; recovery metrics trending green.
"""
        else:
            title = f"{svc} Capacity & SLO Spec ({eff_date})"
            body = f"""# {title}

| Service | Target SLO | Max Pool | Peak p95 | Owner |
| --- | --- | --- | --- | --- |
| {svc} | 99.9% | {pool_limit} | {p95_ms}ms | {mitigation_owner} |
"""

        docs.append(
            {
                "title": title,
                "filename": f"{dtype}_{inc_num}_v{version}.md",
                "file_type": "pdf" if i % 40 == 0 else "md",
                "content": body,
                "metadata": {
                    "is_demo_data": True,
                    "source": src,
                    "service": svc,
                    "severity": sev,
                    "owner": owner,
                    "doc_type": dtype,
                    "version": version,
                    "effective_date": eff_date,
                    "incident_id": f"INC-{inc_num}",
                    "is_superseded": is_superseded,
                    "needs_ocr": (i % 40 == 0),
                    "has_table": ("| ---" in body),
                },
            }
        )
    return docs


def seed(count: int = 520, workspace_slug: str = "eip-demo-corpus") -> Dict[str, int]:
    init_db()
    db = SessionLocal()
    embedder = FakeEmbeddingProvider(dimension=settings.EMBEDDING_DIMENSION)
    storage_dir = Path("storage/demo_corpus")
    storage_dir.mkdir(parents=True, exist_ok=True)

    try:
        demo_email = settings.DEMO_ACCOUNT_EMAIL.lower()
        user = db.query(User).filter(User.email == demo_email).first()
        if not user:
            user = User(
                email=demo_email,
                hashed_password=hash_password(settings.DEMO_ACCOUNT_PASSWORD or secrets.token_urlsafe(32)),
                full_name="Demo Incident Lead",
                role="admin",
                is_active=True,
            )
            db.add(user)
            db.flush()

        ws = db.query(Workspace).filter(Workspace.slug == workspace_slug).first()
        if not ws and workspace_slug == "eip-demo-corpus":
            ws = db.query(Workspace).filter(Workspace.owner_id == user.id).first()
        if not ws:
            ws = Workspace(
                name="Incident Intelligence Demo",
                slug=workspace_slug,
                description="500+ synthetic engineering incident records (demo data)",
                owner_id=user.id,
            )
            db.add(ws)
            db.flush()
            db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="admin"))
            db.flush()

        existing_hashes = {
            row[0] for row in db.query(Document.file_hash).filter(Document.workspace_id == ws.id).all()
        }
        docs = build_corpus_docs(count)
        created = 0
        skipped = 0
        chunks_created = 0

        for item in docs:
            content = str(item["content"])
            fhash = hashlib.sha256(content.encode("utf-8")).hexdigest()
            if fhash in existing_hashes:
                skipped += 1
                continue
            doc_id = str(uuid.uuid4())
            fpath = storage_dir / f"{fhash[:12]}_{item['filename']}"
            if not fpath.exists():
                fpath.write_text(content, encoding="utf-8")

            doc = Document(
                id=doc_id,
                workspace_id=ws.id,
                title=str(item["title"]),
                filename=str(item["filename"]),
                file_path=str(fpath),
                file_size_bytes=len(content.encode("utf-8")),
                file_type=str(item["file_type"]),
                file_hash=fhash,
                status="completed",
                chunk_count=1,
                doc_metadata=dict(item["metadata"]),  # type: ignore[arg-type]
                created_by=user.id,
            )
            db.add(doc)
            ch = Chunk(
                id=str(uuid.uuid4()),
                document_id=doc_id,
                workspace_id=ws.id,
                chunk_index=0,
                content=content,
                chunk_metadata={
                    "section_header": str(item["title"]),
                    "page_number": 1,
                    "token_count": len(content.split()),
                    "is_demo_data": True,
                },
                embedding=embedder.embed_text(content),
            )
            db.add(ch)
            existing_hashes.add(fhash)
            created += 1
            chunks_created += 1

        db.commit()
        return {"created": created, "skipped": skipped, "chunks": chunks_created, "total_target": count}
    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=520)
    parser.add_argument("--workspace-slug", type=str, default="eip-demo-corpus")
    args = parser.parse_args()
    stats = seed(count=args.count, workspace_slug=args.workspace_slug)
    print("SEED_STATS:", stats)
