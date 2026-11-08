from __future__ import annotations

"""以本機 observed-symbol 範圍產生 Arena 離線特徵／標籤候選矩陣。"""

import argparse
from bisect import bisect_left, bisect_right
import csv
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable, Iterator, Mapping, Sequence
from zipfile import ZIP_STORED, ZipFile

import build_historical_arena_research_dataset as v9


ROOT = Path(__file__).resolve().parents[2]
V2_DIR = ROOT / "output/ml_arena_observed_population_inputs_20261108_v2"
V2_ZIP = V2_DIR / "arena_observed_population_inputs.zip"
T86_DIR = ROOT / "output/ml_arena_observed_population_t86_20261108_v1"
T86_ZIP = T86_DIR / "arena_observed_population_t86_candidates.zip"
TPEX_EXRIGHT_ZIP = ROOT / "output/tpex_exright_history_2014_20261108_v1/tpex_exright_history_candidates.zip"
TPEX_REDUCTION_ZIP = ROOT / "output/tpex_capital_reduction_history_2014_20261108_v3/tpex_capital_reduction_history_candidates.zip"
TRI_DIR = ROOT / "output/ml_arena_historical_research_20261107_v9/package"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_observed_population_20261108_v10"
DEFAULT_STAGING_ROOT = ROOT / "output/.staging/arena_observed_population_v10"
RETURN_SCALE = 10**10
DECISION_TIME = time(15, 0)
TAIPEI = timezone(timedelta(hours=8))
UTC = timezone.utc

FEATURE_IDS = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
    "volume_average20_shares",
    "turnover_amount_average20_twd",
    "monthly_revenue_yoy_bp_announcement_date_proxy",
    "monthly_revenue_yoy_bp",
)

FIELDS = (
    "sample_id", "decision_date", "decision_at", "symbol", "universe_id",
    "momentum20_adjusted_close_bp", "volatility20_adjusted_close_bp",
    "volume_change20_bp", "turnover_amount_change20_bp",
    "market_breadth_60ma_bp", "market_breadth_above_60ma_count",
    "market_breadth_eligible_count", "market_breadth_scope",
    "taiex_price_return20_bp", "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp", "volume_average20_shares",
    "turnover_amount_average20_twd", "price_feature_status",
    "volume_feature_status", "monthly_revenue_period",
    "monthly_revenue_announced_date", "monthly_revenue_available_date",
    "monthly_revenue_source_version", "monthly_revenue_quality",
    "monthly_revenue_yoy_bp_announcement_date_proxy",
    "monthly_revenue_strict_period", "monthly_revenue_strict_announced_date",
    "monthly_revenue_strict_available_date", "monthly_revenue_strict_source_version",
    "monthly_revenue_strict_quality", "monthly_revenue_yoy_bp",
    "entry_date", "exit_date", "label_available_at", "stock_total_return_bp",
    "benchmark_price_return_bp", "forward_excess_return_bp",
    "benchmark_total_return_bp", "forward_excess_return_total_return_bp",
    "stock_action_factor_product_decimal", "action_event_count_lookback20",
    "action_event_count_holding20", "label_status", "benchmark_id",
    "benchmark_basis", "benchmark_total_return_id",
    "benchmark_total_return_basis", "cost_policy_status",
    "execution_feasibility_status",
    "candidate_for_price_volume_market_context_arena",
    "candidate_for_revenue_market_context_arena",
    "candidate_for_revenue_strict_market_context_arena",
)


class BuildError(ValueError):
    """來源候選或輸出違反資料契約。"""


@dataclass(frozen=True)
class ActionRecord:
    symbol: str
    event_date: str
    event_type: str
    factor: Decimal | None
    factor_status: str
    rights_unknown: bool
    venue: str
    source_name: str
    source_event_id: str
    source_version: str
    available_at: str
    pre_price: str
    reference_price: str
    action_label: str
    raw_fields_json: str


