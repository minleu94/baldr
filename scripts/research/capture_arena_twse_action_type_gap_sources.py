"""Capture official TWSE par-value and ETF split reference-price candidates.

The package preserves the raw public responses. Derived price-scale ratios are
explicit candidates only; the builder does not alter any Arena feature or label.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import time
from typing import Any, Sequence
from zipfile import ZIP_STORED, ZipFile

import requests


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT_DIR = PROJECT_ROOT / "output/arena_twse_action_type_gap_sources_2014_20261108_v2"
QUERY_START = date(2014, 1, 1)
QUERY_END = date(2026, 11, 8)
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_TOTAL_RESPONSE_BYTES = 32 * 1024 * 1024
USER_AGENT = "BaldrArenaResearch/1.0 (personal offline candidate data capture)"
NORMALIZED_MEMBER = "twse_action_type_reference_candidates.csv.gz"
NORMALIZED_FIELDS = [
    "source_id",
    "event_type",
    "source_action_label",
    "event_date",
    "symbol",
    "issuer_name_as_reported",
    "pre_event_close",
    "official_resumption_reference_price",
    "price_scale_ratio_candidate",
    "factor_candidate_status",
    "source_detail_key",
    "source_row_index",
    "source_capture_at_utc",
    "source_response_sha256",
    "source_record_sha256",
    "raw_fields_json",
]
SOURCE_SPECS = [
    {
        "source_id": "twse.TWTB8U.par_value_change_resumption_reference",
        "endpoint": "https://www.twse.com.tw/rwd/zh/change/TWTB8U",
        "page": "https://www.twse.com.tw/zh/announcement/change/twtb8u.html",
        "event_type": "common_stock_par_value_change",
        "fields": [
            "恢復買賣日期",
            "股票代號",
            "名稱",
            "停止買賣前收盤價格",
            "恢復買賣參考價",
            "漲停價格",
            "跌停價格",
            "開盤競價基準",
            "詳細資料",
        ],
    },
    {
        "source_id": "twse.TWTCAU.etf_split_resumption_reference",
        "endpoint": "https://www.twse.com.tw/rwd/zh/split/TWTCAU",
        "page": "https://www.twse.com.tw/zh/announcement/split/twtcau.html",
        "event_type": "etf_split_or_reverse_split",
        "fields": [
            "恢復買賣日期",
            "ETF代號",
            "名稱",
            "分割(反分割)",
            "停止買賣前收盤價格",
            "恢復買賣參考價",
            "漲停價格",
            "跌停價格",
            "開盤競價基準",
        ],
    },
]


class CaptureError(ValueError):
    """The official response or candidate package violates its capture contract."""


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _decimal(value: object) -> Decimal | None:
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "--", "—", "N/A"}:
        return None
    try:
        parsed = Decimal(text)
    except InvalidOperation:
        return None
    return parsed if parsed.is_finite() else None


def _parse_roc_date(value: object) -> date:
    text = str(value or "").strip().replace("年", "/").replace("月", "/").replace("日", "")
    parts = text.split("/")
    if len(parts) != 3:
        raise CaptureError(f"unsupported TWSE ROC date: {value!r}")
    year, month, day = (int(part) for part in parts)
    return date(year + 1911, month, day)


def _fetch_source(session: requests.Session, spec: dict[str, Any], interval_seconds: float) -> tuple[dict[str, Any], bytes, list[dict[str, str]]]:
    if interval_seconds > 0:
        time.sleep(interval_seconds)
    captured_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    params = {
        "startDate": QUERY_START.strftime("%Y%m%d"),
        "endDate": QUERY_END.strftime("%Y%m%d"),
        "response": "json",
    }
    response = session.get(
        spec["endpoint"],
        params=params,
        headers={
            "Accept": "application/json,text/plain,*/*",
            "Referer": spec["page"],
        },
        timeout=(15, 45),
    )
    body = response.content
    receipt: dict[str, Any] = {
        "source_id": spec["source_id"],
        "endpoint": spec["endpoint"],
        "source_page": spec["page"],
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
    if len(body) > MAX_RESPONSE_BYTES:
        receipt["reason"] = "response_exceeds_per_source_byte_cap"
        return receipt, body, []
    try:
        payload = response.json()
    except ValueError:
        receipt["reason"] = "response_not_json"
        return receipt, body, []
    if payload.get("stat", "").strip().upper() != "OK":
        receipt["reason"] = "official_status_not_ok"
        receipt["official_status"] = payload.get("stat")
        return receipt, body, []
    fields = payload.get("fields")
    rows = payload.get("data")
    if fields != spec["fields"] or not isinstance(rows, list):
        receipt["reason"] = "official_schema_mismatch"
        receipt["actual_fields"] = fields
        return receipt, body, []

    normalized: list[dict[str, str]] = []
    event_keys: set[tuple[str, str]] = set()
    for row_index, values in enumerate(rows):
        if not isinstance(values, list) or len(values) != len(fields):
            raise CaptureError(f"invalid row shape from {spec['source_id']} at index {row_index}")
        raw = {str(key): str(value or "").strip() for key, value in zip(fields, values, strict=True)}
        event_date = _parse_roc_date(raw[fields[0]]).isoformat()
        symbol = raw[fields[1]].strip()
        if not symbol:
            raise CaptureError(f"missing code from {spec['source_id']} at index {row_index}")
        key = (symbol, event_date)
        if key in event_keys:
            raise CaptureError(f"duplicate code/date in {spec['source_id']}: {key}")
        event_keys.add(key)

        pre_close = _decimal(raw["停止買賣前收盤價格"])
        reference = _decimal(raw["恢復買賣參考價"])
        ratio = ""
        factor_status = "reference_price_missing"
        if pre_close is not None and reference is not None and pre_close > 0:
            with localcontext() as context:
                context.prec = 50
                ratio = format(reference / pre_close, "f")
            factor_status = "reference_price_ratio_candidate_only_exact_share_ratio_not_in_endpoint"

        record = {
            "source_id": spec["source_id"],
            "event_type": spec["event_type"],
            "source_action_label": raw.get("分割(反分割)", ""),
            "event_date": event_date,
            "symbol": symbol,
            "issuer_name_as_reported": raw.get("名稱", ""),
            "pre_event_close": "" if pre_close is None else format(pre_close, "f"),
            "official_resumption_reference_price": "" if reference is None else format(reference, "f"),
            "price_scale_ratio_candidate": ratio,
            "factor_candidate_status": factor_status,
            "source_detail_key": raw.get("詳細資料", ""),
            "source_row_index": str(row_index),
            "source_capture_at_utc": captured_at,
            "source_response_sha256": _sha256_bytes(body),
            "source_record_sha256": _sha256_bytes(
                json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ),
            "raw_fields_json": json.dumps(raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        }
        if "分割(反分割)" in raw:
            action_label = raw["分割(反分割)"].strip()
            if action_label == "分割":
                record["event_type"] = "etf_split"
            elif action_label == "反分割":
                record["event_type"] = "etf_reverse_split"
            else:
                record["event_type"] = "etf_action_unclassified"
        normalized.append(record)

    receipt.update(
        {
            "status": "captured",
            "official_status": payload.get("stat"),
            "row_count": len(rows),
            "unique_symbol_event_date_count": len(event_keys),
            "field_names": fields,
            "min_event_date": min((row["event_date"] for row in normalized), default=None),
            "max_event_date": max((row["event_date"] for row in normalized), default=None),
            "total_count": payload.get("totalCount"),
        }
    )
    return receipt, body, normalized


def capture(output_dir: Path, interval_seconds: float) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError("output_exists_create_only")
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT})
    all_rows: list[dict[str, str]] = []
    receipts: list[dict[str, Any]] = []
    raw_payloads: dict[str, bytes] = {}
    for spec in SOURCE_SPECS:
        receipt, body, rows = _fetch_source(session, spec, interval_seconds)
        receipts.append(receipt)
        raw_payloads[spec["source_id"]] = body
        if receipt["status"] != "captured":
            raise CaptureError(f"official source capture failed: {spec['source_id']}:{receipt.get('reason')}")
        all_rows.extend(rows)
    total_bytes = sum(len(body) for body in raw_payloads.values())
    if total_bytes > MAX_TOTAL_RESPONSE_BYTES:
        raise CaptureError("captured source responses exceed total byte cap")
    output_dir.mkdir(parents=True, exist_ok=False)

    normalized_path = output_dir / NORMALIZED_MEMBER
    raw_file = normalized_path.open("xb")
    compressed = gzip.GzipFile(fileobj=raw_file, mode="wb", mtime=0)
    text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
    try:
        writer = csv.DictWriter(text, fieldnames=NORMALIZED_FIELDS, lineterminator="\n", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(all_rows)
    finally:
        text.close()
        compressed.close()
        raw_file.close()

    manifest = {
        "schema_version": "baldr.arena.twse_action_type_reference_candidates.v2",
        "status": "captured_candidate_sources",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "query_window": {"start": QUERY_START.isoformat(), "end": QUERY_END.isoformat()},
        "sources": receipts,
        "counts": {
            "source_count": len(receipts),
            "raw_record_count": len(all_rows),
            "unclassified_etf_action_type_count": sum(row["event_type"] == "etf_action_unclassified" for row in all_rows),
            "event_type_counts": {
                event_type: sum(row["event_type"] == event_type for row in all_rows)
                for event_type in sorted({row["event_type"] for row in all_rows})
            },
        },
        "artifact": {
            "member": NORMALIZED_MEMBER,
            "row_count": len(all_rows),
            "sha256": _sha256_file(normalized_path),
            "columns": NORMALIZED_FIELDS,
        },
        "limitations": [
            "TWTB8U and TWTCAU cover TWSE common-stock par-value changes and TWSE-listed ETF splits/reverse splits respectively; they do not cover TPEx events.",
            "The structured endpoints provide official previous close and resumption reference price but not exact share-conversion ratios; price_scale_ratio_candidate is not approved as a final action factor.",
            "This capture does not modify the Arena feature matrix, labels, or formal database.",
        ],
    }
    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    quality_path = output_dir / "quality_report.md"
    quality_path.write_text(
        "# TWSE 分割／面額變更來源候選 v2\n\n"
        f"- 查詢區間：{QUERY_START.isoformat()} 至 {QUERY_END.isoformat()}。\n"
        f"- 官方原始列：{len(all_rows):,} 列；事件類型：{json.dumps(manifest['counts']['event_type_counts'], ensure_ascii=False)}。\n"
        f"- ETF 事件類型未標示：{manifest['counts']['unclassified_etf_action_type_count']:,} 列，保留為 unclassified。\n"
        "- 原始 JSON 回應與 HTTP／欄位／列數／SHA 收據封存在 ZIP。\n"
        "- 比值欄只由官方恢復參考價／停止交易前收盤價推導，仍是候選；未用於標籤或特徵。\n"
        "- 未修改主資料、未寫正式 DB、未訓練或上傳。\n",
        encoding="utf-8",
        newline="\n",
    )
    archive_path = output_dir / "twse_action_type_reference_candidates_v2.zip"
    with ZipFile(archive_path, "w", compression=ZIP_STORED, allowZip64=True) as package:
        package.write(normalized_path, arcname=NORMALIZED_MEMBER)
        package.writestr("manifest.json", manifest_path.read_bytes(), compress_type=ZIP_STORED)
        package.writestr("quality_report.md", quality_path.read_bytes(), compress_type=ZIP_STORED)
        for receipt, spec in zip(receipts, SOURCE_SPECS, strict=True):
            suffix = "TWTB8U" if "TWTB8U" in spec["source_id"] else "TWTCAU"
            package.writestr(f"raw/{suffix}_20140101_20261108.json", raw_payloads[spec["source_id"]], compress_type=ZIP_STORED)
            package.writestr(f"source_receipts/{suffix}.json", json.dumps(receipt, ensure_ascii=False, indent=2).encode("utf-8"), compress_type=ZIP_STORED)
    with ZipFile(archive_path, "r") as package:
        bad_member = package.testzip()
        if bad_member:
            raise CaptureError(f"output_zip_crc_failure:{bad_member}")
        if _sha256_file(normalized_path) != manifest["artifact"]["sha256"]:
            raise CaptureError("normalized_artifact_hash_mismatch")
        if _sha256_bytes(package.read(NORMALIZED_MEMBER)) != manifest["artifact"]["sha256"]:
            raise CaptureError("packaged_normalized_artifact_hash_mismatch")
        for receipt, spec in zip(receipts, SOURCE_SPECS, strict=True):
            suffix = "TWTB8U" if "TWTB8U" in spec["source_id"] else "TWTCAU"
            raw_member = f"raw/{suffix}_20140101_20261108.json"
            if _sha256_bytes(package.read(raw_member)) != receipt["response_sha256"]:
                raise CaptureError(f"raw_response_hash_mismatch:{suffix}")
    result = {
        "status": "passed",
        "package_path": str(archive_path),
        "package_sha256": _sha256_file(archive_path),
        "package_size_bytes": archive_path.stat().st_size,
        "raw_record_count": len(all_rows),
        "event_type_counts": manifest["counts"]["event_type_counts"],
        "normalized_member_sha256": manifest["artifact"]["sha256"],
        "source_receipts": receipts,
        "zip_crc_status": "passed",
        "formal_database_touched": False,
        "arena_features_or_labels_changed": False,
    }
    (output_dir / "capture_receipt.json").write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture official TWSE par-value and ETF-split event references as offline Arena candidates.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--interval-seconds", type=float, default=0.3)
    args = parser.parse_args(argv)
    if args.interval_seconds < 0:
        raise SystemExit("interval-seconds must be non-negative")
    result = capture(args.output_dir, args.interval_seconds)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
