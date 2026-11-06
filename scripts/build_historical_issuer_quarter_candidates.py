"""從已保存的 2024-Q2 名錄試點原件展開研究用季度候選狀態表。

此工具只讀取核准試點內的固定來源封套，不連網、不讀寫正式資料庫，
也不授予歷史 universe、法定申報分母、PIT、ML 或實際可交易資格。
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any, Mapping, Sequence


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_module.current_market_status_observation import parse_source_date  # noqa: E402


PILOT_ROOT_RELATIVE = Path(
    "output/historical_issuer_denominator_research/2024-Q2-pilot"
)
EXPECTED_PHYSICAL_PILOT_ROOT = Path(
    "F:/Min/Python/Project/BaldrStorage/repo-output/"
    "historical_issuer_denominator_research/2024-Q2-pilot"
)
SOURCE_INDEX_RELATIVE = Path(
    "issuer-candidate-20261106T131810Z-15a7db67/analysis/source_provenance_index.json"
)
EXPECTED_SOURCE_INDEX_SHA256 = (
    "bf29f0c648b29b8d53b5a6cf4b62bcc919215fcce54cdd80910f00bd4756ccb5"
)
EXPECTED_CANDIDATE_CSV_SHA256 = (
    "b8e1db020864e77f58f4e26a9496db9a4522bf690e5c430c30b4885327874905"
)
EXPECTED_CANDIDATE_RUN_ID = "issuer-candidate-20261106T131810Z-15a7db67"
EXPECTED_SOURCE_IDS = {
    "twse_current_roster",
    "tpex_current_roster",
    *(f"twse_terminated_{year}" for year in (2024, 2025, 2026)),
    *(f"tpex_terminated_{year}" for year in (2024, 2025, 2026)),
}
EXPECTED_EXCLUDED_SOURCE_IDS = {
    f"twse_terminated_{year}" for year in (2024, 2025, 2026)
}
EXPECTED_ROSTER_ROWS = {"TWSE": 1099, "TPEx": 897}
EXPECTED_TERMINATION_ROWS = {
    "twse_terminated_2024": 3,
    "twse_terminated_2025": 3,
    "twse_terminated_2026": 4,
    "tpex_terminated_2024": 8,
    "tpex_terminated_2025": 6,
    "tpex_terminated_2026": 7,
}
EXPECTED_CAPTURE_REQUESTS = 11
EXPECTED_CAPTURE_BYTES = 2_446_947
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_SOURCE_BYTES = 256_000_000

# 這些數字只核對保存輸入中觀測到的代碼鍵，不是歷史 universe 分母。
EXPECTED_OBSERVED_MARKET_CODE_KEYS_BY_QUARTER = {
    "2024-Q2": {"TWSE": 1109, "TPEx": 918, "unknown": 202},
    "2024-Q3": {"TWSE": 1109, "TPEx": 918, "unknown": 189},
    "2024-Q4": {"TWSE": 1109, "TPEx": 918, "unknown": 168},
    "2025-Q1": {"TWSE": 1109, "TPEx": 918, "unknown": 150},
    "2025-Q2": {"TWSE": 1109, "TPEx": 918, "unknown": 137},
    "2025-Q3": {"TWSE": 1109, "TPEx": 918, "unknown": 121},
    "2025-Q4": {"TWSE": 1109, "TPEx": 918, "unknown": 91},
    "2026-Q1": {"TWSE": 1109, "TPEx": 918, "unknown": 75},
    "2026-Q2": {"TWSE": 1109, "TPEx": 918, "unknown": 53},
    "2026-Q3": {"TWSE": 1109, "TPEx": 918, "unknown": 41},
}

_CODE_RE = re.compile(r"^[0-9]{4,6}$")
_RUN_ID_RE = re.compile(r"^quarterly-candidate-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

_EXPECTED_URLS = {
    "twse_current_roster": "https://openapi.twse.com.tw/v1/opendata/t187ap03_L",
    "tpex_current_roster": (
        "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
    ),
}
for _year in (2024, 2025, 2026):
    _EXPECTED_URLS[f"twse_terminated_{_year}"] = (
        "https://www.twse.com.tw/company/suspendListingCsvAndHtml"
        f"?lang=en&selectYear={_year}&type=html"
    )
    _EXPECTED_URLS[f"tpex_terminated_{_year}"] = (
        "https://www.tpex.org.tw/www/zh-tw/company/deListed"
        f"?code=&date={_year}&reason=-1&response=csv"
    )
    _EXPECTED_URLS[f"twse_rwd_excluded_{_year}"] = (
        "https://www.twse.com.tw/rwd/zh/company/suspendListing"
        f"?date={_year}&response=csv"
    )


class CandidateBuildError(ValueError):
    """試點原件不完整、來源不符或季度狀態無法保守重現。"""


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value: dict[str, Any] = {}
    for key, item in pairs:
        if key in value:
            raise CandidateBuildError(f"JSON duplicate key: {key}")
        value[key] = item
    return value


def _load_json(raw: bytes, label: str) -> Any:
    try:
        text = raw.decode("utf-8-sig", errors="strict")
        return json.loads(text, object_pairs_hook=_reject_duplicate_json_keys)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CandidateBuildError(f"{label}: invalid UTF-8 JSON") from exc


def _is_reparse_point(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except OSError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0) & _REPARSE_POINT
    )


def _safe_pilot_path(root: Path, relative: str, label: str) -> Path:
    candidate_relative = Path(relative)
    if (
        candidate_relative.is_absolute()
        or not candidate_relative.parts
        or any(part in {"", ".", ".."} for part in candidate_relative.parts)
    ):
        raise CandidateBuildError(f"{label}: path must be relative to the pilot")

    physical_root = root.resolve(strict=True)
    candidate = root
    for part in candidate_relative.parts:
        candidate = candidate / part
        if _is_reparse_point(candidate):
            raise CandidateBuildError(f"{label}: reparse point is not allowed")
    try:
        resolved = candidate.resolve(strict=True)
        resolved.relative_to(physical_root)
    except (OSError, ValueError) as exc:
        raise CandidateBuildError(f"{label}: path escapes or is unavailable") from exc
    if not resolved.is_file():
        raise CandidateBuildError(f"{label}: expected a regular file")
    return resolved


def _read_pilot_file(
    root: Path, relative: str, label: str, *, maximum_bytes: int = MAX_SOURCE_BYTES
) -> bytes:
    path = _safe_pilot_path(root, relative, label)
    try:
        before = path.stat()
        if before.st_size <= 0 or before.st_size > maximum_bytes:
            raise CandidateBuildError(f"{label}: byte size outside allowed range")
        raw = path.read_bytes()
        after = path.stat()
    except OSError as exc:
        raise CandidateBuildError(f"{label}: read failed") from exc
    if (
        len(raw) != before.st_size
        or after.st_size != before.st_size
        or after.st_mtime_ns != before.st_mtime_ns
    ):
        raise CandidateBuildError(f"{label}: file changed during read")
    return raw


def _check_unique_normalized_fields(record: Mapping[str, Any], label: str) -> None:
    normalized: dict[str, str] = {}
    for key in record:
        token = re.sub(r"[\s_\-（）()：:、,./]+", "", str(key)).casefold()
        if token in normalized:
            raise CandidateBuildError(
                f"{label}: ambiguous fields {normalized[token]!r} and {key!r}"
            )
        normalized[token] = str(key)


def _required_text(record: Mapping[str, Any], field: str, label: str) -> str:
    if field not in record:
        raise CandidateBuildError(f"{label}: missing field {field}")
    value = record[field]
    if isinstance(value, bool) or value is None:
        raise CandidateBuildError(f"{label}: invalid field {field}")
    text = str(value).strip()
    if not text:
        raise CandidateBuildError(f"{label}: empty field {field}")
    return text


def _required_code(record: Mapping[str, Any], field: str, label: str) -> str:
    code = _required_text(record, field, label)
    if not _CODE_RE.fullmatch(code):
        raise CandidateBuildError(f"{label}: invalid security code")
    return code


def _required_date(value: object, label: str) -> date:
    parsed = parse_source_date(value)
    if parsed is None:
        raise CandidateBuildError(f"{label}: invalid source date")
    return parsed


def _load_capture_evidence(root: Path) -> tuple[
    dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, Any], bytes
]:
    index_raw = _read_pilot_file(
        root,
        SOURCE_INDEX_RELATIVE.as_posix(),
        "source provenance index",
        maximum_bytes=4 * 1024 * 1024,
    )
    index_hash = _sha256(index_raw)
    if index_hash != EXPECTED_SOURCE_INDEX_SHA256:
        raise CandidateBuildError("source provenance index SHA-256 changed")
    index = _load_json(index_raw, "source provenance index")
    if (
        not isinstance(index, dict)
        or index.get("schema_version") != "historical-issuer-source-provenance-index.v1"
        or index.get("candidate_run_id") != EXPECTED_CANDIDATE_RUN_ID
    ):
        raise CandidateBuildError("unsupported source provenance index")

    manifest_entries = index.get("capture_run_manifests")
    if not isinstance(manifest_entries, list) or len(manifest_entries) != 2:
        raise CandidateBuildError("capture manifests must contain the two approved runs")

    manifests: dict[str, dict[str, Any]] = {}
    request_lookup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for entry in manifest_entries:
        if not isinstance(entry, dict):
            raise CandidateBuildError("capture manifest reference is invalid")
        manifest_path = str(entry.get("manifest_path", ""))
        receipt_path = str(entry.get("budget_receipt_path", ""))
        manifest_raw = _read_pilot_file(root, manifest_path, "capture manifest")
        receipt_raw = _read_pilot_file(root, receipt_path, "budget receipt")
        if _sha256(manifest_raw) != entry.get("manifest_sha256"):
            raise CandidateBuildError("capture manifest SHA-256 mismatch")
        if _sha256(receipt_raw) != entry.get("budget_receipt_sha256"):
            raise CandidateBuildError("budget receipt SHA-256 mismatch")
        manifest = _load_json(manifest_raw, "capture manifest")
        receipt = _load_json(receipt_raw, "budget receipt")
        if not isinstance(manifest, dict) or not isinstance(receipt, dict):
            raise CandidateBuildError("capture evidence must be JSON objects")
        run_id = manifest.get("run_id")
        if not isinstance(run_id, str) or run_id in manifests:
            raise CandidateBuildError("duplicate or missing capture run id")
        requests = manifest.get("requests")
        if not isinstance(requests, list) or not requests:
            raise CandidateBuildError("capture manifest has no requests")
        received_bytes = 0
        for request in requests:
            if not isinstance(request, dict):
                raise CandidateBuildError("capture request is invalid")
            source_id = request.get("source_id")
            requested_url = request.get("requested_url")
            final_url = request.get("final_url")
            status_code = request.get("status_code")
            if (
                not isinstance(source_id, str)
                or not isinstance(requested_url, str)
                or final_url != requested_url
                or status_code != 200
                or request.get("redirect_followed") is True
                or request.get("retry_count") != 0
            ):
                raise CandidateBuildError("capture request status or URL is not qualified")
            request_key = (run_id, source_id, requested_url)
            if request_key in request_lookup:
                raise CandidateBuildError("duplicate capture request identity")
            request_lookup[request_key] = request
            received_bytes += int(request.get("received_bytes", -1))
        if received_bytes != manifest.get("total_received_body_bytes"):
            raise CandidateBuildError("capture manifest byte total mismatch")
        if (
            receipt.get("run_id") != run_id
            or receipt.get("request_count") != len(requests)
            or receipt.get("received_body_bytes") != received_bytes
            or receipt.get("under_budget") is not True
        ):
            raise CandidateBuildError("capture budget receipt does not match manifest")
        manifests[run_id] = manifest

    expected_run_ids = {
        EXPECTED_CANDIDATE_RUN_ID,
        "twse-termination-ui-20261106T132045Z-6e40ae8b",
    }
    if set(manifests) != expected_run_ids:
        raise CandidateBuildError("capture run identity differs from approved pilot")

    source_items = index.get("candidate_source_files")
    excluded_items = index.get("excluded_non_year_specific_twse_rwd_files")
    if not isinstance(source_items, list) or not isinstance(excluded_items, list):
        raise CandidateBuildError("source provenance lists are missing")
    if {
        item.get("source_id") for item in source_items if isinstance(item, dict)
    } != EXPECTED_SOURCE_IDS:
        raise CandidateBuildError("candidate source ids differ from approved set")
    if (
        len(excluded_items) != 3
        or {
            item.get("source_id")
            for item in excluded_items
            if isinstance(item, dict)
        }
        != EXPECTED_EXCLUDED_SOURCE_IDS
    ):
        raise CandidateBuildError("excluded TWSE RWD source set differs from approved set")

    all_items = [(item, True) for item in source_items] + [
        (item, False) for item in excluded_items
    ]
    verified: dict[str, dict[str, Any]] = {}
    total_bytes = 0
    for item, selected in all_items:
        if not isinstance(item, dict):
            raise CandidateBuildError("source provenance entry is invalid")
        source_id = item.get("source_id")
        run_id = item.get("run_id")
        requested_url = item.get("requested_url")
        if not isinstance(source_id, str):
            raise CandidateBuildError("source id is invalid")
        expected_url = (
            _EXPECTED_URLS.get(source_id)
            if selected
            else _EXPECTED_URLS.get(
                f"twse_rwd_excluded_{source_id.rsplit('_', 1)[-1]}"
            )
        )
        if requested_url != expected_url:
            raise CandidateBuildError("source URL differs from the approved endpoint")
        request = request_lookup.get((str(run_id), source_id, requested_url))
        if request is None:
            raise CandidateBuildError("source provenance has no matching manifest request")
        if (
            item.get("http_status") != 200
            or item.get("http_status") != request.get("status_code")
            or item.get("content_type") != request.get("content_type")
            or item.get("bytes") != request.get("received_bytes")
            or item.get("sha256") != request.get("sha256")
        ):
            raise CandidateBuildError("source provenance does not match manifest receipt")
        manifest_raw_path = str(request.get("raw_path", ""))
        indexed_raw_path = str(item.get("raw_path", ""))
        if not indexed_raw_path.startswith(f"{run_id}/raw/"):
            raise CandidateBuildError("source raw path is outside its named capture run")
        if selected and Path(indexed_raw_path).name != Path(manifest_raw_path).name:
            raise CandidateBuildError("selected source raw filename differs from manifest")
        raw = _read_pilot_file(root, indexed_raw_path, source_id)
        if len(raw) != item.get("bytes") or _sha256(raw) != item.get("sha256"):
            raise CandidateBuildError("source raw bytes or SHA-256 mismatch")
        if len(raw) > MAX_SOURCE_BYTES:
            raise CandidateBuildError("source response exceeds the per-response cap")
        total_bytes += len(raw)
        if selected:
            if source_id in verified:
                raise CandidateBuildError("duplicate selected source id")
            verified[source_id] = {
                **item,
                "raw": raw,
                "manifest_request": request,
            }

    budget = index.get("capture_budget_rollup")
    if (
        not isinstance(budget, dict)
        or budget.get("request_count") != EXPECTED_CAPTURE_REQUESTS
        or budget.get("http_200_count") != EXPECTED_CAPTURE_REQUESTS
        or budget.get("retry_count") != 0
        or budget.get("received_body_bytes") != EXPECTED_CAPTURE_BYTES
        or total_bytes != EXPECTED_CAPTURE_BYTES
        or total_bytes > MAX_TOTAL_SOURCE_BYTES
        or budget.get("aggregate_cap_bytes") != MAX_TOTAL_SOURCE_BYTES
        or budget.get("under_aggregate_cap") is not True
    ):
        raise CandidateBuildError("capture budget rollup mismatch")

    candidate_path = str(index.get("candidate_csv_path", ""))
    candidate_raw = _read_pilot_file(root, candidate_path, "2024-Q2 candidate CSV")
    if _sha256(candidate_raw) != EXPECTED_CANDIDATE_CSV_SHA256:
        raise CandidateBuildError("2024-Q2 candidate CSV SHA-256 changed")
    return verified, list(excluded_items), index, candidate_raw


def _record_value(
    record: Mapping[str, Any], field: str, label: str
) -> str:
    _check_unique_normalized_fields(record, label)
    return _required_text(record, field, label)


def _parse_current_roster(
    source: Mapping[str, Any], market: str
) -> tuple[dict[str, dict[str, Any]], str]:
    payload = _load_json(source["raw"], f"{market} current roster")
    if not isinstance(payload, list) or not payload:
        raise CandidateBuildError(f"{market} current roster must be a non-empty array")

    if market == "TWSE":
        code_field, name_field, listing_field, report_field = (
            "公司代號",
            "公司名稱",
            "上市日期",
            "出表日期",
        )
    else:
        code_field, name_field, listing_field, report_field = (
            "SecuritiesCompanyCode",
            "CompanyName",
            "DateOfListing",
            "Date",
        )

    roster: dict[str, dict[str, Any]] = {}
    report_dates: set[date] = set()
    for number, raw_row in enumerate(payload, start=1):
        label = f"{market} roster row {number}"
        if not isinstance(raw_row, dict):
            raise CandidateBuildError(f"{label}: row must be an object")
        code = _required_code(raw_row, code_field, label)
        name = _record_value(raw_row, name_field, label)
        listing_date = _required_date(
            _record_value(raw_row, listing_field, label), f"{label} listing date"
        )
        report_date = _required_date(
            _record_value(raw_row, report_field, label), f"{label} source date"
        )
        if code in roster:
            raise CandidateBuildError(f"{market} current roster has duplicate codes")
        roster[code] = {
            "market": market,
            "code": code,
            "company_name": name,
            "listing_date": listing_date,
            "source_id": source["source_id"],
            "source_report_date": report_date,
        }
        report_dates.add(report_date)
    if len(roster) != EXPECTED_ROSTER_ROWS[market]:
        raise CandidateBuildError(f"{market} current roster row count changed")
    if len(report_dates) != 1:
        raise CandidateBuildError(f"{market} current roster has mixed source dates")
    return roster, next(iter(report_dates)).isoformat()


class _StrictHTMLTables(HTMLParser):
    """保存原表格格值，供 TWSE 年度終止表做欄位級驗證。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tables: list[list[list[str]]] = []
        self._table: list[list[str]] | None = None
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.casefold()
        if tag == "table":
            self._table = []
            self.tables.append(self._table)
        elif self._table is not None and tag == "tr":
            self._row = []
        elif self._row is not None and tag in {"td", "th"}:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.casefold()
        if self._cell is not None and tag in {"td", "th"}:
            if self._row is not None:
                self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif self._row is not None and tag == "tr":
            if self._table is not None and any(self._row):
                self._table.append(self._row)
            self._row = None
        elif tag == "table":
            self._table = None


