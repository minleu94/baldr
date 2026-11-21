"""隔離保存 TWSE 政府開放資料的 ML 競技場候選來源收據。"""

from __future__ import annotations

import datetime as dt
import csv
import hashlib
import io
import json
import os
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo


TAIPEI = ZoneInfo("Asia/Taipei")
UTC = dt.timezone.utc
SCHEMA_VERSION = "baldr-odl-candidate-capture.v6"
PREVIOUS_SCHEMA_VERSION = "baldr-odl-candidate-capture.v5"
BREADTH_INPUT_SCHEMA_VERSION = "baldr-odl-market-breadth-inputs.v1"
CALENDAR_ARTIFACT_SCHEMA_VERSION = "baldr-odl-calendar-evidence.v2"
NORMALIZER_VERSION = "baldr-odl-normalizer.v3"
FILTER_POLICY_VERSION = "fixed-20-symbol-latest-common-session.v2"
MAX_MARKET_DATA_SESSION_LAG = 1
SYMBOLS = (
    "2308", "2313", "2317", "2327", "2330", "2337", "2344", "2345",
    "2367", "2368", "2383", "2408", "2454", "3017", "3037", "3189",
    "3481", "3715", "6770", "8046",
)
DEFAULT_ALLOWED_ROOT = Path(
    r"C:\Users\archi\.codex\visualizations\2026\11\05\01a1add3-5b4a-7d12-8860-b58d4d000980"
)
DEFAULT_OUTPUT_ROOT = DEFAULT_ALLOWED_ROOT / "baldr_odl_arena_candidate_capture"
OPENAPI_BASE = "https://openapi.twse.com.tw/v1"
LICENSE_URL = "https://data.gov.tw/license"
DATA_PROVIDER = "金融監督管理委員會證券期貨局"
DATA_OPERATOR = "臺灣證券交易所（TWSE）"
MAX_RESPONSE_BYTES = 5 * 1024 * 1024
MAX_TOTAL_RESPONSE_BYTES = 15 * 1024 * 1024
MAX_TRI_DECODE_DIAGNOSTIC_BYTES = 4096
MAX_BREADTH_PROJECTION_ROWS = 5000
MAX_BREADTH_PROJECTION_BYTES = 2 * 1024 * 1024
HTTP_TIMEOUT_SECONDS = 15
USER_AGENT = "Baldr-Research-ODL-Candidate-Capture/1.0"


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    title: str
    endpoint: str
    filename: str
    data_url: str
    scope: str


DATASETS = (
    DatasetSpec(
        "11549", "上市個股日成交資訊", f"{OPENAPI_BASE}/exchangeReport/STOCK_DAY_ALL",
        "listed_stock_daily_bars.json", "https://data.gov.tw/dataset/11549",
        "固定 20 檔保存日 OHLCV；另保存最新共同市場資料日的 Code／ClosingPrice 精簡投影供本機候選 breadth 重算；完整回應不落盤。",
    ),
    DatasetSpec(
        "11755", "發行量加權股價指數歷史資料", f"{OPENAPI_BASE}/indicesReport/MI_5MINS_HIST",
        "taiex_price_index.json", "https://data.gov.tw/dataset/11755",
        "只保存最新共同市場資料日的大盤價格指數 OHLC 列。",
    ),
    DatasetSpec(
        "11871", "發行量加權股價報酬指數", f"{OPENAPI_BASE}/indicesReport/MFI94U",
        "taiex_total_return_index.json", "https://data.gov.tw/dataset/11871",
        "只保存最新共同市場資料日的官方報酬指數原始列；不推算 09:05 指數值。",
    ),
    DatasetSpec(
        "89748", "上市股票除權除息預告表", f"{OPENAPI_BASE}/exchangeReport/TWT48U_ALL",
        "ex_right_preview.json", "https://data.gov.tw/dataset/89748",
        "只保存固定 20 檔的預告列；此非完整公司行動台帳。",
    ),
    DatasetSpec(
        "11677", "集中市場暫停交易證券", f"{OPENAPI_BASE}/exchangeReport/TWTAWU",
        "suspension_snapshot.json", "https://data.gov.tw/dataset/11677",
        "只保存固定 20 檔的目前快照列；每日快照不等於完整歷史台帳。",
    ),
)
CALENDAR_SPEC = DatasetSpec(
    "11761",
    "有價證券集中交易市場開休市日期",
    "https://www.twse.com.tw/holidaySchedule/holidaySchedule?response=open_data",
    "",
    "https://data.gov.tw/dataset/11761",
    "僅讀取資料集 11761 授權的指定年度 CSV；保存解析列與來源收據／雜湊，不保存完整回應本文。",
)
ALL_SPECS = (*DATASETS, CALENDAR_SPEC)
REQUIRED_SOURCE_FIELDS = {
    "11549": {"Date", "Code", "TradeVolume", "TradeValue", "OpeningPrice", "HighestPrice", "LowestPrice", "ClosingPrice", "Transaction"},
    "11755": {"Date", "OpeningIndex", "HighestIndex", "LowestIndex", "ClosingIndex"},
    "11871": {"Date", "TAIEXTotalReturnIndex"},
    "89748": {"Date", "Code", "CashDividend", "StockDividendRatio", "SubscriptionRatio", "SubscriptionPricePerShare"},
    "11677": {"Code", "TradingHaltDate", "TradingHaltTime", "TradingResumptionDate", "TradingResumptionTime"},
    "11761": {"Date", "Name", "Weekday", "Description"},
}


class CaptureError(RuntimeError):
    """候選收集遇到不可安全接受的來源或檔案狀態。"""


class SessionClosedError(CaptureError):
    """官方行事曆指出本日休市，或本日不是平日交易日。"""


def _now_utc() -> dt.datetime:
    return dt.datetime.now(UTC)


