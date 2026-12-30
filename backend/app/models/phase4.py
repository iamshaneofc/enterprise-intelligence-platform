"""Phase 4 models: ActionTracker, VerifiedAnswers, Public API Keys, Executive Brief Shares."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, Text, JSON

from backend.app.db.session import Base


class ActionItem(Base):
    __tablename__ = "action_items"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_id = Column(String(36), nullable=True)
    service = Column(String(128), nullable=True)
    title = Column(Text, nullable=False)
    owner = Column(String(255), nullable=True)
    due_date = Column(String(32), nullable=True)
    status = Column(String(32), default="open", nullable=False)  # open, in_progress, done
    excerpt = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)


class VerifiedAnswer(Base):
    __tablename__ = "verified_answers"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    question_pattern = Column(String(500), nullable=False)
    normalized_question = Column(String(500), nullable=False, index=True)
    answer_text = Column(Text, nullable=False)
    citations_json = Column(JSON, default=list, nullable=False)  # [{document_id, document_title, chunk_id, excerpt}]
    approved_by = Column(String(255), nullable=False)
    approved_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)


class WorkspaceAPIKey(Base):
    __tablename__ = "workspace_api_keys"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(128), nullable=False)
    key_prefix = Column(String(24), nullable=False)
    key_hash = Column(String(64), unique=True, nullable=False, index=True)
    acl_groups = Column(JSON, default=list, nullable=False)
    rate_limit_per_min = Column(Integer, default=30, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    last_used_at = Column(DateTime, nullable=True)


class ExecutiveBriefShare(Base):
    __tablename__ = "executive_brief_shares"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    share_token = Column(String(64), unique=True, nullable=False, index=True)
    title = Column(String(255), nullable=False)
    brief_json = Column(JSON, default=dict, nullable=False)
    created_by = Column(String(255), nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = Column(DateTime, nullable=True)
