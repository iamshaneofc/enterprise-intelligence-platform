"""Phase 5 Ops Observability: Per-Tenant Cost Budgets, SLO Latency, Quality & Alert Thresholds."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.feedback import AnswerFeedback
from backend.app.models.llm_log import LLMLog
from backend.app.models.phase5 import TenantBudget
from backend.app.models.user import User
from backend.app.services.audit_service import record_audit_event


def _percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(float(ordered[idx]), 2)


PRICING_CATALOG: Dict[str, Any] = {
    "positioning": "Engineering Incident Intelligence for teams of 50-500 engineers",
    "pilot_offer": {
        "name": "6-10 Week Engineering Pilot",
        "duration": "6-10 weeks",
        "sources_included": "1-2 live sources (GitHub + Slack or Jira/Confluence)",
        "deliverables": [
            "Pre-retrieval ACL parity audit against source permissions",
            "Customer-corpus golden evaluation baseline (Recall@5, MRR, Abstention)",
            "Executive Brief + War Room + Action Tracker onboarding",
        ],
    },
    "tiers": [
        {
            "id": "local_demo",
            "name": "Local Sandbox / OSS",
            "price_label": "$0",
            "seats": "Single local node",
            "sources": "File upload + Mock connectors",
            "highlights": [
                "Offline FakeLLM + FakeEmbeddings + local lexical reranker",
                "Visual Intelligence + Signature Incident Studio",
                "150-q CI regression eval harness & DLP masking",
            ],
            "status_note": "Verified locally in current build",
        },
        {
            "id": "team_pilot",
            "name": "Team Growth",
            "price_label": "Target Pilot / Contact",
            "seats": "Up to 100 engineers",
            "sources": "Up to 3 connectors (GitHub, Slack, Jira/Confluence)",
            "highlights": [
                "Live LLM + pgvector embeddings (configurable keys)",
                "Pre-retrieval per-document ACLs + Audit Log + Verified Answers",
                "Per-tenant cost budgets, Slack surface & Public API keys",
            ],
            "status_note": "Connectors & Slack run in mock/flagged mode until OAuth keys added",
        },
        {
            "id": "enterprise_vpc",
            "name": "Enterprise VPC",
            "price_label": "Custom Annual",
            "seats": "100-500+ engineers",
            "sources": "All 5 connectors + OIDC SSO + MCP",
            "highlights": [
                "Dedicated VPC / BYOC Terraform stack + data residency controls",
                "OIDC SSO group-to-ACL mapping + SCIM roadmap",
                "Retention/DLP policies, tenant export/wipe & SOC 2 control pack",
            ],
            "status_note": "Terraform IaC plan-ready; OIDC/SCIM require IdP config",
        },
    ],
    "feature_matrix": [
        {"feature": "Grounded RAG + Abstention Gate + Citations", "status": "implemented"},
        {"feature": "Visual Intelligence (12 views) & 8 Signature Workflows", "status": "implemented"},
        {"feature": "Pre-Retrieval Per-Doc ACLs + Audit Log", "status": "implemented"},
        {"feature": "Async Ingestion Queue, DLQ, DLP Masking & Retention", "status": "implemented"},
        {"feature": "Connectors (GitHub, Slack, Jira, Confluence, Drive)", "status": "flagged_mock_verified"},
        {"feature": "OIDC SSO & Malware Scan Hook", "status": "flagged_off_default"},
        {"feature": "SCIM 2.0 Automated Sync", "status": "design_spec_only"},
        {"feature": "Live Cloud Managed Hosting (Terraform / TLS)", "status": "iac_ready_unfunded"},
    ],
}


class OpsObservabilityService:
    """Computes tenant token/cost consumption, latency percentiles, quality rates, and alert evaluations."""

    def get_or_create_budget(self, workspace_id: str, db: Session) -> TenantBudget:
        row = db.query(TenantBudget).filter(TenantBudget.workspace_id == workspace_id).first()
        if not row:
            row = TenantBudget(
                workspace_id=workspace_id,
                monthly_token_limit=int(getattr(settings, "DEFAULT_MONTHLY_TOKEN_BUDGET", 500000)),
                monthly_cost_limit_usd=float(getattr(settings, "DEFAULT_MONTHLY_COST_BUDGET_USD", 50.0)),
                alert_threshold_pct=80,
                p95_latency_threshold_ms=int(getattr(settings, "SLO_P95_LATENCY_MS", 800)),
                max_error_rate=0.05,
            )
            db.add(row)
            db.commit()
            db.refresh(row)
        return row

    def update_budget(
        self,
        *,
        workspace_id: str,
        user: User,
        db: Session,
        monthly_token_limit: Optional[int] = None,
        monthly_cost_limit_usd: Optional[float] = None,
        alert_threshold_pct: Optional[int] = None,
        p95_latency_threshold_ms: Optional[int] = None,
        max_error_rate: Optional[float] = None,
        simulated_tokens_used: Optional[int] = None,
        simulated_cost_usd: Optional[float] = None,
        simulated_p95_latency_ms: Optional[int] = None,
    ) -> TenantBudget:
        row = self.get_or_create_budget(workspace_id, db)
        if monthly_token_limit is not None:
            row.monthly_token_limit = max(1000, monthly_token_limit)
        if monthly_cost_limit_usd is not None:
            row.monthly_cost_limit_usd = max(0.01, monthly_cost_limit_usd)
        if alert_threshold_pct is not None:
            row.alert_threshold_pct = max(1, min(100, alert_threshold_pct))
        if p95_latency_threshold_ms is not None:
            row.p95_latency_threshold_ms = max(50, p95_latency_threshold_ms)
        if max_error_rate is not None:
            row.max_error_rate = max(0.0, min(1.0, max_error_rate))
        if simulated_tokens_used is not None:
            row.simulated_tokens_used = max(0, simulated_tokens_used)
        if simulated_cost_usd is not None:
            row.simulated_cost_usd = max(0.0, simulated_cost_usd)
        if simulated_p95_latency_ms is not None:
            row.simulated_p95_latency_ms = max(0, simulated_p95_latency_ms)

        db.commit()
        db.refresh(row)
        record_audit_event(
            db,
            workspace_id=workspace_id,
            user_id=user.id,
            user_email=user.email,
            action="ops_budget_updated",
            metadata={"monthly_cost_limit_usd": row.monthly_cost_limit_usd, "alert_threshold_pct": row.alert_threshold_pct},
        )
        return row

    def evaluate_workspace_observability(self, workspace_id: str, db: Session) -> Dict[str, Any]:
        budget = self.get_or_create_budget(workspace_id, db)
        logs = db.query(LLMLog).filter(LLMLog.workspace_id == workspace_id).all()

        real_tokens = sum(int(l.total_tokens or 0) for l in logs)
        real_cost = sum(float(l.estimated_cost or 0.0) for l in logs)
        latencies = [float(l.latency_ms or 0.0) for l in logs]
        errors = sum(1 for l in logs if str(l.status or "").lower() != "success")

        total_tokens = real_tokens + int(budget.simulated_tokens_used or 0)
        total_cost = round(real_cost + float(budget.simulated_cost_usd or 0.0), 4)
        p50_ms = _percentile(latencies, 50)
        p95_ms = max(_percentile(latencies, 95), float(budget.simulated_p95_latency_ms or 0))
        error_rate = round(errors / max(len(logs), 1), 4) if logs else 0.0

        fb_rows = db.query(AnswerFeedback).filter(AnswerFeedback.workspace_id == workspace_id).all()
        not_helpful = sum(1 for f in fb_rows if f.rating == "not_helpful")
        not_helpful_rate = round(not_helpful / max(len(fb_rows), 1), 4) if fb_rows else 0.0

        cost_pct = round((total_cost / max(budget.monthly_cost_limit_usd, 0.01)) * 100.0, 1)
        token_pct = round((total_tokens / max(budget.monthly_token_limit, 1)) * 100.0, 1)

        alerts: List[Dict[str, Any]] = []
        if cost_pct >= 100.0 or token_pct >= 100.0:
            alerts.append(
                {
                    "rule": "budget_exceeded",
                    "severity": "critical",
                    "message": f"Tenant monthly budget exceeded (cost {cost_pct}%, tokens {token_pct}%).",
                }
            )
        elif cost_pct >= budget.alert_threshold_pct or token_pct >= budget.alert_threshold_pct:
            alerts.append(
                {
                    "rule": "budget_warning",
                    "severity": "warning",
                    "message": f"Tenant approaching budget alert threshold ({budget.alert_threshold_pct}%): cost {cost_pct}%, tokens {token_pct}%.",
                }
            )
        if p95_ms > budget.p95_latency_threshold_ms:
            alerts.append(
                {
                    "rule": "latency_slo_breach",
                    "severity": "high",
                    "message": f"p95 latency {p95_ms}ms exceeded SLO threshold {budget.p95_latency_threshold_ms}ms.",
                }
            )
        if logs and error_rate > budget.max_error_rate:
            alerts.append(
                {
                    "rule": "error_budget_burn",
                    "severity": "high",
                    "message": f"LLM/pipeline error rate {error_rate:.2%} > max {budget.max_error_rate:.2%}.",
                }
            )
        if fb_rows and not_helpful_rate > 0.3:
            alerts.append(
                {
                    "rule": "quality_feedback_degradation",
                    "severity": "warning",
                    "message": f"Negative answer feedback rate reached {not_helpful_rate:.1%} ({not_helpful}/{len(fb_rows)}).",
                }
            )

        return {
            "workspace_id": workspace_id,
            "usage": {
                "total_requests": len(logs),
                "total_tokens": total_tokens,
                "estimated_cost_usd": total_cost,
                "p50_latency_ms": p50_ms,
                "p95_latency_ms": p95_ms,
                "error_rate": error_rate,
                "not_helpful_feedback_rate": not_helpful_rate,
            },
            "budget": {
                "monthly_token_limit": budget.monthly_token_limit,
                "monthly_cost_limit_usd": budget.monthly_cost_limit_usd,
                "alert_threshold_pct": budget.alert_threshold_pct,
                "p95_latency_threshold_ms": budget.p95_latency_threshold_ms,
                "max_error_rate": budget.max_error_rate,
                "cost_utilization_pct": cost_pct,
                "token_utilization_pct": token_pct,
            },
            "alerts": alerts,
        }


ops_observability_service = OpsObservabilityService()
