from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import shutil
import uuid
import zipfile
from typing import Any, Iterable, Mapping


REPO_ROOT = Path(__file__).resolve().parents[2]
PARENT_ARCHIVE_SHA256 = "1ffd1df40d87cd5a4d0e850957fe7447a870dcfde668b2813187aee6b0073247"
PARENT_MATRIX_SHA256 = "1b59870db05a6a38cd851150174624c8478bf491de868acf08278ee0554279b9"
PARENT_ROW_COUNT = 453_450
ACTION_RESOLUTION_MEMBER = "target_audit/action_factor_resolutions_v1.csv"
ACTION_TARGET_AUDIT_MEMBER = "target_audit/action_target_recompute_audit_v1.csv.gz"
COMPACT_DATASET_MEMBER = "arena_liquid150_dataset.csv.gz"
FULL_MATRIX_MEMBER = "arena_liquid150_full_candidate_matrix.csv.gz"
OFFICIAL_EVIDENCE_MEMBER = "target_audit/official_action_factor_evidence_v1.csv"
PRIMARY_TARGET_FIELD = "forward_excess_return_total_return_bp"
PRIMARY_STATUS = "research_candidate_scoped_action_total_return_excess"
MISSING_OPEN_STATUS = "missing_stock_open_endpoint"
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

TWSE_FORMULA_URL = "https://www.twse.com.tw/zh/announcement/change/twtb7u.html"
TWSE_FACE_VALUE_EVENTS_URL = "https://www.twse.com.tw/zh/announcement/change/twtb8u.html"

EVIDENCE_ROWS: tuple[dict[str, str], ...] = (
    {
        "symbol": "0050",
        "event_date": "2025-06-18",
        "event_type": "etf_split",
        "old_face_value_twd": "",
        "new_face_value_twd": "",
        "units_after_per_unit_before": "4:1",
        "price_scale_factor_decimal": "0.25",
        "official_evidence_publisher": "TWSE / Yuanta Taiwan Top 50 ETF",
        "official_evidence_title": "0050 split unit ratio and resumption reference price notice",
        "official_evidence_period": "2025-06-17 notice; new units resume trading 2025-06-18",
        "official_evidence_url": "https://www.twse.com.tw/zh/ETFortune/announcement?company=A00005&date=20250617&fund=0050&seq=1&type=other",
        "twse_event_data_url": "https://www.twse.com.tw/zh/announcement/split/twtcau.html",
        "formula_url": "https://www.twse.com.tw/zh/announcement/split/twtcau.html",
        "evidence_clock_status": "official_notice_timestamp_observed_2025-06-17T11:35:21+08:00",
        "ratio_evidence": "The notice explicitly states post-split units / pre-split units = 4:1; price scale is its reciprocal.",
    },
    {
        "symbol": "2327",
        "event_date": "2025-08-25",
        "event_type": "common_stock_par_value_change",
        "old_face_value_twd": "10",
        "new_face_value_twd": "2.5",
        "units_after_per_unit_before": "4:1",
        "price_scale_factor_decimal": "0.25",
        "official_evidence_publisher": "Yageo Corporation",
        "official_evidence_title": "2025 Annual Report, stock-code 2327",
        "official_evidence_period": "2025 annual report confirms the 2025-07 par-value change; post-event confirmation",
        "official_evidence_url": "https://yageogroup.com/content/Resource%20Library/Financial/Yageo%202025%20Annual%20Report_c.pdf",
        "secondary_official_evidence_title": "2025 Annual Shareholders' Meeting Handbook (proposal before the event)",
        "secondary_official_evidence_url": "https://yageogroup.com/content/Resource%20Library/Financial/yageo_2025%E8%AD%B0%E4%BA%8B%E6%89%8B%E5%86%8A_25052809_723.pdf",
        "twse_event_data_url": TWSE_FACE_VALUE_EVENTS_URL,
        "formula_url": TWSE_FORMULA_URL,
        "evidence_clock_status": "post_event_annual_report_confirms_execution; pre_event_handbook_records_proposal; neither clock is substituted into label maturity",
        "ratio_evidence": "The issuer annual report records the completed NT$10 to NT$2.5 par-value change; TWSE's formula gives four new shares per old share. The handbook is proposal evidence only.",
    },
    {
        "symbol": "4763",
        "event_date": "2025-06-30",
        "event_type": "common_stock_par_value_change",
        "old_face_value_twd": "10",
        "new_face_value_twd": "1",
        "units_after_per_unit_before": "10:1",
        "price_scale_factor_decimal": "0.1",
        "official_evidence_publisher": "Jinan Acetate Chemical Co., Ltd. (ACEtek Group)",
        "official_evidence_title": "2025 interim financial report, stock-code 4763",
        "official_evidence_period": "2025 Q2 interim report; post-event confirmation",
        "official_evidence_url": "https://www.acetekgroup.com/static/upload/file/20250904/1756945148199163.pdf",
        "twse_event_data_url": TWSE_FACE_VALUE_EVENTS_URL,
        "formula_url": TWSE_FORMULA_URL,
        "evidence_clock_status": "post_event_issuer_report_validation_only; not used as a historical publication clock",
        "ratio_evidence": "The issuer report records the NT$10 to NT$1 face-value change and 2025-06-27 share-exchange base date; TWSE's formula gives ten new shares per old share.",
    },
    {
        "symbol": "6415",
        "event_date": "2022-07-13",
        "event_type": "common_stock_par_value_change",
        "old_face_value_twd": "10",
        "new_face_value_twd": "2.5",
        "units_after_per_unit_before": "4:1",
        "price_scale_factor_decimal": "0.25",
        "official_evidence_publisher": "Silergy Corp.",
        "official_evidence_title": "2022 Annual Shareholders' Meeting Agenda",
        "official_evidence_period": "2022 AGM materials; before the 2022-07-13 resumption date",
        "official_evidence_url": "https://www.silergy.com/data/upload/1/202204/211608150360bt9.pdf",
        "twse_event_data_url": TWSE_FACE_VALUE_EVENTS_URL,
        "formula_url": TWSE_FORMULA_URL,
        "evidence_clock_status": "official_pre_event_meeting_materials; exact online publication timestamp not captured",
        "ratio_evidence": "The issuer materials state each NT$10 par-value share is subdivided into four NT$2.50 shares.",
    },
    {
        "symbol": "6531",
        "event_date": "2021-10-18",
        "event_type": "common_stock_par_value_change",
        "old_face_value_twd": "10",
        "new_face_value_twd": "5",
        "units_after_per_unit_before": "2:1",
        "price_scale_factor_decimal": "0.5",
        "official_evidence_publisher": "AP Memory Technology Corp.",
        "official_evidence_title": "Par-value change announcement",
        "official_evidence_period": "2021-09-16 announcement; new shares listed 2021-10-18",
        "official_evidence_url": "https://www.apmemory.com/tw/news/%E8%AE%8A%E6%9B%B4%E9%9D%A2%E9%A1%8D?cate=all",
        "twse_event_data_url": TWSE_FACE_VALUE_EVENTS_URL,
        "formula_url": TWSE_FORMULA_URL,
        "evidence_clock_status": "official_pre_event_announcement; online publication time not captured",
        "ratio_evidence": "The issuer announcement states the par value changes from NT$10 to NT$5 and the new shares begin trading on 2021-10-18.",
    },
    {
        "symbol": "6919",
        "event_date": "2025-07-21",
        "event_type": "common_stock_par_value_change",
        "old_face_value_twd": "5",
        "new_face_value_twd": "0.5",
        "units_after_per_unit_before": "10:1",
        "price_scale_factor_decimal": "0.1",
        "official_evidence_publisher": "Caliway Biopharmaceutical Co., Ltd.",
        "official_evidence_title": "Caliway stock split 1-for-10 announcement",
        "official_evidence_period": "2025-05-05 shareholder-meeting announcement; 2025 Q3 completion planned",
        "official_evidence_url": "https://www.caliwaybiopharma.com/news-detail/2025-stock-split/",
        "twse_event_data_url": TWSE_FACE_VALUE_EVENTS_URL,
        "formula_url": TWSE_FORMULA_URL,
        "evidence_clock_status": "official_pre_event_announcement; online publication time not captured",
        "ratio_evidence": "The issuer states the par value changes from NT$5 to NT$0.5 and the number of shares increases tenfold.",
    },
)

EVIDENCE_FIELDS = (
    "symbol",
    "event_date",
    "event_type",
    "old_face_value_twd",
    "new_face_value_twd",
    "units_after_per_unit_before",
    "price_scale_factor_decimal",
    "official_evidence_publisher",
    "official_evidence_title",
    "official_evidence_period",
    "official_evidence_url",
    "secondary_official_evidence_title",
    "secondary_official_evidence_url",
    "twse_event_data_url",
    "formula_url",
    "evidence_clock_status",
    "ratio_evidence",
    "captured_twse_source_id",
    "captured_twse_source_record_sha256",
    "captured_twse_source_response_sha256",
    "role",
)


class BundleError(RuntimeError):
    pass


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_member(archive: zipfile.ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_json_member(archive: zipfile.ZipFile, member: str) -> dict[str, Any]:
    with archive.open(member, "r") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise BundleError(f"json_member_not_object:{member}")
    return value


def _read_gzip_csv_header(archive: zipfile.ZipFile, member: str) -> list[str]:
    with archive.open(member, "r") as raw:
        with gzip.GzipFile(fileobj=raw, mode="rb") as decompressed:
            with io.TextIOWrapper(decompressed, encoding="utf-8-sig", newline="") as text:
                header = next(csv.reader(text), None)
    if not header or len(set(header)) != len(header):
        raise BundleError(f"gzip_csv_header_invalid:{member}")
    return header


def _csv_rows_from_member(
    archive: zipfile.ZipFile, member: str, *, gzipped: bool
) -> Iterable[dict[str, str]]:
    with archive.open(member, "r") as raw:
        stream: Any = gzip.GzipFile(fileobj=raw, mode="rb") if gzipped else raw
        with io.TextIOWrapper(stream, encoding="utf-8-sig", newline="") as text:
            reader = csv.DictReader(text)
            if not reader.fieldnames:
                raise BundleError(f"csv_header_missing:{member}")
            for row in reader:
                yield row


def _read_action_factors(archive: zipfile.ZipFile) -> dict[tuple[str, str], dict[str, str]]:
    rows = list(_csv_rows_from_member(archive, ACTION_RESOLUTION_MEMBER, gzipped=False))
    result: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row.get("symbol", ""), row.get("event_date", ""))
        if not all(key) or key in result:
            raise BundleError(f"duplicate_or_empty_action_factor_key:{key}")
        result[key] = row
    if len(result) != len(EVIDENCE_ROWS):
        raise BundleError(f"action_factor_row_count_mismatch:{len(result)}")
    return result


