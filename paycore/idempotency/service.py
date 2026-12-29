"""Transactional idempotency primitives for merchant API mutations."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from paycore.models.entities import IdempotencyRecord


class IdempotencyConflict(Exception):
    """The key was reused for a different request or an unfinished operation."""


def request_fingerprint(operation: str, payload: dict[str, Any]) -> str:
    canonical = json.dumps(
        {"operation": operation, "payload": payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def execute_idempotent(
    session: Session,
    *,
    user_id: UUID,
    key: str,
    operation: str,
    payload: dict[str, Any],
    execute: Callable[[], Any],
    load_resource: Callable[[UUID], Any | None],
    response_status: int = 200,
) -> Any:
    """Run work and persist its replay pointer in the same DB transaction.

    A unique (user_id, idempotency_key) constraint arbitrates concurrent claims.
    The savepoint keeps a duplicate-key IntegrityError from poisoning the
    surrounding transaction. The operation callback must not commit.
    """
    if not key or len(key) > 255:
        raise ValueError("Idempotency-Key must contain 1 to 255 characters")
    fingerprint = request_fingerprint(operation, payload)

    # Python's sqlite3 driver does not automatically BEGIN for SAVEPOINT.
    # Explicitly open the outer transaction so rollback also removes the claim.
    connection = session.connection()
    if connection.dialect.name == "sqlite":
        raw_connection = connection.connection.driver_connection
        if not raw_connection.in_transaction:
            connection.exec_driver_sql("BEGIN")

    record = IdempotencyRecord(
        user_id=user_id,
        idempotency_key=key,
        operation=operation,
        request_fingerprint=fingerprint,
        response_status=None,
        response_body=None,
    )
    try:
        with session.begin_nested():
            session.add(record)
            session.flush()
    except IntegrityError:
        existing = session.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.user_id == user_id,
                IdempotencyRecord.idempotency_key == key,
            )
        )
        if existing is None:
            raise IdempotencyConflict("Idempotency key is currently being processed") from None
        if existing.request_fingerprint != fingerprint:
            raise IdempotencyConflict(
                "Idempotency-Key was already used with a different request"
            ) from None
        if existing.response_status is None or existing.resource_id is None:
            raise IdempotencyConflict("A request with this key is still processing") from None
        resource = load_resource(existing.resource_id)
        if resource is None:
            raise IdempotencyConflict("The original idempotent result is no longer available") from None
        return resource

    try:
        result = execute()
        resource_id = getattr(result, "id", None)
        if resource_id is None:
            raise RuntimeError("Idempotent operation must return a persisted resource")
        record.response_status = response_status
        record.response_body = {"id": str(resource_id)}
        record.resource_id = resource_id
        session.flush()
        session.commit()
        return result
    except Exception:
        session.rollback()
        raise
