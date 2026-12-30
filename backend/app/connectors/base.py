"""Base connector interface, rate-limit backoff retry, and canonical sync records."""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from backend.app.core.config import settings
from backend.app.core.exceptions import EIPException


class ConnectorDisabledError(EIPException):
    """Raised when a connector's feature flag is disabled."""


class ConnectorRateLimitError(EIPException):
    """Raised when an external connector signals HTTP 429 / backoff."""

    def __init__(self, message: str, retry_after_seconds: float = 0.05):
        super().__init__(message, details={"retry_after_seconds": retry_after_seconds})
        self.retry_after_seconds = retry_after_seconds


@dataclass
class ExternalRecord:
    """Normalized source record produced by any connector."""

    external_id: str
    title: str
    filename: str
    content: str
    doc_type: str
    source_version: str
    updated_at: str
    url: Optional[str] = None
    acl_visibility: str = "workspace"  # workspace | restricted
    acl_allowed_users: List[str] = field(default_factory=list)
    acl_allowed_groups: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    deleted: bool = False


@dataclass
class SyncBatch:
    """Incremental cursor batch returned by BaseConnector.fetch_changes()."""

    records: List[ExternalRecord] = field(default_factory=list)
    next_cursor: Optional[str] = None


class BaseConnector(ABC):
    """Base connector enforcing feature flags, mock/live separation, and bounded exponential backoff."""

    provider: str = ""
    display_name: str = ""
    feature_flag_name: str = ""
    oauth_authorize_url: str = ""
    default_scopes: List[str] = []

    def is_feature_enabled(self) -> bool:
        return bool(getattr(settings, self.feature_flag_name, False))

    def is_mock_mode(self) -> bool:
        return bool(getattr(settings, "CONNECTOR_MOCK_MODE", True))

    def ensure_enabled(self) -> None:
        if not self.is_feature_enabled():
            raise ConnectorDisabledError(
                f"Connector '{self.provider}' is disabled (set {self.feature_flag_name}=true to enable)."
            )

    def build_authorize_url(self, workspace_id: str, state: str, redirect_uri: Optional[str] = None) -> str:
        cb = redirect_uri or f"http://localhost:3000/admin?oauth_callback=1&provider={self.provider}"
        scopes = "%20".join(self.default_scopes)
        if self.is_mock_mode():
            return f"{cb}&code=mock-{self.provider}-auth-code&state={state}"
        return f"{self.oauth_authorize_url}?client_id=configured&scope={scopes}&state={state}&redirect_uri={cb}"

    def exchange_code(self, code: str, credentials_override: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Exchange authorization code for tokens. Zero live HTTP calls in mock mode."""
        if not self.is_mock_mode():
            raise EIPException(
                f"Live OAuth exchange for '{self.provider}' requires live client credentials and provider HTTP config."
            )
        return {
            "access_token": f"mock_{self.provider}_tok_{code[:12]}",
            "refresh_token": f"mock_{self.provider}_ref_{code[:8]}",
            "token_type": "bearer",
            "scopes": list(self.default_scopes),
            "mode": "mock",
            **(credentials_override or {}),
        }

    def sync_with_backoff(
        self,
        *,
        cursor: Optional[str],
        config: Dict[str, Any],
        credentials: Dict[str, Any],
        max_retries: int = 3,
        base_delay: float = 0.02,
        simulate_rate_limit: bool = False,
    ) -> tuple[SyncBatch, int]:
        """Execute fetch_changes with Retry-After + exponential backoff on ConnectorRateLimitError."""
        retries_attempted = 0
        triggered_sim = False
        while True:
            try:
                if simulate_rate_limit and not triggered_sim:
                    triggered_sim = True
                    raise ConnectorRateLimitError(
                        f"Simulated 429 rate limit for {self.provider}",
                        retry_after_seconds=base_delay,
                    )
                batch = self.fetch_changes(cursor=cursor, config=config, credentials=credentials)
                return batch, retries_attempted
            except ConnectorRateLimitError as exc:
                if retries_attempted >= max_retries:
                    raise
                retries_attempted += 1
                delay = max(exc.retry_after_seconds, base_delay * (2 ** (retries_attempted - 1)))
                time.sleep(min(delay, 0.25))

    @abstractmethod
    def fetch_changes(
        self,
        *,
        cursor: Optional[str],
        config: Dict[str, Any],
        credentials: Dict[str, Any],
    ) -> SyncBatch:
        """Fetch incremental changes + deletions since `cursor`."""
