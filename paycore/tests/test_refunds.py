from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from paycore.idempotency.service import execute_idempotent
from paycore.ledger.service import get_account_balance
from paycore.models.entities import Account, JournalTransaction, LedgerEntry, PaymentIntent, Refund, User
from paycore.payments.service import confirm_payment, create_payment
from paycore.payments.state_machine import InvalidPaymentTransition
from paycore.refunds.service import RefundLimitExceeded, create_refund, list_refunds


def merchant(session):
    user = User(email=f"{uuid4()}@example.com", password_hash="unused", role="merchant")
    session.add(user)
    session.commit()
    return user


def captured_payment(session, user, amount=Decimal("100.00")):
    payment = create_payment(session, user.id, amount=amount, currency="USD")
    return confirm_payment(session, user.id, payment.id, "pm_sim_visa")


def test_partial_refund_updates_payment_and_posts_balanced_journal(sqlite_session):
    user = merchant(sqlite_session)
    payment = captured_payment(sqlite_session, user)
    refund = create_refund(
        sqlite_session, user.id, payment.id, amount=Decimal("30.25"), reason="customer_request"
    )
    sqlite_session.refresh(payment)

    assert refund.status == "succeeded"
    assert refund.currency == "USD"
    assert payment.status == "partially_refunded"
    journal = sqlite_session.get(JournalTransaction, refund.journal_transaction_id)
    entries = list(sqlite_session.scalars(select(LedgerEntry).where(
        LedgerEntry.journal_transaction_id == journal.id
    )))
    assert journal.status == "posted"
    assert len(entries) == 2
    assert sum(e.amount for e in entries if e.side == "debit") == Decimal("30.2500")
    assert sum(e.amount for e in entries if e.side == "credit") == Decimal("30.2500")
    assert {e.side for e in entries} == {"debit", "credit"}


def test_multiple_partial_refunds_then_full_refund(sqlite_session):
    user = merchant(sqlite_session)
    payment = captured_payment(sqlite_session, user)
    first = create_refund(sqlite_session, user.id, payment.id, amount=Decimal("25.00"))
    second = create_refund(sqlite_session, user.id, payment.id, amount=Decimal("35.00"))
    final = create_refund(sqlite_session, user.id, payment.id, amount=Decimal("40.00"))
    sqlite_session.refresh(payment)

    assert [first.amount, second.amount, final.amount] == [
        Decimal("25.00"), Decimal("35.00"), Decimal("40.00")
    ]
    assert payment.status == "refunded"
    assert len(list_refunds(sqlite_session, user.id, payment.id)) == 3
    assert sqlite_session.query(Refund).filter_by(payment_intent_id=payment.id).count() == 3


def test_refund_cannot_exceed_remaining_captured_amount(sqlite_session):
    user = merchant(sqlite_session)
    payment = captured_payment(sqlite_session, user, Decimal("50.00"))
    create_refund(sqlite_session, user.id, payment.id, amount=Decimal("35.00"))
    with pytest.raises(RefundLimitExceeded, match="remaining captured amount"):
        create_refund(sqlite_session, user.id, payment.id, amount=Decimal("15.01"))
    assert sqlite_session.query(Refund).filter_by(payment_intent_id=payment.id).count() == 1


def test_refund_rejects_non_captured_payment(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("10"), currency="USD")
    with pytest.raises(InvalidPaymentTransition):
        create_refund(sqlite_session, user.id, payment.id, amount=Decimal("1"))
    assert sqlite_session.query(Refund).count() == 0


def test_refund_ledger_balance_reverses_capture_balance(sqlite_session):
    user = merchant(sqlite_session)
    payment = captured_payment(sqlite_session, user, Decimal("80.00"))
    create_refund(sqlite_session, user.id, payment.id, amount=Decimal("30.00"))
    accounts = list(sqlite_session.scalars(select(Account).where(Account.owner_user_id == user.id)))
    balances = {a.code: get_account_balance(sqlite_session, a.id) for a in accounts}
    assert sorted(balances.values()) == [Decimal("50.0000"), Decimal("50.0000")]
    create_refund(sqlite_session, user.id, payment.id, amount=Decimal("50.00"))
    balances = {a.code: get_account_balance(sqlite_session, a.id) for a in accounts}
    assert sorted(balances.values()) == [Decimal("0.0000"), Decimal("0.0000")]


def test_refund_idempotency_replays_without_second_refund(sqlite_session):
    user = merchant(sqlite_session)
    payment = captured_payment(sqlite_session, user, Decimal("75.00"))
    payload = {"payment_id": str(payment.id), "amount": "20.00", "reason": "duplicate_test"}

    def run():
        return execute_idempotent(
            sqlite_session, user_id=user.id, key="refund-key-1", operation="payment.refund",
            payload=payload,
            execute=lambda: create_refund(
                sqlite_session, user.id, payment.id,
                amount=Decimal("20.00"), reason="duplicate_test", commit=False,
            ),
            load_resource=lambda rid: sqlite_session.get(Refund, rid),
            response_status=201,
        )

    first = run()
    second = run()
    assert first.id == second.id
    assert sqlite_session.query(Refund).filter_by(payment_intent_id=payment.id).count() == 1
    assert sqlite_session.query(JournalTransaction).filter_by(
        reference_type="payment_refund"
    ).count() == 1


def test_refund_amount_precision_is_limited_to_four_decimal_places(sqlite_session):
    user = merchant(sqlite_session)
    payment = captured_payment(sqlite_session, user)
    from paycore.payments.service import InvalidPaymentRequest
    with pytest.raises(InvalidPaymentRequest, match="4 decimal places"):
        create_refund(
            sqlite_session, user.id, payment.id, amount=Decimal("1.00001")
        )
    assert sqlite_session.query(Refund).count() == 0


def test_other_merchant_cannot_refund_payment(sqlite_session):
    owner, other = merchant(sqlite_session), merchant(sqlite_session)
    payment = captured_payment(sqlite_session, owner)
    from paycore.payments.service import PaymentNotFound
    with pytest.raises(PaymentNotFound):
        create_refund(sqlite_session, other.id, payment.id, amount=Decimal("1.00"))
    assert sqlite_session.query(Refund).count() == 0
