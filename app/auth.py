"""Authentication & Role-Based Access Control (RBAC) for ASTRA OS."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from typing import Any, Callable

from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.config import settings
from app.tools.database import get_connection

VALID_ROLES = ("admin", "operator", "customer")

ROLE_PERMISSIONS: dict[str, dict[str, bool]] = {
    "admin": {
        "can_chat": True,
        "can_view_metrics": True,
        "can_view_all_memory": True,
        "can_self_improve": True,
        "can_fault_inject": True,
        "can_manage_users": True,
    },
    "operator": {
        "can_chat": True,
        "can_view_metrics": True,
        "can_view_all_memory": True,
        "can_self_improve": True,
        "can_fault_inject": False,
        "can_manage_users": False,
    },
    "customer": {
        "can_chat": True,
        "can_view_metrics": True,
        "can_view_all_memory": False,
        "can_self_improve": False,
        "can_fault_inject": False,
        "can_manage_users": False,
    },
}

_PBKDF2_ITERATIONS = 120_000
_bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    id: str
    email: str
    full_name: str
    role: str
    customer_id: str | None = None
    jti: str | None = None
    exp: int | None = None

    @property
    def permissions(self) -> dict[str, bool]:
        return ROLE_PERMISSIONS.get(self.role, ROLE_PERMISSIONS["customer"])


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        _PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${_PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash."""
    try:
        algo, iter_str, salt, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except (ValueError, AttributeError):
        return False

    actual_hex = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(actual_hex, expected_hex)


def create_access_token(user: dict[str, Any], ttl_minutes: int | None = None) -> tuple[str, str, int]:
    """Create a signed HS256 JWT token for an authenticated user."""
    now = int(time.time())
    exp = now + (ttl_minutes or settings.auth_token_ttl_minutes) * 60
    jti = uuid.uuid4().hex
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user["id"],
        "email": user["email"],
        "name": user["full_name"],
        "role": user["role"],
        "customer_id": user.get("customer_id"),
        "jti": jti,
        "iat": now,
        "exp": exp,
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    signature = hmac.new(
        settings.auth_secret_key.encode("utf-8"),
        signing_input.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{signing_input}.{_b64url_encode(signature)}", jti, exp


def is_token_revoked(jti: str) -> bool:
    conn = get_connection()
    try:
        row = conn.execute("SELECT jti FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
        return row is not None
    finally:
        conn.close()


def revoke_token(jti: str, exp: int) -> None:
    conn = get_connection()
    try:
        now = int(time.time())
        conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now,))
        conn.execute(
            "INSERT OR IGNORE INTO revoked_tokens (jti, expires_at) VALUES (?, ?)",
            (jti, exp),
        )
        conn.commit()
    finally:
        conn.close()


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify JWT signature, expiry, and revocation status."""
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed token")
        signing_input = f"{parts[0]}.{parts[1]}"
        expected_sig = hmac.new(
            settings.auth_secret_key.encode("utf-8"),
            signing_input.encode("ascii"),
            hashlib.sha256,
        ).digest()
        actual_sig = _b64url_decode(parts[2])
        if not hmac.compare_digest(expected_sig, actual_sig):
            raise ValueError("Invalid token signature")
        payload = json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or malformed authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if int(payload.get("exp", 0)) < int(time.time()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )

    jti = payload.get("jti", "")
    if jti and is_token_revoked(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def _load_active_user(user_id: str, jti: str | None = None, exp: int | None = None) -> AuthenticatedUser:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, email, full_name, role, customer_id, is_active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()

    if not row or not row["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found or disabled",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return AuthenticatedUser(
        id=row["id"],
        email=row["email"],
        full_name=row["full_name"],
        role=row["role"],
        customer_id=row["customer_id"],
        jti=jti,
        exp=exp,
    )


def get_user_by_email(email: str) -> dict[str, Any] | None:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, email, full_name, password_hash, role, customer_id, is_active, created_at FROM users WHERE LOWER(email) = LOWER(?)",
            (email.strip(),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def extract_raw_token(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> str | None:
    if credentials and credentials.credentials:
        return credentials.credentials
    return request.cookies.get(settings.auth_cookie_name)


async def get_current_user(token: str | None = Depends(extract_raw_token)) -> AuthenticatedUser:
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(token)
    return _load_active_user(payload["sub"], jti=payload.get("jti"), exp=payload.get("exp"))


def require_roles(*allowed_roles: str) -> Callable[..., AuthenticatedUser]:
    """Dependency enforcing that the authenticated user holds one of the allowed roles."""

    async def _role_checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Forbidden: '{user.role}' role lacks permission. Required: {', '.join(allowed_roles)}.",
            )
        return user

    return _role_checker


async def authenticate_websocket(websocket: WebSocket) -> AuthenticatedUser | None:
    """Authenticate WebSocket connection via query token, Bearer header, or cookie."""
    token = websocket.query_params.get("token")
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header.split(" ", 1)[1].strip()
    if not token:
        token = websocket.cookies.get(settings.auth_cookie_name)

    if not token:
        return None
    try:
        payload = decode_access_token(token)
        return _load_active_user(payload["sub"], jti=payload.get("jti"), exp=payload.get("exp"))
    except HTTPException:
        return None
