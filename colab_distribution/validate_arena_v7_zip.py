"""Read-only structural validator for the Baldr Arena v7 candidate ZIP.

This validates package contracts only. It does not certify source truth, PIT
eligibility, training readiness, or permission to transfer data to a cloud.
"""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from datetime import datetime
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile


SCHEMA = "baldr.arena.liquid150_documented_tpex_cash_bonus.v7"
STATUS = "complete_candidate_bundle_with_documented_employee_cash_bonus_event_targets"
EXPECTED_ZIP_SHA256 = "85d20ba6ba82a7e67197571bd3311799c5b3993189f44616173736418d7dcc0c"
TARGET = "forward_excess_return_total_return_bp"
PRIMARY = "research_candidate_scoped_action_total_return_excess"
RIGHTS_UNKNOWN = "excluded_rights_consideration_unknown_in_holding_window"
TAIL = "label_tail_not_mature"
MISSING = "missing_stock_open_endpoint"
EXPECTED_COUNTS = {PRIMARY: 439822, RIGHTS_UNKNOWN: 7690, TAIL: 3150, MISSING: 2788}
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
COMPACT = "arena_liquid150_dataset.csv.gz"
FULL = "arena_liquid150_full_candidate_matrix.csv.gz"
AUDIT = "target_audit/documented_tpex_cash_bonus_target_merge_v1.csv.gz"
EVIDENCE = "target_audit/documented_employee_cash_bonus_evidence_v1.csv"
ENDPOINTS = "target_audit/source_stock_open_endpoints_v1.csv.gz"
RECEIPT = "target_audit/source_stock_open_capture_receipt_v1.json"
BENCHMARK = "benchmark_daily_endpoints.csv.gz"
EXPECTED_MISSING_KEY = ("6472", "2023-08-10")
MAX_MEMBERS = 256
MAX_ARCHIVE_BYTES = 512_000_000
MAX_MEMBER_BYTES = 2_000_000_000
MAX_TOTAL_BYTES = 8_000_000_000


class ValidationError(Exception):
    pass


