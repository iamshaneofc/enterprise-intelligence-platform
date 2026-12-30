"""Phase 2 Admin Console, Enterprise Connectors, OAuth Sync & Security Audit Log endpoints."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user, verify_workspace_access
from backend.app.connectors.base import ConnectorDisabledError
from backend.app.connectors.sync_service import connector_sync_service
from backend.app.core.config import settings
from backend.app.db.session import get_db
from backend.app.models.audit import AuditLog
from backend.app.models.connector import ConnectorSyncRun
from backend.app.models.user import User
from backend.app.models.workspace import WorkspaceMember
from backend.app.services.audit_service import record_audit_event

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["Connectors & Admin"])


class OAuthStartRequest(BaseModel):
    config_json: Dict[str, Any] = Field(default_factory=dict)
    redirect_uri: Optional[str] = None


class OAuthCallbackRequest(BaseModel):
    code: str = Field(..., min_length=1)
    state: str = Field(..., min_length=1)


class SyncTriggerRequest(BaseModel):
    simulate_rate_limit: bool = False


class UpdateUserACLGroupsRequest(BaseModel):
    acl_groups: List[str] = Field(default_factory=list)


def _require_workspace_admin(workspace_id: str, user: User, db: Session):
    ws = verify_workspace_access(workspace_id, user, db)
    if user.role == "admin" or ws.owner_id == user.id:
        return ws
    membership = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user.id)
        .first()
    )
    if membership and membership.role == "admin":
        return ws
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Workspace admin privileges required",
    )


@router.get("/connectors")
def list_connectors(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List the 5 supported connectors, feature flags, OAuth connection state, and sync status."""
    verify_workspace_access(workspace_id, current_user, db)
    return {
        "workspace_id": workspace_id,
        "allow_admin_acl_bypass": bool(getattr(settings, "ALLOW_ADMIN_ACL_BYPASS", False)),
        "connectors": connector_sync_service.list_catalog_and_connections(workspace_id, db),
    }


@router.post("/connectors/{provider}/oauth/start")
def start_connector_oauth(
    workspace_id: str,
    provider: str,
    req: OAuthStartRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Initiate OAuth connect flow for a feature-enabled connector."""
    _require_workspace_admin(workspace_id, current_user, db)
    try:
        return connector_sync_service.start_oauth(
            workspace_id=workspace_id,
            provider=provider,
            user=current_user,
            config_json=req.config_json,
            redirect_uri=req.redirect_uri,
            db=db,
        )
    except ConnectorDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.message)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/connectors/{provider}/oauth/callback")
def complete_connector_oauth(
    workspace_id: str,
    provider: str,
    req: OAuthCallbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Complete OAuth callback and persist encrypted-at-rest credentials."""
    _require_workspace_admin(workspace_id, current_user, db)
    try:
        conn = connector_sync_service.complete_oauth(
            workspace_id=workspace_id,
            provider=provider,
            code=req.code,
            state=req.state,
            user=current_user,
            db=db,
        )
        return {
            "connection_id": conn.id,
            "provider": conn.provider,
            "status": conn.status,
            "auth_mode": conn.auth_mode,
            "has_credentials": bool(conn.encrypted_credentials),
        }
    except ConnectorDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.message)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/connectors/{provider}/sync")
