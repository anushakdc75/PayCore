
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from paycore.models.entities import Customer


class CustomerNotFound(Exception):
    pass


class DuplicateCustomer(Exception):
    pass


def create_customer(session: Session, merchant_id: UUID, payload):
    customer = Customer(
        user_id=merchant_id,
        external_id=payload.external_id,
        email=payload.email,
        name=payload.name,
        metadata_json=payload.metadata,
    )

    session.add(customer)

    try:
        session.commit()
        session.refresh(customer)
    except IntegrityError:
        session.rollback()
        raise DuplicateCustomer(
            "A customer with this external_id already exists"
        ) from None

    return customer


def list_customers(
    session: Session,
    merchant_id: UUID,
    limit: int = 50,
    offset: int = 0,
):
    statement = (
        select(Customer)
        .where(Customer.user_id == merchant_id)
        .order_by(Customer.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(session.scalars(statement))


def get_customer(
    session: Session,
    merchant_id: UUID,
    customer_id: UUID,
):
    customer = session.scalar(
        select(Customer).where(
            Customer.id == customer_id,
            Customer.user_id == merchant_id,
        )
    )

    if customer is None:
        raise CustomerNotFound

    return customer


def update_customer(
    session: Session,
    merchant_id: UUID,
    customer_id: UUID,
    payload,
):
    customer = get_customer(session, merchant_id, customer_id)

    updates = payload.model_dump(exclude_unset=True)

    for field, value in updates.items():
        if field == "metadata":
            customer.metadata_json = value
        else:
            setattr(customer, field, value)

    try:
        session.commit()
        session.refresh(customer)
    except IntegrityError:
        session.rollback()
        raise DuplicateCustomer(
            "A customer with this external_id already exists"
        ) from None

    return customer
