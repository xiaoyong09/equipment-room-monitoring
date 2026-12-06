"""
Security helpers for baseline delivery access control.
"""

from __future__ import annotations

import base64
from datetime import UTC, datetime, timedelta
import hashlib
import hmac
import json
import secrets
from typing import Dict, Optional

from fastapi.responses import JSONResponse


SESSION_COOKIE_NAME = "monitor_session"
DEFAULT_SESSION_SECRET = "change-this-session-secret-before-delivery"
INSECURE_SESSION_SECRETS = {
    "",
    DEFAULT_SESSION_SECRET,
    "test-session-secret-123",
}
DEFAULT_PASSWORD_HASH = ""


def is_secure_session_secret(value: str) -> bool:
    return str(value or "").strip() not in INSECURE_SESSION_SECRETS


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def hash_password(password: str, salt: Optional[str] = None, iterations: int = 600_000) -> str:
    password = password or ""
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    )
    return f"pbkdf2_sha256${iterations}${salt}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash:
        return False
    try:
        algorithm, iterations, salt, digest = stored_hash.split("$", 3)
    except ValueError:
        return False
    if algorithm != "pbkdf2_sha256":
        return False
    computed = hashlib.pbkdf2_hmac(
        "sha256",
        (password or "").encode("utf-8"),
        salt.encode("utf-8"),
        int(iterations),
    ).hex()
    return hmac.compare_digest(computed, digest)


def create_session_token(username: str, secret: str, ttl_minutes: int, role: str = "admin") -> str:
    expires_at = datetime.now(UTC) + timedelta(minutes=max(1, int(ttl_minutes or 1)))
    payload = {
        "sub": username,
        "role": str(role or "admin"),
        "exp": expires_at.isoformat(),
    }
    payload_encoded = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(secret.encode("utf-8"), payload_encoded.encode("ascii"), hashlib.sha256).digest()
    return f"{payload_encoded}.{_b64encode(signature)}"


def verify_session_token(token: str, secret: str) -> Optional[Dict[str, str]]:
    if not token or "." not in token:
        return None
    payload_encoded, signature_encoded = token.split(".", 1)
    expected_signature = hmac.new(
        secret.encode("utf-8"),
        payload_encoded.encode("ascii"),
        hashlib.sha256,
    ).digest()
    try:
        received_signature = _b64decode(signature_encoded)
        payload = json.loads(_b64decode(payload_encoded).decode("utf-8"))
    except (ValueError, json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not hmac.compare_digest(received_signature, expected_signature):
        return None
    try:
        expires_at = datetime.fromisoformat(payload["exp"])
    except (KeyError, ValueError):
        return None
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < datetime.now(UTC):
        return None
    return payload


def get_authenticated_username(cookie_value: str, secret: str) -> Optional[str]:
    payload = verify_session_token(cookie_value, secret)
    if not payload:
        return None
    return payload.get("sub")


def get_authenticated_role(cookie_value: str, secret: str) -> Optional[str]:
    payload = verify_session_token(cookie_value, secret)
    if not payload:
        return None
    return payload.get("role") or "admin"


def build_forbidden_response(message: str = "Insufficient permissions.") -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"detail": message},
    )


def is_auth_exempt_http_path(path: str) -> bool:
    return path in {
        "/api/health",
        "/api/health/ready",
        "/api/auth/login",
        "/api/auth/me",
        "/api/auth/logout",
        "/api/system/startup-wizard",
        "/api/system/startup-wizard/complete",
    }


def is_protected_http_path(path: str) -> bool:
    return path.startswith("/api") and not is_auth_exempt_http_path(path)


def build_unauthorized_response() -> JSONResponse:
    return JSONResponse(
        status_code=401,
        content={"detail": "Authentication required."},
    )


def apply_security_headers(response) -> None:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
