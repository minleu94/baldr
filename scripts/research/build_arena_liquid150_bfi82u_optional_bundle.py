from __future__ import annotations

"""建立 Top-150 的 BFI82U 市場級法人流向日期旁表。"""

import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
from typing import Any
from zipfile import ZIP_STORED, ZipFile


REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT))

from scripts.research import build_arena_bfi82u_market_features as bfi  # noqa: E402


BASE_ARCHIVE = (
    REPO_ROOT
    / "output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5"
    / "arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip"
)
CALENDAR_PATH = (
    REPO_ROOT
    / "output/ml_arena_historical_research_20261107_v9/package/taiex_price_index_daily.csv"
)
CAPTURE_DIR = REPO_ROOT / "output/ml_arena_historical_research_20261107_v8/bfi82u_source"
DEFAULT_OUTPUT_DIR = (
    REPO_ROOT / ".pytest-owned-temp/baldr-arena-bfi82u-top150-20261108-01/output_v1"
)

BASE_DATA_MEMBER = "arena_liquid150_dataset.csv.gz"
COVERAGE_MEMBER = "daily_liquid150_coverage.csv.gz"
SIDECAR_MEMBER = "market_bfi82u_features.csv.gz"
PACKAGE_NAME = "arena_liquid150_bfi82u_market_features_v1.zip"
REPORT_NAME = "bfi82u_collection_report.json"


