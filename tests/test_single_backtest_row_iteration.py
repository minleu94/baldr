"""逐日撮合加速不得改變 Series 原有的數值、成交與取消語意。"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict
from decimal import Decimal

import numpy as np
import pandas as pd
from pandas.testing import assert_frame_equal
import pytest

import backtest_module.broker_simulator as broker_module
from backtest_module.broker_simulator import BrokerConfig, BrokerSimulator


def _frame(variant: str) -> pd.DataFrame:
    dates = pd.bdate_range("2024-01-02", periods=8)
    frame = pd.DataFrame(
        {
            "開盤價": [10.0, 10.1, 10.2, 10.3, 10.25, 10.4, 10.2, 10.1],
            "收盤價": [10.0, 10.2, 10.25, 10.3, 10.2, 10.35, 10.15, 10.1],
            "成交股數": [400000] * 8,
            "signal": [1, 0, -1, 1, 0, -1, 0, 0],
            "reason_tags": ["進場", "", "退出", "再進場", "", "退出", "", ""],
        },
        index=dates,
    )
    if variant == "missing":
        frame.loc[dates[1], "開盤價"] = np.nan
        frame.loc[dates[2], "成交股數"] = 0
        frame.loc[dates[4], "收盤價"] = np.nan
        frame["trading_status"] = ["", "", "halted", "", "", "", "", ""]
        frame["is_suspended"] = [False, False, False, True, False, False, False, False]
    elif variant == "nullable":
        frame["成交股數"] = pd.array(
            [400000, pd.NA, 0, 400000, 400000, 400000, 400000, 400000], dtype="Int64"
        )
        frame["signal"] = pd.array([1, pd.NA, -1, 1, 0, -1, 0, 0], dtype="Int64")
        frame["額外文字"] = pd.array(["a", "b", None, "c", "d", "e", "f", "g"], dtype="string")
        frame["額外日期"] = pd.date_range("2024-01-01", periods=8, tz="Asia/Taipei")
    elif variant == "decimal":
        frame["開盤價"] = [Decimal(str(value)) for value in frame["開盤價"]]
        frame["收盤價"] = [Decimal(str(value)) for value in frame["收盤價"]]
        frame["額外大整數"] = [2**53 + index for index in range(len(frame))]
    elif variant == "numeric":
        frame = frame.drop(columns=["reason_tags"])
    elif variant == "duplicate":
        frame["unused"] = 1
        frame.insert(len(frame.columns), "unused", 2, allow_duplicates=True)
    elif variant == "no_trades":
        frame["signal"] = 0
    return frame


@pytest.mark.parametrize("variant", ("normal", "missing", "nullable", "decimal", "numeric", "duplicate"))
def test_next_open_row_values_match_pandas_iterrows(variant: str) -> None:
    frame = _frame(variant)
    actual_rows = list(broker_module._iter_next_open_rows(frame))
    strict_rows = list(frame.iterrows())
    assert len(actual_rows) == len(strict_rows)
    for (actual_date, actual), (strict_date, strict) in zip(actual_rows, strict_rows):
        assert actual_date == strict_date
        for key in ("開盤價", "收盤價", "成交股數", "signal", "reason_tags", "trading_status", "is_suspended"):
            if key in strict:
                assert type(actual[key]) is type(strict[key])
                assert repr(actual[key]) == repr(strict[key])
        if variant == "duplicate":
            assert isinstance(actual, pd.Series)
        else:
            assert not isinstance(actual, pd.Series)


@pytest.mark.parametrize("variant", ("normal", "missing", "nullable", "decimal", "numeric", "duplicate", "no_trades"))
@pytest.mark.parametrize(
    "config",
    (
        BrokerConfig(execution_price="next_open"),
        BrokerConfig(execution_price="next_open", enable_limit_up_down=False, enable_volume_constraint=False),
        BrokerConfig(execution_price="next_open", stop_loss_pct=0.02, take_profit_pct=0.04, allow_reentry=False),
        BrokerConfig(execution_price="next_open", sizing_mode="fixed_amount", fixed_amount=50000),
    ),
)
def test_next_open_reports_match_strict_rows(
    variant: str, config: BrokerConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    frame = _frame(variant)
    with monkeypatch.context() as patch:
        patch.setattr(broker_module, "_iter_next_open_rows", lambda value: value.iterrows())
        strict_broker = BrokerSimulator(deepcopy(config))
        strict_trades, strict_curve = strict_broker.run(frame, 1_000_000)
    actual_broker = BrokerSimulator(deepcopy(config))
    actual_trades, actual_curve = actual_broker.run(frame, 1_000_000)

    assert [asdict(item) for item in actual_trades] == [asdict(item) for item in strict_trades]
    assert_frame_equal(actual_curve, strict_curve, check_exact=True)
    assert actual_curve.attrs == strict_curve.attrs
    assert actual_broker.execution_diagnostics == strict_broker.execution_diagnostics
    if variant == "normal":
        assert strict_trades
    if variant == "no_trades":
        assert not strict_trades


def test_next_open_cancellation_keeps_strict_row_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    counts: list[int] = []
    for strict in (True, False):
        with monkeypatch.context() as patch:
            if strict:
                patch.setattr(broker_module, "_iter_next_open_rows", lambda value: value.iterrows())
            calls = [0]

            def cancel() -> bool:
                calls[0] += 1
                return calls[0] >= 3

            with pytest.raises(InterruptedError, match="回測已取消"):
                BrokerSimulator(BrokerConfig(execution_price="next_open")).run(
                    _frame("normal"), 1_000_000, check_cancel=cancel
                )
            counts.append(calls[0])
    assert counts == [3, 3]


def test_next_open_custom_open_reader_receives_original_series(monkeypatch: pytest.MonkeyPatch) -> None:
    original = broker_module.executable_open
    seen: list[bool] = []

    def custom(row: pd.Series) -> Decimal | None:
        seen.append(isinstance(row, pd.Series))
        return original(row)

    monkeypatch.setattr(broker_module, "executable_open", custom)
    BrokerSimulator(BrokerConfig(execution_price="next_open")).run(_frame("normal"), 1_000_000)
    assert seen and all(seen)


def test_next_open_custom_pandas_iterator_keeps_original_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    original = pd.DataFrame.iterrows
    seen: list[bool] = []

    def observed(frame: pd.DataFrame):
        for date, row in original(frame):
            seen.append(isinstance(row, pd.Series))
            yield date, row

    monkeypatch.setattr(pd.DataFrame, "iterrows", observed)
    BrokerSimulator(BrokerConfig(execution_price="next_open")).run(_frame("normal"), 1_000_000)
    assert seen and all(seen)


def test_next_open_backtest_result_saves_and_reopens(tmp_path) -> None:
    from app_module.backtest_service import BacktestService
    from app_module.registered_strategy_spec import registered_strategy_spec
    from app_module.research_run_dated_equity import research_run_dated_equity_copy
    from app_module.research_run_service import ResearchRunService
    from data_module.config import TWStockConfig
    from decision_module.strategies.registry import StrategyRegistry
    from ui_qt.views.backtest.research_run_metadata import build_single_backtest_metadata

    prices = (
        list(range(100, 180)) + list(range(180, 100, -1))
        + list(range(100, 220)) + list(range(220, 100, -1))
    )
    data = pd.DataFrame(
        {
            "Open": prices,
            "High": [price + 1 for price in prices],
            "Low": [price - 1 for price in prices],
            "Close": prices,
            "Volume": [400000] * len(prices),
        },
        index=pd.bdate_range("2025-01-02", periods=len(prices)),
    )
    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output", profile="test")
    strategy = registered_strategy_spec("baldr_ma_alignment_basic_v1", config={"params": {}})
    start = data.index[0].date().isoformat()
    end = data.index[-1].date().isoformat()
    report = BacktestService(config).run_backtest(
        stock_code="TEST1", start_date=start, end_date=end, strategy_spec=strategy,
        strategy_executor=StrategyRegistry.get_executor(strategy), preloaded_data=data,
        actual_start_date=start, actual_end_date=end, capital=1_000_000,
        execution_price="next_open", enable_overfitting_risk=False,
    )
    assert report.total_trades > 0
    equity = report.details["equity_curve"]
    trades = report.details["trade_list"]
    params = {
        "stock_code": "TEST1", "start_date": start, "end_date": end,
        "strategy_id": strategy.strategy_id, "strategy_params": {}, "capital": 1_000_000,
        "fee_bps": 14.25, "slippage_bps": 5.0, "execution_price": "next_open",
        "sizing_mode": "all_in", "stop_loss_pct": None, "take_profit_pct": None,
    }
    metadata = build_single_backtest_metadata(
        run_id="synthetic-next-open-row-optimization", run_name="隔離回測",
        notes="合成行情", params=params, details=report.details, report=report,
        created_at="2026-12-08T00:00:00",
    )
    service = ResearchRunService(config)
    saved = service.save_run(metadata, research_run_dated_equity_copy(equity), trades)
    reopened = ResearchRunService(config).load_run_data(saved.run_id)

    assert reopened.metadata.payload_hash == saved.payload_hash
    assert reopened.equity["equity"].tolist() == equity["equity"].tolist()
    assert reopened.equity["cash"].tolist() == equity["cash"].tolist()
    assert reopened.equity["position"].tolist() == equity["position"].tolist()
    assert reopened.equity["position_value"].tolist() == equity["position_value"].tolist()
    assert reopened.equity["price"].tolist() == equity["price"].tolist()
    assert len(reopened.trades) == len(trades) == report.total_trades
    assert_frame_equal(
        reopened.trades.reset_index(drop=True), trades.reset_index(drop=True),
        check_dtype=False, check_exact=True,
    )
