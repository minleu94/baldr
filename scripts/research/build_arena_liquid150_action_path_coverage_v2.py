from __future__ import annotations

"""建立 Top-150 逐日路徑與既有公司行動候選事件的唯讀對照包。

本工具只將 raw-path 日價、持有窗與父包既有因子候選按代號／生效日及 TAIEX session 映射連接。
它不套用公司行動、不重算標籤、不把未匹配事件當作因子 1，也不寫正式 DB、
訓練或上傳資料。來源事件表明示為部分涵蓋，所以所有窗口都保留來源完整性未知。
"""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import uuid
from typing import Any, Iterator, TextIO
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
PATH_ARCHIVE = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_liquid150_action_path_coverage_20261109_v2"
EXPECTED_PATH_ARCHIVE_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
SUPERSEDED_V1_ARCHIVE_SHA256 = "6c2c0b85af3271e3418d1bc8dbe11a7ced5b9498dc0dd055110c9315f9cb01b6"

INPUT_MANIFEST = "manifest.json"
SAMPLE_MEMBER = "sample_windows.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
TAIEX_MEMBER = "taiex_daily_raw.csv.gz"
ACTION_MEMBER = "corporate_action_factor_candidates.csv.gz"
ACTION_COVERAGE_MEMBER = "corporate_action_coverage_manifest.json"

OUTPUT_ARCHIVE_NAME = "arena_liquid150_action_path_coverage_v2.zip"
ACTION_ROWS_MEMBER = "action_factor_candidate_rows.csv.gz"
EVENT_GROUPS_MEMBER = "action_event_groups_in_path_universe.csv.gz"
SAMPLE_EVENTS_MEMBER = "sample_window_action_event_crosswalk.csv.gz"
SAMPLE_COVERAGE_MEMBER = "sample_window_action_coverage.csv.gz"
REPORT_MEMBER = "coverage_report.json"
README_MEMBER = "README.md"

ACTION_FIELDS = (
    "action_event_group_id",
    "symbol",
    "effective_date",
    "mapped_taiex_session_date",
    "event_session_mapping_status",
    "event_chain_id",
    "event_type",
    "action_label",
    "venue",
    "source_name",
    "source_event_id",
    "source_version",
    "available_at",
    "adjustment_factor",
    "factor_status",
    "rights_consideration_unknown",
    "pre_event_price",
    "official_reference_price",
    "event_day_raw_bar_status",
    "event_day_raw_ohlc_status",
    "event_day_volume_turnover_status",
    "event_identity_status",
    "source_coverage_status",
    "raw_fields_json",
)
GROUP_FIELDS = (
    "action_event_group_id",
    "symbol",
    "effective_date",
    "mapped_taiex_session_date",
    "event_session_mapping_status",
    "event_chain_id",
    "event_identity_status",
    "event_type_values_json",
    "action_label_values_json",
    "venue",
    "candidate_factor_row_count",
    "factor_status_values_json",
    "candidate_factor_values_json",
    "rights_consideration_unknown_any",
    "candidate_resolution_status",
    "source_names_json",
    "source_event_ids_json",
    "source_versions_json",
    "available_at_values_json",
    "event_day_raw_bar_status",
    "event_day_raw_ohlc_status",
    "event_day_volume_turnover_status",
    "source_coverage_completeness",
)
SAMPLE_EVENT_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "entry_date",
    "exit_date",
    "parent_label_status",
    "parent_action_event_count_holding20",
    "action_event_group_id",
    "effective_date",
    "mapped_taiex_session_date",
    "event_session_mapping_status",
    "event_chain_id",
    "candidate_factor_row_count",
    "source_event_ids_json",
    "captured_source_event_id_count",
    "candidate_resolution_status",
    "rights_consideration_unknown_any",
    "event_day_raw_bar_status",
    "source_coverage_completeness",
    "adjustment_applied",
)
SAMPLE_COVERAGE_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
    "parent_action_event_count_holding20",
    "captured_action_event_group_count",
    "captured_factor_candidate_row_count",
    "captured_source_event_id_count",
    "eligible_factor_candidate_group_count",
    "rights_unknown_group_count",
    "ambiguous_or_unavailable_group_count",
    "event_day_bar_missing_or_invalid_group_count",
    "parent_event_count_equals_captured_source_event_id_count",
    "source_coverage_completeness",
    "action_adjustment_applied",
    "action_path_candidate_status",
)
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"
ELIGIBLE_GROUP_STATUSES = {
    "unique_available_factor_candidate",
    "multiple_source_candidates_same_factor",
}


class BundleBuildError(ValueError):
    """來源封裝、資料鍵或輸出契約不符合要求。"""


class DigestWriter:
    """在 ZIP member 串流寫入時同時計算 SHA-256。"""

    def __init__(self, raw: Any) -> None:
        self.raw = raw
        self.digest = hashlib.sha256()
        self.byte_count = 0

    def write(self, value: bytes) -> int:
        self.digest.update(value)
        self.byte_count += len(value)
        return self.raw.write(value)

    def flush(self) -> None:
        self.raw.flush()

    def writable(self) -> bool:
        return True


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json_member(archive: ZipFile, member: str) -> dict[str, Any]:
    try:
        with archive.open(member, "r") as raw:
            with io.TextIOWrapper(raw, encoding="utf-8") as text:
                value = json.load(text)
    except KeyError as exc:
        raise BundleBuildError(f"parent_member_missing:{member}") from exc
    if not isinstance(value, dict):
        raise BundleBuildError(f"json_member_not_object:{member}")
    return value


