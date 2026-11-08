from __future__ import annotations

"""把 Top-150 權利未知標籤窗口連回原始公司行動事件，僅供標籤稽核。"""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_STORED, ZipFile


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_DIR = REPO_ROOT / "output/ml_arena_liquid150_t86_colab_dataset_20261108_v1"
DEFAULT_ACTION_DIR = REPO_ROOT / "output/ml_arena_observed_population_20261108_v12"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output/ml_arena_liquid150_action_context_colab_dataset_20261108_v2"
DEFAULT_STAGING_DIR = REPO_ROOT / ".pytest-owned-temp/baldr-ml-arena-rights-event-context-20261108-01/build_staging"

BASE_ARCHIVE_NAME = "arena_liquid150_t86_optional_dataset_v1.zip"
DATA_MEMBER = "arena_liquid150_dataset.csv.gz"
T86_MEMBER = "t86_liquid150_optional_features.csv.gz"
ACTION_SOURCE_NAME = "corporate_action_factors_all_sources.csv.gz"
ACTION_MEMBER = "rights_unknown_sample_events.csv.gz"
PACKAGE_NAME = "arena_liquid150_t86_action_context_dataset_v2.zip"
RIGHTS_UNKNOWN_STATUS = "excluded_rights_consideration_unknown_in_holding_window"

ACTION_OUTPUT_COLUMNS = (
    "sample_id",
    "decision_date",
    "symbol",
    "entry_date",
    "exit_date",
    "label_status",
    "action_event_count_holding20",
    "sample_event_ordinal",
    "sample_event_count",
    "effective_date",
    "source_event_id",
    "venue",
    "source_name",
    "source_version",
    "event_type",
    "action_label",
    "factor_status",
    "rights_consideration_unknown",
    "adjustment_factor",
    "pre_event_price",
    "official_reference_price",
    "available_at",
    "source_observation_count",
    "source_observation_available_at_values_json",
    "raw_fields_json",
)


class BundleBuildError(ValueError):
    """輸入來源、標籤事件對應或輸出資料包不符合契約。"""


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


def _open_gzip_csv(archive: ZipFile, member: str) -> io.TextIOWrapper:
    try:
        compressed = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"package_member_missing:{member}") from exc
    return io.TextIOWrapper(gzip.GzipFile(fileobj=compressed, mode="rb"), encoding="utf-8-sig", newline="")


def _parse_decimal_positive(value: Any) -> bool:
    text = str(value or "").strip().replace(",", "")
    if not text or text in {"-", "--", "—", "N/A"}:
        return False
    try:
        return Decimal(text) > 0
    except InvalidOperation:
        return False


