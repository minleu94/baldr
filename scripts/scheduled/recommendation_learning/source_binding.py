"""核對來源契約、同次快照與進場價證據。"""

from __future__ import annotations

from datetime import date
from datetime import datetime
from datetime import time
from datetime import timezone
from datetime import tzinfo
from decimal import Decimal
from decimal import InvalidOperation
from pathlib import Path
from pathlib import Path as _Type_Path
from types import ModuleType
from typing import Any
from typing import Callable
from typing import Mapping
from typing import cast

from app_module.recommendation.contracts import ExecutionStatus
from app_module.recommendation.contracts import SnapshotCohort
from app_module.recommendation.contracts import SnapshotCohortCoverage
from app_module.recommendation.contracts import SnapshotCohortCoverage as _Type_SnapshotCohortCoverage
from app_module.recommendation.contracts import SnapshotCohortCoverageStatus
from app_module.recommendation.persistence import ExecutionPersistenceError
from app_module.recommendation.queries import RecommendationExecutionQueries


def _read_current_observed_entry_prices(
    *,
    snapshot_database: Path,
    expected_database_sha256: str,
    decision_date: date,
    cycle_source_date: str,
    decision_session_evidence: Mapping[str, Any] | None,
    symbols: tuple[str, ...],
    source_pins: Mapping[str, Any],
    InvalidOperation: type[InvalidOperation],
    _build_current_observed_entry_price_pin: Callable[..., dict[str, Any]],
    _build_current_observed_entry_session_proof: Callable[..., dict[str, Any]],
    _is_sha256_text: Callable[..., bool],
    _sha256_file: Callable[..., str],
    _strict_positive_decimal: Callable[..., Decimal],
    datetime: type[datetime],
    sqlite3: ModuleType,
    timezone: type[timezone],
) -> dict[str, Any]:
    """Pin exact same-date stock and TAIEX closes from the frozen G6 snapshot.

    ``local_observed_at`` records when the immutable local snapshot completed;
    no source-availability clock is inferred from its later verification time.
    """

    base: dict[str, Any] = {
        "schema_version": "recommendation-current-observed-entry-observation.v1",
        "decision_date": decision_date.isoformat(),
        "cycle_source_date": cycle_source_date,
        "source_database_path": str(snapshot_database.resolve()),
        "source_database_sha256": expected_database_sha256,
        "local_observed_at": source_pins.get("local_observed_at"),
        "source_available_at": None,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "current_restated": True,
        "research_only": True,
    }
    if cycle_source_date != decision_date.isoformat():
        return {
            **base,
            "status": "pending",
            "reason": "same_date_entry_session_missing",
            "missing_symbols": list(symbols),
            "entry_price_pin_by_symbol": {},
            "benchmark_entry_price_pin": None,
        }
    try:
        observed_at = datetime.fromisoformat(
            str(source_pins.get("local_observed_at") or "").replace("Z", "+00:00")
        )
        if observed_at.tzinfo is None or observed_at.utcoffset() is None:
            raise ValueError("snapshot local observation clock is not timezone-aware")
        try:
            session_proof = _build_current_observed_entry_session_proof(
                decision_date=decision_date,
                observed_at=observed_at,
                calendar_evidence=decision_session_evidence,
            )
        except ValueError:
            return {
                **base,
                "status": "pending",
                "reason": "official_entry_session_calendar_unverified",
                "missing_symbols": list(symbols),
                "entry_price_pin_by_symbol": {},
                "benchmark_entry_price_pin": None,
            }
        scheduled_close_at = datetime.fromisoformat(
            str(session_proof["scheduled_market_close_at"])
        )
        if observed_at.astimezone(timezone.utc) < scheduled_close_at.astimezone(timezone.utc):
            return {
                **base,
                "status": "pending",
                "reason": "entry_source_observation_before_scheduled_market_close",
                "scheduled_market_close_at": session_proof["scheduled_market_close_at"],
                "entry_session_proof": session_proof,
                "missing_symbols": list(symbols),
                "entry_price_pin_by_symbol": {},
                "benchmark_entry_price_pin": None,
            }
        if not _is_sha256_text(expected_database_sha256):
            raise ValueError("snapshot database SHA-256 is invalid")
        database = snapshot_database.resolve(strict=True)
        before = database.stat()
        if _sha256_file(database) != expected_database_sha256:
            raise ValueError("snapshot database hash differs from verified context")
        connection = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=10)
        try:
            connection.execute("PRAGMA query_only=ON")
            stock_pins: dict[str, dict[str, Any]] = {}
            for symbol in symbols:
                result = connection.execute(
                    'SELECT "\u8b49\u5238\u4ee3\u865f", "\u65e5\u671f", '
                    'CAST("\u6536\u76e4\u50f9" AS TEXT) '
                    'FROM daily_prices WHERE "\u65e5\u671f" IN (?, ?) '
                    'AND "\u8b49\u5238\u4ee3\u865f"=?',
                    (decision_date.strftime("%Y%m%d"), decision_date.isoformat(), symbol),
                ).fetchall()
                if len(result) != 1:
                    return {
                        **base,
                        "status": "pending",
                        "reason": "same_date_stock_close_missing_or_ambiguous",
                        "missing_symbols": [symbol],
                        "entry_price_pin_by_symbol": {},
                        "benchmark_entry_price_pin": None,
                    }
                raw_symbol, raw_date, raw_close = result[0]
                if str(raw_symbol).strip() != symbol or str(raw_date)[:10] not in {
                    decision_date.isoformat(),
                    decision_date.strftime("%Y%m%d"),
                }:
                    raise ValueError("same-date stock row identity mismatch")
                close = _strict_positive_decimal(raw_close)
                source_values = {
                    "table": "daily_prices",
                    "symbol": symbol,
                    "source_date": decision_date.isoformat(),
                    "raw_close_value": str(raw_close).strip(),
                }
                stock_pins[symbol] = _build_current_observed_entry_price_pin(
                    row_id=(
                        f"current-observed:{decision_date.isoformat()}:{source_pins.get('cycle_id')}:{symbol}"
                    ),
                    symbol=symbol,
                    source_date=decision_date.isoformat(),
                    close=close,
                    source_values=source_values,
                    source_pins=source_pins,
                    session_proof=session_proof,
                )
            benchmark_rows = connection.execute(
                'SELECT "\u65e5\u671f", CAST(COALESCE("\u6536\u76e4\u50f9", "\u6536\u76e4\u6307\u6578") AS TEXT) '
                'FROM market_indices WHERE "\u65e5\u671f" IN (?, ?)',
                (decision_date.strftime("%Y%m%d"), decision_date.isoformat()),
            ).fetchall()
            if len(benchmark_rows) != 1:
                return {
                    **base,
                    "status": "pending",
                    "reason": "same_date_taiex_close_missing_or_ambiguous",
                    "missing_symbols": ["TAIEX"],
                    "entry_price_pin_by_symbol": stock_pins,
                    "benchmark_entry_price_pin": None,
                }
            raw_date, raw_close = benchmark_rows[0]
            if str(raw_date)[:10] not in {
                decision_date.isoformat(),
                decision_date.strftime("%Y%m%d"),
            }:
                raise ValueError("same-date TAIEX row identity mismatch")
            benchmark_close = _strict_positive_decimal(raw_close)
            benchmark_source_values = {
                "table": "market_indices",
                "symbol": "TAIEX",
                "source_date": decision_date.isoformat(),
                "raw_close_value": str(raw_close).strip(),
            }
            benchmark_pin = _build_current_observed_entry_price_pin(
                row_id=f"current-observed:{decision_date.isoformat()}:{source_pins.get('cycle_id')}:TAIEX",
                symbol="TAIEX",
                source_date=decision_date.isoformat(),
                close=benchmark_close,
                source_values=benchmark_source_values,
                source_pins=source_pins,
                session_proof=session_proof,
            )
        finally:
            connection.close()
        after = database.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError("frozen snapshot changed during entry-price read")
        if _sha256_file(database) != expected_database_sha256:
            raise RuntimeError("frozen snapshot hash changed during entry-price read")
    except (OSError, RuntimeError, sqlite3.Error, TypeError, ValueError, InvalidOperation) as exc:
        return {
            **base,
            "status": "blocked",
            "reason": f"same_date_entry_source_unverifiable:{type(exc).__name__}",
            "missing_symbols": list(symbols),
            "entry_price_pin_by_symbol": {},
            "benchmark_entry_price_pin": None,
        }
    return {
        **base,
        "status": "captured",
        "reason": "same_date_entry_prices_exactly_pinned",
        "scheduled_market_close_at": session_proof["scheduled_market_close_at"],
        "entry_session_proof": session_proof,
        "missing_symbols": [],
        "entry_price_pin_by_symbol": stock_pins,
        "benchmark_entry_price_pin": benchmark_pin,
    }


