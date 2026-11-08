from __future__ import annotations

"""把逐日大盤端點、歷史名稱及主標籤契約加入 Top-150 離線競技場包。"""

import argparse
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any
import uuid
from zipfile import ZIP_STORED, ZipFile


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BASE_DIR = REPO_ROOT / "output/ml_arena_liquid150_action_context_colab_dataset_20261108_v2"
DEFAULT_INPUT_DIR = REPO_ROOT / "output/ml_arena_observed_population_inputs_20261108_v2"
DEFAULT_V12_DIR = REPO_ROOT / "output/ml_arena_observed_population_20261108_v12"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "output/ml_arena_liquid150_benchmark_identity_colab_dataset_20261108_v5"
DEFAULT_STAGING_DIR = REPO_ROOT / ".pytest-owned-temp/baldr-ml-arena-benchmark-identity-20261108-01/build_staging"

BASE_ARCHIVE_NAME = "arena_liquid150_t86_action_context_dataset_v2.zip"
BASE_DATA_MEMBER = "arena_liquid150_dataset.csv.gz"
T86_MEMBER = "t86_liquid150_optional_features.csv.gz"
ACTION_MEMBER = "rights_unknown_sample_events.csv.gz"
INPUT_ARCHIVE_NAME = "arena_observed_population_inputs.zip"
V12_ARCHIVE_NAME = "arena_observed_population_v12_colab.zip"
PRICE_INPUT_MEMBER = "daily_prices_raw.csv.gz"
TAIEX_INPUT_MEMBER = "taiex_daily_raw.csv.gz"
TRI_INPUT_MEMBER = "benchmark/taiex_total_return_index_close.csv"
BENCHMARK_MEMBER = "benchmark_daily_endpoints.csv.gz"
ISSUER_NAME_MEMBER = "issuer_name_as_observed.csv.gz"
PACKAGE_NAME = "arena_liquid150_t86_action_context_benchmark_identity_dataset_v5.zip"

EXPECTED_BASE_SHA256 = "3f9d9d32d81a5020f90fb23d1d962916df767a904f9f1deb16e1e74a5e72b5e5"
EXPECTED_PRICE_INPUT_SHA256 = "e710998ad7cbae63776607c87c4b5496ec6cfc729eea664d1d2433392bc7b1fc"
EXPECTED_TAIEX_INPUT_SHA256 = "d2856ec9c892380f199f94d918d44eb3f5f6bd11abe26df6590588f1af2aec9f"
EXPECTED_TRI_INPUT_SHA256 = "147568762715a45ce5b3dc5a22153430a34d02de21971a6db166d99b5153a450"
EXPECTED_BENCHMARK_SESSIONS = 3133
EXPECTED_BENCHMARK_FIRST_DATE = "2014-01-02"
EXPECTED_BENCHMARK_LAST_DATE = "2026-11-06"

BENCHMARK_FIELDS = (
    "session_date",
    "taiex_price_index_open",
    "taiex_price_index_high",
    "taiex_price_index_low",
    "taiex_price_index_close",
    "taiex_price_index_volume",
    "total_return_index_close",
    "total_return_index_open_proxy",
    "total_return_index_open_proxy_basis",
    "source_month",
)
ISSUER_NAME_FIELDS = (
    "sample_id",
    "decision_date",
    "symbol",
    "issuer_name_as_observed",
    "issuer_name_status",
    "source_record_count",
)


class BundleBuildError(ValueError):
    """來源、join 或輸出資料包不符合本研究包契約。"""


def _sha256_stream(stream: Any) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return digest.hexdigest()


def _sha256_file(path: Path) -> str:
    with path.open("rb") as stream:
        return _sha256_stream(stream)


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise BundleBuildError(f"expected_json_object:{path.name}")
    return value


def _manifest_artifact_sha(manifest: dict[str, Any], member: str) -> str:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list):
        raise BundleBuildError("input_manifest_artifacts_invalid")
    matches = [row for row in artifacts if isinstance(row, dict) and row.get("path") == member]
    if len(matches) != 1:
        raise BundleBuildError(f"input_manifest_artifact_missing_or_duplicated:{member}")
    return str(matches[0].get("sha256") or "")


def _sidecar_sha(path: Path) -> str:
    if not path.is_file():
        raise BundleBuildError(f"archive_sha_sidecar_missing:{path.name}")
    parts = path.read_text(encoding="ascii").strip().split()
    if not parts or len(parts[0]) != 64:
        raise BundleBuildError(f"archive_sha_sidecar_invalid:{path.name}")
    return parts[0].lower()


def _verify_archive_sha(path: Path, sidecar_path: Path) -> str:
    expected = _sidecar_sha(sidecar_path)
    actual = _sha256_file(path)
    if actual != expected:
        raise BundleBuildError(f"archive_sha256_mismatch:{path.name}")
    return actual


def _zip_member_sha(archive: ZipFile, member: str) -> str:
    try:
        with archive.open(member, "r") as stream:
            return _sha256_stream(stream)
    except KeyError as exc:
        raise BundleBuildError(f"zip_member_missing:{member}") from exc


