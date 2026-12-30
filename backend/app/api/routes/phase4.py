"""Phase 4 routes: Visual Completion, Signature Workflows, Verified Answers, Slack App & Public API."""
from __future__ import annotations

import hashlib
import re
import secrets
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.api.dependencies import get_current_user, require_workspace_admin, verify_workspace_access
from backend.app.core.config import settings
from backend.app.db.session import get_db
from backend.app.models.phase4 import ExecutiveBriefShare, VerifiedAnswer, WorkspaceAPIKey
from backend.app.models.user import User
from backend.app.security.acl import UserACLContext, build_acl_context
from backend.app.services.audit_service import record_audit_event
from backend.app.services.rag_service import rag_service
from backend.app.services.signature_service import signature_service
from backend.app.services.visual_analytics_service import visual_analytics_service

router = APIRouter(tags=["Phase 4 Visuals, Signatures & Surfaces"])

_PUBLIC_RATE_WINDOWS: Dict[str, List[float]] = defaultdict(list)


def _check_api_key(x_api_key: Optional[str], db: Session) -> tuple[WorkspaceAPIKey, UserACLContext]:
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header",
        )
    key_hash = hashlib.sha256(x_api_key.encode("utf-8")).hexdigest()
    key_row = (
        db.query(WorkspaceAPIKey)
        .filter(WorkspaceAPIKey.key_hash == key_hash, WorkspaceAPIKey.is_active == True)  # noqa: E712
        .first()
    )
    if not key_row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or revoked API key")

    now_ts = time.time()
    recent = [t for t in _PUBLIC_RATE_WINDOWS[key_row.id] if now_ts - t < 60.0]
    if len(recent) >= max(1, int(key_row.rate_limit_per_min or settings.PUBLIC_API_RATE_LIMIT_PER_MIN)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Public API key rate limit exceeded",
        )
    recent.append(now_ts)
    _PUBLIC_RATE_WINDOWS[key_row.id] = recent
    key_row.last_used_at = datetime.now(timezone.utc)
    db.commit()

    owner = db.query(User).filter(User.id == key_row.user_id).first()
    groups = set(key_row.acl_groups or (owner.acl_groups if owner else []) or [])
    ctx = UserACLContext(
        user_id=key_row.user_id,
        email=owner.email if owner else key_row.name,
        role=owner.role if owner else "engineer",
        acl_groups={str(g).lower() for g in groups},
        allow_admin_bypass=False,
    )
    return key_row, ctx


# ── Schemas ──────────────────────────────────────────────────────────────────


class ActionUpdateRequest(BaseModel):
    status: str = Field(..., pattern="^(open|in_progress|done)$")
    owner: Optional[str] = None


class ComparisonMatrixRequest(BaseModel):
    document_ids: List[str] = Field(default_factory=list)
    questions: List[str] = Field(..., min_length=1)
    export_format: Optional[str] = Field(default=None, pattern="^(csv|markdown)$")


class WarRoomRequest(BaseModel):
    incident_query: str = Field(..., min_length=1)
    service: Optional[str] = None


class ChangeRiskRequest(BaseModel):
    change_title: str = Field(..., min_length=1)
    diff_text: str = ""
    touched_files: List[str] = Field(default_factory=list)
    service: Optional[str] = None


class PreMortemRequest(BaseModel):
    launch_description: str = Field(..., min_length=1)
    service: Optional[str] = None


class ImpactTranslatorRequest(BaseModel):
    incident_query: str = Field(..., min_length=1)
    audience: str = Field(default="customer")


class CostEstimateRequest(BaseModel):
    service: str = Field(..., min_length=1)
    duration_minutes: int = Field(..., ge=1, le=43200)


class VerifiedAnswerCreateRequest(BaseModel):
    question_pattern: str = Field(..., min_length=3, max_length=500)
    answer_text: str = Field(..., min_length=5)
    citations: List[Dict[str, Any]] = Field(default_factory=list)
    ttl_days: int = Field(default=90, ge=1, le=1095)


class APIKeyCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=128)
    acl_groups: List[str] = Field(default_factory=list)
    rate_limit_per_min: int = Field(default=30, ge=1, le=1000)


class SlackCommandRequest(BaseModel):
    workspace_id: str
    slack_user_id: str
    channel_id: str = "C_INCIDENTS"
    text: str = Field(..., min_length=1)


class PublicQueryRequest(BaseModel):
    query: str = Field(..., min_length=1)
    top_k: int = Field(default=5, ge=1, le=20)


# ── Workspace Visual Completion ──────────────────────────────────────────────


@router.get("/workspaces/{workspace_id}/visuals/risk-heatmap")
def get_risk_heatmap(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return visual_analytics_service.service_risk_heatmap(
        workspace_id=workspace_id,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.get("/workspaces/{workspace_id}/visuals/recurrence-radar")
def get_recurrence_radar(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return visual_analytics_service.recurrence_radar(
        workspace_id=workspace_id,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.get("/workspaces/{workspace_id}/visuals/actions")
def list_actions(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return visual_analytics_service.sync_and_list_actions(
        workspace_id=workspace_id,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.patch("/workspaces/{workspace_id}/visuals/actions/{action_id}")
def update_action(
    workspace_id: str,
    action_id: str,
    req: ActionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    try:
        return visual_analytics_service.update_action_status(
            workspace_id=workspace_id,
            action_id=action_id,
            status_val=req.status,
            owner=req.owner,
            user_acl=build_acl_context(current_user),
            db=db,
        )
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


@router.post("/workspaces/{workspace_id}/visuals/comparison-matrix")
def build_comparison_matrix(
    workspace_id: str,
    req: ComparisonMatrixRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    matrix = visual_analytics_service.comparison_matrix(
        workspace_id=workspace_id,
        document_ids=req.document_ids,
        questions=req.questions,
        user_acl=build_acl_context(current_user),
        db=db,
    )
    if req.export_format:
        matrix["exported_text"] = visual_analytics_service.export_matrix(matrix, req.export_format)
    return matrix


@router.get("/workspaces/{workspace_id}/visuals/executive-brief")
def get_executive_brief(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = verify_workspace_access(workspace_id, current_user, db)
    return visual_analytics_service.executive_brief(
        workspace=ws,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/workspaces/{workspace_id}/visuals/executive-brief/share")
def share_executive_brief(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ws = verify_workspace_access(workspace_id, current_user, db)
    return visual_analytics_service.create_brief_share(
        workspace=ws,
        user=current_user,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.get("/public/briefs/{share_token}")
def get_shared_executive_brief(share_token: str, db: Session = Depends(get_db)):
    row = db.query(ExecutiveBriefShare).filter(ExecutiveBriefShare.share_token == share_token).first()
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared executive brief not found")
    return {
        "title": row.title,
        "created_by": row.created_by,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "brief": row.brief_json,
    }


# ── Workspace Signature Workflows ────────────────────────────────────────────


@router.get("/workspaces/{workspace_id}/signature/replay")
def get_incident_replay(
    workspace_id: str,
    document_id: Optional[str] = Query(default=None),
    query: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.incident_replay(
        workspace_id=workspace_id,
        document_id=document_id,
        query=query,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/workspaces/{workspace_id}/signature/war-room")
def run_war_room(
    workspace_id: str,
    req: WarRoomRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.war_room_brief(
        workspace_id=workspace_id,
        incident_query=req.incident_query,
        service=req.service,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/workspaces/{workspace_id}/signature/change-risk")
def run_change_risk(
    workspace_id: str,
    req: ChangeRiskRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.change_risk_radar(
        workspace_id=workspace_id,
        change_title=req.change_title,
        diff_text=req.diff_text,
        touched_files=req.touched_files,
        service=req.service,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/workspaces/{workspace_id}/signature/pre-mortem")
def run_pre_mortem(
    workspace_id: str,
    req: PreMortemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.pre_mortem_generator(
        workspace_id=workspace_id,
        launch_description=req.launch_description,
        service=req.service,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.get("/workspaces/{workspace_id}/signature/decisions")
def get_decision_ledger(
    workspace_id: str,
    query: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.decision_ledger(
        workspace_id=workspace_id,
        query=query,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/workspaces/{workspace_id}/signature/impact-translator")
def translate_customer_impact(
    workspace_id: str,
    req: ImpactTranslatorRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.customer_impact_translator(
        workspace_id=workspace_id,
        incident_query=req.incident_query,
        audience=req.audience,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.post("/workspaces/{workspace_id}/signature/cost-estimator")
def estimate_downtime_cost(
    workspace_id: str,
    req: CostEstimateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.downtime_cost_estimator(
        workspace_id=workspace_id,
        service=req.service,
        duration_minutes=req.duration_minutes,
        user_acl=build_acl_context(current_user),
        db=db,
    )


@router.get("/workspaces/{workspace_id}/signature/experts")
def find_experts(
    workspace_id: str,
    query: str = Query(default="incident mitigation"),
    service: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    return signature_service.expert_finder(
        workspace_id=workspace_id,
        query=query,
        service=service,
        user_acl=build_acl_context(current_user),
        db=db,
    )


# ── Verified Answers (Human-Approved Pinned Knowledge) ───────────────────────


@router.post("/workspaces/{workspace_id}/verified-answers", status_code=status.HTTP_201_CREATED)
def create_verified_answer(
    workspace_id: str,
    req: VerifiedAnswerCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_workspace_admin(workspace_id, current_user, db)
    norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", req.question_pattern.lower())).strip()
    va = VerifiedAnswer(
        workspace_id=workspace_id,
        question_pattern=req.question_pattern,
        normalized_question=norm,
        answer_text=req.answer_text,
        citations_json=req.citations,
        approved_by=current_user.email,
        expires_at=datetime.now(timezone.utc) + timedelta(days=req.ttl_days),
        is_active=True,
    )
    db.add(va)
    db.commit()
    db.refresh(va)
    record_audit_event(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action="verified_answer_created",
        query_text=req.question_pattern,
        accessed_document_ids=[c.get("document_id") for c in req.citations if isinstance(c, dict) and c.get("document_id")],
    )
    return {
        "id": va.id,
        "question_pattern": va.question_pattern,
        "answer_text": va.answer_text,
        "approved_by": va.approved_by,
        "approved_at": va.approved_at.isoformat(),
        "expires_at": va.expires_at.isoformat() if va.expires_at else None,
    }


@router.get("/workspaces/{workspace_id}/verified-answers")
def list_verified_answers(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    verify_workspace_access(workspace_id, current_user, db)
    rows = (
        db.query(VerifiedAnswer)
        .filter(VerifiedAnswer.workspace_id == workspace_id, VerifiedAnswer.is_active == True)  # noqa: E712
        .order_by(VerifiedAnswer.approved_at.desc())
        .all()
    )
    return {
        "verified_answers": [
            {
                "id": r.id,
                "question_pattern": r.question_pattern,
                "answer_text": r.answer_text,
                "citations": r.citations_json,
                "approved_by": r.approved_by,
                "approved_at": r.approved_at.isoformat() if r.approved_at else None,
                "expires_at": r.expires_at.isoformat() if r.expires_at else None,
            }
            for r in rows
        ]
    }


# ── Surfaces: Slack App (Mock, Flagged OFF Default) & Public API Keys ────────


@router.post("/slack/events")
def handle_slack_surface_event(req: SlackCommandRequest, db: Session = Depends(get_db)):
    """Mock/fixture Slack channel QA endpoint respecting Slack user -> EIP user ACL mapping."""
    if not settings.SLACK_APP_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Slack app surface is disabled (set SLACK_APP_ENABLED=true to enable).",
        )
    mapped_email = (settings.SLACK_USER_MAP or {}).get(req.slack_user_id)
    if not mapped_email:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Slack user is not mapped to an EIP identity")
    user = db.query(User).filter(User.email == mapped_email.lower()).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Mapped EIP user not found")

    verify_workspace_access(req.workspace_id, user, db)
    resp = rag_service.generate_rag_response(
        query=req.text,
        workspace_id=req.workspace_id,
        user_id=user.id,
        top_k=5,
        db=db,
        user_acl=build_acl_context(user),
    )
    return {
        "channel_id": req.channel_id,
        "slack_user_id": req.slack_user_id,
        "resolved_email": user.email,
        "answer": resp.answer,
        "is_abstention": resp.is_abstention,
        "verified_answer": resp.verified_answer,
        "citations": [c.model_dump() for c in resp.citations],
        "visual_links": {
            "timeline": f"/visuals?tab=timeline&q={req.text[:40]}",
            "war_room": f"/incident-studio?tab=war_room",
        },
    }


@router.post("/workspaces/{workspace_id}/admin/api-keys", status_code=status.HTTP_201_CREATED)
def create_workspace_api_key(
    workspace_id: str,
    req: APIKeyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_workspace_admin(workspace_id, current_user, db)
    raw_key = f"eip_live_{secrets.token_urlsafe(24)}"
    key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
    norm_groups = sorted({g.strip().lower() for g in req.acl_groups if g and g.strip()}) or list(current_user.acl_groups or [])
    row = WorkspaceAPIKey(
        workspace_id=workspace_id,
        user_id=current_user.id,
        name=req.name,
        key_prefix=raw_key[:14],
        key_hash=key_hash,
        acl_groups=norm_groups,
        rate_limit_per_min=req.rate_limit_per_min,
        is_active=True,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    record_audit_event(
        db,
        workspace_id=workspace_id,
        user_id=current_user.id,
        user_email=current_user.email,
        action="api_key_created",
        metadata={"key_id": row.id, "name": row.name, "acl_groups": norm_groups},
    )
    return {
        "id": row.id,
        "name": row.name,
        "key_prefix": row.key_prefix,
        "api_key": raw_key,  # Returned once at creation
        "acl_groups": row.acl_groups,
        "rate_limit_per_min": row.rate_limit_per_min,
    }


@router.get("/workspaces/{workspace_id}/admin/api-keys")
def list_workspace_api_keys(
    workspace_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    require_workspace_admin(workspace_id, current_user, db)
    rows = db.query(WorkspaceAPIKey).filter(WorkspaceAPIKey.workspace_id == workspace_id).all()
    return {
        "api_keys": [
            {
                "id": r.id,
                "name": r.name,
                "key_prefix": r.key_prefix,
                "acl_groups": r.acl_groups,
                "rate_limit_per_min": r.rate_limit_per_min,
                "is_active": r.is_active,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in rows
        ]
    }


@router.post("/public/search")
def public_api_search(
    req: PublicQueryRequest,
    x_api_key: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    key_row, ctx = _check_api_key(x_api_key, db)
    return rag_service.search(
        query=req.query,
        workspace_id=key_row.workspace_id,
        top_k=req.top_k,
        db=db,
        user_acl=ctx,
    )


@router.post("/public/chat")
def public_api_chat(
    req: PublicQueryRequest,
    x_api_key: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    key_row, ctx = _check_api_key(x_api_key, db)
    return rag_service.generate_rag_response(
        query=req.query,
        workspace_id=key_row.workspace_id,
        user_id=ctx.user_id,
        top_k=req.top_k,
        db=db,
        user_acl=ctx,
    )


@router.get("/public/visuals/heatmap")
def public_api_heatmap(
    x_api_key: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    key_row, ctx = _check_api_key(x_api_key, db)
    return visual_analytics_service.service_risk_heatmap(
        workspace_id=key_row.workspace_id,
        user_acl=ctx,
        db=db,
    )


@router.get("/public/visuals/radar")
def public_api_radar(
    x_api_key: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
):
    key_row, ctx = _check_api_key(x_api_key, db)
    return visual_analytics_service.recurrence_radar(
        workspace_id=key_row.workspace_id,
        user_acl=ctx,
        db=db,
    )
