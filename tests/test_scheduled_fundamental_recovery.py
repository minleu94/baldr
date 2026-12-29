from datetime import date, datetime, timezone
import json
import sqlite3
from pathlib import Path

import pytest

from scripts.scheduled import recover_monthly_fundamentals as monthly
from scripts.scheduled import recover_statement_announcement_windows as statements
from scripts.scheduled import run_current_fundamentals_scheduled as current
from scripts.scheduled import run_fundamental_recovery_daily as driver
from scripts.scheduled import recover_t57_direct_statement as t57
from scripts.scheduled import run_t57_direct_recovery_batch as direct_batch


def _row(code="2330", market="twse"):
    return {
        "stock_code": code,
        "market": market,
        "period": "2026-11",
        "fetched_at": "2026-12-11T12:00:00Z",
        "source_version": "mops-static-snapshot.v2:source",
    }


def _event(code="2330", market="sii", timestamp="2026-12-10T18:00:00+08:00"):
    return {
        "stock_code": code,
        "market": market,
        "period": "2026-11",
        "announcement_item": "F22",
        "announced_date": timestamp[:10],
        "announced_at": timestamp,
        "subject": "115年11月營業收入",
        "detail_url": "official",
        "raw_sha256": "sha256:" + "a" * 64,
    }


def test_mapping_preserves_capture_available_date_and_rejects_future_market_mismatch():
    rows = [_row(), _row("6488", "tpex"), _row("1234")]
    events = [
        _event(),
        _event("6488", "sii"),
        _event("1234", timestamp="2026-12-12T18:00:00+08:00"),
    ]
    mapped = monthly.build_mapping(rows, events, "batch")
    assert [r["stock_code"] for r in mapped] == ["2330"]
    assert mapped[0]["announced_date"] == "2026-12-10"
    assert mapped[0]["available_date"] == "2026-12-12"
    assert (
        mapped[0]["target_source_version"]
        == "batch|snapshot=mops-static-snapshot.v2:source"
    )
    assert mapped[0]["as_of_date"] == "2026-11-30"


def test_failed_announcement_window_cannot_authorize_earlier_market_event(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(
        monthly,
        "f22_windows",
        lambda *_: [
            (date(2026, 12, 1), date(2026, 12, 5)),
            (date(2026, 12, 6), date(2026, 12, 10)),
        ],
    )
    monkeypatch.setattr(monthly.time, "sleep", lambda _: None)
    raw_row = {
        "TYPEK": "上市",
        "COMPANY_ID": "2330",
        "COMPANY_NAME": "公司",
        "AN_CODE": "F22",
        "CDATE": "115/12/05",
        "CTIME": "18:00:00",
        "SUBJECT": "115年11月營業收入",
    }

    def fetch(market, start, end, **kwargs):
        if market == "sii" and start.day == 6:
            return 522, b"gateway", {}
        data = {"data": [raw_row] if market == "sii" else []}
        return 200, json.dumps(data).encode(), data

    monkeypatch.setattr(monthly, "fetch_ezsearch_window", fetch)
    events, attempts = monthly.get_events(
        tmp_path, [_row(str(2330 + i)) for i in range(6)], "2026-11", date(2026, 12, 11)
    )
    assert not events
    assert len([r for r in attempts if r.get("http_status") == 522]) == 2
    assert (tmp_path / "raw/f22-001-1.json").read_bytes() == b"gateway"


def test_monthly_period_queue_catches_a_gap_after_offline(tmp_path):
    db = tmp_path / "db.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE fundamental_monthly_revenues(period TEXT)")
        conn.executemany(
            "INSERT INTO fundamental_monthly_revenues VALUES (?)",
            [(f"2026-{i:02d}",) for i in range(1, 10)],
        )
    assert monthly.pending_periods(db, "2026-12") == ["2026-12", "2026-10", "2026-11"]


def test_expected_statement_week_does_not_include_incomplete_current_week():
    assert statements.last_complete_weeks(date(2027, 1, 4), 1) == [
        (date(2026, 12, 28), date(2027, 1, 3))
    ]
    assert statements.last_complete_weeks(date(2027, 1, 8), 1) == [
        (date(2026, 12, 28), date(2027, 1, 3))
    ]


