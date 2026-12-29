from decimal import Decimal
from uuid import uuid4
import pytest

from paycore.models.entities import Customer, PaymentAttempt, PaymentIntent, User
from paycore.payments.service import (
    PaymentNotFound, cancel_payment, capture_payment, confirm_payment, create_payment,
    retrieve_payment,
)
from paycore.payments.state_machine import InvalidPaymentTransition, transition

def merchant(session):
    user = User(email=f"{uuid4()}@example.com", password_hash="not-used", role="merchant")
    session.add(user)
    session.commit()
    return user

def test_create_payment_uses_decimal_and_requires_confirmation(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("125.5000"), currency="USD")
    assert payment.amount == Decimal("125.5000")
    assert payment.status == "requires_confirmation"

def test_automatic_confirmation_captures_once(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("10.00"), currency="USD")
    result = confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_visa")
    assert result.status == "captured"
    assert sqlite_session.query(PaymentAttempt).filter_by(payment_intent_id=payment.id).count() == 1
    with pytest.raises(InvalidPaymentTransition):
        confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_visa")

def test_manual_capture_flow(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("10.00"), currency="USD",
                             capture_method="manual")
    authorized = confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_visa")
    assert authorized.status == "authorized"
    captured = capture_payment(sqlite_session, user.id, payment.id)
    assert captured.status == "captured"

def test_declined_simulated_instrument_fails_payment(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("10.00"), currency="USD")
    result = confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_declined")
    assert result.status == "failed"

def test_cancel_and_reject_capture_after_cancel(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("10.00"), currency="USD")
    assert cancel_payment(sqlite_session, user.id, payment.id).status == "canceled"
    with pytest.raises(InvalidPaymentTransition):
        capture_payment(sqlite_session, user.id, payment.id)

def test_payment_cannot_be_retrieved_by_other_merchant(sqlite_session):
    owner, other = merchant(sqlite_session), merchant(sqlite_session)
    payment = create_payment(sqlite_session, owner.id, amount=Decimal("10.00"), currency="USD")
    with pytest.raises(PaymentNotFound):
        retrieve_payment(sqlite_session, other.id, payment.id)

def test_simulated_decline_state_cannot_be_reopened(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("10.00"), currency="USD")
    confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_declined")
    with pytest.raises(InvalidPaymentTransition):
        transition(payment, "captured")
