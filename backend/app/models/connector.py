"""Connector connection and sync run ledger database models."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, Integer, DateTime, ForeignKey, Text, JSON
from sqlalchemy.orm import relationship

from backend.app.db.session import Base


class ConnectorConnection(Base):
    __tablename__ = "connector_connections"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(50), nullable=False, index=True)  # github, slack, jira, confluence, google_drive
    name = Column(String(255), nullable=False)
    is_enabled = Column(Boolean, default=False, nullable=False)
    auth_mode = Column(String(50), default="oauth2", nullable=False)  # oauth2, mock
    encrypted_credentials = Column(Text, nullable=True)
    config_json = Column(JSON, default=dict, nullable=False)
    sync_cursor = Column(String(255), nullable=True)
    status = Column(String(50), default="disconnected", nullable=False)  # disconnected, connected, syncing, error
    last_sync_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    created_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    sync_runs = relationship("ConnectorSyncRun", back_populates="connection", cascade="all, delete-orphan")


class ConnectorSyncRun(Base):
    __tablename__ = "connector_sync_runs"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    connection_id = Column(String(36), ForeignKey("connector_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(50), nullable=False)
    status = Column(String(50), default="running", nullable=False)  # running, completed, failed
    cursor_before = Column(String(255), nullable=True)
    cursor_after = Column(String(255), nullable=True)
    items_fetched = Column(Integer, default=0, nullable=False)
    items_upserted = Column(Integer, default=0, nullable=False)
    items_deleted = Column(Integer, default=0, nullable=False)
    acl_updates = Column(Integer, default=0, nullable=False)
    retries_attempted = Column(Integer, default=0, nullable=False)
    error_message = Column(Text, nullable=True)
    started_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    finished_at = Column(DateTime, nullable=True)

    connection = relationship("ConnectorConnection", back_populates="sync_runs")
