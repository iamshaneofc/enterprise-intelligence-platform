"""Phase 5 Ops Observability, Cost Budgets & Public Pricing Routes."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user, require_workspace_admin, verify_workspace_access
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.services.ops_observability import PRICING_CATALOG, ops_observability_service

router = APIRouter(tags=["Phase 5 Ops & Packaging"])


class BudgetUpdateRequest(BaseModel):
    monthly_token_limit: Optional[int] = Field(default=None, ge=1000)
    monthly_cost_limit_usd: Optional[float] = Field(default=None, ge=0.01)
    alert_threshold_pct: Optional[int] = Field(default=None, ge=1, le=100)
    p95_latency_threshold_ms: Optional[int] = Field(default=None, ge=50)
    max_error_rate: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    simulated_tokens_used: Optional[int] = Field(default=None, ge=0)
    simulated_cost_usd: Optional[float] = Field(default=None, ge=0.0)
    simulated_p95_latency_ms: Optional[int] = Field(default=None, ge=0)


@router.get("/workspaces/{workspace_id}/ops/observability")
def get_workspace_ops_observability(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return ops_observability_service.evaluate_workspace_observability(workspace_id, db)


@router.put("/workspaces/{workspace_id}/ops/budget")
def update_workspace_budget(
    workspace_id: str,
    req: BudgetUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_workspace_admin(workspace_id, current_user, db)
    ops_observability_service.update_budget(
        workspace_id=workspace_id,
        user=current_user,
        db=db,
        **req.model_dump(),
    )
    return ops_observability_service.evaluate_workspace_observability(workspace_id, db)


@router.get("/public/pricing")
def get_public_pricing_catalog():
    """Return honest packaging tiers, pilot offer, and feature readiness matrix."""
    return PRICING_CATALOG
