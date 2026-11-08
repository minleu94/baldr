from __future__ import annotations

"""Capture public TPEx ex-right/ex-dividend reference-price history for Arena research.

Annual responses are retained unchanged. A normalized factor candidate is
derived as official reference price / pre-event close. This is not a complete
corporate-action ledger: capital-reduction/resumption events are out of scope.
"""

import argparse
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any
from zipfile import ZIP_STORED, ZipFile

import requests


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = REPO_ROOT / "output/tpex_exright_history_2014_20261108_v1"
DEFAULT_STAGING_ROOT = REPO_ROOT / ".pytest-owned-temp/tpex_exright_staging"
SOURCE_PAGE = "https://www.tpex.org.tw/zh-tw/announce/market/ex/cal.html"
ENDPOINT = "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ"
USER_AGENT = "BaldrArenaResearch/1.0 (personal offline candidate data capture)"
QUERY_START = date(2014, 1, 1)
QUERY_END = date(2026, 11, 6)

REQUIRED_FIELDS = (
    "除權息日期",
    "代號",
    "名稱",
    "除權息前收盤價",
    "除權息參考價",
    "權/息",
)
NORMALIZED_FIELDS = (
    "event_date",
    "symbol",
    "name",
    "event_type",
    "pre_event_close",
    "official_reference_price",
    "adjustment_factor",
    "factor_status",
    "cash_dividend",
    "stock_dividend_per_thousand",
    "employee_stock_bonus_to_capital",
    "cash_capital_increase_shares",
    "cash_capital_increase_subscription_price",
    "public_underwriting_shares",
    "employee_subscription_shares",
    "existing_holder_subscription_shares",
    "pro_rata_subscription_per_thousand",
    "request_year",
    "source_row_index",
    "source_response_sha256",
    "source_capture_at_utc",
    "raw_fields_json",
)


class CaptureError(ValueError):
    """The official response or package contract is invalid."""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _canonical_hash(value: object) -> str:
    return _sha256_bytes(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def _parse_roc_date(value: object) -> str:
    text = str(value or "").strip()
    parts = text.split("/")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise CaptureError(f"invalid_tpex_roc_date:{text}")
    year = int(parts[0]) + 1911
    month = int(parts[1])
    day = int(parts[2])
    return date(year, month, day).isoformat()


def _decimal(value: object) -> Decimal | None:
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "--", "—", "N/A"}:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _field(fields: list[Any], row: list[Any], name: str) -> str:
    try:
        index = fields.index(name)
    except ValueError:
        return ""
    value = row[index]
    return "" if value is None else str(value).strip()