def _parse_twse_termination(raw: bytes, year: int) -> list[dict[str, Any]]:
    try:
        text = raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise CandidateBuildError(f"TWSE termination {year}: invalid UTF-8") from exc
    parser = _StrictHTMLTables()
    parser.feed(text)
    expected_headers = {"終止上市日期", "公司名稱", "上市編號"}
    matches: list[tuple[int, int]] = []
    for table_index, table in enumerate(parser.tables):
        for row_index, row in enumerate(table):
            if len(row) == 3 and set(row) == expected_headers:
                matches.append((table_index, row_index))
    if len(matches) != 1:
        raise CandidateBuildError(f"TWSE termination {year}: expected one known table")
    table_index, header_index = matches[0]
    headers = parser.tables[table_index][header_index]
    positions = {header: index for index, header in enumerate(headers)}
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, date]] = set()
    for number, row in enumerate(parser.tables[table_index][header_index + 1 :], start=1):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != 3:
            raise CandidateBuildError(f"TWSE termination {year}: row width changed")
        code = _required_code(
            {"code": row[positions["上市編號"]]},
            "code",
            f"TWSE termination {year} row {number}",
        )
        name = row[positions["公司名稱"]].strip()
        if not name:
            raise CandidateBuildError(f"TWSE termination {year}: empty company name")
        event_date = _required_date(
            row[positions["終止上市日期"]],
            f"TWSE termination {year} row {number}",
        )
        if event_date.year != year:
            raise CandidateBuildError(f"TWSE termination row is outside query year {year}")
        key = (code, event_date)
        if key in seen:
            raise CandidateBuildError(f"TWSE termination {year}: duplicate event")
        seen.add(key)
        events.append(
            {
                "market": "TWSE",
                "code": code,
                "company_name": name,
                "termination_date": event_date,
                "source_id": f"twse_terminated_{year}",
            }
        )
    if len(events) != EXPECTED_TERMINATION_ROWS[f"twse_terminated_{year}"]:
        raise CandidateBuildError(f"TWSE termination {year}: row count changed")
    return events


