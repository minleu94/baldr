"""Paper execution policy input validation and policy evaluation."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sqlite3
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from app_module.paper_portfolio_policy import PaperPortfolioPolicyConfig
    from app_module.paper_portfolio_policy_adapter import (
        PaperPortfolioPolicyBatchResult, PaperPortfolioPolicyContext,
    )
    from data_module.official_trading_calendar import OfficialTradingCalendar
    from data_module.paper_daily_execution_producer import (
        PaperExecutionPaths, _Recommendation, _State,
    )


@dataclass(frozen=True)
class PaperPolicyPorts:
    OfficialTradingCalendar: Any
    PaperExecutionProducerError: Any
    PaperPolicyCandidate: Any
    PaperPortfolioAction: Any
    PaperPortfolioPolicyAdapter: Any
    PaperPortfolioPolicyContext: Any
    _TECH_ETF_POLICY_EFFECTIVE: Any
    _TECH_ETF_POLICY_SECTOR: Any
    _TECH_ETF_POLICY_SOURCES: Any
    _amount_to_bp: Any
    _aware_datetime: Any
    _calendar_evidence: Any
    _expected_execution_fill_ids: Any
    _file_sha256: Any
    _is_sha256: Any
    _load_policy_sector_mapping: Any
    _optional_date: Any
    _payload_hash: Any
    _policy_calendar_snapshot: Any
    _policy_config_projection: Any
    _policy_ledger_history_start: Any
    _policy_result_projection: Any
    _required_text: Any
    _stock_code: Any
    _strict_date: Any


def _evaluate_policy_batch_impl(*, paths: PaperExecutionPaths, state: _State, target: Mapping[str, int], prices: Mapping[str, Decimal], recommendation: _Recommendation, execution_date: date, calendar: OfficialTradingCalendar | None, policy: PaperPortfolioPolicyConfig, ports: PaperPolicyPorts) -> tuple[dict[str, int], dict[str, object], PaperPortfolioPolicyContext, PaperPortfolioPolicyBatchResult]:
    """在建立 fills 前以真 ledger／PIT sector／官方 calendar 評估整批 target。

    ``PaperPortfolioPolicyAdapter`` 是此 producer 的唯一政策入口。被政策拒絕
    的 target 會被固定回目前持倉，因此後續 execution builder 不會繞過
    weekly turnover、cooldown 或 sector gate；sell proceeds 與 sector exposure
    仍只由實際 fills 改變。
    """
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    PaperPolicyCandidate = ports.PaperPolicyCandidate
    PaperPortfolioAction = ports.PaperPortfolioAction
    PaperPortfolioPolicyAdapter = ports.PaperPortfolioPolicyAdapter
    PaperPortfolioPolicyContext = ports.PaperPortfolioPolicyContext
    _amount_to_bp = ports._amount_to_bp
    _expected_execution_fill_ids = ports._expected_execution_fill_ids
    _load_policy_sector_mapping = ports._load_policy_sector_mapping
    _policy_calendar_snapshot = ports._policy_calendar_snapshot
    _policy_config_projection = ports._policy_config_projection
    _policy_ledger_history_start = ports._policy_ledger_history_start
    _policy_result_projection = ports._policy_result_projection


    if paths.ledger_db is None:
        raise PaperExecutionProducerError(
            "paper policy ledger source is missing"
        )
    symbols = tuple(sorted(set(target) | {item.stock_code for item in state.positions}))
    sector_by_symbol, sector_source = _load_policy_sector_mapping(
        paths.sector_membership_path,
        expected_file_hash=paths.sector_membership_file_hash,
        as_of=recommendation.created_at,
        decision_date=recommendation.decision_date,
        symbols=symbols,
    )
    ledger_history_start = _policy_ledger_history_start(
        paths.ledger_db,
        portfolio_id=state.portfolio_id,
        snapshot_date=state.decision_date,
        decision_date=execution_date,
    )
    official_days, calendar_source = _policy_calendar_snapshot(
        paths.market_db,
        calendar=calendar,
        start_date=ledger_history_start,
        end_date=execution_date,
    )
    current_weights = {
        item.stock_code: _amount_to_bp(
            item.market_value,
            state.total_value,
            field_name=f"current market value:{item.stock_code}",
        )
        for item in state.positions
        if item.quantity > 0
    }
    target_weights = {
        symbol: _amount_to_bp(
            prices[symbol] * Decimal(quantity),
            state.total_value,
            field_name=f"target market value:{symbol}",
        )
        for symbol, quantity in target.items()
        if quantity > 0
    }
    # Include zero targets so a held symbol can be explicitly evaluated as a
    # sell and cannot evade cooldown/sector policy by disappearing from a
    # recommendation.
    target_weights.update(
        {
            symbol: 0
            for symbol in symbols
            if symbol not in target_weights
        }
    )
    current_weights.update(
        {
            symbol: 0
            for symbol in symbols
            if symbol not in current_weights
        }
    )
    if sum(target_weights.values()) > 10_000:
        raise PaperExecutionProducerError(
            "paper policy target weights exceed 10000 bp"
        )
    target_position_count = sum(1 for quantity in target.values() if quantity > 0)
    if target_position_count > policy.max_positions:
        raise PaperExecutionProducerError(
            "paper policy max_positions exceeded:"
            f"{target_position_count}>{policy.max_positions}"
        )
    expected_fill_ids = _expected_execution_fill_ids(
        state=state,
        target=target,
        execution_date=execution_date,
        recommendation_hash=recommendation.content_hash,
    )
    context = PaperPortfolioPolicyContext(
        # EOD replay has a complete same-session ledger view.  The exact fill
        # identities for this recommendation are excluded so a retry evaluates
        # the same target idempotently; a different recommendation's same-day
        # fills remain policy evidence for turnover and cooldown.
        decision_date=execution_date,
        current_cash_bp=_amount_to_bp(
            state.cash,
            state.total_value,
            field_name="current cash",
        ),
        current_weights_bp=current_weights,
        sector_by_symbol=sector_by_symbol,
        official_trading_days=official_days,
        ledger_history_start=ledger_history_start,
        official_calendar_coverage_start=ledger_history_start,
        official_calendar_coverage_end=execution_date,
        official_calendar_source_hash=str(calendar_source["source_hash"]),
        official_calendar_complete=True,
        portfolio_id=state.portfolio_id,
        snapshot_id=state.snapshot_id,
        include_decision_date_rows=True,
        ignored_fill_ids=expected_fill_ids,
    )
    candidates = tuple(
        PaperPolicyCandidate(
            stock_code=symbol,
            current_weight_bp=current_weights[symbol],
            target_weight_bp=target_weights[symbol],
        )
        for symbol in symbols
    )
    batch = PaperPortfolioPolicyAdapter(
        paths.ledger_db,
        policy,
    ).evaluate_batch(context, candidates)
    if batch.status != "ready" or batch.state is None:
        blockers = ",".join(batch.blockers) or "policy_adapter_source_not_ready"
        raise PaperExecutionProducerError(
            f"paper policy adapter {batch.status}:{blockers}"
        )
    if len(batch.results) != len(candidates):
        raise PaperExecutionProducerError(
            "paper policy adapter returned incomplete batch results"
        )
    effective_target = dict(target)
    current_quantities = {item.stock_code: item.quantity for item in state.positions}
    for candidate, result in zip(candidates, batch.results):
        if result.status != "ready" or result.decision is None:
            blockers = ",".join(result.blockers) or "candidate_policy_result_not_ready"
            raise PaperExecutionProducerError(
                f"paper policy candidate {candidate.stock_code} {result.status}:{blockers}"
            )
        if result.decision.action is not PaperPortfolioAction.PAPER_TRADE_CANDIDATE:
            # A rejected/no-trade candidate must not be turned into a fill by
            # the lower-level liquidity/cash simulator.
            effective_target[candidate.stock_code] = current_quantities.get(
                candidate.stock_code,
                0,
            )
    adapter_projection = {
        "status": batch.status,
        "enforced": True,
        "consumer": (
            "app_module.paper_portfolio_policy_adapter."
            "PaperPortfolioPolicyAdapter.evaluate_batch"
        ),
        "decision_date": execution_date.isoformat(),
        "recommendation_freeze_at": recommendation.created_at.isoformat(),
        "sector_source": sector_source,
        "calendar_source": calendar_source,
        "ledger_source": {
            "path": str(paths.ledger_db.expanduser().resolve()),
            "mode": "ro/query_only",
            "ledger_history_start": ledger_history_start.isoformat(),
            "history_start_basis": "same_portfolio_visible_ledger_and_snapshot",
            "portfolio_id": state.portfolio_id,
        },
        "context": {
            "current_cash_bp": context.current_cash_bp,
            "current_weights_bp": dict(sorted(current_weights.items())),
            "target_weights_bp": dict(sorted(target_weights.items())),
            "official_trading_days": [
                item.isoformat() for item in context.official_trading_days
            ],
            "official_calendar_source_hash": context.official_calendar_source_hash,
            "official_calendar_complete": context.official_calendar_complete,
            "snapshot_id": context.snapshot_id,
            "include_decision_date_rows": context.include_decision_date_rows,
            "ignored_fill_ids": list(context.ignored_fill_ids),
        },
        "policy": _policy_config_projection(policy),
        "cash_reservation_semantics": batch.cash_reservation_semantics,
        "sector_reservation_semantics": batch.sector_reservation_semantics,
        "results": [
            _policy_result_projection(candidate, result)
            for candidate, result in zip(candidates, batch.results)
        ],
        "ledger_state": {
            "weekly_turnover_used_bp": batch.state.weekly_turnover_used_bp,
            "future_rows_excluded": batch.state.future_rows_excluded,
            "last_trade_date_by_symbol": {
                symbol: item.isoformat()
                for symbol, item in sorted(
                    batch.state.last_trade_date_by_symbol.items()
                )
            },
            "trading_days_since_last_trade_by_symbol": dict(
                sorted(batch.state.trading_days_since_last_trade_by_symbol.items())
            ),
        },
        "target_quantities_before_policy": dict(sorted(target.items())),
        "target_quantities_after_policy": dict(sorted(effective_target.items())),
    }
    return effective_target, adapter_projection, context, batch


def _load_policy_sector_mapping_impl(path: Path | None, *, expected_file_hash: str | None, as_of: datetime, decision_date: date, symbols: Sequence[str], ports: PaperPolicyPorts) -> tuple[dict[str, str], dict[str, object]]:
    """讀取 hash 綁定的官方 accepted sector sidecar or PIT archive.

    An exact ``archive_manifest.json`` is consumed through the durable PIT
    archive custody oracle; a canonical sidecar uses the assembler validator.
    Rows outside the frozen recommendation instant are ignored.  A missing or
    conflicting as-of row remains an explicit source blocker; the
    recommendation's display ``產業`` field is never used as a fallback.
    """
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _TECH_ETF_POLICY_EFFECTIVE = ports._TECH_ETF_POLICY_EFFECTIVE
    _TECH_ETF_POLICY_SECTOR = ports._TECH_ETF_POLICY_SECTOR
    _TECH_ETF_POLICY_SOURCES = ports._TECH_ETF_POLICY_SOURCES
    _aware_datetime = ports._aware_datetime
    _file_sha256 = ports._file_sha256
    _is_sha256 = ports._is_sha256
    _optional_date = ports._optional_date
    _required_text = ports._required_text
    _stock_code = ports._stock_code
    _strict_date = ports._strict_date


    if path is None:
        raise PaperExecutionProducerError(
            "paper policy sector mapping source is missing"
        )
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise PaperExecutionProducerError(
            f"paper policy sector mapping source is missing:{resolved}"
        )
    if not _is_sha256(expected_file_hash):
        raise PaperExecutionProducerError(
            "paper policy sector mapping file hash is missing or invalid"
        )
    observed_file_hash = _file_sha256(resolved)
    if observed_file_hash != expected_file_hash:
        raise PaperExecutionProducerError(
            "paper policy sector mapping file hash mismatch"
        )
    archive_readback: dict[str, object] | None = None
    source_mode = "official_pit_sector_sidecar_ro_hash_bound"
    manifest_hash: str
    if resolved.name == "archive_manifest.json":
        # The scheduled caller passes an exact durable archive manifest.  The
        # archive consumer is the custody oracle; do not copy its publication
        # back to TEMP or trust producer-declared hashes as an allowlist.
        archive_root = resolved.parents[2]
        try:
            from ml_module.pit_archive_consumer import (  # noqa: PLC0415
                consume_pit_candidate_archive,
            )

            archive_readback = consume_pit_candidate_archive(
                archive_root=archive_root,
                manifest_path=resolved,
                expected_manifest_file_hash=observed_file_hash,
                decision_at=as_of,
            )
            raw_rows = archive_readback.get("rows")
            if not isinstance(raw_rows, list):
                raise PaperExecutionProducerError(
                    "paper policy archived sector rows are missing"
                )
            rows = tuple(
                item for item in raw_rows if isinstance(item, Mapping)
            )
            if len(rows) != len(raw_rows):
                raise PaperExecutionProducerError(
                    "paper policy archived sector row is invalid"
                )
            manifest_hash = _required_text(
                archive_readback.get("publication_content_hash"),
                "archive publication content hash",
            )
            source_mode = "official_pit_archive_manifest_ro_hash_bound"
        except PaperExecutionProducerError:
            raise
        except Exception as error:  # noqa: BLE001 - source boundary is fail closed
            raise PaperExecutionProducerError(
                "paper policy sector archive rejected:"
                f"{type(error).__name__}:{error}"
            ) from error
    else:
        try:
            from data_module.portfolio_ml_dataset_assembler import (  # noqa: PLC0415
                _load_sector_membership_sidecar,
            )

            rows, manifest_hash = _load_sector_membership_sidecar(resolved)
        except Exception as error:  # noqa: BLE001 - source boundary is fail closed
            raise PaperExecutionProducerError(
                "paper policy sector mapping sidecar rejected:"
                f"{type(error).__name__}:{error}"
            ) from error
    if _file_sha256(resolved) != observed_file_hash:
        raise PaperExecutionProducerError(
            "paper policy sector mapping changed during read"
        )
    by_symbol: dict[str, list[tuple[datetime, date, date | None, str, str]]] = {}
    selected_source_ids: set[str] = set()
    freeze = _aware_datetime(as_of, "recommendation.created_at").astimezone(timezone.utc)
    for row in rows:
        if not isinstance(row, Mapping):  # pragma: no cover - assembler guard
            raise PaperExecutionProducerError(
                "paper policy sector mapping row is invalid"
            )
        status = row.get("status")
        if status != "accepted":
            raise PaperExecutionProducerError(
                "paper policy sector mapping contains non-accepted row"
            )
        try:
            symbol = _stock_code(row.get("symbol"))
            sector = _required_text(row.get("sector_id"), "sector membership.sector_id")
            source_id = _required_text(row.get("source_id"), "sector membership.source_id")
            available_at = _aware_datetime(
                row.get("available_at"),
                "sector membership.available_at",
            ).astimezone(timezone.utc)
            effective_from = _strict_date(
                row.get("effective_from"),
                "sector membership.effective_from",
            )
            effective_to = _optional_date(
                row.get("effective_to"),
                "sector membership.effective_to",
            )
        except (PaperExecutionProducerError, ValueError) as error:
            raise PaperExecutionProducerError(
                f"paper policy sector mapping row rejected:{error}"
            ) from error
        # Official PIT producer identities are explicit; a free-form display
        # industry or a historical self-description cannot authorize policy.
        if not source_id.casefold().startswith("official:"):
            continue
        if available_at > freeze:
            continue
        if effective_from > decision_date:
            continue
        if effective_to is not None and effective_to < decision_date:
            continue
        by_symbol.setdefault(symbol, []).append(
            (available_at, effective_from, effective_to, sector, source_id)
        )
    result: dict[str, str] = {}
    etf_sources: dict[str, dict[str, str]] = {}
    for symbol in symbols:
        if freeze >= _TECH_ETF_POLICY_EFFECTIVE and symbol in _TECH_ETF_POLICY_SOURCES:
            result[symbol] = _TECH_ETF_POLICY_SECTOR
            etf_sources[symbol] = _TECH_ETF_POLICY_SOURCES[symbol]
            continue
        candidates = by_symbol.get(symbol, [])
        if not candidates:
            continue
        latest_key = max((item[0], item[1]) for item in candidates)
        latest = [item for item in candidates if (item[0], item[1]) == latest_key]
        sectors = {item[3] for item in latest}
        if len(sectors) != 1:
            raise PaperExecutionProducerError(
                f"paper policy sector mapping is ambiguous:{symbol}"
            )
        result[symbol] = next(iter(sectors))
        selected_source_ids.update(item[4] for item in latest)
    missing = sorted(set(symbols) - set(result))
    if missing:
        raise PaperExecutionProducerError(
            "paper policy sector mapping missing as-of recommendation freeze:"
            + ",".join(missing)
        )
    source_projection: dict[str, object] = {
        "path": str(resolved),
        "mode": source_mode,
        "file_hash": observed_file_hash,
        "canonical_manifest_hash": manifest_hash,
        "as_of": freeze.isoformat(),
        "effective_date": decision_date.isoformat(),
        "rows_read": len(rows),
        "selected_symbols": list(sorted(result)),
        "source_ids": sorted(selected_source_ids),
        "official_source_required": True,
        "display_industry_fallback_allowed": False,
    }
    if etf_sources:
        source_projection["owner_approved_etf_policy"] = {
            "sector_id": _TECH_ETF_POLICY_SECTOR,
            "effective_at": _TECH_ETF_POLICY_EFFECTIVE.isoformat(),
            "sources": etf_sources,
        }
    if archive_readback is not None:
        source_projection.update(
            {
                "archive_root": str(archive_root),
                "archive_manifest_hash": archive_readback.get(
                    "archive_manifest_hash"
                ),
                "archive_id": archive_readback.get("archive_id"),
                "archive_producer_code_sha256": archive_readback.get(
                    "producer_code_sha256"
                ),
                "archive_current_code_hash_match": archive_readback.get(
                    "current_code_hash_match"
                ),
                "archive_code_hash_compatibility": archive_readback.get(
                    "code_hash_compatibility"
                ),
                "archive_legacy_code_hash_compatibility_verified": (
                    archive_readback.get("legacy_code_hash_compatibility_verified")
                ),
                "captured_at": archive_readback.get("captured_at"),
                "available_at": archive_readback.get("available_at"),
                "archived_at": archive_readback.get("archived_at"),
                "archive_consumer": (
                    "ml_module.pit_archive_consumer.consume_pit_candidate_archive"
                ),
                "archive_source_custody_verified": archive_readback.get(
                    "source_custody_verified"
                ),
                "archive_rows_rebuilt_from_raw": archive_readback.get(
                    "rows_rebuilt_from_raw"
                ),
            }
        )
    return result, source_projection


def _policy_ledger_history_start_impl(ledger_db: Path, *, portfolio_id: str, snapshot_date: date, decision_date: date, ports: PaperPolicyPorts) -> date:
    """快照不是 ledger 起點；只讀同帳戶且非未來的已保存日期。

    日期完整性與成交／turnover 仍由原 policy adapter 驗證；這裡不寫入
    ledger、不排除舊紀錄，也不把已保存日期當成歷史 PIT 可得性證明。
    """
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _strict_date = ports._strict_date

    connection = sqlite3.connect(ledger_db.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        connection.execute("PRAGMA query_only=ON")
        rows = connection.execute(
            "SELECT DISTINCT event_date FROM paper_trade_ledger "
            "WHERE portfolio_id = ? LIMIT 3662",
            (portfolio_id,),
        ).fetchall()
    finally:
        connection.close()
    if len(rows) > 3661:
        raise PaperExecutionProducerError("paper policy ledger date scope exceeded")
    visible_dates = [snapshot_date]
    for (value,) in rows:
        event_date = _strict_date(value, "paper_trade_ledger.event_date")
        if event_date <= decision_date:
            visible_dates.append(event_date)
    start = min(visible_dates)
    if (decision_date - start).days > 3660:
        raise PaperExecutionProducerError("paper policy ledger calendar scope exceeded")
    return start


def _policy_calendar_snapshot_impl(market_db: Path, *, calendar: OfficialTradingCalendar | None, start_date: date, end_date: date, ports: PaperPolicyPorts) -> tuple[tuple[date, ...], dict[str, object]]:
    """建立 adapter 所需的 bounded official calendar coverage。"""
    OfficialTradingCalendar = ports.OfficialTradingCalendar
    PaperExecutionProducerError = ports.PaperExecutionProducerError
    _calendar_evidence = ports._calendar_evidence
    _payload_hash = ports._payload_hash


    if end_date < start_date:
        raise PaperExecutionProducerError(
            "paper policy calendar coverage range is invalid"
        )
    evidence_rows: list[dict[str, object]] = []
    trading_days: list[date] = []
    cursor = start_date
    service = calendar or OfficialTradingCalendar(db_path=market_db)
    while cursor <= end_date:
        evidence, _ = _calendar_evidence(
            market_db,
            target_date=cursor,
            calendar=service,
        )
        status = evidence.get("is_trading_day")
        if status is None:
            raise PaperExecutionProducerError(
                "paper policy official calendar unknown:"
                f"{cursor.isoformat()}"
            )
        if status is True:
            trading_days.append(cursor)
        evidence_rows.append(evidence)
        cursor += timedelta(days=1)
    if end_date not in trading_days:
        raise PaperExecutionProducerError(
            "paper policy execution date is not an official trading day:"
            + end_date.isoformat()
        )
    source_hash = _payload_hash(
        {
            "provider": "data_module.official_trading_calendar.OfficialTradingCalendar",
            "coverage_start": start_date.isoformat(),
            "coverage_end": end_date.isoformat(),
            "dates": evidence_rows,
        }
    )
    return tuple(trading_days), {
        "provider": "data_module.official_trading_calendar.OfficialTradingCalendar",
        "mode": "bounded_official_calendar_evidence",
        "coverage_start": start_date.isoformat(),
        "coverage_end": end_date.isoformat(),
        "trading_days": [item.isoformat() for item in trading_days],
        "dates": evidence_rows,
        "source_hash": source_hash,
        "complete": True,
        "lookahead_allowed": False,
    }
