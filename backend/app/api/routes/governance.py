"""Phase 3 Ingestion Queue/DLQ, DLP, Freshness Ownership, Retention, Residency & Tenant Governance endpoints."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user, require_workspace_admin, verify_workspace_access
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.security.acl import build_acl_context
from backend.app.security.dlp import scan_and_mask_text
from backend.app.services.governance_service import governance_service
from backend.app.services.ingestion_queue import ingestion_queue_service

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Ingestion Scale & Governance"])


class QueuedDocItem(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content: str = ""
    max_attempts: Optional[int] = Field(default=None, ge=1, le=10)
    fail_until_attempt: int = Field(default=0, ge=0, le=10)
    always_fail: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)


class EnqueueIngestionBatchRequest(BaseModel):
    run_type: str = Field(default="async_batch", max_length=64)
    process_immediately: bool = True
    items: List[QueuedDocItem] = Field(..., min_length=1, max_length=100)


class RetryJobRequest(BaseModel):
    clear_simulated_failure: bool = True
    override_content: Optional[str] = None


class GovernancePolicyUpdateRequest(BaseModel):
    retention_days: Optional[int] = Field(default=None, ge=1, le=3650)
    data_residency: Optional[str] = None
    freshness_sla_days: Optional[int] = Field(default=None, ge=1, le=1825)
    dlp_enabled: Optional[bool] = None


class RetentionEnforceRequest(BaseModel):
    dry_run: bool = False


class FreshnessAcknowledgeRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=500)


class DLPScanPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1)
    mask_all_emails: bool = False


class TenantDeleteRequest(BaseModel):
    confirm_workspace_slug: str = Field(..., min_length=1)


# ── Async Ingestion Queue, DLQ & Manifests ───────────────────────────────────


@router.post("/ingestion/jobs", status_code=status.HTTP_201_CREATED)
def enqueue_ingestion_batch(
    workspace_id: str,
    req: EnqueueIngestionBatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return ingestion_queue_service.enqueue_batch(
        workspace_id=workspace_id,
        user=current_user,
        items=[it.model_dump() for it in req.items],
        db=db,
        run_type=req.run_type,
        process_immediately=req.process_immediately,
    )


@router.get("/ingestion/jobs")
def list_ingestion_jobs(
    workspace_id: str,
    status_filter: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    jobs = ingestion_queue_service.list_jobs(workspace_id, db, status_filter=status_filter)
    return {
        "jobs": jobs,
        "counts": {
            "total": len(jobs),
            "completed": sum(1 for j in jobs if j["status"] == "completed"),
            "dead_letter": sum(1 for j in jobs if j["status"] == "dead_letter"),
            "retrying": sum(1 for j in jobs if j["status"] == "retrying"),
            "queued": sum(1 for j in jobs if j["status"] == "queued"),
        },
    }


@router.post("/ingestion/jobs/{job_id}/retry")
def retry_ingestion_job(
    workspace_id: str,
    job_id: str,
    req: Optional[RetryJobRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    try:
        return ingestion_queue_service.retry_dead_letter_job(
            workspace_id=workspace_id,
            job_id=job_id,
            user=current_user,
            db=db,
            clear_simulated_failure=req.clear_simulated_failure if req else True,
            override_content=req.override_content if req else None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/ingestion/manifests")
def list_ingestion_manifests(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return {"manifests": ingestion_queue_service.list_manifests(workspace_id, db)}


# ── DLP Preview, Freshness Ownership & Governance Policies ───────────────────


@router.post("/governance/dlp/preview")
def preview_dlp_masking(
    workspace_id: str,
    req: DLPScanPreviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    res = scan_and_mask_text(req.text, mask_all_emails=req.mask_all_emails)
    return {
        "sanitized_text": res.sanitized_text,
        "findings_count": res.findings_count,
        "redacted_types": res.redacted_types,
        "counts_by_type": res.counts_by_type,
    }


@router.get("/governance/freshness")
def get_freshness_report(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = verify_workspace_access(workspace_id, current_user, db)
    return governance_service.compute_freshness_report(
        workspace=ws,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/governance/freshness/{document_id}/acknowledge")
def acknowledge_document_freshness(
    workspace_id: str,
    document_id: str,
    req: Optional[FreshnessAcknowledgeRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    try:
        return governance_service.acknowledge_freshness(
            workspace_id=workspace_id,
            document_id=document_id,
            user=current_user,
            notes=req.notes if req else None,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))


@router.get("/governance/policies")
def get_governance_policies(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = verify_workspace_access(workspace_id, current_user, db)
    return governance_service.get_policies(ws)


@router.put("/governance/policies")
def update_governance_policies(
    workspace_id: str,
    req: GovernancePolicyUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = require_workspace_admin(workspace_id, current_user, db)
    try:
        return governance_service.update_policies(
            workspace=ws,
            user=current_user,
            db=db,
            retention_days=req.retention_days,
            data_residency=req.data_residency,
            freshness_sla_days=req.freshness_sla_days,
            dlp_enabled=req.dlp_enabled,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/governance/retention/enforce")
def enforce_retention_policy(
    workspace_id: str,
    req: Optional[RetentionEnforceRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = require_workspace_admin(workspace_id, current_user, db)
    return governance_service.enforce_retention(
        workspace=ws,
        user=current_user,
        db=db,
        dry_run=bool(req and req.dry_run),
    )


@router.get("/governance/tenant/export")
def export_tenant_data(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = require_workspace_access_for_export(workspace_id, current_user, db)
    return governance_service.export_tenant_data(
        workspace=ws,
        user=current_user,
        user_acl=build_acl_context(current_user),
        db=db,
    )


def require_workspace_access_for_export(workspace_id: str, user: User, db: Session):
    return require_workspace_admin(workspace_id, user, db)


@router.post("/governance/tenant/delete")
def delete_tenant_data(
    workspace_id: str,
    req: TenantDeleteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = require_workspace_admin(workspace_id, current_user, db)
    try:
        return governance_service.delete_tenant_data(
            workspace=ws,
            user=current_user,
            confirm_slug=req.confirm_workspace_slug,
            db=db,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
