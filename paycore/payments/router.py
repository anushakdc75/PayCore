from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.orm import Session

from paycore.auth.dependencies import get_current_user
from paycore.db.session import get_session
from paycore.idempotency.service import IdempotencyConflict, execute_idempotent
from paycore.models.entities import User
from paycore.payments.schemas import PaymentConfirm, PaymentCreate, PaymentResponse
from paycore.refunds.schemas import RefundCreate, RefundResponse
from paycore.refunds.service import (
    RefundLimitExceeded, RefundNotFound, create_refund, get_refund, list_refunds,
)
from paycore.payments.service import (
    InvalidPaymentRequest, PaymentNotFound, cancel_payment, capture_payment,
    confirm_payment, create_payment, list_payments, retrieve_payment,
)
from paycore.payments.state_machine import InvalidPaymentTransition

router = APIRouter(prefix="/v1/payments", tags=["payments"])


def _translate_error(exc):
    if isinstance(exc, PaymentNotFound):
        raise HTTPException(status_code=404, detail="Payment not found") from None
    if isinstance(exc, InvalidPaymentTransition):
        raise HTTPException(status_code=409, detail=str(exc)) from None
    if isinstance(exc, InvalidPaymentRequest):
        raise HTTPException(status_code=422, detail=str(exc)) from None


def _idempotency_error(exc: IdempotencyConflict):
    raise HTTPException(status_code=409, detail=str(exc)) from None


def _load_payment(session: Session, user_id: UUID, payment_id: UUID):
    return retrieve_payment(session, user_id, payment_id)


@router.post("", response_model=PaymentResponse, status_code=status.HTTP_201_CREATED)
def create(
    payload: PaymentCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=255),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return execute_idempotent(
            session, user_id=user.id, key=idempotency_key, operation="payment.create",
            payload=payload.model_dump(mode="json"),
            execute=lambda: create_payment(
                session, user.id, amount=payload.amount, currency=payload.currency,
                customer_id=payload.customer_id, capture_method=payload.capture_method,
                description=payload.description, metadata=payload.metadata, commit=False,
            ),
            load_resource=lambda resource_id: _load_payment(session, user.id, resource_id),
            response_status=201,
        )
    except IdempotencyConflict as exc:
        _idempotency_error(exc)
    except (PaymentNotFound, InvalidPaymentTransition, InvalidPaymentRequest) as exc:
        _translate_error(exc)


@router.post("/{payment_id}/confirm", response_model=PaymentResponse)
def confirm(
    payment_id: UUID,
    payload: PaymentConfirm,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=255),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return execute_idempotent(
            session, user_id=user.id, key=idempotency_key, operation="payment.confirm",
            payload={"payment_id": str(payment_id), "payment_method_token": payload.payment_method_token},
            execute=lambda: confirm_payment(
                session, user.id, payment_id, payload.payment_method_token, commit=False
            ),
            load_resource=lambda resource_id: _load_payment(session, user.id, resource_id),
        )
    except IdempotencyConflict as exc:
        _idempotency_error(exc)
    except (PaymentNotFound, InvalidPaymentTransition, InvalidPaymentRequest) as exc:
        _translate_error(exc)


@router.post("/{payment_id}/capture", response_model=PaymentResponse)
def capture(
    payment_id: UUID,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=255),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return execute_idempotent(
            session, user_id=user.id, key=idempotency_key, operation="payment.capture",
            payload={"payment_id": str(payment_id)},
            execute=lambda: capture_payment(session, user.id, payment_id, commit=False),
            load_resource=lambda resource_id: _load_payment(session, user.id, resource_id),
        )
    except IdempotencyConflict as exc:
        _idempotency_error(exc)
    except (PaymentNotFound, InvalidPaymentTransition, InvalidPaymentRequest) as exc:
        _translate_error(exc)


@router.post("/{payment_id}/cancel", response_model=PaymentResponse)
def cancel(
    payment_id: UUID,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=255),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return execute_idempotent(
            session, user_id=user.id, key=idempotency_key, operation="payment.cancel",
            payload={"payment_id": str(payment_id)},
            execute=lambda: cancel_payment(session, user.id, payment_id, commit=False),
            load_resource=lambda resource_id: _load_payment(session, user.id, resource_id),
        )
    except IdempotencyConflict as exc:
        _idempotency_error(exc)
    except (PaymentNotFound, InvalidPaymentTransition, InvalidPaymentRequest) as exc:
        _translate_error(exc)


@router.post("/{payment_id}/refunds", response_model=RefundResponse,
             status_code=status.HTTP_201_CREATED)
def refund(
    payment_id: UUID,
    payload: RefundCreate,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=1, max_length=255),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return execute_idempotent(
            session, user_id=user.id, key=idempotency_key, operation="payment.refund",
            payload={"payment_id": str(payment_id), **payload.model_dump(mode="json")},
            execute=lambda: create_refund(
                session, user.id, payment_id, amount=payload.amount,
                reason=payload.reason, commit=False,
            ),
            load_resource=lambda resource_id: get_refund(session, user.id, resource_id),
            response_status=201,
        )
    except IdempotencyConflict as exc:
        _idempotency_error(exc)
    except (PaymentNotFound, RefundNotFound) as exc:
        raise HTTPException(status_code=404, detail="Payment or refund not found") from None
    except RefundLimitExceeded as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except InvalidPaymentTransition as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except InvalidPaymentRequest as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/{payment_id}/refunds", response_model=list[RefundResponse])
def refund_history(
    payment_id: UUID,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    try:
        return list_refunds(session, user.id, payment_id)
    except PaymentNotFound:
        raise HTTPException(status_code=404, detail="Payment not found") from None


@router.get("/{payment_id}", response_model=PaymentResponse)
def retrieve(payment_id: UUID, user: User = Depends(get_current_user),
             session: Session = Depends(get_session)):
    try:
        return retrieve_payment(session, user.id, payment_id)
    except PaymentNotFound:
        raise HTTPException(status_code=404, detail="Payment not found") from None


@router.get("", response_model=list[PaymentResponse])
def history(limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0),
            user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return list_payments(session, user.id, limit, offset)
