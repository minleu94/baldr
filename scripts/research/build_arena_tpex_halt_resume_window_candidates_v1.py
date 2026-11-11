"""建立 TPEx 2020–2024 停復牌事件與 Top-150 持有窗口候選交叉表。"""

from __future__ import annotations

import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import uuid
from typing import Any
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
SOURCE_ARCHIVE = ROOT / (
    "output/ml_arena_tpex_halt_resume_history_20261109_v2/"
    "arena_tpex_halt_resume_history_2014_2026_v2.zip"
)
PATH_ARCHIVE = ROOT / (
    "output/ml_arena_liquid150_forward_price_path_20261109_v1/"
    "arena_liquid150_forward_price_path_v1.zip"
)
DEFAULT_OUTPUT = ROOT / "output/ml_arena_tpex_halt_resume_window_candidates_20261109_v1"

SOURCE_ARCHIVE_SHA256 = "6ada0b56e09b53d777d432951fdc62acc7279119cd40b368721e1d0a60e202db"
PATH_ARCHIVE_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"
SAMPLE_MEMBER_SHA256 = "1807bc1c878a0e20f1492ea9eccc57455623df6da337818dcbb7070513f770ba"
TAIEX_MEMBER_SHA256 = "e7747657054f13012a4a83f10c1f60c3c96ddd8017fd66b7c537f4f2cf761109"

SOURCE_MANIFEST_MEMBER = "manifest.json"
SAMPLE_MEMBER = "sample_windows.csv.gz"
TAIEX_MEMBER = "taiex_daily_raw.csv.gz"
RAW_EVENT_PREFIX = "raw/tpex_sprc_historical_"
YEARS = tuple(range(2020, 2025))
EXPECTED_ROWS_BY_YEAR = {2020: 38, 2021: 38, 2022: 10, 2023: 22, 2024: 38}
EXPECTED_FIELDS = [
    "編號",
    "有價證券類別",
    "有價證券代號",
    "有價證券名稱",
    "暫停交易日期",
    "暫停交易時間",
    "恢復交易日期",
    "恢復交易時間",
]

EVENT_MEMBER = "tpex_halt_resume_events_2020_2024.csv.gz"
WINDOW_EVENT_MEMBER = "tpex_sample_window_event_candidates_2020_2024.csv.gz"
REPORT_MEMBER = "quality_report.json"
README_MEMBER = "README.md"
CAPTURE_MANIFEST_MEMBER = "source_capture_manifest.json"
RAW_MEMBER_PREFIX_OUT = "source_raw/"

EVENT_FIELDS = [
    "source_event_id",
    "source_id",
    "source_year",
    "source_member",
    "source_member_sha256",
    "source_row_index",
    "source_record_hash",
    "source_record_json",
    "record_serial_raw",
    "source_security_category_raw",
    "source_venue_scope",
    "symbol",
    "security_name_raw",
    "event_type",
    "event_date_raw",
    "event_time_raw",
    "event_date_local_candidate",
    "event_time_local_candidate",
    "effective_timezone_status",
    "historical_available_at_status",
    "source_capture_at_utc",
    "mapped_taiex_session_date_candidate",
    "session_mapping_status",
    "sample_window_candidate_count",
    "distinct_sample_id_candidate_count",
    "intraday_effect_status",
    "path_venue_identity_status",
    "daily_tradability_status",
]
WINDOW_EVENT_FIELDS = [
    "sample_id",
    "source_event_id",
    "source_id",
    "source_year",
    "source_venue_scope",
    "symbol",
    "event_type",
    "event_date_raw",
    "event_time_raw",
    "event_date_local_candidate",
    "event_time_local_candidate",
    "mapped_taiex_session_date_candidate",
    "session_mapping_status",
    "decision_date",
    "entry_date",
    "exit_date",
    "label_status",
    "sample_window_match_status",
    "path_venue_identity_status",
    "intraday_effect_status",
    "daily_tradability_status",
    "action_applied",
]


