"""Merchant payout lifecycle backed by the double-entry ledger."""
from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.models.entities import Payout, User
from paycore.ledger.service import _merchant_accounts, get_account_balance, post_journal, reverse_journal, PostingLine, LedgerInvariantError

class PayoutConflict(ValueError): pass

def create_payout(session: Session, *, merchant_id: UUID, amount: Decimal, currency: str,
                  destination_reference: str, idempotency_key: str) -> Payout:
    merchant = session.scalar(select(User).where(User.id == merchant_id).with_for_update())
    if merchant is None: raise LookupError("Merchant not found")
    existing = session.scalar(select(Payout).where(Payout.user_id == merchant_id,
        Payout.idempotency_key == idempotency_key).with_for_update())
    if existing:
        if existing.amount != amount or existing.currency != currency or existing.destination_reference != destination_reference:
            raise PayoutConflict("Idempotency key was already used with a different payout request")
        return existing
    if not isinstance(amount, Decimal) or not amount.is_finite() or amount <= 0:
        raise ValueError("Payout amount must be a finite positive Decimal")
    if len(currency) != 3 or currency != currency.upper(): raise ValueError("Invalid currency")
    clearing, payable = _merchant_accounts(session, merchant_id, currency)
    available = get_account_balance(session, payable.id)
    if amount > available: raise PayoutConflict("Payout exceeds available merchant payable balance")
    payout_id = __import__("uuid").uuid4()
    journal = post_journal(session, reference_type="merchant_payout", reference_id=payout_id,
        description=f"Merchant payout {payout_id}", currency=currency,
        lines=[PostingLine(payable.id, "debit", amount, currency, "Merchant payout"),
               PostingLine(clearing.id, "credit", amount, currency, "Funds sent to payout processor")])
    payout = Payout(id=payout_id, user_id=merchant_id, amount=amount, currency=currency,
        destination_reference=destination_reference, idempotency_key=idempotency_key, status="pending",
        journal_transaction_id=journal.id)
    session.add(payout)
    session.flush()
    return payout

def transition_payout(session: Session, *, merchant_id: UUID, payout_id: UUID, status: str,
                      failure_code: str | None = None) -> Payout:
    payout = session.scalar(select(Payout).where(Payout.id == payout_id, Payout.user_id == merchant_id).with_for_update())
    if payout is None: raise LookupError("Payout not found")
    allowed={"pending":{"submitted","failed","canceled"},"submitted":{"paid","failed"}}
    if status not in allowed.get(payout.status,set()): raise PayoutConflict(f"Invalid payout transition {payout.status} -> {status}")
    if status in {"failed","canceled"}:
        reverse_journal(session,payout.journal_transaction_id,reason=f"Payout {status}")
        payout.failure_code = failure_code or status.upper()
    if status == "paid": payout.paid_at=datetime.now(timezone.utc)
    payout.status=status
    session.flush()
    return payout