def _open_gzip_csv(archive: ZipFile, member: str) -> _GzipCsvContext:
    try:
        raw = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"parent_member_missing:{member}") from exc
    gzip_stream = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(gzip_stream, encoding="utf-8-sig", newline="")
    return _GzipCsvContext(raw, gzip_stream, text)


class _GzipCsvContext:
    def __init__(self, raw: Any, compressed: gzip.GzipFile, text: TextIO) -> None:
        self.raw = raw
        self.compressed = compressed
        self.text = text

    def __enter__(self) -> TextIO:
        return self.text

    def __exit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.text.close()
        self.compressed.close()
        self.raw.close()


def _write_gzip_csv(
    archive: ZipFile,
    member: str,
    fields: tuple[str, ...],
    rows: Iterator[dict[str, Any]],
) -> dict[str, Any]:
    raw = archive.open(member, "w", force_zip64=True)
    digest_writer = DigestWriter(raw)
    compressed = gzip.GzipFile(filename="", mode="wb", fileobj=digest_writer, mtime=0)
    text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
    writer = csv.DictWriter(text, fieldnames=fields, extrasaction="raise", lineterminator="\n")
    row_count = 0
    try:
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            row_count += 1
        text.flush()
    finally:
        text.close()
        raw.close()
    return {"sha256": digest_writer.digest.hexdigest(), "stored_bytes": digest_writer.byte_count, "row_count": row_count}


def _write_bytes_member(archive: ZipFile, member: str, value: bytes) -> dict[str, Any]:
    digest = hashlib.sha256(value).hexdigest()
    with archive.open(member, "w", force_zip64=True) as stream:
        stream.write(value)
    return {"sha256": digest, "stored_bytes": len(value)}


def _truth(value: Any) -> bool:
    return str(value or "").strip().lower() in {"true", "1", "yes", "y"}


def _as_int(value: Any, field: str) -> int:
    try:
        return int(str(value or "0").strip() or "0")
    except ValueError as exc:
        raise BundleBuildError(f"invalid_integer:{field}:{value}") from exc