def _build_current_observed_entry_session_proof(
    *,
    decision_date: date,
    observed_at: datetime,
    calendar_evidence: Mapping[str, Any] | None,
    TAIPEI: tzinfo,
    _CURRENT_RESEARCH_MARKET_CLOSE: time,
    _source_contract_hash_payload: Callable[..., str],
    datetime: type[datetime],
    verify_current_observed_official_calendar_evidence: Callable[..., Mapping[str, Any]],
) -> dict[str, Any]:
    """Bind the exact official open-session decision and regular market close."""

    if (
        not isinstance(calendar_evidence, Mapping)
        or calendar_evidence.get("target_date") != decision_date.isoformat()
        or calendar_evidence.get("is_trading_day") is not True
        or calendar_evidence.get("mode") != "hash_bound_official_calendar_cache"
    ):
        raise ValueError("official decision-date session evidence is unresolved")
    verify_current_observed_official_calendar_evidence(
        calendar_evidence,
        decision_date=decision_date,
        observed_at=observed_at,
    )
    calendar_sha256 = _source_contract_hash_payload(dict(calendar_evidence))
    scheduled_close = datetime.combine(
        decision_date,
        _CURRENT_RESEARCH_MARKET_CLOSE,
        tzinfo=TAIPEI,
    ).isoformat()
    body: dict[str, Any] = {
        "schema_version": "recommendation-current-observed-entry-session-proof.v1",
        "decision_date": decision_date.isoformat(),
        "exchange": "TWSE_TAIWAN_EQUITIES",
        "timezone": "Asia/Taipei",
        "scheduled_market_close_time": _CURRENT_RESEARCH_MARKET_CLOSE.isoformat(),
        "scheduled_market_close_at": scheduled_close,
        "calendar_evidence": dict(calendar_evidence),
        "calendar_evidence_sha256": calendar_sha256,
        "local_observed_at": observed_at.isoformat(),
        "source_available_at": None,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
        "research_only": True,
    }
    body["proof_sha256"] = _source_contract_hash_payload(body)
    return body


