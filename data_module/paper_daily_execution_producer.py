"""T+1 next-session-open research Paper execution candidate producer。

這條路徑只消費已存在的觀測：前一自然日凍結的 recommendation JSON、唯讀
``paper_portfolio`` snapshot、append-only Paper fill ledger（若已存在）以及
官方 ``daily_prices`` row。它將 recommendation 轉成明確的 Paper target，
在下一個已由官方證據證明的交易 session open 依 target 與持倉差額建立
Decimal 成交事件，並保留成本、成交量限制、來源 hash、讀取交易與自然日
時間界線。

預設只產生新的 TEMP candidate。受控排程可另提供明確的
``controlled_output_root``，將每輪 candidate 保存到該 root 的新直接子目錄；
只有呼叫端明確要求並提供 ``confirm_append=True`` 時，才會使用既有
``PaperTradeLedgerRepository`` 寫入指定的 append-only ledger。此 writer 仍固定
research-only、不可 broker、不可 auto rebalance。這裡不更新 snapshot、不寫正式
行情／Formal DB、不推導歷史成交，也不啟動交易或訓練；snapshot 只在下一個
自然日的 mark-to-market 流程中以已驗證 ledger transition 投影，不回寫既有
snapshot。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing, contextmanager, nullcontext
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_FLOOR, ROUND_HALF_UP
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from time import time_ns
from typing import Any, BinaryIO, TypeGuard
from zoneinfo import ZoneInfo

from app_module.execution_slippage_model import TaiwanStockTickSlippageModel
from app_module.paper_portfolio_policy import PaperPortfolioAction
from app_module.paper_portfolio_policy_adapter import (
    PaperPolicyCandidate,
    PaperPortfolioPolicyAdapter,
    PaperPortfolioPolicyBatchResult,
    PaperPortfolioPolicyContext,
    PaperPortfolioPolicyAdapterResult,
)
from app_module.paper_portfolio_policy import PaperPortfolioPolicyConfig
from app_module.paper_trade_ledger import (
    PaperTradeFill,
    PaperTradeLedgerRepository,
    PaperTradeTransition,
)
from app_module.portfolio_construction_dtos import (
    PortfolioConstructionCandidate,
    PortfolioConstructionRequest,
)
from app_module.portfolio_construction_service import PortfolioConstructionService
from data_module.official_trading_calendar import OfficialTradingCalendar
from data_module.wp5_official_daily_capture_validator import (
    CaptureValidationError,
    MAX_METADATA_BYTES,
    _read_regular_single_link_file,
)
from financial_module.units import calculate_fee, quantize_money


TAIPEI = ZoneInfo("Asia/Taipei")
MONEY_QUANTUM = Decimal("0.01")
BPS_DENOMINATOR = Decimal("10000")
TAIWAN_MARKET_OPEN = time(9, 0)
TAIWAN_PAPER_OPEN_CAPTURE_END = time(13, 30)
# 本地 daily_prices 沒有逐列 capture timestamp；以交易日收盤後的保守固定時刻
# 作為 delayed EOD replay 的最低可得門檻，避免 09:00 開盤候選回看全天檔案。
TAIWAN_EOD_REPLAY_AVAILABLE_AT = time(15, 0)
PAPER_BOARD_LOT = 1000
PAPER_MAX_PARTICIPATION_BP = 500
_MARKET_FILE_CHANGE_GUARD_NS = 2_000_000_000
PAPER_EXECUTION_SCHEMA_VERSION = "paper-execution-daily-candidate.v1"
PAPER_EXECUTION_PRODUCER_VERSION = "paper-execution-daily-producer.v2-t1-open"
PAPER_EXECUTION_SOURCE_TYPE = "paper_daily_execution_delayed_eod_replay_v1"
PAPER_EXECUTION_LEGACY_SOURCE_TYPES = frozenset({"paper_daily_execution_v1"})
PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION = "paper-execution-operational-receipt.v1"
PAPER_PORTFOLIO_ID = "paper-main"
# A waiting/temporarily unavailable source must retain the frozen decision that
# produced it.  These states are deliberately separate from ``processed`` and
# ``superseded``: a retry may consume them, but they never make a source
# terminal by themselves.
PAPER_EXECUTION_PENDING_QUEUE_STATES = frozenset(
    {"pending_execution", "candidate_only_pending_append"}
)
PAPER_EXECUTION_TERMINAL_QUEUE_STATES = frozenset({"processed", "superseded", "rejected"})
PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS = (
    "appended_event_binding_blocked_disposition"
)
# 只有完全相符的會期前日曆 blocker，才可由較晚 processed receipt 結案。
_UNPROVEN_TWSE_CALENDAR_BLOCKER = (
    "official_calendar_not_proven:twse_holiday_schedule_unavailable"
)
# 沒有選中來源時，僅這些明確的無工作情況可以安全略過；未知或完整性錯誤一律阻擋。
PAPER_EXECUTION_SAFE_NO_SELECTION_REASONS = frozenset(
    {
        "no_pending_recommendation",
        "no_pending_recommendation_already_processed",
        "no_pending_recommendation_due_for_current_session",
    }
)
PAPER_EXECUTION_RECOMMENDATION_PATTERNS = frozenset(
    {"*.json", "paper_frozen_*.json"}
)
PAPER_EXECUTION_PENDING_SOURCE_MAX_BYTES = 8 * 1024 * 1024
# Receipts written before the pending-state contract existed are still
# admissible when their complete source/result hashes and a narrowly
# retryable status can be revalidated.  They are adopted in memory only;
# historical files are never rewritten.
PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES = frozenset({"waiting", "failed"})
PAPER_CASH_SETTLEMENT_SEMANTICS = (
    "gross_amount_plus_commission_plus_tax_v1"
)
PAPER_COST_ATTRIBUTION_SEMANTICS = (
    "commission_plus_tax_plus_slippage_attribution_v1"
)


class PaperExecutionProducerError(ValueError):
    """Paper execution source、時間或成本 evidence 不完整。"""


@dataclass(frozen=True)
class PaperExecutionPaths:
    """由排程 caller 明確提供的 input 與隔離 output 路徑。"""

    recommendation_json: Path
    state_db: Path
    market_db: Path
    output_root: Path
    ledger_db: Path | None = None
    clock_manifest: Path | None = None
    controlled_output_root: Path | None = None
    # The Paper policy consumer must receive an explicitly selected, hash-bound
    # official PIT sector sidecar or durable archive manifest.  The scheduler
    # owns selecting the exact path; this producer only validates and consumes
    # it at the frozen recommendation time.
    sector_membership_path: Path | None = None
    sector_membership_file_hash: str | None = None
    queue_selection_metadata: dict[str, object] | None = None


def ensure_paper_ledger_schema(path: Path) -> dict[str, object]:
    """由 EOD append writer 建立並唯讀回讀 Paper ledger schema。"""

    resolved = path.expanduser().resolve()
    repository = PaperTradeLedgerRepository(resolved)
    return repository.schema_readback()


@dataclass(frozen=True)
class _Recommendation:
    path: Path
    file_hash: str
    content_hash: str
    result_id: str
    portfolio_id: str
    profile_id: str | None
    created_at: datetime
    decision_date: date
    candidates: tuple[PortfolioConstructionCandidate, ...]
    raw_count: int
    config_projection: dict[str, object]


@dataclass(frozen=True)
class _QueueReceipt:
    path: Path
    state: str
    source_file_hash: str
    source_result_id: str
    portfolio_id: str
    execution_date: date | None
    recorded_at: datetime
    receipt_content_hash: str | None = None
    source_path: str | None = None
    closes_missing_open_session: bool = False


@dataclass(frozen=True)
class _RecoverableQueueReceiptIssue:
    """只記錄可由後續同來源 processed receipt 結案的窄型歷史問題。"""

    diagnostic: str
    source_file_hash: str
    source_result_id: str
    portfolio_id: str
    recorded_at: datetime


@dataclass(frozen=True)
class _InvalidPendingQueueReceiptIssue:
    """保存無法驗證的待處理 receipt 與可相信的觀測時鐘。"""

    diagnostic: str
    recorded_at: datetime | None
    receipt_hash_verified: bool


def _effective_queue_receipts(
    receipts: Sequence[_QueueReceipt],
    *,
    observed_at: datetime,
) -> tuple[dict[tuple[str, date, str], _QueueReceipt], tuple[str, ...]]:
    """依觀測時點解析已驗證的 append-only receipt。

    終態只結束其 portfolio／session／frozen-source identity。歷史 pending
    receipt 仍保留為不可變稽核資料，但不能重新打開已到達可信終態的來源。
    ``observed_at`` 之後記錄的 receipt 不會出現在本次讀取。
    """

    visible = sorted(
        (
            receipt
            for receipt in receipts
            if receipt.execution_date is not None
            and receipt.recorded_at <= observed_at
        ),
        key=lambda item: (item.recorded_at, item.path.name),
    )
    effective: dict[tuple[str, date, str], _QueueReceipt] = {}
    conflicts: list[str] = []
    for receipt in visible:
        execution_date = receipt.execution_date
        if execution_date is None:  # 保留型別收窄後的執行期防線
            continue
        key = (receipt.portfolio_id, execution_date, receipt.source_file_hash)
        previous = effective.get(key)
        if previous is None:
            effective[key] = receipt
            continue
        previous_terminal = previous.state in PAPER_EXECUTION_TERMINAL_QUEUE_STATES
        receipt_terminal = receipt.state in PAPER_EXECUTION_TERMINAL_QUEUE_STATES
        if previous_terminal and receipt_terminal and previous.state != receipt.state:
            conflicts.append(
                f"{receipt.portfolio_id}:{execution_date.isoformat()}:"
                f"{receipt.source_file_hash}"
            )
            continue
        if previous_terminal:
            # 較晚新增的 pending retry 不能重新打開已結束的 immutable identity。
            if receipt_terminal and receipt.recorded_at >= previous.recorded_at:
                effective[key] = receipt
            continue
        # 可信終態關閉較早的 pending；多筆 pending 則以最新時間作為目前 retry。
        effective[key] = receipt
    return effective, tuple(dict.fromkeys(conflicts))


@dataclass(frozen=True)
class _Position:
    stock_code: str
    quantity: int
    mark_price: Decimal
    market_value: Decimal


@dataclass(frozen=True)
class _State:
    snapshot_id: str
    portfolio_id: str
    decision_date: date
    source_result_id: str
    cash: Decimal
    total_value: Decimal
    positions: tuple[_Position, ...]
    content_hash: str
    file_hash: str
    ledger_event_ids: tuple[str, ...] = ()
    execution_snapshot_exists: bool = False


@dataclass(frozen=True)
class _Market:
    reference_date: date
    date: date
    prices: Mapping[str, Decimal]
    volumes: Mapping[str, int]
    rows: tuple[dict[str, object], ...]
    columns: tuple[str, ...]
    content_hash: str
    file_hash: str


def run_paper_execution_daily(
    paths: PaperExecutionPaths,
    *,
    now: datetime | None = None,
    calendar: OfficialTradingCalendar | None = None,
    confirm_append: bool = False,
    pre_append_validator: Callable[[Mapping[str, object]], None] | None = None,
) -> dict[str, object]:
    """建立一輪 T+1 next-session-open Paper execution candidate。

    Recommendation 在決策自然日凍結；只有下一個已由官方證據證明的交易日，
    且主機時間已到台北 09:00 session-open cutoff，才讀取當日官方開盤價並
    建立 Paper fill。CLI 不暴露 ``now``；該參數只供隔離測試使用。任何來源
    缺件、未來／逾期 execution session、calendar unknown、價格不一致、成交量
    或現金不足都會寫成具體 blocker，不會以空 fills 或零成本當作成功。
    """

    observed = _aware_datetime(
        now if now is not None else datetime.now(timezone.utc), "now"
    ).astimezone(timezone.utc)
    output_root = _prepare_output_root(
        paths.output_root,
        controlled_root=paths.controlled_output_root,
    )
    base = {
        "schema_version": PAPER_EXECUTION_SCHEMA_VERSION,
        "producer": "data_module.paper_daily_execution_producer",
        "producer_version": PAPER_EXECUTION_PRODUCER_VERSION,
        "producer_code_sha256": _producer_code_hash(),
        "observed_at": observed.isoformat(),
        "decision_timezone": "Asia/Taipei",
        "portfolio_id": PAPER_PORTFOLIO_ID,
        "execution_contract": "t_plus_one_next_official_session_open",
        "snapshot_semantics": "preopen_t_minus_one_mark_to_market",
        "recommendation_freeze_semantics": "decision_natural_day_before_execution_session",
        "market_event_semantics": (
            "official_daily_prices_open_at_session_open_replayed_after_session_close"
        ),
        "cash_settlement_semantics": PAPER_CASH_SETTLEMENT_SEMANTICS,
        "cost_attribution_semantics": PAPER_COST_ATTRIBUTION_SEMANTICS,
        "execution_replay_mode": "delayed_eod_replay",
        "execution_event_time_basis": "official_session_open_schedule",
        "execution_event_time_proven": False,
        "candidate_only": True,
        "formal_ready": False,
        "formal_consumer_compatible": False,
        "formal_credit": False,
        "research_only": True,
        "broker_order_allowed": False,
        "auto_rebalance_allowed": False,
        "writes_formal_controlled_paths": False,
        "writes_market_database": False,
        "historical_backfill_claimed": False,
        "late_replay_policy": "no_historical_backfill_pending_session_missed",
        "training_started": False,
        "broker_execution": False,
        "retryable": False,
        "append_requested": bool(confirm_append),
    }
    if paths.queue_selection_metadata is not None:
        base["queue_selection"] = dict(paths.queue_selection_metadata)
    try:
        recommendation = _load_selected_recommendation(
            paths.recommendation_json,
            observed=observed,
            queue_selection_metadata=paths.queue_selection_metadata,
        )
        base.update(
            {
                "decision_date": recommendation.decision_date.isoformat(),
                "recommendation": {
                    "path": str(recommendation.path),
                    "file_hash": recommendation.file_hash,
                    "content_hash": recommendation.content_hash,
                    "result_id": recommendation.result_id,
                    "portfolio_id": recommendation.portfolio_id,
                    "profile_id": recommendation.profile_id,
                    "created_at": recommendation.created_at.isoformat(),
                    "decision_date": recommendation.decision_date.isoformat(),
                    "raw_row_count": recommendation.raw_count,
                    "config": recommendation.config_projection,
                },
            }
        )
        if paths.clock_manifest is not None:
            base["clock"] = _load_clock_projection(
                paths.clock_manifest,
                decision_date=recommendation.decision_date,
            )

        next_day = _next_day_projection(
            recommendation.decision_date,
            paths.market_db,
            calendar=calendar,
        )
        base["next_proven_trading_day"] = next_day
        base["official_calendar"] = next_day.get("calendar")
        if next_day.get("status") != "ready" or not next_day.get("date"):
            reason = str(next_day.get("reason") or "next_official_trading_day_unproven")
            base["status"] = "blocked"
            base["blockers"] = [reason]
            return _write_candidate(output_root, base)

        execution_date = _strict_date(
            next_day["date"],
            "next_proven_trading_day.date",
        )
        execution_open_at = datetime.combine(
            execution_date,
            TAIWAN_MARKET_OPEN,
            tzinfo=TAIPEI,
        )
        eod_replay_available_at = datetime.combine(
            execution_date,
            TAIWAN_EOD_REPLAY_AVAILABLE_AT,
            tzinfo=TAIPEI,
        )
        observed_taipei = observed.astimezone(TAIPEI)
        base.update(
            {
                "execution_date": execution_date.isoformat(),
                "execution_cutoff_at": execution_open_at.isoformat(),
                "execution_event_at": execution_open_at.isoformat(),
                "execution_event_timezone": "Asia/Taipei",
                "observed_taipei_at": observed_taipei.isoformat(),
                "execution_source_available_after": eod_replay_available_at.isoformat(),
                "execution_source_availability_policy": (
                    "conservative_session_close_plus_90m_delayed_eod_replay"
                ),
            }
        )
        if recommendation.created_at > execution_open_at:
            raise PaperExecutionProducerError(
                "recommendation was frozen after next session open"
            )
        if observed < execution_open_at:
            base["status"] = "waiting_for_execution_session"
            base["retryable"] = True
            base["blockers"] = [
                "paper_execution_waiting_for_next_session_open:"
                + execution_open_at.isoformat(),
            ]
            return _write_candidate(output_root, base)
        if observed < eod_replay_available_at:
            base["status"] = "waiting_for_execution_source"
            base["retryable"] = True
            base["blockers"] = [
                "paper_execution_waiting_for_delayed_eod_source:"
                + eod_replay_available_at.isoformat(),
            ]
            return _write_candidate(output_root, base)
        if observed_taipei.date() > execution_date:
            raise PaperExecutionProducerError(
                "paper execution session was missed; historical backfill is disabled"
            )

        # 早盤 snapshot 代表 execution session 開始前的 T-1 狀態；排程若先跑
        # preopen valuation，再於收盤後重播執行，必須重用這個 snapshot，而不是
        # 把排程順序誤判成永久 blocker。snapshot 仍全程唯讀，真正的 transition
        # 只會由明確 append 的 ledger 保存。
        state = _load_prior_state(
            paths.state_db,
            execution_date=execution_date,
            ledger_db=paths.ledger_db,
            allow_existing_execution_snapshot=True,
        )
        target = _build_target(
            recommendation,
            capital_amount=state.total_value,
        )
        # A delayed EOD retry must ignore only the immutable rows produced by
        # this exact recommendation.  Same-day rows from another intent are
        # real cash/position evidence and must be projected before the policy
        # batch so a second candidate cannot borrow yesterday's cash or sector.
        same_day_replay_ids = _expected_execution_fill_ids(
            state=state,
            target=target,
            execution_date=execution_date,
            recommendation_hash=recommendation.content_hash,
        )
        state = _apply_same_day_paper_fills(
            state,
            ledger_db=paths.ledger_db,
            execution_date=execution_date,
            exclude_fill_ids=frozenset(same_day_replay_ids),
        )
        symbols = tuple(
            sorted(
                {
                    candidate.stock_code for candidate in recommendation.candidates
                }
                | {position.stock_code for position in state.positions}
            )
        )
        reference_prices = {
            candidate.stock_code: candidate.reference_price
            for candidate in recommendation.candidates
        }
        market_reference = _reference_day_projection(
            recommendation.decision_date,
            paths.market_db,
            calendar=calendar,
        )
        base["market_reference_session"] = market_reference
        if market_reference.get("status") != "ready" or not market_reference.get("date"):
            reason = str(
                market_reference.get("reason")
                or "recommendation_market_reference_not_proven"
            )
            base["status"] = "blocked"
            base["blockers"] = [reason]
            return _write_candidate(output_root, base)
        reference_date = _strict_date(
            market_reference["date"],
            "market_reference_session.date",
        )
        base["market_reference_date"] = reference_date.isoformat()
        market = _load_market(
            paths.market_db,
            reference_date=reference_date,
            execution_date=execution_date,
            symbols=symbols,
            reference_prices=reference_prices,
        )
        policy = PaperPortfolioPolicyConfig()
        (
            policy_target,
            policy_projection,
            policy_context,
            policy_batch,
        ) = _evaluate_policy_batch(
            paths=paths,
            state=state,
            target=target,
            prices=market.prices,
            recommendation=recommendation,
            execution_date=execution_date,
            calendar=calendar,
            policy=policy,
        )
        fills, projection = _build_fills(
            state=state,
            target=policy_target,
            prices=market.prices,
            volumes=market.volumes,
            execution_date=execution_date,
            policy=policy,
            recommendation_hash=recommendation.content_hash,
        )
        post_policy = _reconcile_policy_after_fills(
            state=state,
            target=policy_target,
            fills=fills,
            projection=projection,
            policy_context=policy_context,
            policy_batch=policy_batch,
            policy=policy,
        )
        fill_records = _fill_candidate_records(fills, projection)
        transition = (
            _build_paper_trade_transition(
                state=state,
                fills=fills,
                prices=market.prices,
                projection=projection,
                execution_date=execution_date,
                recommendation_hash=recommendation.content_hash,
            )
            if fills
            else None
        )
        target_policy = _policy_projection(policy, target, recommendation)
        target_policy.update(
            {
                "adapter": policy_projection,
                "target_quantities_after_policy": dict(
                    sorted(policy_target.items())
                ),
                "post_fill_reconciliation": post_policy,
            }
        )
        base.update(
            {
                "status": "machine_verified_candidate",
                "state_source": {
                    "path": str(paths.state_db.expanduser().resolve()),
                    "mode": "ro/query_only",
                    "snapshot_id": state.snapshot_id,
                    "decision_date": state.decision_date.isoformat(),
                    "source_result_id": state.source_result_id,
                    "cash": str(state.cash),
                    "total_value": str(state.total_value),
                    "content_hash": state.content_hash,
                    "file_hash": state.file_hash,
                    "file_hash_semantics": "main_db_bytes_observation_only",
                    "ledger_event_ids_applied": list(state.ledger_event_ids),
                    "execution_snapshot_exists": state.execution_snapshot_exists,
                    "snapshot_transition_policy": (
                        "preopen_snapshot_reused_append_only_postfill_transition"
                        if state.execution_snapshot_exists
                        else "prior_snapshot_append_only_postfill_transition"
                    ),
                },
                "market_source": {
                    "path": str(paths.market_db.expanduser().resolve()),
                    "table": "daily_prices",
                    "mode": "ro/query_only",
                    "decision_date": recommendation.decision_date.isoformat(),
                    "execution_date": market.date.isoformat(),
                    "execution_price_field": "開盤價",
                    "execution_event_at": execution_open_at.isoformat(),
                    "recommendation_reference_date": market.reference_date.isoformat(),
                    "recommendation_reference_date_basis": (
                        "latest_proven_official_session_on_or_before_decision_date"
                    ),
                    "recommendation_reference_price_field": "收盤價",
                    "liquidity_volume_date": market.reference_date.isoformat(),
                    "liquidity_volume_field": "成交股數",
                    "liquidity_volume_availability": "reference_session_close_before_execution",
                    "execution_data_availability": "delayed_eod_replay_after_session_close",
                    "execution_source_capture_at": None,
                    "execution_source_capture_at_proven": False,
                    "execution_source_time_semantics": (
                        "daily_prices_eod_row_has_no_intraday_capture_timestamp"
                    ),
                    "execution_source_kind": "official_daily_prices_eod",
                    "pretrade_cap_uses_execution_day_volume": False,
                    "execution_event_time_basis": "official_session_open_schedule",
                    "execution_event_time_proven": False,
                    "intraday_open_availability_proven": False,
                    "realtime_execution_allowed": False,
                    "max_participation_bp": PAPER_MAX_PARTICIPATION_BP,
                    "columns": list(market.columns),
                    "row_count": len(market.rows),
                    "content_hash": market.content_hash,
                    "file_hash": market.file_hash,
                    "file_hash_semantics": "main_db_bytes_observation_only",
                    "read_consistency": "sqlite_read_transaction",
                },
                "target_policy": target_policy,
                "fills": fill_records,
                "fill_count": len(fills),
                "post_execution_projection": projection,
                "ledger": {
                    "path": (
                        None
                        if paths.ledger_db is None
                        else str(paths.ledger_db.expanduser().resolve())
                    ),
                    "append_requested": bool(confirm_append),
                    "appended": False,
                    "readback_verified": False,
                    "transition_id": (
                        None if transition is None else transition.transition_id
                    ),
                    "batch_id": (
                        None if transition is None else transition.batch_id
                    ),
                    "transition_contract": (
                        "paper_trade_transition.pre_post_common_price_canonical_bp_v1"
                    ),
                },
            }
        )
        if not fills:
            base["status"] = "no_trade_required_candidate"
            base["blockers"] = ["paper_target_equals_current_state"]
        elif confirm_append:
            if paths.ledger_db is None:
                raise PaperExecutionProducerError(
                    "paper ledger path is required for explicit append"
                )
            if transition is None:  # pragma: no cover - guarded by non-empty fills
                raise PaperExecutionProducerError("paper transition is missing")
            if pre_append_validator is not None:
                # 寫入帳本前先完成呼叫端必備綁定預檢，避免事件來源缺漏卻已寫入帳本。
                pre_append_validator(base)
            idempotent_replay = _append_and_read_back(
                paths.ledger_db,
                fills,
                transition=transition,
            )
            ledger = base["ledger"]
            if not isinstance(ledger, dict):  # pragma: no cover - local construction
                raise PaperExecutionProducerError("ledger projection is invalid")
            ledger.update(
                {
                    "appended": True,
                    "readback_verified": True,
                    "idempotent_replay": idempotent_replay,
                    "fill_ids": [fill.fill_id for fill in fills],
                    "mode": "append_only_writer_then_ro_readback",
                }
            )
            post_policy["ledger_readback"] = _verify_policy_ledger_readback(
                paths.ledger_db,
                policy_context=policy_context,
                policy=policy,
            )
            post_policy["execution_readback_verified"] = True
        return _write_candidate(output_root, base)
    except PaperExecutionProducerError as error:
        retryable = _is_retryable_source_error(error)
        base.update(
            {
                "status": "blocked",
                "blockers": [str(error)],
                "retryable": retryable,
                "formal_ready": False,
            }
        )
        return _write_candidate(output_root, base)
    except (OSError, sqlite3.Error, InvalidOperation, ValueError) as error:
        base.update(
            {
                "status": "blocked",
                "blockers": [f"paper_execution_source_rejected:{type(error).__name__}:{error}"],
                "formal_ready": False,
            }
        )
        return _write_candidate(output_root, base)


def run_paper_execution_daily_from_queue(
    paths: PaperExecutionPaths,
    *,
    recommendation_root: Path,
    receipt_root: Path | None = None,
    now: datetime | None = None,
    calendar: OfficialTradingCalendar | None = None,
    confirm_append: bool = False,
    persist_receipt: bool = True,
    recommendation_pattern: str = "*.json",
    sector_source_resolver: Callable[[Mapping[str, str]], tuple[Path | None, str | None]] | None = None,
    pre_append_validator: Callable[[Mapping[str, object]], None] | None = None,
) -> dict[str, object]:
    """由持久 recommendation queue 選取一筆待執行決策並可保存 receipt。

    Queue 只消費已存在且已凍結的 recommendation；它依官方下一 session
    是否落在當前台北自然日選取 due item。成功、等待或失敗都可寫入獨立
    operational receipt，避免排程依賴人工每日改環境變數。receipt 不會改寫
    recommendation、snapshot、market DB 或 Formal DB。
    """

    observed = _aware_datetime(
        now if now is not None else datetime.now(timezone.utc), "now"
    ).astimezone(timezone.utc)
    if recommendation_pattern not in PAPER_EXECUTION_RECOMMENDATION_PATTERNS:
        raise PaperExecutionProducerError(
            "recommendation source pattern is not supported"
        )
    resolved_historical_receipt_diagnostics: list[dict[str, str]] = []
    pending_source_fallbacks: list[dict[str, str]] = []
    selected_source_identities: list[dict[str, str]] = []
    selected, reason = resolve_pending_recommendation(
        recommendation_root,
        observed=observed,
        market_db=paths.market_db,
        calendar=calendar,
        receipt_root=receipt_root,
        recommendation_pattern=recommendation_pattern,
        _resolved_historical_receipt_diagnostics=(
            resolved_historical_receipt_diagnostics
        ),
        _legacy_pending_source_fallbacks=pending_source_fallbacks,
        _selected_source_identities=selected_source_identities,
    )
    if selected is None:
        result = _write_queue_status(
            paths.output_root,
            recommendation_root=recommendation_root,
            observed=observed,
            reason=reason,
            append_requested=confirm_append,
            controlled_root=paths.controlled_output_root,
            recommendation_pattern=recommendation_pattern,
            resolved_historical_receipt_diagnostics=(
                resolved_historical_receipt_diagnostics
            ),
            pending_source_fallbacks=pending_source_fallbacks,
        )
    else:
        if len(selected_source_identities) != 1:
            result = _write_queue_status(
                paths.output_root,
                recommendation_root=recommendation_root,
                observed=observed,
                reason="selected_source_identity_missing",
                append_requested=confirm_append,
                controlled_root=paths.controlled_output_root,
                recommendation_pattern=recommendation_pattern,
                resolved_historical_receipt_diagnostics=(
                    resolved_historical_receipt_diagnostics
                ),
                pending_source_fallbacks=pending_source_fallbacks,
            )
            if receipt_root is not None and persist_receipt:
                result = persist_operational_receipt(
                    result,
                    receipt_root,
                    observed=observed,
                )
            return result
        queue_selection_metadata: dict[str, object] = {
            "policy": "fixed_recommendation_filename_pattern.v1",
            "recommendation_pattern": recommendation_pattern,
            "scope": (
                "paper_frozen_recommendation_exports_only"
                if recommendation_pattern == "paper_frozen_*.json"
                else "all_top_level_json_recommendations"
            ),
            "legacy_pending_source_fallback_policy": (
                "exact_active_pending_identity_only"
            ),
            "selected_source_identity": dict(selected_source_identities[0]),
        }
        if pending_source_fallbacks:
            queue_selection_metadata["legacy_pending_source_fallbacks"] = [
                dict(item) for item in pending_source_fallbacks
            ]
        if resolved_historical_receipt_diagnostics:
            queue_selection_metadata["resolved_historical_receipts"] = [
                dict(item) for item in resolved_historical_receipt_diagnostics
            ]
        sector_path, sector_hash = paths.sector_membership_path, paths.sector_membership_file_hash
        if sector_source_resolver is not None:
            # 以已驗證的凍結來源身份選 archive；producer 仍會重驗來源／hash／時序。
            sector_path, sector_hash = sector_source_resolver(selected_source_identities[0])
        selected_paths = PaperExecutionPaths(
            recommendation_json=selected,
            state_db=paths.state_db,
            market_db=paths.market_db,
            output_root=paths.output_root,
            ledger_db=paths.ledger_db,
            clock_manifest=paths.clock_manifest,
            controlled_output_root=paths.controlled_output_root,
            sector_membership_path=sector_path,
            sector_membership_file_hash=sector_hash,
            queue_selection_metadata=queue_selection_metadata,
        )
        result = run_paper_execution_daily(
            selected_paths,
            now=observed,
            calendar=calendar,
            confirm_append=confirm_append,
            pre_append_validator=pre_append_validator,
        )
    if receipt_root is not None and persist_receipt:
        result = persist_operational_receipt(
            result,
            receipt_root,
            observed=observed,
        )
    return result


def resolve_pending_recommendation(
    recommendation_root: Path,
    *,
    observed: datetime | None = None,
    market_db: Path | None = None,
    calendar: OfficialTradingCalendar | None = None,
    receipt_root: Path | None = None,
    recommendation_pattern: str = "*.json",
    _resolved_historical_receipt_diagnostics: list[dict[str, str]] | None = None,
    _legacy_pending_source_fallbacks: list[dict[str, str]] | None = None,
    _selected_source_identities: list[dict[str, str]] | None = None,
) -> tuple[Path | None, str]:
    """選取尚未處理、且下一官方 session 已到期的 frozen recommendation。

    同一個 Paper portfolio／execution session 只允許一個 frozen source。
    同 session 的較舊候選會留下 ``superseded`` receipt，避免 processed hash
    排除最新候選後，下一次重跑又切換到較舊策略。
    """

    if recommendation_pattern not in PAPER_EXECUTION_RECOMMENDATION_PATTERNS:
        raise PaperExecutionProducerError(
            "recommendation source pattern is not supported"
        )

    observed_at = _aware_datetime(
        observed if observed is not None else datetime.now(timezone.utc), "observed"
    ).astimezone(timezone.utc)
    resolved_root = recommendation_root.expanduser().resolve()
    if not resolved_root.exists():
        return None, "recommendation_root_missing"
    if not resolved_root.is_dir():
        return None, "recommendation_root_not_directory"
    (
        queue_receipts,
        receipt_issues,
        recoverable_receipt_issues,
        invalid_pending_receipt_issues,
    ) = _load_queue_receipts_with_historical_issues(receipt_root)
    effective_invalid_pending_issues = tuple(
        issue
        for issue in invalid_pending_receipt_issues
        if (
            not issue.receipt_hash_verified
            or issue.recorded_at is None
            or issue.recorded_at <= observed_at
        )
    )
    if effective_invalid_pending_issues:
        return None, _queue_diagnostic_reason(
            "pending_execution_receipt_invalid",
            tuple(issue.diagnostic for issue in effective_invalid_pending_issues),
        )
    effective_receipts, receipt_conflicts = _effective_queue_receipts(
        queue_receipts,
        observed_at=observed_at,
    )
    if receipt_conflicts:
        return None, "queue_terminal_state_conflict:" + ",".join(receipt_conflicts)
    terminal_receipts = {
        key: receipt
        for key, receipt in effective_receipts.items()
        if receipt.state in PAPER_EXECUTION_TERMINAL_QUEUE_STATES
    }
    if _resolved_historical_receipt_diagnostics is not None:
        for receipt in terminal_receipts.values():
            if receipt.state == "rejected":
                _resolved_historical_receipt_diagnostics.append({
                    "receipt_path": str(receipt.path),
                    "receipt_content_sha256": str(receipt.receipt_content_hash),
                    "status": "rejected_nonretryable_policy",
                    "proof": "原source、candidate及receipt雜湊已驗證；拒絕終態不授成交或formal credit",
                })
    processed_receipts = tuple(
        receipt
        for receipt in effective_receipts.values()
        if receipt.state == "processed"
    )
    resolved_issue_proofs: dict[str, dict[str, str]] = {}
    for issue in recoverable_receipt_issues:
        matching_processed = tuple(
            receipt
            for receipt in processed_receipts
            if (
                receipt.portfolio_id == issue.portfolio_id
                and receipt.source_result_id == issue.source_result_id
                and receipt.source_file_hash == issue.source_file_hash
                and receipt.recorded_at > issue.recorded_at
                and receipt.recorded_at <= observed_at
            )
        )
        if not matching_processed:
            continue
        processed_terminal = min(
            matching_processed,
            key=lambda receipt: receipt.recorded_at,
        )
        execution_date = processed_terminal.execution_date
        if execution_date is None:
            continue
        resolved_issue_proofs[issue.diagnostic] = {
            "issue": issue.diagnostic,
            "issue_recorded_at": issue.recorded_at.isoformat(),
            "portfolio_id": issue.portfolio_id,
            "source_result_id": issue.source_result_id,
            "source_file_hash": issue.source_file_hash,
            "resolved_by_processed_receipt": str(
                processed_terminal.path.expanduser().resolve()
            ),
            "processed_recorded_at": processed_terminal.recorded_at.isoformat(),
            "processed_execution_date": execution_date.isoformat(),
            "processed_receipt_content_sha256": (
                processed_terminal.receipt_content_hash
                if processed_terminal.receipt_content_hash is not None
                else ""
            ),
            "proof": (
                "較晚的已驗證 processed receipt 具有相同 portfolio、result id 與 source hash；"
                "適用的來源、candidate 與 ledger readback 檢查均已通過"
            ),
        }
    if _resolved_historical_receipt_diagnostics is not None:
        _resolved_historical_receipt_diagnostics.extend(
            resolved_issue_proofs.values()
        )
    receipt_issues = tuple(
        issue
        for issue in receipt_issues
        if issue not in resolved_issue_proofs
    )
    terminal_source_identities = {
        (receipt.portfolio_id, receipt.source_file_hash)
        for receipt in terminal_receipts.values()
    }
    closed_missing_open_sessions = {
        (receipt.portfolio_id, receipt.execution_date)
        for receipt in terminal_receipts.values()
        if receipt.closes_missing_open_session
    }
    processed_by_execution: dict[tuple[str, date], _QueueReceipt] = {}
    processed_hashes_by_execution: dict[tuple[str, date], set[str]] = {}
    for receipt in effective_receipts.values():
        if receipt.state != "processed" or receipt.execution_date is None:
            continue
        execution_key = (receipt.portfolio_id, receipt.execution_date)
        processed_hashes_by_execution.setdefault(execution_key, set()).add(
            receipt.source_file_hash
        )
        processed_by_execution[execution_key] = receipt
    conflicting_processed = [
        execution_key
        for execution_key, hashes in processed_hashes_by_execution.items()
        if len(hashes) > 1
    ]
    if conflicting_processed:
        conflicts = ",".join(
            f"{portfolio_id}:{execution_date.isoformat()}"
            for portfolio_id, execution_date in sorted(conflicting_processed)
        )
        return None, "processed_execution_source_conflict:" + conflicts
    pending_by_execution: dict[tuple[str, date], list[_QueueReceipt]] = {}
    for receipt in effective_receipts.values():
        if (
            receipt.state in PAPER_EXECUTION_PENDING_QUEUE_STATES
            and receipt.execution_date is not None
        ):
            pending_by_execution.setdefault(
                (receipt.portfolio_id, receipt.execution_date),
                [],
            ).append(receipt)
    stale_pending = [
        receipt
        for receipt in effective_receipts.values()
        if (
            receipt.state in PAPER_EXECUTION_PENDING_QUEUE_STATES
            and receipt.execution_date is not None
            and receipt.execution_date < observed_at.astimezone(TAIPEI).date()
        )
    ]
    if stale_pending:
        stale_dates = sorted(
            {receipt.execution_date for receipt in stale_pending if receipt.execution_date}
        )
        return None, (
            "pending_execution_session_missed:"
            + ",".join(item.isoformat() for item in stale_dates)
        )
    observed_taipei_date = observed_at.astimezone(TAIPEI).date()
    candidates: list[_Recommendation] = []
    invalid_sources: list[str] = []
    scoped_paths = set(resolved_root.glob(recommendation_pattern))
    source_paths = set(scoped_paths)
    prevalidated_pending_sources: dict[Path, _Recommendation] = {}
    if recommendation_pattern != "*.json":
        for execution_key, pending_receipts in pending_by_execution.items():
            if execution_key[1] < observed_taipei_date:
                continue
            for pending_receipt in pending_receipts:
                fallback, proof, error_reason = _load_exact_pending_source_fallback(
                    resolved_root,
                    pending_receipt,
                    observed_at=observed_at,
                    market_db=market_db,
                    calendar=calendar,
                    scoped_paths=scoped_paths,
                )
                if error_reason is not None:
                    return None, error_reason
                if fallback is None:
                    return None, (
                        "pending_execution_source_missing:"
                        + execution_key[1].isoformat()
                    )
                source_paths.add(fallback.path)
                prevalidated_pending_sources[fallback.path] = fallback
                if proof is not None and _legacy_pending_source_fallbacks is not None:
                    _legacy_pending_source_fallbacks.append(proof)
    for path in sorted(source_paths, key=lambda item: str(item)):
        recommendation = prevalidated_pending_sources.get(path)
        if recommendation is None:
            try:
                if recommendation_pattern == "*.json":
                    recommendation = _load_recommendation(
                        path,
                        observed=observed_at,
                    )
                else:
                    source_raw = _read_regular_single_link_file(
                        path,
                        label="scoped_paper_recommendation",
                        max_bytes=PAPER_EXECUTION_PENDING_SOURCE_MAX_BYTES,
                    )
                    recommendation = _load_recommendation(
                        path,
                        observed=observed_at,
                        _raw_bytes=source_raw,
                    )
            except (OSError, PaperExecutionProducerError, ValueError) as error:
                invalid_sources.append(
                    f"{path.name}:{type(error).__name__}:{str(error)[:160]}"
                )
                continue
        if recommendation.decision_date >= observed_taipei_date:
            continue
        # 沒有 market_db 時無法重建 execution session；保留舊有保守行為，
        # 不再選取已在同一 portfolio 結束的 frozen source。
        if market_db is None and (
            recommendation.portfolio_id,
            recommendation.file_hash,
        ) in terminal_source_identities:
            continue
        candidates.append(recommendation)
    if not candidates:
        if invalid_sources:
            return None, _queue_diagnostic_reason(
                "no_pending_recommendation_invalid_source",
                invalid_sources,
            )
        if receipt_issues:
            return None, _queue_diagnostic_reason(
                "no_pending_recommendation_invalid_receipt",
                receipt_issues,
            )
        return None, "no_pending_recommendation"
    candidates.sort(
        key=lambda item: (
            item.decision_date,
            item.created_at.astimezone(timezone.utc),
            item.path.name,
        )
    )
    if market_db is None:
        _record_selected_source_identity(candidates[-1], _selected_source_identities)
        return candidates[-1].path, "latest_prior_frozen_recommendation"

    due_by_execution: dict[tuple[str, date], list[_Recommendation]] = {}
    unknown: list[_Recommendation] = []
    for recommendation in candidates:
        next_day = _next_day_projection(
            recommendation.decision_date,
            market_db,
            calendar=calendar,
        )
        if next_day.get("status") == "ready" and next_day.get("date"):
            next_date = _strict_date(next_day["date"], "next_proven_trading_day.date")
            if next_date == observed_taipei_date:
                receipt_key = (
                    recommendation.portfolio_id,
                    next_date,
                    recommendation.file_hash,
                )
                terminal = terminal_receipts.get(receipt_key)
                if terminal is not None and terminal.state == "superseded":
                    continue
                due_by_execution.setdefault(
                    (recommendation.portfolio_id, next_date),
                    [],
                ).append(recommendation)
            continue
        unknown.append(recommendation)

    if due_by_execution:
        # The fixed Paper producer currently serves one portfolio, but retaining
        # the key makes the queue invariant explicit if another research profile
        # is introduced later.
        selected_due: list[_Recommendation] = []
        pending_retry_selected = False
        for execution_key, group in due_by_execution.items():
            if execution_key in closed_missing_open_sessions:
                continue
            processed = processed_by_execution.get(execution_key)
            if processed is not None:
                for recommendation in group:
                    if recommendation.file_hash == processed.source_file_hash:
                        continue
                    if (
                        recommendation.portfolio_id,
                        execution_key[1],
                        recommendation.file_hash,
                    ) in terminal_receipts:
                        continue
                    _write_superseded_receipt(
                        recommendation,
                        execution_date=execution_key[1],
                        selected_source_file_hash=processed.source_file_hash,
                        receipt_root=receipt_root,
                        observed=observed_at,
                    )
                continue
            pending = pending_by_execution.get(execution_key, [])
            pending_hashes = {item.source_file_hash for item in pending}
            if len(pending_hashes) > 1:
                # Two different frozen sources have both been recorded as
                # pending for one execution session.  Switching between them
                # would make retry non-deterministic, so stop and expose the
                # conflict for reconciliation.
                return None, (
                    "pending_execution_source_conflict:"
                    + execution_key[1].isoformat()
                )
            if pending_hashes:
                pinned_hash = next(iter(pending_hashes))
                pinned = next(
                    (
                        recommendation
                        for recommendation in group
                        if recommendation.file_hash == pinned_hash
                    ),
                    None,
                )
                if pinned is None:
                    return None, (
                        "pending_execution_source_missing:"
                        + execution_key[1].isoformat()
                    )
                # Leave newer recommendations unclassified until this pinned
                # source reaches a terminal receipt.  A later retry therefore
                # cannot silently replace a pending decision with a 05:10
                # recommendation for the same execution session.
                selected_due.append(pinned)
                pending_retry_selected = True
                continue
            eligible_group = [
                recommendation
                for recommendation in group
                if (
                    recommendation.portfolio_id,
                    execution_key[1],
                    recommendation.file_hash,
                )
                not in terminal_receipts
            ]
            if not eligible_group:
                continue
            winner = max(
                eligible_group,
                key=lambda item: (
                    item.decision_date,
                    item.created_at.astimezone(timezone.utc),
                    item.path.name,
                ),
            )
            selected_due.append(winner)
            for recommendation in eligible_group:
                if recommendation.file_hash == winner.file_hash:
                    continue
                _write_superseded_receipt(
                    recommendation,
                    execution_date=execution_key[1],
                    selected_source_file_hash=winner.file_hash,
                    receipt_root=receipt_root,
                    observed=observed_at,
                )
        if selected_due:
            selected_due.sort(
                key=lambda item: (
                    item.decision_date,
                    item.created_at.astimezone(timezone.utc),
                    item.path.name,
                )
            )
            _record_selected_source_identity(
                selected_due[-1], _selected_source_identities
            )
            return selected_due[-1].path, (
                "pending_execution_retry"
                if pending_retry_selected
                else "next_official_session_due"
            )
        if receipt_issues:
            return None, _queue_diagnostic_reason(
                "no_pending_recommendation_already_processed_invalid_receipt",
                receipt_issues,
            )
        return None, "no_pending_recommendation_already_processed"
    if unknown:
        # calendar unknown 時交給正式 producer 留下可稽核 blocker，而不是
        # 靜默跳過所有 frozen input。
        unknown.sort(
            key=lambda item: (
                item.decision_date,
                item.created_at.astimezone(timezone.utc),
                item.path.name,
            )
        )
        _record_selected_source_identity(unknown[-1], _selected_source_identities)
        return unknown[-1].path, "next_official_session_unproven"
    if invalid_sources:
        return None, _queue_diagnostic_reason(
            "no_pending_recommendation_invalid_source",
            invalid_sources,
        )
    return None, "no_pending_recommendation_due_for_current_session"


def _record_selected_source_identity(
    recommendation: _Recommendation,
    output: list[dict[str, str]] | None,
) -> None:
    """保存 resolver 已驗證的來源身分，供 producer 以同一份 bytes 解析。"""

    if output is None:
        return
    output.append(
        {
            "policy": "selected_source_content_identity.v1",
            "recommendation_path": str(recommendation.path.expanduser().resolve()),
            "source_file_hash": recommendation.file_hash,
            "source_content_hash": recommendation.content_hash,
            "source_result_id": recommendation.result_id,
            "portfolio_id": recommendation.portfolio_id,
            "decision_date": recommendation.decision_date.isoformat(),
            "created_at": recommendation.created_at.isoformat(),
        }
    )


def _load_selected_recommendation(
    path: Path,
    *,
    observed: datetime,
    queue_selection_metadata: Mapping[str, object] | None,
) -> _Recommendation:
    """以選取時已固定的 identity 與 bounded bytes 載入 queue source。"""

    if queue_selection_metadata is None:
        return _load_recommendation(path, observed=observed)
    identity_value = queue_selection_metadata.get("selected_source_identity")
    if not isinstance(identity_value, Mapping):
        raise PaperExecutionProducerError("selected source identity proof is missing")
    expected_path = identity_value.get("recommendation_path")
    if not isinstance(expected_path, str) or not expected_path.strip():
        raise PaperExecutionProducerError("selected source identity path is invalid")
    resolved_path = path.expanduser().resolve(strict=False)
    if Path(expected_path).expanduser().resolve(strict=False) != resolved_path:
        raise PaperExecutionProducerError("selected source identity path changed")
    try:
        source_raw = _read_regular_single_link_file(
            resolved_path,
            label="selected_paper_recommendation",
            max_bytes=PAPER_EXECUTION_PENDING_SOURCE_MAX_BYTES,
        )
    except (CaptureValidationError, OSError, RuntimeError) as error:
        raise PaperExecutionProducerError(
            f"selected source identity bytes are unavailable:{type(error).__name__}"
        ) from error
    recommendation = _load_recommendation(
        resolved_path,
        observed=observed,
        _raw_bytes=source_raw,
    )
    expected_values = {
        "source_file_hash": recommendation.file_hash,
        "source_content_hash": recommendation.content_hash,
        "source_result_id": recommendation.result_id,
        "portfolio_id": recommendation.portfolio_id,
        "decision_date": recommendation.decision_date.isoformat(),
        "created_at": recommendation.created_at.isoformat(),
    }
    if any(identity_value.get(key) != value for key, value in expected_values.items()):
        raise PaperExecutionProducerError("selected source identity changed after selection")
    return recommendation


def _load_exact_pending_source_fallback(
    recommendation_root: Path,
    pending_receipt: _QueueReceipt,
    *,
    observed_at: datetime,
    market_db: Path | None,
    calendar: OfficialTradingCalendar | None,
    scoped_paths: set[Path],
) -> tuple[_Recommendation | None, dict[str, str] | None, str | None]:
    """驗證 pending receipt 固定來源，必要時找回唯一範圍外來源。"""

    execution_date = pending_receipt.execution_date
    result_id = pending_receipt.source_result_id
    if execution_date is None or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,159}", result_id) is None:
        return None, None, "pending_execution_source_identity_mismatch:unknown"

    pinned_source_path = pending_receipt.source_path
    if not isinstance(pinned_source_path, str) or not pinned_source_path.strip():
        return (
            None,
            None,
            "pending_execution_source_identity_mismatch:source_path_missing",
        )
    try:
        pinned_path = Path(pinned_source_path).expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return (
            None,
            None,
            "pending_execution_source_identity_mismatch:source_path_invalid",
        )
    if pinned_path.parent != recommendation_root.resolve():
        return (
            None,
            None,
            "pending_execution_source_identity_mismatch:source_outside_root",
        )

    matches: list[_Recommendation] = []
    invalid_identity_match = False
    pinned_path_seen = False
    for path in sorted(recommendation_root.glob("*.json"), key=lambda item: str(item)):
        is_pinned_path = path.resolve(strict=False) == pinned_path
        pinned_path_seen = pinned_path_seen or is_pinned_path
        try:
            raw = _read_regular_single_link_file(
                path,
                label="pending_recommendation_source",
                max_bytes=PAPER_EXECUTION_PENDING_SOURCE_MAX_BYTES,
            )
        except (CaptureValidationError, OSError, RuntimeError):
            if is_pinned_path:
                invalid_identity_match = True
            continue
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            if is_pinned_path:
                invalid_identity_match = True
            continue
        if not isinstance(payload, Mapping):
            if is_pinned_path:
                invalid_identity_match = True
            continue
        if payload.get("result_id") != result_id:
            if is_pinned_path:
                invalid_identity_match = True
            continue
        try:
            recommendation = _load_recommendation(
                path,
                observed=observed_at,
                _raw_bytes=raw,
            )
        except (OSError, UnicodeError, PaperExecutionProducerError, ValueError):
            invalid_identity_match = True
            continue
        if (
            recommendation.result_id != result_id
            or recommendation.portfolio_id != pending_receipt.portfolio_id
            or recommendation.file_hash != pending_receipt.source_file_hash
            or recommendation.created_at > pending_receipt.recorded_at
            or recommendation.decision_date >= execution_date
        ):
            invalid_identity_match = True
            continue
        if not is_pinned_path:
            # 一份 receipt 不可由同一 frozen source 的其他路徑副本代替。
            matches.append(recommendation)
            continue
        if market_db is None:
            invalid_identity_match = True
            continue
        next_session = _next_day_projection(
            recommendation.decision_date,
            market_db,
            calendar=calendar,
        )
        if (
            next_session.get("status") != "ready"
            or next_session.get("date") != execution_date.isoformat()
        ):
            invalid_identity_match = True
            continue
        matches.append(recommendation)

    if invalid_identity_match:
        return (
            None,
            None,
            "pending_execution_source_identity_mismatch:"
            + execution_date.isoformat(),
        )
    if len(matches) > 1:
        return (
            None,
            None,
            "pending_execution_source_duplicate:" + execution_date.isoformat(),
        )
    if not pinned_path_seen:
        return (
            None,
            None,
            "pending_execution_source_identity_mismatch:source_path_missing",
        )
    if not matches:
        return None, None, None

    recommendation = matches[0]
    legacy_fallback = recommendation.path.resolve() not in scoped_paths
    if not legacy_fallback:
        return recommendation, None, None
    proof = {
        "resolution": "exact_active_pending_source_fallback.v1",
        "recommendation_path": str(recommendation.path.expanduser().resolve()),
        "source_result_id": recommendation.result_id,
        "source_file_hash": recommendation.file_hash,
        "portfolio_id": recommendation.portfolio_id,
        "decision_date": recommendation.decision_date.isoformat(),
        "execution_date": execution_date.isoformat(),
        "source_created_at": recommendation.created_at.isoformat(),
        "pending_receipt_path": str(pending_receipt.path.expanduser().resolve()),
        "pending_recorded_at": pending_receipt.recorded_at.isoformat(),
        "observed_at": observed_at.isoformat(),
        "proof": (
            "唯一來源通過 bounded no-follow 讀取、Paper 完整解析、"
            "portfolio/result/hash/時間/下一官方 session 比對"
        ),
    }
    return recommendation, proof, None


def persist_operational_receipt(
    result: Mapping[str, object],
    receipt_root: Path,
    *,
    observed: datetime | None = None,
) -> dict[str, object]:
    """以 immutable 新檔保存 queue attempt／processed／failed receipt。"""

    resolved_root = receipt_root.expanduser().resolve()
    resolved_root.mkdir(parents=True, exist_ok=True)
    observed_value = result.get("observed_at")
    if isinstance(observed_value, str):
        recorded_at = _aware_datetime(observed_value, "result.observed_at").astimezone(
            timezone.utc
        )
    else:
        recorded_at = _aware_datetime(
            observed if observed is not None else datetime.now(timezone.utc),
            "observed",
        ).astimezone(timezone.utc)
    source = result.get("recommendation")
    source_map = source if isinstance(source, Mapping) else {}
    source_file_hash = source_map.get("file_hash")
    source_result_id = source_map.get("result_id")
    state_source = result.get("state_source")
    state_source_map = state_source if isinstance(state_source, Mapping) else {}
    portfolio_id = source_map.get("portfolio_id") or state_source_map.get(
        "portfolio_id",
        PAPER_PORTFOLIO_ID,
    )
    candidate_hash = result.get("content_sha256")
    status = str(result.get("status") or "unknown")
    queue_state = _operational_queue_state(result)
    receipt_body: dict[str, object] = {
        "schema_version": PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": recorded_at.isoformat(),
        "status": status,
        "queue_state": queue_state,
        "portfolio_id": str(portfolio_id),
        "source_file_hash": None if source_file_hash is None else str(source_file_hash),
        "source_result_id": None if source_result_id is None else str(source_result_id),
        "decision_date": result.get("decision_date"),
        "execution_date": result.get("execution_date"),
        "candidate_content_sha256": (
            None if candidate_hash is None else str(candidate_hash)
        ),
        "candidate_file_hash": result.get("candidate_file_hash"),
        "candidate_path": result.get("candidate_path"),
        "append_requested": result.get("append_requested") is True,
        "ledger": result.get("ledger"),
        "result": dict(result),
    }
    receipt_body["content_sha256"] = _payload_hash(receipt_body)
    source_token = (
        str(source_file_hash).replace("sha256:", "")[:16]
        if source_file_hash is not None
        else "none"
    )
    date_token = str(result.get("execution_date") or recorded_at.date().isoformat())
    timestamp_token = recorded_at.strftime("%Y%m%dT%H%M%S%fZ")
    stem = f"paper_execution_{date_token}_{source_token}_{timestamp_token}"
    receipt_path = _write_receipt_payload(resolved_root, receipt_body, stem=stem)
    receipt_file_hash = _file_sha256(receipt_path)
    return {
        **dict(result),
        "operational_receipt": {
            "path": str(receipt_path),
            "file_hash": receipt_file_hash,
            "content_hash": str(receipt_body["content_sha256"]),
            "queue_state": queue_state,
        },
    }


def _write_superseded_receipt(
    recommendation: _Recommendation,
    *,
    execution_date: date,
    selected_source_file_hash: str,
    receipt_root: Path | None,
    observed: datetime,
) -> None:
    """保存同一 execution session 被較新 frozen source 取代的明確紀錄。"""

    if receipt_root is None:
        return
    resolved_root = receipt_root.expanduser().resolve()
    resolved_root.mkdir(parents=True, exist_ok=True)
    body: dict[str, object] = {
        "schema_version": PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": observed.astimezone(timezone.utc).isoformat(),
        "status": "superseded",
        "queue_state": "superseded",
        "portfolio_id": recommendation.portfolio_id,
        "source_file_hash": recommendation.file_hash,
        "source_result_id": recommendation.result_id,
        "decision_date": recommendation.decision_date.isoformat(),
        "execution_date": execution_date.isoformat(),
        "candidate_content_sha256": None,
        "candidate_file_hash": None,
        "candidate_path": None,
        "append_requested": False,
        "ledger": None,
        "superseded_by_source_file_hash": selected_source_file_hash,
        "reason": "same_portfolio_execution_session_latest_frozen_recommendation",
        "result": {
            "status": "superseded",
            "recommendation": {
                "path": str(recommendation.path),
                "file_hash": recommendation.file_hash,
                "content_hash": recommendation.content_hash,
                "result_id": recommendation.result_id,
                "portfolio_id": recommendation.portfolio_id,
                "created_at": recommendation.created_at.isoformat(),
                "decision_date": recommendation.decision_date.isoformat(),
            },
            "decision_date": recommendation.decision_date.isoformat(),
            "execution_date": execution_date.isoformat(),
        },
    }
    body["content_sha256"] = _payload_hash(body)
    source_token = recommendation.file_hash.replace("sha256:", "")[:16]
    stem = (
        f"paper_execution_superseded_{execution_date.isoformat()}_"
        f"{source_token}_{observed.astimezone(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}"
    )
    _write_receipt_payload(resolved_root, body, stem=stem)


def _write_receipt_payload(
    receipt_root: Path,
    body: Mapping[str, object],
    *,
    stem: str,
) -> Path:
    encoded = (_canonical_json(dict(body)) + "\n").encode("utf-8")
    for suffix in range(1000):
        suffix_text = "" if suffix == 0 else f"_{suffix}"
        receipt_path = receipt_root / f"{stem}{suffix_text}.json"
        try:
            with receipt_path.open("xb") as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            return receipt_path
        except FileExistsError:
            continue
    raise PaperExecutionProducerError("paper operational receipt filename exhausted")


def _write_queue_status(
    output_root: Path,
    *,
    recommendation_root: Path,
    observed: datetime,
    reason: str,
    append_requested: bool,
    controlled_root: Path | None = None,
    recommendation_pattern: str = "*.json",
    resolved_historical_receipt_diagnostics: Sequence[Mapping[str, str]] = (),
    pending_source_fallbacks: Sequence[Mapping[str, str]] = (),
) -> dict[str, object]:
    resolved_output = _prepare_output_root(
        output_root,
        controlled_root=controlled_root,
    )
    status = (
        "skipped_no_pending_recommendation"
        if reason in PAPER_EXECUTION_SAFE_NO_SELECTION_REASONS
        else "blocked"
    )
    body: dict[str, object] = {
        "schema_version": PAPER_EXECUTION_SCHEMA_VERSION,
        "producer": "data_module.paper_daily_execution_producer",
        "producer_version": PAPER_EXECUTION_PRODUCER_VERSION,
        "producer_code_sha256": _producer_code_hash(),
        "observed_at": observed.isoformat(),
        "decision_timezone": "Asia/Taipei",
        "execution_contract": "t_plus_one_next_official_session_open",
        "snapshot_semantics": "preopen_t_minus_one_mark_to_market",
        "execution_replay_mode": "delayed_eod_replay",
        "execution_event_time_basis": "official_session_open_schedule",
        "execution_event_time_proven": False,
        "candidate_only": True,
        "formal_ready": False,
        "formal_consumer_compatible": False,
        "formal_credit": False,
        "research_only": True,
        "broker_order_allowed": False,
        "auto_rebalance_allowed": False,
        "writes_formal_controlled_paths": False,
        "writes_market_database": False,
        "historical_backfill_claimed": False,
        "late_replay_policy": "no_historical_backfill_pending_session_missed",
        "training_started": False,
        "broker_execution": False,
        "append_requested": bool(append_requested),
        "status": status,
        "blockers": [reason],
        "queue": {
            "recommendation_root": str(recommendation_root.expanduser().resolve()),
            "selection": "next_official_session_due",
            "selection_policy": "fixed_recommendation_filename_pattern.v1",
            "recommendation_pattern": recommendation_pattern,
            "source_scope": (
                "paper_frozen_recommendation_exports_only"
                if recommendation_pattern == "paper_frozen_*.json"
                else "all_top_level_json_recommendations"
            ),
            "reason": reason,
            "source_configured": recommendation_root.exists(),
            "late_replay_policy": "no_historical_backfill_pending_session_missed",
            **(
                {
                    "resolved_historical_receipts": [
                        dict(item)
                        for item in resolved_historical_receipt_diagnostics
                    ]
                }
                if resolved_historical_receipt_diagnostics
                else {}
            ),
            **(
                {
                    "legacy_pending_source_fallbacks": [
                        dict(item) for item in pending_source_fallbacks
                    ]
                }
                if pending_source_fallbacks
                else {}
            ),
        },
    }
    return _write_candidate(resolved_output, body)


def _processed_recommendation_hashes(receipt_root: Path | None) -> set[str]:
    receipts, _ = _load_queue_receipts(receipt_root)
    return {
        receipt.source_file_hash
        for receipt in receipts
        if receipt.state == "processed"
    }


def _load_queue_receipts(
    receipt_root: Path | None,
) -> tuple[tuple[_QueueReceipt, ...], tuple[str, ...]]:
    """回傳已驗證的 queue receipt 與原始診斷，維持既有呼叫契約。"""

    receipts, issues, _recoverable_issues, _invalid_pending_issues = (
        _load_queue_receipts_with_historical_issues(receipt_root)
    )
    return receipts, issues


_LEDGER_READBACK_BATCH_CHUNK_SIZE = 400
_QUEUE_RECEIPT_SCAN_BATCH_SIZE = 200


class _LedgerReadbackSession:
    """單次收據佇列掃描內共用的唯讀帳本連線與批次回讀快取。

    只讀 ``PRAGMA query_only=ON`` 連線並追蹤檔案 stat 指紋與 SQLite
    ``PRAGMA data_version``，掃描期間若任何其他連線寫入帳本（即使在同一毫秒、
    檔案大小不變），快取也會立即失效並重讀最新資料。
    """

    def __init__(self) -> None:
        self._connections: dict[Path, tuple[tuple[object, ...], int, sqlite3.Connection]] = {}
        self._prefetched_rows: dict[Path, dict[str, dict[str, Any] | None]] = {}

    @staticmethod
    def _file_signature(resolved: Path) -> tuple[object, ...] | None:
        try:
            st = resolved.stat()
        except OSError:
            return None
        wal_path = Path(f"{resolved}-wal")
        try:
            wal_st = wal_path.stat()
            wal_sig: tuple[int, int] | None = (wal_st.st_mtime_ns, wal_st.st_size)
        except OSError:
            wal_sig = None
        return (st.st_mtime_ns, st.st_size, st.st_ino, wal_sig)

    def _invalidate(self, resolved: Path) -> None:
        entry = self._connections.pop(resolved, None)
        if entry is not None:
            try:
                entry[2].close()
            except sqlite3.Error:
                pass
        self._prefetched_rows.pop(resolved, None)

    def get_connection(self, resolved: Path) -> sqlite3.Connection | None:
        if not resolved.is_file():
            self._invalidate(resolved)
            return None
        signature = self._file_signature(resolved)
        if signature is None:
            self._invalidate(resolved)
            return None
        cached = self._connections.get(resolved)
        if cached is not None and cached[0] == signature:
            prev_version = cached[1]
            connection = cached[2]
            try:
                curr_version = int(connection.execute("PRAGMA data_version").fetchone()[0])
            except sqlite3.Error:
                self._invalidate(resolved)
            else:
                if curr_version != prev_version:
                    self._connections[resolved] = (signature, curr_version, connection)
                    self._prefetched_rows[resolved] = {}
                return connection
        self._invalidate(resolved)
        uri = f"file:{resolved.as_posix()}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        data_version = int(connection.execute("PRAGMA data_version").fetchone()[0])
        self._connections[resolved] = (signature, data_version, connection)
        self._prefetched_rows[resolved] = {}
        return connection

    def prefetch_fill_ids(self, resolved: Path, fill_ids: Sequence[str]) -> None:
        if not fill_ids:
            return
        try:
            connection = self.get_connection(resolved)
        except (OSError, sqlite3.Error):
            return
        if connection is None:
            return
        cache = self._prefetched_rows.setdefault(resolved, {})
        missing = list(dict.fromkeys(fid for fid in fill_ids if fid not in cache))
        if not missing:
            return
        try:
            for offset in range(0, len(missing), _LEDGER_READBACK_BATCH_CHUNK_SIZE):
                chunk = missing[offset : offset + _LEDGER_READBACK_BATCH_CHUNK_SIZE]
                placeholders = ",".join("(?)" for _ in chunk)
                rows = connection.execute(
                    f"WITH requested(fill_id) AS (VALUES {placeholders}) "
                    "SELECT requested.fill_id AS requested_id, ledger.fill_id, ledger.order_id, "
                    "ledger.portfolio_id, ledger.event_date, ledger.source_event_id, ledger.research_only, "
                    "ledger.broker_order_allowed, ledger.auto_rebalance_allowed "
                    "FROM requested JOIN paper_trade_ledger AS ledger "
                    "ON ledger.fill_id = requested.fill_id",
                    tuple(chunk),
                ).fetchall()
                found: dict[str, dict[str, Any] | None] = {}
                for row in rows:
                    fill_id = str(row["requested_id"])
                    # 同一成交鍵有多列時視為無效，保留原回讀的逐鍵唯一性。
                    found[fill_id] = None if fill_id in found else dict(row)
                for fid in chunk:
                    cache[fid] = found.get(fid)
        except (OSError, sqlite3.Error):
            self._invalidate(resolved)

    def fetch_fill_rows(
        self,
        resolved: Path,
        fill_ids: Sequence[str],
    ) -> dict[str, Mapping[str, Any]] | None:
        connection = self.get_connection(resolved)
        if connection is None:
            return None
        cache = self._prefetched_rows.setdefault(resolved, {})
        missing = [fid for fid in fill_ids if fid not in cache]
        if missing:
            self.prefetch_fill_ids(resolved, missing)
            cache = self._prefetched_rows.get(resolved, {})
        rows: dict[str, Mapping[str, Any]] = {}
        for fid in fill_ids:
            row = cache.get(fid)
            if row is not None:
                rows[fid] = row
        return rows

    def close(self) -> None:
        for _, _, connection in self._connections.values():
            try:
                connection.close()
            except sqlite3.Error:
                pass
        self._connections.clear()
        self._prefetched_rows.clear()


def _collect_processed_ledger_fill_ids(
    batch_items: Sequence[tuple[Path, Mapping[object, object]]],
) -> dict[Path, list[str]]:
    """從單批已解析收據收集 processed 狀態需回讀的帳本與 fill_ids。"""
    by_ledger: dict[Path, list[str]] = {}
    for _, raw_value in batch_items:
        if raw_value.get("queue_state") != "processed":
            continue
        ledger_value = raw_value.get("ledger")
        if not isinstance(ledger_value, Mapping) or ledger_value.get("appended") is not True:
            continue
        path_value = ledger_value.get("path")
        fill_ids_value = ledger_value.get("fill_ids")
        if not isinstance(path_value, str) or not path_value.strip():
            continue
        if not isinstance(fill_ids_value, list) or not fill_ids_value:
            continue
        fill_ids = [item for item in fill_ids_value if isinstance(item, str) and item]
        if len(fill_ids) != len(fill_ids_value):
            continue
        try:
            resolved = Path(path_value).expanduser().resolve()
        except OSError:
            continue
        by_ledger.setdefault(resolved, []).extend(fill_ids)
    return by_ledger


def _load_queue_receipts_with_historical_issues(
    receipt_root: Path | None,
) -> tuple[
    tuple[_QueueReceipt, ...],
    tuple[str, ...],
    tuple[_RecoverableQueueReceiptIssue, ...],
    tuple[_InvalidPendingQueueReceiptIssue, ...],
]:
    """讀取完整 receipt，並只把可重驗狀態接回 queue。

    ``pending_execution``（以及舊版未完成 append 的
    ``candidate_only_pending_append``）不是 terminal state，但仍是重要的
    queue state：它把 execution session 綁回第一次選中的 recommendation，
    讓 crash／來源晚到的重試不會改用另一份 frozen source。
    """

    if receipt_root is None:
        return (), (), (), ()
    resolved_root = receipt_root.expanduser().resolve()
    if not resolved_root.is_dir():
        return (), (), (), ()
    valid: list[_QueueReceipt] = []
    issues: list[str] = []
    recoverable_issues: list[_RecoverableQueueReceiptIssue] = []
    invalid_pending_issues: list[_InvalidPendingQueueReceiptIssue] = []
    resolved_binding_blocked_prior_names: set[str] = set()
    receipt_paths = sorted(resolved_root.glob("*.json"))
    known_states = (
        PAPER_EXECUTION_TERMINAL_QUEUE_STATES
        | PAPER_EXECUTION_PENDING_QUEUE_STATES
        | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    )
    ledger_session = _LedgerReadbackSession()
    try:
        for batch_start in range(0, len(receipt_paths), _QUEUE_RECEIPT_SCAN_BATCH_SIZE):
            batch_paths = receipt_paths[batch_start : batch_start + _QUEUE_RECEIPT_SCAN_BATCH_SIZE]
            parsed_batch: list[tuple[Path, Mapping[Any, Any]]] = []
            for path in batch_paths:
                try:
                    raw_value = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, UnicodeError, json.JSONDecodeError) as error:
                    diagnostic = f"{path.name}:{type(error).__name__}:{str(error)[:160]}"
                    issues.append(diagnostic)
                    if path.name.startswith("paper_execution_"):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, None, diagnostic)
                        )
                    continue
                if not isinstance(raw_value, Mapping):
                    diagnostic = f"{path.name}:receipt must be a JSON object"
                    issues.append(diagnostic)
                    if path.name.startswith("paper_execution_"):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, None, diagnostic)
                        )
                    continue
                if raw_value.get("queue_state") not in known_states:
                    continue
                parsed_batch.append((path, raw_value))

            for ledger_path, fill_ids in _collect_processed_ledger_fill_ids(parsed_batch).items():
                ledger_session.prefetch_fill_ids(ledger_path, fill_ids)

            for path, raw_value in parsed_batch:
                state = raw_value.get("queue_state")
                validation_error = _validate_queue_receipt(
                    path,
                    raw_value,
                    ledger_session=ledger_session,
                )
                if validation_error is not None:
                    diagnostic = f"{path.name}:{validation_error}"
                    issues.append(diagnostic)
                    recoverable_issue = _recoverable_calendar_receipt_issue(
                        path,
                        raw_value,
                        validation_error=validation_error,
                        diagnostic=diagnostic,
                    )
                    if recoverable_issue is not None:
                        recoverable_issues.append(recoverable_issue)
                    elif state in (
                        PAPER_EXECUTION_PENDING_QUEUE_STATES
                        | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
                    ):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, raw_value, diagnostic)
                        )
                    continue
                source_hash = raw_value.get("source_file_hash")
                source_result_id = raw_value.get("source_result_id")
                portfolio_value = raw_value.get("portfolio_id", PAPER_PORTFOLIO_ID)
                recorded_value = raw_value.get("recorded_at")
                execution_value = raw_value.get("execution_date")
                execution_date = (
                    None
                    if execution_value is None
                    else _strict_date(execution_value, f"{path.name}.execution_date")
                )
                if not isinstance(source_hash, str) or not isinstance(source_result_id, str):
                    if source_hash is None and source_result_id is None:
                        # 上方已驗證 source-less queue diagnostic 的 receipt/candidate；
                        # 它不是待執行來源，不能永久自我衍生新的 queue blocker。
                        continue
                    # _validate_queue_receipt has already rejected this path.  Keep the
                    # guard for type narrowing and future schema additions.
                    issues.append(f"{path.name}:receipt source identity is invalid")
                    continue
                try:
                    recorded_at = _aware_datetime(recorded_value, f"{path.name}.recorded_at")
                except PaperExecutionProducerError as error:
                    issues.append(f"{path.name}:receipt recorded_at is invalid:{error}")
                    continue
                result_value = raw_value.get("result")
                recommendation_value = (
                    result_value.get("recommendation")
                    if isinstance(result_value, Mapping)
                    else None
                )
                source_path = (
                    recommendation_value.get("path")
                    if isinstance(recommendation_value, Mapping)
                    else None
                )
                if not isinstance(source_path, str) or not source_path.strip():
                    diagnostic = f"{path.name}:receipt recommendation path is invalid"
                    issues.append(diagnostic)
                    if state in (
                        PAPER_EXECUTION_PENDING_QUEUE_STATES
                        | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
                    ):
                        invalid_pending_issues.append(
                            _invalid_pending_receipt_issue(path, raw_value, diagnostic)
                        )
                    continue
                if (
                    state == "processed"
                    and isinstance(result_value, Mapping)
                    and result_value.get("status")
                    == PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS
                ):
                    prior_ref = result_value.get("prior_receipt")
                    if isinstance(prior_ref, Mapping) and isinstance(prior_ref.get("name"), str):
                        resolved_binding_blocked_prior_names.add(str(prior_ref["name"]))
                valid.append(
                    _QueueReceipt(
                        path=path,
                        state=(
                            "rejected"
                            if _is_nonretryable_policy_rejection(raw_value)
                            else "pending_execution"
                            if state in PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
                            else str(state)
                        ),
                        source_file_hash=source_hash,
                        source_result_id=source_result_id,
                        portfolio_id=str(portfolio_value),
                        execution_date=execution_date,
                        recorded_at=recorded_at,
                        receipt_content_hash=str(raw_value.get("content_sha256")),
                        source_path=source_path,
                        closes_missing_open_session=(
                            state == "rejected"
                            and isinstance(result_value, Mapping)
                            and result_value.get("status") == "missed_session_no_fill"
                            and result_value.get("source_policy") in {
                                "missing_open_price", "missing_open_price_before_eod_gate",
                            }
                        ),
                    )
                )
    finally:
        ledger_session.close()
    if resolved_binding_blocked_prior_names:
        resolved_diagnostics = {
            f"{name}:pending_blocked_reason_not_retryable"
            for name in resolved_binding_blocked_prior_names
        }
        issues = [item for item in issues if item not in resolved_diagnostics]
        invalid_pending_issues = [
            item
            for item in invalid_pending_issues
            if item.diagnostic not in resolved_diagnostics
        ]
    return tuple(valid), tuple(issues), tuple(recoverable_issues), tuple(
        invalid_pending_issues
    )


def _invalid_pending_receipt_issue(
    path: Path,
    value: Mapping[object, object] | None,
    diagnostic: str,
) -> _InvalidPendingQueueReceiptIssue:
    """僅在 receipt 自身雜湊與時鐘有效時採信其待處理觀測時間。"""

    if value is None:
        return _InvalidPendingQueueReceiptIssue(
            diagnostic=diagnostic,
            recorded_at=None,
            receipt_hash_verified=False,
        )
    declared_hash = value.get("content_sha256")
    if not _is_sha256(declared_hash):
        return _InvalidPendingQueueReceiptIssue(
            diagnostic=diagnostic,
            recorded_at=None,
            receipt_hash_verified=False,
        )
    body = dict(value)
    body.pop("content_sha256", None)
    if _payload_hash(body) != declared_hash:
        return _InvalidPendingQueueReceiptIssue(
            diagnostic=diagnostic,
            recorded_at=None,
            receipt_hash_verified=False,
        )
    try:
        recorded_at = _aware_datetime(value.get("recorded_at"), f"{path.name}.recorded_at")
    except PaperExecutionProducerError:
        recorded_at = None
    return _InvalidPendingQueueReceiptIssue(
        diagnostic=diagnostic,
        recorded_at=recorded_at,
        receipt_hash_verified=True,
    )


def _recoverable_calendar_receipt_issue(
    path: Path,
    value: Mapping[object, object],
    *,
    validation_error: str,
    diagnostic: str,
) -> _RecoverableQueueReceiptIssue | None:
    """僅辨識內容與 frozen source 都可重驗的精確舊 calendar failure。"""

    if validation_error != "execution_date_missing":
        return None
    if value.get("queue_state") != "failed" or value.get("status") != "blocked":
        return None
    if value.get("execution_date") is not None:
        return None
    declared_hash = value.get("content_sha256")
    if not _is_sha256(declared_hash):
        return None
    body = dict(value)
    body.pop("content_sha256", None)
    if _payload_hash(body) != declared_hash:
        return None

    source_file_hash = value.get("source_file_hash")
    source_result_id = value.get("source_result_id")
    portfolio_value = value.get("portfolio_id")
    if not _is_sha256(source_file_hash):
        return None
    if not isinstance(source_result_id, str) or not source_result_id.strip():
        return None
    if not isinstance(portfolio_value, str) or not portfolio_value.strip():
        return None
    try:
        recorded_at = _aware_datetime(value.get("recorded_at"), "receipt.recorded_at")
    except PaperExecutionProducerError:
        return None

    result_value = value.get("result")
    if not isinstance(result_value, Mapping):
        return None
    if result_value.get("status") != "blocked":
        return None
    if result_value.get("execution_date") is not None:
        return None
    blockers = result_value.get("blockers")
    if blockers != [_UNPROVEN_TWSE_CALENDAR_BLOCKER]:
        return None
    recommendation_value = result_value.get("recommendation")
    if not isinstance(recommendation_value, Mapping):
        return None
    if recommendation_value.get("file_hash") != source_file_hash:
        return None
    if recommendation_value.get("result_id") != source_result_id:
        return None
    if recommendation_value.get("portfolio_id") != portfolio_value:
        return None
    if recommendation_value.get("decision_date") != result_value.get("decision_date"):
        return None
    if recommendation_value.get("decision_date") != value.get("decision_date"):
        return None
    content_hash = recommendation_value.get("content_hash")
    source_path = recommendation_value.get("path")
    if not _is_sha256(content_hash):
        return None
    if not isinstance(source_path, str) or not source_path.strip():
        return None
    try:
        source_path_candidate = Path(source_path).expanduser()
        try:
            # 先辨識真正不存在的舊路徑；安全讀取器會將缺檔包成
            # CaptureValidationError，否則精確 pin 的搬遷備援永不會執行。
            source_path_candidate.lstat()
            source_raw = _read_regular_single_link_file(
                source_path_candidate,
                label="historical_queue_recommendation",
                max_bytes=MAX_METADATA_BYTES,
            )
            resolved_source = source_path_candidate.resolve(strict=True)
        except FileNotFoundError:
            relocated = _locate_pinned_relocated_recommendation_source(
                result_id=source_result_id,
                origin_path=source_path_candidate.resolve(),
                expected_file_hash=source_file_hash,
            )
            if relocated is None:
                return None
            resolved_source, source_raw = relocated
        if _sha256_bytes(source_raw) != source_file_hash:
            return None
        source_value = json.loads(source_raw.decode("utf-8"))
        if not isinstance(source_value, Mapping):
            return None
        if _payload_hash(source_value) != content_hash:
            return None
        recommendation = _load_recommendation(
            resolved_source,
            observed=recorded_at,
            _raw_bytes=source_raw,
        )
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        CaptureValidationError,
        PaperExecutionProducerError,
        ValueError,
        RuntimeError,
    ):
        return None
    if recommendation.result_id != source_result_id:
        return None
    if recommendation.portfolio_id != portfolio_value:
        return None
    if recommendation.decision_date.isoformat() != recommendation_value.get(
        "decision_date"
    ):
        return None
    return _RecoverableQueueReceiptIssue(
        diagnostic=diagnostic,
        source_file_hash=source_file_hash,
        source_result_id=source_result_id,
        portfolio_id=portfolio_value,
        recorded_at=recorded_at,
    )


def _is_nonretryable_policy_rejection(value: Mapping[str, object]) -> bool:
    """僅識別已保存的政策時間拒絕；不把來源缺漏或未知失敗當成功。"""
    result = value.get("result")
    if not isinstance(result, Mapping):
        return False
    blockers = result.get("blockers")
    missing_frozen_mapping = (
        blockers == ["paper policy sector mapping missing as-of recommendation freeze:0052,0053"]
        and result.get("late_replay_policy") == "no_historical_backfill_pending_session_missed"
        and result.get("formal_credit") is False
        and result.get("broker_execution") is False
    )
    expired_capture = False
    if missing_frozen_mapping or (
        isinstance(blockers, list)
        and "paper_event_source_capture_missing_durable_manifest" in blockers
        and result.get("late_replay_policy") == "no_historical_backfill_pending_session_missed"
        and result.get("formal_credit") is False
        and result.get("broker_execution") is False
        and all(isinstance(item, str) and (
            item == "paper_event_source_capture_missing_durable_manifest"
            or item.startswith("paper policy adapter blocked:ledger row predates declared history:")
        ) for item in blockers)
    ):
        try:
            execution_day = _strict_date(value.get("execution_date"), "execution_date")
            recorded = datetime.fromisoformat(str(value.get("recorded_at")).replace("Z", "+00:00"))
            cutoff = datetime.combine(execution_day, time(15), tzinfo=TAIPEI)
            expired_capture = recorded.tzinfo is not None and recorded >= cutoff
        except (ValueError, TypeError, PaperExecutionProducerError):
            expired_capture = False
    return (
        value.get("queue_state") in {"failed", "rejected"}
        and result.get("status") == "blocked"
        and result.get("retryable") is False
        and value.get("ledger") is None
        and result.get("ledger") is None
        and isinstance(blockers, list) and bool(blockers)
        and (expired_capture or (all(isinstance(item, str) and (
            item == "paper_event_source_capture_missing_durable_manifest"
            or item == "paper policy sector archive rejected:PITArchiveConsumerError:archive was not persisted before consumer decision"
            or item == "paper_event_source_binding_failed:PaperEventSourceCaptureError:Paper result fills missing"
        ) for item in blockers)
        and any(isinstance(item, str) and item.startswith("paper policy sector archive rejected:") for item in blockers)))
    )


def _validate_queue_receipt(
    path: Path,
    value: Mapping[str, object],
    *,
    ledger_session: _LedgerReadbackSession | None = None,
) -> str | None:
    """驗證 receipt hash、source identity、日期與 ledger readback。

    Historical ``waiting``／``failed`` receipts receive the same immutable
    source/content/date checks as new ``pending_execution`` receipts.  Only a
    clearly missing/late execution source is adopted for retry; mixed timing or
    identity violations are rejected even if a missing-row marker is present.
    """

    if value.get("schema_version") != PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION:
        return "unsupported_schema_version"
    declared_hash = value.get("content_sha256")
    if not _is_sha256(declared_hash):
        return "content_hash_missing_or_invalid"
    body = dict(value)
    body.pop("content_sha256", None)
    if _payload_hash(body) != declared_hash:
        return "content_hash_mismatch"
    try:
        recorded_at = _aware_datetime(value.get("recorded_at"), f"{path.name}.recorded_at")
    except PaperExecutionProducerError as error:
        return f"recorded_at_invalid:{error}"
    result = value.get("result")
    value_ledger = value.get("ledger")
    result_ledger = result.get("ledger") if isinstance(result, Mapping) else None
    result_blockers = result.get("blockers") if isinstance(result, Mapping) else None
    if (
        value.get("queue_state") == "failed"
        and value.get("source_file_hash") is None
        and value.get("source_result_id") is None
        and value.get("decision_date") is None
        and value.get("execution_date") is None
        and isinstance(result, Mapping)
        and result.get("status") == "blocked"
        and (
            (
                value_ledger is None
                and result_ledger is None
                and isinstance(result.get("queue"), Mapping)
                and (
                    str(result["queue"].get("reason", "")).startswith("pending_execution_receipt_invalid:")
                    or re.fullmatch(
                        r"pending_execution_session_missed:\d{4}-\d{2}-\d{2}",
                        str(result["queue"].get("reason", "")),
                    ) is not None
                )
                and result_blockers == [result["queue"].get("reason")]
            )
            or (
                result.get("queue") is None
                and isinstance(value_ledger, Mapping)
                and value_ledger.get("appended") is False
                and value_ledger.get("readback_verified") is False
                and isinstance(result_ledger, Mapping)
                and result_ledger.get("appended") is False
                and result_ledger.get("readback_verified") is False
                and isinstance(result_blockers, list)
                and len(result_blockers) == 1
                and isinstance(result_blockers[0], str)
                and result_blockers[0].startswith("isolated_scope_preflight_failed:")
            )
        )
    ):
        # 沒有選中來源的診斷不建立待執行 identity；原始錯誤收據仍逐筆驗證。
        return _validate_required_candidate_hashes(value, result)
    source_hash = value.get("source_file_hash")
    if not isinstance(source_hash, str) or not _is_sha256(source_hash):
        return "source_file_hash_missing_or_invalid"
    source_result_id = value.get("source_result_id")
    if not isinstance(source_result_id, str) or not source_result_id.strip():
        return "source_result_id_missing"
    portfolio_value = value.get("portfolio_id", PAPER_PORTFOLIO_ID)
    if not isinstance(portfolio_value, str) or not portfolio_value.strip():
        return "portfolio_id_missing"
    execution_value = value.get("execution_date")
    if execution_value is None:
        return "execution_date_missing"
    try:
        _strict_date(execution_value, f"{path.name}.execution_date")
    except PaperExecutionProducerError as error:
        return str(error)

    result_value = value.get("result")
    if not isinstance(result_value, Mapping):
        return "result_missing"
    recommendation_value = result_value.get("recommendation")
    if not isinstance(recommendation_value, Mapping):
        return "result_recommendation_missing"
    if recommendation_value.get("file_hash") != source_hash:
        return "result_source_file_hash_mismatch"
    if recommendation_value.get("result_id") != source_result_id:
        return "result_source_result_id_mismatch"
    recommendation_content_hash = recommendation_value.get("content_hash")
    if not _is_sha256(recommendation_content_hash):
        return "result_source_content_hash_missing_or_invalid"
    source_path = recommendation_value.get("path")
    if not isinstance(source_path, str) or not source_path.strip():
        return "result_recommendation_path_missing"
    try:
        decision_date_value = _strict_date(value.get("decision_date"), "decision_date")
    except PaperExecutionProducerError:
        return "decision_date_invalid"
    if result_value.get("execution_date") != execution_value:
        return "result_execution_date_mismatch"
    if result_value.get("decision_date") != recommendation_value.get("decision_date"):
        return "result_decision_date_mismatch"
    if recommendation_value.get("decision_date") != decision_date_value.isoformat():
        return "receipt_recommendation_decision_date_mismatch"
    if recommendation_value.get("portfolio_id") != portfolio_value:
        return "receipt_recommendation_portfolio_id_mismatch"
    resolved_source_path = Path(source_path).expanduser().resolve()
    try:
        source_raw = resolved_source_path.read_bytes()
    except FileNotFoundError:
        relocated = _locate_pinned_relocated_recommendation_source(
            result_id=source_result_id,
            origin_path=resolved_source_path,
            expected_file_hash=source_hash,
        )
        if relocated is None:
            # Only the exact no-fill policy disposition may close without the
            # lost source bytes; it never selects work or credits a fill.
            if _is_nonretryable_policy_rejection(value):
                return _validate_required_candidate_hashes(
                    value, result_value, require_source_identity=True
                )
            return "recommendation_source_unreadable:FileNotFoundError"
        resolved_source_path, source_raw = relocated
    try:
        if _sha256_bytes(source_raw) != source_hash:
            return "recommendation_source_changed"
        source_value = json.loads(source_raw.decode("utf-8"))
        if not isinstance(source_value, Mapping):
            return "recommendation_source_not_object"
        if _payload_hash(source_value) != recommendation_content_hash:
            return "recommendation_source_content_changed"
        recommendation = _load_recommendation(
            resolved_source_path,
            observed=recorded_at,
        )
        if recommendation.result_id != source_result_id:
            return "recommendation_source_result_id_changed"
        if recommendation.decision_date.isoformat() != recommendation_value.get(
            "decision_date"
        ):
            return "recommendation_source_decision_date_changed"
        if recommendation.portfolio_id != portfolio_value:
            return "receipt_portfolio_id_mismatch"
    except PaperExecutionProducerError as error:
        return f"recommendation_source_contract_invalid:{type(error).__name__}"
    except (UnicodeError, json.JSONDecodeError):
        return "recommendation_source_invalid_json"
    except (OSError, ValueError, RuntimeError) as error:
        return f"recommendation_source_unreadable:{type(error).__name__}"

    raw_state = str(value.get("queue_state"))
    state = (
        "pending_execution"
        if raw_state in PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
        else raw_state
    )
    if result_value.get("execution_date") != execution_value:
        return "result_execution_date_mismatch"
    if result_value.get("decision_date") != recommendation_value.get("decision_date"):
        return "result_decision_date_mismatch"
    if state == "rejected" and result_value.get("status") == "missed_session_no_fill":
        return _validate_missed_session_disposition(path, value, ledger_session=ledger_session)
    if _is_nonretryable_policy_rejection(value):
        return _validate_required_candidate_hashes(value, result_value)
    if state == "superseded":
        superseded_by = value.get("superseded_by_source_file_hash")
        if not _is_sha256(superseded_by) or superseded_by == source_hash:
            return "superseded_source_identity_invalid"
        if result_value.get("status") != "superseded":
            return "superseded_result_status_mismatch"
        return None

    result_status = result_value.get("status")
    legacy_pending = raw_state in PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES
    if state in PAPER_EXECUTION_PENDING_QUEUE_STATES:
        if result_status in {"waiting_for_execution_session", "waiting_for_execution_source"}:
            if not legacy_pending and result_value.get("retryable") is not True:
                return "pending_waiting_result_not_retryable"
            if not _has_retryable_waiting_blocker(result_value):
                return "pending_waiting_reason_not_retryable"
            return _validate_optional_candidate_hashes(value, result_value)
        if result_status == "blocked":
            if _missing_open_source(result_value) == "capture":
                if value_ledger != result_ledger:
                    return "pending_ledger_projection_mismatch"
                return _validate_required_candidate_hashes(
                    value, result_value, require_source_identity=True
                )
            if not legacy_pending and result_value.get("retryable") is not True:
                return "pending_blocked_result_not_retryable"
            if not _has_retryable_source_blocker(result_value):
                return "pending_blocked_reason_not_retryable"
            return _validate_optional_candidate_hashes(value, result_value)
        if result_status == "machine_verified_candidate":
            candidate_error = _validate_required_candidate_hashes(value, result_value)
            if candidate_error is not None:
                return candidate_error
            ledger_value = value.get("ledger")
            result_ledger = result_value.get("ledger")
            if not isinstance(ledger_value, Mapping) or not isinstance(result_ledger, Mapping):
                return "pending_ledger_missing"
            if dict(ledger_value) != dict(result_ledger):
                return "pending_ledger_projection_mismatch"
            if ledger_value.get("appended") is True:
                return "pending_ledger_already_appended"
            return None
        return "pending_result_status_invalid"

    if state != "processed":
        return "unsupported_terminal_queue_state"
    candidate_error = _validate_required_candidate_hashes(value, result_value)
    if candidate_error is not None:
        return candidate_error
    if result_status == "no_trade_required_candidate":
        if result_value.get("fill_count") != 0:
            return "no_trade_fill_count_mismatch"
        return None
    if result_status == PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS:
        return _validate_appended_binding_blocked_disposition(
            path,
            value,
            recommendation_content_hash=str(recommendation_content_hash),
            execution_value=str(execution_value),
            portfolio_value=str(portfolio_value),
            ledger_session=ledger_session,
        )
    if result_status != "machine_verified_candidate":
        return "processed_result_status_invalid"
    ledger_value = value.get("ledger")
    result_ledger = result_value.get("ledger")
    if not isinstance(ledger_value, Mapping) or not isinstance(result_ledger, Mapping):
        return "processed_ledger_missing"
    if dict(ledger_value) != dict(result_ledger):
        return "processed_ledger_projection_mismatch"
    if ledger_value.get("appended") is not True:
        return "processed_ledger_not_appended"
    if ledger_value.get("readback_verified") is not True:
        return "processed_ledger_readback_not_verified"
    if not _ledger_readback_matches(
        ledger_value,
        recommendation_content_hash=str(recommendation_content_hash),
        execution_date=str(execution_value),
        portfolio_id=str(portfolio_value),
        ledger_session=ledger_session,
    ):
        return "processed_ledger_readback_mismatch"
    return None


def _validate_appended_binding_blocked_disposition(
    path: Path,
    value: Mapping[str, object],
    *,
    recommendation_content_hash: str,
    execution_value: str,
    portfolio_value: str,
    ledger_session: _LedgerReadbackSession | None = None,
) -> str | None:
    """驗證已入帳但事件來源綁定受阻的 append-only 結案收據。

    僅接受：已雜湊綁定原 failed 收據、原收據僅因 paper_event_source_binding_failed
    阻擋、原收據與帳本 readback 100% 吻合，且維持 formal_credit=False 的結案收據。
    """
    result = value.get("result")
    if not isinstance(result, Mapping):
        return "binding_disposition_result_missing"
    if (
        value.get("queue_state") != "processed"
        or value.get("append_requested") is not True
        or result.get("formal_credit") is not False
        or result.get("formal_eligible") is not False
        or result.get("formal_ready") is not False
        or result.get("formal_consumer_compatible") is not False
        or result.get("broker_execution") is not False
    ):
        return "binding_disposition_safety_invalid"
    binding_value = result.get("paper_event_source_binding")
    if (
        not isinstance(binding_value, Mapping)
        or binding_value.get("status") != "blocked"
        or binding_value.get("formal_eligible") is not False
    ):
        return "binding_disposition_binding_status_invalid"
    reference = result.get("prior_receipt")
    if not isinstance(reference, Mapping):
        return "binding_disposition_prior_missing"
    name, digest = reference.get("name"), reference.get("sha256")
    if (
        not isinstance(name, str)
        or Path(name).name != name
        or not _is_sha256(digest)
        or name == path.name
    ):
        return "binding_disposition_prior_invalid"
    prior_path = path.parent / name
    try:
        if prior_path.is_symlink():
            return "binding_disposition_prior_invalid"
        prior_bytes = _read_regular_single_link_file(
            prior_path.resolve(strict=True),
            label="binding_disposition_prior_receipt",
            max_bytes=MAX_METADATA_BYTES,
        )
        if _sha256_bytes(prior_bytes) != digest:
            return "binding_disposition_prior_hash_mismatch"
        prior = json.loads(prior_bytes.decode("utf-8"))
        if not isinstance(prior, Mapping):
            return "binding_disposition_prior_invalid"
        prior_hash = prior.get("content_sha256")
        if not _is_sha256(prior_hash):
            return "binding_disposition_prior_content_hash_invalid"
        prior_body = dict(prior)
        prior_body.pop("content_sha256", None)
        if _payload_hash(prior_body) != prior_hash:
            return "binding_disposition_prior_content_hash_mismatch"
        if prior.get("queue_state") != "failed":
            return "binding_disposition_prior_not_failed"
        prior_result = prior.get("result")
        if (
            not isinstance(prior_result, Mapping)
            or prior_result.get("status") != "blocked"
            or prior_result.get("retryable") is not False
        ):
            return "binding_disposition_prior_status_invalid"
        prior_blockers = prior_result.get("blockers")
        if (
            not isinstance(prior_blockers, list)
            or not prior_blockers
            or not all(
                isinstance(item, str)
                and item.startswith("paper_event_source_binding_failed:")
                for item in prior_blockers
            )
        ):
            return "binding_disposition_prior_blocker_not_binding_only"
        for field in (
            "portfolio_id",
            "source_file_hash",
            "source_result_id",
            "decision_date",
            "execution_date",
            "candidate_path",
            "candidate_file_hash",
            "candidate_content_sha256",
        ):
            if prior.get(field) != value.get(field):
                return "binding_disposition_identity_mismatch"
        prior_at = _aware_datetime(prior.get("recorded_at"), "prior.recorded_at")
        recorded_at = _aware_datetime(value.get("recorded_at"), "disposition.recorded_at")
        if recorded_at < prior_at or (
            recorded_at == prior_at and result.get("automatic_disposition") is not True
        ):
            return "binding_disposition_clock_invalid"
        ledger_value = value.get("ledger")
        result_ledger = result.get("ledger")
        prior_ledger = prior.get("ledger")
        if (
            not isinstance(ledger_value, Mapping)
            or not isinstance(result_ledger, Mapping)
            or not isinstance(prior_ledger, Mapping)
        ):
            return "binding_disposition_ledger_missing"
        if dict(ledger_value) != dict(result_ledger) or dict(ledger_value) != dict(prior_ledger):
            return "binding_disposition_ledger_mismatch"
        if ledger_value.get("appended") is not True or ledger_value.get("readback_verified") is not True:
            return "binding_disposition_ledger_not_appended"
        if result.get("automatic_disposition") is True:
            ledger_path = path.parent.parent / "paper_trade_ledger.sqlite"
            if (
                ledger_path.is_symlink()
                or ledger_value.get("path") != str(ledger_path.resolve())
                or prior_result.get("formal_credit") is not False
                or prior_result.get("broker_execution") is not False
            ):
                return "binding_disposition_automatic_scope_invalid"
        if not _ledger_readback_matches(
            ledger_value,
            recommendation_content_hash=recommendation_content_hash,
            execution_date=execution_value,
            portfolio_id=portfolio_value,
            ledger_session=ledger_session,
        ):
            return "processed_ledger_readback_mismatch"
    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
        sqlite3.Error,
        ValueError,
        TypeError,
        PaperExecutionProducerError,
    ):
        return "binding_disposition_evidence_invalid"
    return None


def persist_appended_binding_blocked_disposition(
    prior_receipt_path: Path,
    *,
    automatic_at: datetime | None = None,
) -> Path:
    """追加已入帳但事件綁定受阻之終態收據；不改原收據、不改帳本、不授 formal_credit。"""
    candidate = prior_receipt_path.expanduser()
    if candidate.is_symlink():
        raise PaperExecutionProducerError("binding disposition prior receipt is a symlink")
    prior_path = candidate.resolve(strict=True)
    prior_bytes = _read_regular_single_link_file(
        prior_path,
        label="binding_disposition_prior_receipt",
        max_bytes=MAX_METADATA_BYTES,
    )
    prior = json.loads(prior_bytes.decode("utf-8"))
    if not isinstance(prior, Mapping):
        raise PaperExecutionProducerError("binding disposition prior receipt must be a JSON object")
    prior_result = prior.get("result")
    if (
        prior.get("queue_state") != "failed"
        or not isinstance(prior_result, Mapping)
        or prior_result.get("status") != "blocked"
        or not isinstance(prior_result.get("recommendation"), Mapping)
    ):
        raise PaperExecutionProducerError("binding disposition prior receipt state is invalid")
    prior_ledger = prior.get("ledger")
    if not isinstance(prior_ledger, Mapping) or prior_ledger.get("appended") is not True:
        raise PaperExecutionProducerError("binding disposition requires an already-appended ledger receipt")
    now = _aware_datetime(
        automatic_at or datetime.now(timezone.utc), "Paper binding disposition clock"
    ).astimezone(timezone.utc)
    result_payload: dict[str, object] = {
        "schema_version": PAPER_EXECUTION_SCHEMA_VERSION,
        "status": PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS,
        "reason": "appended_ledger_verified_event_binding_blocked_disposition",
        "portfolio_id": prior.get("portfolio_id"),
        "decision_date": prior.get("decision_date"),
        "execution_date": prior.get("execution_date"),
        "candidate_path": prior.get("candidate_path"),
        "candidate_file_hash": prior.get("candidate_file_hash"),
        "content_sha256": prior.get("candidate_content_sha256"),
        "recommendation": dict(prior_result["recommendation"]),
        "ledger": dict(prior_ledger),
        "paper_event_source_binding": (
            dict(prior_result["paper_event_source_binding"])
            if isinstance(prior_result.get("paper_event_source_binding"), Mapping)
            else {"status": "blocked", "formal_eligible": False, "required": True}
        ),
        "blockers": list(prior_result.get("blockers", []))
        if isinstance(prior_result.get("blockers"), list)
        else [],
        "candidate_only": True,
        "research_only": True,
        "formal_credit": False,
        "formal_eligible": False,
        "formal_ready": False,
        "formal_consumer_compatible": False,
        "broker_execution": False,
        "broker_order_allowed": False,
        "auto_rebalance_allowed": False,
        "prior_receipt": {
            "name": prior_path.name,
            "sha256": _sha256_bytes(prior_bytes),
            "recorded_at": prior.get("recorded_at"),
            "queue_state": prior.get("queue_state"),
        },
    }
    if automatic_at is not None:
        result_payload["automatic_disposition"] = True
    body: dict[str, object] = {
        "schema_version": PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": now.isoformat(),
        "status": PAPER_EXECUTION_APPENDED_BINDING_BLOCKED_DISPOSITION_STATUS,
        "queue_state": "processed",
        "portfolio_id": prior.get("portfolio_id"),
        "source_file_hash": prior.get("source_file_hash"),
        "source_result_id": prior.get("source_result_id"),
        "decision_date": prior.get("decision_date"),
        "execution_date": prior.get("execution_date"),
        "candidate_path": prior.get("candidate_path"),
        "candidate_file_hash": prior.get("candidate_file_hash"),
        "candidate_content_sha256": prior.get("candidate_content_sha256"),
        "append_requested": True,
        "ledger": dict(prior_ledger),
        "result": result_payload,
    }
    body["content_sha256"] = _payload_hash(body)
    if automatic_at is not None:
        return _publish_automatic_disposition(
            prior_path.parent, body, prior_bytes=prior_bytes, disposition="binding_disposition"
        )
    target = prior_path.parent / (
        f"paper_execution_binding_disposition_{prior.get('execution_date')}_"
        f"{now.strftime('%Y%m%dT%H%M%S%fZ')}.json"
    )
    error = _validate_queue_receipt(target, body)
    if error is not None:
        raise PaperExecutionProducerError(f"binding disposition failed validation:{error}")
    with target.open("xb") as stream:
        stream.write((_canonical_json(body) + "\n").encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
    readback_error = _validate_queue_receipt(target, json.loads(target.read_bytes()))
    if readback_error is not None:
        raise PaperExecutionProducerError(
            f"binding disposition readback invalid:{readback_error}"
        )
    return target


def _validate_missed_session_disposition(
    path: Path,
    value: Mapping[str, object],
    *,
    ledger_session: _LedgerReadbackSession | None = None,
) -> str | None:
    """驗證無成交結案：同來源舊 receipt、已過 session 與唯讀帳本均須一致。"""
    result = value.get("result")
    if not isinstance(result, Mapping):
        return "missed_disposition_result_missing"
    if (value.get("queue_state") != "rejected" or value.get("ledger") is not None
            or value.get("append_requested") is not False or result.get("ledger") is not None
            or result.get("formal_credit") is not False or result.get("broker_execution") is not False
            or result.get("fills") != [] or result.get("reason") != "missed_session_no_fill"):
        return "missed_disposition_safety_invalid"
    if result.get("source_policy") == "missing_open_price_before_eod_gate":
        from data_module.paper_pre_gate_missed import validate_evidence

        return validate_evidence(path, dict(value))
    reference = result.get("prior_receipt")
    if not isinstance(reference, Mapping):
        return "missed_disposition_prior_missing"
    name, digest = reference.get("name"), reference.get("sha256")
    if (not isinstance(name, str) or Path(name).name != name or not _is_sha256(digest)
            or name == path.name):
        return "missed_disposition_prior_invalid"
    prior_path = path.parent / name
    try:
        if prior_path.is_symlink():
            return "missed_disposition_prior_invalid"
        prior_bytes = _read_regular_single_link_file(
            prior_path.resolve(strict=True), label="missed_prior_receipt", max_bytes=MAX_METADATA_BYTES,
        )
        if _sha256_bytes(prior_bytes) != digest:
            return "missed_disposition_prior_hash_mismatch"
        prior = json.loads(prior_bytes.decode("utf-8"))
        if not isinstance(prior, Mapping):
            return "missed_disposition_prior_invalid"
        if prior.get("queue_state") not in (PAPER_EXECUTION_PENDING_QUEUE_STATES | PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES):
            return "missed_disposition_prior_not_pending"
        if _validate_queue_receipt(prior_path, prior, ledger_session=ledger_session) is not None:
            return "missed_disposition_prior_not_verified"
        for field in ("portfolio_id", "source_file_hash", "source_result_id", "decision_date", "execution_date"):
            if prior.get(field) != value.get(field):
                return "missed_disposition_identity_mismatch"
        prior_at = _aware_datetime(prior.get("recorded_at"), "prior.recorded_at")
        recorded_at = _aware_datetime(value.get("recorded_at"), "disposition.recorded_at")
        execution_day = _strict_date(value.get("execution_date"), "execution_date")
        if result.get("source_policy") == "missing_open_price":
            if not _missing_open_expired(prior, observed=recorded_at):
                return "missed_disposition_clock_invalid"
            prior_result = prior.get("result")
            if (
                result.get("formal_eligible") is not False
                or not isinstance(prior_result, Mapping)
                or _validate_required_candidate_hashes(
                    prior, prior_result, require_source_identity=True, require_attempt_match=True
                ) is not None
            ):
                return "missed_disposition_attempt_unverified"
        elif recorded_at <= prior_at or recorded_at.astimezone(TAIPEI).date() <= execution_day:
            return "missed_disposition_clock_invalid"
        ledger_path = path.parent.parent / "paper_trade_ledger.sqlite"
        if not ledger_path.is_file() or ledger_path.is_symlink():
            return "missed_disposition_ledger_missing"
        resolved_ledger = ledger_path.resolve()
        shared_conn = (
            ledger_session.get_connection(resolved_ledger)
            if ledger_session is not None
            else None
        )
        connection_scope = (
            nullcontext(shared_conn) if shared_conn is not None
            else closing(sqlite3.connect(resolved_ledger.as_uri() + "?mode=ro", uri=True))
        )
        with connection_scope as connection:
            if shared_conn is None:
                connection.execute("PRAGMA query_only=ON")
            # 三張表以同一份 SQLite 快照判定，判定後立即釋放讀取交易。
            connection.execute("BEGIN")
            try:
                for table in ("paper_trade_ledger", "paper_trade_transitions", "paper_trade_daily_operations"):
                    count = connection.execute(
                        f'SELECT COUNT(*) FROM "{table}" WHERE event_date=? AND portfolio_id=?',
                        (execution_day.isoformat(), value.get("portfolio_id")),
                    ).fetchone()[0]
                    if count != 0:
                        return "missed_disposition_ledger_not_empty"
            finally:
                connection.rollback()
    except (OSError, UnicodeError, json.JSONDecodeError, sqlite3.Error, ValueError, TypeError, PaperExecutionProducerError):
        return "missed_disposition_evidence_invalid"
    return None


def persist_missed_session_disposition(
    prior_receipt_path: Path,
    *,
    automatic_at: datetime | None = None,
) -> Path:
    """追加無成交終態；只寫同一 receipt root，不寫交易帳本或原收據。"""
    candidate = prior_receipt_path.expanduser()
    if candidate.is_symlink():
        raise PaperExecutionProducerError("missed disposition prior receipt is a symlink")
    prior_path = candidate.resolve(strict=True)
    prior_bytes = _read_regular_single_link_file(
        prior_path, label="missed_prior_receipt", max_bytes=MAX_METADATA_BYTES,
    )
    prior = json.loads(prior_bytes.decode("utf-8"))
    if not isinstance(prior, Mapping) or _validate_queue_receipt(prior_path, prior) is not None:
        raise PaperExecutionProducerError("missed disposition prior receipt invalid")
    prior_result = prior.get("result")
    if not isinstance(prior_result, Mapping) or not isinstance(prior_result.get("recommendation"), Mapping):
        raise PaperExecutionProducerError("missed disposition source identity missing")
    now = _aware_datetime(
        automatic_at or datetime.now(timezone.utc), "Paper missed disposition clock"
    ).astimezone(timezone.utc)
    disposition_result: dict[str, object] = {
        "status": "missed_session_no_fill", "reason": "missed_session_no_fill",
        "decision_date": prior.get("decision_date"), "execution_date": prior.get("execution_date"),
        "recommendation": dict(prior_result["recommendation"]),
        "prior_receipt": {"name": prior_path.name, "sha256": _sha256_bytes(prior_bytes)},
        "fills": [], "ledger": None, "formal_credit": False, "broker_execution": False,
    }
    if automatic_at is not None:
        disposition_result.update(source_policy="missing_open_price", formal_eligible=False)
    body: dict[str, object] = {
        "schema_version": PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION,
        "recorded_at": now.isoformat(), "status": "missed_session_no_fill", "queue_state": "rejected",
        **{field: prior.get(field) for field in ("portfolio_id", "source_file_hash", "source_result_id", "decision_date", "execution_date")},
        "candidate_content_sha256": None, "candidate_file_hash": None, "candidate_path": None,
        "append_requested": False, "ledger": None,
        "result": disposition_result,
    }
    body["content_sha256"] = _payload_hash(body)
    if automatic_at is not None:
        return _publish_automatic_disposition(
            prior_path.parent, body, prior_bytes=prior_bytes, disposition="missed"
        )
    candidate_path = prior_path.parent / "paper_execution_disposition_validation.json"
    error = _validate_queue_receipt(candidate_path, body)
    if error is not None:
        raise PaperExecutionProducerError(f"missed disposition validation failed:{error}")
    stem = "paper_execution_missed_" + str(prior.get("execution_date")) + "_" + now.strftime("%Y%m%dT%H%M%S%fZ")
    path = _write_receipt_payload(prior_path.parent, body, stem=stem)
    error = _validate_queue_receipt(path, json.loads(path.read_bytes()))
    if error is not None:
        raise PaperExecutionProducerError(f"missed disposition readback failed:{error}")
    return path


def _publish_automatic_disposition(
    receipt_root: Path,
    body: Mapping[str, object],
    *,
    prior_bytes: bytes,
    disposition: str,
) -> Path:
    """相同原收據只發布一張終態，讀者只看得到已落盤的完整 JSON。"""

    digest = hashlib.sha256(prior_bytes).hexdigest()
    target = receipt_root / f"paper_execution_{disposition}_{body['execution_date']}_{digest}.json"
    error = _validate_queue_receipt(target, body)
    if error is not None:
        raise PaperExecutionProducerError(f"automatic Paper disposition rejected:{error}")
    descriptor, temporary_name = tempfile.mkstemp(dir=receipt_root, suffix=".tmp")
    staging = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write((_canonical_json(body) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(staging, target)
        except FileExistsError:
            pass  # 同時執行者的收據仍須做下方完整 readback。
    finally:
        staging.unlink(missing_ok=True)
    if target.is_symlink():
        raise PaperExecutionProducerError("automatic Paper disposition readback is a symlink")
    with target.open("rb") as stream:
        raw = stream.read(MAX_METADATA_BYTES + 1)
    if len(raw) > MAX_METADATA_BYTES:
        raise PaperExecutionProducerError("automatic Paper disposition readback exceeds byte limit")
    existing = json.loads(raw)
    if not isinstance(existing, Mapping):
        raise PaperExecutionProducerError("automatic Paper disposition readback is not an object")
    expected = dict(body)
    recorded_at = existing.get("recorded_at")
    expected["recorded_at"] = recorded_at
    expected["content_sha256"] = _payload_hash({
        key: value for key, value in expected.items() if key != "content_sha256"
    })
    if existing != expected or _validate_queue_receipt(target, existing) is not None:
        raise PaperExecutionProducerError("automatic Paper disposition readback mismatch")
    return target


def settle_paper_queue_source_failures(
    receipt_root: Path,
    *,
    observed: datetime,
    prior_receipt_path: Path | None = None,
) -> list[Path]:
    """在受控排程入口追加可重驗的缺價／已入帳綁定結案。"""

    observed = _aware_datetime(observed, "Paper queue settlement clock")
    root = receipt_root.expanduser().resolve()
    if prior_receipt_path is None:
        receipts, _, _, invalid = _load_queue_receipts_with_historical_issues(root)
        effective, conflicts = _effective_queue_receipts(receipts, observed_at=observed)
        if conflicts:
            raise PaperExecutionProducerError("Paper queue terminal receipt conflict")
        candidates = [
            receipt.path for receipt in effective.values()
            if receipt.state in PAPER_EXECUTION_PENDING_QUEUE_STATES
            and receipt.execution_date is not None
            and observed.astimezone(TAIPEI) >= datetime.combine(
                receipt.execution_date, TAIWAN_PAPER_OPEN_CAPTURE_END, tzinfo=TAIPEI
            )
        ]
        candidates.extend(
            root / issue.diagnostic.partition(":")[0] for issue in invalid
            if issue.receipt_hash_verified and issue.recorded_at is not None
            and issue.recorded_at <= observed
            and issue.diagnostic.endswith(":pending_blocked_reason_not_retryable")
        )
    else:
        candidates = [prior_receipt_path]

    dispositions: list[Path] = []
    for path in candidates:
        if path.parent.resolve() != root or path.is_symlink():
            raise PaperExecutionProducerError("Paper queue settlement receipt escaped controlled root")
        prior = json.loads(_read_regular_single_link_file(
            path, label="paper_queue_settlement_prior", max_bytes=MAX_METADATA_BYTES
        ))
        if not isinstance(prior, Mapping):
            continue
        result = prior.get("result")
        if not isinstance(result, Mapping) or result.get("status") != "blocked":
            continue
        ledger = prior.get("ledger")
        if isinstance(ledger, Mapping):
            expected_ledger = root.parent / "paper_trade_ledger.sqlite"
            if expected_ledger.is_symlink() or ledger.get("path") != str(expected_ledger.resolve()):
                continue
        if _missing_open_expired(prior, observed=observed):
            dispositions.append(persist_missed_session_disposition(path, automatic_at=observed))
        elif isinstance(ledger, Mapping) and ledger.get("appended") is True:
            binding = result.get("paper_event_source_binding")
            blockers = result.get("blockers")
            if (
                prior.get("queue_state") == "failed"
                and isinstance(binding, Mapping) and binding.get("status") == "blocked"
                and isinstance(blockers, list) and len(blockers) == 1
                and str(blockers[0]).startswith("paper_event_source_binding_failed:")
            ):
                dispositions.append(persist_appended_binding_blocked_disposition(path, automatic_at=observed))
    return dispositions


def _locate_pinned_relocated_recommendation_source(
    *,
    result_id: str,
    origin_path: Path,
    expected_file_hash: str,
) -> tuple[Path, bytes] | None:
    """以既有 tier-1 搬遷清冊唯讀定位缺失路徑的推薦來源。"""

    try:
        from data_module.legacy_recommendation_run_locator import (  # noqa: PLC0415
            load_pinned_legacy_recommendation_locators,
        )

        entries = load_pinned_legacy_recommendation_locators()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    matches = [
        entry
        for entry in entries or ()
        if entry.get("result_id") == result_id
        and entry.get("origin_path") == str(origin_path)
        and entry.get("relocated_file_sha256") == expected_file_hash
        and entry.get("custody_verification_tier")
        == "tier1_independent_pre_migration_file_sha256"
    ]
    if len(matches) != 1:
        return _locate_pinned_paper_20261012_source(
            result_id=result_id, origin_path=origin_path,
            expected_file_hash=expected_file_hash,
        )
    runs_root = Path(str(matches[0]["current_path"])).parent.resolve()
    database_path = runs_root / "recommendation_runs.db"
    if not database_path.is_file():
        return None
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(
            f"file:{database_path.as_posix()}?mode=ro", uri=True, timeout=5.0
        )
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            """
            SELECT result_id, result_name, regime, stock_count, config, notes,
                   created_at, data_path
            FROM runs WHERE result_id = ?
            """,
            (result_id,),
        ).fetchone()
    except (OSError, sqlite3.Error):
        return None
    finally:
        if connection is not None:
            connection.close()
    if row is None or str(row["data_path"]) != str(origin_path):
        return None
    try:
        from data_module.legacy_recommendation_run_locator import (  # noqa: PLC0415
            compute_legacy_runs_db_row_sha256,
            locate_legacy_recommendation_run,
        )

        row_hash = compute_legacy_runs_db_row_sha256(
            result_id=row["result_id"],
            result_name=row["result_name"],
            regime=row["regime"],
            stock_count=row["stock_count"],
            config=row["config"],
            notes=row["notes"],
            created_at=row["created_at"],
            data_path=row["data_path"],
        )
        located = locate_legacy_recommendation_run(
            result_id,
            str(origin_path),
            runs_root=runs_root,
            db_row_sha256=row_hash,
        )
    except (OSError, RuntimeError, TypeError, ValueError):
        return None
    if (
        located is None
        or located.result_id != result_id
        or not located.custody_verified
        or located.research_only
        or located.relocated_file_sha256 != expected_file_hash
    ):
        return None
    return located.current_path, located.raw_payload


def _locate_pinned_paper_20261012_source(
    *, result_id: str, origin_path: Path, expected_file_hash: str,
) -> tuple[Path, bytes] | None:
    """僅定位 10/12 舊 Paper 收據中由搬遷前文件獨立固定的來源。"""
    expected_id = "rec_4dec7fb1fb9443bc956e243cccc3f9f5"
    expected_hash = "sha256:3217b90caba33a8eddb14d30a4c153b952ee70e330241c1aa49ec4976556269e"
    expected_origin = Path(
        r"D:\Min\Python\Project\FA_Data\output\recommendation\runs\paper_frozen_rec_4dec7fb1fb9443bc956e243cccc3f9f5.json"
    )
    if (result_id != expected_id or expected_file_hash != expected_hash
            or origin_path != expected_origin):
        return None
    receipt = (Path(__file__).resolve().parents[1] / "output/paper_execution_eod_replay/receipts"
               / "paper_execution_2026-10-12_3217b90caba33a8e_20261012T130117301757Z.json")
    current = Path(
        r"F:\Min\Python\Project\FA_Data\output\recommendation\runs\paper_frozen_rec_4dec7fb1fb9443bc956e243cccc3f9f5.json"
    )
    try:
        # receipt 的 byte hash 在 10/12 Git 文件中獨立記錄，早於 10/20 搬遷。
        receipt_bytes = _read_regular_single_link_file(
            receipt.resolve(strict=True), label="paper_20261012_receipt", max_bytes=MAX_METADATA_BYTES,
        )
        if _sha256_bytes(receipt_bytes) != "sha256:c69d061bc2db1696fbeb6f254907c8b39b48b878edb892c75d99bf19017183ed":
            return None
        value = json.loads(receipt_bytes.decode("utf-8"))
        if (not isinstance(value, Mapping) or value.get("source_result_id") != expected_id
                or value.get("source_file_hash") != expected_hash
                or value.get("result", {}).get("recommendation", {}).get("path") != str(expected_origin)):
            return None
        raw = _read_regular_single_link_file(
            current, label="paper_20261012_relocated_source", max_bytes=MAX_METADATA_BYTES,
        )
        if _sha256_bytes(raw) != expected_hash:
            return None
        return current.resolve(strict=True), raw
    except (OSError, ValueError, TypeError, AttributeError, CaptureValidationError):
        return None


def _validate_required_candidate_hashes(
    value: Mapping[str, object],
    result: Mapping[object, object],
    *,
    require_source_identity: bool = False,
    require_attempt_match: bool = False,
) -> str | None:
    candidate_hash = value.get("candidate_content_sha256")
    candidate_file_hash = value.get("candidate_file_hash")
    if not _is_sha256(candidate_hash) or not _is_sha256(candidate_file_hash):
        return "candidate_hash_missing_or_invalid"
    if result.get("content_sha256") != candidate_hash:
        return "result_candidate_content_hash_mismatch"
    if result.get("candidate_file_hash") != candidate_file_hash:
        return "result_candidate_file_hash_mismatch"
    candidate_path = result.get("candidate_path")
    if not isinstance(candidate_path, str) or not candidate_path.strip():
        return "candidate_path_missing"
    try:
        candidate_raw = Path(candidate_path).expanduser().resolve().read_bytes()
        if _sha256_bytes(candidate_raw) != candidate_file_hash:
            return "candidate_file_changed"
        candidate_value = json.loads(candidate_raw.decode("utf-8"))
        if not isinstance(candidate_value, Mapping):
            return "candidate_not_object"
        candidate_body = dict(candidate_value)
        candidate_declared = candidate_body.pop("content_sha256", None)
        if candidate_declared != candidate_hash:
            return "candidate_content_hash_mismatch"
        if _payload_hash(candidate_body) != candidate_hash:
            return "candidate_content_changed"
        if require_attempt_match and any(
            candidate_value.get(field) != result.get(field) for field in ("blockers", "ledger")
        ):
            return "candidate_attempt_projection_mismatch"
        candidate_recommendation = candidate_value.get("recommendation")
        result_recommendation = result.get("recommendation")
        if require_source_identity and (
            not isinstance(candidate_recommendation, Mapping)
            or not isinstance(result_recommendation, Mapping)
        ):
            return "candidate_recommendation_identity_missing"
        if isinstance(candidate_recommendation, Mapping) and isinstance(
            result_recommendation, Mapping
        ):
            for field in (
                "result_id",
                "file_hash",
                "content_hash",
                "decision_date",
                "portfolio_id",
            ):
                if candidate_recommendation.get(field) != result_recommendation.get(field):
                    return f"candidate_recommendation_{field}_mismatch"
        if require_source_identity:
            expected_identity = {
                "result_id": value.get("source_result_id"),
                "file_hash": value.get("source_file_hash"),
                "decision_date": value.get("decision_date"),
                "portfolio_id": value.get("portfolio_id", PAPER_PORTFOLIO_ID),
            }
            if not isinstance(candidate_recommendation, Mapping):
                return "candidate_recommendation_identity_missing"
            if any(
                candidate_recommendation.get(field) != expected
                for field, expected in expected_identity.items()
            ):
                return "candidate_source_identity_mismatch"
            for field in (
                "status",
                "decision_date",
                "execution_date",
                "portfolio_id",
                "retryable",
                "late_replay_policy",
                "formal_credit",
                "broker_execution",
            ):
                if candidate_value.get(field) != result.get(field):
                    return f"candidate_{field}_mismatch"
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError):
        return "candidate_unreadable"
    return None


def _validate_optional_candidate_hashes(
    value: Mapping[str, object],
    result: Mapping[object, object],
) -> str | None:
    candidate_hash = value.get("candidate_content_sha256")
    candidate_file_hash = value.get("candidate_file_hash")
    if candidate_hash is None and candidate_file_hash is None:
        return None
    return _validate_required_candidate_hashes(value, result)


def _ledger_readback_matches(
    ledger: Mapping[object, object],
    *,
    recommendation_content_hash: str,
    execution_date: str,
    portfolio_id: str,
    ledger_session: _LedgerReadbackSession | None = None,
) -> bool:
    path_value = ledger.get("path")
    fill_ids_value = ledger.get("fill_ids")
    if not isinstance(path_value, str) or not path_value.strip():
        return False
    if not isinstance(fill_ids_value, list) or not fill_ids_value:
        return False
    fill_ids = [item for item in fill_ids_value if isinstance(item, str) and item]
    if len(fill_ids) != len(fill_ids_value) or len(set(fill_ids)) != len(fill_ids):
        return False
    resolved = Path(path_value).expanduser().resolve()
    if not resolved.is_file():
        return False
    connection: sqlite3.Connection | None = None
    by_id: dict[str, Any]
    try:
        if ledger_session is not None:
            fetched_rows = ledger_session.fetch_fill_rows(resolved, fill_ids)
            if fetched_rows is None or len(fetched_rows) != len(fill_ids):
                return False
            by_id = fetched_rows
        else:
            uri = f"file:{resolved.as_posix()}?mode=ro"
            connection = sqlite3.connect(uri, uri=True)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            placeholders = ",".join("?" for _ in fill_ids)
            rows = connection.execute(
                "SELECT fill_id, order_id, portfolio_id, event_date, source_event_id, "
                "research_only, broker_order_allowed, auto_rebalance_allowed "
                "FROM paper_trade_ledger "
                f"WHERE fill_id IN ({placeholders})",
                tuple(fill_ids),
            ).fetchall()
            if len(rows) != len(fill_ids):
                return False
            by_id = {str(row["fill_id"]): row for row in rows}
        expected_prefix = (
            f"paper-execution:{execution_date}:"
            f"{recommendation_content_hash.replace('sha256:', '')[:16]}:"
        )
        return all(
            fill_id in by_id
            and str(by_id[fill_id]["fill_id"]) == fill_id
            and str(by_id[fill_id]["order_id"])
            == fill_id.replace("paper-execution:", "paper-order:", 1)
            and str(by_id[fill_id]["portfolio_id"]) == portfolio_id
            and str(by_id[fill_id]["event_date"]) == execution_date
            and str(by_id[fill_id]["source_event_id"]) == fill_id
            and fill_id.startswith(expected_prefix)
            and int(by_id[fill_id]["research_only"]) == 1
            and int(by_id[fill_id]["broker_order_allowed"]) == 0
            and int(by_id[fill_id]["auto_rebalance_allowed"]) == 0
            for fill_id in fill_ids
        )
    except (OSError, RuntimeError, sqlite3.Error, ValueError, TypeError):
        return False
    finally:
        if connection is not None:
            connection.close()


def _queue_diagnostic_reason(prefix: str, diagnostics: Sequence[str]) -> str:
    detail = "|".join(diagnostics[:3])
    return prefix if not detail else f"{prefix}:{detail}"


_MISSING_DAILY_OPEN_PATTERN = re.compile(
    r"daily_prices\.open:[0-9]{2,6} is missing"
    r"|daily_prices is missing execution-date open rows:[0-9]{2,6}(?:,[0-9]{2,6})*"
)
_RETRYABLE_SOURCE_ERROR_MARKERS = (
    "paper market DB is missing",
    "paper market read failed:",
    "daily_prices is missing execution-date open rows:",
    "daily_prices is missing market-reference-date close rows:",
    "daily_prices is missing market-reference-date liquidity rows:",
)
_NONRETRYABLE_SOURCE_MARKERS = (
    "future",
    "identity",
    "clock",
    "timing",
    "session was missed",
    "recommendation was frozen",
    "reference price does not match",
    "same-day",
    "same_day",
    "decision date",
    "decision_date",
    "execution date mismatch",
)


def _is_retryable_source_blocker_text(value: str) -> bool:
    lowered = value.casefold()
    if any(marker in lowered for marker in _NONRETRYABLE_SOURCE_MARKERS):
        return False
    # 已存在交易日列但官方 open 尚未發布，與缺整列使用同一有界重試契約。
    if _MISSING_DAILY_OPEN_PATTERN.fullmatch(value):
        return True
    return any(marker.casefold() in lowered for marker in _RETRYABLE_SOURCE_ERROR_MARKERS)


def _is_retryable_source_error(error: BaseException) -> bool:
    """Classify only late/missing market source errors as retryable.

    A malformed recommendation, a clock/session violation, a price mismatch or
    any other contract error remains terminal.  This narrow list is what lets
    the 15:05 failed attempt be retried at 21:00 without turning a bad source
    into a perpetually pending queue item.
    """

    return _is_retryable_source_blocker_text(str(error))


def _has_retryable_source_blocker(result: Mapping[object, object]) -> bool:
    blockers = result.get("blockers")
    if not isinstance(blockers, list) or not blockers:
        return False
    # Every blocker must belong to the same retryable source class.  In
    # particular, a missing row combined with a future/identity/timing error
    # cannot be downgraded to a pending retry by matching only one string.
    return all(
        isinstance(blocker, str) and _is_retryable_source_blocker_text(blocker)
        for blocker in blockers
    )


def _has_retryable_waiting_blocker(result: Mapping[object, object]) -> bool:
    blockers = result.get("blockers")
    if not isinstance(blockers, list) or not blockers:
        return False
    allowed_prefixes = (
        "paper_execution_waiting_for_next_session_open:",
        "paper_execution_waiting_for_delayed_eod_source:",
    )
    return all(
        isinstance(blocker, str)
        and blocker.startswith(allowed_prefixes)
        for blocker in blockers
    )


def _missing_open_source(result: Mapping[str, object]) -> str | None:
    """只辨識無入帳跡象的當日開盤缺件，保留其他核驗失敗的原守衛。"""

    blockers = result.get("blockers")
    ledger = result.get("ledger")
    if (
        result.get("status") != "blocked"
        or result.get("append_requested") is not True
        or result.get("formal_credit") is not False
        or result.get("broker_execution") is not False
        or result.get("late_replay_policy") != "no_historical_backfill_pending_session_missed"
        or not isinstance(blockers, list) or len(blockers) != 1
        or not isinstance(blockers[0], str)
    ):
        return None
    blocker = blockers[0]
    if isinstance(ledger, Mapping) and (
        ledger.get("appended") is False and ledger.get("readback_verified") is False
        and (
            blocker == "paper_event_source_capture_missing_durable_manifest"
            or re.fullmatch(
                r"paper_event_source_binding_failed:PaperEventSourceCaptureError:"
                r"Paper fill stock not present in capture:[0-9A-Z]{4,8}", blocker
            )
        )
    ):
        return "capture"
    if ledger is None and _MISSING_DAILY_OPEN_PATTERN.fullmatch(blocker):
        return "daily_prices"
    return None


def _missing_open_expired(prior: Mapping[str, object], *, observed: datetime) -> bool:
    result = prior.get("result")
    if (
        not isinstance(result, Mapping) or prior.get("append_requested") is not True
        or prior.get("ledger") != result.get("ledger")
    ):
        return False
    source = _missing_open_source(result)
    if source is None:
        return False
    execution_day = _strict_date(prior.get("execution_date"), "execution_date")
    prior_at = _aware_datetime(prior.get("recorded_at"), "prior.recorded_at")
    if prior_at > observed or prior_at.astimezone(TAIPEI).date() != execution_day:
        return False
    if source == "capture":
        return observed >= datetime.combine(execution_day, TAIWAN_PAPER_OPEN_CAPTURE_END, tzinfo=TAIPEI)
    return observed.astimezone(TAIPEI).date() > execution_day


def _operational_queue_state(result: Mapping[str, object]) -> str:
    status = str(result.get("status") or "unknown")
    if status == "no_trade_required_candidate":
        return "processed"
    if status == "machine_verified_candidate":
        ledger = result.get("ledger")
        if isinstance(ledger, Mapping) and ledger.get("appended") is True:
            return "processed"
        return "candidate_only_pending_append"
    if status.startswith("waiting_"):
        return "pending_execution"
    if status == "blocked" and result.get("retryable") is True:
        return "pending_execution"
    if _missing_open_source(result) == "capture":
        return "pending_execution"
    if status == "skipped_no_pending_recommendation":
        return "skipped"
    return "failed"


def next_proven_trading_day(
    start_date: date,
    *,
    market_db: Path,
    calendar: OfficialTradingCalendar | None = None,
    horizon_days: int = 10,
) -> dict[str, object]:
    """只沿官方 evidence 尋找下一個開市日，不以 weekday 猜測。"""

    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or not 1 <= horizon_days <= 31:
        raise PaperExecutionProducerError("horizon_days must be an integer between 1 and 31")
    for offset in range(1, horizon_days + 1):
        candidate = start_date + timedelta(days=offset)
        projection, blocker = _calendar_evidence(
            market_db,
            target_date=candidate,
            calendar=calendar,
        )
        if projection.get("is_trading_day") is True:
            return {
                "status": "ready",
                "date": candidate.isoformat(),
                "calendar": projection,
            }
        if projection.get("is_trading_day") is None:
            return {
                "status": "blocked",
                "date": None,
                "calendar": projection,
                "reason": blocker or "next_official_trading_day_unproven",
            }
    return {
        "status": "blocked",
        "date": None,
        "calendar": None,
        "reason": "next_official_trading_day_not_found_in_bounded_horizon",
    }


def _next_day_projection(
    start_date: date,
    market_db: Path,
    *,
    calendar: OfficialTradingCalendar | None,
) -> dict[str, object]:
    try:
        return next_proven_trading_day(
            start_date,
            market_db=market_db,
            calendar=calendar,
        )
    except Exception as error:  # noqa: BLE001 - status must remain structured
        return {
            "status": "blocked",
            "date": None,
            "reason": f"next_official_trading_day_unproven:{type(error).__name__}:{error}",
        }


def latest_proven_market_session_on_or_before(
    target_date: date,
    *,
    market_db: Path,
    calendar: OfficialTradingCalendar | None = None,
    horizon_days: int = 31,
) -> dict[str, object]:
    """以官方 evidence 找到 target date 當日或之前最近的交易 session。

    recommendation 的 decision date 可以落在週末或休市日。此時市場 reference
    必須綁定實際有官方資料的上一 session，不能把 decision date 的自然日直接
    當成 ``daily_prices`` 日期，也不能用 weekday 規則猜測。遇到未知日曆時
    保持 blocked，直到較早日期有可重驗的官方日曆／本地 market_indices 證據。
    """

    if isinstance(horizon_days, bool) or not isinstance(horizon_days, int) or not 1 <= horizon_days <= 31:
        raise PaperExecutionProducerError("horizon_days must be an integer between 1 and 31")
    evidence: list[dict[str, object]] = []
    for offset in range(horizon_days):
        candidate = target_date - timedelta(days=offset)
        projection, blocker = _calendar_evidence(
            market_db,
            target_date=candidate,
            calendar=calendar,
        )
        evidence.append(projection)
        if projection.get("is_trading_day") is True:
            return {
                "status": "ready",
                "date": candidate.isoformat(),
                "calendar": projection,
                "evidence": evidence,
                "reason": "latest_proven_official_session_on_or_before_decision_date",
            }
        # False is a proven closed day (weekend or official holiday), so it is
        # safe to continue backwards. Unknown cannot establish that no trading
        # session lies between the selected date and the decision date.
        if projection.get("is_trading_day") is None:
            return {
                "status": "blocked",
                "date": None,
                "calendar": projection,
                "evidence": evidence,
                "reason": blocker or "market_reference_session_unproven",
            }
    return {
        "status": "blocked",
        "date": None,
        "calendar": None,
        "evidence": evidence,
        "reason": "market_reference_session_not_found_in_bounded_horizon",
    }


def _reference_day_projection(
    target_date: date,
    market_db: Path,
    *,
    calendar: OfficialTradingCalendar | None,
) -> dict[str, object]:
    try:
        return latest_proven_market_session_on_or_before(
            target_date,
            market_db=market_db,
            calendar=calendar,
        )
    except Exception as error:  # noqa: BLE001 - status must remain structured
        return {
            "status": "blocked",
            "date": None,
            "calendar": None,
            "reason": f"market_reference_session_unproven:{type(error).__name__}:{error}",
        }


def _load_recommendation(
    path: Path,
    *,
    observed: datetime,
    _raw_bytes: bytes | None = None,
) -> _Recommendation:
    resolved = path.expanduser().resolve()
    if _raw_bytes is None and not resolved.is_file():
        raise PaperExecutionProducerError("paper recommendation source file is missing")
    raw = resolved.read_bytes() if _raw_bytes is None else _raw_bytes
    file_hash = _sha256_bytes(raw)
    try:
        payload_value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise PaperExecutionProducerError("paper recommendation JSON is invalid") from error
    if not isinstance(payload_value, Mapping):
        raise PaperExecutionProducerError("paper recommendation must be a JSON object")
    payload = {str(key): value for key, value in payload_value.items()}
    result_id = _required_text(payload.get("result_id"), "recommendation.result_id")
    created_at = _aware_datetime(payload.get("created_at"), "recommendation.created_at")
    if created_at > observed:
        raise PaperExecutionProducerError("recommendation created_at is after current wall clock")
    config_value = payload.get("config")
    if not isinstance(config_value, Mapping):
        raise PaperExecutionProducerError("recommendation.config is missing")
    config = {str(key): value for key, value in config_value.items()}
    safety_value = config.get("safety_boundary")
    if not isinstance(safety_value, Mapping):
        raise PaperExecutionProducerError("recommendation safety_boundary is missing")
    safety = {str(key): value for key, value in safety_value.items()}
    expected_false = ("confirm", "writes_evidence_db", "auto_trading", "lifecycle_action")
    if config.get("research_only") is not True:
        raise PaperExecutionProducerError("recommendation is not research_only")
    for field_name in expected_false:
        if safety.get(field_name) is not False:
            raise PaperExecutionProducerError(
                f"recommendation safety boundary is not disabled:{field_name}"
            )
    created_taipei_date = created_at.astimezone(TAIPEI).date()
    configured_date = _optional_date(config.get("decision_date"), "recommendation.config.decision_date")
    decision_date = configured_date or created_taipei_date
    if decision_date != created_taipei_date:
        raise PaperExecutionProducerError(
            "recommendation decision_date does not match created_at natural date"
        )
    observed_taipei_date = observed.astimezone(TAIPEI).date()
    if decision_date > observed_taipei_date:
        raise PaperExecutionProducerError(
            "recommendation is for a future natural day"
        )
    rows_value = payload.get("recommendations")
    if not isinstance(rows_value, list) or not rows_value:
        raise PaperExecutionProducerError("recommendation contains no candidates")
    max_positions = _positive_int(config.get("top_n"), "recommendation.config.top_n", default=8)
    max_positions = min(max_positions, 8)
    candidates: list[PortfolioConstructionCandidate] = []
    seen: set[str] = set()
    for raw_row in rows_value[:max_positions]:
        if not isinstance(raw_row, Mapping):
            raise PaperExecutionProducerError("recommendation row is invalid")
        symbol = _stock_code(raw_row.get("證券代號"))
        if symbol in seen:
            raise PaperExecutionProducerError(f"recommendation symbol is duplicated:{symbol}")
        seen.add(symbol)
        row_date = _optional_date(raw_row.get("eligible_universe_date"), "recommendation row date")
        if row_date is not None and row_date != decision_date:
            raise PaperExecutionProducerError(
                f"recommendation row is outside decision date:{symbol}"
            )
        score = _finite_decimal(raw_row.get("總分"), f"recommendation score:{symbol}")
        if score < 0 or score > Decimal("100"):
            raise PaperExecutionProducerError(f"recommendation score is outside 0..100:{symbol}")
        reference = _finite_decimal(
            raw_row.get("收盤價"),
            f"recommendation reference price:{symbol}",
        ).quantize(MONEY_QUANTUM)
        if reference <= 0:
            raise PaperExecutionProducerError(f"recommendation reference price is invalid:{symbol}")
        candidates.append(
            PortfolioConstructionCandidate(
                stock_code=symbol,
                stock_name=str(raw_row.get("證券名稱") or "").strip() or symbol,
                score_bp=int((score * Decimal("100")).to_integral_value(rounding=ROUND_HALF_UP)),
                reference_price=reference,
                metadata={"sector": str(raw_row.get("產業") or "")},
            )
        )
    if not candidates:
        raise PaperExecutionProducerError("recommendation has no usable candidate")
    content_hash = _payload_hash(payload)
    portfolio_value = config.get("portfolio_id", PAPER_PORTFOLIO_ID)
    portfolio_id = _required_text(portfolio_value, "recommendation.config.portfolio_id")
    if portfolio_id != PAPER_PORTFOLIO_ID:
        raise PaperExecutionProducerError(
            "recommendation portfolio identity is not supported:" + portfolio_id
        )
    profile_id = config.get("profile_id")
    profile_text = None if profile_id is None else str(profile_id)
    config_projection: dict[str, object] = {
        "research_only": True,
        "safety_boundary": {field: False for field in expected_false},
        "portfolio_id": portfolio_id,
        "profile_id": profile_text,
        "configured_decision_date": decision_date.isoformat(),
        "formal_credit": False,
        "source_result_id": result_id,
    }
    return _Recommendation(
        path=resolved,
        file_hash=file_hash,
        content_hash=content_hash,
        result_id=result_id,
        portfolio_id=portfolio_id,
        profile_id=profile_text,
        created_at=created_at,
        decision_date=decision_date,
        candidates=tuple(candidates),
        raw_count=len(rows_value),
        config_projection=config_projection,
    )


def _load_clock_projection(path: Path, *, decision_date: date) -> dict[str, object]:
    """讀取既有 clock 作 lineage；不把 Paper profile 升格為 Formal。"""

    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise PaperExecutionProducerError("optional formal clock manifest is missing")
    raw = resolved.read_bytes()
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as error:
        raise PaperExecutionProducerError("optional formal clock manifest is invalid") from error
    if not isinstance(value, Mapping):
        raise PaperExecutionProducerError("optional formal clock manifest must be an object")
    payload = {str(key): item for key, item in value.items()}
    activation = _strict_date(
        payload.get("activation_trading_day"),
        "clock.activation_trading_day",
    )
    if activation > decision_date:
        raise PaperExecutionProducerError("clock activation day is after Paper decision date")
    for field_name in ("historical_backfill_claimed", "real_money", "broker_execution"):
        if payload.get(field_name) is not False:
            raise PaperExecutionProducerError(
                f"clock safety boundary is invalid:{field_name}"
            )
    declared_hash = payload.get("manifest_hash")
    return {
        "path": str(resolved),
        "file_hash": _sha256_bytes(raw),
        "declared_manifest_hash": None if declared_hash is None else str(declared_hash),
        "clock_id": _required_text(payload.get("clock_id"), "clock.clock_id"),
        "activation_trading_day": activation.isoformat(),
        "strategy_version": payload.get("strategy_version"),
        "policy_version": payload.get("policy_version"),
        "formal_credit": False,
        "binding": "lineage_only_paper_profile_not_formal_authorization",
    }


def _load_prior_state(
    path: Path,
    *,
    execution_date: date,
    ledger_db: Path | None = None,
    allow_existing_execution_snapshot: bool = False,
) -> _State:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise PaperExecutionProducerError("paper snapshot state DB is missing")
    before_hash = _file_sha256(resolved)
    uri = f"file:{resolved.as_posix()}?mode=ro"
    connection: sqlite3.Connection | None = None
    execution_snapshot_exists = False
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        _require_table_columns(
            connection,
            "paper_portfolio_snapshots",
            {"snapshot_id", "portfolio_id", "decision_date", "source_result_id", "cash", "total_value"},
        )
        _require_table_columns(
            connection,
            "paper_portfolio_positions",
            {"snapshot_id", "stock_code", "quantity", "mark_price", "market_value", "weight_bp"},
        )
        headers = connection.execute(
            "SELECT snapshot_id, portfolio_id, decision_date, source_result_id, cash, total_value "
            "FROM paper_portfolio_snapshots ORDER BY decision_date, snapshot_id"
        ).fetchall()
        if not headers:
            raise PaperExecutionProducerError("paper snapshot state DB is empty")
        parsed_headers: list[tuple[sqlite3.Row, date]] = []
        seen_dates: set[date] = set()
        for row in headers:
            row_date = _strict_date(row["decision_date"], "paper snapshot decision_date")
            if row_date in seen_dates:
                raise PaperExecutionProducerError(
                    f"paper snapshot has duplicate decision date:{row_date.isoformat()}"
                )
            seen_dates.add(row_date)
            parsed_headers.append((row, row_date))
        if any(row_date > execution_date for _, row_date in parsed_headers):
            raise PaperExecutionProducerError("paper snapshot contains a future decision date")
        execution_snapshot_exists = any(
            row_date == execution_date for _, row_date in parsed_headers
        )
        if execution_snapshot_exists and not allow_existing_execution_snapshot:
            raise PaperExecutionProducerError(
                "paper snapshot for execution date already exists; caller must explicitly permit append-only preopen reuse"
            )
        eligible = [(row, row_date) for row, row_date in parsed_headers if row_date < execution_date]
        if not eligible:
            raise PaperExecutionProducerError("paper snapshot has no prior natural-day state")
        row, row_date = eligible[-1]
        snapshot_id = _required_text(row["snapshot_id"], "paper snapshot.snapshot_id")
        portfolio_id = _required_text(row["portfolio_id"], "paper snapshot.portfolio_id")
        if portfolio_id != PAPER_PORTFOLIO_ID:
            raise PaperExecutionProducerError("paper snapshot portfolio identity is invalid")
        source_result_id = _required_text(row["source_result_id"], "paper snapshot.source_result_id")
        cash = _nonnegative_decimal(row["cash"], "paper snapshot.cash")
        total_value = _nonnegative_decimal(row["total_value"], "paper snapshot.total_value")
        position_rows = connection.execute(
            "SELECT stock_code, quantity, mark_price, market_value, weight_bp "
            "FROM paper_portfolio_positions WHERE snapshot_id = ? ORDER BY stock_code",
            (snapshot_id,),
        ).fetchall()
        positions: list[_Position] = []
        seen_symbols: set[str] = set()
        for item in position_rows:
            symbol = _stock_code(item["stock_code"])
            if symbol in seen_symbols:
                raise PaperExecutionProducerError(f"paper snapshot position duplicated:{symbol}")
            seen_symbols.add(symbol)
            quantity = _nonnegative_int(item["quantity"], "paper snapshot.quantity")
            mark_price = _nonnegative_decimal(item["mark_price"], "paper snapshot.mark_price")
            market_value = _nonnegative_decimal(item["market_value"], "paper snapshot.market_value")
            weight_bp = _nonnegative_int(item["weight_bp"], "paper snapshot.weight_bp")
            if weight_bp > 10000:
                raise PaperExecutionProducerError("paper snapshot.weight_bp is outside 0..10000")
            positions.append(
                _Position(
                    stock_code=symbol,
                    quantity=quantity,
                    mark_price=mark_price,
                    market_value=market_value,
                )
            )
        expected_total = quantize_money(cash + sum((item.market_value for item in positions), Decimal("0")))
        if quantize_money(total_value) != expected_total:
            raise PaperExecutionProducerError("paper snapshot cash and positions do not reconcile")
        state_payload: dict[str, object] = {
            "snapshot_id": snapshot_id,
            "portfolio_id": portfolio_id,
            "decision_date": row_date.isoformat(),
            "source_result_id": source_result_id,
            "cash": str(cash),
            "total_value": str(total_value),
            "positions": [
                {
                    "stock_code": item.stock_code,
                    "quantity": item.quantity,
                    "mark_price": str(item.mark_price),
                    "market_value": str(item.market_value),
                }
                for item in positions
            ],
        }
        connection.commit()
    except PaperExecutionProducerError:
        if connection is not None:
            connection.rollback()
        raise
    except sqlite3.Error as error:
        if connection is not None:
            connection.rollback()
        raise PaperExecutionProducerError(
            f"paper snapshot read failed:{type(error).__name__}:{error}"
        ) from error
    finally:
        if connection is not None:
            connection.close()
    after_hash = _file_sha256(resolved)
    if before_hash != after_hash:
        raise PaperExecutionProducerError("paper snapshot DB changed during read")
    effective_cash = cash
    effective_total = total_value
    effective_positions = tuple(positions)
    ledger_event_ids: tuple[str, ...] = ()
    ledger_projection: dict[str, object] | None = None
    if ledger_db is not None:
        (
            effective_cash,
            effective_total,
            effective_positions,
            ledger_event_ids,
            ledger_projection,
        ) = _apply_prior_paper_fills(
            ledger_db,
            portfolio_id=portfolio_id,
            after_date=row_date,
            before_date=execution_date,
            initial_cash=cash,
            initial_total=total_value,
            initial_positions=effective_positions,
        )
    state_payload = {
        "snapshot_id": snapshot_id,
        "portfolio_id": portfolio_id,
        "decision_date": row_date.isoformat(),
        "source_result_id": source_result_id,
        "cash": str(effective_cash),
        "total_value": str(effective_total),
        "positions": [
            {
                "stock_code": item.stock_code,
                "quantity": item.quantity,
                "mark_price": str(item.mark_price),
                "market_value": str(item.market_value),
            }
            for item in effective_positions
        ],
        "ledger_event_ids": list(ledger_event_ids),
        "ledger_projection": ledger_projection,
    }
    return _State(
        snapshot_id=snapshot_id,
        portfolio_id=portfolio_id,
        decision_date=row_date,
        source_result_id=source_result_id,
        cash=effective_cash,
        total_value=effective_total,
        positions=effective_positions,
        content_hash=_payload_hash(state_payload),
        file_hash=before_hash,
        ledger_event_ids=ledger_event_ids,
        execution_snapshot_exists=execution_snapshot_exists,
    )


def _apply_prior_paper_fills(
    path: Path,
    *,
    portfolio_id: str,
    after_date: date,
    before_date: date,
    initial_cash: Decimal,
    initial_total: Decimal,
    initial_positions: tuple[_Position, ...],
    exclude_fill_ids: frozenset[str] = frozenset(),
) -> tuple[
    Decimal,
    Decimal,
    tuple[_Position, ...],
    tuple[str, ...],
    dict[str, object] | None,
]:
    """將 snapshot 後、execution 前已 append 的 Paper fills 投影成期初狀態。

    Snapshot 是台北 08:30 的 preopen T-1 mark；成交事件是獨立的 T+1
    session-open transition。事件日與 snapshot 同日代表該日盤後追加的
    postfill transition，下一個 execution session 必須納入，因此下界是
    inclusive、上界是 exclusive。此 projection 只讀既有 ledger，讓下一個
    自然日不會重新以舊 snapshot 重複建立相同成交。沒有 ledger 檔案時保持原狀；
    有檔案但 schema／來源不受控時 fail closed。
    """

    resolved = path.expanduser().resolve()
    if not resolved.exists():
        return initial_cash, initial_total, initial_positions, (), None
    if not resolved.is_file():
        raise PaperExecutionProducerError("paper fill ledger path is not a file")
    before_hash = _file_sha256(resolved)
    uri = f"file:{resolved.as_posix()}?mode=ro"
    connection: sqlite3.Connection | None = None
    rows: list[sqlite3.Row] = []
    columns: tuple[str, ...] = ()
    try:
        connection = sqlite3.connect(uri, uri=True)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        columns = _table_columns(connection, "paper_trade_ledger")
        required = {
            "schema_version",
            "fill_id",
            "order_id",
            "portfolio_id",
            "event_date",
            "stock_code",
            "side",
            "requested_quantity",
            "filled_quantity",
            "reference_price",
            "fill_price",
            "commission",
            "tax",
            "slippage_cost",
            "turnover_bp",
            "execution_gap_bp",
            "status",
            "source_event_id",
            "override_reason",
            "source_type",
            "research_only",
            "broker_order_allowed",
            "auto_rebalance_allowed",
        }
        if not required.issubset(set(columns)):
            raise PaperExecutionProducerError(
                "paper fill ledger state projection schema is incomplete"
            )
        rows = connection.execute(
            "SELECT * FROM paper_trade_ledger "
            "WHERE portfolio_id = ? AND event_date >= ? AND event_date < ? "
            "ORDER BY event_date, fill_id",
            (portfolio_id, after_date.isoformat(), before_date.isoformat()),
        ).fetchall()
        connection.commit()
    except PaperExecutionProducerError:
        if connection is not None:
            connection.rollback()
        raise
    except sqlite3.Error as error:
        if connection is not None:
            connection.rollback()
        raise PaperExecutionProducerError(
            f"paper fill ledger read failed:{type(error).__name__}:{error}"
        ) from error
    finally:
        if connection is not None:
            connection.close()
    after_hash = _file_sha256(resolved)
    if before_hash != after_hash:
        raise PaperExecutionProducerError("paper fill ledger changed during read")

    cash = quantize_money(initial_cash)
    quantities = {item.stock_code: item.quantity for item in initial_positions}
    marks = {item.stock_code: item.mark_price for item in initial_positions}
    event_ids: list[str] = []
    for row in rows:
        fill = _paper_fill_from_row(row)
        if fill.fill_id in exclude_fill_ids:
            continue
        if fill.source_type not in {
            PAPER_EXECUTION_SOURCE_TYPE,
            *PAPER_EXECUTION_LEGACY_SOURCE_TYPES,
        }:
            raise PaperExecutionProducerError(
                "paper fill ledger has unsupported state transition source"
                f":{fill.source_type}"
            )
        event_date = _strict_date(fill.event_date, "paper fill ledger.event_date")
        if not after_date <= event_date < before_date:
            raise PaperExecutionProducerError("paper fill ledger event is outside state window")
        event_ids.append(fill.fill_id)
        if fill.filled_quantity == 0:
            continue
        if fill.filled_quantity % PAPER_BOARD_LOT != 0:
            raise PaperExecutionProducerError(
                f"paper fill is not board-lot aligned:{fill.fill_id}"
            )
        quantity = fill.filled_quantity
        current = quantities.get(fill.stock_code, 0)
        gross = fill.gross_amount
        # fill_price 已含 tick slippage；slippage_cost 僅作歸因，不能再次
        # 從現金結算扣除。實付現金是 gross + commission + tax。
        settlement_cost = fill.commission + fill.tax
        if fill.side == "buy":
            quantities[fill.stock_code] = current + quantity
            cash = quantize_money(cash - gross - settlement_cost)
        elif fill.side == "sell":
            if quantity > current:
                raise PaperExecutionProducerError(
                    f"paper fill sells more than projected holding:{fill.fill_id}"
                )
            quantities[fill.stock_code] = current - quantity
            cash = quantize_money(cash + gross - settlement_cost)
        else:  # pragma: no cover - PaperTradeFill validates this
            raise PaperExecutionProducerError("paper fill side is invalid")
        if fill.fill_price is not None:
            marks[fill.stock_code] = fill.fill_price
    if cash < Decimal("0"):
        raise PaperExecutionProducerError("paper fill ledger projection cash is negative")
    positions = tuple(
        _Position(
            stock_code=symbol,
            quantity=quantity,
            mark_price=marks[symbol],
            market_value=quantize_money(marks[symbol] * Decimal(quantity)),
        )
        for symbol, quantity in sorted(quantities.items())
        if quantity > 0
    )
    total = quantize_money(
        cash + sum((item.market_value for item in positions), Decimal("0"))
    )
    if total <= Decimal("0"):
        raise PaperExecutionProducerError("paper fill ledger projection total value is invalid")
    projection = {
        "path": str(resolved),
        "mode": "ro/query_only",
        "file_hash": before_hash,
        "after_snapshot_date": after_date.isoformat(),
        "before_execution_date": before_date.isoformat(),
        "event_count": len(event_ids),
        "event_ids": event_ids,
        "source_type": PAPER_EXECUTION_SOURCE_TYPE,
    }
    return cash, total, positions, tuple(event_ids), projection


def _apply_same_day_paper_fills(
    state: _State,
    *,
    ledger_db: Path | None,
    execution_date: date,
    exclude_fill_ids: frozenset[str],
) -> _State:
    """Project prior same-session fills into a retry's policy state.

    The normal snapshot projection intentionally stops before the execution
    date.  EOD policy evaluation has a stronger observation boundary: rows
    already persisted on that same date are available.  Exact rows belonging
    to the current recommendation are excluded by their deterministic fill
    identity so a retry remains idempotent; every other valid row changes the
    cash/position basis used by the next candidate.
    """

    if ledger_db is None or not ledger_db.exists():
        return state
    next_day = execution_date + timedelta(days=1)
    (
        cash,
        total,
        positions,
        event_ids,
        projection,
    ) = _apply_prior_paper_fills(
        ledger_db,
        portfolio_id=state.portfolio_id,
        after_date=execution_date,
        before_date=next_day,
        initial_cash=state.cash,
        initial_total=state.total_value,
        initial_positions=state.positions,
        exclude_fill_ids=exclude_fill_ids,
    )
    if not event_ids:
        return state
    all_event_ids = tuple((*state.ledger_event_ids, *event_ids))
    state_payload = {
        "snapshot_id": state.snapshot_id,
        "portfolio_id": state.portfolio_id,
        "decision_date": state.decision_date.isoformat(),
        "source_result_id": state.source_result_id,
        "cash": str(cash),
        "total_value": str(total),
        "positions": [
            {
                "stock_code": item.stock_code,
                "quantity": item.quantity,
                "mark_price": str(item.mark_price),
                "market_value": str(item.market_value),
            }
            for item in positions
        ],
        "ledger_event_ids": list(all_event_ids),
        "same_day_projection": projection,
    }
    return _State(
        snapshot_id=state.snapshot_id,
        portfolio_id=state.portfolio_id,
        decision_date=state.decision_date,
        source_result_id=state.source_result_id,
        cash=cash,
        total_value=total,
        positions=positions,
        content_hash=_payload_hash(state_payload),
        file_hash=state.file_hash,
        ledger_event_ids=all_event_ids,
        execution_snapshot_exists=state.execution_snapshot_exists,
    )


def _market_file_stat(info: os.stat_result) -> tuple[int, int, int, int, int]:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _market_file_change_time(stream: BinaryIO, info: os.stat_result) -> int | None:
    if os.name != "nt":
        return info.st_ctime_ns or None

    # Windows 的 st_ctime 是建立時間。改從同一檔案 handle 讀真正的 ChangeTime。
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class FileBasicInfo(ctypes.Structure):
        _fields_ = (
            ("creation_time", ctypes.c_longlong),
            ("last_access_time", ctypes.c_longlong),
            ("last_write_time", ctypes.c_longlong),
            ("change_time", ctypes.c_longlong),
            ("attributes", wintypes.DWORD),
        )

    get_info = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandleEx
    get_info.argtypes = (
        wintypes.HANDLE, wintypes.INT, ctypes.POINTER(FileBasicInfo), wintypes.DWORD,
    )
    get_info.restype = wintypes.BOOL
    basic = FileBasicInfo()
    file_basic_info_class = 0
    if not get_info(
        msvcrt.get_osfhandle(stream.fileno()),
        file_basic_info_class,
        ctypes.byref(basic),
        ctypes.sizeof(basic),
    ):
        return None
    if not basic.change_time:
        return None
    windows_to_unix_epoch_100ns = 116_444_736_000_000_000
    return (int(basic.change_time) - windows_to_unix_epoch_100ns) * 100


@contextmanager
def _market_read_transaction(path: Path) -> Iterator[tuple[sqlite3.Connection, str]]:
    uri = f"file:{path.as_posix()}?mode=ro"
    with path.open("rb") as stream, closing(sqlite3.connect(uri, uri=True)) as connection:
        initial_stat = os.fstat(stream.fileno())
        initial_signature = _market_file_stat(initial_stat)
        change_time = _market_file_change_time(stream, initial_stat)
        if initial_signature != _market_file_stat(path.stat()):
            raise PaperExecutionProducerError("paper market DB changed during read")
        # 剛變動的檔案可能與下一次寫入落在同一個檔案時間刻度。
        rehash_at_end = (
            change_time is None
            or change_time >= time_ns() - _MARKET_FILE_CHANGE_GUARD_NS
            or not initial_stat.st_ino
        )

        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        # 同一連線跨交易比較，才能偵測僅寫入 WAL 的提交。
        data_version = connection.execute("PRAGMA main.data_version").fetchone()[0]
        file_hash = _stream_sha256(stream)
        connection.execute("BEGIN")
        yield connection, file_hash
        connection.commit()

        if rehash_at_end:
            if _file_sha256(path) != file_hash:
                raise PaperExecutionProducerError("paper market DB changed during read")

        final_stat = os.fstat(stream.fileno())
        try:
            current_signature = _market_file_stat(path.stat())
        except FileNotFoundError as error:
            raise PaperExecutionProducerError("paper market DB changed during read") from error
        if (
            initial_signature != current_signature
            or initial_signature != _market_file_stat(final_stat)
            or change_time != _market_file_change_time(stream, final_stat)
            or data_version != connection.execute("PRAGMA main.data_version").fetchone()[0]
        ):
            raise PaperExecutionProducerError("paper market DB changed during read")


def _load_market(
    path: Path,
    *,
    reference_date: date,
    execution_date: date,
    symbols: Sequence[str],
    reference_prices: Mapping[str, Decimal],
) -> _Market:
    resolved = path.expanduser().resolve()
    if not resolved.is_file():
        raise PaperExecutionProducerError("paper market DB is missing")
    if not symbols:
        raise PaperExecutionProducerError("paper execution symbol universe is empty")
    if reference_date >= execution_date:
        raise PaperExecutionProducerError(
            "market reference date must be before execution date"
        )
    date_keys = tuple(
        dict.fromkeys(
            (
                reference_date.isoformat(),
                reference_date.strftime("%Y%m%d"),
                execution_date.isoformat(),
                execution_date.strftime("%Y%m%d"),
            )
        )
    )
    placeholders = ",".join("?" for _ in symbols)
    date_placeholders = ",".join("?" for _ in date_keys)
    rows: list[dict[str, object]] = []
    prices: dict[str, Decimal] = {}
    volumes: dict[str, int] = {}
    prior_closes: dict[str, Decimal] = {}
    rows_by_date_symbol: dict[tuple[date, str], dict[str, object]] = {}
    columns: tuple[str, ...] = ()
    try:
        with _market_read_transaction(resolved) as (connection, file_hash):
            columns = _table_columns(connection, "daily_prices")
            required = {"日期", "證券代號", "收盤價", "開盤價", "成交股數"}
            if not required.issubset(columns):
                raise PaperExecutionProducerError("daily_prices required columns are missing")
            selected = connection.execute(
                f'SELECT * FROM "daily_prices" WHERE "日期" IN ({date_placeholders}) '
                f'AND "證券代號" IN ({placeholders})',
                (*date_keys, *symbols),
            ).fetchall()
            date_index = columns.index("日期")
            symbol_index = columns.index("證券代號")
            close_index = columns.index("收盤價")
            open_index = columns.index("開盤價")
            volume_index = columns.index("成交股數")
            for row in selected:
                row_date = _strict_date(row[date_index], "daily_prices.日期")
                symbol = _stock_code(row[symbol_index])
                if row_date not in {reference_date, execution_date}:
                    raise PaperExecutionProducerError("daily_prices row is outside T+1 source window")
                key = (row_date, symbol)
                if key in rows_by_date_symbol:
                    raise PaperExecutionProducerError(
                        f"daily_prices has duplicate source row:{row_date.isoformat()}:{symbol}"
                    )
                row_payload = {
                    str(column): _json_scalar(row[index])
                    for index, column in enumerate(columns)
                }
                rows_by_date_symbol[key] = row_payload
                if row_date == reference_date:
                    liquidity_volume = _nonnegative_int(
                        row[volume_index],
                        f"daily_prices.reference_volume:{symbol}",
                    )
                    if liquidity_volume <= 0:
                        raise PaperExecutionProducerError(
                            f"daily_prices reference volume is unavailable:{symbol}"
                        )
                    # 成交量上限只能使用 reference session 收盤前已可取得的量。
                    # execution 日完整 EOD 成交股數在開盤時尚不存在，不能回看作為 cap。
                    volumes[symbol] = liquidity_volume
                    if symbol in reference_prices:
                        close = _finite_decimal(
                            row[close_index], f"daily_prices.reference_close:{symbol}"
                        ).quantize(MONEY_QUANTUM)
                        if close <= 0:
                            raise PaperExecutionProducerError(
                                f"daily_prices reference close is invalid:{symbol}"
                            )
                        prior_closes[symbol] = close
                if row_date == execution_date:
                    opening = _finite_decimal(
                        row[open_index], f"daily_prices.open:{symbol}"
                    ).quantize(MONEY_QUANTUM)
                    if opening <= 0:
                        raise PaperExecutionProducerError(
                            f"daily_prices execution open is invalid:{symbol}"
                        )
                    prices[symbol] = opening
    except sqlite3.Error as error:
        raise PaperExecutionProducerError(
            f"paper market read failed:{type(error).__name__}:{error}"
        ) from error
    missing = sorted(set(symbols) - set(prices))
    if missing:
        raise PaperExecutionProducerError("daily_prices is missing execution-date open rows:" + ",".join(missing))
    missing_prior = sorted(set(reference_prices) - set(prior_closes))
    if missing_prior:
        raise PaperExecutionProducerError(
            "daily_prices is missing market-reference-date close rows:" + ",".join(missing_prior)
        )
    missing_liquidity = sorted(set(symbols) - set(volumes))
    if missing_liquidity:
        raise PaperExecutionProducerError(
            "daily_prices is missing market-reference-date liquidity rows:"
            + ",".join(missing_liquidity)
        )
    mismatched = sorted(
        symbol
        for symbol, expected in reference_prices.items()
        if symbol not in prior_closes
        or prior_closes[symbol] != expected.quantize(MONEY_QUANTUM)
    )
    if mismatched:
        raise PaperExecutionProducerError(
            "recommendation reference price does not match official market-reference-date close:"
            + ",".join(mismatched)
        )
    rows = [rows_by_date_symbol[key] for key in sorted(rows_by_date_symbol)]
    content = {
        "table": "daily_prices",
        "market_reference_date": reference_date.isoformat(),
        "execution_date": execution_date.isoformat(),
        "execution_price_field": "開盤價",
        "market_reference_price_field": "收盤價",
        "columns": list(columns),
        "rows": rows,
    }
    return _Market(
        date=execution_date,
        prices=prices,
        reference_date=reference_date,
        volumes=volumes,
        rows=tuple(rows),
        columns=columns,
        content_hash=_payload_hash(content),
        file_hash=file_hash,
    )


def _evaluate_policy_batch(
    *,
    paths: PaperExecutionPaths,
    state: _State,
    target: Mapping[str, int],
    prices: Mapping[str, Decimal],
    recommendation: _Recommendation,
    execution_date: date,
    calendar: OfficialTradingCalendar | None,
    policy: PaperPortfolioPolicyConfig,
) -> tuple[
    dict[str, int],
    dict[str, object],
    PaperPortfolioPolicyContext,
    PaperPortfolioPolicyBatchResult,
]:
    """在建立 fills 前以真 ledger／PIT sector／官方 calendar 評估整批 target。

    ``PaperPortfolioPolicyAdapter`` 是此 producer 的唯一政策入口。被政策拒絕
    的 target 會被固定回目前持倉，因此後續 execution builder 不會繞過
    weekly turnover、cooldown 或 sector gate；sell proceeds 與 sector exposure
    仍只由實際 fills 改變。
    """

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


def _expected_execution_fill_ids(
    *,
    state: _State,
    target: Mapping[str, int],
    execution_date: date,
    recommendation_hash: str,
) -> tuple[str, ...]:
    """Return immutable fill identities that belong to this exact replay.

    A same-day retry must not consume its own already-appended rows as a new
    turnover/cooldown event.  The identity is derived from the same ordered
    current/target delta used by :func:`_build_fills`; any other recommendation
    hash therefore remains visible to the policy adapter.
    """

    current = {item.stock_code: item.quantity for item in state.positions}
    symbols = sorted(set(current) | set(target))
    prefix = recommendation_hash.replace("sha256:", "")[:16]
    fill_ids: list[str] = []
    for side in ("sell", "buy"):
        for symbol in symbols:
            before = current.get(symbol, 0)
            after = target.get(symbol, 0)
            if (side == "sell" and before <= after) or (
                side == "buy" and after <= before
            ):
                continue
            fill_ids.append(
                f"paper-execution:{execution_date.isoformat()}:{prefix}:"
                f"{symbol}:{side}"
            )
    return tuple(sorted(fill_ids))


_TECH_ETF_POLICY_EFFECTIVE = datetime(2026, 12, 17, 23, 19, tzinfo=timezone.utc)
_TECH_ETF_POLICY_SECTOR = "paper:twse-technology-etf:v1"
_TECH_ETF_POLICY_SOURCES = {
    "0052": {
        "index": "臺灣證券交易所臺灣資訊科技指數",
        "url": "https://www.twse.com.tw/zh/ETFortune/etfInfo/0052",
        "sha256": "d1b1ffc33e1bff6cc2970afe92b0cbb1d5b760eae8008384ceb56b67b23548fa",
        "captured_at": "2026-12-17T23:18:53.924492+00:00",
    },
    "0053": {
        "index": "電子類加權股價指數",
        "url": "https://www.twse.com.tw/zh/ETFortune/etfInfo/0053",
        "sha256": "78f37b7feb98fb2deac9c72fa110e83d44b1700abef9e949b775e43265116007",
        "captured_at": "2026-12-17T23:18:54.821020+00:00",
    },
}


def _load_policy_sector_mapping(
    path: Path | None,
    *,
    expected_file_hash: str | None,
    as_of: datetime,
    decision_date: date,
    symbols: Sequence[str],
) -> tuple[dict[str, str], dict[str, object]]:
    """讀取 hash 綁定的官方 accepted sector sidecar or PIT archive.

    An exact ``archive_manifest.json`` is consumed through the durable PIT
    archive custody oracle; a canonical sidecar uses the assembler validator.
    Rows outside the frozen recommendation instant are ignored.  A missing or
    conflicting as-of row remains an explicit source blocker; the
    recommendation's display ``產業`` field is never used as a fallback.
    """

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


def _policy_ledger_history_start(
    ledger_db: Path,
    *,
    portfolio_id: str,
    snapshot_date: date,
    decision_date: date,
) -> date:
    """快照不是 ledger 起點；只讀同帳戶且非未來的已保存日期。

    日期完整性與成交／turnover 仍由原 policy adapter 驗證；這裡不寫入
    ledger、不排除舊紀錄，也不把已保存日期當成歷史 PIT 可得性證明。
    """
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


def _policy_calendar_snapshot(
    market_db: Path,
    *,
    calendar: OfficialTradingCalendar | None,
    start_date: date,
    end_date: date,
) -> tuple[tuple[date, ...], dict[str, object]]:
    """建立 adapter 所需的 bounded official calendar coverage。"""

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


def _amount_to_bp(amount: Decimal, total_value: Decimal, *, field_name: str) -> int:
    """將 Decimal 金額保守轉成整數 bp，不用 binary float。"""

    if (
        not isinstance(amount, Decimal)
        or not amount.is_finite()
        or amount < 0
        or not isinstance(total_value, Decimal)
        or not total_value.is_finite()
        or total_value <= 0
    ):
        raise PaperExecutionProducerError(f"{field_name} cannot be converted to bp")
    value = (amount * BPS_DENOMINATOR / total_value).to_integral_value(
        rounding=ROUND_FLOOR
    )
    if value < 0 or value > BPS_DENOMINATOR:
        raise PaperExecutionProducerError(f"{field_name} bp is outside 0..10000")
    return int(value)


def _policy_config_projection(policy: PaperPortfolioPolicyConfig) -> dict[str, object]:
    payload = asdict(policy)
    payload["initial_capital"] = str(policy.initial_capital)
    return payload


def _policy_result_projection(
    candidate: PaperPolicyCandidate,
    result: PaperPortfolioPolicyAdapterResult,
) -> dict[str, object]:
    decision = result.decision
    return {
        "stock_code": candidate.stock_code,
        "current_weight_bp": candidate.current_weight_bp,
        "target_weight_bp": candidate.target_weight_bp,
        "status": result.status,
        "blockers": list(result.blockers),
        "action": None if decision is None else decision.action.value,
        "weight_gap_bp": None if decision is None else decision.weight_gap_bp,
        "estimated_round_trip_cost_bp": (
            None if decision is None else decision.estimated_round_trip_cost_bp
        ),
        "reasons": [] if decision is None else list(decision.reasons),
        "reservation_weekly_turnover_used_bp": (
            result.reservation_weekly_turnover_used_bp
        ),
        "projected_sector_weight_after_bp": (
            result.projected_sector_weight_after_bp
        ),
    }


def _reconcile_policy_after_fills(
    *,
    state: _State,
    target: Mapping[str, int],
    fills: Sequence[PaperTradeFill],
    projection: Mapping[str, object],
    policy_context: PaperPortfolioPolicyContext,
    policy_batch: PaperPortfolioPolicyBatchResult,
    policy: PaperPortfolioPolicyConfig,
) -> dict[str, object]:
    """以實際 filled quantity 重算 policy invariants。

    這個檢查發生在 liquidity/cash simulator 之後，故 partial 或 rejected
    sell 不會釋放預期現金或 sector exposure。它同時在 candidate-only 與
    explicit append 前執行；append 後再由 adapter 做 ledger readback。
    """

    if policy_batch.state is None:
        raise PaperExecutionProducerError("paper policy state is missing after batch")
    expected_cash = quantize_money(state.cash)
    actual_turnover = 0
    fills_by_symbol: dict[str, list[PaperTradeFill]] = {}
    for fill in fills:
        fills_by_symbol.setdefault(fill.stock_code, []).append(fill)
        if fill.status in {"filled", "partially_filled"}:
            if fill.filled_quantity <= 0 or fill.turnover_bp is None:
                raise PaperExecutionProducerError(
                    f"paper policy actual fill is incomplete:{fill.fill_id}"
                )
            actual_turnover += fill.turnover_bp
            settlement = fill.commission + fill.tax
            if fill.side == "sell":
                expected_cash = quantize_money(
                    expected_cash + fill.gross_amount - settlement
                )
            elif fill.side == "buy":
                expected_cash = quantize_money(
                    expected_cash - fill.gross_amount - settlement
                )
            else:  # pragma: no cover - PaperTradeFill validates this
                raise PaperExecutionProducerError("paper policy fill side is invalid")
        elif fill.filled_quantity != 0:
            raise PaperExecutionProducerError(
                f"paper policy rejected fill has quantity:{fill.fill_id}"
            )
    cash_after = _projection_decimal(projection, "cash_after")
    if cash_after != expected_cash:
        raise PaperExecutionProducerError(
            "paper policy actual cash reconciliation mismatch"
        )
    reserve = quantize_money(
        state.total_value * Decimal(policy.minimum_cash_bp) / BPS_DENOMINATOR
    )
    if cash_after < reserve:
        raise PaperExecutionProducerError(
            f"paper policy actual cash reserve not met:{cash_after}<{reserve}"
        )
    previous_turnover = policy_batch.state.weekly_turnover_used_bp
    if previous_turnover + actual_turnover > policy.weekly_turnover_cap_bp:
        raise PaperExecutionProducerError(
            "paper policy actual weekly turnover cap exceeded:"
            f"{previous_turnover}+{actual_turnover}>{policy.weekly_turnover_cap_bp}"
        )
    reported_turnover = projection.get("turnover_bp")
    if reported_turnover != actual_turnover:
        raise PaperExecutionProducerError(
            "paper policy actual turnover projection mismatch"
        )
    raw_positions = projection.get("positions")
    if not isinstance(raw_positions, list):
        raise PaperExecutionProducerError("paper policy post positions are missing")
    post_total = _projection_decimal(projection, "total_value_after_mark")
    sector_weights: dict[str, int] = {}
    position_rows: list[dict[str, object]] = []
    position_total = Decimal("0.00")
    for raw in raw_positions:
        if not isinstance(raw, Mapping):
            raise PaperExecutionProducerError("paper policy post position is invalid")
        symbol = _stock_code(raw.get("stock_code"))
        quantity = _nonnegative_int(raw.get("quantity"), "paper post quantity")
        market_value = _finite_decimal(
            raw.get("market_value"),
            f"paper post market value:{symbol}",
        )
        if quantity <= 0 or market_value < 0:
            raise PaperExecutionProducerError("paper policy post position is invalid")
        position_total = quantize_money(position_total + market_value)
        sector = policy_context.sector_by_symbol.get(symbol)
        if not isinstance(sector, str) or not sector.strip():
            raise PaperExecutionProducerError(
                f"paper policy post sector mapping missing:{symbol}"
            )
        weight_bp = _amount_to_bp(
            market_value,
            post_total,
            field_name=f"post market value:{symbol}",
        )
        sector_weights[sector] = sector_weights.get(sector, 0) + weight_bp
        position_rows.append(
            {
                "stock_code": symbol,
                "quantity": quantity,
                "market_value": str(market_value),
                "weight_bp": weight_bp,
                "sector": sector,
            }
        )
    if quantize_money(cash_after + position_total) != post_total:
        raise PaperExecutionProducerError(
            "paper policy post total value reconciliation mismatch"
        )
    if any(weight > policy.max_sector_weight_bp for weight in sector_weights.values()):
        raise PaperExecutionProducerError(
            "paper policy actual sector cap exceeded"
        )
    return {
        "status": "passed",
        "enforced": True,
        "cash_before": str(state.cash),
        "cash_after": str(cash_after),
        "minimum_cash_reserve": str(reserve),
        "weekly_turnover_before_bp": previous_turnover,
        "actual_turnover_bp": actual_turnover,
        "weekly_turnover_after_bp": previous_turnover + actual_turnover,
        "weekly_turnover_cap_bp": policy.weekly_turnover_cap_bp,
        "sector_weights_after_bp": dict(sorted(sector_weights.items())),
        "max_sector_weight_bp": policy.max_sector_weight_bp,
        "positions_after": position_rows,
        "fills_by_symbol": {
            symbol: [
                {
                    "fill_id": fill.fill_id,
                    "side": fill.side,
                    "status": fill.status,
                    "requested_quantity": fill.requested_quantity,
                    "filled_quantity": fill.filled_quantity,
                }
                for fill in symbol_fills
            ]
            for symbol, symbol_fills in sorted(fills_by_symbol.items())
        },
        "cash_reservation_semantics": (
            "sell_proceeds_count_only_after_actual_fill_settlement"
        ),
        "sector_reservation_semantics": (
            "sell_exposure_count_only_after_actual_fill_readback"
        ),
        "execution_readback_verified": False,
        "target_quantities": dict(sorted(target.items())),
    }


def _projection_decimal(projection: Mapping[str, object], field_name: str) -> Decimal:
    value = projection.get(field_name)
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise PaperExecutionProducerError(
            f"paper policy projection {field_name} is invalid"
        ) from error
    if not parsed.is_finite() or parsed < 0:
        raise PaperExecutionProducerError(
            f"paper policy projection {field_name} is invalid"
        )
    return quantize_money(parsed)


def _verify_policy_ledger_readback(
    path: Path,
    *,
    policy_context: PaperPortfolioPolicyContext,
    policy: PaperPortfolioPolicyConfig,
) -> dict[str, object]:
    result = PaperPortfolioPolicyAdapter(path, policy).inspect(policy_context)
    if result.status != "ready" or result.state is None:
        blockers = ",".join(result.blockers) or "ledger_policy_readback_not_ready"
        raise PaperExecutionProducerError(
            f"paper policy ledger readback {result.status}:{blockers}"
        )
    return {
        "status": result.status,
        "path": str(path.expanduser().resolve()),
        "mode": "ro/query_only",
        "ledger_rows_read": result.state.ledger_rows_read,
        "future_rows_excluded": result.state.future_rows_excluded,
        "ledger_rows_sha256": result.state.ledger_rows_sha256,
        "ledger_data_version": result.state.ledger_data_version,
        "weekly_turnover_used_bp": result.state.weekly_turnover_used_bp,
    }


def _build_target(
    recommendation: _Recommendation,
    *,
    capital_amount: Decimal,
) -> dict[str, int]:
    policy = PaperPortfolioPolicyConfig()
    result = PortfolioConstructionService().construct(
        PortfolioConstructionRequest(
            decision_date=recommendation.decision_date.isoformat(),
            capital_amount=capital_amount,
            allocation_method="score_weight",
            candidates=recommendation.candidates,
            max_position_weight_bp=policy.max_single_position_bp,
            lot_size=PAPER_BOARD_LOT,
        )
    )
    target: dict[str, int] = {}
    for row in result.allocations:
        shares = row.executable_shares
        if shares is None or isinstance(shares, bool) or not isinstance(shares, int) or shares < 0:
            raise PaperExecutionProducerError(
                f"portfolio construction returned invalid executable shares:{row.stock_code}"
            )
        target[row.stock_code] = shares
    return target


def _build_fills(
    *,
    state: _State,
    target: Mapping[str, int],
    prices: Mapping[str, Decimal],
    volumes: Mapping[str, int],
    execution_date: date,
    policy: PaperPortfolioPolicyConfig,
    recommendation_hash: str,
) -> tuple[tuple[PaperTradeFill, ...], dict[str, object]]:
    current = {item.stock_code: item.quantity for item in state.positions}
    symbols = sorted(set(current) | set(target))
    for symbol in symbols:
        if symbol not in prices:
            raise PaperExecutionProducerError(f"paper execution price is missing:{symbol}")
        if symbol not in volumes or (
            isinstance(volumes[symbol], bool)
            or not isinstance(volumes[symbol], int)
            or volumes[symbol] <= 0
        ):
            raise PaperExecutionProducerError(f"paper execution volume is missing:{symbol}")
        if (
            isinstance(prices[symbol], bool)
            or not isinstance(prices[symbol], Decimal)
            or not prices[symbol].is_finite()
            or prices[symbol] <= 0
        ):
            raise PaperExecutionProducerError(f"paper execution price is invalid:{symbol}")
        if current.get(symbol, 0) % PAPER_BOARD_LOT != 0:
            raise PaperExecutionProducerError(
                f"paper snapshot position is not board-lot aligned:{symbol}"
            )
        target_quantity = target.get(symbol, 0)
        if (
            isinstance(target_quantity, bool)
            or not isinstance(target_quantity, int)
            or target_quantity < 0
            or target_quantity % PAPER_BOARD_LOT != 0
        ):
            raise PaperExecutionProducerError(
                f"paper target is not board-lot aligned:{symbol}"
            )
    deltas: list[tuple[str, str, int]] = []
    for symbol in symbols:
        before = current.get(symbol, 0)
        after = target.get(symbol, 0)
        if before > after:
            deltas.append((symbol, "sell", before - after))
    for symbol in symbols:
        before = current.get(symbol, 0)
        after = target.get(symbol, 0)
        if after > before:
            deltas.append((symbol, "buy", after - before))
    fills: list[PaperTradeFill] = []
    cash = quantize_money(state.cash)
    reserve = quantize_money(
        state.total_value * Decimal(policy.minimum_cash_bp) / BPS_DENOMINATOR
    )
    total_turnover_bp = 0
    slippage = TaiwanStockTickSlippageModel(ticks=1)
    order_outcomes: list[dict[str, object]] = []
    post_quantities = dict(current)
    for symbol, side, quantity in deltas:
        volume_cap = (
            volumes[symbol] * PAPER_MAX_PARTICIPATION_BP // int(BPS_DENOMINATOR)
        )
        volume_cap = (volume_cap // PAPER_BOARD_LOT) * PAPER_BOARD_LOT
        reference = prices[symbol].quantize(MONEY_QUANTUM)
        fill_price = slippage.calculate_fill_price(reference, side)
        prefix = recommendation_hash.replace("sha256:", "")[:16]
        event_id = f"paper-execution:{execution_date.isoformat()}:{prefix}:{symbol}:{side}"
        cash_before = cash
        allowed_quantity = min(quantity, volume_cap)
        reason_parts: list[str] = []
        if volume_cap < quantity:
            reason_parts.append(
                "liquidity_cap_zero" if volume_cap == 0 else "liquidity_cap_partial"
            )

        filled_quantity = allowed_quantity
        if side == "buy" and filled_quantity > 0:
            affordable_quantity = _max_affordable_buy_quantity(
                max_quantity=filled_quantity,
                cash=cash,
                reserve=reserve,
                reference=reference,
                fill_price=fill_price,
                policy=policy,
                total_value=state.total_value,
            )
            if affordable_quantity < filled_quantity:
                filled_quantity = affordable_quantity
                reason_parts.append("cash_reserve_zero" if filled_quantity == 0 else "cash_reserve_partial")

        if filled_quantity == 0:
            status = "rejected"
            outcome_reason = ";".join(reason_parts) or "policy_rejected"
            gross = Decimal("0.00")
            commission = Decimal("0.00")
            tax = Decimal("0.00")
            slippage_cost = Decimal("0.00")
            execution_gap: int | None = None
            turnover = 0
            actual_fill_price: Decimal | None = None
        else:
            status = "filled" if filled_quantity == quantity else "partially_filled"
            outcome_reason = ";".join(reason_parts) or "filled_within_policy"
            (
                gross,
                commission,
                tax,
                slippage_cost,
                execution_gap,
                turnover,
            ) = _trade_financials(
                reference=reference,
                fill_price=fill_price,
                quantity=filled_quantity,
                side=side,
                policy=policy,
                total_value=state.total_value,
            )
            actual_fill_price = fill_price
            settlement_cost = commission + tax
            if side == "sell":
                cash = quantize_money(cash + gross - settlement_cost)
            else:
                cash = quantize_money(cash - gross - settlement_cost)
            if side == "buy" and cash < reserve:
                raise PaperExecutionProducerError(
                    f"paper execution minimum cash reserve not met:{cash}<{reserve}"
                )
            if side == "sell":
                post_quantities[symbol] = post_quantities.get(symbol, 0) - filled_quantity
            else:
                post_quantities[symbol] = post_quantities.get(symbol, 0) + filled_quantity
            total_turnover_bp += turnover

        remaining_quantity = quantity - filled_quantity
        if filled_quantity == 0 and side == "sell":
            post_quantities[symbol] = post_quantities.get(symbol, 0)
        fills.append(
            PaperTradeFill(
                fill_id=event_id,
                order_id=event_id.replace("paper-execution:", "paper-order:", 1),
                portfolio_id=state.portfolio_id,
                event_date=execution_date.isoformat(),
                stock_code=symbol,
                side=side,
                requested_quantity=quantity,
                filled_quantity=filled_quantity,
                reference_price=reference,
                fill_price=actual_fill_price,
                commission=commission,
                tax=tax,
                slippage_cost=slippage_cost,
                turnover_bp=turnover,
                execution_gap_bp=execution_gap,
                status=status,
                source_event_id=event_id,
                override_reason=outcome_reason,
                source_type=PAPER_EXECUTION_SOURCE_TYPE,
                research_only=True,
                broker_order_allowed=False,
                auto_rebalance_allowed=False,
            )
        )
        order_outcomes.append(
            {
                "fill_id": event_id,
                "stock_code": symbol,
                "side": side,
                "requested_quantity": quantity,
                "filled_quantity": filled_quantity,
                "remaining_quantity": remaining_quantity,
                "status": status,
                "reason": outcome_reason,
                "liquidity_cap_shares": volume_cap,
                "cash_before": str(cash_before),
                "cash_after": str(cash),
            }
        )
    post_positions = []
    for symbol in symbols:
        quantity = post_quantities.get(symbol, 0)
        if quantity <= 0:
            continue
        price = prices[symbol]
        market_value = quantize_money(price * Decimal(quantity))
        post_positions.append(
            {
                "stock_code": symbol,
                "quantity": quantity,
                "mark_price": str(price),
                "market_value": str(market_value),
            }
        )
    post_total = quantize_money(
        cash
        + sum(
            (Decimal(str(item["market_value"])) for item in post_positions),
            Decimal("0"),
        )
    )
    return tuple(fills), {
        "cash_before": str(state.cash),
        "cash_after": str(cash),
        "minimum_cash_reserve": str(reserve),
        "total_value_before": str(state.total_value),
        "total_value_after_mark": str(post_total),
        "positions": post_positions,
        "turnover_bp": total_turnover_bp,
        "order_outcomes": order_outcomes,
        "execution_policy": "sell_before_buy_partial_fill_decimal_costs",
        "cash_settlement_semantics": PAPER_CASH_SETTLEMENT_SEMANTICS,
        "cost_attribution_semantics": PAPER_COST_ATTRIBUTION_SEMANTICS,
        "execution_event": "next_official_session_open",
        "execution_price_field": "開盤價",
        "board_lot": PAPER_BOARD_LOT,
        "max_participation_bp": PAPER_MAX_PARTICIPATION_BP,
        "volume_cap_shares": {
            symbol: (volumes[symbol] * PAPER_MAX_PARTICIPATION_BP // int(BPS_DENOMINATOR) // PAPER_BOARD_LOT) * PAPER_BOARD_LOT
            for symbol in symbols
        },
        "snapshot_update": "deferred_to_next_natural_daily_snapshot",
    }


def _fill_candidate_records(
    fills: Sequence[PaperTradeFill],
    projection: Mapping[str, object],
) -> list[dict[str, object]]:
    """把 ledger fill 與委託級剩餘量／原因合併到 candidate artifact。"""

    raw_outcomes = projection.get("order_outcomes")
    if not isinstance(raw_outcomes, list):
        raise PaperExecutionProducerError("paper execution order outcomes are missing")
    outcomes: dict[str, Mapping[str, object]] = {}
    for raw in raw_outcomes:
        if not isinstance(raw, Mapping):
            raise PaperExecutionProducerError("paper execution order outcome is invalid")
        fill_id = raw.get("fill_id")
        if not isinstance(fill_id, str) or not fill_id or fill_id in outcomes:
            raise PaperExecutionProducerError("paper execution order outcome identity is invalid")
        outcomes[fill_id] = raw
    records: list[dict[str, object]] = []
    for fill in fills:
        outcome = outcomes.get(fill.fill_id)
        if outcome is None:
            raise PaperExecutionProducerError(
                f"paper execution order outcome is missing:{fill.fill_id}"
            )
        record = dict(fill.to_dict())
        record["remaining_quantity"] = outcome.get("remaining_quantity")
        record["execution_reason"] = outcome.get("reason")
        records.append(record)
    if len(records) != len(outcomes):
        raise PaperExecutionProducerError("paper execution order outcome count mismatch")
    return records


def _trade_financials(
    *,
    reference: Decimal,
    fill_price: Decimal,
    quantity: int,
    side: str,
    policy: PaperPortfolioPolicyConfig,
    total_value: Decimal,
) -> tuple[Decimal, Decimal, Decimal, Decimal, int, int]:
    """計算實際 filled quantity 的 Decimal 成本與風險統計。"""

    gross = quantize_money(fill_price * Decimal(quantity))
    commission = calculate_fee(gross, policy.commission_bp_per_side)
    tax = (
        quantize_money(gross * Decimal(policy.sell_tax_bp) / BPS_DENOMINATOR)
        if side == "sell"
        else Decimal("0.00")
    )
    slippage_cost = quantize_money(
        abs(fill_price - reference) * Decimal(quantity)
    )
    execution_gap = int(
        ((fill_price - reference) * BPS_DENOMINATOR / reference).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )
    turnover = int(
        (reference * Decimal(quantity) * BPS_DENOMINATOR / total_value).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )
    if turnover < 0:
        raise PaperExecutionProducerError("paper execution turnover is invalid")
    return gross, commission, tax, slippage_cost, execution_gap, turnover


def _max_affordable_buy_quantity(
    *,
    max_quantity: int,
    cash: Decimal,
    reserve: Decimal,
    reference: Decimal,
    fill_price: Decimal,
    policy: PaperPortfolioPolicyConfig,
    total_value: Decimal,
) -> int:
    """找出不突破保留現金的最大整張買入量。"""

    lot_count = max_quantity // PAPER_BOARD_LOT
    low = 0
    high = lot_count
    while low < high:
        candidate_lots = (low + high + 1) // 2
        candidate_quantity = candidate_lots * PAPER_BOARD_LOT
        gross, commission, tax, slippage_cost, _, _ = _trade_financials(
            reference=reference,
            fill_price=fill_price,
            quantity=candidate_quantity,
            side="buy",
            policy=policy,
            total_value=total_value,
        )
        if cash - gross - commission - tax >= reserve:
            low = candidate_lots
        else:
            high = candidate_lots - 1
    return low * PAPER_BOARD_LOT


def _policy_projection(
    policy: PaperPortfolioPolicyConfig,
    target: Mapping[str, int],
    recommendation: _Recommendation,
) -> dict[str, object]:
    policy_payload = asdict(policy)
    policy_payload["initial_capital"] = str(policy.initial_capital)
    policy_payload.update(
        {
            "allocation_method": "score_weight",
            "lot_size": PAPER_BOARD_LOT,
            "target_quantities": dict(sorted(target.items())),
            "recommendation_result_id": recommendation.result_id,
            "formal_credit": False,
            "cooldown_policy": "enforced_by_paper_portfolio_policy_adapter",
        }
    )
    return {
        "policy": policy_payload,
        "policy_hash": _payload_hash(policy_payload),
    }


def _build_paper_trade_transition(
    *,
    state: _State,
    fills: Sequence[PaperTradeFill],
    prices: Mapping[str, Decimal],
    projection: Mapping[str, object],
    execution_date: date,
    recommendation_hash: str,
) -> PaperTradeTransition:
    """Build the immutable common-price boundary for one execution batch."""

    if not fills:
        raise PaperExecutionProducerError(
            "cannot build a transition for an empty Paper fill batch"
        )
    pre_positions = {
        item.stock_code: item.quantity
        for item in state.positions
        if item.quantity > 0
    }
    post_positions = dict(pre_positions)
    for fill in fills:
        if fill.filled_quantity <= 0:
            continue
        quantity = post_positions.get(fill.stock_code, 0)
        if fill.side == "sell":
            quantity -= fill.filled_quantity
            if quantity < 0:
                raise PaperExecutionProducerError(
                    f"paper transition sell exceeds pre quantity:{fill.fill_id}"
                )
        else:
            quantity += fill.filled_quantity
        if quantity > 0:
            post_positions[fill.stock_code] = quantity
        else:
            post_positions.pop(fill.stock_code, None)

    symbols = tuple(sorted(set(pre_positions) | set(post_positions) | {
        fill.stock_code for fill in fills
    }))
    common_prices: dict[str, Decimal] = {}
    for symbol in symbols:
        price = prices.get(symbol)
        if not isinstance(price, Decimal) or not price.is_finite() or price <= 0:
            raise PaperExecutionProducerError(
                f"paper transition common price is missing:{symbol}"
            )
        common_prices[symbol] = price
    for fill in fills:
        if fill.stock_code not in common_prices:
            raise PaperExecutionProducerError(
                f"paper transition fill price basis is missing:{fill.fill_id}"
            )
        if fill.reference_price != common_prices[fill.stock_code]:
            raise PaperExecutionProducerError(
                f"paper transition reference price basis mismatch:{fill.fill_id}"
            )

    common_nav = quantize_money(
        state.cash
        + sum(
            (
                common_prices[symbol] * Decimal(quantity)
                for symbol, quantity in pre_positions.items()
            ),
            Decimal("0.00"),
        )
    )
    if common_nav <= Decimal("0"):
        raise PaperExecutionProducerError("paper transition common NAV is invalid")
    try:
        post_cash = Decimal(str(projection["cash_after"]))
        post_total_value = Decimal(str(projection["total_value_after_mark"]))
    except (KeyError, InvalidOperation, ValueError) as error:
        raise PaperExecutionProducerError(
            "paper transition post cash/NAV projection is invalid"
        ) from error
    return PaperTradeTransition(
        transition_id=(
            "paper-transition:"
            f"{execution_date.isoformat()}:{recommendation_hash.replace('sha256:', '')}"
        ),
        batch_id=(
            "paper-batch:"
            f"{execution_date.isoformat()}:{recommendation_hash.replace('sha256:', '')}"
        ),
        portfolio_id=state.portfolio_id,
        event_date=execution_date.isoformat(),
        fill_ids=tuple(sorted(fill.fill_id for fill in fills)),
        pre_cash=state.cash,
        pre_total_value=state.total_value,
        post_cash=post_cash,
        post_total_value=post_total_value,
        common_nav=common_nav,
        common_prices=common_prices,
        pre_positions=pre_positions,
        post_positions=post_positions,
        source_type=PAPER_EXECUTION_SOURCE_TYPE,
    )


def _append_and_read_back(
    path: Path,
    fills: Sequence[PaperTradeFill],
    *,
    transition: PaperTradeTransition | None = None,
) -> bool:
    """Append a batch once and verify it; return True for an exact replay.

    Deterministic fill IDs make a scheduler retry safe.  An exact existing batch
    is a successful idempotent readback; a partial or divergent batch remains a
    hard blocker and is never silently amended.
    """

    resolved = path.expanduser().resolve()
    if not fills:
        raise PaperExecutionProducerError("cannot append an empty Paper fill batch")
    if resolved.exists():
        existing = _read_ledger_rows(resolved, [fill.fill_id for fill in fills])
        if existing:
            if len(existing) != len(fills) or tuple(existing) != tuple(
                sorted(fills, key=lambda item: item.fill_id)
            ):
                raise PaperExecutionProducerError(
                    "paper ledger contains a partial or divergent generated fill batch"
                )
            if transition is not None:
                existing_transitions = PaperTradeLedgerRepository(
                    resolved
                ).list_transitions(
                    portfolio_id=transition.portfolio_id,
                    start_date=transition.event_date,
                    end_date=transition.event_date,
                )
                if existing_transitions != (transition,):
                    raise PaperExecutionProducerError(
                        "paper ledger contains a partial or divergent generated transition"
                    )
            return True
    # A preopen snapshot is the T-1 starting state.  The first EOD replay may
    # append its independent postfill transition even when that snapshot was
    # written earlier in the day; only a partial or divergent existing batch is
    # rejected above.
    repository = PaperTradeLedgerRepository(resolved)
    if transition is None:
        repository.append_many(fills)
    else:
        repository.append_batch(fills, transition)
    observed = _read_ledger_rows(resolved, [fill.fill_id for fill in fills])
    if len(observed) != len(fills):
        raise PaperExecutionProducerError("paper ledger append readback row count mismatch")
    for expected, actual in zip(sorted(fills, key=lambda item: item.fill_id), observed):
        if actual != expected:
            raise PaperExecutionProducerError(
                f"paper ledger append readback mismatch:{expected.fill_id}"
            )
    if transition is not None:
        observed_transitions = repository.list_transitions(
            portfolio_id=transition.portfolio_id,
            start_date=transition.event_date,
            end_date=transition.event_date,
        )
        if observed_transitions != (transition,):
            raise PaperExecutionProducerError(
                "paper ledger transition append readback mismatch"
            )
    return False


def _paper_fill_from_row(row: sqlite3.Row) -> PaperTradeFill:
    """Hydrate one validated ledger row for read-only state/readback paths."""

    return PaperTradeFill(
        fill_id=str(row["fill_id"]),
        order_id=str(row["order_id"]),
        portfolio_id=str(row["portfolio_id"]),
        event_date=str(row["event_date"]),
        stock_code=str(row["stock_code"]),
        side=str(row["side"]),
        requested_quantity=int(row["requested_quantity"]),
        filled_quantity=int(row["filled_quantity"]),
        reference_price=Decimal(str(row["reference_price"])),
        fill_price=(None if row["fill_price"] is None else Decimal(str(row["fill_price"]))),
        commission=Decimal(str(row["commission"])),
        tax=Decimal(str(row["tax"])),
        slippage_cost=Decimal(str(row["slippage_cost"])),
        turnover_bp=(None if row["turnover_bp"] is None else int(row["turnover_bp"])),
        execution_gap_bp=(
            None if row["execution_gap_bp"] is None else int(row["execution_gap_bp"])
        ),
        status=str(row["status"]),
        source_event_id=str(row["source_event_id"]),
        override_reason=(None if row["override_reason"] is None else str(row["override_reason"])),
        source_type=str(row["source_type"]),
        research_only=bool(row["research_only"]),
        broker_order_allowed=bool(row["broker_order_allowed"]),
        auto_rebalance_allowed=bool(row["auto_rebalance_allowed"]),
    )


def _read_ledger_rows(path: Path, fill_ids: Sequence[str]) -> tuple[PaperTradeFill, ...]:
    if not path.is_file():
        return ()
    placeholders = ",".join("?" for _ in fill_ids)
    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    try:
        with sqlite3.connect(uri, uri=True) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA query_only=ON")
            columns = _table_columns(connection, "paper_trade_ledger")
            required = {
                "fill_id", "order_id", "portfolio_id", "event_date", "stock_code", "side",
                "requested_quantity", "filled_quantity", "reference_price", "fill_price",
                "commission", "tax", "slippage_cost", "turnover_bp", "execution_gap_bp",
                "status", "source_event_id", "override_reason", "source_type",
                "research_only", "broker_order_allowed", "auto_rebalance_allowed",
            }
            if not required.issubset(columns):
                raise PaperExecutionProducerError("paper ledger readback schema is incomplete")
            rows = connection.execute(
                f'SELECT * FROM "paper_trade_ledger" WHERE fill_id IN ({placeholders}) ORDER BY fill_id',
                tuple(fill_ids),
            ).fetchall()
    except sqlite3.Error as error:
        raise PaperExecutionProducerError(
            f"paper ledger readback failed:{type(error).__name__}:{error}"
        ) from error
    return tuple(_paper_fill_from_row(row) for row in rows)


def _calendar_evidence(
    market_db: Path,
    *,
    target_date: date,
    calendar: OfficialTradingCalendar | None,
) -> tuple[dict[str, object], str | None]:
    service = calendar or OfficialTradingCalendar(db_path=market_db)
    try:
        online_day, online_reason = service.is_official_trading_day(target_date)
    except Exception as error:  # noqa: BLE001 - unknown remains blocked
        online_day, online_reason = None, f"calendar_exception:{type(error).__name__}:{error}"
    projection: dict[str, object] = {
        "target_date": target_date.isoformat(),
        "is_trading_day": online_day,
        "reason_code": online_reason,
        "online_probe_reason_code": online_reason,
        "fallback_evidence": None,
        "provider": "data_module.official_trading_calendar.OfficialTradingCalendar",
        "official_source_required": True,
    }
    evidence_method = getattr(service, "evidence_for", None)
    if callable(evidence_method):
        try:
            source_evidence = evidence_method(target_date)
        except Exception as error:  # noqa: BLE001 - source evidence remains unknown
            source_evidence = {
                "mode": "calendar_evidence_unavailable",
                "error": f"{type(error).__name__}:{error}",
            }
        if isinstance(source_evidence, Mapping):
            projection["source_evidence"] = dict(source_evidence)
    if online_day is None:
        try:
            offline_day, offline_reason = service.is_official_trading_day(
                target_date,
                allow_online_probe=False,
            )
        except TypeError:
            offline_day, offline_reason = None, "offline_probe_unsupported"
        except Exception as error:  # noqa: BLE001
            offline_day, offline_reason = None, f"offline_probe_exception:{type(error).__name__}:{error}"
        projection["fallback_evidence"] = {
            "is_trading_day": offline_day,
            "reason_code": offline_reason,
            "mode": "read_only_market_indices_date_evidence",
        }
        if offline_day is True:
            projection["is_trading_day"] = True
            projection["reason_code"] = offline_reason
    if projection.get("is_trading_day") is True:
        return projection, None
    return projection, "official_calendar_not_proven:" + str(projection["reason_code"])


def _prepare_output_root(
    path: Path,
    *,
    controlled_root: Path | None = None,
) -> Path:
    """建立一次性 candidate 目錄並驗證其寫入邊界。

    一般呼叫仍只允許新的 OS TEMP 目錄。正式排程若要保存 durable candidate，
    必須同時提供明確的 ``controlled_root``，且 target 必須是該 root 下新的
    直接子目錄；這避免環境變數把 writer 指到未知位置，也不會把既有目錄當成
    可覆寫的 candidate。
    """

    resolved = path.expanduser().resolve()
    if controlled_root is None:
        try:
            resolved.relative_to(Path(tempfile.gettempdir()).resolve())
        except ValueError as error:
            raise PaperExecutionProducerError(
                "paper execution output must be under OS TEMP"
            ) from error
    else:
        allowed = controlled_root.expanduser().resolve()
        try:
            relative = resolved.relative_to(allowed)
        except ValueError as error:
            raise PaperExecutionProducerError(
                "controlled paper execution output is outside its declared root"
            ) from error
        if len(relative.parts) != 1 or relative.name in {"", ".", ".."}:
            raise PaperExecutionProducerError(
                "controlled paper execution output must be a new direct child"
            )
        if resolved.parent != allowed:
            raise PaperExecutionProducerError(
                "controlled paper execution output parent does not match declared root"
            )
    if resolved.exists():
        if not resolved.is_dir() or any(resolved.iterdir()):
            raise PaperExecutionProducerError(
                "paper execution output must be a new empty directory"
            )
    else:
        resolved.mkdir(parents=True, exist_ok=False)
    return resolved


def _write_candidate(output_root: Path, payload: Mapping[str, object]) -> dict[str, object]:
    body = dict(payload)
    body["content_sha256"] = _payload_hash(body)
    path = output_root / "paper_execution_candidate.json"
    encoded = (_canonical_json(body) + "\n").encode("utf-8")
    try:
        with path.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as error:
        raise PaperExecutionProducerError("paper execution candidate already exists") from error
    return {
        **body,
        "candidate_path": str(path),
        "candidate_file_hash": _file_sha256(path),
    }


def _require_table_columns(
    connection: sqlite3.Connection,
    table: str,
    required: set[str],
) -> None:
    columns = set(_table_columns(connection, table))
    if not required.issubset(columns):
        raise PaperExecutionProducerError(
            f"{table} required columns are missing:" + ",".join(sorted(required - columns))
        )


def _table_columns(connection: sqlite3.Connection, table: str) -> tuple[str, ...]:
    rows = connection.execute(f'PRAGMA table_info("{table}")').fetchall()
    if not rows:
        raise PaperExecutionProducerError(f"table is missing:{table}")
    return tuple(str(row[1]) for row in rows)


def _producer_code_hash() -> str:
    return _sha256_bytes(Path(__file__).read_bytes())


def _file_sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return _stream_sha256(stream)


def _stream_sha256(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        digest.update(chunk)
    return "sha256:" + digest.hexdigest()


def _sha256_bytes(value: bytes) -> str:
    return "sha256:" + hashlib.sha256(value).hexdigest()


def _is_sha256(value: object) -> TypeGuard[str]:
    if not isinstance(value, str) or len(value) != len("sha256:") + 64:
        return False
    if not value.startswith("sha256:"):
        return False
    return all(character in "0123456789abcdef" for character in value[7:].lower())


def _canonical_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _payload_hash(value: object) -> str:
    return _sha256_bytes(_canonical_json(value).encode("utf-8"))


def _json_scalar(value: object) -> object:
    if isinstance(value, bytes):
        return {"encoding": "hex", "value": value.hex()}
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _aware_datetime(value: object, field_name: str) -> datetime:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as error:
            raise PaperExecutionProducerError(f"{field_name} must be ISO datetime") from error
    else:
        raise PaperExecutionProducerError(f"{field_name} must be timezone-aware datetime")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise PaperExecutionProducerError(f"{field_name} must include timezone")
    return parsed


def _strict_date(value: object, field_name: str) -> date:
    text = str(value).strip()
    if len(text) == 8 and text.isdigit():
        text = f"{text[:4]}-{text[4:6]}-{text[6:]}"
    try:
        parsed = date.fromisoformat(text[:10])
    except ValueError as error:
        raise PaperExecutionProducerError(f"{field_name} must be an ISO date") from error
    if parsed.isoformat() != text[:10]:
        raise PaperExecutionProducerError(f"{field_name} has a non-canonical date")
    return parsed


def _optional_date(value: object, field_name: str) -> date | None:
    if value is None or str(value).strip() == "":
        return None
    return _strict_date(value, field_name)


def _required_text(value: object, field_name: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise PaperExecutionProducerError(f"{field_name} is missing")
    return text


def _stock_code(value: object) -> str:
    text = _required_text(value, "stock_code")
    if not text.isdigit() or not 2 <= len(text) <= 6:
        raise PaperExecutionProducerError(f"stock_code is invalid:{text}")
    return text


def _finite_decimal(value: object, field_name: str) -> Decimal:
    if value is None or isinstance(value, bool):
        raise PaperExecutionProducerError(f"{field_name} is missing")
    try:
        parsed = Decimal(str(value))
    except (InvalidOperation, ValueError) as error:
        raise PaperExecutionProducerError(f"{field_name} is not Decimal") from error
    if not parsed.is_finite():
        raise PaperExecutionProducerError(f"{field_name} is not finite")
    return parsed


def _nonnegative_decimal(value: object, field_name: str) -> Decimal:
    parsed = _finite_decimal(value, field_name)
    if parsed < 0:
        raise PaperExecutionProducerError(f"{field_name} must be non-negative")
    return parsed


def _positive_int(value: object, field_name: str, *, default: int | None = None) -> int:
    if value is None and default is not None:
        return default
    if isinstance(value, bool):
        raise PaperExecutionProducerError(f"{field_name} must be a positive integer")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as error:
        raise PaperExecutionProducerError(f"{field_name} must be a positive integer") from error
    if parsed <= 0:
        raise PaperExecutionProducerError(f"{field_name} must be a positive integer")
    return parsed


def _nonnegative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool):
        raise PaperExecutionProducerError(f"{field_name} must be a non-negative integer")
    try:
        parsed = int(str(value))
    except (TypeError, ValueError) as error:
        raise PaperExecutionProducerError(f"{field_name} must be a non-negative integer") from error
    if parsed < 0:
        raise PaperExecutionProducerError(f"{field_name} must be a non-negative integer")
    return parsed


__all__ = [
    "PAPER_BOARD_LOT",
    "PAPER_EXECUTION_PRODUCER_VERSION",
    "PAPER_EXECUTION_RECEIPT_SCHEMA_VERSION",
    "PAPER_EXECUTION_PENDING_QUEUE_STATES",
    "PAPER_EXECUTION_LEGACY_PENDING_QUEUE_STATES",
    "PAPER_EXECUTION_TERMINAL_QUEUE_STATES",
    "PAPER_EXECUTION_SCHEMA_VERSION",
    "PAPER_EXECUTION_SOURCE_TYPE",
    "TAIWAN_EOD_REPLAY_AVAILABLE_AT",
    "PAPER_MAX_PARTICIPATION_BP",
    "PaperExecutionPaths",
    "PaperExecutionProducerError",
    "ensure_paper_ledger_schema",
    "latest_proven_market_session_on_or_before",
    "next_proven_trading_day",
    "persist_operational_receipt",
    "resolve_pending_recommendation",
    "run_paper_execution_daily",
    "run_paper_execution_daily_from_queue",
]
