
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.models.entities import User
from paycore.customers.schemas import (
    CustomerCreate,
    CustomerUpdate,
    CustomerResponse,
)
from paycore.customers.service import (
    CustomerNotFound,
    DuplicateCustomer,
    create_customer,
    get_customer,
    list_customers,
    update_customer,
)

router = APIRouter(
    prefix="/v1/customers",
    tags=["customers"],
)


@router.post(
    "",
    response_model=CustomerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create(
    payload: CustomerCreate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return create_customer(session, user.id, payload)
    except DuplicateCustomer as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None


@router.get("", response_model=list[CustomerResponse])
def list_all(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return list_customers(session, user.id, limit, offset)


@router.get("/{customer_id}", response_model=CustomerResponse)
def retrieve(
    customer_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return get_customer(session, user.id, customer_id)
    except CustomerNotFound:
        raise HTTPException(
            status_code=404,
            detail="Customer not found",
        ) from None


@router.patch("/{customer_id}", response_model=CustomerResponse)
def update(
    customer_id: UUID,
    payload: CustomerUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return update_customer(
            session, user.id, customer_id, payload
        )
    except CustomerNotFound:
        raise HTTPException(
            status_code=404,
            detail="Customer not found",
        ) from None
    except DuplicateCustomer as exc:
        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from None