def _strict_positive_decimal(
    value: object,
    *,
    Decimal: type[Decimal],
) -> Decimal:
    if value is None or isinstance(value, bool):
        raise ValueError("price value is missing")
    parsed = Decimal(str(value).strip())
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError("price value must be a finite positive Decimal")
    return parsed


def _build_current_observed_entry_price_pin(
    *,
    row_id: str,
    symbol: str,
    source_date: str,
    close: Decimal,
    source_values: Mapping[str, str],
    source_pins: Mapping[str, Any],
    session_proof: Mapping[str, Any],
    _source_contract_hash_payload: Callable[..., str],
) -> dict[str, Any]:
    return {
        "schema_version": "recommendation-current-observed-entry-price-pin.v1",
        "row_id": row_id,
        "symbol": symbol,
        "source_date": source_date,
        "close_price_twd": format(close, "f"),
        "raw_close_value": str(source_values["raw_close_value"]),
        "source_table": str(source_values["table"]),
        "source_row_values": dict(source_values),
        "source_row_sha256": _source_contract_hash_payload(dict(source_values)),
        "cycle_id": source_pins.get("cycle_id"),
        "raw_run_id": source_pins.get("raw_run_id"),
        "cycle_terminal_path": source_pins.get("cycle_terminal_path"),
        "cycle_terminal_sha256": source_pins.get("cycle_terminal_sha256"),
        "snapshot_database_path": source_pins.get("snapshot_database_path"),
        "snapshot_database_sha256": source_pins.get("snapshot_database_sha256"),
        "snapshot_receipt_path": source_pins.get("snapshot_receipt_path"),
        "snapshot_receipt_sha256": source_pins.get("snapshot_receipt_sha256"),
        "source_context_envelope_path": source_pins.get("source_context_envelope_path"),
        "source_context_envelope_sha256": source_pins.get("source_context_envelope_sha256"),
        "local_observed_at": source_pins.get("local_observed_at"),
        "scheduled_market_close_at": session_proof.get("scheduled_market_close_at"),
        "entry_session_proof_sha256": session_proof.get("proof_sha256"),
        "source_available_at": None,
        "current_restated": True,
        "research_only": True,
        "historical_pit_eligible": False,
        "formal_training_allowed": False,
    }


