"""Double-entry ledger posting, validation, and immutable reversals."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from paycore.models.entities import (
    Account, JournalTransaction, LedgerEntry, PaymentIntent, User,
)


class LedgerInvariantError(ValueError):
    """A journal violates a financial or structural invariant."""


@dataclass(frozen=True)
class PostingLine:
    account_id: UUID
    side: str
    amount: Decimal
    currency: str
    description: str | None = None


def validate_posting_lines(lines: list[PostingLine], journal_currency: str) -> None:
    if len(lines) < 2:
        raise LedgerInvariantError("A journal requires at least two ledger entries")
    if not journal_currency.isalpha() or len(journal_currency) != 3 or journal_currency != journal_currency.upper():
        raise LedgerInvariantError("Journal currency must be a three-letter uppercase code")
    debit = Decimal("0")
    credit = Decimal("0")
    for line in lines:
        if line.side not in {"debit", "credit"}:
            raise LedgerInvariantError("Ledger side must be debit or credit")
        if not isinstance(line.amount, Decimal) or not line.amount.is_finite() or line.amount <= 0:
            raise LedgerInvariantError("Ledger amounts must be finite positive Decimal values")
        if line.currency != journal_currency:
            raise LedgerInvariantError("Every entry must use the journal currency")
        if line.side == "debit":
            debit += line.amount
        else:
            credit += line.amount
    if debit != credit:
        raise LedgerInvariantError(f"Journal is unbalanced: debits={debit}, credits={credit}")


def post_journal(
    session: Session,
    *,
    reference_type: str,
    reference_id: UUID,
    description: str,
    currency: str,
    lines: list[PostingLine],
    reversal_of_id: UUID | None = None,
) -> JournalTransaction:
    """Create and post one balanced journal in the caller's transaction."""
    validate_posting_lines(lines, currency)
    existing = session.scalar(select(JournalTransaction).where(
        JournalTransaction.reference_type == reference_type,
        JournalTransaction.reference_id == reference_id,
    ).with_for_update())
    if existing is not None:
        if existing.status not in {"posted", "reversed"}:
            raise LedgerInvariantError("Existing journal is not posted")
        return existing

    account_ids = {line.account_id for line in lines}
    accounts = list(session.scalars(select(Account).where(Account.id.in_(account_ids)).with_for_update()))
    if len(accounts) != len(account_ids):
        raise LedgerInvariantError("Every ledger entry must reference an existing account")
    account_by_id = {account.id: account for account in accounts}
    for line in lines:
        account = account_by_id[line.account_id]
        if account.currency != currency:
            raise LedgerInvariantError("Ledger entry currency must match its account currency")

    journal = JournalTransaction(
        reference_type=reference_type,
        reference_id=reference_id,
        description=description,
        currency=currency,
        status="draft",
        reversal_of_id=reversal_of_id,
    )
    session.add(journal)
    session.flush()
    for line in lines:
        session.add(LedgerEntry(
            journal_transaction_id=journal.id,
            account_id=line.account_id,
            side=line.side,
            amount=line.amount,
            currency=line.currency,
            description=line.description,
        ))
    session.flush()

    # Validate persisted rows as well as the input DTOs before posting.
    persisted = list(session.scalars(select(LedgerEntry).where(
        LedgerEntry.journal_transaction_id == journal.id
    )))
    persisted_lines = [
        PostingLine(e.account_id, e.side, e.amount, e.currency, e.description)
        for e in persisted
    ]
    validate_posting_lines(persisted_lines, currency)
    journal.status = "posted"
    journal.posted_at = datetime.now(timezone.utc)
    session.flush()
    return journal


def _merchant_accounts(session: Session, merchant_id: UUID, currency: str) -> tuple[Account, Account]:
    # Locking the merchant row serializes first-time account provisioning for
    # this merchant, preventing two requests from racing on unique account codes.
    merchant = session.scalar(select(User).where(User.id == merchant_id).with_for_update())
    if merchant is None:
        raise LedgerInvariantError("Merchant does not exist")
    prefix = f"m_{merchant_id.hex}_{currency}"
    clearing_code = f"{prefix}_clearing"
    payable_code = f"{prefix}_payable"
    accounts = {
        a.code: a for a in session.scalars(select(Account).where(
            Account.code.in_([clearing_code, payable_code])
        ).with_for_update())
    }
    clearing = accounts.get(clearing_code)
    payable = accounts.get(payable_code)
    if clearing is None:
        clearing = Account(
            owner_user_id=merchant_id, code=clearing_code,
            name=f"{currency} processor clearing", account_type="asset",
            normal_balance="debit", currency=currency, is_system=True,
        )
        session.add(clearing)
    if payable is None:
        payable = Account(
            owner_user_id=merchant_id, code=payable_code,
            name=f"{currency} merchant payable", account_type="liability",
            normal_balance="credit", currency=currency, is_system=True,
        )
        session.add(payable)
    session.flush()
    return clearing, payable