@dataclass(frozen=True)
class ActionBundle:
    factor: Decimal | None
    rights_unknown: bool
    conflict: bool
    factor_unavailable: bool
    event_count: int
    event_types: tuple[str, ...]
    source_names: tuple[str, ...]
    source_event_ids: tuple[str, ...]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _canonical_hash(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + _sha256_bytes(payload)


def _check_zip(path: Path, sidecar: Path | None = None) -> str:
    if not path.is_file():
        raise BuildError(f"input_zip_missing:{path}")
    digest = _sha256(path)
    if sidecar is not None:
        if not sidecar.is_file():
            raise BuildError(f"input_zip_hash_sidecar_missing:{sidecar}")
        expected = sidecar.read_text(encoding="ascii").split()[0]
        if expected != digest:
            raise BuildError(f"input_zip_sha256_mismatch:{path.name}")
    with ZipFile(path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise BuildError(f"input_zip_crc_failure:{path.name}:{bad}")
    return digest


def _read_gzip_csv_from_zip(archive: ZipFile, member: str) -> Iterator[dict[str, str]]:
    try:
        source = archive.open(member, "r")
    except KeyError as exc:
        raise BuildError(f"source_member_missing:{member}") from exc
    with source:
        with gzip.GzipFile(fileobj=source, mode="rb") as compressed:
            text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
            reader = csv.DictReader(text)
            if not reader.fieldnames:
                raise BuildError(f"source_csv_header_missing:{member}")
            yield from reader


def _read_text_from_zip(archive: ZipFile, member: str) -> Iterator[str]:
    try:
        source = archive.open(member, "r")
    except KeyError as exc:
        raise BuildError(f"source_member_missing:{member}") from exc
    with source:
        with io.TextIOWrapper(source, encoding="utf-8-sig") as text:
            yield from text


def _read_json_object_from_zip(archive: ZipFile, member: str) -> dict[str, Any]:
    try:
        value = json.loads(archive.read(member).decode("utf-8-sig"))
    except KeyError as exc:
        raise BuildError(f"source_member_missing:{member}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BuildError(f"source_json_invalid:{member}") from exc
    if not isinstance(value, dict):
        raise BuildError(f"source_json_root_not_object:{member}")
    return value


def _load_observed_symbols(archive: ZipFile) -> tuple[set[str], dict[str, dict[str, str]]]:
    rows = list(_read_gzip_csv_from_zip(archive, "observed_symbol_population.csv.gz"))
    symbols: set[str] = set()
    metadata: dict[str, dict[str, str]] = {}
    for row in rows:
        symbol = str(row.get("symbol") or "").strip()
        if not symbol or symbol in symbols:
            raise BuildError(f"invalid_observed_symbol_population:{symbol}")
        symbols.add(symbol)
        metadata[symbol] = row
    if len(symbols) != 2218:
        raise BuildError(f"observed_symbol_population_count_mismatch:{len(symbols)}")
    return symbols, metadata


def _decimal(value: object, field: str, counts: Counter[str]) -> Decimal | None:
    return v9._market_decimal(value, field, counts)


def _factor_from_source_event(factor: Mapping[str, Any], event: Mapping[str, Any]) -> ActionRecord:
    symbol = str(factor.get("symbol") or "")
    event_type = str(factor.get("event_type") or "")
    if not symbol or event_type not in {"ex_right_dividend_result", "capital_reduction_resume_result"}:
        raise BuildError(f"twse_factor_identity_invalid:{symbol}:{event_type}")
    source_record = event.get("source_record")
    if not isinstance(source_record, Mapping):
        raise BuildError(f"twse_factor_source_record_missing:{symbol}")
    source_event_id = str(factor.get("source_event_id") or "")
    if str(event.get("event_id") or "") != source_event_id or str(event.get("symbol") or "") != symbol:
        raise BuildError(f"twse_factor_source_link_mismatch:{symbol}")
    if (
        str(event.get("event_type") or "") != event_type
        or str(event.get("source_id") or "") != str(factor.get("source_id") or "")
    ):
        raise BuildError(f"twse_factor_source_scope_mismatch:{symbol}:{event_type}")
    effective_at = str(event.get("effective_at") or "")
    try:
        event_day = date.fromisoformat(effective_at[:10]).isoformat()
    except ValueError as exc:
        raise BuildError(f"twse_factor_event_date_invalid:{symbol}:{effective_at}") from exc
    factor_day = str(factor.get("effective_from") or "")[:10]
    if event_day != factor_day:
        raise BuildError(f"twse_factor_event_date_mismatch:{symbol}:{event_day}:{factor_day}")
    if event_type == "ex_right_dividend_result":
        pre_key, ref_key = "除權息前收盤價", "除權息參考價"
    else:
        pre_key, ref_key = "停止買賣前收盤價格", "恢復買賣參考價"
    pre = Decimal(str(source_record.get(pre_key) or "").replace(",", ""))
    reference = Decimal(str(source_record.get(ref_key) or "").replace(",", ""))
    if not pre.is_finite() or not reference.is_finite() or pre <= 0 or reference <= 0:
        raise BuildError(f"twse_factor_source_prices_invalid:{symbol}:{event_day}")
    factor_value = Decimal(str(factor.get("adjustment_factor") or ""))
    if not factor_value.is_finite() or factor_value <= 0:
        raise BuildError(f"twse_factor_value_invalid:{symbol}:{event_day}")
    with localcontext() as context:
        context.prec = 28
        expected = reference / pre
    if expected != factor_value:
        raise BuildError(f"twse_factor_formula_mismatch:{symbol}:{event_day}")
    label = str(source_record.get("權/息") or "")
    venue = str(event.get("venue") or "TWSE")
    return ActionRecord(
        symbol=symbol,
        event_date=event_day,
        event_type=event_type,
        factor=factor_value,
        factor_status="available",
        rights_unknown="權" in label,
        venue=venue,
        source_name=str(factor.get("source_id") or "TWSE candidate result table"),
        source_event_id=source_event_id,
        source_version=str(factor.get("source_version") or ""),
        available_at=str(factor.get("available_at") or ""),
        pre_price=str(factor.get("pre_event_reference_value") or pre),
        reference_price=str(factor.get("post_event_reference_value") or reference),
        action_label=label,
        raw_fields_json=json.dumps(source_record, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    )


def _parse_twse_roc_date(value: object, field_name: str) -> date:
    match = re.fullmatch(
        r"\s*(\d{2,3})\s*(?:年|/)\s*(\d{1,2})\s*(?:月|/)\s*(\d{1,2})\s*日?\s*",
        str(value or ""),
    )
    if match is None:
        raise BuildError(f"twse_refresh_date_invalid:{field_name}:{value}")
    return date(int(match.group(1)) + 1911, int(match.group(2)), int(match.group(3)))


def _load_twse_action_refresh(
    refresh_dir: Path,
    observed_symbols: set[str],
    expected_responses: Mapping[str, Mapping[str, Any]],
) -> tuple[list[ActionRecord], dict[str, Any]]:
    specs = (
        (
            "twse.TWT49U.ex_right_dividend_result",
            "twt49u_2026.json",
            "ex_right_dividend_result",
            "資料日期",
            "除權息前收盤價",
            "除權息參考價",
            "權/息",
            {
                "資料日期", "股票代號", "股票名稱", "除權息前收盤價",
                "除權息參考價", "權值+息值", "權/息", "漲停價格",
                "跌停價格", "開盤競價基準", "減除股利參考價",
            },
        ),
        (
            "twse.TWTAUU.capital_reduction_result",
            "twtauu_2026.json",
            "capital_reduction_resume_result",
            "恢復買賣日期",
            "停止買賣前收盤價格",
            "恢復買賣參考價",
            "減資原因",
            {
                "恢復買賣日期", "股票代號", "名稱", "停止買賣前收盤價格",
                "恢復買賣參考價", "漲停價格", "跌停價格", "開盤競價基準",
                "除權參考價", "減資原因", "詳細資料",
            },
        ),
    )
    records: list[ActionRecord] = []
    summaries: dict[str, Any] = {}
    for source_id, filename, event_type, date_field, pre_field, reference_field, label_field, required_fields in specs:
        path = refresh_dir / filename
        if not path.is_file():
            raise BuildError(f"twse_refresh_file_missing:{filename}")
        raw_bytes = path.read_bytes()
        raw_hash = _sha256_bytes(raw_bytes)
        expected = expected_responses.get(source_id)
        if not isinstance(expected, Mapping):
            raise BuildError(f"twse_refresh_manifest_entry_missing:{source_id}")
        if expected.get("file") != filename or expected.get("sha256") != raw_hash:
            raise BuildError(f"twse_refresh_manifest_hash_mismatch:{source_id}")
        payload = json.loads(raw_bytes.decode("utf-8-sig"))
        if not isinstance(payload, Mapping) or str(payload.get("stat") or "").upper() != "OK":
            raise BuildError(f"twse_refresh_response_not_ok:{source_id}")
        if payload.get("strDate") != "20260101" or payload.get("endDate") != "20261106":
            raise BuildError(f"twse_refresh_response_range_mismatch:{source_id}")
        fields = payload.get("fields")
        rows = payload.get("data")
        if not isinstance(fields, list) or not all(isinstance(item, str) for item in fields):
            raise BuildError(f"twse_refresh_fields_invalid:{source_id}")
        if not required_fields.issubset(fields):
            raise BuildError(f"twse_refresh_required_fields_missing:{source_id}")
        if not isinstance(rows, list) or len(rows) != int(expected.get("row_count", -1)):
            raise BuildError(f"twse_refresh_row_count_mismatch:{source_id}")
        unique_keys: set[tuple[str, str]] = set()
        duplicate_key_rows = 0
        min_event_date: str | None = None
        max_event_date: str | None = None
        observed_rows = 0
        for ordinal, values in enumerate(rows, start=1):
            if not isinstance(values, list) or len(values) != len(fields):
                raise BuildError(f"twse_refresh_row_width_mismatch:{source_id}:{ordinal}")
            source_record = {
                field: "" if value is None else str(value)
                for field, value in zip(fields, values)
            }
            symbol = source_record.get("股票代號", "").strip()
            event_date = _parse_twse_roc_date(source_record.get(date_field), date_field)
            if event_date.year != 2026 or event_date > date(2026, 11, 6):
                raise BuildError(f"twse_refresh_event_outside_range:{source_id}:{event_date}")
            event_day = event_date.isoformat()
            min_event_date = event_day if min_event_date is None else min(min_event_date, event_day)
            max_event_date = event_day if max_event_date is None else max(max_event_date, event_day)
            key = (symbol, event_day)
            if key in unique_keys:
                duplicate_key_rows += 1
            unique_keys.add(key)
            if not symbol or symbol not in observed_symbols:
                continue
            observed_rows += 1
            pre_text = source_record.get(pre_field, "").replace(",", "").strip()
            reference_text = source_record.get(reference_field, "").replace(",", "").strip()
            factor_value: Decimal | None = None
            try:
                pre = Decimal(pre_text)
                reference = Decimal(reference_text)
                if pre.is_finite() and reference.is_finite() and pre > 0 and reference > 0:
                    with localcontext() as context:
                        context.prec = 28
                        factor_value = reference / pre
            except Exception:
                factor_value = None
            label = source_record.get(label_field, "")
            available_day = event_date
            if event_type == "capital_reduction_resume_result":
                detail_match = re.search(r"(?<!\d)(20\d{6})(?!\d)", source_record.get("詳細資料", ""))
                if detail_match is not None:
                    announced_day = datetime.strptime(detail_match.group(1), "%Y%m%d").date()
                    available_day = max(available_day, announced_day)
            source_event_id = _canonical_hash({
                "source_id": source_id,
                "symbol": symbol,
                "event_type": event_type,
                "effective_date": event_day,
                "source_response_sha256": raw_hash,
                "source_row_ordinal": ordinal,
                "source_record": source_record,
            })
            records.append(ActionRecord(
                symbol=symbol,
                event_date=event_day,
                event_type=event_type,
                factor=factor_value,
                factor_status="available" if factor_value is not None else "missing_source_price",
                rights_unknown=event_type == "ex_right_dividend_result" and "權" in label,
                venue="TWSE",
                source_name=source_id,
                source_event_id=source_event_id,
                source_version="twse-official-range-2026-through-1106.v1",
                available_at=datetime.combine(available_day, time(23, 59, 59), tzinfo=TAIPEI).isoformat(timespec="seconds"),
                pre_price=pre_text,
                reference_price=reference_text,
                action_label=label,
                raw_fields_json=json.dumps(source_record, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
            ))
        if int(expected.get("unique_symbol_day_keys", -1)) != len(unique_keys):
            raise BuildError(f"twse_refresh_unique_key_count_mismatch:{source_id}")
        if duplicate_key_rows != 0 or int(expected.get("duplicate_symbol_day_groups", -1)) != 0:
            raise BuildError(f"twse_refresh_duplicate_symbol_day_key:{source_id}:{duplicate_key_rows}")
        summaries[source_id] = {
            "file": filename,
            "response_sha256": raw_hash,
            "response_bytes": len(raw_bytes),
            "query_start": "20260101",
            "query_end": "20261106",
            "raw_rows": len(rows),
            "observed_population_rows": observed_rows,
            "unique_symbol_day_keys": len(unique_keys),
            "duplicate_symbol_day_rows": duplicate_key_rows,
            "min_event_date": min_event_date,
            "max_event_date": max_event_date,
        }
    return records, summaries


def _load_action_records(
    v2_archive: ZipFile,
    observed_symbols: set[str],
    tpex_exright_archive: ZipFile,
    tpex_reduction_archive: ZipFile,
    *,
    twse_action_refresh_dir: Path | None = None,
    expected_refresh_responses: Mapping[str, Mapping[str, Any]] | None = None,
    ambiguous_action_keys: set[tuple[str, str, str]] | None = None,
) -> tuple[dict[str, dict[int, ActionBundle]], list[ActionRecord], dict[str, Any]]:
    ambiguous_action_keys = ambiguous_action_keys or set()
    source_events_by_record: dict[tuple[str, str], dict[str, Any]] = {}
    for line_number, line in enumerate(_read_text_from_zip(v2_archive, "corporate_action_source_events_candidate.jsonl"), start=1):
        if not line.strip():
            continue
        event = json.loads(line)
        event_id = str(event.get("event_id") or "")
        record_hash = str(event.get("source_record_hash") or "")
        if event_id and record_hash:
            key = (event_id, record_hash)
            prior = source_events_by_record.get(key)
            if prior is not None and prior != event:
                raise BuildError(f"twse_source_event_revision_hash_collision:{event_id}")
            source_events_by_record[key] = event

    records: list[ActionRecord] = []
    twse_factor_count = 0
    twse_factor_rows_replaced_for_refresh = 0
    for line_number, line in enumerate(_read_text_from_zip(v2_archive, "corporate_action_factors_candidate.jsonl"), start=1):
        if not line.strip():
            continue
        factor = json.loads(line)
        body = {key: value for key, value in factor.items() if key != "content_sha256"}
        if factor.get("content_sha256") != _canonical_hash(body):
            raise BuildError(f"twse_factor_content_hash_mismatch:{line_number}")
        twse_factor_count += 1
        factor_day = str(factor.get("effective_from") or "")[:10]
        if twse_action_refresh_dir is not None and factor_day.startswith("2026-"):
            twse_factor_rows_replaced_for_refresh += 1
            continue
        symbol = str(factor.get("symbol") or "")
        if symbol not in observed_symbols:
            continue
        source_event_id = str(factor.get("source_event_id") or "")
        factor_record_hash = str(factor.get("source_record_hash") or "")
        event = source_events_by_record.get((source_event_id, factor_record_hash))
        if event is None:
            raise BuildError(f"twse_factor_source_event_revision_missing:{symbol}:{line_number}")
        record = _factor_from_source_event(factor, event)
        if (record.source_name, record.symbol, record.event_date) in ambiguous_action_keys:
            record = replace(record, factor=None, factor_status="ambiguous_duplicate_source_rows")
        records.append(record)

    twse_refresh_summary: dict[str, Any] = {}
    if twse_action_refresh_dir is not None:
        if expected_refresh_responses is None:
            raise BuildError("twse_refresh_manifest_responses_missing")
        refresh_records, twse_refresh_summary = _load_twse_action_refresh(
            twse_action_refresh_dir,
            observed_symbols,
            expected_refresh_responses,
        )
        for record in refresh_records:
            if (record.source_name, record.symbol, record.event_date) in ambiguous_action_keys:
                record = replace(record, factor=None, factor_status="ambiguous_duplicate_source_rows")
            records.append(record)

    exright_manifest = _read_json_object_from_zip(tpex_exright_archive, "manifest.json")
    tpex_exright_coverage = _validate_tpex_action_manifest(
        exright_manifest,
        tpex_exright_archive,
        status_field="capture_status",
        expected_status="complete",
        raw_prefix="raw/tpex_exright_result_",
        candidate_member="tpex_exright_factor_candidates.csv.gz",
        event_date_field="event_date",
        factor_field="adjustment_factor",
        pre_price_field="pre_event_close",
        reference_price_field="official_reference_price",
    )
    for row in _read_gzip_csv_from_zip(tpex_exright_archive, "tpex_exright_factor_candidates.csv.gz"):
        symbol = str(row.get("symbol") or "").strip()
        if symbol not in observed_symbols:
            continue
        event_day = str(row.get("event_date") or "").strip()
        if not event_day:
            raise BuildError(f"tpex_exright_event_date_missing:{symbol}")
        try:
            event_day = date.fromisoformat(event_day[:10]).isoformat()
        except ValueError as exc:
            raise BuildError(f"tpex_exright_event_date_invalid:{symbol}:{event_day}") from exc
        factor_status = str(row.get("factor_status") or "missing")
        factor_value: Decimal | None = None
        if factor_status == "available":
            factor_value = Decimal(str(row.get("adjustment_factor") or ""))
            pre = Decimal(str(row.get("pre_event_close") or ""))
            reference = Decimal(str(row.get("official_reference_price") or ""))
            if (
                not factor_value.is_finite() or not pre.is_finite() or not reference.is_finite()
                or factor_value <= 0 or pre <= 0 or reference <= 0
            ):
                raise BuildError(f"tpex_exright_factor_invalid:{symbol}:{event_day}")
            with localcontext() as context:
                context.prec = 50
                if factor_value != reference / pre:
                    raise BuildError(f"tpex_exright_factor_formula_mismatch:{symbol}:{event_day}")
        action_label = str(row.get("event_type") or "")
        records.append(ActionRecord(
            symbol=symbol,
            event_date=event_day,
            event_type="ex_right_dividend_result",
            factor=factor_value,
            factor_status=factor_status,
            rights_unknown="權" in action_label,
            venue="TPEx",
            source_name="tpex.official.exDailyQ",
            source_event_id=f"tpex-exdailyq:{row.get('request_year')}:{row.get('source_row_index')}:{row.get('source_response_sha256')}",
            source_version="tpex-exDailyQ-annual.v1",
            available_at=str(row.get("source_capture_at_utc") or ""),
            pre_price=str(row.get("pre_event_close") or ""),
            reference_price=str(row.get("official_reference_price") or ""),
            action_label=action_label,
            raw_fields_json=str(row.get("raw_fields_json") or "{}"),
        ))

    reduction_manifest = _read_json_object_from_zip(tpex_reduction_archive, "manifest.json")
    tpex_reduction_coverage = _validate_tpex_action_manifest(
        reduction_manifest,
        tpex_reduction_archive,
        status_field="status",
        expected_status="complete",
        raw_prefix="raw/tpex_capital_reduction_result_",
        candidate_member="tpex_capital_reduction_factor_candidates.csv.gz",
        event_date_field="effective_date",
        factor_field="adjustment_factor",
        pre_price_field="last_trade_close",
        reference_price_field="official_resumption_reference_price",
    )
    for row in _read_gzip_csv_from_zip(tpex_reduction_archive, "tpex_capital_reduction_factor_candidates.csv.gz"):
        symbol = str(row.get("symbol") or "").strip()
        if symbol not in observed_symbols:
            continue
        event_day = str(row.get("effective_date") or "").strip()
        if not event_day:
            raise BuildError(f"tpex_reduction_event_date_missing:{symbol}")
        try:
            event_day = date.fromisoformat(event_day[:10]).isoformat()
        except ValueError as exc:
            raise BuildError(f"tpex_reduction_event_date_invalid:{symbol}:{event_day}") from exc
        factor_status = str(row.get("factor_status") or "missing")
        factor_value: Decimal | None = None
        if factor_status == "available":
            factor_value = Decimal(str(row.get("adjustment_factor") or ""))
            pre = Decimal(str(row.get("last_trade_close") or ""))
            reference = Decimal(str(row.get("official_resumption_reference_price") or ""))
            if (
                not factor_value.is_finite() or not pre.is_finite() or not reference.is_finite()
                or factor_value <= 0 or pre <= 0 or reference <= 0
            ):
                raise BuildError(f"tpex_reduction_factor_invalid:{symbol}:{event_day}")
            with localcontext() as context:
                context.prec = 50
                if factor_value != reference / pre:
                    raise BuildError(f"tpex_reduction_factor_formula_mismatch:{symbol}:{event_day}")
        records.append(ActionRecord(
            symbol=symbol,
            event_date=event_day,
            event_type="capital_reduction_resume_result",
            factor=factor_value,
            factor_status=factor_status,
            rights_unknown=False,
            venue="TPEx",
            source_name="tpex.official.revivt",
            source_event_id=f"tpex-revivt:{row.get('request_year')}:{row.get('source_row_index')}:{row.get('source_response_sha256')}",
            source_version="tpex-revivt-annual.v1",
            available_at=str(row.get("source_capture_at_utc") or ""),
            pre_price=str(row.get("last_trade_close") or ""),
            reference_price=str(row.get("official_resumption_reference_price") or ""),
            action_label=str(row.get("reduction_reason") or ""),
            raw_fields_json=str(row.get("raw_fields_json") or "{}"),
        ))

    by_symbol_day: dict[tuple[str, str], list[ActionRecord]] = defaultdict(list)
    for record in records:
        by_symbol_day[(record.symbol, record.event_date)].append(record)
    session_map: dict[str, int] = {}
    action_maps: dict[str, dict[int, ActionBundle]] = defaultdict(dict)
    mapped_to_next_session = 0
    outside_session_span = 0
    duplicate_equivalent_rows = 0
    conflicted_days = 0
    raw_records_by_key: dict[tuple[str, str], list[ActionRecord]] = {}
    for key, same_day in by_symbol_day.items():
        raw_records_by_key[key] = same_day
    result_summary = {
        "twse_candidate_factor_rows_total": twse_factor_count,
        "twse_candidate_factor_rows_replaced_for_refresh": twse_factor_rows_replaced_for_refresh,
        "twse_refresh_raw_rows": sum(item["raw_rows"] for item in twse_refresh_summary.values()),
        "twse_refresh_observed_population_rows": sum(item["observed_population_rows"] for item in twse_refresh_summary.values()),
        "twse_refresh_by_source": twse_refresh_summary,
        "ambiguous_action_key_count": len(ambiguous_action_keys),
        "tpex_exright_coverage": tpex_exright_coverage,
        "tpex_capital_reduction_coverage": tpex_reduction_coverage,
        "twse_candidate_factor_rows_in_observed_population": sum(record.venue == "TWSE" for record in records),
        "tpex_exright_rows_in_observed_population": sum(record.source_name == "tpex.official.exDailyQ" for record in records),
        "tpex_reduction_rows_in_observed_population": sum(record.source_name == "tpex.official.revivt" for record in records),
        "factor_unavailable_event_rows": sum(record.factor is None for record in records),
        "observed_symbols_with_action_rows": len({record.symbol for record in records}),
        "raw_action_record_count": len(records),
    }
    return action_maps, records, {
        **result_summary,
        "raw_records_by_key": raw_records_by_key,
        "by_symbol_day": by_symbol_day,
        "duplicate_equivalent_rows": duplicate_equivalent_rows,
        "conflicted_days": conflicted_days,
        "mapped_to_next_session": mapped_to_next_session,
        "outside_session_span": outside_session_span,
    }


def _resolve_actions_for_sessions(
    records_by_key: Mapping[tuple[str, str], Sequence[ActionRecord]],
    sessions: Sequence[str],
) -> tuple[dict[str, dict[int, ActionBundle]], dict[str, int]]:
    session_lookup = {v9._iso_day(day): index for index, day in enumerate(sessions)}
    session_dates = [v9._iso_day(day) for day in sessions]
    resolved: dict[str, dict[int, ActionBundle]] = defaultdict(dict)
    counters = Counter()
    for (symbol, event_day), records in records_by_key.items():
        if event_day in session_lookup:
            index = session_lookup[event_day]
        else:
            index = bisect_left(session_dates, event_day)
            if index >= len(sessions):
                counters["event_outside_taiex_session_span"] += 1
                continue
            counters["event_mapped_to_next_taiex_session"] += 1
        venue_rows: dict[str, list[ActionRecord]] = defaultdict(list)
        seen_ids: set[str] = set()
        deduped: list[ActionRecord] = []
        for row in records:
            if row.source_event_id in seen_ids:
                counters["exact_source_event_duplicate"] += 1
                continue
            seen_ids.add(row.source_event_id)
            deduped.append(row)
            venue_rows[row.venue].append(row)
        venue_factors: list[tuple[Decimal, tuple[str, ...], tuple[str, ...], bool]] = []
        conflict = False
        factor_unavailable = False
        for venue, venue_records in venue_rows.items():
            factor_by_type: dict[str, set[Decimal | None]] = defaultdict(set)
            for row in venue_records:
                factor_by_type[row.event_type].add(row.factor)
            if any(len({value for value in values if value is not None}) > 1 for values in factor_by_type.values()):
                conflict = True
                continue
            if any(None in values for values in factor_by_type.values()):
                factor_unavailable = True
                continue
            product = Decimal("1")
            for event_type in sorted(factor_by_type):
                factor_value = next(iter(factor_by_type[event_type]))
                if factor_value is None:
                    factor_unavailable = True
                    continue
                product *= factor_value
                duplicates_for_type = sum(row.event_type == event_type for row in venue_records) - 1
                counters["equivalent_same_venue_event_rows_collapsed"] += max(duplicates_for_type, 0)
            venue_factors.append((
                product,
                tuple(sorted({row.event_type for row in venue_records})),
                tuple(sorted({row.source_name for row in venue_records})),
                any(row.rights_unknown for row in venue_records),
            ))
        if len(venue_factors) > 1:
            values = {item[0] for item in venue_factors}
            if len(values) != 1:
                conflict = True
                counters["cross_venue_factor_conflict_days"] += 1
            else:
                counters["equivalent_cross_venue_event_days_collapsed"] += 1
        factor: Decimal | None = None
        rights_unknown = any(row.rights_unknown for row in deduped)
        event_types = tuple(sorted({row.event_type for row in deduped}))
        source_names = tuple(sorted({row.source_name for row in deduped}))
        source_ids = tuple(sorted({row.source_event_id for row in deduped}))
        if not conflict and not factor_unavailable and venue_factors:
            factor = venue_factors[0][0]
        if conflict:
            counters["conflicted_action_days"] += 1
        if factor_unavailable:
            counters["factor_unavailable_action_days"] += 1
        resolved[symbol][index] = ActionBundle(
            factor=factor,
            rights_unknown=rights_unknown,
            conflict=conflict,
            factor_unavailable=factor_unavailable,
            event_count=len(deduped),
            event_types=event_types,
            source_names=source_names,
            source_event_ids=source_ids,
        )
    return resolved, dict(counters)


def _load_taiex_from_bundle(archive: ZipFile) -> tuple[list[str], dict[str, Decimal], dict[str, Decimal | None], dict[str, dict[str, Decimal | None]]]:
    sessions: list[str] = []
    opens: dict[str, Decimal] = {}
    closes: dict[str, Decimal | None] = {}
    ohlc: dict[str, dict[str, Decimal | None]] = {}
    parse_counts: Counter[str] = Counter()
    for row in _read_gzip_csv_from_zip(archive, "taiex_daily_raw.csv.gz"):
        if str(row.get("指數名稱") or "") != "TAIEX":
            continue
        day = v9._date_key(str(row.get("日期") or ""))
        if day in opens:
            raise BuildError(f"duplicate_taiex_session:{day}")
        open_value = _decimal(row.get("開盤價"), "taiex.open", parse_counts)
        if open_value is None or open_value <= 0:
            raise BuildError(f"invalid_taiex_open:{day}")
        high = _decimal(row.get("最高價"), "taiex.high", parse_counts)
        low = _decimal(row.get("最低價"), "taiex.low", parse_counts)
        close = _decimal(row.get("收盤價"), "taiex.close", parse_counts)
        sessions.append(day)
        opens[day] = open_value
        closes[day] = close
        ohlc[day] = {"open": open_value, "high": high, "low": low, "close": close}
    if len(sessions) < 100 or sessions != sorted(sessions):
        raise BuildError("taiex_sessions_invalid_or_too_short")
    return sessions, opens, closes, ohlc


def _load_actions(
    v2_archive: ZipFile,
    observed_symbols: set[str],
    tpex_exright_archive: ZipFile,
    tpex_reduction_archive: ZipFile,
    sessions: Sequence[str],
    *,
    twse_action_refresh_dir: Path | None = None,
    expected_refresh_responses: Mapping[str, Mapping[str, Any]] | None = None,
    ambiguous_action_keys: set[tuple[str, str, str]] | None = None,
) -> tuple[dict[str, dict[int, ActionBundle]], list[ActionRecord], dict[str, Any]]:
    _, records, raw_summary = _load_action_records(
        v2_archive,
        observed_symbols,
        tpex_exright_archive,
        tpex_reduction_archive,
        twse_action_refresh_dir=twse_action_refresh_dir,
        expected_refresh_responses=expected_refresh_responses,
        ambiguous_action_keys=ambiguous_action_keys,
    )
    actions, resolution_counts = _resolve_actions_for_sessions(raw_summary["by_symbol_day"], sessions)
    action_summary = {key: value for key, value in raw_summary.items() if key not in {"raw_records_by_key", "by_symbol_day"}}
    action_summary.update(resolution_counts)
    action_summary.update({
        "resolved_action_symbol_count": len(actions),
        "resolved_action_day_count": sum(len(events) for events in actions.values()),
        "rights_unknown_action_day_count": sum(
            bundle.rights_unknown for values in actions.values() for bundle in values.values()
        ),
        "factor_unavailable_action_day_count": sum(
            bundle.factor_unavailable for values in actions.values() for bundle in values.values()
        ),
    })
    return actions, records, action_summary


def _load_action_coverage_manifest(
    path: Path,
) -> tuple[dict[str, Any], dict[str, Mapping[str, Any]], set[tuple[str, str, str]]]:
    try:
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BuildError(f"action_coverage_manifest_invalid:{type(exc).__name__}") from exc
    if not isinstance(manifest, dict):
        raise BuildError("action_coverage_manifest_root_invalid")
    if (
        manifest.get("schema_version") != "baldr.arena.action_source_coverage.v1"
        or manifest.get("status") != "validated_candidate_source_scope"
        or manifest.get("coverage_start") != "2014-01-01"
        or manifest.get("coverage_through") != "2026-11-06"
    ):
        raise BuildError("action_coverage_manifest_scope_invalid")
    required_sources = {
        "twse.TWT49U.ex_right_dividend_result",
        "twse.TWTAUU.capital_reduction_result",
    }
    source_rows = manifest.get("twse_sources")
    if not isinstance(source_rows, list):
        raise BuildError("action_coverage_manifest_sources_invalid")
    source_ids = [str(row.get("source_id")) for row in source_rows if isinstance(row, Mapping)]
    if len(source_ids) != len(source_rows) or len(source_ids) != len(set(source_ids)):
        raise BuildError("action_coverage_manifest_duplicate_source_id")
    source_map = {
        str(row.get("source_id")): row
        for row in source_rows
        if isinstance(row, Mapping)
    }
    if set(source_map) != required_sources:
        raise BuildError("action_coverage_manifest_source_set_invalid")
    expected_years = list(range(2014, 2027))
    for source_id, row in source_map.items():
        receipts = row.get("query_receipts")
        if (
            row.get("coverage_start") != "2014-01-01"
            or row.get("coverage_through") != "2026-11-06"
            or row.get("annual_query_count") != len(expected_years)
            or not isinstance(receipts, list)
        ):
            raise BuildError(f"action_coverage_manifest_source_scope_invalid:{source_id}")
        if [item.get("year") for item in receipts if isinstance(item, Mapping)] != expected_years:
            raise BuildError(f"action_coverage_manifest_years_invalid:{source_id}")
        if row.get("raw_rows") != sum(int(item.get("row_count", -1)) for item in receipts):
            raise BuildError(f"action_coverage_manifest_row_total_invalid:{source_id}")
        for item in receipts:
            if not isinstance(item, Mapping) or item.get("response_classification") != "ok":
                raise BuildError(f"action_coverage_manifest_receipt_invalid:{source_id}")
            if int(item.get("http_status", 0)) != 200:
                raise BuildError(f"action_coverage_manifest_http_status_invalid:{source_id}")
            expected_start = f"{item.get('year')}0101"
            if item.get("query_start") != expected_start or item.get("response_start") != expected_start:
                raise BuildError(f"action_coverage_manifest_query_start_invalid:{source_id}")
            expected_end = f"{item.get('year')}1231" if item.get("year") != 2026 else "20261106"
            if item.get("query_end") != expected_end or item.get("response_end") != expected_end:
                raise BuildError(f"action_coverage_manifest_query_end_invalid:{source_id}")
    refresh_rows = manifest.get("latest_refresh_responses")
    if not isinstance(refresh_rows, list):
        raise BuildError("action_coverage_manifest_refresh_invalid")
    refresh_ids = [str(row.get("source_id")) for row in refresh_rows if isinstance(row, Mapping)]
    if len(refresh_ids) != len(refresh_rows) or len(refresh_ids) != len(set(refresh_ids)):
        raise BuildError("action_coverage_manifest_duplicate_refresh_id")
    refresh_map = {
        str(row.get("source_id")): row
        for row in refresh_rows
        if isinstance(row, Mapping)
    }
    if set(refresh_map) != required_sources:
        raise BuildError("action_coverage_manifest_refresh_source_set_invalid")
    expected_refresh_files = {
        "twse.TWT49U.ex_right_dividend_result": "twt49u_2026.json",
        "twse.TWTAUU.capital_reduction_result": "twtauu_2026.json",
    }
    for source_id, refresh in refresh_map.items():
        receipt = source_map[source_id]["query_receipts"][-1]
        if (
            refresh.get("file") != expected_refresh_files[source_id]
            or refresh.get("sha256") != receipt.get("sha256")
            or refresh.get("row_count") != receipt.get("row_count")
            or refresh.get("unique_symbol_day_keys") != receipt.get("unique_symbol_day_keys")
            or refresh.get("duplicate_symbol_day_groups") != receipt.get("duplicate_symbol_day_groups")
            or refresh.get("query_start") != receipt.get("query_start")
            or refresh.get("query_end") != receipt.get("query_end")
            or refresh.get("response_start") != receipt.get("response_start")
            or refresh.get("response_end") != receipt.get("response_end")
            or refresh.get("http_status") != 200
            or refresh.get("response_classification") != "ok"
        ):
            raise BuildError(f"action_coverage_manifest_refresh_receipt_mismatch:{source_id}")
    tpex_rows = manifest.get("tpex_sources")
    expected_tpex_sources = {"tpex.official.exDailyQ", "tpex.official.revivt"}
    if not isinstance(tpex_rows, list):
        raise BuildError("action_coverage_manifest_tpex_sources_invalid")
    tpex_ids = [str(row.get("source_id")) for row in tpex_rows if isinstance(row, Mapping)]
    if len(tpex_ids) != len(tpex_rows) or len(tpex_ids) != len(set(tpex_ids)) or set(tpex_ids) != expected_tpex_sources:
        raise BuildError("action_coverage_manifest_tpex_source_set_invalid")
    for row in tpex_rows:
        if (
            row.get("coverage_start") != "2014-01-01"
            or row.get("coverage_through") != "2026-11-06"
            or row.get("requested_year_count") != 13
            or row.get("successful_year_count") != 13
            or row.get("factor_missing_row_count") != 0
            or row.get("duplicate_symbol_event_key_count") != 0
            or row.get("source_row_count") != row.get("factor_value_row_count")
            or row.get("distinct_symbol_event_key_count") != row.get("factor_value_row_count")
        ):
            raise BuildError(f"action_coverage_manifest_tpex_scope_invalid:{row.get('source_id')}")
    ambiguous_rows = manifest.get("ambiguous_action_keys")
    if not isinstance(ambiguous_rows, list):
        raise BuildError("action_coverage_manifest_ambiguous_keys_invalid")
    ambiguous_keys: set[tuple[str, str, str]] = set()
    for row in ambiguous_rows:
        if not isinstance(row, Mapping) or row.get("source_id") not in required_sources:
            raise BuildError("action_coverage_manifest_ambiguous_key_invalid")
        symbol = str(row.get("symbol") or "")
        event_day = str(row.get("effective_date") or "")
        if not symbol or symbol != symbol.strip():
            raise BuildError("action_coverage_manifest_ambiguous_symbol_missing")
        try:
            parsed_event_day = date.fromisoformat(event_day)
        except ValueError as exc:
            raise BuildError("action_coverage_manifest_ambiguous_date_invalid") from exc
        if parsed_event_day.isoformat() != event_day:
            raise BuildError("action_coverage_manifest_ambiguous_date_not_canonical")
        ambiguous_keys.add((str(row.get("source_id")), symbol, parsed_event_day.isoformat()))
    return manifest, refresh_map, ambiguous_keys


def _validate_tpex_action_manifest(
    manifest: Mapping[str, Any],
    archive: ZipFile,
    *,
    status_field: str,
    expected_status: str,
    raw_prefix: str,
    candidate_member: str,
    event_date_field: str,
    factor_field: str,
    pre_price_field: str,
    reference_price_field: str,
) -> dict[str, Any]:
    if (
        manifest.get(status_field) != expected_status
        or manifest.get("query_start_date") != "2014-01-01"
        or manifest.get("query_end_date") != "2026-11-06"
        or manifest.get("requested_year_count") != 13
        or manifest.get("successful_year_count") != 13
    ):
        raise BuildError(f"tpex_action_manifest_scope_invalid:{raw_prefix}")
    receipts = manifest.get("annual_receipts")
    raw_files = manifest.get("raw_files")
    if not isinstance(receipts, list) or not isinstance(raw_files, list):
        raise BuildError(f"tpex_action_manifest_receipts_invalid:{raw_prefix}")
    expected_years = list(range(2014, 2027))
    if [row.get("request_year") for row in receipts if isinstance(row, Mapping)] != expected_years:
        raise BuildError(f"tpex_action_manifest_years_invalid:{raw_prefix}")
    if [row.get("path") for row in raw_files if isinstance(row, Mapping)] != [
        f"{raw_prefix}{year}.json" for year in expected_years
    ]:
        raise BuildError(f"tpex_action_manifest_raw_file_set_invalid:{raw_prefix}")
    raw_files_by_path = {
        str(row.get("path")): row
        for row in raw_files
        if isinstance(row, Mapping)
    }
    if len(raw_files_by_path) != len(raw_files):
        raise BuildError(f"tpex_action_manifest_duplicate_raw_file:{raw_prefix}")
    receipt_rows = 0
    receipt_factor_rows = 0
    for receipt in receipts:
        if not isinstance(receipt, Mapping):
            raise BuildError(f"tpex_action_receipt_invalid:{raw_prefix}")
        year = int(receipt.get("request_year", 0))
        expected_start = f"{year}-01-01"
        expected_end = "2026-11-06" if year == 2026 else f"{year}-12-31"
        raw_path = str(receipt.get("raw_response_file") or "")
        raw_meta = raw_files_by_path.get(raw_path)
        if (
            receipt.get("status") != "success"
            or int(receipt.get("http_status", 0)) != 200
            or receipt.get("request_start_date") != expected_start
            or receipt.get("request_end_date") != expected_end
            or receipt.get("factor_missing_row_count") != 0
            or receipt.get("source_row_count") != receipt.get("table_total_count")
            or receipt.get("source_row_count") != receipt.get("factor_value_row_count")
            or raw_meta is None
            or receipt.get("raw_response_file_sha256") != raw_meta.get("sha256")
            or receipt.get("raw_response_size_bytes") != raw_meta.get("size_bytes")
        ):
            raise BuildError(f"tpex_action_receipt_scope_or_quality_invalid:{raw_prefix}:{year}")
        try:
            raw_bytes = archive.read(raw_path)
        except KeyError as exc:
            raise BuildError(f"tpex_action_raw_file_missing:{raw_prefix}:{year}") from exc
        if (
            len(raw_bytes) != int(raw_meta.get("size_bytes", -1))
            or _sha256_bytes(raw_bytes) != str(raw_meta.get("sha256") or "")
            or _sha256_bytes(raw_bytes) != str(receipt.get("response_sha256") or "")
        ):
            raise BuildError(f"tpex_action_raw_file_hash_mismatch:{raw_prefix}:{year}")
        receipt_rows += int(receipt.get("source_row_count", 0))
        receipt_factor_rows += int(receipt.get("factor_value_row_count", 0))
    if (
        receipt_rows != manifest.get("source_row_count")
        or receipt_factor_rows != manifest.get("factor_value_row_count")
        or manifest.get("factor_missing_row_count") != 0
        or manifest.get("duplicate_symbol_event_key_count") != 0
        or manifest.get("distinct_symbol_event_key_count") != manifest.get("factor_value_row_count")
    ):
        raise BuildError(f"tpex_action_manifest_totals_invalid:{raw_prefix}")

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, Mapping):
        raise BuildError(f"tpex_action_candidate_artifacts_invalid:{raw_prefix}")
    candidate_artifact = artifacts.get(candidate_member)
    if not isinstance(candidate_artifact, Mapping):
        raise BuildError(f"tpex_action_candidate_artifact_missing:{candidate_member}")
    try:
        candidate_info = archive.getinfo(candidate_member)
        candidate_bytes = archive.read(candidate_member)
    except KeyError as exc:
        raise BuildError(f"tpex_action_candidate_file_missing:{candidate_member}") from exc
    if (
        candidate_info.file_size != int(candidate_artifact.get("size_bytes", -1))
        or _sha256_bytes(candidate_bytes) != str(candidate_artifact.get("sha256") or "")
    ):
        raise BuildError(f"tpex_action_candidate_file_hash_mismatch:{candidate_member}")

    receipts_by_year = {int(row["request_year"]): row for row in receipts}
    candidate_rows_by_year: Counter[int] = Counter()
    factor_rows_by_year: Counter[int] = Counter()
    row_indexes_by_year: dict[int, set[int]] = defaultdict(set)
    event_keys: set[tuple[str, str]] = set()
    candidate_row_count = 0
    candidate_factor_count = 0
    candidate_missing_count = 0
    for row_number, row in enumerate(_read_gzip_csv_from_zip(archive, candidate_member), start=1):
        candidate_row_count += 1
        symbol = str(row.get("symbol") or "").strip()
        event_day_text = str(row.get(event_date_field) or "")
        if not symbol or symbol != str(row.get("symbol") or ""):
            raise BuildError(f"tpex_action_candidate_symbol_invalid:{candidate_member}:{row_number}")
        try:
            event_day = date.fromisoformat(event_day_text)
        except ValueError as exc:
            raise BuildError(f"tpex_action_candidate_date_invalid:{candidate_member}:{row_number}") from exc
        if event_day.isoformat() != event_day_text:
            raise BuildError(f"tpex_action_candidate_date_not_canonical:{candidate_member}:{row_number}")
        try:
            request_year = int(row.get("request_year") or "")
            source_row_index = int(row.get("source_row_index") or "")
        except ValueError as exc:
            raise BuildError(f"tpex_action_candidate_source_row_invalid:{candidate_member}:{row_number}") from exc
        receipt = receipts_by_year.get(request_year)
        if receipt is None or event_day.year != request_year:
            raise BuildError(f"tpex_action_candidate_year_invalid:{candidate_member}:{row_number}")
        if str(row.get("source_response_sha256") or "") != str(receipt.get("response_sha256") or ""):
            raise BuildError(f"tpex_action_candidate_response_link_invalid:{candidate_member}:{row_number}")
        if source_row_index < 1 or source_row_index > int(receipt.get("source_row_count", -1)):
            raise BuildError(f"tpex_action_candidate_source_index_outside_receipt:{candidate_member}:{row_number}")
        if source_row_index in row_indexes_by_year[request_year]:
            raise BuildError(f"tpex_action_candidate_duplicate_source_index:{candidate_member}:{request_year}:{source_row_index}")
        row_indexes_by_year[request_year].add(source_row_index)
        candidate_rows_by_year[request_year] += 1
        key = (symbol, event_day_text)
        if key in event_keys:
            raise BuildError(f"tpex_action_candidate_duplicate_event_key:{candidate_member}:{symbol}:{event_day_text}")
        event_keys.add(key)
        status = str(row.get("factor_status") or "")
        if status != "available":
            candidate_missing_count += 1
            continue
        try:
            factor_value = Decimal(str(row.get(factor_field) or ""))
            pre_value = Decimal(str(row.get(pre_price_field) or ""))
            reference_value = Decimal(str(row.get(reference_price_field) or ""))
        except Exception as exc:
            raise BuildError(f"tpex_action_candidate_factor_invalid:{candidate_member}:{row_number}") from exc
        if (
            not factor_value.is_finite() or not pre_value.is_finite() or not reference_value.is_finite()
            or factor_value <= 0 or pre_value <= 0 or reference_value <= 0
        ):
            raise BuildError(f"tpex_action_candidate_factor_nonpositive:{candidate_member}:{row_number}")
        with localcontext() as context:
            context.prec = 50
            if factor_value != reference_value / pre_value:
                raise BuildError(f"tpex_action_candidate_factor_formula_mismatch:{candidate_member}:{row_number}")
        factor_rows_by_year[request_year] += 1
        candidate_factor_count += 1
    for year, receipt in receipts_by_year.items():
        expected_rows = int(receipt.get("source_row_count", -1))
        expected_factors = int(receipt.get("factor_value_row_count", -1))
        if (
            candidate_rows_by_year[year] != expected_rows
            or factor_rows_by_year[year] != expected_factors
            or len(row_indexes_by_year[year]) != expected_rows
        ):
            raise BuildError(f"tpex_action_candidate_annual_count_mismatch:{candidate_member}:{year}")
    if (
        candidate_row_count != manifest.get("source_row_count")
        or candidate_factor_count != manifest.get("factor_value_row_count")
        or candidate_missing_count != manifest.get("factor_missing_row_count")
        or len(event_keys) != manifest.get("distinct_symbol_event_key_count")
    ):
        raise BuildError(f"tpex_action_candidate_totals_mismatch:{candidate_member}")
    return {
        "coverage_start": manifest.get("query_start_date"),
        "coverage_through": manifest.get("query_end_date"),
        "successful_year_count": manifest.get("successful_year_count"),
        "source_row_count": manifest.get("source_row_count"),
        "factor_value_row_count": manifest.get("factor_value_row_count"),
    }


def _records_to_actions_for_symbol(
    records_by_key: Mapping[tuple[str, str], Sequence[ActionRecord]],
    symbol: str,
    sessions: Sequence[str],
) -> dict[int, ActionBundle]:
    # 只對單一代號複用全體已驗證的原始事件，避免常駐完整事件物件。
    result: dict[int, ActionBundle] = {}
    session_lookup = {v9._iso_day(day): index for index, day in enumerate(sessions)}
    session_dates = [v9._iso_day(day) for day in sessions]
    for (candidate_symbol, event_day), records in records_by_key.items():
        if candidate_symbol != symbol:
            continue
        index = session_lookup.get(event_day)
        if index is None:
            index = bisect_left(session_dates, event_day)
            if index >= len(sessions):
                continue
        # 此函式只供 coverage／QA 查詢使用；主流程改用已解析 action map。
        venue_rows: dict[str, list[ActionRecord]] = defaultdict(list)
        for row in records:
            venue_rows[row.venue].append(row)
        venue_factors: list[Decimal] = []
        conflict = False
        factor_unavailable = False
        for rows in venue_rows.values():
            by_type: dict[str, set[Decimal | None]] = defaultdict(set)
            for row in rows:
                by_type[row.event_type].add(row.factor)
            if any(len({value for value in values if value is not None}) > 1 for values in by_type.values()):
                conflict = True
                continue
            if any(None in values for values in by_type.values()):
                factor_unavailable = True
                continue
            product = Decimal("1")
            for values in by_type.values():
                factor_value = next(iter(values))
                if factor_value is None:
                    factor_unavailable = True
                    continue
                product *= factor_value
            venue_factors.append(product)
        if len(set(venue_factors)) > 1:
            conflict = True
        factor = venue_factors[0] if venue_factors and not conflict and not factor_unavailable else None
        result[index] = ActionBundle(
            factor=factor,
            rights_unknown=any(row.rights_unknown for row in records),
            conflict=conflict,
            factor_unavailable=factor_unavailable,
            event_count=len(records),
            event_types=tuple(sorted({row.event_type for row in records})),
            source_names=tuple(sorted({row.source_name for row in records})),
            source_event_ids=tuple(sorted({row.source_event_id for row in records})),
        )
    return result


def _iterate_price_groups(archive: ZipFile) -> Iterator[tuple[str, list[dict[str, str]]]]:
    current_symbol: str | None = None
    current_rows: list[dict[str, str]] = []
    for row in _read_gzip_csv_from_zip(archive, "daily_prices_raw.csv.gz"):
        symbol = str(row.get("證券代號") or "").strip()
        if not symbol:
            raise BuildError("daily_price_symbol_missing")
        if current_symbol is None:
            current_symbol = symbol
        elif symbol != current_symbol:
            if symbol < current_symbol:
                raise BuildError("daily_prices_not_sorted_by_symbol")
            yield current_symbol, current_rows
            current_symbol, current_rows = symbol, []
        current_rows.append(row)
    if current_symbol is not None:
        yield current_symbol, current_rows


def _rows_to_bars(
    rows: Sequence[Mapping[str, str]],
    session_lookup: Mapping[str, int],
    session_count: int,
    parse_counts: Counter[str],
) -> list[tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None, Decimal | None, Decimal | None] | None]:
    bars: list[tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None, Decimal | None, Decimal | None] | None] = [None] * session_count
    for row in rows:
        day = v9._date_key(str(row.get("日期") or ""))
        index = session_lookup.get(day)
        if index is None:
            continue
        if bars[index] is not None:
            raise BuildError(f"duplicate_daily_price_session:{row.get('證券代號')}:{day}")
        bars[index] = (
            _decimal(row.get("開盤價"), "daily_prices.open", parse_counts),
            _decimal(row.get("最高價"), "daily_prices.high", parse_counts),
            _decimal(row.get("最低價"), "daily_prices.low", parse_counts),
            _decimal(row.get("收盤價"), "daily_prices.close", parse_counts),
            _decimal(row.get("成交金額"), "daily_prices.amount", parse_counts),
            _decimal(row.get("成交股數"), "daily_prices.volume", parse_counts),
        )
    return bars


def _iter_revenue_groups(archive: ZipFile) -> Iterator[tuple[str, list[dict[str, str]]]]:
    current_symbol: str | None = None
    current_rows: list[dict[str, str]] = []
    for row in _read_gzip_csv_from_zip(archive, "monthly_revenues_raw.csv.gz"):
        symbol = str(row.get("stock_code") or "").strip()
        if not symbol:
            continue
        if current_symbol is None:
            current_symbol = symbol
        elif symbol != current_symbol:
            if symbol < current_symbol:
                raise BuildError("monthly_revenues_not_sorted_by_symbol")
            yield current_symbol, current_rows
            current_symbol, current_rows = symbol, []
        current_rows.append(row)
    if current_symbol is not None:
        yield current_symbol, current_rows


def _revenue_available_index(value: str, sessions: Sequence[str], lookup: Mapping[str, int]) -> int | None:
    text = value.strip()
    if not text:
        return None
    if len(text) == 10:
        try:
            return bisect_right(sessions, v9._date_key(text))
        except ValueError:
            return None
    try:
        timestamp = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=TAIPEI)
    else:
        timestamp = timestamp.astimezone(TAIPEI)
    day = timestamp.date().strftime("%Y%m%d")
    same_day = lookup.get(day)
    if same_day is not None and timestamp.timetz().replace(tzinfo=None) <= DECISION_TIME:
        return same_day
    return bisect_right(sessions, day)


def _revenue_yoy_value(
    selected: Mapping[str, Mapping[str, Any]], latest_period: str | None = None,
) -> dict[str, Any]:
    empty = {"value": None, "period": None, "announced_date": None, "available_date": None, "source_version": None, "quality": "missing"}
    if not selected:
        return empty
    period = latest_period if latest_period is not None else max(selected)
    latest = selected.get(period)
    if latest is None:
        return {**empty, "quality": "missing_latest_period"}
    try:
        year_text, month_text = period.split("-", 1)
        previous_period = f"{int(year_text) - 1:04d}-{int(month_text):02d}"
    except (ValueError, AttributeError):
        return {**empty, "quality": "invalid_period"}
    prior = selected.get(previous_period)
    result = {
        "value": None,
        "period": period,
        "announced_date": latest["announced_date"],
        "available_date": latest["available_date"],
        "source_version": latest["source_version"],
        "quality": str(latest["quality"]),
    }
    if prior is None:
        result["quality"] = "missing_prior_year"
        return result
    latest_value = Decimal(str(latest["revenue"]))
    prior_value = Decimal(str(prior["revenue"]))
    if prior_value <= 0:
        result["quality"] = "invalid_prior_revenue"
        return result
    with localcontext() as context:
        context.prec = 40
        result["value"] = v9._integer_bp((latest_value / prior_value - Decimal("1")) * Decimal("10000"))
    return result


def _build_revenue_features(
    rows: Sequence[Mapping[str, str]],
    sessions: Sequence[str],
    session_lookup: Mapping[str, int],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    announcement_events: list[list[dict[str, Any]]] = [[] for _ in sessions]
    strict_events: list[list[dict[str, Any]]] = [[] for _ in sessions]
    for raw in rows:
        if str(raw.get("quality") or "") != "observed":
            continue
        announced = str(raw.get("announced_date") or "").strip()
        period = str(raw.get("period") or "").strip()
        revenue = str(raw.get("revenue") or "").strip()
        if not announced or not period or not revenue:
            continue
        try:
            announced_date = date.fromisoformat(announced)
            value = Decimal(revenue)
        except (ValueError, ArithmeticError):
            continue
        if not value.is_finite():
            continue
        announcement_index = bisect_right(sessions, announced_date.strftime("%Y%m%d"))
        if announcement_index >= len(sessions):
            continue
        record: dict[str, Any] = {
            "period": period,
            "announced_date": announced,
            "available_date": str(raw.get("available_date") or ""),
            "revenue": revenue,
            "quality": "observed",
            "source_version": str(raw.get("source_version") or ""),
        }
        announcement_events[announcement_index].append(record)
        availability_index = _revenue_available_index(record["available_date"], sessions, session_lookup)
        strict_index = max(announcement_index, availability_index) if availability_index is not None else None
        if strict_index is not None and strict_index < len(sessions):
            strict_events[strict_index].append(record)

    result: list[tuple[dict[str, Any], dict[str, Any]]] = []
    announcement_selected: dict[str, dict[str, Any]] = {}
    strict_selected: dict[str, dict[str, Any]] = {}
    announcement_latest = ""
    strict_latest = ""
    for index in range(len(sessions)):
        for record in announcement_events[index]:
            period = str(record["period"])
            previous = announcement_selected.get(period)
            rank = (record["announced_date"], record["available_date"], record["source_version"])
            previous_rank = (previous["announced_date"], previous["available_date"], previous["source_version"]) if previous else ("", "", "")
            if rank > previous_rank:
                announcement_selected[period] = record
            if period > announcement_latest:
                announcement_latest = period
        for record in strict_events[index]:
            period = str(record["period"])
            previous = strict_selected.get(period)
            rank = (record["announced_date"], record["available_date"], record["source_version"])
            previous_rank = (previous["announced_date"], previous["available_date"], previous["source_version"]) if previous else ("", "", "")
            if rank > previous_rank:
                strict_selected[period] = record
            if period > strict_latest:
                strict_latest = period
        announcement_value = (
            _revenue_yoy_value(announcement_selected, announcement_latest)
            if announcement_latest else _revenue_yoy_value({})
        )
        strict_value = (
            _revenue_yoy_value(strict_selected, strict_latest)
            if strict_latest else _revenue_yoy_value({})
        )
        result.append((announcement_value, strict_value))
    return result


def _build_market_context(sessions: Sequence[str], closes: Mapping[str, Decimal | None]) -> dict[str, dict[str, int | None]]:
    return v9._build_market_context(sessions, closes)


def _build_total_return_open_proxy(
    sessions: Sequence[str],
    index_open: Mapping[str, Decimal],
    index_close: Mapping[str, Decimal | None],
    tri_close: Mapping[str, Decimal],
) -> dict[str, Decimal]:
    return v9._derive_total_return_open_proxy(
        sessions=sessions,
        price_index_open=index_open,
        price_index_close=index_close,
        total_return_close=tri_close,
    )


def _apply_window_factor(window: deque[Decimal | None], factor: Decimal) -> deque[Decimal | None]:
    return deque((None if value is None else value * factor for value in window), maxlen=window.maxlen)


def _rounded_population_std_bp(sum_units: int, sum_squares_units: int, count: int) -> int:
    variance_numerator = count * sum_squares_units - sum_units * sum_units
    if variance_numerator <= 0:
        return 0
    scaled_numerator = variance_numerator * (10_000**2)
    denominator = count * RETURN_SCALE
    floor_value = __import__("math").isqrt(scaled_numerator) // denominator
    midpoint_squared = ((2 * floor_value + 1) * denominator) ** 2
    comparison = 4 * scaled_numerator - midpoint_squared
    if comparison > 0 or (comparison == 0 and floor_value % 2 == 1):
        floor_value += 1
    return floor_value


def _daily_return_units(current: Decimal, previous_adjusted: Decimal) -> int:
    with localcontext() as context:
        context.prec = 40
        value = ((current / previous_adjusted) - Decimal("1")) * Decimal(RETURN_SCALE)
        return int(value.to_integral_value(rounding=ROUND_HALF_EVEN))


def _push_decimal_window(
    window: deque[Decimal | None], total: Decimal, valid_count: int, value: Decimal | None,
) -> tuple[Decimal, int]:
    if len(window) == window.maxlen:
        old = window.popleft()
        if old is not None:
            total -= old
            valid_count -= 1
    window.append(value)
    if value is not None:
        total += value
        valid_count += 1
    return total, valid_count


def _prefix_counts(
    actions: Mapping[int, ActionBundle], session_count: int,
) -> tuple[list[int], list[int], list[int], list[int]]:
    event_prefix = [0] * (session_count + 1)
    rights_prefix = [0] * (session_count + 1)
    conflict_prefix = [0] * (session_count + 1)
    unavailable_prefix = [0] * (session_count + 1)
    for index in range(session_count):
        bundle = actions.get(index)
        event_prefix[index + 1] = event_prefix[index] + (bundle.event_count if bundle else 0)
        rights_prefix[index + 1] = rights_prefix[index] + int(bool(bundle and bundle.rights_unknown))
        conflict_prefix[index + 1] = conflict_prefix[index] + int(bool(bundle and bundle.conflict))
        unavailable_prefix[index + 1] = unavailable_prefix[index] + int(bool(bundle and bundle.factor_unavailable))
    return event_prefix, rights_prefix, conflict_prefix, unavailable_prefix


def _price_close_array(
    rows: Sequence[Mapping[str, str]],
    session_lookup: Mapping[str, int],
    session_count: int,
    parse_counts: Counter[str],
) -> list[Decimal | None]:
    closes: list[Decimal | None] = [None] * session_count
    for row in rows:
        index = session_lookup.get(v9._date_key(str(row.get("日期") or "")))
        if index is None:
            continue
        if closes[index] is not None:
            raise BuildError(f"duplicate_daily_price_close:{row.get('證券代號')}:{row.get('日期')}")
        closes[index] = _decimal(row.get("收盤價"), "daily_prices.close", parse_counts)
    return closes


def _accumulate_breadth_for_symbol(
    closes: Sequence[Decimal | None],
    actions: Mapping[int, ActionBundle],
    conflict_prefix: Sequence[int],
    rights_prefix: Sequence[int],
    unavailable_prefix: Sequence[int],
    above_counts: list[int],
    eligible_counts: list[int],
) -> None:
    window: deque[Decimal | None] = deque(maxlen=60)
    total = Decimal("0")
    valid = 0
    with localcontext() as context:
        context.prec = 40
        for index, close in enumerate(closes):
            action = actions.get(index)
            if action and action.factor is not None and not action.conflict:
                factor = action.factor
                window = _apply_window_factor(window, factor)
                total *= factor
            if len(window) == 60:
                old = window.popleft()
                if old is not None:
                    total -= old
                    valid -= 1
            window.append(close)
            if close is not None:
                total += close
                valid += 1
            no_conflict = conflict_prefix[index + 1] == conflict_prefix[index - 59]
            no_rights_gap = rights_prefix[index + 1] == rights_prefix[index - 59]
            no_factor_gap = unavailable_prefix[index + 1] == unavailable_prefix[index - 59]
            if len(window) == 60 and valid == 60 and no_conflict and no_rights_gap and no_factor_gap:
                eligible_counts[index] += 1
                if close is not None and close * 60 > total:
                    above_counts[index] += 1


def _make_breadth_values(above: Sequence[int], eligible: Sequence[int], sessions: Sequence[str]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for index, day in enumerate(sessions):
        value = None
        if eligible[index] > 0:
            value = v9._integer_bp(Decimal(above[index]) * Decimal("10000") / Decimal(eligible[index]))
        result.append({
            "above_count": above[index],
            "eligible_count": eligible[index],
            "breadth_bp": value,
            "date": v9._iso_day(day),
        })
    return result


def _get_revenue_pair(features: Sequence[tuple[dict[str, Any], dict[str, Any]]], index: int) -> tuple[dict[str, Any], dict[str, Any]]:
    if index < len(features):
        return features[index]
    empty = {"value": None, "period": None, "announced_date": None, "available_date": None, "source_version": None, "quality": "missing"}
    return empty, empty


def _label_for_index(
    index: int,
    sessions: Sequence[str],
    bars: Sequence[tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None, Decimal | None, Decimal | None] | None],
    index_open: Mapping[str, Decimal],
    tri_open: Mapping[str, Decimal],
    action_prefix: Sequence[Decimal],
    event_prefix: Sequence[int],
    rights_prefix: Sequence[int],
    conflict_prefix: Sequence[int],
    unavailable_prefix: Sequence[int],
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "entry_date": None,
        "exit_date": None,
        "label_available_at": None,
        "stock_total_return_bp": None,
        "benchmark_price_return_bp": None,
        "forward_excess_return_bp": None,
        "benchmark_total_return_bp": None,
        "forward_excess_return_total_return_bp": None,
        "stock_action_factor_product_decimal": None,
        "action_event_count_lookback20": 0,
        "action_event_count_holding20": 0,
        "label_status": "label_tail_not_mature",
    }
    lookback_start = max(0, index - 19)
    result["action_event_count_lookback20"] = event_prefix[index + 1] - event_prefix[lookback_start]
    if index + 21 >= len(sessions):
        return result
    entry_index = index + 1
    exit_index = index + 21
    entry_day, exit_day = sessions[entry_index], sessions[exit_index]
    result["entry_date"] = v9._iso_day(entry_day)
    result["exit_date"] = v9._iso_day(exit_day)
    result["action_event_count_holding20"] = event_prefix[exit_index + 1] - event_prefix[entry_index + 1]
    if conflict_prefix[exit_index + 1] - conflict_prefix[entry_index + 1] > 0:
        result["label_status"] = "action_factor_conflict_in_holding_window"
        return result
    if unavailable_prefix[exit_index + 1] - unavailable_prefix[entry_index + 1] > 0:
        result["label_status"] = "action_factor_unavailable_in_holding_window"
        return result
    if rights_prefix[exit_index + 1] - rights_prefix[entry_index + 1] > 0:
        result["label_status"] = "excluded_rights_consideration_unknown_in_holding_window"
        return result
    entry_bar = bars[entry_index]
    exit_bar = bars[exit_index]
    if not entry_bar or not exit_bar or entry_bar[0] is None or exit_bar[0] is None or entry_bar[0] <= 0 or exit_bar[0] <= 0:
        result["label_status"] = "missing_stock_open_endpoint"
        return result
    if entry_day not in index_open or exit_day not in index_open or entry_day not in tri_open or exit_day not in tri_open:
        result["label_status"] = "missing_benchmark_open_endpoint"
        return result
    with localcontext() as context:
        context.prec = 50
        factor = action_prefix[exit_index + 1] / action_prefix[entry_index + 1]
        if factor <= 0:
            result["label_status"] = "invalid_action_factor_product"
            return result
        stock_ratio = exit_bar[0] / (entry_bar[0] * factor)
        price_benchmark_ratio = index_open[exit_day] / index_open[entry_day]
        tri_benchmark_ratio = tri_open[exit_day] / tri_open[entry_day]
        stock_bp = v9._integer_bp((stock_ratio - Decimal("1")) * Decimal("10000"))
        benchmark_price_bp = v9._integer_bp((price_benchmark_ratio - Decimal("1")) * Decimal("10000"))
        price_excess_bp = v9._integer_bp((stock_ratio - price_benchmark_ratio) * Decimal("10000"))
        benchmark_tri_bp = v9._integer_bp((tri_benchmark_ratio - Decimal("1")) * Decimal("10000"))
        tri_excess_bp = v9._integer_bp((stock_ratio - tri_benchmark_ratio) * Decimal("10000"))
    exit_iso = v9._iso_day(exit_day)
    maturity = datetime.combine(date.fromisoformat(exit_iso), time(9, 5), tzinfo=TAIPEI).isoformat(timespec="seconds")
    result.update({
        "label_available_at": maturity,
        "stock_total_return_bp": stock_bp,
        "benchmark_price_return_bp": benchmark_price_bp,
        "forward_excess_return_bp": price_excess_bp,
        "benchmark_total_return_bp": benchmark_tri_bp,
        "forward_excess_return_total_return_bp": tri_excess_bp,
        "stock_action_factor_product_decimal": format(factor, "f"),
        "label_status": "research_candidate_scoped_action_total_return_excess",
    })
    return result


def _compute_symbol_rows(
    *,
    symbol: str,
    raw_rows: Sequence[Mapping[str, str]],
    revenue_rows: Sequence[Mapping[str, str]],
    sessions: Sequence[str],
    session_lookup: Mapping[str, int],
    action_map: Mapping[str, Mapping[int, ActionBundle]],
    breadth: Sequence[Mapping[str, Any]],
    market_context: Mapping[str, Mapping[str, int | None]],
    index_open: Mapping[str, Decimal],
    tri_open: Mapping[str, Decimal],
    parse_counts: Counter[str],
    global_counts: Counter[str],
    coverage_record: dict[str, Any],
    writer: csv.DictWriter[str],
) -> None:
    bars = _rows_to_bars(raw_rows, session_lookup, len(sessions), parse_counts)
    actions = action_map.get(symbol, {})
    event_prefix, rights_prefix, conflict_prefix, unavailable_prefix = _prefix_counts(actions, len(sessions))
    action_prefix: list[Decimal] = [Decimal("1")] * (len(sessions) + 1)
    with localcontext() as context:
        context.prec = 50
        for index in range(len(sessions)):
            prior = action_prefix[index]
            bundle = actions.get(index)
            if bundle and bundle.factor is not None and not bundle.conflict:
                prior *= bundle.factor
            action_prefix[index + 1] = prior

    revenue_features = _build_revenue_features(revenue_rows, sessions, session_lookup)
    close21: deque[Decimal | None] = deque(maxlen=21)
    close60: deque[Decimal | None] = deque(maxlen=60)
    close60_sum = Decimal("0")
    close60_valid = 0
    return_window: deque[int | None] = deque(maxlen=20)
    return_sum = 0
    return_squares = 0
    return_valid = 0
    amount_window: deque[Decimal | None] = deque(maxlen=21)
    amount_sum = Decimal("0")
    amount_valid = 0
    volume_window: deque[Decimal | None] = deque(maxlen=21)
    volume_sum = Decimal("0")
    volume_valid = 0
    prior_close: Decimal | None = None
    first_day = ""
    last_day = ""
    raw_price_rows = 0
    valid_open_rows = 0
    valid_close_rows = 0
    valid_amount_rows = 0
    valid_volume_rows = 0
    revenue_row_count = len(revenue_rows)
    local_counts = Counter()
    with localcontext() as context:
        context.prec = 50
        for index, day in enumerate(sessions):
            bar = bars[index]
            action = actions.get(index)
            if action and action.factor is not None and not action.conflict:
                close21 = _apply_window_factor(close21, action.factor)
                close60 = _apply_window_factor(close60, action.factor)
                close60_sum *= action.factor
            prior_close = close21[-1] if close21 else None
            current_open = bar[0] if bar else None
            current_high = bar[1] if bar else None
            current_low = bar[2] if bar else None
            current_close = bar[3] if bar else None
            current_amount = bar[4] if bar else None
            current_volume = bar[5] if bar else None
            if bar is not None:
                raw_price_rows += 1
                first_day = first_day or v9._iso_day(day)
                last_day = v9._iso_day(day)
                valid_open_rows += int(current_open is not None)
                valid_close_rows += int(current_close is not None)
                valid_amount_rows += int(current_amount is not None)
                valid_volume_rows += int(current_volume is not None)

            daily_return: int | None = None
            if (
                current_close is not None and current_close > 0
                and prior_close is not None and prior_close > 0
                and not (action and (action.conflict or action.factor_unavailable))
            ):
                daily_return = _daily_return_units(current_close, prior_close)
            if len(return_window) == 20:
                old_return = return_window.popleft()
                if old_return is not None:
                    return_sum -= old_return
                    return_squares -= old_return * old_return
                    return_valid -= 1
            return_window.append(daily_return)
            if daily_return is not None:
                return_sum += daily_return
                return_squares += daily_return * daily_return
                return_valid += 1

            if len(close21) == 21:
                close21.popleft()
            close21.append(current_close)
            if len(close60) == 60:
                old_close = close60.popleft()
                if old_close is not None:
                    close60_sum -= old_close
                    close60_valid -= 1
            close60.append(current_close)
            if current_close is not None:
                close60_sum += current_close
                close60_valid += 1

            amount_sum, amount_valid = _push_decimal_window(amount_window, amount_sum, amount_valid, current_amount)
            volume_sum, volume_valid = _push_decimal_window(volume_window, volume_sum, volume_valid, current_volume)

            # 價量技術特徵使用整數／Decimal；原始缺值保持空值。
            momentum = None
            volatility = None
            price_status = "missing_history"
            if index >= 20 and len(close21) == 21:
                if any(value is None or value <= 0 for value in close21):
                    price_status = "missing_price_window"
                elif conflict_prefix[index + 1] - conflict_prefix[index - 20 + 1] > 0:
                    price_status = "action_factor_conflict_in_lookback"
                elif unavailable_prefix[index + 1] - unavailable_prefix[index - 20 + 1] > 0:
                    price_status = "action_factor_unavailable_in_lookback"
                elif rights_prefix[index + 1] - rights_prefix[index - 20 + 1] > 0:
                    price_status = "degraded_rights_consideration_unknown_in_lookback"
                else:
                    start_close = close21[0]
                    end_close = close21[-1]
                    if start_close is not None and end_close is not None:
                        momentum = v9._integer_bp((end_close / start_close - Decimal("1")) * Decimal("10000"))
                    if len(return_window) == 20 and return_valid == 20:
                        volatility = _rounded_population_std_bp(return_sum, return_squares, 20)
                    price_status = "candidate_adjusted_for_captured_result_tables" if momentum is not None and volatility is not None else "missing_return_window"

            amount_change = None
            amount_average = None
            volume_change = None
            volume_average = None
            volume_status = "missing_history"
            if index >= 20 and len(amount_window) == 21 and current_amount is not None:
                prior_amount_sum = amount_sum - current_amount
                prior_amount_count = amount_valid - 1
                if prior_amount_count == 20 and prior_amount_sum > 0:
                    avg = prior_amount_sum / Decimal(20)
                    amount_change = v9._integer_bp((current_amount / avg - Decimal("1")) * Decimal("10000"))
                    amount_average = int(avg.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                    volume_status = "research_candidate_traded_value"
            if index >= 20 and len(volume_window) == 21 and current_volume is not None:
                prior_volume_sum = volume_sum - current_volume
                prior_volume_count = volume_valid - 1
                if prior_volume_count == 20 and prior_volume_sum > 0:
                    avg_volume = prior_volume_sum / Decimal(20)
                    volume_change = v9._integer_bp((current_volume / avg_volume - Decimal("1")) * Decimal("10000"))
                    volume_average = int(avg_volume.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                    volume_status = "research_candidate_share_volume"

            if bar is not None and index >= 60:
                day_iso = v9._iso_day(day)
                day_breadth = breadth[index]
                market_features = market_context[day]
                revenue_announcement, revenue_strict = _get_revenue_pair(revenue_features, index)
                label = _label_for_index(
                    index, sessions, bars, index_open, tri_open, action_prefix,
                    event_prefix, rights_prefix, conflict_prefix, unavailable_prefix,
                )
                base_features = {
                    "momentum20_adjusted_close_bp": momentum,
                    "volatility20_adjusted_close_bp": volatility,
                    "volume_change20_bp": volume_change,
                    "turnover_amount_change20_bp": amount_change,
                    "market_breadth_60ma_bp": day_breadth["breadth_bp"],
                    "taiex_price_return20_bp": market_features["taiex_price_return20_bp"],
                    "taiex_realized_volatility20_bp": market_features["taiex_realized_volatility20_bp"],
                    "taiex_price_return60_bp": market_features["taiex_price_return60_bp"],
                    "volume_average20_shares": volume_average,
                    "turnover_amount_average20_twd": amount_average,
                }
                base_complete = all(value is not None for value in base_features.values())
                total_return_label = label["forward_excess_return_total_return_bp"]
                announcement_value = revenue_announcement["value"]
                strict_value = revenue_strict["value"]
                candidate_base = total_return_label is not None and base_complete
                row: dict[str, Any] = {
                    "sample_id": f"observed-{symbol}-{day_iso}",
                    "decision_date": day_iso,
                    "decision_at": f"{day_iso}T15:00:00+08:00",
                    "symbol": symbol,
                    "universe_id": "local_observed_symbol_population",
                    **base_features,
                    "market_breadth_above_60ma_count": day_breadth["above_count"],
                    "market_breadth_eligible_count": day_breadth["eligible_count"],
                    "market_breadth_scope": "all_symbols_observed_in_local_daily_prices",
                    "price_feature_status": price_status,
                    "volume_feature_status": volume_status,
                    "monthly_revenue_period": revenue_announcement["period"],
                    "monthly_revenue_announced_date": revenue_announcement["announced_date"],
                    "monthly_revenue_available_date": revenue_announcement["available_date"],
                    "monthly_revenue_source_version": revenue_announcement["source_version"],
                    "monthly_revenue_quality": revenue_announcement["quality"],
                    "monthly_revenue_yoy_bp_announcement_date_proxy": announcement_value,
                    "monthly_revenue_strict_period": revenue_strict["period"],
                    "monthly_revenue_strict_announced_date": revenue_strict["announced_date"],
                    "monthly_revenue_strict_available_date": revenue_strict["available_date"],
                    "monthly_revenue_strict_source_version": revenue_strict["source_version"],
                    "monthly_revenue_strict_quality": revenue_strict["quality"],
                    "monthly_revenue_yoy_bp": strict_value,
                    **label,
                    "benchmark_id": "TAIEX",
                    "benchmark_basis": "price_index_open_for_forward_excess_return_bp",
                    "benchmark_total_return_id": "TAIEX total-return index",
                    "benchmark_total_return_basis": "derived_total_return_index_open_proxy",
                    "cost_policy_status": "not_available_gross_only",
                    "execution_feasibility_status": "unknown_not_collected",
                    "candidate_for_price_volume_market_context_arena": candidate_base,
                    "candidate_for_revenue_market_context_arena": candidate_base and announcement_value is not None,
                    "candidate_for_revenue_strict_market_context_arena": candidate_base and strict_value is not None,
                }
                writer.writerow({key: _csv_value(row.get(key)) for key in FIELDS})
                global_counts["sample_rows"] += 1
                global_counts[f"label_status:{label['label_status']}"] += 1
                if candidate_base:
                    global_counts["candidate_price_volume_market_context_rows"] += 1
                if row["candidate_for_revenue_market_context_arena"]:
                    global_counts["candidate_revenue_market_context_rows"] += 1
                if row["candidate_for_revenue_strict_market_context_arena"]:
                    global_counts["candidate_revenue_strict_market_context_rows"] += 1
                for feature in FEATURE_IDS:
                    if row.get(feature) is None:
                        global_counts[f"missing_feature:{feature}"] += 1
                local_counts["sample_rows"] += 1
                local_counts[f"label_status:{label['label_status']}"] += 1
                local_counts["candidate_rows"] += int(candidate_base)
                local_counts["revenue_rows"] += int(row["candidate_for_revenue_market_context_arena"])
                local_counts["strict_revenue_rows"] += int(row["candidate_for_revenue_strict_market_context_arena"])

    coverage_record.update({
        "symbol": symbol,
        "daily_price_rows": raw_price_rows,
        "first_observed_date": first_day,
        "last_observed_date": last_day,
        "valid_open_rows": valid_open_rows,
        "valid_close_rows": valid_close_rows,
        "valid_amount_rows": valid_amount_rows,
        "valid_volume_rows": valid_volume_rows,
        "action_event_rows": sum(bundle.event_count for bundle in actions.values()),
        "action_event_days": len(actions),
        "rights_unknown_days": sum(bundle.rights_unknown for bundle in actions.values()),
        "action_conflict_days": sum(bundle.conflict for bundle in actions.values()),
        "factor_unavailable_days": sum(bundle.factor_unavailable for bundle in actions.values()),
        "monthly_revenue_rows": revenue_row_count,
        "sample_rows": local_counts["sample_rows"],
        "candidate_rows": local_counts["candidate_rows"],
        "revenue_candidate_rows": local_counts["revenue_rows"],
        "strict_revenue_candidate_rows": local_counts["strict_revenue_rows"],
        "label_status_counts_json": json.dumps(
            {key.split(":", 1)[1]: value for key, value in local_counts.items() if key.startswith("label_status:")},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ),
    })


def _csv_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _write_gzip_csv(path: Path, rows: Iterable[Mapping[str, Any]], fields: Sequence[str], *, compresslevel: int = 1) -> int:
    count = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=compresslevel) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: _csv_value(row.get(key)) for key in fields})
            count += 1
    return count


def _write_action_sidecar(path: Path, records_by_key: Mapping[tuple[str, str], Sequence[ActionRecord]]) -> int:
    fields = (
        "symbol", "effective_date", "event_type", "adjustment_factor",
        "factor_status",
        "rights_consideration_unknown", "venue", "source_name", "source_event_id",
        "source_version", "available_at", "pre_event_price", "official_reference_price",
        "action_label", "raw_fields_json",
    )
    count = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=1) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for key in sorted(records_by_key):
            for record in records_by_key[key]:
                writer.writerow({
                    "symbol": record.symbol,
                    "effective_date": record.event_date,
                    "event_type": record.event_type,
                    "adjustment_factor": format(record.factor, "f") if record.factor is not None else "",
                    "factor_status": record.factor_status,
                    "rights_consideration_unknown": _csv_value(record.rights_unknown),
                    "venue": record.venue,
                    "source_name": record.source_name,
                    "source_event_id": record.source_event_id,
                    "source_version": record.source_version,
                    "available_at": record.available_at,
                    "pre_event_price": record.pre_price,
                    "official_reference_price": record.reference_price,
                    "action_label": record.action_label,
                    "raw_fields_json": record.raw_fields_json,
                })
                count += 1
    return count


