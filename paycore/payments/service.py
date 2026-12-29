from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from paycore.auth.tenancy import get_customer_for_merchant
from paycore.models.entities import PaymentAttempt, PaymentIntent
from paycore.ledger.service import post_payment_capture
from paycore.webhooks.service import record_event
from paycore.security.audit import record_audit
from paycore.payments.state_machine import InvalidPaymentTransition, transition

class PaymentNotFound(Exception):
    pass

class InvalidPaymentRequest(Exception):
    pass

class PaymentDeclined(Exception):
    pass

def create_payment(session: Session, merchant_id: UUID, *, amount: Decimal, currency: str,
                   customer_id: UUID | None = None, capture_method: str = "automatic",
                   description: str | None = None, metadata: dict | None = None,
                   commit: bool = True) -> PaymentIntent:
    if amount <= Decimal("0"):
        raise InvalidPaymentRequest("Payment amount must be positive")
    if currency != currency.upper() or len(currency) != 3 or not currency.isalpha():
        raise InvalidPaymentRequest("Currency must be a three-letter uppercase code")
    if capture_method not in {"automatic", "manual"}:
        raise InvalidPaymentRequest("Capture method must be automatic or manual")
    if customer_id is not None:
        get_customer_for_merchant(session, customer_id, merchant_id)
    payment = PaymentIntent(user_id=merchant_id, customer_id=customer_id, amount=amount,
                            currency=currency, status="requires_confirmation",
                            capture_method=capture_method, description=description,
                            metadata_json=metadata or {})
    session.add(payment)
    session.flush()
    record_audit(session, actor_user_id=merchant_id, action="payment.created",
                 resource_type="payment_intent", resource_id=payment.id,
                 details={"amount": str(amount), "currency": currency, "capture_method": capture_method})
    if commit:
        session.commit()
        session.refresh(payment)
    else:
        session.flush()
    return payment

def _get_locked_payment(session: Session, merchant_id: UUID, payment_id: UUID) -> PaymentIntent:
    payment = session.scalar(
        select(PaymentIntent).where(PaymentIntent.id == payment_id,
                                    PaymentIntent.user_id == merchant_id).with_for_update()
    )
    if payment is None:
        raise PaymentNotFound
    return payment

def confirm_payment(session: Session, merchant_id: UUID, payment_id: UUID,
                    payment_method_token: str, *, commit: bool = True) -> PaymentIntent:
    if not payment_method_token.startswith("pm_sim_"):
        raise InvalidPaymentRequest("Only simulated payment method tokens are accepted")
    payment = _get_locked_payment(session, merchant_id, payment_id)
    current = payment.status.value if hasattr(payment.status, "value") else payment.status
    if current not in {"requires_confirmation"}:
        raise InvalidPaymentTransition(f"Payment in state {current} cannot be confirmed")
    attempt_number = session.scalar(
        select(func.coalesce(func.max(PaymentAttempt.attempt_number), 0))
        .where(PaymentAttempt.payment_intent_id == payment.id)
    ) + 1
    if payment_method_token == "pm_sim_declined":
        attempt = PaymentAttempt(payment_intent_id=payment.id, attempt_number=attempt_number,
                                 status="failed", failure_code="card_declined",
                                 failure_message="Simulated payment method declined")
        session.add(attempt)
        transition(payment, "failed")
    else:
        attempt = PaymentAttempt(payment_intent_id=payment.id, attempt_number=attempt_number,
                                 status="succeeded", provider_reference=f"sim_{payment.id.hex}_{attempt_number}")
        session.add(attempt)
        target = "authorized" if payment.capture_method == "manual" else "captured"
        transition(payment, target)
        if target == "captured":
            post_payment_capture(session, payment)
            record_event(session, "payment.captured", "payment_intent", payment.id,
                         {"payment_intent_id": str(payment.id), "amount": str(payment.amount),
                          "currency": payment.currency, "status": "captured"})
    record_audit(session, actor_user_id=merchant_id, action=f"payment.{payment.status}",
                 resource_type="payment_intent", resource_id=payment.id,
                 details={"status": str(payment.status)})
    if commit:
        session.commit()
        session.refresh(payment)
    else:
        session.flush()
    return payment

def authorize_payment(session: Session, merchant_id: UUID, payment_id: UUID,
                      payment_method_token: str, *, commit: bool = True) -> PaymentIntent:
    payment = _get_locked_payment(session, merchant_id, payment_id)
    if payment.capture_method != "manual":
        raise InvalidPaymentRequest("Authorization-only flow requires manual capture")
    return confirm_payment(session, merchant_id, payment_id, payment_method_token, commit=commit)

def capture_payment(session: Session, merchant_id: UUID, payment_id: UUID, *, commit: bool = True) -> PaymentIntent:
    payment = _get_locked_payment(session, merchant_id, payment_id)
    transition(payment, "captured")
    post_payment_capture(session, payment)
    record_event(session, "payment.captured", "payment_intent", payment.id,
                 {"payment_intent_id": str(payment.id), "amount": str(payment.amount),
                  "currency": payment.currency, "status": "captured"})
    record_audit(session, actor_user_id=merchant_id, action="payment.captured",
                 resource_type="payment_intent", resource_id=payment.id,
                 details={"amount": str(payment.amount), "currency": payment.currency})
    if commit:
        session.commit()
        session.refresh(payment)
    else:
        session.flush()
    return payment

def cancel_payment(session: Session, merchant_id: UUID, payment_id: UUID, *, commit: bool = True) -> PaymentIntent:
    payment = _get_locked_payment(session, merchant_id, payment_id)
    transition(payment, "canceled")
    record_audit(session, actor_user_id=merchant_id, action="payment.canceled",
                 resource_type="payment_intent", resource_id=payment.id)
    if commit:
        session.commit()
        session.refresh(payment)
    else:
        session.flush()
    return payment

def retrieve_payment(session: Session, merchant_id: UUID, payment_id: UUID) -> PaymentIntent:
    payment = session.scalar(select(PaymentIntent).where(PaymentIntent.id == payment_id,
                                                         PaymentIntent.user_id == merchant_id))
    if payment is None:
        raise PaymentNotFound
    return payment

def list_payments(session: Session, merchant_id: UUID, limit: int = 50, offset: int = 0):
    return list(session.scalars(
        select(PaymentIntent).where(PaymentIntent.user_id == merchant_id)
        .order_by(PaymentIntent.created_at.desc()).limit(min(limit, 100)).offset(offset)
    ))
