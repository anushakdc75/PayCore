from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from paycore.ledger.service import (
    LedgerInvariantError, PostingLine, get_account_balance, post_journal, reverse_journal,
    validate_posting_lines,
)
from paycore.models.entities import Account, JournalTransaction, LedgerEntry, PaymentIntent, User
from paycore.payments.service import capture_payment, confirm_payment, create_payment


def merchant(session):
    user = User(email=f"{uuid4()}@example.com", password_hash="unused", role="merchant")
    session.add(user)
    session.commit()
    return user


def test_posting_lines_require_two_balanced_decimal_entries():
    account_a, account_b = uuid4(), uuid4()
    valid = [
        PostingLine(account_a, "debit", Decimal("12.3400"), "USD"),
        PostingLine(account_b, "credit", Decimal("12.3400"), "USD"),
    ]
    validate_posting_lines(valid, "USD")
    with pytest.raises(LedgerInvariantError, match="unbalanced"):
        validate_posting_lines([
            valid[0], PostingLine(account_b, "credit", Decimal("12.33"), "USD")
        ], "USD")
    with pytest.raises(LedgerInvariantError, match="at least two"):
        validate_posting_lines([valid[0]], "USD")
    with pytest.raises(LedgerInvariantError, match="Decimal"):
        validate_posting_lines([
            PostingLine(account_a, "debit", 12.34, "USD"),
            valid[1],
        ], "USD")


def test_automatic_capture_posts_balanced_double_entry_journal(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(
        sqlite_session, user.id, amount=Decimal("125.5000"), currency="USD"
    )
    result = confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_visa")
    assert result.status == "captured"

    journal = sqlite_session.scalar(select(JournalTransaction).where(
        JournalTransaction.reference_type == "payment_capture",
        JournalTransaction.reference_id == payment.id,
    ))
    assert journal is not None
    assert journal.status == "posted"
    entries = list(sqlite_session.scalars(select(LedgerEntry).where(
        LedgerEntry.journal_transaction_id == journal.id
    )))
    assert len(entries) == 2
    assert sum(e.amount for e in entries if e.side == "debit") == Decimal("125.5000")
    assert sum(e.amount for e in entries if e.side == "credit") == Decimal("125.5000")
    assert {e.side for e in entries} == {"debit", "credit"}
    assert all(e.currency == "USD" for e in entries)
    accounts = {
        account.id: account for account in sqlite_session.scalars(
            select(Account).where(Account.id.in_([e.account_id for e in entries]))
        )
    }
    for entry in entries:
        expected = Decimal("125.5000") if entry.side == "debit" else Decimal("125.5000")
        assert get_account_balance(sqlite_session, entry.account_id) == expected


def test_manual_capture_posts_only_when_captured(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(
        sqlite_session, user.id, amount=Decimal("20.00"),
        currency="EUR", capture_method="manual",
    )
    authorized = confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_visa")
    assert authorized.status == "authorized"
    assert sqlite_session.query(JournalTransaction).count() == 0

    captured = capture_payment(sqlite_session, user.id, payment.id)
    assert captured.status == "captured"
    journal = sqlite_session.query(JournalTransaction).one()
    assert journal.currency == "EUR"
    assert sqlite_session.query(LedgerEntry).filter_by(
        journal_transaction_id=journal.id
    ).count() == 2


def test_declined_payment_does_not_post_ledger(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("9"), currency="USD")
    confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_declined")
    assert sqlite_session.query(JournalTransaction).count() == 0
    assert sqlite_session.query(Account).count() == 0


def test_reversal_is_compensating_and_idempotent(sqlite_session):
    user = merchant(sqlite_session)
    payment = create_payment(sqlite_session, user.id, amount=Decimal("31.25"), currency="USD")
    confirm_payment(sqlite_session, user.id, payment.id, "pm_sim_visa")
    original = sqlite_session.query(JournalTransaction).filter_by(
        reference_type="payment_capture"
    ).one()
    original_entry_ids = {
        entry.id for entry in sqlite_session.query(LedgerEntry).filter_by(
            journal_transaction_id=original.id
        )
    }

    reversal = reverse_journal(sqlite_session, original.id, reason="test correction")
    sqlite_session.commit()
    assert reversal.status == "posted"
    assert reversal.reversal_of_id == original.id
    assert original.status == "posted"
    assert original_entry_ids == {
        entry.id for entry in sqlite_session.query(LedgerEntry).filter_by(
            journal_transaction_id=original.id
        )
    }
    reverse_entries = list(sqlite_session.query(LedgerEntry).filter_by(
        journal_transaction_id=reversal.id
    ))
    assert len(reverse_entries) == 2
    original_entries = list(sqlite_session.query(LedgerEntry).filter_by(
        journal_transaction_id=original.id
    ))
    assert sorted(e.side for e in reverse_entries) == ["credit", "debit"]
    assert sum(e.amount for e in reverse_entries if e.side == "debit") == Decimal("31.2500")
    assert sum(e.amount for e in reverse_entries if e.side == "credit") == Decimal("31.2500")
    for account_id in {e.account_id for e in original_entries}:
        assert get_account_balance(sqlite_session, account_id) == Decimal("0.0000")
    again = reverse_journal(sqlite_session, original.id, reason="retry")
    assert again.id == reversal.id


def test_ledger_rejects_cross_currency_entries(sqlite_session):
    user = merchant(sqlite_session)
    usd = Account(owner_user_id=user.id, code=f"usd_{uuid4().hex}", name="USD", account_type="asset",
                  normal_balance="debit", currency="USD", is_system=False)
    eur = Account(owner_user_id=user.id, code=f"eur_{uuid4().hex}", name="EUR", account_type="asset",
                  normal_balance="debit", currency="EUR", is_system=False)
    sqlite_session.add_all([usd, eur])
    sqlite_session.flush()
    with pytest.raises(LedgerInvariantError, match="currency"):
        post_journal(
            sqlite_session, reference_type="test", reference_id=uuid4(),
            description="cross currency", currency="USD",
            lines=[
                PostingLine(usd.id, "debit", Decimal("1"), "USD"),
                PostingLine(eur.id, "credit", Decimal("1"), "USD"),
            ],
        )
    sqlite_session.rollback()
