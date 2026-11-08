"""建立 17 檔 TWSE 研究群的長歷史 ML 競技場候選資料包。

僅唯讀本機 SQLite 與已保存的公司行動因子／事件 sidecar；只在 repo
ignored ``output/`` 寫入衍生資料。不連網、不改正式資料庫、不訓練、不上傳。
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile
from typing import Any, Mapping, Sequence
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
DATA_ROOT = Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data"))
DEFAULT_DATABASE = DATA_ROOT / "sqlite" / "twstock.db"
DEFAULT_ADJUSTMENT_ROOT = DATA_ROOT / "output" / "release_v4" / "corporate_action_adjustments"
DEFAULT_OUTPUT = Path("output/ml_arena_historical_research_20261107")
COHORT = (
    "2308", "2313", "2317", "2327", "2330", "2344", "2345", "2368",
    "2383", "2408", "2454", "3017", "3037", "3189", "3481", "6770", "8046",
)
STRICT_REVENUE_FEATURE_ID = "monthly_revenue_yoy_bp"
ANNOUNCEMENT_REVENUE_FEATURE_ID = "monthly_revenue_yoy_bp_announcement_date_proxy"
MARKET_CONTEXT_FEATURE_IDS = (
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
)
LIQUIDITY_FEATURE_ID = "turnover_amount_average20_twd"
PRICE_VOLUME_FEATURE_IDS = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
)
PRICE_VOLUME_MARKET_CONTEXT_FEATURE_IDS = (
    *PRICE_VOLUME_FEATURE_IDS,
    *MARKET_CONTEXT_FEATURE_IDS,
    LIQUIDITY_FEATURE_ID,
)
ADDITIONAL_ARENA_FEATURE_IDS = (*MARKET_CONTEXT_FEATURE_IDS, LIQUIDITY_FEATURE_ID)
FEATURE_IDS = (
    *PRICE_VOLUME_FEATURE_IDS,
    *MARKET_CONTEXT_FEATURE_IDS,
    LIQUIDITY_FEATURE_ID,
    ANNOUNCEMENT_REVENUE_FEATURE_ID,
)
TIMEZONE_OFFSET = "+08:00"
# 臺灣固定使用 UTC+08:00，無需仰賴 Windows 上未必安裝的 IANA tzdata。
TAIPEI = timezone(timedelta(hours=8))


class BuildError(ValueError):
    """輸入或輸出不符合此研究資料包的固定契約。"""


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _hash_json(value: object) -> str:
    return _hash_bytes(_canonical_json(value).encode("utf-8"))


def _decimal(value: object, field: str) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise BuildError(f"invalid_decimal:{field}") from exc
    if not number.is_finite():
        raise BuildError(f"non_finite_decimal:{field}")
    return number


def _integer_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _date_key(value: str) -> str:
    text = str(value)
    return text.replace("-", "")


def _iso_day(value: str) -> str:
    key = _date_key(value)
    if len(key) != 8 or not key.isdigit():
        raise BuildError(f"invalid_session_date:{value}")
    return f"{key[:4]}-{key[4:6]}-{key[6:8]}"


def _repo_output_path(value: str) -> Path:
    supplied = Path(value)
    candidate = supplied if supplied.is_absolute() else ROOT / supplied
    # Keep the repository-visible path. Resolving output/ follows its Windows
    # junction into F:, which is outside the workspace write boundary.
    resolved = Path(os.path.abspath(os.fspath(candidate)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if resolved == output_root or not resolved.is_relative_to(output_root):
        raise BuildError("output_must_be_under_repo_output")
    return resolved


def _absolute_lexical_path(path: Path) -> Path:
    """Normalize an absolute path without resolving Windows junctions/reparse points."""
    return Path(os.path.abspath(os.fspath(path)))


def _connect_read_only(path: Path) -> sqlite3.Connection:
    resolved = _absolute_lexical_path(path)
    if not resolved.is_file():
        raise BuildError("database_file_missing")
    connection = sqlite3.connect(resolved.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA busy_timeout = 10000")
    return connection


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise BuildError(f"json_object_required:{path.name}")
    return value


def _load_corporate_actions(root: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    root_path = _absolute_lexical_path(root)
    pointer_path = root_path / "latest_manifest.json"
    pointer = _read_json(pointer_path)
    manifest_path = _absolute_lexical_path(root_path / str(pointer.get("manifest_path") or ""))
    if not manifest_path.is_file() or not manifest_path.is_relative_to(root_path):
        raise BuildError("adjustment_manifest_path_escapes_root")
    if _hash_file(manifest_path) != pointer.get("manifest_file_hash"):
        raise BuildError("adjustment_manifest_file_hash_mismatch")
    manifest = _read_json(manifest_path)
    adjustment_info = manifest.get("adjustments")
    if not isinstance(adjustment_info, Mapping):
        raise BuildError("adjustment_manifest_section_missing")
    manifest_parent = _absolute_lexical_path(manifest_path.parent)
    adjustments_path = _absolute_lexical_path(
        manifest_parent / str(adjustment_info.get("path") or "")
    )
    if not adjustments_path.is_file() or not adjustments_path.is_relative_to(manifest_parent):
        raise BuildError("adjustments_path_escapes_run")
    if _hash_file(adjustments_path) != adjustment_info.get("file_hash"):
        raise BuildError("adjustments_file_hash_mismatch")

    publication = manifest.get("source_publication")
    if not isinstance(publication, Mapping):
        raise BuildError("source_publication_reference_missing")
    source_manifest_path = _absolute_lexical_path(
        Path(str(publication.get("manifest_path") or ""))
    )
    if not source_manifest_path.is_file():
        raise BuildError("source_publication_manifest_missing")
    if _hash_file(source_manifest_path) != publication.get("manifest_file_hash"):
        raise BuildError("source_publication_manifest_hash_mismatch")
    source_manifest = _read_json(source_manifest_path)
    canonical_info = source_manifest.get("canonical_events")
    if not isinstance(canonical_info, Mapping):
        raise BuildError("canonical_events_manifest_section_missing")
    source_manifest_parent = _absolute_lexical_path(source_manifest_path.parent)
    events_path = _absolute_lexical_path(
        source_manifest_parent / str(canonical_info.get("path") or "")
    )
    if not events_path.is_file() or not events_path.is_relative_to(source_manifest_parent):
        raise BuildError("canonical_events_path_escapes_run")
    if _hash_file(events_path) != canonical_info.get("file_hash"):
        raise BuildError("canonical_events_file_hash_mismatch")

    source_events: dict[str, dict[str, Any]] = {}
    with events_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if isinstance(event, dict) and isinstance(event.get("event_id"), str):
                source_events[event["event_id"]] = event

    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    factor_count = 0
    duplicate_equivalent_factor_rows_collapsed = 0
    with adjustments_path.open("r", encoding="utf-8") as stream:
        for line in stream:
            factor = json.loads(line)
            if not isinstance(factor, dict):
                raise BuildError("adjustment_row_not_object")
            factor_count += 1
            content_hash = factor.get("content_sha256")
            body = {key: value for key, value in factor.items() if key != "content_sha256"}
            if content_hash != _hash_json(body):
                raise BuildError("adjustment_content_hash_mismatch")
            symbol = str(factor.get("symbol") or "")
            if symbol not in COHORT:
                continue
            source_event = source_events.get(str(factor.get("source_event_id") or ""))
            if source_event is None:
                raise BuildError(f"source_event_missing_for_factor:{symbol}")
            event_day = _date_key(str(factor.get("effective_from") or ""))
            effective_at = datetime.fromisoformat(
                str(source_event.get("effective_at") or "").replace("Z", "+00:00")
            )
            if effective_at.tzinfo is None:
                raise BuildError(f"source_event_timezone_missing:{symbol}")
            source_local_day = effective_at.astimezone(TAIPEI).strftime("%Y%m%d")
            if event_day != source_local_day:
                raise BuildError(f"event_date_mismatch:{symbol}:{event_day}")
            source_record = source_event.get("source_record")
            if not isinstance(source_record, Mapping):
                raise BuildError(f"source_record_missing:{symbol}")
            if str(source_event.get("symbol") or "") != symbol:
                raise BuildError(f"factor_symbol_mismatch:{symbol}")
            factor_value = _decimal(factor.get("adjustment_factor"), "adjustment_factor")
            if factor_value <= 0:
                raise BuildError(f"nonpositive_adjustment_factor:{symbol}")
            factor_type = factor.get("event_type")
            if factor_type == "ex_right_dividend_result":
                pre_key, post_key = "除權息前收盤價", "除權息參考價"
            elif factor_type == "capital_reduction_resume_result":
                pre_key, post_key = "停止買賣前收盤價格", "恢復買賣參考價"
            else:
                raise BuildError(f"unsupported_factor_event:{symbol}")
            pre_text = str(source_record.get(pre_key) or "").replace(",", "")
            post_text = str(source_record.get(post_key) or "").replace(",", "")
            pre_value = _decimal(pre_text, "pre_event_reference_value")
            post_value = _decimal(post_text, "post_event_reference_value")
            if pre_value <= 0 or post_value <= 0:
                raise BuildError(f"invalid_reference_price:{symbol}:{event_day}")
            with localcontext() as context:
                context.prec = 28
                expected_factor = post_value / pre_value
            if expected_factor != factor_value:
                raise BuildError(f"adjustment_factor_formula_mismatch:{symbol}:{event_day}")
            action_label = str(source_record.get("權/息") or "")
            by_symbol[symbol].append(
                {
                    "date": event_day,
                    "factor": factor_value,
                    "event_type": str(factor["event_type"]),
                    "rights_consideration_unknown": "權" in action_label,
                    "source_event_id": str(factor["source_event_id"]),
                    "action_label": action_label,
                }
            )
    if factor_count != adjustment_info.get("row_count"):
        raise BuildError("adjustment_row_count_mismatch")
    for symbol, rows in by_symbol.items():
        rows.sort(key=lambda row: (row["date"], row["source_event_id"]))
        seen: dict[tuple[str, str], tuple[Decimal, str]] = {}
        for row in rows:
            key = (row["date"], row["event_type"])
            prior = seen.get(key)
            if prior is not None:
                if prior != (row["factor"], row["source_event_id"]):
                    raise BuildError(f"duplicate_same_day_factor:{symbol}:{row['date']}")
                duplicate_equivalent_factor_rows_collapsed += 1
                continue
            seen[key] = (row["factor"], row["source_event_id"])
    metadata = {
        "adjustment_manifest_hash": str(manifest.get("manifest_hash") or ""),
        "adjustment_manifest_file_hash": str(pointer.get("manifest_file_hash") or ""),
        "adjustment_file_hash": str(adjustment_info.get("file_hash") or ""),
        "adjustment_factor_row_count": factor_count,
        "cohort_adjustment_factor_row_count": sum(len(rows) for rows in by_symbol.values()),
        "cohort_duplicate_equivalent_factor_rows_collapsed": duplicate_equivalent_factor_rows_collapsed,
        "source_publication_id": str(publication.get("publication_id") or ""),
        "source_publication_manifest_hash": str(publication.get("manifest_hash") or ""),
        "source_publication_scope": str(publication.get("publication_scope") or ""),
        "source_prospective_only": bool(manifest.get("prospective_only")),
        "formal_source_contract_eligible": bool(manifest.get("formal_source_contract_eligible")),
    }
    return by_symbol, metadata


def _load_market_data(
    connection: sqlite3.Connection,
) -> tuple[
    list[str],
    dict[str, Decimal],
    dict[str, Decimal | None],
    dict[str, dict[str, Decimal | None]],
]:
    rows = connection.execute(
        """SELECT 日期 AS session, 開盤價 AS open, 最高價 AS high,
                  最低價 AS low, 收盤價 AS close
           FROM market_indices
           WHERE 指數名稱='TAIEX' AND 開盤價 IS NOT NULL AND 開盤價 > 0
           ORDER BY 日期"""
    )
    sessions: list[str] = []
    opens: dict[str, Decimal] = {}
    closes: dict[str, Decimal | None] = {}
    ohlc: dict[str, dict[str, Decimal | None]] = {}
    for row in rows:
        session = _date_key(str(row["session"]))
        if session in opens:
            raise BuildError(f"duplicate_taiex_session:{session}")
        sessions.append(session)
        opens[session] = _decimal(row["open"], "taiex.open")
        close_value = row["close"]
        closes[session] = (
            _decimal(close_value, "taiex.close") if close_value is not None else None
        )
        ohlc[session] = {
            "open": opens[session],
            "high": _decimal(row["high"], "taiex.high") if row["high"] is not None else None,
            "low": _decimal(row["low"], "taiex.low") if row["low"] is not None else None,
            "close": closes[session],
        }
    if len(sessions) < 100:
        raise BuildError("taiex_open_history_too_short")
    return sessions, opens, closes, ohlc


def _build_market_context(
    sessions: Sequence[str],
    closes: Mapping[str, Decimal | None],
) -> dict[str, dict[str, int | None]]:
    """從 TAIEX 收盤序列產生只使用當日及過去資料的大盤特徵。"""
    result: dict[str, dict[str, int | None]] = {}
    for index, day in enumerate(sessions):
        feature_values: dict[str, int | None] = {
            feature: None for feature in MARKET_CONTEXT_FEATURE_IDS
        }
        current = closes.get(day)
        if current is None or current <= 0:
            result[day] = feature_values
            continue

        if index >= 20:
            start = closes.get(sessions[index - 20])
            return_window = [closes.get(sessions[position]) for position in range(index - 19, index + 1)]
            previous_window = [closes.get(sessions[position - 1]) for position in range(index - 19, index + 1)]
            if start is not None and start > 0 and all(
                value is not None and value > 0 for value in (*return_window, *previous_window)
            ):
                with localcontext() as context:
                    context.prec = 40
                    return20 = current / start - Decimal("1")
                    daily_returns = [
                        _decimal(return_window[offset], "taiex.close")
                        / _decimal(previous_window[offset], "taiex.previous_close")
                        - Decimal("1")
                        for offset in range(len(return_window))
                    ]
                    mean = sum(daily_returns, Decimal("0")) / Decimal(len(daily_returns))
                    variance = sum(
                        ((value - mean) ** 2 for value in daily_returns), Decimal("0")
                    ) / Decimal(len(daily_returns))
                    feature_values[MARKET_CONTEXT_FEATURE_IDS[0]] = _integer_bp(
                        return20 * Decimal("10000")
                    )
                    feature_values[MARKET_CONTEXT_FEATURE_IDS[1]] = _integer_bp(
                        variance.sqrt() * Decimal("10000")
                    )

        if index >= 60:
            start = closes.get(sessions[index - 60])
            if start is not None and start > 0:
                with localcontext() as context:
                    context.prec = 40
                    feature_values[MARKET_CONTEXT_FEATURE_IDS[2]] = _integer_bp(
                        (current / start - Decimal("1")) * Decimal("10000")
                    )
        result[day] = feature_values
    return result


def _write_taiex_price_index_history(
    path: Path,
    sessions: Sequence[str],
    ohlc: Mapping[str, Mapping[str, Decimal | None]],
) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("date", "open", "high", "low", "close"))
        for day in sessions:
            values = ohlc[day]
            writer.writerow(
                (
                    _iso_day(day),
                    *(format(values[field], "f") if values[field] is not None else "" for field in ("open", "high", "low", "close")),
                )
            )


def _write_cohort_daily_price_history(
    path: Path,
    prices: Mapping[str, Mapping[str, Mapping[str, Decimal | None]]],
) -> int:
    row_count = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(("date", "symbol", "open", "high", "low", "close", "amount_twd"))
        for symbol in sorted(prices):
            for day in sorted(prices[symbol]):
                values = prices[symbol][day]
                writer.writerow(
                    (
                        _iso_day(day), symbol,
                        *(format(values[field], "f") if values[field] is not None else ""
                          for field in ("open", "high", "low", "close", "amount")),
                    )
                )
                row_count += 1
    return row_count


def _write_corporate_action_history(
    path: Path,
    actions_by_symbol: Mapping[str, Sequence[Mapping[str, Any]]],
) -> int:
    row_count = 0
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow((
            "symbol", "effective_date", "event_type", "adjustment_factor",
            "rights_consideration_unknown", "source_event_id", "action_label",
        ))
        for symbol in sorted(actions_by_symbol):
            for action in actions_by_symbol[symbol]:
                writer.writerow((
                    symbol,
                    _iso_day(str(action["date"])),
                    action["event_type"],
                    format(_decimal(action["factor"], "adjustment_factor"), "f"),
                    str(bool(action["rights_consideration_unknown"])).lower(),
                    action["source_event_id"],
                    action["action_label"],
                ))
                row_count += 1
    return row_count


def _write_monthly_revenue_history(
    path: Path,
    revenues: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
) -> int:
    row_count = 0
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow((
            "symbol", "period", "announced_date", "available_date", "revenue",
            "quality", "source_version",
        ))
        for symbol in sorted(revenues):
            for period in sorted(revenues[symbol]):
                for row in revenues[symbol][period]:
                    writer.writerow((
                        symbol, period, row["announced_date"], row["available_date"],
                        row["revenue"], row["quality"], row["source_version"],
                    ))
                    row_count += 1
    return row_count


def _load_total_return_source(
    source_dir: Path,
) -> tuple[dict[str, Decimal], dict[str, Any]]:
    root = _absolute_lexical_path(source_dir)
    csv_path = root / "taiex_total_return_index_close.csv"
    responses_path = root / "twse_mfi94u_monthly_responses.jsonl"
    report_path = root / "collection_report.json"
    for path in (csv_path, responses_path, report_path):
        if not path.is_file() or not path.is_relative_to(root):
            raise BuildError(f"total_return_source_file_missing:{path.name}")

    collection = _read_json(report_path)
    csv_hash = _hash_file(csv_path)
    response_hash = _hash_file(responses_path)
    if collection.get("source") != "TWSE /indicesReport/MFI94U":
        raise BuildError("total_return_source_identity_mismatch")
    if str(collection.get("csv_sha256") or "").lower() != csv_hash.removeprefix("sha256:"):
        raise BuildError("total_return_csv_hash_mismatch")
    expected_response_hash = str(
        collection.get("responses_jsonl_sha256")
        or collection.get("raw_jsonl_sha256")
        or ""
    ).lower()
    if expected_response_hash != response_hash.removeprefix("sha256:"):
        raise BuildError("total_return_responses_hash_mismatch")

    close_by_date: dict[str, Decimal] = {}
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required_fields = {"date", "total_return_close", "source_month"}
        if not required_fields.issubset(set(reader.fieldnames or ())):
            raise BuildError("total_return_csv_schema_mismatch")
        for row in reader:
            day_key = _date_key(str(row.get("date") or ""))
            day_iso = _iso_day(day_key)
            try:
                date.fromisoformat(day_iso)
            except ValueError as exc:
                raise BuildError(f"invalid_total_return_session_date:{day_key}") from exc
            if day_key in close_by_date:
                raise BuildError(f"duplicate_total_return_session:{day_key}")
            source_month = str(row.get("source_month") or "")
            if source_month != day_key[:6]:
                raise BuildError(f"total_return_source_month_mismatch:{day_key}:{source_month}")
            close_by_date[day_key] = _decimal(row.get("total_return_close"), "tri.close")
            if close_by_date[day_key] <= 0:
                raise BuildError(f"invalid_total_return_close:{day_key}")

    response_close_by_date: dict[str, Decimal] = {}
    response_count = 0
    with responses_path.open("r", encoding="utf-8-sig") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                response = json.loads(line)
            except json.JSONDecodeError as exc:
                raise BuildError(f"total_return_response_json_invalid:{line_number}") from exc
            if not isinstance(response, Mapping) or response.get("stat") != "OK":
                raise BuildError(f"total_return_response_not_ok:{line_number}")
            if response.get("fields") != ["日　期", "發行量加權股價報酬指數"]:
                raise BuildError(f"total_return_response_schema_mismatch:{line_number}")
            response_count += 1
            for source_row in response.get("data") or []:
                if not isinstance(source_row, Sequence) or len(source_row) != 2:
                    raise BuildError(f"total_return_response_row_invalid:{line_number}")
                parts = str(source_row[0]).split("/")
                if len(parts) != 3:
                    raise BuildError(f"total_return_response_date_invalid:{line_number}")
                day_key = _date_key(
                    f"{int(parts[0]) + 1911:04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
                )
                if day_key in response_close_by_date:
                    raise BuildError(f"duplicate_total_return_response_session:{day_key}")
                value = str(source_row[1]).replace(",", "")
                response_close_by_date[day_key] = _decimal(value, "tri.response.close")
    if response_count != int(collection.get("requested_months") or 0):
        raise BuildError("total_return_response_month_count_mismatch")
    if response_close_by_date != close_by_date:
        raise BuildError("total_return_csv_response_value_mismatch")

    sorted_dates = sorted(close_by_date)
    if not sorted_dates:
        raise BuildError("total_return_csv_empty")
    if (
        int(collection.get("requested_months") or 0) <= 0
        or int(collection.get("row_count") or -1) != len(close_by_date)
        or str(collection.get("first_date") or "") != _iso_day(sorted_dates[0])
        or str(collection.get("last_date") or "") != _iso_day(sorted_dates[-1])
    ):
        raise BuildError("total_return_collection_report_mismatch")
    metadata = {
        "source": str(collection["source"]),
        "endpoint": "https://www.twse.com.tw/indicesReport/MFI94U",
        "request_pattern": str(collection.get("request_pattern") or ""),
        "requested_months": int(collection["requested_months"]),
        "row_count": len(close_by_date),
        "first_date": _iso_day(sorted_dates[0]),
        "last_date": _iso_day(sorted_dates[-1]),
        "fields": list(collection.get("fields") or []),
        "csv_sha256": csv_hash,
        "responses_jsonl_sha256": response_hash,
        "collection_report_sha256": _hash_file(report_path),
    }
    return close_by_date, metadata


def _derive_total_return_open_proxy(
    *,
    sessions: Sequence[str],
    price_index_open: Mapping[str, Decimal],
    price_index_close: Mapping[str, Decimal | None],
    total_return_close: Mapping[str, Decimal],
) -> dict[str, Decimal]:
    session_set = set(sessions)
    missing = sorted(
        day for day in sessions
        if day not in total_return_close
        or day not in price_index_close
        or price_index_close[day] is None
    )
    extra = sorted(set(total_return_close) - session_set)
    if missing or extra:
        raise BuildError(
            "total_return_session_set_mismatch:"
            f"missing_count={len(missing)};extra_count={len(extra)};"
            f"first_missing={missing[:5]};first_extra={extra[:5]}"
        )
    derived_open: dict[str, Decimal] = {}
    with localcontext() as context:
        context.prec = 40
        for day in sessions:
            open_value = price_index_open[day]
            close_value = price_index_close[day]
            tri_close = total_return_close[day]
            if open_value <= 0 or close_value is None or close_value <= 0 or tri_close <= 0:
                raise BuildError(f"invalid_total_return_open_inputs:{day}")
            derived_open[day] = tri_close * open_value / close_value
    return derived_open


def _load_prices(
    connection: sqlite3.Connection,
) -> tuple[dict[str, dict[str, dict[str, Decimal | None]]], dict[str, int]]:
    placeholders = ",".join("?" for _ in COHORT)
    rows = connection.execute(
        f"""SELECT 日期 AS session, 證券代號 AS symbol, 開盤價 AS open,
                   最高價 AS high, 最低價 AS low, 收盤價 AS close,
                   成交金額 AS amount
            FROM daily_prices
            WHERE 證券代號 IN ({placeholders})
            ORDER BY 證券代號, 日期""",
        COHORT,
    )
    prices: dict[str, dict[str, dict[str, Decimal | None]]] = defaultdict(dict)
    parse_counts: dict[str, int] = defaultdict(int)
    for row in rows:
        symbol = str(row["symbol"])
        session = _date_key(str(row["session"]))
        if session in prices[symbol]:
            raise BuildError(f"duplicate_price_row:{symbol}:{session}")
        record: dict[str, Decimal | None] = {}
        for key in ("open", "high", "low", "close", "amount"):
            value = row[key]
            record[key] = _market_decimal(value, key, parse_counts)
        prices[symbol][session] = record
    return prices, dict(parse_counts)


def _market_decimal(
    value: object,
    field: str,
    parse_counts: dict[str, int],
) -> Decimal | None:
    if value is None:
        key = f"{field}_null_cells"
        parse_counts[key] = parse_counts.get(key, 0) + 1
        return None
    text = str(value).strip()
    if text in {"", "--"}:
        key = f"{field}_dash_placeholder_cells"
        parse_counts[key] = parse_counts.get(key, 0) + 1
        return None
    if "," in text:
        if not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", text):
            raise BuildError(f"invalid_thousands_grouping:daily_prices.{field}")
        text = text.replace(",", "")
    return _decimal(text, f"daily_prices.{field}")


def _load_revenues(
    connection: sqlite3.Connection,
) -> dict[str, dict[str, list[dict[str, Any]]]]:
    placeholders = ",".join("?" for _ in COHORT)
    rows = connection.execute(
        f"""SELECT stock_code, period, announced_date, available_date, revenue,
                   quality, source_version
            FROM fundamental_monthly_revenues
            WHERE stock_code IN ({placeholders})
            ORDER BY stock_code, period, announced_date, available_date, source_version""",
        COHORT,
    )
    result: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        symbol = str(row["stock_code"])
        period = str(row["period"])
        announced = row["announced_date"]
        if not isinstance(announced, str) or not announced:
            continue
        try:
            date.fromisoformat(announced)
            revenue = _decimal(row["revenue"], "monthly_revenue.revenue")
        except (ValueError, BuildError):
            continue
        result[symbol][period].append(
            {
                "announced_date": announced,
                "available_date": str(row["available_date"] or ""),
                "revenue": revenue,
                "quality": str(row["quality"] or "missing"),
                "source_version": str(row["source_version"] or ""),
            }
        )
    return result


def _revenue_available_by_decision(value: str, decision: date) -> bool:
    text = value.strip()
    if not text:
        return False
    if len(text) == 10:
        try:
            # Date-only availability has no time of day; same-day values are
            # excluded from a 17:00 cutoff rather than assumed to arrive early.
            return date.fromisoformat(text) < decision
        except ValueError:
            return False
    try:
        timestamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone(timedelta(hours=8)))
    else:
        timestamp = timestamp.astimezone(timezone(timedelta(hours=8)))
    cutoff = datetime.combine(
        decision, time(17, 0), tzinfo=timezone(timedelta(hours=8))
    )
    return timestamp <= cutoff


def _revenue_yoy_value(selected: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    empty = {
        "value": None, "period": None, "announced_date": None,
        "available_date": None, "source_version": None, "quality": "missing",
    }
    if not selected:
        return empty
    latest_period = max(selected)
    try:
        year_text, month_text = latest_period.split("-", 1)
        prior_period = f"{int(year_text) - 1:04d}-{int(month_text):02d}"
    except (ValueError, AttributeError) as exc:
        raise BuildError("monthly_revenue_period_invalid") from exc
    latest = selected[latest_period]
    prior = selected.get(prior_period)
    if prior is None or _decimal(prior["revenue"], "prior_revenue") <= 0:
        return {
            "value": None,
            "period": latest_period,
            "announced_date": latest["announced_date"],
            "available_date": latest["available_date"],
            "source_version": latest["source_version"],
            "quality": "missing_prior_year",
        }
    with localcontext() as context:
        context.prec = 40
        growth = (
            _decimal(latest["revenue"], "latest_revenue")
            / _decimal(prior["revenue"], "prior_revenue") - Decimal("1")
        ) * Decimal("10000")
    return {
        "value": _integer_bp(growth),
        "period": latest_period,
        "announced_date": latest["announced_date"],
        "available_date": latest["available_date"],
        "source_version": latest["source_version"],
        "quality": str(latest["quality"]),
    }


def _revenue_yoy(
    by_period: Mapping[str, Sequence[Mapping[str, Any]]],
    decision: date,
) -> dict[str, Any]:
    decision_text = decision.isoformat()
    announced_selected: dict[str, Mapping[str, Any]] = {}
    available_selected: dict[str, Mapping[str, Any]] = {}
    for period, records in by_period.items():
        announced_visible = [
            record for record in records
            if str(record["announced_date"]) < decision_text and record["quality"] == "observed"
        ]
        available_visible = [
            record for record in announced_visible
            if _revenue_available_by_decision(str(record["available_date"]), decision)
        ]
        if announced_visible:
            announced_selected[period] = max(
                announced_visible,
                key=lambda record: (
                    str(record["announced_date"]),
                    str(record["available_date"]),
                    str(record["source_version"]),
                ),
            )
        if available_visible:
            available_selected[period] = max(
                available_visible,
                key=lambda record: (
                    str(record["announced_date"]),
                    str(record["available_date"]),
                    str(record["source_version"]),
                ),
            )
    proxy = _revenue_yoy_value(announced_selected)
    strict = _revenue_yoy_value(available_selected)
    return {"strict": strict, "announcement_date_proxy": proxy}


def _event_product(
    events: Sequence[Mapping[str, Any]],
    after: str,
    through: str,
) -> Decimal:
    product = Decimal("1")
    with localcontext() as context:
        context.prec = 40
        for event in events:
            day = str(event["date"])
            if after < day <= through:
                product *= _decimal(event["factor"], "adjustment_factor")
    return product


def _unresolved_rights_events_between(
    events: Sequence[Mapping[str, Any]], after: str, through: str
) -> list[str]:
    return [
        str(event["date"]) for event in events
        if event["rights_consideration_unknown"] and after < str(event["date"]) <= through
    ]


def _build_breadth(
    connection: sqlite3.Connection,
    sessions: Sequence[str],
) -> dict[str, dict[str, int | None]]:
    print("market_breadth_sql_started", flush=True)
    query = connection.execute(
        """WITH market_sessions AS (
               SELECT 日期 AS session,
                      ROW_NUMBER() OVER (ORDER BY 日期) AS session_index
               FROM market_indices
               WHERE 指數名稱='TAIEX' AND 開盤價 IS NOT NULL AND 開盤價 > 0
           ), price_rows AS (
               SELECT dp.證券代號 AS symbol,
                      s.session,
                      s.session_index,
                      CASE
                          WHEN dp.收盤價 IS NULL
                               OR trim(CAST(dp.收盤價 AS TEXT)) IN ('', '--')
                              THEN NULL
                          WHEN CAST(REPLACE(CAST(dp.收盤價 AS TEXT), ',', '') AS REAL) > 0
                              THEN CAST(REPLACE(CAST(dp.收盤價 AS TEXT), ',', '') AS REAL)
                          ELSE NULL
                      END AS close_value
               FROM daily_prices dp
               JOIN market_sessions s ON dp.日期 = s.session
           ), rolling AS (
               SELECT symbol, session, session_index, close_value,
                      COUNT(*) OVER w AS row_count,
                      COUNT(close_value) OVER w AS valid_close_count,
                      MIN(session_index) OVER w AS first_session_index,
                      AVG(close_value) OVER w AS close_average_60
               FROM price_rows
               WINDOW w AS (
                   PARTITION BY symbol ORDER BY session_index
                   ROWS BETWEEN 59 PRECEDING AND CURRENT ROW
               )
           ), daily_breadth AS (
               SELECT session,
                      SUM(CASE WHEN row_count=60 AND valid_close_count=60
                                      AND session_index-first_session_index=59
                               THEN 1 ELSE 0 END) AS eligible_count,
                      SUM(CASE WHEN row_count=60 AND valid_close_count=60
                                      AND session_index-first_session_index=59
                                      AND close_value > close_average_60
                               THEN 1 ELSE 0 END) AS above_count
               FROM rolling
               GROUP BY session
           )
           SELECT s.session,
                  COALESCE(b.above_count, 0) AS above_count,
                  COALESCE(b.eligible_count, 0) AS eligible_count
           FROM market_sessions s
           LEFT JOIN daily_breadth b ON b.session=s.session
           ORDER BY s.session"""
    )
    rows = list(query)
    print(f"market_breadth_sql_completed_sessions={len(rows)}", flush=True)
    if len(rows) != len(sessions):
        raise BuildError("breadth_session_count_mismatch")
    result: dict[str, dict[str, int | None]] = {}
    for row in rows:
        session = _date_key(str(row["session"]))
        above_count = int(row["above_count"])
        count = int(row["eligible_count"])
        if count == 0:
            result[session] = {"above_count": 0, "eligible_count": 0, "breadth_bp": None}
            continue
        breadth_bp = _integer_bp(Decimal(above_count) * Decimal("10000") / Decimal(count))
        result[session] = {
            "above_count": above_count,
            "eligible_count": count,
            "breadth_bp": breadth_bp,
        }
    return result


def _features_for_day(
    *,
    symbol: str,
    index: int,
    sessions: Sequence[str],
    prices: Mapping[str, Mapping[str, Decimal | None]],
    actions: Sequence[Mapping[str, Any]],
    breadth: Mapping[str, Mapping[str, int | None]],
    market_context: Mapping[str, Mapping[str, int | None]],
    revenues: Mapping[str, Sequence[Mapping[str, Any]]],
) -> dict[str, Any]:
    day_key = sessions[index]
    day_iso = _iso_day(day_key)
    output: dict[str, Any] = {feature: None for feature in FEATURE_IDS}
    output.update(
        {
            "price_feature_status": "missing_history",
            "turnover_feature_status": "missing_history",
            "market_breadth_above_60ma_count": breadth[day_key]["above_count"],
            "market_breadth_eligible_count": breadth[day_key]["eligible_count"],
            "market_breadth_scope": "all_symbols_observed_in_local_daily_prices",
        }
    )
    output.update(market_context[day_key])
    revenue = _revenue_yoy(revenues, date.fromisoformat(_iso_day(day_key)))
    strict_revenue = revenue["strict"]
    announcement_proxy = revenue["announcement_date_proxy"]
    output.update(
        {
            "monthly_revenue_period": announcement_proxy["period"],
            "monthly_revenue_announced_date": announcement_proxy["announced_date"],
            "monthly_revenue_available_date": announcement_proxy["available_date"],
            "monthly_revenue_source_version": announcement_proxy["source_version"],
            "monthly_revenue_quality": announcement_proxy["quality"],
            "monthly_revenue_available_by_decision": announcement_proxy["value"] is not None,
            "monthly_revenue_time_basis": (
                "default_feature_announcement_date_strictly_before_decision;"
                " strict_feature_announcement_and_available_dates_before_decision"
            ),
            "monthly_revenue_yoy_bp": strict_revenue["value"],
            "monthly_revenue_yoy_bp_announcement_date_proxy": announcement_proxy["value"],
            "monthly_revenue_strict_period": strict_revenue["period"],
            "monthly_revenue_strict_announced_date": strict_revenue["announced_date"],
            "monthly_revenue_strict_available_date": strict_revenue["available_date"],
            "monthly_revenue_strict_source_version": strict_revenue["source_version"],
            "monthly_revenue_strict_quality": strict_revenue["quality"],
            "monthly_revenue_strict_available_by_decision": strict_revenue["value"] is not None,
        }
    )
    if index < 20:
        return output
    window_keys = sessions[index - 20 : index + 1]
    bars = [prices.get(key) for key in window_keys]
    closes = [bar.get("close") if bar else None for bar in bars]
    amounts = [bar.get("amount") if bar else None for bar in bars]
    if all(value is not None and value > 0 for value in closes):
        start_day = window_keys[0]
        crossed_rights = _unresolved_rights_events_between(actions, start_day, day_key)
        if crossed_rights:
            output["price_feature_status"] = "degraded_rights_consideration_unknown_in_lookback"
        else:
            event_product = _event_product(actions, start_day, day_key)
            with localcontext() as context:
                context.prec = 40
                start_close = _decimal(closes[0], "close_start") * event_product
                end_close = _decimal(closes[-1], "close_end")
                momentum = (end_close / start_close - Decimal("1")) * Decimal("10000")
                daily_returns: list[Decimal] = []
                for offset in range(1, len(window_keys)):
                    previous_close = _decimal(closes[offset - 1], "previous_close")
                    current_close = _decimal(closes[offset], "current_close")
                    prior_basis_factor = _event_product(
                        actions,
                        window_keys[offset - 1],
                        window_keys[offset],
                    )
                    daily_returns.append(
                        current_close / (previous_close * prior_basis_factor) - Decimal("1")
                    )
                mean = sum(daily_returns, Decimal("0")) / Decimal(len(daily_returns))
                variance = sum(
                    ((value - mean) ** 2 for value in daily_returns), Decimal("0")
                ) / Decimal(len(daily_returns))
                output[FEATURE_IDS[0]] = _integer_bp(momentum)
                output[FEATURE_IDS[1]] = _integer_bp(variance.sqrt() * Decimal("10000"))
                output["price_feature_status"] = "research_candidate_factor_adjusted"
    if all(value is not None and value >= 0 for value in amounts):
        prior_amounts = [Decimal(value) for value in amounts[:-1] if value is not None]
        current_amount = Decimal(amounts[-1])  # type: ignore[arg-type]
        average_amount = sum(prior_amounts, Decimal("0")) / Decimal(len(prior_amounts))
        if average_amount > 0:
            with localcontext() as context:
                context.prec = 34
                output[FEATURE_IDS[2]] = _integer_bp(
                    (current_amount / average_amount - Decimal("1")) * Decimal("10000")
                )
                output[LIQUIDITY_FEATURE_ID] = int(
                    average_amount.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
                )
                output["turnover_feature_status"] = "research_candidate_traded_value"
    output[FEATURE_IDS[3]] = breadth[day_key]["breadth_bp"]
    return output


def _build_label(
    *,
    symbol: str,
    index: int,
    sessions: Sequence[str],
    price_map: Mapping[str, Mapping[str, Decimal | None]],
    benchmark_open: Mapping[str, Decimal],
    actions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    if index + 21 >= len(sessions):
        return {"status": "missing_label_tail", "entry_date": None, "exit_date": None,
                "label_available_at": None, "stock_total_return_bp": None,
                "benchmark_return_bp": None, "forward_excess_return_bp": None,
                "stock_open_entry_raw_decimal": None,
                "stock_open_exit_raw_decimal": None,
                "stock_action_factor_product_decimal": None}
    entry_key, exit_key = sessions[index + 1], sessions[index + 21]
    entry = price_map.get(entry_key)
    exit_value = price_map.get(exit_key)
    if not entry or not exit_value or entry.get("open") is None or exit_value.get("open") is None:
        return {"status": "missing_stock_open_endpoint", "entry_date": _iso_day(entry_key),
                "exit_date": _iso_day(exit_key), "label_available_at": None,
                "stock_total_return_bp": None, "benchmark_return_bp": None,
                "forward_excess_return_bp": None,
                "stock_open_entry_raw_decimal": None,
                "stock_open_exit_raw_decimal": None,
                "stock_action_factor_product_decimal": None}
    if entry_key not in benchmark_open or exit_key not in benchmark_open:
        return {"status": "missing_benchmark_open_endpoint", "entry_date": _iso_day(entry_key),
                "exit_date": _iso_day(exit_key), "label_available_at": None,
                "stock_total_return_bp": None, "benchmark_return_bp": None,
                "forward_excess_return_bp": None,
                "stock_open_entry_raw_decimal": None,
                "stock_open_exit_raw_decimal": None,
                "stock_action_factor_product_decimal": None}
    entry_open = _decimal(entry["open"], "stock_entry_open")
    exit_open = _decimal(exit_value["open"], "stock_exit_open")
    if entry_open <= 0 or exit_open <= 0:
        return {"status": "invalid_stock_open_endpoint", "entry_date": _iso_day(entry_key),
                "exit_date": _iso_day(exit_key), "label_available_at": None,
                "stock_total_return_bp": None, "benchmark_return_bp": None,
                "forward_excess_return_bp": None,
                "stock_open_entry_raw_decimal": None,
                "stock_open_exit_raw_decimal": None,
                "stock_action_factor_product_decimal": None}
    rights = _unresolved_rights_events_between(actions, entry_key, exit_key)
    if rights:
        return {"status": "excluded_rights_consideration_unknown_in_holding_window",
                "entry_date": _iso_day(entry_key), "exit_date": _iso_day(exit_key),
                "label_available_at": None, "stock_total_return_bp": None,
                "benchmark_return_bp": None, "forward_excess_return_bp": None,
                "stock_open_entry_raw_decimal": entry_open,
                "stock_open_exit_raw_decimal": exit_open,
                "stock_action_factor_product_decimal": None,
                "corporate_action_dates": [_iso_day(day) for day in rights]}
    basis_factor = _event_product(actions, entry_key, exit_key)
    with localcontext() as context:
        context.prec = 40
        stock_ratio = exit_open / (entry_open * basis_factor)
        benchmark_ratio = benchmark_open[exit_key] / benchmark_open[entry_key]
        stock_bp = _integer_bp((stock_ratio - Decimal("1")) * Decimal("10000"))
        benchmark_bp = _integer_bp((benchmark_ratio - Decimal("1")) * Decimal("10000"))
        excess_bp = _integer_bp((stock_ratio - benchmark_ratio) * Decimal("10000"))
    exit_day = date.fromisoformat(_iso_day(exit_key))
    maturity = datetime.combine(exit_day, time(9, 5)).isoformat(timespec="seconds") + TIMEZONE_OFFSET
    return {
        "status": "research_candidate_price_index_excess",
        "entry_date": _iso_day(entry_key),
        "exit_date": _iso_day(exit_key),
        "label_available_at": maturity,
        "stock_total_return_bp": stock_bp,
        "stock_total_return_ratio": stock_ratio,
        "stock_open_entry_raw_decimal": entry_open,
        "stock_open_exit_raw_decimal": exit_open,
        "stock_action_factor_product_decimal": basis_factor,
        "benchmark_return_bp": benchmark_bp,
        "forward_excess_return_bp": excess_bp,
        "corporate_action_dates": [
            _iso_day(str(event["date"])) for event in actions
            if entry_key < str(event["date"]) <= exit_key
        ],
    }


def _build_total_return_label(
    *,
    label: Mapping[str, Any],
    index: int,
    sessions: Sequence[str],
    benchmark_open_proxy: Mapping[str, Decimal] | None,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "benchmark_total_return_open_proxy_entry": None,
        "benchmark_total_return_open_proxy_exit": None,
        "benchmark_total_return_return_bp": None,
        "forward_excess_return_total_return_bp": None,
        "total_return_label_status": "not_provided",
    }
    if benchmark_open_proxy is None:
        return result
    if label.get("forward_excess_return_bp") is None:
        result["total_return_label_status"] = str(label.get("status") or "unavailable")
        return result

    entry_key, exit_key = sessions[index + 1], sessions[index + 21]
    if entry_key not in benchmark_open_proxy or exit_key not in benchmark_open_proxy:
        raise BuildError(f"total_return_benchmark_open_proxy_missing:{entry_key}:{exit_key}")
    stock_ratio = label.get("stock_total_return_ratio")
    if not isinstance(stock_ratio, Decimal) or stock_ratio <= 0:
        raise BuildError("stock_total_return_ratio_missing_for_total_return_label")
    entry_open_proxy = benchmark_open_proxy[entry_key]
    exit_open_proxy = benchmark_open_proxy[exit_key]
    if entry_open_proxy <= 0 or exit_open_proxy <= 0:
        raise BuildError("total_return_benchmark_open_proxy_non_positive")

    with localcontext() as context:
        context.prec = 40
        benchmark_ratio = exit_open_proxy / entry_open_proxy
        benchmark_bp = _integer_bp((benchmark_ratio - Decimal("1")) * Decimal("10000"))
        excess_bp = _integer_bp((stock_ratio - benchmark_ratio) * Decimal("10000"))
    result.update(
        {
            "benchmark_total_return_open_proxy_entry": entry_open_proxy,
            "benchmark_total_return_open_proxy_exit": exit_open_proxy,
            "benchmark_total_return_return_bp": benchmark_bp,
            "forward_excess_return_total_return_bp": excess_bp,
            "total_return_label_status": "research_candidate_total_return_index_open_proxy_excess",
        }
    )
    return result


def _build_forward_tail_outcomes(
    *,
    index: int,
    sessions: Sequence[str],
    stock_prices: Mapping[str, Mapping[str, Decimal | None]],
    market_ohlc: Mapping[str, Mapping[str, Decimal | None]],
    market_open: Mapping[str, Decimal],
    actions: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """產生 T+1 開盤至 T+20 盤中低點的研究風險目標。"""
    result: dict[str, Any] = {
        "tail_label_available_at": None,
        "stock_tail_label_status": "missing_label_tail",
        "market_tail_label_status": "missing_label_tail",
        "forward_stock_worst_low_return20_bp": None,
        "forward_market_worst_low_return20_bp": None,
        "forward_stock_drop_gt1500bp20d": None,
        "forward_market_drop_gt800bp20d": None,
        "stock_worst_low_date": None,
        "stock_worst_low_raw_decimal": None,
        "stock_worst_low_action_factor_product_decimal": None,
        "market_worst_low_date": None,
        "market_worst_low_raw_decimal": None,
    }
    if index + 21 >= len(sessions):
        return result

    entry_index = index + 1
    last_held_index = index + 20
    entry_day = sessions[entry_index]
    exit_day = sessions[index + 21]
    entry_date = date.fromisoformat(_iso_day(exit_day))
    result["tail_label_available_at"] = (
        datetime.combine(entry_date, time(9, 5)).isoformat(timespec="seconds")
        + TIMEZONE_OFFSET
    )

    stock_entry = stock_prices.get(entry_day, {}).get("open")
    if stock_entry is None or stock_entry <= 0:
        result["stock_tail_label_status"] = "missing_stock_entry_open"
    elif any(
        stock_prices.get(sessions[position], {}).get("low") is None
        or stock_prices[sessions[position]]["low"] <= 0  # type: ignore[operator]
        for position in range(entry_index, last_held_index + 1)
    ):
        result["stock_tail_label_status"] = "missing_stock_low_in_horizon"
    elif _unresolved_rights_events_between(
        actions, entry_day, sessions[last_held_index]
    ):
        result["stock_tail_label_status"] = "unresolved_rights_consideration_in_horizon"
    else:
        worst_ratio: Decimal | None = None
        worst_day: str | None = None
        worst_low: Decimal | None = None
        worst_factor: Decimal | None = None
        with localcontext() as context:
            context.prec = 40
            for position in range(entry_index, last_held_index + 1):
                day = sessions[position]
                low = stock_prices[day]["low"]
                if low is None:
                    continue
                factor = _event_product(actions, entry_day, day)
                ratio = low / (stock_entry * factor)
                if worst_ratio is None or ratio < worst_ratio:
                    worst_ratio = ratio
                    worst_day = day
                    worst_low = low
                    worst_factor = factor
        if worst_ratio is None or worst_day is None or worst_low is None or worst_factor is None:
            result["stock_tail_label_status"] = "missing_stock_low_in_horizon"
        else:
            result.update(
                {
                    "stock_tail_label_status": "research_candidate_open_to_intrahorizon_low",
                    "forward_stock_worst_low_return20_bp": _integer_bp(
                        (worst_ratio - Decimal("1")) * Decimal("10000")
                    ),
                    "stock_worst_low_date": _iso_day(worst_day),
                    "stock_worst_low_raw_decimal": worst_low,
                    "stock_worst_low_action_factor_product_decimal": worst_factor,
                }
            )
            result["forward_stock_drop_gt1500bp20d"] = (
                result["forward_stock_worst_low_return20_bp"] < -1500
            )

    market_entry = market_open.get(entry_day)
    if market_entry is None or market_entry <= 0:
        result["market_tail_label_status"] = "missing_market_entry_open"
    elif any(
        market_ohlc.get(sessions[position], {}).get("low") is None
        or market_ohlc[sessions[position]]["low"] <= 0  # type: ignore[operator]
        for position in range(entry_index, last_held_index + 1)
    ):
        result["market_tail_label_status"] = "missing_market_low_in_horizon"
    else:
        market_lows = [
            (sessions[position], market_ohlc[sessions[position]]["low"])
            for position in range(entry_index, last_held_index + 1)
        ]
        worst_market_day, worst_market_low = min(
            market_lows, key=lambda item: _decimal(item[1], "taiex.low")
        )
        assert worst_market_low is not None
        with localcontext() as context:
            context.prec = 40
            market_ratio = worst_market_low / market_entry
            market_return_bp = _integer_bp(
                (market_ratio - Decimal("1")) * Decimal("10000")
            )
        result.update(
            {
                "market_tail_label_status": "research_candidate_open_to_intrahorizon_low",
                "forward_market_worst_low_return20_bp": market_return_bp,
                "forward_market_drop_gt800bp20d": market_return_bp < -800,
                "market_worst_low_date": _iso_day(worst_market_day),
                "market_worst_low_raw_decimal": worst_market_low,
            }
        )
    return result


def _fieldnames() -> tuple[str, ...]:
    return (
        "sample_id", "decision_date", "decision_at", "symbol", "universe_id",
        *FEATURE_IDS, STRICT_REVENUE_FEATURE_ID,
        "price_feature_status", "turnover_feature_status",
        "market_breadth_above_60ma_count", "market_breadth_eligible_count",
        "market_breadth_scope", "monthly_revenue_period",
        "monthly_revenue_announced_date", "monthly_revenue_available_date",
        "monthly_revenue_source_version", "monthly_revenue_quality",
        "monthly_revenue_available_by_decision", "monthly_revenue_time_basis",
        "monthly_revenue_strict_period", "monthly_revenue_strict_announced_date",
        "monthly_revenue_strict_available_date", "monthly_revenue_strict_source_version",
        "monthly_revenue_strict_quality", "monthly_revenue_strict_available_by_decision",
        "entry_date", "exit_date", "label_available_at", "stock_total_return_bp",
        "stock_total_return_ratio_decimal", "stock_open_entry_raw_decimal",
        "stock_open_exit_raw_decimal", "stock_action_factor_product_decimal",
        "tail_label_available_at", "stock_tail_label_status", "market_tail_label_status",
        "forward_stock_worst_low_return20_bp", "forward_market_worst_low_return20_bp",
        "forward_stock_drop_gt1500bp20d", "forward_market_drop_gt800bp20d",
        "stock_worst_low_date", "stock_worst_low_raw_decimal",
        "stock_worst_low_action_factor_product_decimal", "market_worst_low_date",
        "market_worst_low_raw_decimal", "net_forward_excess_return_total_return_bp",
        "cost_policy_id", "cost_policy_status", "execution_feasibility_status",
        "benchmark_return_bp", "forward_excess_return_bp", "benchmark_id",
        "benchmark_basis", "benchmark_total_return_id", "benchmark_total_return_basis",
        "benchmark_total_return_open_proxy_entry",
        "benchmark_total_return_open_proxy_exit", "benchmark_total_return_return_bp",
        "forward_excess_return_total_return_bp", "total_return_label_status",
        "label_status", "corporate_action_dates_in_holding_window",
        "candidate_for_price_volume_arena", "candidate_for_revenue_arena",
        "candidate_for_revenue_strict_arena",
        "candidate_for_total_return_price_volume_arena",
        "candidate_for_total_return_revenue_arena",
        "candidate_for_total_return_revenue_strict_arena",
    )


def build_dataset(
    database: Path,
    adjustment_root: Path,
    output: Path,
    total_return_source_dir: Path | None = None,
) -> dict[str, Any]:
    destination = _repo_output_path(str(output))
    if destination.exists():
        raise BuildError("output_exists_create_only")
    destination.parent.mkdir(parents=True, exist_ok=True)
    print("arena_builder_output_parent_ready", flush=True)
    total_return_close: dict[str, Decimal] | None = None
    total_return_source_metadata: dict[str, Any] | None = None
    benchmark_total_return_open_proxy: dict[str, Decimal] | None = None
    if total_return_source_dir is not None:
        print("total_return_source_validation_started", flush=True)
        total_return_close, total_return_source_metadata = _load_total_return_source(
            total_return_source_dir
        )
        print(
            f"total_return_source_validation_completed={len(total_return_close)}",
            flush=True,
        )
    print("corporate_action_validation_started", flush=True)
    normalized_adjustment_root = _absolute_lexical_path(adjustment_root)
    if not normalized_adjustment_root.is_dir():
        raise BuildError("adjustment_root_missing")
    action_rows, action_metadata = _load_corporate_actions(normalized_adjustment_root)
    print("corporate_action_validation_completed", flush=True)
    connection = _connect_read_only(database)
    try:
        sessions, benchmark_open, benchmark_close, taiex_price_index_ohlc = _load_market_data(connection)
        print(f"market_open_load_completed={len(sessions)}", flush=True)
        if total_return_close is not None:
            benchmark_total_return_open_proxy = _derive_total_return_open_proxy(
                sessions=sessions,
                price_index_open=benchmark_open,
                price_index_close=benchmark_close,
                total_return_close=total_return_close,
            )
            print(
                "total_return_open_proxy_session_set_validated="
                f"{len(benchmark_total_return_open_proxy)}",
                flush=True,
            )
        prices, price_parse_counts = _load_prices(connection)
        print(f"cohort_price_load_completed={sum(len(rows) for rows in prices.values())}", flush=True)
        revenues = _load_revenues(connection)
        print("cohort_revenue_load_completed", flush=True)
        breadth = _build_breadth(connection, sessions)
        print("market_breadth_rollup_completed", flush=True)
        market_context = _build_market_context(sessions, benchmark_close)
        print("market_context_features_completed", flush=True)
        price_row_count = sum(len(rows) for rows in prices.values())
        revenue_row_count = int(
            connection.execute(
                "SELECT COUNT(*) FROM fundamental_monthly_revenues WHERE stock_code IN ("
                + ",".join("?" for _ in COHORT) + ")",
                COHORT,
            ).fetchone()[0]
        )
        print(f"source_row_counts_completed=prices:{price_row_count},revenue:{revenue_row_count}", flush=True)
    finally:
        connection.close()
    print("source_connection_closed", flush=True)
    covered_symbols = set(action_rows)
    missing_action_symbols = sorted(set(COHORT) - covered_symbols)
    if missing_action_symbols:
        raise BuildError("cohort_missing_action_factor_coverage:" + ",".join(missing_action_symbols))

    print("arena_output_staging_create_started", flush=True)
    with tempfile.TemporaryDirectory(prefix=f".{destination.name}.build-", dir=str(destination.parent)) as temp_name:
        staging = Path(temp_name)
        print(f"arena_output_staging_created={staging.name}", flush=True)
        counts: dict[str, int] = defaultdict(int)
        missing_features: dict[str, int] = defaultdict(int)
        label_status_counts: dict[str, int] = defaultdict(int)
        exclusion_path = staging / "excluded_sample_list.csv"
        candidate_path = staging / "research_candidate_sample_list.csv"
        data_path = staging / "arena_dataset.csv.gz"
        taiex_price_index_path = staging / "taiex_price_index_daily.csv"
        _write_taiex_price_index_history(
            taiex_price_index_path, sessions, taiex_price_index_ohlc
        )
        taiex_price_index_artifact_name = "taiex_price_index_daily.csv"
        cohort_prices_artifact_name = "cohort_daily_prices.csv.gz"
        cohort_actions_artifact_name = "cohort_corporate_action_factors.csv"
        cohort_revenues_artifact_name = "cohort_monthly_revenue_observations.csv"
        cohort_price_row_count = _write_cohort_daily_price_history(
            staging / cohort_prices_artifact_name, prices
        )
        cohort_action_row_count = _write_corporate_action_history(
            staging / cohort_actions_artifact_name, action_rows
        )
        cohort_revenue_row_count = _write_monthly_revenue_history(
            staging / cohort_revenues_artifact_name, revenues
        )
        total_return_artifact_names: tuple[str, ...] = ()
        if total_return_source_dir is not None:
            normalized_source_dir = _absolute_lexical_path(total_return_source_dir)
            total_return_artifact_names = (
                "taiex_total_return_index_close.csv",
                "twse_mfi94u_monthly_responses.jsonl",
                "collection_report.json",
            )
            for name in total_return_artifact_names:
                shutil.copyfile(normalized_source_dir / name, staging / name)
        with gzip.open(data_path, "wt", encoding="utf-8", newline="") as data_stream, \
             exclusion_path.open("w", encoding="utf-8-sig", newline="") as exclusion_stream, \
             candidate_path.open("w", encoding="utf-8-sig", newline="") as candidate_stream:
            writer = csv.DictWriter(data_stream, fieldnames=_fieldnames(), extrasaction="ignore")
            exclusion_writer = csv.DictWriter(
                exclusion_stream,
                fieldnames=("sample_id", "symbol", "decision_date", "reason"),
                extrasaction="ignore",
            )
            candidate_writer = csv.DictWriter(
                candidate_stream,
                fieldnames=("sample_id", "decision_date", "symbol", "label_available_at",
                            "forward_excess_return_bp", "candidate_for_price_volume_arena",
                            "candidate_for_revenue_arena", "candidate_for_revenue_strict_arena",
                            "forward_excess_return_total_return_bp",
                            "candidate_for_total_return_price_volume_arena",
                            "candidate_for_total_return_revenue_arena",
                            "candidate_for_total_return_revenue_strict_arena",
                            "candidate_for_total_return_price_volume_market_context_arena",
                            "candidate_for_total_return_revenue_market_context_arena",
                            "candidate_for_total_return_revenue_strict_market_context_arena"),
                extrasaction="ignore",
            )
            writer.writeheader()
            exclusion_writer.writeheader()
            candidate_writer.writeheader()
            for index in range(60, len(sessions) - 21):
                day_key = sessions[index]
                day_iso = _iso_day(day_key)
                day = date.fromisoformat(day_iso)
                decision_at = datetime.combine(day, time(17, 0)).isoformat(timespec="seconds") + TIMEZONE_OFFSET
                for symbol in COHORT:
                    if day_key not in prices.get(symbol, {}):
                        continue
                    sample_id = f"historical-{symbol}-{day_iso}"
                    features = _features_for_day(
                        symbol=symbol,
                        index=index,
                        sessions=sessions,
                        prices=prices[symbol],
                        actions=action_rows[symbol],
                        breadth=breadth,
                        market_context=market_context,
                        revenues=revenues.get(symbol, {}),
                    )
                    label = _build_label(
                        symbol=symbol,
                        index=index,
                        sessions=sessions,
                        price_map=prices[symbol],
                        benchmark_open=benchmark_open,
                        actions=action_rows[symbol],
                    )
                    total_return_label = _build_total_return_label(
                        label=label,
                        index=index,
                        sessions=sessions,
                        benchmark_open_proxy=benchmark_total_return_open_proxy,
                    )
                    tail_outcomes = _build_forward_tail_outcomes(
                        index=index,
                        sessions=sessions,
                        stock_prices=prices[symbol],
                        market_ohlc=taiex_price_index_ohlc,
                        market_open=benchmark_open,
                        actions=action_rows[symbol],
                    )
                    label_status_counts[label["status"]] += 1
                    price_volume_complete = all(
                        features[feature] is not None for feature in PRICE_VOLUME_FEATURE_IDS
                    )
                    market_context_complete = all(
                        features[feature] is not None
                        for feature in ADDITIONAL_ARENA_FEATURE_IDS
                    )
                    price_volume_candidate = (
                        label["forward_excess_return_bp"] is not None and price_volume_complete
                    )
                    revenue_candidate = (
                        price_volume_candidate
                        and features[ANNOUNCEMENT_REVENUE_FEATURE_ID] is not None
                    )
                    strict_revenue_candidate = (
                        price_volume_candidate and features[STRICT_REVENUE_FEATURE_ID] is not None
                    )
                    total_return_price_volume_candidate = (
                        total_return_label["forward_excess_return_total_return_bp"] is not None
                        and price_volume_complete
                    )
                    total_return_revenue_candidate = (
                        total_return_price_volume_candidate
                        and features[ANNOUNCEMENT_REVENUE_FEATURE_ID] is not None
                    )
                    total_return_strict_revenue_candidate = (
                        total_return_price_volume_candidate
                        and features[STRICT_REVENUE_FEATURE_ID] is not None
                    )
                    total_return_price_volume_market_context_candidate = (
                        total_return_price_volume_candidate and market_context_complete
                    )
                    total_return_revenue_market_context_candidate = (
                        total_return_price_volume_market_context_candidate
                        and features[ANNOUNCEMENT_REVENUE_FEATURE_ID] is not None
                    )
                    total_return_strict_revenue_market_context_candidate = (
                        total_return_price_volume_market_context_candidate
                        and features[STRICT_REVENUE_FEATURE_ID] is not None
                    )
                    row: dict[str, Any] = {
                        "sample_id": sample_id,
                        "decision_date": day_iso,
                        "decision_at": decision_at,
                        "symbol": symbol,
                        "universe_id": "tw50_midcap100_2026_17_symbol_research_subset",
                        **features,
                        "entry_date": label["entry_date"],
                        "exit_date": label["exit_date"],
                        "label_available_at": label["label_available_at"],
                        "stock_total_return_bp": label["stock_total_return_bp"],
                        "stock_total_return_ratio_decimal": (
                            format(label["stock_total_return_ratio"], "f")
                            if label.get("stock_total_return_ratio") is not None
                            else None
                        ),
                        "stock_open_entry_raw_decimal": (
                            format(label["stock_open_entry_raw_decimal"], "f")
                            if label.get("stock_open_entry_raw_decimal") is not None
                            else None
                        ),
                        "stock_open_exit_raw_decimal": (
                            format(label["stock_open_exit_raw_decimal"], "f")
                            if label.get("stock_open_exit_raw_decimal") is not None
                            else None
                        ),
                        "stock_action_factor_product_decimal": (
                            format(label["stock_action_factor_product_decimal"], "f")
                            if label.get("stock_action_factor_product_decimal") is not None
                            else None
                        ),
                        **{
                            key: (
                                format(value, "f")
                                if isinstance(value, Decimal)
                                else value
                            )
                            for key, value in tail_outcomes.items()
                        },
                        "benchmark_return_bp": label["benchmark_return_bp"],
                        "forward_excess_return_bp": label["forward_excess_return_bp"],
                        "benchmark_id": "TAIEX",
                        "benchmark_basis": "price_index_open_for_forward_excess_return_bp",
                        "benchmark_total_return_id": (
                            "TAIEX total-return index"
                            if total_return_source_metadata is not None
                            else None
                        ),
                        "benchmark_total_return_basis": (
                            "derived_total_return_index_open_proxy_for_forward_excess_return_total_return_bp"
                            if total_return_source_metadata is not None
                            else None
                        ),
                        "benchmark_total_return_open_proxy_entry": (
                            format(total_return_label["benchmark_total_return_open_proxy_entry"], "f")
                            if total_return_label["benchmark_total_return_open_proxy_entry"] is not None
                            else None
                        ),
                        "benchmark_total_return_open_proxy_exit": (
                            format(total_return_label["benchmark_total_return_open_proxy_exit"], "f")
                            if total_return_label["benchmark_total_return_open_proxy_exit"] is not None
                            else None
                        ),
                        "benchmark_total_return_return_bp": total_return_label[
                            "benchmark_total_return_return_bp"
                        ],
                        "forward_excess_return_total_return_bp": total_return_label[
                            "forward_excess_return_total_return_bp"
                        ],
                        "total_return_label_status": total_return_label["total_return_label_status"],
                        "net_forward_excess_return_total_return_bp": None,
                        "cost_policy_id": None,
                        "cost_policy_status": "not_available_gross_only",
                        "execution_feasibility_status": "unknown_not_collected",
                        "label_status": label["status"],
                        "corporate_action_dates_in_holding_window": ";".join(
                            label.get("corporate_action_dates") or []
                        ),
                        "candidate_for_price_volume_arena": price_volume_candidate,
                        "candidate_for_revenue_arena": revenue_candidate,
                        "candidate_for_revenue_strict_arena": strict_revenue_candidate,
                        "candidate_for_total_return_price_volume_arena": total_return_price_volume_candidate,
                        "candidate_for_total_return_revenue_arena": total_return_revenue_candidate,
                        "candidate_for_total_return_revenue_strict_arena": total_return_strict_revenue_candidate,
                        "candidate_for_total_return_price_volume_market_context_arena": total_return_price_volume_market_context_candidate,
                        "candidate_for_total_return_revenue_market_context_arena": total_return_revenue_market_context_candidate,
                        "candidate_for_total_return_revenue_strict_market_context_arena": total_return_strict_revenue_market_context_candidate,
                    }
                    for feature in FEATURE_IDS:
                        if features[feature] is None:
                            missing_features[feature] += 1
                    if features["monthly_revenue_yoy_bp_announcement_date_proxy"] is not None:
                        counts["announcement_date_proxy_rows"] += 1
                    writer.writerow(row)
                    counts["sample_rows"] += 1
                    if counts["sample_rows"] % 10_000 == 0:
                        print(f"arena_rows_written={counts['sample_rows']}", flush=True)
                    if label["forward_excess_return_bp"] is not None:
                        counts["labeled_rows"] += 1
                        if total_return_label["forward_excess_return_total_return_bp"] is not None:
                            counts["total_return_labeled_rows"] += 1
                        candidate_writer.writerow(
                            {
                                "sample_id": sample_id,
                                "decision_date": day_iso,
                                "symbol": symbol,
                                "label_available_at": label["label_available_at"],
                                "forward_excess_return_bp": label["forward_excess_return_bp"],
                                "candidate_for_price_volume_arena": price_volume_candidate,
                                "candidate_for_revenue_arena": revenue_candidate,
                                "candidate_for_revenue_strict_arena": strict_revenue_candidate,
                                "forward_excess_return_total_return_bp": total_return_label[
                                    "forward_excess_return_total_return_bp"
                                ],
                                "candidate_for_total_return_price_volume_arena": total_return_price_volume_candidate,
                                "candidate_for_total_return_revenue_arena": total_return_revenue_candidate,
                                "candidate_for_total_return_revenue_strict_arena": total_return_strict_revenue_candidate,
                                "candidate_for_total_return_price_volume_market_context_arena": total_return_price_volume_market_context_candidate,
                                "candidate_for_total_return_revenue_market_context_arena": total_return_revenue_market_context_candidate,
                                "candidate_for_total_return_revenue_strict_market_context_arena": total_return_strict_revenue_market_context_candidate,
                            }
                        )
                    if not price_volume_candidate:
                        exclusion_writer.writerow(
                            {
                                "sample_id": sample_id,
                                "symbol": symbol,
                                "decision_date": day_iso,
                                "reason": (
                                    label["status"] if label["forward_excess_return_bp"] is None
                                    else "missing_price_volume_feature"
                                ),
                            }
                        )
                        counts["not_price_volume_candidate_rows"] += 1
                    if price_volume_candidate:
                        counts["price_volume_candidate_rows"] += 1
                    if revenue_candidate:
                        counts["revenue_candidate_rows"] += 1
                    if strict_revenue_candidate:
                        counts["strict_revenue_candidate_rows"] += 1
                    if total_return_price_volume_candidate:
                        counts["total_return_price_volume_candidate_rows"] += 1
                    if total_return_revenue_candidate:
                        counts["total_return_revenue_candidate_rows"] += 1
                    if total_return_strict_revenue_candidate:
                        counts["total_return_strict_revenue_candidate_rows"] += 1
                    if total_return_price_volume_market_context_candidate:
                        counts["total_return_price_volume_market_context_candidate_rows"] += 1
                    if total_return_revenue_market_context_candidate:
                        counts["total_return_revenue_market_context_candidate_rows"] += 1
                    if total_return_strict_revenue_market_context_candidate:
                        counts["total_return_strict_revenue_market_context_candidate_rows"] += 1

        factor_count_by_symbol = {symbol: len(action_rows[symbol]) for symbol in COHORT}
        unresolved_rights_event_count = sum(
            1 for rows in action_rows.values()
            for event in rows if event["rights_consideration_unknown"]
        )
        source_info = {
            "database_name": database.name,
            "cohort_daily_price_rows": price_row_count,
            "daily_price_parse_counts": price_parse_counts,
            "cohort_monthly_revenue_rows": revenue_row_count,
            "taiex_price_index_session_count": len(sessions),
            "taiex_price_index_history_artifact": taiex_price_index_artifact_name,
            "taiex_price_index_history_first_date": _iso_day(sessions[0]),
            "taiex_price_index_history_last_date": _iso_day(sessions[-1]),
            "taiex_market_context_feature_ids": list(MARKET_CONTEXT_FEATURE_IDS),
            "liquidity_profile_feature_ids": [LIQUIDITY_FEATURE_ID],
            "cohort_daily_price_history_artifact": cohort_prices_artifact_name,
            "cohort_daily_price_history_rows": cohort_price_row_count,
            "cohort_corporate_action_artifact": cohort_actions_artifact_name,
            "cohort_corporate_action_factor_rows": cohort_action_row_count,
            "cohort_monthly_revenue_artifact": cohort_revenues_artifact_name,
            "cohort_monthly_revenue_observation_rows": cohort_revenue_row_count,
            "cohort_symbols": list(COHORT),
            "cohort_factor_count_by_symbol": factor_count_by_symbol,
            "cohort_unresolved_rights_consideration_event_count": unresolved_rights_event_count,
            **action_metadata,
        }
        if total_return_source_metadata is not None:
            source_info["taiex_total_return_index"] = {
                **total_return_source_metadata,
                "derived_open_method": (
                    "same_day_total_return_close * price_index_open / price_index_close"
                ),
                "derived_open_is_official_observed_value": False,
                "derived_open_rounding_note": (
                    "TWSE daily total-return close is reported to two decimals; derived open inherits that rounding."
                ),
                "local_price_index_ohlc_matches_twse_official_sample_checks": [
                    "2014-01-02", "2026-11-06"
                ],
            }
        summary: dict[str, Any] = {
            "schema_version": "baldr-arena-historical-research.v2",
            "status": "research_candidate",
            "experiment_scope": "price_volume_with_taiex_market_context_and_optional_observed_monthly_revenue",
            "candidate_only": True,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "source_receipt_evidence_required_for_date_split": False,
            "first_decision_date": _iso_day(sessions[60]),
            "last_decision_date": _iso_day(sessions[-22]),
            "session_first_date": _iso_day(sessions[0]),
            "session_last_date": _iso_day(sessions[-1]),
            "feature_ids": list(FEATURE_IDS),
            "target_only_column_ids": [
                "entry_date", "exit_date", "label_available_at", "stock_total_return_bp",
                "stock_total_return_ratio_decimal", "stock_open_entry_raw_decimal",
                "stock_open_exit_raw_decimal", "stock_action_factor_product_decimal",
                "tail_label_available_at", "stock_tail_label_status",
                "market_tail_label_status", "forward_stock_worst_low_return20_bp",
                "forward_market_worst_low_return20_bp", "forward_stock_drop_gt1500bp20d",
                "forward_market_drop_gt800bp20d", "stock_worst_low_date",
                "stock_worst_low_raw_decimal", "stock_worst_low_action_factor_product_decimal",
                "market_worst_low_date", "market_worst_low_raw_decimal",
                "net_forward_excess_return_total_return_bp", "cost_policy_id",
                "cost_policy_status", "execution_feasibility_status",
                "benchmark_return_bp", "forward_excess_return_bp",
                "benchmark_total_return_open_proxy_entry", "benchmark_total_return_open_proxy_exit",
                "benchmark_total_return_return_bp", "forward_excess_return_total_return_bp",
                "benchmark_id", "benchmark_basis", "benchmark_total_return_id",
                "benchmark_total_return_basis", "total_return_label_status", "label_status",
                "corporate_action_dates_in_holding_window",
            ],
            "candidate_selection_only_column_ids": [
                "candidate_for_price_volume_arena", "candidate_for_revenue_arena",
                "candidate_for_revenue_strict_arena", "candidate_for_total_return_price_volume_arena",
                "candidate_for_total_return_revenue_arena",
                "candidate_for_total_return_revenue_strict_arena",
                "candidate_for_total_return_price_volume_market_context_arena",
                "candidate_for_total_return_revenue_market_context_arena",
                "candidate_for_total_return_revenue_strict_market_context_arena",
            ],
            "features": {
                FEATURE_IDS[0]: "20-session adjusted-close momentum in bp; factors applied only for events after the start close through decision date",
                FEATURE_IDS[1]: "population standard deviation of 20 action-adjusted daily close returns in bp",
                FEATURE_IDS[2]: "decision-day traded value divided by prior 20-session average traded value minus one, in bp",
                FEATURE_IDS[3]: "observed local daily-price symbols above their raw 60-session close average, in bp; historical denominator is a local-data proxy",
                MARKET_CONTEXT_FEATURE_IDS[0]: "TAIEX price-index close return from T-20 to T, in integer bp",
                MARKET_CONTEXT_FEATURE_IDS[1]: "population standard deviation of the latest 20 TAIEX close-to-close returns, in integer bp",
                MARKET_CONTEXT_FEATURE_IDS[2]: "TAIEX price-index close return from T-60 to T, in integer bp; sign supports the external 60-session trend slice",
                LIQUIDITY_FEATURE_ID: "mean daily traded value in TWD over the 20 sessions before the decision date, rounded half-even to an integer",
                ANNOUNCEMENT_REVENUE_FEATURE_ID: "latest observed monthly revenue YoY selected only from rows with announced_date strictly before the 17:00 decision cutoff; announcement-date research proxy",
            },
            "feature_id_sets": {
                "price_volume": list(PRICE_VOLUME_FEATURE_IDS),
                "price_volume_market_context": list(PRICE_VOLUME_MARKET_CONTEXT_FEATURE_IDS),
                "revenue_announcement_date_proxy": [
                    *PRICE_VOLUME_FEATURE_IDS, ANNOUNCEMENT_REVENUE_FEATURE_ID
                ],
                "revenue_market_context_announcement_date_proxy": [
                    *PRICE_VOLUME_MARKET_CONTEXT_FEATURE_IDS,
                    ANNOUNCEMENT_REVENUE_FEATURE_ID,
                ],
                "revenue_strict_available_date": [*PRICE_VOLUME_FEATURE_IDS, STRICT_REVENUE_FEATURE_ID],
                "revenue_market_context_strict_available_date": [
                    *PRICE_VOLUME_MARKET_CONTEXT_FEATURE_IDS, STRICT_REVENUE_FEATURE_ID
                ],
            },
            "diagnostic_feature_ids": [STRICT_REVENUE_FEATURE_ID],
            "feature_domain_readiness": {
                "stock_price_volume_and_local_breadth": "included_for_fixed_17_symbol_research_cohort",
                "taiex_price_index_return_volatility_trend": "included_from_complete_local_2014_to_2026_daily_history",
                "observed_monthly_revenue": "included_as_announcement_date_proxy_and_separate_available_date_variant",
                "foreign_investor_flow": "deferred; local institutional_flows history covers only 10 dates in 2026-08-26_to_2026-09-08",
                "historical_market_cap": "unavailable_in_local_database; not represented as zero",
                "costs_and_slippage": "not supplied; net target remains null",
                "trading_restrictions_and_fill_feasibility": "not collected; execution status remains unknown",
                "historical_security_universe": "fixed_17_symbol_subset; not a daily full-market universe",
            },
            "primary_label_id": (
                "forward_excess_return_total_return_bp"
                if total_return_source_metadata is not None
                else "forward_excess_return_bp"
            ),
            "label_contract": {
                "entry": "T+1 daily stock open",
                "exit": "T+21 daily stock open",
                "horizon_sessions": 20,
                "stock_basis": "official reference-price factors applied to entry open for events after entry through exit",
                "benchmark_id": "TAIEX",
                "benchmark_basis": "local daily price-index open (not total-return index)",
                "formula": "round_half_even((stock_open_exit/(stock_open_entry*action_factor_product) - taiex_open_exit/taiex_open_entry) * 10000)",
                "label_maturity": "T+21 09:05:00 Asia/Taipei contractual timestamp",
                "costs_included": False,
                "rights_event_policy": "label is null when source category 權/息 indicates a rights event but cash consideration is not recorded",
            },
            "label_contracts": {},
            "tail_outcome_contracts": {
                "stock": {
                    "interval": "T+1 open through T+20 session low; uses minimum daily low relative to entry open",
                    "price_basis": "local daily_prices raw low adjusted by known official reference-price factor product",
                    "threshold_label": "forward_stock_drop_gt1500bp20d is true only when rounded worst-low return is strictly below -1500 bp",
                    "maturity": "T+21 09:05:00 Asia/Taipei; conservative common maturity for the 20-session outcome window",
                    "rights_event_policy": "null when rights consideration is unknown anywhere in the outcome window",
                },
                "market": {
                    "interval": "T+1 TAIEX price-index open through T+20 session low",
                    "price_basis": "local market_indices TAIEX price-index OHLC",
                    "threshold_label": "forward_market_drop_gt800bp20d is true only when rounded worst-low return is strictly below -800 bp",
                    "maturity": "T+21 09:05:00 Asia/Taipei; conservative common maturity for the 20-session outcome window",
                },
            },
            "decision_contract": {
                "decision_at": "17:00:00 Asia/Taipei",
                "price_features_end_at_decision_date_close": True,
                "monthly_revenue_announcement_date_strictly_before_decision_cutoff": True,
                "monthly_revenue_available_date_strict_feature_retained_separately": True,
                "purge_rule": "training decision_at < test_start and label_available_at < test_start",
            },
            "data_sources": source_info,
            "counts": dict(counts),
            "missing_feature_cells": dict(missing_features),
            "label_status_counts": dict(label_status_counts),
            "limitations": [
                "The fixed 17-symbol cohort is a current representative research subset, not a historical full-market universe.",
                "The 60MA breadth denominator uses locally observed daily-price symbols and raw closes; it is a research proxy.",
                "The market-context features use the local TAIEX price-index close series; long-history foreign flows and historical market-cap series are not included in this package.",
                "The default monthly-revenue feature uses the recorded announcement date as its historical availability timestamp; source-version snapshots are not complete, so the separate available_date-strict field is retained for sensitivity checks.",
                "Turnover amount is used instead of raw share-volume change to avoid share-count unit breaks at corporate actions.",
                "Rows affected by rights events whose cash consideration is not represented in source fields are preserved with null adjusted-price features or null labels; they are not classified as confirmed paid rights.",
                "No fees, slippage, trading-limit fills, or portfolio constraints are included.",
            ],
        }
        price_index_label_contract = dict(summary["label_contract"])
        summary["label_contracts"]["price_index"] = price_index_label_contract
        if total_return_source_metadata is None:
            summary["limitations"].append(
                "TAIEX benchmark uses the local price-index open, not a total-return-index open."
            )
        else:
            total_return_label_contract = {
                "entry": "T+1 derived TAIEX total-return index open proxy",
                "exit": "T+21 derived TAIEX total-return index open proxy",
                "horizon_sessions": 20,
                "stock_basis": "official reference-price factors applied to entry open for events after entry through exit",
                "benchmark_id": "TAIEX total-return index",
                "benchmark_basis": "TWSE MFI94U official daily close combined with same-day TAIEX price-index OHLC",
                "open_proxy_formula": (
                    "total_return_index_close * price_index_open / price_index_close"
                ),
                "excess_return_formula": (
                    "round_half_even((stock_open_exit/(stock_open_entry*action_factor_product) "
                    "- total_return_open_proxy_exit/total_return_open_proxy_entry) * 10000)"
                ),
                "label_maturity": "T+21 09:05:00 Asia/Taipei contractual timestamp",
                "costs_included": False,
                "rights_event_policy": "label is null when source category 權/息 indicates a rights event but cash consideration is not recorded",
                "official_open_observed": False,
                "source_close_precision": "TWSE MFI94U reports two decimal places",
            }
            summary["label_contract"] = total_return_label_contract
            summary["label_contracts"]["total_return_index_open_proxy"] = total_return_label_contract
            summary["alternative_label_contracts"] = {"price_index": price_index_label_contract}
            summary["limitations"].append(
                "The total-return-index open is a same-day formula-derived proxy, not a separately observed official opening value; its daily close source is rounded to two decimals."
            )
        artifacts: dict[str, str] = {}
        for name in ("arena_dataset.csv.gz", "research_candidate_sample_list.csv", "excluded_sample_list.csv"):
            artifacts[name] = _hash_file(staging / name)
        for name in (
            taiex_price_index_artifact_name,
            cohort_prices_artifact_name,
            cohort_actions_artifact_name,
            cohort_revenues_artifact_name,
        ):
            artifacts[name] = _hash_file(staging / name)
        for name in total_return_artifact_names:
            artifacts[name] = _hash_file(staging / name)
        summary["artifact_sha256"] = artifacts
        (staging / "manifest.json").write_text(
            _canonical_json(summary) + "\n", encoding="utf-8", newline="\n"
        )
        report = [
            "# 長歷史 ML 競技場研究候選資料品質報告",
            "",
            f"- 樣本列：{counts['sample_rows']:,}",
            f"- 有標籤列：{counts['labeled_rows']:,}",
            f"- 有總報酬指數開盤代理標籤列：{counts['total_return_labeled_rows']:,}",
            f"- 價量＋市場寬度候選列：{counts['price_volume_candidate_rows']:,}",
            f"- 總報酬指數開盤代理價量候選列：{counts['total_return_price_volume_candidate_rows']:,}",
            f"- 加入 TAIEX 20 日報酬、20 日波動、60 日報酬之總報酬價量候選列：{counts['total_return_price_volume_market_context_candidate_rows']:,}",
            f"- 含月營收候選列：{counts['revenue_candidate_rows']:,}",
            f"- 含總報酬指數開盤代理與公告日月營收候選列：{counts['total_return_revenue_candidate_rows']:,}",
            f"- 加入大盤特徵與公告日月營收的總報酬候選列：{counts['total_return_revenue_market_context_candidate_rows']:,}",
            f"- 含公告日截斷月營收候選列：{counts['revenue_candidate_rows']:,}",
            f"- 含 available_date 嚴格截斷月營收候選列：{counts['strict_revenue_candidate_rows']:,}",
            f"- 含總報酬指數開盤代理與 available_date 嚴格月營收候選列：{counts['total_return_strict_revenue_candidate_rows']:,}",
            f"- 加入大盤特徵與 available_date 嚴格月營收的總報酬候選列：{counts['total_return_strict_revenue_market_context_candidate_rows']:,}",
            f"- 決策日期：{summary['first_decision_date']} 至 {summary['last_decision_date']}",
            f"- 原始 TAIEX 行情日期：{summary['session_first_date']} 至 {summary['session_last_date']}",
            "- TAIEX 市場欄位：20 日價指報酬 bp、20 日價指日報酬母體標準差 bp、60 日價指報酬 bp。",
            "- ZIP 含完整 TAIEX OHLC 日序列；有標籤列另附個股原始進／出場開盤價與公司行動因子乘積，供離線重算與核對。",
            f"- 17 檔可用因子：{source_info['cohort_adjustment_factor_row_count']:,} 筆；同事件同因子重複原件折疊：{source_info['cohort_duplicate_equivalent_factor_rows_collapsed']:,} 筆；權利事件現金對價未明：{unresolved_rights_event_count} 筆。",
            (
                "- 價格指數標籤保留作對照；主要標籤以 T+1 至 T+21 的總報酬指數開盤代理計算。"
                if total_return_source_metadata is not None
                else "- 標籤：T+1 開盤至 T+21 開盤；個股端按公司行動參考價因子調整；基準為 TAIEX 價格指數開盤。"
            ),
            *(
                [
                    "- 總報酬開盤代理公式：TWSE MFI94U 當日總報酬收盤 × TAIEX 價格指數開盤 ÷ 價格指數收盤；個股端按公司行動參考價因子調整。",
                    "- 總報酬開盤代理不是 TWSE 直接提供的開盤欄；官方方法論與本機同日 OHLC 樣本核對支持其推導方式，且會承受 TRI 收盤值兩位小數的精度誤差。",
                ]
                if total_return_source_metadata is not None
                else []
            ),
            f"- 月營收公告日可見列：{counts['announcement_date_proxy_rows']:,}；以 `candidate_for_revenue_arena` 標示。雙日期嚴格候選另以 `candidate_for_revenue_strict_arena` 標示。",
            "- 每個缺值保留空欄與狀態，沒有以 0 填補。未訓練、未上傳。",
            "",
            "## 特徵缺值",
            "",
        ]
        report.extend(
            f"- `{feature}`：{count:,} 列缺值"
            for feature, count in sorted(missing_features.items())
        )
        report.extend(["", "## 標籤狀態", ""])
        report.extend(
            f"- `{status}`：{count:,} 列"
            for status, count in sorted(label_status_counts.items())
        )
        report.extend(["", "## 產物雜湊", ""])
        report.extend(f"- `{name}`：`{digest}`" for name, digest in sorted(artifacts.items()))
        (staging / "quality_report.md").write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")
        if total_return_source_metadata is None:
            readme_text = """# Baldr 長歷史競技場研究候選資料

