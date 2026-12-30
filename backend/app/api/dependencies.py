"""FastAPI dependencies for authentication, authorization, and database access."""
from typing import Generator, Optional
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from backend.app.core.security import decode_access_token
from backend.app.core.exceptions import AuthenticationError, PermissionDeniedError
from backend.app.db.session import get_db
from backend.app.models.user import User
from backend.app.models.workspace import Workspace, WorkspaceMember

security = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db)
) -> User:
    """Dependency that authenticates the user from the Bearer JWT token."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = credentials.credentials
    try:
        payload = decode_access_token(token)
    except AuthenticationError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e),
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    user_id: Optional[str] = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token missing subject identifier",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )
        
    return user


def get_current_active_admin(
    current_user: User = Depends(get_current_user)
) -> User:
    """Dependency that enforces admin privileges."""
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required",
        )
    return current_user


def verify_workspace_access(
    workspace_id: str,
    user: User,
    db: Session
) -> Workspace:
    """Helper to verify that user owns or belongs to workspace."""
    workspace = db.query(Workspace).filter(Workspace.id == workspace_id).first()
    if not workspace:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Workspace {workspace_id} not found"
        )
    
    # Owners have workspace access; global user.role must NOT bypass tenant isolation
    if workspace.owner_id == user.id:
        return workspace
        
    # Check membership
    member = db.query(WorkspaceMember).filter(
        WorkspaceMember.workspace_id == workspace_id,
        WorkspaceMember.user_id == user.id
    ).first()
    
    if not member:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not have access to this workspace"
        )
        
    return workspace


def verify_resource_workspace_match(
    resource_workspace_id: str,
    requested_workspace_id: str,
    resource_type: str = "resource"
) -> None:
    """
    Defense-in-depth: Assert that a resource belongs to the requested workspace.
    This prevents cross-workspace access at the service layer even if API routing
    is bypassed. Compatible with both SQLite and PostgreSQL.
    
    Note: PostgreSQL Row Level Security (RLS) provides database-level enforcement
    but is PostgreSQL-only and incompatible with the default SQLite database.
    RLS is documented as a future improvement; this function provides
    application-layer defense-in-depth for all database backends.
    """
    if resource_workspace_id != requested_workspace_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{resource_type} not found in workspace"
        )


def require_workspace_admin(workspace_id: str, user: User, db: Session) -> Workspace:
    """Verify user is the workspace owner or an admin member of this workspace."""
    ws = verify_workspace_access(workspace_id, user, db)
    if ws.owner_id == user.id:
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