def _parse_tpex_termination(raw: bytes, year: int) -> list[dict[str, Any]]:
    payload = _load_json(raw, f"TPEx termination {year}")
    if not isinstance(payload, dict) or str(payload.get("stat", "")).casefold() != "ok":
        raise CandidateBuildError(f"TPEx termination {year}: response status is not ok")
    tables = payload.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        raise CandidateBuildError(f"TPEx termination {year}: expected one table")
    table = tables[0]
    fields = table.get("fields")
    rows = table.get("data")
    required_fields = {"股票代號", "公司名稱", "終止上櫃日期"}
    if (
        not isinstance(fields, list)
        or not fields
        or not all(isinstance(item, str) and item.strip() for item in fields)
        or len(set(fields)) != len(fields)
        or not required_fields.issubset(set(fields))
        or not isinstance(rows, list)
        or not rows
        or table.get("totalCount") != len(rows)
    ):
        raise CandidateBuildError(f"TPEx termination {year}: table schema is incomplete")
    _check_unique_normalized_fields({field: None for field in fields}, f"TPEx termination {year} fields")
    positions = {field: fields.index(field) for field in required_fields}
    events: list[dict[str, Any]] = []
    seen: set[tuple[str, date]] = set()
    for number, raw_row in enumerate(rows, start=1):
        if not isinstance(raw_row, list) or len(raw_row) != len(fields):
            raise CandidateBuildError(f"TPEx termination {year}: row width changed")
        code = _required_code(
            {"code": raw_row[positions["股票代號"]]},
            "code",
            f"TPEx termination {year} row {number}",
        )
        name = str(raw_row[positions["公司名稱"]] or "").strip()
        if not name:
            raise CandidateBuildError(f"TPEx termination {year}: empty company name")
        event_date = _required_date(
            raw_row[positions["終止上櫃日期"]],
            f"TPEx termination {year} row {number}",
        )
        if event_date.year != year:
            raise CandidateBuildError(f"TPEx termination row is outside query year {year}")
        key = (code, event_date)
        if key in seen:
            raise CandidateBuildError(f"TPEx termination {year}: duplicate event")
        seen.add(key)
        events.append(
            {
                "market": "TPEx",
                "code": code,
                "company_name": name,
                "termination_date": event_date,
                "source_id": f"tpex_terminated_{year}",
            }
        )
    if len(events) != EXPECTED_TERMINATION_ROWS[f"tpex_terminated_{year}"]:
        raise CandidateBuildError(f"TPEx termination {year}: row count changed")
    return events