資料包含 17 檔 TWSE 研究群的歷史價量特徵、TAIEX 價格指數開盤超額標籤，以及月營收欄位與來源時間欄。使用 `arena_dataset.csv.gz` 可直接載入 Colab：

```python
import json
import pandas as pd
data = pd.read_csv("arena_dataset.csv.gz")
with open("manifest.json", encoding="utf-8") as stream:
    manifest = json.load(stream)
trainable = data[
    data["candidate_for_price_volume_arena"]
    & data["forward_excess_return_bp"].notna()
].copy()
```

含月營收的候選列可使用 `candidate_for_revenue_arena`，其預設 feature set 是 `feature_id_sets.revenue_announcement_date_proxy`；`announced_date` 嚴格早於決策日。若要採更嚴格的本機 `available_date`，改用 `candidate_for_revenue_strict_arena` 與 `feature_id_sets.revenue_strict_available_date`。後者會縮小樣本，兩種結果可直接做敏感度比較。空值保留為缺值，不要填 0。模型折切分時訓練列須同時滿足 `decision_at < test_start` 與 `label_available_at < test_start`。

本包是研究候選資料，不含總報酬指數開盤、費用、滑價或成交限制；固定 17 檔也不是歷史全市場名錄。本次只整理資料，沒有訓練或雲端上傳。
""",
        else:
            readme_text = """# Baldr 長歷史競技場研究候選資料