def _capture_source_contract_binding(
    audit: Mapping[str, Any] | None,
    *,
    CURRENT_OBSERVED_FEATURE_SNAPSHOT_V2: str,
    _is_sha256_text: Callable[..., bool],
) -> tuple[dict[str, Any] | None, str | None]:
    """Build the immutable prospective-input binding for a live capture."""

    if not isinstance(audit, Mapping):
        return None, "prospective_source_contract_audit_missing"
    contract = audit.get("source_contract")
    receipt = audit.get("source_contract_receipt")
    if not isinstance(contract, Mapping) or not isinstance(receipt, Mapping):
        return None, "prospective_source_contract_receipt_missing"
    technical = contract.get("technical")
    technical = technical if isinstance(technical, Mapping) else {}
    current_snapshot = technical.get("current_observed_feature_snapshot")
    if isinstance(current_snapshot, Mapping) and current_snapshot.get("status") == "captured":
        if (
            current_snapshot.get("verified") is not True
            or current_snapshot.get("current_restated") is not True
            or current_snapshot.get("historical_pit_eligible") is not False
            or current_snapshot.get("formal_training_allowed") is not False
            or current_snapshot.get("research_only") is not True
        ):
            return None, "current_observed_feature_snapshot_flags_invalid"
        contract_path = str(receipt.get("contract_path") or "")
        content_hash = str(receipt.get("contract_content_sha256") or "")
        file_hash = str(receipt.get("contract_file_sha256") or "")
        feature_snapshot_hash = str(current_snapshot.get("content_sha256") or "")
        if not (
            contract_path
            and _is_sha256_text(content_hash)
            and _is_sha256_text(file_hash)
            and _is_sha256_text(feature_snapshot_hash)
        ):
            return None, "current_observed_binding_receipt_hash_missing"
        binding = {
            "schema_version": "recommendation-calibration-capture-source-binding.v2",
            "binding_mode": "current_observed",
            "contract_path": contract_path,
            "contract_content_sha256": content_hash,
            "contract_file_sha256": file_hash,
            "decision_date": contract.get("decision_date"),
            "symbols": list(contract.get("symbols", []))
            if isinstance(contract.get("symbols"), list)
            else [],
            "current_observed_feature_snapshot": dict(current_snapshot),
            "current_observed_feature_snapshot_sha256": feature_snapshot_hash,
            "feature_snapshot_content_sha256": feature_snapshot_hash,
            "cycle_id": current_snapshot.get("cycle_id"),
            "raw_run_id": current_snapshot.get("raw_run_id"),
            "cycle_source_date": current_snapshot.get("cycle_source_date"),
            "discovery_status_path": current_snapshot.get("discovery_status_path"),
            "discovery_status_sha256": current_snapshot.get("discovery_status_sha256"),
            "cycle_terminal_path": current_snapshot.get("cycle_terminal_path"),
            "cycle_terminal_sha256": current_snapshot.get("cycle_terminal_sha256"),
            "discovery_raw_run_id": current_snapshot.get("discovery_raw_run_id"),
            "discovery_cycle_terminal_path": current_snapshot.get(
                "discovery_cycle_terminal_path"
            ),
            "discovery_cycle_terminal_sha256": current_snapshot.get(
                "discovery_cycle_terminal_sha256"
            ),
            "discovery_cycle_terminal_status": current_snapshot.get(
                "discovery_cycle_terminal_status"
            ),
            "reuse_source_identity": current_snapshot.get("reuse_source_identity"),
            "snapshot_database_path": current_snapshot.get("snapshot_database_path"),
            "snapshot_database_sha256": current_snapshot.get("snapshot_database_sha256"),
            "snapshot_receipt_path": current_snapshot.get("snapshot_receipt_path"),
            "snapshot_receipt_sha256": current_snapshot.get("snapshot_receipt_sha256"),
            "source_context_envelope_path": current_snapshot.get(
                "source_context_envelope_path"
            ),
            "source_context_envelope_sha256": current_snapshot.get(
                "source_context_envelope_sha256"
            ),
            "feature_as_of_date": current_snapshot.get("feature_as_of_date"),
            "observed_at": current_snapshot.get("observed_at"),
            "feature_registry_id": current_snapshot.get("feature_registry_id"),
            "feature_registry_hash": current_snapshot.get("feature_registry_hash"),
            "feature_schema_hash": current_snapshot.get("feature_schema_hash"),
            "rows_sha256": current_snapshot.get("rows_sha256"),
            "row_count": current_snapshot.get("row_count"),
            "historical_pit_eligible": False,
            "formal_training_allowed": False,
            "current_restated": True,
            "research_only": True,
            "source_semantics": "current_observed_after_actual_capture;not_historical_PIT",
        }
        if current_snapshot.get("schema_version") == CURRENT_OBSERVED_FEATURE_SNAPSHOT_V2:
            composition = current_snapshot.get("batch_composition")
            if not isinstance(composition, Mapping):
                return None, "current_observed_v2_composition_missing"
            binding.update(
                {
                    "scope_mode": "verified_scheduled_snapshot_cohort",
                    "composition_sha256": current_snapshot.get("composition_sha256"),
                    "cohort_hash": current_snapshot.get("cohort_hash"),
                }
            )
        return binding, None
    lanes = contract.get("lanes")
    lanes = lanes if isinstance(lanes, Mapping) else {}
    price_up = lanes.get("price_up_calibration")
    price_up = price_up if isinstance(price_up, Mapping) else {}
    if price_up.get("prospective_status") != "ready":
        blockers = price_up.get("prospective_blockers") or price_up.get("blockers") or []
        detail = ",".join(str(item) for item in blockers if str(item).strip())
        return None, "prospective_price_up_source_not_ready" + (f":{detail}" if detail else "")
    contract_path = str(receipt.get("contract_path") or "")
    content_hash = str(
        receipt.get("contract_content_sha256")
        or contract.get("contract_sha256")
        or ""
    )
    file_hash = str(
        receipt.get("contract_file_sha256")
        or receipt.get("contract_sha256")
        or ""
    )
    if not contract_path or not content_hash.startswith("sha256:") or not file_hash.startswith("sha256:"):
        return None, "prospective_source_contract_receipt_hash_missing"
    technical_receipt = technical.get("publication_receipt")
    technical_receipt = technical_receipt if isinstance(technical_receipt, Mapping) else {}
    feature_snapshot = technical.get("prospective_feature_snapshot")
    feature_snapshot = feature_snapshot if isinstance(feature_snapshot, Mapping) else {}
    feature_snapshot_hash = str(feature_snapshot.get("content_sha256") or "")
    if not feature_snapshot_hash.startswith("sha256:"):
        return None, "prospective_feature_snapshot_missing"
    corporate = contract.get("corporate_actions")
    corporate = corporate if isinstance(corporate, Mapping) else {}
    adjustment_custody = corporate.get("adjustment_custody")
    adjustment_custody = adjustment_custody if isinstance(adjustment_custody, Mapping) else {}
    binding = {
        "schema_version": "recommendation-calibration-capture-source-binding.v1",
        "contract_path": contract_path,
        "contract_content_sha256": content_hash,
        "contract_file_sha256": file_hash,
        "decision_date": contract.get("decision_date"),
        "symbols": list(contract.get("symbols", [])) if isinstance(contract.get("symbols"), list) else [],
        "price_up_prospective_status": price_up.get("prospective_status"),
        "price_up_prospective_blockers": list(price_up.get("prospective_blockers", [])),
        "technical_publication_receipt_file_sha256": technical_receipt.get("sha256"),
        "technical_publication_content_sha256": (
            technical_receipt.get("payload", {}).get("content_sha256")
            if isinstance(technical_receipt.get("payload"), Mapping)
            else None
        ),
        "technical_publication_available_at": technical.get("publication_available_at"),
        "technical_source_available_ats": list(technical.get("source_receipt_available_ats") or []),
        "feature_snapshot_content_sha256": feature_snapshot_hash,
        "feature_snapshot_rows_sha256": feature_snapshot.get("rows_sha256"),
        "feature_snapshot_captured_at": feature_snapshot.get("captured_at"),
        "corporate_adjustment_manifest_hash": adjustment_custody.get("manifest_hash"),
        "corporate_adjustment_available_at": adjustment_custody.get("available_at"),
        "official_event_available_at": (
            (corporate.get("event_publication") or {}).get("source_publication_available_at")
            if isinstance(corporate.get("event_publication"), Mapping)
            else None
        ),
        "historical_pit_eligible": False,
        "source_semantics": "prospective_input_only;not_historical_backfill",
    }
    return binding, None


