"""Symmetric token encryption at rest and signed OAuth state helpers."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

from cryptography.fernet import Fernet, InvalidToken
import jwt

from backend.app.core.config import settings
from backend.app.core.exceptions import AuthenticationError


def _get_fernet() -> Fernet:
    """Derive a stable 32-byte URL-safe Fernet key from CONNECTOR_ENCRYPTION_KEY or SECRET_KEY."""
    material = (settings.CONNECTOR_ENCRYPTION_KEY or settings.SECRET_KEY).encode("utf-8")
    digest = hashlib.sha256(material).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_credentials(payload: Dict[str, Any]) -> str:
    """Encrypt an OAuth token/credential dict for storage at rest."""
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return _get_fernet().encrypt(raw).decode("utf-8")


def decrypt_credentials(ciphertext: str) -> Dict[str, Any]:
    """Decrypt stored OAuth credentials from ciphertext."""
    if not ciphertext:
        return {}
    try:
        raw = _get_fernet().decrypt(ciphertext.encode("utf-8"))
        return json.loads(raw.decode("utf-8"))
    except (InvalidToken, json.JSONDecodeError) as exc:
        raise ValueError("Unable to decrypt connector credentials") from exc


def redact_secret(value: Optional[str] if False else str | None) -> str:
    """Return non-sensitive masked indicator for UI/logs."""
    if not value:
        return ""
    if len(value) <= 6:
        return "***"
    return f"{value[:3]}***{value[-2:]}"


def create_signed_state(claims: Dict[str, Any], ttl_minutes: int = 15) -> str:
    """Create short-lived signed OAuth/OIDC CSRF state JWT."""
    now = datetime.now(timezone.utc)
    payload = {
        **claims,
        "nonce": secrets.token_urlsafe(12),
        "iat": now,
        "exp": now + timedelta(minutes=ttl_minutes),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def verify_signed_state(state_token: str, expected_purpose: str) -> Dict[str, Any]:
    """Validate signed CSRF state token and purpose."""
    try:
        payload = jwt.decode(state_token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Invalid or expired OAuth state parameter") from exc
    if payload.get("purpose") != expected_purpose:
        raise AuthenticationError("OAuth state purpose mismatch")
    return payload
