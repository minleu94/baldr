"""Capture only official monthly source responses needed for v7 missing open labels.

This is a research-only source capture. It never writes to the formal database or
changes the parent Arena package. The output consists of a query plan and an
append-only JSONL journal containing raw response bytes as base64 plus hashes.
"""

from __future__ import annotations

import argparse
import base64
import csv
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PACKAGE = ROOT / "output/ml_arena_liquid150_documented_tpex_cash_bonus_20261108_v7/arena_liquid150_full_candidate_matrix_v7.zip"
DEFAULT_OUTPUT = ROOT / "output/arena_missing_stock_open_recovery_20261108_v3"
MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
TWSE_ENDPOINT = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
TPEX_ENDPOINT = "https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
KNOWN_MARKETS = {"TWSE", "TPEx"}


def _is_date_field(value: str) -> bool:
    return "日期" in value.replace(" ", "")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_gzip_csv(archive: ZipFile, member_name: str) -> csv.DictReader:
    raw = archive.open(member_name)
    decompressed = gzip.GzipFile(fileobj=raw, mode="rb")
    text = io.TextIOWrapper(decompressed, encoding="utf-8-sig", newline="")
    return csv.DictReader(text)


def _market_for_endpoint(
    candidate_text: str,
) -> tuple[set[str], bool]:
    candidates = {part.strip() for part in candidate_text.split(";") if part.strip()}
    known = candidates & KNOWN_MARKETS
    is_ambiguous = bool(candidates - KNOWN_MARKETS)
    # A decision-date venue candidate cannot prove which venue served a later
    # entry/exit endpoint. Query both official sources for every code-month;
    # exact date/code matching happens when the captured rows are reviewed.
    return set(KNOWN_MARKETS), is_ambiguous or len(known) != 1


def _build_query_plan(package: Path) -> tuple[list[dict[str, Any]], int, dict[str, int]]:
    endpoint_groups: dict[tuple[str, str], dict[str, Any]] = {}
    sample_rows = 0
    with ZipFile(package) as archive:
        reader = _read_gzip_csv(archive, MATRIX_MEMBER)
        required = {
            "symbol",
            "entry_date",
            "exit_date",
            "label_status",
            "issuer_identity_venue_at_decision_candidate",
        }
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError("arena_matrix_columns_missing")
        for row in reader:
            if row["label_status"] != "missing_stock_open_endpoint":
                continue
            sample_rows += 1
            code = row["symbol"].strip()
            if not code:
                raise ValueError("blank_symbol_on_missing_endpoint_row")
            candidate = row["issuer_identity_venue_at_decision_candidate"].strip()
            for side, field_name in (("entry", "entry_date"), ("exit", "exit_date")):
                endpoint_date = row[field_name].strip()
                date.fromisoformat(endpoint_date)
                key = (code, endpoint_date)
                group = endpoint_groups.setdefault(
                    key,
                    {"markets": set(), "ambiguous": False, "sides": set(), "sample_endpoint_occurrences": 0},
                )
                markets, ambiguous = _market_for_endpoint(candidate)
                group["markets"].update(markets)
                group["ambiguous"] = bool(group["ambiguous"] or ambiguous)
                group["sides"].add(side)
                group["sample_endpoint_occurrences"] += 1

    pair_groups: dict[tuple[str, str], dict[str, Any]] = {}
    for (code, endpoint_date), endpoint in endpoint_groups.items():
        month = endpoint_date[:7]
        pair = pair_groups.setdefault(
            (code, month), {"markets": set(), "ambiguous": False, "endpoint_dates": set(), "endpoint_keys": 0}
        )
        pair["markets"].update(endpoint["markets"])
        pair["ambiguous"] = bool(pair["ambiguous"] or endpoint["ambiguous"])
        pair["endpoint_dates"].add(endpoint_date)
        pair["endpoint_keys"] += 1

    plan: list[dict[str, Any]] = []
    by_market: dict[str, int] = defaultdict(int)
    for (code, month), pair in sorted(pair_groups.items()):
        markets = set(pair["markets"])
        if pair["ambiguous"] or not markets:
            markets = set(KNOWN_MARKETS)
        for market in sorted(markets):
            item = {
                "market": market,
                "symbol": code,
                "month": month,
                "endpoint_dates": sorted(pair["endpoint_dates"]),
                "endpoint_key_count": pair["endpoint_keys"],
            }
            plan.append(item)
            by_market[market] += 1
    plan.sort(key=lambda item: (item["month"], item["symbol"], item["market"]))
    return plan, sample_rows, dict(sorted(by_market.items()))


