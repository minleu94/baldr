from __future__ import annotations

"""建立 TPEx 面額變更標籤重算候選旁表；不修改母包或授予標籤資格。"""

import argparse
import csv
from datetime import datetime
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
SOURCE_ARCHIVE = ROOT / "output/tpex_action_reference_candidates_20261109_v1/tpex_action_reference_candidates_v1.zip"
EVENT_WINDOW_ARCHIVE = ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1/arena_tpex_par_value_event_windows_v1.zip"
V8_ARCHIVE = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
PRICE_PATH_ARCHIVE = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_tpex_par_value_revaluation_20261109_v1"

EXPECTED_SOURCE_SHA256 = "2de7ac63af259c2332dd042e1142eb8ffdd17ac437a4bf243f648db37ba76d23"
EXPECTED_EVENT_WINDOW_SHA256 = "6a6e07a5f6ac075358858c158cb2b4040401aa672dd2104eccc385a2197ebbd5"
EXPECTED_V8_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
EXPECTED_PRICE_PATH_SHA256 = "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"

EVENT_MEMBER = "tpex_par_value_exact_event_candidates.csv"
WINDOW_MEMBER = "tpex_par_value_event_window_candidates.csv.gz"
V8_MATRIX_MEMBER = "arena_liquid150_dataset.csv.gz"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
PRICE_MEMBER = "daily_prices_raw.csv.gz"
SCHEMA = "baldr.arena.tpex_par_value_revaluation_candidates.v1"

OUTPUT_FIELDS = (
    "sample_id",
    "symbol",
    "decision_date",
    "entry_date",
    "exit_date",
    "event_date",
    "label_available_at",
    "declared_share_ratio_after_per_before",
    "par_value_before_twd",
    "par_value_after_twd",
    "price_scale_factor_applied_to_entry_price",
    "entry_stock_open_raw",
    "exit_stock_open_raw",
    "entry_taiex_price_open",
    "exit_taiex_price_open",
    "entry_taiex_total_return_open_proxy",
    "exit_taiex_total_return_open_proxy",
    "parent_stock_action_factor_product_decimal",
    "parent_stock_total_return_bp",
    "candidate_stock_total_return_bp",
    "parent_benchmark_price_return_bp",
    "candidate_benchmark_price_return_bp",
    "parent_forward_excess_return_price_index_bp",
    "candidate_forward_excess_return_price_index_bp",
    "parent_benchmark_total_return_bp",
    "candidate_benchmark_total_return_bp",
    "parent_forward_excess_return_total_return_bp",
    "candidate_forward_excess_return_total_return_bp",
    "candidate_target_delta_bp",
    "parent_label_status",
    "candidate_disposition",
    "candidate_label_eligible",
)


