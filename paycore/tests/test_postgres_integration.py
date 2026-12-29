"""PostgreSQL-only smoke/invariant tests; enabled with TEST_POSTGRES_URL."""
import os
import pytest
from sqlalchemy import create_engine, text

URL=os.getenv("TEST_POSTGRES_URL")
pytestmark=pytest.mark.skipif(not URL,reason="set TEST_POSTGRES_URL to run PostgreSQL integration tests")

def test_postgres_connection_and_row_lock_support():
    engine=create_engine(URL,pool_pre_ping=True)
    try:
        with engine.begin() as conn:
            version=conn.execute(text("select version()")).scalar_one()
            assert "PostgreSQL" in version
            conn.execute(text("select pg_advisory_xact_lock(824731)"))
    finally:
        engine.dispose()

def test_postgres_numeric_decimal_round_trip():
    engine=create_engine(URL,pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            value=conn.execute(text("select cast(:amount as numeric(20,4))"),{"amount":"123.4567"}).scalar_one()
            assert str(value) in {"123.4567","123.4567"}
    finally:
        engine.dispose()


def test_migrated_schema_contains_financial_tables():
    engine=create_engine(URL,pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            version=conn.execute(text("select version_num from alembic_version")).scalar_one()
            assert version == "0005_payouts"
            tables=conn.execute(text("""
                select table_name from information_schema.tables
                where table_schema=current_schema()
            """)).scalars().all()
            assert {"payment_intents","journal_transactions","ledger_entries","payouts","disputes"} <= set(tables)
    finally:
        engine.dispose()

def test_advisory_lock_is_exclusive_between_connections():
    engine=create_engine(URL,pool_pre_ping=True)
    try:
        with engine.connect() as first, engine.connect() as second:
            tx=first.begin()
            first.execute(text("select pg_advisory_xact_lock(824732)"))
            acquired=second.execute(text("select pg_try_advisory_xact_lock(824732)")).scalar_one()
            assert acquired is False
            tx.rollback()
            acquired_after_release=second.execute(text("select pg_try_advisory_xact_lock(824732)")).scalar_one()
            assert acquired_after_release is True
    finally:
        engine.dispose()