def _request_for(item: dict[str, Any]) -> tuple[str, str, dict[str, str], bytes | None, dict[str, str]]:
    market, symbol, month = item["market"], item["symbol"], item["month"]
    if market == "TWSE":
        year, month_number = month.split("-")
        params = {"date": f"{year}{month_number}01", "stockNo": symbol, "response": "json"}
        url = f"{TWSE_ENDPOINT}?{urlencode(params)}"
        headers = {"Accept": "application/json,text/plain,*/*", "User-Agent": USER_AGENT}
        return url, "GET", params, None, headers
    year, month_number = month.split("-")
    params = {"code": symbol, "date": f"{year}/{month_number}/01", "id": "", "response": "json"}
    body = urlencode(params).encode("utf-8")
    headers = {
        "Accept": "application/json,text/plain,*/*",
        "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
        "Referer": "https://www.tpex.org.tw/zh-tw/mainboard/trading/info/stock-pricing.html",
        "User-Agent": USER_AGENT,
    }
    return TPEX_ENDPOINT, "POST", params, body, headers


def _to_iso_source_date(value: Any) -> str | None:
    text = str(value or "").strip().replace("-", "/")
    parts = text.split("/")
    if len(parts) != 3:
        return None
    try:
        year = int(parts[0])
        month = int(parts[1])
        day = int(parts[2])
    except ValueError:
        return None
    if year < 1000:
        year += 1911
    try:
        return date(year, month, day).isoformat()
    except ValueError:
        return None


def _payload_table(market: str, payload: Any) -> tuple[list[str], list[list[Any]], str]:
    if not isinstance(payload, dict):
        return [], [], "payload_not_object"
    if market == "TWSE":
        fields = payload.get("fields", [])
        rows = payload.get("data", [])
        status = str(payload.get("stat", ""))
    else:
        tables = payload.get("tables", [])
        table = tables[0] if isinstance(tables, list) and tables else {}
        fields = table.get("fields", []) if isinstance(table, dict) else []
        rows = table.get("data", []) if isinstance(table, dict) else []
        status = str(payload.get("stat", ""))
    if not isinstance(fields, list) or not isinstance(rows, list):
        return [], [], "payload_table_shape_invalid"
    return [str(value).strip() for value in fields], rows, status


def _match_endpoints(item: dict[str, Any], payload: Any) -> list[dict[str, Any]]:
    fields, rows, _ = _payload_table(item["market"], payload)
    date_index = next((index for index, field in enumerate(fields) if _is_date_field(field)), None)
    open_index = next((index for index, field in enumerate(fields) if "開盤" in field), None)
    required_dates = set(item["endpoint_dates"])
    found: dict[str, Any] = {}
    if date_index is not None and open_index is not None:
        for row in rows:
            if not isinstance(row, list) or len(row) <= max(date_index, open_index):
                continue
            endpoint_date = _to_iso_source_date(row[date_index])
            if endpoint_date in required_dates:
                raw_open = str(row[open_index]).strip()
                try:
                    is_positive = Decimal(raw_open.replace(",", "")) > 0
                    value_status = "source_open_positive" if is_positive else "source_open_nonpositive"
                except (InvalidOperation, ValueError):
                    value_status = "source_open_blank_or_non_numeric"
                found[endpoint_date] = {"raw_open": raw_open, "status": value_status}
    result = []
    for endpoint_date in sorted(required_dates):
        result.append(
            {
                "symbol": item["symbol"],
                "endpoint_date": endpoint_date,
                "market_query": item["market"],
                **found.get(endpoint_date, {"raw_open": None, "status": "source_row_absent"}),
            }
        )
    return result


