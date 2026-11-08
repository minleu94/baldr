"""建立已解析六個官方 TWSE 面額／分割標籤的 Top-150 研究候選包。"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, time, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
V3_ARCHIVE = ROOT / "output/ml_arena_liquid150_action_gap_safe_20261108_v3/arena_liquid150_full_candidate_matrix_v3.zip"
PARENT_V2_ARCHIVE = ROOT / "output/ml_arena_liquid150_full_feature_bundle_20261108_v2/arena_liquid150_full_candidate_matrix_v2.zip"
PRICE_INPUT_ARCHIVE = ROOT / "output/ml_arena_observed_population_inputs_20261108_v2/arena_observed_population_inputs.zip"
EXISTING_FACTOR_FILE = ROOT / "output/ml_arena_observed_population_20261108_v12/corporate_action_factors_all_sources.csv.gz"
DEFAULT_OUTPUT_DIR = ROOT / "output/ml_arena_liquid150_action_resolved_20261108_v4"

MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
V3_AUDIT_MEMBER = "target_audit/twse_action_gap_target_audit_v1.csv.gz"
ACTION_SOURCE_ARCHIVE_MEMBER = "action_event_sources/twse_action_type_reference_candidates_v2.zip"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
PRICE_INPUT_MEMBER = "daily_prices_raw.csv.gz"
EXISTING_FACTOR_MEMBER = "corporate_action_factors_all_sources.csv.gz"
RESOLUTION_MEMBER = "target_audit/action_factor_resolutions_v1.csv"
RECOMPUTE_AUDIT_MEMBER = "target_audit/action_target_recompute_audit_v1.csv.gz"

TARGET_FIELDS = (
    "stock_total_return_bp",
    "benchmark_price_return_bp",
    "forward_excess_return_bp",
    "benchmark_total_return_bp",
    "forward_excess_return_total_return_bp",
    "stock_action_factor_product_decimal",
    "scoped_action_candidate_target_bp",
    "label_available_at",
    "label_status",
    "scoped_action_candidate_label_available_at",
    "scoped_action_candidate_label_status",
    "twse_action_gap_target_status",
    "twse_action_gap_events_json",
)
CORE_FEATURES = (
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
)

# 由官方 TWTB8U 公式與該列官方前收／恢復參考價推得價格尺度；0050 採公告明載 4:1。
RESOLVED_EVENTS: dict[tuple[str, str], dict[str, str]] = {
    ("0050", "2025-06-18"): {
        "price_scale_factor_decimal": "0.25",
        "exact_share_unit_ratio": "4:1",
        "factor_resolution_basis": "TWSE TWTCAU + official 0050 split notice states new units / old units = 4:1",
        "source_url": "https://www.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20250617&fund=0050&seq=1&type=other",
        "formula_url": "https://www.twse.com.tw/zh/announcement/split/twtcau.html",
        "factor_notice_available_at": "2025-06-17T11:35:21+08:00",
        "factor_notice_time_status": "official_notice_timestamp_observed",
    },
    ("2327", "2025-08-25"): {
        "price_scale_factor_decimal": "0.25",
        "exact_share_unit_ratio": "4:1",
        "factor_resolution_basis": "TWSE TWTB8U reported resumption-reference / prior-close ratio; inverse share-conversion ratio follows official TWTB7U/TWTB8U formulas",
        "source_url": "https://www.twse.com.tw/zh/announcement/change/twtb8u.html",
        "formula_url": "https://www.twse.com.tw/zh/announcement/change/twtb7u.html",
        "factor_notice_available_at": "",
        "factor_notice_time_status": "event_date_only_no_historical_publication_clock_in_capture",
    },
    ("4763", "2025-06-30"): {
        "price_scale_factor_decimal": "0.1",
        "exact_share_unit_ratio": "10:1",
        "factor_resolution_basis": "TWSE TWTB8U reported resumption-reference / prior-close ratio; inverse share-conversion ratio follows official TWTB7U/TWTB8U formulas",
        "source_url": "https://www.twse.com.tw/zh/announcement/change/twtb8u.html",
        "formula_url": "https://www.twse.com.tw/zh/announcement/change/twtb7u.html",
        "factor_notice_available_at": "",
        "factor_notice_time_status": "event_date_only_no_historical_publication_clock_in_capture",
    },
    ("6415", "2022-07-13"): {
        "price_scale_factor_decimal": "0.25",
        "exact_share_unit_ratio": "4:1",
        "factor_resolution_basis": "TWSE TWTB8U reported resumption-reference / prior-close ratio; inverse share-conversion ratio follows official TWTB7U/TWTB8U formulas",
        "source_url": "https://www.twse.com.tw/zh/announcement/change/twtb8u.html",
        "formula_url": "https://www.twse.com.tw/zh/announcement/change/twtb7u.html",
        "factor_notice_available_at": "",
        "factor_notice_time_status": "event_date_only_no_historical_publication_clock_in_capture",
    },
    ("6531", "2021-10-18"): {
        "price_scale_factor_decimal": "0.5",
        "exact_share_unit_ratio": "2:1",
        "factor_resolution_basis": "TWSE TWTB8U reported resumption-reference / prior-close ratio; inverse share-conversion ratio follows official TWTB7U/TWTB8U formulas",
        "source_url": "https://www.twse.com.tw/zh/announcement/change/twtb8u.html",
        "formula_url": "https://www.twse.com.tw/zh/announcement/change/twtb7u.html",
        "factor_notice_available_at": "",
        "factor_notice_time_status": "event_date_only_no_historical_publication_clock_in_capture",
    },
    ("6919", "2025-07-21"): {
        "price_scale_factor_decimal": "0.1",
        "exact_share_unit_ratio": "10:1",
        "factor_resolution_basis": "TWSE TWTB8U reported resumption-reference / prior-close ratio; inverse share-conversion ratio follows official TWTB7U/TWTB8U formulas",
        "source_url": "https://www.twse.com.tw/zh/announcement/change/twtb8u.html",
        "formula_url": "https://www.twse.com.tw/zh/announcement/change/twtb7u.html",
        "factor_notice_available_at": "",
        "factor_notice_time_status": "event_date_only_no_historical_publication_clock_in_capture",
    },
}

RESOLUTION_FIELDS = (
    "symbol",
    "event_date",
    "event_type",
    "source_id",
    "pre_event_close",
    "official_resumption_reference_price",
    "price_scale_ratio_candidate",
    "price_scale_factor_decimal",
    "exact_share_unit_ratio",
    "factor_resolution_basis",
    "factor_notice_available_at",
    "factor_notice_time_status",
    "source_url",
    "formula_url",
    "source_capture_at_utc",
    "source_response_sha256",
    "source_record_sha256",
)
AUDIT_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "entry_date",
    "exit_date",
    "recompute_status",
    "original_label_status",
    "original_primary_target_bp",
    "raw_entry_open",
    "raw_exit_open",
    "taiex_open_entry",
    "taiex_open_exit",
    "tri_open_proxy_entry",
    "tri_open_proxy_exit",
    "existing_action_factor_product_decimal",
    "existing_action_factor_events_json",
    "resolved_event_date",
    "price_scale_factor_decimal",
    "combined_action_factor_product_decimal",
    "stock_total_return_bp_before",
    "stock_total_return_bp_after",
    "benchmark_price_return_bp_before",
    "benchmark_price_return_bp_after",
    "forward_excess_return_bp_before",
    "forward_excess_return_bp_after",
    "benchmark_total_return_bp_before",
    "benchmark_total_return_bp_after",
    "forward_excess_return_total_return_bp_before",
    "forward_excess_return_total_return_bp_after",
    "t21_open_maturity_at",
    "label_available_at_before",
    "label_available_at_after",
    "maturity_delay_reason",
    "factor_source_time_status",
    "action_gap_events_json",
)


class BundleError(ValueError):
    """輸入封包、來源、公式或讀回結果不符合資料契約。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _zip_member_sha(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _manifest_artifact_record(manifest: Mapping[str, Any], artifact_path: str) -> dict[str, Any]:
    artifacts = manifest.get("artifacts")
    if isinstance(artifacts, dict):
        value = artifacts.get(artifact_path, {})
        return value if isinstance(value, dict) else {}
    if isinstance(artifacts, list):
        for value in artifacts:
            if isinstance(value, dict) and str(value.get("path") or "") == artifact_path:
                return value
    return {}


def _open_csv(archive: ZipFile, member: str) -> tuple[Any, Any, Any]:
    raw = archive.open(member, "r")
    compressed = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
    return raw, compressed, text


def _parse_day(value: str, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise BundleError(f"{field}_empty")
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    for fmt in ("%y/%m/%d", "%y-%m-%d"):
        try:
            parsed = datetime.strptime(text, fmt).date()
            return date(parsed.year + 1911, parsed.month, parsed.day).isoformat()
        except ValueError:
            pass
    raise BundleError(f"{field}_invalid:{text}")


def _decimal(value: str, field: str, *, required: bool = True) -> Decimal | None:
    text = str(value or "").strip().replace(",", "")
    if not text and not required:
        return None
    try:
        result = Decimal(text)
    except Exception as exc:  # Decimal raises several subclasses for invalid input.
        raise BundleError(f"{field}_invalid:{text}") from exc
    if not result.is_finite():
        raise BundleError(f"{field}_non_finite")
    return result


def _round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _calculate_targets(
    entry_open: Decimal,
    exit_open: Decimal,
    price_index_entry: Decimal,
    price_index_exit: Decimal,
    tri_entry: Decimal,
    tri_exit: Decimal,
    factor_product: Decimal,
) -> dict[str, int]:
    if min(entry_open, exit_open, price_index_entry, price_index_exit, tri_entry, tri_exit, factor_product) <= 0:
        raise BundleError("non_positive_target_endpoint_or_factor")
    with localcontext() as context:
        context.prec = 50
        stock_ratio = exit_open / (entry_open * factor_product)
        price_ratio = price_index_exit / price_index_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "stock_total_return_bp": _round_bp((stock_ratio - Decimal("1")) * Decimal("10000")),
            "benchmark_price_return_bp": _round_bp((price_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_bp": _round_bp((stock_ratio - price_ratio) * Decimal("10000")),
            "benchmark_total_return_bp": _round_bp((tri_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_total_return_bp": _round_bp((stock_ratio - tri_ratio) * Decimal("10000")),
        }


def _read_gzip_csv(path: Path) -> Iterable[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _write_gzip_csv(path: Path, fields: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> int:
    count = 0
    with path.open("xb") as raw:
        compressed = gzip.GzipFile(fileobj=raw, mode="wb", mtime=0)
        text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
        try:
            writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: "" if row.get(key) is None else row.get(key, "") for key in fields})
                count += 1
        finally:
            text.close()
            compressed.close()
    return count


def _parse_timestamp(value: str, field: str) -> datetime:
    try:
        result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BundleError(f"{field}_invalid:{value}") from exc
    if result.tzinfo is None:
        raise BundleError(f"{field}_timezone_missing:{value}")
    return result


def _iso_t21_open(exit_day: str) -> str:
    return datetime.combine(date.fromisoformat(exit_day), time(9, 5)).replace(
        tzinfo=ZoneInfo("Asia/Taipei")
    ).isoformat(timespec="seconds")


def _load_v3_sources(archive: ZipFile) -> tuple[dict[str, Any], list[dict[str, str]], dict[tuple[str, str], dict[str, str]], list[str]]:
    manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    raw, compressed, text = _open_csv(archive, V3_AUDIT_MEMBER)
    try:
        audit = list(csv.DictReader(text))
    finally:
        text.close()
        compressed.close()
        raw.close()
    if len(audit) != 91:
        raise BundleError(f"v3_action_audit_row_count_unexpected:{len(audit)}")
    action_archive = ZipFile(io.BytesIO(archive.read(ACTION_SOURCE_ARCHIVE_MEMBER)))
    with action_archive:
        raw, compressed, text = _open_csv(action_archive, "twse_action_type_reference_candidates.csv.gz")
        try:
            event_rows = list(csv.DictReader(text))
        finally:
            text.close()
            compressed.close()
            raw.close()
    events: dict[tuple[str, str], dict[str, str]] = {}
    for row in event_rows:
        key = (str(row.get("symbol") or "").strip(), _parse_day(row.get("event_date", ""), "action.event_date"))
        if key in events:
            raise BundleError(f"duplicate_source_action_event:{key}")
        events[key] = row
    benchmark: dict[tuple[str, str], dict[str, str]] = {}
    raw, compressed, text = _open_csv(archive, BENCHMARK_MEMBER)
    try:
        for row in csv.DictReader(text):
            day = _parse_day(row.get("session_date", ""), "benchmark.session_date")
            benchmark[("", day)] = row
    finally:
        text.close()
        compressed.close()
        raw.close()
    return manifest, audit, events, list(benchmark)


def _load_parent_targets(sample_ids: set[str]) -> tuple[dict[str, dict[str, str]], dict[str, Any]]:
    with ZipFile(PARENT_V2_ARCHIVE) as archive:
        parent_manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        raw, compressed, text = _open_csv(archive, MATRIX_MEMBER)
        rows: dict[str, dict[str, str]] = {}
        count = 0
        try:
            for row in csv.DictReader(text):
                count += 1
                sample_id = row.get("sample_id", "")
                if sample_id in sample_ids:
                    if sample_id in rows:
                        raise BundleError(f"duplicate_parent_sample:{sample_id}")
                    rows[sample_id] = row
        finally:
            text.close()
            compressed.close()
            raw.close()
    expected_rows = int(parent_manifest.get("counts", {}).get("row_count", -1))
    if count != expected_rows or set(rows) != sample_ids:
        raise BundleError(f"parent_matrix_join_mismatch:rows={count}/{expected_rows};matches={len(rows)}/{len(sample_ids)}")
    return rows, parent_manifest


def _load_raw_opens(sample_rows: Sequence[Mapping[str, str]]) -> tuple[dict[tuple[str, str], Decimal | None], str, str]:
    requested: set[tuple[str, str]] = set()
    target_symbols: set[str] = set()
    for row in sample_rows:
        symbol = str(row.get("symbol") or "").strip()
        target_symbols.add(symbol)
        for field in ("entry_date", "exit_date"):
            if row.get(field):
                requested.add((symbol, str(row[field])))
    opens: dict[tuple[str, str], Decimal | None] = {}
    with ZipFile(PRICE_INPUT_ARCHIVE) as archive:
        source_hash = _zip_member_sha(archive, PRICE_INPUT_MEMBER)
        input_manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        price_artifact = _manifest_artifact_record(input_manifest, PRICE_INPUT_MEMBER)
        expected_hash = str(price_artifact.get("sha256") or "")
        if expected_hash and source_hash != expected_hash:
            raise BundleError("daily_prices_raw_member_hash_mismatch")
        raw = archive.open(PRICE_INPUT_MEMBER, "r")
        compressed = gzip.GzipFile(fileobj=raw, mode="rb")
        text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
        try:
            reader = csv.DictReader(text)
            required = {"日期", "證券代號", "開盤價"}
            if not reader.fieldnames or not required.issubset(reader.fieldnames):
                raise BundleError("daily_prices_raw_open_columns_missing")
            for row in reader:
                symbol = str(row.get("證券代號") or "").strip()
                if symbol not in target_symbols:
                    continue
                day = _parse_day(row.get("日期", ""), "daily_prices.date")
                key = (symbol, day)
                if key not in requested:
                    continue
                if key in opens:
                    raise BundleError(f"duplicate_stock_open_source:{key}")
                opens[key] = _decimal(row.get("開盤價", ""), "daily_prices.open", required=False)
        finally:
            text.close()
            compressed.close()
            raw.close()
    return opens, source_hash, str(price_artifact.get("row_count") or "")


def _load_existing_factors(sample_rows: Sequence[Mapping[str, str]]) -> dict[str, list[dict[str, str]]]:
    symbol_windows: dict[str, tuple[str, str]] = {}
    for row in sample_rows:
        symbol = str(row.get("symbol") or "")
        start = str(row.get("entry_date") or "")
        end = str(row.get("exit_date") or "")
        old = symbol_windows.get(symbol)
        symbol_windows[symbol] = (min(start, old[0]) if old else start, max(end, old[1]) if old else end)
    by_symbol: dict[str, list[dict[str, str]]] = {symbol: [] for symbol in symbol_windows}
    for row in _read_gzip_csv(EXISTING_FACTOR_FILE):
        symbol = str(row.get("symbol") or "").strip()
        window = symbol_windows.get(symbol)
        if not window:
            continue
        day = str(row.get("effective_date") or "")
        if window[0] < day <= window[1]:
            by_symbol[symbol].append(row)
    return by_symbol


def _factor_events_for_window(
    symbol: str,
    entry_day: str,
    exit_day: str,
    source_rows: Sequence[Mapping[str, str]],
) -> tuple[Decimal, list[dict[str, str]], list[datetime]]:
    grouped: dict[tuple[str, str, str], list[Mapping[str, str]]] = {}
    for row in source_rows:
        day = str(row.get("effective_date") or "")
        if not (entry_day < day <= exit_day):
            continue
        grouped.setdefault((day, str(row.get("venue") or ""), str(row.get("event_type") or "")), []).append(row)
    product = Decimal("1")
    audit: list[dict[str, str]] = []
    available_times: list[datetime] = []
    with localcontext() as context:
        context.prec = 50
        for (day, venue, event_type), rows in sorted(grouped.items()):
            statuses = {str(row.get("factor_status") or "") for row in rows}
            if statuses != {"available"}:
                raise BundleError(f"existing_factor_not_available:{symbol}:{day}:{statuses}")
            if any(str(row.get("rights_consideration_unknown") or "").lower() in {"true", "1", "yes"} for row in rows):
                raise BundleError(f"existing_factor_rights_unknown:{symbol}:{day}")
            values = {_decimal(str(row.get("adjustment_factor") or ""), "existing.adjustment_factor") for row in rows}
            if len(values) != 1 or None in values:
                raise BundleError(f"existing_factor_revision_conflict:{symbol}:{day}:{event_type}")
            factor = next(iter(values))
            assert factor is not None
            product *= factor
            for row in rows:
                timestamp = str(row.get("available_at") or "")
                if not timestamp:
                    raise BundleError(f"existing_factor_available_at_missing:{symbol}:{day}:{event_type}")
                available_times.append(_parse_timestamp(timestamp, "existing_factor.available_at"))
            audit.append({
                "effective_date": day,
                "venue": venue,
                "event_type": event_type,
                "adjustment_factor": format(factor, "f"),
                "factor_status": "available",
                "available_at": max(str(row.get("available_at") or "") for row in rows),
                "source_names": ",".join(sorted({str(row.get("source_name") or "") for row in rows})),
                "source_event_ids": ",".join(sorted({str(row.get("source_event_id") or "") for row in rows})),
                "source_response_sha256": ",".join(sorted({str(row.get("source_version") or "") for row in rows})),
            })
    return product, audit, available_times


def _events_in_row(row: Mapping[str, str]) -> list[dict[str, Any]]:
    try:
        parsed = json.loads(str(row.get("action_gap_events_json") or "[]"))
    except json.JSONDecodeError as exc:
        raise BundleError(f"action_window_json_invalid:{row.get('sample_id')}") from exc
    if not isinstance(parsed, list):
        raise BundleError(f"action_window_json_not_list:{row.get('sample_id')}")
    return [value for value in parsed if isinstance(value, dict)]


def _resolution_rows(
    source_events: Mapping[tuple[str, str], Mapping[str, str]],
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for key, resolution in sorted(RESOLVED_EVENTS.items()):
        source = source_events.get(key)
        if source is None:
            raise BundleError(f"official_action_candidate_missing:{key}")
        event_type = str(source.get("event_type") or "")
        factor = Decimal(resolution["price_scale_factor_decimal"])
        prior = _decimal(str(source.get("pre_event_close") or ""), "action.pre_event_close")
        reference = _decimal(str(source.get("official_resumption_reference_price") or ""), "action.reference")
        assert prior is not None and reference is not None
        with localcontext() as context:
            context.prec = 50
            price_ratio = reference / prior
        if event_type == "common_stock_par_value_change" and price_ratio != factor:
            raise BundleError(f"twtb8u_formula_ratio_mismatch:{key}:{price_ratio}:{factor}")
        if event_type == "etf_split" and key[0] != "0050":
            raise BundleError(f"unqualified_etf_split_resolution:{key}")
        rows.append({
            "symbol": key[0],
            "event_date": key[1],
            "event_type": event_type,
            "source_id": str(source.get("source_id") or ""),
            "pre_event_close": str(source.get("pre_event_close") or ""),
            "official_resumption_reference_price": str(source.get("official_resumption_reference_price") or ""),
            "price_scale_ratio_candidate": str(source.get("price_scale_ratio_candidate") or ""),
            **resolution,
            "source_capture_at_utc": str(source.get("source_capture_at_utc") or ""),
            "source_response_sha256": str(source.get("source_response_sha256") or ""),
            "source_record_sha256": str(source.get("source_record_sha256") or ""),
        })
    return rows


def _materialize_recomputations(
    audit_rows: Sequence[dict[str, str]],
    source_events: Mapping[tuple[str, str], Mapping[str, str]],
    parent_rows: Mapping[str, Mapping[str, str]],
    stock_opens: Mapping[tuple[str, str], Decimal | None],
    benchmark: Mapping[tuple[str, str], Mapping[str, str]],
    factor_rows_by_symbol: Mapping[str, Sequence[Mapping[str, str]]],
) -> tuple[dict[str, dict[str, str]], list[dict[str, str]]]:
    updates: dict[str, dict[str, str]] = {}
    recompute_audit: list[dict[str, str]] = []
    hit_counts: dict[tuple[str, str], int] = {}
    for row in audit_rows:
        sample_id = str(row.get("sample_id") or "")
        symbol = str(row.get("symbol") or "").strip()
        decision_day = str(row.get("decision_date") or "")
        entry_day = str(row.get("entry_date") or "")
        exit_day = str(row.get("exit_date") or "")
        events = _events_in_row(row)
        matching = [
            event for event in events
            if (str(event.get("symbol") or symbol), str(event.get("event_date") or "")) in RESOLVED_EVENTS
        ]
        if len(matching) != 1:
            raise BundleError(f"action_event_join_count_unexpected:{sample_id}:{len(matching)}")
        event = matching[0]
        event_key = (symbol, str(event.get("event_date") or ""))
        resolution = RESOLVED_EVENTS[event_key]
        if not (entry_day < event_key[1] <= exit_day):
            raise BundleError(f"action_event_outside_holding_window:{sample_id}:{event_key}")
        hit_counts[event_key] = hit_counts.get(event_key, 0) + 1

        entry_open = stock_opens.get((symbol, entry_day))
        exit_open = stock_opens.get((symbol, exit_day))
        entry_bench = benchmark.get(("", entry_day))
        exit_bench = benchmark.get(("", exit_day))
        if not entry_bench or not exit_bench:
            raise BundleError(f"benchmark_endpoint_missing:{sample_id}")
        taiex_entry = _decimal(entry_bench.get("taiex_price_index_open", ""), "benchmark.taiex_entry")
        taiex_exit = _decimal(exit_bench.get("taiex_price_index_open", ""), "benchmark.taiex_exit")
        tri_entry = _decimal(entry_bench.get("total_return_index_open_proxy", ""), "benchmark.tri_entry")
        tri_exit = _decimal(exit_bench.get("total_return_index_open_proxy", ""), "benchmark.tri_exit")
        assert taiex_entry is not None and taiex_exit is not None and tri_entry is not None and tri_exit is not None

        parent = parent_rows.get(sample_id)
        if parent is None:
            raise BundleError(f"parent_target_row_missing:{sample_id}")
        original_target = str(row.get("original_primary_target_bp") or "")
        base_factor_text = str(parent.get("stock_action_factor_product_decimal") or "")
        source_factor_product, existing_events, existing_times = _factor_events_for_window(
            symbol, entry_day, exit_day, factor_rows_by_symbol.get(symbol, [])
        )

        factor_source_time_status = str(resolution["factor_notice_time_status"])
        factor_value = Decimal(resolution["price_scale_factor_decimal"])
        if entry_open is None or exit_open is None:
            if original_target or str(row.get("original_label_status")) != "missing_stock_open_endpoint":
                raise BundleError(f"unexpected_missing_stock_open:{sample_id}")
            base_factor = _decimal(base_factor_text, "parent.stock_factor", required=False)
            if base_factor is not None and abs(source_factor_product - base_factor) > Decimal("1e-45"):
                raise BundleError(
                    f"parent_action_factor_product_mismatch:{sample_id}:{base_factor}:{source_factor_product}"
                )
            new_fields = {
                "twse_action_gap_target_status": "official_factor_resolved_target_missing_stock_open_endpoint",
                "twse_action_gap_events_json": json.dumps(
                    [{**event, **{
                        "price_scale_factor_resolved_decimal": resolution["price_scale_factor_decimal"],
                        "exact_share_unit_ratio": resolution["exact_share_unit_ratio"],
                        "factor_resolution_basis": resolution["factor_resolution_basis"],
                        "factor_notice_time_status": resolution["factor_notice_time_status"],
                    }}], ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ),
            }
            updates[sample_id] = new_fields
            recompute_audit.append({
                "sample_id": sample_id,
                "symbol": symbol,
                "decision_date": decision_day,
                "entry_date": entry_day,
                "exit_date": exit_day,
                "recompute_status": "factor_resolved_but_stock_open_endpoint_missing",
                "original_label_status": str(row.get("original_label_status") or ""),
                "original_primary_target_bp": original_target,
                "raw_entry_open": "" if entry_open is None else format(entry_open, "f"),
                "raw_exit_open": "" if exit_open is None else format(exit_open, "f"),
                "taiex_open_entry": format(taiex_entry, "f"),
                "taiex_open_exit": format(taiex_exit, "f"),
                "tri_open_proxy_entry": format(tri_entry, "f"),
                "tri_open_proxy_exit": format(tri_exit, "f"),
                "existing_action_factor_product_decimal": "" if base_factor is None else format(base_factor, "f"),
                "existing_action_factor_events_json": json.dumps(existing_events, sort_keys=True, separators=(",", ":")),
                "resolved_event_date": event_key[1],
                "price_scale_factor_decimal": format(factor_value, "f"),
                "combined_action_factor_product_decimal": "",
                "t21_open_maturity_at": _iso_t21_open(exit_day),
                "label_available_at_before": str(row.get("label_available_at") or ""),
                "label_available_at_after": str(row.get("label_available_at") or ""),
                "maturity_delay_reason": "",
                "factor_source_time_status": factor_source_time_status,
                "action_gap_events_json": str(row.get("action_gap_events_json") or ""),
            })
            continue

        base_factor = _decimal(base_factor_text, "parent.stock_factor")
        assert base_factor is not None
        if abs(source_factor_product - base_factor) > Decimal("1e-45"):
            raise BundleError(
                f"parent_action_factor_product_mismatch:{sample_id}:{base_factor}:{source_factor_product}"
            )
        original_metrics = _calculate_targets(entry_open, exit_open, taiex_entry, taiex_exit, tri_entry, tri_exit, base_factor)
        for field, value in original_metrics.items():
            parent_value = str(parent.get(field) or "")
            if parent_value != str(value):
                raise BundleError(f"parent_target_formula_readback_mismatch:{sample_id}:{field}:{parent_value}:{value}")
        if str(original_metrics["forward_excess_return_total_return_bp"]) != original_target:
            raise BundleError(f"v3_quarantine_original_target_does_not_match_parent:{sample_id}")

        with localcontext() as context:
            context.prec = 50
            combined_factor = base_factor * factor_value
        recalculated = _calculate_targets(entry_open, exit_open, taiex_entry, taiex_exit, tri_entry, tri_exit, combined_factor)
        t21 = _iso_t21_open(exit_day)
        t21_dt = _parse_timestamp(t21, "t21_open")
        known_times = list(existing_times)
        factor_notice = str(resolution.get("factor_notice_available_at") or "")
        if factor_notice:
            known_times.append(_parse_timestamp(factor_notice, "resolved_factor_notice"))
        available_dt = max([t21_dt, *known_times])
        available_at = available_dt.isoformat(timespec="seconds")
        delay_reason = ""
        if available_dt > t21_dt:
            latest = max(known_times)
            delay_reason = f"factor_available_after_t21_open:{latest.isoformat(timespec='seconds')}"

        resolved_event_json = json.dumps(
            [{**event, **{
                "price_scale_factor_resolved_decimal": resolution["price_scale_factor_decimal"],
                "exact_share_unit_ratio": resolution["exact_share_unit_ratio"],
                "factor_resolution_basis": resolution["factor_resolution_basis"],
                "factor_notice_available_at": factor_notice,
                "factor_notice_time_status": resolution["factor_notice_time_status"],
            }}], ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        restored_status = str(row.get("original_label_status") or "")
        if restored_status != "research_candidate_scoped_action_total_return_excess":
            raise BundleError(f"unexpected_original_label_status:{sample_id}:{restored_status}")
        new_fields = {field: str(recalculated[field]) for field in recalculated}
        new_fields.update({
            "stock_action_factor_product_decimal": format(combined_factor, "f"),
            "scoped_action_candidate_target_bp": str(recalculated["forward_excess_return_total_return_bp"]),
            "label_available_at": available_at,
            "label_status": restored_status,
            "scoped_action_candidate_label_available_at": available_at,
            "scoped_action_candidate_label_status": restored_status,
            "twse_action_gap_target_status": "official_factor_resolved_target_recomputed",
            "twse_action_gap_events_json": resolved_event_json,
        })
        updates[sample_id] = new_fields
        recompute_audit.append({
            "sample_id": sample_id,
            "symbol": symbol,
            "decision_date": decision_day,
            "entry_date": entry_day,
            "exit_date": exit_day,
            "recompute_status": "resolved_and_recomputed",
            "original_label_status": restored_status,
            "original_primary_target_bp": original_target,
            "raw_entry_open": format(entry_open, "f"),
            "raw_exit_open": format(exit_open, "f"),
            "taiex_open_entry": format(taiex_entry, "f"),
            "taiex_open_exit": format(taiex_exit, "f"),
            "tri_open_proxy_entry": format(tri_entry, "f"),
            "tri_open_proxy_exit": format(tri_exit, "f"),
            "existing_action_factor_product_decimal": format(base_factor, "f"),
            "existing_action_factor_events_json": json.dumps(existing_events, sort_keys=True, separators=(",", ":")),
            "resolved_event_date": event_key[1],
            "price_scale_factor_decimal": format(factor_value, "f"),
            "combined_action_factor_product_decimal": format(combined_factor, "f"),
            "stock_total_return_bp_before": str(parent.get("stock_total_return_bp") or ""),
            "stock_total_return_bp_after": str(recalculated["stock_total_return_bp"]),
            "benchmark_price_return_bp_before": str(parent.get("benchmark_price_return_bp") or ""),
            "benchmark_price_return_bp_after": str(recalculated["benchmark_price_return_bp"]),
            "forward_excess_return_bp_before": str(parent.get("forward_excess_return_bp") or ""),
            "forward_excess_return_bp_after": str(recalculated["forward_excess_return_bp"]),
            "benchmark_total_return_bp_before": str(parent.get("benchmark_total_return_bp") or ""),
            "benchmark_total_return_bp_after": str(recalculated["benchmark_total_return_bp"]),
            "forward_excess_return_total_return_bp_before": str(parent.get("forward_excess_return_total_return_bp") or ""),
            "forward_excess_return_total_return_bp_after": str(recalculated["forward_excess_return_total_return_bp"]),
            "t21_open_maturity_at": t21,
            "label_available_at_before": str(row.get("label_available_at") or ""),
            "label_available_at_after": available_at,
            "maturity_delay_reason": delay_reason,
            "factor_source_time_status": factor_source_time_status,
            "action_gap_events_json": str(row.get("action_gap_events_json") or ""),
        })

    if len(updates) != 91 or sum(1 for row in recompute_audit if row["recompute_status"] == "resolved_and_recomputed") != 85:
        raise BundleError(f"resolved_target_counts_invalid:{len(updates)}:{len(recompute_audit)}")
    expected_hit_counts = {
        ("0050", "2025-06-18"): 16,
        ("2327", "2025-08-25"): 14,
        ("4763", "2025-06-30"): 14,
        ("6415", "2022-07-13"): 16,
        ("6531", "2021-10-18"): 15,
        ("6919", "2025-07-21"): 16,
    }
    if hit_counts != expected_hit_counts:
        raise BundleError(f"action_event_hit_counts_mismatch:{hit_counts}")
    if set(hit_counts) != set(RESOLVED_EVENTS):
        raise BundleError(f"action_event_hit_keys_mismatch:{set(hit_counts)}")
    return updates, recompute_audit


def _augment_event_audit(row: dict[str, str], resolution: Mapping[str, str]) -> dict[str, str]:
    try:
        events = json.loads(row.get("twse_action_gap_events_json") or "[]")
    except json.JSONDecodeError as exc:
        raise BundleError(f"matrix_action_event_json_invalid:{row.get('sample_id')}") from exc
    for event in events:
        key = (str(event.get("symbol") or row.get("symbol") or ""), str(event.get("event_date") or ""))
        if key in RESOLVED_EVENTS:
            value = RESOLVED_EVENTS[key]
            event.update({
                "price_scale_factor_resolved_decimal": value["price_scale_factor_decimal"],
                "exact_share_unit_ratio": value["exact_share_unit_ratio"],
                "factor_resolution_basis": value["factor_resolution_basis"],
                "factor_notice_available_at": value["factor_notice_available_at"],
                "factor_notice_time_status": value["factor_notice_time_status"],
            })
    row["twse_action_gap_events_json"] = json.dumps(events, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return row


def _build_package(output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        if any(output_dir.iterdir()):
            raise BundleError(f"output_dir_exists_and_is_not_empty:{output_dir}")
    else:
        output_dir.mkdir(parents=True, exist_ok=False)
    with ZipFile(V3_ARCHIVE) as v3:
        v3_manifest, audit_rows, source_events, benchmark_key_rows = _load_v3_sources(v3)
        benchmark: dict[tuple[str, str], dict[str, str]] = {}
        raw, compressed, text = _open_csv(v3, BENCHMARK_MEMBER)
        try:
            for row in csv.DictReader(text):
                day = _parse_day(row.get("session_date", ""), "benchmark.session_date")
                benchmark[("", day)] = row
        finally:
            text.close()
            compressed.close()
            raw.close()
        if len(benchmark) != len(benchmark_key_rows):
            raise BundleError("benchmark_endpoint_duplicate_or_count_mismatch")

        mature_rows = [row for row in audit_rows if row.get("original_primary_target_bp")]
        if len(mature_rows) != 85:
            raise BundleError(f"mature_action_target_count_invalid:{len(mature_rows)}")
        parent_rows, parent_manifest = _load_parent_targets({str(row["sample_id"]) for row in audit_rows})
        stock_opens, raw_price_member_sha, source_price_row_count = _load_raw_opens(audit_rows)
        factor_rows_by_symbol = _load_existing_factors(audit_rows)
        resolution_rows = _resolution_rows(source_events)
        resolution_map = {
            (row["symbol"], row["event_date"]): row for row in resolution_rows
        }
        updates, recompute_audit = _materialize_recomputations(
            audit_rows, source_events, parent_rows, stock_opens, benchmark, factor_rows_by_symbol
        )
        if set(resolution_map) != set(RESOLVED_EVENTS):
            raise BundleError("resolution_rows_key_mismatch")

        matrix_path = output_dir / MATRIX_MEMBER
        target_audit_path = output_dir / RECOMPUTE_AUDIT_MEMBER.split("/")[-1]
        resolution_path = output_dir / RESOLUTION_MEMBER.split("/")[-1]
        archive_path = output_dir / "arena_liquid150_full_candidate_matrix_v4.zip"
        feature_hash = hashlib.sha256()
        pass_through_hash = hashlib.sha256()
        original_pass_hash = hashlib.sha256()
        changed_label_count = 0
        restored_count = 0
        row_count = 0
        target_status_counts: dict[str, int] = {}
        raw, compressed, text = _open_csv(v3, MATRIX_MEMBER)
        try:
            reader = csv.DictReader(text)
            if not reader.fieldnames or len(reader.fieldnames) != 120:
                raise BundleError("v3_matrix_schema_unexpected")
            fields = list(reader.fieldnames)
            with matrix_path.open("xb") as out_raw:
                out_gzip = gzip.GzipFile(fileobj=out_raw, mode="wb", mtime=0)
                out_text = io.TextIOWrapper(out_gzip, encoding="utf-8", newline="")
                try:
                    writer = csv.DictWriter(out_text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
                    writer.writeheader()
                    for row in reader:
                        row_count += 1
                        original = dict(row)
                        sample_id = str(row.get("sample_id") or "")
                        update = updates.get(sample_id)
                        if update:
                            for key, value in update.items():
                                row[key] = value
                            row = _augment_event_audit(row, resolution_map[(row["symbol"], json.loads(row["twse_action_gap_events_json"])[0]["event_date"])])
                            if update.get("twse_action_gap_target_status") == "official_factor_resolved_target_recomputed":
                                restored_count += 1
                                if row["forward_excess_return_total_return_bp"] != original["forward_excess_return_total_return_bp"]:
                                    changed_label_count += 1
                        for field in CORE_FEATURES:
                            if original.get(field) != row.get(field):
                                raise BundleError(f"core_feature_changed:{sample_id}:{field}")
                        feature_hash.update(json.dumps([row.get(field, "") for field in CORE_FEATURES], separators=(",", ":")).encode("utf-8") + b"\n")
                        passthrough = [field for field in fields if field not in TARGET_FIELDS]
                        if any(original.get(field, "") != row.get(field, "") for field in passthrough):
                            raise BundleError(f"non_target_field_changed:{sample_id}")
                        pass_through_hash.update(json.dumps([row.get(field, "") for field in passthrough], ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
                        original_pass_hash.update(json.dumps([original.get(field, "") for field in passthrough], ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")
                        label_status = str(row.get("label_status") or "")
                        target_status_counts[label_status] = target_status_counts.get(label_status, 0) + 1
                        writer.writerow(row)
                finally:
                    out_text.close()
                    out_gzip.close()
        finally:
            text.close()
            compressed.close()
            raw.close()
        if row_count != int(v3_manifest.get("counts", {}).get("row_count", -1)):
            raise BundleError(f"matrix_row_count_mismatch:{row_count}")
        if restored_count != 85 or changed_label_count == 0 or pass_through_hash.digest() != original_pass_hash.digest():
            raise BundleError(f"matrix_output_counts_or_passthrough_invalid:{restored_count}:{changed_label_count}")
        declared_core_hash = str(v3_manifest.get("artifacts", {}).get(MATRIX_MEMBER, {}).get("core_feature_value_stream_sha256") or "")
        if declared_core_hash and feature_hash.hexdigest() != declared_core_hash:
            raise BundleError("core_feature_stream_hash_differs_from_v3_parent")

        audit_count = _write_gzip_csv(target_audit_path, AUDIT_FIELDS, recompute_audit)
        if audit_count != 91:
            raise BundleError(f"target_audit_row_count_invalid:{audit_count}")
        with resolution_path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=RESOLUTION_FIELDS, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            writer.writerows(resolution_rows)

        manifest = dict(v3_manifest)
        manifest["schema_version"] = "baldr.arena.liquid150_action_resolved.v4"
        manifest["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["dataset_scope"] = (
            "daily local-observed liquid Top-150; core price-volume-market, revenue, T86, BFI82U, issuer identity candidate metadata, "
            "and 85 primary targets recomputed with exact official share/ETF unit ratios for six captured TWSE events"
        )
        manifest["upstream_parent_dataset"] = dict(manifest.get("parent_dataset") or {})
        manifest["parent_dataset"] = {
            "archive": V3_ARCHIVE.name,
            "archive_sha256": _sha256_file(V3_ARCHIVE),
            "matrix_member": MATRIX_MEMBER,
            "matrix_member_sha256": str(v3_manifest.get("artifacts", {}).get(MATRIX_MEMBER, {}).get("sha256") or ""),
            "sample_rows": int(v3_manifest.get("counts", {}).get("row_count", -1)),
            "schema_version": str(v3_manifest.get("schema_version") or ""),
        }
        counts = dict(manifest.get("counts") or {})
        counts.update({
            "row_count": row_count,
            "column_count": 120,
            "matured_primary_target_rows_before": 439693,
            "matured_primary_target_rows_after": 439693,
            "action_gap_primary_targets_withheld": 0,
            "action_gap_rows_with_primary_target_already_missing": 6,
            "action_gap_sample_rows": 91,
            "primary_target_status_counts_after": target_status_counts,
            "resolved_action_event_count": len(resolution_rows),
            "resolved_action_target_count": restored_count,
            "action_labels_missing_stock_open_after_resolution": 6,
        })
        manifest["counts"] = counts
        primary_target = dict(manifest.get("primary_target") or {})
        primary_target.update({
            "matured_rows_after_action_gap_quarantine": 439693,
            "maturity_rule": "max(T+21 09:05:00+08:00, any captured historical action-factor available_at in the target window); the 4763 / 2025-07-15 result delays one row to 23:59:59+08:00",
        })
        manifest["primary_target"] = primary_target
        action_source = dict(manifest.get("action_gap_source") or {})
        action_source.update({
            "current_primary_targets_withheld": 0,
            "resolved_event_count": len(resolution_rows),
            "resolved_primary_target_rows": restored_count,
            "primary_targets_still_missing_stock_open": 6,
            "maturity_timestamp_preserved": False,
        })
        manifest["action_gap_source"] = action_source
        manifest["action_factor_resolution"] = {
            "status": "research_candidate_resolved_for_primary_target_only",
            "resolved_event_count": len(resolution_rows),
            "resolved_event_keys": [f"{row['symbol']}:{row['event_date']}" for row in resolution_rows],
            "resolved_primary_target_rows": restored_count,
            "original_action_windows": 91,
            "resolved_targets": 85,
            "missing_stock_open_endpoints_remain_missing": 6,
            "new_factor_application": "multiply exact price scale factor into the existing in-window action factor product; event interval is (entry_date, exit_date]",
            "target_formula": "exit_open / (entry_open * combined_factor_product), minus TAIEX TRI open proxy ratio; bp values rounded once with Decimal precision 50 and ROUND_HALF_EVEN",
            "common_stock_factor_basis": "official TWSE TWTB8U prior-close/resumption-reference pair and TWTB7U/TWTB8U conversion formula; event rows supplied five exact pair ratios",
            "etf_factor_basis": "official 0050 announcement states new unit count / old unit count = 4:1; do not divide rounded reference price to derive this ratio",
            "factor_publication_time_limit": "TWTB8U historical rows do not supply first-publication timestamps; source capture time is recorded separately and is not substituted for event-time availability",
            "known_factor_availability_times_used": "Existing in-window factor sidecars are included in maturity; 4763 / 2025-07-15 delays one label to the factor available_at 23:59:59+08:00",
            "core_feature_values_unchanged": True,
            "direct_same_symbol_20_session_feature_overlap_in_top150": 0,
            "market_breadth_suspension_policy": "daily_prices gaps during suspension leave the symbol out of the 60-consecutive-valid-close breadth denominator until 60 valid sessions accrue; no stale-close carry-forward",
        }
        qualification = dict(manifest.get("qualification") or {})
        qualification.update({
            "cloud_upload_performed": False,
            "formal_database_written": False,
            "model_training_performed": False,
            "parent_package_modified": False,
            "unresolved_action_window_labels_removed_from_primary_target": 0,
            "action_factors_resolved_for_target_values": True,
            "all_historical_action_types_complete": False,
            "historical_issuer_universe_complete": False,
        })
        manifest["qualification"] = qualification
        artifacts = dict(manifest.get("artifacts") or {})
        matrix_artifact = dict(artifacts.get(MATRIX_MEMBER) or {})
        matrix_artifact.update({
            "sha256": _sha256_file(matrix_path),
            "row_count": row_count,
            "column_count": 120,
            "core_feature_value_stream_sha256": feature_hash.hexdigest(),
            "non_target_parent_value_stream_sha256": pass_through_hash.hexdigest(),
            "primary_target_values_recomputed": restored_count,
            "missing_core_feature_counts_preserved": True,
        })
        artifacts[MATRIX_MEMBER] = matrix_artifact
        artifacts[RESOLUTION_MEMBER] = {
            "sha256": _sha256_file(resolution_path),
            "row_count": len(resolution_rows),
            "columns": list(RESOLUTION_FIELDS),
            "role": "target-factor provenance; never a model feature",
        }
        artifacts[RECOMPUTE_AUDIT_MEMBER] = {
            "sha256": _sha256_file(target_audit_path),
            "row_count": audit_count,
            "columns": list(AUDIT_FIELDS),
            "role": "target recomputation audit only; never a model feature",
        }
        manifest["artifacts"] = artifacts
        manifest["limitations"] = list(manifest.get("limitations") or []) + [
            "The five common-stock reference ratios were resolved from the official TWTB8U formula and event rows; those historical rows do not include their first-publication clock.",
            "Benchmark total-return open remains a derived proxy from official TRI close and TAIEX open/close, not an observed TRI open.",
            "The 60MA breadth denominator intentionally excludes securities with fewer than 60 consecutive valid closes; suspension gaps create a warm-up period after resumption.",
            "The observed Top-150 cohort does not establish a complete historical market universe, issuer episodes, market/venue, security type, daily tradability, or net trading costs.",
        ]

        quality_path = output_dir / "quality_report.md"
        quality_path.write_text(
            "# Arena Top-150 公司行動標籤修復研究包 v4\n\n"
            f"- 主矩陣：{row_count:,} 列 × 120 欄；核心 10 特徵全欄完整且串流未變。\n"
            f"- 85 個原本隔離的成熟目標以官方面額／分割比例重算；成熟標籤共 439,693 列。\n"
            "- 6 個缺個股開盤端點仍為 missing；沒有補 0。\n"
            "- 4763／2025-07-15 的既有除權息因子在 23:59:59 才可得，1 筆標籤成熟時間延至該時刻。\n"
            "- TAIEX TRI 開盤仍是由官方 TRI 收盤推導的 proxy；此包供離線研究，不代表正式資料資格或完整市場名錄。\n"
            "- 尚有權利對價未知、標籤尾端未成熟、個股端點缺失；成本與日級可成交狀態也未補。\n"
            "- 未寫正式資料庫、未訓練、未上傳 Colab／Drive、未呼叫 Gemini／AGY。\n",
            encoding="utf-8",
            newline="\n",
        )
        readme_path = output_dir / "README_COLAB.md"
        readme_path.write_text(
            "# Arena Top-150 v4 載入說明\n\n"
            f"主要資料檔為 `{MATRIX_MEMBER}`。模型特徵只依 manifest 的 `feature_id_sets` 白名單選取。\n"
            "主目標 `forward_excess_return_total_return_bp` 已將 85 筆 TWSE 面額／分割標籤以精確價格尺度因子重算；6 筆缺個股開盤端點仍空值。\n"
            f"`{RECOMPUTE_AUDIT_MEMBER}` 與 `{RESOLUTION_MEMBER}` 僅是目標稽核旁表，不能作特徵。\n"
            "依 `decision_at` 與 `label_available_at` 做 chronological split 和 label-maturity filter；標籤成熟時間會納入已保存的公司行動因子時鐘。\n"
            "此包使用 gross target 與 TAIEX TRI 開盤代理；請讀 `manifest.json`、`quality_report.md` 及 target audit 後再載入。\n"
            "此為 research-only 候選包，沒有寫正式資料庫、沒有訓練或上傳。v3 與 v5 父包保留不變。\n",
            encoding="utf-8",
            newline="\n",
        )
        manifest_path = output_dir / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

        replace_members = {"manifest.json", "quality_report.md", "README_COLAB.md", MATRIX_MEMBER}
        with ZipFile(archive_path, "x", compression=ZIP_STORED, allowZip64=True) as package:
            for member in v3.namelist():
                if member in replace_members:
                    continue
                with v3.open(member) as source, package.open(member, "w", force_zip64=True) as target:
                    shutil.copyfileobj(source, target, length=1024 * 1024)
            package.write(matrix_path, arcname=MATRIX_MEMBER, compress_type=ZIP_STORED)
            package.write(target_audit_path, arcname=RECOMPUTE_AUDIT_MEMBER, compress_type=ZIP_STORED)
            package.write(resolution_path, arcname=RESOLUTION_MEMBER, compress_type=ZIP_STORED)
            package.write(manifest_path, arcname="manifest.json", compress_type=ZIP_STORED)
            package.write(quality_path, arcname="quality_report.md", compress_type=ZIP_STORED)
            package.write(readme_path, arcname="README_COLAB.md", compress_type=ZIP_STORED)

        with ZipFile(archive_path, "r") as package:
            bad_member = package.testzip()
            if bad_member:
                raise BundleError(f"output_zip_crc_failed:{bad_member}")
            packaged_matrix_sha = _zip_member_sha(package, MATRIX_MEMBER)
            if packaged_matrix_sha != manifest["artifacts"][MATRIX_MEMBER]["sha256"]:
                raise BundleError("packaged_matrix_sha_mismatch")
            if _zip_member_sha(package, RECOMPUTE_AUDIT_MEMBER) != artifacts[RECOMPUTE_AUDIT_MEMBER]["sha256"]:
                raise BundleError("packaged_target_audit_sha_mismatch")
            if _zip_member_sha(package, RESOLUTION_MEMBER) != artifacts[RESOLUTION_MEMBER]["sha256"]:
                raise BundleError("packaged_resolution_sha_mismatch")
            # 封裝後再讀回新目標，用旁表端點和因子重算，避免只信任寫檔前物件。
            with package.open(RECOMPUTE_AUDIT_MEMBER) as raw, gzip.GzipFile(fileobj=raw) as gz, io.TextIOWrapper(gz, encoding="utf-8-sig", newline="") as text:
                readback = list(csv.DictReader(text))
            if len(readback) != 91:
                raise BundleError("packaged_target_audit_row_count_mismatch")
            for row in readback:
                if row["recompute_status"] != "resolved_and_recomputed":
                    continue
                expected = _calculate_targets(
                    Decimal(row["raw_entry_open"]),
                    Decimal(row["raw_exit_open"]),
                    Decimal(row["taiex_open_entry"]),
                    Decimal(row["taiex_open_exit"]),
                    Decimal(row["tri_open_proxy_entry"]),
                    Decimal(row["tri_open_proxy_exit"]),
                    Decimal(row["combined_action_factor_product_decimal"]),
                )
                if str(expected["forward_excess_return_total_return_bp"]) != row["forward_excess_return_total_return_bp_after"]:
                    raise BundleError(f"packaged_label_readback_mismatch:{row['sample_id']}")

        receipt = {
            "status": "passed",
            "package_path": str(archive_path),
            "package_sha256": _sha256_file(archive_path),
            "package_size_bytes": archive_path.stat().st_size,
            "matrix_sha256": manifest["artifacts"][MATRIX_MEMBER]["sha256"],
            "matrix_rows": row_count,
            "matrix_columns": 120,
            "mature_primary_targets": 439693,
            "targets_recomputed": restored_count,
            "label_values_changed": changed_label_count,
            "known_factor_clock_delays": sum(bool(row.get("maturity_delay_reason")) for row in recompute_audit),
            "target_audit_rows": audit_count,
            "action_factor_resolution_rows": len(resolution_rows),
            "core_feature_value_stream_sha256": feature_hash.hexdigest(),
            "non_target_parent_value_stream_sha256": pass_through_hash.hexdigest(),
            "daily_price_raw_member_sha256": raw_price_member_sha,
            "daily_price_source_row_count": source_price_row_count,
            "zip_crc_status": "passed",
            "formal_database_touched": False,
            "model_trained": False,
            "cloud_upload_performed": False,
            "gemini_or_agy_called": False,
        }
        (output_dir / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        return receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a research-only Top-150 package with resolved TWSE action target factors.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    result = _build_package(output_dir)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
