from __future__ import annotations

"""從已驗證的 v12 矩陣與 Top-150 名單建立精簡 Colab 資料包。"""

import argparse
import csv
from collections import Counter
from datetime import UTC, datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any, Iterable, Mapping
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
PARENT_DIR = ROOT / "output/ml_arena_observed_population_20261108_v12"
PARENT_ARCHIVE = PARENT_DIR / "arena_observed_population_v12_colab.zip"
UNIVERSE_DIR = ROOT / "output/ml_arena_daily_liquid150_universe_20261108_v1"
UNIVERSE_ARCHIVE = UNIVERSE_DIR / "arena_daily_liquid150_universe_v1.zip"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_liquid150_colab_dataset_20261108_v2"
DEFAULT_STAGING_ROOT = ROOT / "output/.staging/arena_liquid150_colab_dataset_v2"
PARENT_SHA256 = "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb"
UNIVERSE_SHA256 = "191d6914c696e992132a99dfdd4c1f85e7fc500518129be52433b5b89e69d594"
TOP_N = 150
MATURE_LABEL_STATUS = "research_candidate_scoped_action_total_return_excess"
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
OPTIONAL_REVENUE_FEATURES = (
    "monthly_revenue_yoy_bp_announcement_date_proxy",
    "monthly_revenue_yoy_bp",
)
FEATURE_FIELDS = CORE_FEATURES + OPTIONAL_REVENUE_FEATURES
FEATURE_AVAILABILITY_BASIS = "declared_daily_decision_cutoff_for_same_session_price_volume_and_market_context_features"
OUTPUT_FIELDS = (
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "liquidity_rank20_amount",
    "liquidity_universe_id",
    "core_features_available_at",
    "core_features_available_at_basis",
    *CORE_FEATURES,
    "market_breadth_above_60ma_count",
    "market_breadth_eligible_count",
    "market_breadth_scope",
    "price_feature_status",
    "volume_feature_status",
    "monthly_revenue_period",
    "monthly_revenue_announced_date",
    "monthly_revenue_available_date",
    "monthly_revenue_source_version",
    "monthly_revenue_quality",
    "monthly_revenue_yoy_bp_announcement_date_proxy",
    "monthly_revenue_strict_period",
    "monthly_revenue_strict_announced_date",
    "monthly_revenue_strict_available_date",
    "monthly_revenue_strict_source_version",
    "monthly_revenue_strict_quality",
    "monthly_revenue_yoy_bp",
    "entry_date",
    "exit_date",
    "label_available_at",
    "stock_total_return_bp",
    "benchmark_price_return_bp",
    "forward_excess_return_bp",
    "benchmark_total_return_bp",
    "forward_excess_return_total_return_bp",
    "stock_action_factor_product_decimal",
    "action_event_count_lookback20",
    "action_event_count_holding20",
    "label_status",
    "benchmark_id",
    "benchmark_basis",
    "benchmark_total_return_id",
    "benchmark_total_return_basis",
    "cost_policy_status",
    "execution_feasibility_status",
)