def _write_plan(path: Path, plan: list[dict[str, Any]]) -> None:
    expected = _plan_csv_bytes(plan)
    partial_path = path.with_suffix(path.suffix + ".partial")
    if path.exists():
        if path.read_bytes() != expected:
            raise SystemExit("existing_query_plan_differs_from_current_inputs")
        return
    if partial_path.exists():
        if partial_path.read_bytes() != expected:
            raise SystemExit("partial_query_plan_differs_from_current_inputs")
    else:
        with partial_path.open("xb") as stream:
            stream.write(expected)
            stream.flush()
            os.fsync(stream.fileno())
    partial_path.replace(path)


def _plan_csv_bytes(plan: list[dict[str, Any]]) -> bytes:
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(
        stream,
        fieldnames=("market", "symbol", "month", "endpoint_dates", "endpoint_key_count"),
    )
    writer.writeheader()
    for item in plan:
        writer.writerow({**item, "endpoint_dates": ";".join(item["endpoint_dates"])})
    return stream.getvalue().encode("utf-8")


def _canonical_plan_sha256(plan: list[dict[str, Any]]) -> str:
    encoded = json.dumps(plan, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _journal_paths(output: Path) -> list[Path]:
    return sorted(
        [*output.glob("source_responses_*.jsonl"), *output.glob("source_responses_*.partial")],
        key=lambda path: path.name,
    )


def _journal_records(path: Path, repair_partial_tail: bool) -> list[dict[str, Any]]:
    raw = path.read_bytes()
    last_newline = raw.rfind(b"\n")
    complete_end = last_newline + 1
    tail = raw[complete_end:]
    if tail:
        if not repair_partial_tail:
            raise ValueError(f"sealed_journal_has_unterminated_tail:{path.name}")
        tail_hash = hashlib.sha256(tail).hexdigest()
        tail_path = path.with_name(f"{path.name}.trailing_{tail_hash[:12]}.bin")
        if not tail_path.exists():
            tail_path.write_bytes(tail)
        with path.open("r+b") as stream:
            stream.truncate(complete_end)
            stream.flush()
            os.fsync(stream.fileno())
        raw = raw[:complete_end]
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid_complete_journal_line:{path.name}:{line_number}") from exc
        if not isinstance(record, dict) or not isinstance(record.get("request_key"), str):
            raise ValueError(f"invalid_journal_record:{path.name}:{line_number}")
        records.append(record)
    return records


def _next_partial_journal(output: Path) -> Path:
    partials = sorted(output.glob("source_responses_*.partial"), key=lambda path: path.name)
    if partials:
        if len(partials) != 1:
            raise ValueError("multiple_open_journal_chunks")
        return partials[0]
    sequence_numbers = []
    for path in output.glob("source_responses_*.jsonl"):
        try:
            sequence_numbers.append(int(path.stem.rsplit("_", 1)[1]))
        except (ValueError, IndexError):
            raise ValueError(f"unexpected_journal_filename:{path.name}")
    next_number = max(sequence_numbers, default=0) + 1
    return output / f"source_responses_{next_number:04d}.partial"


def _write_json_exclusive(path: Path, value: dict[str, Any]) -> None:
    partial_path = path.with_suffix(path.suffix + ".partial")
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"existing_json_artifact_invalid:{path.name}") from exc
        if existing != value:
            raise SystemExit(f"existing_json_artifact_differs:{path.name}")
        return
    if partial_path.exists():
        if partial_path.read_text(encoding="utf-8") != encoded:
            raise SystemExit(f"partial_json_artifact_differs:{path.name}")
    else:
        with partial_path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    partial_path.replace(path)


