"""個股報告使用單次持倉快照，並保留自訂 provider 契約。"""

from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from app_module.portfolio_service import PortfolioService
from app_module.stock_research_report_service import StockResearchReportReadService
from data_module.config import TWStockConfig


NOW = datetime(2026, 10, 4, 14, tzinfo=ZoneInfo("Asia/Taipei"))


@pytest.fixture
def portfolio(tmp_path):
    config = TWStockConfig(data_root=tmp_path / "data", output_root=tmp_path / "output")
    service = PortfolioService(config, now_provider=lambda: NOW)
    for code, price in (("2330", 100), ("6488", 50)):
        service.record_trade(stock_code=code, stock_name=code, side="buy", quantity=100,
                             price=price, trade_date="2026-09-01", trade_id=f"test-{code}")
    return service


def _report(portfolio):
    config = SimpleNamespace(db_file=None, sqlite_db_file=None, output_root=None)
    return StockResearchReportReadService(config, clock=lambda: NOW, portfolio_service=portfolio)


def _legacy(portfolio):
    return SimpleNamespace(get_position_detail=portfolio.get_position_detail,
                           get_portfolio=portfolio.get_portfolio)


def test_single_snapshot_matches_legacy_and_next_request_reads_new_trades(portfolio, monkeypatch):
    expected = _report(_legacy(portfolio))._read_position("2330", date(2026, 10, 4), {})
    assert expected[0] is not None and expected[0].exposure_bp == 6667
    original_load = portfolio.store.load_trades
    calls = []

    def counted_load():
        calls.append(1)
        return original_load()

    monkeypatch.setattr(portfolio.store, "load_trades", counted_load)
    actual = _report(portfolio)._read_position("2330", date(2026, 10, 4), {})
    assert actual == expected
    assert len(calls) == 1

    portfolio.record_trade(stock_code="6488", stock_name="6488", side="buy", quantity=100,
                           price=50, trade_date="2026-09-02", trade_id="test-new-6488")
    calls.clear()
    refreshed = _report(portfolio)._read_position("2330", date(2026, 10, 4), {})
    assert refreshed[0] is not None and refreshed[0].exposure_bp == 5000
    assert len(calls) == 1


def test_total_failure_and_missing_position_keep_legacy_results(portfolio, monkeypatch):
    def bad_total(_values):
        raise ValueError("模擬持倉總額不可讀")

    monkeypatch.setattr(portfolio, "_sum_money", bad_total)
    actual = _report(portfolio)._read_position("2330", date(2026, 10, 4), {})
    expected = _report(_legacy(portfolio))._read_position("2330", date(2026, 10, 4), {})
    assert actual == expected
    assert actual[0] is not None and actual[0].exposure_bp is None
    assert _report(portfolio)._read_position("9999", date(2026, 10, 4), {}) == (
        _report(_legacy(portfolio))._read_position("9999", date(2026, 10, 4), {})
    )


def test_overridden_provider_methods_keep_original_call_order(portfolio, monkeypatch):
    position = portfolio.get_position_detail("2330")
    calls = []

    def detail(code):
        calls.append(("detail", code))
        return position

    def total():
        calls.append(("portfolio",))
        return SimpleNamespace(total_invested_amount=20000)

    monkeypatch.setattr(portfolio, "get_position_detail", detail)
    monkeypatch.setattr(portfolio, "get_portfolio", total)
    actual = _report(portfolio)._read_position("2330", date(2026, 10, 4), {})
    assert actual[0] is not None and actual[0].exposure_bp == 5000
    assert calls == [("detail", "2330"), ("portfolio",)]
