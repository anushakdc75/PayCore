from uuid import UUID
from pydantic import BaseModel, Field, HttpUrl
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.models.entities import User, WebhookEndpoint
from paycore.webhooks.service import create_endpoint

router = APIRouter(prefix="/v1/webhook-endpoints", tags=["webhooks"])

class EndpointCreate(BaseModel):
    url: HttpUrl
    events: list[str] = Field(default_factory=lambda: ["*"], max_length=50)

class EndpointResponse(BaseModel):
    id: UUID
    url: str
    enabled: bool
    subscribed_events: list[str]

@router.post("", status_code=201)
def register_endpoint(body: EndpointCreate, session: Session = Depends(get_session),
                      user: User = Depends(get_current_user)):
    if user.role != "merchant":
        raise HTTPException(403, "Merchant role required")
    endpoint, secret = create_endpoint(session, user.id, str(body.url), body.events)
    session.commit()
    return {"id": str(endpoint.id), "url": endpoint.url, "enabled": endpoint.enabled,
            "events": endpoint.subscribed_events, "signing_secret": secret,
            "warning": "Store this signing secret now; it is returned only at creation."}

@router.get("", response_model=list[EndpointResponse])
def list_endpoints(session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    rows = session.scalars(select(WebhookEndpoint).where(WebhookEndpoint.user_id == user.id)
                           .order_by(WebhookEndpoint.created_at.desc()))
    return [EndpointResponse(id=row.id, url=row.url, enabled=row.enabled,
                             subscribed_events=row.subscribed_events) for row in rows]
