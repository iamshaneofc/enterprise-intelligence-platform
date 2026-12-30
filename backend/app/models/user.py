"""User database model."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, JSON
from sqlalchemy.orm import relationship

from backend.app.db.session import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String(255), unique=True, nullable=False, index=True)
    hashed_password = Column(String(255), nullable=False)
    full_name = Column(String(255), nullable=False)
    role = Column(String(50), default="engineer", nullable=False)  # admin, engineer, viewer
    is_active = Column(Boolean, default=True, nullable=False)
    acl_groups = Column(JSON, default=list, nullable=False)
    external_idp_id = Column(String(255), nullable=True, index=True)
    auth_provider = Column(String(50), default="local", nullable=False)  # local, oidc, demo
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)

    workspaces = relationship("Workspace", back_populates="owner", cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="creator")
    conversations = relationship("Conversation", back_populates="user")

