"""Authentication endpoints."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
import re
import secrets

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