def _repo_relative_path(path: Path) -> str:
    try:
        return path.relative_to(ROOT).as_posix()
    except ValueError:
        raise ValueError(f"path_is_outside_repo_lexical_root:{path}")


def _recognized_source_payload(
    market: str, payload: Any
) -> tuple[str, list[str], list[list[Any]], str]:
    fields, rows, market_status = _payload_table(market, payload)
    normalized_status = market_status.strip().replace(" ", "").replace("　", "")
    if isinstance(payload, dict) and market == "TWSE":
        twse_no_data = {
            "很抱歉，沒有符合條件的資料!",
            "很抱歉，沒有符合條件的資料！",
        }
        total = payload.get("total")
        total_is_zero = (type(total) is int and total == 0) or (type(total) is str and total == "0")
        if (
            normalized_status in twse_no_data
            and "fields" not in payload
            and "data" not in payload
            and total_is_zero
        ):
            return "explicit_no_data", fields, rows, market_status
    if isinstance(payload, dict) and market == "TPEx":
        tpex_no_data = {"查無資料", "查無符合條件的資料"}
        tables = payload.get("tables")
        exact_empty_table = (
            isinstance(tables, list)
            and len(tables) == 1
            and isinstance(tables[0], dict)
            and tables[0].get("fields") == []
            and tables[0].get("data") == []
        )
        if normalized_status in tpex_no_data and exact_empty_table:
            return "explicit_no_data", fields, rows, market_status
    if normalized_status.casefold() != "ok":
        return "payload_schema_unrecognized", fields, rows, market_status
    date_index = next((index for index, field in enumerate(fields) if _is_date_field(field)), None)
    open_index = next((index for index, field in enumerate(fields) if "開盤" in field), None)
    if normalized_status.casefold() != "ok" or date_index is None or open_index is None:
        return "payload_schema_unrecognized", fields, rows, market_status
    if any(not isinstance(row, list) or len(row) <= max(date_index, open_index) for row in rows):
        return "payload_schema_unrecognized", fields, rows, market_status
    return "ok" if rows else "ok_no_rows", fields, rows, market_status


def _explicit_no_data_matches(item: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "symbol": item["symbol"],
            "endpoint_date": endpoint_date,
            "market_query": item["market"],
            "raw_open": None,
            "status": "source_no_data_explicit",
        }
        for endpoint_date in sorted(item["endpoint_dates"])
    ]


def _read_receipt_journal_hashes(output: Path) -> dict[str, str]:
    expected: dict[str, str] = {}
    receipts_dir = output / "batch_receipts"
    if not receipts_dir.exists():
        return expected
    for receipt_path in sorted(receipts_dir.glob("batch_*.json")):
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"invalid_batch_receipt:{receipt_path.name}") from exc
        journal_items = receipt.get("source_response_journals", [])
        if not isinstance(journal_items, list):
            raise ValueError(f"invalid_journal_receipt_list:{receipt_path.name}")
        for item in journal_items:
            if not isinstance(item, dict):
                raise ValueError(f"invalid_journal_receipt_entry:{receipt_path.name}")
            relative = str(item.get("path", ""))
            digest = str(item.get("sha256", ""))
            if not relative or len(digest) != 64:
                raise ValueError(f"invalid_journal_receipt_entry:{receipt_path.name}")
            previous = expected.setdefault(relative, digest)
            if previous != digest:
                raise ValueError(f"conflicting_journal_receipt_hash:{relative}")
    return expected