def _timestamp_sort_key(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise BundleBuildError(f"action_available_at_invalid:{value}") from exc
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _read_unknown_samples(archive: ZipFile) -> tuple[dict[str, dict[str, str]], dict[str, int], int, int]:
    samples: dict[str, dict[str, str]] = {}
    label_status_counts: dict[str, int] = {}
    matured_targets = 0
    total_rows = 0
    with _open_gzip_csv(archive, DATA_MEMBER) as stream:
        reader = csv.DictReader(stream)
        required = {
            "sample_id",
            "decision_date",
            "symbol",
            "entry_date",
            "exit_date",
            "label_status",
            "action_event_count_holding20",
            "forward_excess_return_total_return_bp",
        }
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("base_dataset_required_columns_missing")
        for row in reader:
            total_rows += 1
            status = str(row.get("label_status") or "")
            label_status_counts[status] = label_status_counts.get(status, 0) + 1
            if row.get("forward_excess_return_total_return_bp") not in (None, ""):
                matured_targets += 1
            if status != RIGHTS_UNKNOWN_STATUS:
                continue
            sample_id = str(row.get("sample_id") or "").strip()
            if not sample_id or row.get("forward_excess_return_total_return_bp") not in (None, ""):
                raise BundleBuildError(f"rights_unknown_sample_identity_or_target_invalid:{sample_id}")
            if sample_id in samples:
                raise BundleBuildError(f"duplicate_rights_unknown_sample:{sample_id}")
            samples[sample_id] = {
                key: str(row.get(key) or "").strip()
                for key in (
                    "sample_id",
                    "decision_date",
                    "symbol",
                    "entry_date",
                    "exit_date",
                    "label_status",
                    "action_event_count_holding20",
                )
            }
    if not samples:
        raise BundleBuildError("rights_unknown_sample_set_empty")
    return samples, label_status_counts, matured_targets, total_rows


def _map_action_events(
    action_path: Path,
    samples: dict[str, dict[str, str]],
) -> tuple[dict[str, list[dict[str, str]]], dict[str, Any]]:
    samples_by_symbol: dict[str, list[dict[str, str]]] = {}
    for sample in samples.values():
        samples_by_symbol.setdefault(sample["symbol"], []).append(sample)
    by_sample: dict[str, list[dict[str, str]]] = {}
    source_events_seen: dict[str, dict[str, str]] = {}
    matched_events: dict[str, dict[str, str]] = {}
    pair_counts: Counter[tuple[str, str]] = Counter()
    source_rows = 0
    rights_rows = 0
    with gzip.open(action_path, "rt", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {
            "symbol",
            "effective_date",
            "event_type",
            "adjustment_factor",
            "factor_status",
            "rights_consideration_unknown",
            "venue",
            "source_name",
            "source_event_id",
            "source_version",
            "available_at",
            "pre_event_price",
            "official_reference_price",
            "action_label",
            "raw_fields_json",
        }
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("action_source_required_columns_missing")
        for source_row in reader:
            source_rows += 1
            if str(source_row.get("rights_consideration_unknown") or "").strip().lower() not in {"true", "1", "yes"}:
                continue
            rights_rows += 1
            symbol = str(source_row.get("symbol") or "").strip()
            effective_date = str(source_row.get("effective_date") or "").strip()
            source_event_id = str(source_row.get("source_event_id") or "").strip()
            if not symbol or not effective_date or not source_event_id:
                raise BundleBuildError("rights_event_identity_missing")
            event = {
                key: str(source_row.get(key) or "").strip()
                for key in required
            }
            previous = source_events_seen.get(source_event_id)
            if previous is not None:
                if any(previous.get(key) != event.get(key) for key in required if key != "available_at"):
                    raise BundleBuildError(f"conflicting_duplicate_action_event:{source_event_id}")
                observed_times = json.loads(previous["source_observation_available_at_values_json"])
                if event["available_at"] not in observed_times:
                    observed_times.append(event["available_at"])
                observed_times = sorted(set(observed_times), key=_timestamp_sort_key)
                previous["source_observation_count"] = str(int(previous["source_observation_count"]) + 1)
                previous["source_observation_available_at_values_json"] = json.dumps(
                    observed_times, ensure_ascii=False, separators=(",", ":")
                )
                previous["available_at"] = max(observed_times, key=_timestamp_sort_key)
                continue
            event["source_observation_count"] = "1"
            event["source_observation_available_at_values_json"] = json.dumps(
                [event["available_at"]], ensure_ascii=False, separators=(",", ":")
            )
            source_events_seen[source_event_id] = event
            matching_samples = [
                sample
                for sample in samples_by_symbol.get(symbol, [])
                if sample["entry_date"] < effective_date <= sample["exit_date"]
            ]
            if not matching_samples:
                continue
            matched_events[source_event_id] = event
            for sample in matching_samples:
                by_sample.setdefault(sample["sample_id"], []).append(event)
                pair_counts[(str(event.get("venue") or ""), str(event.get("action_label") or ""))] += 1

    missing_samples = sorted(set(samples) - set(by_sample))
    if missing_samples:
        raise BundleBuildError(f"rights_unknown_samples_without_source_event:{len(missing_samples)}:{missing_samples[:5]}")
    duplicate_ids = [sample_id for sample_id, events in by_sample.items() if len({event["source_event_id"] for event in events}) != len(events)]
    if duplicate_ids:
        raise BundleBuildError(f"duplicate_sample_event_pairs:{duplicate_ids[:5]}")

    event_counts: Counter[tuple[str, str]] = Counter()
    for event in matched_events.values():
        event_counts[(event["venue"], event["action_label"])] += 1
    return by_sample, {
        "action_source_rows_scanned": source_rows,
        "rights_unknown_source_event_rows": rights_rows,
        "distinct_rights_unknown_source_events": len(matched_events),
        "matched_source_observation_duplicate_rows": sum(
            max(0, int(event["source_observation_count"]) - 1) for event in matched_events.values()
        ),
        "sample_event_pairs": sum(len(events) for events in by_sample.values()),
        "samples_with_multiple_events": sum(1 for events in by_sample.values() if len(events) > 1),
        "sample_event_pairs_by_venue_and_label": {
            f"{venue}:{label}": count for (venue, label), count in sorted(pair_counts.items())
        },
        "distinct_events_by_venue_and_label": {
            f"{venue}:{label}": count for (venue, label), count in sorted(event_counts.items())
        },
        "unique_rights_events": matched_events,
    }


def _tpex_term_counts(unique_events: dict[str, dict[str, str]]) -> dict[str, int]:
    counts = {"tpex_event_count": 0, "paid_rights_term_events": 0, "bonus_allotment_events": 0, "both_paid_and_bonus_events": 0}
    for event in unique_events.values():
        if event.get("venue") != "TPEx":
            continue
        counts["tpex_event_count"] += 1
        try:
            raw_fields = json.loads(event.get("raw_fields_json") or "{}")
        except json.JSONDecodeError as exc:
            raise BundleBuildError(f"invalid_tpex_raw_fields_json:{event.get('source_event_id')}") from exc
        paid = all(
            _parse_decimal_positive(raw_fields.get(field))
            for field in ("現金增資股數", "原股東認購股數", "現金增資認購價")
        )
        bonus = _parse_decimal_positive(raw_fields.get("每仟股無償配股"))
        if paid:
            counts["paid_rights_term_events"] += 1
        if bonus:
            counts["bonus_allotment_events"] += 1
        if paid and bonus:
            counts["both_paid_and_bonus_events"] += 1
    return counts


def _write_action_sidecar(
    staging_path: Path,
    samples: dict[str, dict[str, str]],
    by_sample: dict[str, list[dict[str, str]]],
) -> int:
    count = 0
    with staging_path.open("wb") as binary_stream:
        with gzip.GzipFile(fileobj=binary_stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=ACTION_OUTPUT_COLUMNS, extrasaction="ignore")
                writer.writeheader()
                for sample_id in sorted(samples):
                    sample = samples[sample_id]
                    events = sorted(by_sample[sample_id], key=lambda item: (item["effective_date"], item["source_event_id"]))
                    for ordinal, event in enumerate(events, start=1):
                        if not sample["entry_date"] < event["effective_date"] <= sample["exit_date"]:
                            raise BundleBuildError(f"action_event_outside_label_window:{sample_id}:{event['source_event_id']}")
                        writer.writerow(
                            {
                                **sample,
                                "sample_event_ordinal": ordinal,
                                "sample_event_count": len(events),
                                "effective_date": event["effective_date"],
                                "source_event_id": event["source_event_id"],
                                "venue": event["venue"],
                                "source_name": event["source_name"],
                                "source_version": event["source_version"],
                                "event_type": event["event_type"],
                                "action_label": event["action_label"],
                                "factor_status": event["factor_status"],
                                "rights_consideration_unknown": event["rights_consideration_unknown"],
                                "adjustment_factor": event["adjustment_factor"],
                                "pre_event_price": event["pre_event_price"],
                                "official_reference_price": event["official_reference_price"],
                                "available_at": event["available_at"],
                                "source_observation_count": event["source_observation_count"],
                                "source_observation_available_at_values_json": event[
                                    "source_observation_available_at_values_json"
                                ],
                                "raw_fields_json": event["raw_fields_json"],
                            }
                        )
                        count += 1
    return count


def _verify_package(
    package_path: Path,
    expected_base_hash: str,
    expected_t86_hash: str,
    expected_action_hash: str,
    expected_samples: dict[str, dict[str, str]],
    expected_pairs: int,
    expected_mature_labels: int,
    expected_label_status_counts: dict[str, int],
    expected_manifest: dict[str, Any],
    expected_quality_report: str,
    expected_readme: str,
) -> dict[str, Any]:
    with ZipFile(package_path) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise BundleBuildError(f"zip_crc_failure:{bad}")
        embedded_manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
        if embedded_manifest != expected_manifest:
            raise BundleBuildError("embedded_manifest_readback_mismatch")
        if archive.read("quality_report.md").decode("utf-8") != expected_quality_report:
            raise BundleBuildError("embedded_quality_report_readback_mismatch")
        if archive.read("README_COLAB.md").decode("utf-8") != expected_readme:
            raise BundleBuildError("embedded_readme_readback_mismatch")
        if _sha256_bytes(archive.read(DATA_MEMBER)) != expected_base_hash:
            raise BundleBuildError("base_dataset_changed")
        if _sha256_bytes(archive.read(T86_MEMBER)) != expected_t86_hash:
            raise BundleBuildError("t86_sidecar_changed")
        action_hash = _sha256_bytes(archive.read(ACTION_MEMBER))
        with gzip.open(io.BytesIO(archive.read(ACTION_MEMBER)), "rt", encoding="utf-8-sig", newline="") as action_stream:
            action_reader = csv.DictReader(action_stream)
            action_fields = set(action_reader.fieldnames or ())
            forward_value_fields = sorted(field for field in action_fields if field.startswith("forward_"))
            if forward_value_fields:
                raise BundleBuildError(f"action_sidecar_must_not_contain_forward_values:{forward_value_fields}")
            sample_ids: set[str] = set()
            unique_event_ids: set[str] = set()
            per_sample_ordinals: dict[str, list[int]] = {}
            per_sample_declared_counts: dict[str, int] = {}
            pairs = 0
            for row in action_reader:
                sample_id = row["sample_id"]
                expected_sample = expected_samples.get(sample_id)
                if expected_sample is None:
                    raise BundleBuildError(f"action_sidecar_has_unknown_sample:{sample_id}")
                if any(row[key] != expected_sample[key] for key in expected_sample):
                    raise BundleBuildError(f"action_sidecar_sample_identity_mismatch:{sample_id}")
                if row["label_status"] != RIGHTS_UNKNOWN_STATUS:
                    raise BundleBuildError("action_sidecar_contains_non_rights_label")
                if not row["entry_date"] < row["effective_date"] <= row["exit_date"]:
                    raise BundleBuildError("action_sidecar_event_outside_window")
                try:
                    observation_times = json.loads(row["source_observation_available_at_values_json"])
                except json.JSONDecodeError as exc:
                    raise BundleBuildError(f"action_sidecar_observation_times_invalid:{sample_id}") from exc
                if (
                    not isinstance(observation_times, list)
                    or not observation_times
                    or row["available_at"] not in observation_times
                    or int(row["source_observation_count"]) < len(observation_times)
                ):
                    raise BundleBuildError(f"action_sidecar_observation_metadata_invalid:{sample_id}")
                for observation_time in observation_times:
                    _timestamp_sort_key(str(observation_time))
                sample_ids.add(sample_id)
                unique_event_ids.add(row["source_event_id"])
                per_sample_ordinals.setdefault(sample_id, []).append(int(row["sample_event_ordinal"]))
                declared_count = int(row["sample_event_count"])
                if sample_id in per_sample_declared_counts and per_sample_declared_counts[sample_id] != declared_count:
                    raise BundleBuildError(f"action_sidecar_sample_event_count_conflict:{sample_id}")
                per_sample_declared_counts[sample_id] = declared_count
                pairs += 1
        if action_hash != expected_action_hash:
            raise BundleBuildError("action_sidecar_sha_mismatch")
        if sample_ids != set(expected_samples) or pairs != expected_pairs:
            raise BundleBuildError(f"action_sidecar_count_mismatch:{len(sample_ids)}:{pairs}")
        for sample_id, ordinals in per_sample_ordinals.items():
            if sorted(ordinals) != list(range(1, per_sample_declared_counts[sample_id] + 1)):
                raise BundleBuildError(f"action_sidecar_sample_ordinals_invalid:{sample_id}")
        expected_rights_events = expected_manifest["counts"]["rights_event_context"]["distinct_source_events"]
        if len(unique_event_ids) != expected_rights_events:
            raise BundleBuildError("action_sidecar_distinct_event_count_mismatch")

        label_status_counts: dict[str, int] = {}
        matured = 0
        rows = 0
        with _open_gzip_csv(archive, DATA_MEMBER) as stream:
            for row in csv.DictReader(stream):
                status = str(row.get("label_status") or "")
                label_status_counts[status] = label_status_counts.get(status, 0) + 1
                if row.get("forward_excess_return_total_return_bp") not in (None, ""):
                    matured += 1
                rows += 1
        if matured != expected_mature_labels or label_status_counts != expected_label_status_counts:
            raise BundleBuildError("parent_label_status_changed")
    return {
        "data_rows": rows,
        "rights_unknown_samples": len(sample_ids),
        "sample_event_pairs": pairs,
        "distinct_source_events": len(unique_event_ids),
        "mature_primary_target_rows": matured,
        "zip_crc": "passed",
        "metadata_readback": "passed",
    }


def _readme() -> str:
    return """# Arena Top-150：TWSE T86 與權利事件稽核資料包 v2

本包含 Top-150 主資料、每日 coverage、可選 T86 原始股數旁表，以及 `rights_unknown_sample_events.csv.gz`。權利事件旁表依 `sample_id` 對應原本標記 `excluded_rights_consideration_unknown_in_holding_window` 的標籤樣本；列出事件生效日、來源 ID／類別／價格欄及來源 `raw_fields_json`。同一 source event 若有重複觀測列，會以 `source_observation_count` 與 `source_observation_available_at_values_json` 保留觀測次數及全部不同的來源時間；`available_at` 欄採最新觀測時間。

**權利事件旁表只供標籤稽核，不可作模型特徵。**事件日期位於標籤持有窗口，屬結果期間資訊；本資料包沒有重算權利價值、調整因子或主標籤，原本的空標籤與 `label_status` 完全保留。TPEx 已知欄位可供後續分成配股／付費認股／並存候選，但仍需先裁決持有期總報酬口徑與避免重複調整；TWSE 欄位不足以做同等拆分。

T86 使用 `decision_date = available_session_date`、`symbol` 精確 join；TWSE 限定，缺值不補零。所有缺值／交易限制／成本及 benchmark 代理限制見 `manifest.json`、`quality_report.md` 與母包 v1 說明。此包未訓練、未上傳 Colab／Drive，也未寫正式資料庫。
"""


def _quality_report(manifest: dict[str, Any]) -> str:
    counts = manifest["counts"]
    action = counts["rights_event_context"]
    lines = [
        "# Top-150 權利事件標籤稽核旁表品質報告",
        "",
        f"- Top-150 樣本列：{counts['selected_sample_rows']:,}；成熟主標籤：{counts['matured_primary_target_rows']:,}。",
        f"- 權利對價未知樣本：{action['rights_unknown_sample_rows']:,}；對應事件配對：{action['sample_event_pairs']:,}；不同事件：{action['distinct_source_events']:,}。",
        f"- 有多個持有窗事件的樣本：{action['samples_with_multiple_events']:,}。",
        "- 旁表只保留樣本身分、標籤狀態和原始事件上下文；沒有輸出或重算任何目標值。",
        "- 持有窗口內公司行動是 label audit 資訊，不是可用特徵，禁止拿旁表欄位當模型輸入。",
        "- 原 label_status 與其餘缺值狀態不變；空標籤不得填零。",
        f"- 命中事件的重複來源觀測列：{action['matched_source_observation_duplicate_rows']:,}；不同 `available_at` 觀測值均保留在 sidecar。",
        "",
        "## 樣本－事件配對",
        "",
    ]
    lines.extend(f"- `{key}`：{value:,}" for key, value in sorted(action["sample_event_pairs_by_venue_and_label"].items()))
    lines.extend(["", "## 不同事件", ""])
    lines.extend(f"- `{key}`：{value:,}" for key, value in sorted(action["distinct_events_by_venue_and_label"].items()))
    lines.extend(["", "## TPEx 原件條件欄位覆蓋（候選分類，不是已重算標籤）", ""])
    lines.extend(
        f"- `{key}`：{value:,}"
        for key, value in sorted(action["tpex_term_counts"].items())
    )
    lines.extend(
        [
            "",
            "目前沒有定義以 `權值`、配股／認股條件和除權因子組合成持有期總報酬的正式公式；TWSE 缺少相同的分項欄。",
        ]
    )
    return "\n".join(lines) + "\n"


def build_bundle(base_dir: Path, action_dir: Path, output_dir: Path, staging_dir: Path) -> dict[str, Any]:
    base_archive = base_dir / BASE_ARCHIVE_NAME
    base_report = _read_json(base_dir / "capture_report.json")
    action_manifest = _read_json(action_dir / "manifest.json")
    action_path = action_dir / ACTION_SOURCE_NAME
    if not base_archive.is_file() or not action_path.is_file():
        raise BundleBuildError("required_source_file_missing")
    if output_dir.exists():
        raise BundleBuildError(f"output_directory_already_exists:{output_dir}")
    base_sha = _sha256_file(base_archive)
    if base_sha != str(base_report.get("package_sha256") or ""):
        raise BundleBuildError("base_package_hash_mismatch")
    source_artifact = action_manifest.get("artifacts", {}).get(ACTION_SOURCE_NAME)
    if not isinstance(source_artifact, dict):
        raise BundleBuildError("action_source_artifact_manifest_missing")
    action_source_sha = _sha256_file(action_path)
    if action_source_sha != str(source_artifact.get("sha256") or ""):
        raise BundleBuildError("action_source_hash_mismatch")
    if action_path.stat().st_size != int(source_artifact.get("size_bytes") or -1):
        raise BundleBuildError("action_source_size_mismatch")

    sidecar_path = staging_dir / ACTION_MEMBER
    if sidecar_path.exists():
        raise BundleBuildError(f"staging_sidecar_already_exists:{sidecar_path}")
    staging_dir.mkdir(parents=True, exist_ok=True)
    with ZipFile(base_archive) as base_zip:
        base_manifest = json.loads(base_zip.read("manifest.json").decode("utf-8"))
        samples, label_status_counts, matured_targets, total_rows = _read_unknown_samples(base_zip)
        by_sample, action_stats = _map_action_events(action_path, samples)
        tpex_terms = _tpex_term_counts(action_stats.pop("unique_rights_events"))
        if action_stats["sample_event_pairs"] < len(samples):
            raise BundleBuildError("rights_event_pairs_fewer_than_rights_unknown_samples")
        if len(samples) != 7823 or total_rows != int(base_manifest.get("counts", {}).get("selected_sample_rows") or -1):
            raise BundleBuildError("base_rights_sample_count_mismatch")
        _write_action_sidecar(sidecar_path, samples, by_sample)
        action_sidecar_sha = _sha256_file(sidecar_path)
        base_data_sha = _sha256_bytes(base_zip.read(DATA_MEMBER))
        t86_sha = _sha256_bytes(base_zip.read(T86_MEMBER))

        manifest = dict(base_manifest)
        manifest["schema_version"] = "baldr.arena.liquid150_t86_rights_event_context.v2"
        manifest["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["parent_package"] = {
            "archive": BASE_ARCHIVE_NAME,
            "archive_sha256": base_sha,
            "data_member_sha256": base_data_sha,
            "t86_member_sha256": t86_sha,
        }
        manifest["rights_event_source"] = {
            "matrix_source_file": ACTION_SOURCE_NAME,
            "matrix_source_sha256": action_source_sha,
            "matrix_source_schema": action_manifest.get("schema_version"),
            "source_v12_zip_sha256": action_manifest.get("input_hashes", {}).get("observed_population_v2_zip_sha256"),
            "v12_action_coverage_manifest_sha256": action_manifest.get("input_hashes", {}).get("action_coverage_manifest_sha256"),
        }
        manifest.setdefault("artifacts", {})[ACTION_MEMBER] = {
            "sha256": action_sidecar_sha,
            "row_count": action_stats["sample_event_pairs"],
            "columns": list(ACTION_OUTPUT_COLUMNS),
        }
        manifest.setdefault("counts", {})["rights_event_context"] = {
            "rights_unknown_sample_rows": len(samples),
            "sample_event_pairs": action_stats["sample_event_pairs"],
            "distinct_source_events": action_stats["distinct_rights_unknown_source_events"],
                "matched_source_observation_duplicate_rows": action_stats[
                    "matched_source_observation_duplicate_rows"
                ],
            "samples_with_multiple_events": action_stats["samples_with_multiple_events"],
            "sample_event_pairs_by_venue_and_label": action_stats["sample_event_pairs_by_venue_and_label"],
            "distinct_events_by_venue_and_label": action_stats["distinct_events_by_venue_and_label"],
            "tpex_term_counts": tpex_terms,
            "action_source_rows_scanned": action_stats["action_source_rows_scanned"],
            "rights_unknown_source_event_rows": action_stats["rights_unknown_source_event_rows"],
        }
        manifest["qualification"] = dict(manifest.get("qualification") or {})
        manifest["qualification"].update(
            {
                "rights_event_sidecar_role": "target_audit_only_not_feature_input",
                "rights_target_recomputed": False,
                "labels_changed_from_parent": False,
            }
        )
        manifest.setdefault("limitations", []).extend(
            [
                "The rights-event sidecar contains actions inside target holding windows and is audit-only; it must not be used as a feature.",
                "TPEx rights terms are surfaced but no total-return valuation policy has been selected; no rights label has been recomputed.",
                "TWSE source fields do not split rights value, dividend value, subscription shares, or subscription price into the same components.",
            ]
        )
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
            package.write(sidecar_path, arcname=ACTION_MEMBER, compress_type=ZIP_STORED)
            package.writestr("manifest.json", manifest_text.encode("utf-8"), compress_type=ZIP_STORED)
            package.writestr("quality_report.md", quality_text.encode("utf-8"), compress_type=ZIP_STORED)
            package.writestr("README_COLAB.md", readme_text.encode("utf-8"), compress_type=ZIP_STORED)

        readback = _verify_package(
            package_path,
            base_data_sha,
            t86_sha,
            action_sidecar_sha,
            samples,
            action_stats["sample_event_pairs"],
            matured_targets,
            label_status_counts,
            manifest,
            quality_text,
            readme_text,
        )
        for filename, content in (
            ("manifest.json", manifest_text),
            ("quality_report.md", quality_text),
            ("README_COLAB.md", readme_text),
        ):
            (output_dir / filename).write_text(content, encoding="utf-8", newline="\n")
        report = {
            "status": "complete",
            "package": PACKAGE_NAME,
            "package_size_bytes": package_path.stat().st_size,
            "package_sha256": _sha256_file(package_path),
            "parent_package_sha256": base_sha,
            "action_source_sha256": action_source_sha,
            "rights_action_sidecar_sha256": action_sidecar_sha,
            "readback": readback,
            "output_directory": str(output_dir),
        }
        (output_dir / "capture_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return report


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="將 Top-150 權利未知標籤窗口連回公司行動原件。")
    parser.add_argument("--base-dir", type=Path, default=DEFAULT_BASE_DIR)
    parser.add_argument("--action-dir", type=Path, default=DEFAULT_ACTION_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    report = build_bundle(args.base_dir, args.action_dir, args.output_dir, args.staging_dir)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
