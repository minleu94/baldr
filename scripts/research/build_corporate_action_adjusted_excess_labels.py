"""離線產生公司行動參考價調整的 20 session 超額報酬研究候選標籤。

本工具只讀取呼叫者明確提供的 CSV，不連網、不連資料庫、不補值、不訓練，
只允許處理 root 程式碼登錄並綁定審查收據聲明的輸入 bundle；目前尚無登錄 bundle，
因此會拒絕產生數值標籤。雜湊不構成簽章或資料源接受；輸出仍固定為 research-only、PIT=false、training=false。

輸入契約：decisions=`sample_id,issuer_episode_id,symbol,market,decision_date`；calendar=
`market,session_date,source_id,source_version,source_record_hash,source_manifest_hash,available_at`；
prices=`symbol,market,issuer_episode_id,date,open,price_basis,source_id,source_version,source_record_hash,source_manifest_hash,available_at`；
benchmark=`benchmark_id,date,open,return_basis,basis_evidence_id,basis_evidence_sha256,source_id,source_version,source_record_hash,source_manifest_hash,available_at`；
factors=`symbol,market,issuer_episode_id,event_date,event_type,adjustment_factor,adjustment_factor_formula,adjustment_basis,source_event_id,source_revision_id,revision_availability_ambiguous,source_id,source_version,source_record_hash,raw_response_sha256,source_manifest_hash,available_at`；
coverage 的 calendar／factor 完整性按市場聲明、price 按股票 episode、benchmark 按基準聲明；
factor coverage 不接受 episode 級列，遇到該類列直接拒絕，避免市場級 complete 遮蔽較窄的 partial。
factor 另須有 `all_relevant_corporate_actions` scope，並要求 `coverage_available_at`
與來源 manifest hash。調整與基準均須明示同一
`official_corporate_action_reference_adjusted_open` basis；此命名不宣稱總報酬。
"""

from __future__ import annotations

import argparse
import ast
from bisect import bisect_left, bisect_right
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext
import hashlib
import io
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


HORIZON_SESSIONS = 20
RAW_OPEN_BASIS = "raw_unadjusted_open"
ADJUSTED_BASIS = "official_corporate_action_reference_adjusted_open"
ALL_RELEVANT_EVENT_SCOPE = "all_relevant_corporate_actions"
FACTOR_FORMULAS = {
    "ex_right_dividend_result": "official_reference_price_divided_by_pre_event_close",
    "capital_reduction_resume_result": "official_resume_reference_price_divided_by_pre_reduction_close",
}
LABEL_SCHEMA = "corporate-action-adjusted-excess-label.v2"
QUALIFICATION_SCHEMA = "baldr.corporate_action_label_input_qualification.v2"
# 只有 root 在完成來源／價格基礎複核並取得審查證據後才能登記；程式不驗證身分簽章。
# 每筆綁定六個 CSV、benchmark、實作 AST 雜湊與收據檔 SHA；目前刻意留空。
# 此賦值會從實作 AST hash 計算中排除，避免註冊雜湊時形成自我參照。
ROOT_REVIEWED_INPUT_BUNDLES: Tuple[Mapping[str, Any], ...] = ()
REQUIRED_INPUT_BUNDLE_KEYS = frozenset(
    {"decisions", "calendar", "prices", "benchmark", "factors", "coverage"}
)
REQUIRED_REVIEW_SCOPES = frozenset(
    {
        "corporate_action_history_completeness",
        "reference_price_formula_and_unrounded_value",
        "factor_revision_availability",
        "price_source_clock_and_basis",
        "benchmark_source_clock_and_basis",
        "benchmark_constituent_and_corporate_action_semantics",
        "benchmark_date_alignment",
        "official_calendar",
        "issuer_episode_mapping",
    }
)
CONTRACT = {
    "schema": LABEL_SCHEMA,
    "horizon_sessions": HORIZON_SESSIONS,
    "entry": "T+1 official session open",
    "exit": "T+21 official session open",
    "stock_basis": ADJUSTED_BASIS,
    "identity_key": "issuer_episode_id",
    "factor_coverage_scope": "market_level_only",
    "factor_coverage_scope_requires_blank": ["symbol", "issuer_episode_id", "benchmark_id"],
    "factor_application": "multiply entry open by each official reference/pre-event-close factor",
    "factor_window": "entry_date < event_date <= exit_date",
    "return_unit": "integer_bp",
    "rounding": "ROUND_HALF_EVEN",
    "excess_formula": "stock_gross_return_bp - benchmark_gross_return_bp",
    "research_only": True,
    "pit_eligible": False,
    "training_eligible": False,
    "formal_source_eligible": False,
    "label_emission_gate": "exact_root_reviewed_input_bundle_sha256",
}

HASH_RE = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
DECIMAL_QUANTUM = Decimal("1")

DECISION_COLUMNS = ("sample_id", "issuer_episode_id", "symbol", "market", "decision_date")
CALENDAR_COLUMNS = (
    "market", "session_date", "source_id", "source_version",
    "source_record_hash", "source_manifest_hash", "available_at",
)
PRICE_COLUMNS = (
    "symbol", "market", "issuer_episode_id", "date", "open", "price_basis", "source_id",
    "source_version", "source_record_hash", "source_manifest_hash", "available_at",
)
BENCHMARK_COLUMNS = (
    "benchmark_id", "date", "open", "return_basis", "basis_evidence_id",
    "basis_evidence_sha256", "source_id", "source_version",
    "source_record_hash", "source_manifest_hash", "available_at",
)
FACTOR_COLUMNS = (
    "symbol", "market", "issuer_episode_id", "event_date", "event_type", "adjustment_factor",
    "adjustment_factor_formula", "adjustment_basis", "source_event_id",
    "source_revision_id", "revision_availability_ambiguous", "source_id",
    "source_version", "source_record_hash", "raw_response_sha256",
    "source_manifest_hash", "available_at",
)
COVERAGE_COLUMNS = (
    "source_role", "market", "symbol", "issuer_episode_id", "benchmark_id", "event_type",
    "coverage_start", "coverage_end", "coverage_status", "source_id",
    "source_version", "source_manifest_hash", "coverage_available_at", "basis_id",
    "basis_evidence_id", "basis_evidence_sha256",
)


class CandidateBuildError(ValueError):
    """輸入契約錯誤；不產生標籤輸出。"""


