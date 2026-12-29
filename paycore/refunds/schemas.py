from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RefundCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    reason: str | None = Field(default=None, max_length=64)


class RefundResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    payment_intent_id: UUID
    amount: Decimal
    currency: str
    status: str
    reason: str | None
    journal_transaction_id: UUID | None
