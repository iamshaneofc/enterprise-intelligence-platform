"""Append-only security & query audit log model."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, ForeignKey, Text, JSON

from backend.app.db.session import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    user_email = Column(String(255), nullable=False)
    action = Column(String(80), nullable=False, index=True)  # rag_query, search, agent_investigation, document_access, acl_denied, connector_sync, auth_oidc
    query_text = Column(Text, nullable=True)
    accessed_document_ids = Column(JSON, default=list, nullable=False)
    denied_document_ids = Column(JSON, default=list, nullable=False)
    admin_acl_bypass = Column(Boolean, default=False, nullable=False)
    metadata_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
