from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from paycore.idempotency.service import IdempotencyConflict, execute_idempotent
from paycore.models.entities import IdempotencyRecord, PaymentAttempt, PaymentIntent, User
from paycore.payments.service import confirm_payment, create_payment, retrieve_payment


def make_merchant(session):
    user = User(email=f"{uuid4()}@example.com", password_hash="unused", role="merchant")
    session.add(user)
    session.commit()
    return user


def replay_payment(session, user_id, resource_id):
    return retrieve_payment(session, user_id, resource_id)


def test_same_key_same_create_request_replays_original_payment(sqlite_session):
    user = make_merchant(sqlite_session)
    payload = {"amount": "19.9900", "currency": "USD", "capture_method": "automatic"}

    def run():
        return execute_idempotent(
            sqlite_session, user_id=user.id, key="create-1", operation="payment.create",
            payload=payload,
            execute=lambda: create_payment(
                sqlite_session, user.id, amount=Decimal("19.9900"), currency="USD", commit=False
            ),
            load_resource=lambda rid: replay_payment(sqlite_session, user.id, rid),
            response_status=201,
        )

    first = run()
    second = run()
    assert first.id == second.id
    assert sqlite_session.scalar(select(PaymentIntent).where(PaymentIntent.user_id == user.id)) is not None
    assert sqlite_session.query(PaymentIntent).filter_by(user_id=user.id).count() == 1
    record = sqlite_session.query(IdempotencyRecord).filter_by(user_id=user.id).one()
    assert record.response_status == 201
    assert record.resource_id == first.id


def test_same_key_different_payload_is_conflict(sqlite_session):
    user = make_merchant(sqlite_session)
    first_payload = {"amount": "10.00", "currency": "USD"}
    execute_idempotent(
        sqlite_session, user_id=user.id, key="same-key", operation="payment.create",
        payload=first_payload,
        execute=lambda: create_payment(
            sqlite_session, user.id, amount=Decimal("10.00"), currency="USD", commit=False
        ),
        load_resource=lambda rid: replay_payment(sqlite_session, user.id, rid),
    )
    with pytest.raises(IdempotencyConflict, match="different request"):
        execute_idempotent(
            sqlite_session, user_id=user.id, key="same-key", operation="payment.create",
            payload={"amount": "11.00", "currency": "USD"},
            execute=lambda: create_payment(
                sqlite_session, user.id, amount=Decimal("11.00"), currency="USD", commit=False
            ),
            load_resource=lambda rid: replay_payment(sqlite_session, user.id, rid),
        )
    assert sqlite_session.query(PaymentIntent).filter_by(user_id=user.id).count() == 1


def test_key_is_scoped_across_operations(sqlite_session):
    user = make_merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("5"), currency="USD")
    execute_idempotent(
        sqlite_session, user_id=user.id, key="shared", operation="payment.cancel",
        payload={"payment_id": str(payment.id)},
        execute=lambda: __import__("paycore.payments.service", fromlist=["cancel_payment"])
            .cancel_payment(sqlite_session, user.id, payment.id, commit=False),
        load_resource=lambda rid: replay_payment(sqlite_session, user.id, rid),
    )
    with pytest.raises(IdempotencyConflict):
        execute_idempotent(
            sqlite_session, user_id=user.id, key="shared", operation="payment.confirm",
            payload={"payment_id": str(payment.id), "token": "pm_sim_visa"},
            execute=lambda: confirm_payment(
                sqlite_session, user.id, payment.id, "pm_sim_visa", commit=False
            ),
            load_resource=lambda rid: replay_payment(sqlite_session, user.id, rid),
        )


def test_confirm_retry_does_not_create_second_attempt(sqlite_session):
    user = make_merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("20"), currency="USD")
    payload = {"payment_id": str(payment.id), "token": "pm_sim_visa"}

    def run():
        return execute_idempotent(
            sqlite_session, user_id=user.id, key="confirm-once", operation="payment.confirm",
            payload=payload,
            execute=lambda: confirm_payment(
                sqlite_session, user.id, payment.id, "pm_sim_visa", commit=False
            ),
            load_resource=lambda rid: replay_payment(sqlite_session, user.id, rid),
        )

    first, second = run(), run()
    assert first.id == second.id
    assert second.status == "captured"
    assert sqlite_session.query(PaymentAttempt).filter_by(payment_intent_id=payment.id).count() == 1


def test_failed_operation_rolls_back_idempotency_claim(sqlite_session):
    user = make_merchant(sqlite_session)

    def fail():
        raise RuntimeError("simulated failure")

    with pytest.raises(RuntimeError):
        execute_idempotent(
            sqlite_session, user_id=user.id, key="will-retry", operation="payment.create",
            payload={"amount": "0"},
            execute=fail,
            load_resource=lambda rid: None,
        )
    assert sqlite_session.query(IdempotencyRecord).filter_by(
        user_id=user.id, idempotency_key="will-retry"
    ).count() == 0