class BuildError(RuntimeError):
    """來源封包、日期鍵、精度或輸出契約不符合要求。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _decimal(value: object, field: str) -> Decimal:
    try:
        parsed = Decimal(str(value).strip())
    except Exception as exc:
        raise BuildError(f"invalid_decimal:{field}:{value}") from exc
    if not parsed.is_finite():
        raise BuildError(f"non_finite_decimal:{field}:{value}")
    return parsed


def _round_bp(value: Decimal) -> int:
    return int((value * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _csv_rows(archive: ZipFile, member: str, *, gzipped: bool) -> Iterable[dict[str, str]]:
    raw = archive.open(member, "r")
    if gzipped:
        binary = gzip.GzipFile(fileobj=raw, mode="rb")
    else:
        binary = raw
    text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
    try:
        reader = csv.DictReader(text)
        if not reader.fieldnames:
            raise BuildError(f"csv_header_missing:{member}")
        yield from ({str(key): str(value or "") for key, value in row.items()} for row in reader)
    finally:
        text.close()
        raw.close()


def _round_input_date(value: str, field: str) -> str:
    text = str(value or "").strip()
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date().isoformat()
    except ValueError as exc:
        raise BuildError(f"invalid_iso_date:{field}:{text}") from exc


def _write_csv_gzip(path: Path, rows: list[dict[str, str]]) -> str:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=OUTPUT_FIELDS, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    payload = gzip.compress(output.getvalue().encode("utf-8"), compresslevel=6, mtime=0)
    path.write_bytes(payload)
    return _sha256_bytes(payload)


def _member_sha(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member, "r") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _load_selected_v8(archive: ZipFile, sample_ids: set[str]) -> dict[str, dict[str, str]]:
    selected: dict[str, dict[str, str]] = {}
    for row in _csv_rows(archive, V8_MATRIX_MEMBER, gzipped=True):
        sample_id = row.get("sample_id", "")
        if sample_id in sample_ids:
            selected[sample_id] = row
    if set(selected) != sample_ids:
        raise BuildError(f"v8_sample_keys_missing:{sorted(sample_ids - set(selected))}")
    return selected


def _load_price_opens(archive: ZipFile, required_keys: set[tuple[str, str]]) -> dict[tuple[str, str], str]:
    opens: dict[tuple[str, str], str] = {}
    for row in _csv_rows(archive, PRICE_MEMBER, gzipped=True):
        key = (_round_input_date(row.get("date", ""), "daily_price.date"), row.get("symbol", ""))
        if key in required_keys:
            if key in opens:
                raise BuildError(f"duplicate_daily_open:{key}")
            if row.get("raw_ohlc_status") != "complete_positive_raw_ohlc":
                raise BuildError(f"daily_open_not_complete_positive:{key}")
            opens[key] = row.get("open_raw_unadjusted", "")
    if set(opens) != required_keys or any(_decimal(value, "stock_open") <= 0 for value in opens.values()):
        raise BuildError(f"daily_open_coverage_mismatch:{len(opens)}:{len(required_keys)}")
    return opens


def _load_benchmarks(archive: ZipFile, required_dates: set[str]) -> dict[str, dict[str, str]]:
    endpoints: dict[str, dict[str, str]] = {}
    for row in _csv_rows(archive, BENCHMARK_MEMBER, gzipped=True):
        day = _round_input_date(row.get("session_date", ""), "benchmark.session_date")
        if day in required_dates:
            if day in endpoints:
                raise BuildError(f"duplicate_benchmark_endpoint:{day}")
            endpoints[day] = row
    if set(endpoints) != required_dates:
        raise BuildError(f"benchmark_endpoint_coverage_mismatch:{sorted(required_dates - set(endpoints))}")
    return endpoints


def _build_rows() -> tuple[list[dict[str, str]], dict[str, Any]]:
    expected_hashes = (
        (SOURCE_ARCHIVE, EXPECTED_SOURCE_SHA256),
        (EVENT_WINDOW_ARCHIVE, EXPECTED_EVENT_WINDOW_SHA256),
        (V8_ARCHIVE, EXPECTED_V8_SHA256),
        (PRICE_PATH_ARCHIVE, EXPECTED_PRICE_PATH_SHA256),
    )
    input_hashes: dict[str, str] = {}
    for path, expected in expected_hashes:
        actual = _sha256_file(path)
        if actual != expected:
            raise BuildError(f"input_archive_sha256_mismatch:{path.name}:{actual}")
        input_hashes[str(path.relative_to(ROOT)).replace("\\", "/")] = actual

    with ZipFile(SOURCE_ARCHIVE) as source_archive, ZipFile(EVENT_WINDOW_ARCHIVE) as windows_archive:
        event_rows = list(_csv_rows(windows_archive, EVENT_MEMBER, gzipped=False))
        window_rows = list(_csv_rows(windows_archive, WINDOW_MEMBER, gzipped=True))
        event_matches = [row for row in event_rows if row.get("symbol") == "5314" and row.get("event_date") == "2025-03-31"]
        if len(event_matches) != 1:
            raise BuildError(f"target_event_key_count_invalid:{len(event_matches)}")
        event = event_matches[0]
        if event.get("declared_share_ratio") != "20.00000000" or event.get("par_value_before") != "10.00" or event.get("par_value_after") != "0.50":
            raise BuildError("target_event_exact_par_ratio_mismatch")
        if event.get("ratio_exactly_matches_par_values") != "true" or event.get("exact_taiex_session") != "true":
            raise BuildError("target_event_exact_source_or_session_flag_missing")
        windows = [row for row in window_rows if row.get("symbol") == "5314" and row.get("event_date") == "2025-03-31"]
        if len(windows) != 7 or len({row.get("sample_id", "") for row in windows}) != 7:
            raise BuildError(f"target_window_count_invalid:{len(windows)}")
        if any(row.get("candidate_share_factor_from_exact_par_ratio") != "20" for row in windows):
            raise BuildError("window_event_factor_mismatch")
        source_report = json.loads(windows_archive.read("report.json").decode("utf-8-sig"))
        window_manifest = json.loads(windows_archive.read("manifest.json").decode("utf-8-sig"))
        if source_report.get("source_archive_sha256") != EXPECTED_SOURCE_SHA256:
            raise BuildError("event_window_source_hash_link_mismatch")
        if source_report.get("global_source_action_coverage_complete") is not False or source_report.get("label_comparability_gate_passed") is not False:
            raise BuildError("event_window_global_gate_not_false")
        if window_manifest.get("qualification", {}).get("new_eligible_labels") != 0:
            raise BuildError("event_window_eligibility_assertion_mismatch")

    sample_ids = {row["sample_id"] for row in windows}
    required_dates = {
        _round_input_date(row["entry_date"], "window.entry_date")
        for row in windows
    } | {
        _round_input_date(row["exit_date"], "window.exit_date")
        for row in windows
    }
    required_price_keys = {
        (_round_input_date(row["entry_date"], "window.entry_date"), row["symbol"])
        for row in windows
    } | {
        (_round_input_date(row["exit_date"], "window.exit_date"), row["symbol"])
        for row in windows
    }

    with ZipFile(V8_ARCHIVE) as v8_archive, ZipFile(PRICE_PATH_ARCHIVE) as path_archive:
        parents = _load_selected_v8(v8_archive, sample_ids)
        benchmarks = _load_benchmarks(v8_archive, required_dates)
        stock_opens = _load_price_opens(path_archive, required_price_keys)
        if v8_archive.testzip() is not None or path_archive.testzip() is not None:
            raise BuildError("input_archive_crc_failure")

    factor = _decimal(event["par_value_after"], "par_value_after") / _decimal(event["par_value_before"], "par_value_before")
    declared_ratio_reciprocal = Decimal(1) / _decimal(event["declared_share_ratio"], "declared_share_ratio")
    if factor != declared_ratio_reciprocal or factor != Decimal("0.05"):
        raise BuildError(f"price_scale_factor_not_exact_reciprocal:{factor}:{declared_ratio_reciprocal}")

    outputs: list[dict[str, str]] = []
    old_reproductions = {"stock_total_return_bp": 0, "benchmark_price_return_bp": 0, "forward_excess_return_bp": 0, "benchmark_total_return_bp": 0, "forward_excess_return_total_return_bp": 0}
    for window in sorted(windows, key=lambda row: row["sample_id"]):
        sample_id = window["sample_id"]
        parent = parents[sample_id]
        if parent.get("symbol") != "5314" or parent.get("entry_date") != window.get("entry_date") or parent.get("exit_date") != window.get("exit_date"):
            raise BuildError(f"parent_window_identity_mismatch:{sample_id}")
        if parent.get("label_available_at") != window.get("label_available_at"):
            raise BuildError(f"label_maturity_mismatch:{sample_id}")
        if parent.get("label_status") != window.get("parent_label_status"):
            raise BuildError(f"label_status_mismatch:{sample_id}")
        if Decimal(parent.get("stock_action_factor_product_decimal", "NaN")) != Decimal(1):
            raise BuildError(f"unexpected_parent_action_factor:{sample_id}")
        if parent.get("action_event_count_holding20") != "0":
            raise BuildError(f"unexpected_parent_action_count:{sample_id}")

        entry_date = _round_input_date(window["entry_date"], "window.entry_date")
        exit_date = _round_input_date(window["exit_date"], "window.exit_date")
        entry_open = _decimal(stock_opens[(entry_date, "5314")], "entry_stock_open")
        exit_open = _decimal(stock_opens[(exit_date, "5314")], "exit_stock_open")
        entry_bench = benchmarks[entry_date]
        exit_bench = benchmarks[exit_date]
        taiex_entry = _decimal(entry_bench["taiex_price_index_open"], "taiex_entry_open")
        taiex_exit = _decimal(exit_bench["taiex_price_index_open"], "taiex_exit_open")
        tri_entry = _decimal(entry_bench["total_return_index_open_proxy"], "tri_entry_open_proxy")
        tri_exit = _decimal(exit_bench["total_return_index_open_proxy"], "tri_exit_open_proxy")

        with localcontext() as context:
            context.prec = 50
            stock_ratio_before = exit_open / entry_open
            stock_ratio_after = exit_open / (entry_open * factor)
            taiex_ratio = taiex_exit / taiex_entry
            tri_ratio = tri_exit / tri_entry
            old_metrics = {
                "stock_total_return_bp": _round_bp(stock_ratio_before - Decimal(1)),
                "benchmark_price_return_bp": _round_bp(taiex_ratio - Decimal(1)),
                "forward_excess_return_bp": _round_bp(stock_ratio_before - taiex_ratio),
                "benchmark_total_return_bp": _round_bp(tri_ratio - Decimal(1)),
                "forward_excess_return_total_return_bp": _round_bp(stock_ratio_before - tri_ratio),
            }
            candidate_metrics = {
                "candidate_stock_total_return_bp": _round_bp(stock_ratio_after - Decimal(1)),
                "candidate_benchmark_price_return_bp": old_metrics["benchmark_price_return_bp"],
                "candidate_forward_excess_return_price_index_bp": _round_bp(stock_ratio_after - taiex_ratio),
                "candidate_benchmark_total_return_bp": old_metrics["benchmark_total_return_bp"],
                "candidate_forward_excess_return_total_return_bp": _round_bp(stock_ratio_after - tri_ratio),
            }

        expected_old = {
            "stock_total_return_bp": parent["stock_total_return_bp"],
            "benchmark_price_return_bp": parent["benchmark_price_return_bp"],
            "forward_excess_return_bp": parent["forward_excess_return_bp"],
            "benchmark_total_return_bp": parent["benchmark_total_return_bp"],
            "forward_excess_return_total_return_bp": parent["forward_excess_return_total_return_bp"],
        }
        for field, actual in old_metrics.items():
            if str(actual) != str(expected_old[field]):
                raise BuildError(f"parent_formula_reproduction_mismatch:{sample_id}:{field}:{actual}:{expected_old[field]}")
            old_reproductions[field] += 1

        values = {
            "sample_id": sample_id,
            "symbol": "5314",
            "decision_date": parent["decision_date"],
            "entry_date": entry_date,
            "exit_date": exit_date,
            "event_date": "2025-03-31",
            "label_available_at": parent["label_available_at"],
            "declared_share_ratio_after_per_before": event["declared_share_ratio"],
            "par_value_before_twd": event["par_value_before"],
            "par_value_after_twd": event["par_value_after"],
            "price_scale_factor_applied_to_entry_price": str(factor),
            "entry_stock_open_raw": str(entry_open),
            "exit_stock_open_raw": str(exit_open),
            "entry_taiex_price_open": str(taiex_entry),
            "exit_taiex_price_open": str(taiex_exit),
            "entry_taiex_total_return_open_proxy": str(tri_entry),
            "exit_taiex_total_return_open_proxy": str(tri_exit),
            "parent_stock_action_factor_product_decimal": parent["stock_action_factor_product_decimal"],
            "parent_stock_total_return_bp": str(old_metrics["stock_total_return_bp"]),
            "candidate_stock_total_return_bp": str(candidate_metrics["candidate_stock_total_return_bp"]),
            "parent_benchmark_price_return_bp": str(old_metrics["benchmark_price_return_bp"]),
            "candidate_benchmark_price_return_bp": str(candidate_metrics["candidate_benchmark_price_return_bp"]),
            "parent_forward_excess_return_price_index_bp": str(old_metrics["forward_excess_return_bp"]),
            "candidate_forward_excess_return_price_index_bp": str(candidate_metrics["candidate_forward_excess_return_price_index_bp"]),
            "parent_benchmark_total_return_bp": str(old_metrics["benchmark_total_return_bp"]),
            "candidate_benchmark_total_return_bp": str(candidate_metrics["candidate_benchmark_total_return_bp"]),
            "parent_forward_excess_return_total_return_bp": str(old_metrics["forward_excess_return_total_return_bp"]),
            "candidate_forward_excess_return_total_return_bp": str(candidate_metrics["candidate_forward_excess_return_total_return_bp"]),
            "candidate_target_delta_bp": str(candidate_metrics["candidate_forward_excess_return_total_return_bp"] - old_metrics["forward_excess_return_total_return_bp"]),
            "parent_label_status": parent["label_status"],
            "candidate_disposition": "par_value_corrected_candidate_global_action_coverage_incomplete",
            "candidate_label_eligible": "false",
        }
        outputs.append(values)

    with ZipFile(V8_ARCHIVE) as v8_archive, ZipFile(PRICE_PATH_ARCHIVE) as path_archive:
        member_hashes = {
            "v8_matrix": _member_sha(v8_archive, V8_MATRIX_MEMBER),
            "v8_benchmark_endpoints": _member_sha(v8_archive, BENCHMARK_MEMBER),
            "raw_price_path": _member_sha(path_archive, PRICE_MEMBER),
        }

    report: dict[str, Any] = {
        "schema_version": SCHEMA,
        "status": "passed_parent_formula_reproduction_and_candidate_revaluation",
        "candidate_event": {
            "symbol": "5314",
            "event_date": "2025-03-31",
            "par_value_before_twd": "10.00",
            "par_value_after_twd": "0.50",
            "explicit_share_ratio_after_per_before": "20.00000000",
            "applied_price_scale_factor": "0.05",
            "factor_derivation": "par_value_after / par_value_before; independently equals reciprocal of explicit share ratio; not inferred from rounded reference price",
        },
        "source_event_candidates": len(event_rows),
        "source_event_windows_for_target": len(windows),
        "parent_formula_reproductions": old_reproductions,
        "candidate_rows_recomputed": len(outputs),
        "parent_rows_modified": False,
        "parent_v8_archive_modified": False,
        "parent_e0_e3_bundle_modified": False,
        "source_action_coverage_complete": False,
        "label_comparability_gate_passed": False,
        "candidate_label_eligible_rows": 0,
        "label_maturity_preserved_exactly": True,
        "formal_database_written": False,
        "training_performed": False,
        "cloud_upload_performed": False,
        "input_hashes": input_hashes,
        "input_member_hashes": member_hashes,
        "warning": "Seven corrected row candidates do not close global corporate-action source coverage; values remain research-only and must not enter a qualified training set.",
    }
    return outputs, report


def build(output_dir: Path) -> dict[str, Any]:
    if output_dir.exists():
        raise BuildError(f"output_exists_create_only:{output_dir}")
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="arena_tpex_par_value_revaluation_v1.", dir=output_dir.parent))
    try:
        rows, report = _build_rows()
        data_path = stage / "tpex_par_value_revaluation_candidates.csv.gz"
        data_sha = _write_csv_gzip(data_path, rows)
        report["candidate_csv_sha256"] = data_sha
        report_path = stage / "report.json"
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        manifest = {
            "schema_version": SCHEMA,
            "archive_role": "additive_candidate_revaluation_sidecar",
            "parent_package_modified": False,
            "label_eligibility_gate": False,
            "candidate_fields": list(OUTPUT_FIELDS),
            "input_hashes": report["input_hashes"],
            "members": {
                "tpex_par_value_revaluation_candidates.csv.gz": {"sha256": data_sha, "row_count": len(rows)},
                "report.json": {"sha256": _sha256_file(report_path)},
            },
            "limitations": [
                "TPEx annual endpoint capture has no independently proven pagination or full historical completeness.",
                "This event correction does not establish global action coverage or label comparability.",
                "No qualified label is added; feature matrix, parent v8, and E0-E3 v3 remain unchanged.",
            ],
        }
        manifest_path = stage / "manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        readme = (
            "# TPEx 面額變更標籤重算候選旁表 v1\n\n"
            "本包只保存 5314／2025-03-31 面額變更命中的 7 筆標籤重算候選。官方明示面額由 NT$10 改為 NT$0.5、換股率 20；價格尺度因子為 0.05。\n\n"
            "建置時先逐筆以父 v8 的原始開盤與 benchmark 端點重現原標籤，再計算行動修正候選值。母包、E0-E3 矩陣及正式資料庫均未修改；來源行動覆蓋與標籤可比性仍未通過，因此 7 列均非 eligible。\n"
        )
        (stage / "README.md").write_text(readme, encoding="utf-8", newline="\n")
        archive_path = stage / "arena_tpex_par_value_revaluation_v1.zip"
        with ZipFile(archive_path, "w", ZIP_DEFLATED, compresslevel=6) as archive:
            for member in ("README.md", "manifest.json", "report.json", data_path.name):
                archive.write(stage / member, arcname=member)
        with ZipFile(archive_path) as archive:
            if archive.testzip() is not None:
                raise BuildError("output_zip_crc_failure")
            if set(archive.namelist()) != {"README.md", "manifest.json", "report.json", data_path.name}:
                raise BuildError("output_member_set_mismatch")
        receipt = {
            "status": "passed_parent_formula_reproduction_and_candidate_revaluation",
            "output_archive": str((output_dir / archive_path.name).relative_to(ROOT)).replace("\\", "/"),
            "archive_sha256": _sha256_file(archive_path),
            "archive_size_bytes": archive_path.stat().st_size,
            "candidate_rows_recomputed": len(rows),
            "old_target_reproductions": 7,
            "qualified_labels_added": 0,
            "parent_modified": False,
        }
        (stage / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        if output_dir.exists():
            raise BuildError(f"output_appeared_during_build:{output_dir}")
        os.rename(stage, output_dir)
        return receipt
    except Exception:
        # 失敗時保留 staging 原件供稽核；不清理或覆寫。
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    output_dir = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    receipt = build(output_dir)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
