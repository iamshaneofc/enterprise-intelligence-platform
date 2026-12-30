"""Append-only audit logging service for queries, citations, ACL denials, syncs, and SSO."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.app.models.audit import AuditLog
from backend.app.core.logging import logger


def record_audit_event(
    db: Session,
    *,
    workspace_id: str,
    user_id: Optional[str],
    user_email: str,
    action: str,
    query_text: Optional[str] = None,
    accessed_document_ids: Optional[List[str]] = None,
    denied_document_ids: Optional[List[str]] = None,
    admin_acl_bypass: bool = False,
    metadata: Optional[Dict[str, Any]] = None,
    commit: bool = True,
) -> Optional[AuditLog]:
    """Write an audit record without interrupting primary control flow if logging fails."""
    try:
        row = AuditLog(
            workspace_id=workspace_id,
            user_id=user_id,
            user_email=user_email or "system",
            action=action,
            query_text=query_text,
            accessed_document_ids=list(dict.fromkeys(accessed_document_ids or [])),
            denied_document_ids=list(dict.fromkeys(denied_document_ids or [])),
            admin_acl_bypass=admin_acl_bypass,
            metadata_json=metadata or {},
        )
        db.add(row)
        if commit:
            db.commit()
            db.refresh(row)
        else:
            db.flush()
        return row
    except Exception as exc:
        logger.warning(f"Audit log write skipped ({action}): {exc}")
        return None