def _write_run_manifest(output: Path, package: Path, plan_path: Path, plan: list[dict[str, Any]]) -> dict[str, Any]:
    manifest = {
        "schema_version": "baldr.arena.open_endpoint_recovery_manifest.v3",
        "package_path": str(package),
        "package_sha256": _sha256_file(package),
        "query_plan_path": _repo_relative_path(plan_path),
        "query_plan_file_sha256": _sha256_file(plan_path),
        "canonical_query_plan_sha256": _canonical_plan_sha256(plan),
        "query_group_count": len(plan),
        "historical_venue_rule": "query_both_markets_for_every_symbol_month_to_cover_venue_changes",
    }
    _write_json_exclusive(output / "run_manifest_v3.json", manifest)
    return manifest


def _validate_run_manifest(
    output: Path, package: Path, plan_path: Path, plan: list[dict[str, Any]]
) -> None:
    manifest_path = output / "run_manifest_v3.json"
    if not plan_path.is_file() or not manifest_path.is_file():
        raise SystemExit("resume_manifest_or_plan_missing")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SystemExit("resume_manifest_invalid") from exc
    expected = {
        "package_sha256": _sha256_file(package),
        "query_plan_file_sha256": _sha256_file(plan_path),
        "canonical_query_plan_sha256": _canonical_plan_sha256(plan),
        "query_group_count": len(plan),
    }
    if (
        manifest.get("schema_version") != "baldr.arena.open_endpoint_recovery_manifest.v3"
        or any(manifest.get(key) != value for key, value in expected.items())
    ):
        raise SystemExit("resume_input_or_query_plan_hash_mismatch")


