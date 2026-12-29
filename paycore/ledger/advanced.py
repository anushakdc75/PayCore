"""Fee assessment, dispute accounting, and merchant ledger reporting."""
from __future__ import annotations
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from paycore.models.entities import Account, Dispute, JournalTransaction, LedgerEntry, PaymentIntent, ProcessingFee
from paycore.ledger.service import PostingLine, post_journal, _merchant_accounts, LedgerInvariantError

CENT = Decimal("0.01")

def calculate_processing_fee(gross: Decimal, *, basis_points: int, fixed_amount: Decimal = Decimal("0")) -> Decimal:
    if not isinstance(gross, Decimal) or not gross.is_finite() or gross <= 0:
        raise ValueError("gross must be a finite positive Decimal")
    if basis_points < 0 or not isinstance(fixed_amount, Decimal) or not fixed_amount.is_finite() or fixed_amount < 0:
        raise ValueError("fee policy must be non-negative")
    fee = (gross * Decimal(basis_points) / Decimal(10000) + fixed_amount).quantize(CENT, rounding=ROUND_HALF_UP)
    if fee > gross:
        raise ValueError("processing fee cannot exceed gross amount")
    return fee

def assess_processing_fee(session: Session, payment: PaymentIntent, *, basis_points: int, fixed_amount: Decimal = Decimal("0")) -> ProcessingFee:
    if payment.status not in {"captured", "partially_refunded", "refunded"}:
        raise LedgerInvariantError("Fees can only be assessed on captured payments")
    payment = session.scalar(select(PaymentIntent).where(PaymentIntent.id == payment.id, PaymentIntent.user_id == payment.user_id).with_for_update())
    if payment is None:
        raise LedgerInvariantError("Payment not found")
    existing = session.scalar(select(ProcessingFee).where(ProcessingFee.payment_intent_id == payment.id).with_for_update())
    if existing:
        if existing.basis_points != basis_points or existing.fixed_amount != fixed_amount:
            raise LedgerInvariantError("A fee was already assessed using a different policy")
        return existing
    fee = calculate_processing_fee(Decimal(payment.amount), basis_points=basis_points, fixed_amount=fixed_amount)
    clearing, payable = _merchant_accounts(session, payment.user_id, payment.currency)
    revenue_code = f"m_{payment.user_id.hex}_{payment.currency}_fee_revenue"
    revenue = session.scalar(select(Account).where(Account.code == revenue_code).with_for_update())
    if revenue is None:
        revenue = Account(owner_user_id=payment.user_id, code=revenue_code, name=f"{payment.currency} processing fee revenue", account_type="revenue", normal_balance="credit", currency=payment.currency, is_system=True)
        session.add(revenue); session.flush()
    # Move the fee from merchant payable to platform fee revenue; clearing remains gross.
    journal_id = __import__("uuid").uuid4()
    journal = post_journal(session, reference_type="processing_fee", reference_id=payment.id,
        description=f"Processing fee for payment {payment.id}", currency=payment.currency,
        lines=[
            PostingLine(payable.id, "debit", fee, payment.currency, "Processing fee withheld from merchant"),
            PostingLine(revenue.id, "credit", fee, payment.currency, "Processing fee revenue"),
        ])
    record = ProcessingFee(payment_intent_id=payment.id, user_id=payment.user_id, amount=fee,
        currency=payment.currency, basis_points=basis_points, fixed_amount=fixed_amount,
        journal_transaction_id=journal.id)
    session.add(record); session.flush()
    return record