def _read_source_quality_report(archive: ZipFile) -> str:
    try:
        return archive.read("quality_report.md").decode("utf-8-sig")
    except KeyError:
        return ""


def _build(
    output_dir: Path,
    staging_root: Path,
    v2_zip: Path,
    t86_zip: Path,
    tpex_exright_zip: Path,
    tpex_reduction_zip: Path,
    tri_dir: Path,
    twse_action_refresh_dir: Path | None = None,
    action_coverage_manifest_path: Path | None = None,
    release_version: str | None = None,
) -> dict[str, Any]:
    if (twse_action_refresh_dir is None) != (action_coverage_manifest_path is None):
        raise BuildError("twse_refresh_and_coverage_manifest_must_be_provided_together")
    matrix_version = release_version or ("v11" if twse_action_refresh_dir is not None else "v10")
    if not re.fullmatch(r"v[1-9][0-9]*", matrix_version):
        raise BuildError("matrix_version_invalid")
    if twse_action_refresh_dir is not None and matrix_version == "v10":
        raise BuildError("refresh_build_requires_new_matrix_version")
    if twse_action_refresh_dir is not None and output_dir == DEFAULT_OUTPUT:
        output_dir = ROOT / f"output/ml_arena_observed_population_20261108_{matrix_version}"
    if twse_action_refresh_dir is not None and staging_root == DEFAULT_STAGING_ROOT:
        staging_root = ROOT / f"output/.staging/arena_observed_population_{matrix_version}"
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise BuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise BuildError("output_exists_create_only")
    coverage_manifest: dict[str, Any] | None = None
    expected_refresh_responses: dict[str, Mapping[str, Any]] = {}
    ambiguous_action_keys: set[tuple[str, str, str]] = set()
    if twse_action_refresh_dir is not None and action_coverage_manifest_path is not None:
        coverage_manifest, expected_refresh_responses, ambiguous_action_keys = _load_action_coverage_manifest(
            action_coverage_manifest_path
        )
    staging_root = staging_root if staging_root.is_absolute() else ROOT / staging_root
    staging_root = Path(os.path.abspath(os.fspath(staging_root)))
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_root.mkdir(parents=True, exist_ok=True)
    if staging_root.resolve().drive != output_dir.parent.resolve().drive:
        raise BuildError("staging_and_destination_must_share_volume_for_atomic_publish")
    staging = Path(tempfile.mkdtemp(prefix=f"arena-observed-{matrix_version}-", dir=staging_root))

    input_hashes = {
        "observed_population_v2_zip_sha256": _check_zip(v2_zip, v2_zip.with_suffix(v2_zip.suffix + ".sha256")),
        "t86_zip_sha256": _check_zip(t86_zip, t86_zip.with_suffix(t86_zip.suffix + ".sha256")),
        "tpex_exright_zip_sha256": _check_zip(tpex_exright_zip, tpex_exright_zip.with_suffix(tpex_exright_zip.suffix + ".sha256")),
        "tpex_reduction_zip_sha256": _check_zip(tpex_reduction_zip, tpex_reduction_zip.with_suffix(tpex_reduction_zip.suffix + ".sha256")),
    }
    if twse_action_refresh_dir is not None and action_coverage_manifest_path is not None:
        input_hashes.update({
            "twse_action_refresh_twt49u_sha256": _sha256(twse_action_refresh_dir / "twt49u_2026.json"),
            "twse_action_refresh_twtauu_sha256": _sha256(twse_action_refresh_dir / "twtauu_2026.json"),
            "action_coverage_manifest_sha256": _sha256(action_coverage_manifest_path),
        })
        tpex_coverage = {
            str(row.get("source_id")): row
            for row in coverage_manifest.get("tpex_sources", [])
            if isinstance(row, Mapping)
        }
        if (
            tpex_coverage.get("tpex.official.exDailyQ", {}).get("package_sha256")
            != input_hashes["tpex_exright_zip_sha256"]
            or tpex_coverage.get("tpex.official.revivt", {}).get("package_sha256")
            != input_hashes["tpex_reduction_zip_sha256"]
        ):
            raise BuildError("action_coverage_manifest_tpex_package_hash_mismatch")

    with ZipFile(v2_zip) as source_archive, ZipFile(tpex_exright_zip) as tpex_exright_archive, ZipFile(tpex_reduction_zip) as tpex_reduction_archive:
        observed_symbols, population_metadata = _load_observed_symbols(source_archive)
        sessions, index_open, index_close, index_ohlc = _load_taiex_from_bundle(source_archive)
        context = _build_market_context(sessions, index_close)
        tri_close, tri_metadata = v9._load_total_return_source(tri_dir)
        tri_open = _build_total_return_open_proxy(sessions, index_open, index_close, tri_close)
        action_maps, action_records, action_summary = _load_actions(
            source_archive,
            observed_symbols,
            tpex_exright_archive,
            tpex_reduction_archive,
            sessions,
            twse_action_refresh_dir=twse_action_refresh_dir,
            expected_refresh_responses=expected_refresh_responses,
            ambiguous_action_keys=ambiguous_action_keys,
        )
        source_report_text = _read_source_quality_report(source_archive)

        session_lookup = {day: index for index, day in enumerate(sessions)}
        above_counts = [0] * len(sessions)
        eligible_counts = [0] * len(sessions)
        symbol_count = 0
        input_price_rows = 0
        parse_counts: Counter[str] = Counter()
        print(f"arena_{matrix_version}_breadth_pass_started", flush=True)
        for symbol, rows in _iterate_price_groups(source_archive):
            if symbol not in observed_symbols:
                raise BuildError(f"daily_price_symbol_not_in_population:{symbol}")
            symbol_count += 1
            input_price_rows += len(rows)
            closes = _price_close_array(rows, session_lookup, len(sessions), parse_counts)
            actions = action_maps.get(symbol, {})
            _, rights_prefix, conflict_prefix, unavailable_prefix = _prefix_counts(actions, len(sessions))
            _accumulate_breadth_for_symbol(
                closes, actions, conflict_prefix, rights_prefix, unavailable_prefix,
                above_counts, eligible_counts,
            )
            if symbol_count % 250 == 0:
                print(f"arena_{matrix_version}_breadth_symbols={symbol_count}", flush=True)
        if symbol_count != len(observed_symbols):
            raise BuildError(f"daily_price_symbol_count_mismatch:{symbol_count}:{len(observed_symbols)}")

        breadth = _make_breadth_values(above_counts, eligible_counts, sessions)
        breadth_path = staging / "market_breadth_60ma_daily.csv.gz"
        _write_gzip_csv(
            breadth_path,
            breadth,
            ("date", "above_count", "eligible_count", "breadth_bp"),
        )

        panel_path = staging / "arena_dataset.csv.gz"
        global_counts: Counter[str] = Counter()
        coverage_rows: list[dict[str, Any]] = []
        revenue_groups = iter(_iter_revenue_groups(source_archive))
        current_revenue = next(revenue_groups, None)
        print(f"arena_{matrix_version}_matrix_pass_started", flush=True)
        with gzip.open(panel_path, "wt", encoding="utf-8", newline="", compresslevel=1) as stream:
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n", extrasaction="ignore")
            writer.writeheader()
            second_symbol_count = 0
            second_price_rows = 0
            for symbol, rows in _iterate_price_groups(source_archive):
                second_symbol_count += 1
                second_price_rows += len(rows)
                while current_revenue is not None and current_revenue[0] < symbol:
                    current_revenue = next(revenue_groups, None)
                revenue_rows: list[dict[str, str]] = []
                if current_revenue is not None and current_revenue[0] == symbol:
                    revenue_rows = current_revenue[1]
                    current_revenue = next(revenue_groups, None)
                coverage_record: dict[str, Any] = {
                    "symbol": symbol,
                    "raw_source_key_rows": population_metadata[symbol]["daily_price_rows"],
                    "first_source_date": population_metadata[symbol]["first_observed_date"],
                    "last_source_date": population_metadata[symbol]["last_observed_date"],
                }
                _compute_symbol_rows(
                    symbol=symbol,
                    raw_rows=rows,
                    revenue_rows=revenue_rows,
                    sessions=sessions,
                    session_lookup=session_lookup,
                    action_map=action_maps,
                    breadth=breadth,
                    market_context=context,
                    index_open=index_open,
                    tri_open=tri_open,
                    parse_counts=parse_counts,
                    global_counts=global_counts,
                    coverage_record=coverage_record,
                    writer=writer,
                )
                coverage_rows.append(coverage_record)
                if second_symbol_count % 100 == 0:
                    print(f"arena_{matrix_version}_matrix_symbols={second_symbol_count};rows={global_counts['sample_rows']}", flush=True)
            if second_symbol_count != symbol_count or second_price_rows != input_price_rows:
                raise BuildError("daily_price_second_pass_count_mismatch")

    action_sidecar = staging / "corporate_action_factors_all_sources.csv.gz"
    grouped_records: dict[tuple[str, str], list[ActionRecord]] = defaultdict(list)
    for record in action_records:
        grouped_records[(record.symbol, record.event_date)].append(record)
    action_sidecar_rows = _write_action_sidecar(action_sidecar, grouped_records)

    coverage_path = staging / "symbol_data_coverage.csv.gz"
    coverage_fields = (
        "symbol", "raw_source_key_rows", "first_source_date", "last_source_date",
        "daily_price_rows", "first_observed_date", "last_observed_date",
        "valid_open_rows", "valid_close_rows", "valid_amount_rows", "valid_volume_rows",
        "action_event_rows", "action_event_days", "rights_unknown_days", "action_conflict_days",
        "factor_unavailable_days",
        "monthly_revenue_rows", "sample_rows", "candidate_rows", "revenue_candidate_rows",
        "strict_revenue_candidate_rows", "label_status_counts_json",
    )
    coverage_rows_count = _write_gzip_csv(coverage_path, coverage_rows, coverage_fields)

    data_rows = int(global_counts["sample_rows"])
    base_candidates = int(global_counts["candidate_price_volume_market_context_rows"])
    revenue_candidates = int(global_counts["candidate_revenue_market_context_rows"])
    strict_revenue_candidates = int(global_counts["candidate_revenue_strict_market_context_rows"])
    feature_missing = {
        key.split(":", 1)[1]: value
        for key, value in global_counts.items()
        if key.startswith("missing_feature:")
    }
    label_statuses = {
        key.split(":", 1)[1]: value
        for key, value in global_counts.items()
        if key.startswith("label_status:")
    }
    coverage_manifest_output: Path | None = None
    if action_coverage_manifest_path is not None:
        coverage_manifest_output = staging / "corporate_action_coverage_manifest.json"
        coverage_manifest_output.write_bytes(action_coverage_manifest_path.read_bytes())
    artifact_hashes = {
        path.name: {"size_bytes": path.stat().st_size, "sha256": _sha256(path)}
        for path in (
            panel_path,
            breadth_path,
            coverage_path,
            action_sidecar,
            *([coverage_manifest_output] if coverage_manifest_output is not None else []),
        )
    }
    manifest = {
        "schema_version": f"baldr.arena.observed_population_matrix.{matrix_version}",
        "build_status": "complete",
        "qualification": {
            "candidate_only": True,
            "population_definition": "symbols observed at least once in local daily_prices",
            "historical_tradable_universe": False,
            "corporate_action_scope_complete": False,
            "action_scope_limited_candidate": True,
            "formal_database_writes": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "costs_and_execution_limits_included": False,
        },
        "input_hashes": input_hashes,
        "benchmark_total_return_source": tri_metadata,
        "population": {
            "symbol_count": len(observed_symbols),
            "daily_price_row_count": input_price_rows,
            "first_session": v9._iso_day(sessions[0]),
            "last_session": v9._iso_day(sessions[-1]),
            "taiex_session_count": len(sessions),
        },
        "feature_ids": list(FEATURE_IDS),
        "feature_id_sets": {
            "price_volume_market_context": list(FEATURE_IDS[:10]),
            "revenue_announcement_date_proxy": list(FEATURE_IDS[:10]) + [FEATURE_IDS[10]],
            "revenue_strict_available_date": list(FEATURE_IDS[:10]) + [FEATURE_IDS[11]],
        },
        "feature_definitions": {
            "momentum20_adjusted_close_bp": "T 日收盤 / T-20 日收盤 - 1；近 20 日公司行動參考價因子轉至 T 日價格基準。",
            "volatility20_adjusted_close_bp": "近 20 個因子調整日收盤報酬母體標準差，輸出整數 bp。",
            "volume_change20_bp": "T 日成交股數相對前 20 個交易日平均成交股數變化。",
            "turnover_amount_change20_bp": "T 日成交金額相對前 20 個交易日平均成交金額變化。",
            "market_breadth_60ma_bp": "本機 observed 代號中，連續 60 個交易日有效調整收盤高於 60MA 的比例。",
            "monthly_revenue_yoy_bp_announcement_date_proxy": "最新 observed 月營收年增率；公告日嚴格早於決策日。",
            "monthly_revenue_yoy_bp": "最新 observed 月營收年增率；公告日早於決策日且 available_date 不晚於 15:00 決策截點。",
        },
        "label_contract": {
            "entry": "T+1 TAIEX session open",
            "exit": "T+21 TAIEX session open",
            "horizon_sessions": 20,
            "primary_target": "forward_excess_return_total_return_bp",
            "primary_benchmark": "TAIEX total-return-index open proxy derived from official daily close and same-day TAIEX OHLC",
            "alternative_target": "forward_excess_return_bp",
            "stock_action_factor_formula": "official_reference_price / pre-event close",
            "label_available_at": "T+21 09:05:00+08:00",
            "gross_only": True,
            "unresolved_rights_events": "label remains missing when a rights-consideration event falls in the holding window",
        },
        "action_sources": {
            **action_summary,
            "coverage_start": coverage_manifest.get("coverage_start") if coverage_manifest else None,
            "coverage_through": coverage_manifest.get("coverage_through") if coverage_manifest else None,
            "coverage_manifest_sha256": input_hashes.get("action_coverage_manifest_sha256"),
            "ambiguous_action_keys": coverage_manifest.get("ambiguous_action_keys", []) if coverage_manifest else [],
            "event_scope": [
                "TWSE ex-right/dividend result factors",
                "TWSE capital-reduction resumption result factors",
                "TPEx ex-right/dividend result references",
                "TPEx capital-reduction resumption references",
            ],
            "not_included": ["share split/reverse split and face-value change tables", "net trading costs", "historical execution restrictions"],
            "absence_semantics": "No event rows mean no matching row was captured in the listed result tables; missing factors are retained as unresolved and invalidate affected windows. This does not cover unlisted corporate-action types or establish complete historical issuer/action coverage.",
        },
        "counts": {
            "sample_rows": data_rows,
            "candidate_price_volume_market_context_rows": base_candidates,
            "candidate_revenue_market_context_rows": revenue_candidates,
            "candidate_revenue_strict_market_context_rows": strict_revenue_candidates,
            "label_status_counts": label_statuses,
            "feature_missing_counts": feature_missing,
            "symbol_coverage_rows": coverage_rows_count,
            "corporate_action_sidecar_rows": action_sidecar_rows,
            "source_parse_missing_counts": dict(parse_counts),
        },
        "artifacts": artifact_hashes,
        "created_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    (staging / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    quality_lines = [
        f"# Arena 全體本機 observed-symbol 特徵／標籤候選 {matrix_version} 品質報告",
        "",
        f"- 母體：{len(observed_symbols):,} 個本機 `daily_prices` 曾出現代號；這不是歷史可交易名錄。",
        f"- 原始日線：{input_price_rows:,} 列；TAIEX {len(sessions):,} 日，{v9._iso_day(sessions[0])}–{v9._iso_day(sessions[-1])}。",
        f"- 輸出樣本列：{data_rows:,}；總報酬指數開盤代理價量／市場特徵候選：{base_candidates:,}。",
        f"- 加公告日月營收候選：{revenue_candidates:,}；加 available_date 嚴格月營收候選：{strict_revenue_candidates:,}。",
        f"- 已取得公司行動標準化事件列：{action_sidecar_rows:,}；未取得因子事件：{action_summary.get('factor_unavailable_event_rows', 0):,}。",
        "- 個股調整只涵蓋 manifest 列出的結果表；未收集的事件類型仍是整體標籤缺口。",
        "- 所有缺值保留空欄；未訓練、未上傳、未寫正式資料庫。",
        "",
        "## 標籤狀態",
        "",
    ]
    quality_lines.extend(f"- `{key}`：{value:,}" for key, value in sorted(label_statuses.items()))
    quality_lines.extend(["", "## 特徵缺值列數", ""])
    quality_lines.extend(f"- `{key}`：{value:,}" for key, value in sorted(feature_missing.items()))
    quality_lines.extend([
        "",
        "## 公司行動來源限制",
        "",
        "- 除權息與減資因子只使用 TWSE/TPEx 捕獲的結果表；有償認股對價未明的持有期間不產生標籤。",
        "- 股票分割／反分割與面額變更資料未納入；本包的 total-return 標籤只屬於已捕獲事件來源範圍的候選，不代表公司行動已全覆蓋。",
        "- T86 在本包只以原始 sidecar 封存，未 join 成逐股 T86 特徵欄。",
        "- 候選包含原始來源包、T86、TPEx 除權息與減資原件，方便離線重算。",
        "",
        "## 輸入來源包品質摘要",
        "",
        source_report_text.strip(),
    ])
    if coverage_manifest is not None:
        quality_lines.insert(
            7,
            f"- TWSE 結果表日期範圍：{coverage_manifest['coverage_start']}–{coverage_manifest['coverage_through']}；歧義公司行動鍵：{len(ambiguous_action_keys):,}。",
        )
    (staging / "quality_report.md").write_text("\n".join(quality_lines) + "\n", encoding="utf-8", newline="\n")

    readme = """# Baldr Arena observed-symbol v10 離線資料包

本包把本機日線曾觀測到的代號擴成逐日特徵／標籤候選矩陣，並保留原始來源子包。`arena_dataset.csv.gz` 可用 pandas 分塊讀取：

```python
import pandas as pd
for chunk in pd.read_csv("arena_dataset.csv.gz", chunksize=250_000):
    train = chunk[
        chunk["candidate_for_price_volume_market_context_arena"]
        & chunk["forward_excess_return_total_return_bp"].notna()
    ]
```

主要特徵欄位在 `manifest.json` 的 `feature_id_sets`。月營收公告日代理與 `available_date` 嚴格口徑分開；模型輸入請選一組，不要把 `label_available_at`、目標欄或候選旗標作特徵。空欄保持 missing，禁止補 0。

主標籤 `forward_excess_return_total_return_bp` 使用 T+1 至 T+21 開盤、20 個 TAIEX 交易日持有窗，以 TAIEX 總報酬指數開盤代理作基準。`label_available_at` 可直接供時間切分使用。另一欄 `forward_excess_return_bp` 使用價格指數基準作對照。兩者均為 gross 候選，不含成本、滑價、停牌／漲跌停成交可行性。

代號集合表示「本機日線曾出現」，不是歷史可交易名單。公司行動調整只使用 manifest 列出的結果表；缺因子或權利現金對價未明的受影響窗口留空。股票分割／反分割與面額變更尚未納入，因此這是作用範圍受限的研究候選，未涵蓋事件仍是標籤缺口。T86 在這版只封存原件，尚未 join 成逐股特徵。其他缺值保留在逐列狀態與 `symbol_data_coverage.csv.gz`。

本次只整備資料，沒有訓練模型或上傳 Colab。`observed_population_inputs_v2.zip`、T86 與 TPEx 行動資料包保留原始輸入，適合之後在 Colab 離線比較。
"""
    readme = readme.replace("v10", matrix_version)
    (staging / "README_COLAB_DATA.md").write_text(readme, encoding="utf-8", newline="\n")

    archive_path = staging / f"arena_observed_population_{matrix_version}_colab.zip"
    with ZipFile(archive_path, "w", ZIP_STORED) as output_archive:
        for name in (
            "arena_dataset.csv.gz", "market_breadth_60ma_daily.csv.gz",
            "symbol_data_coverage.csv.gz", "corporate_action_factors_all_sources.csv.gz",
            "manifest.json", "quality_report.md", "README_COLAB_DATA.md",
        ):
            output_archive.write(staging / name, arcname=name)
        if coverage_manifest_output is not None:
            output_archive.write(coverage_manifest_output, arcname="corporate_action_coverage_manifest.json")
        if twse_action_refresh_dir is not None:
            output_archive.write(twse_action_refresh_dir / "twt49u_2026.json", arcname="raw/twse_action_refresh_2026/twt49u_2026.json")
            output_archive.write(twse_action_refresh_dir / "twtauu_2026.json", arcname="raw/twse_action_refresh_2026/twtauu_2026.json")
        output_archive.write(v2_zip, arcname="raw/observed_population_inputs_v2.zip")
        output_archive.write(t86_zip, arcname="raw/observed_population_t86_candidates.zip")
        output_archive.write(tpex_exright_zip, arcname="raw/tpex_exright_history_candidates.zip")
        output_archive.write(tpex_reduction_zip, arcname="raw/tpex_capital_reduction_history_candidates.zip")
        for name in ("taiex_total_return_index_close.csv", "twse_mfi94u_monthly_responses.jsonl", "collection_report.json"):
            output_archive.write(tri_dir / name, arcname="benchmark/" + name)
    with ZipFile(archive_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise BuildError(f"output_zip_crc_failure:{bad_member}")
        member_count = len(archive.namelist())
    archive_hash = _sha256(archive_path)
    (staging / (archive_path.name + ".sha256")).write_text(f"{archive_hash}  {archive_path.name}\n", encoding="ascii", newline="\n")
    report = {
        "status": "complete",
        "archive_sha256": archive_hash,
        "archive_size_bytes": archive_path.stat().st_size,
        "archive_member_count": member_count,
        "sample_rows": data_rows,
        "symbol_count": len(observed_symbols),
        "candidate_rows": base_candidates,
        "output_directory": str(output_dir),
        "input_hashes": input_hashes,
    }
    (staging / "capture_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    try:
        staging.rename(output_dir)
    except FileExistsError as exc:
        raise BuildError("output_exists_create_only") from exc
    print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    parser.add_argument("--v2-zip", type=Path, default=V2_ZIP)
    parser.add_argument("--t86-zip", type=Path, default=T86_ZIP)
    parser.add_argument("--tpex-exright-zip", type=Path, default=TPEX_EXRIGHT_ZIP)
    parser.add_argument("--tpex-reduction-zip", type=Path, default=TPEX_REDUCTION_ZIP)
    parser.add_argument("--tri-dir", type=Path, default=TRI_DIR)
    parser.add_argument("--twse-action-refresh-dir", type=Path)
    parser.add_argument("--action-coverage-manifest", type=Path)
    parser.add_argument("--matrix-version")
    args = parser.parse_args()
    try:
        _build(
            args.output,
            args.staging_root,
            args.v2_zip,
            args.t86_zip,
            args.tpex_exright_zip,
            args.tpex_reduction_zip,
            args.tri_dir,
            args.twse_action_refresh_dir,
            args.action_coverage_manifest,
            args.matrix_version,
        )
    except Exception as exc:
        print(f"arena_build_failed:{type(exc).__name__}:{exc}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
