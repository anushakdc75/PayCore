"""Small audit helper; avoid recording credentials, tokens, or payment secrets."""
from uuid import UUID
from sqlalchemy.orm import Session
from paycore.models.entities import AuditLog

def record_audit(session: Session, *, actor_user_id: UUID | None, action: str,
                 resource_type: str, resource_id: UUID | None = None,
                 request_id: str | None = None, details: dict | None = None) -> AuditLog:
    row = AuditLog(actor_user_id=actor_user_id, action=action, resource_type=resource_type,
                   resource_id=resource_id, request_id=request_id, details=details or {})
    session.add(row)
    session.flush()
    return row
