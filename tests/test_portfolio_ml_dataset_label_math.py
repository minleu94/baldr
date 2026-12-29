"""合成價格路徑的標籤數值與缺失邊界。"""

from data_module.portfolio_ml_dataset_label_math import (
    _close_returns_bp,
    _mae_loss_bp,
    _max_drawdown_bp,
    _mfe_gain_bp,
    _price_row_complete,
    _realized_volatility_bp,
    _return_bp,
    _t1_fill_feasible,
    _tail_loss_bp,
)


def _row(open_price: int, high: int, low: int, close: int) -> dict[str, int]:
    return {
        "open_int": open_price, "open_scale": 1,
        "high_int": high, "high_scale": 1,
        "low_int": low, "low_scale": 1,
        "close_int": close, "close_scale": 1,
    }


def test_synthetic_label_math_preserves_integer_basis_points():
    entry = _row(100, 110, 90, 100)
    path = [entry, _row(100, 112, 95, 110), _row(110, 111, 98, 99)]
    assert _return_bp(entry_int=100, entry_scale=1, exit_int=110, exit_scale=1) == 1000
    assert _mae_loss_bp(entry, path) == 1000
    assert _mfe_gain_bp(entry, path) == 1200
    assert _close_returns_bp(path) == (1000, -1000)
    assert _realized_volatility_bp(path) == 1000
    assert _tail_loss_bp(path) == 1000
    assert _max_drawdown_bp(path) == 1000
    assert _price_row_complete(entry)
    assert _t1_fill_feasible(entry)


def test_missing_prices_and_single_price_session_do_not_become_valid():
    locked = _row(100, 100, 100, 100)
    invalid = {**locked, "close_int": 0}
    assert not _t1_fill_feasible(locked)
    assert not _price_row_complete(invalid)
    assert _close_returns_bp([invalid]) == ()
    assert _tail_loss_bp([invalid]) == 10000
