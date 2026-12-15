"""Authentication, password hashing, JWT, and node credential utilities."""

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: str, email: str) -> str:
    """Issue a signed JWT access token."""
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=settings.jwt_access_token_expire_minutes
    )
    payload = {
        "sub": user_id,
        "email": email,
        "exp": expire,
        "iat": datetime.now(timezone.utc),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        return jwt.decode(
            token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm]
        )
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc


def hash_node_token(raw_token: str) -> str:
    """Derive a keyed SHA-256 digest for a worker node credential."""
    settings = get_settings()
    return hmac.new(
        settings.node_token_pepper.encode("utf-8"),
        raw_token.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_node_token() -> tuple[str, str]:
    """Generate a one-time node token and its stored digest."""
    raw_token = f"lnd_{secrets.token_urlsafe(32)}"
    return raw_token, hash_node_token(raw_token)


def verify_node_token(raw_token: str, expected_hash: str) -> bool:
    """Constant-time verification of a worker node credential."""
    candidate = hash_node_token(raw_token)
    return hmac.compare_digest(candidate, expected_hash)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Resolve the authenticated user from a Bearer JWT."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    payload = decode_access_token(credentials.credentials)
    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token payload.",
        )

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )
    return user



def make_connect_key(node_id: str, raw_token: str) -> str:
    """The key a user pastes into the worker: '<machine id>.<secret>'."""
    return f"{node_id}.{raw_token}"


def parse_connect_key(key: str | None) -> tuple[str, str] | None:
    if not key or "." not in key:
        return None
    node_id, _, token = key.strip().partition(".")
    if len(node_id) != 36 or not token:
        return None
    return node_id, token


async def authenticate_worker_key(db: AsyncSession, key: str | None):
    """Return the Node for a valid connect key, else None."""
    from app.models.node import Node

    parsed = parse_connect_key(key)
    if parsed is None:
        return None
    node_id, token = parsed
    node = (await db.execute(select(Node).where(Node.id == node_id))).scalar_one_or_none()
    if node is None or not verify_node_token(token, node.credential_hash):
        return None
    return node
