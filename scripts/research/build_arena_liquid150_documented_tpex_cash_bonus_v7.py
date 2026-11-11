"""Build a separate candidate package for TPEx rights events documented as cash-only employee compensation."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
from typing import Any, Iterable, Mapping, Sequence
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PARENT = ROOT / "output/ml_arena_liquid150_official_action_factor_20261108_v6/arena_liquid150_full_candidate_matrix_v6.zip"
DEFAULT_STOCK_OPEN_SOURCE = ROOT / ".pytest-owned-temp/baldr-arena-data-completion-20261108-01/documented_rights_v7_inputs/stock_open_endpoints.csv"
DEFAULT_SOURCE_RECEIPT = ROOT / ".pytest-owned-temp/baldr-arena-data-completion-20261108-01/documented_rights_v7_inputs/source_capture_receipt.json"
DEFAULT_OUTPUT_DIR = ROOT / "output/ml_arena_liquid150_documented_tpex_cash_bonus_20261108_v7"

FULL_MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
COMPACT_MATRIX_MEMBER = "arena_liquid150_dataset.csv.gz"
RIGHTS_EVENTS_MEMBER = "rights_unknown_sample_events.csv.gz"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
TARGET_FIELD = "forward_excess_return_total_return_bp"
PRIMARY_STATUS = "research_candidate_scoped_action_total_return_excess"
RIGHTS_UNKNOWN_STATUS = "excluded_rights_consideration_unknown_in_holding_window"
MISSING_OPEN_STATUS = "missing_stock_open_endpoint"
PRIMARY_VALUE_FIELDS = (
    "stock_total_return_bp",
    "benchmark_price_return_bp",
    "forward_excess_return_bp",
    "benchmark_total_return_bp",
    "forward_excess_return_total_return_bp",
    "stock_action_factor_product_decimal",
    "label_available_at",
)
SCOPED_VALUE_FIELDS = (
    "scoped_action_candidate_target_bp",
    "scoped_action_candidate_label_available_at",
)
CORE_FEATURES = (
    "momentum20_adjusted_close_bp",
    "volatility20_adjusted_close_bp",
    "volume_change20_bp",
    "turnover_amount_change20_bp",
    "market_breadth_60ma_bp",
    "taiex_price_return20_bp",
    "taiex_realized_volatility20_bp",
    "taiex_price_return60_bp",
    "volume_average20_shares",
    "turnover_amount_average20_twd",
)

EVIDENCE: tuple[dict[str, str], ...] = (
    {
        "evidence_id": "6469-2022-08-02-fy110-cash-only",
        "symbol": "6469",
        "effective_date": "2022-08-02",
        "fiscal_year": "ROC 110 / FY2021",
        "issuer": "大樹醫藥股份有限公司",
        "official_source_title": "2021 Annual Report",
        "official_source_locator": "Printed page 54, employee compensation distribution section",
        "official_source_url": "https://www.greattree.com.tw/files/15-investor/shareholders/111/2021_Annual%20Report.pdf",
        "event_date_crosscheck_title": "TPEx historical ex-right event record; effective 2022-08-02",
        "event_date_crosscheck_url": "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ",
        "employee_compensation_cash_twd": "15357000",
        "stock_employee_compensation": "zero; report states employee compensation was distributed only in cash",
        "qualification": "official_issuer_annual_report_cash_only",
    },
    {
        "evidence_id": "6547-2022-08-03-fy110-cash-only",
        "symbol": "6547",
        "effective_date": "2022-08-03",
        "fiscal_year": "ROC 110 / FY2021",
        "issuer": "高端疫苗生物製劑股份有限公司",
        "official_source_title": "111年股東常會議事手冊",
        "official_source_locator": "Printed page 3, report on 2021 employee/director compensation",
        "official_source_url": "https://www.medigenvac.com/files.php?file=fde360a1010036b4c48861f8293eaf76",
        "event_date_crosscheck_title": "TPEx historical ex-right event record; effective 2022-08-03",
        "event_date_crosscheck_url": "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ",
        "employee_compensation_cash_twd": "45000000",
        "stock_employee_compensation": "zero; handbook states the planned employee compensation was fully paid in cash",
        "qualification": "official_issuer_shareholder_handbook_cash_only",
    },
    {
        "evidence_id": "6472-2022-08-30-fy110-cash-only",
        "symbol": "6472",
        "effective_date": "2022-08-30",
        "fiscal_year": "ROC 110 / FY2021",
        "issuer": "保瑞藥業股份有限公司",
        "official_source_title": "110中文年報 / 2021 Annual Report",
        "official_source_locator": "Employee compensation section; board resolution dated 2022-03-09; cash distribution and no stock-distributed employee compensation",
        "official_source_url": "https://7282915.fs1.hubspotusercontent-na1.net/hubfs/7282915/Website%20Files%20Other/110%E4%B8%AD%E6%96%87%E5%B9%B4%E5%A0%B1.pdf",
        "event_date_crosscheck_title": "Bora official shareholder services dividend table; ROC 110 ex-right date 2022-08-30",
        "event_date_crosscheck_url": "https://bora-corp.com/%E6%8A%95%E8%B3%87%E4%BA%BA%E5%B0%88%E5%8D%80/%E8%82%A1%E6%9D%B1%E5%B0%88%E5%8D%80/?lang=zh-hant",
        "employee_compensation_cash_twd": "17678000",
        "stock_employee_compensation": "zero; annual report says board resolved cash payment and stock-distributed employee compensation was none",
        "qualification": "official_issuer_annual_report_cash_only_and_event_date_crosscheck",
    },
    {
        "evidence_id": "6472-2023-08-10-fy111-cash-only",
        "symbol": "6472",
        "effective_date": "2023-08-10",
        "fiscal_year": "ROC 111 / FY2022",
        "issuer": "保瑞藥業股份有限公司",
        "official_source_title": "112年股東會議事手冊",
        "official_source_locator": "Printed page 3, report on FY111 employee/director compensation; all employee compensation paid in cash",
        "official_source_url": "https://7282915.fs1.hubspotusercontent-na1.net/hubfs/7282915/Website%20Files%20Other/Shareholders/2023/112%E8%82%A1%E6%9D%B1%E6%9C%83%E8%AD%B0%E4%BA%8B%E6%89%8B%E5%86%8A.pdf",
        "event_date_crosscheck_title": "Bora official shareholder services dividend table; ROC 111 ex-right date 2023-08-10",
        "event_date_crosscheck_url": "https://bora-corp.com/%E6%8A%95%E8%B3%87%E4%BA%BA%E5%B0%88%E5%8D%80/%E8%82%A1%E6%9D%B1%E5%B0%88%E5%8D%80/?lang=zh-hant",
        "employee_compensation_cash_twd": "30300000",
        "stock_employee_compensation": "zero; handbook states employee compensation was paid in cash",
        "qualification": "official_issuer_shareholder_handbook_cash_only_and_event_date_crosscheck",
    },
)

EXPECTED_EVENT_PAIR_COUNTS = {
    ("6469", "2022-08-02"): 15,
    ("6547", "2022-08-03"): 18,
    ("6472", "2022-08-30"): 20,
    ("6472", "2023-08-10"): 20,
}


class BundleError(ValueError):
    """Raised when source lineage or candidate target contracts do not match."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _csv_member(archive: ZipFile, member: str) -> Iterable[dict[str, str]]:
    with archive.open(member, "r") as raw:
        compressed = gzip.GzipFile(fileobj=raw, mode="rb")
        text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
        try:
            yield from csv.DictReader(text)
        finally:
            text.close()
            compressed.close()