def _open_zip_csv(archive: ZipFile, member: str, *, gzipped: bool) -> io.TextIOWrapper:
    try:
        source = archive.open(member, "r")
    except KeyError as exc:
        raise BundleBuildError(f"zip_member_missing:{member}") from exc
    binary: Any = gzip.GzipFile(fileobj=source, mode="rb") if gzipped else source
    return io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")


def _parse_date(value: Any, field: str) -> str:
    text = str(value or "").strip()
    try:
        if len(text) == 8 and text.isdigit():
            return datetime.strptime(text, "%Y%m%d").date().isoformat()
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise BundleBuildError(f"invalid_date:{field}:{text}") from exc


def _parse_decimal(value: Any, field: str) -> Decimal:
    text = str(value or "").strip().replace(",", "")
    if not text:
        raise BundleBuildError(f"missing_decimal:{field}")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise BundleBuildError(f"invalid_decimal:{field}:{text}") from exc


def _format_decimal(value: Decimal) -> str:
    return format(value, "f")


def _read_parent_samples(base_archive: ZipFile) -> dict[tuple[str, str], dict[str, str]]:
    samples: dict[tuple[str, str], dict[str, str]] = {}
    with _open_zip_csv(base_archive, BASE_DATA_MEMBER, gzipped=True) as stream:
        reader = csv.DictReader(stream)
        required = {"sample_id", "decision_date", "symbol"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("base_data_required_columns_missing")
        for row in reader:
            key = (_parse_date(row.get("decision_date"), "decision_date"), str(row.get("symbol") or "").strip())
            sample_id = str(row.get("sample_id") or "").strip()
            if not key[1] or not sample_id:
                raise BundleBuildError("base_sample_identity_missing")
            if key in samples:
                raise BundleBuildError(f"duplicate_base_date_symbol:{key}")
            samples[key] = {"sample_id": sample_id, "decision_date": key[0], "symbol": key[1]}
    if not samples:
        raise BundleBuildError("base_sample_set_empty")
    return samples


def _build_issuer_name_sidecar(
    input_archive: ZipFile,
    samples_by_key: dict[tuple[str, str], dict[str, str]],
    staging_path: Path,
) -> dict[str, int]:
    names: dict[str, dict[str, Any]] = {}
    source_rows = 0
    matched_source_rows = 0
    with _open_zip_csv(input_archive, PRICE_INPUT_MEMBER, gzipped=True) as stream:
        reader = csv.DictReader(stream)
        required = {"日期", "證券代號", "證券名稱"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("daily_price_name_source_columns_missing")
        for row in reader:
            source_rows += 1
            key = (_parse_date(row.get("日期"), "daily_prices.date"), str(row.get("證券代號") or "").strip())
            sample = samples_by_key.get(key)
            if sample is None:
                continue
            matched_source_rows += 1
            sample_id = sample["sample_id"]
            name = str(row.get("證券名稱") or "").strip()
            current = names.get(sample_id)
            if current is None:
                names[sample_id] = {
                    "name": name,
                    "status": "observed" if name else "missing_name_value",
                    "source_record_count": 1,
                }
            else:
                current["source_record_count"] += 1
                if current["name"] != name:
                    current["name"] = ""
                    current["status"] = "conflicting_names_for_date_symbol"

    samples_by_id = {sample["sample_id"]: sample for sample in samples_by_key.values()}
    expected_ids = set(samples_by_id)
    for sample_id in expected_ids - names.keys():
        names[sample_id] = {
            "name": "",
            "status": "no_matching_price_source_row",
            "source_record_count": 0,
        }

    counts = {
        "selected_sample_rows": len(expected_ids),
        "matching_daily_price_source_rows": matched_source_rows,
        "daily_price_source_rows_scanned": source_rows,
        "issuer_name_observed_rows": sum(1 for value in names.values() if value["status"] == "observed"),
        "issuer_name_missing_rows": sum(
            1 for value in names.values() if value["status"] in {"missing_name_value", "no_matching_price_source_row"}
        ),
        "issuer_name_blank_value_rows": sum(1 for value in names.values() if value["status"] == "missing_name_value"),
        "issuer_name_source_row_missing_rows": sum(
            1 for value in names.values() if value["status"] == "no_matching_price_source_row"
        ),
        "issuer_name_conflict_rows": sum(
            1 for value in names.values() if value["status"] == "conflicting_names_for_date_symbol"
        ),
        "duplicate_sample_source_rows": sum(max(0, int(value["source_record_count"]) - 1) for value in names.values()),
    }
    staging_path.parent.mkdir(parents=True, exist_ok=True)
    if staging_path.exists():
        raise BundleBuildError(f"staging_sidecar_already_exists:{staging_path}")
    with staging_path.open("wb") as binary_stream:
        with gzip.GzipFile(fileobj=binary_stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=ISSUER_NAME_FIELDS, lineterminator="\n")
                writer.writeheader()
                for sample_id in sorted(expected_ids):
                    sample = samples_by_id[sample_id]
                    name = names[sample_id]
                    writer.writerow(
                        {
                            "sample_id": sample_id,
                            "decision_date": sample["decision_date"],
                            "symbol": sample["symbol"],
                            "issuer_name_as_observed": name["name"],
                            "issuer_name_status": name["status"],
                            "source_record_count": name["source_record_count"],
                        }
                    )
    return counts


def _build_benchmark_sidecar(
    input_archive: ZipFile,
    v12_archive: ZipFile,
    staging_path: Path,
) -> dict[str, Any]:
    price_index: dict[str, dict[str, str]] = {}
    with _open_zip_csv(input_archive, TAIEX_INPUT_MEMBER, gzipped=True) as stream:
        reader = csv.DictReader(stream)
        required = {"日期", "指數名稱", "開盤價", "最高價", "最低價", "收盤價", "成交量"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("taiex_price_source_columns_missing")
        for row in reader:
            if str(row.get("指數名稱") or "").strip() != "TAIEX":
                raise BundleBuildError(f"unexpected_index_name:{row.get('指數名稱')}")
            day = _parse_date(row.get("日期"), "taiex.date")
            if day in price_index:
                raise BundleBuildError(f"duplicate_taiex_session:{day}")
            for field in ("開盤價", "最高價", "最低價", "收盤價"):
                if _parse_decimal(row.get(field), f"taiex.{field}") <= 0:
                    raise BundleBuildError(f"invalid_taiex_price:{day}:{field}")
            open_value = _parse_decimal(row.get("開盤價"), "taiex.open")
            high_value = _parse_decimal(row.get("最高價"), "taiex.high")
            low_value = _parse_decimal(row.get("最低價"), "taiex.low")
            close_value = _parse_decimal(row.get("收盤價"), "taiex.close")
            if low_value > min(open_value, close_value) or high_value < max(open_value, close_value) or low_value > high_value:
                raise BundleBuildError(f"invalid_taiex_ohlc_order:{day}")
            if _parse_decimal(row.get("成交量"), "taiex.volume") < 0:
                raise BundleBuildError(f"invalid_taiex_volume:{day}")
            price_index[day] = {
                "open": str(row["開盤價"]).strip(),
                "high": str(row["最高價"]).strip(),
                "low": str(row["最低價"]).strip(),
                "close": str(row["收盤價"]).strip(),
                "volume": str(row["成交量"]).strip(),
            }

    tri_close: dict[str, tuple[str, str]] = {}
    with _open_zip_csv(v12_archive, TRI_INPUT_MEMBER, gzipped=False) as stream:
        reader = csv.DictReader(stream)
        required = {"date", "total_return_close", "source_month"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise BundleBuildError("tri_source_columns_missing")
        for row in reader:
            day = _parse_date(row.get("date"), "tri.date")
            value = _parse_decimal(row.get("total_return_close"), "tri.total_return_close")
            if value <= 0 or day in tri_close:
                raise BundleBuildError(f"invalid_or_duplicate_tri_session:{day}")
            tri_close[day] = (_format_decimal(value), str(row.get("source_month") or "").strip())

    if set(price_index) != set(tri_close):
        missing_tri = sorted(set(price_index) - set(tri_close))
        missing_price = sorted(set(tri_close) - set(price_index))
        raise BundleBuildError(f"benchmark_session_join_mismatch:{missing_tri[:5]}:{missing_price[:5]}")
    ordered_days = sorted(price_index)
    if (
        len(ordered_days) != EXPECTED_BENCHMARK_SESSIONS
        or ordered_days[0] != EXPECTED_BENCHMARK_FIRST_DATE
        or ordered_days[-1] != EXPECTED_BENCHMARK_LAST_DATE
    ):
        raise BundleBuildError(f"benchmark_session_coverage_changed:{len(ordered_days)}:{ordered_days[0]}:{ordered_days[-1]}")

    rows: list[dict[str, str]] = []
    with localcontext() as context:
        context.prec = 40
        for day in ordered_days:
            price = price_index[day]
            close = _parse_decimal(price["close"], "taiex.close")
            open_value = _parse_decimal(price["open"], "taiex.open")
            tri_value = _parse_decimal(tri_close[day][0], "tri.close")
            proxy = tri_value * open_value / close
            rows.append(
                {
                    "session_date": day,
                    "taiex_price_index_open": price["open"],
                    "taiex_price_index_high": price["high"],
                    "taiex_price_index_low": price["low"],
                    "taiex_price_index_close": price["close"],
                    "taiex_price_index_volume": price["volume"],
                    "total_return_index_close": tri_close[day][0],
                    "total_return_index_open_proxy": _format_decimal(proxy),
                    "total_return_index_open_proxy_basis": "tri_close_x_taiex_open_div_taiex_close",
                    "source_month": tri_close[day][1],
                }
            )

    staging_path.parent.mkdir(parents=True, exist_ok=True)
    if staging_path.exists():
        raise BundleBuildError(f"staging_sidecar_already_exists:{staging_path}")
    with staging_path.open("wb") as binary_stream:
        with gzip.GzipFile(fileobj=binary_stream, mode="wb", mtime=0) as compressed:
            with io.TextIOWrapper(compressed, encoding="utf-8", newline="") as text_stream:
                writer = csv.DictWriter(text_stream, fieldnames=BENCHMARK_FIELDS, lineterminator="\n")
                writer.writeheader()
                writer.writerows(rows)
    return {
        "row_count": len(rows),
        "first_date": ordered_days[0],
        "last_date": ordered_days[-1],
        "price_index_sessions": len(price_index),
        "tri_sessions": len(tri_close),
        "missing_price_or_tri_sessions": 0,
    }


def _read_gzip_csv(path: Path) -> list[dict[str, str]]:
    with gzip.open(path, "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _readback(
    package_path: Path,
    base_data_sha: str,
    t86_sha: str,
    action_sha: str,
    benchmark_sha: str,
    issuer_name_sha: str,
    expected_manifest: dict[str, Any],
    expected_quality: str,
    expected_readme: str,
    benchmark_report: dict[str, Any],
    issuer_counts: dict[str, int],
    expected_samples: dict[tuple[str, str], dict[str, str]],
    expected_parent_member_shas: dict[str, str],
) -> dict[str, Any]:
    with ZipFile(package_path) as archive:
        if archive.testzip() is not None:
            raise BundleBuildError("zip_crc_failure")
        if json.loads(archive.read("manifest.json").decode("utf-8")) != expected_manifest:
            raise BundleBuildError("embedded_manifest_mismatch")
        if archive.read("quality_report.md").decode("utf-8") != expected_quality:
            raise BundleBuildError("embedded_quality_report_mismatch")
        if archive.read("README_COLAB.md").decode("utf-8") != expected_readme:
            raise BundleBuildError("embedded_readme_mismatch")
        for member, expected_sha in (
            (BASE_DATA_MEMBER, base_data_sha),
            (T86_MEMBER, t86_sha),
            (ACTION_MEMBER, action_sha),
            (BENCHMARK_MEMBER, benchmark_sha),
            (ISSUER_NAME_MEMBER, issuer_name_sha),
        ):
            if _sha256_bytes(archive.read(member)) != expected_sha:
                raise BundleBuildError(f"package_member_sha_mismatch:{member}")
        for member, expected_sha in expected_parent_member_shas.items():
            if _zip_member_sha(archive, member) != expected_sha:
                raise BundleBuildError(f"parent_member_sha_mismatch:{member}")
        benchmark_rows = _read_gzip_csv_bytes(archive.read(BENCHMARK_MEMBER))
        if len(benchmark_rows) != benchmark_report["row_count"]:
            raise BundleBuildError("benchmark_sidecar_row_count_mismatch")
        if (
            not benchmark_rows
            or benchmark_rows[0]["session_date"] != benchmark_report["first_date"]
            or benchmark_rows[-1]["session_date"] != benchmark_report["last_date"]
        ):
            raise BundleBuildError("benchmark_sidecar_date_bounds_mismatch")
        seen_benchmark_days: set[str] = set()
        with localcontext() as context:
            context.prec = 40
            for row in benchmark_rows:
                day = row["session_date"]
                if day in seen_benchmark_days:
                    raise BundleBuildError(f"duplicate_benchmark_sidecar_day:{day}")
                seen_benchmark_days.add(day)
                expected_proxy = (
                    _parse_decimal(row["total_return_index_close"], "readback.tri_close")
                    * _parse_decimal(row["taiex_price_index_open"], "readback.taiex_open")
                    / _parse_decimal(row["taiex_price_index_close"], "readback.taiex_close")
                )
                if _parse_decimal(row["total_return_index_open_proxy"], "readback.tri_open_proxy") != expected_proxy:
                    raise BundleBuildError(f"benchmark_open_proxy_mismatch:{day}")
        name_rows = _read_gzip_csv_bytes(archive.read(ISSUER_NAME_MEMBER))
        if len(name_rows) != issuer_counts["selected_sample_rows"]:
            raise BundleBuildError("issuer_name_sidecar_row_count_mismatch")
        expected_by_id = {value["sample_id"]: value for value in expected_samples.values()}
        seen_ids: set[str] = set()
        name_status_counts: dict[str, int] = {}
        total_source_records = 0
        duplicate_source_records = 0
        for row in name_rows:
            sample_id = row["sample_id"]
            if sample_id in seen_ids or sample_id not in expected_by_id:
                raise BundleBuildError(f"issuer_name_sidecar_identity_invalid:{sample_id}")
            expected = expected_by_id[sample_id]
            if row["decision_date"] != expected["decision_date"] or row["symbol"] != expected["symbol"]:
                raise BundleBuildError(f"issuer_name_sidecar_identity_mismatch:{sample_id}")
            status = row["issuer_name_status"]
            name_status_counts[status] = name_status_counts.get(status, 0) + 1
            source_record_count = int(row["source_record_count"])
            if source_record_count < 0:
                raise BundleBuildError(f"issuer_name_source_record_count_invalid:{sample_id}")
            total_source_records += source_record_count
            duplicate_source_records += max(0, source_record_count - 1)
            if status == "observed" and (not row["issuer_name_as_observed"] or source_record_count == 0):
                raise BundleBuildError(f"issuer_name_observed_value_or_source_missing:{sample_id}")
            if status == "missing_name_value" and (row["issuer_name_as_observed"] or source_record_count == 0):
                raise BundleBuildError(f"issuer_name_blank_status_invalid:{sample_id}")
            if status == "no_matching_price_source_row" and (row["issuer_name_as_observed"] or source_record_count != 0):
                raise BundleBuildError(f"issuer_name_missing_source_status_invalid:{sample_id}")
            if status == "conflicting_names_for_date_symbol" and (row["issuer_name_as_observed"] or source_record_count < 2):
                raise BundleBuildError(f"issuer_name_conflict_status_invalid:{sample_id}")
            if status not in {
                "observed",
                "missing_name_value",
                "no_matching_price_source_row",
                "conflicting_names_for_date_symbol",
            }:
                raise BundleBuildError(f"issuer_name_status_unknown:{sample_id}:{status}")
            seen_ids.add(sample_id)
        if seen_ids != set(expected_by_id):
            raise BundleBuildError("issuer_name_sidecar_identity_set_mismatch")
        expected_name_status_counts = {
            key: value
            for key, value in {
                "observed": issuer_counts["issuer_name_observed_rows"],
                "missing_name_value": issuer_counts["issuer_name_blank_value_rows"],
                "no_matching_price_source_row": issuer_counts["issuer_name_source_row_missing_rows"],
                "conflicting_names_for_date_symbol": issuer_counts["issuer_name_conflict_rows"],
            }.items()
            if value
        }
        if name_status_counts != expected_name_status_counts:
            raise BundleBuildError(f"issuer_name_status_counts_mismatch:{name_status_counts}")
        if total_source_records != issuer_counts["matching_daily_price_source_rows"]:
            raise BundleBuildError("issuer_name_source_record_total_mismatch")
        if duplicate_source_records != issuer_counts["duplicate_sample_source_rows"]:
            raise BundleBuildError("issuer_name_duplicate_source_record_count_mismatch")
    return {
        "zip_crc": "passed",
        "metadata_readback": "passed",
        "inherited_parent_member_count": len(expected_parent_member_shas),
        "all_inherited_parent_members_unchanged": True,
        "benchmark_sessions": len(seen_benchmark_days),
        "issuer_name_rows": len(seen_ids),
        "mature_labels_changed": False,
    }


def _read_gzip_csv_bytes(raw: bytes) -> list[dict[str, str]]:
    with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _readme() -> str:
    return """# Baldr Arena Top-150 離線資料包 v5

本包在 v2 Top-150 價量／標籤資料、TWSE T86 選配旁表與 rights-event audit 旁表之外，加入兩份可離線對照資料及明確的主標籤契約：

- `benchmark_daily_endpoints.csv.gz`：3,133 個交易日的 TAIEX 價格指數 OHLC、官方 TRI 收盤及依 `TRI_close × TAIEX_open ÷ TAIEX_close` 推導的 TRI 開盤代理。這是標籤端點上下文，不是模型特徵；TRI 開盤仍為代理值。
- `issuer_name_as_observed.csv.gz`：按 `(decision_date, symbol)` 對回原始日線中的當日名稱，供資料檢視與報表顯示。這是標的名稱 metadata，不是模型特徵，也不代表市場、issuer episode 或普通股種類已確認。

`manifest.json` 的 `primary_target` 明列 `forward_excess_return_total_return_bp` 為主標籤、整數 bp 單位、`label_status` 狀態欄與 `label_available_at` 成熟時間欄。它是以 T+1 開盤進場、T+21 開盤出場，對 TAIEX 總報酬指數開盤代理計算的毛超額報酬；不扣交易成本。

`feature_availability_by_set` 依特徵組分開標示可用日欄位：核心價量／市場特徵使用同日 `core_features_available_at`；月營收公告日代理與嚴格雙日期版本各用自己的公告／可用日期；T86 使用旁表的 `t86_available_session_date`，且只涵蓋 TWSE。

`rights_unknown_sample_events.csv.gz` 只供標籤稽核，不可作特徵。所有 label status 與目標值沿用父包；本次沒有重算標籤、訓練模型、上傳 Colab／Drive 或寫正式資料庫。請先讀 `manifest.json` 與 `quality_report.md`。
"""


def _quality_report(manifest: dict[str, Any]) -> str:
    counts = manifest["counts"]
    rights = counts["rights_event_context"]
    benchmark = counts["benchmark_daily_endpoints"]
    names = counts["issuer_name_context"]
    lines = [
        "# Arena Top-150 v5 欄位補件品質報告",
        "",
        f"- 樣本列：{counts['selected_sample_rows']:,}；成熟主標籤：{counts['matured_primary_target_rows']:,}。",
        f"- benchmark 端點旁表：{benchmark['row_count']:,} 個交易日（{benchmark['first_date']} 至 {benchmark['last_date']}）；TAIEX OHLC 與 TRI close 日期完全對齊。",
        "- `total_return_index_open_proxy` 依官方 TRI close 與同日 TAIEX OHLC 推導，不是官方 TRI open 原始欄。旁表屬 target endpoint context，不可作特徵。",
        f"- 歷史名稱旁表：{names['issuer_name_observed_rows']:,}/{names['selected_sample_rows']:,} 個樣本列有當日名稱；missing={names['issuer_name_missing_rows']:,}、conflict={names['issuer_name_conflict_rows']:,}。",
        "- 名稱取自日線原件，只能辨識該來源當日名稱；沒有補出 market/venue、issuer_episode_id、security_type 或日級交易狀態。",
        "- 主標籤由 manifest.primary_target.field 指定為 `forward_excess_return_total_return_bp`；特徵只依 manifest.feature_id_sets 白名單選取，可用日期依 feature_availability_by_set 讀取。",
        f"- 權利事件 audit 仍為 {rights['rights_unknown_sample_rows']:,} 樣本、{rights['sample_event_pairs']:,} 配對、{rights['distinct_source_events']:,} 個命中來源事件；未重算標籤，sidecar 不可作特徵。",
        f"- 全來源公司行動 sidecar 共掃描 {rights['action_source_rows_scanned']:,} 列，其中 {rights['source_rights_unknown_rows_all_sources']:,} 列為全來源權利未知事件標記；此全來源數與 Top-150 命中事件數不可相加或混用。",
        f"- TPEx 條件欄位計數：付費認股 {rights['tpex_term_counts']['paid_rights_term_events']:,}、無償配股 {rights['tpex_term_counts']['bonus_allotment_events']:,}、兩者兼有 {rights['tpex_term_counts']['both_paid_and_bonus_events']:,}；兩者兼有包含在前兩項，不可將三數相加。",
        "- 父包核心資料、T86 旁表、rights-event sidecar、439,693 筆成熟標籤及所有 label status 原樣保留。",
        "- 本包仍是本機觀測母體的 gross-only 候選；未訓練、未上傳 Colab／Drive、未寫正式 DB。",
    ]
    return "\n".join(lines) + "\n"


def build_bundle(
    base_dir: Path,
    input_dir: Path,
    v12_dir: Path,
    output_dir: Path,
    staging_dir: Path,
) -> dict[str, Any]:
    base_archive = base_dir / BASE_ARCHIVE_NAME
    input_archive = input_dir / INPUT_ARCHIVE_NAME
    v12_archive = v12_dir / V12_ARCHIVE_NAME
    if not base_archive.is_file() or not input_archive.is_file() or not v12_archive.is_file():
        raise BundleBuildError("required_source_archive_missing")
    if output_dir.exists():
        raise BundleBuildError(f"output_directory_already_exists:{output_dir}")
    run_token = f"{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{uuid.uuid4().hex[:8]}"
    active_staging_dir = staging_dir / f"run_{run_token}"
    temporary_output_dir = output_dir.with_name(f"{output_dir.name}.building_{run_token}")
    base_report = _read_json(base_dir / "capture_report.json")
    input_manifest = _read_json(input_dir / "manifest.json")
    v12_report = _read_json(v12_dir / "capture_report.json")
    v12_manifest = _read_json(v12_dir / "manifest.json")
    base_sha = _sha256_file(base_archive)
    if base_sha != EXPECTED_BASE_SHA256 or base_sha != str(base_report.get("package_sha256") or ""):
        raise BundleBuildError("base_package_hash_mismatch")
    input_sha = _verify_archive_sha(input_archive, input_dir / f"{INPUT_ARCHIVE_NAME}.sha256")
    v12_sha = _verify_archive_sha(v12_archive, v12_dir / f"{V12_ARCHIVE_NAME}.sha256")
    if v12_sha != str(v12_report.get("archive_sha256") or ""):
        raise BundleBuildError("v12_archive_hash_mismatch")
    price_source_sha = EXPECTED_PRICE_INPUT_SHA256
    taiex_source_sha = EXPECTED_TAIEX_INPUT_SHA256
    if _manifest_artifact_sha(input_manifest, PRICE_INPUT_MEMBER) != price_source_sha:
        raise BundleBuildError("daily_price_input_manifest_hash_mismatch")
    if _manifest_artifact_sha(input_manifest, TAIEX_INPUT_MEMBER) != taiex_source_sha:
        raise BundleBuildError("taiex_input_manifest_hash_mismatch")
    tri_source_meta = v12_manifest.get("benchmark_total_return_source")
    if not isinstance(tri_source_meta, dict):
        raise BundleBuildError("tri_source_manifest_missing")
    tri_source_sha = str(tri_source_meta.get("csv_sha256") or "").removeprefix("sha256:")
    if tri_source_sha != EXPECTED_TRI_INPUT_SHA256:
        raise BundleBuildError("tri_source_expected_hash_changed")

    sidecar_name_path = active_staging_dir / ISSUER_NAME_MEMBER
    sidecar_benchmark_path = active_staging_dir / BENCHMARK_MEMBER
    if sidecar_name_path.exists() or sidecar_benchmark_path.exists():
        raise BundleBuildError("staging_sidecar_already_exists")
    staging_dir.mkdir(parents=True, exist_ok=True)

    with ZipFile(input_archive) as input_zip, ZipFile(v12_archive) as v12_zip, ZipFile(base_archive) as base_zip:
        if _zip_member_sha(input_zip, PRICE_INPUT_MEMBER) != price_source_sha:
            raise BundleBuildError("daily_price_name_source_hash_mismatch")
        if _zip_member_sha(input_zip, TAIEX_INPUT_MEMBER) != taiex_source_sha:
            raise BundleBuildError("taiex_source_hash_mismatch")
        if _zip_member_sha(v12_zip, TRI_INPUT_MEMBER) != tri_source_sha:
            raise BundleBuildError("tri_source_hash_mismatch")
        base_manifest = json.loads(base_zip.read("manifest.json").decode("utf-8"))
        replaced_metadata_members = {"manifest.json", "quality_report.md", "README_COLAB.md", "capture_report.json"}
        expected_parent_member_shas = {
            member: _zip_member_sha(base_zip, member)
            for member in base_zip.namelist()
            if member not in replaced_metadata_members
        }
        samples_by_key = _read_parent_samples(base_zip)
        expected_sample_count = int(base_manifest.get("counts", {}).get("selected_sample_rows") or -1)
        if len(samples_by_key) != expected_sample_count:
            raise BundleBuildError("base_sample_count_mismatch")
        name_counts = _build_issuer_name_sidecar(input_zip, samples_by_key, sidecar_name_path)
        benchmark_report = _build_benchmark_sidecar(input_zip, v12_zip, sidecar_benchmark_path)
        if name_counts["selected_sample_rows"] != expected_sample_count:
            raise BundleBuildError("issuer_name_sample_count_mismatch")
        if name_counts["issuer_name_conflict_rows"] != 0:
            raise BundleBuildError(f"issuer_name_conflicts:{name_counts['issuer_name_conflict_rows']}")
        base_data_sha = _sha256_bytes(base_zip.read(BASE_DATA_MEMBER))
        t86_sha = _sha256_bytes(base_zip.read(T86_MEMBER))
        action_sha = _sha256_bytes(base_zip.read(ACTION_MEMBER))

        manifest = dict(base_manifest)
        manifest["schema_version"] = "baldr.arena.liquid150_t86_action_context_benchmark_identity.v5"
        manifest["generated_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        manifest["upstream_parent_package"] = manifest.get("parent_package")
        manifest["parent_package"] = {
            "archive": BASE_ARCHIVE_NAME,
            "archive_sha256": base_sha,
            "data_member_sha256": base_data_sha,
            "t86_member_sha256": t86_sha,
            "rights_event_member_sha256": action_sha,
        }
        manifest["supplemental_source_inputs"] = {
            "input_bundle_archive": INPUT_ARCHIVE_NAME,
            "input_bundle_archive_sha256": input_sha,
            "daily_prices_raw_member_sha256": price_source_sha,
            "taiex_daily_raw_member_sha256": taiex_source_sha,
            "v12_archive": V12_ARCHIVE_NAME,
            "v12_archive_sha256": v12_sha,
            "tri_close_member_sha256": tri_source_sha,
        }
        manifest.setdefault("artifacts", {})[BENCHMARK_MEMBER] = {
            "sha256": _sha256_file(sidecar_benchmark_path),
            "row_count": benchmark_report["row_count"],
            "columns": list(BENCHMARK_FIELDS),
            "role": "target_endpoint_context_not_feature_input",
        }
        manifest["artifacts"][ISSUER_NAME_MEMBER] = {
            "sha256": _sha256_file(sidecar_name_path),
            "row_count": name_counts["selected_sample_rows"],
            "columns": list(ISSUER_NAME_FIELDS),
            "role": "metadata_not_feature_input",
        }
        manifest.setdefault("counts", {})["benchmark_daily_endpoints"] = benchmark_report
        manifest["counts"]["issuer_name_context"] = name_counts
        rights_context = dict(manifest.get("counts", {}).get("rights_event_context") or {})
        if "rights_unknown_source_event_rows" in rights_context:
            rights_context["source_rights_unknown_rows_all_sources"] = rights_context.pop(
                "rights_unknown_source_event_rows"
            )
        rights_context["count_scope"] = {
            "source_rights_unknown_rows_all_sources": "all flagged rows in the full source sidecar",
            "distinct_source_events": "unique flagged events matched to Top-150 target holding windows",
        }
        manifest["counts"]["rights_event_context"] = rights_context
        manifest["qualification"] = dict(manifest.get("qualification") or {})
        manifest["qualification"].update(
            {
                "package_primary_target_contract_added": True,
                "labels_changed_from_parent": False,
                "benchmark_daily_endpoint_values_added": True,
                "issuer_name_as_observed_added": True,
                "market_venue_identity_complete": False,
                "security_type_complete": False,
            }
        )
        manifest["feature_availability"] = {
            "scope_feature_set": "core_price_volume_market_context",
            "decision_at_field": "decision_at",
            "available_at_field": "core_features_available_at",
            "basis_field": "core_features_available_at_basis",
            "value_rule": "same as decision_at at 15:00:00+08:00",
            "basis": "Declared feature decision cutoff for same-session daily price/volume/market-context features; not the original source capture timestamp.",
        }
        manifest["feature_availability_by_set"] = {
            "core_price_volume_market_context": {
                "available_at_field": "core_features_available_at",
                "decision_at_field": "decision_at",
                "basis_field": "core_features_available_at_basis",
                "rule": "same-session daily price/volume/market context; declared cutoff equals decision_at at 15:00:00+08:00",
            },
            "optional_monthly_revenue_announcement_date_proxy": {
                "decision_at_field": "decision_at",
                "available_date_field": "monthly_revenue_announced_date",
                "rule": "announcement-date proxy; select only rows whose announcement date is not after decision date",
            },
            "optional_monthly_revenue_strict_available_date": {
                "decision_at_field": "decision_at",
                "announcement_date_field": "monthly_revenue_strict_announced_date",
                "available_date_field": "monthly_revenue_strict_available_date",
                "rule": "strict version retains both announcement and available dates for date cutoff",
            },
            "t86_institutional_core_lag1_optional": {
                "available_date_field": "t86_available_session_date",
                "scope": "TWSE only",
            },
            "t86_foreign_legacy_lag1_optional": {
                "available_date_field": "t86_available_session_date",
                "scope": "TWSE only",
            },
            "t86_foreign_split_lag1_optional": {
                "available_date_field": "t86_available_session_date",
                "scope": "TWSE only",
            },
        }
        manifest["primary_target"] = {
            "field": "forward_excess_return_total_return_bp",
            "label_available_at_field": "label_available_at",
            "unit": "basis_points",
            "numeric_type": "integer",
            "label_status_field": "label_status",
            "entry_rule": "T+1 TAIEX session open",
            "exit_rule": "T+21 TAIEX session open",
            "holding_sessions": 20,
            "maturity_rule": "T+21 09:05:00+08:00",
            "benchmark_id": "TAIEX total-return index",
            "benchmark_basis": "derived_total_return_index_open_proxy",
            "gross_only": True,
            "role": "target_not_model_feature",
        }
        manifest.setdefault("limitations", []).extend(
            [
                "The TRI open value is a derived proxy from official TRI close and same-day TAIEX price-index OHLC; no official TRI open source field is included.",
                "Issuer name is copied from the observed daily-price source for the matching date and symbol; market, issuer episode, security type, and daily execution state remain unknown.",
                "The issuer-name and benchmark endpoint sidecars are metadata/target context, not model features.",
            ]
        )
        manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
        quality_text = _quality_report(manifest)
        readme_text = _readme()

        temporary_output_dir.mkdir(parents=True, exist_ok=False)
        package_path = temporary_output_dir / PACKAGE_NAME
        with ZipFile(package_path, mode="w", compression=ZIP_STORED, allowZip64=True) as package:
            for member in base_zip.namelist():
                if member in {"manifest.json", "quality_report.md", "README_COLAB.md", "capture_report.json"}:
                    continue
                package.writestr(member, base_zip.read(member), compress_type=ZIP_STORED)
            package.write(sidecar_benchmark_path, arcname=BENCHMARK_MEMBER, compress_type=ZIP_STORED)
            package.write(sidecar_name_path, arcname=ISSUER_NAME_MEMBER, compress_type=ZIP_STORED)
            package.writestr("manifest.json", manifest_text.encode("utf-8"), compress_type=ZIP_STORED)
            package.writestr("quality_report.md", quality_text.encode("utf-8"), compress_type=ZIP_STORED)
            package.writestr("README_COLAB.md", readme_text.encode("utf-8"), compress_type=ZIP_STORED)

        readback = _readback(
            package_path,
            base_data_sha,
            t86_sha,
            action_sha,
            _sha256_file(sidecar_benchmark_path),
            _sha256_file(sidecar_name_path),
            manifest,
            quality_text,
            readme_text,
            benchmark_report,
            name_counts,
            samples_by_key,
            expected_parent_member_shas,
        )
        for filename, content in (
            ("manifest.json", manifest_text),
            ("quality_report.md", quality_text),
            ("README_COLAB.md", readme_text),
        ):
            (temporary_output_dir / filename).write_text(content, encoding="utf-8", newline="\n")
        report = {
            "status": "complete",
            "package": PACKAGE_NAME,
            "package_size_bytes": package_path.stat().st_size,
            "package_sha256": _sha256_file(package_path),
            "parent_package_sha256": base_sha,
            "input_bundle_sha256": input_sha,
            "v12_archive_sha256": v12_sha,
            "benchmark_sidecar_sha256": _sha256_file(sidecar_benchmark_path),
            "issuer_name_sidecar_sha256": _sha256_file(sidecar_name_path),
            "readback": readback,
            "output_directory": str(output_dir),
        }
        (temporary_output_dir / "capture_report.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary_output_dir.rename(output_dir)
        return report


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="加入逐日 TAIEX/TRI 標籤端點與歷史名稱 metadata。")
    parser.add_argument("--base-dir", type=Path, default=DEFAULT_BASE_DIR)
    parser.add_argument("--input-dir", type=Path, default=DEFAULT_INPUT_DIR)
    parser.add_argument("--v12-dir", type=Path, default=DEFAULT_V12_DIR)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--staging-dir", type=Path, default=DEFAULT_STAGING_DIR)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    report = build_bundle(args.base_dir, args.input_dir, args.v12_dir, args.output_dir, args.staging_dir)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