資料包含 17 檔 TWSE 研究群的歷史價量特徵、TAIEX 市場特徵、月營收欄位、T+1 至 T+21 報酬標籤及 W3 風險目標。`forward_excess_return_total_return_bp` 是主要候選標籤，基準使用 TWSE 總報酬指數開盤代理；`forward_excess_return_bp` 保留價格指數標籤供對照。ZIP 附完整 TAIEX OHLC、TRI 收盤、17 檔日線 OHLC／成交金額、公司行動因子及月營收觀測原件；有標籤列也附個股進／出場原始開盤價與調整因子乘積，供離線重算。成本與成交限制欄位明確維持空值／unknown。

```python
import json
import pandas as pd
data = pd.read_csv("arena_dataset.csv.gz")
with open("manifest.json", encoding="utf-8") as stream:
    manifest = json.load(stream)
trainable = data[
    data["candidate_for_total_return_price_volume_market_context_arena"]
    & data["forward_excess_return_total_return_bp"].notna()
].copy()
feature_ids = manifest["feature_id_sets"]["price_volume_market_context"]
```

總報酬開盤代理以每日 TRI 收盤值乘同日 TAIEX 價格指數開盤、除以價格指數收盤推導。它不是 TWSE 直接發布的開盤欄，且來源收盤值以兩位小數報告。資料包同時附上 2014-01 至 2026-11 的 MFI94U 月回應與標準化日收盤 CSV。`benchmark_id`／`benchmark_basis` 專指價格指數標籤；總報酬標籤使用獨立的 `benchmark_total_return_id`／`benchmark_total_return_basis` 欄位。

