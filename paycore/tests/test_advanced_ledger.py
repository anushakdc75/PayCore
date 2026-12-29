from decimal import Decimal
import pytest
from paycore.ledger.advanced import calculate_processing_fee

def test_processing_fee_basis_points_and_fixed_amount():
    assert calculate_processing_fee(Decimal("100.00"), basis_points=290, fixed_amount=Decimal("0.30")) == Decimal("3.20")

def test_processing_fee_rounds_half_up():
    assert calculate_processing_fee(Decimal("1.00"), basis_points=50) == Decimal("0.01")

@pytest.mark.parametrize("gross,bps,fixed", [
    (Decimal("0"), 200, Decimal("0")),
    (Decimal("10"), -1, Decimal("0")),
    (Decimal("10"), 200, Decimal("-0.01")),
    (Decimal("1"), 10000, Decimal("0.01")),
])
def test_processing_fee_rejects_invalid_policy(gross, bps, fixed):
    with pytest.raises(ValueError):
        calculate_processing_fee(gross, basis_points=bps, fixed_amount=fixed)
