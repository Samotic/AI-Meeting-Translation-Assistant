"""Opaque session ownership token generation, hashing, and constant-time check."""

from __future__ import annotations

import hashlib
import hmac
import secrets

SESSION_TOKEN_HEADER = "X-Session-Token"


def generate_session_token() -> str:
    """Generate a high-entropy URL-safe session ownership token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of a session token for database storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def verify_session_token(raw_token: str | None, stored_hash: str | None) -> bool:
    """Verify a client token against its stored SHA-256 hash in constant time."""
    if not raw_token or not stored_hash:
        return False
    candidate_hash = hash_session_token(raw_token)
    return hmac.compare_digest(candidate_hash, stored_hash)
