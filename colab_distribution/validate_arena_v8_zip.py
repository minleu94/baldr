"""唯讀驗證固定版 Baldr Arena v8 候選 ZIP 的結構與列內契約。

通過只表示封包、hash、欄位、樣本鍵、特徵型別及時間／標籤契約符合固定版。
不證明來源真實性、歷史 PIT、資料權利、雲端使用權或模型訓練資格。
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
from zipfile import ZipFile


SCHEMA = "baldr.arena.liquid150_open_recovered_candidate.v8"
STATUS = "complete_candidate_bundle_with_105_recovered_stock_open_labels"
EXPECTED_ZIP_SHA256 = "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"
TARGET = "forward_excess_return_total_return_bp"
PRIMARY = "research_candidate_scoped_action_total_return_excess"
RIGHTS_UNKNOWN = "excluded_rights_consideration_unknown_in_holding_window"
TAIL = "label_tail_not_mature"
MISSING = "missing_stock_open_endpoint"
EXPECTED_COUNTS = {
    PRIMARY: 439927,
    RIGHTS_UNKNOWN: 7690,
    TAIL: 3150,
    MISSING: 2683,
}
EXPECTED_ROWS = 453450
COMPACT = "arena_liquid150_dataset.csv.gz"
FULL = "arena_liquid150_full_candidate_matrix.csv.gz"
CALENDAR = "benchmark_daily_endpoints.csv.gz"
CORE = (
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
MAX_MEMBERS = 256
MAX_ARCHIVE_BYTES = 512_000_000
MAX_MEMBER_BYTES = 2_000_000_000
MAX_TOTAL_BYTES = 8_000_000_000
TZ_PLUS_8 = timedelta(hours=8)
TZ_PLUS_8_ZONE = timezone(TZ_PLUS_8)


class ValidationError(Exception):
    """封包內容不符合固定版契約。"""


def _json_no_duplicates(data: bytes) -> dict:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValidationError(f"duplicate_json_key:{key}")
            result[key] = value
        return result

    value = json.loads(data.decode("utf-8-sig"), object_pairs_hook=pairs)
    if not isinstance(value, dict):
        raise ValidationError("json_root_not_object")
    return value


def _hash_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _hash_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member) as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


@contextmanager
def _csv_reader(archive: ZipFile, member: str):
    raw = archive.open(member)
    binary = gzip.GzipFile(fileobj=raw, mode="rb") if member.lower().endswith(".gz") else raw
    text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
    try:
        reader = csv.DictReader(text)
        if not reader.fieldnames:
            raise ValidationError(f"csv_header_missing:{member}")
        yield tuple(reader.fieldnames), reader
    finally:
        text.close()


def _valid_member_name(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or ":" in name:
        return False
    parts = name.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _aware_timestamp(value: str):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _iso_date(value: str):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.isoformat() == value else None


def _is_integer(value: str) -> bool:
    return bool(value is not None and re.fullmatch(r"-?\d+", value.strip()))


def _artifact_checks(archive: ZipFile, artifacts: dict, member_names: set[str], check) -> None:
    def resolve(member: str):
        if member in member_names:
            return member
        suffix_matches = [name for name in member_names if name.endswith("/" + member)]
        return suffix_matches[0] if len(suffix_matches) == 1 else None

    resolved_members = {member: resolve(member) for member in artifacts}
    unresolved = [member for member, actual in resolved_members.items() if actual is None]
    check(
        "artifact_registry_members_resolve",
        not unresolved,
        {
            "unresolved_registered_members": unresolved[:20],
            "unregistered_locked_members": sorted(member_names - set(resolved_members.values()) - {"manifest.json"})[:20],
            "registered_count": len(artifacts),
        },
    )
    if not isinstance(artifacts, dict):
        check("artifact_registry_object", False, "artifacts is not an object")
        return

    for member, record in artifacts.items():
        if not isinstance(record, dict):
            check(f"artifact_record:{member}", False, "record is not an object")
            continue
        resolved_member = resolved_members.get(member)
        present = resolved_member is not None
        expected_hash = record.get("sha256")
        valid_hash = isinstance(expected_hash, str) and bool(re.fullmatch(r"[0-9a-f]{64}", expected_hash))
        actual_hash = None
        if present and valid_hash:
            try:
                actual_hash = _hash_member(archive, resolved_member)
            except Exception as exc:  # noqa: BLE001 - record the exact package failure
                actual_hash = f"error:{type(exc).__name__}:{exc}"
        check(
            f"artifact_sha256:{member}",
            present and valid_hash and actual_hash == expected_hash,
            {"present": present, "expected": expected_hash, "actual": actual_hash},
        )

        if not present or not resolved_member.lower().endswith((".csv", ".csv.gz")):
            continue
        try:
            with _csv_reader(archive, resolved_member) as (header, rows):
                declared_columns = record.get("columns")
                header_ok = declared_columns is None or list(header) == declared_columns
                declared_width = record.get("column_count")
                width_ok = declared_width is None or len(header) == declared_width
                row_count = 0
                malformed_width = False
                for row in rows:
                    row_count += 1
                    if None in row or any(value is None for value in row.values()):
                        malformed_width = True
                declared_rows = record.get("row_count")
                rows_ok = declared_rows is None or row_count == declared_rows
                check(
                    f"artifact_csv_contract:{member}",
                    header_ok and width_ok and rows_ok and not malformed_width,
                    {
                        "columns_match": header_ok,
                        "observed_columns": len(header),
                        "declared_columns": declared_width,
                        "observed_rows": row_count,
                        "declared_rows": declared_rows,
                        "malformed_row_width": malformed_width,
                    },
                )
        except Exception as exc:  # noqa: BLE001 - report each artifact failure
            check(f"artifact_csv_contract:{member}", False, f"{type(exc).__name__}:{exc}")


def validate(bundle_path: Path) -> dict:
    checks: list[dict] = []
    issues: set[str] = set()

    def check(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        if not ok:
            issues.add(name)

    if not bundle_path.is_file():
        check("bundle_is_file", False, str(bundle_path))
        return _result(checks, issues, None, {})

    archive_bytes = bundle_path.stat().st_size
    archive_sha = _hash_path(bundle_path) if archive_bytes <= MAX_ARCHIVE_BYTES else None
    check("archive_size_limit", archive_bytes <= MAX_ARCHIVE_BYTES, {"bytes": archive_bytes, "limit": MAX_ARCHIVE_BYTES})
    check("expected_bundle_sha256", archive_sha == EXPECTED_ZIP_SHA256, {"expected": EXPECTED_ZIP_SHA256, "actual": archive_sha})
    if archive_bytes > MAX_ARCHIVE_BYTES or archive_sha != EXPECTED_ZIP_SHA256:
        return _result(checks, issues, archive_sha, {"archive_bytes": archive_bytes})

    observed: dict = {"archive_bytes": archive_bytes}
    with ZipFile(bundle_path, "r") as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        member_names = set(names)
        check("member_count_limit", 0 < len(infos) <= MAX_MEMBERS, {"count": len(infos), "limit": MAX_MEMBERS})
        safe = all(_valid_member_name(name) for name in names)
        check("safe_member_paths", safe, {"invalid": [name for name in names if not _valid_member_name(name)][:20]})
        duplicates = len(names) != len(member_names) or len({name.casefold() for name in names}) != len(names)
        check("unique_member_names", not duplicates, {"entry_count": len(names), "unique_count": len(member_names)})
        oversized = [info.filename for info in infos if info.file_size > MAX_MEMBER_BYTES]
        total_size = sum(info.file_size for info in infos)
        check(
            "uncompressed_size_limits",
            not oversized and total_size <= MAX_TOTAL_BYTES,
            {"total_bytes": total_size, "oversized_members": oversized[:20], "total_limit": MAX_TOTAL_BYTES},
        )
        special = [
            info.filename
            for info in infos
            if stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1
        ]
        check("no_symlinks_or_encrypted_members", not special, {"invalid_members": special[:20]})
        if not safe or duplicates or oversized or total_size > MAX_TOTAL_BYTES or special or len(infos) > MAX_MEMBERS:
            return _result(checks, issues, archive_sha, {"archive_bytes": archive_bytes})

        try:
            bad_crc = archive.testzip()
        except Exception as exc:  # noqa: BLE001 - preserve integrity failure
            bad_crc = f"error:{type(exc).__name__}:{exc}"
        check("zip_crc", bad_crc is None, {"first_bad_member": bad_crc})
        check("manifest_present", "manifest.json" in member_names, {"present": "manifest.json" in member_names})
        if "manifest.json" not in member_names:
            return _result(checks, issues, archive_sha, observed)

        try:
            manifest = _json_no_duplicates(archive.read("manifest.json"))
        except Exception as exc:  # noqa: BLE001 - invalid manifest is a failed validation
            check("manifest_json", False, f"{type(exc).__name__}:{exc}")
            return _result(checks, issues, archive_sha, observed)

        check(
            "v8_schema_and_status",
            manifest.get("schema_version") == SCHEMA and manifest.get("status") == STATUS,
            {"schema_version": manifest.get("schema_version"), "status": manifest.get("status")},
        )
        feature_sets = manifest.get("feature_id_sets")
        features = feature_sets.get("core_price_volume_market_context") if isinstance(feature_sets, dict) else None
        check("core_feature_allowlist", features == list(CORE), {"declared": features, "expected": list(CORE)})
        check(
            "target_contract",
            (manifest.get("primary_target") or {}).get("field") == TARGET
            and (manifest.get("primary_target") or {}).get("role") == "target_not_model_feature"
            and (manifest.get("primary_target") or {}).get("numeric_type") == "integer"
            and (manifest.get("primary_target") or {}).get("unit") == "basis_points"
            and (manifest.get("primary_target") or {}).get("gross_only") is True,
            manifest.get("primary_target"),
        )
        time_fields = manifest.get("time_split_fields") or {}
        time_contract_ok = (
            time_fields.get("decision_field") == "decision_at"
            and time_fields.get("label_maturity_field") == "label_available_at"
            and "timestamps already present" in str(time_fields.get("rule", ""))
        )
        check("timestamp_split_contract", time_contract_ok, time_fields)
        forbidden_feature_tokens = (
            "audit", "evidence", "label", "status", "sample_id", "target",
            "forward_excess_return", "stock_total_return", "benchmark_total_return",
        )
        leaking = [
            feature
            for feature in features or []
            if any(token in str(feature).lower() for token in forbidden_feature_tokens)
        ]
        check("feature_allowlist_excludes_target_and_audit", not leaking, {"excluded_fields_in_allowlist": leaking})

        qualification = manifest.get("qualification") or {}
        qualification_ok = (
            qualification.get("model_training_performed") is False
            and qualification.get("cloud_upload_performed") is False
            and qualification.get("formal_database_written") is False
            and qualification.get("parent_package_modified") is False
        )
        check("package_provenance_no_training_or_upload", qualification_ok, qualification)

        artifacts = manifest.get("artifacts")
        if not isinstance(artifacts, dict):
            check("artifact_registry_object", False, "artifacts is not an object")
            return _result(checks, issues, archive_sha, observed)
        _artifact_checks(archive, artifacts, member_names, check)
        compact_meta = artifacts.get(COMPACT) or {}
        full_meta = artifacts.get(FULL) or {}
        check(
            "matrix_declared_shape",
            compact_meta.get("row_count") == EXPECTED_ROWS
            and compact_meta.get("column_count") == 53
            and full_meta.get("row_count") == EXPECTED_ROWS
            and full_meta.get("column_count") == 120
            and (manifest.get("counts") or {}).get("row_count") == EXPECTED_ROWS
            and (manifest.get("counts") or {}).get("column_count") == 120,
            {
                "compact": {"rows": compact_meta.get("row_count"), "columns": compact_meta.get("column_count")},
                "full": {"rows": full_meta.get("row_count"), "columns": full_meta.get("column_count")},
                "counts": manifest.get("counts"),
            },
        )

        declared_status_counts = (manifest.get("counts") or {}).get("primary_target_status_counts_after") or {}
        check("manifest_target_status_counts", declared_status_counts == EXPECTED_COUNTS, declared_status_counts)
        calendar_positions: dict[str, int] = {}
        try:
            with _csv_reader(archive, CALENDAR) as (calendar_header, calendar_rows):
                if "session_date" not in calendar_header:
                    raise ValidationError("benchmark_session_date_column_missing")
                sessions = [row.get("session_date", "") for row in calendar_rows]
            calendar_positions = {day: index for index, day in enumerate(sessions)}
            calendar_ok = (
                bool(sessions)
                and len(calendar_positions) == len(sessions)
                and sessions == sorted(sessions)
                and all(_iso_date(day) is not None for day in sessions)
            )
            check("benchmark_session_calendar", calendar_ok, {"sessions": len(sessions), "unique_sorted_iso_dates": calendar_ok})
        except Exception as exc:  # noqa: BLE001 - calendar is required for the session contract
            check("benchmark_session_calendar", False, f"{type(exc).__name__}:{exc}")

        status_counts: Counter[str] = Counter()
        sample_ids: set[str] = set()
        symbol_dates: set[tuple[str, str]] = set()
        date_cutoffs: dict[str, datetime] = {}
        issues_in_rows: set[str] = set()
        row_count = 0
        parity_rows = 0
        parity_mismatches = []
        invalid_sessions = []
        try:
            with _csv_reader(archive, COMPACT) as (compact_header, compact_rows), _csv_reader(
                archive, FULL
            ) as (full_header, full_rows):
                required_columns = {
                    "sample_id", "symbol", "decision_date", "decision_at", "core_features_available_at",
                    "entry_date", "exit_date", "label_available_at", TARGET, "label_status", *CORE,
                }
                missing_columns = sorted(required_columns - set(compact_header))
                check("compact_required_columns", not missing_columns, {"missing": missing_columns})
                check(
                    "compact_is_full_projection",
                    set(compact_header).issubset(set(full_header)) and len(compact_header) == 53 and len(full_header) == 120,
                    {"compact_columns": len(compact_header), "full_columns": len(full_header)},
                )

                full_by_compact = set(compact_header).issubset(set(full_header))
                full_iter = iter(full_rows)
                for compact_row in compact_rows:
                    row_count += 1
                    if None in compact_row or any(value is None for value in compact_row.values()):
                        issues_in_rows.add("compact_row_width")
                    try:
                        full_row = next(full_iter)
                    except StopIteration:
                        issues_in_rows.add("compact_full_row_count")
                        break
                    parity_rows += 1
                    if None in full_row or any(value is None for value in full_row.values()):
                        issues_in_rows.add("full_row_width")
                    if full_by_compact:
                        differing = [field for field in compact_header if compact_row.get(field) != full_row.get(field)]
                        if differing and len(parity_mismatches) < 5:
                            parity_mismatches.append({
                                "row": row_count,
                                "sample_id": compact_row.get("sample_id"),
                                "fields": differing[:20],
                            })

                    sample_id = compact_row.get("sample_id", "")
                    if not sample_id or sample_id in sample_ids:
                        issues_in_rows.add("unique_nonempty_sample_id")
                    if sample_id:
                        sample_ids.add(sample_id)
                    symbol = compact_row.get("symbol", "")
                    decision_day = compact_row.get("decision_date", "")
                    identity = (symbol, decision_day)
                    if not all(identity) or identity in symbol_dates:
                        issues_in_rows.add("symbol_decision_date_unique")
                    else:
                        symbol_dates.add(identity)

                    decision = _aware_timestamp(compact_row.get("decision_at", ""))
                    decision_date = _iso_date(decision_day)
                    if (
                        decision is None
                        or decision_date is None
                        or decision.date() != decision_date
                        or decision.strftime("%H:%M:%S") != "15:00:00"
                        or decision.utcoffset() != TZ_PLUS_8
                    ):
                        issues_in_rows.add("decision_at_1500_plus08")
                    if decision is not None:
                        prior = date_cutoffs.setdefault(decision_day, decision)
                        if prior != decision:
                            issues_in_rows.add("cross_section_decision_at_consistency")
                    feature_time = _aware_timestamp(compact_row.get("core_features_available_at", ""))
                    if decision is None or feature_time is None or feature_time != decision or feature_time > decision:
                        issues_in_rows.add("core_features_available_at_cutoff")
                    for feature in CORE:
                        if not _is_integer(compact_row.get(feature, "")):
                            issues_in_rows.add("core_features_integer_and_nonmissing")
                            break

                    status = compact_row.get("label_status", "")
                    status_counts[status] += 1
                    label_value = compact_row.get(TARGET, "")
                    label_at_text = compact_row.get("label_available_at", "")
                    if status == PRIMARY:
                        maturity = _aware_timestamp(label_at_text)
                        exit_day = _iso_date(compact_row.get("exit_date", ""))
                        exit_maturity = datetime.combine(exit_day, datetime.min.time()).replace(
                            hour=9, minute=5, tzinfo=TZ_PLUS_8_ZONE
                        ) if exit_day is not None else None
                        if (
                            not _is_integer(label_value)
                            or maturity is None
                            or maturity.utcoffset() != TZ_PLUS_8
                            or exit_maturity is None
                            or maturity < exit_maturity
                            or decision is None
                            or maturity <= decision
                        ):
                            issues_in_rows.add("primary_target_integer_and_maturity")
                    elif label_value not in (None, "") or label_at_text not in (None, ""):
                        issues_in_rows.add("nonprimary_target_must_be_missing")

                    decision_pos = calendar_positions.get(decision_day)
                    entry_day = compact_row.get("entry_date", "")
                    exit_day_text = compact_row.get("exit_date", "")
                    entry_pos = calendar_positions.get(entry_day) if entry_day else None
                    exit_pos = calendar_positions.get(exit_day_text) if exit_day_text else None
                    bad_session = (
                        decision_pos is None
                        or (entry_pos is not None and entry_pos != decision_pos + 1)
                        or (exit_pos is not None and exit_pos != decision_pos + 21)
                        or (status != TAIL and (entry_pos is None or exit_pos is None))
                    )
                    if bad_session:
                        issues_in_rows.add("t_plus_1_t_plus_21_session_maturity")
                        if len(invalid_sessions) < 10:
                            invalid_sessions.append({
                                "sample_id": sample_id,
                                "status": status,
                                "decision_date": decision_day,
                                "entry_date": entry_day,
                                "exit_date": exit_day_text,
                                "decision_position": decision_pos,
                                "entry_position": entry_pos,
                                "exit_position": exit_pos,
                            })
                try:
                    next(full_iter)
                    issues_in_rows.add("compact_full_row_count")
                except StopIteration:
                    pass

            row_contracts = {
                "compact_row_width": "compact_rows_have_declared_width",
                "full_row_width": "full_rows_have_declared_width",
                "compact_full_row_count": "compact_and_full_row_counts_match",
                "unique_nonempty_sample_id": "unique_nonempty_sample_id",
                "symbol_decision_date_unique": "symbol_decision_date_unique",
                "decision_at_1500_plus08": "decision_at_1500_plus08",
                "cross_section_decision_at_consistency": "cross_section_decision_at_consistency",
                "core_features_available_at_cutoff": "core_features_available_at_cutoff",
                "core_features_integer_and_nonmissing": "core_features_integer_and_nonmissing",
                "primary_target_integer_and_maturity": "primary_target_integer_and_maturity",
                "nonprimary_target_must_be_missing": "nonprimary_target_must_be_missing",
                "t_plus_1_t_plus_21_session_maturity": "t_plus_1_t_plus_21_session_maturity",
            }
            for issue, name in row_contracts.items():
                check(name, issue not in issues_in_rows, {"issue": issue, "examples": invalid_sessions[:5] if issue.endswith("session_maturity") else []})
            check(
                "compact_full_value_parity",
                row_count == EXPECTED_ROWS and parity_rows == EXPECTED_ROWS and not parity_mismatches,
                {"compact_rows": row_count, "paired_rows": parity_rows, "expected_rows": EXPECTED_ROWS, "first_mismatches": parity_mismatches},
            )
            check(
                "observed_target_status_counts",
                dict(status_counts) == EXPECTED_COUNTS,
                {"observed": dict(status_counts), "expected": EXPECTED_COUNTS},
            )
        except Exception as exc:  # noqa: BLE001 - keep all row-level validation failures visible
            check("matrix_stream_contract", False, f"{type(exc).__name__}:{exc}")

        observed.update({
            "row_count": row_count,
            "paired_compact_full_rows": parity_rows,
            "sample_id_count": len(sample_ids),
            "symbol_decision_date_key_count": len(symbol_dates),
            "target_status_counts": dict(status_counts),
            "core_features": list(CORE),
        })

    return _result(checks, issues, archive_sha, observed)


def _result(checks: list[dict], issues: set[str], archive_sha: str | None, observed: dict) -> dict:
    return {
        "status": "VALIDATE_ONLY_PASS" if not issues else "VALIDATE_ONLY_FAIL",
        "bundle_sha256": archive_sha,
        "checks": checks,
        "issues": sorted(issues),
        "observed": observed,
        "scope": (
            "Read-only structural, hash, schema, feature, time, label, and matrix projection checks only. "
            "Does not certify source truth, historical PIT, data rights, cloud-use permission, or training readiness. "
            "No network, database, model, training, or upload is used."
        ),
    }


def _safe_report_path(report: Path, bundle: Path) -> Path:
    report_abs = report.resolve()
    bundle_abs = bundle.resolve()
    if report_abs == bundle_abs:
        raise ValidationError("report_path_equals_bundle")
    if report_abs.exists():
        raise ValidationError("report_path_already_exists_create_only")
    if not report_abs.parent.is_dir():
        raise ValidationError("report_parent_directory_must_exist")
    return report_abs


def _write_report(path: Path, report: dict) -> None:
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        try:
            path.unlink()
        except OSError:
            pass
        raise


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="唯讀驗證固定版 Baldr Arena v8 候選 ZIP。")
    parser.add_argument("--bundle-zip", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report_path = _safe_report_path(args.report, args.bundle_zip)
        result = validate(args.bundle_zip)
        _write_report(report_path, result)
    except Exception as exc:  # noqa: BLE001 - return an actionable CLI failure
        print(json.dumps({"status": "VALIDATE_ONLY_FAIL", "error": f"{type(exc).__name__}:{exc}"}, ensure_ascii=False))
        return 2
    print(json.dumps({"status": result["status"], "report": str(report_path), "issues": result["issues"]}, ensure_ascii=False))
    return 0 if result["status"] == "VALIDATE_ONLY_PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