class BuildError(ValueError):
    """來源封包或精簡資料列違反資料契約。"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_gzip_csv(path: Path, rows: Iterable[Mapping[str, Any]], fields: tuple[str, ...]) -> int:
    count = 0
    with path.open("wb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text:
                writer = csv.DictWriter(text, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                for row in rows:
                    writer.writerow({field: row.get(field, "") for field in fields})
                    count += 1
    return count


def _read_inputs() -> tuple[dict[str, Any], dict[str, Any], dict[str, tuple[str, ...]]]:
    if not PARENT_ARCHIVE.is_file() or not UNIVERSE_ARCHIVE.is_file():
        raise BuildError("parent_or_liquidity_universe_archive_missing")
    parent_sidecar = PARENT_ARCHIVE.with_suffix(PARENT_ARCHIVE.suffix + ".sha256")
    universe_sidecar = UNIVERSE_ARCHIVE.with_suffix(UNIVERSE_ARCHIVE.suffix + ".sha256")
    if not parent_sidecar.is_file() or parent_sidecar.read_text(encoding="ascii").split()[0] != PARENT_SHA256:
        raise BuildError("parent_archive_reference_sha_mismatch")
    if _sha256(PARENT_ARCHIVE) != PARENT_SHA256:
        raise BuildError("parent_archive_sha_mismatch")
    if not universe_sidecar.is_file() or universe_sidecar.read_text(encoding="ascii").split()[0] != UNIVERSE_SHA256:
        raise BuildError("liquidity_universe_reference_sha_mismatch")
    if _sha256(UNIVERSE_ARCHIVE) != UNIVERSE_SHA256:
        raise BuildError("liquidity_universe_archive_sha_mismatch")
    parent_capture = json.loads((PARENT_DIR / "capture_report.json").read_text(encoding="utf-8"))
    universe_capture = json.loads((UNIVERSE_DIR / "capture_report.json").read_text(encoding="utf-8"))
    if parent_capture.get("archive_sha256") != PARENT_SHA256 or parent_capture.get("status") != "complete":
        raise BuildError("parent_capture_report_mismatch")
    if universe_capture.get("archive_sha256") != UNIVERSE_SHA256 or universe_capture.get("status") != "complete":
        raise BuildError("liquidity_universe_capture_report_mismatch")
    with ZipFile(PARENT_ARCHIVE) as archive:
        parent_manifest = json.loads(archive.read("manifest.json").decode("utf-8-sig"))
    with ZipFile(UNIVERSE_ARCHIVE) as archive:
        universe_manifest = json.loads(archive.read("manifest.json").decode("utf-8-sig"))
    if parent_manifest.get("schema_version") != "baldr.arena.observed_population_matrix.v12":
        raise BuildError("parent_matrix_schema_mismatch")
    if parent_manifest.get("archive_sha256") not in (None, PARENT_SHA256):
        raise BuildError("parent_manifest_sha_mismatch")
    if universe_manifest.get("schema_version") != "baldr.arena.daily_liquid_universe_candidates.v1":
        raise BuildError("liquidity_universe_schema_mismatch")
    if universe_manifest.get("parent_dataset", {}).get("archive_sha256") != PARENT_SHA256:
        raise BuildError("liquidity_universe_parent_reference_mismatch")

    selections: dict[str, tuple[str, ...]] = {}
    with ZipFile(UNIVERSE_ARCHIVE) as archive:
        with archive.open("daily_liquid150_candidates.csv.gz") as raw:
            with gzip.GzipFile(fileobj=raw, mode="rb") as compressed:
                reader = csv.DictReader(io.TextIOWrapper(compressed, encoding="utf-8-sig", newline=""))
                required = {"sample_id", "decision_date", "decision_at", "symbol", "liquidity_rank20_amount", "turnover_amount_average20_twd", "price_feature_status", "core_features_available_at", "core_features_available_at_basis", "universe_id"}
                if not reader.fieldnames or not required.issubset(reader.fieldnames):
                    raise BuildError("liquidity_universe_fields_missing")
                for row in reader:
                    sample_id = row["sample_id"]
                    if not sample_id or sample_id in selections:
                        raise BuildError(f"liquidity_sample_id_missing_or_duplicate:{sample_id}")
                    if row["core_features_available_at"] != row["decision_at"] or row["core_features_available_at_basis"] != FEATURE_AVAILABILITY_BASIS:
                        raise BuildError(f"feature_cutoff_contract_mismatch:{sample_id}")
                    if int(row["liquidity_rank20_amount"]) > TOP_N:
                        raise BuildError(f"liquidity_rank_exceeds_top_n:{sample_id}")
                    selections[sample_id] = (
                        row["decision_date"], row["decision_at"], row["symbol"],
                        row["liquidity_rank20_amount"], row["universe_id"],
                        row["core_features_available_at"], row["core_features_available_at_basis"],
                        row["price_feature_status"], row["turnover_amount_average20_twd"],
                    )
    if len(selections) != int(universe_manifest.get("counts", {}).get("candidate_rows", -1)):
        raise BuildError("liquidity_universe_row_count_mismatch")
    return parent_manifest, universe_manifest, selections


def _build(output_dir: Path, staging_root: Path) -> dict[str, Any]:
    parent_manifest, universe_manifest, selections = _read_inputs()
    output_dir = output_dir if output_dir.is_absolute() else ROOT / output_dir
    staging_root = staging_root if staging_root.is_absolute() else ROOT / staging_root
    output_dir = Path(os.path.abspath(os.fspath(output_dir)))
    output_root = Path(os.path.abspath(os.fspath(ROOT / "output")))
    if output_dir == output_root or not output_dir.is_relative_to(output_root):
        raise BuildError("output_must_be_under_repo_output")
    if output_dir.exists():
        raise BuildError("output_exists_create_only")
    staging_root.mkdir(parents=True, exist_ok=True)
    output_dir.parent.mkdir(parents=True, exist_ok=True)
    if staging_root.resolve().drive != output_dir.parent.resolve().drive:
        raise BuildError("staging_and_destination_must_share_volume")
    staging = Path(tempfile.mkdtemp(prefix="arena-liquid150-colab-", dir=staging_root))

    dataset_path = staging / "arena_liquid150_dataset.csv.gz"
    missing_counts: Counter[str] = Counter()
    label_status_counts: Counter[str] = Counter()
    sample_dates: set[str] = set()
    matured_label_rows = 0
    matrix_rows = 0
    joined_rows = 0
    with ZipFile(PARENT_ARCHIVE) as parent_zip, dataset_path.open("wb") as raw_output:
        session_dates: list[str] = []
        with parent_zip.open("market_breadth_60ma_daily.csv.gz") as raw_calendar:
            with gzip.GzipFile(fileobj=raw_calendar, mode="rb") as calendar_gzip:
                calendar_reader = csv.DictReader(io.TextIOWrapper(calendar_gzip, encoding="utf-8-sig", newline=""))
                if not calendar_reader.fieldnames or "date" not in calendar_reader.fieldnames:
                    raise BuildError("parent_taiex_session_calendar_missing")
                session_dates = [row["date"] for row in calendar_reader]
        if not session_dates or session_dates != sorted(set(session_dates)):
            raise BuildError("parent_taiex_session_calendar_invalid")
        session_index = {day: index for index, day in enumerate(session_dates)}
        with parent_zip.open("arena_dataset.csv.gz") as raw_matrix:
            with gzip.GzipFile(fileobj=raw_matrix, mode="rb") as matrix_gzip:
                reader = csv.DictReader(io.TextIOWrapper(matrix_gzip, encoding="utf-8-sig", newline=""))
                if not reader.fieldnames or not set(OUTPUT_FIELDS).issubset(set(reader.fieldnames) | {"liquidity_rank20_amount", "liquidity_universe_id", "core_features_available_at", "core_features_available_at_basis"}):
                    raise BuildError("parent_matrix_required_fields_missing")
                with gzip.GzipFile(fileobj=raw_output, mode="wb", mtime=0) as output_gzip:
                    with io.TextIOWrapper(output_gzip, encoding="utf-8", newline="") as output_text:
                        writer = csv.DictWriter(output_text, fieldnames=OUTPUT_FIELDS, lineterminator="\n")
                        writer.writeheader()
                        for row_number, row in enumerate(reader, start=1):
                            matrix_rows += 1
                            selection = selections.pop(row.get("sample_id", ""), None)
                            if selection is None:
                                continue
                            (decision_date, decision_at, symbol, rank, universe_id,
                             available_at, available_basis, price_status, amount20) = selection
                            sample_id = row["sample_id"]
                            if (row["decision_date"], row["decision_at"], row["symbol"]) != (decision_date, decision_at, symbol):
                                raise BuildError(f"selected_sample_key_mismatch:{sample_id}")
                            if row.get("price_feature_status") != price_status or price_status != "candidate_adjusted_for_captured_result_tables":
                                raise BuildError(f"selected_price_status_mismatch:{sample_id}")
                            if int(row["turnover_amount_average20_twd"]) != int(amount20):
                                raise BuildError(f"selected_turnover_mismatch:{sample_id}")
                            if any(not row.get(feature) for feature in CORE_FEATURES):
                                raise BuildError(f"selected_core_feature_missing:{sample_id}")
                            if available_at != decision_at or available_basis != FEATURE_AVAILABILITY_BASIS:
                                raise BuildError(f"selected_feature_cutoff_mismatch:{sample_id}")
                            decision_session_index = session_index.get(decision_date)
                            if decision_session_index is None:
                                raise BuildError(f"selected_decision_date_not_in_taiex_calendar:{sample_id}")
                            output_row = {field: row.get(field, "") for field in OUTPUT_FIELDS}
                            output_row.update({
                                "liquidity_rank20_amount": rank,
                                "liquidity_universe_id": universe_id,
                                "core_features_available_at": available_at,
                                "core_features_available_at_basis": available_basis,
                            })
                            writer.writerow(output_row)
                            joined_rows += 1
                            sample_dates.add(decision_date)
                            label_status_counts[row.get("label_status", "")] += 1
                            target = row.get("forward_excess_return_total_return_bp", "")
                            if target:
                                if row.get("label_status") != MATURE_LABEL_STATUS:
                                    raise BuildError(f"mature_target_status_mismatch:{sample_id}")
                                entry_index = session_index.get(str(row.get("entry_date") or ""))
                                exit_index = session_index.get(str(row.get("exit_date") or ""))
                                if entry_index != decision_session_index + 1 or exit_index != decision_session_index + 21:
                                    raise BuildError(f"target_session_offset_mismatch:{sample_id}")
                                if row.get("label_available_at") != str(row.get("exit_date") or "") + "T09:05:00+08:00":
                                    raise BuildError(f"label_maturity_timestamp_mismatch:{sample_id}")
                                for required_target_field in ("stock_total_return_bp", "benchmark_price_return_bp", "forward_excess_return_bp", "benchmark_total_return_bp", "benchmark_id", "benchmark_basis", "benchmark_total_return_id", "benchmark_total_return_basis"):
                                    if not row.get(required_target_field):
                                        raise BuildError(f"mature_target_benchmark_field_missing:{sample_id}:{required_target_field}")
                                int(target)
                                matured_label_rows += 1
                            elif row.get("label_status") == MATURE_LABEL_STATUS:
                                raise BuildError(f"mature_label_status_without_target:{sample_id}")
                            for feature in FEATURE_FIELDS:
                                if not row.get(feature):
                                    missing_counts[feature] += 1
    if matrix_rows != int(parent_manifest.get("counts", {}).get("sample_rows", -1)):
        raise BuildError(f"parent_matrix_row_count_mismatch:{matrix_rows}")
    if selections:
        raise BuildError(f"selected_sample_ids_missing_from_parent:{len(selections)}")
    if joined_rows != int(universe_manifest.get("counts", {}).get("candidate_rows", -1)):
        raise BuildError(f"joined_row_count_mismatch:{joined_rows}")

    coverage_path = staging / "daily_liquid150_coverage.csv.gz"
    with ZipFile(UNIVERSE_ARCHIVE) as universe_zip, universe_zip.open("daily_liquid150_coverage.csv.gz") as coverage_input, coverage_path.open("wb") as coverage_output:
        shutil.copyfileobj(coverage_input, coverage_output, length=1024 * 1024)
    coverage_rows = int(universe_manifest.get("counts", {}).get("coverage_rows", -1))
    artifact_paths = (dataset_path, coverage_path)
    artifacts = {
        path.name: {"size_bytes": path.stat().st_size, "sha256": _sha256(path)}
        for path in artifact_paths
    }
    manifest = {
        "schema_version": "baldr.arena.liquid150_first_phase_dataset.v2",
        "status": "complete",
        "dataset_scope": "daily local-observed liquid top-150 first-phase arena data; gross target candidates",
        "inputs": {
            "parent_matrix_archive": PARENT_ARCHIVE.name,
            "parent_matrix_sha256": PARENT_SHA256,
            "parent_matrix_schema_version": parent_manifest["schema_version"],
            "liquidity_universe_archive": UNIVERSE_ARCHIVE.name,
            "liquidity_universe_sha256": UNIVERSE_SHA256,
            "liquidity_universe_schema_version": universe_manifest["schema_version"],
        },
        "universe_rule": universe_manifest["selection_rule"],
        "feature_id_sets": {
            "core_price_volume_market_context": list(CORE_FEATURES),
            "optional_monthly_revenue_announcement_date_proxy": [OPTIONAL_REVENUE_FEATURES[0]],
            "optional_monthly_revenue_strict_available_date": [OPTIONAL_REVENUE_FEATURES[1]],
        },
        "feature_availability": {
            "available_at_field": "core_features_available_at",
            "basis_field": "core_features_available_at_basis",
            "value_rule": "same as decision_at at 15:00:00+08:00",
            "basis": "Declared feature decision cutoff for same-session daily price/volume/market-context features; not the original source capture timestamp.",
        },
        "primary_target": {
            "field": "forward_excess_return_total_return_bp",
            "label_available_at_field": "label_available_at",
            "entry_rule": "T+1 TAIEX session open",
            "exit_rule": "T+21 TAIEX session open",
            "holding_sessions": 20,
            "maturity_rule": "T+21 09:05:00+08:00",
            "benchmark_id": "TAIEX total-return index",
            "benchmark_basis": "derived_total_return_index_open_proxy",
            "gross_only": True,
        },
        "missing_value_policy": "blank cells remain missing; never filled with zero",
        "counts": {
            "matrix_rows_scanned": matrix_rows,
            "selected_sample_rows": joined_rows,
            "decision_dates_with_selected_samples": len(sample_dates),
            "matrix_decision_date_start": universe_manifest.get("counts", {}).get("decision_date_start"),
            "matrix_decision_date_end": universe_manifest.get("counts", {}).get("decision_date_end"),
            "selected_decision_date_start": min(sample_dates),
            "selected_decision_date_end": max(sample_dates),
            "matured_primary_target_rows": matured_label_rows,
            "unlabeled_or_invalid_target_rows": joined_rows - matured_label_rows,
            "label_status_counts": dict(sorted(label_status_counts.items())),
            "feature_missing_counts": dict(sorted(missing_counts.items())),
            "coverage_rows": coverage_rows,
            "matrix_dates_with_zero_eligible_symbols": int(universe_manifest.get("counts", {}).get("decision_dates_covered", 0)) - int(universe_manifest.get("counts", {}).get("decision_dates_with_any_eligible_symbols", 0)),
        },
        "artifacts": artifacts,
        "created_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    manifest_path = staging / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    report = [
        "# Colab 可載入的每日流動性 Top-150 競技場資料品質報告",
        "",
        f"- 選入列：{joined_rows:,} 列；有入選股票的決策日：{len(sample_dates):,} 日（{min(sample_dates)} 至 {max(sample_dates)}）；每日 coverage 另含無入選日期。",
        f"- T+21 09:05 已成熟且主超額報酬非空：{matured_label_rows:,} 列；其餘 {joined_rows - matured_label_rows:,} 列保留狀態與空標籤，不可當作零報酬。",
        f"- Universe 使用每日決策日前 20 個 TAIEX 交易日平均成交金額取前 {TOP_N}；選取不讀取標籤欄或成熟狀態。",
        "- 10 個核心價量／市場特徵在入選列均完整；兩組月營收欄保留原始空值及各自品質／公告／available 日期欄，可選用或排除。",
        "- `core_features_available_at` 是 15:00+08:00 宣告決策切點，不是來源擷取時間。標籤另用 `label_available_at`，時間切分須同時檢查 decision 與 label maturity。",
        "- 主標籤是 gross-only；TAIEX 總報酬開盤為開盤代理。公司行動缺漏／歧義、權利對價未知、交易成本與成交可行性限制依 label/status 欄保留。",
        "- 空白為 missing，未填 0；完整 `label_status`、benchmark basis、成本／成交狀態均在 CSV 中。",
        "- 這是本機 observed-symbol 動態流動性名單，不是官方台灣 50／中型 100 成分或完整歷史可交易母體。",
        "- 本程序只做資料整併與封裝；未訓練、未上傳 Colab／Drive、未寫正式資料庫。",
        "",
        "## 特徵缺值列數",
        "",
    ]
    report.extend(f"- `{feature}`：{missing_counts[feature]:,}" for feature in FEATURE_FIELDS)
    report.extend(["", "## 標籤狀態", ""])
    report.extend(f"- `{status}`：{count:,}" for status, count in sorted(label_status_counts.items()))
    (staging / "quality_report.md").write_text("\n".join(report) + "\n", encoding="utf-8", newline="\n")
    (staging / "README_COLAB.md").write_text(
        "# Arena 每日流動性 Top-150 Colab 資料包\n\n"
        "解壓 ZIP 後載入 `arena_liquid150_dataset.csv.gz` 與 `daily_liquid150_coverage.csv.gz`。這份資料已將 v12 主矩陣與逐日 Top-150 名單依 `sample_id` 合併；不用再載入約 943 MB 的完整母矩陣。\n\n"
        "第一階段核心特徵列於 manifest `feature_id_sets.core_price_volume_market_context`。月營收兩個口徑是可選欄位，請分開比較，不要同時當成同一特徵；其缺值和品質狀態保持原樣。排名、狀態、日期、目標與成熟時間是 metadata／target，不可作模型輸入。\n\n"
        "時間切分依 `decision_at`；`core_features_available_at` 是同日 15:00+08:00 宣告決策切點，不是實測來源擷取時間。訓練資料須同時符合 `label_status=research_candidate_scoped_action_total_return_excess`、主目標非空，以及 `label_available_at < test_start`；測試窗前的持有期依競技場 Purged Walk-Forward 契約 purge。CSV 依主矩陣的代碼與日期順序保存，載入後如需逐日截面排序，依 `decision_date`、`liquidity_rank20_amount` 排序。\n\n"
        "主目標依 manifest `primary_target.field` 使用 `forward_excess_return_total_return_bp`，T+1 開盤至 T+21 開盤共 20 個 session，成熟時點為 T+21 09:05。`benchmark_total_return_basis` 明示總報酬指數開盤代理；資料為 gross-only，未計手續費、交易稅、滑價或成交限制，`execution_feasibility_status` 是 unknown。公司行動範圍、未明權利對價及缺值狀態見品質報告。先讀 `manifest.json` 與 `quality_report.md` 確認成熟列數、label_status、missingness 及限制。此包未訓練或上傳。\n",
        encoding="utf-8",
        newline="\n",
    )

    archive_path = staging / "arena_liquid150_first_phase_dataset_v2.zip"
    with ZipFile(archive_path, "w", compression=ZIP_STORED) as archive:
        for path in (dataset_path, coverage_path, manifest_path, staging / "quality_report.md", staging / "README_COLAB.md"):
            archive.write(path, arcname=path.name)
    with ZipFile(archive_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise BuildError(f"output_zip_crc_failure:{bad_member}")
    archive_sha = _sha256(archive_path)
    (staging / (archive_path.name + ".sha256")).write_text(f"{archive_sha}  {archive_path.name}\n", encoding="ascii", newline="\n")
    receipt = {
        "status": "complete",
        "archive": archive_path.name,
        "archive_sha256": archive_sha,
        "archive_size_bytes": archive_path.stat().st_size,
        "archive_member_count": 5,
        "selected_sample_rows": joined_rows,
        "matured_primary_target_rows": matured_label_rows,
        "coverage_rows": coverage_rows,
        "output_directory": str(output_dir),
        "parent_archive_sha256": PARENT_SHA256,
        "liquidity_universe_sha256": UNIVERSE_SHA256,
    }
    (staging / "capture_report.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    try:
        staging.rename(output_dir)
    except FileExistsError as exc:
        raise BuildError("output_exists_create_only") from exc
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    args = parser.parse_args()
    try:
        receipt = _build(args.output, args.staging_root)
    except (BuildError, OSError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), flush=True)
        return 2
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
