from __future__ import annotations

"""封裝 v8 Top-150 候選樣本的唯讀日級原始價格路徑旁表。

本工具只讀取已保存的 v8 與 observed-population 原始輸入 ZIP，產生獨立
research candidate。它不修改父包或正式資料庫、不還原公司行動、不估算成本、
不推定停牌／漲跌停或可成交狀態，也不訓練或上傳資料。
"""

import argparse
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
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
RAW_INPUT_ARCHIVE = ROOT / "output/ml_arena_observed_population_inputs_20261108_v2/arena_observed_population_inputs.zip"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1"

EXPECTED_V8_ARCHIVE_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_RAW_INPUT_ARCHIVE_SHA256 = "6b693375af8d922f433d72d5704234b143e799ed726555b91b0b4fc0af534666"
EXPECTED_RAW_DAILY_MEMBER_SHA256 = "e710998ad7cbae63776607c87c4b5496ec6cfc729eea664d1d2433392bc7b1fc"
EXPECTED_TAIEX_MEMBER_SHA256 = "d2856ec9c892380f199f94d918d44eb3f5f6bd11abe26df6590588f1af2aec9f"
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"

V8_MATRIX_MEMBER = "arena_liquid150_dataset.csv.gz"
RAW_DAILY_MEMBER = "daily_prices_raw.csv.gz"
TAIEX_MEMBER = "taiex_daily_raw.csv.gz"
ACTION_MEMBER = "source_recovery/corporate_action_factors_all_sources.csv.gz"
ACTION_COVERAGE_MEMBER = "source_recovery/corporate_action_coverage_manifest.json"

OUTPUT_ARCHIVE_NAME = "arena_liquid150_forward_price_path_v1.zip"
SAMPLE_WINDOWS_MEMBER = "sample_windows.csv.gz"
DAILY_PRICES_MEMBER = "daily_prices_raw.csv.gz"
TAIEX_DAILY_MEMBER = "taiex_daily_raw.csv.gz"
ACTION_OUTPUT_MEMBER = "corporate_action_factor_candidates.csv.gz"
ACTION_COVERAGE_OUTPUT_MEMBER = "corporate_action_coverage_manifest.json"
REPORT_MEMBER = "path_coverage_report.json"
README_MEMBER = "README.md"

V8_SAMPLE_FIELDS = (
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "entry_date",
    "exit_date",
    "label_available_at",
    "label_status",
    "stock_action_factor_product_decimal",
    "action_event_count_holding20",
    "cost_policy_status",
    "execution_feasibility_status",
)
SAMPLE_WINDOW_FIELDS = (
    *V8_SAMPLE_FIELDS,
    "entry_session_index",
    "exit_session_index",
    "expected_inclusive_session_rows",
    "observed_raw_ohlc_sessions",
    "complete_positive_ohlc_sessions",
    "missing_daily_price_rows",
    "invalid_or_partial_ohlc_rows",
    "raw_price_path_status",
    "action_adjustment_status",
    "path_use_role",
)
DAILY_SOURCE_FIELDS = (
    "日期",
    "證券代號",
    "證券名稱",
    "成交股數",
    "成交筆數",
    "成交金額",
    "開盤價",
    "最高價",
    "最低價",
    "收盤價",
    "漲跌價差",
)
DAILY_OUTPUT_FIELDS = (
    "date",
    "symbol",
    "symbol_name",
    "volume_shares_raw",
    "trade_count_raw",
    "turnover_twd_raw",
    "open_raw_unadjusted",
    "high_raw_unadjusted",
    "low_raw_unadjusted",
    "close_raw_unadjusted",
    "price_change_raw",
    "raw_ohlc_status",
    "volume_turnover_status",
)
TAIEX_SOURCE_FIELDS = (
    "日期",
    "指數名稱",
    "開盤價",
    "最高價",
    "最低價",
    "收盤價",
    "成交量",
    "漲跌點數",
    "漲跌百分比",
)
TAIEX_OUTPUT_FIELDS = (
    "date",
    "index_name",
    "open_price_index_raw",
    "high_price_index_raw",
    "low_price_index_raw",
    "close_price_index_raw",
    "volume_raw",
    "change_points_raw",
    "change_percent_raw",
    "benchmark_basis",
)


class BundleBuildError(ValueError):
    """來源封裝、日期鍵、欄位或輸出契約不符合要求。"""


class DigestWriter:
    """在串流輸出時同時計算內層 gzip member 的 SHA-256。"""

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

    def hexdigest(self) -> str:
        return self.digest.hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_member(archive: ZipFile, member: str) -> str:
    try:
        source = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"parent_member_missing:{member}") from exc
    digest = hashlib.sha256()
    with source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json_member(archive: ZipFile, member: str) -> dict[str, Any]:
    try:
        value = json.loads(archive.read(member).decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BundleBuildError(f"parent_json_invalid:{member}") from exc
    if not isinstance(value, dict):
        raise BundleBuildError(f"parent_json_not_object:{member}")
    return value


def _open_gzip_csv(archive: ZipFile, member: str) -> Iterator[TextIO]:
    try:
        raw = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"parent_member_missing:{member}") from exc
    compressed = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
    try:
        yield text
    finally:
        text.close()
        raw.close()


def _normalize_date(value: str, field: str) -> str:
    raw = str(value or "").strip()
    if len(raw) == 8 and raw.isdigit():
        return f"{raw[:4]}-{raw[4:6]}-{raw[6:8]}"
    try:
        return datetime.strptime(raw[:10], "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise BundleBuildError(f"invalid_date:{field}:{raw}") from exc


def _positive_decimal(value: str | None) -> bool:
    raw = str(value or "").strip()
    if not raw or raw in {"--", "—", "-"}:
        return False
    try:
        parsed = Decimal(raw)
    except InvalidOperation:
        return False
    return parsed.is_finite() and parsed > 0


def _nonnegative_decimal(value: str | None) -> bool:
    raw = str(value or "").strip()
    if not raw or raw in {"--", "—", "-"}:
        return False
    try:
        parsed = Decimal(raw)
    except InvalidOperation:
        return False
    return parsed.is_finite() and parsed >= 0


def _require_fields(fieldnames: list[str] | None, required: tuple[str, ...], label: str) -> None:
    if not fieldnames:
        raise BundleBuildError(f"csv_header_missing:{label}")
    missing = [name for name in required if name not in fieldnames]
    if missing:
        raise BundleBuildError(f"csv_fields_missing:{label}:{','.join(missing)}")


def _gzip_csv_writer(archive: ZipFile, member: str, fields: tuple[str, ...]) -> tuple[Any, DigestWriter]:
    outer = archive.open(member, "w", force_zip64=True)
    digest_writer = DigestWriter(outer)
    compressed = gzip.GzipFile(filename="", mode="wb", fileobj=digest_writer, mtime=0)
    text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
    writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n", extrasaction="ignore")
    writer.writeheader()
    return (outer, digest_writer, compressed, text, writer), digest_writer


def _close_gzip_csv(resources: Any) -> None:
    outer, _digest_writer, _compressed, text, _writer = resources
    text.flush()
    text.close()
    outer.close()


def _copy_member(source: ZipFile, destination: ZipFile, source_member: str, output_member: str) -> dict[str, Any]:
    digest = hashlib.sha256()
    byte_count = 0
    with source.open(source_member, "r") as input_stream, destination.open(
        output_member, "w", force_zip64=True
    ) as output_stream:
        for chunk in iter(lambda: input_stream.read(1024 * 1024), b""):
            digest.update(chunk)
            byte_count += len(chunk)
            output_stream.write(chunk)
    return {"sha256": digest.hexdigest(), "stored_bytes": byte_count}


def _artifact_record(digest_writer: DigestWriter, rows: int) -> dict[str, Any]:
    return {"sha256": digest_writer.hexdigest(), "stored_bytes": digest_writer.byte_count, "row_count": rows}


def _read_parent_samples(v8: ZipFile, v8_manifest: dict[str, Any], calendar_index: dict[str, int]) -> tuple[list[dict[str, str]], set[str], dict[str, int], dict[str, int], str, str]:
    matrix_metadata = v8_manifest.get("artifacts", {}).get(V8_MATRIX_MEMBER)
    if not isinstance(matrix_metadata, dict):
        raise BundleBuildError("v8_matrix_manifest_entry_missing")
    matrix_sha = _sha256_member(v8, V8_MATRIX_MEMBER)
    if matrix_sha != matrix_metadata.get("sha256"):
        raise BundleBuildError("v8_matrix_member_hash_mismatch")

    sample_rows: list[dict[str, str]] = []
    sample_ids: set[str] = set()
    symbols: set[str] = set()
    symbol_sample_counts: dict[str, int] = {}
    label_status_counts: dict[str, int] = {}
    mature_rows = 0
    min_entry_date: str | None = None
    max_exit_date: str | None = None

    for text in _open_gzip_csv(v8, V8_MATRIX_MEMBER):
        reader = csv.DictReader(text)
        _require_fields(reader.fieldnames, V8_SAMPLE_FIELDS, "v8_compact_matrix")
        for source_row in reader:
            row = {name: str(source_row.get(name) or "").strip() for name in V8_SAMPLE_FIELDS}
            sample_id = row["sample_id"]
            symbol = row["symbol"]
            if not sample_id or not symbol:
                raise BundleBuildError("v8_sample_key_empty")
            if sample_id in sample_ids:
                raise BundleBuildError(f"v8_sample_id_duplicate:{sample_id}")
            sample_ids.add(sample_id)
            row["decision_date"] = _normalize_date(row["decision_date"], "decision_date")
            if row["entry_date"]:
                row["entry_date"] = _normalize_date(row["entry_date"], "entry_date")
            if row["exit_date"]:
                row["exit_date"] = _normalize_date(row["exit_date"], "exit_date")
            if row["decision_at"][-6:] != "+08:00" or "T15:00:00" not in row["decision_at"]:
                raise BundleBuildError(f"unexpected_decision_clock:{sample_id}")
            if row["label_status"] == MATURE_LABEL_STATUS:
                if not row["entry_date"] or not row["exit_date"]:
                    raise BundleBuildError(f"mature_sample_missing_window_dates:{sample_id}")
                mature_rows += 1
            label_status_counts[row["label_status"]] = label_status_counts.get(row["label_status"], 0) + 1
            symbols.add(symbol)
            symbol_sample_counts[symbol] = symbol_sample_counts.get(symbol, 0) + 1
            if row["entry_date"]:
                min_entry_date = min(min_entry_date or row["entry_date"], row["entry_date"])
            if row["exit_date"]:
                max_exit_date = max(max_exit_date or row["exit_date"], row["exit_date"])
            sample_rows.append(row)

    expected_rows = int(v8_manifest.get("counts", {}).get("row_count", 0))
    if len(sample_rows) != expected_rows or not sample_rows:
        raise BundleBuildError(f"v8_row_count_mismatch:{len(sample_rows)}:{expected_rows}")
    if mature_rows != int(v8_manifest.get("counts", {}).get("matured_primary_target_rows_after_open_recovery", -1)):
        raise BundleBuildError("v8_mature_target_count_mismatch")
    if not min_entry_date or not max_exit_date:
        raise BundleBuildError("sample_window_date_range_missing")
    return sample_rows, symbols, symbol_sample_counts, label_status_counts, min_entry_date, max_exit_date


def _load_taiex_calendar(source: ZipFile, raw_manifest: dict[str, Any], output: ZipFile) -> tuple[list[str], dict[str, int], dict[str, Any], dict[str, Any]]:
    output_fields = TAIEX_OUTPUT_FIELDS
    resources, digest_writer = _gzip_csv_writer(output, TAIEX_DAILY_MEMBER, output_fields)
    _outer, _digest, _compressed, _text, writer = resources
    dates: list[str] = []
    index_rows = 0
    min_date: str | None = None
    max_date: str | None = None
    try:
        for text in _open_gzip_csv(source, TAIEX_MEMBER):
            reader = csv.DictReader(text)
            _require_fields(reader.fieldnames, TAIEX_SOURCE_FIELDS, "taiex_daily_raw")
            for row in reader:
                if str(row.get("指數名稱") or "").strip() != "TAIEX":
                    continue
                date = _normalize_date(row.get("日期", ""), "taiex_date")
                if dates and date <= dates[-1]:
                    raise BundleBuildError(f"taiex_calendar_not_strictly_increasing:{date}")
                dates.append(date)
                min_date = min(min_date or date, date)
                max_date = max(max_date or date, date)
                writer.writerow(
                    {
                        "date": date,
                        "index_name": "TAIEX",
                        "open_price_index_raw": row.get("開盤價", ""),
                        "high_price_index_raw": row.get("最高價", ""),
                        "low_price_index_raw": row.get("最低價", ""),
                        "close_price_index_raw": row.get("收盤價", ""),
                        "volume_raw": row.get("成交量", ""),
                        "change_points_raw": row.get("漲跌點數", ""),
                        "change_percent_raw": row.get("漲跌百分比", ""),
                        "benchmark_basis": "TAIEX_price_index_not_total_return",
                    }
                )
                index_rows += 1
    finally:
        _close_gzip_csv(resources)
    if not dates:
        raise BundleBuildError("taiex_calendar_empty")
    calendar_index = {date: index for index, date in enumerate(dates)}
    expected = int(raw_manifest.get("source_tables", {}).get("market_indices", {}).get("row_count", 0))
    metadata = {
        "row_count": index_rows,
        "date_start": min_date,
        "date_end": max_date,
        "unique_dates": len(calendar_index),
        "calendar_role": "observed TAIEX price-index session candidate; not a security-level suspension calendar",
    }
    if len(dates) != len(calendar_index):
        raise BundleBuildError("taiex_calendar_duplicate_date")
    source_artifacts = {item.get("path"): item for item in raw_manifest.get("artifacts", []) if isinstance(item, dict)}
    expected_member_sha = source_artifacts.get(TAIEX_MEMBER, {}).get("sha256")
    member_sha = _sha256_member(source, TAIEX_MEMBER)
    if member_sha != expected_member_sha or member_sha != EXPECTED_TAIEX_MEMBER_SHA256:
        raise BundleBuildError("taiex_source_member_hash_mismatch")
    if expected and index_rows > expected:
        raise BundleBuildError("taiex_rows_exceed_source_manifest")
    return dates, calendar_index, metadata, _artifact_record(digest_writer, index_rows)


def _build_sample_windows(
    rows: list[dict[str, str]],
    calendar: list[str],
    calendar_index: dict[str, int],
    observed_dates: dict[str, set[str]],
    complete_ohlc_dates: dict[str, set[str]],
    output: ZipFile,
) -> tuple[dict[str, Any], dict[str, Any]]:
    resources, digest_writer = _gzip_csv_writer(output, SAMPLE_WINDOWS_MEMBER, SAMPLE_WINDOW_FIELDS)
    _outer, _digest, _compressed, _text, writer = resources
    in_calendar = 0
    outside_calendar = 0
    complete_windows = 0
    partial_windows = 0
    mature_complete_windows = 0
    window_rows = 0
    try:
        for row in rows:
            entry_index = calendar_index.get(row["entry_date"])
            exit_index = calendar_index.get(row["exit_date"])
            expected_count = 0
            observed_count = 0
            complete_count = 0
            if entry_index is None or exit_index is None:
                outside_calendar += 1
                status = "outside_captured_taiex_calendar_window"
                if row["label_status"] == MATURE_LABEL_STATUS:
                    raise BundleBuildError(f"mature_sample_outside_calendar:{row['sample_id']}")
            else:
                if exit_index <= entry_index:
                    raise BundleBuildError(f"invalid_entry_exit_order:{row['sample_id']}")
                if exit_index - entry_index != 20:
                    raise BundleBuildError(f"holding_session_span_not_20:{row['sample_id']}:{exit_index-entry_index}")
                in_calendar += 1
                expected_count = exit_index - entry_index + 1
                observed = observed_dates.get(row["symbol"], set())
                complete = complete_ohlc_dates.get(row["symbol"], set())
                for path_date in calendar[entry_index : exit_index + 1]:
                    if path_date in observed:
                        observed_count += 1
                    if path_date in complete:
                        complete_count += 1
                if complete_count == expected_count:
                    complete_windows += 1
                    status = "raw_ohlc_window_complete_action_basis_unknown"
                    if row["label_status"] == MATURE_LABEL_STATUS:
                        mature_complete_windows += 1
                else:
                    partial_windows += 1
                    status = "raw_ohlc_window_missing_or_invalid_action_basis_unknown"
            writer.writerow(
                {
                    **row,
                    "entry_session_index": "" if entry_index is None else entry_index,
                    "exit_session_index": "" if exit_index is None else exit_index,
                    "expected_inclusive_session_rows": expected_count,
                    "observed_raw_ohlc_sessions": observed_count,
                    "complete_positive_ohlc_sessions": complete_count,
                    "missing_daily_price_rows": max(0, expected_count - observed_count),
                    "invalid_or_partial_ohlc_rows": max(0, observed_count - complete_count),
                    "raw_price_path_status": status,
                    "action_adjustment_status": "not_applied_source_coverage_incomplete",
                    "path_use_role": "outcome_only_not_a_feature",
                }
            )
            window_rows += 1
    finally:
        _close_gzip_csv(resources)
    report = {
        "row_count": window_rows,
        "windows_inside_calendar": in_calendar,
        "windows_outside_captured_calendar": outside_calendar,
        "raw_ohlc_complete_windows": complete_windows,
        "raw_ohlc_incomplete_or_invalid_windows": partial_windows,
        "mature_label_windows_with_complete_raw_ohlc": mature_complete_windows,
        "all_prices_remain_unadjusted": True,
        "action_adjustment_applied": False,
        "execution_feasibility": "unknown_not_collected",
    }
    if window_rows != len(rows):
        raise BundleBuildError("sample_window_row_count_mismatch")
    return report, _artifact_record(digest_writer, window_rows)


def _write_readme(output: ZipFile) -> dict[str, Any]:
    payload = (
        "# v8 Top-150 日級原始價格路徑候選旁表\n\n"
        "此包以固定 v8 樣本鍵連接本機觀測母體的 raw daily OHLCV，供後續檢查新版 Arena 的日級持倉路徑輸入。\n\n"
        "- `sample_windows.csv.gz` 保存每列樣本的決策、進出場與標籤成熟鍵，以及日線覆蓋摘要。\n"
        "- `daily_prices_raw.csv.gz` 保存 v8 樣本代號在來源期間的原始未還原日線。\n"
        "- `taiex_daily_raw.csv.gz` 是 TAIEX 價格指數 OHLC，不是總報酬指數。\n"
        "- 公司行動因子與來源涵蓋檔是候選證據；來源未證明全期間／全事件完整。\n\n"
        "所有日線與 forward path 僅可作 outcome／評估資料，不得當模型特徵。缺少日線列不等同停牌；空白或 `--` 不補零。未捕獲公司行動不得推定因子為 1。此包不套公司行動調整，不提供淨報酬、成本、漲跌停、停牌或成交可行性結論。\n\n"
        "`raw_ohlc_window_complete_action_basis_unknown` 只代表資料列有完整正值 raw OHLC，不表示總報酬路徑完整或可實際成交。\n"
    ).encode("utf-8")
    with output.open(README_MEMBER, "w", force_zip64=True) as stream:
        stream.write(payload)
    return {"sha256": hashlib.sha256(payload).hexdigest(), "stored_bytes": len(payload)}


def _validate_output(path: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    checks = 0
    with ZipFile(path, "r") as archive:
        if archive.testzip() is not None:
            raise BundleBuildError("output_zip_crc_failed")
        checks += 1
        loaded = _read_json_member(archive, "manifest.json")
        checks += 1
        if loaded.get("schema_version") != manifest.get("schema_version"):
            raise BundleBuildError("output_manifest_schema_mismatch")
        checks += 1
        for member, expected in manifest["artifact_hashes"].items():
            actual = _sha256_member(archive, member)
            if actual != expected["sha256"]:
                raise BundleBuildError(f"output_member_hash_mismatch:{member}")
            checks += 1
        for member, expected_rows in (
            (SAMPLE_WINDOWS_MEMBER, manifest["counts"]["sample_rows"]),
            (DAILY_PRICES_MEMBER, manifest["counts"]["daily_price_rows"]),
            (TAIEX_DAILY_MEMBER, manifest["counts"]["taiex_session_rows"]),
            ("symbol_daily_coverage.csv.gz", manifest["counts"]["unique_symbols"]),
        ):
            row_count = 0
            for text in _open_gzip_csv(archive, member):
                reader = csv.DictReader(text)
                if not reader.fieldnames:
                    raise BundleBuildError(f"output_csv_header_missing:{member}")
                row_count = sum(1 for _ in reader)
            if row_count != expected_rows:
                raise BundleBuildError(f"output_csv_row_count_mismatch:{member}:{row_count}:{expected_rows}")
            checks += 1
    return {"status": "PASS", "checks": checks, "zip_crc": "PASS", "member_hashes": "PASS", "csv_row_counts": "PASS"}


def build(args: argparse.Namespace) -> dict[str, Any]:
    v8_path = args.v8_zip.resolve()
    raw_path = args.raw_input_zip.resolve()
    output_dir = args.output_dir.absolute()
    try:
        relative_output = output_dir.relative_to(ROOT)
    except ValueError as exc:
        raise BundleBuildError("output_must_be_inside_repository_output_junction") from exc
    if not relative_output.parts or relative_output.parts[0] != "output":
        raise BundleBuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise BundleBuildError(f"output_directory_already_exists:{output_dir}")
    if not v8_path.is_file() or not raw_path.is_file():
        raise BundleBuildError("input_archive_missing")
    v8_archive_sha = _sha256_file(v8_path)
    raw_archive_sha = _sha256_file(raw_path)
    if v8_archive_sha != EXPECTED_V8_ARCHIVE_SHA256:
        raise BundleBuildError("v8_archive_hash_mismatch")
    if raw_archive_sha != EXPECTED_RAW_INPUT_ARCHIVE_SHA256:
        raise BundleBuildError("raw_input_archive_hash_mismatch")

    temp_dir = output_dir.with_name(output_dir.name + ".tmp-" + uuid.uuid4().hex[:12])
    if temp_dir.exists():
        raise BundleBuildError("temporary_output_directory_already_exists")
    temp_dir.mkdir(parents=False)
    temp_archive = temp_dir / OUTPUT_ARCHIVE_NAME

    with ZipFile(v8_path, "r") as v8, ZipFile(raw_path, "r") as raw_source:
        v8_manifest = _read_json_member(v8, "manifest.json")
        raw_manifest = _read_json_member(raw_source, "manifest.json")
        if v8_manifest.get("schema_version") != "baldr.arena.liquid150_open_recovered_candidate.v8":
            raise BundleBuildError("unexpected_v8_schema")
        if raw_manifest.get("schema_version") != "baldr-arena-observed-population-inputs.v2":
            raise BundleBuildError("unexpected_raw_input_schema")
        raw_artifacts = {item.get("path"): item for item in raw_manifest.get("artifacts", []) if isinstance(item, dict)}
        if raw_artifacts.get(RAW_DAILY_MEMBER, {}).get("sha256") != EXPECTED_RAW_DAILY_MEMBER_SHA256:
            raise BundleBuildError("raw_daily_manifest_hash_mismatch")
        if _sha256_member(raw_source, RAW_DAILY_MEMBER) != EXPECTED_RAW_DAILY_MEMBER_SHA256:
            raise BundleBuildError("raw_daily_member_hash_mismatch")
        if _sha256_member(raw_source, TAIEX_MEMBER) != EXPECTED_TAIEX_MEMBER_SHA256:
            raise BundleBuildError("taiex_member_hash_mismatch")
        action_metadata = v8_manifest.get("artifacts", {}).get(ACTION_MEMBER)
        action_coverage_metadata = v8_manifest.get("artifacts", {}).get(ACTION_COVERAGE_MEMBER)
        if not isinstance(action_metadata, dict) or not isinstance(action_coverage_metadata, dict):
            raise BundleBuildError("v8_action_candidate_members_missing")
        if _sha256_member(v8, ACTION_MEMBER) != action_metadata.get("sha256"):
            raise BundleBuildError("v8_action_candidate_hash_mismatch")
        if _sha256_member(v8, ACTION_COVERAGE_MEMBER) != action_coverage_metadata.get("sha256"):
            raise BundleBuildError("v8_action_coverage_hash_mismatch")

        with ZipFile(temp_archive, "w", compression=ZIP_STORED, allowZip64=True) as output:
            calendar, calendar_index, calendar_report, taiex_artifact = _load_taiex_calendar(
                raw_source, raw_manifest, output
            )
            samples, symbols, symbol_sample_counts, label_status_counts, min_entry, max_exit = _read_parent_samples(
                v8, v8_manifest, calendar_index
            )

            daily_resources, daily_digest = _gzip_csv_writer(output, DAILY_PRICES_MEMBER, DAILY_OUTPUT_FIELDS)
            _outer, _digest, _compressed, _text, daily_writer = daily_resources
            daily_rows = 0
            source_rows_read = 0
            symbols_seen: set[str] = set()
            observed_dates: dict[str, set[str]] = {symbol: set() for symbol in symbols}
            complete_ohlc_dates: dict[str, set[str]] = {symbol: set() for symbol in symbols}
            symbol_daily_counts: dict[str, int] = {symbol: 0 for symbol in symbols}
            symbol_min_dates: dict[str, str] = {}
            symbol_max_dates: dict[str, str] = {}
            quality_counts = {
                "raw_ohlc_complete_positive_rows": 0,
                "raw_ohlc_invalid_or_partial_rows": 0,
                "volume_turnover_complete_nonnegative_rows": 0,
                "volume_turnover_missing_or_invalid_rows": 0,
            }
            try:
                for text in _open_gzip_csv(raw_source, RAW_DAILY_MEMBER):
                    reader = csv.DictReader(text)
                    _require_fields(reader.fieldnames, DAILY_SOURCE_FIELDS, "daily_prices_raw")
                    for source_row in reader:
                        source_rows_read += 1
                        symbol = str(source_row.get("證券代號") or "").strip()
                        if symbol not in symbols:
                            continue
                        date = _normalize_date(source_row.get("日期", ""), "daily_price_date")
                        if date < min_entry or date > calendar[-1]:
                            continue
                        seen_dates = observed_dates[symbol]
                        if date in seen_dates:
                            raise BundleBuildError(f"daily_price_duplicate_key:{symbol}:{date}")
                        seen_dates.add(date)
                        symbols_seen.add(symbol)
                        symbol_daily_counts[symbol] += 1
                        symbol_min_dates[symbol] = min(symbol_min_dates.get(symbol, date), date)
                        symbol_max_dates[symbol] = max(symbol_max_dates.get(symbol, date), date)

                        prices = [source_row.get(name) for name in ("開盤價", "最高價", "最低價", "收盤價")]
                        complete_ohlc = all(_positive_decimal(value) for value in prices)
                        if complete_ohlc:
                            complete_ohlc_dates[symbol].add(date)
                            quality_counts["raw_ohlc_complete_positive_rows"] += 1
                            ohlc_status = "complete_positive_raw_ohlc"
                        else:
                            quality_counts["raw_ohlc_invalid_or_partial_rows"] += 1
                            ohlc_status = "missing_placeholder_nonpositive_or_invalid_raw_ohlc"
                        volume_turnover_ok = _nonnegative_decimal(source_row.get("成交股數")) and _nonnegative_decimal(source_row.get("成交金額"))
                        if volume_turnover_ok:
                            quality_counts["volume_turnover_complete_nonnegative_rows"] += 1
                            volume_status = "volume_and_turnover_observed"
                        else:
                            quality_counts["volume_turnover_missing_or_invalid_rows"] += 1
                            volume_status = "volume_or_turnover_missing_placeholder_or_invalid"
                        daily_writer.writerow(
                            {
                                "date": date,
                                "symbol": symbol,
                                "symbol_name": source_row.get("證券名稱", ""),
                                "volume_shares_raw": source_row.get("成交股數", ""),
                                "trade_count_raw": source_row.get("成交筆數", ""),
                                "turnover_twd_raw": source_row.get("成交金額", ""),
                                "open_raw_unadjusted": source_row.get("開盤價", ""),
                                "high_raw_unadjusted": source_row.get("最高價", ""),
                                "low_raw_unadjusted": source_row.get("最低價", ""),
                                "close_raw_unadjusted": source_row.get("收盤價", ""),
                                "price_change_raw": source_row.get("漲跌價差", ""),
                                "raw_ohlc_status": ohlc_status,
                                "volume_turnover_status": volume_status,
                            }
                        )
                        daily_rows += 1
            finally:
                _close_gzip_csv(daily_resources)

            expected_source_rows = int(raw_manifest.get("daily_price_row_count", 0))
            if expected_source_rows and source_rows_read != expected_source_rows:
                raise BundleBuildError(
                    f"raw_source_daily_row_count_mismatch:{source_rows_read}:{expected_source_rows}"
                )

            if not symbols_seen:
                raise BundleBuildError("no_parent_sample_symbols_matched_daily_prices")
            sample_report, sample_artifact = _build_sample_windows(
                samples, calendar, calendar_index, observed_dates, complete_ohlc_dates, output
            )

            symbol_resources, symbol_digest = _gzip_csv_writer(
                output,
                "symbol_daily_coverage.csv.gz",
                ("symbol", "sample_row_count", "daily_price_row_count", "date_start", "date_end", "coverage_status"),
            )
            _outer, _digest, _compressed, _text, symbol_writer = symbol_resources
            try:
                for symbol in sorted(symbols):
                    count = symbol_daily_counts[symbol]
                    symbol_writer.writerow(
                        {
                            "symbol": symbol,
                            "sample_row_count": symbol_sample_counts[symbol],
                            "daily_price_row_count": count,
                            "date_start": symbol_min_dates.get(symbol, ""),
                            "date_end": symbol_max_dates.get(symbol, ""),
                            "coverage_status": "daily_rows_observed" if count else "no_daily_rows_in_capture",
                        }
                    )
            finally:
                _close_gzip_csv(symbol_resources)

            artifacts: dict[str, dict[str, Any]] = {
                SAMPLE_WINDOWS_MEMBER: sample_artifact,
                DAILY_PRICES_MEMBER: _artifact_record(daily_digest, daily_rows),
                TAIEX_DAILY_MEMBER: taiex_artifact,
                "symbol_daily_coverage.csv.gz": _artifact_record(symbol_digest, len(symbols)),
            }
            artifacts[ACTION_OUTPUT_MEMBER] = _copy_member(v8, output, ACTION_MEMBER, ACTION_OUTPUT_MEMBER)
            artifacts[ACTION_COVERAGE_OUTPUT_MEMBER] = _copy_member(
                v8, output, ACTION_COVERAGE_MEMBER, ACTION_COVERAGE_OUTPUT_MEMBER
            )
            artifacts[README_MEMBER] = _write_readme(output)

            counts = {
                "sample_rows": len(samples),
                "unique_symbols": len(symbols),
                "symbols_with_daily_rows": len(symbols_seen),
                "symbols_without_daily_rows": len(symbols - symbols_seen),
                "daily_price_source_rows_scanned": source_rows_read,
                "daily_price_rows": daily_rows,
                "taiex_session_rows": calendar_report["row_count"],
                "sample_label_status_counts": label_status_counts,
                "sample_path_status": sample_report,
                "daily_price_quality_counts": quality_counts,
            }
            coverage_report = {
                "schema_version": "baldr.arena.forward_price_path_coverage_report.v1",
                "status": "candidate_raw_path_unadjusted_action_and_execution_unknown",
                "parent_v8_archive_sha256": v8_archive_sha,
                "raw_input_archive_sha256": raw_archive_sha,
                "calendar": calendar_report,
                "counts": counts,
                "interpretation": [
                    "Complete raw OHLC window means only that all expected TAIEX-session rows have positive raw OHLC values.",
                    "The raw OHLC path has no applied corporate-action factors and is not a total-return path.",
                    "A missing symbol-date row is unknown and is not classified as a halt or non-trading day.",
                    "Costs, daily trading limits, suspensions, and execution feasibility remain unknown.",
                ],
            }
            coverage_bytes = (
                json.dumps(coverage_report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
            ).encode("utf-8")
            with output.open(REPORT_MEMBER, "w", force_zip64=True) as stream:
                stream.write(coverage_bytes)
            manifest = {
                "schema_version": "baldr.arena.liquid150_forward_price_path_candidate.v1",
                "status": "candidate_raw_path_unadjusted_action_and_execution_unknown",
                "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "purpose": "Provide a compact, hash-bound raw daily OHLCV outcome-path sidecar keyed to the immutable v8 sample population.",
                "parent_v8": {
                    "archive": V8_ARCHIVE.name,
                    "archive_sha256": v8_archive_sha,
                    "matrix_member": V8_MATRIX_MEMBER,
                    "matrix_member_sha256": v8_manifest["artifacts"][V8_MATRIX_MEMBER]["sha256"],
                    "schema_version": v8_manifest.get("schema_version"),
                    "row_count": len(samples),
                    "primary_label_status": MATURE_LABEL_STATUS,
                    "mature_target_rows": v8_manifest.get("counts", {}).get("matured_primary_target_rows_after_open_recovery"),
                },
                "raw_price_source": {
                    "archive": RAW_INPUT_ARCHIVE.name,
                    "archive_sha256": raw_archive_sha,
                    "schema_version": raw_manifest.get("schema_version"),
                    "daily_member": RAW_DAILY_MEMBER,
                    "daily_member_sha256": EXPECTED_RAW_DAILY_MEMBER_SHA256,
                    "date_start": min_entry,
                    "date_end": calendar[-1],
                    "price_basis": "raw unadjusted daily_prices OHLCV copied as source text values",
                    "historical_available_at": "unknown; this is outcome-side data, not a decision-time feature input",
                },
                "calendar": calendar_report,
                "sample_window_contract": {
                    "decision_field": "decision_at",
                    "decision_cutoff": "15:00:00+08:00",
                    "entry_field": "entry_date",
                    "exit_field": "exit_date",
                    "expected_exit_index_minus_entry_index": 20,
                    "expected_inclusive_session_rows": 21,
                    "maturity_field": "label_available_at",
                    "mature_label_status": MATURE_LABEL_STATUS,
                },
                "artifact_roles": {
                    SAMPLE_WINDOWS_MEMBER: "join_key_and_outcome_window_metadata_only; not a model feature set",
                    DAILY_PRICES_MEMBER: "forward outcome path only; never expose rows after decision_date to feature generation",
                    TAIEX_DAILY_MEMBER: "price-index benchmark calendar and raw OHLC; not a total-return benchmark path",
                    ACTION_OUTPUT_MEMBER: "captured action-factor candidates only; incomplete coverage; no default factor=1",
                },
                "qualification": {
                    "company_action_adjustment_applied": False,
                    "company_action_source_coverage_complete": False,
                    "execution_feasibility_known": False,
                    "daily_price_rows_are_unadjusted": True,
                    "daily_limit_and_halt_status_available": False,
                    "cost_policy_available": False,
                    "net_return_computable": False,
                    "p1_portfolio_performance_eligible": False,
                    "training_performed": False,
                    "cloud_upload_performed": False,
                    "formal_database_written": False,
                },
                "limitations": [
                    "A missing symbol-date row is unknown; it is not proof of a halt or non-trading session.",
                    "No captured action event is not proof that no corporate action occurred.",
                    "Raw OHLC is not adjusted for dividends, rights, splits, reverse splits, or capital reductions.",
                    "Daily price-index OHLC is not the TAIEX total-return index; portfolio excess returns cannot be inferred from this member.",
                    "Daily execution limits, suspensions, fill probability, commissions, tax, and slippage are absent.",
                    "Complete raw OHLC window status describes row coverage only, not action-adjusted total return or tradability.",
                ],
                "counts": counts,
                "artifact_hashes": artifacts,
            }
            artifacts[REPORT_MEMBER] = {
                "sha256": hashlib.sha256(coverage_bytes).hexdigest(),
                "stored_bytes": len(coverage_bytes),
            }
            manifest["artifact_hashes"] = artifacts
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            with output.open("manifest.json", "w", force_zip64=True) as stream:
                stream.write(manifest_bytes)

    validation = _validate_output(temp_archive, manifest)
    archive_sha = _sha256_file(temp_archive)
    receipt = {
        "schema_version": "baldr.arena.forward_price_path_build_receipt.v1",
        "status": "PASS" if validation["status"] == "PASS" else "FAIL",
        "archive": OUTPUT_ARCHIVE_NAME,
        "archive_sha256": archive_sha,
        "archive_bytes": temp_archive.stat().st_size,
        "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
        "validation": validation,
        "output_directory": str(output_dir),
        "build_staging_directory_name": temp_dir.name,
        "formal_database_written": False,
        "parent_matrix_modified": False,
        "training_performed": False,
        "cloud_upload_performed": False,
    }
    (temp_dir / "build_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    temp_dir.rename(output_dir)
    receipt["output_directory"] = str(output_dir)
    return receipt


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v8-zip", type=Path, default=V8_ARCHIVE)
    parser.add_argument("--raw-input-zip", type=Path, default=RAW_INPUT_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    try:
        receipt = build(_parse_args())
    except (BundleBuildError, OSError, ValueError, KeyError, csv.Error, gzip.BadGzipFile) as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
