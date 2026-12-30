"""Five Phase 2 enterprise connectors in rollout order: GitHub, Slack, Jira, Confluence, Google Drive."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.app.connectors.base import BaseConnector, SyncBatch
from backend.app.connectors.fixtures import get_mock_batch
from backend.app.core.exceptions import EIPException


class _FixtureBackedConnector(BaseConnector):
    """Shared mock/live connector template parameterized by provider metadata."""

    def fetch_changes(
        self,
        *,
        cursor: Optional[str],
        config: Dict[str, Any],
        credentials: Dict[str, Any],
    ) -> SyncBatch:
        self.ensure_enabled()
        if not self.is_mock_mode():
            raise EIPException(
                f"Live API fetch for '{self.provider}' is disabled until external credentials & sync transport are configured."
            )
        return get_mock_batch(self.provider, cursor)


class GitHubConnector(_FixtureBackedConnector):
    provider = "github"
    display_name = "GitHub (PRs, Issues, ADRs)"
    feature_flag_name = "CONNECTOR_GITHUB_ENABLED"
    oauth_authorize_url = "https://github.com/login/oauth/authorize"
    default_scopes = ["repo", "read:org"]


class SlackConnector(_FixtureBackedConnector):
    provider = "slack"
    display_name = "Slack (Incident Channels & Threads)"
    feature_flag_name = "CONNECTOR_SLACK_ENABLED"
    oauth_authorize_url = "https://slack.com/oauth/v2/authorize"
    default_scopes = ["channels:history", "channels:read", "groups:history"]


class JiraConnector(_FixtureBackedConnector):
    provider = "jira"
    display_name = "Jira (Incidents & Postmortems)"
    feature_flag_name = "CONNECTOR_JIRA_ENABLED"
    oauth_authorize_url = "https://auth.atlassian.com/authorize"
    default_scopes = ["read:jira-work", "read:jira-user"]


class ConfluenceConnector(_FixtureBackedConnector):
    provider = "confluence"
    display_name = "Confluence (Spaces & Runbooks)"
    feature_flag_name = "CONNECTOR_CONFLUENCE_ENABLED"
    oauth_authorize_url = "https://auth.atlassian.com/authorize"
    default_scopes = ["read:confluence-content.all", "read:confluence-space.summary"]


class GoogleDriveConnector(_FixtureBackedConnector):
    provider = "google_drive"
    display_name = "Google Drive (Postmortem Folders)"
    feature_flag_name = "CONNECTOR_GOOGLE_DRIVE_ENABLED"
    oauth_authorize_url = "https://accounts.google.com/o/oauth2/v2/auth"
    default_scopes = ["https://www.googleapis.com/auth/drive.readonly"]


CONNECTOR_ORDER: List[str] = ["github", "slack", "jira", "confluence", "google_drive"]

CONNECTOR_REGISTRY: Dict[str, BaseConnector] = {
    "github": GitHubConnector(),
    "slack": SlackConnector(),
    "jira": JiraConnector(),
    "confluence": ConfluenceConnector(),
    "google_drive": GoogleDriveConnector(),
}


def get_connector(provider: str) -> BaseConnector:
    connector = CONNECTOR_REGISTRY.get((provider or "").strip().lower())
    if not connector:
        raise ValueError(f"Unsupported connector provider '{provider}'")
    return connector
