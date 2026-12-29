from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.models.entities import Payout, User
from paycore.settlements.service import create_payout, transition_payout, PayoutConflict

router=APIRouter(prefix="/v1/payouts",tags=["payouts"])
class PayoutCreate(BaseModel):
    amount: Decimal = Field(gt=0)
    currency: str = Field(min_length=3,max_length=3)
    destination_reference: str = Field(min_length=1,max_length=128)
    idempotency_key: str = Field(min_length=8,max_length=128)
class PayoutUpdate(BaseModel):
    status: str
    failure_code: str | None = Field(default=None,max_length=64)

@router.post("",status_code=201)
def create(body:PayoutCreate,session:Session=Depends(get_session),user:User=Depends(get_current_user)):
    try:
        obj=create_payout(session,merchant_id=user.id,amount=body.amount,currency=body.currency,
            destination_reference=body.destination_reference,idempotency_key=body.idempotency_key)
        session.commit()
    except LookupError as e:
        session.rollback(); raise HTTPException(404,str(e)) from e
    except (ValueError, PayoutConflict) as e:
        session.rollback(); raise HTTPException(409,str(e)) from e
    return {"id":str(obj.id),"amount":str(obj.amount),"currency":obj.currency,"status":obj.status,
            "destination_reference":obj.destination_reference,"journal_transaction_id":str(obj.journal_transaction_id)}

@router.get("")
def list_all(session:Session=Depends(get_session),user:User=Depends(get_current_user)):
    rows=session.scalars(select(Payout).where(Payout.user_id==user.id).order_by(Payout.created_at.desc())).all()
    return [{"id":str(x.id),"amount":str(x.amount),"currency":x.currency,"status":x.status,
             "destination_reference":x.destination_reference,"failure_code":x.failure_code,"paid_at":x.paid_at} for x in rows]

@router.post("/{payout_id}/transition")
def transition(payout_id:UUID,body:PayoutUpdate,session:Session=Depends(get_session),user:User=Depends(get_current_user)):
    try:
        obj=transition_payout(session,merchant_id=user.id,payout_id=payout_id,status=body.status,failure_code=body.failure_code)
        session.commit()
    except LookupError as e:
        session.rollback(); raise HTTPException(404,str(e)) from e
    except (ValueError,PayoutConflict) as e:
        session.rollback(); raise HTTPException(409,str(e)) from e
    return {"id":str(obj.id),"status":obj.status,"paid_at":obj.paid_at}
