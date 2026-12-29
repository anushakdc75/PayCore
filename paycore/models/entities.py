from __future__ import annotations

import enum
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (JSON, Boolean, CheckConstraint, DateTime, Enum, ForeignKey,
                        Index, Integer, LargeBinary, Numeric, SmallInteger, String, Uuid, Text, UniqueConstraint, func, text)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from paycore.db.base import Base

UUID_TYPE = Uuid(as_uuid=True)
JSON_TYPE = JSON().with_variant(JSONB, "postgresql")
IP_TYPE = String(45).with_variant(INET, "postgresql")
MONEY = Numeric(20, 4, asdecimal=True)


def new_id() -> uuid.UUID:
    return uuid.uuid4()


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    MERCHANT = "merchant"
    SUPPORT = "support"
    AUDITOR = "auditor"


class PaymentStatus(str, enum.Enum):
    CREATED = "created"
    REQUIRES_CONFIRMATION = "requires_confirmation"
    AUTHORIZED = "authorized"
    CAPTURED = "captured"
    PARTIALLY_REFUNDED = "partially_refunded"
    REFUNDED = "refunded"
    FAILED = "failed"
    CANCELED = "canceled"


class AccountType(str, enum.Enum):
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    REVENUE = "revenue"
    EXPENSE = "expense"


class EntrySide(str, enum.Enum):
    DEBIT = "debit"
    CREDIT = "credit"


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('admin','merchant','support','auditor')", name="valid_role"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="merchant", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("user_id", "external_id"), Index("ix_customers_user_created", "user_id", "created_at"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(128))
    email: Mapped[str | None] = mapped_column(String(320))
    name: Mapped[str | None] = mapped_column(String(200))
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON_TYPE, default=dict, nullable=False)


class PaymentIntent(TimestampMixin, Base):
    __tablename__ = "payment_intents"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive_amount"),
        CheckConstraint("length(currency) = 3 AND currency = upper(currency)", name="valid_currency"),
        CheckConstraint("version > 0", name="positive_version"),
        Index("ix_payment_intents_user_created", "user_id", "created_at"),
        Index("ix_payment_intents_status_created", "status", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("customers.id", ondelete="RESTRICT"))
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="created", nullable=False)
    capture_method: Mapped[str] = mapped_column(String(16), default="automatic", nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON_TYPE, default=dict, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)


class PaymentAttempt(TimestampMixin, Base):
    __tablename__ = "payment_attempts"
    __table_args__ = (UniqueConstraint("payment_intent_id", "attempt_number"), CheckConstraint("attempt_number > 0", name="positive_attempt"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    payment_intent_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("payment_intents.id", ondelete="RESTRICT"), nullable=False)
    attempt_number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String(64))
    failure_message: Mapped[str | None] = mapped_column(Text)