def _factor_row(fields: list[Any], row: list[Any], *, year: int, row_index: int, response_sha: str, captured_at: str) -> dict[str, str]:
    raw_fields = {str(name): ("" if row[index] is None else str(row[index])) for index, name in enumerate(fields)}
    event_date = _parse_roc_date(_field(fields, row, "除權息日期"))
    pre_close = _decimal(_field(fields, row, "除權息前收盤價"))
    reference = _decimal(_field(fields, row, "除權息參考價"))
    factor_text = ""
    factor_status = "available"
    if pre_close is None or reference is None or pre_close <= 0 or reference <= 0:
        factor_status = "missing_or_nonpositive_reference_price"
    else:
        with localcontext() as context:
            context.prec = 50
            factor_text = format(reference / pre_close, "f")

    def value_for(name: str) -> str:
        return _field(fields, row, name)

    return {
        "event_date": event_date,
        "symbol": value_for("代號"),
        "name": value_for("名稱"),
        "event_type": value_for("權/息"),
        "pre_event_close": "" if pre_close is None else format(pre_close, "f"),
        "official_reference_price": "" if reference is None else format(reference, "f"),
        "adjustment_factor": factor_text,
        "factor_status": factor_status,
        "cash_dividend": value_for("現金股利"),
        "stock_dividend_per_thousand": value_for("每仟股無償配股"),
        "employee_stock_bonus_to_capital": value_for("員工紅利轉增資"),
        "cash_capital_increase_shares": value_for("現金增資股數"),
        "cash_capital_increase_subscription_price": value_for("現金增資認購價"),
        "public_underwriting_shares": value_for("公開承銷股數"),
        "employee_subscription_shares": value_for("員工認購股數"),
        "existing_holder_subscription_shares": value_for("原股東認購股數"),
        "pro_rata_subscription_per_thousand": value_for("按持股比例仟股認購"),
        "request_year": str(year),
        "source_row_index": str(row_index),
        "source_response_sha256": response_sha,
        "source_capture_at_utc": captured_at,
        "raw_fields_json": json.dumps(raw_fields, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    }


def _query_year(session: requests.Session, year: int, end_date: date, interval: float) -> tuple[dict[str, Any], bytes, list[dict[str, str]]]:
    start = date(year, 1, 1)
    year_end = date(year, 12, 31)
    end = min(year_end, end_date)
    if start > end:
        raise CaptureError(f"year_outside_query_range:{year}")
    if interval > 0:
        time.sleep(interval)
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    params = {"startDate": start.strftime("%Y/%m/%d"), "endDate": end.strftime("%Y/%m/%d"), "response": "json"}
    response = session.post(ENDPOINT, data=params, timeout=(15, 45))
    body = response.content
    receipt: dict[str, Any] = {
        "request_year": year,
        "request_start_date": start.isoformat(),
        "request_end_date": end.isoformat(),
        "request_url": ENDPOINT,
        "request_parameters": params,
        "captured_at_utc": captured_at,
        "http_status": response.status_code,
        "content_type": response.headers.get("Content-Type", ""),
        "response_bytes": len(body),
        "response_sha256": _sha256_bytes(body),
        "status": "rejected",
    }
    if response.status_code != 200:
        receipt["reason"] = f"http_{response.status_code}"
        return receipt, body, []
    try:
        payload = response.json()
    except ValueError:
        receipt["reason"] = "response_not_json"
        return receipt, body, []
    receipt["payload_sha256"] = _canonical_hash(payload)
    receipt["source_date"] = payload.get("date")
    if str(payload.get("stat", "")).strip().lower() != "ok":
        receipt["reason"] = "source_status_not_ok"
        return receipt, body, []
    expected_date = start.strftime("%Y%m%d") + "~" + end.strftime("%Y%m%d")
    if str(payload.get("date") or "") != expected_date:
        receipt["reason"] = "returned_date_range_mismatch"
        return receipt, body, []
    tables = payload.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        receipt["reason"] = "table_shape_mismatch"
        return receipt, body, []
    table = tables[0]
    fields = table.get("fields")
    rows = table.get("data")
    if not isinstance(fields, list) or not isinstance(rows, list):
        receipt["reason"] = "fields_or_rows_missing"
        return receipt, body, []
    if len(fields) != len(set(map(str, fields))) or not set(REQUIRED_FIELDS).issubset(set(map(str, fields))):
        receipt["reason"] = "required_schema_fields_missing_or_duplicate"
        return receipt, body, []
    if any(not isinstance(row, list) or len(row) != len(fields) for row in rows):
        receipt["reason"] = "row_field_count_mismatch"
        return receipt, body, []
    total = int(table.get("totalCount") or 0)
    if total != len(rows):
        receipt["reason"] = f"total_count_mismatch:{total}:{len(rows)}"
        return receipt, body, []

    factor_rows: list[dict[str, str]] = []
    for index, row in enumerate(rows, start=1):
        item = _factor_row(fields, row, year=year, row_index=index, response_sha=receipt["response_sha256"], captured_at=captured_at)
        if not start.isoformat() <= item["event_date"] <= end.isoformat():
            receipt["reason"] = f"event_date_outside_requested_year:{item['event_date']}"
            return receipt, body, []
        if not item["symbol"]:
            receipt["reason"] = f"empty_security_code_at_row:{index}"
            return receipt, body, []
        factor_rows.append(item)

    receipt.update({
        "status": "success",
        "source_row_count": len(rows),
        "field_count": len(fields),
        "fields_sha256": _canonical_hash(fields),
        "factor_value_row_count": sum(row["factor_status"] == "available" for row in factor_rows),
        "factor_missing_row_count": sum(row["factor_status"] != "available" for row in factor_rows),
        "table_total_count": total,
        "reason": "",
    })
    return receipt, body, factor_rows


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _write_csv_gz(path: Path, rows: list[dict[str, str]]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="", compresslevel=1) as stream:
        writer = csv.DictWriter(stream, fieldnames=NORMALIZED_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _quality_report(manifest: dict[str, Any]) -> str:
    lines = [
        "# TPEx ex-right/ex-dividend historical candidate quality report",
        "",
        f"- Query span: {manifest['query_start_date']} through {manifest['query_end_date']}.",
        f"- Annual requests successful: {manifest['successful_year_count']}/{manifest['requested_year_count']}.",
        f"- Captured source rows: {manifest['source_row_count']:,}; rows with a positive reference-price factor: {manifest['factor_value_row_count']:,}; rows with an unusable factor: {manifest['factor_missing_row_count']:,}.",
        f"- Distinct code/date keys: {manifest['distinct_symbol_event_key_count']:,}; duplicate code/date keys retained without collapsing: {manifest['duplicate_symbol_event_key_count']:,}.",
        "- Factor formula: TPEx official ex-right/ex-dividend reference price divided by the table's pre-event close. Original quoted values and full raw rows are retained.",
        "- Scope is TPEx ex-right/ex-dividend calculation results. This does not cover capital reduction/resumption or prove complete coverage of every corporate-action type.",
        "- Missing response rows are not interpreted as no action; missing or nonpositive price values leave factor blank.",
        "- Candidate-only research data. No formal database write, model training, or cloud upload was performed.",
        "",
        "## Annual coverage",
        "",
        "| Year | Status | Rows | Factor rows | SHA-256 |",
        "|---:|---|---:|---:|---|",
    ]
    for receipt in manifest["annual_receipts"]:
        lines.append(
            f"| {receipt['request_year']} | {receipt['status']} | {receipt.get('source_row_count', 0):,} | {receipt.get('factor_value_row_count', 0):,} | `{receipt['response_sha256']}` |"
        )
    lines.append("")
    return "\n".join(lines)


def _readme(manifest: dict[str, Any]) -> str:
    status = "complete" if manifest["capture_status"] == "complete" else "partial"
    return "\n".join((
        "# TPEx corporate-action candidates for Arena research",
        "",
        f"Capture status: **{status}**. Requested span: {manifest['query_start_date']}–{manifest['query_end_date']}.",
        "",
        "## Contents",
        "",
        "- `tpex_exright_factor_candidates.csv.gz`: standardized rows, source dates, code, event class, official prior close, official reference price, derived factor and raw source fields.",
        "- `annual_query_receipts.json`: request parameters, capture timestamps, response hashes, row counts and validation status for each year.",
        "- `raw/tpex_exright_result_YEAR.json`: exact JSON response bytes for each annual query, including any HTTP error body.",
        "- `manifest.json` and `quality_report.md`: package hashes, coverage and limitations.",
        "",
        "The factor is computed as official reference price / official pre-event close. The raw quoted values remain available for re-computation. This package only covers the TPEx ex-right/ex-dividend calculation report; it does not include capital reduction/resumption events or other corporate-action types.",
        "",
        "Join candidate factors to prices by exact code string and effective event date. Do not treat absent rows as confirmed no-action intervals. No model was trained or uploaded.",
        "",
    ))


def capture(output_dir: Path, staging_root: Path, *, interval_seconds: float = 1.25) -> dict[str, Any]:
    output_dir = output_dir if output_dir.is_absolute() else REPO_ROOT / output_dir
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(REPO_ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise CaptureError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise CaptureError("output_exists_create_only")

    staging_root.mkdir(parents=True, exist_ok=True)
    staging_dir = Path(tempfile.mkdtemp(prefix="tpex-exright-", dir=staging_root))
    raw_dir = staging_dir / "raw"
    raw_dir.mkdir()
    receipts: list[dict[str, Any]] = []
    normalized_rows: list[dict[str, str]] = []
    start_year = QUERY_START.year
    end_year = QUERY_END.year

    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Referer": SOURCE_PAGE})
    try:
        for year in range(start_year, end_year + 1):
            try:
                receipt, response_body, rows = _query_year(session, year, QUERY_END, interval_seconds)
            except requests.RequestException as exc:
                receipt = {
                    "request_year": year,
                    "request_start_date": date(year, 1, 1).isoformat(),
                    "request_end_date": min(date(year, 12, 31), QUERY_END).isoformat(),
                    "request_url": ENDPOINT,
                    "captured_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "status": "failed",
                    "reason": f"{type(exc).__name__}:{exc}",
                }
                response_body = b""
                rows = []
            raw_path = raw_dir / f"tpex_exright_result_{year}.json"
            raw_path.write_bytes(response_body)
            receipt["raw_response_file"] = f"raw/{raw_path.name}"
            receipt["raw_response_size_bytes"] = raw_path.stat().st_size
            receipt["raw_response_file_sha256"] = _sha256_file(raw_path)
            receipts.append(receipt)
            normalized_rows.extend(rows)
            print(f"tpex_exright_year={year}:status={receipt['status']}:rows={receipt.get('source_row_count', 0)}", flush=True)

        keyed: dict[tuple[str, str], int] = {}
        for row in normalized_rows:
            key = (row["event_date"], row["symbol"])
            keyed[key] = keyed.get(key, 0) + 1
        duplicates = {key: count for key, count in keyed.items() if count > 1}
        successful_year_count = sum(receipt.get("status") == "success" for receipt in receipts)
        complete = successful_year_count == len(receipts) == (end_year - start_year + 1)
        normalized_path = staging_dir / "tpex_exright_factor_candidates.csv.gz"
        _write_csv_gz(normalized_path, normalized_rows)
        (staging_dir / "annual_query_receipts.json").write_text(
            json.dumps(receipts, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        artifact_paths = [normalized_path, staging_dir / "annual_query_receipts.json"]
        artifact_manifest = {
            path.name: {"size_bytes": path.stat().st_size, "sha256": _sha256_file(path)}
            for path in artifact_paths
        }
        raw_manifest = [
            {
                "path": receipt["raw_response_file"],
                "size_bytes": receipt["raw_response_size_bytes"],
                "sha256": receipt["raw_response_file_sha256"],
            }
            for receipt in receipts
        ]
        manifest = {
            "schema_version": "baldr.tpex_exright_history_candidate.v1",
            "capture_status": "complete" if complete else "partial",
            "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source_page": SOURCE_PAGE,
            "request_endpoint": ENDPOINT,
            "source_description": "TPEx official ex-right/ex-dividend calculation result table",
            "query_start_date": QUERY_START.isoformat(),
            "query_end_date": QUERY_END.isoformat(),
            "requested_year_count": len(receipts),
            "successful_year_count": successful_year_count,
            "source_row_count": len(normalized_rows),
            "factor_value_row_count": sum(row["factor_status"] == "available" for row in normalized_rows),
            "factor_missing_row_count": sum(row["factor_status"] != "available" for row in normalized_rows),
            "distinct_symbol_event_key_count": len(keyed),
            "duplicate_symbol_event_key_count": len(duplicates),
            "duplicate_symbol_event_keys": [
                {"event_date": key[0], "symbol": key[1], "row_count": count}
                for key, count in sorted(duplicates.items())
            ],
            "factor_formula": "official_reference_price / pre_event_close",
            "formula_precision": "Decimal division at precision 50; original quotes retained",
            "annual_receipts": receipts,
            "artifacts": artifact_manifest,
            "raw_files": raw_manifest,
            "qualification": {
                "candidate_only": True,
                "scope": "TPEx ex-right/ex-dividend calculation results only",
                "capital_reduction_resumption_coverage": False,
                "all_corporate_action_types_covered": False,
                "historical_tradable_universe_qualification": False,
                "formal_database_writes": False,
                "model_training_performed": False,
                "cloud_upload_performed": False,
                "missing_row_semantics": "unknown coverage, not confirmed no-action",
            },
        }
        _write_json(staging_dir / "manifest.json", manifest)
        (staging_dir / "quality_report.md").write_text(_quality_report(manifest), encoding="utf-8", newline="\n")
        (staging_dir / "README_COLAB_INPUTS.md").write_text(_readme(manifest), encoding="utf-8", newline="\n")

        archive_path = staging_dir / "tpex_exright_history_candidates.zip"
        with ZipFile(archive_path, "w", compression=ZIP_STORED) as archive:
            for path in (normalized_path, staging_dir / "annual_query_receipts.json", staging_dir / "manifest.json", staging_dir / "quality_report.md", staging_dir / "README_COLAB_INPUTS.md"):
                archive.write(path, arcname=path.name)
            for raw_path in sorted(raw_dir.glob("*.json")):
                archive.write(raw_path, arcname="raw/" + raw_path.name)
        with ZipFile(archive_path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                raise CaptureError(f"zip_crc_error:{corrupt}")
            member_count = len(archive.namelist())
        archive_sha256 = _sha256_file(archive_path)
        (staging_dir / "tpex_exright_history_candidates.zip.sha256").write_text(
            f"{archive_sha256}  {archive_path.name}\n", encoding="ascii", newline="\n"
        )
        report = {
            "status": "complete" if complete else "partial",
            "archive_sha256": archive_sha256,
            "archive_size_bytes": archive_path.stat().st_size,
            "archive_member_count": member_count,
            "successful_year_count": successful_year_count,
            "requested_year_count": len(receipts),
            "source_row_count": len(normalized_rows),
            "factor_value_row_count": manifest["factor_value_row_count"],
            "factor_missing_row_count": manifest["factor_missing_row_count"],
            "duplicate_symbol_event_key_count": len(duplicates),
            "destination": str(output_dir),
        }
        _write_json(staging_dir / "capture_report.json", report)
        output_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(staging_dir, output_dir)
        return report
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture TPEx historical ex-right/ex-dividend reference-price candidates")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    parser.add_argument("--interval-seconds", type=float, default=1.25)
    args = parser.parse_args()
    try:
        result = capture(args.output, args.staging_root, interval_seconds=args.interval_seconds)
    except (CaptureError, OSError, csv.Error, requests.RequestException) as exc:
        print(json.dumps({"status": "rejected", "reason": str(exc)}, ensure_ascii=False, sort_keys=True), flush=True)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True), flush=True)
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
