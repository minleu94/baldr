from __future__ import annotations

"""建立 TWSE 面額／ETF 分割官方候選事件與 Top-150 持有路徑的唯讀對照包。"""

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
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
TWSE_SOURCE_ARCHIVE = ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2/twse_action_type_reference_candidates_v2.zip"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_liquid150_external_action_event_crosswalk_20261109_v3"
EXPECTED_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
EXPECTED_TWSE_SOURCE_SHA256 = "fd2272ae599ab8a072fc0920939a703a8151e64562fd5922f80d350323bd1a74"
SUPERSEDED_V2_SHA256 = "3c9dfc930218f1e2ad157c7689e6382416ee8df53654fd9db312889eed481214"
TWSE_CSV_MEMBER = "twse_action_type_reference_candidates.csv.gz"
PATH_MANIFEST = "manifest.json"
SAMPLE_MEMBER = "sample_windows.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
TAIEX_MEMBER = "taiex_daily_raw.csv.gz"
ACTION_MEMBER = "corporate_action_factor_candidates.csv.gz"
OUT_MANIFEST = "manifest.json"
EVENT_MEMBER = "twse_action_event_crosswalk.csv.gz"
SAMPLE_EVENT_MEMBER = "sample_window_twse_action_event_crosswalk.csv.gz"
REPORT_MEMBER = "crosswalk_report.json"
README_MEMBER = "README.md"

EVENT_FIELDS = (
    "source_id", "source_record_sha256", "source_response_sha256", "source_capture_at_utc",
    "event_type", "source_action_label", "symbol", "issuer_name_as_reported", "event_date",
    "mapped_taiex_session_date", "event_session_mapping_status", "pre_event_close",
    "official_resumption_reference_price", "price_scale_ratio_candidate", "factor_candidate_status",
    "path_universe_status", "parent_action_key_match", "event_day_raw_bar_status",
    "event_day_raw_ohlc_status", "event_day_volume_turnover_status", "holding_window_match_count",
    "mature_parent_label_window_match_count", "action_factor_applied", "source_coverage_status",
    "raw_fields_json",
)
SAMPLE_EVENT_FIELDS = (
    "sample_id", "source_id", "symbol", "decision_date", "entry_date", "exit_date",
    "mapped_taiex_session_date", "event_type", "source_action_label", "factor_candidate_status",
    "price_scale_ratio_candidate", "parent_label_status", "parent_action_event_count_holding20",
    "parent_action_key_match", "action_factor_applied", "source_coverage_status",
)


class CrosswalkError(ValueError):
    """輸入封裝或事件對照違反研究包契約。"""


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


class _DigestWriter:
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
    with archive.open(member) as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json_member(archive: ZipFile, member: str) -> dict[str, Any]:
    with archive.open(member) as raw:
        with io.TextIOWrapper(raw, encoding="utf-8") as text:
            value = json.load(text)
    if not isinstance(value, dict):
        raise CrosswalkError(f"json_member_not_object:{member}")
    return value


def _open_gzip_csv(archive: ZipFile, member: str) -> _GzipCsvContext:
    try:
        raw = archive.open(member)
    except KeyError as exc:
        raise CrosswalkError(f"member_missing:{member}") from exc
    compressed = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
    return _GzipCsvContext(raw, compressed, text)


def _write_csv_member(archive: ZipFile, member: str, fields: tuple[str, ...], rows: Iterator[dict[str, Any]]) -> dict[str, Any]:
    raw = archive.open(member, "w", force_zip64=True)
    digest_writer = _DigestWriter(raw)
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
    with archive.open(member, "w", force_zip64=True) as stream:
        stream.write(value)
    return {"sha256": hashlib.sha256(value).hexdigest(), "stored_bytes": len(value)}


def _read_sessions(archive: ZipFile) -> list[str]:
    sessions: list[str] = []
    with _open_gzip_csv(archive, TAIEX_MEMBER) as text:
        reader = csv.DictReader(text)
        if not reader.fieldnames or "date" not in reader.fieldnames:
            raise CrosswalkError("taiex_date_column_missing")
        for row in reader:
            date = str(row.get("date") or "").strip()
            if len(date) != 10:
                raise CrosswalkError(f"invalid_taiex_date:{date}")
            sessions.append(date)
    if not sessions or sessions != sorted(set(sessions)):
        raise CrosswalkError("taiex_calendar_empty_duplicate_or_unsorted")
    return sessions