含公告日月營收與大盤特徵可使用 `candidate_for_total_return_revenue_market_context_arena` 及 `feature_id_sets.revenue_market_context_announcement_date_proxy`；`announced_date` 嚴格早於決策日。若要採更嚴格的本機 `available_date`，使用 `candidate_for_total_return_revenue_strict_market_context_arena` 及 `feature_id_sets.revenue_market_context_strict_available_date`。空值是缺值，不要填 0。模型特徵只能取指定 `feature_id_sets`；`target_only_column_ids` 與 `candidate_selection_only_column_ids` 是標籤／篩選欄，不能當成特徵。模型折切分時訓練列須同時滿足 `decision_at < test_start` 與 `label_available_at < test_start`。

`forward_stock_worst_low_return20_bp` 與 `forward_market_worst_low_return20_bp` 是 T+1 開盤到 T+20 盤中低點的毛損失目標，成熟時間保守設為 T+21 09:05；用於風險分類的閾值旗標已另外提供。固定 17 檔不是歷史全市場名錄；外資長歷史、市值序列、費用／滑價與成交限制仍未備齊，因此不包含相關特徵、淨報酬或可成交判斷。本次只整備資料，沒有訓練或雲端上傳。
"""
        (staging / "README_COLAB_DATA.md").write_text(
            readme_text, encoding="utf-8", newline="\n"
        )
        archive_path = staging / "arena_dataset_colab_research.zip"
        with ZipFile(archive_path, "w", ZIP_STORED) as archive:
            for name in (
                "arena_dataset.csv.gz", "research_candidate_sample_list.csv",
                "excluded_sample_list.csv", "manifest.json", "quality_report.md",
                "README_COLAB_DATA.md",
                taiex_price_index_artifact_name,
                cohort_prices_artifact_name,
                cohort_actions_artifact_name,
                cohort_revenues_artifact_name,
                *total_return_artifact_names,
            ):
                archive.write(staging / name, arcname=name)
        (staging / "arena_dataset_colab_research.zip.sha256").write_text(
            _hash_file(archive_path).removeprefix("sha256:")
            + "  arena_dataset_colab_research.zip\n",
            encoding="ascii",
            newline="\n",
        )
        try:
            staging.rename(destination)
        except FileExistsError as exc:
            raise BuildError("output_exists_create_only") from exc
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="建立 17 檔 TWSE 2014–2026 競技場研究候選資料包")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE)
    parser.add_argument("--adjustment-root", type=Path, default=DEFAULT_ADJUSTMENT_ROOT)
    parser.add_argument(
        "--total-return-source-dir",
        type=Path,
        help="含 TWSE MFI94U 日收盤 CSV、月回應 JSONL 與 collection_report.json 的目錄",
    )
    parser.add_argument("--output", type=str, default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()
    try:
        summary = build_dataset(
            args.database,
            args.adjustment_root,
            Path(args.output),
            args.total_return_source_dir,
        )
    except (BuildError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print(_canonical_json({"status": "rejected", "reason": str(exc)}))
        return 2
    print(
        _canonical_json(
            {
                "status": "built",
                "output": str(_repo_output_path(args.output)),
                **summary["counts"],
                "decision_range": [summary["first_decision_date"], summary["last_decision_date"]],
            }
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
