from types import SimpleNamespace
from unittest.mock import MagicMock

from ui_qt.views.backtest.selection_sources import populate_preset_options, selected_stock_codes


def _unused():
    raise AssertionError("inactive source must not be read")


def test_single_stock_selection_does_not_read_any_watchlist():
    assert selected_stock_codes("單一股票", lambda: " 2330 ", _unused, _unused, _unused) == ["2330"]
    assert selected_stock_codes("單一股票", lambda: " ", _unused, _unused, _unused) == []


def test_watchlist_selection_keeps_source_and_order():
    shared = SimpleNamespace(get_stock_codes=lambda: ["2330", "2317"])
    assert selected_stock_codes("選股清單", _unused, lambda: "watchlist_default", lambda: shared, _unused) == ["2330", "2317"]
    repo = MagicMock()
    repo.load_watchlist.return_value = SimpleNamespace(codes=["0050", "2330"])
    assert selected_stock_codes("選股清單", _unused, lambda: "saved-id", _unused, lambda: repo) == ["0050", "2330"]
    repo.load_watchlist.assert_called_once_with("saved-id")
    assert selected_stock_codes("選股清單", _unused, lambda: None, _unused, _unused) == []


def test_preset_list_distinguishes_empty_and_failed_reads():
    combo, service, logger = MagicMock(), MagicMock(), MagicMock()
    service.list_presets.return_value = []
    populate_preset_options(combo, service, logger)
    combo.addItem.assert_any_call("（尚無預設，請先儲存）", None)
    combo.reset_mock()
    service.list_presets.side_effect = RuntimeError("unavailable")
    populate_preset_options(combo, service, logger)
    combo.addItem.assert_any_call("（載入失敗）", None)
