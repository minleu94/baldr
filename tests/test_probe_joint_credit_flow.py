from decimal import Decimal

from scripts.research.probe_joint_credit_flow import price_decimal


def test_price_parse_requires_valid_positive_decimal_and_grouping():
    assert price_decimal("3,785.00") == Decimal("3785.00")
    assert price_decimal("3,78.00") is None
    assert price_decimal("--") is None
    assert price_decimal("0") is None