def _csv_gzip(path: Path) -> Iterable[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _csv_file(path: Path) -> Iterable[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _write_gzip_csv(path: Path, fields: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> int:
    count = 0
    with path.open("xb") as raw:
        compressed = gzip.GzipFile(fileobj=raw, mode="wb", mtime=0)
        text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
        try:
            writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            for row in rows:
                writer.writerow({field: "" if row.get(field) is None else row.get(field, "") for field in fields})
                count += 1
        finally:
            text.close()
            compressed.close()
    return count


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")


def _round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _decimal(raw: Any, field: str, *, positive: bool = True) -> Decimal:
    try:
        value = Decimal(str(raw).strip())
    except Exception as exc:
        raise BundleError(f"invalid_decimal:{field}:{raw}") from exc
    if not value.is_finite() or (positive and value <= 0):
        raise BundleError(f"invalid_decimal_value:{field}:{raw}")
    return value


def _fingerprint(digest: Any, row: Mapping[str, str], fields: Sequence[str]) -> None:
    digest.update(json.dumps([row.get(field, "") for field in fields], ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")


def _recompute(candidate: Mapping[str, Any]) -> dict[str, int]:
    stock_entry = _decimal(candidate["candidate_entry_stock_open"], "candidate_entry_stock_open")
    stock_exit = _decimal(candidate["candidate_exit_stock_open"], "candidate_exit_stock_open")
    price_entry = _decimal(candidate["benchmark_entry_taiex_price_index_open"], "benchmark_entry_taiex_price_index_open")
    price_exit = _decimal(candidate["benchmark_exit_taiex_price_index_open"], "benchmark_exit_taiex_price_index_open")
    tri_entry = _decimal(candidate["benchmark_entry_total_return_open_proxy"], "benchmark_entry_total_return_open_proxy")
    tri_exit = _decimal(candidate["benchmark_exit_total_return_open_proxy"], "benchmark_exit_total_return_open_proxy")
    factor = _decimal(candidate["candidate_stock_action_factor_product_decimal"], "candidate_stock_action_factor_product_decimal")
    with localcontext() as context:
        context.prec = 50
        stock_ratio = stock_exit / (stock_entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "stock_total_return_bp": _round_bp((stock_ratio - Decimal("1")) * Decimal("10000")),
            "benchmark_price_return_bp": _round_bp((price_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_bp": _round_bp((stock_ratio - price_ratio) * Decimal("10000")),
            "benchmark_total_return_bp": _round_bp((tri_ratio - Decimal("1")) * Decimal("10000")),
            "forward_excess_return_total_return_bp": _round_bp((stock_ratio - tri_ratio) * Decimal("10000")),
        }


def _read_stock_endpoints(path: Path) -> tuple[dict[tuple[str, str], str], dict[str, Any]]:
    if not path.is_file():
        raise BundleError(f"stock_endpoint_source_missing:{path}")
    rows = list(_csv_gzip(path)) if path.suffix == ".gz" else list(csv.DictReader(path.open("r", encoding="utf-8-sig", newline="")))
    endpoints: dict[tuple[str, str], str] = {}
    for row in rows:
        key = (str(row.get("symbol") or "").strip(), str(row.get("session_date") or "").strip())
        if not key[0] or len(key[1]) != 10 or key in endpoints:
            raise BundleError(f"stock_endpoint_key_invalid_or_duplicate:{key}")
        present = str(row.get("source_row_present") or "").lower() == "true"
        raw = str(row.get("stock_open") or "").strip()
        if present:
            value = _decimal(raw, "source_stock_open")
        elif raw:
            raise BundleError(f"missing_stock_endpoint_has_value:{key}")
        else:
            value = ""
        endpoints[key] = str(value) if present else ""
    return endpoints, {"row_count": len(rows), "sha256": _sha256_file(path)}


def _read_source_receipt(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise BundleError(f"source_capture_receipt_invalid:{path}") from exc
    if value.get("database_modified") is not False or value.get("requested_endpoint_count") != 146:
        raise BundleError("source_capture_receipt_contract_mismatch")
    return value


def _load_event_rows(parent: ZipFile) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, str]]]:
    evidence_by_key = {(row["symbol"], row["effective_date"]): row for row in EVIDENCE}
    event_pairs: dict[tuple[str, str], list[dict[str, str]]] = {key: [] for key in EXPECTED_EVENT_PAIR_COUNTS}
    source_event_ids: dict[tuple[str, str], str] = {}
    for row in _csv_member(parent, RIGHTS_EVENTS_MEMBER):
        key = (str(row.get("symbol") or "").strip(), str(row.get("effective_date") or "").strip())
        if key not in event_pairs:
            continue
        event_pairs[key].append(row)
        source_event_ids.setdefault(key, str(row.get("source_event_id") or ""))
        if source_event_ids[key] != row.get("source_event_id"):
            raise BundleError(f"source_event_id_changed_inside_event:{key}")
    event_rows: dict[str, dict[str, Any]] = {}
    event_evidence: dict[str, dict[str, str]] = {}
    zero_fields = ("現金股利", "息值", "現金增資股數", "現金增資認購價", "原股東認購股數", "按持股比例仟股認購", "公開承銷股數", "員工認購股數")
    for key, expected_count in EXPECTED_EVENT_PAIR_COUNTS.items():
        rows = event_pairs[key]
        if len(rows) != expected_count:
            raise BundleError(f"event_pair_count_mismatch:{key}:{len(rows)}:{expected_count}")
        evidence = evidence_by_key[key]
        for row in rows:
            if row.get("action_label") != "除權" or row.get("sample_event_count") != "1":
                raise BundleError(f"event_not_single_pure_ex_right:{row.get('sample_id')}")
            try:
                raw_fields = json.loads(str(row.get("raw_fields_json") or "{}"))
            except json.JSONDecodeError as exc:
                raise BundleError(f"event_raw_fields_invalid:{row.get('sample_id')}") from exc
            if raw_fields.get("權/息") != "除權" or "員工紅利轉增資" in raw_fields:
                raise BundleError(f"event_employee_bonus_gap_shape_changed:{row.get('sample_id')}")
            if any(_decimal(raw_fields.get(field), field, positive=False) != 0 for field in zero_fields):
                raise BundleError(f"event_nonzero_consideration:{row.get('sample_id')}")
            bonus = _decimal(raw_fields.get("每仟股無償配股"), "每仟股無償配股")
            factor = _decimal(row.get("adjustment_factor"), "adjustment_factor")
            pre_event = _decimal(row.get("pre_event_price"), "pre_event_price")
            reference = _decimal(row.get("official_reference_price"), "official_reference_price")
            with localcontext() as context:
                context.prec = 60
                expected_factor = reference / pre_event
                if abs(factor - expected_factor) > Decimal("1e-48"):
                    raise BundleError(f"event_factor_reference_formula_mismatch:{row.get('sample_id')}")
            sample_id = str(row.get("sample_id") or "")
            if not sample_id or sample_id in event_rows:
                raise BundleError(f"duplicate_or_empty_event_sample_id:{sample_id}")
            if evidence.get("stock_employee_compensation", "").startswith("zero;") is False:
                raise BundleError(f"official_employee_cash_evidence_missing:{key}")
            event_rows[sample_id] = row
            event_evidence[sample_id] = evidence
    return event_rows, event_evidence


def _candidate_audit_fields() -> tuple[str, ...]:
    return (
        "sample_id", "symbol", "decision_date", "entry_date", "exit_date", "source_event_id", "event_date",
        "source_event_adjustment_factor", "source_pre_event_price", "source_official_reference_price",
        "official_evidence_id", "official_evidence_url", "employee_bonus_zero_basis",
        "candidate_entry_stock_open", "candidate_exit_stock_open", "entry_endpoint_present", "exit_endpoint_present",
        "benchmark_entry_taiex_price_index_open", "benchmark_exit_taiex_price_index_open",
        "benchmark_entry_total_return_open_proxy", "benchmark_exit_total_return_open_proxy",
        "candidate_stock_action_factor_product_decimal", "recomputed_stock_total_return_bp",
        "recomputed_benchmark_price_return_bp", "recomputed_forward_excess_return_bp",
        "recomputed_benchmark_total_return_bp", "recomputed_forward_excess_return_total_return_bp",
        "label_available_at_after", "label_status_before", "label_status_after", "maturity_rule",
    )


def build(parent_path: Path, stock_open_path: Path, source_receipt_path: Path, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise FileExistsError(f"output_exists_not_overwritten:{output_dir}")
    source_receipt = _read_source_receipt(source_receipt_path)
    stock_endpoints, stock_source = _read_stock_endpoints(stock_open_path)
    if stock_source["row_count"] != 146 or len(stock_endpoints) != 146:
        raise BundleError(f"stock_endpoint_source_count_mismatch:{stock_source['row_count']}:{len(stock_endpoints)}")
    missing_stock_keys = sorted(key for key, value in stock_endpoints.items() if not value)
    if missing_stock_keys != [("6472", "2023-08-10")]:
        raise BundleError(f"unexpected_missing_stock_endpoints:{missing_stock_keys}")
    if source_receipt.get("missing_endpoint_keys") != ["6472:2023-08-10"]:
        raise BundleError("source_capture_receipt_missing_endpoint_disagreement")

    parent_sha = _sha256_file(parent_path)
    parent_receipt = {
        "archive_sha256": parent_sha,
        "archive_size_bytes": parent_path.stat().st_size,
    }
    output_dir.mkdir(parents=True, exist_ok=False)
    full_path = output_dir / FULL_MATRIX_MEMBER
    compact_path = output_dir / COMPACT_MATRIX_MEMBER
    audit_path = output_dir / "documented_tpex_cash_bonus_target_merge_v1.csv.gz"
    evidence_path = output_dir / "documented_employee_cash_bonus_evidence_v1.csv"
    endpoint_copy_path = output_dir / "source_stock_open_endpoints_v1.csv.gz"
    capture_copy_path = output_dir / "source_stock_open_capture_receipt_v1.json"
    manifest_path = output_dir / "manifest.json"
    quality_path = output_dir / "quality_report.md"
    readme_path = output_dir / "README_COLAB.md"
    package_path = output_dir / "arena_liquid150_full_candidate_matrix_v7.zip"

    with ZipFile(parent_path, "r") as parent:
        bad_member = parent.testzip()
        if bad_member:
            raise BundleError(f"parent_zip_crc_failed:{bad_member}")
        try:
            manifest = json.loads(parent.read("manifest.json").decode("utf-8"))
        except Exception as exc:
            raise BundleError("parent_manifest_invalid") from exc
        if manifest.get("schema_version") != "baldr.arena.liquid150_official_action_factor_rights_resolved.v6":
            raise BundleError("unexpected_parent_schema")
        artifacts = dict(manifest.get("artifacts") or {})
        full_record = dict(artifacts.get(FULL_MATRIX_MEMBER) or {})
        compact_record = dict(artifacts.get(COMPACT_MATRIX_MEMBER) or {})
        if _sha256_member(parent, FULL_MATRIX_MEMBER) != full_record.get("sha256"):
            raise BundleError("parent_full_matrix_sha_mismatch")
        if _sha256_member(parent, COMPACT_MATRIX_MEMBER) != compact_record.get("sha256"):
            raise BundleError("parent_compact_matrix_sha_mismatch")
        if manifest.get("primary_target", {}).get("field") != TARGET_FIELD:
            raise BundleError("parent_primary_target_field_mismatch")
        event_member_sha = _sha256_member(parent, RIGHTS_EVENTS_MEMBER)
        benchmark_member_sha = _sha256_member(parent, BENCHMARK_MEMBER)
        event_rows, evidence_by_sample = _load_event_rows(parent)
        if len(event_rows) != 73:
            raise BundleError(f"documented_event_pair_total_mismatch:{len(event_rows)}")

        needed_dates = {row.get("entry_date", "") for row in event_rows.values()} | {row.get("exit_date", "") for row in event_rows.values()}
        benchmark_by_date: dict[str, dict[str, str]] = {}
        for row in _csv_member(parent, BENCHMARK_MEMBER):
            session_date = str(row.get("session_date") or "")
            if session_date in needed_dates:
                if session_date in benchmark_by_date:
                    raise BundleError(f"duplicate_benchmark_endpoint_date:{session_date}")
                benchmark_by_date[session_date] = row
        if set(benchmark_by_date) != needed_dates:
            raise BundleError(f"benchmark_endpoint_coverage_mismatch:{len(benchmark_by_date)}:{len(needed_dates)}")

        candidates: dict[str, dict[str, str]] = {}
        audit_rows: list[dict[str, Any]] = []
        for sample_id, event_row in event_rows.items():
            symbol = str(event_row["symbol"])
            entry_date = str(event_row["entry_date"])
            exit_date = str(event_row["exit_date"])
            event_date = str(event_row["effective_date"])
            factor = str(event_row["adjustment_factor"])
            evidence = evidence_by_sample[sample_id]
            entry_key = (symbol, entry_date)
            exit_key = (symbol, exit_date)
            entry_open = stock_endpoints.get(entry_key, "")
            exit_open = stock_endpoints.get(exit_key, "")
            if entry_key not in stock_endpoints or exit_key not in stock_endpoints:
                raise BundleError(f"sample_endpoint_key_missing_from_snapshot:{sample_id}")
            benchmark_entry = benchmark_by_date[entry_date]
            benchmark_exit = benchmark_by_date[exit_date]
            b_price_entry = str(benchmark_entry.get("taiex_price_index_open") or "")
            b_price_exit = str(benchmark_exit.get("taiex_price_index_open") or "")
            b_tri_entry = str(benchmark_entry.get("total_return_index_open_proxy") or "")
            b_tri_exit = str(benchmark_exit.get("total_return_index_open_proxy") or "")
            candidate: dict[str, Any] = {
                "sample_id": sample_id,
                "symbol": symbol,
                "decision_date": event_row["decision_date"],
                "entry_date": entry_date,
                "exit_date": exit_date,
                "source_event_id": event_row["source_event_id"],
                "event_date": event_date,
                "source_event_adjustment_factor": factor,
                "source_pre_event_price": event_row["pre_event_price"],
                "source_official_reference_price": event_row["official_reference_price"],
                "official_evidence_id": evidence["evidence_id"],
                "official_evidence_url": evidence["official_source_url"],
                "employee_bonus_zero_basis": evidence["qualification"],
                "candidate_entry_stock_open": entry_open,
                "candidate_exit_stock_open": exit_open,
                "entry_endpoint_present": "true" if entry_open else "false",
                "exit_endpoint_present": "true" if exit_open else "false",
                "benchmark_entry_taiex_price_index_open": b_price_entry,
                "benchmark_exit_taiex_price_index_open": b_price_exit,
                "benchmark_entry_total_return_open_proxy": b_tri_entry,
                "benchmark_exit_total_return_open_proxy": b_tri_exit,
                "candidate_stock_action_factor_product_decimal": factor,
                "label_available_at_after": f"{exit_date}T09:05:00+08:00" if entry_open and exit_open else "",
                "label_status_before": RIGHTS_UNKNOWN_STATUS,
                "label_status_after": MISSING_OPEN_STATUS if not entry_open or not exit_open else PRIMARY_STATUS,
                "maturity_rule": "T+21 09:05:00+08:00; employee bonus-to-capital zero supported by issuer official report/handbook; source capture time is not label maturity.",
            }
            if entry_open and exit_open:
                computed = _recompute(candidate)
                candidate.update({f"recomputed_{key}": str(value) for key, value in computed.items()})
            else:
                candidate.update({
                    "recomputed_stock_total_return_bp": "",
                    "recomputed_benchmark_price_return_bp": "",
                    "recomputed_forward_excess_return_bp": "",
                    "recomputed_benchmark_total_return_bp": "",
                    "recomputed_forward_excess_return_total_return_bp": "",
                })
            candidates[sample_id] = {key: "" if value is None else str(value) for key, value in candidate.items()}
            audit_rows.append(candidate)

        if sum(row["label_status_after"] == PRIMARY_STATUS for row in audit_rows) != 72:
            raise BundleError("documented_event_mature_target_count_mismatch")
        if sum(row["label_status_after"] == MISSING_OPEN_STATUS for row in audit_rows) != 1:
            raise BundleError("documented_event_missing_endpoint_count_mismatch")

        _write_gzip_csv(audit_path, _candidate_audit_fields(), audit_rows)
        evidence_fields = tuple(EVIDENCE[0].keys())
        with evidence_path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=evidence_fields, lineterminator="\n", extrasaction="raise")
            writer.writeheader()
            writer.writerows(EVIDENCE)
        endpoint_fields = ("session_date", "symbol", "stock_open", "source_row_present")
        _write_gzip_csv(endpoint_copy_path, endpoint_fields, _csv_file(stock_open_path))
        shutil.copyfile(source_receipt_path, capture_copy_path)

        full_fields: list[str] = []
        compact_fields = list(compact_record.get("columns") or [])
        core_hash = hashlib.sha256()
        non_target_before = hashlib.sha256()
        non_target_after = hashlib.sha256()
        status_before: Counter[str] = Counter()
        status_after: Counter[str] = Counter()
        row_count = 0
        merged_mature = 0
        missing_reclassified = 0
        matched: set[str] = set()
        with parent.open(FULL_MATRIX_MEMBER, "r") as raw:
            compressed = gzip.GzipFile(fileobj=raw, mode="rb")
            text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
            reader = csv.DictReader(text)
            full_fields = list(reader.fieldnames or [])
            required = set(CORE_FEATURES) | set(PRIMARY_VALUE_FIELDS) | set(SCOPED_VALUE_FIELDS) | {"sample_id", "symbol", "decision_date", "decision_at", "entry_date", "exit_date", "label_status", "scoped_action_candidate_label_status"}
            if required - set(full_fields):
                raise BundleError(f"parent_matrix_missing_fields:{sorted(required - set(full_fields))}")
            if not compact_fields or set(compact_fields) - set(full_fields):
                raise BundleError("compact_projection_columns_invalid")
            non_target_fields = [field for field in full_fields if field not in set(PRIMARY_VALUE_FIELDS) | {"label_status", *SCOPED_VALUE_FIELDS, "scoped_action_candidate_label_status"}]
            try:
                with full_path.open("xb") as out_raw:
                    out_gz = gzip.GzipFile(fileobj=out_raw, mode="wb", mtime=0)
                    out_text = io.TextIOWrapper(out_gz, encoding="utf-8", newline="")
                    try:
                        writer = csv.DictWriter(out_text, fieldnames=full_fields, lineterminator="\n", extrasaction="raise")
                        writer.writeheader()
                        for row in reader:
                            row_count += 1
                            sample_id = str(row.get("sample_id") or "")
                            if not sample_id:
                                raise BundleError(f"empty_parent_sample_id:{row_count}")
                            _fingerprint(core_hash, row, CORE_FEATURES)
                            _fingerprint(non_target_before, row, non_target_fields)
                            status_before[str(row.get("label_status") or "")] += 1
                            candidate = candidates.get(sample_id)
                            if candidate is not None:
                                if sample_id in matched:
                                    raise BundleError(f"duplicate_parent_sample_id:{sample_id}")
                                if row.get("label_status") != RIGHTS_UNKNOWN_STATUS or row.get(TARGET_FIELD):
                                    raise BundleError(f"parent_target_status_mismatch:{sample_id}:{row.get('label_status')}")
                                for field in ("symbol", "decision_date", "entry_date", "exit_date"):
                                    if str(row.get(field) or "")[:10] != str(candidate.get(field) or "")[:10]:
                                        raise BundleError(f"candidate_parent_identity_mismatch:{sample_id}:{field}")
                                if row.get("decision_at") != f"{candidate['decision_date']}T15:00:00+08:00":
                                    raise BundleError(f"decision_clock_mismatch:{sample_id}")
                                if candidate["label_status_after"] == PRIMARY_STATUS:
                                    target_map = {
                                        "stock_total_return_bp": "recomputed_stock_total_return_bp",
                                        "benchmark_price_return_bp": "recomputed_benchmark_price_return_bp",
                                        "forward_excess_return_bp": "recomputed_forward_excess_return_bp",
                                        "benchmark_total_return_bp": "recomputed_benchmark_total_return_bp",
                                        "forward_excess_return_total_return_bp": "recomputed_forward_excess_return_total_return_bp",
                                    }
                                    for target_field, source_field in target_map.items():
                                        row[target_field] = candidate[source_field]
                                    row["stock_action_factor_product_decimal"] = candidate["candidate_stock_action_factor_product_decimal"]
                                    row["label_available_at"] = candidate["label_available_at_after"]
                                    row["label_status"] = PRIMARY_STATUS
                                    row["scoped_action_candidate_target_bp"] = candidate["recomputed_forward_excess_return_total_return_bp"]
                                    row["scoped_action_candidate_label_available_at"] = candidate["label_available_at_after"]
                                    row["scoped_action_candidate_label_status"] = PRIMARY_STATUS
                                    merged_mature += 1
                                else:
                                    for field in PRIMARY_VALUE_FIELDS + SCOPED_VALUE_FIELDS:
                                        row[field] = ""
                                    row["label_status"] = MISSING_OPEN_STATUS
                                    row["scoped_action_candidate_label_status"] = MISSING_OPEN_STATUS
                                    missing_reclassified += 1
                                matched.add(sample_id)
                            writer.writerow(row)
                            _fingerprint(non_target_after, row, non_target_fields)
                            status_after[str(row.get("label_status") or "")] += 1
                    finally:
                        out_text.close()
                        out_gz.close()
            finally:
                text.close()
                compressed.close()
        if row_count != 453450 or matched != set(candidates) or len(matched) != 73:
            raise BundleError(f"candidate_join_coverage_mismatch:{row_count}:{len(matched)}:{len(candidates)}")
        if merged_mature != 72 or missing_reclassified != 1:
            raise BundleError(f"candidate_merge_counts_mismatch:{merged_mature}:{missing_reclassified}")
        expected_before = {
            "excluded_rights_consideration_unknown_in_holding_window": 7763,
            "label_tail_not_mature": 3150,
            "missing_stock_open_endpoint": 2787,
            PRIMARY_STATUS: 439750,
        }
        expected_after = {
            "excluded_rights_consideration_unknown_in_holding_window": 7690,
            "label_tail_not_mature": 3150,
            "missing_stock_open_endpoint": 2788,
            PRIMARY_STATUS: 439822,
        }
        if dict(status_before) != expected_before or dict(status_after) != expected_after:
            raise BundleError(f"target_status_counts_mismatch:{dict(status_before)}:{dict(status_after)}")
        if full_record.get("core_feature_value_stream_sha256") and core_hash.hexdigest() != full_record["core_feature_value_stream_sha256"]:
            raise BundleError("parent_core_feature_stream_hash_mismatch")
        if non_target_before.hexdigest() != non_target_after.hexdigest():
            raise BundleError("non_target_stream_changed")
        core_hash_value = core_hash.hexdigest()
        non_target_hash_value = non_target_after.hexdigest()

        compact_rows = 0
        with gzip.open(full_path, "rt", encoding="utf-8", newline="") as source:
            reader = csv.DictReader(source)
            def projected_rows() -> Iterable[Mapping[str, Any]]:
                nonlocal compact_rows
                for row in reader:
                    compact_rows += 1
                    yield {field: row.get(field, "") for field in compact_fields}
            _write_gzip_csv(compact_path, compact_fields, projected_rows())
        if compact_rows != row_count:
            raise BundleError(f"compact_projection_row_count_mismatch:{compact_rows}:{row_count}")

        manifest["schema_version"] = "baldr.arena.liquid150_documented_tpex_cash_bonus.v7"
        manifest["status"] = "complete_candidate_bundle_with_documented_employee_cash_bonus_event_targets"
        manifest["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["parent_dataset"] = {
            "archive": parent_path.name,
            "archive_sha256": parent_sha,
            "matrix_member": FULL_MATRIX_MEMBER,
            "matrix_member_sha256": full_record["sha256"],
            "sample_rows": row_count,
            "schema_version": "baldr.arena.liquid150_official_action_factor_rights_resolved.v6",
        }
        counts = dict(manifest.get("counts") or {})
        counts.update({
            "row_count": row_count,
            "matured_primary_target_rows_after": 439822,
            "matured_primary_target_rows_before_this_merge": 439750,
            "primary_target_status_counts_before_this_merge": dict(status_before),
            "primary_target_status_counts_after": dict(status_after),
            "rights_unknown_rows_before_documented_employee_bonus_resolution": 7763,
            "rights_unknown_rows_after_documented_employee_bonus_resolution": 7690,
            "documented_tpex_employee_cash_bonus_event_count_added": 4,
            "documented_tpex_employee_cash_bonus_sample_rows": 73,
            "documented_tpex_employee_cash_bonus_mature_targets_added": 72,
            "documented_tpex_employee_cash_bonus_missing_stock_open_rows": 1,
            "stock_open_endpoint_source_rows_requested": 146,
            "stock_open_endpoint_source_rows_present": 145,
        })
        manifest["counts"] = counts
        target = dict(manifest.get("primary_target") or {})
        target["matured_rows_after_action_and_rights_resolution"] = 439822
        target["maturity_rule"] = (
            "T+21 09:05:00+08:00. Existing strict TPEx target rows remain unchanged; 72 added TPEx pure-ex-right labels use official issuer documents to resolve the previously absent employee-bonus-to-capital field. Source capture time is not used as label maturity."
        )
        manifest["primary_target"] = target
        manifest["documented_employee_cash_bonus_resolution"] = {
            "status": "official_issuer_documents_resolve_employee_bonus_to_capital_zero_for_four_events",
            "event_keys": [f"{row['symbol']}:{row['effective_date']}" for row in EVIDENCE],
            "event_count": 4,
            "sample_rows": 73,
            "mature_targets_added": 72,
            "missing_stock_open_rows_preserved": 1,
            "source_event_member": RIGHTS_EVENTS_MEMBER,
            "source_event_member_sha256": event_member_sha,
            "source_stock_open_snapshot": "target_audit/source_stock_open_endpoints_v1.csv.gz",
            "source_stock_open_snapshot_sha256": _sha256_file(endpoint_copy_path),
            "official_evidence_member": "target_audit/documented_employee_cash_bonus_evidence_v1.csv",
            "official_evidence_member_sha256": _sha256_file(evidence_path),
            "formula": "official reference price / pre-event close; stock return = exit open / (entry open * factor); total-return excess = stock return ratio minus TAIEX total-return-index open proxy ratio",
            "rounding": "Decimal precision 50; ROUND_HALF_EVEN; integer bp",
            "source_capture_time_limit": "Stock prices and action raw fields were read from local source artifacts/database on 2026-11-08/09; this time is provenance only and does not replace T+21 label maturity.",
        }
        qualification = dict(manifest.get("qualification") or {})
        qualification.update({
            "official_employee_bonus_zero_evidence_for_four_added_events": True,
            "official_employee_bonus_zero_evidence_is_model_feature": False,
            "formal_database_written": False,
            "model_training_performed": False,
            "cloud_upload_performed": False,
            "gemini_or_agy_called": False,
            "parent_package_modified": False,
        })
        manifest["qualification"] = qualification
        manifest["dataset_scope"] = (
            "daily local-observed liquid Top-150; 10 complete core price-volume-market features; "
            "strict and issuer-document-confirmed TPEx pure-ex-right target labels; "
            "7,690 rights-unknown sample rows remain excluded from primary target eligibility"
        )
        artifacts["target_audit/documented_tpex_cash_bonus_target_merge_v1.csv.gz"] = {
            "sha256": _sha256_file(audit_path),
            "row_count": len(audit_rows),
            "columns": list(_candidate_audit_fields()),
            "role": "target recomputation and official evidence join audit only; never a feature or sample-selection input",
        }
        artifacts["target_audit/documented_employee_cash_bonus_evidence_v1.csv"] = {
            "sha256": _sha256_file(evidence_path),
            "row_count": len(EVIDENCE),
            "columns": list(evidence_fields),
            "role": "official issuer document provenance for zero employee bonus-to-capital; never a feature or sample-selection input",
        }
        artifacts["target_audit/source_stock_open_endpoints_v1.csv.gz"] = {
            "sha256": _sha256_file(endpoint_copy_path),
            "row_count": 146,
            "columns": list(endpoint_fields),
            "role": "read-only stock open endpoint source snapshot for label recomputation; never a feature or sample-selection input",
        }
        artifacts["target_audit/source_stock_open_capture_receipt_v1.json"] = {
            "sha256": _sha256_file(capture_copy_path),
            "row_count": None,
            "role": "source query and capture receipt only; never a feature or sample-selection input",
        }
        for member, path, columns in (
            (FULL_MATRIX_MEMBER, full_path, full_fields),
            (COMPACT_MATRIX_MEMBER, compact_path, compact_fields),
        ):
            record = dict(artifacts.get(member) or {})
            record.update({
                "sha256": _sha256_file(path),
                "row_count": row_count,
                "column_count": len(columns),
                "columns": columns,
                "primary_target_values_recomputed": int(record.get("primary_target_values_recomputed") or 0) + merged_mature,
            })
            if member == FULL_MATRIX_MEMBER:
                record["core_feature_value_stream_sha256"] = core_hash_value
                record["non_target_value_stream_sha256"] = non_target_hash_value
            artifacts[member] = record
        manifest["artifacts"] = artifacts
        manifest["limitations"] = list(manifest.get("limitations") or []) + [
            "Four additional TPEx pure-ex-right events have the previously absent employee bonus-to-capital value supported by issuer annual reports/shareholder handbooks; their source documents are retained in the target audit sidecars.",
            "One of the 73 event/sample pairs has no 6472 stock open endpoint on 2023-08-10 and remains missing; it has no target value.",
            "7,690 sample rows remain rights-unknown and have no primary target. This package does not claim full corporate-action coverage, historical issuer universe completeness, costs, or investable execution feasibility.",
        ]
        _write_json(manifest_path, manifest)
        quality_path.write_text(
            "# Arena Top-150 documented TPEx employee-cash bonus candidate v7\n\n"
            f"- Matrix: {row_count:,} rows × {len(full_fields)} columns; compact projection {len(compact_fields)} columns.\n"
            "- The 10 core price-volume-market features are unchanged from v6 and have zero missing values.\n"
            "- Added 72 mature labels from four TPEx pure-ex-right events after official issuer documentation established employee compensation was cash-only; the official documents and source-row join are included as target audit sidecars.\n"
            "- One additional event/sample pair remains missing because the 6472 stock open endpoint for 2023-08-10 is absent.\n"
            "- Mature primary target rows: 439,750 → 439,822; rights-unknown rows: 7,763 → 7,690; missing stock-open rows: 2,787 → 2,788.\n"
            "- 20-session gross target uses T+1 to T+21 opens, Decimal precision 50, integer bp, ROUND_HALF_EVEN, and the existing TAIEX total-return-index open proxy.\n"
            "- No formal database write, training, Colab upload, Gemini, or AGY call was performed.\n",
            encoding="utf-8",
            newline="\n",
        )
        readme_path.write_text(
            "# Colab data package v7 (candidate labels only)\n\n"
            "Load `arena_liquid150_dataset.csv.gz` for the compact matrix or `arena_liquid150_full_candidate_matrix.csv.gz` for full provenance columns.\n\n"
            "Use only the manifest core-feature allowlist as model inputs. The target field is `forward_excess_return_total_return_bp`; require `label_status` equal to `research_candidate_scoped_action_total_return_excess` and non-empty `label_available_at`. Split/purge using `decision_at` and `label_available_at`. Do not treat target audit members as features or sample-selection inputs.\n\n"
            "This v7 archive prepares data only. The repository Colab runner remains synthetic-only; this package does not enable training. Read the manifest and quality report before any future training path is added.\n",
            encoding="utf-8",
            newline="\n",
        )

        artifacts = manifest["artifacts"]
        package_additions = {
            "manifest.json": manifest_path,
            "quality_report.md": quality_path,
            "README_COLAB.md": readme_path,
            FULL_MATRIX_MEMBER: full_path,
            COMPACT_MATRIX_MEMBER: compact_path,
            "target_audit/documented_tpex_cash_bonus_target_merge_v1.csv.gz": audit_path,
            "target_audit/documented_employee_cash_bonus_evidence_v1.csv": evidence_path,
            "target_audit/source_stock_open_endpoints_v1.csv.gz": endpoint_copy_path,
            "target_audit/source_stock_open_capture_receipt_v1.json": capture_copy_path,
        }
        with ZipFile(package_path, "x", compression=ZIP_STORED, allowZip64=True) as output:
            replaced = set(package_additions)
            for info in parent.infolist():
                if info.filename in replaced:
                    continue
                with parent.open(info.filename, "r") as source, output.open(info.filename, "w", force_zip64=True) as target_stream:
                    shutil.copyfileobj(source, target_stream, length=1024 * 1024)
            for arcname, path in package_additions.items():
                output.write(path, arcname=arcname, compress_type=ZIP_STORED)

    with ZipFile(package_path, "r") as packaged:
        bad_member = packaged.testzip()
        if bad_member:
            raise BundleError(f"output_zip_crc_failed:{bad_member}")
        if _sha256_member(packaged, FULL_MATRIX_MEMBER) != manifest["artifacts"][FULL_MATRIX_MEMBER]["sha256"]:
            raise BundleError("output_full_matrix_sha_mismatch")
        if _sha256_member(packaged, COMPACT_MATRIX_MEMBER) != manifest["artifacts"][COMPACT_MATRIX_MEMBER]["sha256"]:
            raise BundleError("output_compact_matrix_sha_mismatch")
        if _sha256_member(packaged, "target_audit/documented_tpex_cash_bonus_target_merge_v1.csv.gz") != _sha256_file(audit_path):
            raise BundleError("output_target_audit_sha_mismatch")
        readback_counts: Counter[str] = Counter()
        readback_candidates: dict[str, dict[str, str]] = {}
        for row in _csv_member(packaged, FULL_MATRIX_MEMBER):
            readback_counts[str(row.get("label_status") or "")] += 1
            if row.get("sample_id") in candidates:
                readback_candidates[str(row["sample_id"])] = row
        if dict(readback_counts) != expected_after or set(readback_candidates) != set(candidates):
            raise BundleError("output_matrix_status_or_join_readback_mismatch")
        for sample_id, candidate in candidates.items():
            row = readback_candidates[sample_id]
            if row.get("label_status") != candidate["label_status_after"]:
                raise BundleError(f"output_candidate_status_mismatch:{sample_id}")
            if row.get(TARGET_FIELD, "") != candidate.get("recomputed_forward_excess_return_total_return_bp", ""):
                raise BundleError(f"output_candidate_target_mismatch:{sample_id}")
        compact_count = sum(1 for _ in _csv_member(packaged, COMPACT_MATRIX_MEMBER))
        if compact_count != row_count:
            raise BundleError(f"output_compact_row_count_mismatch:{compact_count}:{row_count}")

    receipt = {
        "status": "passed",
        "package_path": str(package_path),
        "package_sha256": _sha256_file(package_path),
        "package_size_bytes": package_path.stat().st_size,
        "parent_v6_sha256": parent_sha,
        "source_event_member_sha256": event_member_sha,
        "source_benchmark_member_sha256": benchmark_member_sha,
        "source_stock_open_sha256": stock_source["sha256"],
        "matrix_rows": row_count,
        "full_matrix_columns": len(full_fields),
        "compact_matrix_columns": len(compact_fields),
        "mature_primary_targets_before": 439750,
        "mature_primary_targets_after": 439822,
        "documented_events_added": 4,
        "documented_event_sample_pairs": 73,
        "documented_mature_targets_added": merged_mature,
        "missing_stock_open_rows_preserved": missing_reclassified,
        "rights_unknown_rows_before": 7763,
        "rights_unknown_rows_after": 7690,
        "core_feature_value_stream_sha256": core_hash_value,
        "non_target_value_stream_sha256": non_target_hash_value,
        "zip_crc_status": "passed",
        "formal_database_touched": False,
        "model_trained": False,
        "cloud_upload_performed": False,
        "gemini_or_agy_called": False,
        "parent_package_modified": False,
    }
    _write_json(output_dir / "build_receipt.json", receipt)
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a separate v7 Top-150 candidate package with issuer-document-backed TPEx employee-cash bonus labels.")
    parser.add_argument("--parent", type=Path, default=DEFAULT_PARENT)
    parser.add_argument("--stock-open-source", type=Path, default=DEFAULT_STOCK_OPEN_SOURCE)
    parser.add_argument("--source-receipt", type=Path, default=DEFAULT_SOURCE_RECEIPT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    try:
        receipt = build(args.parent, args.stock_open_source, args.source_receipt, args.output_dir)
    except (BundleError, OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise SystemExit(f"build_failed:{exc}") from exc
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
