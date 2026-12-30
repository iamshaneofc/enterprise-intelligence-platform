"""Pre-retrieval per-document Access Control List (ACL) evaluation."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Optional, Sequence, Set, TYPE_CHECKING

from backend.app.core.config import settings

if TYPE_CHECKING:
    from backend.app.models.document import Document
    from backend.app.models.user import User


@dataclass(frozen=True)
class UserACLContext:
    """Normalized requester identity & ACL group set for pre-retrieval enforcement."""

    user_id: str
    email: str
    role: str = "engineer"
    acl_groups: Set[str] = field(default_factory=set)
    allow_admin_bypass: bool = False

    def normalized_user_identifiers(self) -> Set[str]:
        ids = set()
        if self.email:
            ids.add(self.email.strip().lower())
        if self.user_id:
            ids.add(self.user_id.strip().lower())
        return ids

    def normalized_groups(self) -> Set[str]:
        return {str(g).strip().lower() for g in (self.acl_groups or set()) if str(g).strip()}


def build_acl_context(user: Optional["User"]) -> Optional[UserACLContext]:
    """Build normalized UserACLContext from ORM User. Respects ALLOW_ADMIN_ACL_BYPASS config."""
    if user is None:
        return None
    groups = {str(g).strip().lower() for g in (getattr(user, "acl_groups", None) or []) if str(g).strip()}
    return UserACLContext(
        user_id=str(user.id),
        email=str(user.email or "").strip().lower(),
        role=str(user.role or "engineer").strip().lower(),
        acl_groups=groups,
        allow_admin_bypass=bool(getattr(settings, "ALLOW_ADMIN_ACL_BYPASS", False)),
    )


def acl_allows_document(doc: "Document", ctx: Optional[UserACLContext]) -> bool:
    """
    Evaluate whether `ctx` may access `doc` BEFORE retrieval.

    Rules:
    1. Deleted documents are never accessible.
    2. If `ctx` explicitly has `allow_admin_bypass=True` and `role == 'admin'`, allow.
       Note: By default `ALLOW_ADMIN_ACL_BYPASS` is False — workspace admins do NOT bypass source ACLs.
    3. If `acl_visibility == 'workspace'` and both allowlists are empty, allow workspace access.
    4. If restricted (or any allowlist populated), `ctx` MUST match an allowed user or allowed group.
    """
    if getattr(doc, "is_deleted", False) or getattr(doc, "status", "") == "deleted":
        return False

    visibility = str(getattr(doc, "acl_visibility", None) or "workspace").strip().lower()
    allowed_users = {
        str(u).strip().lower()
        for u in (getattr(doc, "acl_allowed_users", None) or [])
        if str(u).strip()
    }
    allowed_groups = {
        str(g).strip().lower()
        for g in (getattr(doc, "acl_allowed_groups", None) or [])
        if str(g).strip()
    }

    is_restricted = visibility == "restricted" or bool(allowed_users) or bool(allowed_groups)

    if ctx is None:
        # Anonymous/system offline benchmark harness cannot access restricted documents
        return not is_restricted

    if ctx.allow_admin_bypass and ctx.role == "admin":
        return True

    if not is_restricted:
        return True

    if ctx.normalized_user_identifiers() & allowed_users:
        return True
    if ctx.normalized_groups() & allowed_groups:
        return True

    return False


def filter_accessible_documents(
    docs: Sequence["Document"],
    ctx: Optional[UserACLContext],
) -> List["Document"]:
    """Filter document sequence to only those visible to `ctx`."""
    return [doc for doc in docs if acl_allows_document(doc, ctx)]


def used_admin_bypass(doc: "Document", ctx: Optional[UserACLContext]) -> bool:
    """Return True if access relied on explicit ALLOW_ADMIN_ACL_BYPASS rather than user/group ACL."""
    if ctx is None or not (ctx.allow_admin_bypass and ctx.role == "admin"):
        return False
    strict_ctx = UserACLContext(
        user_id=ctx.user_id,
        email=ctx.email,
        role=ctx.role,
        acl_groups=ctx.acl_groups,
        allow_admin_bypass=False,
    )
    return not acl_allows_document(doc, strict_ctx)