class Account(TimestampMixin, Base):
    __tablename__ = "accounts"
    __table_args__ = (CheckConstraint("account_type IN ('asset','liability','equity','revenue','expense')", name="valid_account_type"), CheckConstraint("normal_balance IN ('debit','credit')", name="valid_normal_balance"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"))
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    account_type: Mapped[str] = mapped_column(String(24), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(6), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class JournalTransaction(Base):
    __tablename__ = "journal_transactions"
    __table_args__ = (UniqueConstraint("reference_type", "reference_id"), CheckConstraint("status IN ('draft','posted','reversed')", name="valid_status"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    reference_type: Mapped[str] = mapped_column(String(40), nullable=False)
    reference_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="draft", nullable=False)
    reversal_of_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("journal_transactions.id", ondelete="RESTRICT"))
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LedgerEntry(Base):
    __tablename__ = "ledger_entries"
    __table_args__ = (CheckConstraint("side IN ('debit','credit')", name="valid_side"), CheckConstraint("amount > 0", name="positive_amount"), Index("ix_ledger_account_created", "account_id", "created_at"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    journal_transaction_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("journal_transactions.id", ondelete="RESTRICT"), nullable=False)
    account_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("accounts.id", ondelete="RESTRICT"), nullable=False)
    side: Mapped[str] = mapped_column(String(6), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Refund(TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (CheckConstraint("amount > 0", name="positive_amount"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    payment_intent_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("payment_intents.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(64))
    journal_transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("journal_transactions.id", ondelete="RESTRICT"), unique=True)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(255), nullable=False)
    operation: Mapped[str] = mapped_column(String(80), nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int | None] = mapped_column(SmallInteger)
    response_body: Mapped[dict | None] = mapped_column(JSON_TYPE)
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebhookEndpoint(TimestampMixin, Base):
    __tablename__ = "webhook_endpoints"
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    signing_secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    subscribed_events: Mapped[list] = mapped_column(JSON_TYPE, default=list, nullable=False)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    event_type: Mapped[str] = mapped_column(String(100), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class WebhookDelivery(TimestampMixin, Base):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (UniqueConstraint("event_id", "endpoint_id"), CheckConstraint("attempt_count >= 0", name="nonnegative_attempts"), Index("ix_webhook_deliveries_due", "status", "next_attempt_at"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    event_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("webhook_events.id", ondelete="RESTRICT"), nullable=False)
    endpoint_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("webhook_endpoints.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_status_code: Mapped[int | None] = mapped_column(SmallInteger)
    last_error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE)
    request_id: Mapped[str | None] = mapped_column(String(128))
    ip_address: Mapped[str | None] = mapped_column(IP_TYPE)
    details: Mapped[dict] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (CheckConstraint("attempts >= 0", name="nonnegative_attempts"), Index("ix_outbox_unpublished", "created_at", postgresql_where=text("published_at IS NULL")))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    topic: Mapped[str] = mapped_column(String(120), nullable=False)
    aggregate_type: Mapped[str] = mapped_column(String(64), nullable=False)
    aggregate_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, nullable=False)
    payload: Mapped[dict] = mapped_column(JSON_TYPE, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ReconciliationBatch(TimestampMixin, Base):
    __tablename__ = "reconciliation_batches"
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    currency_totals: Mapped[dict] = mapped_column(JSON_TYPE, default=dict, nullable=False)
    summary: Mapped[dict] = mapped_column(JSON_TYPE, default=dict, nullable=False)


class ReconciliationItem(Base):
    __tablename__ = "reconciliation_items"
    __table_args__ = (
        CheckConstraint("classification IN ('matched','amount_mismatch','currency_mismatch','duplicate_external','unmatched_external','missing_external')", name="valid_reconciliation_classification"),
        Index("ix_reconciliation_items_batch_class", "batch_id", "classification"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("reconciliation_batches.id", ondelete="CASCADE"), nullable=False)
    provider_reference: Mapped[str | None] = mapped_column(String(128))
    payment_attempt_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("payment_attempts.id", ondelete="RESTRICT"))
    external_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    internal_amount: Mapped[Decimal | None] = mapped_column(MONEY)
    external_currency: Mapped[str | None] = mapped_column(String(3))
    internal_currency: Mapped[str | None] = mapped_column(String(3))
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[dict] = mapped_column(JSON_TYPE, default=dict, nullable=False)


class ApiKey(TimestampMixin, Base):
    __tablename__ = "api_keys"
    __table_args__ = (UniqueConstraint("key_prefix", "key_hash"), Index("ix_api_keys_user_active", "user_id", "revoked_at"))
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    key_prefix: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProcessingFee(TimestampMixin, Base):
    """Explicit fee assessment; fee policy is supplied by the caller, never implicit."""
    __tablename__ = "processing_fees"
    __table_args__ = (
        UniqueConstraint("payment_intent_id", name="uq_processing_fee_payment"),
        CheckConstraint("amount >= 0", name="nonnegative_processing_fee"),
        CheckConstraint("basis_points >= 0 AND fixed_amount >= 0", name="nonnegative_fee_policy"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    payment_intent_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("payment_intents.id", ondelete="RESTRICT"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    basis_points: Mapped[int] = mapped_column(Integer, nullable=False)
    fixed_amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    journal_transaction_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("journal_transactions.id", ondelete="RESTRICT"), unique=True, nullable=False)


class Dispute(TimestampMixin, Base):
    """Merchant-scoped dispute lifecycle and chargeback amount."""
    __tablename__ = "disputes"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive_dispute_amount"),
        CheckConstraint("status IN ('needs_response','under_review','won','lost','closed')", name="valid_dispute_status"),
        Index("ix_disputes_user_status", "user_id", "status"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    payment_intent_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("payment_intents.id", ondelete="RESTRICT"), nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    reason: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="needs_response", nullable=False)
    evidence_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    journal_transaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID_TYPE, ForeignKey("journal_transactions.id", ondelete="RESTRICT"), unique=True)


class Payout(TimestampMixin, Base):
    """Merchant payout instruction backed by an immutable ledger journal."""
    __tablename__ = "payouts"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive_payout_amount"),
        CheckConstraint("status IN ('pending','submitted','paid','failed','canceled')", name="valid_payout_status"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_payout_user_idempotency_key"),
        Index("ix_payouts_user_status_created", "user_id", "status", "created_at"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, primary_key=True, default=new_id)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    amount: Mapped[Decimal] = mapped_column(MONEY, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    destination_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    journal_transaction_id: Mapped[uuid.UUID] = mapped_column(UUID_TYPE, ForeignKey("journal_transactions.id", ondelete="RESTRICT"), unique=True, nullable=False)
    failure_code: Mapped[str | None] = mapped_column(String(64))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