def test_catch_up_does_not_start_in_evening_quick_or_paper_window():
    assert driver.in_recovery_window(datetime(2026, 12, 30, 11, 0, tzinfo=timezone.utc))
    assert not driver.in_recovery_window(
        datetime(2026, 12, 30, 12, 20, tzinfo=timezone.utc)
    )
    assert not driver.in_recovery_window(
        datetime(2026, 12, 29, 23, 50, tzinfo=timezone.utc)
    )
    assert direct_batch.in_window(datetime(2026, 12, 30, 7, 30, tzinfo=timezone.utc))
    assert not direct_batch.in_window(
        datetime(2026, 12, 30, 12, 20, tzinfo=timezone.utc)
    )


def test_unverified_statement_receipt_requires_next_daily_retry(tmp_path):
    status = tmp_path / "latest_status.json"
    status.write_text(json.dumps({"status": "blocked"}))
    assert current.retry_required(
        status, tmp_path / "db.sqlite", datetime.now(timezone.utc)
    ) == (True, "previous_child_not_applied")


def test_missing_formal_scope_cannot_get_historical_pit_credit(tmp_path):
    db = tmp_path / "db.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE fundamental_statement_items(stock_code TEXT,statement_type TEXT,quality TEXT,period TEXT)"
        )
        conn.execute(
            "INSERT INTO fundamental_statement_items VALUES ('2330','income_statement','degraded','2026-Q3')"
        )
        conn.execute(
            "CREATE TABLE fundamental_current_observations(market TEXT,stock_code TEXT,source TEXT,kind TEXT,period TEXT)"
        )
        conn.execute(
            "INSERT INTO fundamental_current_observations VALUES ('twse','2330','mops.current_statement_html.balance','statement_item','2026-Q3')"
        )
    scope = statements.formal_scope(db, "2026-Q3")
    assert scope["missing_formal_keys"] == [["twse", "2330", "balance_sheet"]]
    assert scope["degraded_formal_keys"] == [["2330", "income_statement"]]
    assert scope["historical_pit_credit"] is False


def test_numbered_header_date_and_currency_variants_are_exact():
    assert (
        t57.normalize_header_dates("民國一一五年及一一四年一月一日至九月三十日", 115)
        == "民國115年及114年1月1日至9月30日"
    )
    assert t57.numeric_cell("( $  1,234 )") == -1234
    with pytest.raises(ValueError):
        t57.numeric_cell("12 34")


def test_xbrl_fact_requires_exact_entity_period_currency_and_scale():
    html = """<xbrli:unit id="TWD"><xbrli:measure>iso4217:TWD</xbrli:measure></xbrli:unit>
    <xbrli:context id="current"><xbrli:entity><xbrli:identifier>2330</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startdate>2026-07-01</xbrli:startdate><xbrli:enddate>2026-09-30</xbrli:enddate></xbrli:period></xbrli:context>
    <xbrli:context id="year"><xbrli:entity><xbrli:identifier>2330</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startdate>2026-01-01</xbrli:startdate><xbrli:enddate>2026-09-30</xbrli:enddate></xbrli:period></xbrli:context>
    <xbrli:context id="wrong"><xbrli:entity><xbrli:identifier>9999</xbrli:identifier></xbrli:entity><xbrli:period><xbrli:startdate>2026-07-01</xbrli:startdate><xbrli:enddate>2026-09-30</xbrli:enddate></xbrli:period></xbrli:context>
    <table><tr><td>4000</td><td><span class="zh">營業收入</span></td>
    <td><ix:nonfraction contextref="current" name="ifrs-full:Revenue" unitref="TWD" scale="3">100</ix:nonfraction></td>
    <td><ix:nonfraction contextref="year" name="ifrs-full:Revenue" unitref="TWD" scale="3">300</ix:nonfraction></td>
    <td><ix:nonfraction contextref="wrong" name="ifrs-full:Revenue" unitref="TWD" scale="3">200</ix:nonfraction></td></tr>
    <tr><td>7050</td><td>財務成本</td><td><ix:nonfraction contextref="current" name="ifrs-full:FinanceCosts" unitref="TWD" scale="0">99</ix:nonfraction></td></tr></table>"""
    facts = t57.xbrl_period_facts(html, "2330", date(2026, 9, 30), "income_statement")
    assert (
        len(facts) == 1
        and facts[0]["item_code"] == "4000"
        and facts[0]["amount"] == 100
        and facts[0]["context_id"] == "current"
    )
