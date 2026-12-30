"""Authentication endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import Any, Dict, List, Optional
import re
import secrets

from backend.app.connectors.crypto import create_signed_state, verify_signed_state
from backend.app.core.security import hash_password, verify_password, create_access_token
from backend.app.core.config import settings
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.models.workspace import Workspace, WorkspaceMember
from backend.app.schemas.auth import (
    UserRegisterRequest,
    UserLoginRequest,
    TokenResponse,
    UserResponse,
)
from backend.app.api.dependencies import get_current_user
from backend.app.services.audit_service import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(req: UserRegisterRequest, db: Session = Depends(get_db)):
    """Register a new user account and provision default workspace."""
    existing_user = db.query(User).filter(User.email == req.email.lower()).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email address already exists",
        )
    
    new_user = User(
        email=req.email.lower(),
        hashed_password=hash_password(req.password),
        full_name=req.full_name,
        role=req.role or "engineer",
        is_active=True,
    )
    db.add(new_user)
    db.flush()

    # Automatically create default workspace for user
    slug_base = re.sub(r"[^a-zA-Z0-9]+", "-", req.full_name.lower()).strip("-") or "default"
    slug = f"{slug_base}-{new_user.id[:8]}"
    default_workspace = Workspace(
        name=f"{req.full_name}'s Workspace",
        slug=slug,
        description="Default workspace created upon registration",
        owner_id=new_user.id,
    )
    db.add(default_workspace)
    db.flush()

    # Add as admin member of workspace
    member = WorkspaceMember(
        workspace_id=default_workspace.id,
        user_id=new_user.id,
        role="admin",
    )
    db.add(member)
    db.commit()
    db.refresh(new_user)

    return new_user


@router.post("/login", response_model=TokenResponse)
def login(req: UserLoginRequest, db: Session = Depends(get_db)):
    """Authenticate with email and password to receive JWT token."""
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or not verify_password(req.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )

    token = create_access_token(
        subject=user.id,
        extra_claims={
            "email": user.email,
            "role": user.role,
        }
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """Get profile information for current authenticated user."""
    return current_user


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(db: Session = Depends(get_db)):
    """One-click server-side demo sign-in — no demo password is ever sent to or stored in the client."""
    if not settings.DEMO_MODE_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo workspace login is disabled in this environment",
        )

    demo_email = settings.DEMO_ACCOUNT_EMAIL.lower()
    user = db.query(User).filter(User.email == demo_email).first()
    if not user:
        server_secret = settings.DEMO_ACCOUNT_PASSWORD or secrets.token_urlsafe(32)
        user = User(
            email=demo_email,
            hashed_password=hash_password(server_secret),
            full_name="Demo Incident Lead",
            role="admin",
            is_active=True,
        )
        db.add(user)
        db.flush()

        ws = Workspace(
            name="Incident Intelligence Demo",
            slug=f"eip-demo-{user.id[:8]}",
            description="Synthetic engineering incident workspace (demo data)",
            owner_id=user.id,
        )
        db.add(ws)
        db.flush()
        db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="admin"))
        db.commit()
        db.refresh(user)
    elif not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Demo account is inactive")

    token = create_access_token(
        subject=user.id,
        extra_claims={"email": user.email, "role": user.role, "is_demo": True},
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


class OIDCCallbackRequest(BaseModel):
    code: Optional[str] = None
    state: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    sub: Optional[str] = None
    groups: List[str] = Field(default_factory=list)
    workspace_id: Optional[str] = None


def _map_oidc_groups(idp_groups: List[str]) -> List[str]:
    mapped = set()
    mapping = getattr(settings, "OIDC_GROUP_ACL_MAP", {}) or {}
    for g in idp_groups:
        norm = str(g).strip()
        if not norm:
            continue
        if norm in mapping:
            for target in mapping[norm]:
                mapped.add(str(target).strip().lower())
        else:
            mapped.add(norm.lower())
    return sorted(mapped)


@router.get("/oidc/config")
def get_oidc_config():
    """Return non-sensitive OIDC SSO availability status for the login screen."""
    return {
        "enabled": bool(settings.OIDC_ENABLED),
        "issuer": settings.OIDC_ISSUER if settings.OIDC_ENABLED else None,
        "client_id": settings.OIDC_CLIENT_ID if settings.OIDC_ENABLED else None,
        "mapped_groups": sorted(list((settings.OIDC_GROUP_ACL_MAP or {}).keys())),
    }


@router.get("/oidc/login")
def start_oidc_login(redirect_uri: Optional[str] = Query(default=None)):
    """Initiate OIDC SSO authorization redirect when OIDC_ENABLED=true."""
    if not settings.OIDC_ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="OIDC SSO is disabled")

    state = create_signed_state({"purpose": "oidc_sso"})
    cb = redirect_uri or settings.OIDC_REDIRECT_URI or "http://localhost:3000/login?oidc_callback=1"
    issuer = settings.OIDC_ISSUER or "https://idp.example.local"
    authorize_url = (
        f"{issuer.rstrip('/')}/authorize?response_type=code"
        f"&client_id={settings.OIDC_CLIENT_ID or 'eip-sso'}"
        f"&redirect_uri={cb}&scope=openid%20profile%20email%20groups&state={state}"
    )
    return {"enabled": True, "state": state, "authorize_url": authorize_url}


@router.post("/oidc/callback", response_model=TokenResponse)
def oidc_callback(req: OIDCCallbackRequest, db: Session = Depends(get_db)):
    """Complete OIDC callback, map IdP groups to ACL groups, and issue session JWT."""
    if not settings.OIDC_ENABLED:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="OIDC SSO is disabled")

    verify_signed_state(req.state, expected_purpose="oidc_sso")
    if not req.email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Verified OIDC email claim required")

    norm_email = req.email.strip().lower()
    acl_groups = _map_oidc_groups(req.groups)
    user = db.query(User).filter(User.email == norm_email).first()
    if not user:
        user = User(
            email=norm_email,
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            full_name=req.full_name or norm_email.split("@")[0],
            role="engineer",
            is_active=True,
            acl_groups=acl_groups,
            external_idp_id=req.sub or f"oidc:{norm_email}",
            auth_provider="oidc",
        )
        db.add(user)
        db.flush()

        ws_slug = f"sso-{user.id[:8]}"
        ws = Workspace(
            name=f"{user.full_name}'s Workspace",
            slug=ws_slug,
            description="Provisioned via OIDC SSO",
            owner_id=user.id,
        )
        db.add(ws)
        db.flush()
        db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="admin"))
    else:
        user.acl_groups = acl_groups
        user.auth_provider = "oidc"
        if req.sub:
            user.external_idp_id = req.sub

    target_ws_id = req.workspace_id
    if target_ws_id:
        existing_member = (
            db.query(WorkspaceMember)
            .filter(WorkspaceMember.workspace_id == target_ws_id, WorkspaceMember.user_id == user.id)
            .first()
        )
        if not existing_member:
            db.add(WorkspaceMember(workspace_id=target_ws_id, user_id=user.id, role="member"))

    db.commit()
    db.refresh(user)

    if target_ws_id:
        record_audit_event(
            db,
            workspace_id=target_ws_id,
            user_id=user.id,
            user_email=user.email,
            action="auth_oidc",
            metadata={"idp_groups": req.groups, "mapped_acl_groups": acl_groups},
        )

    token = create_access_token(
        subject=user.id,
        extra_claims={
            "email": user.email,
            "role": user.role,
            "auth_provider": "oidc",
            "acl_groups": acl_groups,
        },
    )
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )

