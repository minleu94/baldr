from __future__ import annotations

"""擷取 TPEx 官方減資恢復交易參考價，供離線競技場研究候選使用。"""

import argparse
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any
from zipfile import ZIP_STORED, ZipFile

import requests


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "output/tpex_capital_reduction_history_2014_20261108_v3"
DEFAULT_STAGING_ROOT = ROOT / "output/.staging/tpex_capital_reduction"
SOURCE_PAGE = "https://www.tpex.org.tw/zh-tw/announce/market/reduction/reference.html"
ENDPOINT = "https://www.tpex.org.tw/www/zh-tw/bulletin/revivt"
USER_AGENT = "BaldrArenaResearch/1.0 (personal offline candidate data capture)"
QUERY_START = date(2014, 1, 1)
QUERY_END = date(2026, 11, 6)
REQUIRED_FIELDS = (
    "恢復買賣日期",
    "股票代號",
    "名稱",
    "最後交易日之收盤價格",
    "減資恢復買賣開始日參考價格",
    "減資原因",
    "詳細資料",
)
NORMALIZED_FIELDS = (
    "effective_date",
    "symbol",
    "name",
    "event_type",
    "reduction_reason",
    "last_trade_close",
    "official_resumption_reference_price",
    "adjustment_factor",
    "factor_status",
    "detail_html",
    "request_year",
    "source_row_index",
    "source_response_sha256",
    "source_capture_at_utc",
    "raw_fields_json",
)


class CaptureError(ValueError):
    """官方回應或候選資料包不符合預期。"""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _decimal(value: object) -> Decimal | None:
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "--", "—", "N/A"}:
        return None
    try:
        parsed = Decimal(text)
        return parsed if parsed.is_finite() else None
    except InvalidOperation:
        return None


def _parse_roc_compact_date(value: object) -> str:
    text = str(value or "").strip()
    if not text.isdigit() or len(text) not in {7, 8}:
        raise CaptureError(f"invalid_tpex_compact_roc_date:{text}")
    year_text, month_text, day_text = text[:-4], text[-4:-2], text[-2:]
    year_number = int(year_text)
    year = year_number if year_number >= 1912 else year_number + 1911
    return date(year, int(month_text), int(day_text)).isoformat()


def _field(fields: list[Any], row: list[Any], name: str) -> str:
    try:
        value = row[fields.index(name)]
    except ValueError:
        return ""
    return "" if value is None else str(value).strip()


