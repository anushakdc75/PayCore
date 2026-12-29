from uuid import UUID
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.models.entities import User
from paycore.reconciliation.service import (ReconciliationInputError, get_reconciliation,
                                             list_reconciliations, reconcile_csv)

router = APIRouter(prefix="/v1/reconciliation", tags=["reconciliation"])

class ImportRequest(BaseModel):
    source: str = Field(min_length=1, max_length=120)
    csv_content: str = Field(min_length=1, max_length=5_000_000)

def _batch_json(batch):
    return {"id": str(batch.id), "source": batch.source, "status": batch.status,
            "currency_totals": batch.currency_totals, "summary": batch.summary,
            "created_at": batch.created_at}

@router.post("/imports", status_code=201)
def import_settlement(body: ImportRequest, session: Session = Depends(get_session),
                      user: User = Depends(get_current_user)):
    if user.role != "merchant":
        raise HTTPException(403, "Merchant role required")
    try:
        batch = reconcile_csv(session, user.id, source=body.source, csv_content=body.csv_content)
        session.commit()
        session.refresh(batch)
        return _batch_json(batch)
    except ReconciliationInputError as exc:
        session.rollback()
        raise HTTPException(422, str(exc)) from None

@router.get("/imports")
def list_imports(session: Session = Depends(get_session), user: User = Depends(get_current_user)):
    return [_batch_json(batch) for batch in list_reconciliations(session, user.id)]

@router.get("/imports/{batch_id}")
def get_import(batch_id: UUID, session: Session = Depends(get_session),
               user: User = Depends(get_current_user)):
    result = get_reconciliation(session, user.id, batch_id)
    if result is None:
        raise HTTPException(404, "Reconciliation batch not found")
    batch, items = result
    data = _batch_json(batch)
    data["items"] = [{"id": str(item.id), "provider_reference": item.provider_reference,
        "classification": item.classification, "external_amount": str(item.external_amount) if item.external_amount is not None else None,
        "internal_amount": str(item.internal_amount) if item.internal_amount is not None else None,
        "external_currency": item.external_currency, "internal_currency": item.internal_currency,
        "details": item.details} for item in items]
    return data
