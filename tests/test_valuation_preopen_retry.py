"""估值補試只接受官方交易日與完整雙市場同次來源。"""
from datetime import date, datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode
import json

import pytest

from scripts.scheduled.run_valuation_preopen_retry import _run_once


class Calendar:
    def get_recent_official_trading_days(self, reference, count, **kwargs):
        assert kwargs == {"include_reference": False, "allow_online_probe": False}
        return [{"date_str": "2026-11-19", "is_trading_day": True}]


class Provider:
    def __init__(self, states):
        self.states = states

    def read_current(self, stock_code, *, expected_market_date):
        assert stock_code == "2330" and expected_market_date == date(2026, 11, 19)
        return SimpleNamespace(market_coverage=[
            SimpleNamespace(market=market, status=status)
            for market, status in self.states.items()
        ])


def run_fixture(tmp_path: Path, before, after, *, capture_status="captured", capture_date=date(2026, 11, 19)):
    calls = []
    states = [before, after]

    def provider():
        return Provider(states[min(len(calls), 1)])

    def capture(root):
        calls.append(root)
        return SimpleNamespace(
            status=capture_status, run_id="fixture", receipt_path=tmp_path / "receipt.json",
            receipt_sha256="test", completed_at=datetime(2026, 11, 19, 23, 46, tzinfo=timezone.utc),
            markets=[SimpleNamespace(market=market, status="captured", source_date=capture_date)
                     for market in ("twse", "tpex")],
        )

    result = _run_once(observed=datetime(2026, 11, 19, 23, 45, tzinfo=timezone.utc),
                       output_root=tmp_path, calendar=Calendar(),
                       provider_factory=provider, capture=capture)
    return result, calls


def test_missing_or_stale_valuation_retries_and_checks_both_markets(tmp_path):
    result, calls = run_fixture(tmp_path, {"twse": "stale", "tpex": "ready"},
                               {"twse": "ready", "tpex": "ready"})
    assert result["status"] == "captured" and calls == [tmp_path]
    assert result["target_session"] == "2026-11-19"
    assert result["formal_db_written"] is False and result["historical_pit"] is False


def test_ready_does_not_contact_official_sources(tmp_path):
    result, calls = run_fixture(tmp_path, {"twse": "ready", "tpex": "ready"}, {})
    assert result["status"] == "already_current" and calls == []


@pytest.mark.parametrize("status", ["invalid", "out_of_sync", "freshness_unverified"])
def test_invalid_or_future_market_stays_blocked(tmp_path, status):
    result, calls = run_fixture(tmp_path, {"twse": status, "tpex": "ready"}, {})
    assert result["status"] == "blocked" and calls == []


@pytest.mark.parametrize("capture_status,capture_date,after", [
    ("degraded", date(2026, 11, 19), {"twse": "ready", "tpex": "ready"}),
    ("captured", date(2026, 11, 18), {"twse": "ready", "tpex": "ready"}),
    ("captured", date(2026, 11, 19), {"twse": "stale", "tpex": "ready"}),
])
def test_capture_cannot_claim_success_without_same_target_in_both_markets(tmp_path, capture_status, capture_date, after):
    result, calls = run_fixture(tmp_path, {"twse": "missing", "tpex": "ready"}, after,
                               capture_status=capture_status, capture_date=capture_date)
    assert result["status"] == "blocked" and len(calls) == 1


def test_real_capture_and_provider_bind_previous_session_without_formal_db(tmp_path):
    from data_module.current_official_valuation import (
        CurrentOfficialValuationReadProvider, capture_current_official_valuation,
    )
    before_time = datetime(2026, 11, 19, 23, 45, tzinfo=timezone.utc)
    captured_time = datetime(2026, 11, 19, 23, 46, tzinfo=timezone.utc)
    after_time = datetime(2026, 11, 19, 23, 47, tzinfo=timezone.utc)
    twse_url = "https://openapi.twse.com.tw/v1/exchangeReport/BWIBBU_ALL"
    tpex_url = "https://www.tpex.org.tw/web/stock/aftertrading/peratio_analysis/pera_result.php"
    twse = json.dumps([{"Date": "115/11/19", "Code": "2330", "PEratio": "24.5",
                        "DividendYield": "2.1", "PBratio": "6.25"}]).encode()
    tpex = ("<html><body><div>資料日期：115/11/19</div><div>全部產業</div>"
            "<table><tr><th>股票代號</th><th>名稱</th><th>本益比</th>"
            "<th>殖利率(%)</th><th>股價淨值比</th></tr>"
            "<tr><td>6488</td><td>test</td><td>18</td><td>3</td><td>2</td></tr>"
            "</table></body></html>").encode("utf-8")
    responses = [
        SimpleNamespace(content=twse, url=twse_url, status_code=200, headers={}),
        SimpleNamespace(content=tpex, url=tpex_url + "?" + urlencode({"l": "zh-tw", "o": "htm", "s": "0"}), status_code=200, headers={}),
    ]
    session = SimpleNamespace(get=lambda *args, **kwargs: responses.pop(0))
    state = {"captured": False}

    def provider():
        clock = after_time if state["captured"] else before_time
        return CurrentOfficialValuationReadProvider(tmp_path, clock=lambda: clock)

    def capture(root):
        result = capture_current_official_valuation(root, session=session, clock=lambda: captured_time)
        state["captured"] = True
        return result

    result = _run_once(observed=before_time, output_root=tmp_path, calendar=Calendar(),
                       provider_factory=provider, capture=capture)
    assert result["status"] == "captured" and result["network_attempted"] is True
    assert result["before"] == {"twse": "missing", "tpex": "missing"}
    assert result["after"] == {"twse": "ready", "tpex": "ready"}
    assert Path(result["capture_receipt_path"]).is_file()
    assert not list(tmp_path.rglob("*.db"))
