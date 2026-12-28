"""Tier-1 PIT 每日輕量快照收集器測試。"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

import pytest

from scripts.scheduled.capture_tier1_pit_snapshots import (
    TPEX_CREDIT_OPENAPI_URL,
    CreditSnapshotFetchError,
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


def test_mops_retries_only_reset_market(tmp_path: Path, monkeypatch) -> None:
    calls = []
    monkeypatch.setattr("time.sleep", lambda seconds: None)

    def fetch(url: str, timeout: int) -> bytes:
        calls.append(url)
        if len(calls) == 2:
            raise URLError(ConnectionResetError())
        return b"[]"

    capture_mops_first_release_snapshot(
        snapshot_date="2026-12-18", output_root=tmp_path, fetcher=fetch,
    )
    assert calls == [TWSE_MOPS_REVENUE_URL, TPEX_MOPS_REVENUE_URL, TPEX_MOPS_REVENUE_URL]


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


def test_credit_snapshot_retries_only_failed_source_and_keeps_observation_clock(tmp_path: Path) -> None:
    calls = []
    delays = []
    clock = datetime(2026, 12, 16, 18, 35, tzinfo=TAIPEI_TZ)

    def fetch(url: str, _timeout: int) -> bytes:
        nonlocal clock
        calls.append(url)
        clock += timedelta(seconds=1)
        if url == TPEX_CREDIT_OPENAPI_URL and calls.count(url) == 1:
            raise URLError(ConnectionResetError("reset"))
        return json.dumps([{"Date": "1151216", "Code": "2330"}]).encode()

    result = capture_credit_sbl_snapshot(
        snapshot_date="2026-12-16", output_root=tmp_path, fetcher=fetch,
        now_fn=lambda: clock, sleep_fn=delays.append,
    )
    sources = json.loads(Path(result["daily_path"]).read_text(encoding="utf-8"))["sources"]
    assert calls == [TWSE_CREDIT_OPENAPI_URL, TPEX_CREDIT_OPENAPI_URL,
                     TPEX_CREDIT_OPENAPI_URL, TPEX_SBL_OPENAPI_URL]
    assert delays == [2.0]
    assert [item["fetch_attempts"] for item in sources] == [1, 2, 1]
    assert sources[1]["retry_errors"][0]["type"] == "URLError"
    assert sources[1]["observed_at"] == "2026-12-16T18:35:03+08:00"


@pytest.mark.parametrize("last_status", [200, 525, 403])
def test_credit_tpex_third_gateway_error_is_bounded(tmp_path: Path, last_status: int) -> None:
    calls = []
    delays = []

    def fetch(url: str, _timeout: int) -> bytes:
        calls.append(url)
        if url == TPEX_CREDIT_OPENAPI_URL:
            if calls.count(url) < 3:
                raise URLError(TimeoutError("timeout"))
            code = 525 if calls.count(url) == 3 and last_status != 403 else last_status
            if code != 200:
                raise HTTPError(url, code, "failure", {}, None)
        return b'[{"Date":"1151216","Code":"2330"}]'

    def run():
        return capture_credit_sbl_snapshot(
            snapshot_date="2026-12-16", output_root=tmp_path, fetcher=fetch, sleep_fn=delays.append,
            now_fn=lambda: datetime(2026, 12, 16, 18, 37, tzinfo=TAIPEI_TZ),
        )

    if last_status == 200:
        sources = json.loads(Path(run()["daily_path"]).read_text(encoding="utf-8"))["sources"]
        assert [item["fetch_attempts"] for item in sources] == [1, 4, 1]
        assert sources[1]["retry_errors"][-1]["type"] == "HTTPError"
    else:
        with pytest.raises(CreditSnapshotFetchError) as caught:
            run()
        assert caught.value.attempts == (3 if last_status == 403 else 4)
        assert not (tmp_path / "credit_sbl" / "daily").exists()
    assert delays == ([2.0, 5.0] if last_status == 403 else [2.0, 5.0, 10.0])
    assert calls.count(TWSE_CREDIT_OPENAPI_URL) == 1


def test_credit_snapshot_does_not_retry_http_rejection(tmp_path: Path) -> None:
    calls = []

    def fetch(url: str, _timeout: int) -> bytes:
        calls.append(url)
        raise HTTPError(url, 403, "forbidden", {}, None)

    with pytest.raises(CreditSnapshotFetchError) as caught:
        capture_credit_sbl_snapshot(snapshot_date="2026-12-16", output_root=tmp_path,
                                    fetcher=fetch, sleep_fn=lambda _: pytest.fail("unexpected retry"))
    assert caught.value.attempts == 1
    assert len(calls) == 1
    assert not (tmp_path / "credit_sbl" / "daily").exists()


def test_retried_credit_snapshot_is_readable_only_after_observation(tmp_path: Path) -> None:
    from scripts.research.v27_observed import credit_endpoints

    observed = datetime(2026, 12, 16, 18, 35, tzinfo=TAIPEI_TZ)
    calls = []

    def fetch(url: str, _timeout: int) -> bytes:
        calls.append(url)
        if url == TPEX_CREDIT_OPENAPI_URL and calls.count(url) == 1:
            raise URLError(ConnectionResetError("reset"))
        return json.dumps([{"Date": "1151216", "SecuritiesCompanyCode": "1234",
                            "MarginPurchaseBalance": "17"}]).encode()

    capture_credit_sbl_snapshot(snapshot_date="2026-12-16", output_root=tmp_path,
                                fetcher=fetch, now_fn=lambda: observed, sleep_fn=lambda _: None)
    folder = tmp_path / "credit_sbl"
    endpoints = ["2026-12-15", "2026-12-16"]
    found, _ = credit_endpoints(folder, endpoints, observed)
    assert found == {"2026-12-16": {"1234": 17000}}
    assert credit_endpoints(folder, endpoints, observed - timedelta(seconds=1))[0] == {}


def test_credit_snapshot_rejects_invalid_response_without_retry(tmp_path: Path) -> None:
    calls = []
    def fetch(url: str, _timeout: int) -> bytes:
        calls.append(url)
        return b"not-json"

    with pytest.raises(CreditSnapshotFetchError) as caught:
        capture_credit_sbl_snapshot(snapshot_date="2026-12-16", output_root=tmp_path,
                                    fetcher=fetch, sleep_fn=lambda _: pytest.fail("unexpected retry"))
    assert caught.value.stage == "validate" and caught.value.attempts == 1
    assert len(calls) == 1


def test_credit_snapshot_exhausts_bounded_retries_without_daily_snapshot(tmp_path: Path) -> None:
    calls = []
    delays = []
    def fetch(url: str, _timeout: int) -> bytes:
        calls.append(url)
        raise URLError(TimeoutError("timed out"))

    with pytest.raises(CreditSnapshotFetchError) as caught:
        capture_credit_sbl_snapshot(snapshot_date="2026-12-16", output_root=tmp_path,
                                    fetcher=fetch, sleep_fn=delays.append)
    assert caught.value.attempts == 3
    assert len(calls) == 3 and delays == [2.0, 4.0]
    assert not (tmp_path / "credit_sbl" / "daily").exists()


def test_credit_cli_records_failed_source_without_creating_daily_snapshot(tmp_path: Path, monkeypatch) -> None:
    from scripts.scheduled import capture_tier1_pit_snapshots as module

    def fail(**_kwargs):
        raise CreditSnapshotFetchError("tpex_11387_margin_balance", 3, TimeoutError("timeout"))

    monkeypatch.setattr(module, "capture_credit_sbl_snapshot", fail)
    assert module.main(["--mode", "credit_sbl", "--date", "2026-12-16", "--output-root", str(tmp_path)]) == 1
    failure, = (tmp_path / "credit_sbl" / "failures").glob("*.json")
    receipt = json.loads(failure.read_text(encoding="utf-8"))
    assert receipt["source_key"] == "tpex_11387_margin_balance"
    assert receipt["attempts"] == 3 and receipt["formal_pit"] is False
    assert not (tmp_path / "credit_sbl" / "daily").exists()
