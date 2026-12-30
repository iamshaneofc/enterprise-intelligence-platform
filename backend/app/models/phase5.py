"""Phase 5 models: Per-Tenant Cost/Token Budget & SLO Alert Rules."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Float, DateTime, ForeignKey

from backend.app.db.session import Base


class TenantBudget(Base):
    __tablename__ = "tenant_budgets"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id = Column(String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    monthly_token_limit = Column(Integer, default=500000, nullable=False)
    monthly_cost_limit_usd = Column(Float, default=50.0, nullable=False)
    alert_threshold_pct = Column(Integer, default=80, nullable=False)
    p95_latency_threshold_ms = Column(Integer, default=800, nullable=False)
    max_error_rate = Column(Float, default=0.05, nullable=False)
    simulated_tokens_used = Column(Integer, default=0, nullable=False)
    simulated_cost_usd = Column(Float, default=0.0, nullable=False)
    simulated_p95_latency_ms = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
