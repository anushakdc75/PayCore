"""One-time-secret API keys; only SHA-256 digests are persisted."""
from __future__ import annotations
import hashlib, secrets
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.models.entities import ApiKey, User

def digest_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()

def create_api_key(session: Session, user: User, name: str, expires_at=None) -> tuple[ApiKey, str]:
    token = "pc_live_" + secrets.token_urlsafe(32)
    record = ApiKey(user_id=user.id, name=name, key_prefix=token[:14],
                    key_hash=digest_key(token), expires_at=expires_at)
    session.add(record)
    session.flush()
    return record, token

def authenticate_api_key(session: Session, token: str) -> User | None:
    if not token.startswith("pc_live_") or len(token) > 128:
        return None
    prefix = token[:14]
    record = session.scalar(select(ApiKey).where(ApiKey.key_prefix == prefix,
        ApiKey.key_hash == digest_key(token), ApiKey.revoked_at.is_(None)))
    if record is None:
        return None
    now = datetime.now(timezone.utc)
    if record.expires_at is not None:
        expiry = record.expires_at
        if expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=timezone.utc)
        if expiry <= now:
            return None
    record.last_used_at = now
    return session.get(User, record.user_id)

def revoke_api_key(session: Session, user_id, key_id) -> bool:
    record = session.scalar(select(ApiKey).where(ApiKey.id == key_id, ApiKey.user_id == user_id))
    if record is None or record.revoked_at is not None:
        return False
    record.revoked_at = datetime.now(timezone.utc)
    return True