def _iso_utc(value: dt.datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _attribution_text(spec: DatasetSpec, year: int) -> str:
    if not spec.dataset_id.isdigit():
        return f"資料來源：{DATA_OPERATOR}官方行事曆；取得年份：{year}。"
    return (
        f"提供機關：{DATA_PROVIDER}；資料來源／維運：{DATA_OPERATOR}；取得年份：{year}；"
        f"資料集：{spec.title}（data.gov.tw dataset ID {spec.dataset_id}；"
        "目錄未提供獨立資料版本）；本資料依政府資料開放授權條款－第1版提供；"
        f"授權網址：{LICENSE_URL}"
    )


def _is_reparse_point(path: Path) -> bool:
    try:
        stat_result = os.lstat(path)
    except FileNotFoundError:
        return False
    try:
        attributes = stat_result.st_file_attributes  # type: ignore[attr-defined]
    except AttributeError:
        return path.is_symlink()
    return bool(attributes & 0x400)


def validate_output_root(output_root: Path) -> Path:
    """限制候選收據只寫入本工作已核准的本機 visualization 子目錄。"""
    supplied = output_root.expanduser()
    if not supplied.is_absolute():
        raise CaptureError("--output-root 必須是絕對路徑")
    allowed_lexical = DEFAULT_ALLOWED_ROOT.absolute()
    try:
        relative = supplied.relative_to(allowed_lexical)
    except ValueError as exc:
        raise CaptureError("--output-root 必須位於已核准的 visualization 根目錄內") from exc
    if not relative.parts:
        raise CaptureError("不可將 visualization 根目錄本身當作輸出目錄")
    if any(part in {".", ".."} for part in relative.parts):
        raise CaptureError("--output-root 不可含路徑穿越元件")
    current = allowed_lexical
    if current.exists() and _is_reparse_point(current):
        raise CaptureError("核准的 visualization 根目錄不得是 reparse point")
    for part in relative.parts:
        current = current / part
        if current.exists() and _is_reparse_point(current):
            raise CaptureError("輸出路徑不得包含 symlink 或 Windows reparse point")
    allowed = allowed_lexical.resolve(strict=True)
    resolved = supplied.resolve(strict=False)
    try:
        resolved.relative_to(allowed)
    except ValueError as exc:
        raise CaptureError("解析後的輸出路徑超出核准的 visualization 根目錄") from exc
    return resolved


def _write_json_create_only(path: Path, value: Any) -> int:
    encoded = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    with path.open("xb") as handle:
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    return len(encoded)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_rows(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list) and all(isinstance(item, dict) for item in payload):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "items", "result"):
            value = payload.get(key)
            if isinstance(value, list) and all(isinstance(item, dict) for item in value):
                return value
    raise CaptureError("來源 JSON schema 不是預期的物件列清單")


def _calendar_rows(payload: Any) -> list[dict[str, Any]]:
    """將 TWSE 年度行事曆的欄位／陣列列正規化為可稽核資料列。"""
    if not isinstance(payload, dict) or payload.get("stat") != "ok":
        raise CaptureError("TWSE 官方行事曆回應狀態無效")
    fields = payload.get("fields")
    values = payload.get("data")
    if not isinstance(fields, list) or not isinstance(values, list):
        raise CaptureError("TWSE 官方行事曆欄位或資料列無效")
    field_map = {"日期": "Date", "名稱": "Name", "說明": "Description"}
    normalized_fields = [field_map.get(str(field), str(field)) for field in fields]
    if not {"Date", "Name", "Description"}.issubset(normalized_fields):
        raise CaptureError("TWSE 官方行事曆欄位不符合預期")
    rows: list[dict[str, Any]] = []
    for values_row in values:
        if not isinstance(values_row, list) or len(values_row) != len(normalized_fields):
            raise CaptureError("TWSE 官方行事曆資料列長度不符合欄位")
        row = dict(zip(normalized_fields, values_row))
        parsed_date = normalize_tw_date(_text_field(row, "Date"))
        if parsed_date is None:
            raise CaptureError("TWSE 官方行事曆包含無效日期")
        row["Weekday"] = "一二三四五六日"[parsed_date.weekday()]
        rows.append(row)
    return rows


def _calendar_csv_rows(body: bytes) -> list[dict[str, Any]]:
    """Parse the licensed data.gov.tw 11761 CSV distribution."""
    field_map = {"日期": "Date", "名稱": "Name", "星期": "Weekday", "說明": "Description"}
    try:
        reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig", errors="strict"), newline=""))
        if not reader.fieldnames or not {"日期", "名稱", "星期", "說明"}.issubset(reader.fieldnames):
            raise CaptureError("政府資料開放平臺 11761 日曆 CSV 欄位不符合預期")
        rows: list[dict[str, Any]] = []
        for source_row in reader:
            if None in source_row or any(value is None for value in source_row.values()):
                raise CaptureError("政府資料開放平臺 11761 日曆 CSV 欄位列數不一致")
            row = {field_map[key]: str(source_row[key]).strip() for key in field_map}
            parsed_date = normalize_tw_date(row["Date"])
            if parsed_date is None:
                raise CaptureError("政府資料開放平臺 11761 日曆 CSV 包含無效日期")
            expected_weekday = "一二三四五六日"[parsed_date.weekday()]
            if row["Weekday"] != expected_weekday:
                raise CaptureError("政府資料開放平臺 11761 日曆 CSV 星期與日期不一致")
            row["Date"] = parsed_date.isoformat()
            rows.append(row)
        if not rows:
            raise CaptureError("政府資料開放平臺 11761 日曆 CSV 沒有資料列")
        return rows
    except UnicodeDecodeError as exc:
        raise CaptureError("政府資料開放平臺 11761 日曆 CSV 不是 UTF-8") from exc


