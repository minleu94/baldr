from decimal import Decimal

import pytest

from ml_module.research_exit_settlement import settle_exit


def test_missing_delisting_is_not_realized_and_stresses_are_separate():
    result = settle_exit(shares=100, entry_price=Decimal("50"), status="delisted_unknown")
    assert result.proceeds is None
    assert result.assumptions == {"loss_50_pct": Decimal("2500"), "loss_85_pct": Decimal("750"), "loss_100_pct": Decimal(0)}
    assert settle_exit(shares=100, entry_price=Decimal("50"), status="pending").proceeds is None
    assert settle_exit(shares=100, entry_price=Decimal("50"), status="filled", exit_price=Decimal("40")).proceeds == 4000
    with pytest.raises(ValueError):
        settle_exit(shares=100, entry_price=Decimal("50"), status="corporate_action")
