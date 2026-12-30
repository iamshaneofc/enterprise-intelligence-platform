"""Realistic zero-spend connector fixtures covering permissions, edits, and deletions."""
from __future__ import annotations

from typing import List, Optional

from backend.app.connectors.base import ExternalRecord, SyncBatch


def get_mock_batch(provider: str, cursor: Optional[str]) -> SyncBatch:
    """
    Return deterministic incremental fixture batches per provider.
    - cursor=None: initial sync (workspace-readable + restricted docs)
    - cursor='v1': incremental delta (edited doc v2, revoked ACL, and deleted tombstone)
    """
    stage = cursor or "initial"

    if provider == "github":
        if stage == "initial":
            return SyncBatch(
                next_cursor="v1",
                records=[
                    ExternalRecord(
                        external_id="gh:pr:payments-api#412",
                        title="GitHub PR #412: Cap Redis retry jitter in payments-api",
                        filename="github_pr_412_redis_retry.md",
                        content=(
                            "# GitHub PR #412 — Cap Redis Retry Jitter\n"
                            "Repository: acme/payments-api\n"
                            "Service: payments-api\n"
                            "Summary: Bounded retry jitter at 250ms and lowered max_retries to 2 after INC-412 "
                            "triggered retry amplification storm across checkout pods.\n"
                            "Verification: Latency p99 dropped from 1,850ms to 95ms."
                        ),
                        doc_type="pull_request",
                        source_version="sha-412-v1",
                        updated_at="2026-11-12T10:00:00Z",
                        url="https://github.com/acme/payments-api/pull/412",
                        acl_visibility="workspace",
                        metadata={"source": "github", "service": "payments-api", "owner": "payments-eng", "doc_type": "pull_request"},
                    ),
                    ExternalRecord(
                        external_id="gh:adr:security-signing-rotation",
                        title="GitHub ADR-019: HSM Root Key Rotation Schedule",
                        filename="github_adr_019_hsm_rotation.md",
                        content=(
                            "# ADR-019: Confidential HSM Root Key Rotation\n"
                            "Classification: Restricted Security Engineering\n"
                            "Secret Rotation Cadence: Hardware Security Module root signing keys rotate every 30 days "
                            "using dual-custody quorum token HSM-QUORUM-77.\n"
                        ),
                        doc_type="adr",
                        source_version="sha-adr19-v1",
                        updated_at="2026-11-14T08:30:00Z",
                        url="https://github.com/acme/security-core/blob/main/adr/019.md",
                        acl_visibility="restricted",
                        acl_allowed_users=["sec.lead@acme.io"],
                        acl_allowed_groups=["security-response"],
                        metadata={"source": "github", "service": "auth-service", "severity": "SEV-1", "owner": "security-response", "doc_type": "adr"},
                    ),
                    ExternalRecord(
                        external_id="gh:issue:legacy-queue-drain",
                        title="GitHub Issue #188: Deprecated Queue Drain Script",
                        filename="github_issue_188_queue_drain.md",
                        content=(
                            "# Issue #188: Legacy Queue Drain Script\n"
                            "Old script drain_v1.sh will be deleted once SQS FIFO migration completes."
                        ),
                        doc_type="issue",
                        source_version="sha-188-v1",
                        updated_at="2026-10-01T12:00:00Z",
                        url="https://github.com/acme/platform/issues/188",
                        acl_visibility="workspace",
                        metadata={"source": "github", "service": "async-worker", "doc_type": "issue"},
                    ),
                ],
            )
        if stage == "v1":
            return SyncBatch(
                next_cursor="v2",
                records=[
                    ExternalRecord(
                        external_id="gh:pr:payments-api#412",
                        title="GitHub PR #412: Cap Redis retry jitter in payments-api",
                        filename="github_pr_412_redis_retry.md",
                        content=(
                            "# GitHub PR #412 — Cap Redis Retry Jitter (Updated Post-Verify)\n"
                            "Repository: acme/payments-api\n"
                            "Service: payments-api\n"
                            "Summary: Final production timeout tuned to 180ms jitter ceiling and verified under 2x load.\n"
                            "Verification: Latency p99 stabilized at 82ms."
                        ),
                        doc_type="pull_request",
                        source_version="sha-412-v2",
                        updated_at="2026-11-15T14:00:00Z",
                        url="https://github.com/acme/payments-api/pull/412",
                        acl_visibility="workspace",
                        metadata={"source": "github", "service": "payments-api", "owner": "payments-eng", "doc_type": "pull_request", "version": "2.0"},
                    ),
                    ExternalRecord(
                        external_id="gh:adr:security-signing-rotation",
                        title="GitHub ADR-019: HSM Root Key Rotation Schedule",
                        filename="github_adr_019_hsm_rotation.md",
                        content=(
                            "# ADR-019: Confidential HSM Root Key Rotation\n"
                            "Classification: Restricted Security Engineering\n"
                            "Secret Rotation Cadence: Hardware Security Module root signing keys rotate every 30 days "
                            "using dual-custody quorum token HSM-QUORUM-77.\n"
                        ),
                        doc_type="adr",
                        source_version="sha-adr19-v1",
                        updated_at="2026-11-14T08:30:00Z",
                        acl_visibility="restricted",
                        # Revoke group access — now only sec.lead@acme.io retains access
                        acl_allowed_users=["sec.lead@acme.io"],
                        acl_allowed_groups=[],
                        metadata={"source": "github", "service": "auth-service", "severity": "SEV-1", "owner": "security-response", "doc_type": "adr"},
                    ),
                    ExternalRecord(
                        external_id="gh:issue:legacy-queue-drain",
                        title="GitHub Issue #188: Deprecated Queue Drain Script",
                        filename="github_issue_188_queue_drain.md",
                        content="",
                        doc_type="issue",
                        source_version="sha-188-deleted",
                        updated_at="2026-11-16T09:00:00Z",
                        deleted=True,
                    ),
                ],
            )
        return SyncBatch(next_cursor=stage, records=[])

    if provider == "slack":
        if stage == "initial":
            return SyncBatch(
                next_cursor="v1",
                records=[
                    ExternalRecord(
                        external_id="slack:inc-771-thread",
                        title="Slack #inc-771-checkout-outage Thread",
                        filename="slack_inc_771_thread.md",
                        content=(
                            "# Slack #inc-771-checkout-outage\n"
                            "11:02 UTC - Trigger: Envoy circuit breaker tripped on checkout-upstream after deploy v4.9.\n"
                            "11:06 UTC - Escalation: SRE on-call paged payments-eng.\n"
                            "11:18 UTC - Resolution: Rolled back checkout-upstream to v4.8; 5xx cleared within 90s."
                        ),
                        doc_type="incident_thread",
                        source_version="ts-1731500",
                        updated_at="2026-11-13T11:20:00Z",
                        acl_visibility="workspace",
                        metadata={"source": "slack", "service": "checkout-api", "severity": "SEV-1", "owner": "sre-oncall", "doc_type": "incident_thread"},
                    ),
                    ExternalRecord(
                        external_id="slack:sec-bridge-private",
                        title="Slack #sec-warroom-09 Private Thread",
                        filename="slack_sec_warroom_09.md",
                        content=(
                            "# Slack #sec-warroom-09 (Private Incident Channel)\n"
                            "Token revocation sweep revoked 142 OAuth refresh grants after anomalous IP burst 198.51.100.44."
                        ),
                        doc_type="incident_thread",
                        source_version="ts-1731900",
                        updated_at="2026-11-13T16:00:00Z",
                        acl_visibility="restricted",
                        acl_allowed_users=["alice.sre@acme.io"],
                        acl_allowed_groups=["security-response"],
                        metadata={"source": "slack", "service": "auth-service", "severity": "SEV-1", "doc_type": "incident_thread"},
                    ),
                ],
            )
        return SyncBatch(next_cursor=stage, records=[])

    if provider == "jira":
        if stage == "initial":
            return SyncBatch(
                next_cursor="v1",
                records=[
                    ExternalRecord(
                        external_id="jira:INC-902",
                        title="Jira INC-902: Postgres Vacuum Freeze Blocker Postmortem",
                        filename="jira_inc_902_postmortem.md",
                        content=(
                            "# Jira INC-902 Postmortem\n"
                            "Severity: SEV-1 | Service: ledger-db\n"
                            "Root Cause: Long-running analytical query blocked autovacuum wraparound freeze for 4 hours, "
                            "causing transaction ID wraparound throttling (code PG-XID-902).\n"
                            "Action Item: Enforce idle_in_transaction_session_timeout = 60s."
                        ),
                        doc_type="postmortem",
                        source_version="jira-rev-3",
                        updated_at="2026-11-10T18:00:00Z",
                        acl_visibility="restricted",
                        acl_allowed_users=["db.admin@acme.io"],
                        acl_allowed_groups=["sre-oncall", "ledger-eng"],
                        metadata={"source": "jira", "service": "ledger-db", "severity": "SEV-1", "owner": "sre-oncall", "doc_type": "postmortem"},
                    ),
                ],
            )
        return SyncBatch(next_cursor=stage, records=[])

    if provider == "confluence":
        if stage == "initial":
            return SyncBatch(
                next_cursor="v1",
                records=[
                    ExternalRecord(
                        external_id="conf:page:88412",
                        title="Confluence SRE Runbook: Kafka Consumer Lag Recovery",
                        filename="confluence_kafka_lag_runbook.md",
                        content=(
                            "# Confluence Runbook: Kafka Consumer Lag Recovery\n"
                            "Space: SRE-RUNBOOKS\n"
                            "Procedure: Inspect consumer group offsets with kafka-consumer-groups --describe, scale workers "
                            "up to partition count (max 32), and pause non-critical backfill topics if lag > 50,000 messages."
                        ),
                        doc_type="runbook",
                        source_version="conf-v7",
                        updated_at="2026-11-11T09:15:00Z",
                        acl_visibility="workspace",
                        metadata={"source": "confluence", "service": "event-bus", "owner": "platform-eng", "doc_type": "runbook"},
                    ),
                ],
            )
        return SyncBatch(next_cursor=stage, records=[])

    if provider == "google_drive":
        if stage == "initial":
            return SyncBatch(
                next_cursor="v1",
                records=[
                    ExternalRecord(
                        external_id="gdrive:file:q4-finops-vendor",
                        title="Google Drive: Q4 Vendor Breach Compensation Terms",
                        filename="gdrive_q4_vendor_terms.md",
                        content=(
                            "# Confidential Vendor SLA Compensation Terms\n"
                            "Folder: Executive Incident Reviews\n"
                            "Credit Cap: Cloud SLA credit cap negotiated at 18% of monthly commit under Contract Clause 9.4."
                        ),
                        doc_type="executive_brief",
                        source_version="gd-rev-2",
                        updated_at="2026-11-15T07:00:00Z",
                        acl_visibility="restricted",
                        acl_allowed_users=["vp.eng@acme.io"],
                        acl_allowed_groups=["exec-incident-review"],
                        metadata={"source": "google_drive", "severity": "SEV-2", "owner": "vp.eng@acme.io", "doc_type": "executive_brief"},
                    ),
                ],
            )
        return SyncBatch(next_cursor=stage, records=[])

    return SyncBatch(next_cursor=stage, records=[])