def _schema_status(spec: DatasetSpec, rows: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if not rows:
        return "no_sample_rows", []
    required = REQUIRED_SOURCE_FIELDS[spec.dataset_id]
    missing = [
        f"row[{index}].{field}"
        for index, row in enumerate(rows)
        for field in sorted(required - set(row))
    ]
    return ("valid", []) if not missing else ("invalid", missing)


def _text_field(row: dict[str, Any], *names: str) -> str | None:
    for name in names:
        if name in row and row[name] is not None:
            value = str(row[name]).strip()
            if value:
                return value
    return None


def normalize_tw_date(value: str | None) -> dt.date | None:
    if not value:
        return None
    value = value.strip()
    if re.fullmatch(r"\d{7}", value):
        year, month, day = int(value[:3]), int(value[3:5]), int(value[5:7])
        year += 1911
    elif re.fullmatch(r"\d{8}", value):
        year, month, day = int(value[:4]), int(value[4:6]), int(value[6:8])
    else:
        match = re.fullmatch(r"(\d{3,4})[/-](\d{1,2})[/-](\d{1,2})", value)
        if not match:
            return None
        year, month, day = (int(part) for part in match.groups())
        if year < 1911:
            year += 1911
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def _as_decimal_text(value: Any) -> str | None:
    if value is None:
        return None
    source = str(value).strip().replace(",", "")
    if not source or source.casefold() in {"-", "--", "null", "none", "n/a"}:
        return None
    try:
        number = Decimal(source)
    except (InvalidOperation, ValueError):
        return None
    if not number.is_finite():
        return None
    return format(number, "f")


def _fetch(
    spec: DatasetSpec,
    max_bytes: int = MAX_RESPONSE_BYTES,
    *,
    failure_output_dir: Path | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    started = _now_utc()
    receipt: dict[str, Any] = {
        "dataset_id": spec.dataset_id,
        "title": spec.title,
        "endpoint": spec.endpoint,
        "catalog_url": spec.data_url,
        "license": "Government Open Data License v1" if spec.dataset_id.isdigit() else None,
        "license_url": LICENSE_URL if spec.dataset_id.isdigit() else None,
        "attribution": _attribution_text(spec, started.astimezone(TAIPEI).year),
        "requested_at_utc": _iso_utc(started),
        "source_available_at_utc": None,
        "source_available_at_reason": "catalog does not specify an exact publication timestamp; retain actual local receipt only",
        "received_at_utc": None,
        "failure_observed_at_utc": None,
        "http_status": None,
        "status": "failed",
        "response_bytes": None,
        "response_sha256": None,
        "etag": None,
        "last_modified": None,
        "server_date": None,
        "error_class": None,
    }
    if spec.dataset_id == CALENDAR_SPEC.dataset_id:
        requested_date = f"{dt.datetime.now(TAIPEI).year}0101"
        request_url = f"{spec.endpoint}&date={requested_date}"
        receipt["request_method"] = "GET"
        receipt["request_parameters"] = {
            "response": "open_data",
            "date": requested_date,
        }
        request = urllib.request.Request(
            request_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/csv",
            },
        )
    else:
        request = urllib.request.Request(
            spec.endpoint,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        )
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
            final_host = (response.geturl().split("/", 3)[2]).casefold()
            expected_host = (
                "www.twse.com.tw"
                if spec.dataset_id == CALENDAR_SPEC.dataset_id
                else "openapi.twse.com.tw"
            )
            if final_host != expected_host:
                raise CaptureError("來源重新導向至非預期主機")
            body = response.read(max_bytes + 1)
            received = _now_utc()
            receipt["received_at_utc"] = _iso_utc(received)
            receipt["http_status"] = int(response.status)
            receipt["response_bytes"] = len(body)
            receipt["etag"] = response.headers.get("ETag")
            receipt["last_modified"] = response.headers.get("Last-Modified")
            receipt["server_date"] = response.headers.get("Date")
        if len(body) > max_bytes:
            raise CaptureError("來源回應超出剩餘位元組預算")
        receipt["response_sha256"] = _sha256(body)
        if spec.dataset_id == CALENDAR_SPEC.dataset_id:
            rows = _calendar_csv_rows(body)
        else:
            decoded = json.loads(body.decode("utf-8-sig"))
            rows = _json_rows(decoded)
        receipt["status"] = "received"
        receipt["row_count_in_full_response"] = len(rows)
        return receipt, rows
    except urllib.error.HTTPError as exc:
        receipt["received_at_utc"] = _iso_utc(_now_utc())
        receipt["http_status"] = int(exc.code)
        receipt["failure_observed_at_utc"] = _iso_utc(_now_utc())
        receipt["error_class"] = type(exc).__name__
        return receipt, []
    except (urllib.error.URLError, TimeoutError, socket.timeout, UnicodeDecodeError, json.JSONDecodeError, CaptureError, OSError) as exc:
        receipt["failure_observed_at_utc"] = _iso_utc(_now_utc())
        receipt["error_class"] = (
            "ResponseByteBudgetExceeded"
            if isinstance(exc, CaptureError) and "位元組預算" in str(exc)
            else type(exc).__name__
        )
        if isinstance(exc, json.JSONDecodeError) and spec.dataset_id == "11871" and failure_output_dir is not None:
            diagnostic: dict[str, Any] = {"status": "not_saved", "max_bytes": MAX_TRI_DECODE_DIAGNOSTIC_BYTES}
            if receipt.get("http_status") == 200 and 0 < len(body) <= MAX_TRI_DECODE_DIAGNOSTIC_BYTES:
                diagnostic_path = failure_output_dir / "tri_json_decode_failure.bin"
                try:
                    with diagnostic_path.open("xb") as handle:
                        handle.write(body)
                        handle.flush()
                        os.fsync(handle.fileno())
                    saved = diagnostic_path.read_bytes()
                    if saved != body:
                        raise OSError("diagnostic readback mismatch")
                    diagnostic.update(status="saved", path=diagnostic_path.name, bytes=len(saved), sha256=_sha256(saved))
                except OSError as write_error:
                    diagnostic.update(status="save_failed", error_class=type(write_error).__name__)
            else:
                diagnostic["reason"] = "non_200_empty_or_exceeds_diagnostic_limit"
            receipt["decode_failure_diagnostic"] = diagnostic
        return receipt, []


def _date_rows(rows: Iterable[dict[str, Any]], target_date: dt.date) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in rows:
        row_date = normalize_tw_date(_text_field(row, "Date", "date", "日期", "資料日期"))
        if row_date == target_date:
            output.append(row)
    return output


def _latest_common_market_date(
    capture_date: dt.date,
    stock_rows: Iterable[dict[str, Any]],
    price_index_rows: Iterable[dict[str, Any]],
    total_return_rows: Iterable[dict[str, Any]],
) -> dt.date | None:
    """選出三個價格來源共同具備的最新資料日，不把收件日當作行情日期。"""
    date_sets = []
    for rows in (stock_rows, price_index_rows, total_return_rows):
        dates = {
            value
            for row in rows
            if (value := normalize_tw_date(_text_field(row, "Date", "date", "日期"))) is not None
            and value <= capture_date
        }
        date_sets.append(dates)
    shared_dates = set.intersection(*date_sets) if date_sets else set()
    return max(shared_dates) if shared_dates else None


def _latest_market_date_on_or_before(
    capture_date: dt.date, rows: Iterable[dict[str, Any]]
) -> dt.date | None:
    dates = [
        value
        for row in rows
        if (value := normalize_tw_date(_text_field(row, "Date", "date", "日期"))) is not None
        and value <= capture_date
    ]
    return max(dates) if dates else None


def _future_market_dates(
    capture_date: dt.date, rows: Iterable[dict[str, Any]]
) -> list[str]:
    return sorted({
        value.isoformat()
        for row in rows
        if (value := normalize_tw_date(_text_field(row, "Date", "date", "日期"))) is not None
        and value > capture_date
    })


def _market_session_lag(
    capture_date: dt.date,
    market_data_date: dt.date | None,
    calendar_rows: list[dict[str, Any]],
) -> int | None:
    """依官方行事曆計算行情日到收件日之間跨過的交易日數。"""
    if market_data_date is None or market_data_date > capture_date:
        return None
    lag = 0
    current = market_data_date + dt.timedelta(days=1)
    while current <= capture_date:
        status = _calendar_trading_status(current, calendar_rows)
        if status is None:
            return None
        if status:
            lag += 1
        current += dt.timedelta(days=1)
    return lag


def _calendar_covers_year(target_year: int, rows: list[dict[str, Any]]) -> bool:
    parsed = [normalize_tw_date(_text_field(row, "Date", "date", "日期")) for row in rows]
    valid = [value for value in parsed if value is not None]
    if not valid:
        return False
    last_date = max(valid)
    return last_date.year == target_year and last_date.month == 12 and last_date.day >= 20


def _calendar_covers_date(target_date: dt.date, rows: list[dict[str, Any]]) -> bool:
    parsed = [normalize_tw_date(_text_field(row, "Date", "date", "日期")) for row in rows]
    valid = [value for value in parsed if value is not None]
    return bool(valid) and _calendar_covers_year(target_date.year, rows) and max(valid) >= target_date


def _validate_numeric_fields(rows: list[dict[str, Any]], fields: tuple[str, ...]) -> tuple[bool, list[str]]:
    if len(rows) != 1:
        return False, ["missing_or_ambiguous_date_row"]
    reasons: list[str] = []
    row = rows[0]
    for field in fields:
        value = _as_decimal_text(row.get(field))
        if value is None:
            reasons.append(f"missing_or_invalid_{field}")
        elif Decimal(value) <= 0:
            reasons.append(f"nonpositive_{field}")
    if {"OpeningIndex", "HighestIndex", "LowestIndex", "ClosingIndex"}.issubset(fields) and not reasons:
        opening = Decimal(_as_decimal_text(row["OpeningIndex"]) or "0")
        highest = Decimal(_as_decimal_text(row["HighestIndex"]) or "0")
        lowest = Decimal(_as_decimal_text(row["LowestIndex"]) or "0")
        closing = Decimal(_as_decimal_text(row["ClosingIndex"]) or "0")
        if highest < max(opening, closing) or lowest > min(opening, closing) or highest < lowest:
            reasons.append("invalid_ohlc_order")
    return not reasons, reasons


def _not_requested_receipt(spec: DatasetSpec, reason: str) -> dict[str, Any]:
    return {
        "dataset_id": spec.dataset_id,
        "title": spec.title,
        "endpoint": spec.endpoint,
        "catalog_url": spec.data_url,
        "license": "Government Open Data License v1" if spec.dataset_id.isdigit() else None,
        "license_url": LICENSE_URL if spec.dataset_id.isdigit() else None,
        "attribution": _attribution_text(spec, dt.datetime.now(TAIPEI).year),
        "requested_at_utc": None,
        "source_available_at_utc": None,
        "source_available_at_reason": "not requested",
        "received_at_utc": None,
        "failure_observed_at_utc": None,
        "http_status": None,
        "status": "not_requested",
        "response_bytes": 0,
        "response_sha256": None,
        "error_class": reason,
    }


def _calendar_trading_status(target_date: dt.date, rows: list[dict[str, Any]]) -> bool | None:
    """回傳 True/False；行事曆未涵蓋本年度時回傳 None。"""
    parsed_dates = [
        normalize_tw_date(_text_field(row, "Date", "date", "日期"))
        for row in rows
    ]
    valid_dates = [value for value in parsed_dates if value is not None]
    if not valid_dates or not _calendar_covers_date(target_date, rows):
        return None
    if target_date.weekday() >= 5:
        return False
    matching_rows = [
        row for row, row_date in zip(rows, parsed_dates)
        if row_date == target_date
    ]
    if not matching_rows:
        return True
    descriptions = " ".join(
        " ".join(str(value) for value in row.values())
        for row in matching_rows
    )
    if "開始交易" in descriptions or "補行交易" in descriptions:
        return True
    return False


def _symbol_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    wanted = set(SYMBOLS)
    result = []
    for row in rows:
        code = _text_field(row, "Code", "code", "證券代號", "股票代號", "股票代碼")
        if code in wanted:
            result.append(row)
    return result


def _normalize_stock_row(row: dict[str, Any], market_data_date: dt.date) -> dict[str, Any]:
    code = _text_field(row, "Code", "code", "證券代號", "股票代號", "股票代碼")
    raw_date = _text_field(row, "Date", "date", "日期")
    reasons: list[str] = []
    if normalize_tw_date(raw_date) != market_data_date:
        reasons.append("market_data_date_mismatch")
    if code not in SYMBOLS:
        reasons.append("symbol_outside_registered_cohort")
    fields = {
        "volume_shares": ("TradeVolume", "Volume", "成交股數"),
        "turnover_ntd": ("TradeValue", "成交金額"),
        "open": ("OpeningPrice", "Open", "開盤價"),
        "high": ("HighestPrice", "High", "最高價"),
        "low": ("LowestPrice", "Low", "最低價"),
        "close": ("ClosingPrice", "Close", "收盤價"),
        "change": ("Change", "漲跌價差"),
        "transactions": ("Transaction", "Transactions", "成交筆數"),
    }
    normalized: dict[str, Any] = {}
    for output_name, aliases in fields.items():
        raw = _text_field(row, *aliases)
        number = _as_decimal_text(raw)
        normalized[output_name] = number
        if output_name in {"volume_shares", "turnover_ntd", "open", "high", "low", "close", "transactions"} and number is None:
            reasons.append(f"missing_or_invalid_{output_name}")
    for name in ("open", "high", "low", "close"):
        if normalized[name] is not None and Decimal(normalized[name]) <= 0:
            reasons.append(f"nonpositive_{name}")
    if all(normalized[name] is not None for name in ("open", "high", "low", "close")):
        opening = Decimal(normalized["open"])
        highest = Decimal(normalized["high"])
        lowest = Decimal(normalized["low"])
        closing = Decimal(normalized["close"])
        if highest < max(opening, closing) or lowest > min(opening, closing) or highest < lowest:
            reasons.append("invalid_ohlc_order")
    for name in ("volume_shares", "turnover_ntd", "transactions"):
        if normalized[name] is not None and Decimal(normalized[name]) < 0:
            reasons.append(f"negative_{name}")
    return {
        "effective_date": market_data_date.isoformat(),
        "symbol": code,
        "name": _text_field(row, "Name", "name", "證券名稱", "名稱"),
        **normalized,
        "raw_source_row": row,
        "candidate_status": "candidate" if not reasons else "degraded",
        "degraded_reasons": reasons,
    }


def _market_breadth_input_rows(
    rows: Iterable[dict[str, Any]], market_data_date: dt.date | None
) -> list[dict[str, Any]]:
    """只投影市場日、代碼與收盤價，供本機 60MA breadth 候選重算。"""
    if market_data_date is None:
        return []
    projected: list[dict[str, Any]] = []
    for row in rows:
        if normalize_tw_date(_text_field(row, "Date", "date", "日期")) != market_data_date:
            continue
        symbol = _text_field(row, "Code", "code", "證券代號", "股票代號", "股票代碼")
        if not symbol:
            continue
        raw_close = _text_field(row, "ClosingPrice", "Close", "收盤價")
        close = _as_decimal_text(raw_close)
        valid = close is not None and Decimal(close) > 0
        projected.append({
            "effective_date": market_data_date.isoformat(),
            "symbol": symbol,
            "close": close if valid else None,
            "candidate_status": "candidate" if valid else "degraded",
            "degraded_reason": None if valid else "missing_or_invalid_or_nonpositive_close",
        })
    return projected


def _market_breadth_input_payload(
    receipt: dict[str, Any],
    rows: list[dict[str, Any]],
    source_date: dt.date,
    market_data_date: dt.date | None,
) -> dict[str, Any]:
    projected = _market_breadth_input_rows(rows, market_data_date)
    projected_bytes = json.dumps(
        projected, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    symbols = [str(row["symbol"]) for row in projected]
    valid_count = sum(row["candidate_status"] == "candidate" for row in projected)
    symbol_counts: dict[str, int] = {}
    for symbol in symbols:
        symbol_counts[symbol] = symbol_counts.get(symbol, 0) + 1
    duplicates = sorted(symbol for symbol, count in symbol_counts.items() if count > 1)
    return {
        "schema_version": BREADTH_INPUT_SCHEMA_VERSION,
        "dataset_id": "11549",
        "catalog_url": receipt.get("catalog_url"),
        "license": receipt.get("license"),
        "license_url": receipt.get("license_url"),
        "attribution": receipt.get("attribution"),
        "capture_session_date": source_date.isoformat(),
        "market_data_date": market_data_date.isoformat() if market_data_date else None,
        "received_at_utc": receipt.get("received_at_utc"),
        "source_available_at_utc": receipt.get("source_available_at_utc"),
        "full_response_sha256": receipt.get("response_sha256"),
        "full_response_persisted": False,
        "projection_scope": "all dataset 11549 rows for the latest common market data date; Code and ClosingPrice only",
        "projection_rows": projected,
        "projection_rows_sha256": _sha256(projected_bytes),
        "projection_row_count": len(projected),
        "valid_close_row_count": valid_count,
        "duplicate_symbol_count": len(duplicates),
        "duplicate_symbols": duplicates,
        "candidate_only": True,
        "feature_eligible": False,
        "training_eligible": False,
        "formal_eligible": False,
    }


def _preflight_market_sample_status(spec: DatasetSpec, rows: list[dict[str, Any]]) -> tuple[str, list[str]]:
    if spec.dataset_id not in {"11549", "11755", "11871"}:
        return ("valid", []) if rows else ("no_sample_rows", [])
    if not rows:
        return "missing_required_sample", ["endpoint_returned_no_rows"]
    if spec.dataset_id == "11549":
        sample = next((row for row in rows if _text_field(row, "Code", "code") in SYMBOLS), None)
        if sample is None:
            return "missing_required_sample", ["no_registered_symbol_in_response"]
        sample_date = normalize_tw_date(_text_field(sample, "Date", "date"))
        if sample_date is None:
            return "invalid_sample", ["sample_date_invalid"]
        normalized = _normalize_stock_row(sample, sample_date)
        sample_status = "valid" if normalized["candidate_status"] == "candidate" else "invalid_sample"
        return sample_status, normalized["degraded_reasons"]
    if spec.dataset_id == "11755":
        valid, reasons = _validate_numeric_fields(
            [rows[0]], ("OpeningIndex", "HighestIndex", "LowestIndex", "ClosingIndex")
        )
    else:
        valid, reasons = _validate_numeric_fields([rows[0]], ("TAIEXTotalReturnIndex",))
    return ("valid", []) if valid else ("invalid_sample", reasons)


def _write_source_file(
    run_dir: Path,
    spec: DatasetSpec,
    receipt: dict[str, Any],
    selected: list[dict[str, Any]],
    source_date: dt.date,
    market_data_date: dt.date | None,
) -> None:
    payload = {
        "schema_version": SCHEMA_VERSION,
        "normalizer_version": NORMALIZER_VERSION,
        "filter_policy_version": FILTER_POLICY_VERSION,
        "dataset_id": spec.dataset_id,
        "catalog_url": spec.data_url,
        "source_date": source_date.isoformat(),
        "market_data_date": market_data_date.isoformat() if market_data_date else None,
        "scope": spec.scope,
        "license": receipt.get("license") or ("Government Open Data License v1" if spec.dataset_id.isdigit() else None),
        "license_url": receipt.get("license_url") or (LICENSE_URL if spec.dataset_id.isdigit() else None),
        "attribution": receipt.get("attribution") or _attribution_text(spec, source_date.year),
        "received_at_utc": receipt.get("received_at_utc"),
        "source_available_at_utc": receipt.get("source_available_at_utc"),
        "response_sha256": receipt.get("response_sha256"),
        "full_response_persisted": False,
        "full_response_sha256": receipt.get("response_sha256"),
        "full_response_rows": receipt.get("row_count_in_full_response"),
        "selected_rows": selected,
        "selected_rows_sha256": _sha256(json.dumps(selected, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
        "selected_row_sha256": [
            {
                "row_index": index,
                "symbol": item.get("symbol") or _text_field(item, "Code", "code", "證券代號", "股票代號", "股票代碼"),
                "sha256": _sha256(json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")),
            }
            for index, item in enumerate(selected)
        ],
    }
    if receipt.get("status") == "received":
        _write_json_create_only(run_dir / spec.filename, payload)


def _calendar_evidence_payload(
    receipt: dict[str, Any], rows: list[dict[str, Any]]
) -> tuple[dict[str, Any], str]:
    """保留本次交易日判定實際使用的解析列與原始回應收據。"""
    rows_bytes = json.dumps(
        rows, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    rows_sha256 = _sha256(rows_bytes)
    payload = {
        "schema_version": CALENDAR_ARTIFACT_SCHEMA_VERSION,
        "source_id": CALENDAR_SPEC.dataset_id,
        "endpoint": CALENDAR_SPEC.endpoint,
        "catalog_url": CALENDAR_SPEC.data_url,
        "source_scope": CALENDAR_SPEC.scope,
        "license": receipt.get("license") or "Government Open Data License v1",
        "license_url": receipt.get("license_url") or LICENSE_URL,
        "attribution": receipt.get("attribution") or _attribution_text(
            CALENDAR_SPEC, dt.datetime.now(TAIPEI).year
        ),
        "source_status": receipt.get("status"),
        "source_available_at_utc": receipt.get("source_available_at_utc"),
        "source_available_at_reason": receipt.get("source_available_at_reason"),
        "requested_at_utc": receipt.get("requested_at_utc"),
        "received_at_utc": receipt.get("received_at_utc"),
        "http_status": receipt.get("http_status"),
        "response_bytes": receipt.get("response_bytes"),
        "response_sha256": receipt.get("response_sha256"),
        "etag": receipt.get("etag"),
        "last_modified": receipt.get("last_modified"),
        "server_date": receipt.get("server_date"),
        "parsed_row_count": len(rows),
        "parsed_rows_sha256": rows_sha256,
        "raw_response_persisted": False,
        "parsed_rows_semantics": (
            "Exact parsed JSON rows passed to the trading-calendar coverage and session-open checks; "
            "original response bytes are represented by response_sha256 and are not persisted."
        ),
        "parsed_rows": rows,
    }
    return payload, rows_sha256


def _create_run_directory(output_root: Path, source_date: dt.date) -> Path:
    root = validate_output_root(output_root)
    root.mkdir(parents=True, exist_ok=True)
    if _is_reparse_point(root):
        raise CaptureError("輸出根目錄為 reparse point，拒絕寫入")
    stamp = _now_utc().strftime("%Y%m%dT%H%M%S%fZ")
    run_dir = root / f"capture_odl_{source_date:%Y%m%d}_{stamp}_{uuid.uuid4().hex[:8]}"
    run_dir.mkdir(parents=False, exist_ok=False)
    return run_dir


def capture_candidate(source_date: dt.date, output_root: Path = DEFAULT_OUTPUT_ROOT) -> tuple[Path, dict[str, Any]]:
    now_taipei = dt.datetime.now(TAIPEI)
    if now_taipei.date() != source_date:
        raise CaptureError("只可收集目前台北日期，不可用此工具回補歷史日期")
    if now_taipei.time() < dt.time(16, 30):
        raise CaptureError("盤後候選收集需在台北時間 16:30 後執行")
    calendar_receipt, calendar_rows = _fetch(CALENDAR_SPEC)
    calendar_schema, calendar_missing_fields = (
        _schema_status(CALENDAR_SPEC, calendar_rows)
        if calendar_receipt["status"] == "received"
        else ("not_checked", [])
    )
    calendar_receipt["schema_status"] = calendar_schema
    calendar_receipt["schema_missing_fields"] = calendar_missing_fields
    if calendar_schema == "invalid":
        raise CaptureError("TWSE 官方行事曆 schema 不符合預期")
    calendar_status = _calendar_trading_status(source_date, calendar_rows) if calendar_receipt["status"] == "received" else None
    if calendar_status is False:
        raise SessionClosedError("TWSE 官方行事曆指出本日休市；未建立收集目錄")
    if calendar_status is None:
        raise CaptureError("官方交易行事曆無法證明涵蓋本年度或無法讀取；拒絕建立收集目錄")
    run_dir = _create_run_directory(output_root, source_date)
    receipts: list[dict[str, Any]] = [calendar_receipt]
    all_rows: dict[str, list[dict[str, Any]]] = {}
    all_rows[CALENDAR_SPEC.dataset_id] = calendar_rows
    total_response_bytes = int(calendar_receipt.get("response_bytes") or 0)
    for spec in DATASETS:
        remaining_bytes = MAX_TOTAL_RESPONSE_BYTES - total_response_bytes
        if remaining_bytes <= 0:
            receipt = _not_requested_receipt(spec, "TotalResponseBudgetExceeded")
            rows: list[dict[str, Any]] = []
        else:
            if spec.dataset_id == "11871":
                receipt, rows = _fetch(spec, min(MAX_RESPONSE_BYTES, remaining_bytes), failure_output_dir=run_dir)
            else:
                receipt, rows = _fetch(spec, min(MAX_RESPONSE_BYTES, remaining_bytes))
        receipts.append(receipt)
        total_response_bytes += int(receipt.get("response_bytes") or 0)
        schema_status, missing_fields = _schema_status(spec, rows) if receipt.get("status") == "received" else ("not_checked", [])
        receipt["schema_status"] = schema_status
        receipt["schema_missing_fields"] = missing_fields
        if receipt.get("status") == "failed" and receipt.get("error_class") in {"CaptureError", "ResponseByteBudgetExceeded"}:
            rows = []
        all_rows[spec.dataset_id] = rows

    if any(item.get("error_class") in {"TotalResponseBudgetExceeded", "ResponseByteBudgetExceeded"} for item in receipts):
        run_errors = ["total_response_budget_exceeded"]
    else:
        run_errors = []

    stock_spec, taiex_spec, tri_spec, action_spec, suspension_spec = DATASETS
    latest_market_dates = {
        spec.dataset_id: _latest_market_date_on_or_before(
            source_date, all_rows[spec.dataset_id]
        )
        for spec in (stock_spec, taiex_spec, tri_spec)
    }
    market_data_dates_by_source = {
        dataset_id: value.isoformat() if value else None
        for dataset_id, value in latest_market_dates.items()
    }
    future_market_dates_by_source = {
        spec.dataset_id: _future_market_dates(
            source_date, all_rows[spec.dataset_id]
        )
        for spec in (stock_spec, taiex_spec, tri_spec)
    }
    if any(future_market_dates_by_source.values()):
        run_errors.append("future_market_data_date_in_source_response")
    market_data_date = _latest_common_market_date(
        source_date,
        all_rows[stock_spec.dataset_id],
        all_rows[taiex_spec.dataset_id],
        all_rows[tri_spec.dataset_id],
    )
    market_data_lag_sessions = _market_session_lag(
        source_date, market_data_date, calendar_rows
    )
    if market_data_date is None:
        run_errors.append("no_common_stock_and_index_market_data_date")
    elif market_data_lag_sessions is None or market_data_lag_sessions > MAX_MARKET_DATA_SESSION_LAG:
        run_errors.append("market_data_lag_unknown_or_exceeds_one_session")

    stock_rows = (
        _date_rows(all_rows[stock_spec.dataset_id], market_data_date)
        if market_data_date is not None else []
    )
    stock_selected = _symbol_rows(stock_rows)
    normalized_stocks = (
        [_normalize_stock_row(row, market_data_date) for row in stock_selected]
        if market_data_date else []
    )
    count_by_symbol: dict[str, int] = {symbol: 0 for symbol in SYMBOLS}
    for row in normalized_stocks:
        if row["symbol"] in count_by_symbol:
            count_by_symbol[row["symbol"]] += 1
    missing_symbols = [symbol for symbol, count in count_by_symbol.items() if count == 0]
    duplicate_symbols = [symbol for symbol, count in count_by_symbol.items() if count > 1]
    if missing_symbols:
        run_errors.append("missing_symbols:" + ",".join(missing_symbols))
    if duplicate_symbols:
        run_errors.append("duplicate_symbols:" + ",".join(duplicate_symbols))
    invalid_schemas = [
        f"{receipt['dataset_id']}:{','.join(receipt.get('schema_missing_fields', []))}"
        for receipt in receipts
        if receipt.get("schema_status") == "invalid"
    ]
    if invalid_schemas:
        run_errors.append("invalid_source_schema:" + ";".join(invalid_schemas))
    unverified_empty_schemas = [
        receipt["dataset_id"] for receipt in receipts
        if receipt.get("schema_status") == "no_sample_rows"
        and receipt["dataset_id"] in {"89748", "11677"}
    ]
    if unverified_empty_schemas:
        run_errors.append("empty_action_or_suspension_schema:" + ",".join(unverified_empty_schemas))

    price_index_rows = (
        _date_rows(all_rows[taiex_spec.dataset_id], market_data_date)
        if market_data_date is not None else []
    )
    tri_rows = (
        _date_rows(all_rows[tri_spec.dataset_id], market_data_date)
        if market_data_date is not None else []
    )
    action_rows = _symbol_rows(all_rows[action_spec.dataset_id])
    suspension_rows = _symbol_rows(all_rows[suspension_spec.dataset_id])
    for spec, selected in (
        (taiex_spec, price_index_rows),
        (tri_spec, tri_rows),
        (action_spec, action_rows),
        (suspension_spec, suspension_rows),
    ):
        receipt = next(item for item in receipts if item["dataset_id"] == spec.dataset_id)
        artifact_market_date = (
            market_data_date
            if spec.dataset_id in {"11549", "11755", "11871"}
            else None
        )
        _write_source_file(
            run_dir, spec, receipt, selected, source_date, artifact_market_date
        )
    stock_receipt = next(item for item in receipts if item["dataset_id"] == stock_spec.dataset_id)
    _write_source_file(run_dir, stock_spec, stock_receipt, normalized_stocks, source_date, market_data_date)
    breadth_input_payload = _market_breadth_input_payload(
        stock_receipt, all_rows[stock_spec.dataset_id], source_date, market_data_date
    )
    breadth_input_bytes = 0
    breadth_encoded_bytes = len((json.dumps(
        breadth_input_payload, ensure_ascii=False, indent=2, sort_keys=True
    ) + "\n").encode("utf-8"))
    breadth_scope_within_bounds = (
        breadth_input_payload["projection_row_count"] <= MAX_BREADTH_PROJECTION_ROWS
        and breadth_encoded_bytes <= MAX_BREADTH_PROJECTION_BYTES
    )
    if not breadth_scope_within_bounds:
        run_errors.append("market_breadth_projection_exceeds_storage_bound")
    if stock_receipt.get("status") == "received" and breadth_scope_within_bounds:
        breadth_input_bytes = _write_json_create_only(
            run_dir / "market_breadth_inputs.json", breadth_input_payload
        )

    calendar_payload, calendar_rows_sha256 = _calendar_evidence_payload(
        calendar_receipt, calendar_rows
    )
    calendar_artifact_bytes = _write_json_create_only(
        run_dir / "trading_calendar.json", calendar_payload
    )
    calendar_evidence = {
        "artifact_filename": "trading_calendar.json",
        "artifact_schema_version": CALENDAR_ARTIFACT_SCHEMA_VERSION,
        "artifact_bytes": calendar_artifact_bytes,
        "source_id": CALENDAR_SPEC.dataset_id,
        "source_response_sha256": calendar_receipt.get("response_sha256"),
        "source_received_at_utc": calendar_receipt.get("received_at_utc"),
        "parsed_row_count": len(calendar_rows),
        "parsed_rows_sha256": calendar_rows_sha256,
        "calendar_coverage_status": "current_year_covered",
    }

    degraded_stock_symbols = sorted({
        str(row["symbol"]) for row in normalized_stocks
        if row["candidate_status"] != "candidate"
    })
    if degraded_stock_symbols:
        run_errors.append("degraded_stock_rows:" + ",".join(degraded_stock_symbols))
    price_index_valid, price_index_reasons = _validate_numeric_fields(
        price_index_rows,
        ("OpeningIndex", "HighestIndex", "LowestIndex", "ClosingIndex"),
    )
    tri_valid, tri_reasons = _validate_numeric_fields(
        tri_rows,
        ("TAIEXTotalReturnIndex",),
    )
    current_rows_status = {
        "stock_bars": len(normalized_stocks) == len(SYMBOLS) and not missing_symbols and not duplicate_symbols and not degraded_stock_symbols,
        "taiex_price_index": price_index_valid,
        "taiex_total_return_index": tri_valid,
    }
    if not price_index_valid:
        run_errors.append("taiex_price_index_invalid:" + ",".join(price_index_reasons))
    if not tri_valid:
        run_errors.append("taiex_total_return_index_invalid:" + ",".join(tri_reasons))
    for key, valid in current_rows_status.items():
        if not valid:
            run_errors.append(f"{key}_missing_or_ambiguous")
    if any(item["status"] != "received" for item in receipts):
        run_errors.append("one_or_more_sources_failed")

    successful_receipts = [item for item in receipts if item.get("status") == "received" and item.get("received_at_utc")]
    decision_at = max((item["received_at_utc"] for item in successful_receipts), default=None)
    symbol_status = [
        {
            "symbol": symbol,
            "daily_bar_count": count_by_symbol[symbol],
            "candidate_status": (
                "degraded" if any(row["symbol"] == symbol and row["candidate_status"] == "degraded" for row in normalized_stocks)
                else "candidate" if count_by_symbol[symbol] == 1
                else "missing_or_ambiguous"
            ),
            "degraded_reasons": sorted({
                reason for row in normalized_stocks if row["symbol"] == symbol
                for reason in row["degraded_reasons"]
            }),
            "feature_eligible": False,
            "label_eligible": False,
        }
        for symbol in SYMBOLS
    ]
    _write_json_create_only(run_dir / "source_receipts.json", receipts)
    _write_json_create_only(run_dir / "quality_report.json", {
        "source_date": source_date.isoformat(),
        "market_data_date": market_data_date.isoformat() if market_data_date else None,
        "market_data_lag_sessions": market_data_lag_sessions,
        "market_data_latest_dates_by_source": market_data_dates_by_source,
        "future_market_dates_by_source": future_market_dates_by_source,
        "decision_at_candidate_utc": decision_at,
        "trading_calendar_evidence": calendar_evidence,
        "symbol_count_expected": len(SYMBOLS),
        "symbol_count_with_exactly_one_bar": sum(count == 1 for count in count_by_symbol.values()),
        "missing_symbols": missing_symbols,
        "duplicate_symbols": duplicate_symbols,
        "degraded_stock_symbols": degraded_stock_symbols,
        "daily_bar_rows": len(normalized_stocks),
        "market_breadth_input_rows": breadth_input_payload["projection_row_count"],
        "market_breadth_input_valid_close_rows": breadth_input_payload["valid_close_row_count"],
        "market_breadth_input_duplicate_symbol_count": breadth_input_payload["duplicate_symbol_count"],
        "market_breadth_input_artifact_bytes": breadth_input_bytes,
        "market_breadth_input_within_storage_bound": breadth_scope_within_bounds,
        "market_breadth_computed": False,
        "market_breadth_feature_eligible": False,
        "taiex_price_index_rows": len(price_index_rows),
        "taiex_price_index_valid": price_index_valid,
        "taiex_price_index_degraded_reasons": price_index_reasons,
        "taiex_total_return_index_rows": len(tri_rows),
        "taiex_total_return_index_valid": tri_valid,
        "taiex_total_return_index_degraded_reasons": tri_reasons,
        "ex_right_preview_rows_for_cohort": len(action_rows),
        "suspension_snapshot_rows_for_cohort": len(suspension_rows),
        "source_errors": run_errors,
        "qualified_features": 0,
        "qualified_labels": 0,
    })
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "schema_change": {
            "previous_schema_version": PREVIOUS_SCHEMA_VERSION,
            "change": "preserve v5 capture receipts and selected sources; add a compact all-symbol Code/ClosingPrice projection for the latest common date to support local candidate-only market breadth reconstruction",
            "prior_capture_runs_remain_immutable": True,
            "legacy_readback_policy": (
                "Existing v1/v2/v3/v4/v5 run directories are not migrated; downstream readers must dispatch by "
                "manifest.schema_version."
            ),
        },
        "run_id": run_dir.name,
        "created_at_utc": _iso_utc(_now_utc()),
        "source_date": source_date.isoformat(),
        "capture_session_date": source_date.isoformat(),
        "market_data_date": market_data_date.isoformat() if market_data_date else None,
        "market_data_lag_sessions": market_data_lag_sessions,
        "market_data_latest_dates_by_source": market_data_dates_by_source,
        "future_market_dates_by_source": future_market_dates_by_source,
        "source_timezone": "Asia/Taipei",
        "decision_at_candidate_utc": decision_at,
        "decision_at_policy": "max actual receipt time among current source responses; market_data_date is recorded separately and may be the prior session; this is not a 15:00 decision claim",
        "universe_kind": "fixed_research_only_20_symbol_cohort",
        "symbols": list(SYMBOLS),
        "candidate_only": True,
        "historical_pit_eligible": False,
        "feature_eligible": False,
        "label_eligible": False,
        "training_eligible": False,
        "formal_oos_allowed": False,
        "model_use_claimed": False,
        "benchmark_open_eligible": False,
        "corporate_action_coverage_complete": False,
        "captured_sources": [
            {
                "dataset_id": spec.dataset_id,
                "title": spec.title,
                "catalog_url": spec.data_url,
                "license": "Government Open Data License v1" if spec.dataset_id.isdigit() else None,
                "license_url": LICENSE_URL if spec.dataset_id.isdigit() else None,
                "artifact_filename": (
                    "trading_calendar.json"
                    if spec.dataset_id == CALENDAR_SPEC.dataset_id
                    else spec.filename
                ),
            }
            for spec in ALL_SPECS
        ],
        "trading_calendar_evidence": calendar_evidence,
        "symbol_status": symbol_status,
        "source_errors": run_errors,
        "run_status": "captured_candidate_only" if not run_errors else "captured_degraded_candidate_only",
        "raw_full_responses_persisted": any(
            isinstance(item.get("decode_failure_diagnostic"), dict)
            and item["decode_failure_diagnostic"].get("status") == "saved"
            for item in receipts
        ),
        "raw_response_handling": "Successful full responses are not persisted. A TRI HTTP 200 JSON decode failure may retain its exact response up to 4096 bytes as diagnostic evidence, bound to the source receipt; it is not market data. Existing selected source files retain only the fixed cohort; the separate 11549 breadth-input artifact retains only Code and ClosingPrice projections for the latest common market date.",
        "candidate_feature_inputs": [{
            "feature_id": "market_breadth_60ma_bp",
            "artifact_filename": "market_breadth_inputs.json",
            "artifact_schema_version": BREADTH_INPUT_SCHEMA_VERSION,
            "source_dataset_id": "11549",
            "projection_row_count": breadth_input_payload["projection_row_count"],
            "valid_close_row_count": breadth_input_payload["valid_close_row_count"],
            "max_projection_rows": MAX_BREADTH_PROJECTION_ROWS,
            "max_artifact_bytes": MAX_BREADTH_PROJECTION_BYTES,
            "artifact_bytes": breadth_input_bytes,
            "artifact_written": bool(breadth_input_bytes),
            "projection_rows_sha256": breadth_input_payload["projection_rows_sha256"],
            "candidate_only": True,
            "computed_feature": False,
        }],
        "not_qualified_reasons": [
            "Daily ODL catalogs do not provide a proven exact intraday 09:05 TAIEX TRI receipt.",
            "Verified free ODL feeds do not establish a complete dividends, capital reduction, par-value change, and merger event ledger.",
            "The official TAIEX TRI endpoint's daily row is not treated as an opening TRI observation.",
            "The latest common stock/index market_data_date can precede the capture session; the collector does not infer that those values existed at the earlier session close.",
            "Historical features, labels, prices, and decision timestamps are not calculated or promoted by this capture tool.",
        ],
    }
    _write_json_create_only(run_dir / "manifest.json", manifest)
    return run_dir, manifest


def run_preflight(output_root: Path = DEFAULT_OUTPUT_ROOT) -> dict[str, Any]:
    """只檢查本機輸出位置與官方端點連線，不保存來源資料。"""
    root = validate_output_root(output_root)
    root.mkdir(parents=True, exist_ok=True)
    if _is_reparse_point(root):
        raise CaptureError("輸出根目錄為 reparse point，拒絕寫入")
    results = []
    total_response_bytes = 0
    calendar_coverage_status = "not_checked"
    for spec in ALL_SPECS:
        remaining_bytes = MAX_TOTAL_RESPONSE_BYTES - total_response_bytes
        if remaining_bytes <= 0:
            receipt = _not_requested_receipt(spec, "TotalResponseBudgetExceeded")
            rows: list[dict[str, Any]] = []
        else:
            receipt, rows = _fetch(spec, min(MAX_RESPONSE_BYTES, remaining_bytes))
        total_response_bytes += int(receipt.get("response_bytes") or 0)
        schema_status, missing_fields = _schema_status(spec, rows) if receipt.get("status") == "received" else ("not_checked", [])
        sample_status, sample_reasons = _preflight_market_sample_status(spec, rows) if receipt.get("status") == "received" else ("not_checked", [])
        receipt["schema_status"] = schema_status
        receipt["schema_missing_fields"] = missing_fields
        if spec.dataset_id == CALENDAR_SPEC.dataset_id:
            calendar_coverage_status = (
                "current_year_covered"
                if receipt["status"] == "received"
                and _calendar_covers_date(dt.datetime.now(TAIPEI).date(), rows)
                else "current_year_not_proven"
            )
        results.append({
            "dataset_id": spec.dataset_id,
            "endpoint_host": urllib.parse.urlsplit(spec.endpoint).hostname,
            "status": receipt["status"],
            "row_count": len(rows),
            "error_class": receipt.get("error_class"),
            "response_bytes": receipt.get("response_bytes"),
            "schema_status": schema_status,
            "schema_missing_fields": missing_fields,
            "required_sample_status": sample_status,
            "required_sample_reasons": sample_reasons,
        })
    calendar_result = next((item for item in results if item["dataset_id"] == CALENDAR_SPEC.dataset_id), None)
    if calendar_result:
        calendar_result["coverage_status"] = calendar_coverage_status
    required_market_ids = ("11549", "11755", "11871")
    required_market_rows_present = all(
        any(row["dataset_id"] == required_id and row["row_count"] > 0 for row in results)
        for required_id in required_market_ids
    )
    required_market_schemas_valid = all(
        any(row["dataset_id"] == required_id and row["schema_status"] == "valid" for row in results)
        for required_id in required_market_ids
    )
    return {
        "output_root_writable_candidate": root.exists() and os.access(root, os.W_OK),
        "network_checks": results,
        "passed": (
            all(row["status"] == "received" and row["schema_status"] in {"valid", "no_sample_rows"} for row in results)
            and all(row["required_sample_status"] == "valid" for row in results if row["dataset_id"] in required_market_ids)
            and required_market_rows_present
            and required_market_schemas_valid
            and bool(calendar_result)
            and calendar_coverage_status == "current_year_covered"
        ),
        "saved_source_data": False,
    }
