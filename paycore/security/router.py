from datetime import datetime, timedelta, timezone
from uuid import UUID
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.models.entities import ApiKey, User
from paycore.security.api_keys import create_api_key, revoke_api_key
from paycore.security.audit import record_audit

router = APIRouter(prefix="/v1/api-keys", tags=["API keys"])

class CreateKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    expires_in_days: int | None = Field(default=None, ge=1, le=365)

@router.post("", status_code=201)
def create_key(body: CreateKeyRequest, request: Request,
               session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    expiry = datetime.now(timezone.utc) + timedelta(days=body.expires_in_days) if body.expires_in_days else None
    record, token = create_api_key(session, user, body.name, expiry)
    record_audit(session, actor_user_id=user.id, action="api_key.created", resource_type="api_key",
                 resource_id=record.id, request_id=getattr(request.state, "request_id", None),
                 details={"name": body.name, "key_prefix": record.key_prefix})
    session.commit()
    return {"id": str(record.id), "name": record.name, "key_prefix": record.key_prefix,
            "expires_at": record.expires_at, "api_key": token,
            "warning": "Copy this key now. It cannot be retrieved again."}

@router.get("")
def list_keys(session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    rows = session.scalars(select(ApiKey).where(ApiKey.user_id == user.id)
                           .order_by(ApiKey.created_at.desc()))
    return [{"id": str(row.id), "name": row.name, "key_prefix": row.key_prefix,
             "created_at": row.created_at, "last_used_at": row.last_used_at,
             "expires_at": row.expires_at, "revoked": row.revoked_at is not None} for row in rows]

@router.delete("/{key_id}", status_code=204)
def delete_key(key_id: UUID, request: Request, session: Session = Depends(get_session),
               user: User = Depends(get_current_user)):
    if not revoke_api_key(session, user.id, key_id):
        raise HTTPException(404, "API key not found")
    record_audit(session, actor_user_id=user.id, action="api_key.revoked", resource_type="api_key",
                 resource_id=key_id, request_id=getattr(request.state, "request_id", None))
    session.commit()
    return None
