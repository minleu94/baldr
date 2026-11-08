from __future__ import annotations

"""建立 Top-150 的選配 TWSE T86 研究旁表，不改動基礎資料包。"""

import argparse
import csv
from datetime import datetime, timezone
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_STORED, ZipFile


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_DIR = REPO_ROOT / "output/ml_arena_liquid150_colab_dataset_20261108_v2"
DEFAULT_T86_DIR = REPO_ROOT / "output/ml_arena_observed_population_t86_20261108_v1"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output/ml_arena_liquid150_t86_colab_dataset_20261108_v1"
DEFAULT_STAGING_DIR = REPO_ROOT / ".pytest-owned-temp/baldr-ml-arena-t86-top150-20261108-01/build_staging"

BASE_ARCHIVE_NAME = "arena_liquid150_first_phase_dataset_v2.zip"
BASE_DATA_MEMBER = "arena_liquid150_dataset.csv.gz"
COVERAGE_MEMBER = "daily_liquid150_coverage.csv.gz"
T86_SOURCE_NAME = "t86_observed_symbol_source_observations.csv.gz"
SIDECAR_NAME = "t86_liquid150_optional_features.csv.gz"
PACKAGE_NAME = "arena_liquid150_t86_optional_dataset_v1.zip"

FLOW_FIELDS = (
    "foreign_legacy_buy_shares",
    "foreign_legacy_sell_shares",
    "foreign_legacy_net_shares",
    "foreign_ex_dealer_buy_shares",
    "foreign_ex_dealer_sell_shares",
    "foreign_ex_dealer_net_shares",
    "foreign_dealer_buy_shares",
    "foreign_dealer_sell_shares",
    "foreign_dealer_net_shares",
    "investment_trust_buy_shares",
    "investment_trust_sell_shares",
    "investment_trust_net_shares",
    "dealer_net_shares",
    "dealer_own_buy_shares",
    "dealer_own_sell_shares",
    "dealer_own_net_shares",
    "dealer_hedging_buy_shares",
    "dealer_hedging_sell_shares",
    "dealer_hedging_net_shares",
    "three_institution_net_shares",
)
SIDECAR_COLUMNS = (
    "sample_id",
    "decision_date",
    "symbol",
    "t86_source_report_date",
    "t86_available_session_date",
    "t86_source_regime",
    "t86_observation_status",
    *(f"{field}_lag1" for field in FLOW_FIELDS),
)


class BundleBuildError(ValueError):
    """輸入來源、時間鍵或輸出資料包不符合契約。"""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise BundleBuildError(f"expected_json_object:{path.name}")
    return value


def _parse_integer_or_blank(value: str | None, *, field: str, sample_id: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return str(int(text))
    except ValueError as exc:
        raise BundleBuildError(f"non_integer_flow_value:{field}:{sample_id}:{text}") from exc


def _open_gzip_csv(archive: ZipFile, member: str) -> io.TextIOWrapper:
    try:
        compressed = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"package_member_missing:{member}") from exc
    gzip_stream = gzip.GzipFile(fileobj=compressed, mode="rb")
    return io.TextIOWrapper(gzip_stream, encoding="utf-8-sig", newline="")