class BundleBuildError(ValueError):
    """輸入來源、日期鍵或輸出契約不符合要求。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _zip_member_sha(archive: ZipFile, member: str) -> str:
    try:
        digest = hashlib.sha256()
        with archive.open(member, "r") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except KeyError as exc:
        raise BundleBuildError(f"parent_member_missing:{member}") from exc


def _open_gzip_csv(archive: ZipFile, member: str) -> io.TextIOWrapper:
    try:
        compressed = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"parent_member_missing:{member}") from exc
    return io.TextIOWrapper(gzip.GzipFile(fileobj=compressed, mode="rb"), encoding="utf-8-sig", newline="")


def _read_parent_dates(archive: ZipFile) -> tuple[set[str], dict[str, Any]]:
    try:
        manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise BundleBuildError("parent_manifest_invalid") from exc
    if manifest.get("schema_version") != "baldr.arena.liquid150_t86_action_context_benchmark_identity.v5":
        raise BundleBuildError("unexpected_parent_schema_version")

    dates: set[str] = set()
    coverage_rows = 0
    with _open_gzip_csv(archive, COVERAGE_MEMBER) as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or "decision_date" not in reader.fieldnames:
            raise BundleBuildError("parent_coverage_date_column_missing")
        for row in reader:
            value = str(row.get("decision_date") or "").strip()
            if not value:
                raise BundleBuildError("parent_coverage_date_empty")
            key = bfi._to_key(value)
            if key in dates:
                raise BundleBuildError(f"parent_coverage_date_duplicate:{value}")
            dates.add(key)
            coverage_rows += 1

    sample_rows = 0
    sample_ids: set[str] = set()
    samples_by_key: set[tuple[str, str]] = set()
    with _open_gzip_csv(archive, BASE_DATA_MEMBER) as stream:
        reader = csv.DictReader(stream)
        required = {"sample_id", "decision_date", "symbol"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("parent_sample_identity_columns_missing")
        for row in reader:
            sample_id = str(row.get("sample_id") or "").strip()
            decision_date = bfi._to_key(str(row.get("decision_date") or ""))
            symbol = str(row.get("symbol") or "").strip()
            if not sample_id or not symbol or decision_date not in dates:
                raise BundleBuildError(f"parent_sample_identity_invalid:{sample_id}")
            key = (decision_date, symbol)
            if sample_id in sample_ids or key in samples_by_key:
                raise BundleBuildError(f"parent_sample_identity_duplicate:{sample_id}")
            sample_ids.add(sample_id)
            samples_by_key.add(key)
            sample_rows += 1

    if not sample_rows or not dates:
        raise BundleBuildError("parent_samples_or_dates_empty")
    counts = manifest.get("counts") or {}
    expected_rows = counts.get("selected_sample_rows")
    if expected_rows is None:
        expected_rows = ((manifest.get("parent_dataset") or {}).get("manifest") or {}).get("counts", {}).get("selected_sample_rows")
    if expected_rows is not None and sample_rows != int(expected_rows):
        raise BundleBuildError("parent_sample_count_differs_from_manifest")
    return dates, {
        "manifest": manifest,
        "sample_rows": sample_rows,
        "coverage_rows": coverage_rows,
        "sample_dates_with_rows": len({day for day, _ in samples_by_key}),
        "sample_dates_without_rows": coverage_rows - len({day for day, _ in samples_by_key}),
    }


def _write_market_sidecar(
    path: Path,
    decision_dates: set[str],
    panel: dict[str, dict[str, Any]],
    sessions: list[str],
) -> dict[str, Any]:
    columns = bfi.MARKET_METADATA_COLUMNS + bfi.MARKET_FEATURE_COLUMNS
    previous_by_decision = {sessions[index]: sessions[index - 1] for index in range(1, len(sessions))}
    feature_missing = {field: 0 for field in bfi.MARKET_FEATURE_COLUMNS}
    status_counts: dict[str, int] = {}
    regime_counts: dict[str, int] = {}
    row_count = 0
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as binary_stream:
        with gzip.GzipFile(fileobj=binary_stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=columns, lineterminator="\n")
                writer.writeheader()
                for day in sorted(decision_dates):
                    market = panel.get(day)
                    if market is None:
                        raise BundleBuildError(f"bfi82u_market_date_missing:{day}")
                    if bfi._to_key(str(market.get("available_session_date") or "")) != day:
                        raise BundleBuildError(f"bfi82u_available_date_mismatch:{day}")
                    source_day = bfi._to_key(str(market.get("source_report_date") or ""))
                    if previous_by_decision.get(day) != source_day:
                        raise BundleBuildError(f"bfi82u_previous_session_mismatch:{day}:{source_day}")
                    record = dict(market)
                    for field in bfi.MARKET_FEATURE_COLUMNS:
                        value = market.get(field)
                        record[field] = "" if value is None else str(value)
                        if value is None:
                            feature_missing[field] += 1
                    status = str(market.get("observation_status") or "")
                    regime = str(market.get("source_regime") or "")
                    status_counts[status] = status_counts.get(status, 0) + 1
                    regime_counts[regime] = regime_counts.get(regime, 0) + 1
                    writer.writerow(record)
                    row_count += 1
    if row_count != len(decision_dates):
        raise BundleBuildError("bfi82u_market_date_count_mismatch")
    return {
        "row_count": row_count,
        "observation_status_counts": status_counts,
        "source_regime_counts": regime_counts,
        "missing_cells_by_feature": feature_missing,
    }


def _manifest(
    *,
    parent_archive_name: str,
    parent_archive_sha: str,
    parent_data_sha: str,
    parent_coverage_sha: str,
    calendar_sha: str,
    capture_report: dict[str, Any],
    capture_report_sha: str,
    calendar_relative_path: str,
    capture_meta: dict[str, Any],
    parent_meta: dict[str, Any],
    sidecar_sha: str,
    sidecar_report: dict[str, Any],
) -> dict[str, Any]:
    return {
        "schema_version": "baldr.arena.liquid150_bfi82u_market_sidecar.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "research_candidate_optional_market_level_feature_sidecar",
        "candidate_only": True,
        "parent_package": {
            "archive": parent_archive_name,
            "archive_sha256": parent_archive_sha,
            "dataset_member": BASE_DATA_MEMBER,
            "dataset_member_sha256": parent_data_sha,
            "coverage_member": COVERAGE_MEMBER,
            "coverage_member_sha256": parent_coverage_sha,
            "sample_rows": parent_meta["sample_rows"],
            "coverage_dates": parent_meta["coverage_rows"],
        },
        "source": {
            "endpoint": capture_report.get("endpoint"),
            "availability_policy": capture_report.get("availability_policy"),
            "source_report_first_date": capture_report.get("session_first_date"),
            "source_report_last_date": capture_report.get("session_last_date"),
            "successful_report_count": capture_meta["source_report_count"],
            "expected_report_count": capture_report.get("expected_session_count"),
            "capture_report_member": REPORT_NAME,
            "capture_report_sha256": capture_report_sha,
            "payload_capture_files_included": False,
            "payload_hashes_and_capture_metadata_included_in_report": True,
            "session_calendar_path": calendar_relative_path,
            "session_calendar_sha256": calendar_sha,
            "raw_capture_file_count": len(capture_meta["raw_file_hashes"]),
            "schema_regime_report_counts": capture_meta["schema_regime_report_counts"],
            "foreign_label_report_counts": capture_meta["foreign_label_report_counts"],
            "schema_fingerprint_report_counts": capture_meta["schema_fingerprint_report_counts"],
        },
        "join": {
            "grain": "one row per parent liquid150 coverage decision_date, including dates with zero selected symbols",
            "key": "decision_date",
            "cardinality_to_samples": "many parent sample rows to one market sidecar row",
            "source_report_date_rule": "previous TWSE session relative to decision_date",
            "available_session_date_field": "available_session_date",
            "required_alignment": "available_session_date == parent decision_date",
            "field_scope": "market-wide aggregates; same date value applies to all securities and is not per-security flow",
        },
        "feature_sets": {
            "market_bfi82u_foreign_legacy_lag1": [
                "market_foreign_legacy_net_amount_twd_lag1",
                bfi.MARKET_Z_COLUMNS[0],
            ],
            "market_bfi82u_foreign_split_lag1": [
                "market_foreign_ex_dealer_net_amount_twd_lag1",
                bfi.MARKET_Z_COLUMNS[1],
            ],
            "all_optional_market_bfi82u_fields": list(bfi.MARKET_FEATURE_COLUMNS),
        },
        "feature_columns": {
            field: {
                "unit": "TWD" if field in bfi.MARKET_AMOUNT_COLUMNS else "integer_milli_z",
                "scope": "market_wide",
                "missing_is_zero": False,
            }
            for field in bfi.MARKET_FEATURE_COLUMNS
        },
        "source_metadata_columns": list(bfi.MARKET_METADATA_COLUMNS),
        "artifact": {
            "member": SIDECAR_MEMBER,
            "sha256": sidecar_sha,
            "row_count": sidecar_report["row_count"],
            "columns": list(bfi.MARKET_METADATA_COLUMNS + bfi.MARKET_FEATURE_COLUMNS),
            "observation_status_counts": sidecar_report["observation_status_counts"],
            "source_regime_counts": sidecar_report["source_regime_counts"],
            "missing_cells_by_feature": sidecar_report["missing_cells_by_feature"],
        },
        "limitations": [
            "BFI82U values are market-level TWD aggregates and are not individual-security T86 share counts.",
            "The foreign legacy regime and the post-2017-12-18 foreign-ex-dealer regime are separate feature sets; do not concatenate them as one unchanged series.",
            "Source capture payloads and original HTTP response bodies are not included in this small sidecar package; source capture report and hashes are included.",
            "No formal database was written, no parent data member or target was changed, no model was trained, and no Colab or Drive upload was performed.",
        ],
    }


def build_bundle(
    *,
    base_archive: Path,
    calendar_path: Path,
    capture_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    for path in (base_archive, calendar_path, capture_dir / "collection_report.json"):
        if not path.is_file():
            raise FileNotFoundError(f"required_input_missing:{path}")
    destination = output_dir.resolve()
    if destination.exists():
        raise FileExistsError("output_exists_create_only")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir(exist_ok=False)
    staging = destination

    sessions = bfi._read_sessions(calendar_path)
    reports, capture_meta = bfi._load_reports(capture_dir, sessions)
    capture_report = capture_meta["capture_report"]
    capture_report_sha = _sha256_file(capture_dir / "collection_report.json")

    with ZipFile(base_archive, "r") as archive:
        bad_member = archive.testzip()
        if bad_member:
            raise BundleBuildError(f"parent_zip_corrupt:{bad_member}")
        decision_dates, parent_meta = _read_parent_dates(archive)
        parent_archive_sha = _sha256_file(base_archive)
        parent_data_sha = _zip_member_sha(archive, BASE_DATA_MEMBER)
        parent_coverage_sha = _zip_member_sha(archive, COVERAGE_MEMBER)

    if not decision_dates.issubset(set(sessions)):
        raise BundleBuildError(f"parent_date_outside_taiex_calendar:{len(decision_dates - set(sessions))}")
    panel, panel_meta = bfi._build_market_panel(
        sessions=sessions,
        decision_dates=decision_dates,
        reports=reports,
    )
    if set(panel) != decision_dates:
        raise BundleBuildError("market_panel_date_set_mismatch")

    sidecar_path = staging / SIDECAR_MEMBER
    sidecar_report = _write_market_sidecar(sidecar_path, decision_dates, panel, sessions)
    manifest = _manifest(
        parent_archive_name=base_archive.name,
        parent_archive_sha=parent_archive_sha,
        parent_data_sha=parent_data_sha,
        parent_coverage_sha=parent_coverage_sha,
        calendar_sha=_sha256_file(calendar_path),
        capture_report=capture_report,
        capture_report_sha=capture_report_sha,
        calendar_relative_path=(
            str(calendar_path.resolve().relative_to(REPO_ROOT))
            if calendar_path.resolve().is_relative_to(REPO_ROOT)
            else str(calendar_path.resolve())
        ),
        capture_meta=capture_meta,
        parent_meta=parent_meta,
        sidecar_sha=_sha256_file(sidecar_path),
        sidecar_report=sidecar_report,
    )
    manifest_path = staging / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    report_path = staging / "quality_report.md"
    lines = [
        "# Arena Top-150 BFI82U 市場法人流向旁表 v1",
        "",
        f"- 父資料包：`{base_archive.name}`，SHA-256 `{parent_archive_sha}`。",
        f"- 父樣本：{parent_meta['sample_rows']:,} 列；coverage 日：{parent_meta['coverage_rows']:,} 日，含 {parent_meta['sample_dates_without_rows']:,} 個零樣本日。",
        f"- BFI82U 市場級日期列：{sidecar_report['row_count']:,}；來源狀態：`{json.dumps(sidecar_report['observation_status_counts'], ensure_ascii=False, sort_keys=True)}`。",
        f"- 來源制度：`{json.dumps(sidecar_report['source_regime_counts'], ensure_ascii=False, sort_keys=True)}`。",
        "- 日期 join：`decision_date`；sidecar 的 `available_session_date` 必須等於該日，來源報表為前一個 TWSE session。",
        "- BFI82U 是市場級新台幣金額，不是個股 T86 股數；制度欄位與缺值均保留，未以 0 填補。",
        f"- 各欄缺值：`{json.dumps(sidecar_report['missing_cells_by_feature'], ensure_ascii=False, sort_keys=True)}`。",
        "- 沒有改父包、母資料庫、樣本標籤；沒有訓練或上傳 Colab／Drive。",
        "",
    ]
    report_path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    readme_path = staging / "README_COLAB.md"
    readme_path.write_text(
        "# Colab 載入說明\n\n"
        "先載入 Top-150 v5 主包，再載入本包的 `market_bfi82u_features.csv.gz`。"
        "以主包 `decision_date` 對 sidecar `decision_date` 做 many-to-one join；"
        "保留 `source_regime` 與各來源日期欄。此表是一日一列市場級總額，"
        "同日所有股票共享，不得解讀為個股法人流量。\n\n"
        "模型特徵應從 manifest 的 `feature_sets` 選取。2017-12-18 前後的外資口徑分開；"
        "空值維持 missing，不可補 0。這是研究候選旁表，沒有訓練或上傳。\n",
        encoding="utf-8",
        newline="\n",
    )
    capture_report_copy = staging / REPORT_NAME
    capture_report_copy.write_text(
        json.dumps(capture_report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    package_path = staging / PACKAGE_NAME
    with ZipFile(package_path, mode="w", compression=ZIP_STORED, allowZip64=True) as package:
        for path in (sidecar_path, manifest_path, report_path, readme_path, capture_report_copy):
            package.write(path, arcname=path.name)

    readback = {"zip_crc_error": None, "sidecar_rows": 0, "unique_dates": 0, "member_sha256": {}}
    with ZipFile(package_path, "r") as package:
        bad_member = package.testzip()
        if bad_member:
            raise BundleBuildError(f"output_zip_corrupt:{bad_member}")
        for name in package.namelist():
            readback["member_sha256"][name] = _zip_member_sha(package, name)
        if readback["member_sha256"][SIDECAR_MEMBER] != manifest["artifact"]["sha256"]:
            raise BundleBuildError("output_sidecar_sha_mismatch")
        with _open_gzip_csv(package, SIDECAR_MEMBER) as stream:
            reader = csv.DictReader(stream)
            seen_dates: set[str] = set()
            for row in reader:
                day = bfi._to_key(str(row.get("decision_date") or ""))
                if day in seen_dates or day not in decision_dates:
                    raise BundleBuildError(f"output_sidecar_date_duplicate_or_unexpected:{day}")
                if bfi._to_key(str(row.get("available_session_date") or "")) != day:
                    raise BundleBuildError(f"output_sidecar_available_date_mismatch:{day}")
                seen_dates.add(day)
                readback["sidecar_rows"] += 1
            readback["unique_dates"] = len(seen_dates)
        if readback["unique_dates"] != len(decision_dates):
            raise BundleBuildError("output_sidecar_dates_not_complete")
    receipt = {
        "status": "passed",
        "parent_archive_sha256": parent_archive_sha,
        "package_path": str(package_path),
        "package_sha256": _sha256_file(package_path),
        "package_size_bytes": package_path.stat().st_size,
        "sample_rows_unchanged": parent_meta["sample_rows"],
        "coverage_dates_included": len(decision_dates),
        "sidecar_rows": readback["sidecar_rows"],
        "source_successful_report_count": capture_meta["source_report_count"],
        "source_session_count": len(sessions),
        "market_panel_build_report": panel_meta,
        "sidecar_report": sidecar_report,
        "independent_package_readback": readback,
        "formal_database_touched": False,
        "parent_package_modified": False,
        "model_trained": False,
        "cloud_upload_performed": False,
    }
    (staging / "build_receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return {**receipt, "package_path": str(destination / PACKAGE_NAME)}


def main() -> int:
    parser = argparse.ArgumentParser(description="建立 Top-150 BFI82U 市場法人流向日期旁表")
    parser.add_argument("--base-archive", type=Path, default=BASE_ARCHIVE)
    parser.add_argument("--calendar", type=Path, default=CALENDAR_PATH)
    parser.add_argument("--capture-dir", type=Path, default=CAPTURE_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = parser.parse_args()
    result = build_bundle(
        base_archive=args.base_archive,
        calendar_path=args.calendar,
        capture_dir=args.capture_dir,
        output_dir=args.output_dir,
    )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