def _quarter_ends() -> list[tuple[str, date]]:
    result: list[tuple[str, date]] = []
    for year in range(2024, 2027):
        first_quarter = 2 if year == 2024 else 1
        last_quarter = 3 if year == 2026 else 4
        for quarter in range(first_quarter, last_quarter + 1):
            month = quarter * 3
            next_month = date(year, month + 1, 1) if month < 12 else date(year + 1, 1, 1)
            cutoff = next_month - timedelta(days=1)
            result.append((f"{year}-Q{quarter}", cutoff))
    return result


def _build_quarter_rows(
    rosters: Mapping[str, Mapping[str, Mapping[str, Any]]],
    termination_events: Sequence[Mapping[str, Any]],
    quarters: Sequence[tuple[str, date]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    events_by_key: dict[tuple[str, str], list[Mapping[str, Any]]] = defaultdict(list)
    term_only_names: dict[tuple[str, str], set[str]] = defaultdict(set)
    for event in termination_events:
        key = (str(event["market"]), str(event["code"]))
        events_by_key[key].append(event)
        term_only_names[key].add(str(event["company_name"]))

    rows: list[dict[str, Any]] = []
    quarter_summaries: dict[str, Any] = {}
    for quarter, cutoff in quarters:
        counts: dict[str, Counter[str]] = {
            market: Counter() for market in ("TWSE", "TPEx")
        }
        for market in ("TWSE", "TPEx"):
            roster = rosters[market]
            all_codes = set(roster)
            all_codes.update(
                code for event_market, code in events_by_key if event_market == market
            )
            for code in sorted(all_codes):
                current = roster.get(code)
                events = sorted(
                    events_by_key.get((market, code), []),
                    key=lambda item: (item["termination_date"], item["source_id"]),
                )
                before_or_on = [
                    event for event in events if event["termination_date"] <= cutoff
                ]
                after = [event for event in events if event["termination_date"] > cutoff]

                if current is not None and (
                    before_or_on
                    or (current["listing_date"] > cutoff and events)
                ):
                    status = "unknown_identity_conflict"
                    reason = (
                        "現況名錄掛牌 episode 與捕獲終止事件重疊；可能有重新掛牌或代碼身份變更"
                    )
                elif current is not None and current["listing_date"] > cutoff:
                    status = "unknown_continuity"
                    reason = (
                        "現況名錄的目前市場掛牌 episode 晚於 cutoff；"
                        "有限來源無法確認同市場代碼在 cutoff 前是否有更早 episode"
                    )
                elif current is not None:
                    status = "candidate_date_supported"
                    reason = (
                        "現況名錄掛牌日期不晚於 cutoff，且有限終止查詢未見 cutoff 前終止；"
                        "仍不證明身份連續或實際可交易"
                    )
                elif before_or_on and after:
                    status = "unknown_identity_conflict"
                    reason = "同市場代碼的終止事件跨越 cutoff；身份沿革未驗證"
                elif before_or_on:
                    status = "unknown_continuity"
                    reason = (
                        "觀察到的掛牌 episode 已於 cutoff 前終止，但缺掛牌／重掛歷史；"
                        "無法判定同市場代碼在 cutoff 時是否有其他有效 episode"
                    )
                else:
                    status = "unknown_continuity"
                    reason = "只有 cutoff 後終止事件、缺掛牌日；不能確認 cutoff 時身份連續"

                name = (
                    str(current["company_name"])
                    if current is not None
                    else "／".join(sorted(term_only_names[(market, code)]))
                )
                listing_date = (
                    current["listing_date"].isoformat() if current is not None else ""
                )
                termination_dates = ";".join(
                    event["termination_date"].isoformat() for event in events
                )
                source_ids = sorted(
                    {str(current["source_id"])} if current is not None else set()
                )
                source_ids.extend(
                    sorted({str(event["source_id"]) for event in events})
                )
                row = {
                    "quarter": quarter,
                    "cutoff_date": cutoff.isoformat(),
                    "market": market,
                    "code": code,
                    "company_name": name,
                    "candidate_status": status,
                    "candidate_date_supported": (
                        "true" if status == "candidate_date_supported" else "false"
                    ),
                    "retrospective_reconstruction": "true",
                    "source_capture_observation_date": "2026-11-06",
                    "listing_date_from_current_roster": listing_date,
                    "captured_termination_dates": termination_dates,
                    "source_ids_reviewed": json.dumps(
                        source_ids, ensure_ascii=False, separators=(",", ":")
                    ),
                    "membership_reason": reason,
                    "formal_database_eligible": "false",
                    "legal_filing_denominator_claimed": "false",
                    "prior_listing_history_verified": "false",
                    "actual_tradability_verified": "false",
                    "source_available_at_verified": "false",
                    "pit_eligible": "false",
                    "ml_eligible": "false",
                }
                rows.append(row)
                counts[market][status] += 1

        possible_by_market = {}
        all_statuses = Counter()
        for market, market_counts in counts.items():
            possible = (
                market_counts["candidate_date_supported"]
                + market_counts["unknown_continuity"]
                + market_counts["unknown_identity_conflict"]
            )
            possible_by_market[market] = possible
            all_statuses.update(market_counts)
        expected = EXPECTED_OBSERVED_MARKET_CODE_KEYS_BY_QUARTER[quarter]
        unknown_count = (
            all_statuses["unknown_continuity"]
            + all_statuses["unknown_identity_conflict"]
        )
        if (
            possible_by_market != {"TWSE": expected["TWSE"], "TPEx": expected["TPEx"]}
            or unknown_count != expected["unknown"]
        ):
            raise CandidateBuildError(
                f"{quarter}: computed candidate/unknown counts differ from saved analysis"
            )
        quarter_summaries[quarter] = {
            "cutoff_date": cutoff.isoformat(),
            "calendar_quarter_end_only": True,
            "trading_session_verified": False,
            "by_market": {
                market: {
                    "date_supported_candidate_count": market_counts[
                        "candidate_date_supported"
                    ],
                    "unknown_continuity_count": market_counts["unknown_continuity"],
                    "unknown_identity_conflict_count": market_counts[
                        "unknown_identity_conflict"
                    ],
                    "excluded_listed_after_cutoff_count": market_counts[
                        "excluded_listed_after_cutoff"
                    ],
                    "excluded_terminated_by_cutoff_count": market_counts[
                        "excluded_terminated_by_cutoff"
                    ],
                    "candidate_plus_unknown_count": possible_by_market[market],
                    "observed_market_code_key_count": sum(market_counts.values()),
                }
                for market, market_counts in sorted(counts.items())
            },
            "unknown_count": unknown_count,
            "candidate_plus_unknown_count": sum(possible_by_market.values()),
            "row_count": sum(sum(market_counts.values()) for market_counts in counts.values()),
            "observed_market_code_key_count": sum(
                sum(market_counts.values()) for market_counts in counts.values()
            ),
        }
    return rows, quarter_summaries


def _validate_q2_against_saved_candidate(
    rows: Sequence[Mapping[str, Any]], candidate_raw: bytes
) -> dict[str, int]:
    try:
        text = candidate_raw.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError as exc:
        raise CandidateBuildError("2024-Q2 candidate CSV: invalid UTF-8") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    required = {"cutoff_date", "market", "code", "candidate_status"}
    if reader.fieldnames is None or not required.issubset(reader.fieldnames):
        raise CandidateBuildError("2024-Q2 candidate CSV lacks required columns")
    if len(set(reader.fieldnames)) != len(reader.fieldnames):
        raise CandidateBuildError("2024-Q2 candidate CSV has duplicate columns")
    saved: dict[tuple[str, str], str] = {}
    for row in reader:
        key = (row["market"].strip(), row["code"].strip())
        if key in saved:
            raise CandidateBuildError("2024-Q2 candidate CSV has duplicate market/code")
        if row["cutoff_date"].strip() != "2024-06-30":
            raise CandidateBuildError("2024-Q2 candidate CSV cutoff changed")
        if row.get("formal_database_eligible") != "false":
            raise CandidateBuildError("candidate CSV has a formal eligibility flag")
        if row.get("pit_eligible") != "false" or row.get("ml_eligible") != "false":
            raise CandidateBuildError("candidate CSV has PIT/ML eligibility")
        if row.get("actual_tradability_verified") != "false":
            raise CandidateBuildError("candidate CSV claims actual tradability")
        if row.get("legal_filing_denominator_claimed") != "false":
            raise CandidateBuildError("candidate CSV claims a filing denominator")
        saved[key] = row["candidate_status"].strip()

    generated = {
        (str(row["market"]), str(row["code"])): str(row["candidate_status"])
        for row in rows
        if row["quarter"] == "2024-Q2"
    }
    if len(saved) != 2027 or set(saved) != set(generated):
        raise CandidateBuildError("2024-Q2 generated keys differ from saved candidate")
    q2_rows = {
        (str(row["market"]), str(row["code"])): str(row["candidate_status"])
        for row in rows
        if row["quarter"] == "2024-Q2"
    }
    allowed_source_statuses = {
        "candidate_date_supported": {"candidate_date_backed"},
        "unknown_continuity": {
            "unknown_continuity",
            "excluded_listed_after_cutoff",
            "excluded_terminated_by_cutoff",
        },
        "unknown_identity_conflict": {
            "unknown_continuity",
            "excluded_listed_after_cutoff",
            "excluded_terminated_by_cutoff",
        },
        "excluded_listed_after_cutoff": {"excluded_listed_after_cutoff"},
        "excluded_terminated_by_cutoff": {"excluded_terminated_by_cutoff"},
    }
    mismatches = sum(
        1
        for key, current_status in generated.items()
        if saved[key] not in allowed_source_statuses[current_status]
    )
    if mismatches:
        raise CandidateBuildError("2024-Q2 generated statuses differ from saved candidate")
    promoted_episode_exclusions = sum(
        1
        for key, current_status in q2_rows.items()
        if current_status in {"unknown_continuity", "unknown_identity_conflict"}
        and saved[key]
        in {"excluded_listed_after_cutoff", "excluded_terminated_by_cutoff"}
    )
    return {
        "row_count": len(saved),
        "unique_market_code_keys": len(generated),
        "source_status_mismatches": 0,
        "episode_exclusions_promoted_to_unknown": promoted_episode_exclusions,
    }


def _csv_bytes(rows: Sequence[Mapping[str, Any]]) -> bytes:
    fieldnames = [
        "quarter",
        "cutoff_date",
        "market",
        "code",
        "company_name",
        "candidate_status",
        "candidate_date_supported",
        "retrospective_reconstruction",
        "source_capture_observation_date",
        "listing_date_from_current_roster",
        "captured_termination_dates",
        "source_ids_reviewed",
        "membership_reason",
        "formal_database_eligible",
        "legal_filing_denominator_claimed",
        "prior_listing_history_verified",
        "actual_tradability_verified",
        "source_available_at_verified",
        "pit_eligible",
        "ml_eligible",
    ]
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream, fieldnames=fieldnames, extrasaction="raise", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def _write_new_run(
    *,
    pilot_root: Path,
    run_id: str,
    csv_raw: bytes,
    summary: dict[str, Any],
    source_index_sha256: str,
) -> Path:
    if not _RUN_ID_RE.fullmatch(run_id):
        raise CandidateBuildError("run id has an invalid format")
    run_parent = pilot_root / "quarterly-runs"
    if run_parent.exists() and _is_reparse_point(run_parent):
        raise CandidateBuildError("quarterly-runs must not be a link or junction")
    run_parent.mkdir(parents=False, exist_ok=True)
    physical_pilot = pilot_root.resolve(strict=True)
    if run_parent.resolve(strict=True) != physical_pilot / "quarterly-runs":
        raise CandidateBuildError("quarterly-runs path escaped the approved pilot")
    output_dir = run_parent / run_id
    if os.path.lexists(output_dir):
        raise FileExistsError(f"run already exists; refusing overwrite: {run_id}")

    summary["run_id"] = run_id
    summary["output_dir"] = str(output_dir)
    summary["output_csv_sha256"] = _sha256(csv_raw)
    summary["output_csv_bytes"] = len(csv_raw)
    summary_raw = (
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    manifest = {
        "schema_version": "historical-issuer-quarter-candidate-build.v1",
        "run_id": run_id,
        "source_index_sha256": source_index_sha256,
        "candidate_csv_sha256": _sha256(csv_raw),
        "summary_sha256": _sha256(summary_raw),
        "formal_database_write": False,
        "network_requests": 0,
        "pit_eligible": False,
        "ml_eligible": False,
    }
    manifest_raw = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")

    output_dir.mkdir(exist_ok=False)
    with (output_dir / "quarterly_issuer_status_rows_2024Q2_2026Q3.csv").open(
        "xb"
    ) as stream:
        stream.write(csv_raw)
    with (output_dir / "quarterly_candidate_summary.json").open("xb") as stream:
        stream.write(summary_raw)
    with (output_dir / "manifest.json").open("xb") as stream:
        stream.write(manifest_raw)
    readme = (
        "# 歷史證券季度候選狀態表\n\n"
        f"- 執行：{run_id}\n"
        "- 範圍：2024-Q2 至 2026-Q3 日曆季末\n"
        f"- 候選 CSV SHA-256：{_sha256(csv_raw)}\n"
        f"- 來源 provenance index SHA-256：{source_index_sha256}\n\n"
        "此表只重現已保存現況名錄及 2024–2026 終止查詢的候選狀態。"
        "它不是完整歷史 universe、法定申報義務分母或實際可交易名單；"
        "沒有來源可得時間、PIT 或 ML 資格。無法判定的身份沿革保留 unknown。\n"
    )
    with (output_dir / "README.md").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(readme)
    return output_dir


def build() -> dict[str, Any]:
    pilot_root = (PROJECT_ROOT / PILOT_ROOT_RELATIVE).resolve(strict=True)
    if not pilot_root.is_dir():
        raise CandidateBuildError("approved pilot root is not a directory")
    try:
        expected_pilot_root = EXPECTED_PHYSICAL_PILOT_ROOT.resolve(strict=True)
    except OSError as exc:
        raise CandidateBuildError("approved BaldrStorage pilot root is unavailable") from exc
    if pilot_root != expected_pilot_root:
        raise CandidateBuildError(
            "output junction target differs from approved BaldrStorage pilot"
        )
    sources, excluded, _index, candidate_raw = _load_capture_evidence(pilot_root)

    rosters: dict[str, dict[str, dict[str, Any]]] = {}
    roster_report_dates: dict[str, str] = {}
    for market, source_id in (
        ("TWSE", "twse_current_roster"),
        ("TPEx", "tpex_current_roster"),
    ):
        roster, report_date = _parse_current_roster(sources[source_id], market)
        rosters[market] = roster
        roster_report_dates[market] = report_date

    termination_events: list[dict[str, Any]] = []
    for year in (2024, 2025, 2026):
        termination_events.extend(
            _parse_twse_termination(sources[f"twse_terminated_{year}"]["raw"], year)
        )
        termination_events.extend(
            _parse_tpex_termination(sources[f"tpex_terminated_{year}"]["raw"], year)
        )
    if len(termination_events) != sum(EXPECTED_TERMINATION_ROWS.values()):
        raise CandidateBuildError("combined termination event count changed")

    quarters = _quarter_ends()
    rows, quarter_summaries = _build_quarter_rows(
        rosters, termination_events, quarters
    )
    q2_check = _validate_q2_against_saved_candidate(rows, candidate_raw)
    rows.sort(key=lambda row: (row["cutoff_date"], row["market"], row["code"]))
    output_csv = _csv_bytes(rows)
    source_index_hash = EXPECTED_SOURCE_INDEX_SHA256
    run_id = (
        "quarterly-candidate-"
        f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-"
        f"{source_index_hash[:8]}"
    )
    summary: dict[str, Any] = {
        "schema_version": "historical-issuer-quarter-candidate-summary.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_capture_scope": "official rosters and termination queries captured 2026-11-06",
        "retrospective_reconstruction": True,
        "source_index_sha256": source_index_hash,
        "source_candidate_run_id": EXPECTED_CANDIDATE_RUN_ID,
        "quarter_range": ["2024-Q2", "2026-Q3"],
        "quarter_count": len(quarters),
        "row_count": len(rows),
        "source_report_dates": roster_report_dates,
        "termination_event_count": len(termination_events),
        "excluded_non_year_specific_twse_rwd_response_count": len(excluded),
        "q2_reference_check": q2_check,
        "quarters": quarter_summaries,
        "capture": {
            "request_count": EXPECTED_CAPTURE_REQUESTS,
            "http_200_count": EXPECTED_CAPTURE_REQUESTS,
            "retries": 0,
            "body_bytes": EXPECTED_CAPTURE_BYTES,
            "maximum_response_bytes": MAX_SOURCE_BYTES,
            "maximum_total_bytes": MAX_TOTAL_SOURCE_BYTES,
            "candidate_source_files_used": len(sources),
            "source_response_bodies_verified": EXPECTED_CAPTURE_REQUESTS,
        },
        "eligibility": {
            "formal_database_write": False,
            "legal_filing_denominator_claimed": False,
            "prior_listing_history_verified": False,
            "actual_tradability_verified": False,
            "source_available_at_verified": False,
            "pit_eligible": False,
            "ml_eligible": False,
            "model_training": False,
        },
        "limitations": [
            "目前只含 2026-11-06 現況名錄與 2024–2026 終止查詢；2024 年以前已下市證券不在原件中。",
            "現況掛牌日與有限終止事件不能證明身份連續、轉市場、合併、代碼重用、交易限制或完整歷史母體。",
            "使用 2026-11-06 才觀測到的現況名錄回看季度末，屬事後候選重建，不是當時可得資料或 PIT。",
            "cutoff 是日曆季末，沒有驗證該日是否為交易日或當季最後交易日。",
            "date_supported_candidate 只表示有限來源條件相符；不得解讀為完整 universe、法律申報義務或實際可交易資格。",
            "晚於 cutoff 的現況掛牌日，以及只有 cutoff 前終止事件且缺掛牌／重掛歷史的代碼，均列為 unknown；有限來源不能證明同市場代碼在 cutoff 時沒有其他 episode。",
            "unknown continuity 與 identity conflict 保留為未知，不能以缺資料公司推定為不重要而刪除。",
            "每季 candidate_plus_unknown_count 等於保存輸入中可觀測的市場－代碼鍵數，不是該季實際歷史 universe 的估計；來源未包含的證券不會出現在此數字中。",
        ],
    }
    output_dir = _write_new_run(
        pilot_root=pilot_root,
        run_id=run_id,
        csv_raw=output_csv,
        summary=summary,
        source_index_sha256=source_index_hash,
    )
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "使用固定、已保存的 2024-Q2 試點原件，產生 2024-Q2 至 "
            "2026-Q3 研究用季度候選狀態表；不連網、不寫正式 DB。"
        )
    )
    parser.parse_args(argv)
    try:
        summary = build()
    except (CandidateBuildError, FileExistsError, FileNotFoundError, OSError) as exc:
        parser.error(str(exc).encode("ascii", "backslashreplace").decode("ascii"))
    print(json.dumps(summary, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
