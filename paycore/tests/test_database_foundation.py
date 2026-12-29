from decimal import Decimal

from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from paycore.db.base import Base
from paycore.models import Account, Customer, PaymentIntent, User


def test_all_domain_tables_register_and_create_on_sqlite():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    names = set(inspect(engine).get_table_names())
    assert {
        "users", "customers", "payment_intents", "payment_attempts", "accounts",
        "journal_transactions", "ledger_entries", "refunds", "idempotency_records",
        "webhook_endpoints", "webhook_events", "webhook_deliveries", "audit_logs",
        "outbox_events",
    } <= names


def test_money_column_uses_decimal_and_customer_is_merchant_scoped():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        user = User(email="merchant@example.test", password_hash="not-a-real-hash")
        session.add(user)
        session.flush()
        customer = Customer(user_id=user.id, email="buyer@example.test", name="Buyer")
        session.add(customer)
        payment = PaymentIntent(user_id=user.id, customer_id=customer.id,
                                amount=Decimal("19.9900"), currency="USD", status="created")
        session.add(payment)
        session.commit()
        loaded = session.get(PaymentIntent, payment.id)
        assert loaded is not None
        assert loaded.amount == Decimal("19.9900")
        assert isinstance(loaded.amount, Decimal)


def test_account_currency_and_account_type_fields_round_trip():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        account = Account(code="merchant-usd", name="Merchant balance", account_type="liability",
                          normal_balance="credit", currency="USD")
        session.add(account)
        session.commit()
        assert session.query(Account).filter_by(code="merchant-usd").one().currency == "USD"