def create_dispute(session: Session, *, merchant_id: UUID, payment_id: UUID, provider_reference: str,
                   amount: Decimal, reason: str, evidence_due_at=None) -> Dispute:
    payment = session.scalar(select(PaymentIntent).where(PaymentIntent.id == payment_id, PaymentIntent.user_id == merchant_id).with_for_update())
    if payment is None: raise LookupError("Payment not found")
    if payment.status not in {"captured", "partially_refunded", "refunded"}: raise LedgerInvariantError("Disputes require a captured payment")
    amount = Decimal(amount)
    if not amount.is_finite() or amount <= 0 or amount > Decimal(payment.amount): raise ValueError("Invalid dispute amount")
    existing = session.scalar(select(Dispute).where(Dispute.provider_reference == provider_reference))
    if existing: raise LedgerInvariantError("Provider dispute reference already exists")
    clearing, payable = _merchant_accounts(session, merchant_id, payment.currency)
    dispute = Dispute(user_id=merchant_id, payment_intent_id=payment.id, provider_reference=provider_reference,
        amount=amount, currency=payment.currency, reason=reason, evidence_due_at=evidence_due_at)
    session.add(dispute); session.flush()
    # Reserve the disputed amount against merchant payable into processor clearing.
    journal = post_journal(session, reference_type="dispute_open", reference_id=dispute.id,
        description=f"Chargeback reserve for dispute {dispute.id}", currency=payment.currency,
        lines=[PostingLine(payable.id, "debit", amount, payment.currency, "Dispute reserve"),
               PostingLine(clearing.id, "credit", amount, payment.currency, "Chargeback reserve")])
    dispute.journal_transaction_id = journal.id
    session.flush()
    return dispute

def transition_dispute(session: Session, *, merchant_id: UUID, dispute_id: UUID, status: str) -> Dispute:
    allowed = {"needs_response": {"under_review", "closed"}, "under_review": {"won", "lost", "closed"}}
    dispute = session.scalar(select(Dispute).where(Dispute.id == dispute_id, Dispute.user_id == merchant_id).with_for_update())
    if dispute is None: raise LookupError("Dispute not found")
    if status not in allowed.get(dispute.status, set()): raise ValueError(f"Invalid dispute transition: {dispute.status} -> {status}")
    if status == "won":
        # Release the reserve with a compensating journal; original reserve remains immutable.
        original = dispute.journal_transaction_id
        entries = list(session.scalars(select(LedgerEntry).where(LedgerEntry.journal_transaction_id == original)))
        lines = [PostingLine(e.account_id, "credit" if e.side == "debit" else "debit", e.amount, e.currency, "Release won dispute reserve") for e in entries]
        post_journal(session, reference_type="dispute_release", reference_id=dispute.id,
            description=f"Release reserve for won dispute {dispute.id}", currency=dispute.currency, lines=lines)
    dispute.status = status
    if status in {"won", "lost", "closed"}:
        from datetime import datetime, timezone
        dispute.resolved_at = datetime.now(timezone.utc)
    session.flush()
    return dispute

def merchant_ledger_statement(session: Session, merchant_id: UUID, currency: str) -> list[dict]:
    rows = session.execute(
        select(Account, func.coalesce(func.sum(LedgerEntry.amount).filter((LedgerEntry.side == "debit") & (JournalTransaction.status == "posted")), 0),
               func.coalesce(func.sum(LedgerEntry.amount).filter((LedgerEntry.side == "credit") & (JournalTransaction.status == "posted")), 0))
        .outerjoin(LedgerEntry, LedgerEntry.account_id == Account.id)
        .outerjoin(JournalTransaction, (JournalTransaction.id == LedgerEntry.journal_transaction_id) & (JournalTransaction.status == "posted"))
        .where(Account.owner_user_id == merchant_id, Account.currency == currency)
        .group_by(Account.id).order_by(Account.code)
    ).all()
    result=[]
    for account, debits, credits in rows:
        debit, credit = Decimal(debits), Decimal(credits)
        balance = debit-credit if account.normal_balance == "debit" else credit-debit
        result.append({"account_id": str(account.id), "code": account.code, "name": account.name,
                       "account_type": account.account_type, "currency": currency,
                       "debits": str(debit), "credits": str(credit), "balance": str(balance)})
    return result