def _validate_and_load_completed(
    output: Path, plan: list[dict[str, Any]], repair_partial_tail: bool
) -> tuple[set[str], int, dict[str, int]]:
    plan_by_key = {
        f"{item['market']}|{item['symbol']}|{item['month']}": item for item in plan
    }
    receipts = _read_receipt_journal_hashes(output)
    completed: set[str] = set()
    record_count = 0
    attempts_by_key: dict[str, int] = defaultdict(int)
    for path in _journal_paths(output):
        relative = _repo_relative_path(path)
        receipt_hash = receipts.get(relative)
        if receipt_hash and path.suffix == ".jsonl" and _sha256_file(path) != receipt_hash:
            raise ValueError(f"journal_hash_differs_from_batch_receipt:{relative}")
        for record in _journal_records(path, repair_partial_tail and path.suffix == ".partial"):
            record_count += 1
            market = str(record.get("market", ""))
            symbol = str(record.get("symbol", ""))
            month = str(record.get("month", ""))
            request_key = f"{market}|{symbol}|{month}"
            if record.get("request_key") != request_key or request_key not in plan_by_key:
                raise ValueError(f"journal_request_key_outside_validated_plan:{path.name}")
            expected_attempt_number = attempts_by_key[request_key] + 1
            recorded_attempt_number = record.get("capture_attempt_number")
            if recorded_attempt_number is not None and (
                type(recorded_attempt_number) is not int
                or recorded_attempt_number != expected_attempt_number
            ):
                raise ValueError(f"journal_attempt_sequence_invalid:{path.name}:{request_key}")
            attempts_by_key[request_key] = expected_attempt_number
            raw_encoded = record.get("raw_response_base64")
            raw_digest = record.get("raw_sha256")
            if raw_encoded is None:
                if raw_digest is not None:
                    raise ValueError(f"journal_raw_hash_without_raw_bytes:{path.name}")
                raw = b""
            else:
                try:
                    raw = base64.b64decode(str(raw_encoded), validate=True)
                except (ValueError, base64.binascii.Error) as exc:
                    raise ValueError(f"journal_raw_base64_invalid:{path.name}") from exc
                if hashlib.sha256(raw).hexdigest() != raw_digest:
                    raise ValueError(f"journal_raw_sha256_mismatch:{path.name}")
            if record.get("completed") is True:
                if record.get("http_status") != 200 or record.get("parse_status") not in {
                    "ok",
                    "ok_no_rows",
                    "explicit_no_data",
                }:
                    raise ValueError(f"journal_completed_flag_conflicts_with_status:{path.name}")
                try:
                    payload = json.loads(raw.decode("utf-8-sig"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"completed_journal_payload_invalid:{path.name}") from exc
                parsed_status, _, _, _ = _recognized_source_payload(market, payload)
                if parsed_status != record.get("parse_status"):
                    raise ValueError(f"completed_journal_payload_unrecognized:{path.name}")
                expected_matches = (
                    _explicit_no_data_matches(plan_by_key[request_key])
                    if parsed_status == "explicit_no_data"
                    else _match_endpoints(plan_by_key[request_key], payload)
                )
                if record.get("matched_endpoint_values") != expected_matches:
                    raise ValueError(f"completed_journal_endpoint_values_mismatch:{path.name}")
                if not raw or not raw_digest:
                    raise ValueError(f"completed_journal_missing_raw_response:{path.name}")
                completed.add(request_key)
            elif record.get("completed") is not False and record.get("completed") is not None:
                raise ValueError(f"journal_completed_flag_not_boolean:{path.name}")
    return completed, record_count, dict(attempts_by_key)


def _capture_one(
    item: dict[str, Any], timeout_seconds: float, capture_attempt_number: int
) -> dict[str, Any]:
    request_key = f"{item['market']}|{item['symbol']}|{item['month']}"
    url, method, params, body, headers = _request_for(item)
    request = Request(url, data=body, headers=headers, method=method)
    http_status: int | None = None
    content_type = ""
    raw = b""
    error = ""
    try:
        with urlopen(request, timeout=timeout_seconds) as response:
            raw = response.read()
            http_status = int(response.status)
            content_type = response.headers.get("Content-Type", "")
    except HTTPError as exc:
        http_status = int(exc.code)
        content_type = exc.headers.get("Content-Type", "") if exc.headers else ""
        raw = exc.read()
        error = f"http_error:{exc.code}"
    except (TimeoutError, URLError, OSError) as exc:
        error = f"request_error:{type(exc).__name__}:{exc}"

    payload = None
    parse_status = "not_parsed"
    market_status = ""
    rows: list[list[Any]] = []
    if http_status == 200:
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
            parse_status, fields, rows, market_status = _recognized_source_payload(item["market"], payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            parse_status = "invalid_json"
    if payload is not None and parse_status in {"ok", "ok_no_rows"}:
        matched = _match_endpoints(item, payload)
    elif payload is not None and parse_status == "explicit_no_data":
        matched = _explicit_no_data_matches(item)
    else:
        matched = [
            {
                "symbol": item["symbol"],
                "endpoint_date": endpoint_date,
                "market_query": item["market"],
                "raw_open": None,
                "status": "query_failed",
            }
            for endpoint_date in item["endpoint_dates"]
        ]
    return {
        "request_key": request_key,
        "market": item["market"],
        "symbol": item["symbol"],
        "month": item["month"],
        "endpoint_dates": item["endpoint_dates"],
        "endpoint_key_count": item["endpoint_key_count"],
        "capture_attempt_number": capture_attempt_number,
        "source_endpoint": url,
        "http_method": method,
        "request_params": params,
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "http_status": http_status,
        "content_type": content_type,
        "response_bytes": len(raw),
        "raw_sha256": hashlib.sha256(raw).hexdigest() if raw else None,
        "raw_response_base64": base64.b64encode(raw).decode("ascii") if raw else None,
        "payload_status": market_status,
        "parse_status": parse_status,
        "source_row_count": len(rows),
        "matched_endpoint_values": matched,
        "error": error,
        "completed": http_status == 200
        and parse_status in {"ok", "ok_no_rows", "explicit_no_data"},
        "formal_database_written": False,
        "parent_dataset_modified": False,
    }


def _retryable_capture_failure(record: dict[str, Any]) -> bool:
    if record.get("http_status") in {403, 429}:
        return False
    if record.get("http_status") is not None and int(record["http_status"]) >= 500:
        return True
    if str(record.get("error", "")).startswith("request_error:"):
        return True
    return record.get("http_status") == 200 and record.get("parse_status") == "invalid_json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--max-requests", type=int, default=0, help="0 means complete all remaining query groups")
    parser.add_argument("--max-retries-per-request", type=int, default=2)
    parser.add_argument("--min-interval-seconds", type=float, default=1.0)
    parser.add_argument("--timeout-seconds", type=float, default=30.0)
    args = parser.parse_args()
    package = args.package.resolve()
    # Keep the repository's lexical output path so repo-relative receipts work
    # through the configured output junction instead of resolving to its F: target.
    output = args.output_dir.absolute()
    if not package.is_file():
        raise SystemExit("arena_v7_package_missing")
    if output != DEFAULT_OUTPUT.absolute():
        raise SystemExit("output_path_must_be_the_isolated_recovery_directory")
    if (
        args.max_requests < 0
        or args.max_retries_per_request < 0
        or args.max_retries_per_request > 2
        or args.min_interval_seconds < 1.0
        or args.timeout_seconds <= 0
    ):
        raise SystemExit("invalid_request_limit_or_rate_interval")

    plan, sample_rows, by_market = _build_query_plan(package)
    plan_path = output / "query_plan_v3.csv"
    if args.resume:
        if not output.is_dir():
            raise SystemExit("resume_output_directory_missing")
        partial_plan_path = plan_path.with_suffix(plan_path.suffix + ".partial")
        if not plan_path.exists() and partial_plan_path.exists():
            if partial_plan_path.read_bytes() != _plan_csv_bytes(plan):
                raise SystemExit("partial_query_plan_differs_from_current_inputs")
            partial_plan_path.replace(plan_path)
        if not plan_path.is_file() or plan_path.read_bytes() != _plan_csv_bytes(plan):
            raise SystemExit("resume_query_plan_differs_from_current_inputs")
        manifest_path = output / "run_manifest_v3.json"
        if not manifest_path.exists():
            if _journal_paths(output):
                raise SystemExit("resume_manifest_missing_after_source_capture_started")
            _write_run_manifest(output, package, plan_path, plan)
        _validate_run_manifest(output, package, plan_path, plan)
        completed, _, attempts_by_key = _validate_and_load_completed(output, plan, repair_partial_tail=True)
    else:
        if output.exists() and any(output.iterdir()):
            raise SystemExit("output_directory_not_empty_use_resume")
        output.mkdir(parents=True, exist_ok=True)
        _write_plan(plan_path, plan)
        _write_run_manifest(output, package, plan_path, plan)
        completed = set()
        attempts_by_key = {}

    plan_keys = {f"{item['market']}|{item['symbol']}|{item['month']}" for item in plan}
    if not completed.issubset(plan_keys):
        raise SystemExit("journal_contains_request_outside_validated_plan")

    remaining = [item for item in plan if f"{item['market']}|{item['symbol']}|{item['month']}" not in completed]
    if args.max_requests:
        selected = remaining[: args.max_requests]
    else:
        selected = remaining
    started_at = datetime.now(timezone.utc)
    started_clock = time.monotonic()
    last_request_started: float | None = None
    new_records = 0
    new_request_group_keys: set[str] = set()
    endpoint_status_counts: dict[str, int] = defaultdict(int)
    abort_reason = ""
    journal_path = _next_partial_journal(output)
    with journal_path.open("a", encoding="utf-8", newline="\n") as stream:
        for item in selected:
            request_key = f"{item['market']}|{item['symbol']}|{item['month']}"
            max_total_attempts = args.max_retries_per_request + 1
            first_attempt_number = attempts_by_key.get(request_key, 0) + 1
            if first_attempt_number > max_total_attempts:
                abort_reason = f"request_attempt_limit_already_reached:{request_key}:{first_attempt_number - 1}"
                break
            for attempt_number in range(first_attempt_number, max_total_attempts + 1):
                new_request_group_keys.add(request_key)
                if last_request_started is not None:
                    wait_for = args.min_interval_seconds - (time.monotonic() - last_request_started)
                    if wait_for > 0:
                        time.sleep(wait_for)
                last_request_started = time.monotonic()
                record = _capture_one(item, args.timeout_seconds, attempt_number)
                stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
                attempts_by_key[request_key] = attempt_number
                new_records += 1
                for matched in record["matched_endpoint_values"]:
                    endpoint_status_counts[matched["status"]] += 1
                if record["completed"]:
                    break
                if record["http_status"] in {403, 429}:
                    abort_reason = f"server_throttle_or_forbidden:{record['http_status']}"
                    break
                if _retryable_capture_failure(record) and attempt_number < max_total_attempts:
                    time.sleep(5 * attempt_number)
                    continue
                if record["error"]:
                    abort_reason = record["error"]
                else:
                    abort_reason = f"unrecognized_or_invalid_payload:{record['market']}|{record['symbol']}|{record['month']}:{record['parse_status']}"
                break
            if abort_reason:
                break

    if journal_path.exists() and journal_path.stat().st_size:
        sealed_path = journal_path.with_suffix(".jsonl")
        if sealed_path.exists():
            raise SystemExit("journal_seal_target_already_exists")
        journal_path.replace(sealed_path)
        journal_path = sealed_path

    now = datetime.now(timezone.utc)
    completed_after, record_count_after, attempts_after = _validate_and_load_completed(
        output, plan, repair_partial_tail=False
    )
    remaining_after = [item for item in plan if f"{item['market']}|{item['symbol']}|{item['month']}" not in completed_after]
    receipts_dir = output / "batch_receipts"
    receipts_dir.mkdir(exist_ok=True)
    batch_path = receipts_dir / f"batch_{now.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    journals = _journal_paths(output)
    receipt = {
        "schema_version": "baldr.arena.open_endpoint_recovery_capture.v3",
        "started_at_utc": started_at.isoformat(),
        "completed_at_utc": now.isoformat(),
        "elapsed_seconds": round(time.monotonic() - started_clock, 3),
        "package_path": str(package),
        "package_sha256": _sha256_file(package),
        "missing_label_sample_rows": sample_rows,
        "unique_query_groups": len(plan),
        "canonical_query_plan_sha256": _canonical_plan_sha256(plan),
        "journal_record_count_total": record_count_after,
        "query_groups_by_market": by_market,
        "new_requests": len(new_request_group_keys),
        "new_request_groups_attempted": len(new_request_group_keys),
        "new_response_attempts": new_records,
        "attempted_request_groups_total": len(attempts_after),
        "max_total_attempts_per_request": args.max_retries_per_request + 1,
        "retry_limit_scope": "cumulative_across_resume_invocations_per_request_key",
        "completed_request_groups_total": len(completed_after),
        "remaining_request_groups": len(remaining_after),
        "min_interval_seconds": args.min_interval_seconds,
        "max_requests_argument": args.max_requests,
        "max_retries_per_request": args.max_retries_per_request,
        "this_batch_endpoint_value_status_counts": dict(sorted(endpoint_status_counts.items())),
        "abort_reason": abort_reason,
        "query_plan_path": _repo_relative_path(plan_path),
        "run_manifest_path": _repo_relative_path(output / "run_manifest_v3.json"),
        "source_response_journals": [
            {"path": _repo_relative_path(path), "sha256": _sha256_file(path)} for path in journals
        ],
        "formal_database_written": False,
        "parent_dataset_modified": False,
        "model_training_performed": False,
        "cloud_upload_performed": False,
        "gemini_or_agy_called": False,
    }
    _write_json_exclusive(batch_path, receipt)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 1 if abort_reason else 0


if __name__ == "__main__":
    raise SystemExit(main())