def _read_snapshot_invocation_stdout(
    *,
    output_root: Path,
    invocation_output_path: str | None,
    expected_sha256: str | None,
    ExecutionPersistenceError: type[ExecutionPersistenceError],
    Path: type[Path],
    _MAX_SNAPSHOT_INVOCATION_STDOUT_BYTES: int,
    _SNAPSHOT_INVOCATION_STDOUT_NAME: str,
    _is_sha256_text: Callable[..., bool],
    _read_regular_file_no_follow: Callable[..., bytes],
    hashlib: ModuleType,
    json: ModuleType,
    os: ModuleType,
    stat: ModuleType,
) -> tuple[bytes, dict[str, Any], str]:
    """只讀驗證 pipeline 本次 create-only stdout artifact 與其 invocation scope。"""

    if type(invocation_output_path) is not str or not invocation_output_path.strip():
        raise ValueError("本次 scheduled snapshot invocation stdout 路徑缺失")
    if not _is_sha256_text(expected_sha256):
        raise ValueError("本次 scheduled snapshot invocation stdout SHA-256 缺失或格式錯誤")

    snapshot_root = Path(output_root).resolve()
    allowed_runs_root = (
        snapshot_root
        / "scheduled"
        / "recommendation_calibration_learning"
        / "runs"
    )
    supplied_path = Path(invocation_output_path)
    if not supplied_path.is_absolute():
        raise ValueError("本次 scheduled snapshot invocation stdout 路徑必須是絕對路徑")
    try:
        canonical_runs_root = allowed_runs_root.resolve(strict=True)
        canonical_path = supplied_path.resolve(strict=True)
    except OSError as exc:
        raise ValueError("本次 scheduled snapshot invocation stdout artifact 不存在") from exc
    lexical_path = Path(os.path.abspath(supplied_path))
    if lexical_path != canonical_path:
        raise ValueError("本次 scheduled snapshot invocation stdout 不可經過 symlink/reparse path")
    if (
        canonical_path.name != _SNAPSHOT_INVOCATION_STDOUT_NAME
        or canonical_path.parent.parent != canonical_runs_root
    ):
        raise ValueError("本次 scheduled snapshot invocation stdout 超出允許的 run root")

    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)

    def directory_identity(path: _Type_Path) -> tuple[int, int, int, int]:
        info = path.lstat()
        if (
            not stat.S_ISDIR(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & reparse_flag
        ):
            raise ValueError("本次 stdout run/root component 必須是一般目錄")
        return (
            int(info.st_dev),
            int(info.st_ino),
            int(info.st_mode),
            int(getattr(info, "st_file_attributes", 0)),
        )

    def file_identity(path: _Type_Path) -> tuple[int, int, int, int, int, int, int]:
        info = path.lstat()
        if (
            not stat.S_ISREG(info.st_mode)
            or stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & reparse_flag
        ):
            raise ValueError("本次 scheduled snapshot invocation stdout 必須是一般檔案")
        if info.st_size < 0 or info.st_size > _MAX_SNAPSHOT_INVOCATION_STDOUT_BYTES:
            raise ValueError("本次 scheduled snapshot invocation stdout 超過大小上限")
        return (
            int(info.st_dev),
            int(info.st_ino),
            int(info.st_mode),
            int(info.st_size),
            int(info.st_mtime_ns),
            int(info.st_ctime_ns),
            int(getattr(info, "st_file_attributes", 0)),
        )

    try:
        root_before = directory_identity(canonical_runs_root)
        run_dir_before = directory_identity(canonical_path.parent)
        file_before = file_identity(canonical_path)
        raw_stdout = _read_regular_file_no_follow(
            canonical_path,
            canonical_runs_root,
            max_bytes=_MAX_SNAPSHOT_INVOCATION_STDOUT_BYTES,
        )
        file_after = file_identity(canonical_path)
        run_dir_after = directory_identity(canonical_path.parent)
        root_after = directory_identity(canonical_runs_root)
    except ExecutionPersistenceError as exc:
        raise ValueError("本次 scheduled snapshot invocation stdout no-follow read 失敗") from exc
    except OSError as exc:
        raise ValueError("本次 scheduled snapshot invocation stdout artifact 讀取失敗") from exc
    if (
        len(raw_stdout) != file_before[3]
        or file_after != file_before
        or run_dir_after != run_dir_before
        or root_after != root_before
    ):
        raise ValueError("本次 scheduled snapshot invocation stdout/root 在讀取期間改變")
    actual_sha256 = "sha256:" + hashlib.sha256(raw_stdout).hexdigest()
    if actual_sha256 != expected_sha256:
        raise ValueError("本次 scheduled snapshot invocation stdout SHA-256 不符")

    try:
        stdout_text = raw_stdout.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("本次 scheduled snapshot invocation stdout 不是 UTF-8") from exc
    decoder = json.JSONDecoder()
    position = 0
    matches: list[dict[str, Any]] = []
    while position < len(stdout_text):
        start = stdout_text.find("{", position)
        if start < 0:
            break
        try:
            value, end = decoder.raw_decode(stdout_text, start)
        except json.JSONDecodeError:
            position = start + 1
            continue
        position = end
        if (
            isinstance(value, dict)
            and value.get("task") == "baldr-recommendation-snapshot-daily"
        ):
            matches.append(value)
    if len(matches) != 1:
        raise ValueError("本次 scheduled snapshot invocation stdout 收據缺失或不唯一")
    return raw_stdout, matches[0], actual_sha256


def _resolve_same_run_snapshot_input(
    *,
    output_root: Path,
    decision_date: date,
    result_id: str | None,
    expected_cohort_hash: str | None,
    expected_invocation_output_sha256: str | None,
    invocation_output_path: str | None,
    ExecutionStatus: type[ExecutionStatus],
    Path: type[Path],
    RECOMMENDATION_EXECUTION_SCHEMA_VERSION: str,
    SUPPORTED_EXECUTION_SCHEMA_REVISIONS: tuple[int, ...],
    TAIPEI: tzinfo,
    _is_sha256_text: Callable[..., bool],
    _read_snapshot_invocation_stdout: Callable[..., tuple[bytes, dict[str, Any], str]],
    _snapshot_cohort_from_payload: Callable[..., SnapshotCohort],
    build_recommendation_execution_queries: Callable[..., RecommendationExecutionQueries],
    date: type[date],
    datetime: type[datetime],
    execution_result_config: Callable[..., dict[str, Any]],
) -> tuple[tuple[str, ...], dict[str, Any], dict[str, Any]]:
    """只讀解析 caller 明示的本次 snapshot identity，不以 latest 或 glob 猜選。"""

    if type(result_id) is not str or not result_id.strip():
        raise ValueError("本次 scheduled snapshot result_id 缺失")
    if (
        type(expected_cohort_hash) is not str
        or len(expected_cohort_hash) != 71
        or not expected_cohort_hash.startswith("sha256:")
        or any(char not in "0123456789abcdef" for char in expected_cohort_hash[7:])
    ):
        raise ValueError("本次 scheduled snapshot cohort hash 格式錯誤")
    _raw_stdout, invocation_payload, actual_invocation_sha256 = (
        _read_snapshot_invocation_stdout(
            output_root=output_root,
            invocation_output_path=invocation_output_path,
            expected_sha256=expected_invocation_output_sha256,
        )
    )
    invocation_cohort = invocation_payload.get("snapshot_cohort")
    if (
        invocation_payload.get("result_id") != result_id
        or invocation_payload.get("decision_date") != decision_date.isoformat()
        or not isinstance(invocation_cohort, Mapping)
        or invocation_cohort.get("cohort_hash") != expected_cohort_hash
    ):
        raise ValueError("本次 snapshot stdout result/date/cohort hash identity 與 CLI binding 不符")

    runs_dir = Path(output_root).resolve() / "recommendation" / "runs"
    queries = build_recommendation_execution_queries(None, runs_dir=runs_dir)
    # Query seam 會驗證 canonical index、payload hash 與 artifact 原始 bytes。
    # 完整性錯誤直接向上傳遞，不 catch 後改讀 legacy file。
    read_model = queries.get(result_id)
    if read_model is None:
        raise ValueError("本次 scheduled snapshot result_id 未讀到保存 artifact")
    if read_model.result_id != result_id:
        raise ValueError("saved snapshot result_id 與本次 child identity 不符")
    if read_model.integrity_basis != "canonical_payload_and_index_verified":
        raise ValueError("scheduled learning snapshot 必須是 canonical verified artifact")
    if read_model.execution is None:
        raise ValueError("legacy saved result 缺少可驗證的 scheduled typed context")
    if read_model.schema_version != RECOMMENDATION_EXECUTION_SCHEMA_VERSION:
        raise ValueError("saved snapshot execution schema_version 不支援")
    if read_model.schema_revision not in SUPPORTED_EXECUTION_SCHEMA_REVISIONS:
        raise ValueError("saved snapshot execution schema_revision 不支援")
    if not _is_sha256_text(read_model.raw_artifact_sha256):
        raise ValueError("saved snapshot raw artifact SHA-256 缺失或格式錯誤")
    if not _is_sha256_text(read_model.payload_hash):
        raise ValueError("saved snapshot payload hash 缺失或格式錯誤")

    execution = read_model.execution
    if execution.status is not ExecutionStatus.COMPLETED or execution.decision is None:
        raise ValueError("saved scheduled snapshot execution 未完成或缺少 decision")
    context = execution.context
    result_config_snapshot = context.result_config_snapshot
    if result_config_snapshot is None:
        raise ValueError("saved scheduled snapshot 缺少 result config snapshot")
    result_config = execution_result_config(execution)
    if result_config.get("scheduled_snapshot") is not True:
        raise ValueError("saved result config 不是 scheduled snapshot")
    saved_decision_text = result_config.get("decision_date")
    if saved_decision_text != decision_date.isoformat():
        raise ValueError("saved snapshot decision_date 與本次 learning decision date 不符")
    data_date_text = result_config.get("data_as_of_date")
    if type(data_date_text) is not str:
        raise ValueError("saved snapshot result config 缺少 data_as_of_date")
    try:
        data_date = date.fromisoformat(data_date_text)
    except ValueError as exc:
        raise ValueError("saved snapshot data_as_of_date 格式錯誤") from exc
    if data_date.isoformat() != data_date_text:
        raise ValueError("saved snapshot data_as_of_date 必須為 YYYY-MM-DD")
    if execution.request.as_of_date != data_date or context.as_of_date != data_date:
        raise ValueError("saved snapshot request/context data date 不一致")
    if data_date > decision_date:
        raise ValueError("saved snapshot data date 晚於 decision date")

    decision_at = context.decision_at
    if (
        not isinstance(decision_at, datetime)
        or decision_at.tzinfo is None
        or decision_at.utcoffset() is None
        or decision_at.astimezone(TAIPEI).date() != decision_date
    ):
        raise ValueError("saved snapshot decision_at 不足以證明本次 decision date")
    available_at = context.available_at
    if available_at is not None and (
        not isinstance(available_at, datetime)
        or available_at.tzinfo is None
        or available_at.utcoffset() is None
    ):
        raise ValueError("saved snapshot available_at 若存在必須有時區")

    cohort_payload = result_config.get("snapshot_cohort")
    if not isinstance(cohort_payload, Mapping):
        raise ValueError("saved result config 缺少 typed snapshot_cohort")
    cohort = _snapshot_cohort_from_payload(cohort_payload)
    if context.snapshot_cohort != cohort:
        raise ValueError("saved result config 與 typed context snapshot_cohort 不一致")
    if cohort.cohort_hash != expected_cohort_hash:
        raise ValueError("saved snapshot cohort hash 與本次 child binding 不符")
    if invocation_cohort != cohort_payload:
        raise ValueError("本次 snapshot stdout cohort 與 canonical saved artifact 不一致")
    if not cohort.eligible_symbols:
        raise ValueError("本次 saved snapshot cohort 沒有 eligible symbols")
    decision_symbols = tuple(
        sorted(
            str(item.stock_code).strip()
            for item in execution.decision.items
            if str(item.stock_code).strip()
        )
    )
    if decision_symbols != cohort.eligible_symbols:
        raise ValueError("saved snapshot decision rows 與 eligible cohort 不一致")

    cohort_value = dict(cohort_payload)
    binding: dict[str, Any] = {
        "result_id": result_id,
        "snapshot_output_root": str(Path(output_root).resolve()),
        "schema_version": read_model.schema_version,
        "schema_revision": read_model.schema_revision,
        "integrity_basis": read_model.integrity_basis,
        "raw_artifact_sha256": read_model.raw_artifact_sha256,
        "payload_hash": read_model.payload_hash,
        "cohort_hash": cohort.cohort_hash,
        "invocation_output_path": str(Path(cast(str, invocation_output_path)).resolve()),
        "invocation_output_size": len(_raw_stdout),
        "invocation_output_sha256": actual_invocation_sha256,
        "decision_date": decision_date.isoformat(),
        "data_as_of_date": data_date.isoformat(),
        "decision_at": decision_at.isoformat(),
        "available_at": available_at.isoformat() if available_at is not None else None,
    }
    return cohort.eligible_symbols, cohort_value, binding


def _snapshot_cohort_from_payload(
    payload: Mapping[str, Any],
    *,
    SnapshotCohort: type[SnapshotCohort],
    SnapshotCohortCoverage: type[SnapshotCohortCoverage],
    SnapshotCohortCoverageStatus: type[SnapshotCohortCoverageStatus],
) -> SnapshotCohort:
    coverage_payload = payload.get("coverage_by_symbol")
    if not isinstance(coverage_payload, Mapping):
        raise ValueError("snapshot_cohort.coverage_by_symbol 必須是 object")
    coverage: dict[str, _Type_SnapshotCohortCoverage] = {}
    for symbol, row in coverage_payload.items():
        if type(symbol) is not str or not isinstance(row, Mapping):
            raise ValueError("snapshot_cohort.coverage_by_symbol 含無效列")
        reasons = row.get("reason_codes", ())
        warnings = row.get("warnings", ())
        if not isinstance(reasons, (list, tuple)) or not isinstance(warnings, (list, tuple)):
            raise ValueError("snapshot_cohort coverage reason/warning 必須是清單")
        coverage[symbol] = SnapshotCohortCoverage(
            status=row.get("status"),
            quality=row.get("quality"),
            stage=row.get("stage"),
            reason_codes=tuple(reasons),
            warnings=tuple(warnings),
        )
    try:
        return SnapshotCohort(
            cohort_hash=str(payload["cohort_hash"]),
            requested_symbols=tuple(payload["requested_symbols"]),
            eligible_symbols=tuple(payload["eligible_symbols"]),
            missing_symbols=tuple(payload["missing_symbols"]),
            degraded_symbols=tuple(payload["degraded_symbols"]),
            excluded_symbols=tuple(payload["excluded_symbols"]),
            requested_count=payload["requested_count"],
            eligible_count=payload["eligible_count"],
            missing_count=payload["missing_count"],
            degraded_count=payload["degraded_count"],
            excluded_count=payload["excluded_count"],
            coverage_status=SnapshotCohortCoverageStatus(payload["coverage_status"]),
            coverage_by_symbol=coverage,
            eligible_definition=payload["eligible_definition"],
            missing_definition=payload["missing_definition"],
            degraded_definition=payload["degraded_definition"],
            excluded_definition=payload["excluded_definition"],
            schema_version=payload["schema_version"],
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("saved snapshot cohort contract 不完整或無效") from exc