class BuildError(ValueError):
    """來源原件或持有窗口鍵不符合固定契約。"""


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _csv_gzip_bytes(fields: list[str], rows: list[dict[str, Any]]) -> bytes:
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({field: row.get(field, "") for field in fields})
    return gzip.compress(text.getvalue().encode("utf-8"), compresslevel=9, mtime=0)


def _read_csv_gzip_bytes(payload: bytes) -> tuple[list[str], list[dict[str, str]]]:
    with gzip.GzipFile(fileobj=io.BytesIO(payload), mode="rb") as compressed:
        with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
            reader = csv.DictReader(text)
            if not reader.fieldnames:
                raise BuildError("csv_header_missing")
            return list(reader.fieldnames), list(reader)


def _read_json(payload: bytes, label: str) -> dict[str, Any]:
    value = json.loads(payload.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise BuildError(f"json_not_object:{label}")
    return value


def _roc_date(value: Any, source_event_id: str) -> str:
    raw = str(value or "").strip()
    if not raw or raw == "-":
        raise BuildError(f"event_date_missing:{source_event_id}")
    parts = raw.split("/")
    if len(parts) != 3:
        raise BuildError(f"event_date_shape_invalid:{source_event_id}:{raw}")
    try:
        parsed = date(int(parts[0]) + 1911, int(parts[1]), int(parts[2]))
    except ValueError as exc:
        raise BuildError(f"event_date_invalid:{source_event_id}:{raw}") from exc
    return parsed.isoformat()


def _write_archive_member(archive: ZipFile, name: str, payload: bytes) -> dict[str, Any]:
    with archive.open(name, "w", force_zip64=True) as stream:
        stream.write(payload)
    return {"sha256": _sha256_bytes(payload), "stored_bytes": len(payload)}


def _load_tpex_events(
    source_zip: ZipFile,
    source_manifest_bytes: bytes,
) -> tuple[list[dict[str, Any]], dict[str, bytes], dict[str, Any]]:
    source_manifest = _read_json(source_manifest_bytes, SOURCE_MANIFEST_MEMBER)
    if source_manifest.get("schema_version") != "baldr.arena.tpex_halt_resume_raw_research.v2":
        raise BuildError("unexpected_tpex_source_schema")
    annual = {
        int(item["year_parameter"]): item
        for item in source_manifest.get("annual_sources", [])
        if item.get("year_parameter") is not None
    }
    if not set(YEARS).issubset(annual):
        raise BuildError("tpex_annual_source_manifest_incomplete")

    events: list[dict[str, Any]] = []
    raw_members: dict[str, bytes] = {}
    year_counts: dict[str, dict[str, int]] = {}
    for year in YEARS:
        source_id = f"tpex_sprc_historical_{year}"
        member = f"{RAW_EVENT_PREFIX}{year}.json"
        source_record = annual[year]
        payload = source_zip.read(member)
        payload_sha256 = _sha256_bytes(payload)
        if payload_sha256 != source_record.get("sha256"):
            raise BuildError(f"source_payload_hash_mismatch:{year}")
        if source_record.get("status_code") != 200:
            raise BuildError(f"source_http_status_not_200:{year}")
        raw_members[RAW_MEMBER_PREFIX_OUT + f"tpex_sprc_historical_{year}.json"] = payload
        body = _read_json(payload, member)
        tables = body.get("tables")
        if not isinstance(tables, list) or len(tables) != 1:
            raise BuildError(f"source_table_shape_invalid:{year}")
        table = tables[0]
        if table.get("fields") != EXPECTED_FIELDS:
            raise BuildError(f"standard_schema_fields_mismatch:{year}")
        rows = table.get("data")
        if not isinstance(rows, list) or len(rows) != EXPECTED_ROWS_BY_YEAR[year]:
            raise BuildError(f"source_row_count_mismatch:{year}")
        type_counts: Counter[str] = Counter()
        for index, raw_row in enumerate(rows, start=1):
            if not isinstance(raw_row, list) or len(raw_row) != len(EXPECTED_FIELDS):
                raise BuildError(f"source_row_width_mismatch:{year}:{index}")
            record = {EXPECTED_FIELDS[position]: raw_row[position] for position in range(8)}
            halt_date = str(record["暫停交易日期"] or "").strip()
            halt_time = str(record["暫停交易時間"] or "").strip()
            resume_date = str(record["恢復交易日期"] or "").strip()
            resume_time = str(record["恢復交易時間"] or "").strip()
            halt_present = halt_date not in {"", "-"} and halt_time not in {"", "-"}
            resume_present = resume_date not in {"", "-"} and resume_time not in {"", "-"}
            if halt_present == resume_present:
                raise BuildError(f"source_event_pairing_ambiguous:{year}:{index}")
            event_type = "trading_halt" if halt_present else "trading_resume"
            raw_event_date = halt_date if halt_present else resume_date
            raw_event_time = halt_time if halt_present else resume_time
            source_record_json = json.dumps(
                raw_row, ensure_ascii=False, separators=(",", ":")
            )
            source_record_hash = _sha256_bytes(source_record_json.encode("utf-8"))
            source_event_id = (
                f"{source_id}-row-{index:04d}-{source_record_hash[:12]}"
            )
            event_date = _roc_date(raw_event_date, source_event_id)
            symbol = str(record["有價證券代號"] or "").strip()
            if not symbol:
                raise BuildError(f"source_symbol_missing:{source_event_id}")
            category = str(record["有價證券類別"] or "").strip()
            if category != "上櫃股票":
                raise BuildError(f"source_category_not_tpex_stock:{source_event_id}")
            type_counts[event_type] += 1
            events.append(
                {
                    "source_event_id": source_event_id,
                    "source_id": source_id,
                    "source_year": year,
                    "source_member": member,
                    "source_member_sha256": payload_sha256,
                    "source_row_index": index,
                    "source_record_hash": source_record_hash,
                    "source_record_json": source_record_json,
                    "record_serial_raw": str(record["編號"] or ""),
                    "source_security_category_raw": category,
                    "source_venue_scope": "TPEx source query cate=1; sample venue unverified",
                    "symbol": symbol,
                    "security_name_raw": str(record["有價證券名稱"] or ""),
                    "event_type": event_type,
                    "event_date_raw": raw_event_date,
                    "event_time_raw": raw_event_time,
                    "event_date_local_candidate": event_date,
                    "event_time_local_candidate": raw_event_time,
                    "effective_timezone_status": "source_local_fields_without_explicit_offset",
                    "historical_available_at_status": "unknown_not_backfilled_from_capture_time",
                    "source_capture_at_utc": str(source_record.get("finished_at_utc") or ""),
                    "mapped_taiex_session_date_candidate": "",
                    "session_mapping_status": "not_mapped_yet",
                    "sample_window_candidate_count": 0,
                    "distinct_sample_id_candidate_count": 0,
                    "intraday_effect_status": "not_inferred",
                    "path_venue_identity_status": "unverified_path_has_no_venue",
                    "daily_tradability_status": "unknown",
                }
            )
        year_counts[str(year)] = {
            "raw_rows": len(rows),
            "trading_halt_rows": type_counts["trading_halt"],
            "trading_resume_rows": type_counts["trading_resume"],
        }
    if len(events) != 146:
        raise BuildError(f"normalized_event_count_mismatch:{len(events)}")
    total_types = Counter(str(event["event_type"]) for event in events)
    if total_types != Counter({"trading_halt": 73, "trading_resume": 73}):
        raise BuildError(f"normalized_event_type_counts_mismatch:{dict(total_types)}")
    return events, raw_members, {"year_counts": year_counts, "total_type_counts": dict(total_types)}


def _load_path_context(path_zip: ZipFile) -> tuple[list[str], dict[str, list[dict[str, str]]], dict[str, Any]]:
    manifest_bytes = path_zip.read("manifest.json")
    manifest = _read_json(manifest_bytes, "path manifest")
    if manifest.get("schema_version") != "baldr.arena.liquid150_forward_price_path_candidate.v1":
        raise BuildError("unexpected_path_archive_schema")
    artifact_hashes = manifest.get("artifact_hashes", {})
    for member, expected_hash in (
        (SAMPLE_MEMBER, SAMPLE_MEMBER_SHA256),
        (TAIEX_MEMBER, TAIEX_MEMBER_SHA256),
    ):
        payload_hash = _sha256_bytes(path_zip.read(member))
        if payload_hash != expected_hash or artifact_hashes.get(member, {}).get("sha256") != expected_hash:
            raise BuildError(f"path_member_hash_mismatch:{member}")

    sessions: list[str] = []
    taiex_fields, taiex_rows = _read_csv_gzip_bytes(path_zip.read(TAIEX_MEMBER))
    if "date" not in taiex_fields:
        raise BuildError("taiex_date_column_missing")
    for row in taiex_rows:
        session_date = str(row.get("date") or "").strip()
        if len(session_date) != 10:
            raise BuildError(f"invalid_taiex_session_date:{session_date}")
        sessions.append(session_date)
    if not sessions or sessions != sorted(set(sessions)):
        raise BuildError("taiex_calendar_empty_duplicate_or_unsorted")

    sample_fields, sample_rows = _read_csv_gzip_bytes(path_zip.read(SAMPLE_MEMBER))
    required = {
        "sample_id", "symbol", "decision_date", "entry_date", "exit_date", "label_status"
    }
    if not required.issubset(sample_fields):
        raise BuildError("sample_window_required_columns_missing")
    by_symbol: dict[str, list[dict[str, str]]] = defaultdict(list)
    seen: set[str] = set()
    for row in sample_rows:
        sample_id = str(row.get("sample_id") or "").strip()
        symbol = str(row.get("symbol") or "").strip()
        entry_date = str(row.get("entry_date") or "").strip()
        exit_date = str(row.get("exit_date") or "").strip()
        if not sample_id or not symbol or sample_id in seen:
            raise BuildError(f"invalid_or_duplicate_sample_id:{sample_id}")
        seen.add(sample_id)
        if entry_date and exit_date:
            if len(entry_date) != 10 or len(exit_date) != 10 or exit_date < entry_date:
                raise BuildError(f"invalid_sample_window_dates:{sample_id}")
            by_symbol[symbol].append(row)
    if len(seen) != 453450:
        raise BuildError(f"sample_window_row_count_mismatch:{len(seen)}")
    for rows in by_symbol.values():
        rows.sort(key=lambda row: (row["entry_date"], row["exit_date"], row["sample_id"]))
    return sessions, by_symbol, {
        "schema_version": manifest.get("schema_version"),
        "path_manifest_sha256": _sha256_bytes(manifest_bytes),
        "member_sha256": {
            SAMPLE_MEMBER: SAMPLE_MEMBER_SHA256,
            TAIEX_MEMBER: TAIEX_MEMBER_SHA256,
        },
        "sample_window_rows": len(seen),
        "unique_symbols": len(by_symbol),
        "decision_date_range": manifest.get("decision_date_range"),
    }


def _join_events(
    events: list[dict[str, Any]],
    sessions: list[str],
    windows_by_symbol: dict[str, list[dict[str, str]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    window_rows: list[dict[str, Any]] = []
    event_candidates = 0
    unique_sample_ids: set[str] = set()
    type_counts: Counter[str] = Counter()
    status_counts: Counter[str] = Counter()
    for event in events:
        event_date = str(event["event_date_local_candidate"])
        session_index = bisect_left(sessions, event_date)
        if session_index >= len(sessions):
            mapped_date = ""
            mapping_status = "outside_taiex_calendar_span"
        elif sessions[session_index] == event_date:
            mapped_date = event_date
            mapping_status = "exact_taiex_session"
        else:
            mapped_date = sessions[session_index]
            mapping_status = "next_taiex_session_candidate"
        event["mapped_taiex_session_date_candidate"] = mapped_date
        event["session_mapping_status"] = mapping_status
        matches: list[dict[str, str]] = []
        if mapped_date:
            for row in windows_by_symbol.get(str(event["symbol"]), []):
                entry_date = str(row["entry_date"])
                exit_date = str(row["exit_date"])
                if entry_date <= mapped_date <= exit_date:
                    matches.append(row)
        event["sample_window_candidate_count"] = len(matches)
        event["distinct_sample_id_candidate_count"] = len({row["sample_id"] for row in matches})
        if matches:
            event_candidates += 1
        for row in matches:
            sample_id = str(row["sample_id"])
            unique_sample_ids.add(sample_id)
            type_counts[str(event["event_type"])] += 1
            window_rows.append(
                {
                    "sample_id": sample_id,
                    "source_event_id": event["source_event_id"],
                    "source_id": event["source_id"],
                    "source_year": event["source_year"],
                    "source_venue_scope": event["source_venue_scope"],
                    "symbol": event["symbol"],
                    "event_type": event["event_type"],
                    "event_date_raw": event["event_date_raw"],
                    "event_time_raw": event["event_time_raw"],
                    "event_date_local_candidate": event_date,
                    "event_time_local_candidate": event["event_time_local_candidate"],
                    "mapped_taiex_session_date_candidate": mapped_date,
                    "session_mapping_status": mapping_status,
                    "decision_date": row["decision_date"],
                    "entry_date": row["entry_date"],
                    "exit_date": row["exit_date"],
                    "label_status": row["label_status"],
                    "sample_window_match_status": "symbol_session_date_candidate",
                    "path_venue_identity_status": "unverified_path_has_no_venue",
                    "intraday_effect_status": "not_inferred",
                    "daily_tradability_status": "unknown",
                    "action_applied": False,
                }
            )
        status_counts[mapping_status] += 1
    counts = {
        "raw_event_rows": len(events),
        "event_rows_with_any_sample_window_candidates": event_candidates,
        "sample_window_event_candidate_rows": len(window_rows),
        "distinct_sample_ids_with_candidates": len(unique_sample_ids),
        "candidate_rows_by_event_type": dict(type_counts),
        "event_rows_by_session_mapping_status": dict(status_counts),
    }
    return window_rows, counts


def build(output_dir: Path) -> dict[str, Any]:
    # Path.resolve(strict=True) fails with WinError 5 for some read-only ZIPs
    # behind the repository's output junction; lexical absolute paths suffice.
    source_path = SOURCE_ARCHIVE.absolute()
    path_path = PATH_ARCHIVE.absolute()
    if _sha256_file(source_path) != SOURCE_ARCHIVE_SHA256:
        raise BuildError("tpex_source_archive_hash_mismatch")
    if _sha256_file(path_path) != PATH_ARCHIVE_SHA256:
        raise BuildError("parent_price_path_archive_hash_mismatch")
    output_dir = output_dir.absolute()
    default_output = DEFAULT_OUTPUT.absolute()
    if output_dir != default_output:
        raise BuildError("output_dir_must_match_pinned_default")
    if not source_path.is_file() or not path_path.is_file():
        raise BuildError("pinned_input_archive_missing")
    if output_dir.exists():
        raise BuildError("output_dir_already_exists")
    try:
        output_dir.relative_to((ROOT / "output").absolute())
    except ValueError as exc:
        raise BuildError("output_dir_must_be_under_repository_output") from exc

    with ZipFile(source_path, "r") as source_zip, ZipFile(path_path, "r") as path_zip:
        if source_zip.testzip() is not None or path_zip.testzip() is not None:
            raise BuildError("input_archive_crc_failure")
        source_manifest_bytes = source_zip.read(SOURCE_MANIFEST_MEMBER)
        events, raw_members, source_counts = _load_tpex_events(source_zip, source_manifest_bytes)
        sessions, windows_by_symbol, path_context = _load_path_context(path_zip)
        window_rows, join_counts = _join_events(events, sessions, windows_by_symbol)

    event_gzip = _csv_gzip_bytes(EVENT_FIELDS, events)
    window_gzip = _csv_gzip_bytes(WINDOW_EVENT_FIELDS, window_rows)
    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    report: dict[str, Any] = {
        "schema_version": "baldr.arena.tpex_halt_resume_window_candidates_report.v1",
        "status": "candidate_event_window_crosswalk_daily_tradability_unknown",
        "generated_at_utc": generated_at,
        "source_scope": {
            "venue": "TPEx source query scope only; sample venue unverified",
            "requested_years": list(YEARS),
            "source_archive_sha256": SOURCE_ARCHIVE_SHA256,
            "normalized_source_rows": source_counts,
            "excluded_legacy_schema_years": [2014, 2015, 2016, 2017, 2018, 2019],
            "excluded_legacy_rows": 1194,
        },
        "parent_path": {
            "archive_sha256": PATH_ARCHIVE_SHA256,
            **path_context,
        },
        "counts": {
            **join_counts,
            "event_members_sha256": _sha256_bytes(event_gzip),
            "window_event_members_sha256": _sha256_bytes(window_gzip),
        },
        "qualification": {
            "daily_tradability_status_complete": False,
            "same_venue_identity_verified": False,
            "halt_intervals_inferred": False,
            "intraday_effect_inferred": False,
            "historical_available_at_established": False,
            "action_factor_applied": False,
            "parent_labels_modified": False,
            "model_features_created": False,
            "formal_database_written": False,
            "training_performed": False,
            "cloud_upload_performed": False,
        },
        "limitations": [
            "只正規化 2020–2024 的標準八欄 TPEx 原始列；2014–2019 舊格式列維持 unknown。",
            "來源日期使用民國年轉西元以作候選鍵；事件欄位無明示時區偏移，不補歷史 available_at。",
            "TPEx 查詢 cate=1 及來源類別欄不證明 v8 樣本的歷史 venue；所有樣本交集均為 symbol/date 候選。",
            "停牌與復牌原始列不配成區間；事件日期不推論盤中生效、每日可交易或成交狀態。",
            "未匹配事件或樣本列維持 unknown，不表示沒有停復牌事件或正常可交易。",
            "事件／窗口旁表是 outcome-side audit，不是模型特徵或標籤。",
        ],
    }
    readme = (
        "# TPEx 2020–2024 停復牌持有窗口候選旁表 v1\n\n"
        f"原始 TPEx 歷史包 SHA-256：`{SOURCE_ARCHIVE_SHA256}`。\n\n"
        f"父價格路徑 ZIP SHA-256：`{PATH_ARCHIVE_SHA256}`。\n\n"
        f"依原始標準欄名解析 {len(events)} 筆事件列，停牌 {source_counts['total_type_counts']['trading_halt']} 筆、復牌 {source_counts['total_type_counts']['trading_resume']} 筆；其中 {join_counts['sample_window_event_candidate_rows']} 列與持有窗口形成日期／代號候選交集，涵蓋 {join_counts['distinct_sample_ids_with_candidates']} 個 sample_id。\n\n"
        "來源日期與時間只作候選事件欄位；TPEx 來源範圍不證明樣本歷史市場身分。旁表不配對停復牌區間、不推論盤中影響或每日可交易狀態、不修改父標籤，也不加入特徵矩陣。2014–2019 欄名與資料列寬度不一致的 1,194 列維持 unknown。\n"
    ).encode("utf-8")
    report_bytes = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    artifacts_payloads: dict[str, bytes] = {
        EVENT_MEMBER: event_gzip,
        WINDOW_EVENT_MEMBER: window_gzip,
        REPORT_MEMBER: report_bytes,
        README_MEMBER: readme,
        CAPTURE_MANIFEST_MEMBER: source_manifest_bytes,
        **raw_members,
    }
    artifact_hashes = {
        name: {"sha256": _sha256_bytes(payload), "stored_bytes": len(payload)}
        for name, payload in artifacts_payloads.items()
    }
    manifest: dict[str, Any] = {
        "schema_version": "baldr.arena.tpex_halt_resume_window_candidates.v1",
        "status": "candidate_event_window_crosswalk_daily_tradability_unknown",
        "created_at_utc": generated_at,
        "source_archive": {
            "path": str(source_path.relative_to(ROOT)).replace("\\", "/"),
            "sha256": SOURCE_ARCHIVE_SHA256,
            "capture_manifest_sha256": _sha256_bytes(source_manifest_bytes),
            "requested_years": list(YEARS),
            "source_rows": source_counts,
        },
        "parent_path_archive": {
            "path": str(path_path.relative_to(ROOT)).replace("\\", "/"),
            "sha256": PATH_ARCHIVE_SHA256,
            **path_context,
        },
        "join_contract": {
            "source_event_normalization": "one row per populated suspension or resumption date/time pair; preserve source row and raw fields",
            "roc_date_conversion": "ROC year + 1911; dates outside their requested source year fail closed",
            "session_mapping": "exact TAIEX session or next session candidate by bisect_left; event effect is not inferred",
            "window_match": "entry_date <= mapped TAIEX session candidate <= exit_date; symbol/date candidate only",
            "path_venue_identity_verified": False,
            "event_pairing_or_interval_inferred": False,
            "daily_tradability_inferred": False,
            "no_match_implies_no_event": False,
        },
        "qualification": report["qualification"],
        "counts": report["counts"],
        "artifact_hashes": artifact_hashes,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")

    temp_dir = output_dir.with_name(output_dir.name + ".tmp-" + uuid.uuid4().hex[:10])
    temp_dir.mkdir(parents=False)
    archive_path = temp_dir / "arena_tpex_halt_resume_window_candidates_v1.zip"
    with ZipFile(archive_path, "w", compression=ZIP_STORED, allowZip64=True) as archive:
        for name, payload in artifacts_payloads.items():
            archive.writestr(name, payload)
        archive.writestr("manifest.json", manifest_bytes)
    with ZipFile(archive_path, "r") as archive:
        if archive.testzip() is not None:
            raise BuildError("output_zip_crc_failure")
        archived_manifest = _read_json(archive.read("manifest.json"), "output manifest")
        if archived_manifest.get("schema_version") != manifest["schema_version"]:
            raise BuildError("output_manifest_readback_mismatch")
        for name, expected in artifact_hashes.items():
            if _sha256_bytes(archive.read(name)) != expected["sha256"]:
                raise BuildError(f"output_member_hash_mismatch:{name}")
        event_columns, event_rows = _read_csv_gzip_bytes(archive.read(EVENT_MEMBER))
        window_columns, readback_window_rows = _read_csv_gzip_bytes(archive.read(WINDOW_EVENT_MEMBER))
        if event_columns != EVENT_FIELDS or len(event_rows) != 146:
            raise BuildError("event_member_readback_mismatch")
        if window_columns != WINDOW_EVENT_FIELDS or len(readback_window_rows) != len(window_rows):
            raise BuildError("window_event_member_readback_mismatch")

    receipt = {
        "schema_version": "baldr.arena.tpex_halt_resume_window_candidates_build_receipt.v1",
        "status": "PASS",
        "archive": archive_path.name,
        "archive_sha256": _sha256_file(archive_path),
        "archive_bytes": archive_path.stat().st_size,
        "output_directory": str(output_dir),
        "source_archive_sha256": SOURCE_ARCHIVE_SHA256,
        "parent_path_archive_sha256": PATH_ARCHIVE_SHA256,
        "counts": report["counts"],
        "qualification": report["qualification"],
    }
    (temp_dir / "build_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    temp_dir.rename(output_dir)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    try:
        receipt = build(args.output_dir)
    except Exception as exc:
        print(json.dumps({"status": "FAIL", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
