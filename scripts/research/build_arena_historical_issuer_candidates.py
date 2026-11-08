"""Normalize official listing rosters and termination events for Arena joins.

The outputs are candidate metadata sidecars. They do not claim a complete
historical tradable universe and do not modify the parent Arena dataset.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable, Sequence
from zipfile import ZIP_STORED, ZipFile

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_module.current_market_status_observation import parse_source_date


DEFAULT_CAPTURE_DIR = (
    PROJECT_ROOT
    / "output/historical_issuer_denominator_research/official_historical_issuer_sources_2014_2026/"
    "official-issuer-capture-20261108T202246Z"
)
DEFAULT_PARENT_ARCHIVE = (
    PROJECT_ROOT
    / "output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5/"
    "arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip"
)
DEFAULT_PAGINATION_DIR = (
    PROJECT_ROOT
    / "output/historical_issuer_denominator_research/official_historical_issuer_sources_2014_2026/"
    "pagination/tpex-issuer-pagination-20261108T203710Z"
)
DEFAULT_OUTPUT_DIR = (
    PROJECT_ROOT
    / "output/historical_issuer_denominator_research/arena_issuer_identity_candidates_20261108_v3"
)
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_BYTES = 256 * 1024 * 1024
ROSTER_MEMBERS = {
    "TWSE": "raw/twse_current_roster.bin",
    "TPEx": "raw/tpex_current_roster.bin",
}
DATA_MEMBER = "arena_liquid150_dataset.csv.gz"
T86_MEMBER = "t86_liquid150_optional_features.csv.gz"
NAME_MEMBER = "issuer_name_as_observed.csv.gz"
SOURCE_KEYS = ["sample_id", "decision_date", "symbol"]
CODE_RE = re.compile(r"^[0-9]{4,6}$")
TERM_FIELDS = [
    "source_event_id",
    "source_id",
    "market",
    "code",
    "company_name",
    "termination_date",
    "source_capture_at",
    "source_sha256",
]
ROSTER_FIELDS = [
    "source_id",
    "market",
    "code",
    "company_name",
    "listing_date",
    "source_report_date",
    "source_capture_at",
    "source_sha256",
]
CANDIDATE_FIELDS = [
    "sample_id",
    "decision_date",
    "symbol",
    "current_roster_market",
    "current_roster_listing_date",
    "current_roster_company_name",
    "current_roster_report_date",
    "venue_at_decision_candidate",
    "venue_assignment_status",
    "market_history_json",
    "termination_event_count",
    "termination_event_dates_json",
    "t86_observation_status",
    "t86_unmatched_reason_candidate",
    "metadata_role",
]


class BuildError(ValueError):
    """An input, parse, join, or package readback contract failed."""


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _date(value: object, label: str) -> date:
    parsed = parse_source_date(value)
    if parsed is None:
        raise BuildError(f"invalid date in {label}: {value!r}")
    return parsed


def _code(value: object, label: str) -> str:
    text = str(value or "").strip()
    if not CODE_RE.fullmatch(text):
        raise BuildError(f"invalid code in {label}: {text!r}")
    return text


def _json_object(raw: bytes, label: str) -> Any:
    try:
        return json.loads(raw.decode("utf-8-sig", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BuildError(f"invalid JSON: {label}") from exc


class _HTMLTables:
    """Small strict table reader used only for the official TWSE termination page."""

    def __init__(self) -> None:
        from html.parser import HTMLParser

        class Parser(HTMLParser):
            def __init__(self) -> None:
                super().__init__(convert_charrefs=True)
                self.tables: list[list[list[str]]] = []
                self.table: list[list[str]] | None = None
                self.row: list[str] | None = None
                self.cell: list[str] | None = None

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                token = tag.casefold()
                if token == "table":
                    self.table = []
                    self.tables.append(self.table)
                elif self.table is not None and token == "tr":
                    self.row = []
                elif self.row is not None and token in {"td", "th"}:
                    self.cell = []

            def handle_data(self, data: str) -> None:
                if self.cell is not None:
                    self.cell.append(data)

            def handle_endtag(self, tag: str) -> None:
                token = tag.casefold()
                if self.cell is not None and token in {"td", "th"}:
                    if self.row is not None:
                        self.row.append(" ".join("".join(self.cell).split()))
                    self.cell = None
                elif self.row is not None and token == "tr":
                    if self.table is not None and any(self.row):
                        self.table.append(self.row)
                    self.row = None
                elif token == "table":
                    self.table = None

        self.parser = Parser()

    def feed(self, text: str) -> list[list[list[str]]]:
        self.parser.feed(text)
        return self.parser.tables


def _request_plan() -> dict[str, str]:
    result = {
        "twse_current_roster": "https://openapi.twse.com.tw/v1/opendata/t187ap03_L",
        "tpex_current_roster": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O",
    }
    for year in range(2014, 2027):
        result[f"twse_terminated_{year}"] = (
            "https://www.twse.com.tw/company/suspendListingCsvAndHtml"
            f"?lang=en&selectYear={year}&type=html"
        )
        result[f"tpex_terminated_{year}"] = (
            "https://www.tpex.org.tw/www/zh-tw/company/deListed"
            f"?code=&date={year}&reason=-1&response=csv"
        )
    return result


def _load_source_bodies(capture_dir: Path) -> tuple[dict[str, dict[str, Any]], dict[str, bytes], dict[str, Any]]:
    receipt_path = capture_dir / "capture_receipt.json"
    receipt = _json_object(receipt_path.read_bytes(), "capture receipt")
    plan = _request_plan()
    if (
        receipt.get("schema_version") != "baldr.arena.issuer_source_capture.v1"
        or receipt.get("status") != "complete"
        or receipt.get("planned_request_count") != len(plan)
        or receipt.get("http_200_count") != len(plan)
    ):
        raise BuildError("source capture is incomplete")

    records: dict[str, dict[str, Any]] = {}
    for item in receipt.get("requests", []):
        source_id = item.get("source_id")
        if not isinstance(source_id, str) or source_id not in plan or source_id in records:
            raise BuildError("primary request source IDs are invalid or duplicated")
        if item.get("requested_url") != plan[source_id] or item.get("final_url") != plan[source_id]:
            raise BuildError(f"official URL mismatch: {source_id}")
        records[source_id] = item
    for item in receipt.get("retry_attempts", []):
        source_id = item.get("source_id")
        if not isinstance(source_id, str) or source_id not in plan:
            raise BuildError("retry request source ID is invalid")
        if item.get("requested_url") != plan[source_id] or item.get("final_url") != plan[source_id]:
            raise BuildError(f"official retry URL mismatch: {source_id}")
        if item.get("status_code") == 200:
            records[source_id] = item
    if set(records) != set(plan):
        raise BuildError("one or more official sources are not available as HTTP 200 captures")

    bodies: dict[str, bytes] = {}
    total = 0
    for source_id, record in records.items():
        if record.get("status_code") != 200 or record.get("capture_status") != "captured_http_200":
            raise BuildError(f"source was not captured as HTTP 200: {source_id}")
        if record.get("final_url") != record.get("requested_url"):
            raise BuildError(f"redirect observed: {source_id}")
        raw_path = record.get("raw_path")
        if not isinstance(raw_path, str) or Path(raw_path).is_absolute() or ".." in Path(raw_path).parts:
            raise BuildError(f"unsafe source raw path: {source_id}")
        path = (capture_dir / raw_path).resolve(strict=True)
        if not path.is_relative_to(capture_dir.resolve(strict=True)):
            raise BuildError(f"source raw path escaped capture directory: {source_id}")
        body = path.read_bytes()
        if len(body) != record.get("received_bytes") or len(body) > MAX_SOURCE_BYTES:
            raise BuildError(f"source byte count mismatch: {source_id}")
        if _sha256(body) != record.get("sha256"):
            raise BuildError(f"source hash mismatch: {source_id}")
        total += len(body)
        bodies[source_id] = body
    if total > MAX_TOTAL_BYTES:
        raise BuildError("selected source bodies exceed aggregate cap")
    return records, bodies, receipt


def _parse_roster(
    source_id: str, market: str, raw: bytes, source_record: dict[str, Any]
) -> tuple[list[dict[str, Any]], list[str]]:
    payload = _json_object(raw, source_id)
    if not isinstance(payload, list) or not payload:
        raise BuildError(f"current {market} roster must be a non-empty array")
    if market == "TWSE":
        code_field, name_field, listing_field, report_field = "公司代號", "公司名稱", "上市日期", "出表日期"
    else:
        code_field, name_field, listing_field, report_field = "SecuritiesCompanyCode", "CompanyName", "DateOfListing", "Date"
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    raw_fields: set[str] = set()
    for index, item in enumerate(payload, start=1):
        if not isinstance(item, dict):
            raise BuildError(f"{source_id} row {index} is not an object")
        raw_fields.update(str(key) for key in item)
        code = _code(item.get(code_field), f"{source_id} row {index}")
        if code in seen:
            raise BuildError(f"duplicate code in {source_id}: {code}")
        seen.add(code)
        name = str(item.get(name_field) or "").strip()
        if not name:
            raise BuildError(f"empty company name in {source_id} row {index}")
        listing_date = _date(item.get(listing_field), f"{source_id} row {index} listing date")
        report_date = _date(item.get(report_field), f"{source_id} row {index} report date")
        rows.append(
            {
                "source_id": source_id,
                "market": market,
                "code": code,
                "company_name": name,
                "listing_date": listing_date.isoformat(),
                "source_report_date": report_date.isoformat(),
                "source_capture_at": source_record.get("captured_at_finished_utc", ""),
                "source_sha256": source_record["sha256"],
            }
        )
    return rows, sorted(raw_fields)


def _parse_twse_terminations(
    year: int, raw: bytes, source_record: dict[str, Any]
) -> list[dict[str, Any]]:
    text = raw.decode("utf-8-sig", errors="strict")
    tables = _HTMLTables().feed(text)
    expected = {"終止上市日期", "公司名稱", "上市編號"}
    matches = [
        (table, index)
        for table in tables
        for index, row in enumerate(table)
        if len(row) == 3 and set(row) == expected
    ]
    if len(matches) != 1:
        raise BuildError(f"TWSE {year}: expected exactly one termination table")
    table, header_index = matches[0]
    positions = {field: table[header_index].index(field) for field in expected}
    output: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for index, row in enumerate(table[header_index + 1 :], start=1):
        if not any(str(value).strip() for value in row):
            continue
        if len(row) != 3:
            raise BuildError(f"TWSE {year} row {index}: unexpected column count")
        code = _code(row[positions["上市編號"]], f"TWSE {year} row {index}")
        name = row[positions["公司名稱"]].strip()
        if not name:
            raise BuildError(f"TWSE {year} row {index}: empty name")
        term_date = _date(row[positions["終止上市日期"]], f"TWSE {year} row {index} date")
        if term_date.year != year:
            raise BuildError(f"TWSE termination date falls outside requested year {year}")
        key = (code, term_date.isoformat())
        if key in seen:
            raise BuildError(f"duplicate TWSE termination event: {key}")
        seen.add(key)
        output.append(_event_row(source_record, f"twse_terminated_{year}", "TWSE", code, name, term_date))
    return output


def _parse_tpex_terminations(
    year: int,
    raw: bytes,
    source_record: dict[str, Any],
    row_sources: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    payload = _json_object(raw, f"TPEx {year}")
    if not isinstance(payload, dict) or str(payload.get("stat", "")).casefold() != "ok":
        raise BuildError(f"TPEx {year}: response status is not ok")
    tables = payload.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        raise BuildError(f"TPEx {year}: expected one result table")
    table = tables[0]
    fields = table.get("fields")
    rows = table.get("data")
    required = {"股票代號", "公司名稱", "終止上櫃日期"}
    if (
        not isinstance(fields, list)
        or len(set(fields)) != len(fields)
        or not required.issubset(fields)
        or not isinstance(rows, list)
        or table.get("totalCount") != len(rows)
    ):
        raise BuildError(f"TPEx {year}: invalid result schema or row count")
    positions = {field: fields.index(field) for field in required}
    output: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, list) or len(row) != len(fields):
            raise BuildError(f"TPEx {year} row {index}: unexpected column count")
        code = _code(row[positions["股票代號"]], f"TPEx {year} row {index}")
        name = str(row[positions["公司名稱"]] or "").strip()
        if not name:
            raise BuildError(f"TPEx {year} row {index}: empty name")
        term_date = _date(row[positions["終止上櫃日期"]], f"TPEx {year} row {index} date")
        if term_date.year != year:
            raise BuildError(f"TPEx termination date falls outside requested year {year}")
        key = (code, term_date.isoformat())
        if key in seen:
            raise BuildError(f"duplicate TPEx termination event: {key}")
        seen.add(key)
        row_source = row_sources[index - 1] if row_sources is not None else source_record
        output.append(
            _event_row(
                row_source,
                str(row_source.get("source_id", f"tpex_terminated_{year}")),
                "TPEx",
                code,
                name,
                term_date,
            )
        )
    return output


def _combine_tpex_pages(
    capture_dir: Path,
    pagination_dir: Path,
    source_records: dict[str, dict[str, Any]],
    source_bodies: dict[str, bytes],
) -> tuple[dict[int, bytes], dict[str, Any], list[tuple[Path, str]], dict[int, list[dict[str, Any]]]]:
    receipt_path = pagination_dir / "pagination_capture_receipt.json"
    pagination_receipt = _json_object(receipt_path.read_bytes(), "TPEx pagination receipt")
    source_receipt_sha = _sha256((capture_dir / "capture_receipt.json").read_bytes())
    if (
        pagination_receipt.get("schema_version") != "baldr.arena.tpex_issuer_pagination_capture.v1"
        or pagination_receipt.get("status") != "complete"
        or pagination_receipt.get("source_capture_receipt_sha256") != source_receipt_sha
        or pagination_receipt.get("validated_page_count") != pagination_receipt.get("planned_page_count")
    ):
        raise BuildError("TPEx pagination capture is incomplete or bound to a different source capture")
    pages_by_year: dict[int, list[dict[str, Any]]] = {}
    raw_members: list[tuple[Path, str]] = []
    for item in pagination_receipt.get("requests", []):
        if item.get("capture_status") != "captured_and_pagination_validated":
            raise BuildError("TPEx pagination source page is not validated")
        source_id = str(item.get("source_id", ""))
        year = int(item["year"])
        offset = int(item["offset"])
        if source_id != f"tpex_terminated_{year}_offset_{offset}":
            raise BuildError("TPEx pagination source ID does not match its year and offset")
        raw_path_text = item.get("raw_path")
        if not isinstance(raw_path_text, str) or Path(raw_path_text).is_absolute() or ".." in Path(raw_path_text).parts:
            raise BuildError("TPEx pagination raw path is unsafe")
        raw_path = (pagination_dir / raw_path_text).resolve(strict=True)
        if not raw_path.is_relative_to(pagination_dir.resolve(strict=True)):
            raise BuildError("TPEx pagination raw path escaped its capture directory")
        raw = raw_path.read_bytes()
        if len(raw) != item.get("received_bytes") or _sha256(raw) != item.get("sha256"):
            raise BuildError("TPEx pagination raw response hash mismatch")
        payload = _json_object(raw, source_id)
        if not isinstance(payload, dict) or payload.get("stat") != "ok" or str(payload.get("date")) != str(year):
            raise BuildError(f"TPEx pagination payload has wrong date/status: {source_id}")
        rows = payload.get("data")
        if not isinstance(rows, list) or len(rows) != item.get("expected_rows") or int(payload.get("totalCount", -1)) != item.get("total_count"):
            raise BuildError(f"TPEx pagination row count mismatch: {source_id}")
        pages_by_year.setdefault(year, []).append({**item, "raw": raw, "rows": rows})
        raw_members.append((raw_path, f"source_pagination_raw/{raw_path.name}"))

    combined: dict[int, bytes] = {}
    row_sources_by_year: dict[int, list[dict[str, Any]]] = {}
    expected_page_ids: set[str] = set()
    for year in range(2014, 2027):
        source_id = f"tpex_terminated_{year}"
        payload = _json_object(source_bodies[source_id], source_id)
        if not isinstance(payload, dict) or payload.get("stat") != "ok" or str(payload.get("date")) != str(year):
            raise BuildError(f"TPEx first page has wrong date/status: {source_id}")
        tables = payload.get("tables")
        if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
            raise BuildError(f"TPEx first page table is invalid: {source_id}")
        table = tables[0]
        first_rows = table.get("data")
        total = int(table.get("totalCount", -1))
        if not isinstance(first_rows, list) or total < len(first_rows):
            raise BuildError(f"TPEx first page row count is invalid: {source_id}")
        pages = sorted(pages_by_year.get(year, []), key=lambda value: int(value["offset"]))
        expected_offsets = list(range(len(first_rows), total, int(pagination_receipt.get("page_size", 10))))
        if [int(value["offset"]) for value in pages] != expected_offsets:
            raise BuildError(f"TPEx page offsets incomplete: {year}")
        expected_page_ids.update(f"tpex_terminated_{year}_offset_{offset}" for offset in expected_offsets)
        seen: set[tuple[str, str]] = set()
        row_sources = [source_records[source_id]] * len(first_rows)
        for row in first_rows:
            if not isinstance(row, list) or len(row) < 3:
                raise BuildError(f"TPEx first page row malformed: {year}")
            seen.add((str(row[0]).strip(), str(row[2]).strip()))
        for page in pages:
            if int(page["total_count"]) != total:
                raise BuildError(f"TPEx page totalCount changed within year: {year}")
            for row in page["rows"]:
                if not isinstance(row, list) or len(row) < 3:
                    raise BuildError(f"TPEx later page row malformed: {year}")
                key = (str(row[0]).strip(), str(row[2]).strip())
                if key in seen:
                    raise BuildError(f"duplicate TPEx row across pages: {year} {key}")
                seen.add(key)
                first_rows.append(row)
                row_sources.append(
                    {
                        "source_id": str(page["source_id"]),
                        "sha256": str(page["sha256"]),
                        "captured_at_finished_utc": str(page.get("captured_at_finished_utc", "")),
                    }
                )
        if len(first_rows) != total:
            raise BuildError(f"TPEx annual result remains truncated: {year}")
        combined[year] = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        row_sources_by_year[year] = row_sources
    actual_page_ids = {
        str(item.get("source_id")) for item in pagination_receipt.get("requests", [])
    }
    if actual_page_ids != expected_page_ids:
        raise BuildError("TPEx pagination pages include unexpected or missing offsets")
    raw_members.append((receipt_path, "source_pagination_receipt.json"))
    return combined, pagination_receipt, raw_members, row_sources_by_year


def _event_row(
    source_record: dict[str, Any], source_id: str, market: str, code: str, name: str, term_date: date
) -> dict[str, Any]:
    identity = f"{source_id}|{market}|{code}|{term_date.isoformat()}|{name}"
    return {
        "source_event_id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
        "source_id": source_id,
        "market": market,
        "code": code,
        "company_name": name,
        "termination_date": term_date.isoformat(),
        "source_capture_at": source_record.get("captured_at_finished_utc", ""),
        "source_sha256": source_record["sha256"],
    }


def _csv_gzip(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> tuple[int, str]:
    count = 0
    with path.open("xb") as raw_file:
        with gzip.GzipFile(fileobj=raw_file, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fieldnames, extrasaction="raise", lineterminator="\n")
                writer.writeheader()
                for row in rows:
                    writer.writerow(row)
                    count += 1
    return count, _sha256_file(path)


def _read_csv_member(archive: ZipFile, member: str) -> Iterable[dict[str, str]]:
    try:
        compressed = archive.open(member, "r")
    except KeyError as exc:
        raise BuildError(f"parent member missing: {member}") from exc
    return _csv_stream(compressed)


def _csv_stream(compressed: Any) -> Iterable[dict[str, str]]:
    with gzip.GzipFile(fileobj=compressed, mode="rb") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as text:
            yield from csv.DictReader(text)


def _candidate_for_row(
    sample: dict[str, str],
    current_rows: dict[str, list[dict[str, Any]]],
    events_by_code: dict[str, list[dict[str, Any]]],
    t86_status: str,
) -> dict[str, Any]:
    symbol = sample["symbol"].strip()
    decision = _date(sample["decision_date"], "Arena decision date")
    current = current_rows.get(symbol, [])
    events = events_by_code.get(symbol, [])
    current_markets = sorted({str(item["market"]) for item in current})
    historical_markets = sorted(
        {str(item["market"]) for item in current + events}
    )
    chosen = current[0] if len(current_markets) == 1 and len(current) == 1 else None
    venue_at_decision = ""
    if len(current_markets) > 1 or len(current) > 1:
        status = "current_code_has_multiple_roster_rows"
    elif chosen is not None:
        listing_date = date.fromisoformat(str(chosen["listing_date"]))
        same_market_terminations = sorted(
            date.fromisoformat(str(item["termination_date"]))
            for item in events
            if item["market"] == chosen["market"]
        )
        if decision < listing_date:
            status = "decision_precedes_current_episode_listing_date"
        elif any(listing_date <= event_date <= decision for event_date in same_market_terminations):
            status = "current_roster_episode_conflicts_with_termination_history"
        else:
            venue_at_decision = str(chosen["market"])
            status = "current_roster_listing_date_covers_decision_date"
    elif events:
        only_market = historical_markets[0] if len(historical_markets) == 1 else ""
        if only_market and any(date.fromisoformat(str(item["termination_date"])) >= decision for item in events):
            status = "unique_termination_market_but_listing_start_unavailable"
        elif len(historical_markets) > 1:
            status = "cross_market_history_without_active_episode_date"
        else:
            status = "termination_history_only_episode_status_unknown"
    else:
        status = "no_exact_official_roster_or_termination_code_match"

    if t86_status == "observed":
        unmatched_reason = "t86_observed"
    elif venue_at_decision == "TPEx":
        unmatched_reason = "tpex_candidate_no_twse_t86_row_expected"
    elif venue_at_decision == "TWSE":
        unmatched_reason = "twse_candidate_t86_source_row_missing"
    else:
        unmatched_reason = "t86_unmatched_venue_unknown"
    event_values = [
        {"market": item["market"], "date": item["termination_date"]}
        for item in sorted(events, key=lambda value: (value["termination_date"], value["market"]))
    ]
    return {
        "sample_id": sample["sample_id"],
        "decision_date": sample["decision_date"],
        "symbol": symbol,
        "current_roster_market": current_markets[0] if len(current_markets) == 1 else "",
        "current_roster_listing_date": chosen["listing_date"] if chosen else "",
        "current_roster_company_name": chosen["company_name"] if chosen else "",
        "current_roster_report_date": chosen["source_report_date"] if chosen else "",
        "venue_at_decision_candidate": venue_at_decision,
        "venue_assignment_status": status,
        "market_history_json": json.dumps(historical_markets, ensure_ascii=False, separators=(",", ":")),
        "termination_event_count": str(len(events)),
        "termination_event_dates_json": json.dumps(event_values, ensure_ascii=False, separators=(",", ":")),
        "t86_observation_status": t86_status,
        "t86_unmatched_reason_candidate": unmatched_reason,
        "metadata_role": "universe_and_source_join_metadata_not_model_feature",
    }


def _read_parent_manifest(archive: ZipFile) -> dict[str, Any]:
    manifest = _json_object(archive.read("manifest.json"), "Top-150 v5 manifest")
    if manifest.get("schema_version") != "baldr.arena.liquid150_t86_action_context_benchmark_identity.v5":
        raise BuildError("unexpected Top-150 parent manifest schema")
    return manifest


def build(capture_dir: Path, pagination_dir: Path, parent_archive: Path, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError("output_exists_create_only")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(exist_ok=False)
    source_records, source_bodies, capture_receipt = _load_source_bodies(capture_dir)
    (
        combined_tpex_pages,
        pagination_receipt,
        pagination_raw_members,
        tpex_row_sources_by_year,
    ) = _combine_tpex_pages(capture_dir, pagination_dir, source_records, source_bodies)

    roster_rows: list[dict[str, Any]] = []
    roster_raw_fields: dict[str, list[str]] = {}
    for market, raw_path in ROSTER_MEMBERS.items():
        source_id = f"{market.casefold()}_current_roster"
        rows, fields = _parse_roster(source_id, market, source_bodies[source_id], source_records[source_id])
        roster_rows.extend(rows)
        roster_raw_fields[market] = fields

    events: list[dict[str, Any]] = []
    annual_counts: dict[str, dict[str, int]] = {}
    for year in range(2014, 2027):
        twse_source_id = f"twse_terminated_{year}"
        tpex_source_id = f"tpex_terminated_{year}"
        twse_rows = _parse_twse_terminations(year, source_bodies[twse_source_id], source_records[twse_source_id])
        tpex_rows = _parse_tpex_terminations(
            year,
            combined_tpex_pages[year],
            source_records[tpex_source_id],
            row_sources=tpex_row_sources_by_year[year],
        )
        events.extend(twse_rows + tpex_rows)
        annual_counts[str(year)] = {"TWSE": len(twse_rows), "TPEx": len(tpex_rows)}

    current_by_code: dict[str, list[dict[str, Any]]] = {}
    for row in roster_rows:
        current_by_code.setdefault(str(row["code"]), []).append(row)
    events_by_code: dict[str, list[dict[str, Any]]] = {}
    for row in events:
        events_by_code.setdefault(str(row["code"]), []).append(row)

    roster_path = output_dir / "current_issuer_rosters.csv.gz"
    roster_count, roster_sha = _csv_gzip(roster_path, ROSTER_FIELDS, roster_rows)
    events_path = output_dir / "issuer_termination_events_2014_2026.csv.gz"
    events.sort(key=lambda row: (row["termination_date"], row["market"], row["code"]))
    events_count, events_sha = _csv_gzip(events_path, TERM_FIELDS, events)

    candidate_path = output_dir / "arena_liquid150_issuer_identity_candidates.csv.gz"
    candidate_counts: dict[str, int] = {}
    t86_reason_counts: dict[str, int] = {}
    sample_count = 0
    sample_ids: set[str] = set()
    parent_sample_sha = ""
    candidate_sha = ""
    with ZipFile(parent_archive, "r") as parent:
        if parent.testzip() is not None:
            raise BuildError("parent package CRC check failed")
        parent_manifest = _read_parent_manifest(parent)
        expected_rows = int(parent_manifest.get("counts", {}).get("selected_sample_rows", -1))
        parent_sample_sha = _sha256(parent.read(DATA_MEMBER))
        data_rows = iter(_read_csv_member(parent, DATA_MEMBER))
        t86_rows = iter(_read_csv_member(parent, T86_MEMBER))

        def candidate_rows() -> Iterable[dict[str, Any]]:
            nonlocal sample_count
            while True:
                sample = next(data_rows, None)
                t86 = next(t86_rows, None)
                if sample is None and t86 is None:
                    break
                if sample is None or t86 is None:
                    raise BuildError("parent dataset and T86 sidecar row counts differ")
                sample_key = tuple(sample.get(key, "") for key in SOURCE_KEYS)
                t86_key = tuple(t86.get(key, "") for key in SOURCE_KEYS)
                if sample_key != t86_key:
                    raise BuildError("parent dataset and T86 sidecar keys/order differ")
                sample_id = sample["sample_id"]
                if sample_id in sample_ids:
                    raise BuildError(f"duplicate parent sample_id: {sample_id}")
                sample_ids.add(sample_id)
                t86_status = t86.get("t86_observation_status", "")
                if t86_status not in {"observed", "no_matching_t86_source_observation"}:
                    raise BuildError(f"unexpected T86 status: {t86_status}")
                row = _candidate_for_row(sample, current_by_code, events_by_code, t86_status)
                candidate_counts[row["venue_assignment_status"]] = candidate_counts.get(row["venue_assignment_status"], 0) + 1
                t86_reason_counts[row["t86_unmatched_reason_candidate"]] = t86_reason_counts.get(row["t86_unmatched_reason_candidate"], 0) + 1
                sample_count += 1
                yield row

        candidate_count, candidate_sha = _csv_gzip(candidate_path, CANDIDATE_FIELDS, candidate_rows())
    if sample_count != expected_rows or candidate_count != expected_rows:
        raise BuildError("candidate sidecar row count differs from parent manifest")

    normalized_events_by_market: dict[str, int] = {}
    for item in events:
        normalized_events_by_market[item["market"]] = normalized_events_by_market.get(item["market"], 0) + 1
    manifest: dict[str, Any] = {
        "schema_version": "baldr.arena.liquid150_issuer_identity_candidates.v1",
        "status": "complete_candidate_sidecar",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_capture": {
            "run_id": capture_receipt["run_id"],
            "capture_status": capture_receipt["status"],
            "request_count": capture_receipt["planned_request_count"],
            "http_200_source_count": capture_receipt["http_200_count"],
            "received_bytes_including_failed_attempt": capture_receipt["total_received_bytes"],
            "capture_receipt_sha256": _sha256((capture_dir / "capture_receipt.json").read_bytes()),
            "primary_source_hashes": {key: source_records[key]["sha256"] for key in sorted(source_records)},
            "pagination_source_hashes": {
                str(item["source_id"]): str(item["sha256"])
                for item in pagination_receipt.get("requests", [])
            },
            "historical_termination_range": ["2014-01-01", "2026-12-31"],
            "pagination_run_id": pagination_receipt["run_id"],
            "pagination_receipt_sha256": _sha256((pagination_dir / "pagination_capture_receipt.json").read_bytes()),
            "validated_pagination_page_count": pagination_receipt["validated_page_count"],
        },
        "parent_dataset": {
            "archive": parent_archive.name,
            "archive_sha256": _sha256_file(parent_archive),
            "schema_version": parent_manifest["schema_version"],
            "sample_rows": expected_rows,
            "dataset_member_sha256": parent_sample_sha,
        },
        "counts": {
            "current_roster_rows": roster_count,
            "current_roster_rows_by_market": {
                market: sum(row["market"] == market for row in roster_rows)
                for market in ("TWSE", "TPEx")
            },
            "current_roster_report_dates": {
                market: sorted({row["source_report_date"] for row in roster_rows if row["market"] == market})
                for market in ("TWSE", "TPEx")
            },
            "termination_events_2014_2026": events_count,
            "termination_events_by_market": normalized_events_by_market,
            "termination_events_by_year_and_market": annual_counts,
            "arena_sample_rows": candidate_count,
            "venue_assignment_status_counts": candidate_counts,
            "t86_unmatched_reason_candidate_counts": t86_reason_counts,
        },
        "raw_roster_fields": roster_raw_fields,
        "artifacts": {
            "current_issuer_rosters.csv.gz": {"row_count": roster_count, "sha256": roster_sha, "columns": ROSTER_FIELDS},
            "issuer_termination_events_2014_2026.csv.gz": {"row_count": events_count, "sha256": events_sha, "columns": TERM_FIELDS},
            "arena_liquid150_issuer_identity_candidates.csv.gz": {"row_count": candidate_count, "sha256": candidate_sha, "columns": CANDIDATE_FIELDS},
        },
        "field_role": {
            "venue_at_decision_candidate": "candidate universe/source-join metadata; not a model feature",
            "current_roster_*": "current roster snapshot fields; not historical feature values",
            "termination_event_*": "official event metadata; not model features",
            "t86_unmatched_reason_candidate": "diagnostic only; does not assert that an unmatched row is absent from the venue report",
        },
        "limitations": [
            "The annual termination endpoints and current rosters do not contain every issuer listing episode, transfer, relisting, code reuse, suspension, or daily trading state.",
            "Current roster listing dates are exact source fields but only the roster's current code episode; earlier episodes remain unknown when not in the captured event records.",
            "A unique current roster match is not a complete historical security-master record; rows before the current listing date remain unknown.",
            "The sidecar does not change sample eligibility, target labels, feature matrix, or parent package.",
            "Unmatched T86 reason is labeled candidate and remains unknown when no date-covered venue can be assigned.",
            "This is candidate research metadata, not a claim of complete historical universe or per-date tradability.",
        ],
        "qualification": {
            "formal_database_written": False,
            "parent_dataset_modified": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "complete_historical_issuer_universe": False,
            "daily_trading_state_added": False,
        },
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    quality_path = output_dir / "quality_report.md"
    quality_lines = [
        "# Arena 歷史上市櫃身份候選旁表 v1",
        "",
        f"- TWSE／TPEx 目前名錄：{roster_count:,} 列。",
        f"- 2014–2026 終止上市櫃事件：{events_count:,} 列；年度分布見 manifest。",
        f"- 對接 Top-150：{candidate_count:,}/{expected_rows:,} 列。",
        f"- date-covered venue assignment：{candidate_counts.get('current_roster_listing_date_covers_decision_date', 0):,} 列。",
        f"- T86 未匹配原因候選：`{json.dumps(t86_reason_counts, ensure_ascii=False, sort_keys=True)}`。",
        "- 市場身份／存續狀態是 metadata，不是 model feature；未知 episode 保持空白／unknown。",
        "- 沒有更動父資料包、正式 DB、Colab／Drive，也沒有訓練模型。",
        "",
    ]
    quality_path.write_text("\n".join(quality_lines), encoding="utf-8", newline="\n")
    readme_path = output_dir / "README.md"
    readme_path.write_text(
        "# Arena 歷史上市櫃身份候選資料\n\n"
        "`arena_liquid150_issuer_identity_candidates.csv.gz` 以 `sample_id` 對接 Top-150 v5，"
        "提供市場別／當前名錄掛牌日／終止事件範圍候選與 T86 未匹配診斷。"
        "`issuer_termination_events_2014_2026.csv.gz` 保存 TWSE／TPEx 年度終止事件，"
        "`current_issuer_rosters.csv.gz` 保存目前名錄欄位。\n\n"
        "本包用於資料欄位與來源 join 準備；不代表完整歷史可交易 universe。"
        "缺少的舊上市 episode、轉板／重掛及每日交易狀態仍為 unknown，"
        "不可把 unknown 填成 0 或 `inactive`。此旁表不屬於模型 feature allowlist。\n",
        encoding="utf-8",
        newline="\n",
    )

    package_path = output_dir / "arena_liquid150_issuer_identity_candidates_v2.zip"
    with ZipFile(package_path, "w", compression=ZIP_STORED, allowZip64=True) as package:
        for path in (roster_path, events_path, candidate_path, manifest_path, quality_path, readme_path):
            package.write(path, arcname=path.name)
        package.write(capture_dir / "capture_receipt.json", arcname="source_capture_receipt.json")
        raw_dir = capture_dir / "raw"
        for path in sorted(raw_dir.glob("*.bin")):
            package.write(path, arcname=f"source_raw/{path.name}")
        for path, archive_name in pagination_raw_members:
            package.write(path, arcname=archive_name)

    readback = {"zip_crc_status": "passed", "member_hashes": {}, "candidate_rows": 0, "event_rows": 0}
    with ZipFile(package_path, "r") as package:
        bad_member = package.testzip()
        if bad_member:
            raise BuildError(f"output package CRC failure: {bad_member}")
        for name, artifact in manifest["artifacts"].items():
            content = package.read(name)
            if _sha256(content) != artifact["sha256"]:
                raise BuildError(f"package member hash mismatch: {name}")
            readback["member_hashes"][name] = _sha256(content)
        for row in _read_csv_member(package, "arena_liquid150_issuer_identity_candidates.csv.gz"):
            if row["metadata_role"] != "universe_and_source_join_metadata_not_model_feature":
                raise BuildError("candidate metadata role changed in readback")
            readback["candidate_rows"] += 1
        for row in _read_csv_member(package, "issuer_termination_events_2014_2026.csv.gz"):
            _date(row["termination_date"], "package event readback")
            readback["event_rows"] += 1
    if readback["candidate_rows"] != expected_rows or readback["event_rows"] != events_count:
        raise BuildError("output readback row count mismatch")
    receipt = {
        "status": "passed",
        "package_path": str(package_path),
        "package_sha256": _sha256_file(package_path),
        "package_size_bytes": package_path.stat().st_size,
        "parent_archive_sha256": manifest["parent_dataset"]["archive_sha256"],
        "sample_rows_unchanged": expected_rows,
        "source_termination_events": events_count,
        "independent_package_readback": readback,
        "formal_database_touched": False,
        "parent_dataset_modified": False,
        "model_trained": False,
        "cloud_upload_performed": False,
    }
    (output_dir / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build historical venue and issuer identity candidate sidecars for Arena.")
    parser.add_argument("--capture-dir", type=Path, default=DEFAULT_CAPTURE_DIR)
    parser.add_argument("--pagination-dir", type=Path, default=DEFAULT_PAGINATION_DIR)
    parser.add_argument("--parent-archive", type=Path, default=DEFAULT_PARENT_ARCHIVE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args(argv)
    result = build(args.capture_dir, args.pagination_dir, args.parent_archive, args.output_dir)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
