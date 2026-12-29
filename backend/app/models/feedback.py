"""Answer feedback model feeding the evaluation regression queue."""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, JSON, String, Text

from backend.app.db.session import Base


class AnswerFeedback(Base):
    __tablename__ = "answer_feedback"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    conversation_id = Column(String(36), nullable=True, index=True)
    message_id = Column(String(36), nullable=True, index=True)
    agent_run_id = Column(String(36), nullable=True, index=True)
    question = Column(Text, nullable=False)
    answer_preview = Column(Text, nullable=False)
    rating = Column(String(20), nullable=False)  # helpful | not_helpful
    reason = Column(Text, nullable=True)
    citations_json = Column(JSON, default=list, nullable=False)
    source_surface = Column(String(32), default="chat", nullable=False)  # chat | agent
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
