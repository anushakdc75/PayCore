"""Merchant ledger and dispute reporting endpoints."""
from decimal import Decimal
from uuid import UUID
from datetime import datetime
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.models.entities import Dispute, PaymentIntent, User
from paycore.ledger.advanced import merchant_ledger_statement, create_dispute, transition_dispute
from paycore.ledger.service import LedgerInvariantError

router = APIRouter(prefix="/v1", tags=["ledger and disputes"])

class DisputeCreate(BaseModel):
    payment_id: UUID
    provider_reference: str = Field(min_length=1, max_length=128)
    amount: Decimal = Field(gt=0)
    reason: str = Field(min_length=1, max_length=64)
    evidence_due_at: datetime | None = None

class DisputeTransition(BaseModel):
    status: str

@router.get("/ledger/statement")
def ledger_statement(currency: str, session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    if len(currency) != 3 or currency != currency.upper():
        raise HTTPException(422, "currency must be a three-letter uppercase code")
    return {"currency": currency, "accounts": merchant_ledger_statement(session, user.id, currency)}

@router.post("/disputes", status_code=201)
def open_dispute(body: DisputeCreate, session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    try:
        dispute = create_dispute(session, merchant_id=user.id, payment_id=body.payment_id,
            provider_reference=body.provider_reference, amount=body.amount, reason=body.reason,
            evidence_due_at=body.evidence_due_at)
        session.commit()
    except LookupError as exc:
        session.rollback(); raise HTTPException(404, str(exc)) from exc
    except (ValueError, LedgerInvariantError) as exc:
        session.rollback(); raise HTTPException(409, str(exc)) from exc
    return {"id": str(dispute.id), "payment_id": str(dispute.payment_intent_id), "provider_reference": dispute.provider_reference,
            "amount": str(dispute.amount), "currency": dispute.currency, "reason": dispute.reason, "status": dispute.status}

@router.get("/disputes")
def list_disputes(session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    rows = session.scalars(select(Dispute).where(Dispute.user_id == user.id).order_by(Dispute.created_at.desc())).all()
    return [{"id": str(d.id), "payment_id": str(d.payment_intent_id), "provider_reference": d.provider_reference,
             "amount": str(d.amount), "currency": d.currency, "reason": d.reason, "status": d.status,
             "evidence_due_at": d.evidence_due_at, "resolved_at": d.resolved_at} for d in rows]

@router.post("/disputes/{dispute_id}/transition")
def update_dispute(dispute_id: UUID, body: DisputeTransition, session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    try:
        dispute = transition_dispute(session, merchant_id=user.id, dispute_id=dispute_id, status=body.status)
        session.commit()
    except LookupError as exc:
        session.rollback(); raise HTTPException(404, str(exc)) from exc
    except (ValueError, LedgerInvariantError) as exc:
        session.rollback(); raise HTTPException(409, str(exc)) from exc
    return {"id": str(dispute.id), "status": dispute.status, "resolved_at": dispute.resolved_at}
