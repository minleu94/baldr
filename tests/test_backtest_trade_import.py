from types import SimpleNamespace
from unittest.mock import MagicMock

from app_module.portfolio_source_adapter import build_backtest_trade_source
from ui_qt.views.backtest.trade_import import (
    build_trade_record_source, prefill_backtest_trade_dialog,
)


def test_prefill_preserves_forced_liquidation_and_missing_date():
    dialog = MagicMock()
    dialog.strategy_combo.count.return_value = 2
    dialog.strategy_combo.itemData.side_effect = ["other", "strategy-a"]
    missing = []
    chosen = prefill_backtest_trade_dialog(
        dialog, "2330", "台積電", 42.0, 1, "not-a-date", missing, True, "sell",
        lambda: "strategy-a",
    )
    assert chosen == "strategy-a"
    assert missing == ["交易日期"]
    dialog.side_combo.setCurrentIndex.assert_called_once_with(1)
    dialog.strategy_combo.setCurrentIndex.assert_called_once_with(1)
    text = dialog.notes_input.setPlainText.call_args.args[0]
    assert "強制平倉" in text and "交易日期" in text
    dialog.date_input.setDate.assert_not_called()


def test_trade_record_source_preserves_provenance_and_forced_reason():
    repo = MagicMock()
    repo.get_run.return_value = SimpleNamespace(promoted_version_id="version-a")
    row = {"stock_code": "2330", "side": "sell", "quantity": 1, "price": 42}
    source, summary = build_trade_record_source(
        "run-a", {"stock_code": "2330", "strategy_id": "strat"},
        SimpleNamespace(validation_status=SimpleNamespace(value="PASS")), repo,
        "other-strategy", row, True, build_backtest_trade_source, MagicMock(),
    )
    assert source.source_id == "run-a"
    assert summary["strategy_id"] == "strat"
    assert summary["validation_status"] == "PASS"
    assert summary["exit_reason"] == "強制平倉"
    repo.get_run.assert_called_once_with("run-a")
