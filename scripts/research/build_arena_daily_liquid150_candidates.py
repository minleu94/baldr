from __future__ import annotations

"""由 v12 逐日矩陣產生不依賴標籤成熟度的流動性候選名單。"""

import argparse
import csv
from collections import Counter, defaultdict
from datetime import UTC, datetime
import gzip
import hashlib
import heapq
import io
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Iterable, Mapping
from zipfile import ZIP_STORED, ZipFile


ROOT = Path(__file__).resolve().parents[2]
PARENT_DIR = ROOT / "output/ml_arena_observed_population_20261108_v12"
PARENT_ARCHIVE = PARENT_DIR / "arena_observed_population_v12_colab.zip"
DEFAULT_OUTPUT = ROOT / "output/ml_arena_daily_liquid150_universe_20261108_v1"
DEFAULT_STAGING_ROOT = ROOT / "output/.staging/arena_daily_liquid150_universe_v1"
TOP_N = 150
UNIVERSE_ID = "local_observed_liquid_top150_by_prior20d_turnover"
PRICE_FEATURE_STATUS = "candidate_adjusted_for_captured_result_tables"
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
FEATURE_AVAILABILITY_BASIS = "declared_daily_decision_cutoff_for_same_session_price_volume_and_market_context_features"
CANDIDATE_FIELDS = (
    "sample_id",
    "decision_date",
    "decision_at",
    "core_features_available_at",
    "core_features_available_at_basis",
    "symbol",
    "liquidity_rank20_amount",
    "turnover_amount_average20_twd",
    "core_feature_count",
    "price_feature_status",
    "universe_id",
)
DAILY_FIELDS = (
    "decision_date",
    "decision_at",
    "feature_eligible_symbol_count",
    "selected_symbol_count",
    "selected_min_turnover_amount20_twd",
    "selected_max_turnover_amount20_twd",
)


class BuildError(ValueError):
    """輸入矩陣或輸出候選違反本資料包契約。"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _symbol_preference(symbol: str) -> tuple[int, ...]:
    if len(symbol) > 16:
        raise BuildError(f"symbol_length_over_limit:{symbol}")
    # 相同成交金額時，代號字典序較小者優先；固定長度以免前綴排序不一致。
    return tuple(-ord(character) for character in symbol.ljust(16, "\0"))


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


def _read_manifest_from_parent() -> tuple[str, dict[str, Any]]:
    if not PARENT_ARCHIVE.is_file():
        raise BuildError(f"parent_archive_missing:{PARENT_ARCHIVE}")
    sidecar = PARENT_ARCHIVE.with_suffix(PARENT_ARCHIVE.suffix + ".sha256")
    if not sidecar.is_file():
        raise BuildError("parent_archive_sha256_sidecar_missing")
    parent_sha256 = _sha256(PARENT_ARCHIVE)
    if sidecar.read_text(encoding="ascii").split()[0] != parent_sha256:
        raise BuildError("parent_archive_sha256_mismatch")
    capture_report = json.loads((PARENT_DIR / "capture_report.json").read_text(encoding="utf-8"))
    if capture_report.get("archive_sha256") != parent_sha256 or capture_report.get("status") != "complete":
        raise BuildError("parent_capture_report_mismatch")
    with ZipFile(PARENT_ARCHIVE) as archive:
        try:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8-sig"))
        except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BuildError("parent_manifest_invalid") from exc
    if manifest.get("schema_version") != "baldr.arena.observed_population_matrix.v12":
        raise BuildError("parent_matrix_schema_mismatch")
    feature_set = manifest.get("feature_id_sets", {}).get("price_volume_market_context")
    if list(feature_set or []) != list(CORE_FEATURES):
        raise BuildError("parent_core_feature_contract_mismatch")
    return parent_sha256, manifest


def _build(output_dir: Path, staging_root: Path) -> dict[str, Any]:
    parent_sha256, parent_manifest = _read_manifest_from_parent()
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
    staging = Path(tempfile.mkdtemp(prefix="arena-liquid150-", dir=staging_root))

    heaps: dict[str, list[tuple[int, tuple[int, ...], str, str, str]]] = defaultdict(list)
    eligible_counts: Counter[str] = Counter()
    decision_at_by_date: dict[str, str] = {}
    matrix_rows = 0
    with ZipFile(PARENT_ARCHIVE) as archive:
        try:
            raw_member = archive.open("arena_dataset.csv.gz")
        except KeyError as exc:
            raise BuildError("parent_matrix_member_missing") from exc
        with raw_member:
            with gzip.GzipFile(fileobj=raw_member, mode="rb") as compressed:
                with io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="") as text:
                    reader = csv.DictReader(text)
                    if not reader.fieldnames or not set(CORE_FEATURES).issubset(reader.fieldnames):
                        raise BuildError("parent_matrix_core_features_missing")
                    for row_number, row in enumerate(reader, start=1):
                        matrix_rows += 1
                        day = str(row.get("decision_date") or "")
                        decision_at = str(row.get("decision_at") or "")
                        symbol = str(row.get("symbol") or "")
                        expected_decision_at = f"{day}T15:00:00+08:00"
                        if not day or not symbol or decision_at != expected_decision_at:
                            raise BuildError(f"parent_decision_key_invalid:{row_number}")
                        prior_decision_at = decision_at_by_date.setdefault(day, decision_at)
                        if prior_decision_at != decision_at:
                            raise BuildError(f"parent_decision_time_inconsistent:{day}")
                        if row.get("price_feature_status") != PRICE_FEATURE_STATUS:
                            continue
                        if any(not row.get(feature) for feature in CORE_FEATURES):
                            continue
                        try:
                            amount20 = int(row["turnover_amount_average20_twd"])
                        except (KeyError, ValueError) as exc:
                            raise BuildError(f"turnover_amount20_invalid:{row_number}") from exc
                        if amount20 <= 0:
                            continue
                        eligible_counts[day] += 1
                        preference = _symbol_preference(symbol)
                        item = (amount20, preference, symbol, str(row["sample_id"]), decision_at)
                        day_heap = heaps[day]
                        if len(day_heap) < TOP_N:
                            heapq.heappush(day_heap, item)
                        elif item[:2] > day_heap[0][:2]:
                            heapq.heapreplace(day_heap, item)
    if matrix_rows != int(parent_manifest.get("counts", {}).get("sample_rows", -1)):
        raise BuildError(f"parent_matrix_row_count_mismatch:{matrix_rows}")
    if not heaps:
        raise BuildError("liquidity_universe_empty")

    selected_rows: list[dict[str, Any]] = []
    daily_rows: list[dict[str, Any]] = []
    for day in sorted(decision_at_by_date):
        chosen = sorted(heaps.get(day, []), key=lambda item: (-item[0], item[2]))
        for rank, item in enumerate(chosen, start=1):
            amount20, _, symbol, sample_id, decision_at = item
            selected_rows.append({
                "sample_id": sample_id,
                "decision_date": day,
                "decision_at": decision_at,
                "core_features_available_at": decision_at,
                "core_features_available_at_basis": FEATURE_AVAILABILITY_BASIS,
                "symbol": symbol,
                "liquidity_rank20_amount": rank,
                "turnover_amount_average20_twd": amount20,
                "core_feature_count": len(CORE_FEATURES),
                "price_feature_status": PRICE_FEATURE_STATUS,
                "universe_id": UNIVERSE_ID,
            })
        amounts = [item[0] for item in chosen]
        daily_rows.append({
            "decision_date": day,
            "decision_at": decision_at_by_date[day],
            "feature_eligible_symbol_count": eligible_counts[day],
            "selected_symbol_count": len(chosen),
            "selected_min_turnover_amount20_twd": min(amounts) if amounts else "",
            "selected_max_turnover_amount20_twd": max(amounts) if amounts else "",
        })

    candidate_path = staging / "daily_liquid150_candidates.csv.gz"
    daily_path = staging / "daily_liquid150_coverage.csv.gz"
    candidate_rows = _write_gzip_csv(candidate_path, selected_rows, CANDIDATE_FIELDS)
    daily_rows_count = _write_gzip_csv(daily_path, daily_rows, DAILY_FIELDS)
    if candidate_rows != sum(int(row["selected_symbol_count"]) for row in daily_rows):
        raise BuildError("liquidity_candidate_output_count_mismatch")

    full_days = sum(int(row["selected_symbol_count"]) == TOP_N for row in daily_rows)
    partial_days = len(daily_rows) - full_days
    eligible_values = [int(row["feature_eligible_symbol_count"]) for row in daily_rows]
    artifacts = {
        path.name: {"size_bytes": path.stat().st_size, "sha256": _sha256(path)}
        for path in (candidate_path, daily_path)
    }
    manifest = {
        "schema_version": "baldr.arena.daily_liquid_universe_candidates.v1",
        "status": "complete",
        "universe_id": UNIVERSE_ID,
        "parent_dataset": {
            "schema_version": parent_manifest["schema_version"],
            "archive": PARENT_ARCHIVE.name,
            "archive_sha256": parent_sha256,
            "sample_rows": matrix_rows,
            "feature_ids": list(CORE_FEATURES),
        },
        "selection_rule": {
            "rule_id": "daily_top150_by_prior20_session_average_turnover_v1",
            "top_n_per_decision_date": TOP_N,
            "eligibility": {
                "all_core_features_non_missing": True,
                "price_feature_status": PRICE_FEATURE_STATUS,
                "turnover_amount_average20_twd_positive": True,
            },
            "liquidity_metric": "turnover_amount_average20_twd",
            "liquidity_metric_definition": "平均成交金額使用決策日前 20 個 TAIEX 交易日，排除決策日當日成交金額。",
            "sort_order": ["turnover_amount_average20_twd DESC", "symbol ASC"],
            "decision_at": "每日 15:00:00+08:00",
            "feature_availability": {
                "feature_ids": list(CORE_FEATURES),
                "available_at_column": "core_features_available_at",
                "available_at_basis_column": "core_features_available_at_basis",
                "basis": "將同一交易日價量與市場脈絡特徵的明示切點設為 15:00+08:00；此欄供競技場時間切分，代表決策截點，不是原始來源擷取時間。",
            },
            "label_fields_used_for_eligibility_or_ranking": [],
            "label_maturity_used_for_eligibility_or_ranking": False,
            "official_taiwan50_or_midcap100_membership": False,
            "universe_scope": "本機 daily_prices 曾觀測且當日核心價量／市場特徵完整之代號",
        },
        "counts": {
            "matrix_rows_read": matrix_rows,
            "decision_dates_covered": len(daily_rows),
            "decision_dates_with_any_eligible_symbols": sum(value > 0 for value in eligible_counts.values()),
            "decision_date_start": min(decision_at_by_date),
            "decision_date_end": max(decision_at_by_date),
            "candidate_rows": candidate_rows,
            "coverage_rows": daily_rows_count,
            "days_with_150_selected": full_days,
            "days_with_fewer_than_150_selected": partial_days,
            "min_eligible_symbols_per_day": min(eligible_values),
            "max_eligible_symbols_per_day": max(eligible_values),
            "feature_missing_counts_in_parent": parent_manifest.get("counts", {}).get("feature_missing_counts", {}),
        },
        "artifacts": artifacts,
        "created_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    manifest_path = staging / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    report_lines = [
        "# 每日流動性 Top-150 候選名單品質報告",
        "",
        f"- 母資料包 SHA-256：`{parent_sha256}`。",
        f"- 掃描矩陣：{matrix_rows:,} 列；涵蓋日期：{len(daily_rows):,} 日（{min(decision_at_by_date)} 至 {max(decision_at_by_date)}）；其中有特徵合格代號：{sum(value > 0 for value in eligible_counts.values()):,} 日。",
        f"- 輸出候選：{candidate_rows:,} 列；每日選滿 150 檔：{full_days:,} 日；少於 150 檔：{partial_days:,} 日。",
        f"- 每日特徵合格代號數範圍：{min(eligible_values):,}–{max(eligible_values):,}。",
        "- 篩選要求十個核心特徵都有值、`price_feature_status=candidate_adjusted_for_captured_result_tables`，且前 20 日平均成交金額大於 0。",
        "- 流動性排序使用決策日前 20 個 TAIEX 交易日平均成交金額；同額以代號升冪決定名次。",
        "- 目標值、標籤是否成熟及未來報酬欄未參與合格判斷或排序。標籤成熟度只應在後續建訓練樣本時另行篩選。",
        "- 這是本機觀測範圍內的逐日流動性候選，不是官方台灣 50／中型 100 成分名單。",
        "- 缺值未補 0；本程序未寫正式資料庫、未訓練、未上傳 Colab。",
    ]
    report_path = staging / "quality_report.md"
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8", newline="\n")
    readme_path = staging / "README_COLAB_LIQUIDITY_UNIVERSE.md"
    readme_path.write_text(
        "# Arena 每日流動性 Top-150 候選名單\n\n"
        "此為 v12 矩陣的 companion sidecar。先載入 v12 ZIP，再載入本包；以 `sample_id` 合併 `daily_liquid150_candidates.csv.gz`，可取得每日 `liquidity_rank20_amount`。\n\n"
        "名單依十個價量／市場特徵完整且價格特徵狀態合格的代號，在每日 15:00 決策時點以決策日前 20 個交易日平均成交金額排序，取前 150，同額代號升冪。`core_features_available_at` 明列同日 15:00+08:00 決策切點，供時間切分；它是特徵截點欄，不代表來源擷取時間。建立 universe 時不讀取標籤欄，也不要求標籤已成熟。建模前再依研究切分點及成熟日從主矩陣連接目標欄。\n\n"
        "這是本機 observed-symbol 母體的可重現流動性篩選，不代表官方台灣 50／中型 100 成分。規則、輸入 ZIP 雜湊與範圍見 `manifest.json`；每日合格數見 `daily_liquid150_coverage.csv.gz`。\n",
        encoding="utf-8",
        newline="\n",
    )

    archive_path = staging / "arena_daily_liquid150_universe_v1.zip"
    with ZipFile(archive_path, "w", compression=ZIP_STORED) as output_archive:
        for path in (candidate_path, daily_path, manifest_path, report_path, readme_path):
            output_archive.write(path, arcname=path.name)
    with ZipFile(archive_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise BuildError(f"output_zip_crc_failure:{bad_member}")
    archive_sha256 = _sha256(archive_path)
    (staging / (archive_path.name + ".sha256")).write_text(
        f"{archive_sha256}  {archive_path.name}\n", encoding="ascii", newline="\n"
    )
    capture_report = {
        "status": "complete",
        "archive": archive_path.name,
        "archive_sha256": archive_sha256,
        "archive_size_bytes": archive_path.stat().st_size,
        "archive_member_count": 5,
        "candidate_rows": candidate_rows,
        "coverage_rows": daily_rows_count,
        "output_directory": str(output_dir),
        "parent_archive_sha256": parent_sha256,
    }
    (staging / "capture_report.json").write_text(
        json.dumps(capture_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    try:
        staging.rename(output_dir)
    except FileExistsError as exc:
        raise BuildError("output_exists_create_only") from exc
    return capture_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--staging-root", type=Path, default=DEFAULT_STAGING_ROOT)
    args = parser.parse_args()
    try:
        report = _build(args.output, args.staging_root)
    except (BuildError, OSError, ValueError) as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False), flush=True)
        return 2
    print(json.dumps(report, ensure_ascii=False, sort_keys=True), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