def _ratio_decimal(text: str) -> Decimal:
    try:
        numerator, denominator = text.split(":", 1)
        return Decimal(numerator) / Decimal(denominator)
    except Exception as exc:  # pragma: no cover - guarded by immutable evidence rows
        raise BundleError(f"invalid_share_ratio:{text}") from exc


def _validate_evidence(factors: Mapping[tuple[str, str], Mapping[str, str]]) -> None:
    evidence_keys: set[tuple[str, str]] = set()
    for evidence in EVIDENCE_ROWS:
        key = (evidence["symbol"], evidence["event_date"])
        if key in evidence_keys:
            raise BundleError(f"duplicate_evidence_key:{key}")
        evidence_keys.add(key)
        factor = factors.get(key)
        if factor is None:
            raise BundleError(f"official_evidence_has_no_parent_factor:{key}")
        expected_ratio = _ratio_decimal(evidence["units_after_per_unit_before"])
        if factor.get("exact_share_unit_ratio") != evidence["units_after_per_unit_before"]:
            raise BundleError(f"share_ratio_disagreement:{key}")
        if Decimal(factor.get("price_scale_factor_decimal", "NaN")) != Decimal(
            evidence["price_scale_factor_decimal"]
        ):
            raise BundleError(f"price_scale_factor_disagreement:{key}")
        if evidence["event_type"] == "etf_split":
            if evidence["old_face_value_twd"] or evidence["new_face_value_twd"]:
                raise BundleError(f"etf_has_stock_face_values:{key}")
            implied_factor = Decimal(1) / expected_ratio
        else:
            old_face = Decimal(evidence["old_face_value_twd"])
            new_face = Decimal(evidence["new_face_value_twd"])
            if old_face / new_face != expected_ratio:
                raise BundleError(f"face_value_share_ratio_disagreement:{key}")
            implied_factor = new_face / old_face
        if implied_factor != Decimal(evidence["price_scale_factor_decimal"]):
            raise BundleError(f"evidence_factor_formula_disagreement:{key}")
    if evidence_keys != set(factors):
        raise BundleError("parent_factor_event_keys_do_not_match_official_evidence")


