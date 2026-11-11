"""Validate TPEx face-value source rows and map their action windows to Arena v8.

This additive research sidecar never changes parent labels or applies a factor.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import hashlib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1"
DEFAULT_STAGING_ROOT = ROOT / "output/.staging/ml_arena_tpex_par_value_event_windows"
SOURCE_ARCHIVE = ROOT / "output/tpex_action_reference_candidates_20261109_v1/tpex_action_reference_candidates_v1.zip"
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
ACTION_PATH_ARCHIVE = ROOT / "output/ml_arena_liquid150_action_path_coverage_20261109_v2/arena_liquid150_action_path_coverage_v2.zip"
EXPECTED_SOURCE_ARCHIVE_SHA256 = "2de7ac63af259c2332dd042e1142eb8ffdd17ac437a4bf243f648db37ba76d23"
EXPECTED_V8_ARCHIVE_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_ACTION_PATH_ARCHIVE_SHA256 = "ccd5bf840cd10ede355b9929c2e5db0933f839616569ca02b1eac0f35422c1dc"

RESULT_FIELDS = (
    "恢復買賣日期",
    "證券代號",
    "證券名稱",
    "最後交易日之收盤價格",
    "恢復買賣開始參考價",
    "漲停價格",
    "跌停價格",
    "開始交易基準價",
    "詳細資料",
)
DETAIL_FIELDS = (
    "停止買賣日期",
    "恢復買賣日期",
    "變更股票面額換股率",
    "變更前股票面額",
    "變更後股票面額",
)
V8_MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
V8_CALENDAR_MEMBER = "benchmark_daily_endpoints.csv.gz"
ACTION_CROSSWALK_MEMBER = "sample_window_action_event_crosswalk.csv.gz"
V8_MATURE_STATUS = "research_candidate_scoped_action_total_return_excess"

EVENT_FIELDS = (
    "event_record_id",
    "source_id",
    "source_year",
    "source_row_index",
    "source_raw_member",
    "source_response_sha256",
    "event_date",
    "symbol",
    "name",
    "suspension_date",
    "resume_date",
    "last_trade_close",
    "official_resume_reference_price",
    "official_start_trade_base_price",
    "share_factor_from_exact_par_ratio",
    "declared_share_ratio",
    "par_value_before",
    "par_value_after",
    "reference_price_implied_ratio_diagnostic_only",
    "ratio_exactly_matches_par_values",
    "exact_taiex_session",
    "detail_html_sha256",
)
WINDOW_FIELDS = (
    "sample_id",
    "symbol",
    "event_record_id",
    "event_date",
    "entry_date",
    "exit_date",
    "label_available_at",
    "parent_label_status",
    "parent_forward_excess_return_total_return_bp",
    "parent_stock_total_return_bp",
    "parent_benchmark_total_return_bp",
    "parent_stock_action_factor_product_decimal",
    "parent_action_event_count_holding20",
    "same_sample_symbol_session_has_action_path_v2_row",
    "candidate_share_factor_from_exact_par_ratio",
    "factor_applied_to_parent_label",
)


class BuildError(RuntimeError):
    """An input identity, source row, or output invariant failed."""


class _DetailParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._cell_kind = ""
        self._cell_text: list[str] = []
        self._row: list[tuple[str, str]] = []
        self.rows: list[list[tuple[str, str]]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"th", "td"}:
            self._cell_kind = tag
            self._cell_text = []

    def handle_data(self, data: str) -> None:
        if self._cell_kind:
            self._cell_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in {"th", "td"} and self._cell_kind == tag:
            value = " ".join("".join(self._cell_text).replace("\xa0", " ").split())
            self._row.append((tag, value))
            self._cell_kind = ""
            self._cell_text = []
        elif tag == "tr":
            if self._row:
                self.rows.append(self._row)
            self._row = []


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json_member(archive: ZipFile, member: str) -> dict[str, Any]:
    value = json.loads(archive.read(member).decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise BuildError(f"json_member_not_object:{member}")
    return value


def _dict_rows_from_gzip_member(archive: ZipFile, member: str) -> Iterable[dict[str, str]]:
    with gzip.GzipFile(fileobj=archive.open(member)) as compressed:
        text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        if not reader.fieldnames:
            raise BuildError(f"csv_header_missing:{member}")
        for row in reader:
            yield {str(key): str(value or "") for key, value in row.items()}


def _roc_compact_date(value: object) -> date:
    text = str(value or "").strip()
    if not text.isdigit() or len(text) not in {7, 8}:
        raise BuildError(f"invalid_roc_compact_date:{text}")
    year = int(text[:-4]) + 1911
    return date(year, int(text[-4:-2]), int(text[-2:]))


def _roc_slash_date(value: object) -> date:
    text = str(value or "").strip()
    parts = text.split("/")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise BuildError(f"invalid_roc_slash_date:{text}")
    return date(int(parts[0]) + 1911, int(parts[1]), int(parts[2]))


def _decimal(value: object, field: str) -> Decimal:
    text = str(value or "").strip().replace(",", "")
    try:
        parsed = Decimal(text)
    except InvalidOperation as exc:
        raise BuildError(f"invalid_decimal:{field}:{text}") from exc
    if not parsed.is_finite() or parsed <= 0:
        raise BuildError(f"nonpositive_decimal:{field}:{text}")
    return parsed


def _detail_map(detail_html: str) -> dict[str, str]:
    parser = _DetailParser()
    parser.feed(detail_html)
    values: dict[str, str] = {}
    for row in parser.rows:
        headers = [value.rstrip(":：") for kind, value in row if kind == "th"]
        cells = [value for kind, value in row if kind == "td"]
        if len(headers) == 1 and len(cells) == 1:
            values[headers[0]] = cells[0]
    missing = [key for key in DETAIL_FIELDS if key not in values]
    if missing:
        raise BuildError("missing_detail_fields:" + ",".join(missing))
    return values


def _capture_identity(archive: ZipFile, expected_sha: str) -> tuple[dict[str, Any], dict[tuple[str, int], dict[str, Any]]]:
    actual_sha = _sha256_file(SOURCE_ARCHIVE)
    if actual_sha != expected_sha:
        raise BuildError(f"source_archive_hash_mismatch:{actual_sha}")
    manifest = _read_json_member(archive, "manifest.json")
    receipts = json.loads(archive.read("request_receipts.json").decode("utf-8-sig")) if "request_receipts.json" in archive.namelist() else None
    if manifest.get("schema_version") != "baldr.tpex_action_reference_candidates.v1":
        raise BuildError("source_manifest_schema_mismatch")
    if receipts is None or not isinstance(receipts, list):
        raise BuildError("request_receipts_missing")
    final: dict[tuple[str, int], dict[str, Any]] = {}
    for item in receipts:
        if not isinstance(item, dict):
            raise BuildError("receipt_not_object")
        params = item.get("request_parameters") or {}
        start_text = str(params.get("startDate") or "")
        if len(start_text) < 4 or not start_text[:4].isdigit():
            raise BuildError("receipt_start_year_missing")
        key = (str(item.get("source_id") or ""), int(start_text[:4]))
        final[key] = item
    if len(final) != 39:
        raise BuildError(f"expected_39_source_year_groups:{len(final)}")
    return manifest, final


def _validate_source_rows(archive: ZipFile, manifest: dict[str, Any], receipts: dict[tuple[str, int], dict[str, Any]]) -> list[dict[str, Any]]:
    source_config = {
        str(item["source_id"]): item for item in manifest.get("source_descriptions", [])
    }
    if set(source_config) != {
        "par_value_resume_reference",
        "etf_split_resume_reference",
        "etf_reverse_split_resume_reference",
    }:
        raise BuildError("source_category_set_mismatch")
    actual_raw = {item for item in archive.namelist() if item.startswith("raw/")}
    declared_raw = {str(item["path"]) for item in manifest.get("raw_files", [])}
    if actual_raw != declared_raw:
        raise BuildError("raw_member_set_mismatch")
    raw_manifest = {str(item["path"]): item for item in manifest["raw_files"]}
    output: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str, str]] = set()
    expected_fields = list(RESULT_FIELDS)
    for (source_id, year), receipt in sorted(receipts.items()):
        if source_id not in source_config:
            raise BuildError(f"unexpected_source_id:{source_id}")
        if receipt.get("status") != "success" or receipt.get("http_status") != 200:
            raise BuildError(f"source_response_not_success:{source_id}:{year}")
        if receipt.get("attempt") != 1:
            raise BuildError(f"retry_response_needs_separate_review:{source_id}:{year}")
        params = receipt.get("request_parameters") or {}
        start = date.fromisoformat(f"{year:04d}-01-01")
        end_text = str(params.get("endDate") or "")
        end_year = int(end_text[:4])
        end_month = int(end_text[5:7])
        end_day = int(end_text[8:10])
        end = date(end_year, end_month, end_day)
        expected_echo = f"{start:%Y%m%d}~{end:%Y%m%d}"
        if receipt.get("source_date") != expected_echo:
            raise BuildError(f"source_date_echo_mismatch:{source_id}:{year}")
        raw_member = str(receipt.get("response_path") or "")
        if raw_member not in raw_manifest or raw_member not in actual_raw:
            raise BuildError(f"raw_response_member_missing:{source_id}:{year}")
        raw_bytes = archive.read(raw_member)
        if _sha256_bytes(raw_bytes) != receipt.get("response_sha256"):
            raise BuildError(f"raw_response_hash_mismatch:{source_id}:{year}")
        if _sha256_bytes(raw_bytes) != raw_manifest[raw_member]["sha256"]:
            raise BuildError(f"raw_manifest_hash_mismatch:{source_id}:{year}")
        payload = json.loads(raw_bytes.decode("utf-8-sig", errors="strict"))
        if not isinstance(payload, dict) or payload.get("stat") != "ok" or str(payload.get("date") or "") != expected_echo:
            raise BuildError(f"raw_payload_status_or_echo_mismatch:{source_id}:{year}")
        tables = payload.get("tables")
        if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
            raise BuildError(f"expected_one_result_table:{source_id}:{year}")
        table = tables[0]
        fields = table.get("fields")
        rows = table.get("data")
        if fields != expected_fields:
            raise BuildError(f"result_fields_mismatch:{source_id}:{year}:{fields}")
        if not isinstance(rows, list) or type(table.get("totalCount")) is not int or table["totalCount"] != len(rows):
            raise BuildError(f"row_count_contract_mismatch:{source_id}:{year}")
        if int(receipt.get("row_count") or 0) != len(rows):
            raise BuildError(f"receipt_row_count_mismatch:{source_id}:{year}")
        for index, values in enumerate(rows, start=1):
            if not isinstance(values, list) or len(values) != len(fields):
                raise BuildError(f"row_shape_mismatch:{source_id}:{year}:{index}")
            row = {str(key): "" if value is None else str(value).strip() for key, value in zip(fields, values)}
            event_date = _roc_compact_date(row["恢復買賣日期"])
            if not start <= event_date <= end:
                raise BuildError(f"event_date_outside_requested_period:{source_id}:{year}:{index}:{event_date}")
            symbol = row["證券代號"].strip()
            if not symbol:
                raise BuildError(f"event_symbol_missing:{source_id}:{year}:{index}")
            key = (source_id, symbol, event_date.isoformat())
            if key in seen_keys:
                raise BuildError(f"duplicate_source_event_key:{key}")
            seen_keys.add(key)
            if source_id != "par_value_resume_reference":
                continue
            detail = _detail_map(row["詳細資料"])
            stop_date = _roc_slash_date(detail["停止買賣日期"])
            detail_resume_date = _roc_slash_date(detail["恢復買賣日期"])
            ratio = _decimal(detail["變更股票面額換股率"], "declared_share_ratio")
            old_par = _decimal(detail["變更前股票面額"], "par_value_before")
            new_par = _decimal(detail["變更後股票面額"], "par_value_after")
            with localcontext() as context:
                context.prec = 50
                exact_ratio = old_par / new_par
            if stop_date >= event_date or detail_resume_date != event_date:
                raise BuildError(f"detail_date_mismatch:{source_id}:{year}:{index}")
            if exact_ratio != ratio:
                raise BuildError(f"declared_ratio_not_equal_par_values:{source_id}:{year}:{index}")
            close = _decimal(row["最後交易日之收盤價格"], "last_trade_close")
            reference = _decimal(row["恢復買賣開始參考價"], "official_resume_reference_price")
            with localcontext() as context:
                context.prec = 50
                price_implied = close / reference
            raw_relpath = Path(raw_member)
            event_id = "sha256:" + _sha256_bytes(
                f"{raw_manifest[raw_member]['sha256']}|{index}|{symbol}|{event_date.isoformat()}".encode("utf-8")
            )
            output.append(
                {
                    "event_record_id": event_id,
                    "source_id": source_id,
                    "source_year": year,
                    "source_row_index": index,
                    "source_raw_member": raw_member,
                    "source_response_sha256": raw_manifest[raw_member]["sha256"],
                    "event_date": event_date.isoformat(),
                    "symbol": symbol,
                    "name": row["證券名稱"],
                    "suspension_date": stop_date.isoformat(),
                    "resume_date": detail_resume_date.isoformat(),
                    "last_trade_close": format(close, "f"),
                    "official_resume_reference_price": format(reference, "f"),
                    "official_start_trade_base_price": row["開始交易基準價"],
                    "share_factor_from_exact_par_ratio": format(exact_ratio, "f"),
                    "declared_share_ratio": format(ratio, "f"),
                    "par_value_before": format(old_par, "f"),
                    "par_value_after": format(new_par, "f"),
                    "reference_price_implied_ratio_diagnostic_only": format(price_implied, "f"),
                    "ratio_exactly_matches_par_values": "true",
                    "exact_taiex_session": "",
                    "detail_html_sha256": _sha256_bytes(row["詳細資料"].encode("utf-8")),
                }
            )
    if len(output) != 14:
        raise BuildError(f"unexpected_exact_par_value_event_count:{len(output)}")
    return output


def _write_csv(path: Path, fields: tuple[str, ...], rows: Iterable[dict[str, Any]]) -> int:
    count = 0
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def _write_csv_gz(path: Path, fields: tuple[str, ...], rows: Iterable[dict[str, Any]]) -> int:
    count = 0
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def build(output_dir: Path, staging_root: Path) -> dict[str, Any]:
    if _sha256_file(SOURCE_ARCHIVE) != EXPECTED_SOURCE_ARCHIVE_SHA256:
        raise BuildError("source_archive_sha256_changed")
    if _sha256_file(V8_ARCHIVE) != EXPECTED_V8_ARCHIVE_SHA256:
        raise BuildError("v8_archive_sha256_changed")
    if _sha256_file(ACTION_PATH_ARCHIVE) != EXPECTED_ACTION_PATH_ARCHIVE_SHA256:
        raise BuildError("action_path_archive_sha256_changed")
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise BuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise BuildError("output_exists_create_only")
    staging_root = staging_root if staging_root.is_absolute() else ROOT / staging_root
    staging_root = Path(os.path.abspath(os.fspath(staging_root)))
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_root.mkdir(parents=True, exist_ok=True)
    if staging_root.resolve().drive != output_dir.parent.resolve().drive:
        raise BuildError("staging_and_destination_must_share_volume")
    stage = Path(tempfile.mkdtemp(prefix="tpex-par-value-windows-", dir=staging_root))

    with ZipFile(SOURCE_ARCHIVE) as source_archive, ZipFile(V8_ARCHIVE) as v8_archive, ZipFile(ACTION_PATH_ARCHIVE) as action_archive:
        if source_archive.testzip() is not None or v8_archive.testzip() is not None or action_archive.testzip() is not None:
            raise BuildError("input_zip_crc_failure")
        source_manifest, source_receipts = _capture_identity(source_archive, EXPECTED_SOURCE_ARCHIVE_SHA256)
        events = _validate_source_rows(source_archive, source_manifest, source_receipts)

        calendar = {
            row["session_date"]
            for row in _dict_rows_from_gzip_member(v8_archive, V8_CALENDAR_MEMBER)
        }
        if not calendar:
            raise BuildError("v8_taiex_calendar_empty")
        for event in events:
            event["exact_taiex_session"] = str(event["event_date"] in calendar).lower()

        action_keys: set[tuple[str, str, str]] = set()
        for row in _dict_rows_from_gzip_member(action_archive, ACTION_CROSSWALK_MEMBER):
            action_keys.add((row["sample_id"], row["symbol"], row["mapped_taiex_session_date"]))

        by_symbol: dict[str, list[dict[str, Any]]] = {}
        for event in events:
            if event["exact_taiex_session"] != "true":
                continue
            by_symbol.setdefault(str(event["symbol"]), []).append(event)

        windows: list[dict[str, str]] = []
        per_event_windows: dict[str, int] = {str(item["event_record_id"]): 0 for item in events}
        parent_rows_without_complete_window = 0
        for row in _dict_rows_from_gzip_member(v8_archive, V8_MATRIX_MEMBER):
            matching = by_symbol.get(row["symbol"], [])
            if not matching:
                continue
            if not row["entry_date"] or not row["exit_date"]:
                parent_rows_without_complete_window += 1
                continue
            entry = date.fromisoformat(row["entry_date"])
            exit_day = date.fromisoformat(row["exit_date"])
            for event in matching:
                event_day = date.fromisoformat(str(event["event_date"]))
                if not entry < event_day <= exit_day:
                    continue
                event_id = str(event["event_record_id"])
                per_event_windows[event_id] += 1
                windows.append(
                    {
                        "sample_id": row["sample_id"],
                        "symbol": row["symbol"],
                        "event_record_id": event_id,
                        "event_date": event_day.isoformat(),
                        "entry_date": row["entry_date"],
                        "exit_date": row["exit_date"],
                        "label_available_at": row["label_available_at"],
                        "parent_label_status": row["label_status"],
                        "parent_forward_excess_return_total_return_bp": row["forward_excess_return_total_return_bp"],
                        "parent_stock_total_return_bp": row["stock_total_return_bp"],
                        "parent_benchmark_total_return_bp": row["benchmark_total_return_bp"],
                        "parent_stock_action_factor_product_decimal": row["stock_action_factor_product_decimal"],
                        "parent_action_event_count_holding20": row["action_event_count_holding20"],
                        "same_sample_symbol_session_has_action_path_v2_row": str(
                            (row["sample_id"], row["symbol"], event_day.isoformat()) in action_keys
                        ).lower(),
                        "candidate_share_factor_from_exact_par_ratio": str(
                            next(item["share_factor_from_exact_par_ratio"] for item in events if item["event_record_id"] == event_id)
                        ),
                        "factor_applied_to_parent_label": "false",
                    }
                )

        source_event_csv = stage / "tpex_par_value_exact_event_candidates.csv"
        event_windows_gz = stage / "tpex_par_value_event_window_candidates.csv.gz"
        event_count = _write_csv(source_event_csv, EVENT_FIELDS, events)
        window_count = _write_csv_gz(event_windows_gz, WINDOW_FIELDS, windows)
        total_candidates = len(windows)
        mature_windows = sum(row["parent_label_status"] == V8_MATURE_STATUS for row in windows)
        action_overlap = sum(row["same_sample_symbol_session_has_action_path_v2_row"] == "true" for row in windows)
        report = {
            "schema_version": "baldr.tpex_par_value_event_window_audit.v1",
            "status": "passed_strict_source_and_window_readback",
            "source_archive_sha256": EXPECTED_SOURCE_ARCHIVE_SHA256,
            "v8_parent_archive_sha256": EXPECTED_V8_ARCHIVE_SHA256,
            "action_path_v2_archive_sha256": EXPECTED_ACTION_PATH_ARCHIVE_SHA256,
            "source_year_groups": len(source_receipts),
            "source_year_groups_with_exact_date_echo_and_valid_table": len(source_receipts),
            "source_event_count_by_category": source_manifest["source_row_counts_by_category"],
            "strict_source_event_count": event_count,
            "exact_par_value_ratio_matches": sum(row["ratio_exactly_matches_par_values"] == "true" for row in events),
            "exact_taiex_session_event_count": sum(row["exact_taiex_session"] == "true" for row in events),
            "tpex_par_value_events_with_top150_holding_window": len(per_event_windows) - sum(value == 0 for value in per_event_windows.values()),
            "source_events_without_top150_holding_window": sum(value == 0 for value in per_event_windows.values()),
            "event_window_candidate_rows": total_candidates,
            "parent_rows_for_event_symbols_without_complete_entry_exit": parent_rows_without_complete_window,
            "unique_sample_ids": len({row["sample_id"] for row in windows}),
            "mature_parent_candidate_window_rows": mature_windows,
            "same_sample_symbol_session_has_action_path_v2_row": action_overlap,
            "server_pagination_completeness_independently_proven": False,
            "response_table_total_count_matches_returned_rows": True,
            "factors_applied": 0,
            "parent_rows_or_labels_modified": False,
            "qualified_label_count_added": 0,
            "source_historical_completeness_proven": False,
            "global_source_action_coverage_complete": False,
            "label_comparability_gate_passed": False,
            "event_window_join": "sample_id + exact symbol + exact resumption session; entry_date < event_date <= exit_date",
            "factor_source": "explicit TPEx face-value conversion ratio and before/after par values in official row detail; not inferred from rounded reference price",
            "observed_per_event_window_counts": per_event_windows,
        }
        report_path = stage / "report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        readme = (
            "# TPEx 面額變更事件與 Arena 持有窗候選 v1\n\n"
            f"本 sidecar 固定綁定 TPEx 原件包 `{EXPECTED_SOURCE_ARCHIVE_SHA256}`、Top-150 v8 `{EXPECTED_V8_ARCHIVE_SHA256}`，"
            f"以及 action-path v2 `{EXPECTED_ACTION_PATH_ARCHIVE_SHA256}`。嚴格讀回 39 組來源／年度回應；14 筆面額變更均逐筆核對恢復日、停買日、換股率及變更前後面額，並確認換股率等於面額比。\n\n"
            f"14 個事件中有 {report['exact_taiex_session_event_count']} 個日期對應 TAIEX session；其中 {report['tpex_par_value_events_with_top150_holding_window']} 個事件命中 Top-150 持有窗，共 {total_candidates} 列候選窗口、{report['unique_sample_ids']} 個 sample_id。\n\n"
            "`share_factor_from_exact_par_ratio` 取自公告明細中的明確換股率，參考價比率僅作診斷，沒有套用到任何父標籤。候選窗口仍受其他公司行動來源範圍不完整限制；此包不證明未捕獲事件不存在、不建立合格標籤、不改 v8／E0–E3 或正式資料庫，也沒有訓練或上傳。\n"
        )
        (stage / "README.md").write_text(readme, encoding="utf-8", newline="\n")
        artifacts = {}
        for path in (source_event_csv, event_windows_gz, report_path, stage / "README.md"):
            artifacts[path.name] = {"size_bytes": path.stat().st_size, "sha256": _sha256_file(path)}
        manifest = {
            "schema_version": "baldr.arena.tpex_par_value_event_window_candidates.v1",
            "status": "candidate_only",
            "source_page": "https://www.tpex.org.tw/zh-tw/announce/market/change/reference.html",
            "source_archive": str(SOURCE_ARCHIVE.relative_to(ROOT)).replace("\\", "/"),
            "source_archive_sha256": EXPECTED_SOURCE_ARCHIVE_SHA256,
            "v8_archive_sha256": EXPECTED_V8_ARCHIVE_SHA256,
            "action_path_v2_archive_sha256": EXPECTED_ACTION_PATH_ARCHIVE_SHA256,
            "event_count": event_count,
            "event_window_candidate_count": window_count,
            "artifact_hashes": artifacts,
            "qualification": {
                "exact_face_value_share_ratio_verified": True,
                "factor_applied": False,
                "parent_label_values_changed": False,
                "global_source_action_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "new_eligible_labels": 0,
                "formal_database_write": False,
                "training": False,
                "cloud_upload": False,
            },
            "input_hashes": {
                str(SOURCE_ARCHIVE.relative_to(ROOT)).replace("\\", "/"): EXPECTED_SOURCE_ARCHIVE_SHA256,
                str(V8_ARCHIVE.relative_to(ROOT)).replace("\\", "/"): EXPECTED_V8_ARCHIVE_SHA256,
                str(ACTION_PATH_ARCHIVE.relative_to(ROOT)).replace("\\", "/"): EXPECTED_ACTION_PATH_ARCHIVE_SHA256,
            },
        }
        (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")

    archive_path = stage / "arena_tpex_par_value_event_windows_v1.zip"
    with ZipFile(archive_path, "w", ZIP_DEFLATED, compresslevel=6) as archive:
        for path in sorted(stage.iterdir()):
            if path.is_file() and path != archive_path:
                archive.write(path, arcname=path.name)
    archive_sha = _sha256_file(archive_path)
    with ZipFile(archive_path) as archive:
        if archive.testzip() is not None:
            raise BuildError("output_zip_crc_failure")
        if set(archive.namelist()) != {"tpex_par_value_exact_event_candidates.csv", "tpex_par_value_event_window_candidates.csv.gz", "report.json", "README.md", "manifest.json"}:
            raise BuildError("output_zip_member_set_mismatch")
    receipt = {
        "status": "passed",
        "output_archive": str((output_dir / archive_path.name).relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": archive_sha,
        "archive_size_bytes": archive_path.stat().st_size,
        "event_count": event_count,
        "event_window_candidate_count": window_count,
        "qualified_label_count_added": 0,
        "parent_modified": False,
    }
    (stage / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    if output_dir.exists():
        raise BuildError("output_exists_create_only")
    stage.rename(output_dir)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True), flush=True)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    args = parser.parse_args()
    result = build(args.output, args.staging_root)
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