def _factor_row(
    fields: list[Any], row: list[Any], *, year: int, row_index: int,
    response_sha: str, captured_at: str,
) -> dict[str, str]:
    raw_fields = {
        str(name): ("" if row[index] is None else str(row[index]))
        for index, name in enumerate(fields)
    }
    event_date = _parse_roc_compact_date(_field(fields, row, "恢復買賣日期"))
    symbol = _field(fields, row, "股票代號")
    if not symbol:
        raise CaptureError(f"missing_symbol:{year}:{row_index}")
    pre_close = _decimal(_field(fields, row, "最後交易日之收盤價格"))
    reference = _decimal(_field(fields, row, "減資恢復買賣開始日參考價格"))
    factor = ""
    status = "available"
    if pre_close is None or reference is None or pre_close <= 0 or reference <= 0:
        status = "missing_or_nonpositive_reference_price"
    else:
        with localcontext() as context:
            context.prec = 50
            factor = format(reference / pre_close, "f")
    return {
        "effective_date": event_date,
        "symbol": symbol,
        "name": _field(fields, row, "名稱"),
        "event_type": "capital_reduction_resume_result",
        "reduction_reason": _field(fields, row, "減資原因"),
        "last_trade_close": "" if pre_close is None else format(pre_close, "f"),
        "official_resumption_reference_price": "" if reference is None else format(reference, "f"),
        "adjustment_factor": factor,
        "factor_status": status,
        "detail_html": _field(fields, row, "詳細資料"),
        "request_year": str(year),
        "source_row_index": str(row_index),
        "source_response_sha256": response_sha,
        "source_capture_at_utc": captured_at,
        "raw_fields_json": json.dumps(raw_fields, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    }


def _request_year(session: requests.Session, year: int) -> tuple[bytes, dict[str, Any], list[dict[str, str]]]:
    start = date(year, 1, 1)
    end = min(date(year, 12, 31), QUERY_END)
    params = {
        "startDate": start.strftime("%Y/%m/%d"),
        "endDate": end.strftime("%Y/%m/%d"),
        "response": "json",
    }
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        response = session.post(ENDPOINT, data=params, timeout=(15, 45))
        body = response.content
    except requests.RequestException:
        response = None
        body = b""
    response_sha = _sha256_bytes(body)
    receipt: dict[str, Any] = {
        "request_year": year,
        "request_start_date": start.isoformat(),
        "request_end_date": end.isoformat(),
        "request_url": ENDPOINT,
        "request_parameters": params,
        "captured_at_utc": captured_at,
        "http_status": response.status_code if response is not None else None,
        "content_type": response.headers.get("Content-Type", "") if response is not None else "",
        "response_bytes": len(body),
        "response_sha256": response_sha,
        "status": "failed",
        "reason": "",
        "source_row_count": 0,
        "factor_value_row_count": 0,
        "factor_missing_row_count": 0,
    }
    if response is None:
        receipt["reason"] = "request_exception"
        return body, receipt, []
    if response.status_code != 200:
        receipt["reason"] = f"http_status_{response.status_code}"
        return body, receipt, []
    try:
        payload = json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        receipt["reason"] = f"invalid_json:{type(exc).__name__}"
        return body, receipt, []
    if not isinstance(payload, dict):
        receipt["reason"] = f"invalid_json_root_type:{type(payload).__name__}"
        return body, receipt, []
    receipt["payload_sha256"] = _sha256_bytes(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    receipt["source_date"] = str(payload.get("date") or "")
    expected_source_date = f"{start:%Y%m%d}~{end:%Y%m%d}"
    if receipt["source_date"] != expected_source_date:
        receipt["reason"] = f"source_date_mismatch:{receipt['source_date']}:{expected_source_date}"
        return body, receipt, []
    if payload.get("stat") != "ok":
        receipt["reason"] = f"source_stat:{payload.get('stat')}"
        return body, receipt, []
    tables = payload.get("tables")
    if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
        receipt["reason"] = "unexpected_table_count"
        return body, receipt, []
    table = tables[0]
    fields = table.get("fields")
    data = table.get("data")
    if (
        not isinstance(fields, list)
        or not all(isinstance(field, str) for field in fields)
        or len(fields) != len(set(fields))
    ):
        receipt["reason"] = "invalid_or_duplicate_fields"
        return body, receipt, []
    missing_fields = [name for name in REQUIRED_FIELDS if name not in fields]
    if missing_fields:
        receipt["reason"] = "missing_required_fields:" + ",".join(missing_fields)
        return body, receipt, []
    if not isinstance(data, list) or not all(isinstance(row, list) and len(row) == len(fields) for row in data):
        receipt["reason"] = "invalid_table_rows"
        return body, receipt, []
    total_count = table.get("totalCount")
    if not isinstance(total_count, int) or total_count != len(data):
        receipt["reason"] = f"table_total_count_mismatch:{total_count}:{len(data)}"
        return body, receipt, []
    parsed: list[dict[str, str]] = []
    try:
        for index, row in enumerate(data):
            normalized = _factor_row(
                fields, row, year=year, row_index=index + 1,
                response_sha=response_sha, captured_at=captured_at,
            )
            event_day = date.fromisoformat(normalized["effective_date"])
            if not start <= event_day <= end:
                raise CaptureError(f"event_date_outside_query:{normalized['effective_date']}")
            parsed.append(normalized)
    except (CaptureError, ValueError) as exc:
        receipt["reason"] = str(exc)
        return body, receipt, []
    receipt.update({
        "status": "success",
        "source_row_count": len(parsed),
        "factor_value_row_count": sum(row["factor_status"] == "available" for row in parsed),
        "factor_missing_row_count": sum(row["factor_status"] != "available" for row in parsed),
        "table_total_count": total_count,
        "field_count": len(fields),
        "fields_sha256": _sha256_bytes(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode("utf-8")),
    })
    return body, receipt, parsed


def _write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _write_csv_gz(path: Path, rows: list[dict[str, str]]) -> None:
    with gzip.open(path, "wt", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=NORMALIZED_FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def capture(output_dir: Path, staging_root: Path, interval_seconds: float) -> dict[str, Any]:
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise CaptureError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise CaptureError("output_exists_create_only")
    staging_root = staging_root if staging_root.is_absolute() else ROOT / staging_root
    staging_root = Path(os.path.abspath(os.fspath(staging_root)))
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    staging_root.mkdir(parents=True, exist_ok=True)
    if staging_root.resolve().drive != output_dir.parent.resolve().drive:
        raise CaptureError("staging_and_destination_must_share_volume_for_atomic_publish")
    staging_dir = Path(tempfile.mkdtemp(prefix="tpex-reduction-", dir=staging_root))
    raw_dir = staging_dir / "raw"
    raw_dir.mkdir()
    receipts: list[dict[str, Any]] = []
    rows: list[dict[str, str]] = []
    start_year = QUERY_START.year
    end_year = QUERY_END.year
    with requests.Session() as session:
        session.headers.update({"User-Agent": USER_AGENT, "Referer": SOURCE_PAGE})
        for year in range(start_year, end_year + 1):
            body, receipt, year_rows = _request_year(session, year)
            raw_path = raw_dir / f"tpex_capital_reduction_result_{year}.json"
            raw_path.write_bytes(body)
            receipt["raw_response_file"] = f"raw/{raw_path.name}"
            receipt["raw_response_size_bytes"] = len(body)
            receipt["raw_response_file_sha256"] = _sha256_file(raw_path)
            rows.extend(year_rows)
            receipts.append(receipt)
            print(f"tpex_capital_reduction_year={year}:status={receipt['status']}:rows={receipt['source_row_count']}", flush=True)
            if year < end_year and interval_seconds > 0:
                time.sleep(interval_seconds)
    key_counts: dict[tuple[str, str], int] = {}
    for row in rows:
        key = (row["symbol"], row["effective_date"])
        key_counts[key] = key_counts.get(key, 0) + 1
    duplicates = sum(count - 1 for count in key_counts.values() if count > 1)
    successful = sum(row["status"] == "success" for row in receipts)
    factor_values = sum(row["factor_status"] == "available" for row in rows)
    factor_missing = len(rows) - factor_values
    status = "complete" if successful == len(receipts) and factor_missing == 0 and duplicates == 0 else "partial"
    normalized_path = staging_dir / "tpex_capital_reduction_factor_candidates.csv.gz"
    _write_csv_gz(normalized_path, rows)
    (staging_dir / "annual_query_receipts.json").write_text(json.dumps(receipts, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    raw_files = [
        {"path": "raw/" + path.name, "size_bytes": path.stat().st_size, "sha256": _sha256_file(path)}
        for path in sorted(raw_dir.glob("*.json"))
    ]
    manifest = {
        "schema_version": "baldr.tpex_capital_reduction_history_candidate.v1",
        "status": status,
        "source_description": "TPEx official capital-reduction resumption reference-price table",
        "source_page": SOURCE_PAGE,
        "request_endpoint": ENDPOINT,
        "query_start_date": QUERY_START.isoformat(),
        "query_end_date": QUERY_END.isoformat(),
        "requested_year_count": len(receipts),
        "successful_year_count": successful,
        "source_row_count": len(rows),
        "factor_value_row_count": factor_values,
        "factor_missing_row_count": factor_missing,
        "distinct_symbol_event_key_count": len(key_counts),
        "duplicate_symbol_event_key_count": duplicates,
        "factor_formula": "official_resumption_reference_price / last_trade_close",
        "formula_precision": "Decimal division at precision 50; original quotes and detail HTML retained",
        "raw_files": raw_files,
        "annual_receipts": receipts,
        "qualification": {
            "candidate_only": True,
            "formal_database_writes": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "historical_tradable_universe_qualification": False,
            "scope": "TPEx capital-reduction resumption reference prices only",
            "missing_row_semantics": "not proof of no capital reduction outside this source query scope",
        },
        "artifacts": {
            normalized_path.name: {"size_bytes": normalized_path.stat().st_size, "sha256": _sha256_file(normalized_path)},
        },
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    _write_json(staging_dir / "manifest.json", manifest)
    report_lines = [
        "# TPEx 減資恢復交易參考價歷史候選資料品質報告",
        "",
        f"- Query span: {QUERY_START.isoformat()} through {QUERY_END.isoformat()}.",
        f"- Annual requests successful: {successful}/{len(receipts)}.",
        f"- Captured source rows: {len(rows):,}; usable positive reference-price factors: {factor_values:,}; unusable factor rows: {factor_missing:,}.",
        f"- Distinct code/date keys: {len(key_counts):,}; duplicate code/date keys retained: {duplicates:,}.",
        "- Factor formula: official resumption reference price divided by the last-trade close before suspension. Original quotes and source detail are retained.",
        "- Scope is TPEx capital-reduction resumption only; ex-right/ex-dividend calculations are kept in the separate TPEx package.",
        "- Candidate-only research data. No formal database write, model training, or cloud upload was performed.",
        "",
        "| Year | Status | Rows | Factor rows | SHA-256 |",
        "|---:|---|---:|---:|---|",
    ]
    report_lines.extend(
        f"| {item['request_year']} | {item['status']} | {item['source_row_count']:,} | {item['factor_value_row_count']:,} | `{item['response_sha256']}` |"
        for item in receipts
    )
    (staging_dir / "quality_report.md").write_text("\n".join(report_lines) + "\n", encoding="utf-8", newline="\n")
    (staging_dir / "README_COLAB_INPUTS.md").write_text(
        "# Baldr TPEx 減資歷史候選資料\n\n"
        "`tpex_capital_reduction_factor_candidates.csv.gz` 提供官方減資恢復交易日期、代碼、減資前收盤價、官方恢復交易參考價、參考價因子及原始明細。因子為恢復交易參考價除以最後交易日收盤價。\n\n"
        "本包只涵蓋 TPEx 減資恢復交易參考價。除權息結果另見獨立 TPEx 包；缺少列不能當成沒有公司行動。資料只作候選離線研究用途。\n",
        encoding="utf-8", newline="\n",
    )
    archive_path = staging_dir / "tpex_capital_reduction_history_candidates.zip"
    with ZipFile(archive_path, "w", ZIP_STORED) as archive:
        for path in sorted(staging_dir.glob("*")):
            if path.is_file() and path.name != archive_path.name and not path.name.endswith(".sha256"):
                archive.write(path, arcname=path.name)
        for path in sorted(raw_dir.glob("*.json")):
            archive.write(path, arcname="raw/" + path.name)
    archive_sha = _sha256_file(archive_path)
    (staging_dir / (archive_path.name + ".sha256")).write_text(f"{archive_sha}  {archive_path.name}\n", encoding="ascii", newline="\n")
    with ZipFile(archive_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise CaptureError(f"zip_crc_failure:{bad_member}")
        archive_member_count = len(archive.namelist())
    (staging_dir / "capture_report.json").write_text(
        json.dumps({
            "status": status,
            "destination": str(output_dir),
            "requested_year_count": len(receipts),
            "successful_year_count": successful,
            "source_row_count": len(rows),
            "factor_value_row_count": factor_values,
            "factor_missing_row_count": factor_missing,
            "duplicate_symbol_event_key_count": duplicates,
            "archive_size_bytes": archive_path.stat().st_size,
            "archive_member_count": archive_member_count,
            "archive_sha256": archive_sha,
        }, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8", newline="\n",
    )
    try:
        staging_dir.rename(output_dir)
    except FileExistsError as exc:
        raise CaptureError("output_exists_create_only") from exc
    print(json.dumps(json.loads((output_dir / "capture_report.json").read_text(encoding="utf-8")), ensure_ascii=False, sort_keys=True), flush=True)
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    parser.add_argument("--interval-seconds", type=float, default=1.25)
    args = parser.parse_args()
    try:
        result = capture(args.output, args.staging_root, args.interval_seconds)
    except Exception as exc:
        print(f"capture_failed:{type(exc).__name__}:{exc}", flush=True)
        return 1
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
