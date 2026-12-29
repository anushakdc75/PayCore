from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select
from paycore.models.entities import User, PaymentIntent, JournalTransaction
from paycore.payments.service import create_payment, confirm_payment
from paycore.settlements.service import create_payout, transition_payout, PayoutConflict

def test_payout_reserves_payable_and_failed_payout_releases_it(sqlite_session):
    user=User(email=f"{uuid4()}@example.com",password_hash="unused",role="merchant")
    sqlite_session.add(user); sqlite_session.commit()
    payment=create_payment(sqlite_session,user.id,amount=Decimal("100.00"),currency="USD")
    confirm_payment(sqlite_session,user.id,payment.id,"pm_sim_visa")
    payout=create_payout(sqlite_session,merchant_id=user.id,amount=Decimal("60.00"),currency="USD",
        destination_reference="bank_test_001",idempotency_key="payout-key-0001")
    assert payout.status=="pending"
    replay=create_payout(sqlite_session,merchant_id=user.id,amount=Decimal("60.00"),currency="USD",
        destination_reference="bank_test_001",idempotency_key="payout-key-0001")
    assert replay.id==payout.id
    failed=transition_payout(sqlite_session,merchant_id=user.id,payout_id=payout.id,status="failed")
    assert failed.status=="failed"
    assert sqlite_session.scalar(select(JournalTransaction).where(
        JournalTransaction.reference_type=="journal_reversal",
        JournalTransaction.reference_id==payout.journal_transaction_id)) is not None

def test_payout_cannot_exceed_available_balance(sqlite_session):
    user=User(email=f"{uuid4()}@example.com",password_hash="unused",role="merchant")
    sqlite_session.add(user); sqlite_session.commit()
    payment=create_payment(sqlite_session,user.id,amount=Decimal("10.00"),currency="USD")
    confirm_payment(sqlite_session,user.id,payment.id,"pm_sim_visa")
    with pytest.raises(PayoutConflict):
        create_payout(sqlite_session,merchant_id=user.id,amount=Decimal("11.00"),currency="USD",
            destination_reference="bank_test_002",idempotency_key="payout-key-0002")