def _decimal_text(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = Decimal(text)
    except InvalidOperation:
        return None
    if not parsed.is_finite() or parsed <= 0:
        return None
    return format(parsed, "f")


def _event_chain_id(row: dict[str, str]) -> str:
    try:
        details = json.loads(row.get("raw_fields_json") or "{}")
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(details, dict):
        return ""
    return str(details.get("event_chain_id") or "").strip()


def _event_key(row: dict[str, str], chain_id: str) -> tuple[str, ...]:
    base = (
        str(row.get("symbol") or "").strip(),
        str(row.get("effective_date") or "").strip(),
        str(row.get("venue") or "").strip(),
    )
    if chain_id:
        return (*base, "chain", chain_id)
    return (
        *base,
        "fallback",
        str(row.get("source_name") or "").strip(),
        str(row.get("source_version") or "").strip(),
        str(row.get("source_event_id") or "").strip(),
        str(row.get("event_type") or "").strip(),
        str(row.get("action_label") or "").strip(),
    )


def _event_group_id(key: tuple[str, ...]) -> str:
    stable = "\x1f".join(key).encode("utf-8")
    return "action-" + hashlib.sha256(stable).hexdigest()[:24]


def _group_status(rows: list[dict[str, str]]) -> tuple[str, list[str]]:
    values = sorted({value for row in rows if (value := _decimal_text(row.get("adjustment_factor")))})
    statuses = {str(row.get("factor_status") or "").strip().lower() for row in rows}
    rights_unknown = any(_truth(row.get("rights_consideration_unknown")) for row in rows)
    has_invalid_value = any(_decimal_text(row.get("adjustment_factor")) is None for row in rows)
    if rights_unknown:
        status = "rights_consideration_unknown"
    elif len(values) > 1:
        status = "conflicting_candidate_factor_values"
    elif statuses != {"available"} or has_invalid_value:
        status = "factor_unavailable_or_invalid"
    elif len(rows) == 1:
        status = "unique_available_factor_candidate"
    else:
        status = "multiple_source_candidates_same_factor"
    return status, values


def _json_list(values: set[str] | list[str]) -> str:
    return json.dumps(sorted(values), ensure_ascii=False, separators=(",", ":"))


def _read_samples(archive: ZipFile) -> tuple[list[dict[str, str]], dict[str, list[dict[str, Any]]]]:
    samples: list[dict[str, str]] = []
    seen: set[str] = set()
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with _open_gzip_csv(archive, SAMPLE_MEMBER) as text:
        reader = csv.DictReader(text)
        required = {"sample_id", "symbol", "decision_date", "decision_at", "entry_date", "exit_date", "label_available_at", "label_status", "action_event_count_holding20"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise BundleBuildError("sample_window_required_columns_missing")
        for row in reader:
            sample_id = str(row.get("sample_id") or "").strip()
            symbol = str(row.get("symbol") or "").strip()
            if not sample_id or not symbol or sample_id in seen:
                raise BundleBuildError(f"invalid_or_duplicate_sample_key:{sample_id}")
            seen.add(sample_id)
            samples.append(row)
            entry = str(row.get("entry_date") or "").strip()
            exit_date = str(row.get("exit_date") or "").strip()
            if entry and exit_date:
                if len(entry) != 10 or len(exit_date) != 10 or exit_date < entry:
                    raise BundleBuildError(f"invalid_sample_window_dates:{sample_id}")
                by_symbol[symbol].append({"row": row, "entry_date": entry, "exit_date": exit_date})
    for symbol, windows in by_symbol.items():
        windows.sort(key=lambda item: (item["entry_date"], item["exit_date"], item["row"]["sample_id"]))
        entries = [item["entry_date"] for item in windows]
        exits = [item["exit_date"] for item in windows]
        if entries != sorted(entries) or exits != sorted(exits):
            raise BundleBuildError(f"non_monotonic_sample_window_dates:{symbol}")
    return samples, by_symbol


def _read_taiex_sessions(archive: ZipFile) -> list[str]:
    sessions: list[str] = []
    with _open_gzip_csv(archive, TAIEX_MEMBER) as text:
        reader = csv.DictReader(text)
        if not reader.fieldnames or "date" not in reader.fieldnames:
            raise BundleBuildError("taiex_calendar_required_date_column_missing")
        for row in reader:
            date = str(row.get("date") or "").strip()
            if len(date) != 10:
                raise BundleBuildError(f"invalid_taiex_session_date:{date}")
            sessions.append(date)
    if not sessions or sessions != sorted(set(sessions)):
        raise BundleBuildError("taiex_calendar_empty_duplicate_or_unsorted")
    return sessions


def _read_action_groups(
    archive: ZipFile,
    universe: set[str],
    taiex_sessions: list[str],
) -> tuple[dict[str, dict[str, Any]], dict[tuple[str, str], list[dict[str, str]]], dict[str, int]]:
    grouped_rows: dict[str, list[dict[str, str]]] = defaultdict(list)
    group_keys: dict[str, tuple[str, ...]] = {}
    rows_seen = 0
    factor_status_counts: Counter[str] = Counter()
    with _open_gzip_csv(archive, ACTION_MEMBER) as text:
        reader = csv.DictReader(text)
        required = {"symbol", "effective_date", "adjustment_factor", "factor_status", "venue", "source_name", "source_event_id", "source_version", "available_at", "rights_consideration_unknown", "raw_fields_json"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise BundleBuildError("action_factor_required_columns_missing")
        for row in reader:
            rows_seen += 1
            factor_status_counts[str(row.get("factor_status") or "").strip() or "missing"] += 1
            symbol = str(row.get("symbol") or "").strip()
            if symbol not in universe:
                continue
            effective_date = str(row.get("effective_date") or "").strip()
            if len(effective_date) != 10:
                raise BundleBuildError(f"invalid_action_effective_date:{symbol}:{effective_date}")
            session_index = bisect_left(taiex_sessions, effective_date)
            if session_index == len(taiex_sessions):
                mapped_session = ""
                mapping_status = "outside_taiex_calendar_span"
            elif taiex_sessions[session_index] == effective_date:
                mapped_session = effective_date
                mapping_status = "exact_taiex_session"
            else:
                mapped_session = taiex_sessions[session_index]
                mapping_status = "mapped_to_next_taiex_session"
            chain_id = _event_chain_id(row)
            key = _event_key(row, chain_id)
            group_id = _event_group_id(key)
            group_keys[group_id] = key
            enriched = dict(row)
            enriched["action_event_group_id"] = group_id
            enriched["event_chain_id"] = chain_id
            enriched["event_identity_status"] = "event_chain_id_present" if chain_id else "fallback_source_tuple_only"
            enriched["mapped_taiex_session_date"] = mapped_session
            enriched["event_session_mapping_status"] = mapping_status
            grouped_rows[group_id].append(enriched)

    groups: dict[str, dict[str, Any]] = {}
    by_symbol_date: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for group_id, rows in grouped_rows.items():
        key = group_keys[group_id]
        symbol, effective_date, venue = key[:3]
        chain_id = key[4] if len(key) >= 5 and key[3] == "chain" else ""
        candidate_status, factor_values = _group_status(rows)
        group = {
            "action_event_group_id": group_id,
            "symbol": symbol,
            "effective_date": effective_date,
            "mapped_taiex_session_date": rows[0]["mapped_taiex_session_date"],
            "event_session_mapping_status": rows[0]["event_session_mapping_status"],
            "event_chain_id": chain_id,
            "event_identity_status": "event_chain_id_present" if chain_id else "fallback_source_tuple_only",
            "venue": venue,
            "rows": rows,
            "factor_values": factor_values,
            "candidate_resolution_status": candidate_status,
            "rights_consideration_unknown_any": any(_truth(row.get("rights_consideration_unknown")) for row in rows),
        }
        if any(
            row["mapped_taiex_session_date"] != group["mapped_taiex_session_date"]
            or row["event_session_mapping_status"] != group["event_session_mapping_status"]
            for row in rows
        ):
            raise BundleBuildError(f"inconsistent_taiex_mapping_within_event_group:{group_id}")
        groups[group_id] = group
        if group["mapped_taiex_session_date"]:
            by_symbol_date[(symbol, group["mapped_taiex_session_date"])].append(group)
    return groups, by_symbol_date, {"all_source_rows": rows_seen, **{f"factor_status:{key}": value for key, value in sorted(factor_status_counts.items())}}


def _read_event_day_bars(archive: ZipFile, event_keys: set[tuple[str, str]]) -> tuple[dict[tuple[str, str], dict[str, Any]], int]:
    bar_rows: dict[tuple[str, str], list[tuple[str, str]]] = defaultdict(list)
    rows_seen = 0
    with _open_gzip_csv(archive, PRICE_MEMBER) as text:
        reader = csv.DictReader(text)
        required = {"date", "symbol", "raw_ohlc_status", "volume_turnover_status"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise BundleBuildError("daily_price_required_columns_missing")
        for row in reader:
            rows_seen += 1
            key = (str(row.get("symbol") or "").strip(), str(row.get("date") or "").strip())
            if key in event_keys:
                bar_rows[key].append((str(row.get("raw_ohlc_status") or ""), str(row.get("volume_turnover_status") or "")))
    results: dict[tuple[str, str], dict[str, Any]] = {}
    for key in event_keys:
        rows = bar_rows.get(key, [])
        if not rows:
            results[key] = {"bar_status": "event_day_bar_missing", "ohlc_status": "missing", "volume_status": "missing"}
        elif len(rows) > 1:
            results[key] = {"bar_status": "duplicate_event_day_price_rows", "ohlc_status": "duplicate", "volume_status": "duplicate"}
        else:
            ohlc, volume = rows[0]
            results[key] = {
                "bar_status": "event_day_bar_present" if ohlc == "complete_positive_raw_ohlc" else "event_day_bar_present_ohlc_incomplete",
                "ohlc_status": ohlc,
                "volume_status": volume,
            }
    return results, rows_seen


def _group_output(group: dict[str, Any], bar: dict[str, Any]) -> dict[str, Any]:
    rows = group["rows"]
    return {
        "action_event_group_id": group["action_event_group_id"],
        "symbol": group["symbol"],
        "effective_date": group["effective_date"],
        "mapped_taiex_session_date": group["mapped_taiex_session_date"],
        "event_session_mapping_status": group["event_session_mapping_status"],
        "event_chain_id": group["event_chain_id"],
        "event_identity_status": group["event_identity_status"],
        "event_type_values_json": _json_list({str(row.get("event_type") or "") for row in rows}),
        "action_label_values_json": _json_list({str(row.get("action_label") or "") for row in rows}),
        "venue": group["venue"],
        "candidate_factor_row_count": len(rows),
        "factor_status_values_json": _json_list({str(row.get("factor_status") or "") for row in rows}),
        "candidate_factor_values_json": json.dumps(group["factor_values"], ensure_ascii=False, separators=(",", ":")),
        "rights_consideration_unknown_any": str(group["rights_consideration_unknown_any"]).lower(),
        "candidate_resolution_status": group["candidate_resolution_status"],
        "source_names_json": _json_list({str(row.get("source_name") or "") for row in rows}),
        "source_event_ids_json": _json_list({
            str(row.get("source_event_id") or "").strip()
            for row in rows
            if str(row.get("source_event_id") or "").strip()
        }),
        "source_versions_json": _json_list({str(row.get("source_version") or "") for row in rows}),
        "available_at_values_json": _json_list({str(row.get("available_at") or "") for row in rows}),
        "event_day_raw_bar_status": bar["bar_status"],
        "event_day_raw_ohlc_status": bar["ohlc_status"],
        "event_day_volume_turnover_status": bar["volume_status"],
        "source_coverage_completeness": "partial_source_scope_completeness_unknown",
    }


def _action_rows(groups: dict[str, dict[str, Any]], bars: dict[tuple[str, str], dict[str, Any]]) -> Iterator[dict[str, Any]]:
    for group_id in sorted(groups, key=lambda value: (groups[value]["effective_date"], groups[value]["symbol"], value)):
        group = groups[group_id]
        bar = _bar_for_group(group, bars)
        for row in sorted(group["rows"], key=lambda item: (item.get("source_name", ""), item.get("source_version", ""), item.get("source_event_id", ""))):
            yield {
                **{field: row.get(field, "") for field in (
                    "symbol", "effective_date", "event_type", "adjustment_factor", "factor_status",
                    "rights_consideration_unknown", "venue", "source_name", "source_event_id",
                    "source_version", "available_at", "pre_event_price", "official_reference_price",
                    "action_label", "raw_fields_json",
                )},
                "action_event_group_id": group_id,
                "event_chain_id": group["event_chain_id"],
                "mapped_taiex_session_date": group["mapped_taiex_session_date"],
                "event_session_mapping_status": group["event_session_mapping_status"],
                "event_day_raw_bar_status": bar["bar_status"],
                "event_day_raw_ohlc_status": bar["ohlc_status"],
                "event_day_volume_turnover_status": bar["volume_status"],
                "event_identity_status": group["event_identity_status"],
                "source_coverage_status": "partial_source_scope_completeness_unknown",
            }


def _bar_for_group(group: dict[str, Any], bars: dict[tuple[str, str], dict[str, Any]]) -> dict[str, Any]:
    mapped_date = str(group.get("mapped_taiex_session_date") or "")
    if not mapped_date:
        return {
            "bar_status": "outside_taiex_calendar_span",
            "ohlc_status": "outside_calendar",
            "volume_status": "outside_calendar",
        }
    return bars[(group["symbol"], mapped_date)]


def _sample_event_rows(
    samples: list[dict[str, str]],
    windows_by_symbol: dict[str, list[dict[str, Any]]],
    groups_by_symbol_date: dict[tuple[str, str], list[dict[str, Any]]],
    group_outputs: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]], Counter[str]]:
    events: list[dict[str, Any]] = []
    groups_by_sample: dict[str, list[dict[str, Any]]] = defaultdict(list)
    windows_by_sample: dict[str, dict[str, str]] = {}
    for sample in samples:
        windows_by_sample[sample["sample_id"]] = sample
    group_hit_counts: Counter[str] = Counter()
    for (symbol, mapped_session), groups in sorted(groups_by_symbol_date.items()):
        symbol_windows = windows_by_symbol.get(symbol, [])
        if not symbol_windows:
            continue
        entry_dates = [item["entry_date"] for item in symbol_windows]
        exit_dates = [item["exit_date"] for item in symbol_windows]
        left = bisect_left(exit_dates, mapped_session)
        right = bisect_left(entry_dates, mapped_session)
        for item in symbol_windows[left:right]:
            if not (item["entry_date"] < mapped_session <= item["exit_date"]):
                continue
            sample = item["row"]
            for group in groups:
                group_id = group["action_event_group_id"]
                group_output = group_outputs[group_id]
                events.append(
                    {
                        "sample_id": sample["sample_id"],
                        "symbol": symbol,
                        "decision_date": sample.get("decision_date", ""),
                        "entry_date": item["entry_date"],
                        "exit_date": item["exit_date"],
                        "parent_label_status": sample.get("label_status", ""),
                        "parent_action_event_count_holding20": sample.get("action_event_count_holding20", ""),
                        "action_event_group_id": group_id,
                        "effective_date": group["effective_date"],
                        "mapped_taiex_session_date": mapped_session,
                        "event_session_mapping_status": group["event_session_mapping_status"],
                        "event_chain_id": group["event_chain_id"],
                        "candidate_factor_row_count": group_output["candidate_factor_row_count"],
                        "source_event_ids_json": group_output["source_event_ids_json"],
                        "captured_source_event_id_count": len({
                            str(row.get("source_event_id") or "").strip()
                            for row in group["rows"]
                            if str(row.get("source_event_id") or "").strip()
                        }),
                        "candidate_resolution_status": group["candidate_resolution_status"],
                        "rights_consideration_unknown_any": group_output["rights_consideration_unknown_any"],
                        "event_day_raw_bar_status": group_output["event_day_raw_bar_status"],
                        "source_coverage_completeness": "partial_source_scope_completeness_unknown",
                        "adjustment_applied": "false",
                    }
                )
                groups_by_sample[sample["sample_id"]].append(group)
                group_hit_counts[group_id] += 1
    return events, groups_by_sample, group_hit_counts


def _sample_coverage_rows(
    samples: list[dict[str, str]],
    groups_by_sample: dict[str, list[dict[str, Any]]],
    group_outputs: dict[str, dict[str, Any]],
) -> Iterator[dict[str, Any]]:
    for sample in samples:
        sample_id = sample["sample_id"]
        groups = groups_by_sample.get(sample_id, [])
        parent_count = _as_int(sample.get("action_event_count_holding20"), "action_event_count_holding20")
        eligible = sum(group["candidate_resolution_status"] in ELIGIBLE_GROUP_STATUSES for group in groups)
        rights_unknown = sum(bool(group["rights_consideration_unknown_any"]) for group in groups)
        ambiguous = sum(
            not bool(group["rights_consideration_unknown_any"])
            and group["candidate_resolution_status"] not in ELIGIBLE_GROUP_STATUSES
            for group in groups
        )
        missing_bar = sum(group_outputs[group["action_event_group_id"]]["event_day_raw_bar_status"] != "event_day_bar_present" for group in groups)
        captured_source_event_ids = {
            str(row.get("source_event_id") or "").strip()
            for group in groups
            for row in group["rows"]
            if str(row.get("source_event_id") or "").strip()
        }
        if not sample.get("entry_date") or not sample.get("exit_date"):
            status = "immature_window_outside_captured_calendar"
        elif not groups:
            status = "no_captured_event_source_scope_incomplete"
        elif rights_unknown:
            status = "captured_rights_consideration_unknown"
        elif ambiguous or missing_bar:
            status = "captured_event_factor_or_event_day_bar_unresolved"
        else:
            status = "captured_event_factor_candidate_present_source_completeness_unknown"
        yield {
            "sample_id": sample_id,
            "symbol": sample.get("symbol", ""),
            "decision_date": sample.get("decision_date", ""),
            "decision_at": sample.get("decision_at", ""),
            "entry_date": sample.get("entry_date", ""),
            "exit_date": sample.get("exit_date", ""),
            "label_available_at": sample.get("label_available_at", ""),
            "label_status": sample.get("label_status", ""),
            "parent_action_event_count_holding20": parent_count,
            "captured_action_event_group_count": len(groups),
            "captured_factor_candidate_row_count": sum(group_outputs[group["action_event_group_id"]]["candidate_factor_row_count"] for group in groups),
            "captured_source_event_id_count": len(captured_source_event_ids),
            "eligible_factor_candidate_group_count": eligible,
            "rights_unknown_group_count": rights_unknown,
            "ambiguous_or_unavailable_group_count": ambiguous,
            "event_day_bar_missing_or_invalid_group_count": missing_bar,
            "parent_event_count_equals_captured_source_event_id_count": str(parent_count == len(captured_source_event_ids)).lower(),
            "source_coverage_completeness": "partial_source_scope_completeness_unknown",
            "action_adjustment_applied": "false",
            "action_path_candidate_status": status,
        }


def _readme(parent_sha: str, report: dict[str, Any]) -> bytes:
    counts = report["counts"]
    text = (
        "# Arena Top-150 action/path event coverage candidate v2\n\n"
        f"Input raw-path ZIP SHA-256: `{parent_sha}`.\n\n"
        "This package crosswalks the immutable v8 sample windows, raw daily prices, and the factor-event candidate rows already carried by the raw-path parent. It does not apply factors, calculate adjusted prices, change labels, or establish complete corporate-action coverage.\n\n"
        f"It supersedes v1 archive SHA-256 `{SUPERSEDED_V1_ARCHIVE_SHA256}` because v1 included the entry date in holding-window event matches and reconciled parent counts at the event-group grain rather than distinct source-event IDs.\n\n"
        f"- Sample windows: {counts['sample_windows']:,}; symbols: {counts['symbols']:,}.\n"
        f"- Parent factor rows across all symbols: {counts['parent_action_factor_rows_all_symbols']:,}; rows in path symbols: {counts['action_factor_rows_in_path_universe']:,}.\n"
        f"- Distinct candidate event groups in path symbols: {counts['action_event_groups_in_path_universe']:,}.\n"
        f"- Sample-window/event crosswalk rows: {counts['sample_window_event_crosswalk_rows']:,}.\n"
        f"- Windows with at least one captured event group: {counts['sample_windows_with_captured_event_group']:,}.\n\n"
        "`no_captured_event_source_scope_incomplete` means only that the packaged source subset had no matching row. It does not mean no event occurred and never implies factor=1. A raw event-day bar match is likewise only a date/issuer key match, not proof that the event terms are exhaustive or the path is total return.\n\n"
        "The source coverage manifest explicitly excludes or does not claim exhaustive coverage for several capital reduction, split/reverse-split, and face-value-change categories. All output rows preserve `source_coverage_completeness=partial_source_scope_completeness_unknown`; this artifact is target/outcome audit metadata and must not be used as a model feature or as a tradability flag.\n\n"
        "Events are mapped to the exact or next TAIEX session, matching the parent v10 session resolution. Holding-window matches use `entry_date < mapped_taiex_session_date <= exit_date`. Parent counts reconcile to distinct non-empty `source_event_id` values; event-chain groups remain a separate audit grain.\n\n"
        "No adjusted path was generated and `label_comparability_gate_passed=false`. Rights consideration, unobserved action types, price-basis comparability, daily limits/halts, fills, costs, and benchmark total-return basis remain unresolved. The package is local-only; no formal DB write, training, or cloud upload was performed.\n"
    )
    return text.encode("utf-8")


def _validate_output(archive_path: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    checks = 0
    with ZipFile(archive_path, "r") as archive:
        bad = archive.testzip()
        if bad is not None:
            raise BundleBuildError(f"output_zip_crc_failed:{bad}")
        checks += 1
        loaded = _read_json_member(archive, INPUT_MANIFEST)
        checks += 1
        if loaded.get("schema_version") != manifest.get("schema_version"):
            raise BundleBuildError("output_manifest_schema_mismatch")
        checks += 1
        for member, record in manifest["artifact_hashes"].items():
            if _sha256_member(archive, member) != record["sha256"]:
                raise BundleBuildError(f"output_member_hash_mismatch:{member}")
            checks += 1
        for member in (ACTION_ROWS_MEMBER, EVENT_GROUPS_MEMBER, SAMPLE_EVENTS_MEMBER, SAMPLE_COVERAGE_MEMBER):
            expected = manifest["artifact_hashes"][member]["row_count"]
            with _open_gzip_csv(archive, member) as text:
                reader = csv.DictReader(text)
                if not reader.fieldnames:
                    raise BundleBuildError(f"output_csv_header_missing:{member}")
                rows = sum(1 for _ in reader)
            if rows != expected:
                raise BundleBuildError(f"output_csv_row_count_mismatch:{member}:{rows}:{expected}")
            checks += 1
        for member in (REPORT_MEMBER, README_MEMBER):
            if member not in archive.namelist():
                raise BundleBuildError(f"required_output_member_missing:{member}")
            checks += 1
    return {"status": "PASS", "checks": checks, "zip_crc": "PASS", "member_hashes": "PASS", "csv_row_counts": "PASS"}


def build(args: argparse.Namespace) -> dict[str, Any]:
    parent_path = args.path_zip.resolve()
    output_dir = args.output_dir.absolute()
    try:
        relative_output = output_dir.relative_to(ROOT)
    except ValueError as exc:
        raise BundleBuildError("output_must_be_inside_repository_output_junction") from exc
    if not relative_output.parts or relative_output.parts[0] != "output":
        raise BundleBuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise BundleBuildError(f"output_directory_already_exists:{output_dir}")
    if not parent_path.is_file():
        raise BundleBuildError("parent_path_archive_missing")
    parent_sha = _sha256_file(parent_path)
    if parent_sha != EXPECTED_PATH_ARCHIVE_SHA256:
        raise BundleBuildError("parent_path_archive_hash_mismatch")

    temp_dir = output_dir.with_name(output_dir.name + ".tmp-" + uuid.uuid4().hex[:12])
    if temp_dir.exists():
        raise BundleBuildError("temporary_output_directory_already_exists")
    temp_dir.mkdir(parents=False)
    temp_archive = temp_dir / OUTPUT_ARCHIVE_NAME

    with ZipFile(parent_path, "r") as parent:
        if parent.testzip() is not None:
            raise BundleBuildError("parent_path_zip_crc_failed")
        parent_manifest = _read_json_member(parent, INPUT_MANIFEST)
        if parent_manifest.get("schema_version") != "baldr.arena.liquid150_forward_price_path_candidate.v1":
            raise BundleBuildError("unexpected_parent_path_schema")
        parent_artifacts = parent_manifest.get("artifact_hashes", {})
        for member in (SAMPLE_MEMBER, PRICE_MEMBER, TAIEX_MEMBER, ACTION_MEMBER, ACTION_COVERAGE_MEMBER):
            expected = parent_artifacts.get(member, {}).get("sha256")
            if not expected or _sha256_member(parent, member) != expected:
                raise BundleBuildError(f"parent_member_hash_mismatch:{member}")
        source_coverage = _read_json_member(parent, ACTION_COVERAGE_MEMBER)
        if source_coverage.get("status") != "validated_candidate_source_scope":
            raise BundleBuildError("unexpected_action_source_coverage_status")

        samples, windows_by_symbol = _read_samples(parent)
        universe = {str(row["symbol"]).strip() for row in samples}
        taiex_sessions = _read_taiex_sessions(parent)
        groups, groups_by_symbol_date, factor_source_counts = _read_action_groups(parent, universe, taiex_sessions)
        event_keys = {
            (group["symbol"], group["mapped_taiex_session_date"])
            for group in groups.values()
            if group["mapped_taiex_session_date"]
        }
        bars, daily_rows_scanned = _read_event_day_bars(parent, event_keys)
        group_outputs = {group_id: _group_output(group, _bar_for_group(group, bars)) for group_id, group in groups.items()}
        sample_events, groups_by_sample, group_hit_counts = _sample_event_rows(
            samples, windows_by_symbol, groups_by_symbol_date, group_outputs
        )

        label_counts = Counter(str(row.get("label_status") or "missing") for row in samples)
        window_status_counts: Counter[str] = Counter()
        parent_event_match_counts: Counter[str] = Counter()
        for row in _sample_coverage_rows(samples, groups_by_sample, group_outputs):
            window_status_counts[str(row["action_path_candidate_status"])] += 1
            parent_event_match_counts[str(row["parent_event_count_equals_captured_source_event_id_count"])] += 1

        action_row_count = sum(len(group["rows"]) for group in groups.values())
        affected_sample_ids = set(groups_by_sample)
        windows_with_event_bar_missing_or_invalid = sum(
            1
            for sample_id, matched_groups in groups_by_sample.items()
            if any(group_outputs[group["action_event_group_id"]]["event_day_raw_bar_status"] != "event_day_bar_present" for group in matched_groups)
        )
        counts = {
            "sample_windows": len(samples),
            "symbols": len(universe),
            "parent_action_factor_rows_all_symbols": factor_source_counts["all_source_rows"],
            "action_factor_rows_in_path_universe": action_row_count,
            "action_factor_source_status_counts": {key.removeprefix("factor_status:"): value for key, value in factor_source_counts.items() if key.startswith("factor_status:")},
            "action_event_groups_in_path_universe": len(groups),
            "action_event_session_mapping_status_counts": dict(Counter(group["event_session_mapping_status"] for group in groups.values())),
            "action_event_groups_with_event_day_bar_present": sum(group_outputs[group_id]["event_day_raw_bar_status"] == "event_day_bar_present" for group_id in group_outputs),
            "action_event_groups_with_event_day_bar_missing_or_invalid": sum(group_outputs[group_id]["event_day_raw_bar_status"] != "event_day_bar_present" for group_id in group_outputs),
            "sample_window_event_crosswalk_rows": len(sample_events),
            "sample_windows_with_captured_event_group": len(affected_sample_ids),
            "sample_windows_with_no_captured_event_group": len(samples) - len(affected_sample_ids),
            "sample_windows_with_event_bar_missing_or_invalid": windows_with_event_bar_missing_or_invalid,
            "parent_action_event_count_match_counts": dict(parent_event_match_counts),
            "sample_window_action_path_status_counts": dict(window_status_counts),
            "sample_label_status_counts": dict(label_counts),
            "daily_price_rows_scanned_for_event_day_join": daily_rows_scanned,
        }
        report = {
            "schema_version": "baldr.arena.action_path_coverage_report.v2",
            "status": "candidate_event_crosswalk_source_completeness_unknown",
            "parent_path_archive_sha256": parent_sha,
            "source_action_coverage_status": source_coverage.get("status"),
            "source_coverage_completeness": "partial_source_scope_completeness_unknown",
            "source_coverage_limitations": source_coverage.get("limitations", []),
            "counts": counts,
            "qualification": {
                "action_adjustment_applied": False,
                "adjusted_daily_path_generated": False,
                "source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "absence_of_captured_event_implies_factor_one": False,
                "formal_database_written": False,
                "training_performed": False,
                "cloud_upload_performed": False,
            },
            "interpretation": [
                "This artifact joins captured factor candidates to raw-path windows and event-day bars only; it does not establish exhaustive event coverage.",
                "Parent label action-event counts are compared with distinct non-empty source_event_id counts in the same mapped holding window; event-chain groups and source-event IDs are separate grains.",
                "Action effective dates map to the exact or next TAIEX session, matching the parent v10 session resolver; an event on entry_date is excluded and events through exit_date are included.",
                "A missing event factor row is unknown and must not be interpreted as factor=1 or no corporate action.",
                "An event-day raw bar match does not prove correct issuer episode, complete action terms, action-adjusted price basis, or tradability.",
                "Current specification §2.2's comparable-label contract remains unmet until action-factor completeness, source price basis, benchmark basis, and date/version lineage are confirmed.",
            ],
        }

        artifacts: dict[str, dict[str, Any]] = {}
        with ZipFile(temp_archive, "w", compression=ZIP_STORED, allowZip64=True) as output:
            artifacts[ACTION_ROWS_MEMBER] = _write_gzip_csv(output, ACTION_ROWS_MEMBER, ACTION_FIELDS, _action_rows(groups, bars))
            group_iter = (
                _group_output(groups[group_id], _bar_for_group(groups[group_id], bars))
                for group_id in sorted(groups, key=lambda value: (groups[value]["effective_date"], groups[value]["symbol"], value))
            )
            artifacts[EVENT_GROUPS_MEMBER] = _write_gzip_csv(output, EVENT_GROUPS_MEMBER, GROUP_FIELDS, group_iter)
            artifacts[SAMPLE_EVENTS_MEMBER] = _write_gzip_csv(output, SAMPLE_EVENTS_MEMBER, SAMPLE_EVENT_FIELDS, iter(sample_events))
            artifacts[SAMPLE_COVERAGE_MEMBER] = _write_gzip_csv(
                output,
                SAMPLE_COVERAGE_MEMBER,
                SAMPLE_COVERAGE_FIELDS,
                _sample_coverage_rows(samples, groups_by_sample, group_outputs),
            )
            report_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            artifacts[REPORT_MEMBER] = _write_bytes_member(output, REPORT_MEMBER, report_bytes)
            artifacts[README_MEMBER] = _write_bytes_member(output, README_MEMBER, _readme(parent_sha, report))
            manifest = {
                "schema_version": "baldr.arena.liquid150_action_path_coverage_candidate.v2",
                "status": "candidate_event_crosswalk_source_completeness_unknown",
                "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "purpose": "Crosswalk captured corporate-action factor candidates with immutable v8 raw-price-path windows and event-day price bars.",
                "supersedes_v1": {
                    "archive_sha256": SUPERSEDED_V1_ARCHIVE_SHA256,
                    "reason": [
                        "v1 included the entry date in holding-window event matches",
                        "v1 reconciled parent action counts to event-chain groups instead of distinct source_event_id values",
                    ],
                },
                "parent_path_archive": {
                    "path": str(PATH_ARCHIVE.relative_to(ROOT)).replace("\\", "/"),
                    "sha256": parent_sha,
                    "schema_version": parent_manifest.get("schema_version"),
                    "member_hashes": {member: parent_artifacts[member]["sha256"] for member in (SAMPLE_MEMBER, PRICE_MEMBER, TAIEX_MEMBER, ACTION_MEMBER, ACTION_COVERAGE_MEMBER)},
                },
                "source_action_coverage": {
                    "status": source_coverage.get("status"),
                    "coverage_start": source_coverage.get("coverage_start"),
                    "coverage_through": source_coverage.get("coverage_through"),
                    "limitation_count": len(source_coverage.get("limitations", [])),
                    "limitations": source_coverage.get("limitations", []),
                },
                "event_join_contract": {
                    "event_to_path_key": "symbol + effective_date mapped to exact or next TAIEX session using bisect_left",
                    "window_match": "entry_date < mapped_taiex_session_date <= exit_date",
                    "event_identity": "symbol + effective_date + venue + raw_fields_json.event_chain_id; fallback preserves source name/version/event id/type/action label",
                    "parent_count_reconciliation": "distinct non-empty source_event_id values within mapped holding window; event-chain group count is reported separately",
                    "daily_bar_join": "symbol + mapped_taiex_session_date",
                    "event_day_price_status_is_not_tradability": True,
                },
                "qualification": report["qualification"],
                "counts": counts,
                "artifact_hashes": artifacts,
            }
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            manifest_artifact = _write_bytes_member(output, INPUT_MANIFEST, manifest_bytes)

    validation = _validate_output(temp_archive, manifest)
    archive_sha = _sha256_file(temp_archive)
    receipt = {
        "schema_version": "baldr.arena.action_path_coverage_build_receipt.v2",
        "status": validation["status"],
        "archive": OUTPUT_ARCHIVE_NAME,
        "archive_sha256": archive_sha,
        "archive_bytes": temp_archive.stat().st_size,
        "manifest_sha256": manifest_artifact["sha256"],
        "validation": validation,
        "output_directory": str(output_dir),
        "build_staging_directory_name": temp_dir.name,
        "parent_path_archive_sha256": parent_sha,
        "formal_database_written": False,
        "parent_package_modified": False,
        "labels_modified": False,
        "adjustment_applied": False,
        "training_performed": False,
        "cloud_upload_performed": False,
    }
    (temp_dir / "build_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    temp_dir.rename(output_dir)
    return receipt


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path-zip", type=Path, default=PATH_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    try:
        result = build(_parse_args())
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
