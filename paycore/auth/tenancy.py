from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from paycore.models.entities import Customer, PaymentIntent

def get_customer_for_merchant(session: Session, customer_id: UUID, merchant_id: UUID) -> Customer:
    customer = session.scalar(select(Customer).where(Customer.id == customer_id,
                                                      Customer.user_id == merchant_id))
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer

def get_payment_for_merchant(session: Session, payment_id: UUID, merchant_id: UUID) -> PaymentIntent:
    payment = session.scalar(select(PaymentIntent).where(PaymentIntent.id == payment_id,
                                                          PaymentIntent.user_id == merchant_id))
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment
