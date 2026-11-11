"""建立 2025–2026 官方停復牌觀測事件與 Top-150 的唯讀候選對照包 v2。"""

from __future__ import annotations

import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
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
EVENT_PUBLICATION = ROOT / "output/official_market_event_research/label-window-2026-09-to-10-22/runs/official-market-events-aeab03ab7b3fa11eb4aac2f1"
EVENT_MANIFEST = EVENT_PUBLICATION / "manifest.json"
EVENTS_JSONL = EVENT_PUBLICATION / "canonical/events.jsonl"
RAW_INDEX = EVENT_PUBLICATION / "raw_index.jsonl"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_liquid150_observed_halt_resume_crosswalk_20261109_v2"
EXPECTED_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
EXPECTED_EVENT_MANIFEST_HASH = "sha256:af4373af67aaac8e559cb9e0a848f1686aaf21b769744f0ff130158f2ef4fe1e"
EXPECTED_EVENT_MANIFEST_FILE_SHA256 = "bea58eb7da141f000fe7c10e2031d69685fb3e71addd140dd1c23e8be8eea45b"
EXPECTED_EVENTS_SHA256 = "sha256:c506024a48d0fe8f1c143bd6fa21af40ede4df347bade57e6ab6820750495d49"
EXPECTED_RAW_INDEX_SHA256 = "sha256:c760a3200cf4831ad07caf5cd60173382dd8b547f7c73ca2c540a1d6c79c57f1"
TAIPEI_FIXED_OFFSET = timezone(timedelta(hours=8))

PATH_MANIFEST = "manifest.json"
SAMPLE_MEMBER = "sample_windows.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
TAIEX_MEMBER = "taiex_daily_raw.csv.gz"
ACTION_MEMBER = "corporate_action_factor_candidates.csv.gz"
OUT_MANIFEST = "manifest.json"
EVENTS_MEMBER = "observed_halt_resume_events_in_path_universe_v2.csv.gz"
SAMPLE_EVENTS_MEMBER = "sample_window_observed_halt_resume_events_v2.csv.gz"
REPORT_MEMBER = "crosswalk_report.json"
README_MEMBER = "README.md"
ALLOWED_EVENT_TYPES = {"trading_halt", "trading_resume"}
HALT_RESUME_SOURCE_IDS = {"twse.TWTAWU.halt_resume", "tpex.sprcHis.halt_resume"}
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"

EVENT_FIELDS = (
    "event_id", "revision_id", "event_chain_id", "predecessor_event_id", "source_id", "source_version",
    "venue", "symbol", "security_name", "event_type", "effective_at", "available_at",
    "availability_basis", "effective_precision", "effective_timezone_status", "event_date",
    "effective_local_time", "intraday_effect_status", "mapped_taiex_session_date",
    "event_session_mapping_status", "revision_availability_ambiguous", "raw_response_sha256",
    "source_record_hash", "source_record_json", "path_universe_status", "path_venue_identity_status",
    "event_day_bar_identity_status", "event_day_symbol_date_candidate_status",
    "event_day_symbol_date_candidate_ohlc_status", "event_day_symbol_date_candidate_volume_turnover_status",
    "holding_window_match_count", "distinct_sample_window_match_count", "mature_parent_label_window_match_count",
    "source_coverage_status",
)
SAMPLE_EVENT_FIELDS = (
    "sample_id", "event_id", "event_chain_id", "source_id", "venue", "symbol", "event_type",
    "effective_at", "available_at", "event_date", "effective_local_time", "intraday_effect_status",
    "mapped_taiex_session_date", "decision_date", "entry_date",
    "exit_date", "label_status", "parent_action_event_count_holding20", "event_on_entry_session_date_candidate",
    "event_on_exit_session_date_candidate", "sample_match_status", "path_venue_identity_status", "action_applied", "tradability_status",
)


class CrosswalkError(ValueError):
    """來源出版或事件對照不符合研究包輸入契約。"""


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
            result = json.load(text)
    if not isinstance(result, dict):
        raise CrosswalkError(f"json_member_not_object:{member}")
    return result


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


