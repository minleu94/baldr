"""Tier-1 PIT 每日輕量快照收集器測試。"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from scripts.scheduled.capture_tier1_pit_snapshots import (
    TPEX_CREDIT_OPENAPI_URL,
    TPEX_MOPS_REVENUE_URL,
    TPEX_SBL_OPENAPI_URL,
    TWSE_CREDIT_OPENAPI_URL,
    TWSE_MOPS_REVENUE_URL,
    capture_credit_sbl_snapshot,
    capture_mops_first_release_snapshot,
    capture_us_close_clock_snapshot,
)

TAIPEI_TZ = ZoneInfo("Asia/Taipei")


def _fake_mops_fetcher(twse_rows: list[dict], tpex_rows: list[dict]):
    def _fetch(url: str, timeout: int) -> bytes:
        assert timeout == 35
        if url == TWSE_MOPS_REVENUE_URL:
            return json.dumps(twse_rows, ensure_ascii=False).encode("utf-8")
        if url == TPEX_MOPS_REVENUE_URL:
            return json.dumps(tpex_rows, ensure_ascii=False).encode("utf-8")
        raise AssertionError(f"unexpected url: {url}")

    return _fetch


def test_mops_first_release_revision_and_idempotency(tmp_path: Path) -> None:
    twse_v1 = [
        {
            "公司代號": "2330",
            "公司名稱": "台積電",
            "資料年月": "11511",
            "營業收入-當月營收": "300000000",
            "營業收入-去年當月營收": "250000000",
            "營業收入-去年同月增減(%)": "20.0",
        }
    ]
    tpex_v1 = [
        {
            "公司代號": "5347",
            "公司名稱": "世界",
            "資料年月": "11511",
            "營業收入-當月營收": "4000000",
            "營業收入-去年當月營收": "3500000",
            "營業收入-去年同月增減(%)": "14.29",
        }
    ]
    fixed_now = lambda: datetime(2026, 12, 1, 18, 30, 0, tzinfo=TAIPEI_TZ)

    res1 = capture_mops_first_release_snapshot(
        snapshot_date="2026-12-01",
        output_root=tmp_path,
        fetcher=_fake_mops_fetcher(twse_v1, tpex_v1),
        now_fn=fixed_now,
    )
    assert res1["status"] == "OK"
    assert res1["counts"]["first_release"] == 2
    assert res1["counts"]["revision"] == 0

    # 同一天重跑相同內容應冪等跳過
    res1_dup = capture_mops_first_release_snapshot(
        snapshot_date="2026-12-01",
        output_root=tmp_path,
        fetcher=_fake_mops_fetcher(twse_v1, tpex_v1),
        now_fn=fixed_now,
    )
    assert res1_dup["status"] == "IDEMPOTENT_SKIP"

    # 次日 2330 營收更正，5347 不變
    twse_v2 = [
        {
            **twse_v1[0],
            "營業收入-當月營收": "301000000",
            "營業收入-去年同月增減(%)": "20.4",
        }
    ]
    res2 = capture_mops_first_release_snapshot(
        snapshot_date="2026-12-02",
        output_root=tmp_path,
        fetcher=_fake_mops_fetcher(twse_v2, tpex_v1),
        now_fn=lambda: datetime(2026, 12, 2, 18, 30, 0, tzinfo=TAIPEI_TZ),
    )
    assert res2["status"] == "OK"
    assert res2["counts"]["first_release"] == 0
    assert res2["counts"]["revision"] == 1
    assert res2["counts"]["unchanged"] == 1


def _fake_yahoo_payload(closes: list[float]) -> bytes:
    base = datetime(2026, 10, 1, 16, 0, 0)
    timestamps = [int((base + timedelta(days=i)).timestamp()) for i in range(len(closes))]
    return json.dumps(
        {
            "chart": {
                "result": [
                    {
                        "meta": {"gmtoffset": -18000},
                        "timestamp": timestamps,
                        "indicators": {"quote": [{"close": closes}]},
                    }
                ]
            }
        }
    ).encode("utf-8")


def test_us_close_clock_before_and_after_0800_cutoff(tmp_path: Path) -> None:
    closes = [100.0 + i * 0.5 for i in range(30)]
    payload = _fake_yahoo_payload(closes)

    ok_res = capture_us_close_clock_snapshot(
        execution_date="2026-12-01",
        output_root=tmp_path,
        fetcher=lambda _url, _t: payload,
        now_fn=lambda: datetime(2026, 12, 1, 7, 40, 0, tzinfo=TAIPEI_TZ),
    )
    assert ok_res["status"] == "OK"
    assert ok_res["bridge_state"] == "SINGLE_SESSION"

    daily_data = json.loads(Path(ok_res["daily_path"]).read_text(encoding="utf-8"))
    assert daily_data["advisory_only"] is True
    assert daily_data["auto_position_scaling"] is False

    late_res = capture_us_close_clock_snapshot(
        execution_date="2026-12-02",
        output_root=tmp_path,
        fetcher=lambda _url, _t: payload,
        now_fn=lambda: datetime(2026, 12, 2, 8, 5, 0, tzinfo=TAIPEI_TZ),
    )
    assert late_res["bridge_state"] == "LATE_UNAVAILABLE"


def test_credit_sbl_snapshot_preserves_units_and_idempotency(tmp_path: Path) -> None:
    def _fake_credit_fetcher(url: str, timeout: int) -> bytes:
        assert timeout == 35
        if url == TWSE_CREDIT_OPENAPI_URL:
            return json.dumps([{"股票代號": "2330", "融資今日餘額": "1000"}]).encode("utf-8")
        if url == TPEX_CREDIT_OPENAPI_URL:
            return json.dumps([{"Date": "1151201", "SecuritiesCompanyCode": "5347"}]).encode("utf-8")
        if url == TPEX_SBL_OPENAPI_URL:
            return json.dumps([{"Date": "1151201", "Code": "5347", "Balance": "120"}]).encode("utf-8")
        raise AssertionError(f"unexpected url: {url}")

    fixed_now = lambda: datetime(2026, 12, 1, 18, 35, 0, tzinfo=TAIPEI_TZ)
    res1 = capture_credit_sbl_snapshot(
        snapshot_date="2026-12-01",
        output_root=tmp_path,
        fetcher=_fake_credit_fetcher,
        now_fn=fixed_now,
    )
    assert res1["status"] == "OK"
    assert res1["total_rows"] == 3

    daily = json.loads(Path(res1["daily_path"]).read_text(encoding="utf-8"))
    assert daily["sbl_contract"] == "securities_lending_short_sale_balance"
    assert daily["unit_policy"] == "preserve_native_units_no_cross_market_sum"
    units = {s["source_key"]: s["native_unit"] for s in daily["sources"]}
    assert units == {
        "twse_11680_mi_margn": "trading_units",
        "tpex_11387_margin_balance": "lots",
        "tpex_11632_margin_sbl": "lots",
    }

    res_dup = capture_credit_sbl_snapshot(
        snapshot_date="2026-12-01",
        output_root=tmp_path,
        fetcher=_fake_credit_fetcher,
        now_fn=fixed_now,
    )
    assert res_dup["status"] == "IDEMPOTENT_SKIP"


def test_credit_sbl_snapshot_marks_lag_and_uses_response_completion_clock(tmp_path: Path) -> None:
    clock = datetime(2026, 12, 3, 18, 35, tzinfo=TAIPEI_TZ)
    rows = {
        TWSE_CREDIT_OPENAPI_URL: [{"股票代號": "2330"}],
        TPEX_CREDIT_OPENAPI_URL: [{"Date": "1151202"}, {"Date": "1151202"}],
        TPEX_SBL_OPENAPI_URL: [{"Date": "1151203"}, {"Date": "1151202"}],
    }

    def fetch(url: str, _timeout: int) -> bytes:
        nonlocal clock
        clock += timedelta(seconds=3)
        return json.dumps(rows[url]).encode()

    result = capture_credit_sbl_snapshot(
        snapshot_date="2026-12-03", output_root=tmp_path, fetcher=fetch, now_fn=lambda: clock,
    )
    daily = json.loads(Path(result["daily_path"]).read_text(encoding="utf-8"))
    twse, margin, sbl = daily["sources"]
    assert twse["observed_at"] == "2026-12-03T18:35:03+08:00"
    assert margin["observed_at"] == "2026-12-03T18:35:06+08:00"
    assert margin["verified_source_date"] == "2026-12-02"
    assert margin["source_period_status"] == "lagging"
    assert twse["verified_source_date"] is None
    assert sbl["verified_source_date"] is None
    assert twse["source_period_status"] == sbl["source_period_status"] == "unverified"
