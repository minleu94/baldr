from __future__ import annotations

import datetime as dt
import hashlib
import json
from zoneinfo import ZoneInfo

from data_module import ml_arena_odl_capture as capture


def test_tri_decode_failure_saves_bounded_exact_body_only_for_capture(tmp_path, monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {}
        body = b"<html>temporary upstream error</html>"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def geturl(self):
            return capture.DATASETS[2].endpoint

        def read(self, limit):
            return self.body[:limit]

    monkeypatch.setattr(capture.urllib.request, "urlopen", lambda *_args, **_kwargs: FakeResponse())
    receipt, rows = capture._fetch(capture.DATASETS[2], failure_output_dir=tmp_path)
    diagnostic = receipt["decode_failure_diagnostic"]
    assert receipt["status"] == "failed" and receipt["error_class"] == "JSONDecodeError"
    assert rows == []
    assert diagnostic["status"] == "saved"
    assert (tmp_path / diagnostic["path"]).read_bytes() == FakeResponse.body
    assert diagnostic["sha256"] == receipt["response_sha256"] == hashlib.sha256(FakeResponse.body).hexdigest()

    preflight, _ = capture._fetch(capture.DATASETS[2])
    assert "decode_failure_diagnostic" not in preflight

    collision, _ = capture._fetch(capture.DATASETS[2], failure_output_dir=tmp_path)
    assert collision["decode_failure_diagnostic"]["status"] == "save_failed"
    assert (tmp_path / diagnostic["path"]).read_bytes() == FakeResponse.body

    FakeResponse.body = b"x" * (capture.MAX_TRI_DECODE_DIAGNOSTIC_BYTES + 1)
    large_dir = tmp_path / "large"
    large_dir.mkdir()
    large, _ = capture._fetch(capture.DATASETS[2], failure_output_dir=large_dir)
    assert large["decode_failure_diagnostic"]["status"] == "not_saved"
    assert list(large_dir.iterdir()) == []


def test_calendar_rows_normalize_official_field_array_payload() -> None:
    rows = capture._calendar_rows({
        "stat": "ok",
        "date": "20260101",
        "fields": ["日期", "名稱", "說明"],
        "data": [["2026-12-25", "行憲紀念日", "依規定放假1日。"]],
    })

    assert rows == [{
        "Date": "2026-12-25",
        "Name": "行憲紀念日",
        "Description": "依規定放假1日。",
        "Weekday": "五",
    }]
    assert capture._schema_status(capture.CALENDAR_SPEC, rows) == ("valid", [])


def test_calendar_csv_fetch_requests_current_year_from_licensed_open_data_endpoint(monkeypatch) -> None:
    class FakeResponse:
        status = 200
        headers = {}

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def geturl(self):
            return capture.CALENDAR_SPEC.endpoint

        def read(self, _limit):
            year = dt.datetime.now(ZoneInfo("Asia/Taipei")).year
            holiday = dt.date(year, 12, 25)
            weekday = "一二三四五六日"[holiday.weekday()]
            return (
                "名稱,日期,星期,說明\n"
                f'"行憲紀念日","{year - 1911}1225","{weekday}","依規定放假1日。"\n'
            ).encode("utf-8")

    observed = {}

    def fake_urlopen(request, timeout):
        observed["url"] = request.full_url
        observed["body"] = request.data
        observed["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr(capture.urllib.request, "urlopen", fake_urlopen)
    receipt, rows = capture._fetch(capture.CALENDAR_SPEC)

    current_year = dt.datetime.now(ZoneInfo("Asia/Taipei")).year
    assert observed["url"] == f"{capture.CALENDAR_SPEC.endpoint}&date={current_year}0101"
    assert observed["body"] is None
    assert receipt["status"] == "received"
    assert receipt["http_status"] == 200
    assert receipt["request_method"] == "GET"
    assert receipt["dataset_id"] == "11761"
    assert receipt["license"] == "Government Open Data License v1"
    assert "金融監督管理委員會證券期貨局" in receipt["attribution"]
    assert "取得年份：2026" in receipt["attribution"]
    assert "有價證券集中交易市場開休市日期" in receipt["attribution"]
    assert "dataset ID 11761" in receipt["attribution"]
    assert "目錄未提供獨立資料版本" in receipt["attribution"]
    assert "https://data.gov.tw/license" in receipt["attribution"]
    assert receipt["request_parameters"]["date"] == f"{current_year}0101"
    assert rows[0]["Date"] == f"{current_year}-12-25"


def test_latest_common_market_date_tracks_session_separately_from_capture_date() -> None:
    capture_date = dt.date(2026, 11, 17)
    stock_rows = [
        {"Date": "1151117", "Code": "2308"},
        {"Date": "1151116", "Code": "2308"},
    ]
    price_rows = [{"Date": "1151116"}]
    tri_rows = [{"Date": "2026-11-16"}]
    calendar_rows = [{
        "Date": "2026-12-25", "Name": "行憲紀念日",
        "Weekday": "五", "Description": "依規定放假1日。",
    }]

    market_data_date = capture._latest_common_market_date(
        capture_date, stock_rows, price_rows, tri_rows
    )

    assert market_data_date == dt.date(2026, 11, 16)
    assert capture._market_session_lag(capture_date, market_data_date, calendar_rows) == 1


def test_market_session_lag_flags_more_than_one_official_session() -> None:
    calendar_rows = [{
        "Date": "2026-12-25", "Name": "行憲紀念日",
        "Weekday": "五", "Description": "依規定放假1日。",
    }]

    assert capture._market_session_lag(
        dt.date(2026, 11, 17), dt.date(2026, 11, 13), calendar_rows
    ) == 2


def test_annual_calendar_covers_sessions_after_last_holiday() -> None:
    rows = [
        {"Date": "2026-01-01", "Name": "開國紀念日", "Weekday": "四", "Description": "放假"},
        {"Date": "2026-12-25", "Name": "行憲紀念日", "Weekday": "五", "Description": "放假"},
    ]
    assert capture._calendar_trading_status(dt.date(2026, 12, 25), rows) is False
    assert capture._calendar_trading_status(dt.date(2026, 12, 27), rows) is False
    assert capture._calendar_trading_status(dt.date(2026, 12, 28), rows) is True
    assert capture._calendar_trading_status(dt.date(2026, 12, 31), rows) is True
    assert capture._calendar_trading_status(dt.date(2027, 1, 1), rows) is None
    assert capture._market_session_lag(dt.date(2026, 12, 28), dt.date(2026, 12, 24), rows) == 1


def test_future_market_data_dates_are_visible_for_fail_closed_handling() -> None:
    assert capture._future_market_dates(
        dt.date(2026, 11, 17), [{"Date": "1151118"}, {"Date": "1151116"}]
    ) == ["2026-11-18"]


def test_market_breadth_projection_stays_below_storage_bound_for_1390_rows() -> None:
    market_data_date = dt.date(2026, 11, 16)
    rows = [
        {
            "Date": "1151116",
            "Code": f"{1000 + index:04d}",
            "ClosingPrice": "123.45",
        }
        for index in range(1390)
    ]
    receipt = {
        "catalog_url": "https://data.gov.tw/dataset/11549",
        "license": "Government Open Data License v1",
        "license_url": "https://data.gov.tw/license",
        "attribution": "source receipt fixture",
        "received_at_utc": "2026-11-17T09:20:01.000000Z",
        "source_available_at_utc": None,
        "response_sha256": "a" * 64,
    }

    payload = capture._market_breadth_input_payload(
        receipt, rows, dt.date(2026, 11, 17), market_data_date
    )
    encoded_bytes = len((json.dumps(
        payload, ensure_ascii=False, indent=2, sort_keys=True
    ) + "\n").encode("utf-8"))

    assert payload["projection_row_count"] == 1390
    assert payload["valid_close_row_count"] == 1390
    assert payload["duplicate_symbol_count"] == 0
    assert encoded_bytes < capture.MAX_BREADTH_PROJECTION_BYTES
    assert payload["candidate_only"] is True
    assert payload["formal_eligible"] is False


def test_capture_persists_latest_common_session_without_formal_credit(tmp_path, monkeypatch) -> None:
    real_datetime = dt.datetime

    class FrozenDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            value = real_datetime(2026, 11, 17, 17, 20, tzinfo=capture.TAIPEI)
            return value if tz is None else value.astimezone(tz)

    allowed_root = tmp_path / "allowed"
    allowed_root.mkdir()
    output_root = allowed_root / "capture"
    monkeypatch.setattr(capture, "DEFAULT_ALLOWED_ROOT", allowed_root)
    monkeypatch.setattr(capture.dt, "datetime", FrozenDateTime)

    calendar_rows = [{
        "Date": "2026-12-25", "Name": "行憲紀念日",
        "Weekday": "五", "Description": "依規定放假1日。",
    }]
    stock_rows = []
    for source_date in ("1151116", "1151117"):
        for symbol in capture.SYMBOLS:
            stock_rows.append({
                "Date": source_date, "Code": symbol, "Name": f"公司{symbol}",
                "TradeVolume": "1000", "TradeValue": "100000",
                "OpeningPrice": "100", "HighestPrice": "102",
                "LowestPrice": "99", "ClosingPrice": "101",
                "Change": "1", "Transaction": "100",
            })
    stock_rows.extend([
        {
            "Date": "1151116", "Code": "9999", "Name": "其他上市證券",
            "TradeVolume": "1000", "TradeValue": "100000",
            "OpeningPrice": "100", "HighestPrice": "102",
            "LowestPrice": "99", "ClosingPrice": "101",
            "Change": "1", "Transaction": "100",
        },
        {
            "Date": "1151116", "Code": "8888", "Name": "缺收盤候選",
            "TradeVolume": "1000", "TradeValue": "100000",
            "OpeningPrice": "100", "HighestPrice": "102",
            "LowestPrice": "99", "ClosingPrice": "--",
            "Change": "1", "Transaction": "100",
        },
    ])
    response_rows = {
        "11761": calendar_rows,
        "11549": stock_rows,
        "11755": [{
            "Date": "1151116", "OpeningIndex": "27000",
            "HighestIndex": "27100", "LowestIndex": "26900", "ClosingIndex": "27050",
        }],
        "11871": [{"Date": "1151116", "TAIEXTotalReturnIndex": "30000"}],
        "89748": [{
            "Date": "2026-11-17", "Code": capture.SYMBOLS[0],
            "CashDividend": "0", "StockDividendRatio": "0",
            "SubscriptionRatio": "0", "SubscriptionPricePerShare": "0",
        }],
        "11677": [{
            "Code": capture.SYMBOLS[0], "TradingHaltDate": "",
            "TradingHaltTime": "", "TradingResumptionDate": "",
            "TradingResumptionTime": "",
        }],
    }

    diagnostic_roots = []

    def fake_fetch(spec, _max_bytes=capture.MAX_RESPONSE_BYTES, *, failure_output_dir=None):
        if spec.dataset_id == "11871":
            diagnostic_roots.append(failure_output_dir)
        rows = response_rows[spec.dataset_id]
        return ({
            "dataset_id": spec.dataset_id,
            "status": "received",
            "http_status": 200,
            "received_at_utc": "2026-11-17T09:20:01.000000Z",
            "requested_at_utc": "2026-11-17T09:20:00.000000Z",
            "response_bytes": 100,
            "response_sha256": "a" * 64,
            "error_class": None,
        }, rows)

    real_fetch = capture._fetch
    monkeypatch.setattr(capture, "_fetch", fake_fetch)
    run_dir, manifest = capture.capture_candidate(dt.date(2026, 11, 17), output_root)
    assert diagnostic_roots == [run_dir]
    assert manifest["raw_full_responses_persisted"] is False

    stock_artifact = json.loads((run_dir / "listed_stock_daily_bars.json").read_text(encoding="utf-8"))
    calendar_artifact = json.loads((run_dir / "trading_calendar.json").read_text(encoding="utf-8"))
    quality = json.loads((run_dir / "quality_report.json").read_text(encoding="utf-8"))
    assert stock_artifact["schema_version"] == "baldr-odl-candidate-capture.v6"
    assert stock_artifact["license"] == "Government Open Data License v1"
    assert stock_artifact["license_url"] == "https://data.gov.tw/license"
    assert "dataset ID 11549" in stock_artifact["attribution"]
    assert "上市個股日成交資訊" in stock_artifact["attribution"]
    assert "金融監督管理委員會證券期貨局" in stock_artifact["attribution"]
    assert "目錄未提供獨立資料版本" in stock_artifact["attribution"]
    assert calendar_artifact["schema_version"] == "baldr-odl-calendar-evidence.v2"
    assert calendar_artifact["license"] == "Government Open Data License v1"
    assert calendar_artifact["license_url"] == "https://data.gov.tw/license"
    assert "dataset ID 11761" in calendar_artifact["attribution"]
    assert "有價證券集中交易市場開休市日期" in calendar_artifact["attribution"]
    assert manifest["source_date"] == "2026-11-17"
    assert manifest["capture_session_date"] == "2026-11-17"
    assert manifest["market_data_date"] == "2026-11-16"
    assert manifest["market_data_lag_sessions"] == 1
    assert manifest["market_data_latest_dates_by_source"] == {
        "11549": "2026-11-17",
        "11755": "2026-11-16",
        "11871": "2026-11-16",
    }
    assert manifest["run_status"] == "captured_candidate_only"
    assert manifest["feature_eligible"] is False
    assert manifest["label_eligible"] is False
    assert manifest["training_eligible"] is False
    assert manifest["formal_oos_allowed"] is False
    assert stock_artifact["source_date"] == "2026-11-17"
    assert stock_artifact["market_data_date"] == "2026-11-16"
    assert len(stock_artifact["selected_rows"]) == len(capture.SYMBOLS)
    assert {row["effective_date"] for row in stock_artifact["selected_rows"]} == {"2026-11-16"}
    breadth_inputs = json.loads((run_dir / "market_breadth_inputs.json").read_text(encoding="utf-8"))
    assert breadth_inputs["schema_version"] == "baldr-odl-market-breadth-inputs.v1"
    assert breadth_inputs["market_data_date"] == "2026-11-16"
    assert breadth_inputs["full_response_persisted"] is False
    assert breadth_inputs["candidate_only"] is True
    assert breadth_inputs["feature_eligible"] is False
    assert breadth_inputs["training_eligible"] is False
    assert breadth_inputs["formal_eligible"] is False
    assert len(breadth_inputs["projection_rows"]) == 22
    assert breadth_inputs["valid_close_row_count"] == 21
    assert {row["symbol"] for row in breadth_inputs["projection_rows"]} >= {"9999", "8888"}
    assert next(row for row in breadth_inputs["projection_rows"] if row["symbol"] == "8888")["close"] is None
    assert quality["market_breadth_input_rows"] == 22
    assert quality["market_breadth_input_valid_close_rows"] == 21
    assert quality["market_breadth_computed"] is False
    assert quality["market_breadth_input_within_storage_bound"] is True
    assert manifest["candidate_feature_inputs"][0]["feature_id"] == "market_breadth_60ma_bp"
    assert manifest["candidate_feature_inputs"][0]["computed_feature"] is False
    assert quality["daily_bar_rows"] == len(capture.SYMBOLS)
    assert quality["market_data_lag_sessions"] == 1

    class BadTriResponse:
        status = 200
        headers = {}
        body = b"<html>upstream temporarily unavailable</html>"

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def geturl(self):
            return capture.DATASETS[2].endpoint

        def read(self, limit):
            return self.body[:limit]

    monkeypatch.setattr(capture.urllib.request, "urlopen", lambda *_args, **_kwargs: BadTriResponse())

    def fetch_with_bad_tri(spec, max_bytes=capture.MAX_RESPONSE_BYTES, *, failure_output_dir=None):
        if spec.dataset_id == "11871":
            return real_fetch(spec, max_bytes, failure_output_dir=failure_output_dir)
        return fake_fetch(spec, max_bytes, failure_output_dir=failure_output_dir)

    monkeypatch.setattr(capture, "_fetch", fetch_with_bad_tri)
    failed_dir, failed_manifest = capture.capture_candidate(dt.date(2026, 11, 17), output_root)
    failed_receipts = json.loads((failed_dir / "source_receipts.json").read_text(encoding="utf-8"))
    failed_quality = json.loads((failed_dir / "quality_report.json").read_text(encoding="utf-8"))
    tri_receipt = next(item for item in failed_receipts if item["dataset_id"] == "11871")
    diagnostic = tri_receipt["decode_failure_diagnostic"]
    assert (failed_dir / diagnostic["path"]).read_bytes() == BadTriResponse.body
    assert diagnostic["sha256"] == tri_receipt["response_sha256"]
    assert failed_manifest["raw_full_responses_persisted"] is True
    assert failed_manifest["run_status"] == "captured_degraded_candidate_only"
    assert "no_common_stock_and_index_market_data_date" in failed_manifest["source_errors"]
    assert failed_manifest["market_data_date"] is None
    assert failed_quality["daily_bar_rows"] == 0

