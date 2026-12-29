
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CustomerCreate(BaseModel):
    external_id: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=320)
    name: str | None = Field(default=None, max_length=200)
    metadata: dict = Field(default_factory=dict)


class CustomerUpdate(BaseModel):
    external_id: str | None = Field(default=None, max_length=128)
    email: str | None = Field(default=None, max_length=320)
    name: str | None = Field(default=None, max_length=200)
    metadata: dict | None = None


class CustomerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    user_id: UUID
    external_id: str | None
    email: str | None
    name: str | None
    metadata: dict = Field(validation_alias="metadata_json")