def _implementation_sha256() -> str:
    """以固定 sentinel 取代唯一的 literal 登錄，再計算標籤器 AST 指紋。"""

    source = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(Path(__file__)))
    registry_nodes = [
        (index, node)
        for index, node in enumerate(tree.body)
        if isinstance(node, ast.AnnAssign)
        and isinstance(node.target, ast.Name)
        and node.target.id == "ROOT_REVIEWED_INPUT_BUNDLES"
    ]
    if len(registry_nodes) != 1:
        raise CandidateBuildError("root_reviewed_input_bundle_registry_assignment_invalid")
    registry_index, registry_node = registry_nodes[0]
    try:
        registry_value = ast.literal_eval(registry_node.value)
    except (ValueError, TypeError, SyntaxError) as exc:
        raise CandidateBuildError("root_reviewed_input_bundle_registry_not_literal") from exc
    if not isinstance(registry_value, tuple) or any(
        not isinstance(entry, dict) for entry in registry_value
    ):
        raise CandidateBuildError("root_reviewed_input_bundle_registry_not_literal")
    sentinel = ast.copy_location(
        ast.AnnAssign(
            target=registry_node.target,
            annotation=registry_node.annotation,
            value=ast.Constant(value="__ROOT_REVIEWED_INPUT_BUNDLES__"),
            simple=registry_node.simple,
        ),
        registry_node,
    )
    body = list(tree.body)
    body[registry_index] = sentinel
    canonical = ast.dump(
        ast.Module(body=body, type_ignores=tree.type_ignores),
        annotate_fields=True,
        include_attributes=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


# 這是 import 時讀取原始碼得到的實作指紋，不是簽章或對已載入 code object 的證明。
_IMPORTED_IMPLEMENTATION_SHA256 = _implementation_sha256()


def _reject_duplicate_json_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CandidateBuildError("qualification_receipt_duplicate_json_key:" + key)
        result[key] = value
    return result


def _is_reparse_point(path: Path) -> bool:
    try:
        attributes = os.lstat(path).st_file_attributes
    except (AttributeError, OSError):
        return False
    return bool(attributes & 0x400)


def _read_qualification_receipt(
    entry: Mapping[str, Any],
    *,
    input_sha256: Mapping[str, str],
    benchmark_id: str,
    implementation_sha256: str,
) -> Dict[str, Any]:
    relative_path = _require_text(entry, "qualification_receipt_path")
    expected_receipt_hash = _normalise_hash(
        _require_text(entry, "qualification_receipt_sha256"),
        "qualification_receipt_sha256",
    )
    relative_receipt_path = Path(relative_path)
    if (
        relative_receipt_path.is_absolute()
        or len(relative_receipt_path.parts) < 3
        or tuple(part.casefold() for part in relative_receipt_path.parts[:2])
        != ("docs", "06_qa")
        or any(part in {".", ".."} for part in relative_receipt_path.parts)
    ):
        raise CandidateBuildError("qualification_receipt_path_outside_review_docs")
    repository_root = Path(__file__).resolve().parents[2]
    receipt_root = (repository_root / "docs" / "06_qa").resolve()
    try:
        receipt_root.relative_to(repository_root)
    except ValueError as exc:
        raise CandidateBuildError("qualification_receipt_root_outside_repository") from exc
    receipt_path = repository_root / relative_receipt_path
    current = repository_root
    for part in relative_receipt_path.parts:
        current = current / part
        if current.is_symlink() or _is_reparse_point(current):
            raise CandidateBuildError("qualification_receipt_path_uses_symlink")
    try:
        resolved_receipt_path = receipt_path.resolve(strict=True)
        resolved_receipt_path.relative_to(receipt_root)
        receipt_bytes = resolved_receipt_path.read_bytes()
    except (OSError, ValueError) as exc:
        raise CandidateBuildError("qualification_receipt_unavailable") from exc
    actual_receipt_hash = _sha256_bytes(receipt_bytes)
    if actual_receipt_hash != expected_receipt_hash:
        raise CandidateBuildError("qualification_receipt_hash_mismatch")
    try:
        receipt = json.loads(
            receipt_bytes.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_json_keys,
        )
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise CandidateBuildError("qualification_receipt_invalid_json") from exc
    if not isinstance(receipt, Mapping):
        raise CandidateBuildError("qualification_receipt_not_object")
    if receipt.get("schema_version") != QUALIFICATION_SCHEMA:
        raise CandidateBuildError("qualification_receipt_schema_mismatch")
    if receipt.get("status") != "root_pinned_review_receipt_claim":
        raise CandidateBuildError("qualification_receipt_status_invalid")
    if receipt.get("input_sha256") != dict(input_sha256):
        raise CandidateBuildError("qualification_receipt_input_bundle_mismatch")
    if receipt.get("benchmark_id") != benchmark_id:
        raise CandidateBuildError("qualification_receipt_benchmark_mismatch")
    if receipt.get("implementation_sha256") != implementation_sha256:
        raise CandidateBuildError("qualification_receipt_implementation_mismatch")
    if receipt.get("adjustment_basis") != ADJUSTED_BASIS:
        raise CandidateBuildError("qualification_receipt_adjustment_basis_mismatch")
    if receipt.get("benchmark_basis") != ADJUSTED_BASIS:
        raise CandidateBuildError("qualification_receipt_benchmark_basis_mismatch")
    if receipt.get("independent_review_claimed") is not True:
        raise CandidateBuildError("qualification_receipt_independent_review_claim_missing")
    _require_text(receipt, "qualification_id")
    _require_text(receipt, "root_owner_id")
    _require_text(receipt, "independent_reviewer_id")
    if receipt["root_owner_id"].strip().casefold() == receipt[
        "independent_reviewer_id"
    ].strip().casefold():
        raise CandidateBuildError("qualification_reviewer_not_independent")
    _parse_aware_timestamp(_require_text(receipt, "reviewed_at"), "reviewed_at")
    scopes = receipt.get("review_scopes")
    if (
        not isinstance(scopes, list)
        or any(not isinstance(scope, str) for scope in scopes)
        or not REQUIRED_REVIEW_SCOPES.issubset(set(scopes))
    ):
        raise CandidateBuildError("qualification_receipt_review_scope_incomplete")
    evidence = receipt.get("supporting_evidence")
    if not isinstance(evidence, list) or not evidence:
        raise CandidateBuildError("qualification_receipt_supporting_evidence_missing")
    normalized_evidence = []
    evidence_scopes = set()
    for item in evidence:
        if not isinstance(item, Mapping):
            raise CandidateBuildError("qualification_receipt_evidence_invalid")
        _require_text(item, "evidence_id")
        evidence_hash = _normalise_hash(
            _require_text(item, "sha256"), "supporting_evidence.sha256"
        )
        item_scopes = item.get("review_scopes")
        if (
            not isinstance(item_scopes, list)
            or not item_scopes
            or any(not isinstance(scope, str) for scope in item_scopes)
            or not set(item_scopes).issubset(REQUIRED_REVIEW_SCOPES)
        ):
            raise CandidateBuildError("qualification_receipt_evidence_scope_invalid")
        evidence_scopes.update(item_scopes)
        normalized_evidence.append(
            {
                "evidence_id": str(item["evidence_id"]).strip(),
                "sha256": evidence_hash,
                "review_scopes": sorted(item_scopes),
            }
        )
    if not REQUIRED_REVIEW_SCOPES.issubset(evidence_scopes):
        raise CandidateBuildError("qualification_receipt_evidence_scope_incomplete")
    return {
        "qualification_id": str(receipt["qualification_id"]).strip(),
        "receipt_path": relative_receipt_path.as_posix(),
        "receipt_sha256": actual_receipt_hash,
        "reviewed_at": str(receipt["reviewed_at"]).strip(),
        "root_owner_id": str(receipt["root_owner_id"]).strip(),
        "independent_reviewer_id": str(receipt["independent_reviewer_id"]).strip(),
        "review_scopes": sorted(scopes),
        "independent_review_claimed": True,
        "evidence_references": normalized_evidence,
        "implementation_sha256": implementation_sha256,
        "qualification_semantics": "root_pinned_receipt_claim_not_signature_or_source_acceptance",
    }


def _require_root_reviewed_input_bundle(
    input_sha256: Mapping[str, str], benchmark_id: str
) -> Dict[str, Any]:
    """只允許 root 登錄且收據 hash 可核對的精確輸入快照產生標籤。"""

    if not ROOT_REVIEWED_INPUT_BUNDLES:
        raise CandidateBuildError(
            "source_basis_and_completeness_not_independently_qualified"
        )
    if set(input_sha256) != REQUIRED_INPUT_BUNDLE_KEYS:
        raise CandidateBuildError("input_bundle_key_set_invalid")
    implementation_hash = _implementation_sha256()
    if implementation_hash != _IMPORTED_IMPLEMENTATION_SHA256:
        raise CandidateBuildError("implementation_source_changed_after_module_load")
    matches: List[Mapping[str, Any]] = []
    for entry in ROOT_REVIEWED_INPUT_BUNDLES:
        if not isinstance(entry, Mapping):
            raise CandidateBuildError("root_reviewed_input_bundle_registry_invalid")
        approved_hashes = entry.get("input_sha256")
        if not isinstance(approved_hashes, Mapping):
            raise CandidateBuildError("root_reviewed_input_bundle_registry_invalid")
        if set(approved_hashes) != REQUIRED_INPUT_BUNDLE_KEYS:
            raise CandidateBuildError("root_reviewed_input_bundle_registry_invalid")
        if entry.get("benchmark_id") != benchmark_id:
            continue
        if entry.get("implementation_sha256") != implementation_hash:
            continue
        if dict(approved_hashes) == dict(input_sha256):
            matches.append(entry)
    if len(matches) != 1:
        raise CandidateBuildError("input_bundle_not_uniquely_root_reviewed")
    return _read_qualification_receipt(
        matches[0],
        input_sha256=input_sha256,
        benchmark_id=benchmark_id,
        implementation_sha256=implementation_hash,
    )


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _normalise_hash(value: str, field: str) -> str:
    match = HASH_RE.fullmatch(value.strip())
    if not match:
        raise CandidateBuildError("invalid_sha256:" + field)
    return match.group(1).lower()


def _parse_date(value: str, field: str) -> date:
    text = value.strip()
    if not ISO_DATE_RE.fullmatch(text):
        raise CandidateBuildError("invalid_iso_date:" + field)
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise CandidateBuildError("invalid_iso_date:" + field) from exc


def _parse_aware_timestamp(value: str, field: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise CandidateBuildError("invalid_aware_timestamp:" + field) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise CandidateBuildError("timestamp_timezone_missing:" + field)
    return parsed.astimezone(timezone.utc)


def _parse_decimal(value: str, field: str, *, positive: bool = False) -> Decimal:
    try:
        number = Decimal(value.strip().replace(",", ""))
    except (InvalidOperation, AttributeError) as exc:
        raise CandidateBuildError("invalid_decimal:" + field) from exc
    if not number.is_finite() or (positive and number <= 0):
        raise CandidateBuildError("nonpositive_or_nonfinite_decimal:" + field)
    return number


def _csv_rows(path: Path, required: Sequence[str]) -> Tuple[Iterable[Dict[str, str]], str]:
    try:
        snapshot = tempfile.TemporaryFile(mode="w+b")
    except OSError as exc:
        raise CandidateBuildError("input_snapshot_unavailable:" + str(path)) from exc
    digest = hashlib.sha256()

    def file_signature(info: os.stat_result) -> Tuple[int, int, int, int]:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    try:
        before = path.stat()
        byte_count = 0
        with path.open("rb") as source:
            opened = os.fstat(source.fileno())
            if file_signature(opened) != file_signature(before):
                raise CandidateBuildError("input_changed_before_snapshot:" + str(path))
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                snapshot.write(chunk)
                digest.update(chunk)
                byte_count += len(chunk)
            after_open = os.fstat(source.fileno())
            after = path.stat()
            if (
                byte_count != before.st_size
                or file_signature(after_open) != file_signature(opened)
                or file_signature(after) != file_signature(opened)
            ):
                raise CandidateBuildError("input_changed_during_snapshot:" + str(path))
        snapshot.seek(0)
        text_snapshot = io.TextIOWrapper(snapshot, encoding="utf-8-sig", newline="")
    except CandidateBuildError:
        snapshot.close()
        raise
    except OSError as exc:
        snapshot.close()
        raise CandidateBuildError("input_snapshot_unreadable:" + str(path)) from exc
    file_digest = digest.hexdigest()

    def iter_rows() -> Iterable[Dict[str, str]]:
        try:
            reader = csv.DictReader(text_snapshot)
            if reader.fieldnames is None:
                raise CandidateBuildError("input_header_missing:" + str(path))
            missing = [column for column in required if column not in reader.fieldnames]
            if missing:
                raise CandidateBuildError(
                    "input_columns_missing:" + str(path) + ":" + ",".join(missing)
                )
            for row_number, source in enumerate(reader, start=2):
                if None in source:
                    raise CandidateBuildError(
                        "input_extra_columns:" + str(path) + ":" + str(row_number)
                    )
                yield {
                    key: (value or "").strip()
                    for key, value in source.items()
                    if key is not None
                }
        except UnicodeDecodeError as exc:
            raise CandidateBuildError("input_not_utf8:" + str(path)) from exc
        except OSError as exc:
            raise CandidateBuildError("input_unreadable:" + str(path)) from exc
        finally:
            text_snapshot.close()

    return iter_rows(), file_digest


def _require_text(row: Mapping[str, str], field: str) -> str:
    value = row.get(field, "").strip()
    if not value:
        raise CandidateBuildError("required_value_missing:" + field)
    return value


def _normalise_source_lineage(row: Mapping[str, str], prefix: str = "") -> Dict[str, str]:
    return {
        "source_id": _require_text(row, prefix + "source_id"),
        "source_version": _require_text(row, prefix + "source_version"),
        "source_record_hash": _normalise_hash(
            _require_text(row, prefix + "source_record_hash"), prefix + "source_record_hash"
        ),
        "source_manifest_hash": _normalise_hash(
            _require_text(row, prefix + "source_manifest_hash"), prefix + "source_manifest_hash"
        ),
        "available_at": _parse_aware_timestamp(
            _require_text(row, prefix + "available_at"), prefix + "available_at"
        ).isoformat(),
    }


def _load_decisions(path: Path) -> Tuple[List[Dict[str, str]], str]:
    rows, digest = _csv_rows(path, DECISION_COLUMNS)
    seen = set()
    result = []
    for row in rows:
        sample_id = _require_text(row, "sample_id")
        symbol = _require_text(row, "symbol")
        market = _require_text(row, "market")
        decision_date = _parse_date(_require_text(row, "decision_date"), "decision_date").isoformat()
        if sample_id in seen:
            raise CandidateBuildError("duplicate_decision_sample")
        seen.add(sample_id)
        result.append({
            "sample_id": sample_id,
            "issuer_episode_id": _require_text(row, "issuer_episode_id"),
            "symbol": symbol,
            "market": market,
            "decision_date": decision_date,
        })
    return result, digest


def _load_calendar(
    path: Path,
) -> Tuple[Dict[str, List[str]], Dict[Tuple[str, str], Dict[str, str]], str]:
    rows, digest = _csv_rows(path, CALENDAR_COLUMNS)
    sessions: Dict[str, set] = {}
    indexed: Dict[Tuple[str, str], Dict[str, str]] = {}
    seen = set()
    for row in rows:
        market = _require_text(row, "market")
        session_date = _parse_date(_require_text(row, "session_date"), "session_date").isoformat()
        lineage = _normalise_source_lineage(row)
        key = (market, session_date)
        if key in seen:
            raise CandidateBuildError("duplicate_calendar_session")
        seen.add(key)
        sessions.setdefault(market, set()).add(session_date)
        row["_lineage"] = json.dumps(lineage, sort_keys=True)
        indexed[key] = row
    return {market: sorted(values) for market, values in sessions.items()}, indexed, digest


def _load_price_rows(path: Path) -> Tuple[Dict[Tuple[str, str, str], Dict[str, str]], str]:
    rows, digest = _csv_rows(path, PRICE_COLUMNS)
    indexed = {}
    for row in rows:
        symbol = _require_text(row, "symbol")
        market = _require_text(row, "market")
        day = _parse_date(_require_text(row, "date"), "price.date").isoformat()
        if _require_text(row, "price_basis") != RAW_OPEN_BASIS:
            raise CandidateBuildError("price_input_basis_must_be_raw_unadjusted_open")
        _parse_decimal(_require_text(row, "open"), "price.open", positive=True)
        _normalise_source_lineage(row)
        key = (symbol, market, day)
        if key in indexed:
            raise CandidateBuildError("duplicate_stock_open")
        indexed[key] = row
    return indexed, digest


def _load_benchmark_rows(path: Path) -> Tuple[Dict[Tuple[str, str], Dict[str, str]], str]:
    rows, digest = _csv_rows(path, BENCHMARK_COLUMNS)
    indexed = {}
    for row in rows:
        benchmark_id = _require_text(row, "benchmark_id")
        day = _parse_date(_require_text(row, "date"), "benchmark.date").isoformat()
        _require_text(row, "return_basis")
        _require_text(row, "basis_evidence_id")
        _normalise_hash(_require_text(row, "basis_evidence_sha256"), "basis_evidence_sha256")
        _parse_decimal(_require_text(row, "open"), "benchmark.open", positive=True)
        _normalise_source_lineage(row)
        key = (benchmark_id, day)
        if key in indexed:
            raise CandidateBuildError("duplicate_benchmark_open")
        indexed[key] = row
    return indexed, digest


def _load_factors(
    path: Path,
) -> Tuple[Dict[Tuple[str, str, str], List[Dict[str, str]]], Dict[Tuple[str, str], List[str]], str]:
    rows, digest = _csv_rows(path, FACTOR_COLUMNS)
    indexed: Dict[Tuple[str, str, str], List[Dict[str, str]]] = {}
    dates_by_security: Dict[Tuple[str, str], set] = {}
    for row in rows:
        symbol = _require_text(row, "symbol")
        market = _require_text(row, "market")
        _require_text(row, "issuer_episode_id")
        day = _parse_date(_require_text(row, "event_date"), "factor.event_date").isoformat()
        event_type = _require_text(row, "event_type")
        formula = _require_text(row, "adjustment_factor_formula")
        basis = _require_text(row, "adjustment_basis")
        if event_type not in FACTOR_FORMULAS or formula != FACTOR_FORMULAS.get(event_type):
            row["_factor_error"] = "unsupported_factor_formula_or_event_type"
        if basis != ADJUSTED_BASIS:
            row["_factor_error"] = "factor_basis_mismatch"
        _require_text(row, "source_event_id")
        _require_text(row, "source_revision_id")
        ambiguous = _require_text(row, "revision_availability_ambiguous").casefold()
        if ambiguous not in {"true", "false"}:
            raise CandidateBuildError("invalid_revision_availability_ambiguous")
        if ambiguous == "true":
            row["_factor_error"] = "factor_revision_availability_ambiguous"
        _normalise_hash(_require_text(row, "raw_response_sha256"), "raw_response_sha256")
        _normalise_hash(_require_text(row, "source_manifest_hash"), "source_manifest_hash")
        _normalise_hash(_require_text(row, "source_record_hash"), "source_record_hash")
        _parse_aware_timestamp(_require_text(row, "available_at"), "factor.available_at")
        try:
            factor = _parse_decimal(_require_text(row, "adjustment_factor"), "adjustment_factor", positive=True)
            row["_factor_decimal"] = str(factor)
        except CandidateBuildError:
            row["_factor_error"] = "factor_value_missing_or_invalid"
        key = (symbol, market, day)
        indexed.setdefault(key, []).append(row)
        dates_by_security.setdefault((symbol, market), set()).add(day)
    return indexed, {key: sorted(values) for key, values in dates_by_security.items()}, digest


def _load_coverage(path: Path) -> Tuple[List[Dict[str, str]], str]:
    rows, digest = _csv_rows(path, COVERAGE_COLUMNS)
    result: List[Dict[str, str]] = []
    for row in rows:
        role = _require_text(row, "source_role")
        if role not in {"calendar", "price", "benchmark", "factor"}:
            raise CandidateBuildError("unsupported_coverage_role")
        if role == "factor":
            _require_text(row, "market")
        if role == "factor" and any(
            row.get(field, "").strip()
            for field in ("symbol", "issuer_episode_id", "benchmark_id")
        ):
            raise CandidateBuildError("unsupported_factor_coverage_scope")
        row["_start"] = _parse_date(_require_text(row, "coverage_start"), "coverage_start").isoformat()
        row["_end"] = _parse_date(_require_text(row, "coverage_end"), "coverage_end").isoformat()
        if row["_end"] < row["_start"]:
            raise CandidateBuildError("coverage_range_reversed")
        row["_manifest"] = _normalise_hash(
            _require_text(row, "source_manifest_hash"), "coverage.source_manifest_hash"
        )
        row["_coverage_available_at"] = _parse_aware_timestamp(
            _require_text(row, "coverage_available_at"), "coverage.coverage_available_at"
        ).isoformat()
        row["_source_id"] = _require_text(row, "source_id")
        row["_source_version"] = _require_text(row, "source_version")
        row["_status"] = _require_text(row, "coverage_status").casefold()
        row["_basis_id"] = _require_text(row, "basis_id")
        if row["_status"] not in {"complete", "partial", "unknown"}:
            raise CandidateBuildError("invalid_coverage_status")
        evidence_id = row.get("basis_evidence_id", "").strip()
        evidence_hash = row.get("basis_evidence_sha256", "").strip()
        if role in {"factor", "benchmark"}:
            if not evidence_id:
                raise CandidateBuildError("basis_evidence_id_missing:" + role)
            row["_basis_evidence_id"] = evidence_id
            row["_basis_evidence_sha256"] = _normalise_hash(evidence_hash, "coverage.basis_evidence_sha256")
        else:
            row["_basis_evidence_id"] = evidence_id
            row["_basis_evidence_sha256"] = (
                _normalise_hash(evidence_hash, "coverage.basis_evidence_sha256")
                if evidence_hash
                else ""
            )
        result.append(row)
    _validate_coverage_overlaps(result)
    return result, digest


def _coverage_scope_key(row: Mapping[str, str]) -> Tuple[str, ...]:
    return tuple(
        row.get(field, "").strip()
        for field in (
            "source_role", "market", "symbol", "issuer_episode_id",
            "benchmark_id", "event_type",
        )
    )


def _coverage_provenance_key(row: Mapping[str, str]) -> Tuple[str, ...]:
    return tuple(
        row.get(field, "")
        for field in (
            "_status", "_source_id", "_source_version", "_manifest",
            "_coverage_available_at", "_basis_id", "_basis_evidence_id",
            "_basis_evidence_sha256",
        )
    )


def _validate_coverage_overlaps(rows: Sequence[Mapping[str, str]]) -> None:
    grouped: Dict[Tuple[str, ...], List[Mapping[str, str]]] = {}
    for row in rows:
        grouped.setdefault(_coverage_scope_key(row), []).append(row)
    for scoped_rows in grouped.values():
        ordered = sorted(scoped_rows, key=lambda item: (item["_start"], item["_end"]))
        exact_ranges = set()
        active: List[Mapping[str, str]] = []
        for current in ordered:
            range_key = (current["_start"], current["_end"], _coverage_provenance_key(current))
            if range_key in exact_ranges:
                raise CandidateBuildError("duplicate_coverage_record")
            exact_ranges.add(range_key)
            active = [previous for previous in active if previous["_end"] >= current["_start"]]
            if any(
                _coverage_provenance_key(previous) != _coverage_provenance_key(current)
                for previous in active
            ):
                raise CandidateBuildError("conflicting_overlapping_coverage")
            active.append(current)


def _coverage_rows(
    coverage: Sequence[Mapping[str, str]],
    role: str,
    market: str,
    symbol: str,
    issuer_episode_id: str,
    benchmark_id: str,
    event_type: str,
) -> List[Mapping[str, str]]:
    return [
        row for row in coverage
        if row.get("source_role") == role
        and row.get("market", "").strip() == market
        and row.get("symbol", "").strip() == symbol
        and row.get("issuer_episode_id", "").strip() == issuer_episode_id
        and row.get("benchmark_id", "").strip() == benchmark_id
        and row.get("event_type", "").strip() == event_type
    ]


def _coverage_chain(
    coverage: Sequence[Mapping[str, str]],
    role: str,
    market: str,
    symbol: str,
    issuer_episode_id: str,
    benchmark_id: str,
    event_type: str,
    start: str,
    end: str,
) -> Tuple[bool, str, List[Mapping[str, str]]]:
    rows = sorted(
        _coverage_rows(coverage, role, market, symbol, issuer_episode_id, benchmark_id, event_type),
        key=lambda item: (item["_start"], item["_end"]),
    )
    cursor = start
    used = []
    for row in rows:
        if row["_end"] < cursor or row["_start"] > end:
            continue
        if row["_start"] > cursor:
            return False, role + "_coverage_gap", used
        if row["_status"] != "complete":
            return False, role + "_coverage_not_complete", used + [row]
        used.append(row)
        if row["_end"] >= end:
            return True, "", used
        # 日期採 ISO 字串排序；coverage 邊界需無縫相鄰的曆日。
        next_day = date.fromisoformat(row["_end"]).toordinal() + 1
        cursor = date.fromordinal(next_day).isoformat()
    return False, role + "_coverage_gap", used


def _coverage_for_date(
    coverage: Sequence[Mapping[str, str]],
    role: str,
    market: str,
    symbol: str,
    issuer_episode_id: str,
    benchmark_id: str,
    event_type: str,
    day: str,
) -> Optional[Mapping[str, str]]:
    candidates = [
        row for row in _coverage_rows(
            coverage, role, market, symbol, issuer_episode_id, benchmark_id, event_type
        )
        if row["_start"] <= day <= row["_end"] and row["_status"] == "complete"
    ]
    lineages = {
        (
            row["_source_id"], row["_source_version"], row["_manifest"],
            row["_coverage_available_at"], row["_basis_id"],
            row["_basis_evidence_id"], row["_basis_evidence_sha256"], row["_status"],
        )
        for row in candidates
    }
    if len(lineages) != 1:
        return None
    return candidates[0]


def _lineage_matches_coverage(row: Mapping[str, str], coverage_row: Mapping[str, str]) -> bool:
    try:
        lineage = _normalise_source_lineage(row)
    except CandidateBuildError:
        return False
    return (
        lineage["source_id"] == coverage_row["_source_id"]
        and lineage["source_version"] == coverage_row["_source_version"]
        and lineage["source_manifest_hash"] == coverage_row["_manifest"]
    )


def _return_bp(start: Decimal, end: Decimal) -> int:
    if start <= 0 or end <= 0:
        raise CandidateBuildError("return_endpoint_not_positive")
    with localcontext() as context:
        context.prec = 50
        return int(((end / start - Decimal(1)) * Decimal(10_000)).quantize(
            DECIMAL_QUANTUM, rounding=ROUND_HALF_EVEN
        ))


def _max_available(rows: Iterable[Mapping[str, str]]) -> str:
    timestamps = [_parse_aware_timestamp(_require_text(row, "available_at"), "available_at") for row in rows]
    return max(timestamps).isoformat()


def _build_one(
    decision: Mapping[str, str],
    *,
    sessions: Mapping[str, Sequence[str]],
    calendar_rows: Mapping[Tuple[str, str], Mapping[str, str]],
    prices: Mapping[Tuple[str, str, str], Mapping[str, str]],
    benchmarks: Mapping[Tuple[str, str], Mapping[str, str]],
    factors: Mapping[Tuple[str, str, str], Sequence[Mapping[str, str]]],
    factor_event_dates: Mapping[Tuple[str, str], Sequence[str]],
    coverage: Sequence[Mapping[str, str]],
    benchmark_id: str,
    session_positions: Mapping[str, Mapping[str, int]],
) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "sample_id": decision["sample_id"],
        "issuer_episode_id": decision["issuer_episode_id"],
        "symbol": decision["symbol"],
        "market": decision["market"],
        "decision_date": decision["decision_date"],
        "entry_date": "",
        "exit_date": "",
        "gross_stock_return_bp": "",
        "benchmark_gross_return_bp": "",
        "adjusted_excess_return_bp": "",
        "label_basis": ADJUSTED_BASIS,
        "label_status": "unknown",
        "reason_codes": "",
        "factor_event_count": 0,
        "factor_event_ids": "",
        "lineage_sha256": "",
        "label_available_at": "",
        "research_only": "true",
        "pit_eligible": "false",
        "training_eligible": "false",
    }
    reasons = []
    coverage_refs: List[Mapping[str, str]] = []
    market_sessions = sessions.get(decision["market"], ())
    decision_index = session_positions.get(decision["market"], {}).get(decision["decision_date"])
    if decision_index is None:
        result["reason_codes"] = "decision_date_not_in_official_calendar"
        return result

    # T+1 開盤至 T+21 開盤，兩端相隔 20 個 session。
    future = market_sessions[decision_index + 1:decision_index + HORIZON_SESSIONS + 2]
    if len(future) != HORIZON_SESSIONS + 1:
        result["reason_codes"] = "insufficient_future_official_sessions"
        return result
    entry_date, exit_date = future[0], future[-1]
    result["entry_date"] = entry_date
    result["exit_date"] = exit_date

    calendar_ok, reason, calendar_used = _coverage_chain(
        coverage, "calendar", decision["market"], "", "", "", "",
        decision["decision_date"], exit_date,
    )
    if not calendar_ok:
        reasons.append(reason)
    else:
        coverage_refs.extend(calendar_used)
        if any(row["_basis_id"] != "official_trading_sessions" for row in calendar_used):
            reasons.append("calendar_basis_not_official_sessions")
    if calendar_ok:
        for day in [decision["decision_date"]] + list(future):
            calendar_row = calendar_rows.get((decision["market"], day))
            scope = _coverage_for_date(
                coverage, "calendar", decision["market"], "", "", "", "", day,
            )
            if calendar_row is None or scope is None or not _lineage_matches_coverage(calendar_row, scope):
                reasons.append("calendar_lineage_does_not_match_coverage")
                break

    price_ok, reason, price_coverage = _coverage_chain(
        coverage, "price", decision["market"], decision["symbol"],
        decision["issuer_episode_id"], "", "",
        entry_date, exit_date,
    )
    if not price_ok:
        reasons.append(reason)
    else:
        coverage_refs.extend(price_coverage)
        if any(row["_basis_id"] != RAW_OPEN_BASIS for row in price_coverage):
            reasons.append("stock_price_coverage_basis_mismatch")
    price_rows = [prices.get((decision["symbol"], decision["market"], day)) for day in future]
    if any(row is None for row in price_rows):
        reasons.append("stock_open_missing_within_horizon")
    elif any(
        row.get("issuer_episode_id", "").strip() != decision["issuer_episode_id"]
        for row in price_rows
    ):
        reasons.append("stock_price_issuer_episode_mismatch")
    elif price_coverage:
        for day, row in zip(future, price_rows):
            scope = _coverage_for_date(
                coverage, "price", decision["market"], decision["symbol"],
                decision["issuer_episode_id"], "", "", day,
            )
            if scope is None or not _lineage_matches_coverage(row, scope):
                reasons.append("stock_price_lineage_does_not_match_coverage")
                break

    benchmark_ok, reason, benchmark_coverage = _coverage_chain(
        coverage, "benchmark", "", "", "", benchmark_id, "",
        entry_date, exit_date,
    )
    if not benchmark_ok:
        reasons.append(reason)
    else:
        coverage_refs.extend(benchmark_coverage)
    benchmark_rows = [benchmarks.get((benchmark_id, day)) for day in future]
    if any(row is None for row in benchmark_rows):
        reasons.append("benchmark_open_missing_within_horizon")
    elif benchmark_coverage:
        for day, row in zip(future, benchmark_rows):
            scope = _coverage_for_date(
                coverage, "benchmark", "", "", "", benchmark_id, "", day,
            )
            if scope is None or not _lineage_matches_coverage(row, scope):
                reasons.append("benchmark_lineage_does_not_match_coverage")
                break
    if benchmark_coverage:
        for day, row in zip(future, benchmark_rows):
            coverage_basis = _coverage_for_date(
                coverage, "benchmark", "", "", "", benchmark_id, "", day,
            )
            if coverage_basis is None:
                reasons.append("benchmark_basis_coverage_ambiguous")
                continue
            if coverage_basis["_basis_id"] != ADJUSTED_BASIS:
                reasons.append("benchmark_basis_mismatch")
            if row.get("return_basis") != coverage_basis["_basis_id"]:
                reasons.append("benchmark_basis_row_mismatch")
            if row.get("basis_evidence_id", "").strip() != coverage_basis["_basis_evidence_id"]:
                reasons.append("benchmark_basis_evidence_id_mismatch")
            if _normalise_hash(row.get("basis_evidence_sha256", ""), "benchmark.basis_evidence_sha256") != coverage_basis["_basis_evidence_sha256"]:
                reasons.append("benchmark_basis_evidence_hash_mismatch")

    event_rows: List[Mapping[str, str]] = []
    all_events_ok, all_events_reason, all_events_coverage = _coverage_chain(
        coverage, "factor", decision["market"], "", "", "", ALL_RELEVANT_EVENT_SCOPE,
        entry_date, exit_date,
    )
    if not all_events_ok:
        reasons.append(all_events_reason + ":" + ALL_RELEVANT_EVENT_SCOPE)
    else:
        coverage_refs.extend(all_events_coverage)
        if any(row["_basis_id"] != ADJUSTED_BASIS for row in all_events_coverage):
            reasons.append("factor_basis_mismatch:" + ALL_RELEVANT_EVENT_SCOPE)
    event_dates = factor_event_dates.get((decision["symbol"], decision["market"]), ())
    left = bisect_right(event_dates, entry_date)
    right = bisect_right(event_dates, exit_date)
    for event_type in FACTOR_FORMULAS:
        factor_ok, reason, factor_coverage = _coverage_chain(
            coverage, "factor", decision["market"], "", "", "", event_type,
            entry_date, exit_date,
        )
        if not factor_ok:
            reasons.append(reason + ":" + event_type)
            continue
        coverage_refs.extend(factor_coverage)
        for factor_scope in factor_coverage:
            if factor_scope["_basis_id"] != ADJUSTED_BASIS:
                reasons.append("factor_basis_mismatch:" + event_type)
        for event_date in event_dates[left:right]:
            session_index = bisect_left(market_sessions, event_date)
            if session_index == len(market_sessions) or market_sessions[session_index] != event_date:
                reasons.append("corporate_action_event_date_not_in_official_calendar:" + event_date)
                continue
            rows = factors.get((decision["symbol"], decision["market"], event_date), ())
            selected = [row for row in rows if row.get("event_type") == event_type]
            if not selected:
                continue
            if len(selected) != 1:
                reasons.append("multiple_factor_revisions:" + event_type + ":" + event_date)
                continue
            factor_row = selected[0]
            if factor_row.get("issuer_episode_id", "").strip() != decision["issuer_episode_id"]:
                reasons.append("factor_issuer_episode_mismatch:" + event_date)
                continue
            if factor_row.get("_factor_error"):
                reasons.append(str(factor_row["_factor_error"]) + ":" + event_date)
                continue
            matching_scope = _coverage_for_date(
                coverage, "factor", decision["market"], "", "", "", event_type, event_date,
            )
            if matching_scope is None or (
                matching_scope["_source_id"] != factor_row.get("source_id", "").strip()
                or matching_scope["_source_version"] != factor_row.get("source_version", "").strip()
                or matching_scope["_manifest"] != _normalise_hash(
                    factor_row.get("source_manifest_hash", ""), "factor.source_manifest_hash"
                )
            ):
                reasons.append("factor_lineage_does_not_match_coverage:" + event_date)
                continue
            event_rows.append(factor_row)

    # 任一 unsupported 事件若被來源列出，就無法套用目前明定的兩種公式。
    for event_date in event_dates[left:right]:
        rows = factors.get((decision["symbol"], decision["market"], event_date), ())
        if any(row.get("event_type") not in FACTOR_FORMULAS for row in rows):
            reasons.append("unsupported_corporate_action_event:" + event_date)

    stock_blocked = any(
        reason.startswith((
            "calendar_", "price_", "stock_", "factor_", "multiple_factor_revisions",
            "corporate_action_event_date_", "unsupported_factor_formula",
            "unsupported_corporate_action_event",
        ))
        for reason in reasons
    )
    if len(price_rows) == HORIZON_SESSIONS + 1 and all(row is not None for row in price_rows) and not stock_blocked:
        try:
            start_open = _parse_decimal(price_rows[0]["open"], "stock.entry_open", positive=True)
            end_open = _parse_decimal(price_rows[-1]["open"], "stock.exit_open", positive=True)
            with localcontext() as context:
                context.prec = 50
                factor_product = Decimal(1)
                for event in event_rows:
                    factor_product *= Decimal(event["_factor_decimal"])
                adjusted_entry_open = start_open * factor_product
            result["gross_stock_return_bp"] = _return_bp(adjusted_entry_open, end_open)
            result["factor_event_count"] = len(event_rows)
            result["factor_event_ids"] = ";".join(sorted(str(row["source_event_id"]) for row in event_rows))
        except (CandidateBuildError, InvalidOperation, KeyError):
            reasons.append("stock_return_calculation_failed")

    benchmark_blocked = any(reason.startswith("benchmark_") for reason in reasons)
    if len(benchmark_rows) == HORIZON_SESSIONS + 1 and all(row is not None for row in benchmark_rows) and not benchmark_blocked:
        try:
            benchmark_start = _parse_decimal(benchmark_rows[0]["open"], "benchmark.entry_open", positive=True)
            benchmark_end = _parse_decimal(benchmark_rows[-1]["open"], "benchmark.exit_open", positive=True)
            result["benchmark_gross_return_bp"] = _return_bp(benchmark_start, benchmark_end)
        except CandidateBuildError:
            reasons.append("benchmark_return_calculation_failed")

    if not reasons and result["gross_stock_return_bp"] != "" and result["benchmark_gross_return_bp"] != "":
        result["adjusted_excess_return_bp"] = (
            int(result["gross_stock_return_bp"]) - int(result["benchmark_gross_return_bp"])
        )

    if not reasons and result["adjusted_excess_return_bp"] != "":
        result["label_status"] = "research_candidate"
        result["reason_codes"] = ""
        available_rows = list(price_rows) + list(benchmark_rows) + list(event_rows)
        available_rows.extend(
            calendar_rows[(decision["market"], day)]
            for day in [decision["decision_date"]] + list(future)
        )
        available_rows.extend(
            {"available_at": row["_coverage_available_at"]}
            for row in coverage_refs
        )
        result["label_available_at"] = _max_available(available_rows)
    else:
        result["reason_codes"] = ";".join(sorted(set(reasons or ["label_basis_unknown"])))

    lineage_payload = {
        "sample_id": decision["sample_id"],
        "issuer_episode_id": decision["issuer_episode_id"],
        "calendar": [
            {"date": day, **_normalise_source_lineage(calendar_rows[(decision["market"], day)])}
            for day in [decision["decision_date"]] + list(future)
            if (decision["market"], day) in calendar_rows
        ],
        "stock_prices": [
            {"date": day, **_normalise_source_lineage(row)}
            for day, row in zip(future, price_rows)
            if row is not None
        ],
        "benchmark": [
            {"date": day, **_normalise_source_lineage(row)}
            for day, row in zip(future, benchmark_rows)
            if row is not None
        ],
        "factor_events": [
            {
                "event_id": row.get("source_event_id", ""),
                "revision_id": row.get("source_revision_id", ""),
                "source_record_hash": row.get("source_record_hash", ""),
                "raw_response_sha256": row.get("raw_response_sha256", ""),
                "source_manifest_hash": row.get("source_manifest_hash", ""),
            }
            for row in sorted(
                event_rows,
                key=lambda item: (item.get("event_date", ""), item.get("source_event_id", "")),
            )
        ],
        "coverage": [
            {
                "role": row.get("source_role", ""),
                "market": row.get("market", ""),
                "symbol": row.get("symbol", ""),
                "issuer_episode_id": row.get("issuer_episode_id", ""),
                "benchmark_id": row.get("benchmark_id", ""),
                "event_type": row.get("event_type", ""),
                "start": row.get("_start", ""),
                "end": row.get("_end", ""),
                "manifest": row.get("_manifest", ""),
                "available_at": row.get("_coverage_available_at", ""),
                "basis_id": row.get("_basis_id", ""),
                "basis_evidence_id": row.get("_basis_evidence_id", ""),
                "basis_evidence_sha256": row.get("_basis_evidence_sha256", ""),
                "source_id": row.get("_source_id", ""),
                "source_version": row.get("_source_version", ""),
            }
            for row in coverage_refs
        ],
    }
    result["lineage_sha256"] = _sha256_bytes(
        json.dumps(lineage_payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    return result


def build_candidate_labels(
    *,
    decisions_path: Path,
    calendar_path: Path,
    prices_path: Path,
    benchmark_path: Path,
    factors_path: Path,
    coverage_path: Path,
    output_root: Path,
    benchmark_id: str,
) -> Dict[str, Any]:
    decisions, decisions_sha = _load_decisions(decisions_path)
    sessions, calendar_rows, calendar_sha = _load_calendar(calendar_path)
    prices, prices_sha = _load_price_rows(prices_path)
    benchmarks, benchmark_sha = _load_benchmark_rows(benchmark_path)
    factors, factor_event_dates, factors_sha = _load_factors(factors_path)
    coverage, coverage_sha = _load_coverage(coverage_path)
    session_positions = {
        market: {session_date: index for index, session_date in enumerate(values)}
        for market, values in sessions.items()
    }

    payload = {
        "contract": CONTRACT,
        "benchmark_id": benchmark_id,
        "input_files": {
            "decisions": {"path": str(decisions_path.expanduser().resolve()), "sha256": decisions_sha},
            "calendar": {"path": str(calendar_path.expanduser().resolve()), "sha256": calendar_sha},
            "prices": {"path": str(prices_path.expanduser().resolve()), "sha256": prices_sha},
            "benchmark": {"path": str(benchmark_path.expanduser().resolve()), "sha256": benchmark_sha},
            "factors": {"path": str(factors_path.expanduser().resolve()), "sha256": factors_sha},
            "coverage": {"path": str(coverage_path.expanduser().resolve()), "sha256": coverage_sha},
        },
        "input_sha256": {
            "decisions": decisions_sha,
            "calendar": calendar_sha,
            "prices": prices_sha,
            "benchmark": benchmark_sha,
            "factors": factors_sha,
            "coverage": coverage_sha,
        },
    }
    # spec §2.2 禁止在來源／價格基礎未核清前產生可比較超額標籤。
    # 呼叫者提供的 coverage=complete 或 basis hash 只作資料一致性檢查，不能代替 root 登錄。
    input_qualification = _require_root_reviewed_input_bundle(
        payload["input_sha256"], benchmark_id
    )
    payload["input_qualification"] = input_qualification
    run_id = "corporate-action-adjusted-excess-" + _sha256_bytes(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )[:24]
    resolved_output_root = output_root.expanduser().resolve()
    output_dir = resolved_output_root / run_id
    staging_dir = resolved_output_root / ("." + run_id + ".staging")
    try:
        resolved_output_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise CandidateBuildError("output_root_unwritable:" + str(output_root)) from exc
    if output_dir.exists():
        raise CandidateBuildError("output_run_already_exists:" + str(output_dir))
    try:
        staging_dir.mkdir(parents=False, exist_ok=False)
    except FileExistsError as exc:
        raise CandidateBuildError("incomplete_staging_exists_review_required:" + str(staging_dir)) from exc
    except OSError as exc:
        raise CandidateBuildError("output_staging_unwritable:" + str(staging_dir)) from exc

    # Keep the final run ID invisible until both CSV and manifest are complete.
    # A failed process may leave this clearly named staging directory for review,
    # but it cannot masquerade as a published candidate run.
    output_csv = staging_dir / "candidate_labels.csv"
    fieldnames = (
        "sample_id", "issuer_episode_id", "symbol", "market", "decision_date", "entry_date", "exit_date",
        "gross_stock_return_bp", "benchmark_gross_return_bp", "adjusted_excess_return_bp",
        "label_basis", "label_status", "reason_codes", "factor_event_count",
        "factor_event_ids", "lineage_sha256", "label_available_at", "research_only",
        "pit_eligible", "training_eligible",
    )
    sample_count = 0
    candidate_count = 0
    with output_csv.open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        for decision in decisions:
            row = _build_one(
                decision,
                sessions=sessions,
                calendar_rows=calendar_rows,
                prices=prices,
                benchmarks=benchmarks,
                factors=factors,
                factor_event_dates=factor_event_dates,
                coverage=coverage,
                benchmark_id=benchmark_id,
                session_positions=session_positions,
            )
            writer.writerow(row)
            sample_count += 1
            candidate_count += int(row["label_status"] == "research_candidate")
    output_sha = _sha256_file(output_csv)
    manifest = {
        "schema_version": LABEL_SCHEMA,
        "run_id": run_id,
        **payload,
        "result": {
            "path": output_csv.name,
            "sha256": output_sha,
            "sample_count": sample_count,
            "research_candidate_count": candidate_count,
            "unknown_count": sample_count - candidate_count,
        },
        "input_bundle_qualification": "root_pinned_exact_sha256_review_receipt_claim",
        "root_pinned_qualification_receipt_claim": input_qualification,
        "research_only": True,
        "pit_eligible": False,
        "training_eligible": False,
        "formal_source_eligible": False,
        "ml_experiment_started": False,
        "formal_database_written": False,
        "network_accessed": False,
    }
    (staging_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    try:
        staging_dir.rename(output_dir)
    except OSError as exc:
        raise CandidateBuildError(
            "output_publish_failed_staging_preserved:" + str(staging_dir)
        ) from exc
    return manifest


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--decisions-csv", required=True, type=Path)
    parser.add_argument("--calendar-csv", required=True, type=Path)
    parser.add_argument("--prices-csv", required=True, type=Path)
    parser.add_argument("--benchmark-csv", required=True, type=Path)
    parser.add_argument("--factors-csv", required=True, type=Path)
    parser.add_argument("--coverage-csv", required=True, type=Path)
    parser.add_argument("--benchmark-id", required=True)
    parser.add_argument("--output-root", required=True, type=Path)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = build_candidate_labels(
            decisions_path=args.decisions_csv,
            calendar_path=args.calendar_csv,
            prices_path=args.prices_csv,
            benchmark_path=args.benchmark_csv,
            factors_path=args.factors_csv,
            coverage_path=args.coverage_csv,
            output_root=args.output_root,
            benchmark_id=args.benchmark_id,
        )
    except CandidateBuildError as exc:
        parser.error(str(exc))
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
