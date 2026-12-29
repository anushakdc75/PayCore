"""Transactional outbox and webhook delivery worker primitives."""
from __future__ import annotations
import json
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.core.config import get_settings
from paycore.models.entities import OutboxEvent, WebhookDelivery, WebhookEndpoint, WebhookEvent
from paycore.webhooks.signing import sign_payload

MAX_ATTEMPTS = 8
MAX_BACKOFF_SECONDS = 3600

def _fernet() -> Fernet:
    # Derive an application-scoped key. Production deployments should inject a KMS-managed key.
    import base64, hashlib
    raw = get_settings().jwt_secret.get_secret_value().encode()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"paycore-webhook-v1:" + raw).digest()))

def encrypt_secret(secret: str) -> bytes:
    return _fernet().encrypt(secret.encode())

def decrypt_secret(ciphertext: bytes) -> bytes:
    return _fernet().decrypt(ciphertext)

def record_event(session: Session, event_type: str, aggregate_type: str, aggregate_id: UUID,
                 data: dict) -> OutboxEvent:
    event = OutboxEvent(topic=event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id,
                        payload={"data": data})
    session.add(event)
    session.flush()
    return event

def create_endpoint(session: Session, user_id: UUID, url: str, events: list[str],
                    secret: str | None = None) -> tuple[WebhookEndpoint, str]:
    import secrets
    signing_secret = secret or ("whsec_" + secrets.token_urlsafe(32))
    endpoint = WebhookEndpoint(user_id=user_id, url=url, signing_secret_encrypted=encrypt_secret(signing_secret),
                               enabled=True, subscribed_events=events or ["*"])
    session.add(endpoint)
    session.flush()
    return endpoint, signing_secret

def publish_outbox(session: Session, *, limit: int = 100, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    query = (select(OutboxEvent).where(OutboxEvent.published_at.is_(None))
             .order_by(OutboxEvent.created_at, OutboxEvent.id).limit(limit).with_for_update(skip_locked=True))
    rows = list(session.scalars(query))
    for outbox in rows:
        # Unique delivery(event, endpoint) prevents duplicate fan-out on retried workers.
        event = WebhookEvent(event_type=outbox.topic, aggregate_type=outbox.aggregate_type,
                             aggregate_id=outbox.aggregate_id,
                             payload={"id": str(outbox.id), "type": outbox.topic,
                                      "created": int(now.timestamp()), "data": outbox.payload.get("data", {})})
        session.add(event)
        session.flush()
        endpoints = session.scalars(select(WebhookEndpoint).where(WebhookEndpoint.enabled.is_(True)))
        for endpoint in endpoints:
            if "*" in (endpoint.subscribed_events or []) or outbox.topic in (endpoint.subscribed_events or []):
                session.add(WebhookDelivery(event_id=event.id, endpoint_id=endpoint.id,
                                            status="pending", attempt_count=0, next_attempt_at=now))
        outbox.published_at = now
        outbox.attempts += 1
    session.flush()
    return len(rows)

def deliver_due(session: Session, sender: Callable, *, limit: int = 50,
                now: datetime | None = None) -> dict[str, int]:
    """Deliver due rows via sender(url, body, headers); sender returns an HTTP status code."""
    now = now or datetime.now(timezone.utc)
    rows = list(session.scalars(
        select(WebhookDelivery).where(WebhookDelivery.status.in_(["pending", "retrying"]),
            WebhookDelivery.next_attempt_at <= now)
        .order_by(WebhookDelivery.next_attempt_at).limit(limit).with_for_update(skip_locked=True)
    ))
    counts = {"delivered": 0, "retrying": 0, "dead": 0}
    for delivery in rows:
        endpoint = session.get(WebhookEndpoint, delivery.endpoint_id)
        event = session.get(WebhookEvent, delivery.event_id)
        if endpoint is None or event is None or not endpoint.enabled:
            delivery.status = "dead"
            delivery.last_error = "Endpoint disabled or missing"
            counts["dead"] += 1
            continue
        body = json.dumps(event.payload, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()
        timestamp = int(now.timestamp())
        headers = {"Content-Type": "application/json", "X-PayCore-Event-Id": str(event.id),
                   "X-PayCore-Signature": sign_payload(decrypt_secret(endpoint.signing_secret_encrypted), body, timestamp)}
        delivery.attempt_count += 1
        try:
            status = int(sender(endpoint.url, body, headers))
            delivery.last_status_code = status
            if 200 <= status < 300:
                delivery.status = "delivered"
                delivery.delivered_at = now
                delivery.last_error = None
                counts["delivered"] += 1
                continue
            delivery.last_error = f"HTTP {status}"
        except Exception as exc:  # transport errors are retried; details are truncated before persistence
            delivery.last_error = str(exc)[:1000]
        if delivery.attempt_count >= MAX_ATTEMPTS:
            delivery.status = "dead"
            counts["dead"] += 1
        else:
            delivery.status = "retrying"
            delay = min(2 ** delivery.attempt_count, MAX_BACKOFF_SECONDS)
            delivery.next_attempt_at = now + timedelta(seconds=delay)
            counts["retrying"] += 1
    session.flush()
    return counts