def _read_base_rows(archive: ZipFile) -> tuple[dict[tuple[str, str], str], dict[str, int], int]:
    key_to_sample: dict[tuple[str, str], str] = {}
    sample_ids: set[str] = set()
    label_status_counts: dict[str, int] = {}
    mature_primary_target_rows = 0
    with _open_gzip_csv(archive, BASE_DATA_MEMBER) as stream:
        reader = csv.DictReader(stream)
        required = {"sample_id", "decision_date", "symbol", "label_status", "forward_excess_return_total_return_bp"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("base_dataset_required_columns_missing")
        for row in reader:
            sample_id = str(row.get("sample_id") or "").strip()
            decision_date = str(row.get("decision_date") or "").strip()
            symbol = str(row.get("symbol") or "").strip()
            if not sample_id or not decision_date or not symbol:
                raise BundleBuildError("base_dataset_identity_missing")
            key = (decision_date, symbol)
            if key in key_to_sample or sample_id in sample_ids:
                raise BundleBuildError(f"base_dataset_duplicate_identity:{sample_id}")
            key_to_sample[key] = sample_id
            sample_ids.add(sample_id)
            status = str(row.get("label_status") or "")
            label_status_counts[status] = label_status_counts.get(status, 0) + 1
            if row.get("forward_excess_return_total_return_bp") not in (None, ""):
                mature_primary_target_rows += 1
    if not key_to_sample:
        raise BundleBuildError("base_dataset_empty")
    return key_to_sample, label_status_counts, mature_primary_target_rows


def _read_t86_source_index(
    source_path: Path,
    key_to_sample: dict[tuple[str, str], str],
) -> tuple[dict[str, dict[str, str]], dict[str, int]]:
    matched: dict[str, dict[str, str]] = {}
    summary = {"source_rows_scanned": 0, "source_rows_with_available_session_date": 0, "matched_rows": 0}
    with gzip.open(source_path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "source_report_date",
            "available_session_date",
            "symbol",
            "source_regime",
            "observation_status",
            *FLOW_FIELDS,
        }
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("t86_source_required_columns_missing")
        for row in reader:
            summary["source_rows_scanned"] += 1
            source_date = str(row.get("source_report_date") or "").strip()
            available_date = str(row.get("available_session_date") or "").strip()
            symbol = str(row.get("symbol") or "").strip()
            if not available_date:
                continue
            summary["source_rows_with_available_session_date"] += 1
            if not source_date or source_date >= available_date or not symbol:
                raise BundleBuildError(f"invalid_t86_availability_mapping:{source_date}:{available_date}:{symbol}")
            sample_id = key_to_sample.get((available_date, symbol))
            if sample_id is None:
                continue
            if sample_id in matched:
                raise BundleBuildError(f"duplicate_t86_match:{sample_id}")
            values = {
                "t86_source_report_date": source_date,
                "t86_available_session_date": available_date,
                "t86_source_regime": str(row.get("source_regime") or "").strip(),
                "t86_observation_status": str(row.get("observation_status") or "").strip(),
            }
            for field in FLOW_FIELDS:
                values[f"{field}_lag1"] = _parse_integer_or_blank(
                    row.get(field), field=field, sample_id=sample_id
                )
            matched[sample_id] = values
            summary["matched_rows"] += 1
    return matched, summary


def _write_sidecar(
    archive: ZipFile,
    sidecar_path: Path,
    key_to_sample: dict[tuple[str, str], str],
    matched: dict[str, dict[str, str]],
) -> tuple[int, dict[str, int], dict[str, int]]:
    status_counts: dict[str, int] = {}
    missing_counts = {field: 0 for field in FLOW_FIELDS}
    row_count = 0
    with sidecar_path.open("wb") as binary_stream:
        with gzip.GzipFile(fileobj=binary_stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=SIDECAR_COLUMNS, extrasaction="ignore")
                writer.writeheader()
                with _open_gzip_csv(archive, BASE_DATA_MEMBER) as base_stream:
                    for row in csv.DictReader(base_stream):
                        sample_id = str(row["sample_id"])
                        decision_date = str(row["decision_date"])
                        symbol = str(row["symbol"])
                        if key_to_sample.get((decision_date, symbol)) != sample_id:
                            raise BundleBuildError(f"base_identity_changed_during_build:{sample_id}")
                        values = matched.pop(sample_id, None)
                        if values is None:
                            record = {
                                "sample_id": sample_id,
                                "decision_date": decision_date,
                                "symbol": symbol,
                                "t86_source_report_date": "",
                                "t86_available_session_date": "",
                                "t86_source_regime": "",
                                "t86_observation_status": "no_matching_t86_source_observation",
                            }
                            record.update({f"{field}_lag1": "" for field in FLOW_FIELDS})
                        else:
                            if values["t86_available_session_date"] != decision_date:
                                raise BundleBuildError(f"t86_available_date_join_mismatch:{sample_id}")
                            record = {
                                "sample_id": sample_id,
                                "decision_date": decision_date,
                                "symbol": symbol,
                                **values,
                            }
                        status = str(record["t86_observation_status"])
                        status_counts[status] = status_counts.get(status, 0) + 1
                        for field in FLOW_FIELDS:
                            column = f"{field}_lag1"
                            if record.get(column) in (None, ""):
                                missing_counts[field] += 1
                        writer.writerow(record)
                        row_count += 1
    if matched:
        raise BundleBuildError(f"unwritten_t86_matches:{len(matched)}")
    if row_count != len(key_to_sample):
        raise BundleBuildError(f"sidecar_row_count_mismatch:{row_count}:{len(key_to_sample)}")
    return row_count, status_counts, missing_counts


def _feature_id_sets(base_manifest: dict[str, Any]) -> dict[str, list[str]]:
    base_sets = base_manifest.get("feature_id_sets")
    if not isinstance(base_sets, dict):
        raise BundleBuildError("base_feature_id_sets_missing")
    core = base_sets.get("core_price_volume_market_context")
    if not isinstance(core, list) or not core:
        raise BundleBuildError("base_core_feature_set_missing")
    output = {
        str(name): list(values)
        for name, values in base_sets.items()
        if isinstance(values, list)
    }
    output.update(
        {
            "t86_institutional_core_lag1_optional": [
                "investment_trust_net_shares_lag1",
                "dealer_net_shares_lag1",
                "three_institution_net_shares_lag1",
            ],
            "t86_foreign_legacy_lag1_optional": ["foreign_legacy_net_shares_lag1"],
            "t86_foreign_split_lag1_optional": [
                "foreign_ex_dealer_net_shares_lag1",
                "foreign_dealer_net_shares_lag1",
            ],
        }
    )
    return output


def _verify_package(
    package_path: Path,
    expected_rows: int,
    expected_label_status_counts: dict[str, int],
    expected_mature_rows: int,
    expected_data_sha256: str,
    expected_coverage_sha256: str,
    expected_sidecar_sha256: str,
) -> dict[str, Any]:
    with ZipFile(package_path) as archive:
        bad_member = archive.testzip()
        if bad_member is not None:
            raise BundleBuildError(f"package_crc_failure:{bad_member}")
        if _sha256_bytes(archive.read(BASE_DATA_MEMBER)) != expected_data_sha256:
            raise BundleBuildError("base_dataset_member_changed")
        if _sha256_bytes(archive.read(COVERAGE_MEMBER)) != expected_coverage_sha256:
            raise BundleBuildError("coverage_member_changed")
        if _sha256_bytes(archive.read(SIDECAR_NAME)) != expected_sidecar_sha256:
            raise BundleBuildError("t86_sidecar_member_hash_mismatch")
        with _open_gzip_csv(archive, BASE_DATA_MEMBER) as base_stream:
            base_reader = csv.DictReader(base_stream)
            with _open_gzip_csv(archive, SIDECAR_NAME) as sidecar_stream:
                sidecar_reader = csv.DictReader(sidecar_stream)
                count = 0
                mature_rows = 0
                label_status_counts: dict[str, int] = {}
                for base_row, sidecar_row in zip(base_reader, sidecar_reader, strict=True):
                    identity = ("sample_id", "decision_date", "symbol")
                    if any(str(base_row[key]) != str(sidecar_row[key]) for key in identity):
                        raise BundleBuildError(f"package_sample_join_mismatch:{count}")
                    if sidecar_row["t86_observation_status"] == "observed":
                        if sidecar_row["t86_available_session_date"] != base_row["decision_date"]:
                            raise BundleBuildError(f"package_t86_available_date_mismatch:{count}")
                        if sidecar_row["t86_source_report_date"] >= base_row["decision_date"]:
                            raise BundleBuildError(f"package_t86_future_report_date:{count}")
                    label_status = str(base_row.get("label_status") or "")
                    label_status_counts[label_status] = label_status_counts.get(label_status, 0) + 1
                    if base_row.get("forward_excess_return_total_return_bp") not in (None, ""):
                        mature_rows += 1
                    count += 1
        if count != expected_rows:
            raise BundleBuildError(f"package_readback_row_count_mismatch:{count}:{expected_rows}")
        if label_status_counts != expected_label_status_counts:
            raise BundleBuildError("package_readback_label_status_changed")
        if mature_rows != expected_mature_rows:
            raise BundleBuildError(f"package_readback_mature_label_count_changed:{mature_rows}:{expected_mature_rows}")
    return {"rows": count, "mature_primary_target_rows": mature_rows, "zip_crc": "passed"}


def _write_text(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def build_bundle(base_dir: Path, t86_dir: Path, output_dir: Path, staging_dir: Path) -> dict[str, Any]:
    base_archive = base_dir / BASE_ARCHIVE_NAME
    base_capture_report = _read_json(base_dir / "capture_report.json")
    t86_manifest = _read_json(t86_dir / "manifest.json")
    t86_source = t86_dir / T86_SOURCE_NAME
    if not base_archive.is_file() or not t86_source.is_file():
        raise BundleBuildError("required_source_file_missing")
    if output_dir.exists():
        raise BundleBuildError(f"output_directory_already_exists:{output_dir}")

    base_sha = _sha256_file(base_archive)
    if base_sha != str(base_capture_report.get("archive_sha256") or ""):
        raise BundleBuildError("base_archive_hash_mismatch")
    t86_artifact = t86_manifest.get("artifacts", {}).get(T86_SOURCE_NAME)
    if not isinstance(t86_artifact, dict):
        raise BundleBuildError("t86_artifact_manifest_missing")
    t86_source_sha = _sha256_file(t86_source)
    if t86_source_sha != str(t86_artifact.get("sha256") or ""):
        raise BundleBuildError("t86_source_hash_mismatch")
    if t86_source.stat().st_size != int(t86_artifact.get("size_bytes") or -1):
        raise BundleBuildError("t86_source_size_mismatch")

    t86_source_report = _read_json(t86_dir / "source_bundle_report.json")
    t86_archive = t86_dir / "arena_observed_population_t86_candidates.zip"
    t86_archive_sha = _sha256_file(t86_archive)
    if t86_archive_sha != str(t86_source_report.get("archive_sha256") or ""):
        raise BundleBuildError("t86_source_bundle_hash_mismatch")

    sidecar_path = staging_dir / SIDECAR_NAME
    if sidecar_path.exists():
        raise BundleBuildError(f"staging_sidecar_already_exists:{sidecar_path}")
    staging_dir.mkdir(parents=True, exist_ok=True)
    with ZipFile(base_archive) as base_zip:
        base_manifest = json.loads(base_zip.read("manifest.json").decode("utf-8"))
        key_to_sample, label_status_counts, mature_rows = _read_base_rows(base_zip)
        matched, t86_summary = _read_t86_source_index(t86_source, key_to_sample)
        sidecar_rows, status_counts, missing_counts = _write_sidecar(
            base_zip, sidecar_path, key_to_sample, matched
        )
        data_member_sha = _sha256_bytes(base_zip.read(BASE_DATA_MEMBER))
        coverage_member_sha = _sha256_bytes(base_zip.read(COVERAGE_MEMBER))
        if sidecar_rows != int(base_capture_report.get("selected_sample_rows") or -1):
            raise BundleBuildError("base_sample_count_disagrees_with_capture_report")

        sidecar_sha = _sha256_file(sidecar_path)
        feature_sets = _feature_id_sets(base_manifest)
        manifest = {
            "schema_version": "baldr.arena.liquid150_t86_optional_dataset.v1",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "build_status": "complete",
            "candidate_only": True,
            "population_definition": "parent daily liquid Top-150 selected from local observed-symbol matrix",
            "parent_dataset": {
                "archive": BASE_ARCHIVE_NAME,
                "archive_sha256": base_sha,
                "dataset_member_sha256": data_member_sha,
                "coverage_member_sha256": coverage_member_sha,
                "manifest": base_manifest,
            },
            "t86_source": {
                "source_bundle_manifest_schema": t86_manifest.get("schema_version"),
                "source_bundle_archive_sha256": t86_archive_sha,
                "source_panel_file": T86_SOURCE_NAME,
                "source_panel_sha256": t86_source_sha,
                "source_panel_rows_scanned": t86_summary["source_rows_scanned"],
                "join_key": ["decision_date = available_session_date", "symbol"],
                "availability_mapping": t86_manifest.get("availability_mapping"),
                "market_scope": "TWSE T86 only; no TPEx institutional-flow rows",
            },
            "artifacts": {
                SIDECAR_NAME: {
                    "sha256": sidecar_sha,
                    "row_count": sidecar_rows,
                    "columns": list(SIDECAR_COLUMNS),
                }
            },
            "counts": {
                "selected_sample_rows": sidecar_rows,
                "t86_matched_observation_rows": t86_summary["matched_rows"],
                "t86_unmatched_sample_rows": sidecar_rows - t86_summary["matched_rows"],
                "t86_observation_status_counts": status_counts,
                "t86_numeric_missing_counts": missing_counts,
                "label_status_counts": label_status_counts,
                "matured_primary_target_rows": mature_rows,
            },
            "feature_id_sets": feature_sets,
            "qualification": {
                "formal_database_writes": False,
                "cloud_upload_performed": False,
                "model_training_performed": False,
                "label_contract_changed": False,
                "t86_is_optional": True,
                "t86_missingness_imputed": False,
            },
            "limitations": [
                "TWSE T86 only; no TPEx institutional-flow data is added, and Top-150 rows have no market identity field to classify unmatched rows by venue.",
                "The report date maps conservatively to the next TAIEX session; this is a date-level lag rule, not a measured publication timestamp.",
                "Blank source fields and unmatched rows remain missing, never zero flow.",
                "Do not concatenate foreign_legacy fields with foreign_ex_dealer or foreign_dealer fields across source_regime changes.",
                "Raw flows are shares. dealer_net_shares already represents the dealer aggregate and must not be added to dealer_own and dealer_hedging subfields.",
                "The Top-150 observed-symbol population is not an official historical tradable universe; the parent label remains gross-only and uses a TRI open proxy.",
            ],
        }
        manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        quality_text = _quality_report(manifest)
        readme_text = _readme()

        output_dir.mkdir(parents=True, exist_ok=False)
        package_path = output_dir / PACKAGE_NAME
        with ZipFile(package_path, mode="w", compression=ZIP_STORED, allowZip64=True) as package:
            for member in base_zip.namelist():
                if member in {"manifest.json", "quality_report.md", "README_COLAB.md", "capture_report.json"}:
                    continue
                package.writestr(member, base_zip.read(member), compress_type=ZIP_STORED)
            package.write(sidecar_path, arcname=SIDECAR_NAME, compress_type=ZIP_STORED)
            package.writestr("manifest.json", manifest_text.encode("utf-8"), compress_type=ZIP_STORED)
            package.writestr("quality_report.md", quality_text.encode("utf-8"), compress_type=ZIP_STORED)
            package.writestr("README_COLAB.md", readme_text.encode("utf-8"), compress_type=ZIP_STORED)

        readback = _verify_package(
            package_path,
            sidecar_rows,
            label_status_counts,
            mature_rows,
            data_member_sha,
            coverage_member_sha,
            sidecar_sha,
        )
        for filename, content in (
            ("manifest.json", manifest_text),
            ("quality_report.md", quality_text),
            ("README_COLAB.md", readme_text),
        ):
            _write_text(output_dir / filename, content)
        report = {
            "status": "complete",
            "package": PACKAGE_NAME,
            "package_size_bytes": package_path.stat().st_size,
            "package_sha256": _sha256_file(package_path),
            "parent_archive_sha256": base_sha,
            "t86_source_sha256": t86_source_sha,
            "sidecar_sha256": sidecar_sha,
            "readback": readback,
            "output_directory": str(output_dir),
        }
        _write_text(output_dir / "capture_report.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        return report


def _quality_report(manifest: dict[str, Any]) -> str:
    counts = manifest["counts"]
    statuses = counts["t86_observation_status_counts"]
    missing = counts["t86_numeric_missing_counts"]
    lines = [
        "# Top-150 選配 TWSE T86 旁表品質報告",
        "",
        f"- Top-150 樣本列：{counts['selected_sample_rows']:,}。",
        f"- 有精確 `available_session_date + symbol` 對應的 T86 列：{counts['t86_matched_observation_rows']:,}。",
        f"- 無對應 T86 原件列：{counts['t86_unmatched_sample_rows']:,}；所有 20 個流量欄留空。",
        f"- 標籤成熟列沿用母包：{counts['matured_primary_target_rows']:,}；標籤狀態分布未改。",
        "- Join 僅在 `decision_date == available_session_date` 且 `symbol` 相同時成立；`sample_id` 保留作逐列核對。",
        "- T86 來源日映射到下一個 TAIEX 交易日。這是保守的日期級延遲，不是觀測到的發布時刻。",
        "- T86 只涵蓋 TWSE；沒有來源列或空值代表 missing，不代表買賣超為零。Top-150 沒有市場身份欄，無法對每筆 unmatched 判定市場別。",
        "- 舊制外資與新制外陸資／外資自營商分項分開保存；不要跨 regime 串接。股數欄為原始單位；自營商總額不得與自行買賣、避險子項相加。",
        "- 資料仍為 gross-only；TAIEX TRI 開盤是代理值。沒有訓練、雲端上傳或正式資料庫寫入。",
        "",
        "## T86 observation status",
        "",
    ]
    lines.extend(f"- `{name}`：{value:,}" for name, value in sorted(statuses.items()))
    lines.extend(["", "## T86 numeric field missing counts", ""])
    lines.extend(f"- `{name}_lag1`：{value:,}" for name, value in sorted(missing.items()))
    return "\n".join(lines) + "\n"


def _readme() -> str:
    return """# Arena 每日流動性 Top-150 資料包（選配 TWSE T86）

解壓後載入 `arena_liquid150_dataset.csv.gz`、`daily_liquid150_coverage.csv.gz`，以及選用的 `t86_liquid150_optional_features.csv.gz`。T86 旁表依 `sample_id` 或 `(decision_date, symbol)` 左連接。

第一階段核心特徵仍使用 `manifest.json` 的 `feature_id_sets.core_price_volume_market_context`。T86 是獨立選配實驗分支，可選 `t86_institutional_core_lag1_optional`、`t86_foreign_legacy_lag1_optional` 或 `t86_foreign_split_lag1_optional`。不要把三組同時當成同一條外資序列；輸入為股數，不是金額。

T86 只來自 TWSE。其盤後來源日映射到下一個 TAIEX 交易日，再以該日為決策日合併；這是保守的日期級可得規則，不是量到的發布時間。缺列或空值維持 missing，禁止補零。Top-150 沒有交易所身份，unmatched 樣本不能只靠代碼判定為 TPEx。

標籤、成熟時間、特徵值與母包相同。主標籤使用 TAIEX 總報酬指數開盤代理，且不含成本、滑價與成交限制。先看 `manifest.json` 和 `quality_report.md` 再選特徵欄；metadata 與 label 欄不可當模型輸入。此包未訓練、未上傳 Colab／Drive，也未寫正式資料庫。
"""


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="建立 Top-150 的可選 TWSE T86 研究旁表資料包。")
    parser.add_argument("--base-dir", type=Path, default=DEFAULT_BASE_DIR)
    parser.add_argument("--t86-dir", type=Path, default=DEFAULT_T86_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    report = build_bundle(args.base_dir, args.t86_dir, args.output_dir, args.staging_dir)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