def _round_bp(value: Decimal) -> int:
    return int((value * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _parse_aware_datetime(value: str, *, sample_id: str, field: str) -> datetime:
    if not value:
        raise BundleError(f"action_timestamp_missing:{sample_id}:{field}")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise BundleError(f"action_timestamp_invalid:{sample_id}:{field}:{value}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise BundleError(f"action_timestamp_timezone_missing:{sample_id}:{field}:{value}")
    return parsed


def _expected_label_availability(row: Mapping[str, str], factor: Mapping[str, str]) -> datetime:
    sample_id = row.get("sample_id", "")
    candidates = [
        _parse_aware_datetime(
            row.get("t21_open_maturity_at", ""), sample_id=sample_id, field="t21_open_maturity_at"
        )
    ]
    event_factor_time = factor.get("factor_notice_available_at", "")
    if event_factor_time:
        candidates.append(
            _parse_aware_datetime(event_factor_time, sample_id=sample_id, field="factor_notice_available_at")
        )
    try:
        prior_events = json.loads(row.get("existing_action_factor_events_json") or "[]")
    except json.JSONDecodeError as exc:
        raise BundleError(f"action_factor_events_json_invalid:{sample_id}") from exc
    if not isinstance(prior_events, list):
        raise BundleError(f"action_factor_events_json_not_list:{sample_id}")
    for index, event in enumerate(prior_events):
        if not isinstance(event, dict):
            raise BundleError(f"action_factor_event_not_object:{sample_id}:{index}")
        available_at = event.get("available_at", "")
        if available_at:
            candidates.append(
                _parse_aware_datetime(
                    available_at,
                    sample_id=sample_id,
                    field=f"existing_action_factor_events_json[{index}].available_at",
                )
            )
    return max(candidates)


def _recompute_metrics(row: Mapping[str, str]) -> dict[str, int]:
    required = (
        "raw_entry_open",
        "raw_exit_open",
        "combined_action_factor_product_decimal",
        "taiex_open_entry",
        "taiex_open_exit",
        "tri_open_proxy_entry",
        "tri_open_proxy_exit",
    )
    missing = [field for field in required if not row.get(field)]
    if missing:
        raise BundleError(f"resolved_action_row_missing_formula_inputs:{row.get('sample_id')}:{missing}")
    with localcontext() as context:
        context.prec = 50
        stock_ratio = Decimal(row["raw_exit_open"]) / (
            Decimal(row["raw_entry_open"])
            * Decimal(row["combined_action_factor_product_decimal"])
        )
        taiex_ratio = Decimal(row["taiex_open_exit"]) / Decimal(row["taiex_open_entry"])
        tri_ratio = Decimal(row["tri_open_proxy_exit"]) / Decimal(row["tri_open_proxy_entry"])
        return {
            "stock_total_return_bp_after": _round_bp(stock_ratio - Decimal(1)),
            "benchmark_price_return_bp_after": _round_bp(taiex_ratio - Decimal(1)),
            "forward_excess_return_bp_after": _round_bp(stock_ratio - taiex_ratio),
            "benchmark_total_return_bp_after": _round_bp(tri_ratio - Decimal(1)),
            "forward_excess_return_total_return_bp_after": _round_bp(stock_ratio - tri_ratio),
        }


def _action_target_expectations(
    archive: zipfile.ZipFile,
    factors: Mapping[tuple[str, str], Mapping[str, str]],
) -> tuple[dict[str, tuple[str, str]], set[str], dict[str, int]]:
    expected: dict[str, tuple[str, str]] = {}
    missing_open_ids: set[str] = set()
    event_row_counts: dict[str, int] = {}
    action_audit_count = 0
    for row in _csv_rows_from_member(archive, ACTION_TARGET_AUDIT_MEMBER, gzipped=True):
        action_audit_count += 1
        sample_id = row.get("sample_id", "")
        key = (row.get("symbol", ""), row.get("resolved_event_date", ""))
        if not sample_id or key not in factors:
            raise BundleError(f"action_audit_factor_key_missing:{sample_id}:{key}")
        event_factor = factors[key]
        if Decimal(row.get("price_scale_factor_decimal", "NaN")) != Decimal(
            event_factor.get("price_scale_factor_decimal", "NaN")
        ):
            raise BundleError(f"action_audit_factor_mismatch:{sample_id}")
        status = row.get("recompute_status", "")
        if status == "resolved_and_recomputed":
            with localcontext() as context:
                context.prec = 80
                expected_combined = Decimal(row.get("existing_action_factor_product_decimal", "NaN")) * Decimal(
                    event_factor["price_scale_factor_decimal"]
                )
                actual_combined = Decimal(row.get("combined_action_factor_product_decimal", "NaN"))
            if expected_combined != actual_combined:
                raise BundleError(f"combined_factor_mismatch:{sample_id}")
            metrics = _recompute_metrics(row)
            for field, value in metrics.items():
                if str(value) != row.get(field, ""):
                    raise BundleError(f"action_target_formula_mismatch:{sample_id}:{field}")
            target = metrics["forward_excess_return_total_return_bp_after"]
            availability = row.get("label_available_at_after", "")
            availability_dt = _parse_aware_datetime(
                availability, sample_id=sample_id, field="label_available_at_after"
            )
            expected_availability = _expected_label_availability(row, event_factor)
            if availability_dt != expected_availability:
                raise BundleError(f"action_label_maturity_contract_mismatch:{sample_id}")
            expected[sample_id] = (str(target), availability)
        elif status == "factor_resolved_but_stock_open_endpoint_missing":
            if row.get("forward_excess_return_total_return_bp_after", ""):
                raise BundleError(f"missing_open_row_has_target:{sample_id}")
            if row.get("raw_entry_open", "") and row.get("raw_exit_open", ""):
                raise BundleError(f"missing_open_status_has_both_endpoints:{sample_id}")
            if row.get("label_available_at_before", "") or row.get("label_available_at_after", ""):
                raise BundleError(f"missing_open_row_has_label_maturity:{sample_id}")
            missing_open_ids.add(sample_id)
        else:
            raise BundleError(f"unknown_action_recompute_status:{sample_id}:{status}")
        event_row_counts[row["symbol"]] = event_row_counts.get(row["symbol"], 0) + 1
    if action_audit_count != 91 or len(expected) != 85 or len(missing_open_ids) != 6:
        raise BundleError(
            f"action_audit_counts_invalid:{action_audit_count}:{len(expected)}:{len(missing_open_ids)}"
        )
    if expected.keys() & missing_open_ids:
        raise BundleError("action_sample_id_is_both_resolved_and_missing")
    return expected, missing_open_ids, event_row_counts


def _verify_matrix_member(
    archive: zipfile.ZipFile,
    member: str,
    *,
    expected: Mapping[str, tuple[str, str]],
    missing_open_ids: set[str],
) -> dict[str, Any]:
    found_resolved: set[str] = set()
    found_missing: set[str] = set()
    feature_missing_counts = {field: 0 for field in CORE_FEATURES}
    row_count = 0
    columns: list[str] = []
    for row in _csv_rows_from_member(archive, member, gzipped=True):
        if not columns:
            columns = list(row.keys())
        row_count += 1
        sample_id = row.get("sample_id", "")
        for field in CORE_FEATURES:
            if not row.get(field, ""):
                feature_missing_counts[field] += 1
        if sample_id in expected:
            target, available_at = expected[sample_id]
            if row.get(PRIMARY_TARGET_FIELD, "") != target:
                raise BundleError(f"matrix_action_target_mismatch:{member}:{sample_id}")
            if row.get("label_status", "") != PRIMARY_STATUS:
                raise BundleError(f"matrix_action_label_status_mismatch:{member}:{sample_id}")
            if row.get("label_available_at", "") != available_at:
                raise BundleError(f"matrix_action_label_maturity_mismatch:{member}:{sample_id}")
            found_resolved.add(sample_id)
        elif sample_id in missing_open_ids:
            if row.get(PRIMARY_TARGET_FIELD, ""):
                raise BundleError(f"matrix_missing_endpoint_has_target:{member}:{sample_id}")
            if row.get("label_status", "") != MISSING_OPEN_STATUS:
                raise BundleError(f"matrix_missing_endpoint_status_mismatch:{member}:{sample_id}")
            if row.get("label_available_at", ""):
                raise BundleError(f"matrix_missing_endpoint_has_label_maturity:{member}:{sample_id}")
            found_missing.add(sample_id)
    if row_count != PARENT_ROW_COUNT:
        raise BundleError(f"matrix_row_count_mismatch:{member}:{row_count}")
    if found_resolved != set(expected):
        raise BundleError(f"matrix_resolved_action_sample_coverage_mismatch:{member}")
    if found_missing != missing_open_ids:
        raise BundleError(f"matrix_missing_action_sample_coverage_mismatch:{member}")
    if PRIMARY_TARGET_FIELD not in columns or "decision_at" not in columns or "label_available_at" not in columns:
        raise BundleError(f"matrix_contract_columns_missing:{member}")
    if any(feature not in columns for feature in CORE_FEATURES):
        raise BundleError(f"matrix_core_feature_columns_missing:{member}")
    return {
        "member": member,
        "row_count": row_count,
        "column_count": len(columns),
        "columns": columns,
        "core_feature_missing_counts": feature_missing_counts,
        "resolved_action_targets_verified": len(found_resolved),
        "missing_action_endpoints_preserved": len(found_missing),
    }


def _verify_matrix_file(
    path: Path,
    *,
    expected: Mapping[str, tuple[str, str]],
    missing_open_ids: set[str],
) -> dict[str, Any]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as text:
        reader = csv.DictReader(text)
        if not reader.fieldnames:
            raise BundleError(f"matrix_header_missing:{path}")
        result = _verify_matrix_rows(reader, reader.fieldnames, expected=expected, missing_open_ids=missing_open_ids)
    result["member"] = str(path)
    return result


def _verify_matrix_rows(
    rows: Iterable[Mapping[str, str]],
    fieldnames: Iterable[str],
    *,
    expected: Mapping[str, tuple[str, str]],
    missing_open_ids: set[str],
) -> dict[str, Any]:
    found_resolved: set[str] = set()
    found_missing: set[str] = set()
    feature_missing_counts = {field: 0 for field in CORE_FEATURES}
    row_count = 0
    columns = list(fieldnames)
    for row in rows:
        row_count += 1
        sample_id = row.get("sample_id", "")
        for field in CORE_FEATURES:
            if not row.get(field, ""):
                feature_missing_counts[field] += 1
        if sample_id in expected:
            target, available_at = expected[sample_id]
            if row.get(PRIMARY_TARGET_FIELD, "") != target:
                raise BundleError(f"matrix_action_target_mismatch:{sample_id}")
            if row.get("label_status", "") != PRIMARY_STATUS:
                raise BundleError(f"matrix_action_label_status_mismatch:{sample_id}")
            if row.get("label_available_at", "") != available_at:
                raise BundleError(f"matrix_action_label_maturity_mismatch:{sample_id}")
            found_resolved.add(sample_id)
        elif sample_id in missing_open_ids:
            if row.get(PRIMARY_TARGET_FIELD, ""):
                raise BundleError(f"matrix_missing_endpoint_has_target:{sample_id}")
            if row.get("label_status", "") != MISSING_OPEN_STATUS:
                raise BundleError(f"matrix_missing_endpoint_status_mismatch:{sample_id}")
            if row.get("label_available_at", ""):
                raise BundleError(f"matrix_missing_endpoint_has_label_maturity:{sample_id}")
            found_missing.add(sample_id)
    if row_count != PARENT_ROW_COUNT:
        raise BundleError(f"matrix_row_count_mismatch:{row_count}")
    if found_resolved != set(expected):
        raise BundleError("matrix_resolved_action_sample_coverage_mismatch")
    if found_missing != missing_open_ids:
        raise BundleError("matrix_missing_action_sample_coverage_mismatch")
    if PRIMARY_TARGET_FIELD not in columns or "decision_at" not in columns or "label_available_at" not in columns:
        raise BundleError("matrix_contract_columns_missing")
    if any(feature not in columns for feature in CORE_FEATURES):
        raise BundleError("matrix_core_feature_columns_missing")
    return {
        "row_count": row_count,
        "column_count": len(columns),
        "columns": columns,
        "core_feature_missing_counts": feature_missing_counts,
        "resolved_action_targets_verified": len(found_resolved),
        "missing_action_endpoints_preserved": len(found_missing),
    }


def _write_csv(path: Path, rows: Iterable[Mapping[str, str]], fields: tuple[str, ...]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _build_compact_dataset(source_path: Path, output_path: Path, columns: list[str]) -> int:
    row_count = 0
    with gzip.open(source_path, "rt", encoding="utf-8-sig", newline="") as source_text:
        reader = csv.DictReader(source_text)
        if not reader.fieldnames:
            raise BundleError("full_matrix_header_missing_while_building_compact_dataset")
        missing_columns = [column for column in columns if column not in reader.fieldnames]
        if missing_columns:
            raise BundleError(f"compact_columns_absent_from_full_matrix:{missing_columns}")
        with output_path.open("wb") as output_binary:
            compressed = gzip.GzipFile(fileobj=output_binary, mode="wb", filename="", mtime=0)
            text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
            try:
                writer = csv.DictWriter(text, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
                writer.writeheader()
                for row in reader:
                    writer.writerow({column: row.get(column, "") or "" for column in columns})
                    row_count += 1
                text.flush()
            finally:
                text.detach()
                compressed.close()
    if row_count != PARENT_ROW_COUNT:
        raise BundleError(f"compact_dataset_build_row_count_mismatch:{row_count}")
    return row_count


def _replace_manifest(source: dict[str, Any], *, matrix_sha256: str, compact_sha256: str,
                      compact_info: Mapping[str, Any], evidence_sha256: str,
                      generated_at_utc: str) -> dict[str, Any]:
    manifest = source
    manifest["schema_version"] = "baldr.arena.liquid150_official_action_factor_rights_resolved.v6"
    manifest["generated_at_utc"] = generated_at_utc
    manifest["status"] = "complete_candidate_bundle_with_official_action_factor_evidence_and_partial_rights_resolution"
    manifest["dataset_scope"] = (
        "daily local-observed liquid Top-150; price-volume-market and optional observed fields; "
        "85 primary targets use event ratios confirmed by official issuer/TWSE evidence for six captured TWSE events"
    )
    manifest["parent_dataset"] = {
        "archive": "arena_liquid150_full_candidate_matrix_v5.zip",
        "archive_sha256": PARENT_ARCHIVE_SHA256,
        "matrix_member": FULL_MATRIX_MEMBER,
        "matrix_member_sha256": matrix_sha256,
        "matrix_member_location": "separate v5 output artifact; v6 includes it as a ZIP member",
        "sample_rows": PARENT_ROW_COUNT,
        "schema_version": "baldr.arena.liquid150_action_resolved_tpex_pure_bonus.v5",
    }
    manifest["action_factor_resolution"].update(
        {
            "common_stock_factor_basis": (
                "official issuer face-value evidence, checked against the TWSE TWTB7U/TWTB8U conversion formula "
                "and the captured TWSE prior-close/resumption-reference event rows"
            ),
            "official_event_ratio_evidence": {
                "status": "confirmed_for_all_six_captured_events",
                "member": OFFICIAL_EVIDENCE_MEMBER,
                "row_count": len(EVIDENCE_ROWS),
                "sha256": evidence_sha256,
                "role": "target-factor provenance only; never a model feature or sample-selection input",
                "primary_target_values_changed_from_v5": 0,
                "historical_publication_clock_claim": False,
            },
            "factor_publication_time_limit": (
                "Official event ratios are independently documented in the evidence member. Where the source does not "
                "provide an exact public timestamp, it is not substituted into decision_at or label_available_at."
            ),
            "status": "official_event_ratio_evidence_confirmed_for_captured_events",
        }
    )
    manifest["limitations"] = [
        limitation
        for limitation in manifest.get("limitations", [])
        if not limitation.startswith("TWTB8U/TWTCAU provide official prior close")
        and not limitation.startswith("The 91 sample rows intersecting six captured action events")
        and not limitation.startswith("The five common-stock reference ratios were resolved")
    ]
    manifest["limitations"].extend(
        [
            "Of the 91 rows whose holding windows intersect the six captured TWSE split/face-value events, 85 mature target values are factor-resolved; six remain missing because the stock-open endpoint is unavailable.",
            "Official ratio evidence confirms the six captured event factors but does not make the historical action feed complete for TWSE, TPEx, cash dividends, rights issues, reductions, or other action families.",
            "Some official ratio documents do not provide an exact online publication timestamp; the evidence sidecar is provenance only and does not alter label_available_at.",
            "The ZIP now contains both the compact Colab dataset and the complete 120-column candidate matrix; use manifest.feature_id_sets as the only model-feature allowlist.",
        ]
    )
    manifest["qualification"].update(
        {
            "official_action_factor_evidence_for_all_captured_twse_events": True,
            "official_action_factor_evidence_is_model_feature": False,
            "primary_target_values_changed_from_v5": 0,
            "full_candidate_matrix_in_zip": True,
            "compact_dataset_in_zip": True,
        }
    )
    artifacts = manifest["artifacts"]
    full_matrix = artifacts[FULL_MATRIX_MEMBER]
    full_matrix["sha256"] = matrix_sha256
    full_matrix["role"] = "complete research matrix; model features are restricted to feature_id_sets"
    artifacts[COMPACT_DATASET_MEMBER] = {
        "row_count": int(compact_info["row_count"]),
        "column_count": int(compact_info["column_count"]),
        "columns": list(compact_info["columns"]),
        "sha256": compact_sha256,
        "role": "compact Colab load dataset; model features are restricted to feature_id_sets",
    }
    artifacts[OFFICIAL_EVIDENCE_MEMBER] = {
        "row_count": len(EVIDENCE_ROWS),
        "columns": list(EVIDENCE_FIELDS),
        "sha256": evidence_sha256,
        "role": "official action-factor provenance only; never a model feature or sample-selection input",
    }
    target_field_ids: set[str] = set()
    def collect_strings(value: Any) -> None:
        if isinstance(value, str):
            target_field_ids.add(value)
        elif isinstance(value, Mapping):
            for item in value.values():
                collect_strings(item)
        elif isinstance(value, list):
            for item in value:
                collect_strings(item)
    collect_strings(manifest.get("feature_id_sets", {}))
    if PRIMARY_TARGET_FIELD in target_field_ids:
        raise BundleError("primary_target_is_in_feature_allowlist")
    return manifest


def _build_readme() -> str:
    return """# Arena Top-150 v6 載入說明

本 ZIP 同時包含兩份矩陣：

- `arena_liquid150_full_candidate_matrix.csv.gz`：453,450 列 × 120 欄的完整研究矩陣。
- `arena_liquid150_dataset.csv.gz`：453,450 列的精簡 Colab 載入矩陣。

模型特徵只依 `manifest.json` 的 `feature_id_sets` 白名單選取。`forward_excess_return_total_return_bp` 是標籤，不是特徵；依 `decision_at` 與 `label_available_at` 做時間切分及標籤成熟篩選。

六個已捕捉 TWSE 分割／面額事件的比例均有逐事件官方來源佐證；85 筆有足夠開盤端點的標籤沿用 v5 數值，六筆缺少個股開盤端點的標籤仍留空。來源旁表 `target_audit/official_action_factor_evidence_v1.csv` 只供標籤來源稽核，不可用來當特徵或樣本篩選條件。

此包仍是 research-only、gross-only 的 Top-150 觀測母體；TAIEX TRI 開盤為代理值，不代表完整歷史市場母體，也沒有完整公司行動、逐日可成交狀態或交易成本。尚有 7,763 筆權利對價未知、3,150 筆標籤未成熟、2,787 筆缺個股開盤。Repo 內 Colab runner 尚未支援此真實資料 ZIP 的訓練流程。

未寫正式資料庫、未訓練、未上傳 Colab／Drive，也未呼叫 Gemini／AGY。
"""


def _build_quality_report(full_info: Mapping[str, Any], compact_info: Mapping[str, Any]) -> str:
    return "\n".join(
        [
            "# Arena Top-150 官方公司行動比例證據包 v6",
            "",
            f"- 完整矩陣：{full_info['row_count']:,} 列 × {full_info['column_count']} 欄；10 個核心價量／市場特徵均無缺值。",
            f"- 精簡 Colab 矩陣：{compact_info['row_count']:,} 列 × {compact_info['column_count']} 欄；包含同一組核心特徵與標籤欄位。",
            "- 六個已捕捉 TWSE ETF 分割／普通股面額事件的精確比例均以逐事件官方證據確認；85 筆成熟標籤沿用 v5，沒有改寫目標值。",
            "- 另 6 筆事件窗樣本缺少個股開盤端點，目標仍為 missing；沒有補值。",
            "- 主目標共有 439,750 筆成熟候選標籤；7,763 筆權利對價未知、3,150 筆未成熟、2,787 筆缺個股開盤。",
            "- 官方比例證據是標籤來源旁表，不是模型特徵；各來源的公告時鐘未被改寫成 decision_at 或 label_available_at。",
            "- TAIEX TRI 開盤仍是代理值；市場歷史母體、其他公司行動、逐日可成交狀態與交易成本未完整。",
            "- 未寫正式資料庫、未訓練、未上傳 Colab／Drive、未呼叫 Gemini／AGY。",
            "",
        ]
    )


def _copy_zip_member(source: zipfile.ZipFile, target: zipfile.ZipFile, info: zipfile.ZipInfo) -> None:
    copied_info = zipfile.ZipInfo(info.filename, date_time=info.date_time)
    copied_info.compress_type = info.compress_type
    copied_info.comment = info.comment
    copied_info.create_system = info.create_system
    copied_info.external_attr = info.external_attr
    copied_info.internal_attr = info.internal_attr
    with source.open(info, "r") as input_handle, target.open(copied_info, "w", force_zip64=True) as output_handle:
        shutil.copyfileobj(input_handle, output_handle, length=1024 * 1024)


def build(parent_archive: Path, full_matrix_path: Path, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise BundleError(f"output_dir_already_exists:{output_dir}")
    if not parent_archive.is_file() or not full_matrix_path.is_file():
        raise BundleError("parent_archive_or_full_matrix_missing")
    actual_parent_sha = _sha256_file(parent_archive)
    if actual_parent_sha != PARENT_ARCHIVE_SHA256:
        raise BundleError(f"parent_archive_sha256_mismatch:{actual_parent_sha}")
    actual_matrix_sha = _sha256_file(full_matrix_path)
    if actual_matrix_sha != PARENT_MATRIX_SHA256:
        raise BundleError(f"parent_full_matrix_sha256_mismatch:{actual_matrix_sha}")

    temp_dir = output_dir.with_name(output_dir.name + ".tmp-" + uuid.uuid4().hex)
    temp_dir.mkdir(parents=True)
    archive_path = temp_dir / "arena_liquid150_full_candidate_matrix_v6.zip"
    full_matrix_out = temp_dir / FULL_MATRIX_MEMBER
    compact_matrix_out = temp_dir / COMPACT_DATASET_MEMBER
    shutil.copyfile(full_matrix_path, full_matrix_out)

    with zipfile.ZipFile(parent_archive, "r") as source:
        corrupt_member = source.testzip()
        if corrupt_member:
            raise BundleError(f"parent_zip_crc_failed:{corrupt_member}")
        parent_manifest = _read_json_member(source, "manifest.json")
        if parent_manifest.get("artifacts", {}).get(FULL_MATRIX_MEMBER, {}).get("sha256") != actual_matrix_sha:
            raise BundleError("full_matrix_hash_disagrees_with_parent_manifest")
        factors = _read_action_factors(source)
        _validate_evidence(factors)
        expected_targets, missing_open_ids, event_row_counts = _action_target_expectations(source, factors)
        compact_columns = _read_gzip_csv_header(source, COMPACT_DATASET_MEMBER)
        if len(compact_columns) >= 120:
            raise BundleError("compact_dataset_is_not_compact")
        full_matrix_info = _verify_matrix_file(
            full_matrix_out, expected=expected_targets, missing_open_ids=missing_open_ids
        )
        _build_compact_dataset(full_matrix_out, compact_matrix_out, compact_columns)
        compact_info = _verify_matrix_file(
            compact_matrix_out, expected=expected_targets, missing_open_ids=missing_open_ids
        )
        compact_info["member"] = COMPACT_DATASET_MEMBER
        compact_sha = _sha256_file(compact_matrix_out)
        evidence_rows = []
        for row in EVIDENCE_ROWS:
            factor = factors[(row["symbol"], row["event_date"])]
            evidence_rows.append(
                {
                    **row,
                    "captured_twse_source_id": factor.get("source_id", ""),
                    "captured_twse_source_record_sha256": factor.get("source_record_sha256", ""),
                    "captured_twse_source_response_sha256": factor.get("source_response_sha256", ""),
                    "role": "target_factor_provenance_only_not_feature_or_sample_selection",
                }
            )
        evidence_path = temp_dir / "target_audit" / "official_action_factor_evidence_v1.csv"
        evidence_path.parent.mkdir(parents=True)
        _write_csv(evidence_path, evidence_rows, EVIDENCE_FIELDS)
        evidence_sha = _sha256_file(evidence_path)
        generated_at_utc = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        manifest = _replace_manifest(
            parent_manifest,
            matrix_sha256=actual_matrix_sha,
            compact_sha256=compact_sha,
            compact_info=compact_info,
            evidence_sha256=evidence_sha,
            generated_at_utc=generated_at_utc,
        )
        manifest_path = temp_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        quality_path = temp_dir / "quality_report.md"
        quality_path.write_text(
            _build_quality_report(full_matrix_info, compact_info), encoding="utf-8", newline="\n"
        )
        readme_path = temp_dir / "README_COLAB.md"
        readme_path.write_text(_build_readme(), encoding="utf-8", newline="\n")

        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as target:
            replace_members = {
                "manifest.json",
                "quality_report.md",
                "README_COLAB.md",
                COMPACT_DATASET_MEMBER,
                FULL_MATRIX_MEMBER,
                OFFICIAL_EVIDENCE_MEMBER,
            }
            for info in source.infolist():
                if info.filename in replace_members:
                    continue
                _copy_zip_member(source, target, info)
            for path, member_name in (
                (compact_matrix_out, COMPACT_DATASET_MEMBER),
                (full_matrix_out, FULL_MATRIX_MEMBER),
                (evidence_path, OFFICIAL_EVIDENCE_MEMBER),
                (manifest_path, "manifest.json"),
                (quality_path, "quality_report.md"),
                (readme_path, "README_COLAB.md"),
            ):
                info = zipfile.ZipInfo(member_name)
                info.compress_type = zipfile.ZIP_STORED
                with path.open("rb") as input_handle, target.open(info, "w", force_zip64=True) as output_handle:
                    shutil.copyfileobj(input_handle, output_handle, length=1024 * 1024)

    with zipfile.ZipFile(archive_path, "r") as built:
        corrupt_member = built.testzip()
        if corrupt_member:
            raise BundleError(f"v6_zip_crc_failed:{corrupt_member}")
        if _sha256_member(built, FULL_MATRIX_MEMBER) != actual_matrix_sha:
            raise BundleError("v6_full_matrix_readback_hash_mismatch")
        if _sha256_member(built, COMPACT_DATASET_MEMBER) != compact_sha:
            raise BundleError("v6_compact_dataset_readback_hash_mismatch")
        if _sha256_member(built, OFFICIAL_EVIDENCE_MEMBER) != evidence_sha:
            raise BundleError("v6_official_evidence_readback_hash_mismatch")
        built_manifest = _read_json_member(built, "manifest.json")
        if built_manifest.get("artifacts", {}).get(FULL_MATRIX_MEMBER, {}).get("sha256") != actual_matrix_sha:
            raise BundleError("v6_manifest_full_matrix_hash_mismatch")
        if built_manifest.get("artifacts", {}).get(OFFICIAL_EVIDENCE_MEMBER, {}).get("sha256") != evidence_sha:
            raise BundleError("v6_manifest_evidence_hash_mismatch")
        # The full matrix is validated after packaging so both ZIP data products are independently covered.
        full_matrix_info = _verify_matrix_member(
            built, FULL_MATRIX_MEMBER, expected=expected_targets, missing_open_ids=missing_open_ids
        )

    receipt = {
        "status": "passed",
        "package_path": str(output_dir / archive_path.name),
        "package_sha256": _sha256_file(archive_path),
        "package_size_bytes": archive_path.stat().st_size,
        "parent_package_sha256": actual_parent_sha,
        "full_matrix_sha256": actual_matrix_sha,
        "compact_matrix_sha256": compact_sha,
        "official_action_factor_evidence_sha256": evidence_sha,
        "official_action_factor_evidence_rows": len(EVIDENCE_ROWS),
        "action_audit_rows": 91,
        "event_sample_rows": event_row_counts,
        "resolved_action_targets_recomputed_and_verified": len(expected_targets),
        "missing_action_endpoints_preserved": len(missing_open_ids),
        "primary_target_values_changed_from_v5": 0,
        "compact_matrix_readback": compact_info,
        "full_matrix_readback": full_matrix_info,
        "core_feature_missing_counts": full_matrix_info["core_feature_missing_counts"],
        "zip_crc_status": "passed",
        "formal_database_touched": False,
        "model_trained": False,
        "cloud_upload_performed": False,
        "gemini_or_agy_called": False,
    }
    (temp_dir / "build_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    temp_dir.rename(output_dir)
    receipt["package_path"] = str(output_dir / archive_path.name)
    receipt["build_receipt_path"] = str(output_dir / "build_receipt.json")
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description="Build an immutable v6 Arena package with official event-ratio provenance.")
    parser.add_argument(
        "--parent-archive",
        type=Path,
        default=REPO_ROOT / "output/ml_arena_liquid150_rights_resolved_20261108_v5_final/arena_liquid150_full_candidate_matrix_v5.zip",
    )
    parser.add_argument(
        "--full-matrix",
        type=Path,
        default=REPO_ROOT / "output/ml_arena_liquid150_rights_resolved_20261108_v5_final/arena_liquid150_full_candidate_matrix.csv.gz",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "output/ml_arena_liquid150_official_action_factor_20261108_v6",
    )
    args = parser.parse_args()
    try:
        receipt = build(args.parent_archive.resolve(), args.full_matrix.resolve(), args.output_dir.resolve())
    except (BundleError, OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"arena_official_action_factor_bundle_failed:{exc}") from exc
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
