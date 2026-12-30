"""Phase 3 Ingestion Queue, Dead-Letter, Manifest & Freshness Governance models."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text, JSON

from backend.app.db.session import Base


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    manifest_id = Column(String(36), ForeignKey("ingestion_manifests.id", ondelete="SET NULL"), nullable=True, index=True)
    filename = Column(String(255), nullable=False)
    file_hash = Column(String(64), nullable=False, index=True)
    status = Column(String(32), default="queued", nullable=False, index=True)  # queued, running, retrying, completed, dead_letter
    attempt_count = Column(Integer, default=0, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    dlp_findings_count = Column(Integer, default=0, nullable=False)
    dlp_redacted_types = Column(JSON, default=list, nullable=False)
    error_message = Column(Text, nullable=True)
    payload_text = Column(Text, nullable=True)  # Retained safely ONLY for retryable/failed mock/text jobs
    metadata_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    finished_at = Column(DateTime, nullable=True)


class IngestionManifest(Base):
    __tablename__ = "ingestion_manifests"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    run_type = Column(String(64), default="async_batch", nullable=False)
    total_items = Column(Integer, default=0, nullable=False)
    succeeded_items = Column(Integer, default=0, nullable=False)
    failed_items = Column(Integer, default=0, nullable=False)
    dead_letter_items = Column(Integer, default=0, nullable=False)
    dlp_redactions = Column(Integer, default=0, nullable=False)
    manifest_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False, index=True)


class FreshnessReview(Base):
    __tablename__ = "freshness_reviews"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_email = Column(String(255), nullable=False)
    status = Column(String(32), default="acknowledged", nullable=False)  # acknowledged, refreshed
    notes = Column(Text, nullable=True)
    reviewed_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
