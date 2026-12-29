from decimal import Decimal
from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, field_validator

class PaymentCreate(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=20, decimal_places=4)
    currency: str = Field(min_length=3, max_length=3)
    customer_id: UUID | None = None
    capture_method: str = Field(default="automatic", pattern="^(automatic|manual)$")
    description: str | None = Field(default=None, max_length=500)
    metadata: dict = Field(default_factory=dict)

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str) -> str:
        value = value.upper()
        if not value.isalpha():
            raise ValueError("Currency must contain three alphabetic characters")
        return value

class PaymentConfirm(BaseModel):
    payment_method_token: str = Field(min_length=8, max_length=128, pattern="^pm_sim_[A-Za-z0-9_-]+$")

class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    customer_id: UUID | None
    amount: Decimal
    currency: str
    status: str
    capture_method: str
    description: str | None
    version: int
    created_at: datetime