def _read_samples(archive: ZipFile) -> tuple[list[dict[str, str]], dict[str, list[dict[str, Any]]]]:
    all_samples: list[dict[str, str]] = []
    by_symbol: dict[str, list[dict[str, Any]]] = defaultdict(list)
    seen: set[str] = set()
    with _open_gzip_csv(archive, SAMPLE_MEMBER) as text:
        reader = csv.DictReader(text)
        required = {"sample_id", "symbol", "decision_date", "entry_date", "exit_date", "label_status", "action_event_count_holding20"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise CrosswalkError("sample_window_columns_missing")
        for row in reader:
            sample_id = str(row.get("sample_id") or "").strip()
            symbol = str(row.get("symbol") or "").strip()
            if not sample_id or not symbol or sample_id in seen:
                raise CrosswalkError(f"invalid_or_duplicate_sample_id:{sample_id}")
            seen.add(sample_id)
            all_samples.append(row)
            entry = str(row.get("entry_date") or "").strip()
            exit_date = str(row.get("exit_date") or "").strip()
            if entry and exit_date:
                if len(entry) != 10 or len(exit_date) != 10 or exit_date < entry:
                    raise CrosswalkError(f"invalid_sample_dates:{sample_id}")
                by_symbol[symbol].append({"row": row, "entry_date": entry, "exit_date": exit_date})
    for symbol, windows in by_symbol.items():
        windows.sort(key=lambda item: (item["entry_date"], item["exit_date"], item["row"]["sample_id"]))
        if [item["entry_date"] for item in windows] != sorted(item["entry_date"] for item in windows):
            raise CrosswalkError(f"sample_entry_dates_unsorted:{symbol}")
        if [item["exit_date"] for item in windows] != sorted(item["exit_date"] for item in windows):
            raise CrosswalkError(f"sample_exit_dates_unsorted:{symbol}")
    return all_samples, by_symbol


def _read_parent_action_keys(archive: ZipFile) -> tuple[set[tuple[str, str]], int]:
    keys: set[tuple[str, str]] = set()
    row_count = 0
    with _open_gzip_csv(archive, ACTION_MEMBER) as text:
        reader = csv.DictReader(text)
        if not reader.fieldnames or not {"symbol", "effective_date"}.issubset(reader.fieldnames):
            raise CrosswalkError("parent_action_columns_missing")
        for row in reader:
            row_count += 1
            symbol = str(row.get("symbol") or "").strip()
            event_date = str(row.get("effective_date") or "").strip()
            if symbol and event_date:
                keys.add((symbol, event_date))
    return keys, row_count


def _read_candidates(archive: ZipFile) -> tuple[dict[str, Any], list[dict[str, str]]]:
    manifest = _read_json_member(archive, "manifest.json")
    if manifest.get("schema_version") != "baldr.arena.twse_action_type_reference_candidates.v2":
        raise CrosswalkError("unexpected_twse_candidate_schema")
    artifact = manifest.get("artifact", {})
    member = str(artifact.get("member") or TWSE_CSV_MEMBER)
    if _sha256_member(archive, member) != artifact.get("sha256"):
        raise CrosswalkError("twse_candidate_member_hash_mismatch")
    rows: list[dict[str, str]] = []
    with _open_gzip_csv(archive, member) as text:
        reader = csv.DictReader(text)
        required = {"source_id", "event_type", "event_date", "symbol", "price_scale_ratio_candidate", "factor_candidate_status", "source_record_sha256", "source_response_sha256", "raw_fields_json"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise CrosswalkError("twse_candidate_columns_missing")
        for row in reader:
            if len(str(row.get("event_date") or "")) != 10:
                raise CrosswalkError(f"invalid_twse_candidate_date:{row.get('event_date')}")
            rows.append(row)
    if len(rows) != artifact.get("row_count"):
        raise CrosswalkError("twse_candidate_row_count_mismatch")
    return manifest, rows


def _read_event_bars(archive: ZipFile, keys: set[tuple[str, str]]) -> tuple[dict[tuple[str, str], list[dict[str, str]]], int]:
    bars: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    scanned = 0
    with _open_gzip_csv(archive, PRICE_MEMBER) as text:
        reader = csv.DictReader(text)
        required = {"date", "symbol", "raw_ohlc_status", "volume_turnover_status"}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise CrosswalkError("daily_price_columns_missing")
        for row in reader:
            scanned += 1
            key = (str(row.get("symbol") or "").strip(), str(row.get("date") or "").strip())
            if key in keys:
                bars[key].append(row)
    return bars, scanned


def _bar_status(symbol: str, mapped_date: str, universe: set[str], bars: dict[tuple[str, str], list[dict[str, str]]]) -> dict[str, str]:
    if symbol not in universe:
        return {"status": "outside_path_universe", "ohlc": "not_joined", "volume": "not_joined"}
    if not mapped_date:
        return {"status": "outside_taiex_calendar_span", "ohlc": "outside_calendar", "volume": "outside_calendar"}
    rows = bars.get((symbol, mapped_date), [])
    if not rows:
        return {"status": "event_day_bar_missing", "ohlc": "missing", "volume": "missing"}
    if len(rows) != 1:
        return {"status": "duplicate_event_day_bars", "ohlc": "duplicate", "volume": "duplicate"}
    row = rows[0]
    ohlc = str(row.get("raw_ohlc_status") or "")
    volume = str(row.get("volume_turnover_status") or "")
    return {
        "status": "event_day_bar_present" if ohlc == "complete_positive_raw_ohlc" else "event_day_bar_present_ohlc_incomplete",
        "ohlc": ohlc,
        "volume": volume,
    }


def build(args: argparse.Namespace) -> dict[str, Any]:
    path_archive_path = args.path_zip.resolve()
    twse_archive_path = args.twse_source_zip.resolve()
    output_dir = args.output_dir.absolute()
    try:
        relative = output_dir.relative_to(ROOT)
    except ValueError as exc:
        raise CrosswalkError("output_must_be_under_repository_output") from exc
    if not relative.parts or relative.parts[0] != "output" or output_dir.exists():
        raise CrosswalkError("output_must_be_new_repository_output_directory")
    if _sha256_file(path_archive_path) != EXPECTED_PATH_SHA256:
        raise CrosswalkError("parent_raw_path_archive_hash_mismatch")
    if _sha256_file(twse_archive_path) != EXPECTED_TWSE_SOURCE_SHA256:
        raise CrosswalkError("twse_official_candidate_archive_hash_mismatch")

    temp_dir = output_dir.with_name(output_dir.name + ".tmp-" + uuid.uuid4().hex[:12])
    temp_dir.mkdir(parents=False)
    archive_path = temp_dir / "arena_liquid150_external_action_event_crosswalk_v3.zip"
    with ZipFile(path_archive_path) as path_archive, ZipFile(twse_archive_path) as twse_archive:
        if path_archive.testzip() is not None or twse_archive.testzip() is not None:
            raise CrosswalkError("input_zip_crc_failed")
        path_manifest = _read_json_member(path_archive, PATH_MANIFEST)
        expected_members = path_manifest.get("artifact_hashes", {})
        for member in (SAMPLE_MEMBER, PRICE_MEMBER, TAIEX_MEMBER, ACTION_MEMBER):
            if _sha256_member(path_archive, member) != expected_members.get(member, {}).get("sha256"):
                raise CrosswalkError(f"parent_member_hash_mismatch:{member}")
        source_manifest, source_rows = _read_candidates(twse_archive)
        samples, windows_by_symbol = _read_samples(path_archive)
        universe = set(windows_by_symbol)
        sessions = _read_sessions(path_archive)
        parent_action_keys, parent_action_row_count = _read_parent_action_keys(path_archive)

        event_contexts: list[dict[str, Any]] = []
        sample_event_rows: list[dict[str, Any]] = []
        bar_keys: set[tuple[str, str]] = set()
        for source in source_rows:
            event_date = str(source["event_date"])
            session_index = bisect_left(sessions, event_date)
            if session_index == len(sessions):
                mapped_date = ""
                mapping_status = "outside_taiex_calendar_span"
            elif sessions[session_index] == event_date:
                mapped_date = event_date
                mapping_status = "exact_taiex_session"
            else:
                mapped_date = sessions[session_index]
                mapping_status = "mapped_to_next_taiex_session"
            symbol = str(source["symbol"])
            hits: list[dict[str, str]] = []
            if symbol in universe and mapped_date:
                symbol_windows = windows_by_symbol.get(symbol, [])
                entries = [item["entry_date"] for item in symbol_windows]
                exits = [item["exit_date"] for item in symbol_windows]
                left = bisect_left(exits, mapped_date)
                right = bisect_left(entries, mapped_date)
                for window in symbol_windows[left:right]:
                    if not (window["entry_date"] < mapped_date <= window["exit_date"]):
                        continue
                    row = window["row"]
                    hit = {
                        "sample_id": row["sample_id"],
                        "source_id": source["source_id"],
                        "symbol": symbol,
                        "decision_date": row["decision_date"],
                        "entry_date": window["entry_date"],
                        "exit_date": window["exit_date"],
                        "mapped_taiex_session_date": mapped_date,
                        "event_type": source["event_type"],
                        "source_action_label": source.get("source_action_label", ""),
                        "factor_candidate_status": source["factor_candidate_status"],
                        "price_scale_ratio_candidate": source.get("price_scale_ratio_candidate", ""),
                        "parent_label_status": row.get("label_status", ""),
                        "parent_action_event_count_holding20": row.get("action_event_count_holding20", ""),
                        "parent_action_key_match": str((symbol, event_date) in parent_action_keys).lower(),
                        "action_factor_applied": "false",
                        "source_coverage_status": "supplemental_official_candidate_not_in_parent_factor_scope",
                    }
                    sample_event_rows.append(hit)
                    hits.append(hit)
            if symbol in universe and mapped_date:
                bar_keys.add((symbol, mapped_date))
            event_contexts.append({"source": source, "mapped_date": mapped_date, "mapping_status": mapping_status, "hits": hits})

        bars, daily_rows_scanned = _read_event_bars(path_archive, bar_keys)
        event_outputs: list[dict[str, Any]] = []
        for context in event_contexts:
            source = context["source"]
            symbol = str(source["symbol"])
            mapped_date = str(context["mapped_date"])
            hit_rows = context["hits"]
            bar = _bar_status(symbol, mapped_date, universe, bars)
            if symbol not in universe:
                path_status = "outside_path_universe"
            elif not mapped_date:
                path_status = "outside_taiex_calendar_span"
            elif not hit_rows:
                path_status = "no_holding_window_intersection"
            else:
                path_status = "candidate_event_in_holding_windows"
            event_outputs.append({
                **{field: source.get(field, "") for field in (
                    "source_id", "source_record_sha256", "source_response_sha256", "source_capture_at_utc",
                    "event_type", "source_action_label", "symbol", "issuer_name_as_reported", "event_date",
                    "pre_event_close", "official_resumption_reference_price", "price_scale_ratio_candidate",
                    "factor_candidate_status", "raw_fields_json",
                )},
                "mapped_taiex_session_date": mapped_date,
                "event_session_mapping_status": context["mapping_status"],
                "path_universe_status": path_status,
                "parent_action_key_match": str((symbol, str(source["event_date"])) in parent_action_keys).lower(),
                "event_day_raw_bar_status": bar["status"],
                "event_day_raw_ohlc_status": bar["ohlc"],
                "event_day_volume_turnover_status": bar["volume"],
                "holding_window_match_count": len(hit_rows),
                "mature_parent_label_window_match_count": sum(
                    hit["parent_label_status"] == "research_candidate_scoped_action_total_return_excess" for hit in hit_rows
                ),
                "action_factor_applied": "false",
                "source_coverage_status": "supplemental_official_candidate_not_in_parent_factor_scope",
            })

        event_type_counts = Counter(row["event_type"] for row in event_outputs)
        path_status_counts = Counter(row["path_universe_status"] for row in event_outputs)
        mapping_status_counts = Counter(row["event_session_mapping_status"] for row in event_outputs)
        matched_sample_ids = {row["sample_id"] for row in sample_event_rows}
        report = {
            "schema_version": "baldr.arena.external_action_event_crosswalk_report.v3",
            "status": "supplemental_official_candidate_crosswalk_source_completeness_unknown",
            "parent_path_archive_sha256": EXPECTED_PATH_SHA256,
            "twse_source_archive_sha256": EXPECTED_TWSE_SOURCE_SHA256,
            "twse_normalized_member_sha256": source_manifest["artifact"]["sha256"],
            "counts": {
                "source_candidate_rows": len(source_rows),
                "source_candidate_event_type_counts": dict(sorted(event_type_counts.items())),
                "candidate_rows_in_path_universe": sum(row["path_universe_status"] != "outside_path_universe" for row in event_outputs),
                "candidate_rows_matching_parent_action_key": sum(row["parent_action_key_match"] == "true" for row in event_outputs),
                "candidate_rows_with_window_intersection": sum(row["holding_window_match_count"] > 0 for row in event_outputs),
                "candidate_rows_with_event_bar_present": sum(row["event_day_raw_bar_status"] == "event_day_bar_present" for row in event_outputs),
                "candidate_rows_with_event_bar_missing_or_invalid": sum(
                    row["path_universe_status"] != "outside_path_universe"
                    and bool(row["mapped_taiex_session_date"])
                    and row["event_day_raw_bar_status"] != "event_day_bar_present"
                    for row in event_outputs
                ),
                "mapped_session_status_counts": dict(sorted(mapping_status_counts.items())),
                "path_event_status_counts": dict(sorted(path_status_counts.items())),
                "sample_window_event_rows": len(sample_event_rows),
                "distinct_sample_windows_with_external_event": len(matched_sample_ids),
                "sample_window_rows_with_mature_parent_label": sum(
                    row["parent_label_status"] == "research_candidate_scoped_action_total_return_excess" for row in sample_event_rows
                ),
                "parent_action_factor_source_row_count": parent_action_row_count,
                "distinct_parent_action_symbol_effective_date_keys": len(parent_action_keys),
                "daily_price_rows_scanned_for_event_day_join": daily_rows_scanned,
            },
            "qualification": {
                "candidate_ratio_is_final_factor": False,
                "action_factor_applied": False,
                "parent_labels_modified": False,
                "action_source_coverage_complete": False,
                "label_comparability_gate_passed": False,
                "formal_database_written": False,
                "training_performed": False,
                "cloud_upload_performed": False,
            },
            "limitations": [
                "TWTB8U/TWTCAU provide resumption reference prices but not exact share-conversion ratios; price_scale_ratio_candidate is not applied as an approved factor.",
                "Only official candidate rows carried by the supplemental source package are represented; this is not an exhaustive action ledger.",
                "A parent-action key match compares source symbol + raw event_date with parent symbol + effective_date before session mapping. Zero exact-key matches do not prove there is no semantically related parent event because the source date fields may use different event-date definitions.",
                "event_day_raw_bar_status=event_day_bar_present means complete positive OHLC only; volume_turnover_status is a separate field and neither status proves tradability.",
                "A raw event-day bar or holding-window match does not prove event-term completeness, price-basis comparability, or tradability.",
                "The parent v8 labels and raw daily-price paths remain unchanged; label_comparability_gate_passed=false.",
            ],
        }
        readme = (
            "# TWSE supplemental action event crosswalk v3\n\n"
            f"This v3 package supersedes crosswalk v2 ZIP SHA-256 `{SUPERSEDED_V2_SHA256}` to make two interpretations explicit. Crosswalk v2 corrected the null parent-row count from v1.\n\n"
            f"Parent raw-path SHA-256: `{EXPECTED_PATH_SHA256}`. Supplemental official TWSE source ZIP SHA-256: `{EXPECTED_TWSE_SOURCE_SHA256}`.\n\n"
            f"The source package has {len(source_rows)} event candidates. This crosswalk maps each event to the exact or next TAIEX session, links it to matching Top-150 sample windows and raw event-day bars, and checks whether the parent action-factor candidates already contain the same symbol/effective-date key.\n\n"
            "`price_scale_ratio_candidate` is reference-price evidence only. The source does not provide exact share-conversion ratios, so no factor is applied and no parent label is changed. No source row is treated as complete corporate-action coverage.\n\n"
            f"Results: {report['counts']['candidate_rows_in_path_universe']} source events are in the path universe, {report['counts']['candidate_rows_with_window_intersection']} overlap at least one holding window, and {report['counts']['candidate_rows_matching_parent_action_key']} match an existing parent action key. {report['counts']['sample_window_event_rows']} sample/event rows overlap; {report['counts']['sample_window_rows_with_mature_parent_label']} overlap rows currently have a mature parent candidate label.\n\n"
            "The exact-key check compares source `(symbol, raw event_date)` with parent `(symbol, effective_date)` before TAIEX mapping. Zero matches means zero exact key matches only; different event-date definitions may still refer to related actions, so a zero does not establish absence of a parent event.\n\n"
            "`event_day_raw_bar_status=event_day_bar_present` means complete positive OHLC; the volume/turnover state is reported separately. Neither field proves that an order could execute or that the event terms are complete.\n\n"
            "`label_comparability_gate_passed=false`; this artifact is a local-only target/outcome audit sidecar. It does not establish total-return labels, tradability, net return, formal database eligibility, or Colab readiness.\n"
        ).encode("utf-8")
        artifacts: dict[str, dict[str, Any]] = {}
        with ZipFile(archive_path, "w", compression=ZIP_STORED, allowZip64=True) as output:
            artifacts[EVENT_MEMBER] = _write_csv_member(output, EVENT_MEMBER, EVENT_FIELDS, iter(event_outputs))
            artifacts[SAMPLE_EVENT_MEMBER] = _write_csv_member(output, SAMPLE_EVENT_MEMBER, SAMPLE_EVENT_FIELDS, iter(sample_event_rows))
            report_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            artifacts[REPORT_MEMBER] = _write_bytes_member(output, REPORT_MEMBER, report_bytes)
            artifacts[README_MEMBER] = _write_bytes_member(output, README_MEMBER, readme)
            manifest = {
                "schema_version": "baldr.arena.external_action_event_crosswalk_candidate.v3",
                "status": "supplemental_official_candidate_crosswalk_source_completeness_unknown",
                "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "supersedes_v2": {
                    "archive_sha256": SUPERSEDED_V2_SHA256,
                    "reason": [
                        "Clarifies that zero parent key hits only means zero exact symbol/raw_event_date to symbol/effective_date matches; it does not prove no semantically related parent event.",
                        "Clarifies that event_day_raw_bar_status=event_day_bar_present indicates complete positive OHLC only; volume/turnover is separate.",
                    ],
                },
                "parent_path_archive": {
                    "sha256": EXPECTED_PATH_SHA256,
                    "schema_version": path_manifest.get("schema_version"),
                    "members": {member: expected_members[member]["sha256"] for member in (SAMPLE_MEMBER, PRICE_MEMBER, TAIEX_MEMBER, ACTION_MEMBER)},
                },
                "supplemental_twse_source": {
                    "archive_sha256": EXPECTED_TWSE_SOURCE_SHA256,
                    "schema_version": source_manifest.get("schema_version"),
                    "normalized_member": source_manifest["artifact"]["member"],
                    "normalized_member_sha256": source_manifest["artifact"]["sha256"],
                    "row_count": source_manifest["artifact"]["row_count"],
                    "sources": source_manifest.get("sources", []),
                },
                "event_join_contract": {
                    "session_mapping": "exact TAIEX session or next session using bisect_left; dates beyond captured calendar remain unmapped",
                    "holding_window": "entry_date < mapped_taiex_session_date <= exit_date",
                    "parent_action_key": "exact-key comparison: source symbol + raw event_date versus parent symbol + effective_date before session mapping; a miss is not proof no related action",
                    "raw_event_day_bar": "symbol + mapped_taiex_session_date; event_day_raw_bar_status=present means complete positive OHLC only; volume/turnover status is separate",
                    "candidate_price_ratio_applied": False,
                    "missing_source_row_implies_no_action": False,
                },
                "qualification": report["qualification"],
                "counts": report["counts"],
                "artifact_hashes": artifacts,
            }
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            manifest_artifact = _write_bytes_member(output, OUT_MANIFEST, manifest_bytes)

    with ZipFile(archive_path) as archive:
        if archive.testzip() is not None:
            raise CrosswalkError("output_zip_crc_failed")
        if _read_json_member(archive, OUT_MANIFEST).get("schema_version") != manifest["schema_version"]:
            raise CrosswalkError("output_manifest_readback_mismatch")
        for member, record in artifacts.items():
            if _sha256_member(archive, member) != record["sha256"]:
                raise CrosswalkError(f"output_member_hash_mismatch:{member}")

    receipt = {
        "schema_version": "baldr.arena.external_action_event_crosswalk_build_receipt.v3",
        "status": "PASS",
        "archive": archive_path.name,
        "archive_sha256": _sha256_file(archive_path),
        "archive_bytes": archive_path.stat().st_size,
        "manifest_sha256": manifest_artifact["sha256"],
        "artifact_hashes": artifacts,
        "output_directory": str(output_dir),
        "parent_path_archive_sha256": EXPECTED_PATH_SHA256,
        "twse_source_archive_sha256": EXPECTED_TWSE_SOURCE_SHA256,
        "formal_database_written": False,
        "parent_labels_modified": False,
        "action_factor_applied": False,
        "training_performed": False,
        "cloud_upload_performed": False,
    }
    (temp_dir / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    temp_dir.rename(output_dir)
    return receipt


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path-zip", type=Path, default=PATH_ARCHIVE)
    parser.add_argument("--twse-source-zip", type=Path, default=TWSE_SOURCE_ARCHIVE)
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