def _read_path_calendar(archive: ZipFile) -> tuple[dict[str, Any], list[str]]:
    manifest = _read_json_member(archive, PATH_MANIFEST)
    sessions: list[str] = []
    with _open_gzip_csv(archive, TAIEX_MEMBER) as text:
        reader = csv.DictReader(text)
        if not reader.fieldnames or "date" not in reader.fieldnames:
            raise CrosswalkError("taiex_date_column_missing")
        for row in reader:
            day = str(row.get("date") or "").strip()
            if len(day) != 10:
                raise CrosswalkError(f"invalid_taiex_date:{day}")
            sessions.append(day)
    if not sessions or sessions != sorted(set(sessions)):
        raise CrosswalkError("taiex_calendar_empty_duplicate_or_unsorted")
    return manifest, sessions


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


def _read_restriction_events(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    if _sha256_file(EVENT_MANIFEST) != EXPECTED_EVENT_MANIFEST_FILE_SHA256:
        raise CrosswalkError("market_event_manifest_file_hash_mismatch")
    if manifest.get("manifest_hash") != EXPECTED_EVENT_MANIFEST_HASH:
        raise CrosswalkError("market_event_manifest_identity_mismatch")
    events_record = manifest.get("canonical_events", {})
    raw_index_record = manifest.get("raw_index", {})
    if events_record.get("file_hash") != EXPECTED_EVENTS_SHA256 or raw_index_record.get("file_hash") != EXPECTED_RAW_INDEX_SHA256:
        raise CrosswalkError("market_event_manifest_member_hash_mismatch")
    if _sha256_file(EVENTS_JSONL) != EXPECTED_EVENTS_SHA256.removeprefix("sha256:"):
        raise CrosswalkError("canonical_market_event_hash_mismatch")
    if _sha256_file(RAW_INDEX) != EXPECTED_RAW_INDEX_SHA256.removeprefix("sha256:"):
        raise CrosswalkError("market_event_raw_index_hash_mismatch")

    coverage_rows = [item for item in manifest.get("coverage", []) if item.get("source_id") in HALT_RESUME_SOURCE_IDS]
    coverage_by_source = {str(item["source_id"]): item for item in coverage_rows}
    if set(coverage_by_source) != HALT_RESUME_SOURCE_IDS or len(coverage_rows) != len(HALT_RESUME_SOURCE_IDS):
        raise CrosswalkError("halt_resume_source_coverage_set_mismatch")
    expected_by_source: dict[str, int] = {}
    for source_id, item in coverage_by_source.items():
        if (
            item.get("requested_start_year") != 2025
            or item.get("requested_end_year") != 2026
            or item.get("complete_year_coverage") is not True
            or item.get("result_only") is not False
        ):
            raise CrosswalkError(f"halt_resume_source_coverage_not_complete:{source_id}")
        expected_by_source[source_id] = int(item.get("parsed_event_count", -1))

    events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    observed_by_source: Counter[str] = Counter()
    with EVENTS_JSONL.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            row = json.loads(line)
            if row.get("event_type") not in ALLOWED_EVENT_TYPES:
                continue
            if row.get("source_id") not in HALT_RESUME_SOURCE_IDS or row.get("formal_trading_restriction_allowed") is not True:
                raise CrosswalkError(f"non_restriction_event_in_halt_resume_set:{line_number}")
            event_id = str(row.get("event_id") or "")
            if not event_id or event_id in seen_ids:
                raise CrosswalkError(f"missing_or_duplicate_event_id:{line_number}")
            seen_ids.add(event_id)
            effective_at = str(row.get("effective_at") or "")
            available_at = str(row.get("available_at") or "")
            try:
                effective_dt = datetime.fromisoformat(effective_at)
                available_dt = datetime.fromisoformat(available_at)
            except ValueError as exc:
                raise CrosswalkError(f"invalid_event_timestamp:{event_id}") from exc
            if (
                effective_dt.tzinfo is None
                or available_dt.tzinfo is None
                or effective_dt.utcoffset() != timedelta(hours=8)
                or available_dt.utcoffset() != timedelta(hours=8)
            ):
                raise CrosswalkError(f"event_timestamp_not_explicit_taipei_offset:{event_id}")
            effective_local = effective_dt.astimezone(TAIPEI_FIXED_OFFSET)
            event_date = effective_local.date().isoformat()
            observed_by_source[str(row["source_id"])] += 1
            events.append({
                **row,
                "event_date": event_date,
                "effective_local_time": effective_local.time().replace(tzinfo=None).isoformat(),
            })
    if dict(observed_by_source) != expected_by_source:
        raise CrosswalkError(f"halt_resume_event_count_by_source_mismatch:{dict(observed_by_source)}:{expected_by_source}")
    return events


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
        return {"status": "no_symbol_date_bar_candidate", "ohlc": "missing", "volume": "missing"}
    if len(rows) > 1:
        return {"status": "duplicate_symbol_date_bar_candidates", "ohlc": "duplicate", "volume": "duplicate"}
    row = rows[0]
    ohlc = str(row.get("raw_ohlc_status") or "")
    volume = str(row.get("volume_turnover_status") or "")
    return {
        "status": "one_symbol_date_bar_candidate_venue_unconfirmed",
        "ohlc": ohlc,
        "volume": volume,
    }


def build(args: argparse.Namespace) -> dict[str, Any]:
    path_archive_path = args.path_zip.resolve()
    publication_root = args.event_publication.resolve()
    output_dir = args.output_dir.resolve()
    expected_output_dir = DEFAULT_OUTPUT.resolve()
    if output_dir != expected_output_dir:
        raise CrosswalkError("output_must_match_pinned_v2_output_directory")
    expected_output_root = (ROOT / "output").resolve()
    try:
        output_dir.relative_to(expected_output_root)
    except ValueError as exc:
        raise CrosswalkError("output_must_resolve_under_repository_output") from exc
    if output_dir == expected_output_root or output_dir.exists():
        raise CrosswalkError("output_must_be_new_repository_output_directory")
    if publication_root != EVENT_PUBLICATION.resolve():
        raise CrosswalkError("event_publication_root_must_match_pinned_local_source")
    if _sha256_file(path_archive_path) != EXPECTED_PATH_SHA256:
        raise CrosswalkError("parent_path_archive_hash_mismatch")
    event_manifest = json.loads(EVENT_MANIFEST.read_text(encoding="utf-8"))
    events = _read_restriction_events(event_manifest)

    temp_dir = output_dir.with_name(output_dir.name + ".tmp-" + uuid.uuid4().hex[:12])
    temp_dir.mkdir(parents=False)
    archive_path = temp_dir / "arena_liquid150_observed_halt_resume_crosswalk_v2.zip"
    with ZipFile(path_archive_path) as path_archive:
        if path_archive.testzip() is not None:
            raise CrosswalkError("path_archive_crc_failed")
        path_manifest, sessions = _read_path_calendar(path_archive)
        path_artifacts = path_manifest.get("artifact_hashes", {})
        for member in (SAMPLE_MEMBER, PRICE_MEMBER, TAIEX_MEMBER, ACTION_MEMBER):
            if _sha256_member(path_archive, member) != path_artifacts.get(member, {}).get("sha256"):
                raise CrosswalkError(f"parent_path_member_hash_mismatch:{member}")
        samples, windows_by_symbol = _read_samples(path_archive)
        universe = {str(row["symbol"]).strip() for row in samples}

        contexts: list[dict[str, Any]] = []
        sample_event_rows: list[dict[str, Any]] = []
        bar_keys: set[tuple[str, str]] = set()
        for event in events:
            event_date = str(event["event_date"])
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
            symbol = str(event.get("symbol") or "").strip()
            hits: list[dict[str, Any]] = []
            if symbol in universe and mapped_date:
                windows = windows_by_symbol.get(symbol, [])
                entries = [item["entry_date"] for item in windows]
                exits = [item["exit_date"] for item in windows]
                left = bisect_left(exits, mapped_date)
                right = bisect_right(entries, mapped_date)
                for window in windows[left:right]:
                    if not (window["entry_date"] <= mapped_date <= window["exit_date"]):
                        continue
                    sample = window["row"]
                    hit = {
                        "sample_id": sample["sample_id"],
                        "event_id": event["event_id"],
                        "event_chain_id": event.get("event_chain_id", ""),
                        "source_id": event["source_id"],
                        "venue": event.get("venue", ""),
                        "symbol": symbol,
                        "event_type": event["event_type"],
                        "effective_at": event["effective_at"],
                        "available_at": event["available_at"],
                        "mapped_taiex_session_date": mapped_date,
                        "decision_date": sample.get("decision_date", ""),
                        "entry_date": window["entry_date"],
                        "exit_date": window["exit_date"],
                        "label_status": sample.get("label_status", ""),
                        "parent_action_event_count_holding20": sample.get("action_event_count_holding20", ""),
                        "event_date": event["event_date"],
                        "effective_local_time": event["effective_local_time"],
                        "intraday_effect_status": "exact_time_preserved_session_effect_not_inferred",
                        "event_on_entry_session_date_candidate": str(mapped_date == window["entry_date"]).lower(),
                        "event_on_exit_session_date_candidate": str(mapped_date == window["exit_date"]).lower(),
                        "sample_match_status": "symbol_date_window_candidate_venue_unverified",
                        "path_venue_identity_status": "path_sidecar_does_not_include_venue",
                        "action_applied": "false",
                        "tradability_status": "observed_event_only_daily_status_unknown",
                    }
                    sample_event_rows.append(hit)
                    hits.append(hit)
            if symbol in universe and mapped_date:
                bar_keys.add((symbol, mapped_date))
            contexts.append({"event": event, "mapped_date": mapped_date, "mapping_status": mapping_status, "hits": hits})

        bars, daily_rows_scanned = _read_event_bars(path_archive, bar_keys)
        event_outputs: list[dict[str, Any]] = []
        for context in contexts:
            event = context["event"]
            symbol = str(event.get("symbol") or "").strip()
            mapped_date = str(context["mapped_date"])
            hits = context["hits"]
            bar = _bar_status(symbol, mapped_date, universe, bars)
            if symbol not in universe:
                path_status = "outside_path_universe"
            elif not mapped_date:
                path_status = "outside_taiex_calendar_span"
            elif not hits:
                path_status = "no_sample_window_intersection"
            else:
                path_status = "observed_event_in_sample_window"
            event_outputs.append({
                **{field: event.get(field, "") for field in (
                    "event_id", "revision_id", "event_chain_id", "predecessor_event_id", "source_id", "source_version",
                    "venue", "symbol", "security_name", "event_type", "effective_at", "available_at",
                    "availability_basis", "effective_precision", "revision_availability_ambiguous", "raw_response_sha256",
                    "source_record_hash",
                )},
                "effective_timezone_status": "explicit_plus08_offset_verified",
                "event_date": event["event_date"],
                "effective_local_time": event["effective_local_time"],
                "intraday_effect_status": "exact_time_preserved_session_effect_not_inferred",
                "mapped_taiex_session_date": mapped_date,
                "event_session_mapping_status": context["mapping_status"],
                "source_record_json": json.dumps(event.get("source_record", {}), ensure_ascii=False, sort_keys=True, separators=(",", ":")),
                "path_universe_status": (
                    "symbol_date_candidate_in_sample_window_venue_unverified"
                    if hits else (
                        "no_symbol_date_candidate_window_intersection"
                        if symbol in universe and mapped_date else path_status
                    )
                ),
                "path_venue_identity_status": "path_sidecar_does_not_include_venue",
                "event_day_bar_identity_status": (
                    "venue_unverified_symbol_date_candidate_only"
                    if symbol in universe and mapped_date else "not_joined"
                ),
                "event_day_symbol_date_candidate_status": bar["status"],
                "event_day_symbol_date_candidate_ohlc_status": bar["ohlc"],
                "event_day_symbol_date_candidate_volume_turnover_status": bar["volume"],
                "holding_window_match_count": len(hits),
                "distinct_sample_window_match_count": len({hit["sample_id"] for hit in hits}),
                "mature_parent_label_window_match_count": sum(hit["label_status"] == MATURE_LABEL_STATUS for hit in hits),
                "source_coverage_status": "observed_official_events_2025_2026_no_absence_inference",
            })

        event_type_counts = Counter(row["event_type"] for row in event_outputs)
        source_counts = Counter(row["source_id"] for row in event_outputs)
        event_session_counts = Counter(row["event_session_mapping_status"] for row in event_outputs)
        path_status_counts = Counter(row["path_universe_status"] for row in event_outputs)
        bar_status_counts = Counter(row["event_day_symbol_date_candidate_status"] for row in event_outputs)
        sample_hit_type_counts = Counter(row["event_type"] for row in sample_event_rows)
        matched_samples = {row["sample_id"] for row in sample_event_rows}
        report = {
            "schema_version": "baldr.arena.observed_halt_resume_crosswalk_report.v2",
            "status": "observed_event_crosswalk_daily_tradability_unknown",
            "parent_path_archive_sha256": EXPECTED_PATH_SHA256,
            "event_publication_id": event_manifest.get("publication_id"),
            "event_manifest_hash": event_manifest.get("manifest_hash"),
            "canonical_events_sha256": EXPECTED_EVENTS_SHA256,
            "counts": {
                "canonical_publication_event_rows": event_manifest["canonical_events"]["event_count"],
                "halt_resume_event_rows": len(event_outputs),
                "event_rows_by_type": dict(sorted(event_type_counts.items())),
                "event_rows_by_source": dict(sorted(source_counts.items())),
                "event_rows_by_taiex_mapping": dict(sorted(event_session_counts.items())),
                "event_rows_by_path_status": dict(sorted(path_status_counts.items())),
                "event_rows_by_symbol_date_bar_candidate_status": dict(sorted(bar_status_counts.items())),
                "event_rows_with_symbol_date_sample_window_candidate": sum(row["holding_window_match_count"] > 0 for row in event_outputs),
                "sample_window_symbol_date_candidate_rows": len(sample_event_rows),
                "sample_window_symbol_date_candidate_rows_by_type": dict(sorted(sample_hit_type_counts.items())),
                "distinct_sample_windows_with_symbol_date_candidate": len(matched_samples),
                "sample_window_candidate_rows_with_mature_parent_label": sum(row["label_status"] == MATURE_LABEL_STATUS for row in sample_event_rows),
                "daily_price_rows_scanned_for_event_bar_join": daily_rows_scanned,
            },
            "source_coverage": [
                {key: value for key, value in item.items() if key in {
                    "source_id", "venue", "requested_start_year", "requested_end_year", "complete_year_coverage",
                    "raw_row_count", "parsed_event_count", "min_effective_at", "max_effective_at", "result_only",
                }}
                for item in event_manifest.get("coverage", [])
                if item.get("source_id") in HALT_RESUME_SOURCE_IDS
            ],
            "time_contract": {
                "source_timezone_offset": "+08:00",
                "date_mapping_uses_taipei_local_date": True,
                "event_intraday_effect_inferred": False,
            },
            "qualification": {
                "daily_tradability_status_complete": False,
                "halt_intervals_inferred": False,
                "event_factor_or_label_modified": False,
                "formal_database_written": False,
                "training_performed": False,
                "cloud_upload_performed": False,
            },
            "limitations": [
                "本包只列來源明確觀測到的官方停牌／復牌事件，不是逐日可交易狀態表。",
                "沒有事件列代表未知，不代表持續可交易、已復牌或沒有其他限制。",
                "Top-150 價格路徑沒有 venue 欄；事件與樣本／bar 的 symbol-date 對照都是候選配對，市場身分未確認。",
                "原始 effective_at 時間戳及 +08:00 offset 保留；事件日期對照不推斷盤中生效時點或停牌區間。",
                "本包不推斷成交、漲跌停、委託填單、成本或 benchmark 總報酬基礎。",
                "事件與樣本窗口對照是 outcome-side 稽核旁表，不是模型特徵或標籤。",
            ],
        }
        readme = (
            "# 官方停復牌觀測事件交叉表 v2\n\n"
            f"父價格路徑 SHA-256：`{EXPECTED_PATH_SHA256}`。事件出版批次：`{event_manifest.get('publication_id')}`；manifest 檔案 SHA-256：`{EXPECTED_EVENT_MANIFEST_FILE_SHA256}`；manifest 身分 hash：`{event_manifest.get('manifest_hash')}`；canonical event JSONL SHA-256：`{EXPECTED_EVENTS_SHA256}`。\n\n"
            f"來源中有 {len(event_outputs)} 筆符合 TWSE／TPEx 核准來源的 `trading_halt`／`trading_resume` 事件。事件保留原始時間戳、修訂 ID、source record hash，並按 +08:00 本地日期對照到 TAIEX session 日期與樣本窗口。\n\n"
            f"共有 {report['counts']['event_rows_with_symbol_date_sample_window_candidate']} 筆事件／窗口候選交集，涉及 {len(matched_samples)} 個不同 sample_id；其中 {report['counts']['sample_window_candidate_rows_with_mature_parent_label']} 列的父標籤狀態為 mature。由於父價格路徑沒有 venue，這些都是 symbol-date 候選配對，不是已確認的同市場命中，也不代表成交失敗或修正標籤。\n\n"
            "未觀測到事件仍是 unknown。本包不推斷事件盤中生效、停牌區間、逐日可交易狀態、漲跌停、成交、成本、還原價格或淨報酬；沒有改正式資料或父標籤。\n"
        ).encode("utf-8")

        artifacts: dict[str, dict[str, Any]] = {}
        with ZipFile(archive_path, "w", compression=ZIP_STORED, allowZip64=True) as output:
            artifacts[EVENTS_MEMBER] = _write_csv_member(output, EVENTS_MEMBER, EVENT_FIELDS, iter(event_outputs))
            artifacts[SAMPLE_EVENTS_MEMBER] = _write_csv_member(output, SAMPLE_EVENTS_MEMBER, SAMPLE_EVENT_FIELDS, iter(sample_event_rows))
            report_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            artifacts[REPORT_MEMBER] = _write_bytes_member(output, REPORT_MEMBER, report_bytes)
            artifacts[README_MEMBER] = _write_bytes_member(output, README_MEMBER, readme)
            manifest = {
                "schema_version": "baldr.arena.observed_halt_resume_crosswalk_candidate.v2",
                "status": "observed_event_crosswalk_daily_tradability_unknown",
                "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "parent_path_archive": {
                    "sha256": EXPECTED_PATH_SHA256,
                    "schema_version": path_manifest.get("schema_version"),
                    "members": {member: path_artifacts[member]["sha256"] for member in (SAMPLE_MEMBER, PRICE_MEMBER, TAIEX_MEMBER, ACTION_MEMBER)},
                },
                "event_publication": {
                    "path": str(EVENT_PUBLICATION.relative_to(ROOT)).replace("\\", "/"),
                    "publication_id": event_manifest.get("publication_id"),
                    "manifest_hash": event_manifest.get("manifest_hash"),
                    "manifest_file_sha256": _sha256_file(EVENT_MANIFEST),
                    "manifest_file_sha256_expected": EXPECTED_EVENT_MANIFEST_FILE_SHA256,
                    "canonical_events_sha256": EXPECTED_EVENTS_SHA256,
                    "raw_index_sha256": EXPECTED_RAW_INDEX_SHA256,
                    "coverage": report["source_coverage"],
                },
                "join_contract": {
                    "session_mapping": "candidate date mapping based on explicit +08:00 effective_at local date; exact TAIEX session or next session using bisect_left; intraday effect is not inferred",
                    "window_match": "entry_date <= mapped_taiex_session_date <= exit_date; date-level symbol candidate only because path venue is absent",
                    "event_filter": "event_type in {trading_halt, trading_resume} and formal_trading_restriction_allowed=true",
                    "daily_bar_join": "symbol + mapped TAIEX session as candidate only; path has no venue key, so OHLC/volume status is not attributed to the event venue",
                    "path_venue_identity_verified": False,
                    "event_intraday_effect_inferred": False,
                    "no_event_implies_tradable": False,
                    "halt_interval_inferred": False,
                },
                "qualification": report["qualification"],
                "counts": report["counts"],
                "artifact_hashes": artifacts,
            }
            manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
            manifest_artifact = _write_bytes_member(output, OUT_MANIFEST, manifest_bytes)

    with ZipFile(archive_path) as output:
        if output.testzip() is not None:
            raise CrosswalkError("output_zip_crc_failed")
        if _read_json_member(output, OUT_MANIFEST).get("schema_version") != manifest["schema_version"]:
            raise CrosswalkError("output_manifest_readback_mismatch")
        for member, record in artifacts.items():
            if _sha256_member(output, member) != record["sha256"]:
                raise CrosswalkError(f"output_member_hash_mismatch:{member}")

    receipt = {
        "schema_version": "baldr.arena.observed_halt_resume_crosswalk_build_receipt.v2",
        "status": "PASS",
        "archive": archive_path.name,
        "archive_sha256": _sha256_file(archive_path),
        "archive_bytes": archive_path.stat().st_size,
        "manifest_sha256": manifest_artifact["sha256"],
        "artifact_hashes": artifacts,
        "output_directory": str(output_dir),
        "parent_path_archive_sha256": EXPECTED_PATH_SHA256,
        "event_manifest_hash": event_manifest.get("manifest_hash"),
        "formal_database_written": False,
        "parent_labels_modified": False,
        "event_factor_applied": False,
        "training_performed": False,
        "cloud_upload_performed": False,
    }
    (temp_dir / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    temp_dir.rename(output_dir)
    return receipt


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path-zip", type=Path, default=PATH_ARCHIVE)
    parser.add_argument("--event-publication", type=Path, default=EVENT_PUBLICATION)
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