def post_payment_capture(session: Session, payment: PaymentIntent) -> JournalTransaction:
    """Recognize captured funds: Dr processor clearing / Cr merchant payable."""
    if payment.status != "captured":
        raise LedgerInvariantError("Only captured payments can be posted to the ledger")
    clearing, payable = _merchant_accounts(session, payment.user_id, payment.currency)
    amount = Decimal(payment.amount)
    return post_journal(
        session,
        reference_type="payment_capture",
        reference_id=payment.id,
        description=f"Captured payment {payment.id}",
        currency=payment.currency,
        lines=[
            PostingLine(clearing.id, "debit", amount, payment.currency, "Processor funds receivable"),
            PostingLine(payable.id, "credit", amount, payment.currency, "Amount owed to merchant"),
        ],
    )


def reverse_journal(session: Session, journal_id: UUID, *, reason: str) -> JournalTransaction:
    """Post a compensating journal; never edit or delete the original entries."""
    original = session.scalar(select(JournalTransaction).where(
        JournalTransaction.id == journal_id
    ).with_for_update())
    if original is None:
        raise LedgerInvariantError("Journal not found")
    if original.status != "posted":
        raise LedgerInvariantError("Only a posted journal can be reversed")
    existing = session.scalar(select(JournalTransaction).where(
        JournalTransaction.reference_type == "journal_reversal",
        JournalTransaction.reference_id == original.id,
    ).with_for_update())
    if existing is not None:
        return existing

    original_entries = list(session.scalars(select(LedgerEntry).where(
        LedgerEntry.journal_transaction_id == original.id
    ).order_by(LedgerEntry.id)))
    lines = [
        PostingLine(
            account_id=entry.account_id,
            side="credit" if entry.side == "debit" else "debit",
            amount=entry.amount,
            currency=entry.currency,
            description=f"Reversal: {reason}",
        )
        for entry in original_entries
    ]
    return post_journal(
        session,
        reference_type="journal_reversal",
        reference_id=original.id,
        description=f"Reversal of journal {original.id}: {reason}",
        currency=original.currency,
        lines=lines,
        reversal_of_id=original.id,
    )


def get_account_balance(session: Session, account_id: UUID) -> Decimal:
    """Return the posted balance in the account's normal-balance direction."""
    account = session.scalar(select(Account).where(Account.id == account_id))
    if account is None:
        raise LedgerInvariantError("Account not found")
    totals = session.execute(
        select(
            func.coalesce(func.sum(
                LedgerEntry.amount
            ).filter(LedgerEntry.side == "debit"), 0),
            func.coalesce(func.sum(
                LedgerEntry.amount
            ).filter(LedgerEntry.side == "credit"), 0),
        )
        .join(JournalTransaction, JournalTransaction.id == LedgerEntry.journal_transaction_id)
        .where(
            LedgerEntry.account_id == account_id,
            JournalTransaction.status == "posted",
        )
    ).one()
    debits, credits = Decimal(totals[0]), Decimal(totals[1])
    return debits - credits if account.normal_balance == "debit" else credits - debits


def post_refund(session: Session, payment: PaymentIntent, refund_id: UUID, amount: Decimal) -> JournalTransaction:
    """Reverse the merchant payable and processor clearing for a refund."""
    if payment.status not in {"partially_refunded", "refunded"}:
        raise LedgerInvariantError("Only refunded payments can post refund accounting")
    clearing, payable = _merchant_accounts(session, payment.user_id, payment.currency)
    return post_journal(
        session,
        reference_type="payment_refund",
        reference_id=refund_id,
        description=f"Refund {refund_id} for payment {payment.id}",
        currency=payment.currency,
        lines=[
            PostingLine(payable.id, "debit", amount, payment.currency, "Reduce amount owed to merchant"),
            PostingLine(clearing.id, "credit", amount, payment.currency, "Reduce processor funds receivable"),
        ],
    )
