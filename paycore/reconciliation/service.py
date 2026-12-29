"""Processor settlement import and merchant-scoped reconciliation."""
from __future__ import annotations
import csv
import io
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.models.entities import (PaymentAttempt, PaymentIntent, ReconciliationBatch,
                                     ReconciliationItem)

REQUIRED_COLUMNS = {"provider_reference", "amount", "currency"}
VALID_CLASSIFICATIONS = {"matched", "amount_mismatch", "currency_mismatch",
                         "duplicate_external", "unmatched_external", "missing_external"}

class ReconciliationInputError(ValueError):
    pass

def _parse_csv(content: str) -> list[dict]:
    if not content.strip():
        raise ReconciliationInputError("CSV content is empty")
    reader = csv.DictReader(io.StringIO(content))
    if not reader.fieldnames or not REQUIRED_COLUMNS.issubset({x.strip() for x in reader.fieldnames}):
        raise ReconciliationInputError("CSV must contain provider_reference, amount, and currency columns")
    rows = []
    for number, raw in enumerate(reader, start=2):
        reference = (raw.get("provider_reference") or "").strip()
        currency = (raw.get("currency") or "").strip().upper()
        try:
            amount = Decimal((raw.get("amount") or "").strip())
        except (InvalidOperation, AttributeError):
            raise ReconciliationInputError(f"Invalid amount on CSV row {number}") from None
        if not reference or len(reference) > 128:
            raise ReconciliationInputError(f"Invalid provider_reference on CSV row {number}")
        if not amount.is_finite() or amount <= 0 or amount.as_tuple().exponent < -4:
            raise ReconciliationInputError(f"Amount must be positive with at most 4 decimals on row {number}")
        if len(currency) != 3 or not currency.isalpha():
            raise ReconciliationInputError(f"Invalid currency on CSV row {number}")
        rows.append({"provider_reference": reference, "amount": amount, "currency": currency})
    if not rows:
        raise ReconciliationInputError("CSV contains no settlement rows")
    return rows

def reconcile_csv(session: Session, merchant_id: UUID, *, source: str, csv_content: str) -> ReconciliationBatch:
    rows = _parse_csv(csv_content)
    batch = ReconciliationBatch(user_id=merchant_id, source=source[:120], status="completed")
    session.add(batch)
    session.flush()
    seen: set[str] = set()
    external_refs = set()
    totals: dict[str, dict[str, str]] = defaultdict(lambda: {"count": "0", "amount": "0"})
    summary = Counter()
    for row in rows:
        ref, amount, currency = row["provider_reference"], row["amount"], row["currency"]
        totals[currency]["count"] = str(int(totals[currency]["count"]) + 1)
        totals[currency]["amount"] = str(Decimal(totals[currency]["amount"]) + amount)
        external_refs.add(ref)
        if ref in seen:
            classification, attempt, internal_amount, internal_currency = "duplicate_external", None, None, None
        else:
            seen.add(ref)
            attempt = session.scalar(
                select(PaymentAttempt).join(PaymentIntent, PaymentIntent.id == PaymentAttempt.payment_intent_id)
                .where(PaymentIntent.user_id == merchant_id, PaymentAttempt.provider_reference == ref,
                       PaymentAttempt.status == "succeeded")
            )
            if attempt is None:
                classification, internal_amount, internal_currency = "unmatched_external", None, None
            else:
                payment = session.get(PaymentIntent, attempt.payment_intent_id)
                internal_amount, internal_currency = Decimal(payment.amount), payment.currency
                if currency != internal_currency:
                    classification = "currency_mismatch"
                elif amount != internal_amount:
                    classification = "amount_mismatch"
                else:
                    classification = "matched"
        summary[classification] += 1
        session.add(ReconciliationItem(batch_id=batch.id, provider_reference=ref,
            payment_attempt_id=attempt.id if attempt else None, external_amount=amount,
            internal_amount=internal_amount, external_currency=currency,
            internal_currency=internal_currency, classification=classification,
            details={"source": source}))
    # Find captured internal attempts absent from the processor file.
    internal = session.execute(
        select(PaymentAttempt, PaymentIntent).join(PaymentIntent, PaymentIntent.id == PaymentAttempt.payment_intent_id)
        .where(PaymentIntent.user_id == merchant_id, PaymentAttempt.status == "succeeded",
               PaymentIntent.status.in_(["captured", "partially_refunded", "refunded"]))
    ).all()
    for attempt, payment in internal:
        if attempt.provider_reference and attempt.provider_reference not in external_refs:
            summary["missing_external"] += 1
            session.add(ReconciliationItem(batch_id=batch.id, provider_reference=attempt.provider_reference,
                payment_attempt_id=attempt.id, external_amount=None, internal_amount=Decimal(payment.amount),
                external_currency=None, internal_currency=payment.currency,
                classification="missing_external", details={"reason": "No matching processor row"}))
    batch.currency_totals = dict(totals)
    batch.summary = {key: int(summary.get(key, 0)) for key in sorted(VALID_CLASSIFICATIONS)}
    session.flush()
    return batch

def get_reconciliation(session: Session, merchant_id: UUID, batch_id: UUID) -> tuple[ReconciliationBatch, list[ReconciliationItem]] | None:
    batch = session.scalar(select(ReconciliationBatch).where(
        ReconciliationBatch.id == batch_id, ReconciliationBatch.user_id == merchant_id))
    if batch is None:
        return None
    items = list(session.scalars(select(ReconciliationItem).where(
        ReconciliationItem.batch_id == batch.id).order_by(ReconciliationItem.classification,
                                                           ReconciliationItem.provider_reference)))
    return batch, items

def list_reconciliations(session: Session, merchant_id: UUID) -> list[ReconciliationBatch]:
    return list(session.scalars(select(ReconciliationBatch).where(
        ReconciliationBatch.user_id == merchant_id).order_by(ReconciliationBatch.created_at.desc())))
