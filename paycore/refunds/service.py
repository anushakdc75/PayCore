"""Transactional full and partial refund operations."""
from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from paycore.ledger.service import post_refund
from paycore.models.entities import PaymentIntent, Refund
from paycore.payments.service import PaymentNotFound, InvalidPaymentRequest
from paycore.payments.state_machine import InvalidPaymentTransition, transition
from paycore.webhooks.service import record_event
from paycore.security.audit import record_audit


class RefundNotFound(Exception):
    pass


class RefundLimitExceeded(Exception):
    pass


def create_refund(
    session: Session,
    merchant_id: UUID,
    payment_id: UUID,
    *,
    amount: Decimal,
    reason: str | None = None,
    commit: bool = True,
) -> Refund:
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
        raise InvalidPaymentRequest("Refund amount must be a finite positive Decimal")
    if amount.as_tuple().exponent < -4 or len(amount.as_tuple().digits) > 20:
        raise InvalidPaymentRequest("Refund amount supports at most 20 digits and 4 decimal places")

    # Lock the parent payment first. All refunds for a payment serialize on this
    # row in PostgreSQL, preventing two concurrent requests from exceeding it.
    payment = session.scalar(
        select(PaymentIntent).where(
            PaymentIntent.id == payment_id,
            PaymentIntent.user_id == merchant_id,
        ).with_for_update()
    )
    if payment is None:
        raise PaymentNotFound
    if payment.status not in {"captured", "partially_refunded"}:
        raise InvalidPaymentTransition(
            f"Payment in state {payment.status} cannot be refunded"
        )

    refunded_total = session.scalar(
        select(func.coalesce(func.sum(Refund.amount), 0)).where(
            Refund.payment_intent_id == payment.id,
            Refund.status == "succeeded",
        )
    )
    remaining = Decimal(payment.amount) - Decimal(refunded_total)
    if amount > remaining:
        raise RefundLimitExceeded(
            f"Refund exceeds remaining captured amount ({remaining} {payment.currency})"
        )

    refund = Refund(
        payment_intent_id=payment.id,
        amount=amount,
        currency=payment.currency,
        status="succeeded",
        reason=reason,
    )
    session.add(refund)
    session.flush()

    new_total = Decimal(refunded_total) + amount
    target = "refunded" if new_total == Decimal(payment.amount) else "partially_refunded"
    transition(payment, target)
    journal = post_refund(session, payment, refund.id, amount)
    refund.journal_transaction_id = journal.id
    record_event(session, "refund.created", "refund", refund.id,
                 {"refund_id": str(refund.id), "payment_intent_id": str(payment.id),
                  "amount": str(amount), "currency": payment.currency, "status": "succeeded"})
    record_audit(session, actor_user_id=merchant_id, action="refund.created",
                 resource_type="refund", resource_id=refund.id,
                 details={"payment_intent_id": str(payment.id), "amount": str(amount),
                          "currency": payment.currency})
    session.flush()

    if commit:
        session.commit()
        session.refresh(refund)
    return refund


def get_refund(session: Session, merchant_id: UUID, refund_id: UUID) -> Refund:
    refund = session.scalar(
        select(Refund)
        .join(PaymentIntent, PaymentIntent.id == Refund.payment_intent_id)
        .where(Refund.id == refund_id, PaymentIntent.user_id == merchant_id)
    )
    if refund is None:
        raise RefundNotFound
    return refund


def list_refunds(session: Session, merchant_id: UUID, payment_id: UUID) -> list[Refund]:
    payment = session.scalar(select(PaymentIntent).where(
        PaymentIntent.id == payment_id, PaymentIntent.user_id == merchant_id
    ))
    if payment is None:
        raise PaymentNotFound
    return list(session.scalars(
        select(Refund).where(Refund.payment_intent_id == payment_id)
        .order_by(Refund.created_at.desc())
    ))