def _json_no_duplicates(data: bytes) -> dict:
    def pairs(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValidationError(f"duplicate_json_key:{key}")
            out[key] = value
        return out

    value = json.loads(data.decode("utf-8"), object_pairs_hook=pairs)
    if not isinstance(value, dict):
        raise ValidationError("json_root_not_object")
    return value


def _hash_member(archive: ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    with archive.open(member) as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _hash_path(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _csv_rows(archive: ZipFile, member: str):
    raw = archive.open(member)
    try:
        compressed = gzip.GzipFile(fileobj=raw, mode="rb") if member.endswith(".gz") else raw
        text = io.TextIOWrapper(compressed, encoding="utf-8-sig", newline="")
        reader = csv.DictReader(text)
        if not reader.fieldnames:
            raise ValidationError(f"csv_header_missing:{member}")
        yield tuple(reader.fieldnames), reader
    finally:
        raw.close()


def _valid_member_name(name: str) -> bool:
    if not name or "\\" in name or name.startswith("/") or ":" in name:
        return False
    parts = name.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _timestamp(value: str):
    try:
        dt = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo is not None else None


def _safe_report_path(report: Path, bundle: Path):
    report_abs = report.resolve()
    bundle_abs = bundle.resolve()
    if report_abs == bundle_abs:
        raise ValidationError("report_path_equals_bundle")
    if report_abs.exists():
        raise ValidationError("report_path_already_exists_create_only")
    if not report_abs.parent.is_dir():
        raise ValidationError("report_parent_directory_must_exist")
    return report_abs


def _write_report(path: Path, report: dict):
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(path, flags, 0o600)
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


def validate(bundle_path: Path) -> dict:
    checks: list[dict] = []
    issues: set[str] = set()

    def check(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        if not ok:
            issues.add(name)

    archive_bytes = bundle_path.stat().st_size
    archive_sha256 = _hash_path(bundle_path) if archive_bytes <= MAX_ARCHIVE_BYTES else None
    check("archive_size_limit", archive_bytes <= MAX_ARCHIVE_BYTES,
          {"archive_bytes": archive_bytes, "limit": MAX_ARCHIVE_BYTES})
    check("expected_bundle_sha256", archive_sha256 == EXPECTED_ZIP_SHA256,
          {"expected": EXPECTED_ZIP_SHA256, "actual": archive_sha256})
    if archive_bytes > MAX_ARCHIVE_BYTES or archive_sha256 != EXPECTED_ZIP_SHA256:
        return {
            "checks": checks,
            "issues": sorted(issues),
            "status": "VALIDATE_ONLY_FAIL",
            "bundle_sha256": archive_sha256,
            "scope": "Structural candidate ZIP validation only; no DB, network, model, training, or upload.",
        }

    with ZipFile(bundle_path, "r") as archive:
        infos = archive.infolist()
        names = [item.filename for item in infos]
        check("member_count_limit", 0 < len(infos) <= MAX_MEMBERS, {"count": len(infos), "limit": MAX_MEMBERS})
        safe = all(_valid_member_name(name) for name in names)
        check("safe_member_paths", safe, {"invalid": [n for n in names if not _valid_member_name(n)][:20]})
        duplicated = len(names) != len(set(names)) or len({n.casefold() for n in names}) != len(names)
        check("unique_member_names", not duplicated, {"duplicates_or_case_collisions": len(names) - len({n.casefold() for n in names})})
        size_bad = [i.filename for i in infos if i.file_size > MAX_MEMBER_BYTES]
        total_size = sum(i.file_size for i in infos)
        check("uncompressed_size_limits", not size_bad and total_size <= MAX_TOTAL_BYTES,
              {"total_uncompressed_bytes": total_size, "member_over_limit": size_bad[:20]})
        special = [i.filename for i in infos if stat.S_ISLNK(i.external_attr >> 16) or i.flag_bits & 1]
        check("no_symlinks_or_encrypted_members", not special, {"invalid_members": special[:20]})
        if len(infos) > MAX_MEMBERS or total_size > MAX_TOTAL_BYTES or size_bad or special or not safe or duplicated:
            return {
                "checks": checks,
                "issues": sorted(issues),
                "status": "VALIDATE_ONLY_FAIL",
                "bundle_sha256": archive_sha256,
                "scope": "Structural candidate ZIP validation only; no DB, network, model, training, or upload.",
            }
        try:
            bad_crc = archive.testzip()
        except Exception as exc:
            bad_crc = f"error:{type(exc).__name__}:{exc}"
        check("zip_crc", bad_crc is None, {"first_bad_member": bad_crc})
        member_set = set(names)
        required = {"manifest.json", COMPACT, FULL, AUDIT, EVIDENCE, ENDPOINTS, RECEIPT, BENCHMARK}
        check("required_members_present", required <= member_set,
              {"missing": sorted(required - member_set)})
        if not required <= member_set or duplicated or not safe:
            return {"checks": checks, "issues": issues, "status": "VALIDATE_ONLY_FAIL"}

        manifest = _json_no_duplicates(archive.read("manifest.json"))
        check("v7_schema_and_status", manifest.get("schema_version") == SCHEMA and manifest.get("status") == STATUS,
              {"schema_version": manifest.get("schema_version"), "status": manifest.get("status")})
        feature_sets = manifest.get("feature_id_sets")
        features = feature_sets.get("core_price_volume_market_context") if isinstance(feature_sets, dict) else None
        check("exact_core_feature_allowlist", features == list(CORE), {"declared": features, "expected": list(CORE)})
        target = manifest.get("primary_target") or {}
        check("target_role_and_field", target.get("field") == TARGET and target.get("role") == "target_not_model_feature",
              {"field": target.get("field"), "role": target.get("role")})
        time_fields = manifest.get("time_split_fields") or {}
        split_ok = (time_fields.get("decision_field") == "decision_at" and
                    time_fields.get("label_maturity_field") == "label_available_at" and
                    time_fields.get("rule") == "Use the timestamps already present for chronological split and label maturity; no additional PIT-evidence prerequisite is introduced by this data package.")
        check("time_split_contract", split_ok, {"declared": time_fields})
        check("audit_fields_not_features", all(not any(token in str(f).lower() for token in ("audit", "evidence", "label", "status", "sample_id", "target")) for f in features or []),
              {"feature_count": len(features or []), "audit_or_target_fields": [f for f in features or [] if any(t in str(f).lower() for t in ("audit", "evidence", "label", "status", "sample_id", "target"))]})

        artifacts = manifest.get("artifacts")
        if not isinstance(artifacts, dict):
            check("manifest_artifact_registry", False, "artifacts is not an object")
            return {"checks": checks, "issues": issues, "status": "VALIDATE_ONLY_FAIL"}
        member_metadata: dict[str, dict] = {}
        for member, record in artifacts.items():
            if not isinstance(record, dict):
                check(f"artifact_record:{member}", False, "record is not an object")
                continue
            member_metadata[member] = record
            resolved_member = member if member in member_set else None
            if resolved_member is None:
                suffix_matches = [name for name in names if name.endswith("/" + member)]
                if len(suffix_matches) == 1:
                    resolved_member = suffix_matches[0]
            exists = resolved_member is not None
            expected_hash = record.get("sha256")
            hash_ok = bool(re.fullmatch(r"[0-9a-f]{64}", str(expected_hash or "")))
            if exists and hash_ok:
                try:
                    actual_hash = _hash_member(archive, resolved_member)
                except Exception as exc:
                    actual_hash = f"error:{type(exc).__name__}:{exc}"
                hash_ok = actual_hash == expected_hash
            else:
                actual_hash = None
                hash_ok = False
            check(f"artifact_member_sha256:{member}", hash_ok,
                  {"member_present": exists, "declared_member": member, "resolved_member": resolved_member, "expected": expected_hash, "actual": actual_hash})
            if not exists or not resolved_member.lower().endswith((".csv", ".csv.gz")):
                continue
            expected_columns = record.get("columns")
            expected_rows = record.get("row_count")
            try:
                csv_stream = _csv_rows(archive, resolved_member)
                header, rows = next(csv_stream)
                header_ok = expected_columns is None or list(header) == expected_columns
                count = 0
                for _ in rows:
                    count += 1
                csv_stream.close()
                row_ok = expected_rows is None or count == expected_rows
                width_ok = record.get("column_count") is None or len(header) == record.get("column_count")
                check(f"artifact_csv_contract:{member}", header_ok and row_ok and width_ok,
                      {"header_matches": header_ok, "observed_columns": len(header), "declared_columns": record.get("column_count"), "observed_rows": count, "declared_rows": expected_rows})
            except Exception as exc:
                check(f"artifact_csv_contract:{member}", False, f"{type(exc).__name__}:{exc}")

        check("compact_and_full_shape", all(member_metadata.get(m, {}).get("row_count") == 453450 for m in (COMPACT, FULL)) and member_metadata.get(COMPACT, {}).get("column_count") == 53 and member_metadata.get(FULL, {}).get("column_count") == 120,
              {m: {"rows": (member_metadata.get(m) or {}).get("row_count"), "columns": (member_metadata.get(m) or {}).get("column_count")} for m in (COMPACT, FULL)})
        parity_fields = (
            "sample_id", "symbol", "decision_date", "decision_at", "core_features_available_at", "entry_date", "exit_date",
            *CORE, TARGET, "label_status", "label_available_at",
        )
        parity_ok = True
        parity_rows = 0
        parity_mismatches = []
        try:
            compact_stream = _csv_rows(archive, COMPACT)
            compact_header, compact_rows = next(compact_stream)
            full_stream = _csv_rows(archive, FULL)
            full_header, full_rows = next(full_stream)
            missing_parity_columns = sorted(set(parity_fields) - set(compact_header) | set(parity_fields) - set(full_header))
            if missing_parity_columns:
                parity_ok = False
                parity_mismatches.append({"reason": "required_parity_column_missing", "columns": missing_parity_columns})
            sentinel = object()
            for row_number, (compact_row, full_row) in enumerate(zip_longest(compact_rows, full_rows, fillvalue=sentinel), start=1):
                if compact_row is sentinel or full_row is sentinel:
                    parity_ok = False
                    parity_mismatches.append({"row": row_number, "reason": "row_count_mismatch"})
                    break
                parity_rows += 1
                if parity_ok:
                    differing = [field for field in parity_fields if compact_row.get(field) != full_row.get(field)]
                    if differing:
                        parity_ok = False
                        parity_mismatches.append({"row": row_number, "sample_id": compact_row.get("sample_id"), "fields": differing[:20]})
            compact_stream.close()
            full_stream.close()
            check("compact_full_value_parity", parity_ok and parity_rows == 453450,
                  {"compared_rows": parity_rows, "expected_rows": 453450, "fields": list(parity_fields), "first_mismatches": parity_mismatches[:5]})
        except Exception as exc:
            check("compact_full_value_parity", False, f"{type(exc).__name__}:{exc}; compared_rows={parity_rows}; first_mismatches={parity_mismatches[:5]}")
        calendar_positions = {}
        try:
            calendar_stream = _csv_rows(archive, BENCHMARK)
            cal_header, cal_rows = next(calendar_stream)
            if "session_date" not in cal_header:
                raise ValidationError("benchmark_session_date_column_missing")
            calendar = [row.get("session_date", "") for row in cal_rows]
            calendar_stream.close()
            calendar_positions = {day: index for index, day in enumerate(calendar)}
            calendar_ok = bool(calendar) and len(calendar_positions) == len(calendar) and calendar == sorted(calendar)
            check("benchmark_session_calendar", calendar_ok,
                  {"sessions": len(calendar), "unique_sorted": calendar_ok})
        except Exception as exc:
            check("benchmark_session_calendar", False, f"{type(exc).__name__}:{exc}")
        observed_status: Counter[str] = Counter()
        samples: dict[str, dict] = {}
        sample_ids = set()
        cross_section_keys = set()
        sidecar_sample_ids = set()
        session_mismatch_samples = []
        try:
            sidecar_index_stream = _csv_rows(archive, AUDIT)
            _, sidecar_index_rows = next(sidecar_index_stream)
            sidecar_index_duplicates = False
            sidecar_index_count = 0
            for audit_index_row in sidecar_index_rows:
                indexed_id = audit_index_row.get("sample_id", "")
                sidecar_index_count += 1
                if not indexed_id or indexed_id in sidecar_sample_ids:
                    sidecar_index_duplicates = True
                sidecar_sample_ids.add(indexed_id)
            sidecar_index_stream.close()
            check("sidecar_index_unique", not sidecar_index_duplicates and sidecar_index_count == 73,
                  {"rows": sidecar_index_count, "unique_ids": len(sidecar_sample_ids), "expected_rows": 73})
        except Exception as exc:
            check("sidecar_index_unique", False, f"{type(exc).__name__}:{exc}")
        try:
            csv_stream = _csv_rows(archive, COMPACT)
            header, rows = next(csv_stream)
            needed = set(CORE) | {"sample_id", "decision_date", "decision_at", "core_features_available_at", "symbol", TARGET, "label_status", "label_available_at", "entry_date", "exit_date"}
            check("compact_required_columns", needed <= set(header), {"missing": sorted(needed - set(header))})
            prior_decision = None
            for row in rows:
                sid = row.get("sample_id", "")
                if not sid or sid in sample_ids:
                    issues.add("unique_nonempty_sample_id")
                if sid:
                    sample_ids.add(sid)
                    # Retain only the 73 rows referenced by the audit sidecar.
                    if sid in sidecar_sample_ids:
                        samples[sid] = {key: row.get(key, "") for key in (
                            "symbol", "decision_date", "entry_date", "exit_date", TARGET, "label_available_at"
                        )}
                cross_section_key = (row.get("symbol", ""), row.get("decision_date", ""))
                if not all(cross_section_key) or cross_section_key in cross_section_keys:
                    issues.add("symbol_decision_date_unique")
                else:
                    cross_section_keys.add(cross_section_key)
                observed_status[row.get("label_status", "")] += 1
                decision = _timestamp(row.get("decision_at", ""))
                valid_decision = decision is not None and row.get("decision_date") == decision.date().isoformat() and decision.strftime("%H:%M:%S") == "15:00:00" and decision.utcoffset().total_seconds() == 28800
                if not valid_decision:
                    issues.add("decision_at_1500_plus08")
                feature_available = _timestamp(row.get("core_features_available_at", ""))
                if feature_available is None or decision is None or feature_available != decision or feature_available > decision:
                    issues.add("core_features_available_at_cutoff")
                if decision is not None and prior_decision is not None and decision.date() == prior_decision.date() and decision != prior_decision:
                    issues.add("cross_section_decision_at_consistency")
                prior_decision = decision
                for feature in CORE:
                    value = row.get(feature)
                    if value is None or value.strip() == "" or not re.fullmatch(r"-?\d+", value.strip()):
                        issues.add("core_feature_integer_and_nonmissing")
                        break
                label_time = _timestamp(row.get("label_available_at", "")) if row.get("label_available_at") else None
                label_value = row.get(TARGET, "")
                status = row.get("label_status", "")
                if status == PRIMARY:
                    exit_maturity = _timestamp(f"{row.get('exit_date', '')}T09:05:00+08:00")
                    if not re.fullmatch(r"-?\d+", label_value or "") or label_time is None or label_time.utcoffset().total_seconds() != 28800 or exit_maturity is None or label_time < exit_maturity or not decision or label_time <= decision:
                        issues.add("primary_target_integer_and_maturity")
                elif label_value not in (None, "") or row.get("label_available_at", "") not in (None, ""):
                    issues.add("nonprimary_target_must_be_missing")
                decision_position = calendar_positions.get(row.get("decision_date", ""))
                entry_position = calendar_positions.get(row.get("entry_date", ""))
                exit_position = calendar_positions.get(row.get("exit_date", ""))
                status_for_session = row.get("label_status", "")
                session_invalid = (
                    decision_position is None or
                    (entry_position is not None and entry_position != decision_position + 1) or
                    (exit_position is not None and exit_position != decision_position + 21) or
                    (status_for_session != TAIL and (entry_position is None or exit_position is None))
                )
                if session_invalid:
                    issues.add("t_plus_1_t_plus_21_session_maturity")
                    if len(session_mismatch_samples) < 10:
                        session_mismatch_samples.append({
                            "sample_id": sid,
                            "label_status": status_for_session,
                            "decision_date": row.get("decision_date"),
                            "entry_date": row.get("entry_date"),
                            "exit_date": row.get("exit_date"),
                            "decision_position": decision_position,
                            "entry_position": entry_position,
                            "exit_position": exit_position,
                        })
            csv_stream.close()
            check("unique_nonempty_sample_id", "unique_nonempty_sample_id" not in issues, {"unique_ids": len(sample_ids), "row_count": sum(observed_status.values())})
            check("symbol_decision_date_unique", "symbol_decision_date_unique" not in issues, {"unique_keys": len(cross_section_keys), "row_count": sum(observed_status.values())})
            check("decision_at_1500_plus08", "decision_at_1500_plus08" not in issues and "cross_section_decision_at_consistency" not in issues, "every compact row uses its own date at 15:00:00+08; same-date cut is consistent")
            check("core_features_available_at_cutoff", "core_features_available_at_cutoff" not in issues, "aware timestamp equals declared decision cutoff and does not exceed decision_at")
            check("core_features_integer_and_nonmissing", "core_feature_integer_and_nonmissing" not in issues, {"features": list(CORE), "missing_or_noninteger": "see pass/fail"})
            check("primary_target_label_maturity", "primary_target_integer_and_maturity" not in issues, "primary target integer bp; maturity is at or after exit date 09:05+08 and follows decision")
            check("nonprimary_target_blank", "nonprimary_target_must_be_missing" not in issues, "non-primary target and maturity blank")
            declared_counts = (manifest.get("counts") or {}).get("primary_target_status_counts_after")
            check("target_status_counts", dict(observed_status) == EXPECTED_COUNTS and declared_counts == EXPECTED_COUNTS,
                  {"observed": dict(observed_status), "manifest": declared_counts, "expected": EXPECTED_COUNTS})
        except Exception as exc:
            check("compact_matrix_stream", False, f"{type(exc).__name__}:{exc}")

        check("t_plus_1_t_plus_21_session_maturity", "t_plus_1_t_plus_21_session_maturity" not in issues,
              {"checked_rows": sum(observed_status.values()), "calendar_sessions": len(calendar_positions), "rule": "matured rows require entry=session index + 1 and exit=session index + 21; not-yet-observed tail sessions are not required in the captured calendar", "first_mismatches": session_mismatch_samples})

        # Independently verify the new TPEx sidecar re-joins the compact matrix.
        side_status = Counter()
        side_ids = set()
        missing_keys = []
        try:
            csv_stream = _csv_rows(archive, AUDIT)
            header, rows = next(csv_stream)
            required_audit = {"sample_id", "symbol", "decision_date", "entry_date", "exit_date", "label_status_after", "label_available_at_after", "recomputed_forward_excess_return_total_return_bp", "exit_endpoint_present"}
            check("sidecar_required_columns", required_audit <= set(header), {"missing": sorted(required_audit - set(header))})
            for audit_row in rows:
                sid = audit_row.get("sample_id", "")
                side_status[audit_row.get("label_status_after", "")] += 1
                if not sid or sid in side_ids:
                    issues.add("sidecar_sample_id_unique")
                side_ids.add(sid)
                sample = samples.get(sid)
                if not sample or any(sample.get(field) != audit_row.get(field) for field in ("symbol", "decision_date", "entry_date", "exit_date")):
                    issues.add("sidecar_rejoins_compact_by_sample_id")
                state = audit_row.get("label_status_after")
                if state == PRIMARY:
                    if not sample or sample.get(TARGET) != audit_row.get("recomputed_forward_excess_return_total_return_bp") or sample.get("label_available_at") != audit_row.get("label_available_at_after"):
                        issues.add("mature_sidecar_target_and_maturity_rejoin")
                elif state == MISSING:
                    if audit_row.get("exit_endpoint_present") != "false" or audit_row.get("label_available_at_after") or (sample and (sample.get(TARGET) or sample.get("label_available_at"))):
                        issues.add("missing_sidecar_endpoint_remains_unlabeled")
                    missing_keys.append((audit_row.get("symbol"), audit_row.get("exit_date")))
            csv_stream.close()
            check("sidecar_sample_id_unique", "sidecar_sample_id_unique" not in issues, {"rows": sum(side_status.values()), "unique_ids": len(side_ids)})
            check("sidecar_rejoins_compact", "sidecar_rejoins_compact_by_sample_id" not in issues, {"rows": len(side_ids)})
            check("sidecar_72_mature_1_missing", side_status == Counter({PRIMARY: 72, MISSING: 1}), dict(side_status))
            check("sidecar_mature_labels_rejoin", "mature_sidecar_target_and_maturity_rejoin" not in issues, "recomputed target and after-maturity equal compact matrix")
            check("sidecar_missing_endpoint_key", missing_keys == [EXPECTED_MISSING_KEY], {"observed": missing_keys, "expected": [EXPECTED_MISSING_KEY]})
            check("sidecar_missing_endpoint_unlabeled", "missing_sidecar_endpoint_remains_unlabeled" not in issues, "missing stock-open endpoint has no target or maturity")
        except Exception as exc:
            check("sidecar_stream_and_rejoin", False, f"{type(exc).__name__}:{exc}")

        receipt = _json_no_duplicates(archive.read(RECEIPT))
        check("source_receipt_missing_key", receipt.get("missing_endpoint_keys") == ["6472:2023-08-10"], {"missing_endpoint_keys": receipt.get("missing_endpoint_keys")})
        check("source_receipt_capture_counts", receipt.get("requested_endpoint_count") == 146 and receipt.get("returned_stock_open_rows") == 145 and receipt.get("database_modified") is False,
              {"requested_endpoint_count": receipt.get("requested_endpoint_count"), "returned_stock_open_rows": receipt.get("returned_stock_open_rows"), "database_modified": receipt.get("database_modified")})
        endpoint_missing = []
        endpoint_rows = 0
        try:
            csv_stream = _csv_rows(archive, ENDPOINTS)
            _, rows = next(csv_stream)
            seen = set()
            invalid = False
            for row in rows:
                endpoint_rows += 1
                key = (row.get("symbol"), row.get("session_date"))
                if key in seen:
                    invalid = True
                seen.add(key)
                present = row.get("source_row_present")
                open_value = row.get("stock_open", "")
                if present == "false":
                    endpoint_missing.append(key)
                    if open_value:
                        invalid = True
                else:
                    try:
                        positive = bool(re.fullmatch(r"\d+(?:\.\d+)?", open_value or "")) and Decimal(open_value) > 0
                    except (InvalidOperation, ValueError):
                        positive = False
                    if present != "true" or not positive:
                        invalid = True
            csv_stream.close()
            check("source_endpoint_snapshot", endpoint_rows == 146 and not invalid and endpoint_missing == [EXPECTED_MISSING_KEY],
                  {"rows": endpoint_rows, "missing_keys": endpoint_missing, "expected_rows": 146})
        except Exception as exc:
            check("source_endpoint_snapshot", False, f"{type(exc).__name__}:{exc}")

    return {"checks": checks, "issues": sorted(issues), "status": "VALIDATE_ONLY_PASS" if not issues and all(c["passed"] for c in checks) else "VALIDATE_ONLY_FAIL",
            "bundle_sha256": archive_sha256,
            "scope": "Structural candidate ZIP validation only; no DB, network, model, training, or upload.",
            "not_verified": [
                "Source URL contents and issuer-document truth are not fetched or cryptographically anchored.",
                "The ZIP digest is pinned to this v7 package; this does not authenticate upstream source truth or issuer-document content.",
                "Decision and maturity timestamps are structurally checked; this validator does not independently audit feature derivation.",
                "Rows in the immature tail can have T+1/T+21 sessions beyond the last captured benchmark session; those future session dates are not independently validated.",
                "The v7 universe lacks complete historical security_type and issuer episodes; known ETF 0050 contributes 415 rows, so this is not certified as common-stock-only.",
                "This validator grants no training eligibility or cloud-upload permission.",
            ]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Validate the v7 Arena ZIP without training or extracting it.")
    parser.add_argument("--bundle-zip", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        report_path = _safe_report_path(args.report, args.bundle_zip)
        report = validate(args.bundle_zip)
        report["bundle_zip"] = str(args.bundle_zip.resolve())
        report["report_path"] = str(report_path)
        _write_report(report_path, report)
        print(report["status"])
        return 0 if report["status"] == "VALIDATE_ONLY_PASS" else 2
    except Exception as exc:
        print(f"validator_error:{type(exc).__name__}:{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