def trigger_connector_sync(
    workspace_id: str,
    provider: str,
    req: Optional[SyncTriggerRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Run incremental cursor sync with idempotent upserts, ACL mirroring, deletions, and backoff."""
    _require_workspace_admin(workspace_id, current_user, db)
    try:
        run = connector_sync_service.run_sync(
            workspace_id=workspace_id,
            provider=provider,
            user=current_user,
            db=db,
            simulate_rate_limit=bool(req and req.simulate_rate_limit),
        )
        return {
            "sync_run_id": run.id,
            "provider": run.provider,
            "status": run.status,
            "cursor_before": run.cursor_before,
            "cursor_after": run.cursor_after,
            "items_fetched": run.items_fetched,
            "items_upserted": run.items_upserted,
            "items_deleted": run.items_deleted,
            "acl_updates": run.acl_updates,
            "retries_attempted": run.retries_attempted,
            "error_message": run.error_message,
        }
    except ConnectorDisabledError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=exc.message)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.get("/connectors/sync-runs")
def list_sync_runs(
    workspace_id: str,
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Return recent connector sync execution ledger for sync health monitoring."""
    verify_workspace_access(workspace_id, current_user, db)
    runs = (
        db.query(ConnectorSyncRun)
        .filter(ConnectorSyncRun.workspace_id == workspace_id)
        .order_by(ConnectorSyncRun.started_at.desc())
        .limit(limit)
        .all()
    )
    return {
        "sync_runs": [
            {
                "id": r.id,
                "connection_id": r.connection_id,
                "provider": r.provider,
                "status": r.status,
                "cursor_before": r.cursor_before,
                "cursor_after": r.cursor_after,
                "items_fetched": r.items_fetched,
                "items_upserted": r.items_upserted,
                "items_deleted": r.items_deleted,
                "acl_updates": r.acl_updates,
                "retries_attempted": r.retries_attempted,
                "error_message": r.error_message,
                "started_at": r.started_at.isoformat() if r.started_at else None,
                "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            }
            for r in runs
        ]
    }


@router.get("/admin/users")
def list_workspace_users(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List workspace members and their mapped ACL groups for the Admin Console."""
    _require_workspace_admin(workspace_id, current_user, db)
    members = db.query(WorkspaceMember).filter(WorkspaceMember.workspace_id == workspace_id).all()
    member_roles = {m.user_id: m.role for m in members}
    users = db.query(User).filter(User.id.in_(list(member_roles.keys()))).all() if member_roles else []
    return {
        "allow_admin_acl_bypass": bool(getattr(settings, "ALLOW_ADMIN_ACL_BYPASS", False)),
        "oidc_enabled": bool(getattr(settings, "OIDC_ENABLED", False)),
        "users": [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role,
                "workspace_role": member_roles.get(u.id, "member"),
                "is_active": u.is_active,
                "acl_groups": list(u.acl_groups or []),
                "auth_provider": getattr(u, "auth_provider", "local"),
            }
            for u in users
        ],
    }


@router.put("/admin/users/{target_user_id}/acl-groups")
def update_user_acl_groups(
    workspace_id: str,
    target_user_id: str,
    req: UpdateUserACLGroupsRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Update a workspace user's ACL group memberships."""
    _require_workspace_admin(workspace_id, current_user, db)
    member = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == target_user_id)
        .first()
    )
    target = db.query(User).filter(User.id == target_user_id).first()
    if not member or not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace user not found")

    normalized = sorted({g.strip().lower() for g in req.acl_groups if g and g.strip()})
    target.acl_groups = normalized
    db.commit()
    db.refresh(target)

    record_audit_event(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action="acl_group_update",
        metadata={"target_user_id": target.id, "target_email": target.email, "acl_groups": normalized},
    )
    return {"id": target.id, "email": target.email, "acl_groups": target.acl_groups}


@router.get("/admin/audit-logs")
def list_audit_logs(
    workspace_id: str,
    action: Optional[str] = Query(default=None),
    user_email: Optional[str] = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Query searchable security & RAG access audit logs."""
    _require_workspace_admin(workspace_id, current_user, db)
    q = db.query(AuditLog).filter(AuditLog.workspace_id == workspace_id)
    if action:
        q = q.filter(AuditLog.action == action)
    if user_email:
        q = q.filter(AuditLog.user_email.ilike(f"%{user_email.strip()}%"))
    rows = q.order_by(AuditLog.created_at.desc()).limit(limit).all()
    return {
        "total": len(rows),
        "audit_logs": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "user_email": r.user_email,
                "action": r.action,
                "query_text": r.query_text,
                "accessed_document_ids": list(r.accessed_document_ids or []),
                "denied_document_ids": list(r.denied_document_ids or []),
                "admin_acl_bypass": bool(r.admin_acl_bypass),
                "metadata": r.metadata_json or {},
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ],
    }


@router.get("/admin/audit-logs/export")
def export_audit_logs_jsonl(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Export workspace security audit log as JSONL for SIEM / compliance ingestion."""
    _require_workspace_admin(workspace_id, current_user, db)
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.workspace_id == workspace_id)
        .order_by(AuditLog.created_at.desc())
        .limit(1000)
        .all()
    )
    lines = [
        json.dumps(
            {
                "id": r.id,
                "workspace_id": r.workspace_id,
                "user_id": r.user_id,
                "user_email": r.user_email,
                "action": r.action,
                "query_text": r.query_text,
                "accessed_document_ids": list(r.accessed_document_ids or []),
                "denied_document_ids": list(r.denied_document_ids or []),
                "admin_acl_bypass": bool(r.admin_acl_bypass),
                "metadata": r.metadata_json or {},
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
        )
        for r in rows
    ]
    return PlainTextResponse(
        content="\n".join(lines),
        media_type="application/x-ndjson",
        headers={"Content-Disposition": 'attachment; filename="eip_audit_logs.jsonl"'},
    )
