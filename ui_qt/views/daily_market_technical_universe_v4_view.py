"""固定 full-N v4 技術研究來源的有界歷史瀏覽與全域查詢。"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import re
from typing import Any, cast
from zoneinfo import ZoneInfo

from PySide6.QtCore import QModelIndex, QSignalBlocker, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from app_module.daily_market_technical_parent_v4_query import (
    DailyMarketTechnicalParentV4Row,
    DailyMarketTechnicalRuleStateFilterV4,
    RuleState,
)
from app_module.screener_lens_projection import LensCandidate, LensResult, LensSourcePin
from app_module.screener_formal_monthly_index import FormalMonthlyYoYSnapshot, read_formal_monthly_yoy_snapshot
from app_module.screener_owner_time_policy import owner_t_plus_one_cutoff
from data_module.config import TWStockConfig
from data_module.official_trading_calendar import OfficialTradingCalendar
from app_module.daily_market_technical_universe_v4_catalog import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_CATALOG_DEFAULT_LIMIT,
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_CATALOG_MAX_LIMIT,
    DailyMarketTechnicalUniverseV4Catalog,
    DailyMarketTechnicalUniverseV4CatalogEntry,
    DailyMarketTechnicalUniverseV4CatalogPage,
)
from app_module.daily_market_technical_universe_v4_bookmark import (
    DailyMarketTechnicalUniverseV4Bookmark,
    DailyMarketTechnicalUniverseV4BookmarkError,
    DailyMarketTechnicalUniverseV4BookmarkState,
    create_daily_market_technical_universe_v4_bookmark_fresh,
)
from app_module.daily_market_technical_universe_v4_comparison import (
    DailyMarketTechnicalUniverseV4Comparison,
    DailyMarketTechnicalUniverseV4ComparisonError,
    read_daily_market_technical_universe_v4_comparison,
)
from app_module.daily_market_technical_universe_v4_producer import (
    DailyMarketTechnicalUniverseV4ProductionRequest,
    DailyMarketTechnicalUniverseV4ProductionResult,
    produce_daily_market_technical_universe_v4,
)
from app_module.daily_market_technical_official_disposition_bundle_v1 import (
    DailyMarketTechnicalOfficialDispositionBundleReferenceV1,
)
from app_module.daily_market_technical_universe_v4_query import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_QUERY_MAX_PAGE_SIZE,
    DailyMarketTechnicalUniverseV4Page,
    DailyMarketTechnicalUniverseV4Query,
    DailyMarketTechnicalUniverseV4ReadSelection,
    DailyMarketTechnicalUniverseV4ReadSelectionPage,
    DailyMarketTechnicalUniverseV4ReadSession,
    open_daily_market_technical_universe_v4_read_session,
)
from app_module.daily_market_technical_universe_v4_store import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_MAX_DECLARED_STOCKS,
)
from app_module.daily_market_technical_universe_v4_stock import (
    DailyMarketTechnicalUniverseV4Stock,
    read_daily_market_technical_universe_v4_stock_from_selection,
)
from ui_qt.workers.task_worker import TaskWorker
from ui_qt.models.saved_research_page_table_model import (
    SavedResearchPageTableModel,
    SavedResearchTableRow,
)
from ui_qt.widgets.daily_market_technical_v4_production_setup import (
    DailyMarketTechnicalV4DeferredProductionSetup,
)
from ui_qt.widgets.layout_helpers import create_more_actions_button
from ui_qt.views.screener_workflow_contract import (
    ScreenerQueryState,
    ScreenerSourceState,
    ScreenerVersionIdentity,
    ScreenerWorkflowSnapshot,
)


_STATE_LABELS: dict[str, str] = {
    "match": "符合",
    "no_match": "不符合",
    "unknown": "未知",
}
_STATE_VALUES: tuple[RuleState, ...] = ("match", "no_match", "unknown")
_NO_STATE_FILTER = "all"
_RULE_STATE_FILTER_OPTIONS: tuple[
    tuple[str, str], ...
] = (
    ("不限制", _NO_STATE_FILTER),
    ("符合", "match"),
    ("不符合", "no_match"),
    ("符合／不符合", "match|no_match"),
    ("未知", "unknown"),
    ("符合／未知", "match|unknown"),
    ("不符合／未知", "no_match|unknown"),
    ("全部狀態", "match|no_match|unknown"),
)
_RULE_STATE_FILTER_ID_TO_STATES: dict[str, tuple[RuleState, ...] | None] = {
    _NO_STATE_FILTER: None,
    "match": ("match",),
    "no_match": ("no_match",),
    "match|no_match": ("match", "no_match"),
    "unknown": ("unknown",),
    "match|unknown": ("match", "unknown"),
    "no_match|unknown": ("no_match", "unknown"),
    "match|no_match|unknown": ("match", "no_match", "unknown"),
}
_RULE_STATE_FILTER_STATES_TO_ID: dict[tuple[RuleState, ...], str] = {
    states: filter_id
    for filter_id, states in _RULE_STATE_FILTER_ID_TO_STATES.items()
    if states is not None
}
_STOCK_CODE_RE = re.compile(r"^[A-Z0-9]{1,16}$")
_MAX_STOCK_FILTER_TEXT_LENGTH = (
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_MAX_DECLARED_STOCKS * 16
    + (DAILY_MARKET_TECHNICAL_UNIVERSE_V4_MAX_DECLARED_STOCKS - 1) * 2
)
_RULE_LABELS: dict[str, str] = {
    "ma5_20_golden_cross": "MA5／MA20 金叉",
    "kd_golden_cross": "K／D 金叉",
    "macd_golden_cross": "MACD 金叉",
    "volume_ratio_20_including_current": "量能比 20（含當日）",
    "volume_ratio_5_including_current": "量能比 5（含當日）",
}
_BASE_SORT_LABELS: dict[str, str] = {
    "stock_code": "股票代碼",
    "decision_date": "決策日期",
    "latest_feature_date": "最新特徵日期",
    "raw_row_count": "原始資料列數",
}
_RULE_SORT_LABELS: dict[str, str] = {
    "ratio": "比率",
    "numerator": "分子",
    "denominator": "分母",
}


@dataclass(frozen=True, slots=True)
class _QueryReadResult:
    query: DailyMarketTechnicalUniverseV4Query
    read_session: DailyMarketTechnicalUniverseV4ReadSession
    selection_query: DailyMarketTechnicalUniverseV4Query
    selection: DailyMarketTechnicalUniverseV4ReadSelection
    selection_page: DailyMarketTechnicalUniverseV4ReadSelectionPage
    source_clock: dict[str, object] | None = None

    @property
    def page(self) -> DailyMarketTechnicalUniverseV4Page | None:
        return self.selection_page.page


@dataclass(slots=True)
class _CachedLensResult:
    """來源擁有的已完成單規則結果與該名單閱讀位置。"""

    result: _QueryReadResult
    page: DailyMarketTechnicalUniverseV4Page | None
    selected_code: str | None = None
    vertical_scroll: int = 0
    horizontal_scroll: int = 0
    quality: _QualityReadResult | None = None


@dataclass(frozen=True, slots=True)
class _QualityReadResult:
    result: _QueryReadResult
    monthly_quality: FormalMonthlyYoYSnapshot
    source_context: tuple[object, ...]
    eligible_stock_codes: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _LensOriginState:
    query: DailyMarketTechnicalUniverseV4Query
    page: DailyMarketTechnicalUniverseV4Page | None
    session: DailyMarketTechnicalUniverseV4ReadSession
    selection_query: DailyMarketTechnicalUniverseV4Query
    selection: DailyMarketTechnicalUniverseV4ReadSelection
    selected_code: str | None
    vertical_scroll: int
    horizontal_scroll: int


@dataclass(frozen=True, slots=True)
class _LensBatch:
    source_context: tuple[object, ...]
    session: DailyMarketTechnicalUniverseV4ReadSession
    results: tuple[LensResult, ...]
    pages: tuple[_QueryReadResult, ...]
    identity: str
    monthly_quality: FormalMonthlyYoYSnapshot
    eligible_stock_codes: tuple[str, ...]
    current_result: _QueryReadResult
    current_selected_code: str | None
    current_vertical_scroll: int
    current_horizontal_scroll: int


@dataclass(frozen=True, slots=True)
class _ProductionTaskOutcome:
    result: DailyMarketTechnicalUniverseV4ProductionResult | None
    # 背景工作器看到明確的布林取消欄位時，會保留產製器回報的取消結果。
    cancelled: bool
    official_bundle: DailyMarketTechnicalOfficialDispositionBundleReferenceV1 | None = None
    official_error: str | None = None


@dataclass(frozen=True, slots=True)
class _ComparisonBasketItem:
    query: DailyMarketTechnicalUniverseV4Query
    row: DailyMarketTechnicalParentV4Row


@dataclass(frozen=True, slots=True)
class _ComparisonTaskOutcome:
    comparison: DailyMarketTechnicalUniverseV4Comparison | None
    cancelled: bool


@dataclass(frozen=True, slots=True)
class _OriginRestoreResult:
    page: DailyMarketTechnicalUniverseV4Page
    stock_code: str
    read_session: DailyMarketTechnicalUniverseV4ReadSession
    selection_query: DailyMarketTechnicalUniverseV4Query
    selection: DailyMarketTechnicalUniverseV4ReadSelection


@dataclass(frozen=True, slots=True)
class _QueuedOperation:
    name: str
    operation: Callable[..., object]
    apply: Callable[[object], None]
    kind: str


ProductionRequestFactory = Callable[
    [DailyMarketTechnicalUniverseV4CatalogEntry | None],
    DailyMarketTechnicalUniverseV4ProductionRequest | DailyMarketTechnicalV4DeferredProductionSetup,
]


def _cancelled(cancel_callback: Callable[[], bool] | None) -> bool:
    return cancel_callback is not None and cancel_callback()


def _read_catalog_page(
    output_root: Path,
    cursor: str | None,
    *,
    cancel_callback: Callable[[], bool] | None = None,
) -> DailyMarketTechnicalUniverseV4CatalogPage:
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_catalog_cancelled")
    result = DailyMarketTechnicalUniverseV4Catalog(output_root).list_page(
        limit=DAILY_MARKET_TECHNICAL_UNIVERSE_V4_CATALOG_DEFAULT_LIMIT,
        cursor=cursor,
    )
    # 來源清冊掃描目前沒有中途取消回呼。背景工作器會丟棄取消後
    # 才回來的結果；這裡再檢查一次，避免把晚到結果當成目前結果。
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_catalog_cancelled")
    return result


def _read_entry_page(
    output_root: Path,
    entry: DailyMarketTechnicalUniverseV4CatalogEntry,
    *,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> _QueryReadResult:
    if not entry.is_selectable:
        raise ValueError("technical_universe_v4_catalog_entry_not_selectable")
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_query_cancelled")

    session = open_daily_market_technical_universe_v4_read_session(
        store_output_root=output_root,
        generation_identity_sha256=cast(str, entry.generation_identity_sha256),
        plan_identity_sha256=cast(str, entry.plan_identity_sha256),
        plan_sha256=cast(str, entry.plan_bytes_sha256),
        receipt_identity_sha256=cast(str, entry.receipt_identity_sha256),
        receipt_sha256=cast(str, entry.receipt_bytes_sha256),
        cancel_callback=cancel_callback,
    )
    query = session.create_query(page_size=50, cancel_callback=cancel_callback)
    if not _query_matches_entry(query, session, entry):
        raise ValueError("technical_universe_v4_catalog_entry_identity_mismatch")
    selection = session.select_stock_codes(
        query,
        cancel_callback=cancel_callback,
    )
    return _read_selection_page_result(
        session,
        query,
        selection,
        query,
        cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=(
            _read_operation_cancellation_capability
        ),
    )


def _read_query_page(
    base: DailyMarketTechnicalUniverseV4Query,
    *,
    rule_state_filters: Sequence[DailyMarketTechnicalRuleStateFilterV4],
    combine_mode: str,
    stock_filter: Sequence[str],
    sort_key: str,
    descending: bool,
    page_index: int,
    page_size: int,
    read_session: DailyMarketTechnicalUniverseV4ReadSession | None = None,
    selection_query: DailyMarketTechnicalUniverseV4Query | None = None,
    selection: DailyMarketTechnicalUniverseV4ReadSelection | None = None,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> _QueryReadResult:
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_query_cancelled")
    session = read_session
    can_reuse_session = session is not None and session.matches_source(base)
    if not can_reuse_session:
        session = _open_read_session_for_query(base, cancel_callback=cancel_callback)
        selection_query = None
        selection = None
    if session is None:
        raise ValueError("technical_universe_v4_read_session_missing")
    _query_from_session(session, base, cancel_callback=cancel_callback)
    query = session.create_query(
        rule_state_filters=rule_state_filters,
        combine_mode=cast(Any, combine_mode),
        stock_filter=stock_filter,
        sort_key=sort_key,
        descending=descending,
        page_index=page_index,
        page_size=page_size,
        cancel_callback=cancel_callback,
    )
    if (
        selection is None
        or selection_query is None
        or not session.matches_source(selection_query)
        or not _same_query_selection_spec(selection_query, query)
    ):
        selection_query = query
        selection = session.select_stock_codes(
            selection_query,
            cancel_callback=cancel_callback,
        )
    else:
        _query_from_session(session, selection_query, cancel_callback=cancel_callback)
    return _read_selection_page_result(
        session,
        selection_query,
        selection,
        query,
        cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=(
            _read_operation_cancellation_capability
        ),
    )


def _owner_research_cutoff(
    base: DailyMarketTechnicalUniverseV4Query, calendar: OfficialTradingCalendar,
    *, allow_online_probe: bool = True,
) -> datetime:
    for allow_online in ((False, True) if allow_online_probe else (False,)):
        try:
            with calendar.read_operation(allow_online_probe=allow_online) as operation:
                def check(day: object) -> bool | None:
                    state, _reason = operation.is_official_trading_day(cast(Any, day))
                    return state
                return owner_t_plus_one_cutoff(
                    base.decision_date, is_trading_day=check,
                    observed_at=datetime.now(ZoneInfo("Asia/Taipei")),
                )
        except ValueError as exc:
            if allow_online or str(exc) != "owner_t_plus_one_calendar_unknown":
                raise
    raise ValueError("owner_t_plus_one_calendar_unknown")


def _read_quality_query_page(
    base: DailyMarketTechnicalUniverseV4Query,
    *,
    rule_state_filters: Sequence[DailyMarketTechnicalRuleStateFilterV4],
    combine_mode: str,
    stock_filter: Sequence[str],
    sort_key: str,
    descending: bool,
    page_size: int,
    monthly_quality_database: str | Path,
    calendar: OfficialTradingCalendar,
    read_session: DailyMarketTechnicalUniverseV4ReadSession | None,
    source_clock: dict[str, object] | None,
    allow_online_probe: bool = True,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> _QualityReadResult:
    session = read_session if read_session is not None and read_session.matches_source(base) else _open_read_session_for_query(base, cancel_callback=cancel_callback)
    cutoff = _owner_research_cutoff(base, calendar, allow_online_probe=allow_online_probe)
    logical_query = session.create_query(
        rule_state_filters=rule_state_filters, combine_mode=cast(Any, combine_mode),
        stock_filter=stock_filter, sort_key=sort_key, descending=descending,
        page_size=page_size, cancel_callback=cancel_callback,
    )
    population_query = session.create_query(stock_filter=stock_filter, page_size=page_size,
                                            cancel_callback=cancel_callback)
    universe = session.select_stock_codes(population_query, cancel_callback=cancel_callback).stock_codes
    def check_cancel() -> None:
        if _cancelled(cancel_callback):
            raise ValueError("technical_universe_v4_query_cancelled")
    monthly = read_formal_monthly_yoy_snapshot(
        monthly_quality_database, decision_date=cutoff.date(), stock_codes=universe,
        owner_cutoff_at=cutoff, check_cancel=check_cancel,
    )
    if {fact.stock_code for fact in monthly.facts} != set(universe):
        raise ValueError("查詢月營收品質母體不一致")
    eligible, _degraded, _unknown = monthly.current_screening_partition()
    if eligible:
        result = _read_query_page(
            base, rule_state_filters=rule_state_filters, combine_mode=combine_mode,
            stock_filter=eligible, sort_key=sort_key, descending=descending, page_index=0,
            page_size=page_size, read_session=session, cancel_callback=cancel_callback,
            _read_operation_cancellation_capability=_read_operation_cancellation_capability,
        )
    else:
        selection = session.select_stock_codes(logical_query, eligible_stock_codes=(), cancel_callback=cancel_callback)
        result = _read_selection_page_result(
            session, logical_query, selection, logical_query, cancel_callback=cancel_callback,
            _read_operation_cancellation_capability=_read_operation_cancellation_capability,
        )
    return _QualityReadResult(replace(result, source_clock=source_clock), monthly,
                              DailyMarketTechnicalUniverseV4View._lens_context(logical_query), eligible)


def _read_quality_entry_page(
    output_root: Path,
    entry: DailyMarketTechnicalUniverseV4CatalogEntry,
    *,
    monthly_quality_database: str | Path,
    calendar: OfficialTradingCalendar,
    allow_online_probe: bool = True,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> _QualityReadResult:
    raw = _read_entry_page(
        output_root, entry, cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=_read_operation_cancellation_capability,
    )
    base = raw.query
    return _read_quality_query_page(
        base, rule_state_filters=base.rule_state_filters, combine_mode=base.combine_mode,
        stock_filter=base.stock_filter, sort_key=base.sort_key, descending=base.descending,
        page_size=base.page_size, monthly_quality_database=monthly_quality_database,
        calendar=calendar, read_session=raw.read_session, source_clock=raw.source_clock,
        allow_online_probe=allow_online_probe,
        cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=_read_operation_cancellation_capability,
    )


def _read_latest_quality_entry(
    output_root: Path,
    *,
    monthly_quality_database: Path,
    calendar: OfficialTradingCalendar,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> tuple[DailyMarketTechnicalUniverseV4CatalogEntry, _QualityReadResult]:
    """只自動選取整份清冊裡唯一且已完成的最近決策日原件。"""
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_catalog_cancelled")
    page = DailyMarketTechnicalUniverseV4Catalog(output_root).list_page(
        limit=DAILY_MARKET_TECHNICAL_UNIVERSE_V4_CATALOG_MAX_LIMIT
    )
    if not page.scan_complete or page.has_more is not False:
        raise ValueError("無法確認最新版本，請選擇並核驗一筆保存快照")
    if any(entry.metadata_state == "diagnostic" for entry in page.rows):
        raise ValueError("來源清冊有未核件，請選擇並核驗一筆保存快照")
    today = datetime.now(ZoneInfo("Asia/Taipei")).date()
    by_date: dict[date, list[DailyMarketTechnicalUniverseV4CatalogEntry]] = {}
    for entry in page.rows:
        day = entry.decision_date
        if entry.is_selectable and entry.source_status == "complete" and day is not None and day <= today:
            by_date.setdefault(day, []).append(entry)
    if not by_date:
        raise ValueError("目前沒有已完成的技術快照，請用上方「選擇／核驗快照」查看來源")
    newest = by_date[max(by_date)]
    if len(newest) != 1:
        raise ValueError("最新決策日有多筆保存快照，請明確選擇需要的版本")
    entry = newest[0]
    result = _read_quality_entry_page(
        output_root, entry, monthly_quality_database=monthly_quality_database,
        calendar=calendar, allow_online_probe=False, cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=_read_operation_cancellation_capability,
    )
    return entry, result


def _read_lens_batch(
    base: DailyMarketTechnicalUniverseV4Query,
    session: DailyMarketTechnicalUniverseV4ReadSession,
    source_clock: dict[str, object] | None,
    calendar: OfficialTradingCalendar,
    *,
    monthly_quality_database: str | Path,
    current_base: DailyMarketTechnicalUniverseV4Query | None = None,
    current_selected_code: str | None = None,
    current_vertical_scroll: int = 0,
    current_horizontal_scroll: int = 0,
    allow_online_probe: bool = True,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> _LensBatch:
    """一個已核 session 產生三個完整三態組合，不改來源或正式資料。"""
    if not session.matches_source(base) or base.receipt_status != "complete" or session.source_counts.pending_count:
        raise ValueError("組合來源未完成核驗")
    current_base = current_base or base
    if (not session.matches_source(current_base) or current_base.stock_filter != base.stock_filter
            or type(current_vertical_scroll) is not int or current_vertical_scroll < 0
            or type(current_horizontal_scroll) is not int or current_horizontal_scroll < 0):
        raise ValueError("目前條件來源或範圍不一致")
    cutoff = _owner_research_cutoff(base, calendar, allow_online_probe=allow_online_probe)
    keys = ("ma5_20_golden_cross", "kd_golden_cross", "macd_golden_cross")
    if any(key not in base.method_rule_keys for key in keys):
        raise ValueError("來源缺少內建規則")
    identity = f"{base.generation_identity_sha256}:{base.source_clock_identity_sha256}"
    pin = LensSourcePin("每日技術母體", identity, cutoff.date().isoformat(),
                        base.decision_date.isoformat(), base.decision_date.isoformat(),
                        "owner_t_plus_one")
    all_query = session.create_query(stock_filter=base.stock_filter, page_size=base.page_size,
                                     cancel_callback=cancel_callback)
    universe = session.select_stock_codes(all_query, cancel_callback=cancel_callback).stock_codes
    def check_cancel() -> None:
        if _cancelled(cancel_callback):
            raise ValueError("technical_universe_v4_query_cancelled")
    monthly = read_formal_monthly_yoy_snapshot(
        monthly_quality_database, decision_date=cutoff.date(), stock_codes=universe,
        owner_cutoff_at=cutoff, check_cancel=check_cancel,
    )
    monthly.validate_identity()
    facts = {fact.stock_code: fact for fact in monthly.facts}
    if set(facts) != set(universe):
        raise ValueError("組合月營收品質母體不一致")
    eligible, _degraded, _unknown = monthly.current_screening_partition()
    eligible_set = frozenset(eligible)
    if eligible:
        current_result = _read_query_page(
            current_base, rule_state_filters=current_base.rule_state_filters,
            combine_mode=current_base.combine_mode, stock_filter=eligible,
            sort_key=current_base.sort_key, descending=current_base.descending, page_index=0,
            page_size=current_base.page_size, read_session=session, cancel_callback=cancel_callback,
            _read_operation_cancellation_capability=_read_operation_cancellation_capability,
        )
        selected_index = (current_result.selection.stock_codes.index(current_selected_code)
                          if current_selected_code in current_result.selection.stock_codes else None)
        target_page = (selected_index // current_base.page_size if selected_index is not None else
                       min(current_base.page_index, max(0, (current_result.selection.matching_count - 1) // current_base.page_size)))
        if target_page:
            current_result = _read_query_page(
                current_base, rule_state_filters=current_base.rule_state_filters,
                combine_mode=current_base.combine_mode, stock_filter=eligible,
                sort_key=current_base.sort_key, descending=current_base.descending, page_index=target_page,
                page_size=current_base.page_size, read_session=session,
                selection_query=current_result.selection_query, selection=current_result.selection,
                cancel_callback=cancel_callback,
                _read_operation_cancellation_capability=_read_operation_cancellation_capability,
            )
    else:
        empty_query = session.create_query(
            rule_state_filters=current_base.rule_state_filters, combine_mode=current_base.combine_mode,
            stock_filter=current_base.stock_filter, sort_key=current_base.sort_key,
            descending=current_base.descending, page_size=current_base.page_size,
            cancel_callback=cancel_callback,
        )
        empty_selection = session.select_stock_codes(empty_query, eligible_stock_codes=(), cancel_callback=cancel_callback)
        current_result = _read_selection_page_result(
            session, empty_query, empty_selection, empty_query, cancel_callback=cancel_callback,
            _read_operation_cancellation_capability=_read_operation_cancellation_capability,
        )
    current_result = replace(current_result, source_clock=source_clock)
    if current_selected_code not in current_result.selection.stock_codes:
        current_selected_code = None
    def monthly_fact_text(code: str) -> str:
        point = facts[code].current
        if point is None:
            return "正式月營收當期缺件"
        sources = "、".join(f"{source}／{version}" for source, version in point.source_versions)
        return (f"正式月營收期別：{point.period}；品質：{point.state}；可得日：{point.available_date}；"
                f"來源與版本：{sources or '未知'}")
    pages: list[_QueryReadResult] = []
    results: list[LensResult] = []
    for key in keys:
        if _cancelled(cancel_callback):
            raise ValueError("technical_universe_v4_query_cancelled")
        filters = (DailyMarketTechnicalRuleStateFilterV4(rule_key=key, states=("match",)),)
        if eligible:
            result = _read_query_page(
                base, rule_state_filters=filters, combine_mode="AND", stock_filter=eligible,
                sort_key=base.sort_key, descending=base.descending, page_index=0,
                page_size=base.page_size, read_session=session, cancel_callback=cancel_callback,
                _read_operation_cancellation_capability=_read_operation_cancellation_capability,
            )
        else:
            empty_query = session.create_query(rule_state_filters=filters, combine_mode="AND",
                stock_filter=base.stock_filter, sort_key=base.sort_key, descending=base.descending,
                page_size=base.page_size, cancel_callback=cancel_callback)
            empty_selection = session.select_stock_codes(empty_query, eligible_stock_codes=(), cancel_callback=cancel_callback)
            result = _read_selection_page_result(session, empty_query, empty_selection, empty_query,
                cancel_callback=cancel_callback, _read_operation_cancellation_capability=_read_operation_cancellation_capability)
        result = replace(result, source_clock=source_clock)
        unknown_query = session.create_query(
            rule_state_filters=(DailyMarketTechnicalRuleStateFilterV4(rule_key=key, states=("unknown",)),),
            stock_filter=base.stock_filter, page_size=base.page_size, cancel_callback=cancel_callback,
        )
        unknown = set(session.select_stock_codes(unknown_query, eligible_stock_codes=eligible,
                                                 cancel_callback=cancel_callback).stock_codes)
        matching = set(result.selection.stock_codes)
        if matching & unknown or not matching.issubset(universe) or not unknown.issubset(universe):
            raise ValueError("組合母體不一致")
        candidates = tuple(LensCandidate(
            code, "match" if code in matching else "unknown" if code in unknown or code not in eligible_set else "no_match",
            revenue_quality=facts[code].current_screening_state,
            revenue_available_date=facts[code].current.available_date if facts[code].current is not None else None,
            revenue_fact_identity=facts[code].identity_sha256,
            reasons=(f"已保存規則：{_RULE_LABELS[key]}符合",) if code in matching else (),
            warnings=("Owner 核准 T+1 09:00（+08:00）可得研究假設；歷史可得時間未知",
                      monthly_fact_text(code),
                      f"正式月營收品質：{facts[code].reason}；快照 {monthly.identity_sha256}"),
        ) for code in universe)
        results.append(LensResult(key, _RULE_LABELS[key], f"{result.query.query_identity_sha256}:monthly:{monthly.identity_sha256}",
                                  pin, candidates, len(candidates), len(matching), True, True, True,
                                  revenue_quality_filter_applied=True))
        pages.append(result)
    cache_body = "|".join((session.read_session_identity_sha256, cutoff.isoformat(), monthly.identity_sha256,
                           current_result.selection.selection_identity_sha256,
                           *(page.selection.selection_identity_sha256 for page in pages)))
    return _LensBatch(DailyMarketTechnicalUniverseV4View._lens_context(base), session,
                      tuple(results), tuple(pages), hashlib.sha256(cache_body.encode()).hexdigest(), monthly, eligible,
                      current_result, current_selected_code, current_vertical_scroll, current_horizontal_scroll)


def _read_selected_stock(
    query: DailyMarketTechnicalUniverseV4Query,
    row: DailyMarketTechnicalParentV4Row,
    *,
    read_session: DailyMarketTechnicalUniverseV4ReadSession | None = None,
    selection_query: DailyMarketTechnicalUniverseV4Query | None = None,
    selection: DailyMarketTechnicalUniverseV4ReadSelection | None = None,
    cancel_callback: Callable[[], bool] | None = None,
) -> tuple[
    DailyMarketTechnicalUniverseV4Query,
    DailyMarketTechnicalParentV4Row,
    DailyMarketTechnicalUniverseV4Stock,
]:
    session = read_session
    can_reuse_session = session is not None and session.matches_source(query)
    if not can_reuse_session:
        session = _open_read_session_for_query(query, cancel_callback=cancel_callback)
        selection_query = None
        selection = None
    if session is None:
        raise ValueError("technical_universe_v4_read_session_missing")
    exact_query = _query_from_session(session, query, cancel_callback=cancel_callback)
    if (
        selection is None
        or selection_query is None
        or not session.matches_source(selection_query)
        or not _same_query_selection_spec(selection_query, exact_query)
    ):
        selection_query = exact_query
        selection = session.select_stock_codes(
            selection_query,
            cancel_callback=cancel_callback,
        )
    else:
        _query_from_session(session, selection_query, cancel_callback=cancel_callback)
    stock = read_daily_market_technical_universe_v4_stock_from_selection(
        selection,
        row.stock_code,
        session,
        page_index=query.page_index,
        page_size=query.page_size,
        cancel_callback=cancel_callback,
    )
    if (
        stock.origin_query != query
        or stock.snapshot.stock_code != row.stock_code
        or stock.snapshot.snapshot_identity_sha256 != row.snapshot_identity_sha256
        or stock.snapshot.source_identity != row.source_identity
    ):
        raise ValueError("technical_universe_v4_selected_stock_pin_mismatch")
    return query, row, stock


def _read_comparison(
    selections: Sequence[_ComparisonBasketItem],
    *,
    cancel_callback: Callable[[], bool] | None = None,
) -> _ComparisonTaskOutcome:
    try:
        comparison = read_daily_market_technical_universe_v4_comparison(
            tuple((item.query, item.row.stock_code) for item in selections),
            cancel_callback=cancel_callback,
        )
    except DailyMarketTechnicalUniverseV4ComparisonError as exc:
        if exc.code == "technical_universe_v4_comparison_cancelled":
            return _ComparisonTaskOutcome(comparison=None, cancelled=True)
        raise
    return _ComparisonTaskOutcome(comparison=comparison, cancelled=False)


def _read_origin_page(
    query: DailyMarketTechnicalUniverseV4Query,
    stock_code: str,
    *,
    read_session: DailyMarketTechnicalUniverseV4ReadSession | None = None,
    selection_query: DailyMarketTechnicalUniverseV4Query | None = None,
    selection: DailyMarketTechnicalUniverseV4ReadSelection | None = None,
    cancel_callback: Callable[[], bool] | None = None,
    _read_operation_cancellation_capability: object | None = None,
) -> _OriginRestoreResult:
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_origin_restore_cancelled")
    session = read_session
    can_reuse_session = session is not None and session.matches_source(query)
    if not can_reuse_session:
        session = _open_read_session_for_query(query, cancel_callback=cancel_callback)
        selection_query = None
        selection = None
    if session is None:
        raise ValueError("technical_universe_v4_read_session_missing")
    exact_query = _query_from_session(session, query, cancel_callback=cancel_callback)
    if (
        selection is None
        or selection_query is None
        or not session.matches_source(selection_query)
        or not _same_query_selection_spec(selection_query, exact_query)
    ):
        selection_query = exact_query
        selection = session.select_stock_codes(
            selection_query,
            cancel_callback=cancel_callback,
        )
    else:
        _query_from_session(session, selection_query, cancel_callback=cancel_callback)
    result = _read_selection_page_result(
        session,
        selection_query,
        selection,
        exact_query,
        cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=(
            _read_operation_cancellation_capability
        ),
    )
    page = result.page
    if page is None:
        raise ValueError("technical_universe_v4_origin_page_empty")
    if page.query != query or not any(row.stock_code == stock_code for row in page.rows):
        raise ValueError("technical_universe_v4_origin_stock_not_in_pinned_page")
    if _cancelled(cancel_callback):
        raise ValueError("technical_universe_v4_origin_restore_cancelled")
    return _OriginRestoreResult(
        page=page,
        stock_code=stock_code,
        read_session=session,
        selection_query=selection_query,
        selection=selection,
    )


def _query_matches_entry(
    query: DailyMarketTechnicalUniverseV4Query,
    read_session: DailyMarketTechnicalUniverseV4ReadSession,
    entry: DailyMarketTechnicalUniverseV4CatalogEntry,
) -> bool:
    return (
        read_session.matches_source(query)
        and Path(query.store_output_root) == Path(read_session.store_output_root)
        and query.generation_identity_sha256 == entry.generation_identity_sha256
        and query.plan_identity_sha256 == entry.plan_identity_sha256
        and query.plan_sha256 == entry.plan_bytes_sha256
        and query.receipt_identity_sha256 == entry.receipt_identity_sha256
        and query.receipt_sha256 == entry.receipt_bytes_sha256
        and query.receipt_status == entry.source_status
        and query.cohort_identity_sha256 == entry.cohort_identity_sha256
        and query.source_clock_identity_sha256 == entry.source_clock_identity_sha256
        and query.method_contracts_sha256 == entry.method_contracts_sha256
    )


def _open_read_session_for_query(
    query: DailyMarketTechnicalUniverseV4Query,
    *,
    cancel_callback: Callable[[], bool] | None,
) -> DailyMarketTechnicalUniverseV4ReadSession:
    return open_daily_market_technical_universe_v4_read_session(
        store_output_root=query.store_output_root,
        generation_identity_sha256=query.generation_identity_sha256,
        plan_identity_sha256=query.plan_identity_sha256,
        plan_sha256=query.plan_sha256,
        receipt_identity_sha256=query.receipt_identity_sha256,
        receipt_sha256=query.receipt_sha256,
        cancel_callback=cancel_callback,
    )


def _query_from_session(
    session: DailyMarketTechnicalUniverseV4ReadSession,
    query: DailyMarketTechnicalUniverseV4Query,
    *,
    cancel_callback: Callable[[], bool] | None,
) -> DailyMarketTechnicalUniverseV4Query:
    rebuilt = session.create_query(
        rule_state_filters=query.rule_state_filters,
        combine_mode=cast(Any, query.combine_mode),
        stock_filter=query.stock_filter,
        sort_key=query.sort_key,
        descending=query.descending,
        page_index=query.page_index,
        page_size=query.page_size,
        cancel_callback=cancel_callback,
    )
    if rebuilt != query or not session.matches_source(query):
        raise ValueError("technical_universe_v4_query_session_identity_mismatch")
    return rebuilt


def _same_query_selection_spec(
    left: DailyMarketTechnicalUniverseV4Query,
    right: DailyMarketTechnicalUniverseV4Query,
) -> bool:
    left_payload = left.to_dict()
    right_payload = right.to_dict()
    for payload in (left_payload, right_payload):
        payload.pop("page_index", None)
        payload.pop("page_size", None)
        payload.pop("query_identity_sha256", None)
    return left_payload == right_payload


def _read_selection_page_result(
    session: DailyMarketTechnicalUniverseV4ReadSession,
    selection_query: DailyMarketTechnicalUniverseV4Query,
    selection: DailyMarketTechnicalUniverseV4ReadSelection,
    query: DailyMarketTechnicalUniverseV4Query,
    *,
    cancel_callback: Callable[[], bool] | None,
    _read_operation_cancellation_capability: object | None = None,
) -> _QueryReadResult:
    if (
        not session.matches_source(selection_query)
        or not session.matches_source(query)
        or not _same_query_selection_spec(selection_query, query)
    ):
        raise ValueError("technical_universe_v4_read_selection_query_mismatch")
    selection_page = session.read_selection_page(
        selection,
        page_index=query.page_index,
        page_size=query.page_size,
        cancel_callback=cancel_callback,
        _read_operation_cancellation_capability=(
            _read_operation_cancellation_capability
        ),
    )
    page = selection_page.page
    if (
        selection_page.selection_identity_sha256 != selection.selection_identity_sha256
        or selection_page.page_index != query.page_index
        or selection_page.page_size != query.page_size
        or selection_page.matching_count != selection.matching_count
        or (page is not None and page.query != query)
    ):
        raise ValueError("technical_universe_v4_read_selection_page_mismatch")
    return _QueryReadResult(
        query=query,
        read_session=session,
        selection_query=selection_query,
        selection=selection,
        selection_page=selection_page,
    )


def _validate_bookmark_state(
    state: object,
    *,
    cancel_callback: Callable[[], bool] | None = None,
) -> DailyMarketTechnicalUniverseV4BookmarkState:
    """檢查 strict bookmark state 各結果與封存 query、股票 pin 的一致性。"""
    if _cancelled(cancel_callback):
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_cancelled"
        )
    if not isinstance(state, DailyMarketTechnicalUniverseV4BookmarkState):
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_state_type_invalid"
        )
    if (
        not isinstance(state.bookmark, DailyMarketTechnicalUniverseV4Bookmark)
        or not isinstance(state.origin_page, DailyMarketTechnicalUniverseV4Page)
        or not isinstance(state.selected_stock, DailyMarketTechnicalUniverseV4Stock)
    ):
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_state_components_invalid"
        )

    try:
        bookmark = DailyMarketTechnicalUniverseV4Bookmark.from_dict(
            state.bookmark.to_dict()
        )
        query = bookmark.origin_query
    except (DailyMarketTechnicalUniverseV4BookmarkError, TypeError, ValueError) as exc:
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_identity_invalid"
        ) from exc
    if (
        not isinstance(state.origin_page.query, DailyMarketTechnicalUniverseV4Query)
        or not isinstance(state.selected_stock.origin_query, DailyMarketTechnicalUniverseV4Query)
        or any(
            not isinstance(row, DailyMarketTechnicalParentV4Row)
            for row in state.origin_page.rows
        )
        or state.origin_page.query != query
        or state.selected_stock.origin_query != query
    ):
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_query_identity_mismatch"
        )

    code = bookmark.selected_stock_code
    selected_rows = tuple(
        row for row in state.origin_page.rows if row.stock_code == code
    )
    snapshot = state.selected_stock.snapshot
    if (
        len(selected_rows) != 1
        or snapshot.stock_code != code
        or snapshot.snapshot_identity_sha256 != bookmark.selected_snapshot_identity_sha256
        or snapshot.source_identity != bookmark.selected_source_identity
        or selected_rows[0].snapshot_identity_sha256 != bookmark.selected_snapshot_identity_sha256
        or selected_rows[0].source_identity != bookmark.selected_source_identity
    ):
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_selected_identity_mismatch"
        )

    saved_selections = bookmark.comparison_selections
    comparison = state.comparison
    if not saved_selections:
        if comparison is not None:
            raise DailyMarketTechnicalUniverseV4BookmarkError(
                "technical_universe_v4_bookmark_unexpected_comparison"
            )
    else:
        if (
            not isinstance(comparison, DailyMarketTechnicalUniverseV4Comparison)
            or len(comparison.columns) != len(saved_selections)
        ):
            raise DailyMarketTechnicalUniverseV4BookmarkError(
                "technical_universe_v4_bookmark_comparison_missing"
            )
        for saved, column in zip(saved_selections, comparison.columns, strict=True):
            if (
                not isinstance(column.origin_query, DailyMarketTechnicalUniverseV4Query)
                or not isinstance(column.row, DailyMarketTechnicalParentV4Row)
                or column.origin_query != saved.query
                or column.row.stock_code != saved.stock_code
                or column.row.snapshot_identity_sha256 != saved.snapshot_identity_sha256
                or column.row.source_identity != saved.source_identity
            ):
                raise DailyMarketTechnicalUniverseV4BookmarkError(
                    "technical_universe_v4_bookmark_comparison_identity_mismatch"
                )

    if _cancelled(cancel_callback):
        raise DailyMarketTechnicalUniverseV4BookmarkError(
            "technical_universe_v4_bookmark_cancelled"
        )
    return DailyMarketTechnicalUniverseV4BookmarkState(
        bookmark=bookmark,
        origin_page=state.origin_page,
        selected_stock=state.selected_stock,
        comparison=comparison,
    )


def _produce(
    request: DailyMarketTechnicalUniverseV4ProductionRequest,
    *,
    cancel_callback: Callable[[], bool] | None = None,
    official_pointer: Path | None = None,
) -> _ProductionTaskOutcome:
    original_callback = request.cancel_callback

    def is_cancelled() -> bool:
        return _cancelled(cancel_callback) or _cancelled(original_callback)

    prepared = replace(request, cancel_callback=is_cancelled)
    if official_pointer is not None:
        from app_module.selection_current_source_pair import produce_current_selection_bundle
        from app_module.daily_market_technical_official_disposition_bundle_v1 import (
            DailyMarketTechnicalOfficialDispositionBundleWriterV1,
        )
        scope = prepared.research_scope
        if scope is None:
            raise ValueError("official_bundle_explicit_research_scope_required")
        writer = DailyMarketTechnicalOfficialDispositionBundleWriterV1(
            scope.root / "technical_official_disposition", research_scope=scope)
        outcome = produce_current_selection_bundle(
            writer, production_request=prepared, pointer_path=official_pointer)
        return _ProductionTaskOutcome(
            result=outcome.technical_result, cancelled=outcome.technical_result.status == "cancelled",
            official_bundle=outcome.bundle_reference, official_error=outcome.bundle_error_code)
    result = produce_daily_market_technical_universe_v4(prepared)
    return _ProductionTaskOutcome(result=result, cancelled=result.status == "cancelled")


def _deferred_setup_matches_entry(
    setup: DailyMarketTechnicalV4DeferredProductionSetup,
    entry: DailyMarketTechnicalUniverseV4CatalogEntry | None,
) -> bool:
    if entry is None:
        return (
            setup.mode == "new"
            and setup.selected_entry is None
            and setup.selected_receipt_identity_sha256 is None
            and setup.selected_receipt_bytes_sha256 is None
        )
    return (
        setup.mode == "resume"
        and setup.selected_entry == entry
        and setup.selected_receipt_identity_sha256 == entry.receipt_identity_sha256
        and setup.selected_receipt_bytes_sha256 == entry.receipt_bytes_sha256
    )


def _prepared_request_matches_entry(
    request: DailyMarketTechnicalUniverseV4ProductionRequest,
    setup: DailyMarketTechnicalV4DeferredProductionSetup,
    entry: DailyMarketTechnicalUniverseV4CatalogEntry | None,
    *,
    store_output_root: Path,
) -> None:
    if (
        Path(setup.store_output_root).absolute() != store_output_root
        or Path(request.store_output_root).absolute() != store_output_root
    ):
        raise ValueError("producer_store_root_must_match_catalog_root")
    if entry is None:
        if (
            setup.mode != "new"
            or setup.selected_entry is not None
            or request.resume_receipt_identity_sha256 is not None
            or request.expected_resume_receipt_sha256 is not None
        ):
            raise ValueError("new_generation_cannot_carry_resume_pins")
        return
    if (
        not _deferred_setup_matches_entry(setup, entry)
        or request.resume_receipt_identity_sha256 != entry.receipt_identity_sha256
        or request.expected_resume_receipt_sha256 != entry.receipt_bytes_sha256
    ):
        raise ValueError("resume_request_must_match_selected_receipt_pins")


def _prepare_deferred_and_produce(
    setup: DailyMarketTechnicalV4DeferredProductionSetup,
    entry: DailyMarketTechnicalUniverseV4CatalogEntry | None,
    *,
    store_output_root: Path,
    cancel_callback: Callable[[], bool] | None = None,
    official_pointer: Path | None = None,
) -> _ProductionTaskOutcome:
    if _cancelled(cancel_callback):
        return _ProductionTaskOutcome(result=None, cancelled=True)
    request = setup.prepare_request(cancel_callback=cancel_callback)
    if _cancelled(cancel_callback):
        return _ProductionTaskOutcome(result=None, cancelled=True)
    if not isinstance(request, DailyMarketTechnicalUniverseV4ProductionRequest):
        raise TypeError("deferred setup 必須回傳 v4 ProductionRequest")
    _prepared_request_matches_entry(
        request,
        setup,
        entry,
        store_output_root=store_output_root,
    )
    if _cancelled(cancel_callback):
        return _ProductionTaskOutcome(result=None, cancelled=True)
    return _produce(request, cancel_callback=cancel_callback, official_pointer=official_pointer)


class DailyMarketTechnicalUniverseV4View(QWidget):
    """固定 full-N source 的 metadata 列表、strict query、分頁與原來源個股入口。"""

    stockSelected = Signal(object)
    stockPreviewReady = Signal(object)
    comparisonReady = Signal(object)
    bookmarkPrepared = Signal(object)
    cancelRequested = Signal()
    productionFinished = Signal(object)
    officialBundleProduced = Signal(object)
    lensCacheSettled = Signal(bool, str)
    latestSnapshotSettled = Signal(bool, str)

    @property
    def current_query(self) -> DailyMarketTechnicalUniverseV4Query | None:
        return self._query

    @property
    def current_page(self) -> DailyMarketTechnicalUniverseV4Page | None:
        return self._page

    @property
    def selected_source(self) -> DailyMarketTechnicalUniverseV4CatalogEntry | None:
        item = self.sources.currentData()
        return item if isinstance(item, DailyMarketTechnicalUniverseV4CatalogEntry) else None

    def __init__(
        self,
        store_output_root: str | Path,
        parent: QWidget | None = None,
        *,
        production_request_factory: ProductionRequestFactory | None = None,
        quality_config: TWStockConfig | None = None,
    ) -> None:
        super().__init__(parent)
        self.store_output_root = Path(store_output_root).absolute()
        self.production_request_factory = production_request_factory
        self._quality_config = quality_config
        self._worker: TaskWorker | None = None
        self._worker_kind = ""
        self._generation = 0
        self._closing = False
        self._pending: _QueuedOperation | None = None
        self._query: DailyMarketTechnicalUniverseV4Query | None = None
        self._page: DailyMarketTechnicalUniverseV4Page | None = None
        self._condition_recipe_dirty = False
        self._read_session: DailyMarketTechnicalUniverseV4ReadSession | None = None
        self._selection_query: DailyMarketTechnicalUniverseV4Query | None = None
        self._selection: DailyMarketTechnicalUniverseV4ReadSelection | None = None
        self._lens_result_context: tuple[object, ...] | None = None
        self._lens_results: dict[str, _CachedLensResult] = {}
        self._lens_batch: _LensBatch | None = None
        self._lens_origin: _LensOriginState | None = None
        self._manual_quality: _QualityReadResult | None = None
        self._quality_required = False
        self._lens_batch_success = False
        self._latest_snapshot_success = False
        self._screener_conditions_mounted = False
        self._source_clock: dict[str, object] | None = None
        self._source_cursor: str | None = None
        self._catalog_page: DailyMarketTechnicalUniverseV4CatalogPage | None = None
        self._current_entry: DailyMarketTechnicalUniverseV4CatalogEntry | None = None
        self._rule_filters: dict[str, QComboBox] = {}
        self._stock_filter_rejected_text: str | None = None
        self._comparison_basket: list[_ComparisonBasketItem] = []

        root = QVBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(7)

        title = QLabel("每日技術規則研究（v4 保存來源）")
        title.setObjectName("dailyMarketTechnicalUniverseV4Title")
        title.setAccessibleName("每日技術規則研究 v4")
        self.disclaimer = QLabel(
            "只瀏覽已保存的研究來源；五項規則顯示符合、不符合或未知。"
            "母體是來源清冊，不代表全市場、推薦、獲利機率或交易指令。"
            "資料可得時間未知；只供當下重述研究；不授歷史 PIT／可交易資格。"
        )
        self.disclaimer.setObjectName("dailyMarketTechnicalUniverseV4Disclaimer")
        self.disclaimer.setWordWrap(True)
        self.disclaimer.setTextFormat(Qt.TextFormat.PlainText)
        self.disclaimer_more_button = create_more_actions_button(
            targets=[self.disclaimer],
            expanded=False,
            tooltip_collapsed="展開研究限制與來源聲明",
            tooltip_expanded="收合研究限制與來源聲明",
            accessible_name="每日技術規則研究說明展開切換",
        )
        self.disclaimer_more_button.setObjectName("dailyMarketTechnicalUniverseV4DisclaimerMore")
        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.addWidget(title, 1)
        title_row.addWidget(self.disclaimer_more_button, 0)
        root.addLayout(title_row)
        root.addWidget(self.disclaimer)

        source_group = QGroupBox("已保存來源")
        source_group.setObjectName("screenerSourcePreparation")
        source_layout = QGridLayout(source_group)
        self.sources = QComboBox()
        self.sources.setObjectName("dailyMarketTechnicalUniverseV4Sources")
        self.sources.setAccessibleName("已保存的完整技術研究來源")
        self.sources.addItem("請先查詢保存版本，再明確選擇一筆", None)
        self.refresh_button = QPushButton("查詢保存版本")
        self.refresh_button.setObjectName("dailyMarketTechnicalUniverseV4RefreshSources")
        self.load_button = QPushButton("嚴格核驗並讀取")
        self.load_button.setObjectName("dailyMarketTechnicalUniverseV4LoadSource")
        self.load_button.setEnabled(False)
        self.load_button.setToolTip("先查詢並明確選擇一筆可讀取的保存版本。")
        self.more_sources_button = QPushButton("更多版本")
        self.more_sources_button.setObjectName("dailyMarketTechnicalUniverseV4MoreSources")
        self.more_sources_button.setEnabled(False)
        self.produce_button = QPushButton("產製新研究版本")
        self.produce_button.setObjectName("dailyMarketTechnicalUniverseV4Produce")
        self.resume_button = QPushButton("續跑所選版本")
        self.resume_button.setObjectName("dailyMarketTechnicalUniverseV4Resume")
        self.cancel_button = QPushButton("取消目前工作")
        self.cancel_button.setObjectName("dailyMarketTechnicalUniverseV4Cancel")
        self.cancel_button.setEnabled(False)
        self.produce_official_button = QPushButton("產製技術與官方來源研究")
        self.produce_official_button.setObjectName("dailyMarketTechnicalUniverseV4ProduceOfficial")
        self.produce_official_button.setAccessibleName("選取官方保存來源並產製新研究")
        self.produce_official_button.setToolTip("先選取官方來源指標檔，再核對新研究母體與截止時間。")
        self.official_publication_status = QLabel("官方聯合研究尚未產製。")
        self.official_publication_status.setWordWrap(True)
        self.official_publication_status.setTextFormat(Qt.TextFormat.PlainText)
        self.official_publication_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.official_publication_status.setObjectName("dailyMarketTechnicalUniverseV4OfficialPublication")
        self.source_pins = QLabel("尚未選取保存來源。")
        self.source_pins.setObjectName("dailyMarketTechnicalUniverseV4SourcePins")
        self.source_pins.setAccessibleName("保存來源狀態與完整識別資訊")
        self.source_pins.setWordWrap(True)
        self.source_pins.setTextFormat(Qt.TextFormat.PlainText)
        self.source_pins.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_flow_hint = QLabel(
            "載入流程：① 查詢保存版本　② 明確選擇要讀取的版本　③ 按「嚴格核驗並讀取」。"
            "清單不會替你挑選第一筆或最新版本；metadata 列尚未核驗，核驗成功後才會替換表格。"
        )
        self.source_flow_hint.setObjectName("dailyMarketTechnicalUniverseV4SourceFlowHint")
        self.source_flow_hint.setWordWrap(True)
        self.source_flow_hint.setAccessibleName("保存來源載入步驟")
        self.verified_pins = QLabel("尚未嚴格核驗查詢來源。")
        self.verified_pins.setObjectName("dailyMarketTechnicalUniverseV4VerifiedPins")
        self.verified_pins.setAccessibleName("目前表格使用的嚴格核驗來源 pin")
        self.verified_pins.setWordWrap(True)
        self.verified_pins.setTextFormat(Qt.TextFormat.PlainText)
        self.verified_pins.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.source_more_button = create_more_actions_button(
            targets=[
                self.more_sources_button,
                self.produce_official_button,
                self.resume_button,
                self.cancel_button,
                self.official_publication_status,
                self.source_pins,
                self.verified_pins,
            ],
            expanded=False,
            tooltip_collapsed="展開更多來源管理動作與核驗識別資訊",
            tooltip_expanded="收合更多來源管理動作與核驗識別資訊",
            accessible_name="已保存來源更多操作",
        )
        self.source_more_button.setObjectName("dailyMarketTechnicalUniverseV4SourceMore")
        source_layout.addWidget(self.sources, 0, 0, 1, 2)
        source_layout.addWidget(self.load_button, 0, 2)
        source_layout.addWidget(self.refresh_button, 0, 3)
        source_layout.addWidget(self.produce_button, 0, 4)
        source_layout.addWidget(self.source_more_button, 0, 5)
        source_layout.addWidget(self.more_sources_button, 1, 0)
        source_layout.addWidget(self.produce_official_button, 1, 1)
        source_layout.addWidget(self.resume_button, 1, 2)
        source_layout.addWidget(self.cancel_button, 1, 3, 1, 3)
        source_layout.addWidget(self.official_publication_status, 2, 0, 1, 6)
        source_layout.addWidget(self.source_flow_hint, 3, 0, 1, 6)
        source_layout.setColumnStretch(0, 1)
        root.addWidget(source_group)
        root.addWidget(self.source_pins)
        root.addWidget(self.verified_pins)

        filter_group = self.filter_group = QGroupBox("條件與排序")
        filter_group.setObjectName("screenerAdvancedConditions")
        filter_layout = QGridLayout(filter_group)
        self.mode = QComboBox()
        self.mode.setObjectName("dailyMarketTechnicalUniverseV4CombineMode")
        self.mode.setAccessibleName("五項規則組合方式")
        self.mode.addItem("全部符合（AND）", "AND")
        self.mode.addItem("至少一項符合（OR）", "OR")
        self.stock_filter = QLineEdit()
        self.stock_filter.setClearButtonEnabled(True)
        self.stock_filter.setObjectName("dailyMarketTechnicalUniverseV4StockFilter")
        self.stock_filter.setAccessibleName("依股票代碼篩選完整母體")
        self.stock_filter.setPlaceholderText("股票代碼，可用逗號分隔；最多 100,000 檔；空白表示全部")
        self.stock_filter.setMaxLength(_MAX_STOCK_FILTER_TEXT_LENGTH)
        self._workflow_stock_filter_cached_text = ""
        self._workflow_stock_filter_cache: tuple[str, ...] = ()
        self._workflow_stock_filter_parse_pending = False
        self._workflow_stock_filter_invalid = False
        self._workflow_stock_filter_differs = False
        self._workflow_stock_filter_timer = QTimer(self)
        self._workflow_stock_filter_timer.setSingleShot(True)
        self._workflow_stock_filter_timer.setInterval(300)
        self._workflow_stock_filter_timer.timeout.connect(self._parse_workflow_stock_filter)
        self.stock_filter.textChanged.connect(self._schedule_workflow_stock_filter_parse)
        self.stock_filter.inputRejected.connect(self._on_stock_filter_input_rejected)
        self.stock_filter.textEdited.connect(self._on_stock_filter_text_edited)
        filter_layout.addWidget(QLabel("組合方式"), 0, 0)
        filter_layout.addWidget(self.mode, 0, 1)
        filter_layout.addWidget(QLabel("股票"), 0, 2)
        filter_layout.addWidget(self.stock_filter, 0, 3, 1, 3)
        self.rule_filter_container = QWidget()
        self.rule_filter_layout = QGridLayout(self.rule_filter_container)
        self.rule_filter_layout.setContentsMargins(0, 0, 0, 0)
        self.rule_filter_layout.setHorizontalSpacing(8)
        self.rule_filter_layout.setVerticalSpacing(4)
        filter_layout.addWidget(self.rule_filter_container, 1, 0, 1, 6)

        self.sort = QComboBox()
        self.sort.setObjectName("dailyMarketTechnicalUniverseV4Sort")
        self.sort.setAccessibleName("全母體全域排序欄位")
        for key, label in _BASE_SORT_LABELS.items():
            self.sort.addItem(label, key)
        self.descending = QComboBox()
        self.descending.setObjectName("dailyMarketTechnicalUniverseV4SortDirection")
        self.descending.setAccessibleName("全域排序方向")
        self.descending.addItem("升冪", False)
        self.descending.addItem("降冪", True)
        self.page_size = QComboBox()
        self.page_size.setObjectName("dailyMarketTechnicalUniverseV4PageSize")
        self.page_size.setAccessibleName("每頁列數")
        for size in (25, 50, 100, 256):
            self.page_size.addItem(str(size), size)
        self.apply_button = QPushButton("套用全域查詢")
        self.apply_button.setObjectName("dailyMarketTechnicalUniverseV4Apply")
        self.apply_button.setProperty("variant", "primary")
        self.apply_button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.apply_button.setToolTip(
            "條件變更不會自動查詢；按此按鈕後才更新結果表。"
        )
        filter_layout.addWidget(QLabel("排序"), 2, 0)
        filter_layout.addWidget(self.sort, 2, 1, 1, 2)
        filter_layout.addWidget(self.descending, 2, 3)
        filter_layout.addWidget(QLabel("每頁"), 2, 4)
        filter_layout.addWidget(self.page_size, 2, 5)
        query_action_layout = QHBoxLayout()
        query_action_layout.setContentsMargins(0, 2, 0, 0)
        query_action_layout.setSpacing(8)
        query_action_layout.addWidget(self.apply_button)
        self.apply_action_hint = QLabel("條件變更後按此更新結果")
        self.apply_action_hint.setObjectName("dailyMarketTechnicalUniverseV4ApplyHint")
        query_action_layout.addWidget(self.apply_action_hint)
        query_action_layout.addStretch(1)
        filter_layout.addLayout(query_action_layout, 3, 0, 1, 6)
        root.addWidget(filter_group)

        self.summary = QLabel("尚未嚴格核驗保存來源。")
        self.summary.setObjectName("dailyMarketTechnicalUniverseV4Counts")
        self.summary.setAccessibleName("完整母體來源與資料計數")
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.summary)

        self.table = QTableView()
        self.table.setObjectName("dailyMarketTechnicalUniverseV4Rows")
        self.results_model = SavedResearchPageTableModel[
            DailyMarketTechnicalParentV4Row
        ](
            (
                "股票",
                "決策日",
                "最新特徵日",
                "原始列數",
                "MA5／20",
                "K／D",
                "MACD",
                "量能比 20",
                "量能比 5",
            ),
            maximum_page_size=DAILY_MARKET_TECHNICAL_UNIVERSE_V4_QUERY_MAX_PAGE_SIZE,
            parent=self.table,
        )
        self.table.setModel(self.results_model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(False)

        self.empty_results_label = QLabel(
            "尚未載入查詢列。先嚴格核驗保存來源並套用查詢；結果列會顯示於此。"
        )
        self.empty_results_label.setObjectName("dailyMarketTechnicalUniverseV4EmptyResults")
        self.empty_results_label.setAccessibleName("技術研究結果空狀態")
        self.empty_results_label.setWordWrap(True)
        self.empty_results_label.setTextFormat(Qt.TextFormat.PlainText)
        self.empty_results_label.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Maximum,
        )

        self.page_navigation_widget = QWidget()
        self.page_navigation_widget.setObjectName("dailyMarketTechnicalUniverseV4PageNavigation")
        navigation = QHBoxLayout(self.page_navigation_widget)
        navigation.setContentsMargins(0, 0, 0, 0)
        self.previous_button = QPushButton("上一頁")
        self.previous_button.setObjectName("dailyMarketTechnicalUniverseV4Previous")
        self.next_button = QPushButton("下一頁")
        self.next_button.setObjectName("dailyMarketTechnicalUniverseV4Next")
        for button in (self.previous_button, self.next_button):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.open_button = QPushButton("讀取原保存個股證據")
        self.open_button.setObjectName("dailyMarketTechnicalUniverseV4OpenStock")
        self.open_button.setProperty("variant", "primary")
        navigation.addWidget(self.previous_button)
        navigation.addWidget(self.next_button)
        navigation.addStretch(1)
        self.action_groups_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.action_groups_layout.setObjectName("dailyMarketTechnicalUniverseV4ActionGroups")
        self.action_groups_layout.setSpacing(8)
        self.stock_action_group = QGroupBox("所選個股")
        self.stock_action_group.setObjectName("dailyMarketTechnicalUniverseV4StockActions")
        stock_action_layout = QHBoxLayout(self.stock_action_group)
        stock_action_layout.setContentsMargins(8, 6, 8, 6)
        stock_action_layout.addWidget(self.open_button)
        stock_action_layout.addStretch(1)

        self.comparison_action_group = QGroupBox("比較籃")
        self.comparison_action_group.setObjectName("dailyMarketTechnicalUniverseV4ComparisonActions")
        self.comparison_controls_layout = QBoxLayout(
            QBoxLayout.Direction.LeftToRight,
            self.comparison_action_group,
        )
        self.comparison_controls_layout.setContentsMargins(8, 6, 8, 6)
        self.comparison_controls_layout.setSpacing(6)
        self.add_comparison_button = QPushButton("加入比較")
        self.add_comparison_button.setProperty("variant", "secondary")
        self.add_comparison_button.setToolTip("將目前明選股票的原查詢與來源加入比較籃；不讀取其他來源。")
        self.add_comparison_button.setObjectName("dailyMarketTechnicalUniverseV4AddComparison")
        self.clear_comparison_button = QPushButton("清空比較籃")
        self.clear_comparison_button.setProperty("variant", "ghost")
        self.clear_comparison_button.setObjectName("dailyMarketTechnicalUniverseV4ClearComparison")
        self.compare_button = QPushButton("比較原保存研究（2–256 檔）")
        self.compare_button.setProperty("variant", "primary")
        self.compare_button.setObjectName("dailyMarketTechnicalUniverseV4Compare")
        self.compare_button.setEnabled(False)
        self.bookmark_button = QPushButton("收藏目前查詢與比較籃")
        self.bookmark_button.setProperty("variant", "secondary")
        self.bookmark_button.setObjectName("dailyMarketTechnicalUniverseV4Bookmark")
        self.bookmark_button.setEnabled(False)
        for button in (
            self.open_button,
            self.add_comparison_button,
            self.clear_comparison_button,
            self.compare_button,
            self.bookmark_button,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        for button in (
            self.add_comparison_button,
            self.clear_comparison_button,
            self.compare_button,
            self.bookmark_button,
        ):
            self.comparison_controls_layout.addWidget(button)
        self.comparison_controls_layout.addStretch(1)
        self.action_groups_layout.addWidget(self.stock_action_group)
        self.action_groups_layout.addWidget(self.comparison_action_group, 1)
        root.addLayout(self.action_groups_layout)
        root.addWidget(self.empty_results_label)
        root.addWidget(self.table)
        root.addWidget(self.page_navigation_widget)
        self.table.hide()
        self.comparison_basket_label = QLabel("比較籃 0／256；至少 2 檔可比較。")
        self.comparison_basket_label.setObjectName("dailyMarketTechnicalUniverseV4ComparisonBasket")
        self.comparison_basket_label.setAccessibleName("跨頁保留的原保存研究比較清單")
        self.comparison_basket_label.setWordWrap(True)
        self.comparison_basket_label.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.comparison_basket_label)

        self.status = QLabel(
            "來源瀏覽不會讀取最新行情；查詢只讀明示保存的 v4 版本。"
        )
        self.status.setObjectName("dailyMarketTechnicalUniverseV4Status")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.status)
        root.addStretch(1)
        # 允許父級 viewport 縮窄後觸發 resizeEvent，讓操作群組先切直向再量測最小寬度。
        self.setMinimumWidth(0)

        self.refresh_button.clicked.connect(self.refresh_sources)
        self.more_sources_button.clicked.connect(lambda: self.refresh_sources(append=True))
        self.load_button.clicked.connect(self.load_selected)
        self.produce_button.clicked.connect(self.produce_new)
        self.produce_official_button.clicked.connect(self.produce_with_official_sources)
        self.resume_button.clicked.connect(self.resume_selected)
        self.apply_button.clicked.connect(self.apply_query)
        self.previous_button.clicked.connect(lambda: self.change_page(-1))
        self.next_button.clicked.connect(lambda: self.change_page(1))
        self.open_button.clicked.connect(self.open_selected_stock)
        self.add_comparison_button.clicked.connect(self.add_selected_to_comparison)
        self.clear_comparison_button.clicked.connect(self.clear_comparison_basket)
        self.compare_button.clicked.connect(self.compare_basket)
        self.bookmark_button.clicked.connect(self.prepare_bookmark)
        self.cancel_button.clicked.connect(self.cancel)
        self.sources.currentIndexChanged.connect(self._show_selected_metadata)
        self.table.doubleClicked.connect(lambda _index: self.open_selected_stock())
        self._set_page_controls()
        if self.production_request_factory is None:
            self.produce_button.setEnabled(False)
            self.produce_official_button.setEnabled(False)
            self.resume_button.setEnabled(False)
            self.produce_button.setToolTip("由每日研究入口提供明示 source／cohort／cutoff 請求後啟用。")
            self.resume_button.setToolTip("由每日研究入口提供原 source／cohort／cutoff 請求後啟用。")

    def mount_screener_conditions(self, pane: QScrollArea) -> None:
        """組裝自訂篩選時將本來源條件固定在左欄。"""
        self._screener_conditions_mounted = True
        self.filter_group.setObjectName("dailyMarketTechnicalV4NativeConditions")
        self.filter_group.hide()
        self.apply_button.hide()
        self.apply_action_hint.hide()
        populated = self.rule_filter_layout.count()
        for index in range(populated):
            item = self.rule_filter_layout.takeAt(0)
            field = item.widget() if item is not None else None
            if field is not None:
                self.rule_filter_layout.addWidget(field, index // 2, index % 2)
        form = QGroupBox("篩選條件")
        layout = QFormLayout(form)
        layout.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.stock_filter.setPlaceholderText("代號用逗號分隔，空白表示全部")
        self.sort.setMinimumContentsLength(12)
        self.sort.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addRow("股票代號", self.stock_filter)
        layout.addRow("規則組合", self.mode)
        layout.addRow(self.rule_filter_container)
        layout.addRow("排序欄位", self.sort)
        layout.addRow("排序方向", self.descending)
        layout.addRow("每頁列數", self.page_size)
        content = QWidget()
        sidebar = QVBoxLayout(content)
        sidebar.setContentsMargins(0, 0, 3, 0)
        sidebar.addWidget(form)
        sidebar.addStretch(1)
        pane.setWidget(content)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        direction = (
            QBoxLayout.Direction.LeftToRight
            if self.width() >= 760
            else QBoxLayout.Direction.TopToBottom
        )
        if self.action_groups_layout.direction() != direction:
            self.action_groups_layout.setDirection(direction)
        if self.comparison_controls_layout.direction() != direction:
            self.comparison_controls_layout.setDirection(direction)

    def refresh_sources(self, *, append: bool = False) -> None:
        cursor = self._source_cursor if append else None
        if append and cursor is None:
            self.status.setText("目前沒有可續讀的 catalog cursor；重新查詢保存版本。")
            return

        def apply(value: object) -> None:
            if not isinstance(value, DailyMarketTechnicalUniverseV4CatalogPage):
                self.status.setText("保存版本列表格式不符；原列表保留。")
                return
            if not append:
                self.sources.clear()
                self.sources.addItem("請明確選擇一筆保存版本", None)
            self._catalog_page = value
            for entry in value.rows:
                self.sources.addItem(self._catalog_label(entry), entry)
            self._source_cursor = value.next_cursor
            self.more_sources_button.setEnabled(value.next_cursor is not None)
            if not value.scan_complete:
                self.status.setText(
                    f"來源 inventory 尚未完整：掃描 {value.scanned_entry_count} 筆；"
                    "不能判定未列版本不存在。重新查詢可重新開始有界掃描。"
                )
            elif value.source_inventory_state == "no_saved_generations":
                self.status.setText("此保存根沒有已保存來源；空清單與零納入來源是不同狀態。")
            elif not value.rows:
                self.status.setText("已掃描保存根，沒有可列出的終端版本。")
            else:
                self.status.setText(
                    f"載入 {len(value.rows)} 筆 metadata 列；選取後仍要嚴格核驗來源鏈。"
                )
            if value.rows:
                self._show_selected_metadata()

        self._start(
            "查詢保存版本",
            lambda cancel_callback=None: _read_catalog_page(
                self.store_output_root,
                cursor,
                cancel_callback=cancel_callback,
            ),
            apply,
        )

    def load_selected(self) -> None:
        entry = self.selected_source
        if entry is None or not entry.is_selectable:
            self.status.setText("請選擇一筆可讀取的保存版本；診斷列不能載入。")
            return
        def apply(value: object) -> None:
            if isinstance(value, _QualityReadResult):
                if self._apply_quality_result(value):
                    self._current_entry = entry
                return
            if not isinstance(value, _QueryReadResult) or self._quality_required:
                self.status.setText("嚴格來源查詢回傳格式不符；目前畫面保留。")
                return
            if self._show_query_result(value):
                self._current_entry = entry

        config = (self._quality_config or TWStockConfig()) if self._quality_required else None
        calendar = (OfficialTradingCalendar(db_path=config.db_file, calendar_cache_path=config.official_calendar_cache_path)
                    if config is not None else None)
        self._start("嚴格核驗來源", lambda cancel_callback=None, _read_operation_cancellation_capability=None:
                    _read_quality_entry_page(
                        self.store_output_root, entry, monthly_quality_database=config.db_file,
                        calendar=calendar, cancel_callback=cancel_callback,
                        _read_operation_cancellation_capability=_read_operation_cancellation_capability,
                    ) if config is not None and calendar is not None else _read_entry_page(
                        self.store_output_root, entry, cancel_callback=cancel_callback,
                        _read_operation_cancellation_capability=_read_operation_cancellation_capability,
                    ), apply)

    def screener_load_latest_verified(self) -> bool:
        """在背景唯讀核驗唯一最新快照，保留明選舊版本的入口。"""
        if self._worker is not None or self._pending is not None or self._closing or not self._quality_required:
            return False
        if self.workflow_has_unapplied_query_changes():
            self.status.setText("目前條件尚未套用，請先確認後再換快照。")
            return False
        config = self._quality_config or TWStockConfig()
        calendar = OfficialTradingCalendar(db_path=config.db_file, calendar_cache_path=config.official_calendar_cache_path)
        self._latest_snapshot_success = False

        def apply(value: object) -> None:
            entry, result = cast(tuple[DailyMarketTechnicalUniverseV4CatalogEntry, _QualityReadResult], value)
            if self._apply_quality_result(result):
                self._current_entry = entry
                self._latest_snapshot_success = True

        self._start(
            "讀取最新保存快照",
            lambda cancel_callback=None, _read_operation_cancellation_capability=None: _read_latest_quality_entry(
                self.store_output_root, monthly_quality_database=config.db_file, calendar=calendar,
                cancel_callback=cancel_callback,
                _read_operation_cancellation_capability=_read_operation_cancellation_capability,
            ),
            apply,
            kind="latest_snapshot",
        )
        return True

    def apply_query(self) -> None:
        if self._stock_filter_rejected_text == self.stock_filter.text():
            self.status.setText("股票代碼輸入超過欄位上限，未套用；請縮短清單後再試。")
            return
        base = self._query
        if base is None:
            self.status.setText("請先嚴格核驗並讀取一筆保存來源。")
            return
        try:
            filters = self._selected_rule_state_filters()
            stock_codes = self._parse_stock_filter(self.stock_filter.text())
        except ValueError as exc:
            self.status.setText(f"查詢條件無效：{exc}")
            return

        combine_mode = str(self.mode.currentData())
        sort_key = str(self.sort.currentData())
        descending = bool(self.descending.currentData())
        page_size = int(self.page_size.currentData())
        read_session = self._read_session
        if self._quality_required or self._lens_batch is not None or self._manual_quality is not None:
            config = self._quality_config or TWStockConfig()
            calendar = OfficialTradingCalendar(db_path=config.db_file, calendar_cache_path=config.official_calendar_cache_path)
            self._start("更新全域查詢", lambda cancel_callback=None, _read_operation_cancellation_capability=None:
                        _read_quality_query_page(
                            base, rule_state_filters=filters, combine_mode=combine_mode,
                            stock_filter=stock_codes, sort_key=sort_key, descending=descending,
                            page_size=page_size, monthly_quality_database=config.db_file, calendar=calendar,
                            read_session=read_session, source_clock=self._source_clock, cancel_callback=cancel_callback,
                            _read_operation_cancellation_capability=_read_operation_cancellation_capability,
                        ), self._apply_condition_recipe_query_result)
            return
        self._start(
            "更新全域查詢",
            lambda cancel_callback=None, _read_operation_cancellation_capability=None: _read_query_page(
                base,
                rule_state_filters=filters,
                combine_mode=combine_mode,
                stock_filter=stock_codes,
                sort_key=sort_key,
                descending=descending,
                page_index=0,
                page_size=page_size,
                read_session=read_session,
                cancel_callback=cancel_callback,
                _read_operation_cancellation_capability=(
                    _read_operation_cancellation_capability
                ),
            ),
            self._apply_condition_recipe_query_result,
        )

    def _apply_condition_recipe_query_result(self, value: object) -> None:
        """只有明確查詢成功套用新結果後，才解除範本收藏鎖。"""
        if isinstance(value, _QualityReadResult):
            if not self._apply_quality_result(value):
                return
            self._condition_recipe_dirty = False
            self._set_page_controls()
            return
        if self._quality_required:
            self.status.setText("查詢未提供正式月營收品質快照；原結果保留。")
            return
        if isinstance(value, _QueryReadResult) and self._lens_batch is not None:
            # 一般重查沒有沿用本次月營收快照，不能冒充已核對的組合批次。
            self._lens_batch = None
            self._lens_results.clear()
            self._lens_result_context = None
            self._lens_origin = None
        if not self._apply_query_result(value):
            return
        self._condition_recipe_dirty = False
        self._set_page_controls()

    def _apply_quality_result(self, value: _QualityReadResult) -> bool:
        previous = (self._manual_quality, self._lens_batch, self._lens_results,
                    self._lens_result_context, self._lens_origin)
        same_quality = bool(
            self._manual_quality is not None
            and self._manual_quality.result.read_session is value.result.read_session
            and self._manual_quality.source_context == value.source_context
            and self._manual_quality.monthly_quality.identity_sha256 == value.monthly_quality.identity_sha256
        )
        self._manual_quality = value
        self._lens_batch = None
        self._lens_results = dict(self._lens_results) if same_quality else {}
        self._lens_result_context = value.source_context if same_quality else None
        self._lens_origin = None
        if not self._apply_query_result(value.result, source_clock=value.result.source_clock):
            (self._manual_quality, self._lens_batch, self._lens_results,
             self._lens_result_context, self._lens_origin) = previous
            return False
        return True

    def apply_condition_recipe(self, recipe_key: str) -> bool:
        """只替換已保存來源的規則篩選；不改來源、不執行查詢。"""
        recipe_rules = {
            "ma5_20_golden_cross": "ma5_20_golden_cross",
            "kd_golden_cross": "kd_golden_cross",
            "macd_golden_cross": "macd_golden_cross",
        }
        rule_key = recipe_rules.get(recipe_key)
        query = self._query
        if (
            rule_key is None
            or query is None
            or self._closing
            or self._worker is not None
            or self._pending is not None
            or rule_key not in query.method_rule_keys
            or rule_key not in self._rule_filters
        ):
            return False

        mode_index = self.mode.findData("AND")
        indexes: dict[str, int] = {}
        for key, combo in self._rule_filters.items():
            filter_id = "match" if key == rule_key else _NO_STATE_FILTER
            index = combo.findData(filter_id)
            if index < 0:
                return False
            indexes[key] = index
        if mode_index < 0:
            return False

        # 擋住任何目前或未來的控件變更副作用；查詢只能由使用者按按鈕啟動。
        blockers = [QSignalBlocker(self.mode)]
        blockers.extend(QSignalBlocker(combo) for combo in self._rule_filters.values())
        self.mode.setCurrentIndex(mode_index)
        for key, combo in self._rule_filters.items():
            combo.setCurrentIndex(indexes[key])
        del blockers
        self._condition_recipe_dirty = True
        self.bookmark_button.setEnabled(False)
        self.status.setText("範本條件已變更；請先成功套用全域查詢，再收藏新條件。")
        return True

    def apply_condition_recipe_and_query(self, recipe_key: str) -> bool:
        """明確套用單一篩選捷徑並啟動既有唯讀查詢。"""
        if not self.apply_condition_recipe(recipe_key):
            return False
        self.status.setText("條件已套用，正在查詢核驗來源；完成後查看結果表。")
        self.apply_query()
        return True

    def workflow_has_unapplied_query_changes(self) -> bool:
        """回報目前控制是否偏離已核驗的查詢；不建立或執行新查詢。"""
        query = self._query
        if query is None:
            return False
        if self._workflow_stock_filter_parse_pending or self.stock_filter.text() != self._workflow_stock_filter_cached_text:
            return True
        if self._workflow_stock_filter_invalid:
            return True
        try:
            rule_filters = self._selected_rule_state_filters()
        except (TypeError, ValueError):
            return True
        try:
            page_size = int(self.page_size.currentData())
        except (TypeError, ValueError):
            return True
        return bool(
            self._condition_recipe_dirty
            or str(self.mode.currentData()) != query.combine_mode
            or self._workflow_stock_filter_differs
            or rule_filters != query.rule_state_filters
            or str(self.sort.currentData()) != query.sort_key
            or bool(self.descending.currentData()) != query.descending
            or page_size != query.page_size
        )

    def screener_workflow_context_snapshot(self) -> ScreenerWorkflowSnapshot:
        """提供既有來源狀態的唯讀摘要，不執行讀取、核驗或查詢。"""
        query = self._query
        selected = self._selection
        busy = self._worker is not None or self._pending is not None
        version = None
        if query is not None and self._read_session is not None and self._read_session.matches_source(query):
            version = ScreenerVersionIdentity(
                "已核驗每日技術來源", query.decision_date.isoformat(),
                f"{query.generation_identity_sha256}:{query.source_clock_identity_sha256}",
            )
        state = "loading" if busy else (
            "verified" if version is not None and query is not None and query.receipt_status == "complete"
            else "degraded" if version is not None else "not_loaded"
        )
        changed = self.workflow_has_unapplied_query_changes() if query is not None else None
        query_state = "running" if busy else (
            "needs_query" if self._quality_required and query is not None and not self._current_quality_selection() else
            "needs_query" if changed else "complete" if version is not None and selected is not None else "not_ready"
        )
        quality = "月營收降級品質尚未核對；來源可得時間未知；僅供目前研究，非歷史 PIT。" if version is not None else None
        if self._current_quality_selection():
            quality = "月營收已排除降級與未知；Owner 核准 T+1 09:00（+08:00）研究假設；非歷史 PIT。"
        elif self.screener_lens_cache_identity() is not None:
            quality = ("月營收已排除降級與未知；Owner 核准 T+1 09:00（+08:00）研究假設；非歷史 PIT。"
                       if self._current_quality_selection() else
                       "月營收未核對（目前條件）；已完成組合已排除降級與未知；Owner 核准 T+1 研究假設；非歷史 PIT。")
        monthly = self._current_monthly_quality()
        return ScreenerWorkflowSnapshot(
            source_state=cast(ScreenerSourceState, state),
            source_summary=self.workflow_source_summary(),
            workflow_mode="verify_then_query",
            result_version=version,
            selected_version=None,
            quality=quality,
            conditions_summary=self.workflow_conditions_summary() if query is not None else "尚未設定已核驗來源。",
            conditions_changed=changed,
            query_state=cast(ScreenerQueryState, query_state),
            results_summary=self.workflow_results_summary(),
            research_decision_date=monthly.decision_date if monthly is not None else None,
            source_cutoff_date=query.decision_date.isoformat() if query is not None else None,
        )

    def screener_workflow_candidate_count(self) -> int | None:
        """讀取來源選取的全母體計數；不把未知規則結果稱為符合。"""
        if (self._selection is None or self._query is None or self._selection_query is None
                or self._worker is not None or self._pending is not None
                or self.workflow_has_unapplied_query_changes()
                or (self._quality_required and not self._current_quality_selection())
                or not _same_query_selection_spec(self._selection_query, self._query)):
            return None
        value = self._selection.matching_count
        return value if type(value) is int and value >= 0 else None

    def screener_lens_unavailable_reason(self) -> str:
        if self._query is not None and (self._query.receipt_status != "complete"
                                        or (self._read_session is not None and self._read_session.source_counts.pending_count)):
            return "來源尚未完整處理；可查看已核品質的部分結果，但不可彙整全部組合。"
        return "請明確按一鍵查詢各組合；採 Owner 核准 T+1 研究假設。"

    def screener_lens_cache_identity(self) -> str | None:
        batch, query = self._lens_batch, self._query
        if (batch is None or query is None or batch.session is not self._read_session
                or batch.source_context != self._lens_context_for_query(query)
                or not batch.session.matches_source(query)):
            return None
        return batch.identity

    def screener_lens_cached_results(self) -> tuple[LensResult, ...] | None:
        return self._lens_batch.results if self.screener_lens_cache_identity() is not None and self._lens_batch else None

    def screener_lens_select_cached(self, lens_id: str) -> bool:
        return self.screener_workflow_select_cached_lens(lens_id)

    def screener_set_quality_required(self, required: bool) -> None:
        """只切換顯示與後續查詢政策；不讀取來源或執行查詢。"""
        if self._quality_required == required:
            return
        self._quality_required = required
        self._set_page_controls()
        if required and self._query is not None and not self._current_quality_selection():
            self.status.setText("目前結果尚未核對月營收品質；請重新查詢或一鍵查詢各組合。")

    def screener_quality_ready(self) -> bool:
        """只回報目前 selection 是否綁定已核品質快照。"""
        return self._current_quality_selection()

    def screener_stock_quality_evidence(self, stock_code: str) -> str | None:
        """只回讀目前已核品質 selection 所選股票的正式資料事實。"""
        if (not self._current_quality_selection() or self._selection is None
                or stock_code not in self._selection.stock_codes):
            return None
        monthly = self._current_monthly_quality()
        if monthly is None:
            return None
        # 工作器已驗快照身分；資料物件不可變，逐股顯示不再整批重算 hash。
        fact = monthly.fact_for_stock(stock_code)
        if fact is None or fact.current_screening_state != "observed" or fact.current is None:
            return None
        point = fact.current
        versions = "、".join(f"{source}／{version}" for source, version in point.source_versions)
        return (f"正式月營收品質\n期別：{point.period}；品質：{point.state}；可得日：{point.available_date}\n"
                f"來源與版本：{versions or '未知'}\n決策日：{monthly.decision_date}；品質事實：{fact.identity_sha256}\n"
                f"品質快照：{monthly.identity_sha256}\nOwner T+1 09:00 研究假設；非歷史 PIT。")

    def _current_monthly_quality(self) -> FormalMonthlyYoYSnapshot | None:
        if not self._current_quality_selection():
            return None
        if self._manual_quality is not None:
            return self._manual_quality.monthly_quality
        return self._lens_batch.monthly_quality if self._lens_batch is not None else None

    def _quality_basket_allowed(self) -> bool:
        if not self._quality_required:
            return True
        monthly = self._current_monthly_quality()
        if monthly is None or self._query is None:
            return False
        if not self._comparison_basket:
            return True
        eligible = (self._manual_quality.eligible_stock_codes if self._manual_quality is not None
                    else self._lens_batch.eligible_stock_codes if self._lens_batch is not None else ())
        allowed = frozenset(eligible)
        return all(self._same_source_pins(item.query, self._query) and item.row.stock_code in allowed
                   for item in self._comparison_basket)

    def screener_lens_restore_current(self) -> bool:
        """返回切換組合前的目前條件，不讀取來源或執行查詢。"""
        origin = self._lens_origin
        if (origin is None or self._lens_batch is None or origin.session is not self._read_session
                or self._lens_batch.source_context != self._lens_context_for_query(origin.query)):
            return False
        self._capture_cached_lens_position()
        if origin.page is None:
            empty = DailyMarketTechnicalUniverseV4ReadSelectionPage(
                origin.selection.selection_identity_sha256, origin.query.page_index,
                origin.query.page_size, 0, 0, None,
            )
            if not self._apply_query_result(_QueryReadResult(
                origin.query, origin.session, origin.selection_query, origin.selection, empty, self._source_clock,
            ), source_clock=self._source_clock):
                return False
        else:
            self._show_page(origin.page, source_clock=self._source_clock, read_session=origin.session,
                            selection_query=origin.selection_query, selection=origin.selection,
                            selected_stock_code=origin.selected_code)
        self.table.doItemsLayout()
        self.table.verticalScrollBar().setValue(origin.vertical_scroll)
        self.table.horizontalScrollBar().setValue(origin.horizontal_scroll)
        return True

    def screener_lens_prepare(self, *, allow_online_probe: bool = True) -> bool:
        """僅在使用者按下一鍵查詢時啟動，沿已核 session 在背景計算。"""
        base, session = self._query, self._read_session
        if (base is None or session is None or self._worker is not None or self._pending is not None
                or self._closing or self.workflow_has_unapplied_query_changes()
                or not session.matches_source(base)):
            return False
        if base.receipt_status != "complete" or session.source_counts.pending_count:
            self.status.setText("來源尚未完整處理；不可彙整全部組合。")
            return False
        config = self._quality_config or TWStockConfig()
        calendar = OfficialTradingCalendar(db_path=config.db_file,
                                           calendar_cache_path=config.official_calendar_cache_path)
        logical_filter = self._logical_stock_filter(base)
        if logical_filter != base.stock_filter:
            base = session.create_query(
                rule_state_filters=base.rule_state_filters, combine_mode=base.combine_mode,
                stock_filter=logical_filter, sort_key=base.sort_key, descending=base.descending,
                page_index=base.page_index, page_size=base.page_size,
            )
        origin = self._lens_origin
        if (origin is not None and origin.session is session and self._lens_batch is not None
                and self._lens_context_for_query(origin.query) == self._lens_batch.source_context):
            original = origin.query
            current_base = session.create_query(
                rule_state_filters=original.rule_state_filters, combine_mode=original.combine_mode,
                stock_filter=logical_filter, sort_key=original.sort_key, descending=original.descending,
                page_index=original.page_index, page_size=original.page_size,
            )
            current_selected_code = origin.selected_code
            current_vertical_scroll, current_horizontal_scroll = origin.vertical_scroll, origin.horizontal_scroll
        else:
            current_base = base
            selected = self._selected_row()
            current_selected_code = selected.stock_code if selected is not None else None
            current_vertical_scroll = self.table.verticalScrollBar().value()
            current_horizontal_scroll = self.table.horizontalScrollBar().value()
        self._lens_batch_success = False
        self._start("一鍵查詢各組合", lambda cancel_callback=None, _read_operation_cancellation_capability=None:
                    _read_lens_batch(base, session, self._source_clock, calendar, monthly_quality_database=config.db_file,
                                     current_base=current_base, current_selected_code=current_selected_code,
                                     current_vertical_scroll=current_vertical_scroll,
                                     current_horizontal_scroll=current_horizontal_scroll,
                                     allow_online_probe=allow_online_probe,
                                     cancel_callback=cancel_callback,
                                     _read_operation_cancellation_capability=_read_operation_cancellation_capability),
                    self._apply_lens_batch, kind="lens_batch")
        return True

    def _apply_lens_batch(self, value: object) -> None:
        if (not isinstance(value, _LensBatch) or self._query is None
                or value.session is not self._read_session
                or value.source_context != self._lens_context_for_query(self._query)):
            self.status.setText("組合來源或範圍已改變；請重新查詢。")
            return
        selected_lens = self._single_lens_key(self._query) if self._current_quality_selection() else None
        self._lens_result_context = value.source_context
        self._manual_quality = None
        self._lens_results = {result.lens_id: _CachedLensResult(page, page.page)
                              for result, page in zip(value.results, value.pages, strict=True)}
        self._lens_batch = value
        current = value.current_result
        self._lens_origin = _LensOriginState(
            current.query, current.page if current.selection.matching_count else None,
            current.read_session, current.selection_query, current.selection,
            value.current_selected_code, value.current_vertical_scroll, value.current_horizontal_scroll,
        )
        if selected_lens is not None:
            cached = self._lens_results.get(selected_lens)
            if cached is None or not self._apply_query_result(cached.result, source_clock=cached.result.source_clock):
                self._lens_batch = None
                self.status.setText("組合品質更新後無法重建目前清單；請重新查詢。")
                return
        elif not self.screener_lens_restore_current():
            self._lens_batch = None
            self.status.setText("組合品質更新後無法重建目前條件；請重新查詢。")
            return
        self._lens_batch_success = True
        self.status.setText(f"各組合查詢完成；月營收品質合格 {len(value.eligible_stock_codes)} 檔，"
                            f"快照 {value.monthly_quality.identity_sha256[:12]}；採 Owner 核准 T+1 09:00（+08:00）研究假設。")

    def screener_workflow_lens_count(self, lens_id: str) -> int | None:
        """只讀同來源、相同股票範圍的已完成單規則計數。"""
        if self._quality_required and not self._current_quality_selection():
            return None
        query = self._query
        if (query is not None and self._lens_result_context == self._lens_context_for_query(query)
                and (self._worker is None or self._worker_kind == "stock_preview")
                and self._pending is None
                and not self._workflow_stock_filter_parse_pending
                and not self._workflow_stock_filter_invalid
                and self.stock_filter.text() == self._workflow_stock_filter_cached_text
                and self._workflow_stock_filter_cache == self._logical_stock_filter(query)):
            cached = self._lens_results.get(lens_id)
            if (cached is not None and cached.result.read_session is self._read_session
                    and cached.result.read_session.matches_source(query)):
                return cached.result.selection.matching_count
        if (query is None or query.receipt_status != "complete" or self._read_session is None
                or self._read_session.source_counts.pending_count != 0
                or query.combine_mode != "AND" or len(query.rule_state_filters) != 1):
            return None
        rule = query.rule_state_filters[0]
        if rule.rule_key != lens_id or rule.states != ("match",):
            return None
        return self.screener_workflow_candidate_count()

    @staticmethod
    def _lens_context(query: DailyMarketTechnicalUniverseV4Query) -> tuple[object, ...]:
        return (
            query.store_output_root, query.generation_identity_sha256,
            query.plan_identity_sha256, query.plan_sha256, query.receipt_identity_sha256,
            query.receipt_sha256, query.cohort_identity_sha256,
            query.source_clock_identity_sha256, query.method_contracts_sha256,
            query.universe_id, query.population_version, query.decision_date, query.stock_filter,
        )

    def _lens_context_for_query(self, query: DailyMarketTechnicalUniverseV4Query) -> tuple[object, ...]:
        """已核組合的物理代碼清冊不取代使用者原本的邏輯條件。"""
        context = self._lens_context(query)
        manual = self._manual_quality
        if (manual is not None and manual.result.read_session is self._read_session
                and manual.result.read_session.matches_source(query)
                and _same_query_selection_spec(manual.result.query, query)):
            return manual.source_context
        batch = self._lens_batch
        if batch is None or context[:-1] != batch.source_context[:-1]:
            return context
        if (batch.current_result.read_session is batch.session
                and _same_query_selection_spec(batch.current_result.query, query)):
            return batch.source_context
        lens_id = self._single_lens_key(query)
        cached = self._lens_results.get(lens_id) if lens_id is not None else None
        if (cached is not None and cached.result.read_session is batch.session
                and _same_query_selection_spec(cached.result.query, query)):
            return batch.source_context
        return context

    def _logical_stock_filter(self, query: DailyMarketTechnicalUniverseV4Query) -> tuple[str, ...]:
        manual = self._manual_quality
        if (manual is not None and manual.result.read_session is self._read_session
                and manual.result.read_session.matches_source(query)
                and _same_query_selection_spec(manual.result.query, query)):
            return cast(tuple[str, ...], manual.source_context[-1])
        batch = self._lens_batch
        if batch is not None and self._lens_context_for_query(query) == batch.source_context:
            return cast(tuple[str, ...], batch.source_context[-1])
        return query.stock_filter

    def _current_quality_selection(self) -> bool:
        if self._query is None or self._selection is None:
            return False
        manual = self._manual_quality
        if (manual is not None and manual.result.read_session is self._read_session
                and manual.result.selection.selection_identity_sha256 == self._selection.selection_identity_sha256
                and _same_query_selection_spec(manual.result.query, self._query)):
            return True
        if self._lens_batch is None:
            return False
        current = self._lens_batch.current_result
        if (current.read_session is self._read_session
                and current.selection.selection_identity_sha256 == self._selection.selection_identity_sha256
                and _same_query_selection_spec(current.query, self._query)):
            return True
        key = self._single_lens_key(self._query)
        cached = self._lens_results.get(key) if key is not None else None
        return bool(cached is not None and cached.result.read_session is self._read_session
                    and cached.result.selection.selection_identity_sha256 == self._selection.selection_identity_sha256
                    and _same_query_selection_spec(cached.result.query, self._query))

    @staticmethod
    def _single_lens_key(query: DailyMarketTechnicalUniverseV4Query) -> str | None:
        if query.combine_mode != "AND" or len(query.rule_state_filters) != 1:
            return None
        rule = query.rule_state_filters[0]
        return rule.rule_key if rule.states == ("match",) else None

    def _capture_cached_lens_position(self) -> None:
        query = self._query
        if query is None or self._lens_result_context != self._lens_context_for_query(query):
            return
        lens_id = self._single_lens_key(query)
        cached = self._lens_results.get(lens_id) if lens_id is not None else None
        if (cached is None or cached.result.read_session is not self._read_session
                or not cached.result.read_session.matches_source(query)
                or not _same_query_selection_spec(cached.result.selection_query, query)):
            return
        cached.page = self._page
        selected = self._selected_row()
        cached.selected_code = selected.stock_code if selected is not None else None
        cached.vertical_scroll = self.table.verticalScrollBar().value()
        cached.horizontal_scroll = self.table.horizontalScrollBar().value()

    def _remember_lens_result(self, value: _QueryReadResult) -> None:
        query = value.query
        lens_id = self._single_lens_key(query)
        if (lens_id is None or query.receipt_status != "complete"
                or value.read_session.source_counts.pending_count != 0
                or (value.page is not None and not value.page.is_complete)):
            return
        context = self._lens_context_for_query(query)
        if context != self._lens_result_context:
            self._lens_results.clear()
            self._lens_result_context = context
        quality = self._manual_quality
        if (quality is None or quality.result.read_session is not value.read_session
                or quality.result.selection.selection_identity_sha256 != value.selection.selection_identity_sha256):
            quality = None
        self._lens_results[lens_id] = _CachedLensResult(value, value.page, quality=quality)
        self._capture_cached_lens_position()

    def screener_workflow_select_cached_lens(self, lens_id: str) -> bool:
        """切換來源自身已核對的完整單組結果，不執行讀取或查詢。"""
        query = self._query
        if (query is None or self._worker is not None or self._pending is not None
                or self.screener_workflow_lens_count(lens_id) is None):
            return False
        cached = self._lens_results.get(lens_id)
        if (cached is None or cached.result.read_session is not self._read_session
                or not cached.result.read_session.matches_source(query)
                or (cached.page is not None and not _same_query_selection_spec(
                    cached.result.selection_query, cached.page.query))):
            return False
        if (self._lens_batch is not None and not self._current_quality_selection()
                and self._lens_origin is None and self._read_session is not None
                and self._selection_query is not None and self._selection is not None):
            selected = self._selected_row()
            self._lens_origin = _LensOriginState(
                query, self._page, self._read_session, self._selection_query, self._selection,
                selected.stock_code if selected is not None else None,
                self.table.verticalScrollBar().value(), self.table.horizontalScrollBar().value(),
            )
        self._capture_cached_lens_position()
        previous_quality = self._manual_quality
        if cached.quality is not None:
            self._manual_quality = cached.quality
        if cached.page is None:
            if not self._apply_query_result(cached.result, source_clock=cached.result.source_clock):
                self._manual_quality = previous_quality
                return False
        else:
            self._show_page(
                cached.page, source_clock=cached.result.source_clock,
                read_session=cached.result.read_session,
                selection_query=cached.result.selection_query,
                selection=cached.result.selection,
                selected_stock_code=cached.selected_code,
            )
        self._condition_recipe_dirty = False
        self._set_page_controls()
        self.table.doItemsLayout()
        self.table.verticalScrollBar().setValue(cached.vertical_scroll)
        self.table.horizontalScrollBar().setValue(cached.horizontal_scroll)
        self.status.setText("已切換到同一來源的已完成組合；沒有重新查詢。")
        return True

    def workflow_conditions_summary(self) -> str:
        """供同頁流程摘要使用的可讀條件；不影響 query DTO 或身份。"""
        rule_text = "；".join(
            f"{_RULE_LABELS.get(key, key)}：{combo.currentText()}"
            for key, combo in self._rule_filters.items()
        ) or "沒有可用規則條件"
        if self._workflow_stock_filter_parse_pending or self.stock_filter.text() != self._workflow_stock_filter_cached_text:
            stock_text = "代碼清單更新中…"
        elif self._workflow_stock_filter_invalid:
            stock_text = "代碼清單格式待修正"
        else:
            stock_codes = self._workflow_stock_filter_cache
            stock_text = (
                "全部股票"
                if not stock_codes
                else f"{', '.join(stock_codes[:5])}"
                + (f" 等 {len(stock_codes)} 檔" if len(stock_codes) > 5 else "")
            )
        return (
            f"{rule_text}｜組合：{self.mode.currentText()}｜股票：{stock_text}｜"
            f"排序：{self.sort.currentText()}（{self.descending.currentText()}）"
        )

    def _schedule_workflow_stock_filter_parse(self, text: str) -> None:
        """短清單立即更新；長清單 debounce，避免 GUI 執行緒反覆排序。"""
        self._workflow_stock_filter_parse_pending = True
        self._workflow_stock_filter_differs = True
        if len(text) <= 2048:
            self._parse_workflow_stock_filter()
        else:
            self._workflow_stock_filter_timer.start()

    def _parse_workflow_stock_filter(self) -> None:
        if self._worker is not None or self._pending is not None:
            self._workflow_stock_filter_timer.start()
            return
        text = self.stock_filter.text()
        try:
            parsed = self._parse_stock_filter(text)
        except (TypeError, ValueError):
            parsed = ()
            invalid = True
        else:
            invalid = False
        self._workflow_stock_filter_cached_text = text
        self._workflow_stock_filter_cache = parsed
        self._workflow_stock_filter_invalid = invalid
        self._workflow_stock_filter_parse_pending = False
        query = self._query
        self._workflow_stock_filter_differs = bool(
            invalid or query is None or parsed != self._logical_stock_filter(query)
        )

    def workflow_source_summary(self) -> str:
        """顯示已核驗來源與目前候選列，不把候選列當作查詢來源。"""
        query = self._query
        candidate = self.selected_source
        if query is None:
            if candidate is None:
                return "尚未載入查詢來源；請查詢清單、明確選列，再嚴格核驗。"
            return (
                f"候選列：{candidate.decision_date}｜{candidate.universe_id}｜"
                "尚未嚴格核驗，不能作為目前查詢來源。"
            )
        receipt_label = {
            "complete": "收錄完整",
            "partial": "收錄部分資料",
        }.get(query.receipt_status, "收錄狀態需檢視")
        verified = (
            f"已核驗：{query.universe_id}｜版本 {query.population_version}｜"
            f"決策日 {query.decision_date}｜{receipt_label}"
        )
        candidate_matches_query = bool(
            candidate is not None
            and query.generation_identity_sha256 == candidate.generation_identity_sha256
            and query.plan_identity_sha256 == candidate.plan_identity_sha256
            and query.plan_sha256 == candidate.plan_bytes_sha256
            and query.receipt_identity_sha256 == candidate.receipt_identity_sha256
            and query.receipt_sha256 == candidate.receipt_bytes_sha256
            and query.receipt_status == candidate.source_status
            and query.cohort_identity_sha256 == candidate.cohort_identity_sha256
            and query.source_clock_identity_sha256 == candidate.source_clock_identity_sha256
            and query.method_contracts_sha256 == candidate.method_contracts_sha256
        )
        if candidate is not None and not candidate_matches_query:
            return (
                verified + f"；新候選列 {candidate.decision_date}｜{candidate.universe_id}"
                " 尚未核驗，表格仍屬原已核驗來源。"
            )
        return verified

    def workflow_results_summary(self) -> str:
        """顯示查詢／結果狀態及結果表位置，不啟動讀取。"""
        if self._worker is not None or self._pending is not None:
            return f"來源作業中：{self._worker_kind or '等待中的工作'}。完成後再查看下方表格。"
        if self._query is None:
            return "尚無查詢結果；先完成第 1 步來源核驗，再設定條件與執行。"
        if self._quality_required and not self._current_quality_selection():
            return "目前結果尚未核對正式月營收品質；請重新查詢或一鍵查詢各組合。"
        if self.workflow_has_unapplied_query_changes():
            return "條件已變更，尚未查詢；按綜合選股上方的「執行查詢」後，結果才會更新。"
        if self._page is None:
            if self._selection is not None and self._selection.matching_count == 0:
                return "查詢完成：符合 0 筆；目前沒有可顯示的股票。"
            return "已核驗來源，尚無結果頁；按綜合選股上方的「執行查詢」載入結果。"
        return (
            f"查詢完成：符合 {self._page.matching_count} 筆；"
            f"目前第 {self._page.query.page_index + 1}/{self._page.page_count} 頁。"
            "結果表位於此來源頁下方。"
        )

    def change_page(self, delta: int) -> None:
        base = self._query
        page = self._page
        if base is None or page is None:
            return
        next_index = base.page_index + delta
        if next_index < 0 or next_index >= page.page_count:
            return
        read_session = self._read_session
        selection_query = self._selection_query
        selection = self._selection
        self._start(
            f"讀取第 {next_index + 1} 頁",
            lambda cancel_callback=None, _read_operation_cancellation_capability=None: _read_query_page(
                base,
                rule_state_filters=base.rule_state_filters,
                combine_mode=base.combine_mode,
                stock_filter=base.stock_filter,
                sort_key=base.sort_key,
                descending=base.descending,
                page_index=next_index,
                page_size=base.page_size,
                read_session=read_session,
                selection_query=selection_query,
                selection=selection,
                cancel_callback=cancel_callback,
                _read_operation_cancellation_capability=(
                    _read_operation_cancellation_capability
                ),
            ),
            self._apply_query_result,
        )

    def open_selected_stock(self) -> None:
        self._open_selected_stock(preview=False)

    def open_selected_preview(self) -> None:
        """唯讀預覽所選股票；不取消其他類型的來源工作。"""
        if (self._closing or (self._worker is not None and self._worker_kind != "stock_preview")
                or (self._pending is not None and self._pending.kind != "stock_preview")):
            return
        self._open_selected_stock(preview=True)

    def _open_selected_stock(self, *, preview: bool) -> None:
        if self._quality_required and not self._current_quality_selection():
            self.status.setText("目前結果尚未核對月營收品質，請先重新查詢。")
            return
        query = self._query
        row = self._selected_row()
        if query is None or row is None:
            self.status.setText("請選擇目前已核驗頁面的一檔股票。")
            return
        read_session = self._read_session
        selection_query = self._selection_query
        selection = self._selection
        self._start(
            f"讀取 {row.stock_code} 原保存證據",
            lambda cancel_callback=None: _read_selected_stock(
                query,
                row,
                read_session=read_session,
                selection_query=selection_query,
                selection=selection,
                cancel_callback=cancel_callback,
            ),
            self._emit_selected_preview if preview else self._emit_selected_stock,
            kind="stock_preview" if preview else "read",
        )

    def add_selected_to_comparison(self) -> None:
        if self._quality_required and not self._current_quality_selection():
            self.status.setText("目前結果尚未核對月營收品質，請先重新查詢。")
            return
        query = self._query
        row = self._selected_row()
        if query is None or row is None:
            self.status.setText("請先選取目前嚴格核驗頁面中的股票，再加入比較籃。")
            return
        if len(self._comparison_basket) >= 256:
            self.status.setText("比較籃已達 256 檔上限；請先清空或移除研究後再加入。")
            return
        candidate = _ComparisonBasketItem(query=query, row=row)
        key = self._comparison_key(candidate)
        if any(self._comparison_key(item) == key for item in self._comparison_basket):
            self.status.setText(f"{row.stock_code} 已在比較籃中；同一保存來源不重複加入。")
            return
        self._invalidate_running_comparison()
        self._comparison_basket.append(candidate)
        self._render_comparison_basket()
        self.status.setText(f"已將 {row.stock_code} 的原查詢與保存列加入比較籃。")

    def clear_comparison_basket(self) -> None:
        self._invalidate_running_comparison()
        self._comparison_basket.clear()
        self._render_comparison_basket()
        self.status.setText("比較籃已清空；目前原查詢表格保留。")

    def compare_basket(self) -> None:
        if not self._quality_basket_allowed():
            self.status.setText("比較籃含未通過目前月營收品質或來源不同的股票；請先核對比較籃。")
            return
        if not 2 <= len(self._comparison_basket) <= 256:
            self.status.setText("比較需要至少 2 檔、最多 256 檔已加入的原保存研究。")
            return
        selections = tuple(self._comparison_basket)

        def apply(value: object) -> None:
            if not self._quality_basket_allowed():
                self.status.setText("比較籃品質或來源已變更；未顯示晚到結果。")
                return
            if not isinstance(value, _ComparisonTaskOutcome):
                self.status.setText("比較回傳格式不符；目前原查詢表格保留。")
                return
            if value.cancelled:
                self.status.setText("原保存研究比較已取消；目前查詢表格保留。")
                return
            comparison = value.comparison
            if comparison is None or len(comparison.columns) != len(selections):
                self.status.setText("比較來源數量與比較籃不符；目前查詢表格保留。")
                return
            self.comparisonReady.emit(comparison)
            self.status.setText(
                f"已嚴格重開比較籃內 {len(comparison.columns)} 檔的原保存研究；表格與來源 pin 保留。"
            )

        self._start(
            "比較原保存研究",
            lambda cancel_callback=None: _read_comparison(
                selections,
                cancel_callback=cancel_callback,
            ),
            apply,
            kind="comparison",
        )

    def restore_origin(
        self,
        query: DailyMarketTechnicalUniverseV4Query,
        stock_code: str,
    ) -> None:
        """依比較欄位保存的原 query pins 重開該頁並選回原股票。"""
        if not isinstance(query, DailyMarketTechnicalUniverseV4Query) or not isinstance(stock_code, str):
            self.status.setText("返回來源要求明確的原查詢與股票代碼。")
            return
        read_session = self._read_session
        selection_query = self._selection_query
        selection = self._selection

        def apply(value: object) -> None:
            if not isinstance(value, _OriginRestoreResult):
                self.status.setText("原查詢回傳格式不符；目前表格保留。")
                return
            if not any(
                row.stock_code == value.stock_code
                for row in value.page.rows
            ):
                self.status.setText("原股票不在嚴格核驗的保存頁；目前表格保留。")
                return
            self._current_entry = None
            self._show_page(
                value.page,
                read_session=value.read_session,
                selection_query=value.selection_query,
                selection=value.selection,
                selected_stock_code=value.stock_code,
            )
            self.source_pins.setText(
                "目前表格依本次已核驗保存版本返回，並重新核驗所選原 artifact；"
                "上方 catalog metadata 選取只代表候選列，表格實際來源見下方 verified pins。"
            )
            self.status.setText(
                f"已依原保存 query pins 返回 {value.stock_code}；沒有改讀其他保存版本。"
            )

        self._start(
            f"返回 {stock_code} 原查詢",
            lambda cancel_callback=None, _read_operation_cancellation_capability=None: _read_origin_page(
                query,
                stock_code,
                read_session=read_session,
                selection_query=selection_query,
                selection=selection,
                cancel_callback=cancel_callback,
                _read_operation_cancellation_capability=(
                    _read_operation_cancellation_capability
                ),
            ),
            apply,
        )

    def prepare_bookmark(self) -> None:
        if self._condition_recipe_dirty:
            self.status.setText(
                "範本條件尚未成功套用全域查詢；未收藏舊查詢，請先查詢或恢復原條件。"
            )
            return
        if not self._quality_basket_allowed():
            self.status.setText("比較籃含未通過目前月營收品質或來源不同的股票；請先核對比較籃。")
            return
        query = self._query
        row = self._selected_row()
        if query is None or row is None:
            self.status.setText("請先選取目前已嚴格核驗頁面中的股票，再準備收藏。")
            return
        if len(self._comparison_basket) == 1:
            self.status.setText(
                "比較籃只有 1 檔，無法收藏為比較；請清空比較籃或補足至少 2 檔。"
            )
            return
        if len(self._comparison_basket) > 256:
            self.status.setText("比較籃超過 256 檔上限，未準備收藏。")
            return

        scroll_position = int(self.table.verticalScrollBar().value())
        comparison_selections = tuple(
            (item.query, item.row.stock_code)
            for item in self._comparison_basket
        )

        def apply(value: object) -> None:
            if not self._quality_basket_allowed():
                self.status.setText("比較籃品質或來源已變更；未準備收藏。")
                return
            if not isinstance(value, DailyMarketTechnicalUniverseV4Bookmark):
                self.status.setText("收藏準備回傳格式不符；未送出收藏。")
                return
            self.bookmarkPrepared.emit(value)
            self.status.setText(
                f"已準備 {row.stock_code} 的原 query 與比較籃收藏；尚未寫入觀察清單。"
            )

        self._start(
            "準備原保存研究收藏",
            lambda cancel_callback=None: create_daily_market_technical_universe_v4_bookmark_fresh(
                query,
                row.stock_code,
                scroll_position=scroll_position,
                comparison_selections=comparison_selections,
                cancel_callback=cancel_callback,
            ),
            apply,
            kind="bookmark",
        )

    def restore_bookmark_state(
        self,
        state: DailyMarketTechnicalUniverseV4BookmarkState,
    ) -> None:
        """還原 strict reader 已核驗的原 query、個股、捲動位置與比較籃。"""

        def apply(value: object) -> None:
            if not isinstance(value, DailyMarketTechnicalUniverseV4BookmarkState):
                self.status.setText("收藏狀態回傳格式不符；目前畫面保留。")
                return
            self._current_entry = None
            self._show_page(value.origin_page)
            self._select_stock_code(value.bookmark.selected_stock_code)
            comparison = value.comparison
            if comparison is None:
                self._comparison_basket = []
            else:
                self._comparison_basket = [
                    _ComparisonBasketItem(query=column.origin_query, row=column.row)
                    for column in comparison.columns
                ]
            self._render_comparison_basket()
            self.table.verticalScrollBar().setValue(value.bookmark.scroll_position)
            self.source_pins.setText(
                "目前表格與比較籃已還原自 strict bookmark state；"
                "上方 catalog metadata 僅是候選列，實際 query pins 見下方 verified pins。"
            )
            self.status.setText(
                f"已還原收藏 query、{value.bookmark.selected_stock_code}、捲動位置與"
                f"{len(self._comparison_basket)} 檔比較籃；沒有讀取最新來源。"
            )

        self._start(
            "驗證並還原研究收藏",
            lambda cancel_callback=None: _validate_bookmark_state(
                state,
                cancel_callback=cancel_callback,
            ),
            apply,
            kind="bookmark_restore",
        )

    @staticmethod
    def _comparison_key(item: _ComparisonBasketItem) -> tuple[str, str, str, str]:
        query = item.query
        return (
            query.store_output_root,
            query.generation_identity_sha256,
            query.receipt_identity_sha256,
            item.row.stock_code,
        )

    def _invalidate_running_comparison(self) -> None:
        worker = self._worker
        if worker is None or self._worker_kind != "comparison":
            return
        self._generation += 1
        self._pending = None
        worker.cancel(cooperative=True, wait=False)
        self.status.setText("比較籃已變更；已取消舊比較，原查詢表格保留。")

    def _render_comparison_basket(self) -> None:
        count = len(self._comparison_basket)
        stock_codes = [item.row.stock_code for item in self._comparison_basket]
        display_codes = "、".join(stock_codes) if stock_codes else "尚無股票"
        self.comparison_basket_label.setText(
            f"比較籃 {count}／256；{display_codes}；至少 2 檔才可比較。"
        )
        self._set_page_controls()

    def _select_stock_code(self, stock_code: str) -> bool:
        index = self.results_model.index_for_stock(stock_code)
        if not index.isValid():
            return False
        self.table.setCurrentIndex(index)
        self.table.selectRow(index.row())
        return True

    def produce_new(self) -> None:
        self._start_production(None)

    def produce_with_official_sources(self) -> None:
        if self.production_request_factory is None or self._closing:
            return
        selected, _filter = QFileDialog.getOpenFileName(
            self, "選取官方市場與處置來源指標", "", "官方來源指標 (*.json)")
        if not selected:
            return
        self._start_production(None, official_pointer=Path(selected).absolute())

    def resume_selected(self) -> None:
        entry = self.selected_source
        if entry is None or not entry.is_selectable:
            self.status.setText("續跑前請選擇一筆有明示收據 pin 的來源。")
            return
        self._start_production(entry)

    def _start_production(
        self,
        entry: DailyMarketTechnicalUniverseV4CatalogEntry | None,
        *,
        official_pointer: Path | None = None,
    ) -> None:
        factory = self.production_request_factory
        if factory is None:
            self.status.setText("每日研究入口尚未提供明示產製請求。")
            return
        try:
            factory_result = factory(entry)
            if isinstance(factory_result, DailyMarketTechnicalV4DeferredProductionSetup):
                setup = factory_result
                if not _deferred_setup_matches_entry(setup, entry):
                    raise ValueError("deferred_setup_must_match_selected_receipt_pins")
                request = None
            elif isinstance(factory_result, DailyMarketTechnicalUniverseV4ProductionRequest):
                # 保留舊同步 factory 呼叫方式；每日研究入口已改用 deferred setup。
                request = factory_result
                setup = None
                if Path(request.store_output_root).absolute() != self.store_output_root:
                    raise ValueError("producer_store_root_must_match_catalog_root")
                if entry is None:
                    if (
                        request.resume_receipt_identity_sha256 is not None
                        or request.expected_resume_receipt_sha256 is not None
                    ):
                        raise ValueError("new_generation_cannot_carry_resume_pins")
                elif (
                    request.resume_receipt_identity_sha256 != entry.receipt_identity_sha256
                    or request.expected_resume_receipt_sha256 != entry.receipt_bytes_sha256
                ):
                    raise ValueError("resume_request_must_match_selected_receipt_pins")
            else:
                raise TypeError(
                    "production_request_factory 必須回傳 v4 ProductionRequest 或 DeferredProductionSetup"
                )
        except Exception as exc:
            self.status.setText(f"產製請求未送出：{exc}")
            return

        operation_name = "產製新研究版本" if entry is None else "續跑所選研究版本"

        def apply(value: object) -> None:
            if not isinstance(value, _ProductionTaskOutcome):
                self.status.setText("產製回傳格式不符；請重新查詢收據。")
                return
            if value.result is None:
                self.status.setText("來源設定核驗已取消；未呼叫產製器，原保存來源保留。")
                return
            result = value.result
            self.productionFinished.emit(result)
            if official_pointer is not None:
                if value.official_bundle is not None:
                    reference = value.official_bundle
                    self.official_publication_status.setText(
                        "官方聯合研究已保存；到「官方處置與市場對照研究」選擇下列保存來源資料夾，再更新來源清單：\n"
                        + reference.output_root
                        + f"\n保存列數：{reference.row_count}；來源涵蓋：{reference.source_coverage_status}；只供當下研究。")
                    self.officialBundleProduced.emit(reference)
                else:
                    self.official_publication_status.setText(
                        "官方聯合研究未完成；"
                        + ("技術收據可另行查詢。" if result.receipt is not None else "未取得技術收據。")
                        + "原因："
                        + (value.official_error or result.error_code or result.status))
            self.status.setText(
                f"產製狀態：{result.status}；步驟：{result.step}；"
                f"已保存段：{len(result.completed_segment_indices)}；"
                f"錯誤：{result.error_code or '無'}。"
            )
            if result.receipt is not None:
                # 完成、取消或失敗的收據都會保留並可供查詢；產製器發布後重新掃描清冊。
                self.refresh_sources()

        if setup is not None:
            self._start(
                operation_name,
                lambda cancel_callback=None: _prepare_deferred_and_produce(
                    setup,
                    entry,
                    store_output_root=self.store_output_root,
                    cancel_callback=cancel_callback,
                    official_pointer=official_pointer,
                ),
                apply,
                kind="production",
            )
        else:
            if request is None:
                self.status.setText("產製請求沒有可執行內容。")
                return
            self._start(
                operation_name,
                lambda cancel_callback=None: _produce(
                    request,
                    cancel_callback=cancel_callback,
                    official_pointer=official_pointer,
                ),
                apply,
                kind="production",
            )

    def cancel(self) -> None:
        worker = self._worker
        if worker is None:
            return
        if self._worker_kind != "production":
            self._generation += 1
            self._pending = None
        worker.cancel(cooperative=True, wait=False)
        self.cancelRequested.emit()
        if self._worker_kind == "production":
            self.status.setText("已送出合作式取消；保存協調器會回報 partial/cancelled 收據。")
        else:
            self.status.setText(
                "已取消目前讀取；晚到結果不會替換畫面。metadata inventory scan 可能完成後才釋放工作。"
            )

    def begin_shutdown(self) -> bool:
        self._closing = True
        self._pending = None
        self.cancel()
        return self._worker is None or not self._worker.isRunning()

    def _start(
        self,
        name: str,
        operation: Callable[..., object],
        apply: Callable[[object], None],
        *,
        kind: str = "read",
    ) -> None:
        if self._closing:
            return
        self._generation += 1
        generation = self._generation
        pending = _QueuedOperation(name, operation, apply, kind)
        if self._worker is not None:
            self._pending = pending
            self._worker.cancel(cooperative=True, wait=False)
            self.status.setText(f"已要求目前工作停止；完成後開始：{name}。")
            return
        self._launch(pending, generation, kind)

    def _launch(
        self,
        pending: _QueuedOperation,
        generation: int,
        kind: str,
    ) -> None:
        if self._closing:
            return
        worker = TaskWorker(pending.operation)
        self._worker = worker
        self._worker_kind = kind
        self.load_button.setEnabled(False)
        worker.finished.connect(
            lambda value: pending.apply(value)
            if generation == self._generation and not self._closing
            else None
        )
        worker.error.connect(
            lambda message: self._show_worker_error(pending.name, message)
            if generation == self._generation and not self._closing
            else None
        )
        worker.cancelled.connect(
            lambda: self._show_worker_cancelled(pending.name)
            if generation == self._generation and not self._closing
            else None
        )
        worker.native_thread_finished.connect(lambda: self._release(worker))
        self.cancel_button.setEnabled(True)
        self.status.setText(f"背景工作中：{pending.name}。")
        worker.start()

    def _release(self, worker: TaskWorker) -> None:
        if self._worker is worker:
            kind = self._worker_kind
            self._worker = None
            self._worker_kind = ""
            self.cancel_button.setEnabled(False)
            self._show_selected_metadata()
            if kind == "lens_batch":
                self.lensCacheSettled.emit(self._lens_batch_success, self.status.text())
            elif kind == "latest_snapshot":
                self.latestSnapshotSettled.emit(self._latest_snapshot_success, self.status.text())
        worker.deleteLater()
        if self._pending is not None and not self._closing:
            pending = self._pending
            self._pending = None
            self._launch(pending, self._generation, pending.kind)

    def _show_worker_error(self, name: str, message: str) -> None:
        first_line = message.splitlines()[0] if message.splitlines() else "worker_error"
        if name in {"一鍵查詢各組合", "讀取最新保存快照"}:
            explanations = {
                "owner_t_plus_one_calendar_unknown": "無法核對下一交易日，請檢查官方日曆。",
                "owner_t_plus_one_not_yet_available": "尚未到下一交易日 09:00，請稍後再查。",
                "owner_t_plus_one_source_not_trading_day": "來源日期不是已確認的交易日。",
            }
            first_line = next((text for code, text in explanations.items() if code in message), first_line)
        if name == "讀取最新保存快照" and self._query is None:
            self.status.setText(first_line)
            return
        self.status.setText(f"{name}失敗：{first_line}；目前已核驗結果保留。")

    def _show_worker_cancelled(self, name: str) -> None:
        self.status.setText(f"{name}已取消；目前已核驗結果保留。")

    def _show_selected_metadata(self, *_args: object) -> None:
        entry = self.selected_source
        self.load_button.setEnabled(
            entry is not None and entry.is_selectable and self._worker is None and not self._closing
        )
        self.resume_button.setEnabled(
            self.production_request_factory is not None
            and entry is not None
            and entry.is_selectable
            and not self._closing
        )
        if entry is None:
            self.source_pins.setText("尚未明確選取保存版本；目前表格來源列於下方。")
            return
        if entry.metadata_state == "diagnostic":
            self.source_pins.setText(
                f"診斷列｜{entry.relative_path}｜{entry.diagnostic_code or 'metadata_invalid'}；"
                "此列不能作為查詢或續跑來源。下方若有表格，仍屬原先嚴格核驗來源。"
            )
            return
        self.source_pins.setText(
            "目前選取列的 metadata 尚未完成 strict 核驗；按「嚴格核驗並讀取」前不會替換表格。\n"
            f"版本：{entry.relative_path}\n"
            f"狀態：{entry.source_status}；母體：{entry.population_state}；日期：{entry.decision_date}\n"
            f"generation：{entry.generation_identity_sha256}\n"
            f"plan identity／bytes：{entry.plan_identity_sha256}／{entry.plan_bytes_sha256}\n"
            f"receipt identity／bytes：{entry.receipt_identity_sha256}／{entry.receipt_bytes_sha256}\n"
            f"cohort：{entry.cohort_identity_sha256}\n"
            f"source clock：{entry.source_clock_identity_sha256}\n"
            f"method contract：{entry.method_contracts_sha256}\n"
            "表格若已有內容，來源 pin 另列於下方。"
        )

    @staticmethod
    def _catalog_label(entry: DailyMarketTechnicalUniverseV4CatalogEntry) -> str:
        if entry.metadata_state == "diagnostic":
            return f"診斷｜{entry.relative_path}｜{entry.diagnostic_code or 'metadata_invalid'}"
        counts = entry.counts
        processed = counts.processed_count if counts is not None else 0
        pending = counts.pending_count if counts is not None else 0
        declared = counts.declared_count if counts is not None else 0
        return (
            f"{entry.decision_date}｜{entry.universe_id}｜{entry.population_version}｜"
            f"{entry.source_status}｜{entry.population_state}｜"
            f"宣告 {declared}／已處理 {processed}／待處理 {pending}｜metadata 未核"
        )

    def _show_query_result(self, value: _QueryReadResult) -> bool:
        return self._apply_query_result(value, source_clock=value.source_clock)

    def _apply_query_result(
        self,
        value: object,
        *,
        source_clock: dict[str, object] | None = None,
    ) -> bool:
        if not isinstance(value, _QueryReadResult):
            self.status.setText("查詢回傳格式不符；目前已核驗結果保留。")
            return False
        if self._manual_quality is not None and self._manual_quality.result.read_session is not value.read_session:
            self._manual_quality = None
        page = value.page
        if (
            not isinstance(value.query, DailyMarketTechnicalUniverseV4Query)
            or not isinstance(value.read_session, DailyMarketTechnicalUniverseV4ReadSession)
            or not isinstance(value.selection_query, DailyMarketTechnicalUniverseV4Query)
            or not isinstance(value.selection, DailyMarketTechnicalUniverseV4ReadSelection)
            or not isinstance(value.selection_page, DailyMarketTechnicalUniverseV4ReadSelectionPage)
            or not value.read_session.matches_source(value.query)
            or not value.read_session.matches_source(value.selection_query)
            or not _same_query_selection_spec(value.selection_query, value.query)
            or value.selection_page.selection_identity_sha256
            != value.selection.selection_identity_sha256
            or value.selection_page.matching_count != value.selection.matching_count
            or (page is not None and page.query != value.query)
        ):
            self.status.setText("查詢來源或 selection pin 不符；目前已核驗結果保留。")
            return False
        self._capture_cached_lens_position()
        if any(item.result.read_session is not value.read_session for item in self._lens_results.values()):
            self._lens_results.clear()
            self._lens_result_context = None
            self._lens_batch = None
            self._lens_origin = None
        if page is None or page.matching_count == 0:
            previous_query = self._query
            same_source = (
                previous_query is not None
                and self._same_source_pins(previous_query, value.query)
            )
            source_counts = value.read_session.source_counts
            self._query = value.query
            self._page = None
            self._read_session = value.read_session
            self._selection_query = value.selection_query
            self._selection = value.selection
            if not same_source:
                self._source_clock = None
            self._ensure_rule_filters(value.query.method_rule_keys)
            self._set_filter_controls(value.query)
            self._replace_table_page(())
            empty_lines = [
                f"{value.query.universe_id}｜{value.query.population_version}｜"
                f"決策日 {value.query.decision_date}",
            ]
            empty_lines.append(
                f"已核驗母體計數：宣告 {source_counts.declared_count}、納入 {source_counts.included_count}、"
                f"排除 {source_counts.excluded_count}、已處理 {source_counts.processed_count}、"
                f"待處理 {source_counts.pending_count}、缺資料 {source_counts.missing_data_count}。"
            )
            empty_lines.extend((
                "符合目前篩選 0 筆；沒有可顯示頁面。",
                "全市場宣稱：否。可修改條件後重新查詢；目前沒有可研究列。",
            ))
            self.summary.setText("\n".join(empty_lines))
            self.verified_pins.setText(self._quality_pin_text(value.query))
            self._set_page_controls()
            self.status.setText("篩選完成：0 筆；可修改條件重新查詢。")
            self._remember_lens_result(value)
            return True
        self._show_page(
            page,
            source_clock=source_clock,
            read_session=value.read_session,
            selection_query=value.selection_query,
            selection=value.selection,
        )
        self._remember_lens_result(value)
        return True

    def _show_page(
        self,
        page: DailyMarketTechnicalUniverseV4Page,
        *,
        source_clock: dict[str, object] | None = None,
        read_session: DailyMarketTechnicalUniverseV4ReadSession | None = None,
        selection_query: DailyMarketTechnicalUniverseV4Query | None = None,
        selection: DailyMarketTechnicalUniverseV4ReadSelection | None = None,
        selected_stock_code: str | None = None,
    ) -> None:
        previous_query = self._query
        if read_session is not self._read_session:
            self._lens_results.clear()
            self._lens_result_context = None
            self._lens_batch = None
            self._lens_origin = None
        same_source = (
            previous_query is not None
            and self._same_source_pins(previous_query, page.query)
        )
        if self._query == page.query and self._page is not None:
            selected_row = self._selected_row()
            selected_code = selected_row.stock_code if selected_row is not None else None
        else:
            selected_code = None
        self._query = page.query
        self._page = page
        self._read_session = read_session
        self._selection_query = selection_query
        self._selection = selection
        if source_clock is not None:
            self._source_clock = source_clock
        elif not same_source:
            # source-clock payload 僅可沿同一組保存來源 pins 重用，不能讓舊內容
            # 與返回比較欄後的新 generation／receipt SHA 一起顯示。
            self._source_clock = None
        self._ensure_rule_filters(page.query.method_rule_keys)
        self._set_filter_controls(page.query)
        counts = page.counts
        state_text = "完整" if page.is_complete else f"{page.query.receipt_status}／未完整"
        pieces = [
            f"{page.query.universe_id}｜{page.query.population_version}｜決策日 {page.query.decision_date}",
            f"母體狀態：{state_text}；宣告 {counts.declared_count}、納入 {counts.included_count}、"
            f"排除 {counts.excluded_count}、已處理 {counts.processed_count}、待處理 {counts.pending_count}；"
            f"缺資料 {counts.missing_data_count}、待處理缺資料 {counts.missing_data_pending_count}、"
            f"未知規則股票 {page.unknown_rule_count}",
            f"已核段 {page.processed_segment_count}/{page.query.segment_count}；"
            f"符合目前篩選 {page.matching_count} 筆，第 {page.query.page_index + 1}/{page.page_count} 頁；"
            f"涵蓋：{page.coverage_scope}；聚合：{page.aggregation_scope}；全市場宣稱：否",
        ]
        if page.exclusion_reasons:
            pieces.append(
                "排除理由：" + "；".join(f"{code}：{reason}" for code, reason in page.exclusion_reasons)
            )
        self.summary.setText("\n".join(pieces))
        self.verified_pins.setText(self._quality_pin_text(page.query))
        self._render_rows(
            page.rows,
            selected_code=(selected_stock_code or selected_code),
        )
        self._set_page_controls()
        self.status.setText(
            "全母體已先完成條件篩選與全域排序，再取目前頁；缺件與未知維持分開。"
        )

    def _quality_pin_text(self, query: DailyMarketTechnicalUniverseV4Query) -> str:
        text = self._verified_pin_text(query, self._source_clock)
        monthly = self._current_monthly_quality()
        if monthly is not None:
            text += (f"\n正式月營收品質快照：{monthly.identity_sha256}；"
                     f"決策日：{monthly.decision_date}；降級與未知已排除。")
        return text

    @staticmethod
    def _same_source_pins(
        left: DailyMarketTechnicalUniverseV4Query,
        right: DailyMarketTechnicalUniverseV4Query,
    ) -> bool:
        return (
            left.store_output_root == right.store_output_root
            and left.generation_identity_sha256 == right.generation_identity_sha256
            and left.plan_identity_sha256 == right.plan_identity_sha256
            and left.plan_sha256 == right.plan_sha256
            and left.receipt_identity_sha256 == right.receipt_identity_sha256
            and left.receipt_sha256 == right.receipt_sha256
            and left.cohort_identity_sha256 == right.cohort_identity_sha256
            and left.source_clock_identity_sha256 == right.source_clock_identity_sha256
            and left.method_contracts_sha256 == right.method_contracts_sha256
        )

    @staticmethod
    def _verified_pin_text(
        query: DailyMarketTechnicalUniverseV4Query,
        source_clock: dict[str, object] | None,
    ) -> str:
        lines = [
            "此固定版本於 read-session 建立時通過 strict 核驗；本頁 child artifact 依 pin 重讀。",
            "此狀態不宣稱來源檔在核驗後未變；重新載入可再次完整 strict 核驗。",
            f"store root：{query.store_output_root}",
            f"generation：{query.generation_identity_sha256}",
            f"plan identity／bytes：{query.plan_identity_sha256}／{query.plan_sha256}",
            f"receipt identity／bytes：{query.receipt_identity_sha256}／{query.receipt_sha256}；狀態：{query.receipt_status}",
            f"cohort：{query.cohort_identity_sha256}；來源時計：{query.source_clock_identity_sha256}",
            f"method contract：{query.method_contracts_sha256}",
            "來源時計 payload 由 source-clock SHA 固定；查詢不重新讀取來源 DB。",
            "資料可得時間未知；只供當下重述研究；不授歷史 PIT／可交易資格。",
        ]
        if source_clock is not None:
            lines.append(
                "source clock 固定資訊：\n"
                + json.dumps(source_clock, ensure_ascii=False, sort_keys=True, indent=2)
            )
        return "\n".join(lines)

    def _ensure_rule_filters(self, rule_keys: Sequence[str]) -> None:
        while self.rule_filter_layout.count():
            item = self.rule_filter_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._rule_filters.clear()
        for index, key in enumerate(rule_keys):
            label_text = _RULE_LABELS.get(key, key)
            label = QLabel(label_text)
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setAccessibleName(f"{label_text}規則篩選")
            combo = QComboBox()
            combo.setObjectName(f"dailyMarketTechnicalV4Filter_{key}")
            combo.setAccessibleName(f"{label_text}狀態篩選")
            for option_label, filter_id in _RULE_STATE_FILTER_OPTIONS:
                combo.addItem(option_label, filter_id)
            row, col = divmod(index, 1 if self._screener_conditions_mounted else 2)
            if self._screener_conditions_mounted:
                label.setWordWrap(True)
                combo.setMinimumContentsLength(7)
                combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.rule_filter_layout.addWidget(label, row, col * 2)
            self.rule_filter_layout.addWidget(combo, row, col * 2 + 1)
            self._rule_filters[key] = combo

        sort = self.sort
        current_sort = str(sort.currentData())
        sort.clear()
        for key, label in _BASE_SORT_LABELS.items():
            sort.addItem(label, key)
        for key in rule_keys:
            label = _RULE_LABELS.get(key, key)
            for field_name, field_label in _RULE_SORT_LABELS.items():
                sort.addItem(f"{label}｜{field_label}", f"{key}.{field_name}")
        sort_index = sort.findData(current_sort)
        if sort_index >= 0:
            sort.setCurrentIndex(sort_index)

    def _set_filter_controls(self, query: DailyMarketTechnicalUniverseV4Query) -> None:
        self.mode.setCurrentIndex(self.mode.findData(query.combine_mode))
        self._stock_filter_rejected_text = None
        logical_stock_filter = self._logical_stock_filter(query)
        stock_text = ", ".join(logical_stock_filter)
        self._workflow_stock_filter_timer.stop()
        with QSignalBlocker(self.stock_filter):
            self.stock_filter.setText(stock_text)
        self._workflow_stock_filter_cached_text = stock_text
        self._workflow_stock_filter_cache = logical_stock_filter
        self._workflow_stock_filter_parse_pending = False
        self._workflow_stock_filter_invalid = False
        self._workflow_stock_filter_differs = False
        self.sort.setCurrentIndex(self.sort.findData(query.sort_key))
        self.descending.setCurrentIndex(self.descending.findData(query.descending))
        page_size_index = self.page_size.findData(query.page_size)
        if page_size_index < 0:
            # 保存查詢可使用合法的非預設頁數，回訪時不能變成未選取或偷換頁數。
            self.page_size.addItem(f"{query.page_size}（原保存）", query.page_size)
            page_size_index = self.page_size.count() - 1
        self.page_size.setCurrentIndex(page_size_index)
        states_by_key = {
            item.rule_key: item.states
            for item in query.rule_state_filters
        }
        for key, combo in self._rule_filters.items():
            states = states_by_key.get(key)
            filter_id = _NO_STATE_FILTER
            if states is not None:
                filter_id = _RULE_STATE_FILTER_STATES_TO_ID.get(states, "")
                if not filter_id:
                    raise ValueError("daily_market_technical_universe_v4_filter_state_unavailable")
            selected_index = combo.findData(filter_id)
            if selected_index < 0:
                raise ValueError("daily_market_technical_universe_v4_filter_state_unavailable")
            combo.setCurrentIndex(selected_index)

    def _selected_rule_state_filters(
        self,
    ) -> tuple[DailyMarketTechnicalRuleStateFilterV4, ...]:
        filters: list[DailyMarketTechnicalRuleStateFilterV4] = []
        for key, combo in self._rule_filters.items():
            value = combo.currentData()
            if not isinstance(value, str) or value not in _RULE_STATE_FILTER_ID_TO_STATES:
                raise ValueError("規則狀態篩選格式無效")
            states = _RULE_STATE_FILTER_ID_TO_STATES[value]
            if states is None:
                continue
            if any(state not in _STATE_VALUES for state in states):
                raise ValueError("規則狀態篩選格式無效")
            filters.append(DailyMarketTechnicalRuleStateFilterV4.create(key, states))
        return tuple(filters)

    def _on_stock_filter_input_rejected(self) -> None:
        self._stock_filter_rejected_text = self.stock_filter.text()

    def _on_stock_filter_text_edited(self, text: str) -> None:
        if self._stock_filter_rejected_text is not None and text != self._stock_filter_rejected_text:
            self._stock_filter_rejected_text = None

    def _render_rows(
        self,
        rows: Sequence[DailyMarketTechnicalParentV4Row],
        *,
        selected_code: str | None = None,
    ) -> None:
        model_rows: list[SavedResearchTableRow[DailyMarketTechnicalParentV4Row]] = []
        for row in rows:
            if tuple(rule.key for rule in row.rules) != tuple(_RULE_LABELS):
                raise ValueError("daily_market_technical_universe_v4_view_rule_set_mismatch")
            stock_label = row.stock_code
            if row.raw_row_count == 0:
                stock_label += "（缺資料）"
            cells = [
                stock_label,
                row.decision_date.isoformat(),
                row.latest_feature_date.isoformat() if row.latest_feature_date else "未知",
                str(row.raw_row_count),
            ]
            tooltip_lines = [
                f"股票：{row.stock_code}",
                f"來源 identity：{row.source_identity}",
                f"保存 snapshot：{row.snapshot_identity_sha256}",
                f"觀測前綴連續：{'是' if row.observed_prefix_contiguous else '否'}",
                f"原始資料列：{row.raw_row_count}",
            ]
            for rule in row.rules:
                status = _STATE_LABELS.get(rule.state, "未知")
                if rule.ratio is not None:
                    status += f"｜比率 {rule.ratio}"
                cells.append(status)
                detail = [
                    f"{_RULE_LABELS.get(rule.key, rule.key)}：{_STATE_LABELS.get(rule.state, '未知')}",
                    f"方法：{rule.method_id} {rule.version}",
                    f"決策截止：{rule.decision_cutoff.isoformat()}；最新特徵日：{rule.feature_date or '未知'}；前一特徵日：{rule.previous_feature_date or '未知'}",
                    f"來源：{rule.source_identity}；lookahead：{rule.lookahead_check}；可得性：{rule.availability_result}",
                    "資料可得時間未知；只供當下重述研究；不授歷史 PIT／可交易資格。",
                    f"用途：{rule.to_dict().get('usage')}；歷史 PIT 資格：{'是' if rule.to_dict().get('pit_eligible') is True else '否'}",
                ]
                if rule.numerator is not None or rule.denominator is not None:
                    detail.append(f"分子：{rule.numerator}；分母：{rule.denominator}；比率：{rule.ratio}")
                if rule.supports:
                    detail.append("支持：" + "；".join(rule.supports))
                if rule.counterevidence:
                    detail.append("反證：" + "；".join(rule.counterevidence))
                if rule.unknown_reasons:
                    detail.append("未知原因：" + "；".join(rule.unknown_reasons))
                if rule.raw_fact_refs:
                    detail.append("原始事實引用：" + json.dumps(
                        [item.to_dict() for item in rule.raw_fact_refs],
                        ensure_ascii=False,
                        sort_keys=True,
                    ))
                tooltip_lines.extend(detail)
            full_tooltip = "\n".join(tooltip_lines)
            model_rows.append(
                SavedResearchTableRow(
                    stock_code=row.stock_code,
                    source_row=row,
                    cells=tuple(cells),
                    tooltips=(full_tooltip,) * len(cells),
                )
            )
        self._replace_table_page(tuple(model_rows), selected_code=selected_code)
        self.open_button.setEnabled(bool(model_rows) and not self._closing)

    def _replace_table_page(
        self,
        rows: tuple[SavedResearchTableRow[DailyMarketTechnicalParentV4Row], ...],
        *,
        selected_code: str | None = None,
    ) -> None:
        selection_model = self.table.selectionModel()
        if selection_model is not None:
            selection_model.clearSelection()
        self.table.setCurrentIndex(QModelIndex())
        self.results_model.replace_page(rows)
        has_rows = bool(rows)
        self.table.setVisible(has_rows)
        self.empty_results_label.setVisible(not has_rows)
        if not has_rows:
            if self._query is None:
                self.empty_results_label.setText(
                    "尚未載入查詢列。先嚴格核驗保存來源並套用查詢；結果列會顯示於此。"
                )
            else:
                self.empty_results_label.setText(
                    "目前條件沒有符合列；上方查詢摘要會保留已核驗母體與符合數。"
                )
        if selected_code is not None:
            self._select_stock_code(selected_code)

    def _apply_filter_controls_for_query(self, query: DailyMarketTechnicalUniverseV4Query) -> None:
        self._ensure_rule_filters(query.method_rule_keys)
        self._set_filter_controls(query)

    def _set_page_controls(self) -> None:
        query = self._query
        page = self._page
        quality_ready = not self._quality_required or self._current_quality_selection()
        basket_ready = self._quality_basket_allowed()
        has_rows = self.results_model.rowCount() > 0
        self.table.setVisible(has_rows and quality_ready)
        self.page_navigation_widget.setVisible(
            quality_ready and page is not None and page.page_count > 1 and not self._closing
        )
        self.previous_button.setEnabled(
            quality_ready and query is not None
            and page is not None
            and query.page_index > 0
            and not self._closing
        )
        self.next_button.setEnabled(
            quality_ready and query is not None
            and page is not None
            and query.page_index + 1 < page.page_count
            and not self._closing
        )
        self.apply_button.setEnabled(query is not None and not self._closing)
        self.open_button.setEnabled(
            quality_ready and query is not None and page is not None and bool(page.rows) and not self._closing
        )
        self.add_comparison_button.setEnabled(
            quality_ready and query is not None and page is not None and bool(page.rows) and not self._closing
        )
        self.clear_comparison_button.setEnabled(bool(self._comparison_basket) and not self._closing)
        self.compare_button.setEnabled(
            quality_ready and basket_ready and 2 <= len(self._comparison_basket) <= 256 and not self._closing
        )
        self.bookmark_button.setEnabled(
            quality_ready and query is not None
            and page is not None
            and bool(page.rows)
            and not self._closing
            and not self._condition_recipe_dirty
            and basket_ready
        )

    def _selected_row(self) -> DailyMarketTechnicalParentV4Row | None:
        selected = self.table.selectionModel().selectedRows()
        if len(selected) != 1:
            return None
        value = self.results_model.row_at(selected[0].row())
        return value if isinstance(value, DailyMarketTechnicalParentV4Row) else None

    def _emit_selected_stock(self, value: object) -> None:
        if self._quality_required and not self._current_quality_selection():
            self.status.setText("月營收品質狀態已變更；未顯示晚到的個股結果。")
            return
        if (
            not isinstance(value, tuple)
            or len(value) != 3
            or not isinstance(value[0], DailyMarketTechnicalUniverseV4Query)
            or not isinstance(value[1], DailyMarketTechnicalParentV4Row)
            or not isinstance(value[2], DailyMarketTechnicalUniverseV4Stock)
        ):
            self.status.setText("個股保存證據回傳格式不符；目前來源保留。")
            return
        query, row, stock = value
        self.stockSelected.emit((query, row, stock))
        self.status.setText(
            f"已核驗 {row.stock_code} 原保存證據；個股畫面收到來源 query、row 與 strict snapshot。"
        )

    def _emit_selected_preview(self, value: object) -> None:
        if self._quality_required and not self._current_quality_selection():
            self.status.setText("月營收品質狀態已變更；未顯示晚到的個股預覽。")
            return
        if not isinstance(value, tuple) or len(value) != 3:
            return
        query, row, stock = value
        selected = self._selected_row()
        if (not isinstance(query, DailyMarketTechnicalUniverseV4Query)
                or not isinstance(row, DailyMarketTechnicalParentV4Row)
                or not isinstance(stock, DailyMarketTechnicalUniverseV4Stock)
                or query != self._query or stock.origin_query != query
                or selected is None or selected.stock_code != row.stock_code
                or selected.snapshot_identity_sha256 != row.snapshot_identity_sha256
                or stock.snapshot.snapshot_identity_sha256 != row.snapshot_identity_sha256):
            self.status.setText("個股預覽的來源或選取已改變；未套用晚到結果。")
            return
        self.stockPreviewReady.emit(value)

    @staticmethod
    def _parse_stock_filter(text: str) -> tuple[str, ...]:
        if len(text) > _MAX_STOCK_FILTER_TEXT_LENGTH:
            raise ValueError("股票代碼清單超出欄位上限")
        if not text.strip():
            return ()
        raw = text.replace("，", ",")
        parts = raw.split(",")
        if any(not part.strip() for part in parts):
            raise ValueError("股票代碼清單不可有空欄位")
        pieces = tuple(part.strip().upper() for part in parts)
        if len(pieces) > DAILY_MARKET_TECHNICAL_UNIVERSE_V4_MAX_DECLARED_STOCKS:
            raise ValueError("股票代碼不可超過 100,000 檔")
        if any(_STOCK_CODE_RE.fullmatch(code) is None for code in pieces):
            raise ValueError("股票代碼須為 1 至 16 個英文字母或數字")
        if len(set(pieces)) != len(pieces):
            raise ValueError("股票代碼不可重複")
        return tuple(sorted(pieces))


__all__ = ["DailyMarketTechnicalUniverseV4View", "ProductionRequestFactory"]
