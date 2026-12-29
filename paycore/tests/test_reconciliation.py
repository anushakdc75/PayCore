from decimal import Decimal
from uuid import uuid4
import pytest
from paycore.models.entities import User, PaymentIntent, PaymentAttempt, ReconciliationItem
from paycore.reconciliation.service import (ReconciliationInputError, reconcile_csv,
                                             get_reconciliation)

def setup_merchant(session):
    user = User(email="recon@example.com", password_hash="x", role="merchant")
    session.add(user); session.flush()
    return user

def add_payment(session, user, reference, amount="25.00", currency="USD"):
    payment = PaymentIntent(user_id=user.id, amount=Decimal(amount), currency=currency,
        status="captured", capture_method="automatic", metadata_json={})
    session.add(payment); session.flush()
    attempt = PaymentAttempt(payment_intent_id=payment.id, attempt_number=1,
        provider_reference=reference, status="succeeded")
    session.add(attempt); session.flush()
    return payment, attempt

def test_matches_and_classifies_discrepancies(sqlite_session):
    user = setup_merchant(sqlite_session)
    add_payment(sqlite_session, user, "pr_match", "25.00")
    add_payment(sqlite_session, user, "pr_amount", "30.00")
    add_payment(sqlite_session, user, "pr_currency", "10.00", "USD")
    add_payment(sqlite_session, user, "pr_missing", "8.00")
    content = ("provider_reference,amount,currency\n"
               "pr_match,25.00,USD\npr_amount,29.00,USD\n"
               "pr_currency,10.00,EUR\nunknown,3.00,USD\n")
    batch = reconcile_csv(sqlite_session, user.id, source="processor-june.csv", csv_content=content)
    assert batch.summary == {"amount_mismatch": 1, "currency_mismatch": 1,
        "duplicate_external": 0, "matched": 1, "missing_external": 1, "unmatched_external": 1}
    result = get_reconciliation(sqlite_session, user.id, batch.id)
    assert result and len(result[1]) == 5

def test_duplicate_external_reference_is_flagged(sqlite_session):
    user = setup_merchant(sqlite_session)
    add_payment(sqlite_session, user, "same")
    batch = reconcile_csv(sqlite_session, user.id, source="test",
        csv_content="provider_reference,amount,currency\nsame,25,USD\nsame,25,USD\n")
    assert batch.summary["matched"] == 1
    assert batch.summary["duplicate_external"] == 1

def test_rejects_malformed_csv(sqlite_session):
    user = setup_merchant(sqlite_session)
    with pytest.raises(ReconciliationInputError):
        reconcile_csv(sqlite_session, user.id, source="bad",
                      csv_content="reference,amount\nx,10\n")

def test_rejects_negative_amount(sqlite_session):
    user = setup_merchant(sqlite_session)
    with pytest.raises(ReconciliationInputError):
        reconcile_csv(sqlite_session, user.id, source="bad",
                      csv_content="provider_reference,amount,currency\nx,-10,USD\n")

def test_merchant_isolation(sqlite_session):
    user = setup_merchant(sqlite_session)
    other = User(email="other-recon@example.com", password_hash="x", role="merchant")
    sqlite_session.add(other); sqlite_session.flush()
    batch = reconcile_csv(sqlite_session, user.id, source="test",
        csv_content="provider_reference,amount,currency\nunknown,1,USD\n")
    assert get_reconciliation(sqlite_session, other.id, batch.id) is None
