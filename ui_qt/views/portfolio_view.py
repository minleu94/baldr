"""
持倉管理與交易日誌視圖 (Phase 4.1 Portfolio MVP)
提供手動交易記錄、衍生持倉加載、交易日誌管理以及基於推薦引擎的持倉狀態條件監控。
"""

import logging
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext
from contextlib import closing
from functools import partial
from pathlib import Path
from typing import Any, Dict, List, Optional
import json
import sqlite3
import pandas as pd
from uuid import uuid4

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QLabel, QPushButton,
    QTableView, QMessageBox, QDialog, QDialogButtonBox, QLineEdit, QButtonGroup,
    QTextEdit, QListWidget, QListWidgetItem, QHeaderView, QMenu,
    QAbstractItemView, QGroupBox, QSplitter, QComboBox, QDateEdit,
    QDoubleSpinBox, QSpinBox, QFormLayout, QGridLayout, QTabWidget, QFrame, QScrollArea, QFileDialog,
    QSizePolicy, QToolButton, QProgressBar, QListView, QCheckBox
)
from PySide6.QtCore import Qt, Signal, QSize, QDate, QEvent, QTimer, QModelIndex, QRectF, QSignalBlocker, Slot
from PySide6.QtGui import QFont, QColor, QPalette, QBrush, QPainter, QPen, QPainterPath
from app_module.sqlite_read_only import configure_read_only_connection

from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.utils.date_format import localize_button_box, taipei_qdate
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
    create_scroll_area,
    ensure_visible_rows,
    set_scroll_content_constraints,
)
from app_module.portfolio_service import PortfolioService
from app_module.portfolio_research_scenario_workspace import PortfolioResearchScenarioWorkspace
from app_module.portfolio_research_stock_projection import PortfolioScenarioStockReference
from ui_qt.widgets.portfolio_research_scenario_widget import PortfolioResearchScenarioWidget
from ui_qt.widgets.portfolio_bars import HoldingPnlDelegate, PortfolioWeightChart
from app_module.dtos.portfolio_dtos import PortfolioDTO
from app_module.recommendation.legacy_dtos import RecommendationResultDTO
from app_module.portfolio_source_adapter import (
    build_recommendation_execution_trade_source,
    build_recommendation_trade_source,
    stable_snapshot_hash,
)
from app_module.journal_service import JournalService
from app_module.recommendation_service import RecommendationService
from app_module.recommendation.contracts import (
    ExecutionStatus,
    IndexStatus,
    RecommendationExecution,
    SaveReceipt,
)
from app_module.recommendation.queries import RecommendationExecutionReadModel
from app_module.saved_recommendation_queries import (
    build_recommendation_execution_queries,
    execution_result_config,
)
from app_module.broker_flow_service import BrokerFlowService
from app_module.portfolio_condition_monitor import (
    PortfolioConditionMonitor,
    PortfolioCurrentSnapshot,
)
from app_module.paper_portfolio_time import taiwan_market_today
from portfolio_module import PortfolioValidationError
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.status_vocabulary import status_detail, status_label
from ui_qt.widgets.empty_state_card import EmptyStateCard
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.table_style import apply_financial_table_style, clamp_table_column_widths
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel
from ui_qt.widgets.v5_research_summary import V5ResearchSummary
from ui_qt.workers.task_worker import TaskWorker
from app_module.strategy_version_service import StrategyVersionService
from app_module.portfolio_chip_service import PortfolioChipService
from app_module.portfolio_feedback_service import PortfolioFeedbackService
from app_module.decision_presentation import (
    DecisionPresentationService,
    decision_action_label,
    format_decision_presentation,
    format_position_health_presentation,
    position_health_blocker_label,
    position_health_action_label,
)
from app_module.position_health_transition_read_service import (
    PositionHealthTransitionReadService,
)
from app_module.decision_presentation import (
    PositionHealthPresentationDTO,
    PositionHealthReadModel,
    POSITION_HEALTH_PRESENTATION_SCHEMA_VERSION,
    POSITION_HEALTH_STATES,
    position_health_state_label,
)
from app_module.research_session import (
    ResearchStockContextDTO,
    format_research_workflow_path,
)
from app_module.portfolio_stress_lab_service import (
    PortfolioStressLabService,
    StressScenarioDefinition,
)
from app_module.portfolio_stress_history import (
    DEFAULT_STRESS_HISTORY_FILENAME,
    PortfolioStressHistoryReadService,
    PortfolioStressHistoryRecord,
    PortfolioStressHistoryRepository,
)
from app_module.paper_portfolio_readiness_service import (
    PaperPortfolioReadinessDTO,
    PaperPortfolioReadinessService,
)
from app_module.paper_portfolio_weekly_evidence_service import (
    PaperPortfolioWeeklyEvidenceService,
)
from app_module.paper_equal_weight_benchmark_builder import (
    PaperEqualWeightBenchmarkBuilder,
)
from app_module.paper_trade_import_service import PaperTradeImportService


_PAPER_FILL_IMPORT_FIELD_LABELS = {
    "fill_id": "成交識別碼",
    "order_id": "訂單識別碼",
    "portfolio_id": "Paper 組合識別碼",
    "event_date": "成交日期",
    "stock_code": "股票代碼",
    "side": "買賣方向",
    "requested_quantity": "委託數量",
    "filled_quantity": "成交數量",
    "reference_price": "參考價格",
    "fill_price": "成交價格",
    "commission": "手續費",
    "tax": "交易稅",
    "slippage_cost": "滑價成本",
    "turnover_bp": "換手率 bp",
    "execution_gap_bp": "執行落差 bp",
    "status": "成交狀態",
    "source_event_id": "來源事件識別碼",
}


def _paper_fill_import_error_label(error: str) -> str:
    if error.endswith("_missing"):
        field_name = error[: -len("_missing")]
        return f"缺少{_PAPER_FILL_IMPORT_FIELD_LABELS.get(field_name, field_name)}"
    if error.endswith("_invalid"):
        field_name = error[: -len("_invalid")]
        if field_name == "event_date":
            return "成交日期格式無效"
        if field_name == "side":
            return "買賣方向不在支援值內"
        if field_name == "status":
            return "成交狀態不在支援值內"
        return f"{_PAPER_FILL_IMPORT_FIELD_LABELS.get(field_name, field_name)}格式無效"
    if error == "fill_id_duplicate_in_file":
        return "CSV 內成交識別碼重複"
    if error == "source_event_id_duplicate_in_file":
        return "CSV 內來源事件識別碼重複"
    if error == "extra_columns_in_file":
        return "該列欄位數多於標題列"
    if error.startswith("paper_fill_invalid:"):
        return f"Paper fill 規則不符（{error.split(':', 1)[1][:180]}）"
    return f"其他驗證錯誤（{error[:180]}）"
from app_module.trade_import_service import TradeImportService
from app_module.user_declared_holding_research import (
    UserDeclaredHoldingResearchService,
    UserDeclaredHoldingResearchStore,
)
from ui_qt.models.workbench_table_models import PositionHealthTableModel
from ui_qt.widgets.position_health_saved_panel import PositionHealthSavedPanel
from ui_qt.widgets.user_declared_holding_research_widget import (
    UserDeclaredHoldingResearchWidget,
)

logger = logging.getLogger(__name__)

_POSITION_HEALTH_DISTRIBUTION_STATE_ORDER = (
    "HEALTHY",
    "WATCH",
    "REDUCE_CANDIDATE",
    "EXIT_CANDIDATE",
    "CLOSED",
)
_POSITION_HEALTH_DISTRIBUTION_COLORS = {
    "HEALTHY": "#4B879E",
    "WATCH": "#D39B35",
    "REDUCE_CANDIDATE": "#806EA5",
    "EXIT_CANDIDATE": "#657C91",
    "CLOSED": "#8994A1",
}
_POSITION_HEALTH_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def format_strategy_version_backtest_summary(
    summary: Mapping[str, object],
) -> str:
    """呈現策略版本保存的回測摘要；缺值與非有限值不補成零。"""

    def metric_text(
        key: str,
        *,
        percent: bool = False,
        signed: bool = False,
        places: int = 2,
    ) -> str:
        value = summary.get(key)
        if value is None or isinstance(value, bool):
            return "未提供"
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return "未提供"
        if not number.is_finite():
            return "未提供"
        if percent:
            number *= Decimal("100")
        try:
            formatted = f"{number:+.{places}f}" if signed else f"{number:.{places}f}"
        except (InvalidOperation, ValueError):
            return "未提供"
        return f"{formatted}%" if percent else formatted

    total_return = metric_text("total_return", percent=True, signed=True, places=1)
    sharpe_ratio = metric_text("sharpe_ratio", places=2)
    max_drawdown = metric_text("max_drawdown", percent=True, places=1)
    return (
        f"總報酬: {total_return}, Sharpe: {sharpe_ratio}, "
        f"MaxDD: {max_drawdown}"
    )


@dataclass(frozen=True, slots=True)
class _PendingPositionHealthFocus:
    source: PositionHealthReadModel
    row: PositionHealthPresentationDTO
    position_id: str
    refresh_generation: int


def _position_health_focus_candidate(
    source: object,
    position_id: object,
) -> tuple[PositionHealthPresentationDTO | None, str]:
    if type(source) is not PositionHealthReadModel:
        return None, "Paper 健康來源缺件或型別不符"
    if type(position_id) is not str or not position_id or position_id.strip() != position_id:
        return None, "position_id 無效"
    if not source.is_readable or source.portfolio_id != "paper-main":
        return None, "來源不是可讀的 Paper 主帳"
    if (
        source.research_only is not True
        or source.apply_transition is not False
        or source.auto_action_allowed is not False
        or source.broker_execution is not False
        or source.formal_credit is not False
    ):
        return None, "來源研究安全旗標不符"
    required_text = (
        source.schema_version,
        source.source_snapshot_id,
        source.cohort_key,
        source.receipt_path,
        source.result_path,
        source.decision_date,
    )
    if any(
        type(value) is not str or not value or value.strip() != value
        for value in required_text
    ):
        return None, "來源 receipt、result、snapshot 或日期欄位缺件"
    if any(
        type(value) is not str or _POSITION_HEALTH_SHA256_RE.fullmatch(value) is None
        for value in (
            source.receipt_sha256,
            source.result_sha256,
            source.source_snapshot_rows_sha256,
        )
    ):
        return None, "來源 receipt、result 或 rows SHA 不完整"
    try:
        parsed_date = date.fromisoformat(source.decision_date)
    except ValueError:
        return None, "來源決策日格式無效"
    if parsed_date.isoformat() != source.decision_date:
        return None, "來源決策日格式無效"
    if type(source.positions) is not tuple or not source.positions:
        return None, "來源沒有可定位的 Paper 持倉列"

    matches: list[PositionHealthPresentationDTO] = []
    for row in source.positions:
        if type(row) is not PositionHealthPresentationDTO:
            return None, "Paper 持倉列型別不符"
        if row.position_id == position_id:
            matches.append(row)
    if len(matches) != 1:
        return None, "position_id 缺件或不唯一"

    row = matches[0]
    if (
        type(row.stock_code) is not str
        or not row.stock_code
        or row.stock_code.strip() != row.stock_code
        or row.decision_date != source.decision_date
        or row.source_snapshot_id != source.source_snapshot_id
        or row.cohort_key != source.cohort_key
        or row.research_only is not True
        or row.auto_action_allowed is not False
    ):
        return None, "Paper 持倉列與來源版本、股票或日期不符"
    return row, ""


def _format_recorded_trade_costs(summary: Any) -> str:
    """呈現 JSONL 明確保存的費稅；缺值不補成零或淨損益。"""

    if summary is None:
        return "已記錄交易費稅：來源未提供彙總"
    trade_count = int(getattr(summary, "trade_count", 0) or 0)
    if trade_count == 0:
        return "已記錄交易費稅：目前沒有已記錄交易"

    def format_group(label: str, value_key: str, count_key: str, missing_key: str) -> str:
        amounts = getattr(summary, value_key, {}) or {}
        rendered: list[str] = []
        if isinstance(amounts, Mapping):
            for currency, amount in sorted(amounts.items(), key=lambda item: str(item[0])):
                if not isinstance(amount, Decimal) or not amount.is_finite():
                    continue
                rendered.append(f"{currency} {format(amount, ',f')}")
        amount_text = "、".join(rendered) if rendered else "未提供有效金額"
        recorded = int(getattr(summary, count_key, 0) or 0)
        missing = int(getattr(summary, missing_key, 0) or 0)
        coverage = f"已記錄 {recorded}/{trade_count} 筆"
        if missing:
            coverage += f"；{missing} 筆缺值或格式無效"
        return f"{label} {amount_text}（{coverage}）"

    return "已記錄費稅：" + "；".join(
        (
            format_group(
                "手續費",
                "fees_by_currency",
                "fees_recorded_count",
                "fees_missing_count",
            ),
            format_group(
                "交易稅",
                "taxes_by_currency",
                "taxes_recorded_count",
                "taxes_missing_count",
            ),
        )
    )


def _first_error_line(message: object) -> str:
    """Normalize empty worker exceptions for a stable UI diagnostic."""

    for line in str(message or "").splitlines():
        if line.strip():
            return line.strip()
    return "未提供錯誤訊息"


def _saved_recommendation_stock_aliases(row: Mapping[str, Any]) -> tuple[str, str]:
    """回傳正規化後的英文／中文股票代號別名。"""

    english_code = str(row.get("stock_code") or "").strip()
    chinese_code = str(row.get("證券代號") or "").strip()
    return english_code, chinese_code


def _saved_recommendation_stock_code(row: Mapping[str, Any]) -> str | None:
    """解析雙語別名；同列矛盾時不猜測。"""

    english_code, chinese_code = _saved_recommendation_stock_aliases(row)
    if english_code and chinese_code and english_code != chinese_code:
        return None
    return english_code or chinese_code


def _saved_recommendation_alias_conflicts_for_code(
    row: Mapping[str, Any],
    stock_code: str,
) -> bool:
    """判斷矛盾別名列是否宣稱目前要求的股票代號。

    與目前要求無關的股票矛盾列不影響結果；只要矛盾涉及目前要求的
    代號，即使另有有效列，也必須視為候選身份不明確。
    """

    english_code, chinese_code = _saved_recommendation_stock_aliases(row)
    return bool(
        english_code
        and chinese_code
        and english_code != chinese_code
        and stock_code in {english_code, chinese_code}
    )


def _payload_rows(value: object) -> tuple[Mapping[str, Any], ...]:
    """讀取舊 payload 的 list 或唯讀 tuple；忽略非 row 值以維持舊語意。"""

    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return ()
    return tuple(item for item in value if isinstance(item, Mapping))


def _fact_text(value: object) -> str | None:
    if type(value) is date:
        return value.isoformat()
    if type(value) is str:
        return value.strip()
    if value is None:
        return ""
    return None


def _consistent_fact(values: Sequence[object]) -> str | None:
    normalized: set[str] = set()
    for value in values:
        fact = _fact_text(value)
        if fact is None:
            return None
        if fact:
            normalized.add(fact)
    if len(normalized) > 1:
        return None
    return next(iter(normalized), "")


def _canonical_recommendation_identity_facts(
    execution: RecommendationExecution,
    stock_code: str,
) -> dict[str, str] | None:
    """從已驗證 execution 讀取保存設定與 typed context 身份。"""

    try:
        result_config = execution_result_config(execution)
        request = execution.request
        request_snapshot = request.config_snapshot
        if request_snapshot is None:
            request_config: dict[str, object] = {}
        else:
            decoded_request = json.loads(request_snapshot.raw_config_json)
            if not isinstance(decoded_request, Mapping):
                return None
            request_config = dict(decoded_request)
        context_date = execution.context.as_of_date
        request_date = request.as_of_date
    except (AttributeError, TypeError, ValueError, json.JSONDecodeError):
        return None

    as_of_date = _consistent_fact(
        (
            result_config.get("as_of_date"),
            request_config.get("as_of_date"),
            context_date,
            request_date,
        )
    )
    if as_of_date is None:
        return None
    decision_date = _consistent_fact(
        (
            result_config.get("decision_date"),
            request_config.get("decision_date"),
        )
    )
    if decision_date is None:
        return None
    if not decision_date:
        decision_date = as_of_date

    identity: dict[str, str] = {
        "result_id": execution.result_id,
        "stock_code": stock_code,
        "as_of_date": as_of_date,
        "decision_date": decision_date,
    }
    data_date = _consistent_fact(
        (result_config.get("data_date"), request_config.get("data_date"))
    )
    if data_date is None:
        return None
    if not data_date:
        data_date = _consistent_fact(
            (
                result_config.get("data_as_of_date"),
                request_config.get("data_as_of_date"),
            )
        )
        if data_date is None:
            return None
    identity["data_date"] = data_date
    request_source_facts: dict[str, str] = {}
    for field_name in ("source_snapshot_id", "source_snapshot_hash"):
        value = _consistent_fact(
            (result_config.get(field_name), request_config.get(field_name))
        )
        if value is None:
            return None
        request_source_facts[field_name] = value

    # request config 的 source snapshot 是呼叫者來源 facts；Portfolio writer
    # 的 source snapshot 則依序採 execution universe、universe ref 或唯一資料 ref。
    # 兩個領域各自保留，不把 caller snapshot 當成 trade summary 的 universe 身分。
    writer_source_snapshot_id = ""
    writer_source_snapshot_hash = ""
    universe_identity = execution.context.universe_identity
    universe_snapshot = (
        universe_identity.snapshot if universe_identity is not None else None
    )
    if universe_snapshot is not None:
        snapshot_id = universe_snapshot.universe_snapshot_id
        snapshot_hash = universe_snapshot.universe_snapshot_hash
        if type(snapshot_id) is not str or type(snapshot_hash) is not str:
            return None
        writer_source_snapshot_id = snapshot_id
        writer_source_snapshot_hash = snapshot_hash
    elif execution.context.universe_snapshot_ref is not None:
        writer_source_snapshot_id = (
            execution.context.universe_snapshot_ref.reference_id
        )
    elif len(execution.context.data_snapshot_refs) == 1:
        writer_source_snapshot_id = execution.context.data_snapshot_refs[0].reference_id
    identity["source_snapshot_id"] = writer_source_snapshot_id
    identity["source_snapshot_hash"] = writer_source_snapshot_hash
    identity["request_source_snapshot_id"] = request_source_facts[
        "source_snapshot_id"
    ]
    identity["request_source_snapshot_hash"] = request_source_facts[
        "source_snapshot_hash"
    ]
    return identity


def _summary_matches_saved_identity(
    summary: Mapping[str, Any],
    identity: Mapping[str, str],
) -> bool:
    """只在保存 facts 存在時核對 lineage；不替舊結果補造欄位。"""

    for field_name in (
        "result_id",
        "stock_code",
        "decision_date",
        "data_date",
        "source_snapshot_id",
        "source_snapshot_hash",
    ):
        value = _fact_text(summary.get(field_name))
        if value is None:
            return False
        expected = identity.get(field_name, "")
        if value and (not expected or value != expected):
            return False
    return True


def _position_snapshot_matches_saved_identity(
    position: object | None,
    identity: Mapping[str, str],
) -> bool:
    position_hash = _fact_text(getattr(position, "source_snapshot_hash", None))
    saved_hash = identity.get("source_snapshot_hash", "")
    return not (
        position_hash is None
        or (position_hash and (not saved_hash or position_hash != saved_hash))
    )


def _portfolio_source_numeric_value(value: Decimal | int | None) -> str | int | None:
    """依 Portfolio source writer 的既有 JSON wire 表示正規化候選數值。"""

    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("candidate source 數值必須有限")
        return format(value, "f")
    return value


def _candidate_reason_list(reason_text: str | None) -> list[str]:
    text = str(reason_text or "").strip()
    if not text:
        return []
    for separator in ("；", ";", "、", "\n"):
        text = text.replace(separator, "|")
    return [part.strip() for part in text.split("|") if part.strip()]


def _json_wire_values_match(value: object, expected: object) -> bool:
    """遞迴核對 JSON 值與型別，避免 bool 被當成整數接受。"""

    if isinstance(expected, Mapping):
        if not isinstance(value, Mapping) or set(value) != set(expected):
            return False
        return all(
            _json_wire_values_match(value[key], expected[key]) for key in expected
        )
    if isinstance(expected, list):
        return (
            type(value) is list
            and len(value) == len(expected)
            and all(
                _json_wire_values_match(actual, wanted)
                for actual, wanted in zip(value, expected)
            )
        )
    if type(value) is not type(expected):
        return False
    return value == expected


_CANONICAL_PORTFOLIO_PROJECTION_FIELDS = (
    "ranking_score_bp",
    "calibrated_probability_bp",
    "calibrated_probability_status",
    "after_cost_profit_probability_bp",
    "after_cost_profit_probability_status",
    "evidence_confidence",
    "sample_size",
    "cost_basis_bp",
    "calibration_model_version",
    "calibration_dataset_version",
    "calibration_horizon",
    "calibration_status",
    "calibration_source",
    "calibration_source_trace",
    "calibration_warnings",
    "calibration_probability_transform_id",
    "calibration_probability_baseline_id",
    "calibration_probability_baseline_kind",
    "calibration_probability_baseline_probability_bp",
    "calibration_raw_probability_bp",
    "calibration_raw_after_cost_probability_bp",
    "calibration_provenance",
)


def _save_receipt_from_verified_read_model(
    read_model: RecommendationExecutionReadModel,
) -> SaveReceipt | None:
    """以 canonical 查回 facts 重建核對用 receipt，不宣稱另一次保存。"""

    if (
        read_model.integrity_basis != "canonical_payload_and_index_verified"
        or type(read_model.payload_hash) is not str
        or not read_model.payload_hash
        or type(read_model.artifact_location) is not str
        or not read_model.artifact_location
        or read_model.persisted_at is None
        or type(read_model.schema_version) is not str
        or type(read_model.schema_revision) is not int
    ):
        return None
    try:
        return SaveReceipt(
            result_id=read_model.result_id,
            payload_hash=read_model.payload_hash,
            artifact_location=read_model.artifact_location,
            persisted_at=read_model.persisted_at,
            index_status=IndexStatus.INDEXED,
            schema_version=read_model.schema_version,
            schema_revision=read_model.schema_revision,
        )
    except (TypeError, ValueError):
        return None


def _canonical_trade_summary_matches_execution(
    position: object | None,
    summary: Mapping[str, Any],
    execution: RecommendationExecution,
    read_model: RecommendationExecutionReadModel,
    stock_code: str,
) -> bool:
    """核對 canonical adapter summary 對應同一個已驗證 execution。"""

    if (
        read_model.execution != execution
        or read_model.result_id != execution.result_id
        or read_model.integrity_basis != "canonical_payload_and_index_verified"
        or type(read_model.payload_hash) is not str
        or not read_model.payload_hash
        or type(read_model.artifact_location) is not str
        or not read_model.artifact_location
        or summary.get("integrity_basis") != read_model.integrity_basis
        or summary.get("result_id") != execution.result_id
        or summary.get("payload_hash") != read_model.payload_hash
        or summary.get("artifact_location") != read_model.artifact_location
        or summary.get("decision_date")
        != (
            execution.context.as_of_date.isoformat()
            if execution.context.as_of_date is not None
            else None
        )
        or summary.get("stock_code") != stock_code
        or _fact_text(getattr(position, "source_snapshot_hash", None))
        != stable_snapshot_hash(summary)
    ):
        return False

    matches = tuple(item for item in execution.items if item.stock_code == stock_code)
    if len(matches) != 1:
        return False
    candidate_identity = summary.get("candidate_identity")
    if not isinstance(candidate_identity, Mapping) or (
        set(candidate_identity) != {"stock_code", "rank"}
        or candidate_identity.get("stock_code") != stock_code
        or type(candidate_identity.get("rank")) is not int
        or candidate_identity.get("rank") != matches[0].rank
    ):
        return False
    candidate = matches[0]
    expected_candidate_fields: dict[str, object] = {
        "stock_code": candidate.stock_code,
        "stock_name": candidate.stock_name or "",
        "close_price": _portfolio_source_numeric_value(candidate.close_price),
        "price_change": _portfolio_source_numeric_value(candidate.price_change),
        "total_score": _portfolio_source_numeric_value(candidate.rule_score),
        "indicator_score": _portfolio_source_numeric_value(candidate.indicator_score),
        "pattern_score": _portfolio_source_numeric_value(candidate.pattern_score),
        "volume_score": _portfolio_source_numeric_value(candidate.volume_score),
        "recommendation_reasons": candidate.reason_text or "",
        "reasons": list(candidate.reasons) or _candidate_reason_list(candidate.reason_text),
        "industry": candidate.industry or "",
        "regime_match": candidate.regime_match,
        "ranking_percentile_bp": candidate.score_percentile_bp,
        "ranking_method": candidate.ranking_method,
        "threshold_mode": candidate.threshold_mode,
    }
    if any(
        field_name not in summary
        or not _json_wire_values_match(summary[field_name], expected)
        for field_name, expected in expected_candidate_fields.items()
    ):
        return False

    receipt = _save_receipt_from_verified_read_model(read_model)
    if receipt is None:
        return False
    try:
        writer_projection = build_recommendation_execution_trade_source(
            execution,
            read_model,
            receipt,
            matches[0],
        ).source_summary
    except (TypeError, ValueError, OverflowError):
        return False
    if any(
        field_name not in summary
        or field_name not in writer_projection
        or not _json_wire_values_match(
            summary[field_name],
            writer_projection[field_name],
        )
        for field_name in _CANONICAL_PORTFOLIO_PROJECTION_FIELDS
    ):
        return False

    context = execution.context
    universe_identity = context.universe_identity
    universe_snapshot = (
        universe_identity.snapshot if universe_identity is not None else None
    )
    if universe_snapshot is not None:
        expected_snapshot_id = universe_snapshot.universe_snapshot_id or ""
        expected_snapshot_hash = universe_snapshot.universe_snapshot_hash or ""
    elif context.universe_snapshot_ref is not None:
        expected_snapshot_id = context.universe_snapshot_ref.reference_id
        expected_snapshot_hash = ""
    elif len(context.data_snapshot_refs) == 1:
        expected_snapshot_id = context.data_snapshot_refs[0].reference_id
        expected_snapshot_hash = ""
    else:
        expected_snapshot_id = ""
        expected_snapshot_hash = ""
    if (
        summary.get("source_snapshot_id") != expected_snapshot_id
        or summary.get("source_snapshot_hash") != expected_snapshot_hash
    ):
        return False
    if universe_snapshot is not None and (
        summary.get("source_snapshot_id") != (universe_snapshot.universe_snapshot_id or "")
        or summary.get("source_snapshot_hash")
        != (universe_snapshot.universe_snapshot_hash or "")
    ):
        return False

    expected_data_snapshot_ids = [
        item.reference_id for item in context.data_snapshot_refs
    ]
    if summary.get("data_snapshot_ids") != expected_data_snapshot_ids:
        return False
    expected_source_refs = [
        {
            "source_id": item.source_id,
            "revision": item.revision,
            "snapshot_id": item.snapshot_id,
        }
        for item in context.source_refs
    ]
    return _json_wire_values_match(summary.get("source_refs"), expected_source_refs)


def _known_legacy_trade_summary_matches(
    position: object | None,
    summary: Mapping[str, Any],
    legacy_result: Any,
    stock_code: str,
) -> bool:
    """只接受可由 query DTO 與既有 legacy writer 精確重建的摘要。"""

    recommendations = getattr(legacy_result, "recommendations", None)
    if legacy_result is None or not isinstance(recommendations, (list, tuple)):
        return False
    matches = tuple(
        item
        for item in recommendations
        if getattr(item, "stock_code", None) == stock_code
    )
    if len(matches) != 1:
        return False
    expected = build_recommendation_trade_source(legacy_result, matches[0])
    try:
        actual_summary_hash = stable_snapshot_hash(summary)
    except (TypeError, ValueError, OverflowError):
        return False
    return (
        summary.get("result_id") == expected.source_id
        and summary.get("stock_code") == stock_code
        and actual_summary_hash == expected.source_snapshot_hash
        and _fact_text(getattr(position, "source_snapshot_hash", None))
        == expected.source_snapshot_hash
    )


def _claims_canonical_trade_summary(summary: Mapping[str, Any]) -> bool:
    if "integrity_basis" in summary:
        return True
    canonical_signature = {
        "artifact_location",
        "payload_hash",
        "candidate_identity",
    }
    return bool(canonical_signature.intersection(summary)) or {
        "data_snapshot_ids",
        "source_refs",
    }.issubset(summary)


def _mutable_json_value(value: object) -> object:
    if isinstance(value, Mapping):
        return {str(key): _mutable_json_value(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [_mutable_json_value(item) for item in value]
    return value


def _paper_status_text(value: Any, *, raw: bool = True) -> str:
    """Render Paper readiness tokens with a Chinese explanation and raw token."""

    raw_status = str(value or "unknown").strip().lower() or "unknown"
    shared_label = status_label(value, dimension="event")
    labels = {
        "ready": "可用",
        "partial": "部分完成",
        "degraded": "降級",
        "not_configured": "尚未配置",
        "not_computable": "尚不可計算",
        "not_computable_cost_ledger_missing": "尚不可計算（成本帳缺漏）",
        "not_computable_cost_ledger_incomplete": "尚不可計算（成本帳不完整）",
        "not_computable_future_dated": "尚不可計算（日期超前）",
        "not_computable_boundary_mismatch": "尚不可計算（期間邊界不符）",
        "invalid": "格式異常",
        "missing": "缺漏",
        "unknown": "未知",
    }
    label = shared_label if shared_label.lower() != raw_status else labels.get(raw_status, shared_label)
    return f"{label}（{raw_status}）" if raw else label


def _paper_freshness_status_text(value: Any, *, raw: bool = True) -> str:
    """Render Paper snapshot freshness without changing readiness status."""

    raw_status = str(value or "unverified").strip().lower() or "unverified"
    labels = {
        "current": "符合最近已到期官方交易日",
        "stale": "落後最近已到期官方交易日",
        "candidate_only": "只有隔離候選，未證明正式資料新鮮",
        "unverified": "無法核驗",
    }
    label = labels.get(raw_status, raw_status)
    return f"{label}（{raw_status}）" if raw else label


def _paper_mark_data_freshness_text(value: Any, *, raw: bool = True) -> str:
    """Render per-position mark-data freshness independently from snapshot freshness."""

    raw_status = str(value or "unverified").strip().lower() or "unverified"
    labels = {
        "current": "持倉行情符合預期交易日",
        "stale": "持倉行情落後預期交易日",
        "candidate_only": "只有隔離候選，未證明正式行情新鮮",
        "unverified": "無法核驗持倉行情新鮮度",
    }
    label = labels.get(raw_status, raw_status)
    return f"{label}（{raw_status}）" if raw else label


def _paper_mark_price_reconciliation_text(value: Any, *, raw: bool = True) -> str:
    """Render the read-only Paper mark-price comparison result."""

    raw_status = str(value or "unverified").strip().lower() or "unverified"
    labels = {
        "matched": "與本機行情收盤價相符",
        "mismatch": "與本機行情收盤價不符",
        "unverified": "無法核對標記價",
    }
    label = labels.get(raw_status, raw_status)
    return f"{label}（{raw_status}）" if raw else label


def _paper_diagnostic_text(value: Any, *, raw: bool = True) -> str:
    """將常見 Paper blocker／warning 顯示為可操作說明並保留原碼。"""

    raw_code = str(value or "unknown").strip() or "unknown"
    labels = {
        "paper_mark_data_session_not_persisted": "Paper snapshot 未保存逐筆標記行情資料日，不能獨立判定行情新鮮度",
        "paper_freshness_official_calendar_unavailable": "沒有設定官方交易日曆，無法核對預期 Paper snapshot 日期",
        "paper_freshness_official_calendar_invalid": "官方交易日曆介面無效，無法核對預期 Paper snapshot 日期",
        "paper_freshness_snapshot_missing": "目前沒有 Paper snapshot 可供新鮮度核對",
        "paper_freshness_snapshot_date_invalid": "最新 Paper snapshot 日期格式無效",
        "paper_freshness_candidate_only_not_formal": "目前 Paper status 來自隔離候選，不能授予正式 freshness",
        "paper_weekly_report_boundary_mismatch": "Paper snapshot 與 Equal Weight benchmark 的週報起訖日不一致",
        "paper_weekly_report_not_computable": "週報輸入不完整，尚無法計算",
        "paper_daily_status_state_db_path_rebound_by_snapshot_identity": (
            "狀態收據記錄舊資料庫路徑；snapshot ID、日期、現金與總值已和目前帳本核對一致"
        ),
        "paper_daily_status_state_db_path_mismatch": (
            "狀態收據的資料庫路徑與目前帳本不同，且 snapshot 身分或金額未能完全核對"
        ),
        "paper_trade_cost_ledger_not_configured": "尚未設定 Paper 成交成本帳，無法計算成本後週報",
        "paper_trade_ledger_path_missing": "Paper 成交成本帳檔案不存在",
        "paper_trade_ledger_db_missing": "缺少成交成本帳檔案",
        "equal_weight_benchmark_db_missing": "缺少等權基準帳檔案",
    }
    label = labels.get(raw_code)
    if label is None:
        return raw_code
    return f"{label}（{raw_code}）" if raw else label


def _paper_date_range(first_date: Any, latest_date: Any) -> str:
    """以明確日期區間呈現 Paper 證據覆蓋範圍；缺值不猜測。"""

    first = str(first_date or "").strip()
    latest = str(latest_date or "").strip()
    if first and latest:
        return f"{first} → {latest}"
    if first:
        return f"始於 {first}；結束日未知"
    if latest:
        return f"起始日未知；截至 {latest}"
    return "無日期資料"


def _quote_freshness_status_text(value: Any) -> str:
    """只說明原行情日期判定；保留原碼，不升格價格或來源資格。"""

    raw = str(value or "unverified").strip() or "unverified"
    labels = {
        "current": "資料日符合預期交易日",
        "stale": "資料日早於預期交易日",
        "future_rejected": "資料日超前（拒用）",
        "unverified": "資料日未核實",
    }
    label = labels.get(raw.lower())
    return f"{label}（{raw}）" if label is not None else raw


_STRESS_QUOTE_DETAIL_COLUMN = "_stress_quote_detail"


class _StressPositionsTableModel(PandasTableModel):
    """Stress 報價摘要維持窄欄，完整同次來源資訊隨列排序。"""

    def data(
        self, index: QModelIndex, role: int = Qt.DisplayRole
    ) -> Any:
        visible_columns = self.getVisibleColumns()
        if (
            index.isValid()
            and 0 <= index.column() < len(visible_columns)
            and visible_columns[index.column()] == "報價來源"
            and role == Qt.ToolTipRole
            and 0 <= index.row() < len(self._dataframe)
            and _STRESS_QUOTE_DETAIL_COLUMN in self._dataframe.columns
        ):
            return str(
                self._dataframe.iloc[index.row()][_STRESS_QUOTE_DETAIL_COLUMN]
            )
        return super().data(index, role)


def _stress_quote_metadata_text(value: Any) -> str:
    """缺失或空白的同次報價 metadata 一律以未知呈現。"""

    if value is None:
        return "未知"
    text = str(value).strip()
    return text or "未知"


def _stress_diagnostic_text(value: Any) -> str:
    """翻譯已知 Stress 診斷碼並保留原碼；未知診斷不猜測。"""

    raw = str(value if value is not None else "").strip()
    known_labels = {
        "active_positions_missing": "目前沒有已標記持倉可供計算",
        "price_source_unavailable": "價格來源不可用；未補值或估算",
        "current_price_missing": "目前價格缺失，無法計算",
        "partial_positions_only_no_extrapolation": (
            "僅計算有價格的持倉，未對缺價列外推"
        ),
        "liquidation_capacity_is_not_pnl": "流動性可得性替代指標不代表損益",
    }
    label = known_labels.get(raw)
    if label is not None:
        return f"{label}（原碼：{raw}）"

    if raw.startswith("current_price_missing:"):
        codes = raw.partition(":")[2]
        if codes:
            return f"缺少目前價格的代號：{codes}（原碼：{raw}）"

    if raw.startswith("scenario_requires:"):
        required_inputs = raw.partition(":")[2].split(",")
        input_labels = {
            "sector_or_concept_exposures": "產業／概念曝險標籤",
            "price_source_availability": "價格來源可用狀態",
        }
        if required_inputs and all(required_inputs):
            readable_inputs = [
                input_labels.get(item, item) for item in required_inputs
            ]
            return (
                "情境需要必要輸入："
                f"{', '.join(readable_inputs)}（原碼：{raw}）"
            )

    return raw or "未知診斷"


def _system_status_label(raw: Any, *, dimension: str, fallback: dict[str, str]) -> str:
    """使用共用詞彙，僅對共用表未涵蓋的既有碼沿用專用文字。"""

    raw_value = getattr(raw, "value", raw)
    code = str(raw_value if raw_value is not None else "unknown").strip() or "unknown"
    label = status_label(raw, dimension=dimension)
    if label.lower() == code.lower():
        return fallback.get(code.lower(), label)
    return label


_POSITION_HEALTH_STATUS_LABELS = {
    "source": {
        "verified": "來源已核實",
        "degraded": "來源品質降級",
        "blocked": "來源受阻",
        "missing": "來源缺件",
        "unknown": "來源未知",
        "unverified": "來源未核實",
        "stale": "來源資料較舊",
    },
    "condition": {
        "valid": "有效",
        "warning": "有警示",
        "invalid": "無效",
        "unknown": "未知",
    },
    "evidence": {
        "verified": "已核實",
        "observed": "已觀測",
        "estimated": "估計值",
        "degraded": "品質降級",
        "blocked": "受阻",
        "missing": "資料缺件",
        "unknown": "未知",
        "unavailable": "無法判讀",
        "research": "研究用途",
    },
    "lineage": {
        "same_snapshot_verified": "同一快照已核實",
        "ledger_continuous_no_trade": "帳本連續且期間無交易",
        "natural_entry_verified": "自然進場已核實",
        "carried_verified": "延續部位已核實",
        "unverified": "尚未核實",
        "unproven": "進場來源尚無法證明",
    },
}


def _position_health_status_text(value: object, *, dimension: str) -> str:
    """只翻譯 Position Health 已知狀態；未知原碼原樣保留。"""

    raw = str(value if value is not None else "unknown").strip() or "unknown"
    return _POSITION_HEALTH_STATUS_LABELS.get(dimension, {}).get(raw.lower(), raw)


class GradientCard(QFrame):
    """統一 Midnight Analyst 語意色與頂部強調線的 KPI 資訊卡片"""

    def __init__(self, title: str, value: str, gradient_style: str, parent=None):
        super().__init__(parent)
        self.setObjectName("portfolioMetricCard")
        self.setFrameShape(QFrame.StyledPanel)
        self.setFrameShadow(QFrame.Raised)
        self.setMinimumHeight(86)
        self._base_gradient = gradient_style
        self._accent_color = MIDNIGHT_ANALYST.accent
        self._apply_card_style(self._accent_color)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 12, 15, 12)
        layout.setSpacing(4)

        # 標題
        self.title_label = QLabel(title)
        title_font = QFont(MIDNIGHT_ANALYST.font_family, 9)
        title_font.setBold(True)
        self.title_label.setFont(title_font)
        self.title_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; border: none;")
        layout.addWidget(self.title_label)

        # 數值
        self.value_label = QLabel(value)
        value_font = QFont(MIDNIGHT_ANALYST.mono_family, 18)
        value_font.setBold(True)
        self.value_label.setFont(value_font)
        self.value_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; border: none;")
        layout.addWidget(self.value_label)

    def _apply_card_style(self, accent_color: str) -> None:
        self.setStyleSheet(f"""
            QFrame#portfolioMetricCard {{
                background: {MIDNIGHT_ANALYST.surface_2};
                border-radius: {MIDNIGHT_ANALYST.radius_panel}px;
                border: 1px solid {MIDNIGHT_ANALYST.border};
            }}
        """)

    def set_tone(self, accent_color: str, value_color: str | None = None) -> None:
        self._accent_color = accent_color
        self._apply_card_style(accent_color)
        if value_color is not None:
            self.value_label.setStyleSheet(f"color: {value_color}; border: none;")

    def update_value(self, new_value: str):
        self.value_label.setText(new_value)


class AddTradeDialog(QDialog):
    """手動交易記錄對話框"""

    def __init__(self, recommendation_service: Optional[RecommendationService] = None, parent=None):
        super().__init__(parent)
        self.recommendation_service = recommendation_service
        self._code_to_names: dict[str, set[str]] = {}
        self._name_to_codes: dict[str, set[str]] = {}
        self._autofilled_code: str | None = None
        self._autofilled_name: str | None = None
        self._load_company_name_pairs()
        self.setWindowTitle("手動記錄交易")
        self.setMinimumWidth(420)
        self._setup_ui()

    def _load_company_name_pairs(self) -> None:
        """只使用已載入的本機公司名冊協助輸入；重名不猜代號。"""
        mapper = getattr(self.recommendation_service, "industry_mapper", None)
        frame = getattr(mapper, "companies_df", None)
        records = getattr(frame, "to_dict", None)
        if not callable(records):
            return
        try:
            rows = records("records")
        except Exception as exc:  # noqa: BLE001 - 名稱協助不能阻斷手動記錄
            logger.debug("Could not read company name pairs: %s", exc)
            return
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            code = str(row.get("stock_id", "") or "").strip()
            name = str(row.get("stock_name", "") or "").strip()
            if not code or not name or code.lower() == "nan" or name.lower() == "nan":
                continue
            self._code_to_names.setdefault(code, set()).add(name)
            self._name_to_codes.setdefault(name, set()).add(code)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        form_layout.setSpacing(10)

        # 證券代號
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("例如：2330")
        self.code_input.textChanged.connect(self._auto_query_stock_name)
        form_layout.addRow("證券代號 *:", self.code_input)

        self.code_error_label = QLabel("")
        self.code_error_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.danger};")
        self.code_error_label.setWordWrap(True)
        self.code_error_label.setVisible(False)
        form_layout.addRow("", self.code_error_label)

        # 證券名稱
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("輸入完整名稱可從本機名冊帶入代號")
        self.name_input.textChanged.connect(self._auto_query_stock_code)
        form_layout.addRow("證券名稱 *:", self.name_input)

        # 交易別
        self.side_combo = QComboBox()
        self.side_combo.addItem("買入", "buy")
        self.side_combo.addItem("賣出", "sell")
        form_layout.addRow("交易類別 *:", self.side_combo)

        # 股數（台股為整數股）
        self.qty_input = QSpinBox()
        self.qty_input.setRange(1, 10000000)
        self.qty_input.setSingleStep(1000)
        self.qty_input.setValue(1000)
        form_layout.addRow("交易股數 *:", self.qty_input)

        # 單價
        self.price_input = QDoubleSpinBox()
        self.price_input.setRange(0.01, 100000.0)
        self.price_input.setDecimals(2)
        self.price_input.setValue(100.0)
        form_layout.addRow("成交單價 *:", self.price_input)

        # 日期（台北基準與 YYYY-MM-DD 格式）
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.date_input.setDate(taipei_qdate())
        form_layout.addRow("交易日期 *:", self.date_input)

        # 手續費（整數）
        self.fees_input = QSpinBox()
        self.fees_input.setRange(0, 1000000)
        self.fees_input.setValue(0)
        form_layout.addRow("交易費用 (手續費):", self.fees_input)

        # 稅金（整數）
        self.taxes_input = QSpinBox()
        self.taxes_input.setRange(0, 1000000)
        self.taxes_input.setValue(0)
        form_layout.addRow("交易稅金 (賣出時):", self.taxes_input)

        self._fees_manually_edited = False
        self._taxes_manually_edited = False
        self.qty_input.valueChanged.connect(self._refresh_default_costs)
        self.price_input.valueChanged.connect(self._refresh_default_costs)
        self.side_combo.currentIndexChanged.connect(self._refresh_default_costs)
        self.fees_input.valueChanged.connect(lambda _value: setattr(self, "_fees_manually_edited", True))
        self.taxes_input.valueChanged.connect(lambda _value: setattr(self, "_taxes_manually_edited", True))
        self._refresh_default_costs()

        # 策略關聯
        self.strategy_combo = QComboBox()
        self.strategy_combo.addItem("無關聯 / 手動交易", "")
        self.strategy_combo.addItem("暴衝突破策略 (breakout)", "breakout")
        self.strategy_combo.addItem("穩健均值回歸策略 (mean_reversion)", "mean_reversion")
        form_layout.addRow("策略脈絡:", self.strategy_combo)

        # 備註
        self.notes_input = QTextEdit()
        self.notes_input.setMaximumHeight(60)
        form_layout.addRow("備註 / 交易細節:", self.notes_input)

        layout.addLayout(form_layout)

        # 按鈕
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        localize_button_box(buttons)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _auto_query_stock_name(self):
        """代號精確且名稱唯一時帶入；使用者手填的名稱不被覆蓋。"""
        code = self.code_input.text().strip()
        self.code_error_label.setText("")
        self.code_error_label.setVisible(False)
        if code != self._autofilled_code:
            self._autofilled_code = None
        names = self._code_to_names.get(code, set())
        name = next(iter(names)) if len(names) == 1 else ""
        mapper = getattr(self.recommendation_service, "industry_mapper", None)
        try:
            getter = getattr(mapper, "get_stock_name", None)
            if not names and not name and callable(getter):
                candidate = getter(code)
                if candidate and str(candidate).strip() != code:
                    name = str(candidate).strip()
        except Exception as exc:  # noqa: BLE001 - 名稱協助失敗仍可手填
            logger.debug("Auto query stock name failed: %s", exc)
        if not self.name_input.text().strip() or self.name_input.text() == self._autofilled_name:
            self.name_input.blockSignals(True)
            self.name_input.setText(name)
            self.name_input.blockSignals(False)
            self._autofilled_name = name or None
        if code and not name and len(code) >= 4:
            self.code_error_label.setText("本機名冊沒有唯一名稱，請核對代號並手動補入名稱。")
            self.code_error_label.setVisible(True)

    def _auto_query_stock_code(self):
        """名稱必須完整且只對應一個代號；不覆蓋使用者手填代號。"""
        name = self.name_input.text().strip()
        if name != self._autofilled_name:
            self._autofilled_name = None
        codes = self._name_to_codes.get(name, set())
        code = next(iter(codes)) if len(codes) == 1 else ""
        if not self.code_input.text().strip() or self.code_input.text() == self._autofilled_code:
            self.code_input.blockSignals(True)
            self.code_input.setText(code)
            self.code_input.blockSignals(False)
            self._autofilled_code = code or None
            self.code_error_label.setText("")
            self.code_error_label.setVisible(False)
        elif name and len(codes) > 1:
            self.code_error_label.setText("本機名冊有同名股票，請自行核對並輸入代號。")
            self.code_error_label.setVisible(True)

    def _money_to_spin_value(self, value: Decimal) -> int:
        rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return int(rounded)  # numeric-boundary: presentation

    def _refresh_default_costs(self):
        notional = Decimal(str(self.qty_input.value())) * Decimal(str(self.price_input.value()))
        fee = notional * Decimal("0.001425")
        tax = notional * Decimal("0.003") if self.side_combo.currentData() == "sell" else Decimal("0")
        if not self._fees_manually_edited:
            self.fees_input.blockSignals(True)
            self.fees_input.setValue(self._money_to_spin_value(fee))
            self.fees_input.blockSignals(False)
        if not self._taxes_manually_edited:
            self.taxes_input.blockSignals(True)
            self.taxes_input.setValue(self._money_to_spin_value(tax))
            self.taxes_input.blockSignals(False)

    def _validate_and_accept(self):
        if not self.code_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入證券代號")
            return
        code = self.code_input.text().strip()
        name = self.name_input.text().strip()
        known_names = self._code_to_names.get(code, set())
        known_codes = self._name_to_codes.get(name, set())
        if (known_names and name not in known_names) or (known_codes and code not in known_codes):
            QMessageBox.warning(self, "驗證失敗", "股票代號與名稱不符本機名冊，請核對後再記錄。")
            return
        if self.code_error_label.text() and not self.name_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", self.code_error_label.text())
            return
        if not self.name_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入證券名稱")
            return
        self.accept()

    def get_trade_data(self) -> Dict[str, Any]:
        return {
            "stock_code": self.code_input.text().strip(),
            "stock_name": self.name_input.text().strip(),
            "side": self.side_combo.currentData(),
            "quantity": float(self.qty_input.value()),
            "price": float(self.price_input.value()),
            "trade_date": self.date_input.date().toString("yyyy-MM-dd"),
            "fees": float(self.fees_input.value()),
            "taxes": float(self.taxes_input.value()),
            "source_type": "strategy" if self.strategy_combo.currentData() else "",
            "source_id": self.strategy_combo.currentData(),
            "notes": self.notes_input.toPlainText().strip()
        }


class AddJournalDialog(QDialog):
    """新增交易日誌對話框"""

    def __init__(self, default_stock_code: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增交易日誌")
        self.setMinimumWidth(400)
        self._setup_ui(default_stock_code)

    def _setup_ui(self, default_stock_code: str):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()

        # 標題
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("例如：TSMC 買入理由")
        form_layout.addRow("日記標題 *:", self.title_input)

        # 關聯股票
        self.stock_input = QLineEdit(default_stock_code)
        self.stock_input.setPlaceholderText("選填，例如：2330")
        form_layout.addRow("關聯證券代號:", self.stock_input)

        # 內容
        self.body_input = QTextEdit()
        self.body_input.setPlaceholderText("在此輸入您的交易心得、覆盤筆記或持倉檢查理由...")
        self.body_input.setMinimumHeight(150)
        form_layout.addRow("日記內容 *:", self.body_input)

        layout.addLayout(form_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        localize_button_box(buttons)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_and_accept(self):
        if not self.title_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入日記標題")
            return
        if not self.body_input.toPlainText().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入日記內容")
            return
        self.accept()

    def get_journal_data(self) -> Dict[str, Any]:
        return {
            "title": self.title_input.text().strip(),
            "stock_code": self.stock_input.text().strip(),
            "body": self.body_input.toPlainText().strip()
        }


_TRADE_HISTORY_COLUMNS = [
    "交易日期",
    "證券代號",
    "證券名稱",
    "買賣",
    "交易股數",
    "單價",
    "手續費",
    "稅金",
    "策略來源",
    "備註",
    "_trade_id",
]


def _load_trade_history_frame(
    portfolio_service: PortfolioService,
    stock_code: str,
    cancel_callback=None,
) -> pd.DataFrame:
    """在背景讀取及投影交易歷史；不建立 Qt model 或操作 widget。"""

    if callable(cancel_callback) and cancel_callback():
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)

    trades = portfolio_service.list_trades()
    if callable(cancel_callback) and cancel_callback():
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)
    if stock_code:
        trades = [trade for trade in trades if trade.stock_code == stock_code]
    if not trades:
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)

    rows = [
        {
            "交易日期": trade.trade_date,
            "證券代號": trade.stock_code,
            "證券名稱": trade.stock_name,
            "買賣": "買入" if trade.side.lower() == "buy" else "賣出",
            "交易股數": trade.quantity,
            "單價": trade.price,
            "手續費": trade.fees,
            "稅金": trade.taxes,
            "策略來源": trade.source_id or "手動",
            "備註": trade.notes,
            "_trade_id": trade.trade_id,
        }
        for trade in trades
    ]
    return pd.DataFrame(rows, columns=_TRADE_HISTORY_COLUMNS)


def _read_paper_nav_series(
    state_db_path: str | Path | None,
    portfolio_id: str | None = None,
    latest_date: str | None = None,
) -> list[tuple[str, Decimal]]:
    """只讀既有 Paper snapshot DB 的 decision_date 與 total_value 序列；不存在或缺表時回傳空串列。"""
    if not state_db_path or not portfolio_id or not latest_date:
        return []
    path = Path(state_db_path)
    if not path.is_file():
        return []
    try:
        conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        configure_read_only_connection(conn)
        table_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='paper_portfolio_snapshots'"
        ).fetchone()
        if table_row is None:
            return []
        rows = conn.execute(
            "SELECT decision_date, total_value FROM paper_portfolio_snapshots "
            "WHERE portfolio_id = ? AND decision_date <= ? ORDER BY decision_date ASC, snapshot_id ASC",
            (portfolio_id, latest_date),
        ).fetchall()
        out: dict[str, Decimal] = {}
        for d_raw, v_raw in rows:
            if str(d_raw) in out:
                return []
            try:
                val = Decimal(str(v_raw))
            except (InvalidOperation, ValueError):
                continue
            if val.is_finite():
                out[str(d_raw)[:10]] = val
        return sorted(out.items(), key=lambda item: item[0])
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _read_benchmark_nav_series(
    benchmark_db_path: str | Path | None,
    benchmark_id: str | None = None,
    latest_date: str | None = None,
) -> list[tuple[str, Decimal]]:
    """只讀既有 Equal Weight benchmark DB 的 decision_date 與 total_value 序列；不建立檔案。"""
    if not benchmark_db_path or not benchmark_id or not latest_date:
        return []
    path = Path(benchmark_db_path)
    if not path.is_file():
        return []
    try:
        conn = sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        configure_read_only_connection(conn)
        table_row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='paper_equal_weight_benchmark'"
        ).fetchone()
        if table_row is None:
            return []
        rows = conn.execute(
            "SELECT decision_date, total_value FROM paper_equal_weight_benchmark "
            "WHERE benchmark_id = ? AND decision_date <= ? ORDER BY decision_date ASC",
            (benchmark_id, latest_date),
        ).fetchall()
        out: dict[str, Decimal] = {}
        for d_raw, v_raw in rows:
            try:
                val = Decimal(str(v_raw))
            except (InvalidOperation, ValueError):
                continue
            if val.is_finite():
                out[str(d_raw)[:10]] = val
        return sorted(out.items(), key=lambda item: item[0])
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _read_baseline_target_weights_bp(
    baseline_path: str | Path | None,
    *,
    state_db_path: str | Path | None = None,
    portfolio_id: str | None = None,
    snapshot_id: str | None = None,
    snapshot_date: str | None = None,
) -> dict[str, int] | None:
    """只讀 baseline JSON 的 allocations 目標權重(bp)；無法核對或無設定時回傳 None。"""
    if not baseline_path or not state_db_path or not portfolio_id or not snapshot_id or not snapshot_date:
        return None
    path = Path(baseline_path)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    source_id = payload.get("source_result_id")
    baseline_date = payload.get("decision_date")
    if not isinstance(source_id, str) or not source_id or not isinstance(baseline_date, str):
        return None
    try:
        if date.fromisoformat(baseline_date).isoformat() != baseline_date or baseline_date > snapshot_date:
            return None
        db_path = Path(state_db_path)
        if not db_path.is_file():
            return None
        with closing(sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)) as conn:
            configure_read_only_connection(conn)
            row = conn.execute(
                "SELECT source_result_id, decision_date FROM paper_portfolio_snapshots "
                "WHERE portfolio_id = ? AND snapshot_id = ?",
                (portfolio_id, snapshot_id),
            ).fetchone()
        if row is None or row[0] != source_id or row[1] != snapshot_date:
            return None
    except (ValueError, sqlite3.Error, OSError):
        return None
    allocations = payload.get("allocations")
    if not isinstance(allocations, list) or not allocations:
        return None
    weights: dict[str, int] = {}
    for row in allocations:
        if not isinstance(row, dict):
            continue
        code = str(row.get("stock_code") or "").strip()
        raw_bp = row.get("target_weight_bp", row.get("weight_bp"))
        if not code or code in weights or isinstance(raw_bp, bool) or not isinstance(raw_bp, int) or not 0 <= raw_bp <= 10000:
            return None
        weights[code] = raw_bp
    return weights or None


@dataclass(frozen=True)
class _PaperOverviewRead:
    readiness: PaperPortfolioReadinessDTO
    paper_nav: list[tuple[str, Decimal]]
    benchmark_nav: list[tuple[str, Decimal]]
    target_weights_bp: dict[str, int] | None


def _read_paper_overview(service: PaperPortfolioReadinessService) -> _PaperOverviewRead:
    readiness = service.inspect()
    portfolio_id = getattr(service, "portfolio_id", None)
    if portfolio_id == "未知":
        portfolio_id = None
    return _PaperOverviewRead(
        readiness=readiness,
        paper_nav=_read_paper_nav_series(
            readiness.state_db_path, portfolio_id, readiness.latest_snapshot_date,
        ),
        benchmark_nav=_read_benchmark_nav_series(
            readiness.benchmark_db_path, readiness.benchmark_id, readiness.latest_snapshot_date,
        ),
        target_weights_bp=_read_baseline_target_weights_bp(
            readiness.baseline_path,
            state_db_path=readiness.state_db_path,
            portfolio_id=portfolio_id,
            snapshot_id=readiness.latest_snapshot_id,
            snapshot_date=readiness.latest_snapshot_date,
        ),
    )


class _PaperNavComparisonWidget(QFrame):
    """以真實既有 Paper snapshot 與 Equal Weight benchmark 繪製相對報酬對照圖。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("paperNavComparisonWidget")
        self.setMinimumHeight(138)
        self.setMaximumHeight(180)
        self.setStyleSheet(
            f"QFrame#paperNavComparisonWidget {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        self._paper_pct: list[tuple[str, Decimal]] = []
        self._bench_pct: list[tuple[str, Decimal]] = []
        self._empty_reason = "尚未讀取 Paper snapshot 與 Equal Weight 基準序列；缺件不推算、不補零。"

    def set_series(
        self,
        paper_series: list[tuple[str, Decimal]],
        bench_series: list[tuple[str, Decimal]],
        *,
        empty_reason: str = "",
    ) -> None:
        paper_by_date = dict(paper_series)
        bench_by_date = dict(bench_series)
        common_dates = sorted(paper_by_date.keys() & bench_by_date.keys())
        paper_series = [(day, paper_by_date[day]) for day in common_dates]
        bench_series = [(day, bench_by_date[day]) for day in common_dates]
        def _to_pct(raw: list[tuple[str, Decimal]]) -> list[tuple[str, Decimal]]:
            if len(raw) < 2:
                return []
            base = raw[0][1]
            if base <= Decimal("0"):
                return []
            return [
                (d, ((v - base) / base * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                for d, v in raw
            ]

        self._paper_pct = _to_pct(paper_series)
        self._bench_pct = _to_pct(bench_series)
        if not self._paper_pct or not self._bench_pct:
            self._paper_pct = []
            self._bench_pct = []
            self._empty_reason = empty_reason or (
                f"可對齊的共同日期不足或起始值無效（共同 {len(common_dates)} 日）；缺件不推算、不補零。"
            )
        else:
            self._empty_reason = ""
        self.update()

    @property
    def unavailable_reason(self) -> str:
        return self._empty_reason

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(10, 8, -10, -8)

        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        title_font = QFont(painter.font())
        title_font.setPointSize(9)
        title_font.setBold(True)
        painter.setFont(title_font)
        chart_title = "淨值變化（同起點 %，未調整資金流）"
        painter.drawText(rect.x(), rect.y() + 12, chart_title)

        if not self._paper_pct and not self._bench_pct:
            body_font = QFont(painter.font())
            body_font.setPointSize(9)
            body_font.setBold(False)
            painter.setFont(body_font)
            painter.setPen(QColor(MIDNIGHT_ANALYST.text_secondary))
            painter.drawText(
                QRectF(rect.x(), rect.y() + 24, rect.width(), max(32, rect.height() - 28)),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap,
                self._empty_reason,
            )
            return

        # 統一對齊日期軸，只在繪圖邊界轉為 float。
        all_dates = sorted({d for d, _ in self._paper_pct} | {d for d, _ in self._bench_pct})
        if len(all_dates) < 2:
            return
        date_to_idx = {d: i for i, d in enumerate(all_dates)}
        all_vals = [float(v) for _, v in self._paper_pct] + [float(v) for _, v in self._bench_pct] + [0.0]
        v_min = min(all_vals)
        v_max = max(all_vals)
        if abs(v_max - v_min) < 1e-6:
            v_min -= 1.0
            v_max += 1.0

        legend_text = f"Paper {self._paper_pct[-1][1]:+}% ｜ 等權 {self._bench_pct[-1][1]:+}%"
        split_legend = (
            painter.fontMetrics().horizontalAdvance(chart_title + legend_text) + 18 > rect.width()
        )
        title_space = 42 if split_legend else 26
        plot = QRectF(
            rect.x() + 46, rect.y() + title_space,
            max(40.0, rect.width() - 56), max(40.0, rect.height() - title_space - 22),
        )

        def _xy(date_str: str, val_dec: Decimal) -> tuple[float, float]:
            idx = date_to_idx[date_str]
            x = plot.left() + (idx / max(1, len(all_dates) - 1)) * plot.width()
            ratio = (float(val_dec) - v_min) / (v_max - v_min)
            y = plot.bottom() - ratio * plot.height()
            return x, y

        # 0% 基準虛線
        zero_ratio = (0.0 - v_min) / (v_max - v_min)
        zero_y = plot.bottom() - zero_ratio * plot.height()
        painter.setPen(QPen(QColor(MIDNIGHT_ANALYST.border), 1, Qt.PenStyle.DashLine))
        painter.drawLine(int(plot.left()), int(zero_y), int(plot.right()), int(zero_y))

        # 軸刻度與起訖日期
        small_font = QFont(painter.font())
        small_font.setPointSize(8)
        small_font.setBold(False)
        painter.setFont(small_font)
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_muted))
        painter.drawText(rect.x(), int(plot.top() + 8), f"{v_max:+.1f}%")
        painter.drawText(rect.x(), int(plot.bottom()), f"{v_min:+.1f}%")
        painter.drawText(int(plot.left()), int(rect.bottom() - 2), all_dates[0])
        painter.drawText(int(max(plot.left() + 80, plot.right() - 72)), int(rect.bottom() - 2), all_dates[-1])

        def _draw_series(
            series: list[tuple[str, Decimal]], color_hex: str, style: Qt.PenStyle,
        ) -> None:
            if len(series) < 2:
                return
            path = QPainterPath()
            for idx, (d_str, val_dec) in enumerate(series):
                px, py = _xy(d_str, val_dec)
                if idx == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            painter.setPen(QPen(QColor(color_hex), 2.0, style))
            painter.drawPath(path)

        _draw_series(self._bench_pct, "#F59E0B", Qt.PenStyle.DashLine)
        _draw_series(self._paper_pct, "#38BDF8", Qt.PenStyle.SolidLine)

        # 右上角實數圖例
        painter.setPen(QColor(MIDNIGHT_ANALYST.text_primary))
        painter.drawText(
            QRectF(rect.x(), rect.y() + (16 if split_legend else 0), rect.width(), 18),
            (Qt.AlignLeft if split_legend else Qt.AlignRight) | Qt.AlignVCenter,
            legend_text,
        )


@dataclass(eq=False)
class _PortfolioSectionRead:
    read: Callable[[], object]
    render: Callable[[Any], None]
    show_error: Callable[[str], None]


class _StressHistorySummaryLabel(QLabel):
    """在捲動容器內保留摘要換行後所需的高度。"""

    def setText(self, text: str) -> None:  # noqa: N802 - Qt override
        super().setText(text)
        self._sync_height()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._sync_height()

    def _sync_height(self) -> None:
        if self.width() > 0:
            height = self.heightForWidth(self.width())
            if height >= 0 and height != self.minimumHeight():
                self.setMinimumHeight(height)


class PortfolioView(QWidget):
    """持倉管理與交易日誌主 UI 視圖"""

    _V2_SECTION_TAB_KEYS = {
        "positions": ("holdings", "transactions", "stress", "declared", "monitor", "chip"),
        "paper": ("paper", "paper_health", "allocation", "audit"),
        "journal": ("journal", "lifecycle"),
    }

    # 信號：當持倉數據或交易更新時發出
    portfolioUpdated = Signal()
    stockResearchRequested = Signal(object)
    brokerResearchRequested = Signal(str, str)
    timelineResearchRequested = Signal(str)
    v2SectionChanged = Signal(str)

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        """允許持倉頁在主視窗 viewport 內縮放，表格承接額外內容。"""

        # 持倉／交易表本身可垂直捲動；若將右側 tabs 的 child minimum
        # height 傳給 QMainWindow，工作區切換會把主視窗撐到超出 requested
        # viewport，破壞窄版研究流程的可讀性驗證。
        return QSize(0, 0)

    def __init__(
        self,
        portfolio_service: PortfolioService,
        journal_service: JournalService,
        recommendation_service: Optional[RecommendationService] = None,
        broker_flow_service: Optional[BrokerFlowService] = None,
        condition_monitor: Optional[PortfolioConditionMonitor] = None,
        parent=None,
        *,
        async_refresh: bool = False,
        product_navigation: bool = False,
        presentation_service: DecisionPresentationService | None = None,
        position_health_read_service: PositionHealthTransitionReadService | None = None,
        position_health_exact_scope_factory: Any | None = None,
        saved_health_selection_store: Any | None = None,
        user_declared_research_service: UserDeclaredHoldingResearchService | None = None,
        user_declared_store: UserDeclaredHoldingResearchStore | None = None,
        user_declared_portfolio_id: str = "default",
        paper_readiness_service: PaperPortfolioReadinessService | None = None,
        paper_weekly_evidence_service: PaperPortfolioWeeklyEvidenceService | None = None,
        user_declared_market_source: Any | None = None,
        user_declared_condition_source: Any | None = None,
        portfolio_research_workspace: PortfolioResearchScenarioWorkspace | None = None,
        portfolio_research_disabled_reason: str = "",
    ):
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.portfolio_service = portfolio_service
        self.portfolio_research_workspace = portfolio_research_workspace
        self.portfolio_research_disabled_reason = portfolio_research_disabled_reason
        if (
            getattr(portfolio_service.config, "personal_store_mode", None) is not None
            or getattr(portfolio_service.config, "personal_store_root", None) is not None
        ):
            if (
                user_declared_research_service is None and user_declared_store is None
            ) or paper_readiness_service is None or paper_weekly_evidence_service is None:
                raise ValueError("已配置私人 store 模式，聲明與 Paper 服務必須由中央注入；不回退 legacy")
        if user_declared_research_service is not None and user_declared_store is not None:
            raise ValueError("聲明持倉 service／store 只能注入其中一項")
        if not isinstance(user_declared_portfolio_id, str) or not user_declared_portfolio_id.strip():
            raise ValueError("聲明持倉 portfolio identity 不可空白")
        if (paper_readiness_service is None) != (paper_weekly_evidence_service is None):
            raise ValueError("Paper readiness／weekly 必須成對注入，不借 legacy 服務")
        if paper_readiness_service is not None and paper_weekly_evidence_service is not None:
            for field_name in (
                "portfolio_id", "benchmark_id", "state_db_path", "benchmark_db_path", "cost_ledger_db_path",
            ):
                if getattr(paper_readiness_service, field_name) != getattr(paper_weekly_evidence_service, field_name):
                    raise ValueError(f"Paper 注入服務 identity／path 不一致：{field_name}")
        self.user_declared_portfolio_id = user_declared_portfolio_id
        self.journal_service = journal_service
        self.recommendation_service = recommendation_service
        self.condition_monitor = condition_monitor or PortfolioConditionMonitor()
        self.presentation_service = presentation_service or DecisionPresentationService()
        self.position_health_exact_scope_factory = position_health_exact_scope_factory
        self.saved_health_selection_store = saved_health_selection_store
        if (position_health_exact_scope_factory is None) != (saved_health_selection_store is None):
            raise ValueError("已保存 Health exact scope／selection store 必須成對注入")
        self.position_health_saved_panel: PositionHealthSavedPanel | None = None
        self.position_health_read_service = (
            position_health_read_service
            or PositionHealthTransitionReadService(
                Path(self.portfolio_service.config.output_root)
                / "position_health_transition"
            )
        )
        if user_declared_research_service is not None:
            self.user_declared_research_service = user_declared_research_service
        elif user_declared_store is not None:
            self.user_declared_research_service = UserDeclaredHoldingResearchService(user_declared_store)
        else:
            self.user_declared_research_service = UserDeclaredHoldingResearchService.under_output_root(
                self.portfolio_service.config.output_root
            )
        self.user_declared_market_source = user_declared_market_source
        self.user_declared_condition_source = user_declared_condition_source
        self.strategy_version_service = StrategyVersionService(self.portfolio_service.config)
        self.portfolio_feedback_service = PortfolioFeedbackService()
        self.stress_lab_service = PortfolioStressLabService()
        self.stress_history_db_path = (
            self.portfolio_service.config.output_root
            / "portfolio"
            / DEFAULT_STRESS_HISTORY_FILENAME
        )
        self.stress_history_read_service = PortfolioStressHistoryReadService(
            self.stress_history_db_path,
        )
        self.paper_readiness_service = paper_readiness_service if paper_readiness_service is not None else PaperPortfolioReadinessService(
            output_root=self.portfolio_service.config.output_root,
            config=self.portfolio_service.config,
        )
        self.paper_weekly_evidence_service = paper_weekly_evidence_service if paper_weekly_evidence_service is not None else PaperPortfolioWeeklyEvidenceService(
            output_root=self.portfolio_service.config.output_root,
            benchmark_db_path=self.paper_readiness_service.benchmark_db_path,
            cost_ledger_db_path=self.paper_readiness_service.cost_ledger_db_path,
        )
        self.paper_benchmark_builder = PaperEqualWeightBenchmarkBuilder(
            portfolio_id=self.paper_readiness_service.portfolio_id,
            benchmark_id=self.paper_readiness_service.benchmark_id,
            route=getattr(self.paper_readiness_service, "route", None),
            personal_paths=getattr(self.paper_readiness_service, "personal_paths", None),
        )
        self.paper_trade_import_service = PaperTradeImportService()
        self.trade_import_service = TradeImportService()
        self.chip_service = PortfolioChipService(
            self.portfolio_service.config,
            broker_flow_service,
        )

        self.positions_model: Optional[PandasTableModel] = None
        self.trades_model: Optional[PandasTableModel] = None
        self.position_health_model = PositionHealthTableModel()
        # Summary 與明細表必須來自同一個 service DTO，避免一次 refresh 中
        # 分別讀取而顯示不同版本的持倉狀態。
        self._last_portfolio_dto: PortfolioDTO | None = None
        self._position_presentations: dict[str, Any] = {}
        self._position_current_snapshots: dict[
            str, tuple[str, PortfolioCurrentSnapshot | None]
        ] = {}
        self._position_health_read_model: PositionHealthReadModel | None = None
        self._position_health_by_id: dict[str, PositionHealthPresentationDTO] = {}
        self.selected_stock_code: str = ""
        self._trade_history_filter_override: str | None = None
        self.selected_trade_id: str = ""
        # PortfolioService 讀取可能同時掃描 JSONL、SQLite 與價格來源；主
        # 視窗採用既有 TaskWorker，且只把同一份 PortfolioDTO 交給摘要／表格。
        # 舊的同步呼叫端仍可明確使用預設模式，避免改變既有測試與嵌入頁面契約。
        self.async_refresh = bool(async_refresh)
        self._refresh_generation = 0
        self._worker_generation = 0
        self._refresh_worker: TaskWorker | None = None
        self._refresh_pending = False
        self._visible_secondary_tab: str | None = None
        self._section_reads: dict[str, _PortfolioSectionRead] = {}
        self._section_workers: dict[TaskWorker, tuple[str, _PortfolioSectionRead]] = {}
        self._applied_portfolio_generation: int | None = None
        self._position_health_generation: int | None = None
        self._applying_position_health_focus = False
        self._trade_history_generation = 0
        self._trade_history_worker: TaskWorker | None = None
        self._retired_trade_history_workers: list[TaskWorker] = []
        self._trade_history_worker_context: dict[TaskWorker, tuple[int, str]] = {}
        self._trade_history_applied_filter: str | None = None
        self._pending_position_health_focus: _PendingPositionHealthFocus | None = None
        self._closing = False
        self._portfolio_narrow = False
        self._portfolio_action_narrow: bool | None = None
        self._advanced_details_visible = False
        self._product_navigation = product_navigation
        self._v2_section_enabled = False
        self._v2_workspace_mounted = False
        self._show_narrow_holding_detail = False
        self._holding_list_scroll_value = 0
        self._v2_section_transition = False
        self._defer_show_sync_until_refresh = False
        self._current_v2_section: str | None = None
        self._last_v2_tab_by_section: dict[str, str] = {}

        self._setup_ui()
        self.refresh_all()

    def _setup_ui(self):
        # 全頁共用單一垂直捲動區，避免窄視窗／放大字體時頁首摘要、警示或
        # 進階明細被主視窗 viewport 裁掉。保留 portfolio_advanced_scroll 公開
        # 屬性供既有嵌入端與測試操作；它現在承接整頁，避免巢狀雙捲動。
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)
        self.portfolio_advanced_scroll = create_scroll_area(
            QWidget(), object_name="portfolioAdvancedScroll"
        )
        self.portfolio_advanced_scroll.setAccessibleName("持倉與覆盤頁面可捲動區域")
        self.portfolio_advanced_scroll.setAccessibleDescription(
            "垂直捲動持倉摘要、警示、交易歷史、日誌、模擬持倉、壓力測試與研究分頁；"
            "表格可另行垂直或水平捲動。"
        )
        page_content = self.portfolio_advanced_scroll.widget()
        assert page_content is not None
        page_content.setObjectName("portfolioPageContent")
        page_content.setMinimumWidth(0)
        page_content.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        outer_layout.addWidget(self.portfolio_advanced_scroll, 1)

        # 頁首摘要、持倉狀態與明細置於同一個可捲動正文，確保所有資訊可達。
        main_layout = QVBoxLayout(page_content)
        self._portfolio_page_layout = main_layout
        main_layout.setSpacing(10)
        main_layout.setContentsMargins(12, 12, 12, 12)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        # 標題列（標題 + 分帳選擇 + 口徑徽章 + InfoButton）
        title_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self.portfolio_title_layout = title_layout
        title = QLabel("持倉與覆盤管理")
        self._portfolio_title = title
        title.setProperty("role", "page-title")
        title_font = QFont()
        title_font.setPointSize(19)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; padding-bottom: 4px; "
            f"border-bottom: 2px solid {MIDNIGHT_ANALYST.accent};"
        )
        title_layout.addWidget(title)
        title_layout.addSpacing(12)
        self._portfolio_account_label = QLabel("分帳：")
        title_layout.addWidget(self._portfolio_account_label)
        self.portfolio_account_selector = QComboBox()
        self.portfolio_account_selector.setAccessibleName("持倉分帳選擇")
        self.portfolio_account_selector.addItem("真實／手動登錄帳（未核券商成交）", "manual")
        self.portfolio_account_selector.addItem("使用者聲明研究帳", "user_declared")
        self.portfolio_account_selector.addItem("Paper 模擬帳", "paper")
        title_layout.addWidget(self.portfolio_account_selector)
        self.account_basis_pill = QLabel("口徑：毛額未扣費稅｜未知不填 0")
        self.account_basis_pill.setObjectName("portfolioAccountBasisPill")
        self.account_basis_pill.setStyleSheet(
            f"font-size: 11px; padding: 2px 8px; border-radius: 4px;"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        title_layout.addWidget(self.account_basis_pill)
        title_layout.addStretch()
        self._portfolio_monitor_menu_button = QToolButton()
        self._portfolio_monitor_menu_button.setText("持倉監控")
        self._portfolio_monitor_menu_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        monitor_menu = QMenu(self._portfolio_monitor_menu_button)
        for key, label in (("monitor", "策略與價格監控"), ("chip", "籌碼監控")):
            action = monitor_menu.addAction(label)
            action.triggered.connect(
                lambda _checked=False, tab=key: self._set_portfolio_detail_tab(tab)
            )
        self._portfolio_monitor_menu_button.setMenu(monitor_menu)
        self._portfolio_monitor_menu_button.hide()
        title_layout.addWidget(self._portfolio_monitor_menu_button)
        info_btn = InfoButton("portfolio", self)
        self._portfolio_info_button = info_btn
        title_layout.addWidget(info_btn)
        main_layout.addLayout(title_layout)

        self.portfolio_account_context_label = QLabel("三帳獨立；不合併總值，手動登錄不代表券商成交已核驗。")
        self.portfolio_account_context_label.setWordWrap(True)
        self.portfolio_account_context_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.portfolio_account_context_label.setVisible(False)
        main_layout.addWidget(self.portfolio_account_context_label)
        self.portfolio_v2_identity_banner = QLabel()
        self.portfolio_v2_identity_banner.setObjectName("portfolioV2IdentityBanner")
        self.portfolio_v2_identity_banner.setWordWrap(True)
        self.portfolio_v2_identity_banner.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.portfolio_v2_identity_banner.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            "border-radius: 5px; padding: 7px 10px; font-weight: 600;"
        )
        self.portfolio_v2_identity_banner.hide()
        main_layout.addWidget(self.portfolio_v2_identity_banner)
        self.portfolio_account_selector.currentIndexChanged.connect(self._select_portfolio_account)

        self.portfolio_focus_summary = V5ResearchSummary("手動登錄帳持倉重點")
        self.portfolio_focus_summary.setAccessibleName("持倉日常摘要")
        self.portfolio_focus_summary.setToolTip(
            "先看持倉狀態、已知原因或缺件與下一步；交易歷史、日誌、Paper、Stress 等由進階入口開啟。"
        )
        focus_details_toggle = QToolButton(self.portfolio_focus_summary)
        focus_details_toggle.setObjectName("portfolioFocusDetailsToggle")
        focus_details_toggle.setText("展開五問明細")
        focus_details_toggle.setCheckable(True)
        focus_details_toggle.setChecked(False)
        self._portfolio_focus_detail_labels = (
            self.portfolio_focus_summary.evidence_label,
            self.portfolio_focus_summary.change_label,
            self.portfolio_focus_summary.risk_label,
            self.portfolio_focus_summary.sufficiency_label,
            self.portfolio_focus_summary.reasons_label,
        )
        for lbl in self._portfolio_focus_detail_labels:
            lbl.setVisible(False)

        def _toggle_focus_details(checked: bool) -> None:
            for lbl in self._portfolio_focus_detail_labels:
                lbl.setVisible(checked)
            self.portfolio_account_context_label.setVisible(checked)
            focus_details_toggle.setText("收合五問明細" if checked else "展開五問明細")

        focus_details_toggle.toggled.connect(_toggle_focus_details)
        self.portfolio_focus_summary.layout().addWidget(focus_details_toggle)
        main_layout.addWidget(self.portfolio_focus_summary)

        self.portfolio_compact_context_label = QLabel()
        self.portfolio_compact_context_label.setObjectName("portfolioCompactContext")
        self.portfolio_compact_context_label.setWordWrap(True)
        self.portfolio_compact_context_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self.portfolio_compact_context_label.setAccessibleName("持倉進階工作區脈絡摘要")
        self.portfolio_compact_context_label.setAccessibleDescription(
            "展開進階正文時保留手動登錄持倉、模擬持倉評估資料與選取脈絡；完整來源原因在下方詳情。"
        )
        self.portfolio_compact_context_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 7px 10px;"
        )
        self.portfolio_compact_context_label.setVisible(False)
        main_layout.addWidget(self.portfolio_compact_context_label)

        # ========== 1. 頂部狀態看板 (Summary Dashboard) ==========
        dashboard_layout = QGridLayout()
        dashboard_layout.setHorizontalSpacing(10)
        dashboard_layout.setVerticalSpacing(8)
        self.portfolio_dashboard_layout = dashboard_layout

        self.card_net_val = GradientCard(
            "持倉市值（未含現金）", "—",
            f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {MIDNIGHT_ANALYST.surface_2}, stop:1 {MIDNIGHT_ANALYST.surface_1})"
        )
        self.card_invested = GradientCard(
            "投入金額（毛額，未扣費稅）", "未知（尚未讀取）",
            f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {MIDNIGHT_ANALYST.surface_2}, stop:1 {MIDNIGHT_ANALYST.surface_1})"
        )
        self.card_pnl = GradientCard(
            "已實現損益（毛額，未扣費稅）", "未知（尚未讀取）",
            f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {MIDNIGHT_ANALYST.surface_2}, stop:1 {MIDNIGHT_ANALYST.surface_1})"
        )
        self.card_positions = GradientCard(
            "活躍持倉部位", "尚未讀取",
            f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {MIDNIGHT_ANALYST.surface_2}, stop:1 {MIDNIGHT_ANALYST.surface_1})"
        )

        self._portfolio_metric_cards = (
            self.card_net_val,
            self.card_invested,
            self.card_pnl,
            self.card_positions,
        )
        main_layout.addLayout(dashboard_layout)

        self.active_positions_summary_label = QLabel("活躍持倉：0 檔")
        self.active_positions_summary_label.setWordWrap(True)
        self.active_positions_summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 7px 10px;"
        )
        main_layout.addWidget(self.active_positions_summary_label)

        self.floating_pnl_distribution_group = QGroupBox(
            "未實現損益家數（毛額，未扣費稅）"
        )
        self.floating_pnl_distribution_group.setObjectName(
            "portfolioFloatingPnlDistribution"
        )
        self.floating_pnl_distribution_group.setAccessibleName(
            "手動持倉未實現損益家數分布"
        )
        self.floating_pnl_distribution_group.setAccessibleDescription(
            "統計同一份 PortfolioDTO 中 is_holding 持倉的未實現毛損益。"
            "各持倉等權計數，不代表資金權重、投資報酬或風險。"
        )
        self.floating_pnl_distribution_group.setToolTip(
            "只以原 PositionDTO 損益分類；現價、日期或 freshness 不合格時列未知。"
            "不加總金額、不代表資金權重、投資報酬或風險。"
        )
        floating_distribution_layout = QGridLayout(
            self.floating_pnl_distribution_group
        )
        floating_distribution_layout.setContentsMargins(8, 3, 8, 5)
        floating_distribution_layout.setHorizontalSpacing(8)
        floating_distribution_layout.setVerticalSpacing(2)
        self.floating_pnl_distribution_status = QLabel(
            "等權家數；非資金權重、投資報酬或風險。尚未讀取。"
        )
        self.floating_pnl_distribution_status.setObjectName(
            "portfolioFloatingPnlDistributionStatus"
        )
        self.floating_pnl_distribution_status.setWordWrap(True)
        floating_distribution_layout.addWidget(
            self.floating_pnl_distribution_status, 0, 0, 1, 12
        )
        self.floating_pnl_distribution_counts: dict[str, QLabel] = {}
        self.floating_pnl_distribution_bars: dict[str, QProgressBar] = {}
        distribution_states = (
            ("positive", "正", MIDNIGHT_ANALYST.market_up),
            ("negative", "負", MIDNIGHT_ANALYST.market_down),
            ("zero", "零", MIDNIGHT_ANALYST.market_flat),
            ("unknown", "未知", MIDNIGHT_ANALYST.text_muted),
        )
        for index, (state, label_text, color) in enumerate(distribution_states):
            pill = QFrame(self.floating_pnl_distribution_group)
            pill.setStyleSheet(
                f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            pill_layout = QHBoxLayout(pill)
            pill_layout.setContentsMargins(8, 4, 8, 4)
            pill_layout.setSpacing(6)
            state_label = QLabel(f"{label_text}：", pill)
            state_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; border: none; font-weight: 600;"
            )
            state_label.setAccessibleName(f"未實現損益{label_text}值持倉家數類別")
            count_label = QLabel("—", pill)
            count_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            count_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; border: none; font-weight: 700; font-family: Consolas;"
            )
            count_label.setAccessibleName(f"未實現損益{label_text}值持倉家數")
            bar = QProgressBar(pill)
            bar.setObjectName(f"portfolioFloatingPnlDistributionBar_{state}")
            bar.setTextVisible(False)
            bar.setFixedHeight(10)
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setVisible(False)
            bar.setAccessibleName(f"未實現損益{label_text}值持倉家數比例")
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; "
                "border-radius: 3px; }"
                f"QProgressBar::chunk {{ background-color: {color}; "
                "border-radius: 2px; }"
            )
            pill_layout.addWidget(state_label)
            pill_layout.addWidget(bar, 1)
            pill_layout.addWidget(count_label)
            floating_distribution_layout.addWidget(pill, 1, index * 3, 1, 3)
            floating_distribution_layout.setColumnStretch(index * 3, 1)
            self.floating_pnl_distribution_counts[state] = count_label
            self.floating_pnl_distribution_bars[state] = bar
        main_layout.addWidget(self.floating_pnl_distribution_group)

        self.portfolio_refresh_status_label = QLabel("持倉資料尚未載入")
        self.portfolio_refresh_status_label.setWordWrap(True)
        self.portfolio_refresh_status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; padding: 2px 4px;"
        )
        evidence_scope_text = (
            "研究建議／待成交佇列／已記錄成交分開判讀；各層只採用既有 DTO／帳本狀態，"
            "沒有數值就顯示未知，不自動下單、不擅自套用配置。"
        )
        self.portfolio_refresh_status_label.setToolTip(evidence_scope_text)
        self.portfolio_refresh_status_label.setAccessibleDescription(evidence_scope_text)
        main_layout.addWidget(self.portfolio_refresh_status_label)

        self.toggle_advanced_portfolio_btn = QPushButton(
            "顯示進階：交易歷史／日誌／模擬持倉／壓力測試"
        )
        self.toggle_advanced_portfolio_btn.setProperty("variant", "secondary")
        self.toggle_advanced_portfolio_btn.setCheckable(True)
        self.toggle_advanced_portfolio_btn.setAccessibleName("顯示持倉進階工作區")
        self.toggle_advanced_portfolio_btn.setToolTip(
            "展開完整交易歷史、覆盤日誌、模擬持倉、壓力測試與研究內容。"
        )
        self.toggle_advanced_portfolio_btn.toggled.connect(
            self._toggle_advanced_portfolio
        )
        main_layout.addWidget(self.toggle_advanced_portfolio_btn)

        paper_health_group = QGroupBox(
            "Paper 持倉健康／退出候選（獨立 Paper identity，唯讀）"
        )
        paper_health_layout = QVBoxLayout(paper_health_group)
        paper_health_layout.setContentsMargins(8, 6, 8, 6)
        paper_health_layout.setSpacing(4)
        self.position_health_summary_label = QLabel(
            "Paper Position Health：未知；尚未有 source-backed read model。"
        )
        self.position_health_summary_label.setWordWrap(True)
        self.position_health_summary_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.position_health_summary_label.setAccessibleName(
            "Paper 持倉健康摘要"
        )
        paper_health_layout.addWidget(self.position_health_summary_label)

        self.position_health_distribution_group = QGroupBox(
            "Paper 評估提案狀態分布（僅研究；非交易動作）"
        )
        self.position_health_distribution_group.setObjectName(
            "paperPositionHealthStateDistribution"
        )
        distribution_layout = QGridLayout(self.position_health_distribution_group)
        distribution_layout.setContentsMargins(5, 2, 5, 3)
        distribution_layout.setHorizontalSpacing(6)
        distribution_layout.setVerticalSpacing(2)
        self.position_health_distribution_status = QLabel(
            "狀態分布未知；尚未載入可核對的 Paper 評估列。"
        )
        self.position_health_distribution_status.setObjectName(
            "paperPositionHealthStateDistributionStatus"
        )
        self.position_health_distribution_status.setWordWrap(True)
        self.position_health_distribution_status.setAccessibleName(
            "Paper 評估提案狀態分布說明"
        )
        distribution_layout.addWidget(self.position_health_distribution_status, 0, 0, 1, 9)
        self.position_health_distribution_counts: dict[str, QLabel] = {}
        self.position_health_distribution_bars: dict[str, QProgressBar] = {}
        for index, state in enumerate(_POSITION_HEALTH_DISTRIBUTION_STATE_ORDER):
            row = index // 3 + 1
            column = (index % 3) * 3
            state_label = QLabel(position_health_state_label(state))
            state_label.setAccessibleName(
                f"{position_health_state_label(state)}評估列數狀態"
            )
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(12)
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setVisible(False)
            color = _POSITION_HEALTH_DISTRIBUTION_COLORS[state]
            bar.setStyleSheet(
                f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 3px; }}"
                f"QProgressBar::chunk {{ background-color: {color}; border-radius: 2px; }}"
            )
            count_label = QLabel("—")
            count_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            count_label.setAccessibleName(
                f"{position_health_state_label(state)}評估列數"
            )
            distribution_layout.addWidget(state_label, row, column)
            distribution_layout.addWidget(bar, row, column + 1)
            distribution_layout.addWidget(count_label, row, column + 2)
            self.position_health_distribution_counts[state] = count_label
            self.position_health_distribution_bars[state] = bar
        for column in (1, 4, 7):
            distribution_layout.setColumnStretch(column, 1)
        paper_health_layout.addWidget(self.position_health_distribution_group)

        self.position_health_review_filter = QCheckBox("只看待確認")
        self.position_health_review_filter.hide()
        self.position_health_review_filter.toggled.connect(self._filter_position_health_rows)
        paper_health_layout.addWidget(self.position_health_review_filter)

        self.position_health_table = QTableView()
        self.position_health_table.setModel(self.position_health_model)
        apply_financial_table_style(self.position_health_table)
        position_health_header = self.position_health_table.horizontalHeader()
        position_health_header.setStretchLastSection(False)
        position_health_header.setSectionResizeMode(
            self.position_health_model.column_index("why"), QHeaderView.Stretch
        )
        position_health_header.setSectionResizeMode(
            self.position_health_model.column_index("review_required"),
            QHeaderView.ResizeToContents,
        )
        self.position_health_table.setSelectionBehavior(QTableView.SelectRows)
        self.position_health_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.position_health_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.position_health_table.setAccessibleName("Paper 持倉健康表")
        self.position_health_table.setAccessibleDescription(
            "只顯示 evaluator receipt 的 Paper identity；與人工 Portfolio 持倉分開，"
            "缺資料或 identity 不一致時維持觀察／未知。"
        )
        self.position_health_table.selectionModel().selectionChanged.connect(
            self._sync_position_health_selection
        )
        paper_health_layout.addWidget(self.position_health_table)

        self.position_health_detail_label = QLabel(
            "選取 Paper health 列後顯示 why／why-not 與 source trace。"
        )
        self.position_health_detail_label.setWordWrap(True)
        self.position_health_detail_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.position_health_detail_label.setAccessibleName("Paper 持倉健康詳情")
        self._position_health_selection_hint = self.position_health_detail_label.text()
        paper_health_layout.addWidget(self.position_health_detail_label)
        paper_health_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.paper_health_group = paper_health_group

        # 進階證據區仍以 splitter 排列；日常持倉表會在下方完整建立後，插入四卡摘要之後。
        main_splitter = QSplitter(Qt.Horizontal)
        self.main_splitter = main_splitter
        main_splitter.setObjectName("portfolioMainSplitter")
        main_splitter.setChildrenCollapsible(False)
        main_splitter.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._portfolio_splitter_user_resized = False
        self._portfolio_splitter_initialized = False
        self._portfolio_programmatic_splitter_update = False
        main_splitter.splitterMoved.connect(self._on_portfolio_splitter_moved)

        # 日常持倉列表與操作；寬版清單旁顯示選中個股快覽。
        left_widget = QWidget()
        self.manual_account_panel = left_widget
        # 寬版工作區中的清單保留彈性；不足寬度時由表格水平捲動承接欄位，
        # 不把操作按鈕壓成半個字，也不以固定高度撐大視窗。
        left_widget.setMinimumWidth(0)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setSpacing(8)
        left_layout.setContentsMargins(0, 0, 0, 0)

        left_title = self._positions_list_title = QLabel("當前持倉部位明細")
        left_title_font = QFont("Inter", 11)
        left_title_font.setBold(True)
        left_title.setFont(left_title_font)
        left_layout.addWidget(left_title)

        # 持倉快篩與狀態膠囊工具列（位於 position_focus_label 上方，維持 focus_label < positions_table 順序）
        self.positions_filter_bar = QWidget(left_widget)
        self.positions_filter_bar.setObjectName("portfolioTableFilterRow")
        filter_row_layout = QGridLayout(self.positions_filter_bar)
        self._holdings_filter_layout = filter_row_layout
        filter_row_layout.setContentsMargins(0, 0, 0, 0)
        filter_row_layout.setSpacing(6)
        self.positions_filter_input = QLineEdit(self.positions_filter_bar)
        self.positions_filter_input.setObjectName("portfolioPositionsFilterInput")
        self.positions_filter_input.setPlaceholderText("快篩代號或名稱（例如：2330、台積）")
        self.positions_filter_input.setClearButtonEnabled(True)
        self.positions_filter_input.textChanged.connect(self._apply_positions_filter)
        self._holding_search = QWidget(left_widget)
        search_layout = QVBoxLayout(self._holding_search)
        search_layout.setContentsMargins(0, 0, 0, 0)
        search_layout.setSpacing(6)
        filter_controls = QHBoxLayout()
        filter_controls.setSpacing(6)
        filter_controls.addWidget(self.positions_filter_input, 1)
        search_layout.addLayout(filter_controls)

        self._positions_filter_mode = "all"
        self._positions_filter_group = QButtonGroup(self.positions_filter_bar)
        self._positions_filter_group.setExclusive(True)
        self._positions_filter_buttons: dict[str, QToolButton] = {}
        for filter_index, (fkey, flabel) in enumerate((
            ("all", "全部"),
            ("profit", "帳面獲利"),
            ("loss", "帳面虧損"),
            ("flat", "持平"),
            ("unknown", "未知／缺價"),
        )):
            fbtn = QToolButton(self.positions_filter_bar)
            fbtn.setObjectName(f"portfolioPositionsFilterBtn_{fkey}")
            fbtn.setText(flabel)
            fbtn.setCheckable(True)
            fbtn.setChecked(fkey == "all")
            fbtn.setToolButtonStyle(Qt.ToolButtonTextOnly)
            fbtn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
            checked_color = MIDNIGHT_ANALYST.status_warning if fkey == "unknown" else MIDNIGHT_ANALYST.accent
            checked_bg = "rgba(246, 180, 75, 0.16)" if fkey == "unknown" else MIDNIGHT_ANALYST.table_selected
            fbtn.setStyleSheet(
                f"QToolButton {{ background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 7px; padding: 4px 10px; font-size: 13px; }} "
                f"QToolButton:hover {{ border-color: {checked_color}; color: {MIDNIGHT_ANALYST.text_primary}; }} "
                f"QToolButton:checked {{ background: {checked_bg}; color: {checked_color}; "
                f"border: 1px solid {checked_color}; font-weight: 700; }}"
            )
            fbtn.clicked.connect(
                lambda _checked=False, mode=fkey: self._set_positions_filter_mode(mode)
            )
            self._positions_filter_group.addButton(fbtn)
            self._positions_filter_buttons[fkey] = fbtn
            filter_row_layout.addWidget(fbtn, 0, filter_index)

        self.positions_filter_count_label = QLabel("", self.positions_filter_bar)
        self.positions_filter_count_label.setObjectName("portfolioPositionsFilterCount")
        self.positions_filter_count_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        filter_row_layout.addWidget(self.positions_filter_count_label, 0, 5)
        self._holding_full_columns = QToolButton(self.positions_filter_bar)
        self._holding_full_columns.setText("完整欄位")
        self._holding_full_columns.setCheckable(True)
        self._holding_full_columns.toggled.connect(self._configure_holding_columns)
        self._holding_full_columns.hide()
        filter_controls.addWidget(self._holding_full_columns)
        search_layout.addWidget(self.positions_filter_bar)
        left_layout.addWidget(self._holding_search)

        self.position_focus_label = QLabel(
            "選取一筆持倉後，這裡會先摘要原持倉數值、報價日期與可精確對應的 Health 狀態。"
        )
        self.position_focus_label.setObjectName("portfolioPositionFocusSummary")
        self.position_focus_label.setWordWrap(True)
        self.position_focus_label.setTextFormat(Qt.PlainText)
        self.position_focus_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.position_focus_label.setAccessibleName("選中持倉重點摘要")
        self.position_focus_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            "border-radius: 5px; padding: 7px 10px; font-weight: 600;"
        )
        left_layout.addWidget(self.position_focus_label)

        self.positions_missing_quote_banner = QFrame(left_widget)
        self.positions_missing_quote_banner.setObjectName("portfolioMissingQuoteBanner")
        self.positions_missing_quote_banner.setStyleSheet(
            f"QFrame#portfolioMissingQuoteBanner {{ "
            f"background-color: rgba(246, 180, 75, 0.10); "
            f"border: 1px solid {MIDNIGHT_ANALYST.status_warning}; "
            ""
            f"border-radius: 6px; }}"
        )
        missing_banner_layout = QHBoxLayout(self.positions_missing_quote_banner)
        missing_banner_layout.setContentsMargins(10, 6, 10, 6)
        missing_banner_layout.setSpacing(8)
        self.positions_missing_quote_label = QLabel("", self.positions_missing_quote_banner)
        self.positions_missing_quote_label.setObjectName("portfolioMissingQuoteLabel")
        self.positions_missing_quote_label.setWordWrap(True)
        self.positions_missing_quote_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.status_warning}; font-size: 12px; font-weight: 600; border: none;"
        )
        missing_banner_layout.addWidget(self.positions_missing_quote_label, 1)
        self.positions_missing_quote_btn = QPushButton("只看缺行情 →", self.positions_missing_quote_banner)
        self.positions_missing_quote_btn.setObjectName("portfolioMissingQuoteFilterBtn")
        self.positions_missing_quote_btn.setStyleSheet(
            f"QPushButton {{ background: rgba(246, 180, 75, 0.18); color: {MIDNIGHT_ANALYST.status_warning}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.status_warning}; border-radius: 5px; "
            f"padding: 3px 10px; font-size: 11px; font-weight: 700; }} "
            f"QPushButton:hover {{ background: rgba(246, 180, 75, 0.30); }}"
        )
        self.positions_missing_quote_btn.clicked.connect(self._toggle_missing_quote_filter)
        missing_banner_layout.addWidget(self.positions_missing_quote_btn)
        self.positions_missing_quote_banner.hide()
        left_layout.addWidget(self.positions_missing_quote_banner)

        from ui_qt.widgets.portfolio_visual_strip import PortfolioVisualStrip
        self.portfolio_visual_strip = PortfolioVisualStrip(left_widget)
        left_layout.addWidget(self.portfolio_visual_strip)

        self.positions_table = QTableView()
        apply_financial_table_style(self.positions_table, minimum_visible_rows=2)
        # 首次背景讀取完成前不顯示尚無資料的空表，避免被 splitter 拉成大片空白。
        # 有持倉時由 _load_positions_table 明確顯示；零筆或讀取失敗則保持收起。
        self.positions_table.setVisible(False)
        self.positions_table.setSelectionBehavior(QTableView.SelectRows)
        self.positions_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.positions_table.setSortingEnabled(True)
        self.positions_table.horizontalHeader().setStretchLastSection(True)
        self.positions_table.setMinimumWidth(0)
        self.positions_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.positions_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.positions_table.setFocusPolicy(Qt.StrongFocus)
        self.positions_table.setTabKeyNavigation(True)
        self.positions_table.setAlternatingRowColors(True)
        self.positions_table.setAccessibleName("當前持倉部位表")
        self.positions_table.verticalHeader().setVisible(False)
        from ui_qt.widgets.table_delegates import NumericTableDelegate
        self._portfolio_num_delegate = NumericTableDelegate(parent=self.positions_table)
        self.positions_table.setAccessibleDescription(
            "唯讀持倉表；可用方向鍵選取，查看共用動作適合度、權重差距、風險與失效條件。"
        )
        self.positions_table.verticalHeader().setDefaultSectionSize(28)
        self.positions_table.verticalHeader().setMinimumSectionSize(28)
        self._holding_pnl_delegate = HoldingPnlDelegate(self.positions_table)

        # 監聽持倉選擇事件，用以更新右側明細與日記
        self.positions_table.clicked.connect(self._on_position_selected)
        self.positions_table.doubleClicked.connect(self._open_selected_stock_research)

        # 右鍵選單
        self.positions_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.positions_table.customContextMenuRequested.connect(self._show_position_context_menu)

        left_layout.addWidget(self.positions_table, stretch=1)
        self.positions_empty_card = EmptyStateCard(
            "尚無持倉部位",
            "目前沒有活躍持倉。按「手動記錄交易」登記買賣，或按「重新整理持倉」讀取已保存的紀錄。",
            action_text="重新整理持倉",
            parent=left_widget,
        )
        if self.positions_empty_card.action_button is not None:
            self.positions_empty_card.action_button.clicked.connect(self.refresh_all)
        self.positions_empty_card.hide()
        left_layout.addWidget(self.positions_empty_card)

        # 選中持倉個股快速檢視與行動主卡（對齊持倉管理右側視角）
        self.selected_stock_inspector_card = QFrame(left_widget)
        self.selected_stock_inspector_card.setObjectName("portfolioSelectedStockInspectorCard")
        self.selected_stock_inspector_card.setMinimumWidth(0)
        self.selected_stock_inspector_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.selected_stock_inspector_card.setStyleSheet(
            f"QFrame#portfolioSelectedStockInspectorCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        inspector_root = QVBoxLayout(self.selected_stock_inspector_card)
        self._inspector_root = inspector_root
        inspector_root.setContentsMargins(12, 10, 12, 10)
        inspector_root.setSpacing(8)

        insp_header = QVBoxLayout()
        insp_header.setSpacing(6)
        self._holding_back_button = QPushButton("← 返回持倉清單")
        self._holding_back_button.clicked.connect(self._return_to_holding_list)
        self._holding_back_button.hide()
        insp_header.addWidget(self._holding_back_button, alignment=Qt.AlignLeft)
        insp_header_title_row = QHBoxLayout()
        insp_header_title_row.setSpacing(8)
        self.inspector_stock_title = QLabel("尚未選取持倉部位", self.selected_stock_inspector_card)
        self.inspector_stock_title.setObjectName("portfolioInspectorStockTitle")
        self.inspector_stock_title.setWordWrap(True)
        self.inspector_stock_title.setStyleSheet(
            f"font-size: 14px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        insp_header_title_row.addWidget(self.inspector_stock_title, 1)

        self.inspector_record_trade_btn = QPushButton("＋ 記錄此股交易", self.selected_stock_inspector_card)
        self.inspector_record_trade_btn.setObjectName("portfolioInspectorRecordTradeBtn")
        self.inspector_record_trade_btn.setProperty("variant", "secondary")
        self.inspector_record_trade_btn.setEnabled(False)
        self.inspector_record_trade_btn.clicked.connect(self._record_selected_position_trade)

        self.inspector_stock_trades_btn = QPushButton("查看本股交易紀錄", self.selected_stock_inspector_card)
        self.inspector_stock_trades_btn.setObjectName("portfolioInspectorStockTrades")
        self.inspector_stock_trades_btn.setToolTip("依所選股票代號篩選既有交易歷史。")
        self.inspector_stock_trades_btn.setEnabled(False)
        self.inspector_stock_trades_btn.clicked.connect(self._show_selected_stock_trades)

        self.inspector_open_research_btn = QPushButton("開啟個股研究報告 →", self.selected_stock_inspector_card)
        self.inspector_open_research_btn.setObjectName("portfolioInspectorOpenResearchBtn")
        self.inspector_open_research_btn.setProperty("variant", "primary")
        self.inspector_open_research_btn.setEnabled(False)
        self.inspector_open_research_btn.clicked.connect(self._open_selected_stock_research)

        self.inspector_broker_research_btn = QPushButton("查看分點籌碼", self.selected_stock_inspector_card)
        self.inspector_broker_research_btn.setObjectName("portfolioInspectorBrokerResearchBtn")
        self.inspector_broker_research_btn.setProperty("variant", "secondary")
        self.inspector_broker_research_btn.setToolTip("以選定持倉的股票代號與有效報價日查看券商分點（唯讀）。")
        self.inspector_broker_research_btn.setEnabled(False)
        self.inspector_broker_research_btn.clicked.connect(self._open_selected_broker_research)

        self.inspector_timeline_research_btn = QPushButton("查看研究紀錄", self.selected_stock_inspector_card)
        self.inspector_timeline_research_btn.setObjectName("portfolioInspectorTimelineResearchBtn")
        self.inspector_timeline_research_btn.setProperty("variant", "secondary")
        self.inspector_timeline_research_btn.setToolTip("依選定持倉的股票代號查看研究紀錄時間軸（唯讀）。")
        self.inspector_timeline_research_btn.setEnabled(False)
        self.inspector_timeline_research_btn.clicked.connect(self._open_selected_timeline_research)

        insp_header.addLayout(insp_header_title_row)
        self._inspector_action_buttons = (
            self.inspector_record_trade_btn,
            self.inspector_open_research_btn,
            self.inspector_stock_trades_btn,
            self.inspector_broker_research_btn,
            self.inspector_timeline_research_btn,
        )
        for btn in self._inspector_action_buttons:
            btn.setMinimumWidth(0)
        self._inspector_action_layout = QGridLayout()
        self._inspector_action_layout.setContentsMargins(0, 0, 0, 0)
        self._inspector_action_layout.setHorizontalSpacing(6)
        self._inspector_action_layout.setVerticalSpacing(6)
        self._inspector_action_cols = 0
        self._reflow_inspector_actions()
        insp_header.addLayout(self._inspector_action_layout)

        insp_header_status_row = QHBoxLayout()
        insp_header_status_row.setSpacing(6)

        self.inspector_account_badge = QLabel("手動登錄帳", self.selected_stock_inspector_card)
        self.inspector_account_badge.setObjectName("portfolioInspectorAccountBadge")
        self.inspector_account_badge.setWordWrap(True)
        self.inspector_account_badge.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
            f" border: 1px solid {MIDNIGHT_ANALYST.accent};"
            f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.accent};"
        )
        insp_header_status_row.addWidget(self.inspector_account_badge, 1)

        self.inspector_freshness_badge = QLabel("報價狀態未知", self.selected_stock_inspector_card)
        self.inspector_freshness_badge.setObjectName("portfolioInspectorFreshnessBadge")
        self.inspector_freshness_badge.setWordWrap(True)
        self.inspector_freshness_badge.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        insp_header_status_row.addWidget(self.inspector_freshness_badge, 1)
        insp_header.addLayout(insp_header_status_row)
        inspector_root.addLayout(insp_header)

        self._inspector_body_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self._inspector_body_layout.setSpacing(12)

        insp_left = QFrame(self.selected_stock_inspector_card)
        insp_left.setObjectName("portfolioInspectorPosition")
        insp_left.setMinimumWidth(0)
        insp_left.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        insp_left.setStyleSheet(
            f"QFrame#portfolioInspectorPosition {{ background-color: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        insp_left_v = QVBoxLayout(insp_left)
        insp_left_v.setContentsMargins(10, 8, 10, 8)
        insp_left_v.setSpacing(6)

        price_pnl_row = QVBoxLayout()
        price_pnl_row.setSpacing(4)
        self.inspector_price_value = QLabel("目前價格：尚未選取", insp_left)
        self.inspector_price_value.setObjectName("portfolioInspectorPriceValue")
        self.inspector_price_value.setWordWrap(True)
        self.inspector_price_value.setStyleSheet(
            f"font-size: 16px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary}; border: 0px;"
        )
        self.inspector_pnl_value = QLabel("未實現損益（毛額）：尚未選取", insp_left)
        self.inspector_pnl_value.setObjectName("portfolioInspectorPnlValue")
        self.inspector_pnl_value.setWordWrap(True)
        self.inspector_pnl_value.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_secondary}; border: 0px;"
        )
        price_pnl_row.addWidget(self.inspector_price_value)
        price_pnl_row.addWidget(self.inspector_pnl_value)
        insp_left_v.addLayout(price_pnl_row)

        metrics_grid = QGridLayout()
        metrics_grid.setSpacing(6)
        self.inspector_metrics_grid = metrics_grid
        self._inspector_metric_values: dict[str, QLabel] = {}
        for idx, (mkey, mtitle) in enumerate((
            ("shares", "持有股數"),
            ("avg_cost", "平均成本"),
            ("invested", "投入金額（毛額）"),
            ("realized", "已實現損益（毛額）"),
            ("action", "動作適合度"),
            ("health", "Position Health"),
        )):
            # 保留兩欄，讓長金額有足夠空間換行。
            row, col = divmod(idx, 2)
            cell_t = QLabel(mtitle, insp_left)
            cell_t.setStyleSheet(f"font-size: 10px; color: {MIDNIGHT_ANALYST.text_muted}; border: 0px;")
            cell_v = QLabel("—", insp_left)
            cell_v.setObjectName(f"portfolioInspectorMetric_{mkey}")
            cell_v.setStyleSheet(f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary}; border: 0px;")
            cell_v.setWordWrap(True)
            cell_box = QVBoxLayout()
            cell_box.setSpacing(1)
            cell_box.addWidget(cell_t)
            cell_box.addWidget(cell_v)
            metrics_grid.addLayout(cell_box, row, col)
            self._inspector_metric_values[mkey] = cell_v
        insp_left_v.addLayout(metrics_grid)
        insp_left_v.addStretch(1)

        insp_right = QFrame(self.selected_stock_inspector_card)
        insp_right.setObjectName("portfolioInspectorMarket")
        insp_right.setMinimumWidth(0)
        insp_right.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        insp_right.setStyleSheet(
            f"QFrame#portfolioInspectorMarket {{ background-color: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        insp_right_v = QVBoxLayout(insp_right)
        insp_right_v.setContentsMargins(10, 8, 10, 8)
        insp_right_v.setSpacing(6)

        self.inspector_source_context_label = QLabel(
            "報價日期與來源脈絡：請從上方持倉表選取任一列。",
            insp_right,
        )
        self.inspector_source_context_label.setObjectName("portfolioInspectorSourceContext")
        self.inspector_source_context_label.setWordWrap(True)
        self.inspector_source_context_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_primary}; border: 0px;"
        )
        insp_right_v.addWidget(self.inspector_source_context_label)

        # 此走勢是最新日線，與持倉快照的報價日各自標示。
        self.holding_market_preview = None
        self._holding_market_preview_code = ""
        preview_config = getattr(self.portfolio_service, "config", None)
        if preview_config is not None and getattr(preview_config, "db_file", None):
            from ui_qt.widgets.research_digest import StockPreview

            self.holding_market_preview = StockPreview(preview_config, insp_right)
            self.holding_market_preview.setObjectName("portfolioHoldingMarketPreview")
            insp_right_v.addWidget(self.holding_market_preview)

        self.inspector_chart_boundary_note = QLabel(
            "日線與持倉報價各依原資料日顯示，不提供盤中／模擬走勢。完整研究可從上方按鈕進入。",
            insp_right,
        )
        self.inspector_chart_boundary_note.setObjectName("portfolioInspectorChartBoundary")
        self.inspector_chart_boundary_note.setWordWrap(True)
        self.inspector_chart_boundary_note.setStyleSheet(
            f"font-size: 10px; color: {MIDNIGHT_ANALYST.text_muted}; border: 0px;"
        )
        insp_right_v.addWidget(self.inspector_chart_boundary_note)
        insp_right_v.addStretch(1)

        self._inspector_body_layout.addWidget(insp_left, 3)
        self._inspector_body_layout.addWidget(insp_right, 2)
        inspector_root.addLayout(self._inspector_body_layout)
        # 快覽移到日常工作區右側；窄版會在 _apply_responsive_layout 改為上下排列。

        position_detail_group = QGroupBox("選中持倉｜共用證據詳情")
        position_detail_group.setObjectName("portfolioDecisionPresentation")
        self.position_detail_group = position_detail_group
        position_detail_layout = QVBoxLayout(position_detail_group)
        position_detail_layout.setContentsMargins(8, 8, 8, 8)
        position_detail_layout.setSpacing(4)
        self.position_presentation_label = QLabel(
            "研究路徑：" + format_research_workflow_path() +
            "\n選取持倉列後顯示既有 Health／Exit 與權重來源；缺值維持未知。"
        )
        self.position_presentation_label.setWordWrap(True)
        self.position_presentation_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.position_presentation_label.setAccessibleName("選中持倉共用證據詳情")
        position_detail_layout.addWidget(self.position_presentation_label)
        left_layout.addWidget(position_detail_group)

        # 左側底部操作按鈕：主要 2 顆 + 更多操作（收合其餘 4 顆，減少按鈕視覺雜訊）
        btn_layout = QHBoxLayout()
        self.position_action_layout = btn_layout
        self.btn_record_trade = QPushButton("手動記錄交易")
        self.btn_record_trade.setProperty("variant", "primary")
        self.btn_record_trade.clicked.connect(self._record_general_trade)
        btn_layout.addWidget(self.btn_record_trade)

        self.btn_stock_research = QPushButton("查看個股研究報告")
        self.btn_stock_research.setProperty("variant", "primary")
        self.btn_stock_research.setAccessibleName("查看選中持倉的個股研究報告")
        self.btn_stock_research.setToolTip(
            "選取一檔持倉後開啟與觀察清單共用的個股研究報告；也可雙擊持倉列。"
        )
        self.btn_stock_research.setEnabled(False)
        self.btn_stock_research.clicked.connect(self._open_selected_stock_research)
        btn_layout.addWidget(self.btn_stock_research)

        self.btn_more_actions = QPushButton("更多操作")
        self.btn_more_actions.setObjectName("portfolioMoreActionsButton")
        self.btn_more_actions.setProperty("variant", "secondary")
        self.btn_more_actions.setCheckable(True)
        self.btn_more_actions.setChecked(False)
        btn_layout.addWidget(self.btn_more_actions)
        btn_layout.addStretch()
        left_layout.addLayout(btn_layout)

        self.portfolio_secondary_actions_bar = QWidget()
        self.portfolio_secondary_actions_bar.setObjectName("portfolioSecondaryActionsBar")
        sec_layout = QGridLayout(self.portfolio_secondary_actions_bar)
        sec_layout.setContentsMargins(0, 0, 0, 0)
        sec_layout.setHorizontalSpacing(6)
        sec_layout.setVerticalSpacing(6)
        self._secondary_actions_layout = sec_layout

        self.btn_import_trades = QPushButton("匯入交易 CSV")
        self.btn_import_trades.setProperty("variant", "secondary")
        self.btn_import_trades.setToolTip("先唯讀預覽與驗證；二次確認後才會寫入交易紀錄。")
        self.btn_import_trades.clicked.connect(self._show_import_trades_dialog)

        self.btn_add_journal = QPushButton("新增日記")
        self.btn_add_journal.clicked.connect(self._show_add_journal_dialog)

        self.btn_refresh = QPushButton("整理刷新")
        self.btn_refresh.setAccessibleName("重新整理持倉資料")
        self.btn_refresh.setAccessibleDescription(
            "背景讀取一份持倉資料；完成後同步更新摘要與持倉表。"
        )
        self.btn_refresh.setToolTip("背景讀取既有持倉資料；不會寫入交易或資料庫。")
        self.btn_refresh.clicked.connect(self.refresh_all)

        # 🗑️ 清空全體數據按鈕
        self.btn_clear_all = QPushButton("清空全體數據")
        self.btn_clear_all.setProperty("variant", "danger")
        self.btn_clear_all.clicked.connect(self._show_clear_all_dialog)

        self.btn_broker_research = QPushButton("查看分點籌碼")
        self.btn_broker_research.setObjectName("portfolioSecondaryBrokerResearchBtn")
        self.btn_broker_research.setProperty("variant", "secondary")
        self.btn_broker_research.setToolTip("以選定持倉的股票代號與有效報價日查看券商分點（唯讀）。")
        self.btn_broker_research.setEnabled(False)
        self.btn_broker_research.clicked.connect(self._open_selected_broker_research)

        self.btn_timeline_research = QPushButton("查看研究紀錄")
        self.btn_timeline_research.setObjectName("portfolioSecondaryTimelineResearchBtn")
        self.btn_timeline_research.setProperty("variant", "secondary")
        self.btn_timeline_research.setToolTip("依選定持倉的股票代號查看研究紀錄時間軸（唯讀）。")
        self.btn_timeline_research.setEnabled(False)
        self.btn_timeline_research.clicked.connect(self._open_selected_timeline_research)

        self._secondary_action_buttons = (
            self.btn_import_trades,
            self.btn_add_journal,
            self.btn_refresh,
            self.btn_clear_all,
            self.btn_broker_research,
            self.btn_timeline_research,
        )
        self._secondary_action_cols = 0
        self._reflow_secondary_actions()
        self.portfolio_secondary_actions_bar.setVisible(False)
        self.btn_more_actions.toggled.connect(self.portfolio_secondary_actions_bar.setVisible)
        self.btn_more_actions.toggled.connect(
            lambda expanded: self.btn_more_actions.setText("收合操作" if expanded else "更多操作")
        )
        left_layout.addWidget(self.portfolio_secondary_actions_bar)

        # Right Panel: 歷史明細與日記
        right_widget = QTabWidget()
        right_widget.setMinimumWidth(240)
        right_widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.portfolio_detail_tabs = right_widget

        # Right Tab 1: 交易歷史 (Trade History)
        history_tab = QWidget()
        history_layout = QVBoxLayout(history_tab)
        history_layout.setContentsMargins(6, 6, 6, 6)

        history_filter_layout = QHBoxLayout()
        self.history_filter_layout = history_filter_layout
        self.trade_filter_input = QLineEdit(history_tab)
        self.trade_filter_input.setClearButtonEnabled(True)
        self.trade_filter_input.setPlaceholderText("輸入股票代號")
        self.trade_filter_input.setAccessibleName("交易歷史股票代號")
        self.trade_filter_input.setMaxLength(12)
        self.trade_filter_input.returnPressed.connect(self._apply_trade_history_filter)
        self.trade_filter_input.hide()
        history_filter_layout.addWidget(self.trade_filter_input)
        self.trade_filter_apply_btn = QPushButton("查詢交易", history_tab)
        self.trade_filter_apply_btn.clicked.connect(self._apply_trade_history_filter)
        self.trade_filter_apply_btn.hide()
        history_filter_layout.addWidget(self.trade_filter_apply_btn)
        self.trade_filter_status_label = QLabel("顯示全部交易歷史")
        self.trade_filter_status_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        self.clear_trade_filter_button = QPushButton("清除篩選 / 顯示全部交易歷史")
        self.clear_trade_filter_button.setProperty("variant", "ghost")
        self.clear_trade_filter_button.clicked.connect(self._clear_trade_history_filter)
        history_filter_layout.addWidget(self.trade_filter_status_label)
        history_filter_layout.addStretch()
        history_filter_layout.addWidget(self.clear_trade_filter_button)
        history_layout.addLayout(history_filter_layout)

        self.trades_table = QTableView()
        apply_financial_table_style(self.trades_table)
        self.trades_table.setSelectionBehavior(QTableView.SelectRows)
        self.trades_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.trades_table.horizontalHeader().setStretchLastSection(True)
        # 啟用右鍵選單
        self.trades_table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.trades_table.customContextMenuRequested.connect(self._show_trade_context_menu)
        history_layout.addWidget(self.trades_table)

        trade_action_layout = QHBoxLayout()
        self.trade_action_layout = trade_action_layout
        self.trade_selection_hint_label = QLabel("選取一筆交易後，可安全刪除該筆紀錄。")
        self.trade_selection_hint_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.trade_selection_hint_label.setWordWrap(True)
        trade_action_layout.addWidget(self.trade_selection_hint_label, 1)
        self.delete_selected_trade_button = QPushButton("刪除選取交易")
        self.delete_selected_trade_button.setObjectName("deleteSelectedTradeButton")
        self.delete_selected_trade_button.setProperty("variant", "danger")
        self.delete_selected_trade_button.setEnabled(False)
        self.delete_selected_trade_button.setToolTip(
            "選取一筆交易後才可刪除；系統會先驗證剩餘交易仍能重算合法持倉。"
        )
        self.delete_selected_trade_button.clicked.connect(self._delete_selected_trade)
        trade_action_layout.addWidget(self.delete_selected_trade_button)
        history_layout.addLayout(trade_action_layout)

        right_widget.addTab(history_tab, "交易歷史")

        # Right Tab 2: 覆盤日記 (Journal)
        journal_tab = QWidget()
        journal_layout = QVBoxLayout(journal_tab)
        journal_layout.setContentsMargins(6, 6, 6, 6)

        self.journal_list = QListWidget()
        self.journal_list.setObjectName("portfolioReviewJournalList")
        self.journal_list.setWordWrap(True)
        self.journal_list.setUniformItemSizes(False)
        ensure_visible_rows(self.journal_list, 5)
        # 啟用右鍵選單
        self.journal_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.journal_list.customContextMenuRequested.connect(self._show_journal_context_menu)
        journal_layout.addWidget(self.journal_list)

        right_widget.addTab(journal_tab, "覆盤日誌")

        # Right Tab 3: user_declared holding research（與 Paper lane 分離）
        user_declared_tab = QWidget()
        user_declared_layout = QVBoxLayout(user_declared_tab)
        user_declared_layout.setContentsMargins(6, 6, 6, 6)
        self.user_declared_research_widget = UserDeclaredHoldingResearchWidget(
            self.user_declared_research_service,
            portfolio_service=self.portfolio_service,
            condition_monitor=self.condition_monitor,
            market_source=self.user_declared_market_source,
            condition_source=self.user_declared_condition_source,
            portfolio_id=self.user_declared_portfolio_id,
            initial_refresh=not self.async_refresh,
            parent=None,
        )
        self.user_declared_research_actions_bar = QFrame(self.user_declared_research_widget)
        self.user_declared_research_actions_bar.setObjectName("userDeclaredResearchActionsBar")
        ud_actions_layout = QBoxLayout(QBoxLayout.LeftToRight, self.user_declared_research_actions_bar)
        ud_actions_layout.setContentsMargins(0, 2, 0, 2)
        ud_actions_layout.setSpacing(6)
        self._user_declared_actions_layout = ud_actions_layout
        self.user_declared_actions_hint = QLabel(
            "聲明持倉唯讀研究入口：", self.user_declared_research_actions_bar
        )
        self.user_declared_actions_hint.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        ud_btn_row = QHBoxLayout()
        ud_btn_row.setContentsMargins(0, 0, 0, 0)
        ud_btn_row.setSpacing(6)
        self.user_declared_broker_research_btn = QPushButton(
            "查看分點籌碼", self.user_declared_research_actions_bar
        )
        self.user_declared_broker_research_btn.setObjectName("userDeclaredBrokerResearchBtn")
        self.user_declared_broker_research_btn.setProperty("variant", "secondary")
        self.user_declared_broker_research_btn.setEnabled(False)
        self.user_declared_broker_research_btn.setToolTip(
            "以選定聲明持倉的股票代號與有效估值日查看券商分點（唯讀）。"
        )
        self.user_declared_broker_research_btn.clicked.connect(
            self._open_user_declared_broker_research
        )
        self.user_declared_timeline_research_btn = QPushButton(
            "查看研究紀錄", self.user_declared_research_actions_bar
        )
        self.user_declared_timeline_research_btn.setObjectName("userDeclaredTimelineResearchBtn")
        self.user_declared_timeline_research_btn.setProperty("variant", "secondary")
        self.user_declared_timeline_research_btn.setEnabled(False)
        self.user_declared_timeline_research_btn.setToolTip(
            "依選定聲明持倉的股票代號查看研究紀錄時間軸（唯讀）。"
        )
        self.user_declared_timeline_research_btn.clicked.connect(
            self._open_user_declared_timeline_research
        )
        ud_btn_row.addWidget(self.user_declared_broker_research_btn)
        ud_btn_row.addWidget(self.user_declared_timeline_research_btn)
        ud_btn_row.addStretch(1)
        ud_actions_layout.addWidget(self.user_declared_actions_hint)
        ud_actions_layout.addLayout(ud_btn_row, 1)
        ud_widget_layout = self.user_declared_research_widget.layout()
        if isinstance(ud_widget_layout, QVBoxLayout):
            detail_idx = ud_widget_layout.indexOf(self.user_declared_research_widget.detail_label)
            insert_idx = detail_idx + 1 if detail_idx >= 0 else ud_widget_layout.count()
            ud_widget_layout.insertWidget(insert_idx, self.user_declared_research_actions_bar)
        ud_selection = self.user_declared_research_widget.holdings_table.selectionModel()
        if ud_selection is not None:
            ud_selection.selectionChanged.connect(self._sync_user_declared_research_actions)
        self.user_declared_research_widget.holdings_table.clicked.connect(
            self._sync_user_declared_research_actions
        )
        self.user_declared_research_widget.researchChanged.connect(
            self._sync_user_declared_research_actions
        )
        set_scroll_content_constraints(self.user_declared_research_widget)
        # 研究頁同時承載安全邊界、結果列與可選技術詳情；在一般 viewport
        # 中以頁內 scroll 保持表格至少能讀到表頭與五列，不把整個 Portfolio
        # 撐出主視窗，也不把 Paper lane 的語意混進 user_declared lane。
        self.user_declared_research_widget.setMinimumHeight(390)
        self.user_declared_research_scroll_area = QScrollArea()
        self.user_declared_research_scroll_area.setWidgetResizable(True)
        self.user_declared_research_scroll_area.setFrameShape(QFrame.NoFrame)
        self.user_declared_research_scroll_area.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        self.user_declared_research_scroll_area.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded
        )
        self.user_declared_research_scroll_area.setAccessibleName(
            "使用者聲明持倉研究可捲動頁面"
        )
        self.user_declared_research_scroll_area.setAccessibleDescription(
            "研究結果與安全邊界在此頁內垂直捲動；不會改變 Portfolio 或 Paper identity。"
        )
        self.user_declared_research_scroll_area.setWidget(self.user_declared_research_widget)
        bind_scroll_area_viewport_width(
            self.user_declared_research_scroll_area,
            self.user_declared_research_widget,
        )
        user_declared_layout.addWidget(self.user_declared_research_scroll_area)
        right_widget.addTab(user_declared_tab, "聲明持倉研究")

        # Right Tab 4: Paper Portfolio / Equal Weight（唯讀狀態）
        paper_tab = QWidget()
        paper_layout = self._paper_overview_layout = QVBoxLayout(paper_tab)
        paper_layout.setContentsMargins(10, 10, 10, 10)
        paper_layout.setSpacing(10)

        paper_header_row = QHBoxLayout()
        paper_header_row.setContentsMargins(0, 0, 0, 0)
        paper_header_row.setSpacing(8)
        paper_intro = self._paper_overview_intro = QLabel(
            "Paper 模擬帳獨立於真實／手動登錄帳：只讀既有 status／ledger，不自動下單、不建資料庫、也不代表實盤績效。"
        )
        paper_intro.setWordWrap(True)
        paper_intro.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;")
        paper_header_row.addWidget(paper_intro, 1)
        self.btn_switch_to_allocation = QPushButton("切換至配置研究封存 →")
        self.btn_switch_to_allocation.setObjectName("paperSwitchToAllocationButton")
        self.btn_switch_to_allocation.setProperty("variant", "secondary")
        self.btn_switch_to_allocation.clicked.connect(lambda: self._set_portfolio_detail_tab("allocation"))
        paper_header_row.addWidget(self.btn_switch_to_allocation, 0)
        paper_layout.addLayout(paper_header_row)

        self.paper_status_cards = QFrame()
        self.paper_status_cards.setObjectName("paperStatusCards")
        self.paper_status_cards.setStyleSheet(
            f"QFrame#paperStatusCards {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
        )
        paper_cards_layout = QHBoxLayout(self.paper_status_cards)
        paper_cards_layout.setContentsMargins(8, 8, 8, 8)
        paper_cards_layout.setSpacing(8)
        self._paper_card_labels: dict[str, QLabel] = {}
        for ckey, ctitle, cinit in (
            ("state", "目前狀態", "尚未讀取"),
            ("missing", "缺漏與限制", "尚未檢查"),
            ("next", "建議下一步", "點下方「重新讀取 Paper 狀態」檢核既有紀錄。"),
        ):
            card = QFrame(self.paper_status_cards)
            card.setObjectName(f"paperStatusCard_{ckey}")
            edge = MIDNIGHT_ANALYST.accent if ckey == "next" else MIDNIGHT_ANALYST.border
            card.setStyleSheet(
                f"QFrame#paperStatusCard_{ckey} {{ background-color: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {edge}; "
                f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
            )
            cl = QVBoxLayout(card)
            cl.setContentsMargins(14, 12, 14, 12)
            cl.setSpacing(8)
            ct = QLabel(ctitle, card)
            ct.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; font-weight: 700; border: none;")
            cv = QLabel(cinit, card)
            cv.setObjectName(f"paperStatusCardValue_{ckey}")
            cv.setWordWrap(True)
            cv.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 600; border: none;")
            cl.addWidget(ct)
            cl.addWidget(cv)
            cl.addStretch(1)
            paper_cards_layout.addWidget(card, 1)
            self._paper_card_labels[ckey] = cv
        paper_layout.addWidget(self.paper_status_cards)
        self.paper_overview_metrics = QLabel("Paper 快照尚未讀取｜總值、現金、持倉未知")
        self.paper_overview_metrics.setWordWrap(True)
        self.paper_overview_metrics.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        self.paper_overview_metrics.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.paper_overview_metrics.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 10px;"
        )
        self.paper_overview_metrics.hide()
        paper_layout.addWidget(self.paper_overview_metrics)

        # 右側 Paper pane 約佔分割區四成；兩欄保留操作文字，避免高 DPI 壓成殘字。
        paper_controls = QGridLayout()
        self.paper_controls_layout = paper_controls
        paper_controls.setColumnStretch(0, 1)
        paper_controls.setColumnStretch(1, 1)
        self.btn_refresh_paper = QPushButton("重新讀取 Paper 狀態")
        self.btn_refresh_paper.setProperty("variant", "secondary")
        self.btn_refresh_paper.setToolTip("只讀 status JSON 與既有 append-only ledger，不會寫入資料。")
        self.btn_refresh_paper.clicked.connect(self._refresh_paper_account)
        paper_controls.addWidget(self.btn_refresh_paper, 0, 0)
        self.btn_build_paper_benchmark = QPushButton("預覽／更新 Equal Weight")
        self.btn_build_paper_benchmark.setProperty("variant", "secondary")
        self.btn_build_paper_benchmark.setToolTip(
            "先以 baseline、snapshot 與市場資料完整重算唯讀 preview；確認後才建立 ledger 或追加已核對的連續尾段。既有列不覆寫。"
        )
        self.btn_build_paper_benchmark.clicked.connect(self._build_paper_benchmark)
        paper_controls.addWidget(self.btn_build_paper_benchmark, 0, 1)
        self.btn_import_paper_fills = QPushButton("匯入 Paper 成交 CSV")
        self.btn_import_paper_fills.setProperty("variant", "secondary")
        self.btn_import_paper_fills.setToolTip(
            "要求完整 paper fill、成本、turnover 與 execution gap；確認後只寫入 Paper Trade Ledger。"
        )
        self.btn_import_paper_fills.clicked.connect(self._show_import_paper_fills_dialog)
        paper_controls.addWidget(self.btn_import_paper_fills, 1, 0)
        self.btn_export_paper_template = QPushButton("匯出成交範本")
        self.btn_export_paper_template.setProperty("variant", "secondary")
        self.btn_export_paper_template.setToolTip(
            "只建立空白 Paper fills CSV 欄位範本，不建立 ledger、不填入示例成交。"
        )
        self.btn_export_paper_template.clicked.connect(self._export_paper_fills_template)
        paper_controls.addWidget(self.btn_export_paper_template, 1, 1)
        self.paper_weekly_expected_days = QSpinBox()
        self.paper_weekly_expected_days.setRange(1, 31)
        self.paper_weekly_expected_days.setValue(5)
        self.paper_weekly_expected_days.setSuffix(" 個交易日")
        self.paper_weekly_expected_days.setToolTip("只用來標示 expected trading days；不足時週報會顯示 degraded。")
        self.paper_weekly_expected_days.valueChanged.connect(self._on_paper_weekly_days_changed)
        paper_controls.addWidget(self.paper_weekly_expected_days, 2, 0)
        self.btn_refresh_paper_weekly = QPushButton("計算最近週報")
        self.btn_refresh_paper_weekly.setProperty("variant", "secondary")
        self.btn_refresh_paper_weekly.setToolTip("只讀最近 snapshot 邊界、benchmark 與成本帳，不會寫入資料。")
        self.btn_refresh_paper_weekly.clicked.connect(self._load_paper_weekly_evidence)
        paper_controls.addWidget(self.btn_refresh_paper_weekly, 2, 1)
        self.paper_tools_panel = CollapsibleSectionPanel("帳務工具", collapsed=False)
        self.paper_tools_panel.content_layout.addLayout(paper_controls)
        paper_layout.addWidget(self.paper_tools_panel)

        self.paper_readiness_summary_label = QLabel("尚未讀取 Paper Portfolio 狀態。")
        self.paper_readiness_summary_label.setWordWrap(True)
        self.paper_readiness_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.paper_readiness_summary_label.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px 10px;"
        )
        paper_layout.addWidget(self.paper_readiness_summary_label)
        self.paper_identity_label = QLabel("帳戶命名空間：未知｜最新 snapshot ID：未知")
        self.paper_identity_label.setWordWrap(True)
        self.paper_identity_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.paper_identity_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; padding: 0 4px;"
        )
        paper_layout.addWidget(self.paper_identity_label)
        self.paper_snapshot_empty_label = QLabel("")
        self.paper_snapshot_empty_label.setWordWrap(True)
        self.paper_snapshot_empty_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.paper_snapshot_empty_label.hide()
        paper_layout.addWidget(self.paper_snapshot_empty_label)

        self.paper_weekly_summary_label = QLabel("最近週報尚未計算。")
        self.paper_weekly_summary_label.setWordWrap(True)
        self.paper_weekly_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.paper_weekly_summary_label.setStyleSheet(
            f"background-color: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px 10px;"
        )
        paper_layout.addWidget(self.paper_weekly_summary_label)
        self.paper_diagnostics_toggle = QPushButton("展開來源與完整診斷")
        self.paper_diagnostics_toggle.setCheckable(True)
        self.paper_diagnostics_toggle.setChecked(False)
        self.paper_diagnostics_toggle.setToolTip(
            "查看 Paper readiness 的來源路徑、狀態、阻擋與警告，以及週報完整診斷。"
        )
        paper_layout.addWidget(self.paper_diagnostics_toggle)
        self.paper_diagnostics_panel = QWidget()
        paper_diagnostics_layout = QVBoxLayout(self.paper_diagnostics_panel)
        paper_diagnostics_layout.setContentsMargins(0, 0, 0, 0)
        paper_diagnostics_layout.setSpacing(6)
        self.paper_readiness_detail_label = QLabel("")
        self.paper_readiness_detail_label.setWordWrap(True)
        self.paper_readiness_detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        paper_diagnostics_layout.addWidget(self.paper_readiness_detail_label)

        self.paper_weekly_report_label = QLabel("尚未計算 Paper Portfolio 週報。")
        self.paper_weekly_report_label.setWordWrap(True)
        self.paper_weekly_report_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        paper_diagnostics_layout.addWidget(self.paper_weekly_report_label)
        paper_layout.addWidget(self.paper_diagnostics_panel)
        self.paper_diagnostics_panel.hide()
        self.paper_diagnostics_toggle.toggled.connect(self._set_paper_diagnostics_expanded)

        self.paper_snapshot_table = QTableView()
        apply_financial_table_style(self.paper_snapshot_table)
        self.paper_snapshot_table.setSelectionBehavior(QTableView.SelectRows)
        self.paper_snapshot_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.paper_snapshot_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.paper_snapshot_table.horizontalHeader().setStretchLastSection(True)
        self.paper_snapshot_table.clicked.connect(self._sync_paper_research_actions)
        self.paper_snapshot_table.doubleClicked.connect(self._open_paper_stock_research)
        paper_layout.addWidget(self.paper_snapshot_table, 1)
        self.paper_snapshot_empty_filler = QWidget()
        self.paper_snapshot_empty_filler.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Expanding
        )
        self.paper_snapshot_empty_filler.hide()
        paper_layout.addWidget(self.paper_snapshot_empty_filler, 1)

        self.paper_nav_comparison_widget = _PaperNavComparisonWidget(paper_tab)
        self.paper_weight_chart = PortfolioWeightChart(
            "實際與參考權重", "橫條為實際，短線為參考目標", paper_tab,
        )
        self.paper_charts_layout = QBoxLayout(QBoxLayout.LeftToRight)
        self.paper_charts_layout.addWidget(self.paper_nav_comparison_widget, 5)
        self.paper_charts_layout.addWidget(self.paper_weight_chart, 4)
        paper_layout.addLayout(self.paper_charts_layout)

        self.paper_weight_comparison_label = QLabel(
            "目標／實際權重對照：尚未讀取 Paper snapshot 與 baseline allocations。"
        )
        self.paper_weight_comparison_label.setObjectName("paperWeightComparisonSummary")
        self.paper_weight_comparison_label.setWordWrap(True)
        self.paper_weight_comparison_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; padding: 2px 4px;"
        )
        paper_layout.addWidget(self.paper_weight_comparison_label)

        # 以既有快照與週報元件組成雙欄，不另行推算缺少的權重或績效。
        paper_columns = QBoxLayout(QBoxLayout.LeftToRight)
        paper_columns.setSpacing(10)
        self.paper_workspace_columns = paper_columns
        paper_positions = self._paper_positions_group = QGroupBox("模擬持倉與快照")
        paper_positions_layout = QVBoxLayout(paper_positions)
        paper_positions_layout.addWidget(self.paper_snapshot_empty_label)
        paper_positions_layout.addWidget(self.paper_snapshot_table, 1)
        paper_positions_layout.addWidget(self.paper_snapshot_empty_filler, 1)

        self.paper_research_actions_bar = QFrame(paper_positions)
        self.paper_research_actions_bar.setObjectName("portfolioPaperResearchActionsBar")
        self.paper_research_actions_bar.setStyleSheet(
            f"QFrame#portfolioPaperResearchActionsBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        paper_actions_v = QVBoxLayout(self.paper_research_actions_bar)
        paper_actions_v.setContentsMargins(8, 6, 8, 6)
        paper_actions_v.setSpacing(6)
        self.paper_research_boundary_label = QLabel(
            "模擬帳唯讀研究入口，不代表實際交易建議",
            self.paper_research_actions_bar,
        )
        self.paper_research_boundary_label.setObjectName("portfolioPaperResearchBoundaryLabel")
        self.paper_research_boundary_label.setWordWrap(True)
        self.paper_research_boundary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 600; border: 0px;"
        )
        paper_actions_v.addWidget(self.paper_research_boundary_label)
        paper_btn_grid = QGridLayout()
        paper_btn_grid.setContentsMargins(0, 0, 0, 0)
        paper_btn_grid.setHorizontalSpacing(6)
        paper_btn_grid.setVerticalSpacing(6)
        self.paper_open_research_btn = QPushButton("開啟個股研究", self.paper_research_actions_bar)
        self.paper_open_research_btn.setObjectName("portfolioPaperOpenResearchBtn")
        self.paper_open_research_btn.setProperty("variant", "primary")
        self.paper_open_research_btn.setEnabled(False)
        self.paper_open_research_btn.setToolTip("以選取的模擬帳標的與快照日開啟唯讀個股研究。")
        self.paper_open_research_btn.clicked.connect(self._open_paper_stock_research)

        self.paper_broker_research_btn = QPushButton("查看分點籌碼", self.paper_research_actions_bar)
        self.paper_broker_research_btn.setObjectName("portfolioPaperBrokerResearchBtn")
        self.paper_broker_research_btn.setProperty("variant", "secondary")
        self.paper_broker_research_btn.setEnabled(False)
        self.paper_broker_research_btn.setToolTip("以選取的模擬帳標的與快照日查看券商分點（唯讀）。")
        self.paper_broker_research_btn.clicked.connect(self._open_paper_broker_research)

        self.paper_timeline_research_btn = QPushButton("查看研究紀錄", self.paper_research_actions_bar)
        self.paper_timeline_research_btn.setObjectName("portfolioPaperTimelineResearchBtn")
        self.paper_timeline_research_btn.setProperty("variant", "secondary")
        self.paper_timeline_research_btn.setEnabled(False)
        self.paper_timeline_research_btn.setToolTip("依選取的模擬帳標的查看研究紀錄時間軸（唯讀）。")
        self.paper_timeline_research_btn.clicked.connect(self._open_paper_timeline_research)

        self._paper_research_buttons = (
            self.paper_open_research_btn,
            self.paper_broker_research_btn,
            self.paper_timeline_research_btn,
        )
        self._paper_research_btn_grid = paper_btn_grid
        self._paper_research_btn_cols = 0
        self._reflow_paper_research_actions()
        paper_actions_v.addLayout(paper_btn_grid)
        paper_positions_layout.addWidget(self.paper_research_actions_bar)
        paper_evidence = QGroupBox("週報摘要與來源診斷")
        self._paper_evidence_panel = paper_evidence
        paper_evidence_layout = QVBoxLayout(paper_evidence)
        for widget in (
            self.paper_readiness_summary_label,
            self.paper_identity_label,
            self.paper_weekly_summary_label,
            self.paper_diagnostics_toggle,
            self.paper_diagnostics_panel,
        ):
            paper_evidence_layout.addWidget(widget)
        paper_evidence_layout.addStretch(1)
        paper_columns.addWidget(paper_positions, 55)
        paper_columns.addWidget(paper_evidence, 45)
        paper_layout.addLayout(paper_columns, 1)
        paper_scroll = QScrollArea()
        self.paper_scroll_area = paper_scroll
        paper_scroll.setWidgetResizable(True)
        paper_scroll.setFrameShape(QFrame.NoFrame)
        paper_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        paper_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        paper_scroll.setMinimumSize(0, 0)
        paper_scroll.setWidget(paper_tab)
        right_widget.addTab(paper_scroll, "Paper Portfolio")

        self.portfolio_research_scenario_widget = PortfolioResearchScenarioWidget(
            workspace=self.portfolio_research_workspace,
            disabled_reason=self.portfolio_research_disabled_reason,
            parent=self,
        )
        self.portfolio_research_scenario_widget.stockResearchRequested.connect(self._open_scenario_stock_research)
        self.portfolio_research_scenario_scroll = QScrollArea()
        self.portfolio_research_scenario_scroll.setWidgetResizable(True)
        self.portfolio_research_scenario_scroll.setFrameShape(QFrame.NoFrame)
        self.portfolio_research_scenario_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAsNeeded
        )
        self.portfolio_research_scenario_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded
        )
        self.portfolio_research_scenario_scroll.setAccessibleName(
            "配置研究封存內容捲動區"
        )
        self.portfolio_research_scenario_scroll.setWidget(
            self.portfolio_research_scenario_widget
        )
        right_widget.addTab(self.portfolio_research_scenario_scroll, "配置研究封存")
        bind_scroll_area_viewport_width(
            self.portfolio_research_scenario_scroll,
            self.portfolio_research_scenario_widget,
        )

        # Right Tab 4: 情境與壓力測試（唯讀研究投影）
        stress_tab = QWidget()
        stress_layout = QVBoxLayout(stress_tab)
        stress_layout.setContentsMargins(10, 10, 10, 10)
        stress_layout.setSpacing(10)
        self.stress_workspace_tabs = QTabWidget()
        current_stress_tab = QWidget()
        current_stress_layout = QVBoxLayout(current_stress_tab)
        history_stress_tab = QWidget()
        history_stress_layout = QVBoxLayout(history_stress_tab)
        self.stress_workspace_tabs.addTab(current_stress_tab, "目前情境")
        history_stress_scroll = create_scroll_area(
            history_stress_tab, object_name="portfolioStressHistoryScrollArea"
        )
        bind_scroll_area_viewport_width(history_stress_scroll, history_stress_tab)
        history_stress_scroll.setAccessibleName("情境壓力已保存歷史")
        self.stress_workspace_tabs.addTab(history_stress_scroll, "已保存歷史")
        stress_layout.addWidget(self.stress_workspace_tabs)

        stress_intro = QLabel(
            "只對目前持倉套用明確的靜態情境；缺最新價格時不補值、不外推。\n"
            "結果是研究用敏感度分析，不是預測、績效證據或交易指令。"
        )
        stress_intro.setWordWrap(True)
        stress_intro.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
        current_stress_layout.addWidget(stress_intro)
        self.stress_source_label = QLabel(
            "輸入來源：PortfolioService 的交易／手動持倉 DTO（Main 預設 portfolio_id=default）；"
            "歸屬手動持倉情境，不讀 Paper snapshot、ledger 或 Health。"
        )
        self.stress_source_label.setAccessibleName("情境壓力輸入來源")
        self.stress_source_label.setWordWrap(True)
        self.stress_source_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-weight: 600;"
        )
        current_stress_layout.addWidget(self.stress_source_label)

        stress_controls = QHBoxLayout()
        self.stress_scenario_combo = QComboBox()
        self._stress_scenarios_by_id: dict[str, StressScenarioDefinition] = {}
        for scenario in self.stress_lab_service.list_scenarios():
            scenario_id = str(getattr(scenario, "scenario_id", "") or "").strip()
            if scenario_id:
                self._stress_scenarios_by_id[scenario_id] = scenario
            self.stress_scenario_combo.addItem(scenario.label, scenario.scenario_id)
        self.stress_scenario_combo.setToolTip("情境為靜態壓力假設，不代表市場預測。")
        stress_controls.addWidget(self.stress_scenario_combo, 1)
        self.btn_run_stress = QPushButton("執行情境")
        self.btn_run_stress.setProperty("variant", "secondary")
        self.btn_run_stress.clicked.connect(self._load_stress_lab)
        stress_controls.addWidget(self.btn_run_stress)
        self.btn_save_stress_history = QPushButton("保存研究快照")
        self.btn_save_stress_history.setProperty("variant", "secondary")
        self.btn_save_stress_history.setToolTip(
            "只在確認後保存目前 Stress Lab 結果；這是研究歷史，不是正式績效或交易證據。"
        )
        self.btn_save_stress_history.setEnabled(False)
        self.btn_save_stress_history.clicked.connect(self._save_stress_history)
        stress_controls.addWidget(self.btn_save_stress_history)
        self.stress_scenario_combo.currentIndexChanged.connect(
            self._on_stress_scenario_changed
        )
        current_stress_layout.addLayout(stress_controls)

        self.stress_scenario_preview_label = QLabel()
        self.stress_scenario_preview_label.setWordWrap(True)
        self.stress_scenario_preview_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        self.stress_scenario_preview_label.setAccessibleName("情境壓力選取情境說明")
        self.stress_scenario_preview_scroll = QScrollArea()
        self.stress_scenario_preview_scroll.setWidgetResizable(True)
        self.stress_scenario_preview_scroll.setFrameShape(QFrame.NoFrame)
        self.stress_scenario_preview_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff
        )
        self.stress_scenario_preview_scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarAsNeeded
        )
        self.stress_scenario_preview_scroll.setMinimumHeight(42)
        self.stress_scenario_preview_scroll.setMaximumHeight(72)
        self.stress_scenario_preview_scroll.setAccessibleName("情境壓力情境說明捲動區")
        self.stress_scenario_preview_scroll.setWidget(
            self.stress_scenario_preview_label
        )
        current_stress_layout.addWidget(self.stress_scenario_preview_scroll)
        self._refresh_stress_scenario_preview()

        self.stress_summary_label = QLabel("尚未執行情境。")
        self.stress_summary_label.setWordWrap(True)
        self.stress_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        current_stress_layout.addWidget(self.stress_summary_label)
        self.stress_detail_label = QLabel("")
        self.stress_detail_label.setWordWrap(True)
        self.stress_detail_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        current_stress_layout.addWidget(self.stress_detail_label)

        self.stress_positions_table = QTableView()
        apply_financial_table_style(self.stress_positions_table)
        self.stress_positions_table.setSelectionBehavior(QTableView.SelectRows)
        self.stress_positions_table.horizontalHeader().setStretchLastSection(True)
        current_stress_layout.addWidget(self.stress_positions_table, 1)
        self.stress_position_source_detail_label = QLabel(
            "選取一列持倉，可核對該列同次報價來源與完整 SHA-256。"
        )
        self.stress_position_source_detail_label.setWordWrap(True)
        self.stress_position_source_detail_label.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self.stress_position_source_detail_label.setAccessibleName(
            "情境壓力所選持倉報價來源完整資料"
        )
        current_stress_layout.addSpacing(12)
        current_stress_layout.addWidget(self.stress_position_source_detail_label)
        current_stress_layout.addStretch(1)

        self.stress_history_summary_label = _StressHistorySummaryLabel("Stress 歷史尚未讀取。")
        self.stress_history_summary_label.setWordWrap(True)
        self.stress_history_summary_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        history_stress_layout.addWidget(self.stress_history_summary_label)

        self.stress_history_card = QFrame()
        self.stress_history_card.setObjectName("stress_history_comparison_card")
        self.stress_history_card.setFrameShape(QFrame.StyledPanel)
        self.stress_history_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.stress_history_card.setStyleSheet(
            "QFrame#stress_history_comparison_card {"
            f"background-color: {MIDNIGHT_ANALYST.surface_1};"
            f"border: 1px solid {MIDNIGHT_ANALYST.border};"
            "border-radius: 6px;}"
        )
        history_card_layout = QVBoxLayout(self.stress_history_card)
        history_card_layout.setContentsMargins(10, 8, 10, 8)
        history_card_layout.setSpacing(6)
        self.stress_history_card_title = QLabel("選取一筆已保存紀錄")
        self.stress_history_card_title.setWordWrap(True)
        self.stress_history_card_title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600;"
        )
        history_card_layout.addWidget(self.stress_history_card_title)
        self.stress_history_card_meta = QLabel(
            "情境是靜態研究假設，不是預測；此歷史不代表投資有效性。"
        )
        self.stress_history_card_meta.setWordWrap(True)
        self.stress_history_card_meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.stress_history_card_meta.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        history_card_layout.addWidget(self.stress_history_card_meta)
        history_metrics_layout = QGridLayout()
        history_metrics_layout.setContentsMargins(0, 2, 0, 0)
        history_metrics_layout.setHorizontalSpacing(12)
        history_metrics_layout.setVerticalSpacing(2)
        self.stress_history_metric_values: dict[str, QLabel] = {}
        for column, (key, title) in enumerate(
            (
                ("base_market_value", "基準市值（TWD）"),
                ("stressed_market_value", "壓力後市值（TWD）"),
                ("value_delta", "原始變動（TWD）"),
            )
        ):
            heading = QLabel(title)
            heading.setWordWrap(True)
            heading.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary};")
            value_label = QLabel("未提供")
            value_label.setWordWrap(True)
            value_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value_label.setMinimumWidth(0)
            value_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 600;"
            )
            history_metrics_layout.addWidget(heading, 0, column)
            history_metrics_layout.addWidget(value_label, 1, column)
            self.stress_history_metric_values[key] = value_label
            history_metrics_layout.setColumnStretch(column, 1)
        history_card_layout.addLayout(history_metrics_layout)
        history_stress_layout.addWidget(self.stress_history_card)

        self.stress_history_positions_group = QWidget()
        history_positions_outer_layout = QVBoxLayout(self.stress_history_positions_group)
        history_positions_outer_layout.setContentsMargins(0, 0, 0, 0)
        history_positions_outer_layout.setSpacing(2)
        self.stress_history_positions_toggle = QToolButton()
        self.stress_history_positions_toggle.setText("本次保存的逐列結果")
        self.stress_history_positions_toggle.setCheckable(True)
        self.stress_history_positions_toggle.setChecked(False)
        self.stress_history_positions_toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.stress_history_positions_toggle.setArrowType(Qt.RightArrow)
        self.stress_history_positions_toggle.toggled.connect(
            self._toggle_stress_history_positions
        )
        history_positions_outer_layout.addWidget(self.stress_history_positions_toggle)
        self.stress_history_positions_body = QWidget()
        self.stress_history_positions_body.setVisible(False)
        history_positions_layout = QVBoxLayout(self.stress_history_positions_body)
        history_positions_layout.setContentsMargins(8, 2, 8, 6)
        history_positions_layout.setSpacing(4)
        self.stress_history_positions_summary = QLabel(
            "明選一筆已保存紀錄後，檢視其保存的逐列結果。"
        )
        self.stress_history_positions_summary.setWordWrap(True)
        self.stress_history_positions_summary.setTextFormat(Qt.PlainText)
        self.stress_history_positions_summary.setTextInteractionFlags(
            Qt.TextSelectableByMouse
        )
        history_positions_layout.addWidget(self.stress_history_positions_summary)
        self.stress_history_positions_table = QTableView()
        apply_financial_table_style(self.stress_history_positions_table)
        self.stress_history_positions_table.setSelectionBehavior(QTableView.SelectRows)
        self.stress_history_positions_table.setSortingEnabled(False)
        self.stress_history_positions_table.horizontalHeader().setStretchLastSection(True)
        self.stress_history_positions_table.setMinimumHeight(0)
        self.stress_history_positions_table.setMaximumHeight(190)
        self.stress_history_positions_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        history_positions_layout.addWidget(self.stress_history_positions_table)
        self.stress_history_position_detail = QLabel(
            "選取一列可核對該列保存的報價來源指紋。"
        )
        self.stress_history_position_detail.setWordWrap(True)
        self.stress_history_position_detail.setTextFormat(Qt.PlainText)
        self.stress_history_position_detail.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self.stress_history_position_detail.setAccessibleName(
            "已保存歷史所選持倉逐列報價來源完整資料"
        )
        history_positions_layout.addWidget(self.stress_history_position_detail)
        history_positions_outer_layout.addWidget(self.stress_history_positions_body)
        history_stress_layout.addWidget(self.stress_history_positions_group)

        self.stress_history_table = QTableView()
        apply_financial_table_style(self.stress_history_table)
        self.stress_history_table.setSelectionBehavior(QTableView.SelectRows)
        self.stress_history_table.horizontalHeader().setStretchLastSection(True)
        self.stress_history_table.setSortingEnabled(False)
        self.stress_history_table.setMinimumHeight(0)
        self.stress_history_table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        history_stress_layout.addWidget(self.stress_history_table)
        history_stress_layout.addStretch(1)
        self._stress_history_display_records: list[PortfolioStressHistoryRecord] = []
        self._stress_history_records_by_id: dict[str, PortfolioStressHistoryRecord] = {}
        self._stress_history_selected_record_id: str | None = None
        self._stress_history_projection = None
        self._stress_history_projection_rows_by_index: dict[int, Any] = {}
        right_widget.addTab(stress_tab, "情境壓力")

        # Right Tab 5: 策略與價格監控 (Strategy & Price Monitor)
        monitor_tab = QWidget()
        monitor_layout = QVBoxLayout(monitor_tab)
        monitor_layout.setContentsMargins(10, 10, 10, 10)
        monitor_layout.setSpacing(10)

        # 價格對比區 (Entry vs Current vs SL/TP)
        price_group = QGroupBox("價格與停損停利對照")
        price_form = QFormLayout(price_group)
        price_form.setSpacing(8)

        self.lbl_mon_entry_price = QLabel("-")
        self.lbl_mon_current_price = QLabel("-")
        self.lbl_mon_pnl_pct = QLabel("-")
        self.lbl_mon_stop_loss = QLabel("-")
        self.lbl_mon_take_profit = QLabel("-")
        self.lbl_mon_status = QLabel("-")

        price_form.addRow("進場平均成本:", self.lbl_mon_entry_price)
        price_form.addRow("最新價格:", self.lbl_mon_current_price)
        price_form.addRow("未實現損益%:", self.lbl_mon_pnl_pct)
        price_form.addRow("停損門檻 (Stop Loss):", self.lbl_mon_stop_loss)
        price_form.addRow("停利門檻 (Take Profit):", self.lbl_mon_take_profit)
        price_form.addRow("監控判定狀態:", self.lbl_mon_status)

        monitor_layout.addWidget(price_group)

        # 策略版本詳情區
        strategy_group = QGroupBox("關聯策略與回測版本")
        strategy_form = QFormLayout(strategy_group)
        strategy_form.setSpacing(8)

        self.lbl_strat_id = QLabel("-")
        self.lbl_strat_version = QLabel("-")
        self.lbl_strat_params = QLabel("-")
        self.lbl_strat_perf = QLabel("-")
        self.lbl_strat_perf.setWordWrap(True)
        self.lbl_strat_perf.setTextInteractionFlags(Qt.TextSelectableByMouse)

        strategy_form.addRow("策略 ID / 來源:", self.lbl_strat_id)
        strategy_form.addRow("推薦/版本細節:", self.lbl_strat_version)
        strategy_form.addRow("參數設定:", self.lbl_strat_params)
        strategy_form.addRow("回測/歷史績效:", self.lbl_strat_perf)

        monitor_layout.addWidget(strategy_group)
        monitor_layout.addStretch()

        right_widget.addTab(monitor_tab, "策略與價格監控")

        # Right Tab 6: 生命週期回顧 (Lifecycle Review)
        lifecycle_tab = QWidget()
        lifecycle_layout = QVBoxLayout(lifecycle_tab)
        lifecycle_layout.setContentsMargins(10, 10, 10, 10)
        lifecycle_layout.setSpacing(10)

        lifecycle_group = QGroupBox("Post-trade Attribution / Live vs Research Gap")
        lifecycle_form = QFormLayout(lifecycle_group)
        lifecycle_form.setSpacing(8)

        self.lbl_lifecycle_status = QLabel("-")
        self.lbl_lifecycle_source = QLabel("-")
        self.lbl_lifecycle_execution = QLabel("-")
        self.lbl_lifecycle_signal = QLabel("-")
        self.lbl_lifecycle_market = QLabel("-")
        self.lbl_lifecycle_data_quality = QLabel("-")
        self.lbl_lifecycle_tokens = QLabel("-")
        for label in [
            self.lbl_lifecycle_status,
            self.lbl_lifecycle_source,
            self.lbl_lifecycle_execution,
            self.lbl_lifecycle_signal,
            self.lbl_lifecycle_market,
            self.lbl_lifecycle_data_quality,
            self.lbl_lifecycle_tokens,
        ]:
            label.setWordWrap(True)

        lifecycle_form.addRow("Thesis 狀態:", self.lbl_lifecycle_status)
        lifecycle_form.addRow("來源追溯:", self.lbl_lifecycle_source)
        lifecycle_form.addRow("執行落差:", self.lbl_lifecycle_execution)
        lifecycle_form.addRow("訊號落差:", self.lbl_lifecycle_signal)
        lifecycle_form.addRow("市場體制:", self.lbl_lifecycle_market)
        lifecycle_form.addRow("資料品質:", self.lbl_lifecycle_data_quality)
        lifecycle_form.addRow("摘要 tokens:", self.lbl_lifecycle_tokens)

        lifecycle_layout.addWidget(lifecycle_group)
        lifecycle_layout.addStretch()
        right_widget.addTab(lifecycle_tab, "生命週期回顧")

        # Right Tab 7: 籌碼監控 (Chip Monitor)
        chip_tab = QWidget()
        chip_layout = QVBoxLayout(chip_tab)
        chip_layout.setContentsMargins(10, 10, 10, 10)
        chip_layout.setSpacing(10)

        # 1. 籌碼狀態與風險警告區
        chip_risk_group = QGroupBox("主力籌碼風險警示")
        chip_risk_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        chip_risk_form = QFormLayout(chip_risk_group)
        chip_risk_form.setSpacing(8)

        self.lbl_chip_risk_level = QLabel("-")
        self.lbl_chip_consecutive = QLabel("-")
        self.lbl_chip_net_5d = QLabel("-")
        self.lbl_chip_concentration = QLabel("-")
        self.lbl_chip_reasons = QLabel("-")
        self.lbl_chip_reasons.setWordWrap(True)

        chip_risk_form.addRow("籌碼風險評級:", self.lbl_chip_risk_level)
        chip_risk_form.addRow("連續買賣超天數:", self.lbl_chip_consecutive)
        chip_risk_form.addRow("近 5 日累計淨買賣超:", self.lbl_chip_net_5d)
        chip_risk_form.addRow("主力籌碼集中度:", self.lbl_chip_concentration)
        chip_risk_form.addRow("警示原因:", self.lbl_chip_reasons)

        chip_layout.addWidget(chip_risk_group)

        # 2. 分點買賣明細表
        chip_detail_group = QGroupBox("追蹤分點近 5 日買賣明細 (張)")
        chip_detail_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        chip_detail_layout = QVBoxLayout(chip_detail_group)
        chip_detail_layout.setContentsMargins(6, 6, 6, 6)

        self.lbl_chip_detail_empty = QLabel("目前沒有可顯示的分點明細")
        self.lbl_chip_detail_empty.setWordWrap(True)
        chip_detail_layout.addWidget(self.lbl_chip_detail_empty)

        self.chip_detail_table = QTableView()
        apply_financial_table_style(self.chip_detail_table)
        self.chip_detail_table.setSelectionBehavior(QTableView.SelectRows)
        self.chip_detail_table.horizontalHeader().setStretchLastSection(True)
        self.chip_detail_table.setVisible(False)
        chip_detail_layout.addWidget(self.chip_detail_table)

        chip_layout.addWidget(chip_detail_group)

        # 3. 下鑽詳細主力流向按鈕
        self.btn_drill_down_chip = QPushButton("下鑽詳細主力流向")
        self.btn_drill_down_chip.setProperty("variant", "primary")
        self.btn_drill_down_chip.clicked.connect(self._on_drill_down_chip_clicked)
        chip_layout.addWidget(self.btn_drill_down_chip)
        chip_layout.addStretch(1)

        right_widget.addTab(chip_tab, "籌碼監控")

        # Right Tab 8: 資料稽核 (Data Audit & Isolation)
        audit_tab = QWidget()
        audit_tab.setObjectName("portfolioDataAuditTab")
        audit_layout = QVBoxLayout(audit_tab)
        audit_layout.setContentsMargins(10, 10, 10, 10)
        audit_layout.setSpacing(8)
        audit_group = QGroupBox("帳本隔離與資料稽核口徑")
        audit_group_layout = QVBoxLayout(audit_group)
        audit_group_layout.setSpacing(6)
        self.audit_account_basis_label = QLabel(
            "帳本隔離規則：真實／手動帳、使用者聲明研究帳、Paper 模擬帳各自獨立計價；缺件顯示未知，不補零、不跨帳合併。"
        )
        self.audit_account_basis_label.setObjectName("portfolioAuditAccountBasis")
        self.audit_account_basis_label.setWordWrap(True)
        self.audit_account_basis_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        audit_group_layout.addWidget(self.audit_account_basis_label)
        self.audit_freshness_label = QLabel(
            "此處為帳本隔離說明；逐筆來源、日期與缺漏請至所選帳本的持倉明細，或 Paper 頁展開「來源與完整診斷」。"
        )
        self.audit_freshness_label.setObjectName("portfolioAuditFreshness")
        self.audit_freshness_label.setWordWrap(True)
        self.audit_freshness_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        audit_group_layout.addWidget(self.audit_freshness_label)
        audit_layout.addWidget(audit_group)
        audit_layout.addStretch(1)
        right_widget.addTab(audit_tab, "資料稽核")

        # V2 分區導覽依 widget 身分篩選現有分頁，保留實體物件以免重建頁面或改動服務。
        self._portfolio_detail_tab_widgets = {
            "transactions": history_tab,
            "journal": journal_tab,
            "declared": user_declared_tab,
            "paper": paper_scroll,
            "allocation": self.portfolio_research_scenario_scroll,
            "stress": stress_tab,
            "monitor": monitor_tab,
            "lifecycle": lifecycle_tab,
            "chip": chip_tab,
        }
        self._audit_tab_widget = audit_tab
        self._portfolio_detail_tab_sections = {
            tab_key: section
            for section, tab_keys in self._V2_SECTION_TAB_KEYS.items()
            for tab_key in tab_keys
        }
        self.portfolio_detail_tabs.currentChanged.connect(
            self._on_portfolio_detail_tab_changed
        )

        main_splitter.addWidget(paper_health_group)
        main_splitter.addWidget(right_widget)

        # 日常清單與快覽共享一個響應式工作區；保留
        # QSplitter 自身的 handle 供使用者調整進階證據區，不用 stretch factor 抵銷。
        main_splitter.setSizes([720, 480])
        positions_workspace = QWidget(page_content)
        positions_workspace.setObjectName("portfolioPositionsWorkspace")
        positions_workspace.setMinimumWidth(0)
        positions_workspace.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        positions_workspace_layout = QBoxLayout(
            QBoxLayout.LeftToRight, positions_workspace
        )
        positions_workspace_layout.setContentsMargins(0, 0, 0, 0)
        positions_workspace_layout.setSpacing(10)
        positions_workspace_layout.addWidget(left_widget, 3)
        positions_workspace_layout.addWidget(self.selected_stock_inspector_card, 2)
        self.positions_workspace = positions_workspace
        self.positions_workspace_layout = positions_workspace_layout
        self.manual_positions_list_panel = left_widget
        self.manual_account_panel = positions_workspace

        positions_index = main_layout.indexOf(self.portfolio_focus_summary)
        if positions_index < 0:
            raise RuntimeError("portfolio_focus_summary_missing")
        main_layout.insertWidget(positions_index, positions_workspace)
        # 四組主題導覽列（「交易與覆盤」、「健康與監控」、「情境壓力」、「資料稽核」），不改變 main_splitter 子層結構。
        self.portfolio_detail_group_bar = QFrame(page_content)
        self.portfolio_detail_group_bar.setObjectName("portfolioDetailGroupBar")
        self.portfolio_detail_group_bar.setStyleSheet(
            f"QFrame#portfolioDetailGroupBar {{ background-color: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        group_bar_layout = QGridLayout(self.portfolio_detail_group_bar)
        group_bar_layout.setContentsMargins(6, 4, 6, 4)
        group_bar_layout.setHorizontalSpacing(6)
        group_bar_layout.setVerticalSpacing(4)
        self._detail_group_buttons: dict[str, QPushButton] = {}
        for idx, (gkey, gtitle) in enumerate((
            ("trade_review", "交易與覆盤"),
            ("health_monitor", "健康與監控"),
            ("stress", "情境壓力"),
            ("audit", "資料稽核"),
        )):
            gbtn = QPushButton(gtitle, self.portfolio_detail_group_bar)
            gbtn.setObjectName(f"portfolioDetailGroupBtn_{gkey}")
            gbtn.setCheckable(True)
            gbtn.setMinimumHeight(26)
            gbtn.setMinimumWidth(0)
            gbtn.clicked.connect(lambda _checked=False, k=gkey: self._activate_portfolio_detail_group(k))
            group_bar_layout.addWidget(gbtn, 0, idx)
            group_bar_layout.setColumnStretch(idx, 1)
            self._detail_group_buttons[gkey] = gbtn
        self._detail_group_bar_layout = group_bar_layout
        self._sync_detail_group_availability()
        main_layout.addWidget(self.portfolio_detail_group_bar)
        main_layout.addWidget(main_splitter, 1)
        self._saved_health_drawer: CollapsibleSectionPanel | None = None
        if (
            self.position_health_exact_scope_factory is not None
            and self.saved_health_selection_store is not None
        ):
            self.position_health_saved_panel = PositionHealthSavedPanel(
                reader=self.position_health_read_service,
                scope_factory=self.position_health_exact_scope_factory,
                selection_store=self.saved_health_selection_store,
                parent=self,
            )
            self.position_health_saved_panel.setAccessibleName(
                "已保存 Position Health exact 評估回訪面板"
            )
            saved_health_drawer = CollapsibleSectionPanel(
                "已保存健康評估（Paper 主帳戶快照，展開檢視）",
                collapsed=True,
            )
            saved_health_drawer.setObjectName("portfolioSavedHealthDrawer")
            saved_health_drawer.content_layout.addWidget(self.position_health_saved_panel)
            if self.async_refresh:
                saved_health_drawer.toggle_button.clicked.connect(
                    lambda: self.position_health_saved_panel.reload_persisted_selection()
                    if not saved_health_drawer.is_collapsed() else None
                )
            main_layout.addWidget(saved_health_drawer)
            self._saved_health_drawer = saved_health_drawer
        set_scroll_content_constraints(page_content)
        self._portfolio_advanced_widgets = (
            self.portfolio_detail_tabs,
            self.position_health_table,
            self.position_health_detail_label,
            self.position_detail_group,
            self.btn_import_trades,
            self.btn_add_journal,
            self.btn_clear_all,
        )
        self._apply_portfolio_advanced_visibility()

    def _mount_v2_workspace(self) -> None:
        """重用原 view 與資料服務，將日常持倉、交易與 Paper 健康放進同一層頁籤。"""
        if self._v2_workspace_mounted:
            return
        self._v2_workspace_mounted = True
        tabs = self.portfolio_detail_tabs
        with QSignalBlocker(tabs):
            holdings = QWidget()
            layout = QVBoxLayout(holdings)
            page_layout = self._portfolio_page_layout
            page_layout.removeItem(self.portfolio_dashboard_layout)
            self.portfolio_dashboard_layout.setParent(None)
            summary_strip = QFrame()
            self._holding_summary_strip = summary_strip
            summary_strip.setObjectName("portfolioKpiStrip")
            summary_strip.setStyleSheet(
                f"QFrame#portfolioKpiStrip {{ background: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            for card in self._portfolio_metric_cards:
                card.setMinimumHeight(46)
                card.title_label.setWordWrap(True)
                card.value_label.setWordWrap(True)
                card.value_label.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 14px; font-weight: 700;"
                )
                card.layout().setContentsMargins(8, 4, 8, 4)
                card.setStyleSheet(
                    f"QFrame#portfolioMetricCard {{ background: transparent; "
                    f"border: 0; border-right: 1px solid {MIDNIGHT_ANALYST.border}; }}"
                )
            self.card_invested.title_label.setText("投入金額（毛額）")
            self.card_pnl.title_label.setText("已實現損益（毛額）")
            self.portfolio_dashboard_layout.setContentsMargins(4, 2, 4, 2)
            self.portfolio_dashboard_layout.setSpacing(4)
            summary_strip.setLayout(self.portfolio_dashboard_layout)
            layout.addWidget(summary_strip)
            self.active_positions_summary_label.hide()
            # 選股只分割明細區，快篩、缺價提示與總覽圖維持全寬。
            self._holding_overview = QWidget(holdings)
            overview_layout = QVBoxLayout(self._holding_overview)
            overview_layout.setContentsMargins(0, 0, 0, 0)
            overview_layout.setSpacing(8)
            for widget in (self._holding_search, self.positions_missing_quote_banner, self.portfolio_visual_strip):
                hidden = widget.isHidden()
                overview_layout.addWidget(widget)
                widget.setVisible(not hidden)
            layout.addWidget(self._holding_overview)
            layout.addWidget(self.manual_account_panel)
            layout.addWidget(self.floating_pnl_distribution_group)
            layout.addStretch(1)
            tabs.insertTab(0, holdings, "持倉部位")
            self._portfolio_detail_tab_widgets["holdings"] = holdings

            health = QWidget()
            health_layout = QVBoxLayout(health)
            health_layout.addWidget(self.paper_health_group, 1)
            if self._saved_health_drawer is not None:
                health_layout.addWidget(self._saved_health_drawer)
            self._portfolio_detail_tab_widgets["paper_health"] = health
            self._portfolio_detail_tab_widgets["audit"] = self._audit_tab_widget
            tabs.insertTab(tabs.indexOf(self._portfolio_detail_tab_widgets["paper"]) + 1, health, "持倉健康")
            tabs.setTabText(tabs.indexOf(self._portfolio_detail_tab_widgets["paper"]), "帳戶概覽")
            tabs.setTabText(tabs.indexOf(self._portfolio_detail_tab_widgets["allocation"]), "配置研究")
            tabs.tabBar().moveTab(tabs.indexOf(self._portfolio_detail_tab_widgets["stress"]), 2)
            tabs.setUsesScrollButtons(True)

        self.position_focus_label.hide()
        self._positions_list_title.hide()
        self.btn_stock_research.hide()
        self.selected_stock_inspector_card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.selected_stock_inspector_card.installEventFilter(self)
        self.selected_stock_inspector_card.hide()
        self.positions_workspace_layout.setAlignment(self.manual_positions_list_panel, Qt.AlignTop)
        self.positions_workspace_layout.setAlignment(self.selected_stock_inspector_card, Qt.AlignTop)
        self._inspector_body_layout.setDirection(QBoxLayout.TopToBottom)
        self._inspector_body_layout.setStretch(0, 0)
        self._inspector_body_layout.setStretch(1, 0)
        self.trade_filter_input.show()
        self.trade_filter_apply_btn.show()
        source_panel = CollapsibleSectionPanel("來源與完整數值", collapsed=True)
        source_panel.content_layout.addWidget(self.position_detail_group)
        self._inspector_root.addWidget(source_panel)
        audit_layout = self._audit_tab_widget.layout()
        assert isinstance(audit_layout, QVBoxLayout)
        audit_layout.insertWidget(0, self._paper_evidence_panel)
        self._mount_product_paper_summary()
        self.position_action_layout.removeWidget(self.btn_record_trade)
        fixed_header = QWidget()
        header_layout = QVBoxLayout(fixed_header)
        header_layout.setContentsMargins(12, 8, 12, 2)
        header_layout.setSpacing(5)
        page_layout.removeItem(self.portfolio_title_layout)
        self._v2_header_grid = QGridLayout()
        self._v2_header_grid.setContentsMargins(0, 0, 0, 0)
        self._v2_header_grid.setSpacing(6)
        header_layout.addLayout(self._v2_header_grid)
        header_layout.addWidget(self.portfolio_v2_identity_banner)
        outer_layout = self.layout()
        assert isinstance(outer_layout, QVBoxLayout)
        outer_layout.insertWidget(0, fixed_header)
        self.btn_switch_to_allocation.hide()
        self._paper_overview_intro.hide()
        self.paper_status_cards.hide()
        self.paper_overview_metrics.show()
        self.paper_tools_panel.set_collapsed(True)
        self._paper_overview_layout.addStretch()
        snapshot_model = self.paper_snapshot_table.model()
        self._sync_product_paper_snapshot_layout(snapshot_model is not None and snapshot_model.rowCount() > 0)
        self._render_position_health()
        self.portfolio_account_selector.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.portfolio_account_selector.setMinimumContentsLength(8)
        self.portfolio_account_selector.setItemText(self.portfolio_account_selector.findData("manual"), "手動登錄帳")
        self.portfolio_account_selector.setItemText(self.portfolio_account_selector.findData("user_declared"), "聲明持倉研究")
        selector_view = self.portfolio_account_selector.view()
        if isinstance(selector_view, QListView):
            selector_view.setRowHidden(self.portfolio_account_selector.findData("paper"), True)
        self._holding_full_columns.show()
        self._configure_holding_columns()
        self._apply_positions_filter()

    def _mount_product_paper_summary(self) -> None:
        layout = self._paper_overview_layout
        layout.removeItem(self.paper_workspace_columns)
        self.paper_workspace_columns.setParent(None)
        layout.insertLayout(layout.indexOf(self.paper_tools_panel), self.paper_workspace_columns)
        layout.removeWidget(self.paper_tools_panel)
        layout.addWidget(self.paper_tools_panel)
        self.paper_chart_selector = QComboBox()
        self.paper_chart_selector.setAccessibleName("切換模擬帳圖表")
        self.paper_chart_selector.addItem("淨值走勢", "nav")
        self.paper_chart_selector.addItem("持倉權重", "weights")
        self.paper_chart_selector.currentIndexChanged.connect(self._sync_product_paper_charts)
        self.paper_chart_selector.hide()

        self.paper_chart_switcher = QWidget()
        switcher_layout = QHBoxLayout(self.paper_chart_switcher)
        switcher_layout.setContentsMargins(0, 0, 0, 0)
        switcher_layout.setSpacing(6)
        switcher_label = QLabel("圖表檢視：")
        switcher_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted};")
        switcher_layout.addWidget(switcher_label)
        self._paper_chart_buttons: dict[str, QPushButton] = {}
        for chart_key, label_text in (("nav", "淨值走勢"), ("weights", "持倉權重")):
            btn = QPushButton(label_text)
            btn.setCheckable(True)
            btn.setProperty("variant", "secondary")
            btn.clicked.connect(lambda _checked=False, k=chart_key: self._select_paper_chart(k))
            switcher_layout.addWidget(btn)
            self._paper_chart_buttons[chart_key] = btn
        switcher_layout.addStretch()
        layout.insertWidget(layout.indexOf(self.paper_charts_layout), self.paper_chart_switcher)

        notice = QHBoxLayout()
        self.paper_nav_notice = QLabel()
        self.paper_nav_notice.setWordWrap(True)
        notice.addWidget(self.paper_nav_notice, 1)
        self.paper_open_audit_button = QPushButton("查看資料稽核")
        self.paper_open_audit_button.setProperty("variant", "secondary")
        self.paper_open_audit_button.clicked.connect(lambda: self._set_portfolio_detail_tab("audit"))
        notice.addWidget(self.paper_open_audit_button)
        layout.insertLayout(layout.indexOf(self.paper_overview_metrics) + 1, notice)

        self.paper_readiness_summary_label.hide()
        self.audit_freshness_label.hide()
        evidence = self._paper_evidence_panel.layout()
        assert isinstance(evidence, QVBoxLayout)
        self.paper_audit_overall = QLabel()
        self.paper_audit_overall.setWordWrap(True)
        evidence.insertWidget(0, self.paper_audit_overall)
        grid = QGridLayout()
        grid.setColumnStretch(1, 1)
        self._paper_audit_values: dict[str, QLabel] = {}
        for row, (name, action, action_label, tooltip) in enumerate((
            ("帳戶快照", self.btn_refresh_paper, "重讀全部", "只讀重讀帳戶快照、行情、等權基準、成本帳與週報，不會寫入資料。"),
            ("持倉行情", None, "", ""),
            ("等權基準", self.btn_build_paper_benchmark, "預覽等權基準", self.btn_build_paper_benchmark.toolTip()),
            ("成交成本帳", self.btn_import_paper_fills, "匯入成交 CSV", self.btn_import_paper_fills.toolTip()),
            ("週報", self.btn_refresh_paper_weekly, "計算週報", self.btn_refresh_paper_weekly.toolTip()),
        )):
            name_label = QLabel(name)
            grid.addWidget(name_label, row, 0, Qt.AlignVCenter)
            value = QLabel("未知")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextSelectableByMouse)
            value.setAccessibleName(f"{name}狀態")
            grid.addWidget(value, row, 1)
            self._paper_audit_values[name] = value
            if action is not None:
                button = QPushButton(action_label)
                button.setProperty("variant", "secondary")
                button.setToolTip(tooltip)
                button.clicked.connect(action.click)
                grid.addWidget(button, row, 2)
        evidence.insertLayout(1, grid)
        self._render_product_paper_audit(getattr(self, "_paper_readiness", None))
        weekly = getattr(self, "_paper_weekly_evidence", None)
        if weekly is not None:
            self._render_paper_weekly_evidence(weekly)
        self._sync_product_paper_charts()

    def _layout_v2_header(self) -> None:
        compact = self.width() < 760
        if getattr(self, "_v2_compact_header", None) != compact:
            self._v2_compact_header = compact
            grid = self._v2_header_grid
            title, select, basis, trade, monitor, info = (
                self._portfolio_title, self.portfolio_account_selector, self.account_basis_pill,
                self.btn_record_trade, self._portfolio_monitor_menu_button, self._portfolio_info_button,
            )
            for widget in (title, select, basis, trade, monitor, info):
                self.portfolio_title_layout.removeWidget(widget)
                grid.removeWidget(widget)
            grid.setColumnStretch(2, 1)
            grid.addWidget(title, 0, 0, 1, 2 if compact else 1)
            grid.addWidget(select, 1 if compact else 0, 0 if compact else 1, 1, 3 if compact else 1)
            grid.addWidget(basis, 2 if compact else 0, 0 if compact else 2, 1, 3 if compact else 1)
            grid.addWidget(trade, 1 if compact else 0, 3, 1, 2 if compact else 1)
            grid.addWidget(monitor, 0, 3 if compact else 4)
            grid.addWidget(info, 0, 4 if compact else 5)
        self.account_basis_pill.setVisible(self._current_v2_section == "positions")

    def _sync_v2_workspace_tabs(self, section: str, account: object, tab_key: str) -> None:
        tabs = self.portfolio_detail_tabs
        allowed = self._V2_SECTION_TAB_KEYS[section]
        if getattr(self, "_v2_workspace_mounted", False) and section == "positions":
            if account == "user_declared":
                allowed = ("declared",)
            else:
                allowed = ("holdings", "transactions", "stress")
                if tab_key in ("monitor", "chip"):
                    allowed += (tab_key,)
        for key, widget in self._portfolio_detail_tab_widgets.items():
            index = tabs.indexOf(widget)
            if index >= 0:
                tabs.setTabVisible(index, key in allowed)

    def _apply_portfolio_account_context(self, account: object) -> None:
        """更新既有帳種說明與進階區顯示，不執行帳本操作。"""
        labels = {
            "manual": "目前查看手動登錄帳；未核券商成交。成本為成交毛額，費稅另列；不合併聲明或 Paper 總值。",
            "user_declared": "目前查看聲明研究帳；成本為使用者聲明，估值日期逐列顯示。非成交證明；不合併手動或 Paper 總值。",
            "paper": "目前查看 Paper 模擬帳；估值／成本／turnover 沿原收據，缺件保持未知。非實盤績效；不合併其他帳總值。",
        }
        account_label = labels.get(account) if isinstance(account, str) else None
        self.portfolio_account_context_label.setText(
            account_label or "帳本未知；不能判讀總值。"
        )
        if hasattr(self, "account_basis_pill"):
            basis_map = {
                "manual": "手動登錄・未同步券商｜毛額未扣費稅",
                "user_declared": "口徑：使用者聲明研究帳（未核成交）｜未知不填 0",
                "paper": "口徑：Paper 模擬帳（依原收據）｜未知不填 0",
            }
            self.account_basis_pill.setText(
                basis_map.get(account, "口徑：帳本未知｜未知不填 0")
                if isinstance(account, str)
                else "口徑：帳本未知｜未知不填 0"
            )
        self._toggle_advanced_portfolio(
            self._v2_section_enabled or account != "manual"
        )

    def _select_portfolio_account(self, _index: int = 0) -> None:
        """只切換既有分帳工作區，不讀取或寫入另一帳的資料。"""

        account = self.portfolio_account_selector.currentData()
        if self._v2_section_enabled and not self._v2_section_transition:
            section = "paper" if account == "paper" else "positions"
            preferred_tab = {
                "user_declared": "declared",
                "paper": "paper",
            }.get(account)
            self._activate_v2_section(
                section,
                account=account,
                preferred_tab=preferred_tab,
            )
            return

        self._apply_portfolio_account_context(account)
        if not self._v2_section_enabled and account != "manual":
            target_key = "declared" if account == "user_declared" else "paper"
            self._set_portfolio_detail_tab(target_key)

    def select_v2_section(self, section: str, *, defer_sync: bool = False) -> bool:
        """選取 V2 投資分區，沿用既有子頁並依分區隱藏其他頁。"""

        account_by_section = {
            "positions": "manual",
            "paper": "paper",
            "journal": "manual",
        }
        if section not in self._V2_SECTION_TAB_KEYS:
            return False
        return self._activate_v2_section(
            section,
            account=account_by_section[section],
            defer_sync=defer_sync,
        )

    def _activate_v2_section(
        self,
        section: str,
        *,
        account: object,
        preferred_tab: str | None = None,
        defer_sync: bool = False,
    ) -> bool:
        allowed_keys = self._V2_SECTION_TAB_KEYS.get(section)
        if not allowed_keys:
            return False

        self._v2_section_enabled = True
        self._v2_section_transition = True
        try:
            mount = getattr(self, "_mount_v2_workspace", None)
            if callable(mount):
                mount()
            account_index = self.portfolio_account_selector.findData(account)
            if (
                account_index >= 0
                and self.portfolio_account_selector.currentIndex() != account_index
            ):
                previous_blocked = self.portfolio_account_selector.blockSignals(True)
                try:
                    self.portfolio_account_selector.setCurrentIndex(account_index)
                finally:
                    self.portfolio_account_selector.blockSignals(previous_blocked)

            self._current_v2_section = section
            tab_key = preferred_tab
            if tab_key not in allowed_keys:
                tab_key = self._last_v2_tab_by_section.get(section)
            if tab_key not in allowed_keys:
                tab_key = allowed_keys[0]
            if section == "positions":
                if account == "user_declared":
                    tab_key = "declared"
                elif tab_key == "declared":
                    tab_key = "holdings"
            # Avoid a top-level layout pass per header control and account card.
            scroll = getattr(self, "portfolio_advanced_scroll", None)
            page = scroll.widget() if scroll is not None else None
            batch = (
                page is not None and page.isVisible()
                and section == "positions" and account == "manual"
                and self.manual_account_panel.isHidden()
            )
            if batch:
                page.hide()
            # 頁首已移出捲動區。切換帳戶時合併標題、選單、交易鈕的版面計算。
            header = self._v2_header_grid.parentWidget() if batch and hasattr(self, "_v2_header_grid") else None
            header_layout = header.layout() if header is not None else None
            suspend_header = header_layout is not None and header_layout.isEnabled()
            try:
                if suspend_header and header_layout is not None:
                    header_layout.setEnabled(False)
                PortfolioView._sync_v2_workspace_tabs(self, section, account, tab_key)
                self._apply_portfolio_account_context(account)
            finally:
                if suspend_header and header_layout is not None:
                    header_layout.setEnabled(True)
                    header_layout.invalidate()
                if batch:
                    page.show()
            sync_groups = getattr(self, "_sync_detail_group_availability", None)
            if callable(sync_groups):
                sync_groups()
            if tab_key is None or not self._set_portfolio_detail_tab(tab_key):
                return False
            self._last_v2_tab_by_section[section] = tab_key
            self._set_v2_identity_banner(section, account)
            if hasattr(self, "_set_portfolio_splitter_default_sizes"):
                self._set_portfolio_splitter_default_sizes()
            if getattr(self, "_v2_workspace_mounted", False):
                QTimer.singleShot(0, self, lambda: self._apply_responsive_layout(force=True))
            self.v2SectionChanged.emit(section)
            return True
        finally:
            self._v2_section_transition = False
            if getattr(self, "async_refresh", False) and not defer_sync:
                self._sync_secondary_tab()

    def _set_v2_identity_banner(self, section: str, account: object) -> None:
        if section == "paper":
            text = "Paper 模擬｜不會下單"
            current = self.portfolio_detail_tabs.currentWidget()
            allocation = self._portfolio_detail_tab_widgets.get("allocation")
            result = getattr(self, "_paper_readiness", None)
            if allocation is not None and current is allocation:
                text = "配置研究｜依選定的原封存帳本與快照。"
            elif result is not None and result.latest_snapshot_date and current is not self._portfolio_detail_tab_widgets.get("paper"):
                account_id = getattr(self.paper_readiness_service, "portfolio_id", None)
                text += f"　{account_id or '帳戶未知'}｜快照日 {result.latest_snapshot_date}"
        elif section == "journal":
            text = "研究紀錄與覆盤：Journal／生命週期研究，不代表手動持倉或 Paper 帳本。"
        elif account == "user_declared":
            text = "使用者聲明研究帳，未與券商同步；不代表成交證明或手動持倉。"
        else:
            text = "手動紀錄持倉，未與券商同步"
        if section == "paper":
            border_style = f"1px solid {MIDNIGHT_ANALYST.accent}"
            bg_style = "rgba(79, 183, 229, 0.10)"
        elif account == "user_declared":
            border_style = f"1px solid {MIDNIGHT_ANALYST.status_warning}"
            bg_style = "rgba(246, 180, 75, 0.10)"
        else:
            border_style = f"1px solid {MIDNIGHT_ANALYST.border}"
            bg_style = MIDNIGHT_ANALYST.surface_2
        self.portfolio_v2_identity_banner.setText(text)
        self.portfolio_v2_identity_banner.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background-color: {bg_style}; "
            f"border: {border_style}; "
            "border-radius: 6px; padding: 4px 8px; font-weight: 600;"
        )
        self.portfolio_v2_identity_banner.setVisible(section != "positions" or account != "manual")

    def _set_portfolio_detail_tab(self, tab_key: str) -> bool:
        if tab_key == "audit":
            widget = getattr(self, "_audit_tab_widget", None)
        else:
            widget = self._portfolio_detail_tab_widgets.get(tab_key)
        if widget is None or self.portfolio_detail_tabs.indexOf(widget) < 0:
            return False
        idx = self.portfolio_detail_tabs.indexOf(widget)
        if idx >= 0 and not self.portfolio_detail_tabs.isTabVisible(idx):
            self.portfolio_detail_tabs.setTabVisible(idx, True)
        self.portfolio_detail_tabs.setCurrentWidget(widget)
        sync = getattr(self, "_sync_detail_group_buttons", None)
        if callable(sync):
            sync(tab_key)
        return True

    def _activate_portfolio_detail_group(self, group_key: str) -> None:
        account = (
            self.portfolio_account_selector.currentData()
            if hasattr(self, "portfolio_account_selector")
            else "manual"
        )
        if group_key == "trade_review":
            if account == "user_declared":
                target = "declared"
            elif getattr(self, "_current_v2_section", None) == "journal":
                target = "journal"
            else:
                target = "transactions"
        elif group_key == "health_monitor":
            target = "monitor"
        elif group_key == "stress":
            target = "stress"
        elif group_key == "audit":
            target = "audit"
        else:
            return
        if self._v2_section_enabled and target != "audit":
            allowed = self._V2_SECTION_TAB_KEYS.get(self._current_v2_section, ())
            if target not in allowed:
                return
        self._set_portfolio_detail_tab(target)

    def _sync_detail_group_buttons(self, tab_key: str | None) -> None:
        buttons = getattr(self, "_detail_group_buttons", None)
        if not buttons:
            return
        group_map = {
            "transactions": "trade_review",
            "journal": "trade_review",
            "declared": "trade_review",
            "monitor": "health_monitor",
            "chip": "health_monitor",
            "lifecycle": "health_monitor",
            "stress": "stress",
            "audit": "audit",
        }
        active_group = group_map.get(tab_key or "", "")
        for gkey, btn in buttons.items():
            btn.setChecked(gkey == active_group)

    def _sync_detail_group_availability(self) -> None:
        """不因點選分組而暗中切換至另一分帳。"""
        buttons = getattr(self, "_detail_group_buttons", {})
        if not self._v2_section_enabled:
            for button in buttons.values():
                button.setEnabled(True)
            return
        allowed = self._V2_SECTION_TAB_KEYS.get(self._current_v2_section, ())
        targets = {
            "trade_review": any(key in allowed for key in ("transactions", "journal", "declared")),
            "health_monitor": "monitor" in allowed,
            "stress": "stress" in allowed,
            "audit": True,
        }
        for key, button in buttons.items():
            button.setEnabled(targets.get(key, False))
            button.setToolTip("" if button.isEnabled() else "此功能位於其他投資分區，請先使用主導覽切換。")

    def _on_portfolio_detail_tab_changed(self, index: int) -> None:
        if getattr(self, "async_refresh", False) and not self._v2_section_transition:
            self._sync_secondary_tab()
        if index >= 0 and hasattr(self, "portfolio_detail_tabs"):
            widget = self.portfolio_detail_tabs.widget(index)
            sync = getattr(self, "_sync_detail_group_buttons", None)
            if widget is getattr(self, "_audit_tab_widget", None) and not self._v2_section_enabled:
                if callable(sync):
                    sync("audit")
                return
            current_key = next(
                (
                    key
                    for key, candidate in self._portfolio_detail_tab_widgets.items()
                    if candidate is widget
                ),
                None,
            )
            if callable(sync):
                sync(current_key)
        if not self._v2_section_enabled or self._v2_section_transition or index < 0:
            return
        widget = self.portfolio_detail_tabs.widget(index)
        tab_key = next(
            (
                key
                for key, candidate in self._portfolio_detail_tab_widgets.items()
                if candidate is widget
            ),
            None,
        )
        if tab_key is None:
            return
        section = self._portfolio_detail_tab_sections.get(tab_key)
        if section is None:
            return
        if section != self._current_v2_section:
            account = {
                "paper": "paper",
                "paper_health": "paper",
                "allocation": "paper",
                "audit": "paper",
                "declared": "user_declared",
            }.get(tab_key, "manual")
            self._activate_v2_section(
                section,
                account=account,
                preferred_tab=tab_key,
            )
            return
        self._last_v2_tab_by_section[section] = tab_key
        if getattr(self, "_v2_workspace_mounted", False):
            with QSignalBlocker(self.portfolio_detail_tabs):
                self._sync_v2_workspace_tabs(
                    section, self.portfolio_account_selector.currentData(), tab_key
                )
            self._set_v2_identity_banner(section, self.portfolio_account_selector.currentData())
            QTimer.singleShot(0, self, lambda: self._apply_responsive_layout(force=True))
        if hasattr(self, "_set_portfolio_splitter_default_sizes"):
            self._set_portfolio_splitter_default_sizes()

    def _toggle_advanced_portfolio(self, expanded: bool) -> None:
        """切換持倉進階工作區；不改變任何既有資料或 identity。"""

        self._advanced_details_visible = bool(expanded)
        self.toggle_advanced_portfolio_btn.blockSignals(True)
        self.toggle_advanced_portfolio_btn.setChecked(bool(expanded))
        self.toggle_advanced_portfolio_btn.blockSignals(False)
        self._apply_portfolio_advanced_visibility()
        if not getattr(self, "_v2_section_transition", False):
            self._sync_secondary_tab()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if getattr(self, "_preserve_state_on_next_show", False):
            self._preserve_state_on_next_show = False
            self._defer_show_sync_until_refresh = False
            self._visible_secondary_tab = self._current_secondary_tab()
            return
        if getattr(self, "_defer_show_sync_until_refresh", False):
            self._defer_show_sync_until_refresh = False
            return
        self._sync_secondary_tab()

    def hideEvent(self, event) -> None:
        self._leave_secondary_tab()
        self._discard_pending_position_health_focus("已離開持倉頁")
        super().hideEvent(event)

    def _current_secondary_tab(self) -> str | None:
        if not self.async_refresh or self._closing or not self.isVisible():
            return None
        if not self._v2_section_enabled and not self._advanced_details_visible:
            return None
        widget = self.portfolio_detail_tabs.currentWidget()
        if widget is self._audit_tab_widget:
            return "audit"
        return next((key for key, page in self._portfolio_detail_tab_widgets.items() if page is widget), None)

    def _sync_secondary_tab(self) -> None:
        if self._v2_section_transition:
            return
        tab = self._current_secondary_tab()
        if tab == self._visible_secondary_tab:
            return
        if self._visible_secondary_tab is not None:
            self._discard_pending_position_health_focus("已切換持倉分頁")
        self._leave_secondary_tab()
        self._visible_secondary_tab = tab
        if tab is not None:
            from ui_qt import perf_trace
            perf_trace.count("portfolio_sync_secondary_tab")
            perf_trace.count(f"portfolio_secondary_tab:{tab}")
        if tab == "transactions":
            self._load_trades_history()
        elif tab == "journal":
            self._load_journal_entries()
        elif tab == "declared":
            self.user_declared_research_widget.refresh_research()
        elif tab in ("paper", "audit"):
            self._refresh_paper_account()
        elif tab == "paper_health":
            self._load_position_health()
        elif tab == "stress":
            self._load_stress_history()
            self._load_stress_lab(portfolio=self._last_portfolio_dto)
        elif tab in ("monitor", "chip", "lifecycle"):
            self._update_monitoring_tab(self._last_portfolio_dto)

    def _leave_secondary_tab(self) -> None:
        if not self.async_refresh:
            return
        if self._visible_secondary_tab == "transactions":
            self._cancel_trade_history_requests()
            self._trade_history_applied_filter = None
        elif self._visible_secondary_tab == "declared":
            # 分點及研究紀錄返回前，restore_origin_state 仍須比對原列與修訂版。
            host = self.window()
            if getattr(host, "_opening_broker_origin", False) or getattr(host, "_opening_portfolio_timeline", False):
                self.user_declared_research_widget.cancel_refresh(preserve_rows=True)
            else:
                self.user_declared_research_widget.cancel_refresh()
        self._visible_secondary_tab = None
        keys = set(self._section_reads) | {
            running_key for running_key, _ in self._section_workers.values()
        }
        for key in tuple(keys):
            self._cancel_section_read(key)

    def _queue_section_read(
        self,
        key: str,
        read: Callable[[], object],
        render: Callable[[Any], None],
        show_error: Callable[[str], None],
    ) -> None:
        if self._closing:
            return
        self._cancel_section_read(key)
        self._section_reads[key] = _PortfolioSectionRead(read, render, show_error)
        if not any(running_key == key for running_key, _ in self._section_workers.values()):
            self._start_section_read(key)

    def _cancel_section_read(self, key: str) -> None:
        self._section_reads.pop(key, None)
        for worker, (running_key, _) in tuple(self._section_workers.items()):
            if running_key == key:
                try:
                    worker.cancel(cooperative=True, wait=False)
                except RuntimeError:
                    self._section_workers.pop(worker, None)

    def _start_section_read(self, key: str) -> None:
        if self._closing:
            return
        request = self._section_reads.get(key)
        if request is None:
            return
        worker = TaskWorker(request.read)
        self._section_workers[worker] = (key, request)
        worker.finished.connect(self._on_section_read_result)
        worker.error.connect(self._on_section_read_error)
        worker.native_thread_finished.connect(self._on_section_read_stopped)
        try:
            worker.start()
        except Exception as exc:  # noqa: BLE001 - 啟動失敗也須清除讀取中狀態
            self._section_workers.pop(worker, None)
            self._section_reads.pop(key, None)
            try:
                worker.deleteLater()
            except RuntimeError:
                pass
            if not self._closing:
                request.show_error(str(exc))

    def _current_section_read(self) -> _PortfolioSectionRead | None:
        worker = self.sender()
        if self._closing or not isinstance(worker, TaskWorker):
            return None
        running = self._section_workers.get(worker)
        if running is None:
            return None
        key, request = running
        if self._section_reads.get(key) is not request:
            return None
        self._section_reads.pop(key)
        return request

    @Slot(object)
    def _on_section_read_result(self, result: object) -> None:
        request = self._current_section_read()
        if request is not None:
            try:
                request.render(result)
            except Exception as exc:  # noqa: BLE001 - 呈現錯誤同樣進入該分頁的失敗狀態
                request.show_error(str(exc))

    @Slot(str)
    def _on_section_read_error(self, message: str) -> None:
        request = self._current_section_read()
        if request is not None:
            request.show_error(message)

    @Slot()
    def _on_section_read_stopped(self) -> None:
        worker = self.sender()
        if not isinstance(worker, TaskWorker):
            return
        running = self._section_workers.pop(worker, None)
        try:
            worker.deleteLater()
        except RuntimeError:
            pass
        if self._closing:
            return
        if running is not None:
            key, request = running
            if self._section_reads.get(key) is request:
                self._section_reads.pop(key, None)
            self._start_section_read(key)

    def _apply_portfolio_advanced_visibility(self) -> None:
        """維持日常首屏精簡，讓完整研究資料由明確入口展開。"""

        expanded = bool(getattr(self, "_advanced_details_visible", False))
        manual = self.portfolio_account_selector.currentData() == "manual"
        product = self._v2_workspace_mounted
        section = self._current_v2_section
        if product:
            self._portfolio_title.setText({
                "positions": "持倉管理", "paper": "模擬帳與配置", "journal": "覆盤日誌",
            }.get(section or "", "持倉管理"))
            self._portfolio_account_label.hide()
            self.portfolio_account_selector.setVisible(section == "positions")
            self.account_basis_pill.setVisible(section == "positions")
            self._portfolio_monitor_menu_button.setVisible(section == "positions" and manual)
            self.btn_record_trade.setVisible(section == "positions" and manual)
            self.portfolio_refresh_status_label.setVisible(section == "positions" and manual)
            self.toggle_advanced_portfolio_btn.hide()
        if hasattr(self, "portfolio_detail_group_bar"):
            self.portfolio_detail_group_bar.setVisible(expanded and not product)
        for widget in (
            self.card_net_val, self.card_invested, self.card_pnl, self.card_positions,
            self.floating_pnl_distribution_group,
            self.manual_account_panel,
        ):
            widget.setVisible(manual)
        self.active_positions_summary_label.setVisible(manual and not product)
        for widget in getattr(self, "_portfolio_advanced_widgets", ()):
            widget.setVisible(expanded)
        if hasattr(self, "paper_health_group"):
            v2_allows_health = (
                (not getattr(self, "_v2_section_enabled", False))
                or getattr(self, "_current_v2_section", None) == "paper"
            )
            self.paper_health_group.setVisible(
                expanded
                and self.portfolio_account_selector.currentData() != "user_declared"
                and v2_allows_health
            )
            self.paper_health_group.setSizePolicy(
                QSizePolicy.Expanding, QSizePolicy.Preferred
            )
        if hasattr(self, "portfolio_focus_summary"):
            # 進階正文保留一行脈絡摘要；完整日常摘要仍可用同一切換鈕返回，
            # Paper blocker／評估原因則固定留在正文健康區，不因精簡首屏而消失。
            self.portfolio_focus_summary.setVisible(
                not product and not expanded and manual
            )
        if hasattr(self, "portfolio_compact_context_label"):
            self.portfolio_compact_context_label.setVisible(not product and expanded and manual)
        if hasattr(self, "toggle_advanced_portfolio_btn"):
            self.toggle_advanced_portfolio_btn.setText(
                "隱藏進階：交易歷史／日誌／模擬持倉／壓力測試"
                if expanded
                else "顯示進階：交易歷史／日誌／模擬持倉／壓力測試"
            )
        if hasattr(self, "portfolio_advanced_scroll"):
            self.portfolio_advanced_scroll.updateGeometry()
            self.portfolio_advanced_scroll.widget().adjustSize()
            # 持倉操作列已獨立於 splitter；進階切換也須立即更新操作列方向。
            self._apply_responsive_layout(force=True)
            if self.width() > 0 and not self._portfolio_splitter_user_resized:
                QTimer.singleShot(
                    0, self, self._restore_portfolio_splitter_default_sizes
                )

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().resizeEvent(event)
        self._apply_responsive_layout()

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt override
        if watched is getattr(self, "selected_stock_inspector_card", None) and event.type() == QEvent.Type.Resize:
            self._reflow_inspector_actions()
        return super().eventFilter(watched, event)

    def _on_portfolio_splitter_moved(self, _position: int, _index: int) -> None:
        """記住使用者調整進階證據區的比例，後續 resize 不覆寫該選擇。"""

        if not self._portfolio_programmatic_splitter_update:
            self._portfolio_splitter_user_resized = True
            # 拖曳後保留整頁響應式配置，不重設進階區比例。
            self._apply_responsive_layout(force=True)

    def _restore_portfolio_splitter_default_sizes(self) -> None:
        """進階正文完成 layout 後補套一次健康與詳細頁籤的初始比例。"""

        if (
            self._portfolio_splitter_user_resized
            or self.main_splitter.orientation() != Qt.Horizontal
            or self.main_splitter.width() <= 0
        ):
            return
        self._set_portfolio_splitter_default_sizes()

    def _set_portfolio_splitter_default_sizes(self) -> None:
        """首次顯示／方向切換時套用比例；不在一般 resize 重設使用者拖曳。"""

        if self._v2_workspace_mounted or self._portfolio_splitter_user_resized:
            return
        if self.main_splitter.orientation() == Qt.Horizontal:
            total = self.main_splitter.width()
            if total > 1:
                current_widget = self.portfolio_detail_tabs.currentWidget()
                stress_widget = self._portfolio_detail_tab_widgets.get("stress")
                is_stress = current_widget is stress_widget
                is_paper = current_widget in (
                    self._portfolio_detail_tab_widgets.get("paper"),
                    self._portfolio_detail_tab_widgets.get("allocation"),
                )
                first_ratio = 0.30 if is_stress or is_paper else 0.60
                first_minimum = 240 if is_stress or is_paper else 360
                first = max(first_minimum, round(total * first_ratio))
                first = min(first, max(1, total - 240))
                sizes = [first, max(1, total - first)]
            else:
                sizes = [720, 480]
        else:
            total = self.main_splitter.height()
            if total > 1:
                first = round(total * 0.43)
                sizes = [max(1, first), max(1, total - first)]
            else:
                sizes = [460, 620]
        self._portfolio_programmatic_splitter_update = True
        try:
            self.main_splitter.setSizes(sizes)
        finally:
            self._portfolio_programmatic_splitter_update = False

    def _apply_responsive_layout(self, *, force: bool = False) -> None:
        """依整頁寬度調整區塊與按鈕方向，避免窄版操作文字被切掉。"""
        if not hasattr(self, "main_splitter"):
            return
        self._arrange_portfolio_dashboard()
        if self._v2_workspace_mounted:
            self._layout_v2_header()
            condensed_columns = self.width() < 535
            if getattr(self, "_condensed_holding_columns", None) != condensed_columns:
                self._condensed_holding_columns = condensed_columns
                self._configure_holding_columns()
        title_direction = QBoxLayout.TopToBottom if self.width() < 700 else QBoxLayout.LeftToRight
        if self.portfolio_title_layout.direction() != title_direction:
            self.portfolio_title_layout.setDirection(title_direction)
        narrow = self.width() < 900
        if hasattr(self, "_detail_group_bar_layout") and hasattr(self, "_detail_group_buttons"):
            cols = 2 if self.width() < 600 else 4
            if getattr(self, "_detail_group_bar_cols", None) != cols:
                self._detail_group_bar_cols = cols
                for idx, btn in enumerate(self._detail_group_buttons.values()):
                    self._detail_group_bar_layout.addWidget(btn, idx // cols, idx % cols)
                for col_idx in range(4):
                    self._detail_group_bar_layout.setColumnStretch(col_idx, 1 if col_idx < cols else 0)
        if hasattr(self, "paper_workspace_columns"):
            paper_direction = (
                QBoxLayout.TopToBottom if self.portfolio_detail_tabs.width() < 850
                else QBoxLayout.LeftToRight
            )
            if self.paper_workspace_columns.direction() != paper_direction:
                self.paper_workspace_columns.setDirection(paper_direction)
            self.paper_charts_layout.setDirection(paper_direction)
            if self._v2_workspace_mounted:
                self._sync_product_paper_charts()
        desired_orientation = Qt.Vertical if narrow else Qt.Horizontal
        orientation_changed = self.main_splitter.orientation() != desired_orientation
        if orientation_changed:
            self.main_splitter.setOrientation(desired_orientation)
        initialize_splitter = (
            not self._portfolio_splitter_initialized
            or orientation_changed
        )
        if initialize_splitter and not self._portfolio_splitter_user_resized:
            self._set_portfolio_splitter_default_sizes()
        self._portfolio_splitter_initialized = True
        # 持倉區是全寬直列；展開進階後操作較多，中等寬度仍直列，避免按鈕文字被擠壓。
        if self._v2_workspace_mounted:
            action_narrow = self.width() < 680
        else:
            action_narrow = narrow or (
                bool(getattr(self, "_advanced_details_visible", False))
                and self.manual_positions_list_panel.width() < 1100
            )
        if hasattr(self, "_inspector_action_layout"):
            self._reflow_inspector_actions()
        if hasattr(self, "_secondary_actions_layout"):
            self._reflow_secondary_actions()
        if hasattr(self, "_paper_research_btn_grid"):
            self._reflow_paper_research_actions()
        if hasattr(self, "_user_declared_actions_layout"):
            ud_w = self.user_declared_research_widget.width() or self.width()
            self._user_declared_actions_layout.setDirection(
                QBoxLayout.TopToBottom if ud_w < 520 else QBoxLayout.LeftToRight
            )
        if (
            not force
            and not orientation_changed
            and narrow == self._portfolio_narrow
            and action_narrow == self._portfolio_action_narrow
        ):
            self.positions_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
            return
        self._portfolio_narrow = narrow
        self._portfolio_action_narrow = action_narrow
        self.position_action_layout.setDirection(
            QBoxLayout.TopToBottom if action_narrow else QBoxLayout.LeftToRight
        )
        for layout in (
            self.history_filter_layout,
            self.trade_action_layout,
        ):
            layout.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)
        if initialize_splitter and not self._portfolio_splitter_user_resized:
            # 讓進階健康與詳細頁籤在寬版仍維持合理初始比例。
            self._set_portfolio_splitter_default_sizes()
        # 持倉表欄位包含來源、快照與 identity 欄；全寬仍可能不足以顯示末欄。
        # 保留水平捲動讓欄位可達，避免 AlwaysOff 造成資料被裁切。
        self.positions_table.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        if hasattr(self, "_inspector_body_layout"):
            self._reflow_inspector_actions()
            self._inspector_body_layout.setDirection(
                QBoxLayout.TopToBottom if narrow or self._v2_workspace_mounted else QBoxLayout.LeftToRight
            )
        if hasattr(self, "positions_workspace_layout"):
            self.positions_workspace_layout.setDirection(
                QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight
            )
            self._sync_holding_detail_visibility()
            columns = 3 if self.width() < 560 else 6
            if getattr(self, "_holding_filter_columns", None) != columns:
                self._holding_filter_columns = columns
                widgets = (*self._positions_filter_buttons.values(), self.positions_filter_count_label)
                for index, widget in enumerate(widgets):
                    self._holdings_filter_layout.addWidget(widget, index // columns, index % columns)

    def _set_positions_filter_mode(self, mode: str) -> None:
        self._positions_filter_mode = mode
        if hasattr(self, "_positions_filter_buttons"):
            btn = self._positions_filter_buttons.get(mode)
            if btn is not None and not btn.isChecked():
                btn.setChecked(True)
        self._apply_positions_filter()

    def _apply_positions_filter(self, *_args: Any) -> None:
        """依關鍵字與損益／報價狀態篩選 positions_table 顯示列，不修改 model 資料。"""

        if not hasattr(self, "positions_table") or not self.positions_model:
            return
        df = self.positions_model.getDataFrame()
        total = len(df)
        if total == 0 or (total == 1 and str(df.iloc[0].get("證券代號", "")) == "-"):
            self._holding_pnl_delegate.set_values(())
            if hasattr(self, "positions_missing_quote_banner"):
                self.positions_missing_quote_banner.hide()
            if self._v2_section_enabled:
                self._update_positions_filter_counts({}, total=0)
            if hasattr(self, "positions_filter_count_label"):
                self.positions_filter_count_label.setText("")
            return
        query = (
            self.positions_filter_input.text().strip().lower()
            if hasattr(self, "positions_filter_input")
            else ""
        )
        mode = getattr(self, "_positions_filter_mode", "all")
        visible = 0
        pnl_values = []
        filter_counts = dict.fromkeys(("profit", "loss", "flat", "unknown"), 0)
        for row in range(total):
            series = df.iloc[row]
            code = str(series.get("證券代號", "") or "")
            name = str(series.get("證券名稱", "") or "")
            pnl = self._current_position_pnl(
                series.get("_quote_freshness_status"),
                series.get("行情資料日"),
                series.get("目前價格"),
                series.get("未實現損益（毛額，未扣費稅）"),
            )
            pnl_values.append(pnl)
            pnl_category = "unknown" if pnl is None else (
                "profit" if pnl > 0 else "loss" if pnl < 0 else "flat"
            )
            filter_counts[pnl_category] += 1
            matches_query = (not query) or (query in code.lower()) or (query in name.lower())
            matches_mode = mode in ("all", pnl_category)
            show_row = matches_query and matches_mode
            self.positions_table.setRowHidden(row, not show_row)
            if show_row:
                visible += 1
        if hasattr(self, "positions_filter_count_label"):
            self.positions_filter_count_label.setText(f"顯示 {visible}/{total} 檔")
        self._holding_pnl_delegate.set_values(pnl_values)
        self.positions_table.viewport().update()
        if self._v2_section_enabled:
            self._update_positions_filter_counts(filter_counts, total)
        if hasattr(self, "positions_missing_quote_banner"):
            missing_count = filter_counts.get("unknown", 0)
            if missing_count > 0:
                self.positions_missing_quote_label.setText(
                    f"◆ 注意：目前有 {missing_count} 檔持倉缺少當期報價或日期未核實，整戶市值暫顯示未知。"
                )
                self.positions_missing_quote_btn.setText(
                    "顯示全部" if mode == "unknown" else f"只看缺行情 ({missing_count}) →"
                )
                self.positions_missing_quote_banner.show()
            else:
                self.positions_missing_quote_banner.hide()
        selection = self.positions_table.selectionModel()
        if selection is not None and any(
            self.positions_table.isRowHidden(index.row()) for index in selection.selectedRows()
        ):
            selection.clearSelection()
            self.selected_stock_code = ""
            if hasattr(self, "btn_stock_research"):
                self.btn_stock_research.setEnabled(False)
            if hasattr(self, "btn_broker_research"):
                self.btn_broker_research.setEnabled(False)
            if hasattr(self, "btn_timeline_research"):
                self.btn_timeline_research.setEnabled(False)
            self._render_selected_position_presentation()

    def _toggle_missing_quote_filter(self) -> None:
        current = getattr(self, "_positions_filter_mode", "all")
        self._set_positions_filter_mode("all" if current == "unknown" else "unknown")

    def _update_positions_filter_counts(self, counts: dict[str, int], total: int) -> None:
        for key, label in (
            ("all", "全部"), ("profit", "獲利"), ("loss", "虧損"),
            ("flat", "持平"), ("unknown", "未知／缺價"),
        ):
            self._positions_filter_buttons[key].setText(
                f"{label} {total if key == 'all' else counts.get(key, 0)}"
            )

    def _configure_holding_columns(self, _checked: bool = False) -> None:
        if not self._v2_workspace_mounted or self.positions_model is None:
            return
        pnl_name = "未實現損益（毛額，未扣費稅）"
        columns = self.positions_model._visible_columns
        if pnl_name not in columns:
            return
        header = self.positions_table.horizontalHeader()
        inspector_open = (
            hasattr(self, "selected_stock_inspector_card")
            and not self.selected_stock_inspector_card.isHidden()
        )
        if self.width() < 535:
            compact_columns = {"證券代號": 70, "證券名稱": 86, pnl_name: 138}
        elif inspector_open and self.width() < 1350:
            compact_columns = {
                "證券代號": 76, "證券名稱": 110, "目前價格": 76, pnl_name: 175,
            }
        else:
            compact_columns = {
                "證券代號": 88, "證券名稱": 102, "持有股數": 80,
                "目前價格": 82, pnl_name: 220, "行情資料日": 105,
            }
        show_all = self._holding_full_columns.isChecked()
        for logical, name in enumerate(columns):
            self.positions_table.setColumnHidden(logical, not show_all and name not in compact_columns)
        order = (
            (*compact_columns, "行情日期狀態")
            if "行情日期狀態" not in compact_columns
            else tuple(compact_columns)
        )
        for visual, name in enumerate(order):
            logical = columns.index(name)
            header.moveSection(header.visualIndex(logical), visual)
        if not show_all:
            for name, width in compact_columns.items():
                self.positions_table.setColumnWidth(columns.index(name), width)
        pnl_column = columns.index(pnl_name)
        self.positions_table.setItemDelegateForColumn(pnl_column, self._holding_pnl_delegate)
        if show_all:
            self.positions_table.setColumnWidth(
                pnl_column, max(215, self.positions_table.columnWidth(pnl_column)),
            )

    def _return_to_holding_list(self) -> None:
        self._show_narrow_holding_detail = False
        self._sync_holding_detail_visibility()
        self.positions_table.setFocus()
        self.portfolio_advanced_scroll.verticalScrollBar().setValue(self._holding_list_scroll_value)

    def _sync_holding_detail_visibility(self) -> None:
        if not self._v2_workspace_mounted:
            return
        narrow = self.width() < 900
        has_selection = self._selected_position_for_current_row() is not None
        showing_detail = narrow and self._show_narrow_holding_detail and has_selection
        self.selected_stock_inspector_card.setMinimumWidth(0 if narrow else 390)
        self.manual_positions_list_panel.setVisible(not showing_detail)
        self.selected_stock_inspector_card.setVisible(has_selection and (not narrow or showing_detail))
        self._holding_back_button.setVisible(showing_detail)
        manual = self.portfolio_account_selector.currentData() == "manual"
        for widget in (
            self._holding_summary_strip, self._holding_overview, self.floating_pnl_distribution_group,
        ):
            widget.setVisible(manual and not showing_detail)
        self._configure_holding_columns()

    @staticmethod
    def _to_finite_decimal(value: object) -> Decimal | None:
        if value is None or isinstance(value, bool):
            return None
        try:
            dec = value if isinstance(value, Decimal) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return None
        if not dec.is_finite():
            return None
        return dec

    @classmethod
    def _current_position_pnl(
        cls, status: object, raw_date: object, raw_price: object, raw_pnl: object,
    ) -> Decimal | None:
        price = cls._to_finite_decimal(raw_price)
        if status != "current" or cls._position_quote_date_text(raw_date, price) == "未知":
            return None
        return cls._to_finite_decimal(raw_pnl) if price is not None and price > 0 else None

    @staticmethod
    def _position_quote_date_text(raw_date: object, price: object) -> str:
        # 報價日只能來自與持倉價格同一筆的資料。
        if price is None or not isinstance(raw_date, str):
            return "未知"
        try:
            return raw_date if date.fromisoformat(raw_date).isoformat() == raw_date else "未知"
        except ValueError:
            return "未知"

    @staticmethod
    def _position_quote_status_text(status: object, quote_date: str) -> str:
        if quote_date == "未知" and status in ("current", "stale", "future_rejected"):
            return f"資料日未知（原狀態：{status}）"
        return _quote_freshness_status_text(status)

    def _sync_selected_stock_inspector(self) -> None:
        """同步選中持倉個股快速檢視與行動主卡；不對缺值補零，不觸發計算。"""

        if not hasattr(self, "selected_stock_inspector_card"):
            return
        position = self._selected_position_for_current_row()
        preview = getattr(self, "holding_market_preview", None)
        code = str(getattr(position, "stock_code", "") or "").strip() if position is not None else ""
        if preview is not None and code != self._holding_market_preview_code:
            self._holding_market_preview_code = code
            preview.set_stock(code)
        self._sync_holding_detail_visibility()
        account_label_map = {
            "manual": "真實／手動登錄帳（未核券商成交）",
            "user_declared": "使用者聲明研究帳",
            "paper": "Paper 模擬帳",
        }
        acct_key = self.portfolio_account_selector.currentData() if hasattr(self, "portfolio_account_selector") else "manual"
        self.inspector_account_badge.setText(account_label_map.get(acct_key, "手動登錄帳"))

        if position is None:
            self.inspector_stock_trades_btn.setEnabled(False)
            self.inspector_stock_title.setText("尚未選取持倉部位")
            self.inspector_freshness_badge.setText("請先點選表格列")
            self.inspector_freshness_badge.setStyleSheet(
                f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
                f" border: 1px solid {MIDNIGHT_ANALYST.border};"
                f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_secondary};"
            )
            self.inspector_open_research_btn.setEnabled(False)
            if hasattr(self, "inspector_record_trade_btn"):
                self.inspector_record_trade_btn.setEnabled(False)
            for btn_name in (
                "inspector_broker_research_btn",
                "inspector_timeline_research_btn",
                "btn_broker_research",
                "btn_timeline_research",
            ):
                btn = getattr(self, btn_name, None)
                if btn is not None:
                    btn.setEnabled(False)
            self.inspector_price_value.setText("目前價格：尚未選取")
            self.inspector_pnl_value.setText("未實現損益（毛額）：尚未選取")
            self.inspector_pnl_value.setToolTip("")
            self.inspector_pnl_value.setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_secondary}; border: 0px;"
            )
            for lbl in self._inspector_metric_values.values():
                lbl.setText("—")
            self.inspector_source_context_label.setText("報價日期與來源脈絡：點選上方持倉部位列即可預覽核心數據與研究入口。")
            return

        code = str(getattr(position, "stock_code", "") or "未知")
        name = str(getattr(position, "stock_name", "") or "名稱未提供")
        self.inspector_stock_title.setText(f"{code} {name}")
        self.inspector_open_research_btn.setEnabled(bool(code and code != "未知"))
        self.inspector_stock_trades_btn.setEnabled(bool(code and code != "未知"))
        if hasattr(self, "inspector_record_trade_btn"):
            self.inspector_record_trade_btn.setEnabled(bool(code and code != "未知"))
        valid_code = bool(code and code != "未知")
        for btn_name in (
            "inspector_broker_research_btn",
            "inspector_timeline_research_btn",
            "btn_broker_research",
            "btn_timeline_research",
        ):
            btn = getattr(self, btn_name, None)
            if btn is not None:
                btn.setEnabled(valid_code)

        price = self._to_finite_decimal(getattr(position, "current_price", None))
        if price is not None:
            self.inspector_price_value.setText(f"目前價格：TWD {price:,.2f}")
        else:
            self.inspector_price_value.setText("目前價格：未知（無報價不補 0）")

        raw_quote_date = getattr(position, "quote_data_date", None)
        quote_date = self._position_quote_date_text(raw_quote_date, price)
        raw_fresh = getattr(position, "quote_freshness_status", None)
        pnl = self._to_finite_decimal(getattr(position, "unrealized_pnl", None))
        pnl_pct = self._to_finite_decimal(getattr(position, "unrealized_pnl_pct", None))
        verified_pnl = self._current_position_pnl(raw_fresh, raw_quote_date, price, pnl)
        if verified_pnl is not None:
            pct_part = f" ({(pnl_pct * Decimal(100)):+.2f}%)" if pnl_pct is not None else ""
            if verified_pnl > 0:
                arrow, color = "▲ ", MIDNIGHT_ANALYST.market_up
            elif verified_pnl < 0:
                arrow, color = "▼ ", MIDNIGHT_ANALYST.market_down
            else:
                arrow, color = "", MIDNIGHT_ANALYST.market_flat
            self.inspector_pnl_value.setText(
                f"未實現（毛額）：{arrow}{verified_pnl:+,.2f}{pct_part}"
            )
            self.inspector_pnl_value.setToolTip("")
            self.inspector_pnl_value.setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {color}; border: 0px;"
            )
        else:
            if price is None or price <= 0:
                reason = "缺有效現價"
            elif pnl is None:
                reason = "未提供損益"
            elif raw_fresh == "stale" and quote_date != "未知":
                reason = "報價已過期"
            else:
                reason = "報價日期未核實"
            self.inspector_pnl_value.setText(f"未實現（毛額）：未知（{reason}）")
            self.inspector_pnl_value.setToolTip(
                f"原始未核實參考值：{pnl:+,.2f}" if pnl is not None else ""
            )
            self.inspector_pnl_value.setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.status_warning}; "
                "background-color: rgba(246, 180, 75, 0.12); border-radius: 4px; padding: 2px 6px;"
            )

        fresh_text = self._position_quote_status_text(raw_fresh, quote_date)
        fresh_fg = (
            MIDNIGHT_ANALYST.status_success if raw_fresh == "current" and quote_date != "未知"
            else MIDNIGHT_ANALYST.status_warning if raw_fresh != "future_rejected"
            else MIDNIGHT_ANALYST.status_error
        )
        self.inspector_freshness_badge.setText(f"{fresh_text}｜{quote_date}")
        self.inspector_freshness_badge.setStyleSheet(
            f"font-size: 10px; font-weight: bold; padding: 2px 6px; border-radius: 4px;"
            f" border: 1px solid {fresh_fg};"
            f" background-color: {MIDNIGHT_ANALYST.surface_1}; color: {fresh_fg};"
        )

        health = self._health_for_position(position)
        presentation = self._presentation_for_position(position, code)
        qty_dec = self._to_finite_decimal(getattr(position, "quantity", None))
        avg_cost_dec = self._to_finite_decimal(getattr(position, "average_cost", None))
        invested_dec = self._to_finite_decimal(getattr(position, "invested_amount", None))
        realized_dec = self._to_finite_decimal(getattr(position, "realized_pnl", None))
        self._inspector_metric_values["shares"].setText(
            (f"{int(qty_dec):,} 股" if qty_dec == qty_dec.to_integral_value() else f"{qty_dec:,f} 股")
            if qty_dec is not None
            else "未知"
        )
        self._inspector_metric_values["avg_cost"].setText(
            f"TWD {avg_cost_dec:,.2f}" if avg_cost_dec is not None else "未知"
        )
        self._inspector_metric_values["invested"].setText(
            f"TWD {invested_dec:,.2f}" if invested_dec is not None else "未知"
        )
        self._inspector_metric_values["realized"].setText(
            f"TWD {realized_dec:+,.2f}" if realized_dec is not None else "未知"
        )
        self._inspector_metric_values["action"].setText(
            health.display_action if health is not None else position_health_action_label("WATCH")
        )
        self._inspector_metric_values["health"].setText(
            f"{health.source_status} ({health.decision_date})" if health is not None else "未精確對應"
        )

        source_type = str(getattr(position, "source_type", "") or "未提供")
        source_id = str(getattr(position, "source_id", "") or "未提供")
        invalid_text = (
            "；".join(presentation.invalidation_conditions[:2])
            if presentation is not None and presentation.invalidation_conditions
            else "未提供"
        )
        self.inspector_source_context_label.setText(
            f"報價資料日：{quote_date}｜來源：{source_type} / {source_id}\n"
            f"失效條件：{invalid_text}"
        )

    def _arrange_portfolio_dashboard(self) -> None:
        """依可用寬度重排摘要卡，避免窄窗把四項核心數值壓成一列。"""

        if not hasattr(self, "portfolio_dashboard_layout"):
            return
        width = max(0, self.width())
        four_column_width = 840 if self._v2_workspace_mounted else 1180
        columns = 4 if width >= four_column_width else 2 if width >= 640 or self._v2_workspace_mounted else 1
        if getattr(self, "_portfolio_dashboard_columns", None) == columns:
            return
        layout = self.portfolio_dashboard_layout
        while layout.count():
            layout.takeAt(0)
        for index, card in enumerate(self._portfolio_metric_cards):
            layout.addWidget(card, index // columns, index % columns)
        self._portfolio_dashboard_columns = columns

    def refresh_visible_account(self) -> None:
        """Route entry only. Paper snapshot and audit use their own readers."""
        if (
            self.async_refresh and self._current_v2_section == "paper"
            and self._current_secondary_tab() in ("paper", "audit")
            and self._pending_position_health_focus is None
        ):
            self._defer_show_sync_until_refresh = False
            self._leave_secondary_tab()
            self._sync_secondary_tab()
            return
        self.refresh_all()

    def refresh_all(self) -> None:
        """重新整理持倉資料；正式 UI 入口使用背景 worker。"""

        self._defer_show_sync_until_refresh = False
        saved_panel = getattr(self, "position_health_saved_panel", None)
        if saved_panel is not None and (
            not self.async_refresh
            or (self._saved_health_drawer is not None and not self._saved_health_drawer.is_collapsed())
        ):
            saved_panel.reload_persisted_selection()
        self._leave_secondary_tab()
        self._refresh_generation += 1
        pending_focus = self._pending_position_health_focus
        if (
            pending_focus is not None
            and pending_focus.refresh_generation < self._refresh_generation
        ):
            self._discard_pending_position_health_focus("定位輪次已過期")
        if self.async_refresh:
            self._start_refresh_worker()
            self._sync_secondary_tab()
            return
        self._refresh_all_sync()

    def _refresh_all_sync(self) -> None:
        """保留同步相容入口，與背景完成回呼共用同一個套用路徑。"""

        logger.info("[PortfolioView] Refreshing all data synchronously...")
        self._set_portfolio_focus_state("loading")
        try:
            portfolio = self._fetch_portfolio_dto()
        except Exception as error:  # noqa: BLE001
            self._handle_portfolio_refresh_error(str(error))
            return
        self._apply_portfolio_dto(portfolio)

    def _fetch_portfolio_dto(self, cancel_callback=None) -> PortfolioDTO:
        """在 worker 執行緒讀取一次 DTO，不在背景執行緒觸碰 Qt model。"""

        if callable(cancel_callback) and cancel_callback():
            raise RuntimeError("portfolio refresh cancelled before read")
        portfolio = self.portfolio_service.get_portfolio()
        if not isinstance(portfolio, PortfolioDTO):
            raise TypeError("PortfolioService.get_portfolio must return PortfolioDTO")
        return portfolio

    def _apply_portfolio_dto(self, portfolio: PortfolioDTO) -> None:
        """以單一 DTO 更新摘要／持倉表，再刷新其餘只讀區塊。"""

        self._last_portfolio_dto = portfolio
        self._applied_portfolio_generation = self._refresh_generation
        if not self.async_refresh:
            self._refresh_position_health(portfolio)
        elif self._position_health_generation != self._refresh_generation:
            self._position_health_read_model = None
            self._position_health_by_id = {}
        self._load_positions_table(portfolio)
        self._load_portfolio_summary(portfolio)
        if not self.async_refresh:
            self._load_trades_history()
            self._load_journal_entries()
            self._load_paper_readiness()
            self._load_paper_weekly_evidence()
            self._load_stress_lab(portfolio=portfolio)
            self._load_stress_history()
            self._update_monitoring_tab(portfolio)
            self.user_declared_research_widget.refresh_research()
        self._render_portfolio_focus_summary(portfolio)
        raw_updated_at = str(portfolio.updated_at or "").strip()
        display_updated_at = self._format_portfolio_timestamp(raw_updated_at)
        self.portfolio_refresh_status_label.setText(
            f"持倉資料已更新｜最後更新={display_updated_at}｜"
            "列表僅供檢視，請用「手動記錄交易」登記買賣"
        )
        status_tooltip = (
            "研究建議／待成交佇列／已記錄成交分開判讀；各層只採用既有 DTO／帳本狀態，"
            "沒有數值就顯示未知，不自動下單、不擅自套用配置。"
        )
        if raw_updated_at:
            status_tooltip += f"\n來源原始 timestamp：{raw_updated_at}"
        self.portfolio_refresh_status_label.setToolTip(status_tooltip)
        if self.async_refresh:
            active_tab = self._visible_secondary_tab
            self._sync_secondary_tab()
            if active_tab == "stress":
                self._load_stress_lab(portfolio=portfolio)
            elif active_tab in ("monitor", "chip", "lifecycle"):
                self._update_monitoring_tab(portfolio)
            if self._pending_position_health_focus is not None:
                self._load_position_health()
        else:
            self._apply_pending_position_health_focus(self._refresh_generation)

    def request_position_health_focus(
        self,
        source: PositionHealthReadModel,
        position_id: str,
    ) -> bool:
        """排入下一輪只讀 Paper health 精確定位，不啟動讀取或刷新。"""

        self._pending_position_health_focus = None
        if self._closing:
            self._set_position_health_focus_message("持倉頁正在關閉；未執行定位。")
            return False
        row, reason = _position_health_focus_candidate(source, position_id)
        if row is None:
            self._set_position_health_focus_message(
                f"未定位 Paper 持倉健康列：{reason}；既有選取保留。"
            )
            return False
        self._pending_position_health_focus = _PendingPositionHealthFocus(
            source=source,
            row=row,
            position_id=position_id,
            refresh_generation=self._refresh_generation + 1,
        )
        self._set_position_health_focus_message(
            "已排入下一輪 Paper 持倉健康讀取；將以同一 receipt 與 position_id 核對。"
        )
        return True

    def _set_position_health_focus_message(self, message: str) -> None:
        self.position_health_detail_label.setText(message)

    def _discard_pending_position_health_focus(
        self,
        reason: str,
        *,
        generation: int | None = None,
    ) -> None:
        pending = self._pending_position_health_focus
        if pending is None:
            return
        if generation is not None and pending.refresh_generation != generation:
            return
        self._pending_position_health_focus = None
        self._set_position_health_focus_message(
            f"未定位 Paper 持倉健康列：{reason}；既有選取保留。"
        )

    def _apply_pending_position_health_focus(self, generation: int) -> None:
        pending = self._pending_position_health_focus
        if pending is None:
            return
        if self._closing:
            self._discard_pending_position_health_focus("持倉頁已關閉")
            return
        if pending.refresh_generation < generation:
            self._discard_pending_position_health_focus("定位輪次已過期")
            return
        if pending.refresh_generation != generation:
            return

        self._pending_position_health_focus = None
        model = self._position_health_read_model
        row, reason = _position_health_focus_candidate(model, pending.position_id)
        if row is None:
            self._set_position_health_focus_message(
                f"未定位 Paper 持倉健康列：刷新後來源不可讀或列無效（{reason}）；既有選取保留。"
            )
            return
        if model != pending.source or row != pending.row:
            self._set_position_health_focus_message(
                "未定位 Paper 持倉健康列：刷新期間來源版本或完整 read model 已改變；既有選取保留。"
            )
            return

        if self.position_health_review_filter.isChecked() and not pending.row.review_required:
            self.position_health_review_filter.setChecked(False)
        matching_rows = [
            row_index
            for row_index in range(self.position_health_model.rowCount())
            if self.position_health_model.row_at(row_index) == pending.row
        ]
        if len(matching_rows) != 1:
            self._set_position_health_focus_message(
                "未定位 Paper 持倉健康列：畫面列與核對後 read model 不唯一；既有選取保留。"
            )
            return
        paper_index = self.portfolio_account_selector.findData("paper")
        if paper_index < 0:
            self._set_position_health_focus_message(
                "未定位 Paper 持倉健康列：Paper 帳工作區不可用；既有選取保留。"
            )
            return

        if self._product_navigation or self._v2_section_enabled:
            self._activate_v2_section("paper", account="paper", preferred_tab="paper_health")
        else:
            self.portfolio_account_selector.setCurrentIndex(paper_index)
            self._toggle_advanced_portfolio(True)
        row_index = next((
            index for index in range(self.position_health_model.rowCount())
            if self.position_health_model.row_at(index) == pending.row
        ), None)
        if row_index is None:
            self._set_position_health_focus_message("未定位 Paper 持倉健康列：畫面已沒有這筆部位。")
            return
        index = self.position_health_model.index(row_index, 0)
        self.position_health_table.selectRow(row_index)
        self.position_health_table.setCurrentIndex(index)
        self._refresh_portfolio_health_geometry()
        self.position_health_table.scrollTo(
            index,
            QAbstractItemView.PositionAtCenter,
        )
        # 展開進階區會排入 splitter 版面調整；待該輪完成才定位實際資料列。
        QTimer.singleShot(
            0, self,
            lambda: self._reveal_position_health_focus(generation, pending.source, pending.row),
        )

    def _reveal_position_health_focus(
        self,
        generation: int,
        source: PositionHealthReadModel,
        row: PositionHealthPresentationDTO,
        previous_geometry: tuple[int, ...] | None = None,
        attempt: int = 0,
    ) -> None:
        """只捲到仍有效的明選列；較晚刷新或使用者換帳後不搶回位置。"""

        index = self.position_health_table.currentIndex()
        if (
            self._closing
            or generation != self._refresh_generation
            or source != self._position_health_read_model
            or self.portfolio_account_selector.currentData() != "paper"
            or not self._advanced_details_visible
            or not self.isVisible()
            or not index.isValid()
            or self.position_health_model.row_at(index.row()) != row
        ):
            return
        self.position_health_table.scrollTo(index, QAbstractItemView.PositionAtCenter)
        center = self.position_health_table.visualRect(index).center()
        point = self.position_health_table.viewport().mapTo(
            self.portfolio_advanced_scroll.widget(), center,
        )
        scroll = self.portfolio_advanced_scroll
        geometry = (
            scroll.widget().height(), scroll.verticalScrollBar().maximum(),
            scroll.viewport().height(), self.position_health_table.height(),
            point.x(), point.y(),
        )
        # 主工作區剛顯示時，最小列高與外層 scrollbar range 仍會排入後續事件。
        # 只等本次明選的有界版面穩定；每次重核來源／輪次，不保留跨動作狀態。
        if geometry != previous_geometry and attempt < 8:
            QTimer.singleShot(
                16, self,
                lambda: self._reveal_position_health_focus(
                    generation, source, row, geometry, attempt + 1,
                ),
            )
            return
        scroll.ensureVisible(point.x(), point.y(), 8, max(8, scroll.viewport().height() // 2))

    def _render_portfolio_focus_summary(self, portfolio: PortfolioDTO) -> None:
        """將同一份 PortfolioDTO 整理成首屏可懂的結論與下一步。"""

        positions = tuple(getattr(portfolio, "positions", ()) or ())
        active_count = getattr(portfolio, "active_positions", None)
        count_text = str(active_count) if active_count is not None else str(len(positions))
        if positions:
            reasons = [self._portfolio_health_focus_reason()]
            conclusion = "持倉資料已讀取；估值與損益請依下方狀態卡及同次報價資料日判讀。"
            next_step = "選取一檔後按「個股研究」核對同股原來源；缺原結果身份時保留未連結，不借同股最新結果。"
            sufficiency = "持倉資料可讀；健康與退出條件依獨立資料來源顯示。"
        else:
            reasons = [
                "待核對：沒有持倉資料時，不呈現健康與退出判讀。",
            ]
            conclusion = "目前沒有可用的持倉；尚不能形成持倉判讀。"
            next_step = "先確認是否有已記錄持倉；歷史、日誌與模擬持倉可由進階工作區查看。"
            sufficiency = "持倉資料不足；摘要只呈現已知狀態。"

        updated_at = getattr(portfolio, "updated_at", "") or "未提供"
        recorded_costs = _format_recorded_trade_costs(
            getattr(portfolio, "recorded_trade_costs", None)
        )
        self.portfolio_focus_summary.set_summary(
            conclusion=conclusion,
            reasons=reasons,
            next_step=next_step,
            evidence=(
                f"手動登錄帳；持倉資料最後更新：{updated_at}（不是估值日）。"
                f"{recorded_costs}。"
            ),
            change=self._portfolio_valuation_context(positions),
            risk="滑價／換手率／部位集中度影響：本帳未提供，未知；不從市值推算。沒有精確健康來源不判安全，手動／聲明／模擬持倉不混總值。",
            sufficiency=sufficiency,
            reasons_title="重點",
        )
        self._render_portfolio_compact_context(portfolio)

    def _portfolio_valuation_context(self, positions: Sequence[Any]) -> str:
        """只列原報價日期與缺件，不把交易日期或更新時鐘冒充估值日。"""

        dates: set[str] = set()
        missing: list[str] = []
        for position in positions:
            raw_date = self._valuation_date_for_position(position)
            if not raw_date:
                missing.append(str(getattr(position, "stock_code", "未知")))
            else:
                dates.add(raw_date)
        date_text = "、".join(sorted(dates)) or "未知"
        missing_text = "、".join(missing) or "無已識別缺件"
        return f"估值日期（原報價）：{date_text}；缺價格或日期：{missing_text}；異日價格不能視為同日估值，未有同口徑前值不能比較變化。"

    def _valuation_date_for_position(self, position: Any) -> str:
        """使用同列已快取報價；若 DTO 本身已有已核實 current 行情日，亦予採用。"""

        code = str(getattr(position, "stock_code", "") or "")
        snapshot = self._cached_current_snapshot_for_position(position, code)
        if snapshot is not None and snapshot.current_price is not None:
            try:
                dto_price = Decimal(str(getattr(position, "current_price", None)))
                quote_price = Decimal(str(snapshot.current_price))
            except Exception:
                dto_price = Decimal("NaN")
                quote_price = Decimal("NaN")
            if dto_price.is_finite() and quote_price.is_finite() and dto_price == quote_price:
                cached_date = self._cached_position_quote_date(position, code)
                if cached_date:
                    return cached_date
        if str(getattr(position, "quote_freshness_status", "") or "").strip() == "current":
            raw_qd = getattr(position, "quote_data_date", None)
            q_date: date | None = None
            if isinstance(raw_qd, date) and not isinstance(raw_qd, datetime):
                q_date = raw_qd
            elif isinstance(raw_qd, str) and raw_qd.strip():
                try:
                    q_date = date.fromisoformat(raw_qd.strip())
                except ValueError:
                    q_date = None
            if q_date is not None:
                try:
                    today = taiwan_market_today()
                except Exception:  # noqa: BLE001
                    today = None
                if isinstance(today, date) and not isinstance(today, datetime) and q_date <= today:
                    return q_date.isoformat()
        return ""

    def _portfolio_health_focus_reason(self) -> str:
        """摘要只描述 Paper read model 狀態，不把它套成人工持倉結論。"""

        model = self._position_health_read_model
        if model is None:
            return "模擬持倉健康：尚未取得 read model；人工持倉不套用 Paper 結果。"
        if not model.positions:
            return "模擬持倉健康：目前沒有可安全呈現列；人工持倉不以缺件推測。"
        blocked_count = self._position_health_blocked_row_count(model)
        status_text = {
            "passed": "已驗證",
            "degraded": "降級",
            "blocked": "封鎖",
            "stale": "過期",
        }.get(str(model.status), "未知")
        if blocked_count:
            return (
                f"模擬持倉健康：狀態{status_text}，有 {len(model.positions)} 筆評估紀錄，"
                f"其中 {blocked_count} 筆因來源問題暫不可判讀；不套用為人工持倉結論。"
            )
        return (
            f"模擬持倉健康：狀態{status_text}，有 {len(model.positions)} 筆 Paper 評估紀錄；"
            "只按 Paper identity 顯示，不代表人工持倉。"
        )

    @staticmethod
    def _format_portfolio_timestamp(value: object) -> str:
        """將來源 timestamp 轉成分鐘級顯示；原始值留在詳情內容。"""

        raw = str(value or "").strip()
        if not raw:
            return "未提供"
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return raw
        formatted = parsed.strftime("%Y-%m-%d %H:%M")
        offset = parsed.strftime("%z")
        if offset:
            formatted += f" UTC{offset[:3]}:{offset[3:]}"
        return formatted

    def _render_portfolio_compact_context(self, portfolio: PortfolioDTO | None) -> None:
        """在進階正文頂端保留選取、來源日期與 Paper blocker 脈絡。"""

        if not hasattr(self, "portfolio_compact_context_label"):
            return
        if portfolio is None:
            self.portfolio_compact_context_label.setText(
                "持倉資料尚未完成讀取；完整狀態與缺口會在進階正文中保留。"
            )
            return

        positions = tuple(getattr(portfolio, "positions", ()) or ())
        active_count = getattr(portfolio, "active_positions", None)
        count_text = str(active_count) if active_count is not None else str(len(positions))
        raw_updated_at = str(getattr(portfolio, "updated_at", "") or "").strip()
        updated_at = self._format_portfolio_timestamp(raw_updated_at)
        selected_text = self.selected_stock_code or "尚未選取"
        health = self._position_health_read_model
        if health is None:
            health_text = "模擬持倉評估資料：尚未取得"
        elif health.positions:
            blocked_count = self._position_health_blocked_row_count(health)
            health_text = f"模擬持倉評估資料：{len(health.positions)} 筆"
            if blocked_count:
                health_text += f"，其中 {blocked_count} 筆因來源問題暫不可判讀"
            else:
                health_text += "；完整原因與來源追溯見下方評估表"
        else:
            health_text = "模擬持倉評估資料：目前沒有可安全呈現紀錄；缺口／阻擋見下方"
        self.portfolio_compact_context_label.setText(
            f"目前持倉（手動登錄）：{count_text} 檔｜資料更新：{updated_at}｜"
            f"目前選取：{selected_text}\n{health_text}。手動登錄持倉與模擬持倉分開顯示。"
        )
        tooltip_lines = [
            "這裡的目前持倉來自手動 Portfolio 資料；模擬持倉評估另列。",
        ]
        if raw_updated_at:
            tooltip_lines.append(f"來源原始 timestamp：{raw_updated_at}")
        self.portfolio_compact_context_label.setToolTip("\n".join(tooltip_lines))

    @staticmethod
    def _position_health_blocked_row_count(model: PositionHealthReadModel) -> int:
        """以 typed row 狀態計算暫不可判讀列數，不把 Paper row 當人工持倉。"""

        if model.status in {"blocked", "stale"}:
            return len(model.positions)
        return sum(
            1
            for item in model.positions
            if str(getattr(item, "source_status", "")).strip().lower()
            in {"blocked", "stale", "missing", "unverified"}
        )

    def _format_portfolio_position_health_summary(
        self, model: PositionHealthReadModel
    ) -> str:
        """Portfolio 專屬健康摘要，保留 blocked receipt 的實際 rows 計數。"""

        status_text = _system_status_label(
            model.status,
            dimension="data",
            fallback={"passed": "已驗證"},
        )
        source_text = _system_status_label(
            model.source_status,
            dimension="data",
            fallback={"verified": "已驗證", "unverified": "未驗證"},
        )
        quality_text = _system_status_label(
            model.quality,
            dimension="data",
            fallback={"verified": "已驗證", "unverified": "未驗證"},
        )
        if not model.positions:
            blockers = "；".join(
                position_health_blocker_label(item) for item in model.blockers[:3]
            )
            receipt_missing = any(
                str(item).startswith("position_health_receipt_unavailable")
                for item in model.blockers
            )
            next_step = (
                "下一步：尚無已完成的模擬持倉評估；每日評估完成後，按「重新整理」查看。"
                if receipt_missing
                else "下一步：目前沒有可用的模擬持倉評估；修復來源後按「重新整理」查看，期間維持觀察／未知。"
            )
            return (
                "尚無持倉健康評估資料\n"
                f"狀態：{status_text}（來源：{source_text}／品質：{quality_text}）\n"
                f"{next_step}\n"
                f"缺口／阻擋：{blockers or '尚無可用 evaluator receipt'}"
            )
        blocked_count = self._position_health_blocked_row_count(model)
        records_text = f"有 {len(model.positions)} 筆評估紀錄"
        if blocked_count:
            records_text += f"，其中 {blocked_count} 筆因來源問題暫不可判讀"
        else:
            records_text += "，目前沒有列級來源阻擋"
        blockers = "；".join(str(item) for item in model.blockers[:3]) or "無"
        raw_available_at = str(model.available_at or "").strip()
        available_at = self._format_portfolio_timestamp(raw_available_at)
        timestamp_text = f"可取得時間：{available_at}"
        return (
            f"Paper Position Health：{status_text}（來源：{source_text}／品質：{quality_text}）\n"
            f"決策日：{model.decision_date or '未知'}｜{timestamp_text}｜{records_text}\n"
            f"需要確認：{sum(1 for item in model.positions if item.review_required)}／"
            f"{len(model.positions)} 筆；僅供研究，不自動下單／平倉。\n"
            f"缺口／阻擋：{blockers}"
        )

    def _set_portfolio_focus_state(self, state: str, message: object = "") -> None:
        """讓摘要和刷新狀態同步；保留上次資料時明確標示不是最新。"""

        distribution_messages = {
            "loading": "持倉資料更新中；損益家數暫不顯示。",
            "error": "持倉資料讀取失敗；損益家數未知。",
            "cancelled": "持倉資料讀取已取消；損益家數未知。",
            "cancelling": "持倉資料更新取消中；損益家數暫不顯示。",
        }
        if state in distribution_messages and hasattr(
            self, "floating_pnl_distribution_status"
        ):
            self._clear_floating_pnl_distribution(distribution_messages[state])

        previous = self._last_portfolio_dto
        if hasattr(self, "portfolio_compact_context_label"):
            self._render_portfolio_compact_context(previous)
        previous_date = (
            str(getattr(previous, "updated_at", "") or "未提供")
            if previous is not None
            else "未提供"
        )
        error_text = _first_error_line(message) if message else ""
        if state == "loading":
            if previous is None:
                self.portfolio_focus_summary.set_summary(
                    conclusion="正在讀取持倉資料；目前尚不能判讀。",
                    reasons=("尚未取得可用的持倉。", "健康與退出條件也尚未完成讀取。"),
                    next_step="等待讀取完成；若失敗，查看狀態訊息後再重試。",
                    evidence="目前沒有上一份可用持倉資料。",
                    risk="資料尚未完成讀取，不推測持倉結果。",
                    sufficiency="最新資料尚未確認。",
                    reasons_title="目前狀態",
                )
            else:
                self.portfolio_focus_summary.set_summary(
                    conclusion="正在更新持倉資料；以下內容是上次可用資料。",
                    reasons=(
                        "已知：畫面仍保留上次的持倉。",
                        "待確認：最新持倉與健康／退出條件尚未更新。",
                    ),
                    next_step="等待更新完成；若失敗，查看狀態訊息後再重試。",
                    evidence=f"上次持倉資料最後更新：{previous_date}。",
                    risk="更新完成前，畫面內容可能不是今天的資料。",
                    sufficiency="目前只能使用上次資料，尚未確認最新狀態。",
                    reasons_title="目前狀態",
                )
            return

        if state in {"cancelled", "cancelling"}:
            if previous is None:
                self.portfolio_focus_summary.set_summary(
                    conclusion="持倉資料讀取已取消；目前尚不能判讀。",
                    reasons=("尚未取得可用的持倉。", "健康與退出條件也沒有最新資料。"),
                    next_step="需要判讀時重新整理持倉資料。",
                    evidence="目前沒有上一份可用持倉資料。",
                    risk="沒有資料時不推測持倉結果。",
                    sufficiency="最新資料尚未確認。",
                    reasons_title="目前狀態",
                )
            else:
                self.portfolio_focus_summary.set_summary(
                    conclusion="持倉資料更新已取消；以下內容是上次可用資料。",
                    reasons=(
                        "已知：畫面仍保留上次的持倉。",
                        "待確認：最新健康與退出條件尚未更新。",
                    ),
                    next_step="需要最新判讀時重新整理；歷史與日誌可由進階工作區查看。",
                    evidence=f"上次持倉資料最後更新：{previous_date}。",
                    risk="目前內容可能不是最新資料，不能據此補推缺漏。",
                    sufficiency="最新資料尚未確認。",
                    reasons_title="目前狀態",
                )
            return

        if state == "error":
            reason = f"讀取持倉資料遇到問題：{error_text}" if error_text else "讀取持倉資料遇到問題。"
            if previous is None:
                self.portfolio_focus_summary.set_summary(
                    conclusion="持倉資料讀取失敗；目前沒有可判讀資料。",
                    reasons=(reason, "健康與退出條件也沒有最新資料。"),
                    next_step="查看下方狀態訊息後重新整理；需要時開啟進階工作區查看既有紀錄。",
                    evidence="目前沒有上一份可用持倉資料。",
                    risk="沒有資料時不推測持倉結果。",
                    sufficiency="最新資料不可用。",
                    reasons_title="目前狀態",
                )
            else:
                self.portfolio_focus_summary.set_summary(
                    conclusion="持倉資料更新失敗；以下內容是上次可用資料。",
                    reasons=(
                        reason,
                        "待確認：最新持倉與健康／退出條件尚未更新。",
                    ),
                    next_step="查看下方狀態訊息後重新整理；完整歷史與日誌可由進階工作區查看。",
                    evidence=f"上次持倉資料最後更新：{previous_date}。",
                    risk="目前內容可能不是最新資料，不能據此補推缺漏。",
                    sufficiency="最新資料不可用；畫面暫保留上次資料。",
                    reasons_title="目前狀態",
                )

    def _refresh_position_health(self, portfolio: PortfolioDTO) -> None:
        """刷新同一份 persisted Paper health projection；此處只讀，不執行 evaluator。"""

        try:
            model = self.position_health_read_service.read_latest(max_age_days=1)
        except Exception as exc:  # noqa: BLE001 - reader boundary must keep UI alive
            logger.error("Failed to read persisted Position Health projection: %s", exc)
            model = None
        self._apply_position_health_read(model)

    def _apply_position_health_read(self, model: PositionHealthReadModel | None) -> None:
        self._position_health_read_model = model
        self._position_health_by_id = {
            item.position_id: item for item in model.positions if item.position_id
        } if model is not None else {}
        self._render_position_health()

    def _load_position_health(self) -> None:
        generation = self._refresh_generation
        if self._applying_position_health_focus or "paper_health" in self._section_reads:
            return
        if self._applied_portfolio_generation != generation and self._pending_position_health_focus is not None:
            return
        self._apply_position_health_read(None)
        self.position_health_detail_label.setText("正在背景讀取 Paper 持倉健康評估…")

        def apply(model: PositionHealthReadModel | None) -> None:
            self._position_health_generation = generation
            self._apply_position_health_read(model)
            self._applying_position_health_focus = True
            try:
                self._apply_pending_position_health_focus(generation)
            finally:
                self._applying_position_health_focus = False

        def failed(message: str) -> None:
            logger.error("Failed to read persisted Position Health projection: %s", message)
            apply(None)
            if self.position_health_detail_label.text().startswith("未定位"):
                return
            self.position_health_detail_label.setText(f"Paper 持倉健康讀取失敗：{message}")

        reader = self.position_health_read_service
        self._queue_section_read("paper_health", lambda: reader.read_latest(max_age_days=1), apply, failed)

    def _clear_position_health_state_distribution(self, message: str) -> None:
        self.position_health_distribution_status.setText(message)
        for count_label in self.position_health_distribution_counts.values():
            count_label.setText("—")
        for bar in self.position_health_distribution_bars.values():
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setVisible(False)

    def _render_position_health_state_distribution(
        self, model: PositionHealthReadModel | None
    ) -> None:
        """只分布同一份 verified read model 中的 evaluator proposed_state。"""

        if (
            type(model) is not PositionHealthReadModel
            or type(model.schema_version) is not str
            or model.schema_version != POSITION_HEALTH_PRESENTATION_SCHEMA_VERSION
            or type(model.status) is not str
            or model.status not in {"passed", "degraded"}
            or type(model.source_status) is not str
            or model.source_status != "verified"
            or type(model.quality) is not str
            or model.quality not in {"verified", "observed"}
            or type(model.blockers) is not tuple
            or model.blockers
            or type(model.positions) is not tuple
            or not model.positions
            or set(_POSITION_HEALTH_DISTRIBUTION_STATE_ORDER)
            != set(POSITION_HEALTH_STATES)
        ):
            message = (
                "狀態分布未知；目前沒有可核對的持倉評估列。"
                if (
                    type(model) is PositionHealthReadModel
                    and type(model.positions) is tuple
                    and not model.positions
                )
                else "狀態分布未知；資料來源、狀態或列格式不完整。"
            )
            self._clear_position_health_state_distribution(message)
            return

        counts = {state: 0 for state in _POSITION_HEALTH_DISTRIBUTION_STATE_ORDER}
        seen_position_ids: set[str] = set()
        for row in model.positions:
            if (
                type(row) is not PositionHealthPresentationDTO
                or type(row.stock_code) is not str
                or not row.stock_code.strip()
                or type(row.proposed_state) is not str
                or row.proposed_state not in POSITION_HEALTH_STATES
                or type(row.source_status) is not str
                or row.source_status != "verified"
                or type(row.quality) is not str
                or row.quality not in {"verified", "observed"}
                or (
                    row.position_id is not None
                    and (
                        type(row.position_id) is not str
                        or not row.position_id.strip()
                        or row.position_id in seen_position_ids
                    )
                )
            ):
                self._clear_position_health_state_distribution(
                    "狀態分布未知；評估列來源、身份或 proposed_state 無法核對。"
                )
                return
            if row.position_id:
                seen_position_ids.add(row.position_id)
            counts[row.proposed_state] += 1

        total = len(model.positions)
        for state, count in counts.items():
            self.position_health_distribution_counts[state].setText(
                f"{count}／{total} 列"
            )
            bar = self.position_health_distribution_bars[state]
            bar.setRange(0, total)
            bar.setValue(count)
            bar.setVisible(True)
        self.position_health_distribution_status.setText(
            f"本次同一份已核對資料共 {total} 筆持倉評估列；按列計數，不按股票數或權重。"
            "僅供研究判讀，不代表交易動作。"
        )

    def _render_position_health(self) -> None:
        """獨立呈現 Paper rows；不把 Paper identity 猜配到人工持倉。"""

        model = self._position_health_read_model
        self.position_health_review_filter.hide()
        if model is not None and (
            type(model) is not PositionHealthReadModel
            or type(model.positions) is not tuple
            or any(
                type(row) is not PositionHealthPresentationDTO
                for row in model.positions
            )
        ):
            self._position_health_by_id = {}
            self.position_health_model.set_rows(())
            self.position_health_table.setVisible(False)
            self.position_health_summary_label.setText(
                "Paper Position Health：未知；評估列格式不完整。"
            )
            self.position_health_summary_label.setToolTip("")
            self.position_health_detail_label.setText(
                "評估列格式無法核對；未以股票代號推測持倉身份或提案狀態。"
            )
            self._render_position_health_state_distribution(None)
            self._refresh_portfolio_health_geometry()
            return
        if model is None:
            self.position_health_model.set_rows(())
            self.position_health_table.setVisible(False)
            self.position_health_summary_label.setText(
                "Paper Position Health：未知；read model 無法取得。"
            )
            self.position_health_detail_label.setText(
                "沒有可安全呈現的 Paper health；未以股票代號推測人工持倉 identity。"
            )
            self.position_health_summary_label.setToolTip("")
            self._render_position_health_state_distribution(None)
            self._refresh_portfolio_health_geometry()
            return

        self._render_position_health_state_distribution(model)
        self.position_health_detail_label.setVisible(self._advanced_details_visible)
        self.position_health_summary_label.setText(
            self._format_portfolio_position_health_summary(model)
        )
        raw_timestamp = str(model.available_at or model.observed_at or "").strip()
        status_details = [
            f"系統狀態：{status_detail(model.status, dimension='data')}",
            f"來源狀態：{status_detail(model.source_status, dimension='data')}",
            f"資料品質：{status_detail(model.quality, dimension='data')}",
            f"決策日：{model.decision_date or '未知'}",
        ]
        if raw_timestamp:
            status_details.append(f"來源原始 timestamp：{raw_timestamp}")
        summary_tooltip = "\n".join(status_details)
        self.position_health_summary_label.setToolTip(summary_tooltip)
        self.position_health_summary_label.setAccessibleDescription(summary_tooltip)
        detail_lines = [
            "Paper health 投影為唯讀研究建議；選取列查看評估原因／為何不直接執行。"
            if model.positions
            else "目前沒有可安全呈現的 Paper health 列；缺資料維持觀察／未知。"
        ]
        if raw_timestamp:
            detail_lines.append(
                "評估時間："
                + self._format_portfolio_timestamp(raw_timestamp)
                + f"（原始 timestamp：{raw_timestamp}）"
            )
        if model.blockers:
            detail_lines.append("目前阻擋：" + "；".join(str(item) for item in model.blockers))
        self._position_health_selection_hint = "\n".join(detail_lines)
        self.position_health_review_filter.setVisible(
            self._v2_workspace_mounted and bool(model.positions)
        )
        self._filter_position_health_rows()

    def _filter_position_health_rows(self) -> None:
        model = self._position_health_read_model
        if not isinstance(model, PositionHealthReadModel):
            return
        selected = self.position_health_table.selectionModel().selectedRows()
        previous_row = (
            self.position_health_model.row_at(selected[0].row())
            if selected else None
        )
        all_rows = model.positions
        review_count = sum(1 for row in all_rows if row.review_required)
        self.position_health_review_filter.setText(f"只看待確認（{review_count}）")
        filtered = self.position_health_review_filter.isChecked()
        self.position_health_review_filter.setEnabled(review_count > 0 or filtered)
        rows = all_rows
        if self._v2_workspace_mounted:
            rows = tuple(sorted(rows, key=lambda row: not row.review_required))
            if filtered:
                rows = tuple(row for row in rows if row.review_required)
        self.position_health_model.set_rows(rows)
        self.position_health_table.setVisible(bool(rows) and self._advanced_details_visible)
        if previous_row is not None and previous_row in rows:
            target_idx = rows.index(previous_row)
            self.position_health_table.selectRow(target_idx)
            self.position_health_table.setCurrentIndex(self.position_health_model.index(target_idx, 0))
        elif self._v2_workspace_mounted and rows:
            self.position_health_table.selectRow(0)
            self.position_health_table.setCurrentIndex(self.position_health_model.index(0, 0))
        self._sync_position_health_selection()
        self._refresh_portfolio_health_geometry()

    def _refresh_portfolio_health_geometry(self) -> None:
        """資料列變動後重算健康區，避免 empty state 保留上次高度。"""

        if not hasattr(self, "paper_health_group"):
            return
        self.paper_health_group.updateGeometry()
        self.paper_health_group.adjustSize()
        if hasattr(self, "portfolio_advanced_scroll"):
            content = self.portfolio_advanced_scroll.widget()
            if content is not None:
                content.updateGeometry()
                content.adjustSize()
            self.portfolio_advanced_scroll.updateGeometry()

    def _sync_position_health_selection(self) -> None:
        selected = self.position_health_table.selectionModel().selectedRows()
        if selected:
            self._show_position_health_row(selected[0])
        elif self.position_health_review_filter.isChecked() and not self.position_health_model.rowCount():
            self.position_health_detail_label.setText("本次評估沒有標示待確認的部位。")
        else:
            self.position_health_detail_label.setText(self._position_health_selection_hint)

    def _show_position_health_row(self, index) -> None:
        """顯示獨立 Paper row 詳情，不改變人工 Portfolio 選取狀態。"""

        item = self.position_health_model.row_at(index.row())
        if item is None:
            return
        self.position_health_detail_label.setText(
            format_position_health_presentation(item)
            + "\n\n來源 hash："
            + ("；".join(f"{key}={value}" for key, value in item.source_hashes) or "未提供")
            + "\n來源追溯："
            + ("；".join(item.source_trace) or "未提供")
        )

    def _health_for_position(self, position: Any) -> PositionHealthPresentationDTO | None:
        """以 Portfolio position_id 精確查詢；不以 stock code 綁定不同 cohort。"""

        position_id = str(getattr(position, "position_id", "") or "").strip()
        if not position_id:
            return None
        return self._position_health_by_id.get(position_id)

    def _start_refresh_worker(self) -> None:
        if self._closing:
            return
        if self._refresh_worker is not None and self._refresh_worker.isRunning():
            self._refresh_pending = True
            self._set_portfolio_focus_state("loading")
            self.portfolio_refresh_status_label.setText(
                "持倉背景刷新已排隊；正在取消較早一輪，保留最新 generation。"
            )
            self._refresh_worker.cancel(cooperative=True, wait=False)
            return

        self._refresh_pending = False
        generation = self._refresh_generation
        self._worker_generation = generation
        self.btn_refresh.setEnabled(False)
        self._set_portfolio_focus_state("loading")
        self.portfolio_refresh_status_label.setText(
            f"持倉資料背景讀取中（generation={generation}）；目前畫面保留既有資料。"
        )
        worker = TaskWorker(self._fetch_portfolio_dto)
        self._refresh_worker = worker
        worker.finished.connect(self._refresh_result, Qt.ConnectionType.QueuedConnection)
        worker.error.connect(self._refresh_error, Qt.ConnectionType.QueuedConnection)
        worker.cancelled.connect(self._refresh_cancelled, Qt.ConnectionType.QueuedConnection)
        worker.start()

    @Slot(object)
    def _refresh_result(self, portfolio: object) -> None:
        worker = self.sender()
        if isinstance(worker, TaskWorker):
            self._on_refresh_worker_finished(portfolio, self._worker_generation, worker)

    @Slot(str)
    def _refresh_error(self, message: str) -> None:
        worker = self.sender()
        if isinstance(worker, TaskWorker):
            self._on_refresh_worker_error(message, self._worker_generation, worker)

    @Slot()
    def _refresh_cancelled(self) -> None:
        worker = self.sender()
        if isinstance(worker, TaskWorker):
            self._on_refresh_worker_cancelled(self._worker_generation, worker)

    def _on_refresh_worker_finished(
        self,
        portfolio: object,
        generation: int,
        worker: TaskWorker,
    ) -> None:
        if worker is not self._refresh_worker:
            worker.deleteLater()
            return
        if generation == self._refresh_generation and not self._closing:
            if not isinstance(portfolio, PortfolioDTO):
                self._handle_portfolio_refresh_error(
                    "PortfolioService worker returned a non-PortfolioDTO result"
                )
            else:
                self._apply_portfolio_dto(portfolio)
        self._release_refresh_worker(worker)

    def _on_refresh_worker_error(
        self,
        message: str,
        generation: int,
        worker: TaskWorker,
    ) -> None:
        if worker is not self._refresh_worker:
            worker.deleteLater()
            return
        if generation == self._refresh_generation and not self._closing:
            self._handle_portfolio_refresh_error(message)
        self._release_refresh_worker(worker)

    def _on_refresh_worker_cancelled(self, generation: int, worker: TaskWorker) -> None:
        if worker is not self._refresh_worker:
            worker.deleteLater()
            return
        if generation == self._refresh_generation and not self._closing:
            self._discard_pending_position_health_focus(
                "持倉刷新已取消",
                generation=generation,
            )
            self.portfolio_refresh_status_label.setText(
                "持倉背景刷新已取消；畫面保留最近一次資料。"
            )
            self._set_portfolio_focus_state("cancelled")
        self._release_refresh_worker(worker)

    def _release_refresh_worker(self, worker: TaskWorker) -> None:
        if worker is not self._refresh_worker:
            worker.deleteLater()
            return
        self._refresh_worker = None
        worker.deleteLater()
        if self._closing:
            return
        if self._refresh_pending:
            self._refresh_pending = False
            self._start_refresh_worker()
            return
        self.btn_refresh.setEnabled(True)

    def _handle_portfolio_refresh_error(self, message: str) -> None:
        error_line = _first_error_line(message)
        logger.error("Failed to load portfolio DTO: %s", error_line)
        self._discard_pending_position_health_focus(
            "持倉刷新失敗",
            generation=self._refresh_generation,
        )
        self._set_portfolio_focus_state("error", error_line)
        if self._last_portfolio_dto is not None:
            self.portfolio_refresh_status_label.setText(
                "持倉背景刷新失敗；保留最近一次持倉資料。"
                f"原因：{error_line}"
            )
            return
        self.portfolio_refresh_status_label.setText(
            f"持倉資料狀態未知；尚無可信資料。原因：{error_line}"
        )

    def cancel_refresh(self) -> None:
        """合作式取消目前背景讀取，供視窗關閉與測試使用。"""

        self._refresh_generation += 1
        self._refresh_pending = False
        self._leave_secondary_tab()
        self._discard_pending_position_health_focus("持倉刷新已取消")
        if self._refresh_worker is not None and self._refresh_worker.isRunning():
            self._refresh_worker.cancel(cooperative=True, wait=False)
            self._set_portfolio_focus_state("cancelling")
            self.portfolio_refresh_status_label.setText(
                "正在取消持倉背景刷新；目前資料仍保留。"
            )

    def begin_shutdown(self) -> None:
        """鎖住新的 refresh，並撤銷完成後重啟的 pending generation。"""

        self._closing = True
        preview = getattr(self, "holding_market_preview", None)
        if preview is not None:
            preview.begin_shutdown()
        self._pending_position_health_focus = None
        self._leave_secondary_tab()
        self._cancel_trade_history_requests()
        scenario_panel = getattr(self, "portfolio_research_scenario_widget", None)
        if scenario_panel is not None:
            scenario_panel.begin_shutdown()
        self._refresh_generation += 1
        self._refresh_pending = False
        research_widget = getattr(self, "user_declared_research_widget", None)
        if research_widget is not None:
            research_widget.begin_shutdown()
        saved_panel = getattr(self, "position_health_saved_panel", None)
        if saved_panel is not None:
            saved_panel.begin_shutdown()
        self._section_reads.clear()
        for section_worker in tuple(self._section_workers):
            try:
                section_worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                self._section_workers.pop(section_worker, None)
        worker = self._refresh_worker
        if worker is not None:
            try:
                is_running = bool(worker.isRunning())
            except RuntimeError:
                is_running = False
            if is_running:
                worker.cancel(cooperative=True, wait=False)

    def closeEvent(self, event) -> None:
        """關閉前合作式取消 worker，避免回呼在 widget 銷毀後套用。"""

        self._closing = True
        self._pending_position_health_focus = None
        self._leave_secondary_tab()
        self._cancel_trade_history_requests()
        scenario_panel = getattr(self, "portfolio_research_scenario_widget", None)
        if scenario_panel is not None:
            scenario_panel.begin_shutdown()
        if scenario_panel is not None and scenario_panel.has_running_worker():
            event.ignore()
            return
        self._section_reads.clear()
        for section_worker in tuple(self._section_workers):
            try:
                section_worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                self._section_workers.pop(section_worker, None)
        if self._section_workers:
            event.ignore()
            return
        self._refresh_generation += 1
        self._refresh_pending = False
        saved_panel = getattr(self, "position_health_saved_panel", None)
        if saved_panel is not None:
            saved_panel.begin_shutdown()
        worker = self._refresh_worker
        if worker is not None and worker.isRunning():
            worker.cancel(cooperative=True, wait=False)
            self.portfolio_refresh_status_label.setText(
                "已請求取消持倉背景刷新；工作安全結束後再關閉。"
            )
            event.ignore()
            return
        if any(
            history_worker.isRunning()
            for history_worker in self._retired_trade_history_workers
        ):
            self.trade_filter_status_label.setText(
                "已請求取消交易歷史讀取；工作安全結束後再關閉。"
            )
            event.ignore()
            return
        research_widget = getattr(self, "user_declared_research_widget", None)
        if research_widget is not None:
            research_widget.begin_shutdown()
            if research_widget.is_refresh_running():
                event.ignore()
                return
        if worker is not None:
            self._refresh_worker = None
            worker.deleteLater()
        super().closeEvent(event)

    def _load_paper_readiness(self) -> None:
        """只讀顯示 Paper Portfolio／Equal Weight 的實際累積狀態。"""
        read = partial(_read_paper_overview, self.paper_readiness_service)
        if self.async_refresh:
            self._clear_paper_readiness("正在背景讀取 Paper 帳戶狀態…")
            self._queue_section_read(
                "paper", read,
                self._apply_paper_readiness, self._paper_readiness_failed,
            )
            return
        try:
            self._apply_paper_readiness(read())
        except Exception as exc:
            self._paper_readiness_failed(str(exc))

    def _apply_paper_readiness(self, overview: _PaperOverviewRead) -> None:
        self._paper_readiness = overview.readiness
        self._render_paper_readiness(overview)
        if self._current_v2_section == "paper":
            self._set_v2_identity_banner("paper", "paper")

    def _paper_readiness_failed(self, message: str) -> None:
        logger.error("Failed to load paper portfolio readiness: %s", message)
        self._clear_paper_readiness("快照讀取失敗｜總值、現金、持倉未知", error=message)

    def _clear_paper_readiness(self, status: str, *, error: str | None = None) -> None:
        self._paper_readiness = None
        if self._current_v2_section == "paper":
            self._set_v2_identity_banner("paper", "paper")
        self.paper_overview_metrics.setText(status)
        self.paper_nav_comparison_widget.set_series([], [], empty_reason=status)
        self.paper_weight_chart.set_rows([], empty=status)
        self.paper_weight_comparison_label.setText(f"目標／實際權重未知｜{status}")
        self.paper_readiness_summary_label.setText(
            "Paper Portfolio 狀態讀取失敗；未修改任何資料。" if error
            else "可從「查看資料稽核」核對快照日期與資料來源。" if self._v2_workspace_mounted
            else status
        )
        account_namespace = getattr(self.paper_readiness_service, "portfolio_id", None) or "未知"
        self.paper_identity_label.setText(
            f"帳戶命名空間：{account_namespace}｜最新 snapshot ID：未知"
            + ("（讀取失敗）" if error else "（讀取中）")
        )
        self.paper_readiness_detail_label.setText(f"診斷：{error}" if error else "")
        self._set_paper_snapshot_model(PandasTableModel(pd.DataFrame(columns=["日期", "證券代號", "狀態"])))
        self.paper_snapshot_table.hide()
        self.paper_snapshot_empty_label.setText(
            "Paper snapshot 讀取失敗，無法顯示持倉。" if error
            else "等待帳戶快照，持倉數量尚未確認。" if self._v2_workspace_mounted
            else status
        )
        self.paper_snapshot_empty_label.show()
        self.paper_snapshot_empty_filler.setVisible(not self._v2_workspace_mounted)
        if self._v2_workspace_mounted:
            self._render_product_paper_audit(None)
            if error is None:
                self.paper_audit_overall.setText(status)
                for name in ("帳戶快照", "持倉行情", "等權基準", "成交成本帳"):
                    self._paper_audit_values[name].setText("背景讀取中…")
            self._sync_product_paper_charts()
            self._sync_product_paper_snapshot_layout(False)
        if hasattr(self, "_paper_card_labels"):
            self._paper_card_labels["state"].setText("無法讀取（不等於持倉 0 檔）" if error else "背景讀取中")
            self._paper_card_labels["missing"].setText("Paper 狀態或資料庫讀取失敗" if error else "待核對")
            self._paper_card_labels["next"].setText("展開完整診斷查看錯誤後再重讀。" if error else "等待本次讀取完成。")

    def _refresh_paper_account(self) -> None:
        self._load_paper_readiness()
        if not self.async_refresh or self._paper_weekly_is_open():
            self._load_paper_weekly_evidence()

    def _paper_weekly_is_open(self) -> bool:
        return self._visible_secondary_tab == "audit" or (
            self._visible_secondary_tab == "paper"
            and not self._v2_workspace_mounted
            and self.paper_diagnostics_toggle.isChecked()
        )

    def _on_paper_weekly_days_changed(self, _days: int) -> None:
        if self.async_refresh and self._paper_weekly_is_open():
            self._load_paper_weekly_evidence()

    def _select_paper_chart(self, chart_key: str) -> None:
        index = self.paper_chart_selector.findData(chart_key)
        if index >= 0:
            self.paper_chart_selector.setCurrentIndex(index)

    def _sync_product_paper_charts(self) -> None:
        readiness = getattr(self, "_paper_readiness", None)
        reason = self.paper_nav_comparison_widget.unavailable_reason
        has_nav = not reason
        has_weights = bool(readiness is not None and readiness.latest_positions)
        compact = self.paper_charts_layout.direction() == QBoxLayout.TopToBottom
        show_selector = compact and has_nav and has_weights
        selected = self.paper_chart_selector.currentData()
        self.paper_chart_switcher.setVisible(show_selector)
        for key, btn in getattr(self, "_paper_chart_buttons", {}).items():
            btn.setChecked(selected == key)
        self.paper_nav_comparison_widget.setVisible(has_nav and (not show_selector or selected == "nav"))
        show_weights = has_weights and (not show_selector or selected == "weights")
        self.paper_weight_chart.setVisible(show_weights)
        self.paper_weight_comparison_label.setVisible(show_weights)
        self.paper_nav_notice.setText(
            "可從「查看資料稽核」核對快照日期與資料來源。"
            if reason and reason == self.paper_overview_metrics.text() and readiness is None
            else reason
        )
        self.paper_nav_notice.setVisible(bool(reason))
        self.paper_open_audit_button.setVisible(bool(reason))

    def _sync_product_paper_snapshot_layout(self, has_rows: bool) -> None:
        self.paper_snapshot_empty_filler.hide()
        self.paper_snapshot_table.setVisible(has_rows)
        self._paper_positions_group.setSizePolicy(
            QSizePolicy.Preferred, QSizePolicy.Expanding if has_rows else QSizePolicy.Maximum
        )
        layout = self._paper_overview_layout
        if has_rows:
            ensure_visible_rows(self.paper_snapshot_table, 4)
        layout.setStretchFactor(self.paper_workspace_columns, 0)
        layout.setStretch(layout.count() - 1, 1)

    def _set_paper_diagnostics_expanded(self, expanded: bool) -> None:
        self.paper_diagnostics_panel.setVisible(expanded)
        self.paper_diagnostics_toggle.setText(
            "收合來源與完整診斷" if expanded else "展開來源與完整診斷"
        )
        if self.async_refresh and not self._v2_workspace_mounted:
            if expanded and self._paper_weekly_is_open():
                self._load_paper_weekly_evidence()
            elif not expanded:
                self._cancel_section_read("paper_weekly")

    def _render_paper_readiness(self, overview: _PaperOverviewRead) -> None:
        result = overview.readiness
        account_namespace = getattr(self.paper_readiness_service, "portfolio_id", None) or "未知"
        status_text = _paper_status_text(result.status)
        cost_status_text = _paper_status_text(result.cost_ledger_status)
        weekly_status_text = _paper_status_text(result.weekly_report_status)
        total_text = (
            f"TWD {result.latest_total_value:,.2f}"
            if result.latest_total_value is not None
            else "未知"
        )
        cash_text = f"TWD {result.latest_cash:,.2f}" if result.latest_cash is not None else "未知"
        has_latest_snapshot = bool(result.latest_snapshot_id and result.latest_snapshot_date)
        holding_count = f"{result.latest_position_count} 檔" if has_latest_snapshot else "未知"
        benchmark_text = (
            f"{result.benchmark_observation_count} 筆（"
            f"{_paper_date_range(result.benchmark_first_date, result.benchmark_latest_date)}）"
            if result.benchmark_observation_count
            else "尚無"
        )
        snapshot_range_text = _paper_date_range(
            result.first_snapshot_date,
            result.latest_snapshot_date,
        )
        cost_range_text = (
            _paper_date_range(
                result.cost_ledger_first_date,
                result.cost_ledger_latest_date,
            )
            if result.cost_record_count
            else "無成交紀錄"
        )
        self.paper_readiness_summary_label.setText(
            f"Paper Portfolio｜資料核對：{status_text}｜snapshot 新鮮度："
            f"{_paper_freshness_status_text(result.freshness_status)}｜持倉行情："
            f"{_paper_mark_data_freshness_text(result.mark_data_freshness_status)}｜標記價核對："
            f"{_paper_mark_price_reconciliation_text(result.mark_price_reconciliation_status)}\n"
            f"snapshot 區間：{snapshot_range_text}｜"
            f"raw 累積 {result.snapshot_count} 筆｜持倉 {holding_count}｜"
            f"總值 {total_text}｜現金 {cash_text}\n"
            f"Equal Weight：{benchmark_text}｜"
            f"成本帳：{cost_status_text}（{result.cost_record_count} 筆；{cost_range_text}）｜"
            f"週報：{weekly_status_text}"
        )
        self.paper_identity_label.setText(
            f"帳戶命名空間：{account_namespace}｜最新 snapshot ID：{result.latest_snapshot_id or '未知'}"
        )
        self.paper_overview_metrics.setText(
            f"{account_namespace}｜快照日 {result.latest_snapshot_date or '未知'}"
            f"｜{_paper_freshness_status_text(result.freshness_status, raw=False)}\n"
            f"總值 {total_text}　　現金 {cash_text}　　持倉 {holding_count}"
        )
        if hasattr(self, "_paper_card_labels"):
            if result.status == "not_configured":
                state_summary = "尚未配置來源（不推定為持倉 0 檔）"
            elif result.snapshot_count == 0:
                state_summary = f"{status_text}｜尚無 snapshot（非 0 持倉）"
            else:
                state_summary = (
                    f"{status_text}｜持倉 {holding_count}"
                    f"｜總值 {total_text}"
                )
            missing_parts = []
            if result.snapshot_count == 0:
                missing_parts.append("Paper snapshot 尚未建立或路徑未設定")
            elif result.freshness_status != "current":
                missing_parts.append(f"snapshot 新鮮度：{_paper_freshness_status_text(result.freshness_status)}")
            if not result.benchmark_observation_count:
                missing_parts.append("尚無 Equal Weight 基準")
            if result.cost_record_count == 0:
                missing_parts.append("尚無 Paper 成交／成本紀錄")
            if result.weekly_report_status in {"missing", "not_computable", "not_configured", "unavailable"}:
                missing_parts.append(f"週報：{weekly_status_text}")
            next_parts = []
            if result.snapshot_count == 0:
                next_parts.append("先確認 Paper snapshot 設定或重讀狀態")
            if result.cost_record_count == 0:
                next_parts.append("需要登記模擬成交時，可先匯出範本再「匯入 Paper 成交 CSV」")
            if not result.benchmark_observation_count:
                next_parts.append("有 snapshot 後可用「預覽／更新 Equal Weight」建立基準")
            if not next_parts:
                next_parts.append("點「計算最近週報」或檢視下方明細表。")
            self._paper_card_labels["state"].setText(state_summary)
            self._paper_card_labels["missing"].setText("；".join(missing_parts) if missing_parts else "核心 snapshot 與成本帳已就緒。")
            self._paper_card_labels["next"].setText("；".join(next_parts))
        details = [
            f"帳戶命名空間：{account_namespace}｜最新 snapshot ID：{result.latest_snapshot_id or '未知'}",
            f"Paper snapshot 新鮮度：{_paper_freshness_status_text(result.freshness_status)}",
            f"預期最新 snapshot 日期：{result.freshness_expected_date or '未知'}",
            f"持倉標記行情新鮮度：{_paper_mark_data_freshness_text(result.mark_data_freshness_status)}",
            f"標記價格值核對：{_paper_mark_price_reconciliation_text(result.mark_price_reconciliation_status)}",
            f"status：{_paper_status_text(result.latest_status)}",
            f"snapshot 覆蓋：{snapshot_range_text}｜{result.snapshot_count} 筆",
            (
                f"Equal Weight 覆蓋：{_paper_date_range(result.benchmark_first_date, result.benchmark_latest_date)}｜"
                f"{result.benchmark_observation_count} 筆"
            ),
            f"成交成本覆蓋：{cost_range_text}｜{result.cost_record_count} 筆",
            f"snapshot DB：{result.state_db_path}",
            f"daily status：{result.status_path}",
            f"benchmark DB：{result.benchmark_db_path or '未設定 PAPER_EQUAL_WEIGHT_BENCHMARK_PATH'}",
            f"cost ledger DB：{result.cost_ledger_db_path or '未設定 PAPER_TRADE_LEDGER_PATH'}",
            (
                f"成本帳：{cost_status_text}｜"
                f"總成本 {result.cost_total_cost if result.cost_total_cost is not None else 'N/A'}｜"
                f"full fill {result.filled_event_count}／partial fill {result.partial_fill_event_count}／"
                f"reject {result.rejected_event_count}／override {result.override_event_count}"
            ),
            (
                f"欄位缺口：execution gap {result.missing_execution_gap_count} 筆、"
                f"turnover {result.missing_turnover_count} 筆、"
                f"future-dated fill {result.future_dated_event_count} 筆"
            ),
            "研究用途；read_only=true、writes_allowed=false、broker_execution=false、auto_rebalance_allowed=false。",
        ]
        details.extend(
            f"新鮮度診斷：{_paper_diagnostic_text(item)}"
            for item in result.freshness_diagnostics
        )
        details.extend(
            f"持倉行情診斷：{_paper_diagnostic_text(item)}"
            for item in result.mark_data_freshness_diagnostics
        )
        details.extend(
            f"標記價核對診斷：{_paper_diagnostic_text(item)}"
            for item in result.mark_price_reconciliation_diagnostics
        )
        details.extend(f"阻擋：{_paper_diagnostic_text(item)}" for item in result.blockers)
        details.extend(f"警告：{_paper_diagnostic_text(item)}" for item in result.warnings)
        self.paper_readiness_detail_label.setText("\n".join(details))

        paper_series = overview.paper_nav
        bench_series = overview.benchmark_nav
        empty_chart_reason = ""
        if result.status == "not_configured":
            empty_chart_reason = "Paper 來源尚未設定；缺件不推算淨值走勢，也不補零。"
        elif len(paper_series) < 2 or len(bench_series) < 2:
            empty_chart_reason = (
                f"淨值對照需要至少 2 個共同日期，目前快照 {len(paper_series)} 筆、等權基準 {len(bench_series)} 筆。"
            )
        self.paper_nav_comparison_widget.set_series(
            paper_series,
            bench_series,
            empty_reason=empty_chart_reason,
        )
        self.paper_nav_comparison_widget.setVisible(not self._v2_workspace_mounted or not empty_chart_reason)

        target_weights_bp = overview.target_weights_bp
        if target_weights_bp:
            self.paper_weight_comparison_label.setText(
                f"參考目標／實際權重：baseline 與快照的推薦來源一致（{len(target_weights_bp)} 檔）；"
                "尚未驗證此基準是否由該快照採用，僅供參考；未列標的顯示「未知」。"
            )
        else:
            self.paper_weight_comparison_label.setText(
                "目標／實際權重對照：目標權重未知（缺少基準、快照來源不一致或無法核對）；實際權重依最新 snapshot，不補零。"
            )
        self.paper_weight_chart.set_rows(
            [
                (item.stock_code, item.weight_bp, (target_weights_bp or {}).get(item.stock_code))
                for item in result.latest_positions
            ],
            empty="最新快照沒有持倉。" if has_latest_snapshot else "最新快照身分缺件，權重未知。",
        )
        self.paper_weight_chart.setVisible(
            not self._v2_workspace_mounted or bool(result.latest_positions)
        )
        if self._v2_workspace_mounted:
            self._render_product_paper_audit(result)
            self._sync_product_paper_charts()

        columns = ["日期", "證券代號", "股數", "標記價格", "市值", "實際權重(bp)", "參考目標(bp)", "相對參考差距(bp)"]
        rows = []
        for item in result.latest_positions:
            target_bp = target_weights_bp.get(item.stock_code) if target_weights_bp else None
            target_text = str(target_bp) if target_bp is not None else "未知"
            diff_text = f"{item.weight_bp - target_bp:+d}" if target_bp is not None else "未知"
            rows.append(
                {
                    "日期": result.latest_snapshot_date or "N/A",
                    "證券代號": item.stock_code,
                    "股數": item.quantity,
                    "標記價格": str(item.mark_price),
                    "市值": str(item.market_value),
                    "實際權重(bp)": item.weight_bp,
                    "參考目標(bp)": target_text,
                    "相對參考差距(bp)": diff_text,
                }
            )
        if not rows:
            if not has_latest_snapshot:
                snapshot_note = (
                    "尚無 Paper snapshot" if result.snapshot_count == 0 else "最新 Paper snapshot 身分未能核對"
                )
                empty_text = (
                    f"{snapshot_note}。帳戶命名空間：{account_namespace}｜"
                    f"raw 累積 {result.snapshot_count} 筆｜持倉未知｜snapshot identity：未知。"
                )
            else:
                empty_text = (
                    "已有 Paper snapshot，但最新 snapshot 沒有持倉。"
                    f"帳戶命名空間：{account_namespace}｜snapshot ID：{result.latest_snapshot_id or '未知'}｜"
                    f"日期：{result.latest_snapshot_date or '未知'}｜"
                    f"raw 累積 {result.snapshot_count} 筆｜持倉 {result.latest_position_count} 檔。"
                )
            self.paper_snapshot_empty_label.setText(empty_text)
            self.paper_snapshot_empty_label.show()
            self.paper_snapshot_table.hide()
            self.paper_snapshot_empty_filler.setVisible(not self._v2_workspace_mounted)
            if self._v2_workspace_mounted:
                self._sync_product_paper_snapshot_layout(False)
            self._set_paper_snapshot_model(
                PandasTableModel(pd.DataFrame(columns=columns))
            )
            return
        self.paper_snapshot_empty_label.hide()
        self.paper_snapshot_empty_filler.hide()
        if self._v2_workspace_mounted:
            self._sync_product_paper_snapshot_layout(True)
        else:
            self.paper_snapshot_table.show()
        self._set_paper_snapshot_model(PandasTableModel(pd.DataFrame(rows, columns=columns)))
        self.paper_snapshot_table.resizeColumnsToContents()
        clamp_table_column_widths(self.paper_snapshot_table)

    @staticmethod
    def _set_audit_value_tone(label: QLabel, tone: str) -> None:
        color_map = {
            "ready": MIDNIGHT_ANALYST.success,
            "warning": MIDNIGHT_ANALYST.warning,
            "danger": MIDNIGHT_ANALYST.danger,
        }
        color = color_map.get(tone, MIDNIGHT_ANALYST.text_primary)
        label.setStyleSheet(f"color: {color};")

    def _render_product_paper_audit(self, readiness: Any) -> None:
        values = self._paper_audit_values
        if readiness is None:
            self.paper_audit_overall.setText("資料核對｜目前無法取得帳戶狀態")
            names: tuple[str, ...] = ("帳戶快照", "持倉行情", "等權基準", "成交成本帳")
            if not self.async_refresh:
                names += ("週報",)
            for name in names:
                values[name].setText("狀態未知｜請重讀帳戶快照或查看完整診斷。")
                self._set_audit_value_tone(values[name], "warning")
            return
        self.paper_audit_overall.setText(f"資料核對｜{_paper_status_text(readiness.status, raw=False)}")
        snapshot_status = (
            _paper_freshness_status_text(readiness.freshness_status, raw=False)
            if readiness.latest_snapshot_id else "缺少可核對快照"
        )
        values["帳戶快照"].setText(
            f"{snapshot_status}｜最新 {readiness.latest_snapshot_date or '未知'}"
            f"｜預期 {readiness.freshness_expected_date or '未知'}"
        )
        self._set_audit_value_tone(
            values["帳戶快照"],
            "ready" if readiness.latest_snapshot_id and readiness.freshness_status == "fresh" else "warning",
        )
        values["持倉行情"].setText(
            f"{_paper_mark_data_freshness_text(readiness.mark_data_freshness_status, raw=False)}"
            f"｜行情日 {readiness.mark_data_observed_date or '未知'}"
            f"｜{_paper_mark_price_reconciliation_text(readiness.mark_price_reconciliation_status, raw=False)}"
        )
        self._set_audit_value_tone(
            values["持倉行情"],
            "ready" if readiness.mark_data_freshness_status == "fresh" and readiness.mark_price_reconciliation_status == "matched" else "warning",
        )
        values["等權基準"].setText(
            f"{readiness.benchmark_observation_count} 筆｜"
            f"{_paper_date_range(readiness.benchmark_first_date, readiness.benchmark_latest_date)}"
            if readiness.benchmark_observation_count else "缺少可讀取的等權基準觀測"
        )
        self._set_audit_value_tone(
            values["等權基準"],
            "ready" if readiness.benchmark_observation_count >= 2 else "warning",
        )
        costs = _paper_status_text(readiness.cost_ledger_status, raw=False)
        if readiness.cost_record_count or readiness.cost_ledger_status == "ready":
            costs += (
                f"｜{readiness.cost_record_count} 筆｜"
                f"{_paper_date_range(readiness.cost_ledger_first_date, readiness.cost_ledger_latest_date)}"
            )
        values["成交成本帳"].setText(costs)
        self._set_audit_value_tone(
            values["成交成本帳"],
            "ready" if readiness.cost_ledger_status == "ready" else ("danger" if readiness.cost_ledger_status in ("missing", "blocked") else "warning"),
        )
        values["週報"].setText(_paper_status_text(readiness.weekly_report_status, raw=False))
        self._set_audit_value_tone(
            values["週報"],
            "ready" if readiness.weekly_report_status == "ready" else "warning",
        )

    def _load_paper_weekly_evidence(self) -> None:
        """只讀重建最近 Paper 週報；沒有完整 evidence 時明確顯示原因。"""
        expected_days = int(self.paper_weekly_expected_days.value())
        if self.async_refresh:
            self._clear_paper_weekly(f"正在背景讀取最近週報（預期 {expected_days} 個交易日）…")
            service = self.paper_weekly_evidence_service
            self._queue_section_read(
                "paper_weekly", lambda: service.build_latest(expected_trading_days=expected_days),
                self._apply_paper_weekly_evidence, self._paper_weekly_failed,
            )
            return
        try:
            self._apply_paper_weekly_evidence(
                self.paper_weekly_evidence_service.build_latest(expected_trading_days=expected_days)
            )
        except Exception as exc:
            self._paper_weekly_failed(str(exc))

    def _apply_paper_weekly_evidence(self, result) -> None:
        self._paper_weekly_evidence = result
        self._render_paper_weekly_evidence(result)

    def _paper_weekly_failed(self, message: str) -> None:
        logger.error("Failed to load paper portfolio weekly evidence: %s", message)
        self._clear_paper_weekly("最近週報｜讀取失敗；詳細原因請展開來源與完整診斷。", error=message)

    def _clear_paper_weekly(self, status: str, *, error: str | None = None) -> None:
        self._paper_weekly_evidence = None
        self.paper_weekly_summary_label.setText(status)
        self.paper_weekly_report_label.setText(f"Paper 週報讀取失敗；未修改任何資料。診斷：{error}" if error else status)
        if self._v2_workspace_mounted:
            label = self._paper_audit_values["週報"]
            label.setText("讀取失敗｜查看完整診斷" if error else status)
            self._set_audit_value_tone(label, "danger" if error else "muted")

    def _render_paper_weekly_evidence(self, result) -> None:
        status_text = _paper_status_text(result.status)
        if result.report is None:
            summary = (
                f"最近週報｜狀態：{status_text}｜"
                f"區間 {result.period_start or 'N/A'} → {result.period_end or 'N/A'}｜"
                f"snapshot {result.snapshot_count} 筆／benchmark {result.benchmark_observation_count} 筆／"
                f"成本列 {result.cost_record_count} 筆"
            )
        else:
            report = result.report
            summary = (
                f"最近週報｜狀態：{status_text}｜"
                f"區間 {report.period_start} → {report.period_end}｜"
                f"觀測 {report.observed_trading_days}/{result.expected_trading_days} 交易日\n"
                f"毛報酬 {report.gross_return_bp} bp｜淨報酬 {report.net_return_bp} bp｜"
                f"Equal Weight {report.benchmark_return_bp} bp｜超額 {report.net_excess_return_bp} bp｜"
                f"成本 TWD {report.total_cost}｜換手 {report.turnover_bp} bp｜"
                f"資料品質 {report.data_quality}"
            )
        self.paper_weekly_summary_label.setText(summary)
        if self._v2_workspace_mounted:
            self.paper_weekly_summary_label.setVisible(result.report is not None)
            status = _paper_status_text(result.weekly_report_status, raw=False)
            if result.blockers:
                status += f"｜{_paper_diagnostic_text(result.blockers[0], raw=False)}"
            self._paper_audit_values["週報"].setText(
                f"{status}｜{_paper_date_range(result.period_start, result.period_end)}"
            )
            self._set_audit_value_tone(
                self._paper_audit_values["週報"],
                "ready" if result.weekly_report_status == "ready" else "warning",
            )
        details = [
            f"週報 evidence：{_paper_status_text(result.weekly_report_status)}",
            f"snapshot DB：{result.state_db_path}",
            f"benchmark DB：{result.benchmark_db_path or '未設定'}",
            f"cost ledger DB：{result.cost_ledger_db_path or '未設定'}",
            "研究用途；research_only=true、investment_effectiveness_claim=false、"
            "read_only=true、writes_allowed=false、broker_execution=false、auto_rebalance_allowed=false。",
        ]
        details.extend(f"阻擋：{_paper_diagnostic_text(item)}" for item in result.blockers)
        details.extend(f"警告：{_paper_diagnostic_text(item)}" for item in result.warnings)
        if result.report is not None:
            details.extend(f"報告警告：{item}" for item in result.report.warnings)
        if result.diagnostics:
            details.extend(f"診斷：{item}" for item in result.diagnostics)
        self.paper_weekly_report_label.setText(summary + "\n" + "\n".join(details))

    def _build_paper_benchmark(self) -> None:
        """預覽 Equal Weight benchmark 的初次建立或缺日追加。"""
        config = self.portfolio_service.config
        configured_market_db = getattr(config, "db_file", None)
        if configured_market_db is None:
            configured_market_db = Path(getattr(config, "data_dir", config.output_root)) / "sqlite" / "twstock.db"
        market_db_path = Path(configured_market_db)
        try:
            preview = self.paper_benchmark_builder.preview_update(
                baseline_path=self.paper_readiness_service.baseline_path,
                state_db_path=self.paper_readiness_service.state_db_path,
                market_db_path=market_db_path,
                output_ledger_path=self.paper_readiness_service.benchmark_db_path,
            )
        except Exception as exc:
            logger.error("Paper Equal Weight benchmark preview failed: %s", exc)
            QMessageBox.warning(
                self,
                "Equal Weight benchmark 無法預覽",
                f"未建立任何檔案。\n診斷：{exc}",
            )
            return

        output_path = preview.build_preview.output_ledger_path
        if preview.append_count == 0:
            QMessageBox.information(
                self,
                "Equal Weight benchmark 已是最新",
                f"已核對 {preview.existing_count} 筆既有觀測與目前因果重算完全一致；"
                f"最新日：{preview.build_preview.latest_date}。\n沒有寫入資料：\n{output_path}",
            )
            return
        build = preview.build_preview
        append_range = f"{preview.append_first_date} → {preview.append_latest_date}"
        summary = (
            f"固定成分：{build.constituent_count} 檔（{', '.join(build.constituents)}）\n"
            f"完整重算觀測：{build.observation_count} 筆｜{build.first_date} → {build.latest_date}\n"
            f"既有且已核對：{preview.existing_count} 筆｜將追加：{preview.append_count} 筆（{append_range}）\n"
            f"最新值：TWD {build.latest_value}\n"
            f"baseline：{build.baseline_path}\n"
            f"snapshot DB：{build.state_db_path}\n"
            f"市場 DB（只讀 T-1）：{build.market_db_path}\n"
            f"目標 ledger：{output_path}\n\n"
            "按『是』才會建立或追加研究用 benchmark。只追加目前完整因果重算中缺少的連續尾段；"
            "既有列不同、缺行或重算不一致時拒絕更新。不修改市場 DB、Paper snapshot、手動 Portfolio，也不會下單。"
        )
        if QMessageBox.question(
            self,
            "確認更新 Equal Weight benchmark",
            summary,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            built_path = self.paper_benchmark_builder.commit_update(preview, confirm=True)
        except Exception as exc:
            logger.error("Paper Equal Weight benchmark build failed: %s", exc)
            QMessageBox.warning(self, "Equal Weight benchmark 未更新", str(exc))
            return
        self._refresh_paper_account()
        QMessageBox.information(
            self,
            "Equal Weight benchmark 已更新",
            f"已核對既有 {preview.existing_count} 筆並追加 {preview.append_count} 筆 benchmark observation：\n{built_path}\n\n"
            "這只補齊 benchmark 輸入；Paper Trade Ledger 仍需真實 execution fills 才能計算成本後週報。",
        )

    def _load_stress_lab(
        self,
        _checked: bool = False,
        *,
        portfolio: PortfolioDTO | None = None,
    ):
        """以目前持倉做唯讀情境投影；不寫入任何資料或交易紀錄。"""
        scenario_id = str(self.stress_scenario_combo.currentData() or "fast_drop")
        if self.async_refresh:
            self._clear_stress_lab_result(summary="正在背景計算情境…", detail="")
            if self._applied_portfolio_generation != self._refresh_generation:
                self.stress_summary_label.setText("等待本次持倉載入後計算情境…")
                return
            current = portfolio if portfolio is not None else self._last_portfolio_dto
            assert current is not None
            service = self.stress_lab_service
            self._queue_section_read(
                "stress", lambda: service.evaluate_positions(list(current.positions), scenario_id=scenario_id),
                self._apply_stress_lab, self._stress_lab_failed,
            )
            return
        try:
            positions = (
                list(portfolio.positions)
                if portfolio is not None
                else self.portfolio_service.list_positions()
            )
            self._apply_stress_lab(self.stress_lab_service.evaluate_positions(positions, scenario_id=scenario_id))
        except Exception as exc:
            self._stress_lab_failed(str(exc))

    def _apply_stress_lab(self, result) -> None:
        self._stress_result = result
        self._render_stress_lab(result)
        self.btn_save_stress_history.setEnabled(True)

    def _stress_lab_failed(self, message: str) -> None:
        logger.error("Failed to load portfolio stress lab: %s", message)
        self._clear_stress_lab_result(summary="情境壓力測試載入失敗；未修改持倉。", detail=f"診斷：{message}")

    def _on_stress_scenario_changed(self, _index: int) -> None:
        """情境選擇改變後，舊結果不得繼續呈現或保存。"""

        self._cancel_section_read("stress")
        self._refresh_stress_scenario_preview()
        self._clear_stress_lab_result(
            summary="情境已變更；請重新執行情境。",
            detail="舊結果已清除。按「執行情境」後，才能保存新的研究快照。",
        )

    def _refresh_stress_scenario_preview(self) -> None:
        """只呈現原情境定義；不執行投影，也不暗示已有結果。"""

        scenario_id = self.stress_scenario_combo.currentData()
        if not isinstance(scenario_id, str) or not scenario_id.strip():
            self.stress_scenario_preview_label.setText(
                "情境資訊：未知（目前沒有選定情境）；尚未取得計算結果。"
            )
            return

        scenario = self._stress_scenarios_by_id.get(scenario_id.strip())
        if scenario is None:
            self.stress_scenario_preview_label.setText(
                "情境資訊：未知（此選項沒有對應的 StressScenarioDefinition）；"
                "尚未取得計算結果。"
            )
            return

        description = str(getattr(scenario, "description", "") or "").strip()
        description_text = description or "未知（情境定義未提供說明）。"
        lines = [
            f"情境說明（不是計算結果）：{description_text}",
        ]

        supported = getattr(scenario, "supported", None)
        if supported is True:
            lines.append("服務支援狀態：支援。")
        elif supported is False:
            lines.append(
                "依情境定義：目前不支援、不可計算；實際執行診斷仍依結果顯示。"
            )
        else:
            lines.append("服務支援狀態：未知（定義未提供）。")

        required_inputs = getattr(scenario, "required_inputs", None)
        if isinstance(required_inputs, (tuple, list)):
            required_tokens = tuple(
                token.strip()
                for token in required_inputs
                if isinstance(token, str) and token.strip()
            )
            if required_tokens:
                readable_names = {
                    "sector_or_concept_exposures": "持倉產業／概念曝險標籤",
                    "price_source_availability": "價格來源可用性",
                }
                readable_inputs = "、".join(
                    readable_names.get(token, token) for token in required_tokens
                )
                lines.append(f"必要輸入：{readable_inputs}。")
            elif required_inputs:
                lines.append("必要輸入：未知（定義欄位無法辨識）。")
            else:
                lines.append("必要輸入：無。")
        else:
            lines.append("必要輸入：未知（定義未提供）。")

        self.stress_scenario_preview_label.setText("\n".join(lines))

    def _clear_stress_lab_result(self, *, summary: str, detail: str) -> None:
        """清除失效結果並同步保存按鈕狀態。"""

        self._stress_result = None
        self.stress_summary_label.setText(summary)
        self.stress_detail_label.setText(detail)
        self.stress_positions_table.setModel(
            PandasTableModel(pd.DataFrame(columns=["證券代號", "狀態"]))
        )
        self.stress_positions_table.setMaximumHeight(150)
        self.stress_position_source_detail_label.setText(
            "選取一列持倉，可核對該列同次報價來源與完整 SHA-256。"
        )
        self.btn_save_stress_history.setEnabled(False)

    def _render_stress_lab(self, result) -> None:
        status_labels = {
            "ready": "可計算",
            "partial": "部分可計算",
            "not_computable": "不可計算",
        }
        status_text = status_labels.get(str(result.status), str(result.status))
        if result.base_market_value is None:
            value_text = "基準市值：N/A"
        else:
            value_text = (
                f"基準市值：TWD {result.base_market_value:,.2f}｜"
                f"壓力後：TWD {result.stressed_market_value:,.2f}｜"
                f"變動：TWD {result.value_delta:+,.2f}"
            )
        self.stress_summary_label.setText(
            f"{result.scenario.label}｜狀態：{status_text}｜"
            f"已標記 {result.priced_position_count}/{result.total_position_count} 檔\n"
            f"{value_text}"
        )
        diagnostics = [
            *(f"阻擋：{_stress_diagnostic_text(item)}" for item in result.blockers),
            *(f"警告：{_stress_diagnostic_text(item)}" for item in result.warnings),
        ]
        if result.missing_price_codes:
            diagnostics.append(
                f"缺最新價：{', '.join(result.missing_price_codes)}；只計算已標記持倉。"
            )
        incomplete_provenance_codes = []
        for item in result.positions:
            freshness_raw = getattr(item, "quote_freshness_status", None)
            freshness_code = getattr(freshness_raw, "value", freshness_raw)
            has_complete_provenance = all(
                str(value or "").strip()
                for value in (
                    getattr(item, "quote_data_date", None),
                    getattr(item, "quote_source_id", None),
                    getattr(item, "quote_source_snapshot_hash", None),
                )
            ) and str(freshness_code or "").strip().lower() not in {
                "",
                "unverified",
                "unknown",
            }
            if not has_complete_provenance:
                incomplete_provenance_codes.append(str(item.stock_code))
        if incomplete_provenance_codes:
            diagnostics.append(
                "報價來源資訊不完整：以下已標價持倉的同次資料日、來源 ID、"
                "來源快照 hash 或 freshness 未提供或未核實；逐列未知照實顯示，"
                "不以其他持倉推定："
                f"{', '.join(incomplete_provenance_codes)}。"
            )
        future_quote_codes = [
            str(item.stock_code)
            for item in result.positions
            if getattr(item, "quote_freshness_status", None) == "future_rejected"
        ]
        if future_quote_codes:
            diagnostics.append(
                "報價資料日超前且來源判定為拒用："
                f"{', '.join(future_quote_codes)}；此情境數值不得作為有效行情判讀。"
            )
        diagnostics.append("研究用途；情境不是預測，不代表投資有效性或可交易性。")
        self.stress_detail_label.setText("\n".join(diagnostics))

        rows = []
        for item in result.positions:
            quote_data_date = _stress_quote_metadata_text(
                getattr(item, "quote_data_date", None)
            )
            quote_source_id = _stress_quote_metadata_text(
                getattr(item, "quote_source_id", None)
            )
            quote_freshness_raw = getattr(item, "quote_freshness_status", None)
            quote_freshness_code = getattr(
                quote_freshness_raw, "value", quote_freshness_raw
            )
            quote_freshness = (
                _quote_freshness_status_text(str(quote_freshness_code).strip())
                if quote_freshness_code
                and str(quote_freshness_code).strip().lower()
                != "unknown"
                else "未知"
            )
            quote_hash = _stress_quote_metadata_text(
                getattr(item, "quote_source_snapshot_hash", None)
            )
            quote_summary = (
                f"{quote_data_date}｜{quote_source_id}｜{quote_freshness}"
            )
            quote_detail = "\n".join(
                (
                    f"持倉：{item.stock_code} {item.stock_name}",
                    f"報價資料日：{quote_data_date}",
                    f"來源 ID：{quote_source_id}",
                    f"Freshness：{quote_freshness}",
                    f"來源快照 SHA-256：{quote_hash}",
                )
            )
            rows.append({
                "證券代號": item.stock_code,
                "證券名稱": item.stock_name,
                "計算輸入": f"{item.quantity} 股 × TWD {item.mark_price}/股",
                "報價來源": quote_summary,
                "基準市值": str(item.base_value),
                "衝擊(bp)": item.shock_bp,
                "壓力後市值": str(item.stressed_value),
                "變動": str(item.value_delta),
                "狀態": item.status,
                _STRESS_QUOTE_DETAIL_COLUMN: quote_detail,
            })
        columns = [
            "證券代號",
            "證券名稱",
            "計算輸入",
            "報價來源",
            "基準市值",
            "衝擊(bp)",
            "壓力後市值",
            "變動",
            "狀態",
        ]
        model = _StressPositionsTableModel(
            pd.DataFrame(rows, columns=[*columns, _STRESS_QUOTE_DETAIL_COLUMN])
        )
        model.setVisibleColumns(columns)
        self.stress_positions_table.setModel(model)
        model_index = self.stress_positions_table.selectionModel()
        model_index.currentRowChanged.connect(self._show_stress_position_source_detail)
        model.layoutChanged.connect(self._sync_stress_position_source_detail)
        self.stress_position_source_detail_label.setText(
            "選取一列持倉，可核對該列同次報價來源與完整 SHA-256。"
        )
        self.stress_positions_table.resizeColumnsToContents()
        clamp_table_column_widths(self.stress_positions_table)
        source_column = columns.index("報價來源")
        self.stress_positions_table.setColumnWidth(source_column, 230)
        self._constrain_stress_positions_table_height()

    def _constrain_stress_positions_table_height(self) -> None:
        """少量列收緊表格空白；大量列在表內捲動並保留來源明細可見。"""

        table = self.stress_positions_table
        row_count = table.model().rowCount()
        header_height = table.horizontalHeader().sizeHint().height()
        row_height = table.verticalHeader().defaultSectionSize()
        scroll_height = table.horizontalScrollBar().sizeHint().height()
        desired_height = (
            header_height
            + min(max(row_count, 2), 8) * row_height
            + scroll_height
            + table.frameWidth() * 2
            + 8
        )
        table.setMaximumHeight(min(420, max(150, desired_height)))

    def _show_stress_position_source_detail(
        self, current: QModelIndex, _previous: QModelIndex
    ) -> None:
        """展示使用者明選列的完整同次報價身份，可選取複製 SHA-256。"""

        if (
            not current.isValid()
            or current.model() is not self.stress_positions_table.model()
            or current.row() >= len(self.stress_positions_table.model()._dataframe)
        ):
            self.stress_position_source_detail_label.setText(
                "選取一列持倉，可核對該列同次報價來源與完整 SHA-256。"
            )
            return
        self.stress_position_source_detail_label.setText(
            str(
                self.stress_positions_table.model()._dataframe.iloc[current.row()][
                    _STRESS_QUOTE_DETAIL_COLUMN
                ]
            )
        )

    def _sync_stress_position_source_detail(self) -> None:
        """排序後依目前可見列重讀明細，避免保留排序前另一列的 hash。"""

        selection = self.stress_positions_table.selectionModel()
        if selection is None:
            return
        self._show_stress_position_source_detail(
            selection.currentIndex(), QModelIndex()
        )

    def _load_stress_history(self) -> None:
        """只讀顯示已保存的 Stress Lab 研究快照；缺資料庫時不初始化。"""
        if self.async_refresh:
            self._clear_stress_history("正在背景讀取情境歷史…")
            self._queue_section_read(
                "stress_history", self.stress_history_read_service.inspect,
                self._apply_stress_history, self._stress_history_failed,
            )
            return
        self._clear_stress_history_card()
        try:
            self._apply_stress_history(self.stress_history_read_service.inspect())
        except Exception as exc:
            self._stress_history_failed(str(exc))

    def _apply_stress_history(self, result) -> None:
        self._stress_history_result = result
        self._render_stress_history(result)

    def _stress_history_failed(self, message: str) -> None:
        logger.error("Failed to load portfolio stress history: %s", message)
        self._clear_stress_history(f"Stress 歷史讀取失敗；未修改任何資料。診斷：{message}")

    def _clear_stress_history(self, status: str) -> None:
        self._stress_history_result = None
        self.stress_history_summary_label.setText(status)
        self.stress_history_table.setModel(PandasTableModel(pd.DataFrame(columns=["執行時間", "情境", "狀態"])))
        self._constrain_stress_history_table_height()
        self._stress_history_display_records = []
        self._stress_history_records_by_id = {}
        self._clear_stress_history_card()

    def _render_stress_history(self, result) -> None:
        self._clear_stress_history_card()
        status_labels = {
            "ready": "可用",
            "partial": "部分完成",
            "degraded": "降級",
            "not_configured": "尚未配置",
        }
        status_text = status_labels.get(str(result.status), str(result.status))
        self.stress_history_summary_label.setText(
            f"Stress 歷史｜狀態：{status_text}｜保存 {len(result.records)} 筆｜"
            f"資料庫：{result.db_path}\n"
            "研究用途；research_only=true、investment_effectiveness_claim=false、"
            "read_only=true、writes_allowed=false。"
            + ("\n" + "\n".join(f"阻擋：{item}" for item in result.blockers) if result.blockers else "")
            + ("\n" + "\n".join(f"警告：{item}" for item in result.warnings) if result.warnings else "")
        )
        self._stress_history_display_records = list(result.records)
        self._stress_history_records_by_id = {
            record.record_id: record for record in result.records
        }
        rows = [
            {
                "__record_id": item.record_id,
                "執行時間": item.run_at,
                "基準日": item.as_of_date or "N/A",
                "情境": item.scenario_label,
                "狀態": item.status,
                "已標記": f"{item.priced_position_count}/{item.total_position_count}",
                "基準市值": str(item.base_market_value) if item.base_market_value is not None else "N/A",
                "壓力後市值": (
                    str(item.stressed_market_value)
                    if item.stressed_market_value is not None
                    else "N/A"
                ),
                "變動": str(item.value_delta) if item.value_delta is not None else "N/A",
                "payload hash": item.payload_hash[:12],
            }
            for item in result.records
        ]
        if not rows:
            rows = [{"__record_id": "", "執行時間": "N/A", "基準日": "N/A", "情境": "N/A", "狀態": result.status}]
            columns = ["__record_id", "執行時間", "基準日", "情境", "狀態"]
        else:
            columns = [
                "__record_id",
                "執行時間",
                "基準日",
                "情境",
                "狀態",
                "已標記",
                "基準市值",
                "壓力後市值",
                "變動",
                "payload hash",
            ]
        history_model = PandasTableModel(pd.DataFrame(rows, columns=columns))
        history_model.setVisibleColumns([column for column in columns if column != "__record_id"])
        self.stress_history_table.setModel(history_model)
        self.stress_history_table.resizeColumnsToContents()
        clamp_table_column_widths(self.stress_history_table)
        self._constrain_stress_history_table_height()
        self.stress_history_table.selectionModel().currentRowChanged.connect(
            self._show_stress_history_record
        )
        history_model.layoutChanged.connect(self._sync_stress_history_selection)

    def _constrain_stress_history_table_height(self) -> None:
        """限制歷史表格首屏高度，較長紀錄仍由表格內部捲動查閱。"""
        model = self.stress_history_table.model()
        row_count = model.rowCount() if model is not None else 0
        visible_rows = min(max(row_count, 1), 7)
        header_height = self.stress_history_table.horizontalHeader().sizeHint().height()
        row_height = self.stress_history_table.verticalHeader().defaultSectionSize()
        horizontal_scroll_height = self.stress_history_table.horizontalScrollBar().sizeHint().height()
        logical_height = (
            header_height
            + row_height * visible_rows
            + horizontal_scroll_height
            + self.stress_history_table.frameWidth() * 2
        )
        self.stress_history_table.setMaximumHeight(logical_height)

    def _clear_stress_history_card(self) -> None:
        """清除已選快照，避免刷新或讀取失敗時保留舊值。"""
        self.stress_history_card_title.setText("選取一筆已保存紀錄")
        self.stress_history_card_meta.setText(
            "情境是靜態研究假設，不是預測；此歷史不代表投資有效性。"
        )
        self.stress_history_card_meta.setToolTip("")
        for value_label in self.stress_history_metric_values.values():
            value_label.setText("未提供")
        self._clear_stress_history_positions()

    def _clear_stress_history_positions(self) -> None:
        """清除逐列投影與選取列，避免跨紀錄或刷新殘留。"""
        self._stress_history_selected_record_id = None
        self._stress_history_projection = None
        self._stress_history_projection_rows_by_index = {}
        self.stress_history_positions_toggle.setChecked(False)
        self.stress_history_positions_summary.setText(
            "明選一筆已保存紀錄後，檢視其保存的逐列結果。"
        )
        self.stress_history_position_detail.setText(
            "選取一列可核對該列保存的報價來源指紋。"
        )
        self.stress_history_positions_table.setModel(
            PandasTableModel(
                pd.DataFrame(
                    columns=[
                        "__payload_row_index", "保存列序", "持倉 ID", "代號", "名稱",
                        "數量", "基準價", "衝擊 (bp)", "基準市值", "壓力後市值",
                        "變動", "狀態", "報價日", "來源 ID", "Freshness",
                    ]
                )
            )
        )
        self.stress_history_positions_table.model().setVisibleColumns(
            [
                "保存列序", "持倉 ID", "代號", "名稱", "數量", "基準價",
                "衝擊 (bp)", "基準市值", "壓力後市值", "變動", "狀態",
                "報價日", "來源 ID", "Freshness",
            ]
        )
        self.stress_history_positions_table.setVisible(False)
        self.stress_history_positions_table.setSortingEnabled(False)

    def _toggle_stress_history_positions(self, checked: bool) -> None:
        self.stress_history_positions_body.setVisible(checked)
        self.stress_history_positions_toggle.setArrowType(
            Qt.DownArrow if checked else Qt.RightArrow
        )

    def _sync_stress_history_selection(self) -> None:
        selection = self.stress_history_table.selectionModel()
        if selection is not None:
            self._show_stress_history_record(selection.currentIndex(), QModelIndex())

    def _sync_stress_history_position_selection(self) -> None:
        selection = self.stress_history_positions_table.selectionModel()
        if selection is not None:
            self._show_stress_history_position(selection.currentIndex(), QModelIndex())

    def _show_stress_history_record(self, current, _previous) -> None:
        """只顯示目前表格列精確對應的原始研究快照欄位。"""
        if not current.isValid() or current.model() is not self.stress_history_table.model():
            self._clear_stress_history_card()
            return
        dataframe = current.model().getDataFrame()
        if current.row() >= len(dataframe) or "__record_id" not in dataframe.columns:
            self._clear_stress_history_card()
            return
        record_id = str(dataframe.iloc[current.row()]["__record_id"])
        record = self._stress_history_records_by_id.get(record_id)
        if record is None:
            self._clear_stress_history_card()
            return
        if self._stress_history_selected_record_id != record_id:
            self.stress_history_positions_toggle.setChecked(False)
            self._stress_history_selected_record_id = record_id
        status_labels = {
            "ready": "可用",
            "partial": "部分完成",
            "not_computable": "不可計算",
        }
        status_text = f"{record.status}（{status_labels.get(record.status, record.status)}）"
        self.stress_history_card_title.setText(record.scenario_label)
        self.stress_history_card_meta.setText(
            f"執行時間：{record.run_at}｜基準日：{record.as_of_date or '未提供'}\n"
            f"已標記／總數：{record.priced_position_count}/{record.total_position_count}｜"
            f"狀態：{status_text}\n"
            "研究用途；靜態情境不是預測，亦不代表投資有效性。"
        )
        self.stress_history_card_meta.setToolTip(
            f"原始紀錄 ID：{record.record_id}\npayload hash：{record.payload_hash}"
        )
        for field_name, value_label in self.stress_history_metric_values.items():
            value = getattr(record, field_name)
            value_label.setText("未提供" if value is None else str(value))
        projection = record.project_position_rows()
        self._render_stress_history_positions(record, projection)

    def _render_stress_history_positions(self, record, projection) -> None:
        """只呈現選中紀錄自身的 payload projection，不回查目前持倉或行情。"""
        self._stress_history_projection = projection
        self._stress_history_projection_rows_by_index = {
            row.row_index: row for row in projection.rows
        }
        status = str(projection.status)
        if status == "not_recorded":
            summary = "此舊快照未提供可讀的逐列清單；報價欄位未知，未以其他資料補值。"
            rows = []
        elif status == "invalid":
            summary = "保存 payload 的逐列資料無法核對；未呈現推測列。"
            rows = []
        else:
            rows = list(projection.rows)
            if not rows:
                summary = (
                    "此筆 payload 明示逐列清單為空；這只代表保存內容為空，不推定為空持倉。"
                )
            else:
                summary = f"保存逐列 {len(rows)} 筆；重複代號依原列分開保留。"
        if projection.missing_price_codes:
            summary += "\n缺價代號（另列，未製造逐列結果）：" + "、".join(
                str(code) for code in projection.missing_price_codes
            )
        elif projection.missing_price_codes is None:
            summary += "\n缺價代號：未知（保存 payload 未提供此欄）。"
        elif projection.status == "available":
            summary += "\n缺價代號：保存 payload 明示無缺價代號。"
        if "stress_history_duplicate_position_identity" in projection.diagnostics:
            summary += "\n保存快照含重複持倉 ID；各列仍按原序分開顯示。"
        self.stress_history_positions_summary.setText(summary)
        self.stress_history_positions_summary.setToolTip(
            "\n".join((*projection.blockers, *projection.diagnostics))
        )

        table_rows = []
        for row in rows:
            table_rows.append(
                {
                    "__payload_row_index": row.row_index,
                    "保存列序": str(row.row_index + 1),
                    "持倉 ID": self._history_saved_text(row.position_id),
                    "代號": self._history_saved_text(row.stock_code),
                    "名稱": self._history_saved_text(row.stock_name),
                    "數量": self._history_saved_text(row.quantity),
                    "基準價": self._history_saved_text(row.mark_price),
                    "衝擊 (bp)": self._history_saved_text(row.shock_bp),
                    "基準市值": self._history_saved_text(row.base_value),
                    "壓力後市值": self._history_saved_text(row.stressed_value),
                    "變動": self._history_saved_text(row.value_delta),
                    "狀態": self._history_saved_text(row.status),
                    "報價日": self._history_saved_text(row.quote_data_date),
                    "來源 ID": self._history_saved_text(row.quote_source_id),
                    "Freshness": self._history_saved_text(row.quote_freshness_status),
                }
            )
        columns = [
            "__payload_row_index", "保存列序", "持倉 ID", "代號", "名稱", "數量", "基準價",
            "衝擊 (bp)", "基準市值", "壓力後市值", "變動", "狀態", "報價日",
            "來源 ID", "Freshness",
        ]
        model = PandasTableModel(pd.DataFrame(table_rows, columns=columns))
        model.setVisibleColumns([column for column in columns if column != "__payload_row_index"])
        self.stress_history_positions_table.setModel(model)
        self.stress_history_positions_table.setVisible(bool(rows))
        self.stress_history_positions_table.setSortingEnabled(False)
        self.stress_history_positions_table.resizeColumnsToContents()
        clamp_table_column_widths(self.stress_history_positions_table)
        self.stress_history_positions_table.selectionModel().currentRowChanged.connect(
            self._show_stress_history_position
        )
        model.layoutChanged.connect(self._sync_stress_history_position_selection)
        self.stress_history_position_detail.setText(
            f"紀錄 ID：{record.record_id}\npayload SHA-256：{record.payload_hash}\n"
            "選取一列可複製該列完整報價來源 SHA-256。"
        )

    @staticmethod
    def _history_saved_text(value) -> str:
        return "未知" if value is None else str(value)

    def _show_stress_history_position(self, current, _previous) -> None:
        if (
            not current.isValid()
            or current.model() is not self.stress_history_positions_table.model()
        ):
            if self._stress_history_projection is not None:
                self.stress_history_position_detail.setText(
                    "選取一列可複製該列完整報價來源 SHA-256。"
                )
            return
        dataframe = current.model().getDataFrame()
        if current.row() >= len(dataframe) or "__payload_row_index" not in dataframe.columns:
            return
        try:
            row_index = int(dataframe.iloc[current.row()]["__payload_row_index"])
        except (TypeError, ValueError):
            return
        row = self._stress_history_projection_rows_by_index.get(row_index)
        if row is None:
            return
        digest = self._history_saved_text(row.quote_source_snapshot_hash)
        self.stress_history_position_detail.setText(
            f"保存列序：{row_index + 1}｜代號：{self._history_saved_text(row.stock_code)}｜"
            f"名稱：{self._history_saved_text(row.stock_name)}\n"
            f"持倉 ID：{self._history_saved_text(row.position_id)}｜"
            f"Portfolio ID：{self._history_saved_text(row.portfolio_id)}\n"
            f"報價資料日：{self._history_saved_text(row.quote_data_date)}｜"
            f"來源 ID：{self._history_saved_text(row.quote_source_id)}｜"
            f"Freshness：{self._history_saved_text(row.quote_freshness_status)}\n"
            f"報價來源 SHA-256：{digest}"
        )

    def _save_stress_history(self) -> None:
        """二次確認後保存目前 Stress 結果；保存不會改變持倉或交易。"""
        result = getattr(self, "_stress_result", None)
        if result is None:
            QMessageBox.information(self, "尚無 Stress 結果", "請先執行情境，才可以保存研究快照。")
            return
        selected_scenario_id = self.stress_scenario_combo.currentData() or "fast_drop"
        if str(result.scenario.scenario_id) != str(selected_scenario_id):
            self._clear_stress_lab_result(
                summary="選定情境與結果不一致；請重新執行情境。",
                detail="舊結果已清除，未保存研究快照。",
            )
            QMessageBox.information(
                self,
                "Stress 結果已過期",
                "目前選定的情境與結果不同；請重新執行情境後再保存。",
            )
            return
        answer = QMessageBox.question(
            self,
            "確認保存 Stress 研究快照",
            "目前結果使用 PortfolioService 的交易／手動持倉 DTO（Main 預設 portfolio_id=default）；"
            "不讀 Paper snapshot、ledger 或 Health；Stress 放在 Paper 分區只是導覽位置。\n\n"
            "這會新增一筆 append-only 研究歷史。它不是正式績效、交易證據或交易指令；是否繼續？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        try:
            record = PortfolioStressHistoryRecord.from_payload(result.to_dict())
            PortfolioStressHistoryRepository(self.stress_history_db_path).append(record)
            self._load_stress_history()
            QMessageBox.information(
                self,
                "Stress 研究快照已保存",
                f"已保存 {record.record_id}\n資料庫：{self.stress_history_db_path}",
            )
        except Exception as exc:
            logger.error("Failed to save portfolio stress history: %s", exc)
            QMessageBox.warning(self, "Stress 研究快照未保存", str(exc))

    @staticmethod
    def _format_paper_fill_import_issues(preview: Any) -> str:
        payload = preview.to_dict()
        rows = payload.get("rows")
        rows = rows if isinstance(rows, list) else []
        grouped: dict[str, set[int]] = {}
        detail_lines: list[str] = []
        for raw_row in rows:
            if not isinstance(raw_row, Mapping) or raw_row.get("valid") is True:
                continue
            try:
                row_number = max(0, int(raw_row.get("row_number") or 0))
            except (TypeError, ValueError):
                row_number = 0
            errors = raw_row.get("errors")
            error_items = (
                [str(item).strip() for item in errors if str(item).strip()]
                if isinstance(errors, (list, tuple))
                else ["unknown_validation_error"]
            )
            for error in error_items:
                grouped.setdefault(error, set()).add(row_number)
            detail_lines.append(
                f"行號 {row_number}："
                + "；".join(
                    f"{_paper_fill_import_error_label(error)}（{error[:120]}）"
                    for error in error_items
                )
            )

        lines = [
            "Paper 成交 CSV 預覽結果",
            f"總列數：{payload.get('row_count', len(rows))}；"
            f"有效列：{payload.get('valid_row_count', 0)}；"
            f"無效列：{payload.get('invalid_row_count', len(detail_lines))}",
            f"來源 SHA-256：{payload.get('source_hash', '未提供')}",
            "匯入狀態：阻擋；本次沒有寫入 Paper Ledger。修正 CSV 後可重新預覽。",
            "",
            "依錯誤分類的影響列：",
        ]
        for error, row_numbers in grouped.items():
            rendered_rows = "、".join(str(number) for number in sorted(row_numbers))
            lines.append(
                f"- {_paper_fill_import_error_label(error)}：{len(row_numbers)} 列；"
                f"行號 {rendered_rows}（{error}）"
            )
        lines.extend(["", "逐列修正：", *detail_lines])
        warnings = payload.get("warnings")
        if isinstance(warnings, list) and warnings:
            lines.extend(["", "預覽提醒：", *(f"- {item}" for item in warnings)])
        return "\n".join(lines)

    def _show_paper_fill_import_issues(self, preview: Any) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Paper 成交 CSV 驗證明細")
        dialog.setMinimumSize(780, 560)
        layout = QVBoxLayout(dialog)
        text = QTextEdit(dialog)
        text.setReadOnly(True)
        text.setPlainText(self._format_paper_fill_import_issues(preview))
        layout.addWidget(text)
        close_buttons = QDialogButtonBox(QDialogButtonBox.Close, dialog)
        localize_button_box(close_buttons)
        close_buttons.rejected.connect(dialog.reject)
        close_buttons.accepted.connect(dialog.accept)
        layout.addWidget(close_buttons)
        dialog.exec()

    def _show_import_paper_fills_dialog(self) -> None:
        """預覽並在二次確認後匯入完整 Paper fill CSV；不修改正式 Portfolio。"""
        source_path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇 Paper 成交 CSV",
            "",
            "CSV files (*.csv);;All files (*)",
        )
        if not source_path:
            return
        try:
            preview = self.paper_trade_import_service.preview_csv(source_path)
        except Exception as exc:
            logger.error("Paper trade CSV preview failed: %s", exc)
            QMessageBox.warning(self, "Paper 成交匯入無法預覽", str(exc))
            return

        if not preview.ready_to_import:
            self._show_paper_fill_import_issues(preview)
            return

        try:
            fills = self.paper_trade_import_service.build_fills(preview)
            total_cost = sum((fill.total_cost for fill in fills), Decimal("0.00"))
        except Exception as exc:
            logger.error("Paper trade CSV validation failed: %s", exc)
            QMessageBox.warning(self, "Paper 成交匯入被阻擋", str(exc))
            return

        ledger_path = self.paper_readiness_service.cost_ledger_db_path
        summary = (
            f"來源：{Path(source_path).name}\n"
            f"SHA-256：{preview.source_hash}\n"
            f"可匯入：{len(fills)} 筆｜總成本：TWD {total_cost}\n"
            f"目標 Ledger：{ledger_path}\n\n"
            "按『是』後只會 append Paper Trade Ledger；不會修改手動 Portfolio、Paper snapshot 或下單。"
        )
        if QMessageBox.question(
            self,
            "確認匯入 Paper 成交",
            summary,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            imported = self.paper_trade_import_service.commit(
                preview,
                ledger_path,
                confirm=True,
            )
        except Exception as exc:
            logger.error("Paper trade CSV commit failed: %s", exc)
            QMessageBox.warning(self, "Paper 成交匯入失敗", str(exc))
            return
        self._refresh_paper_account()
        QMessageBox.information(
            self,
            "Paper 成交匯入完成",
            f"已匯入 {len(imported)} 筆 Paper fill；正式 Portfolio 未修改。",
        )

    def _export_paper_fills_template(self) -> None:
        """建立空白 Paper fills CSV 範本；不寫入任何 ledger 或正式資料。"""
        output_path, _ = QFileDialog.getSaveFileName(
            self,
            "匯出 Paper 成交 CSV 範本",
            "paper_fills_template.csv",
            "CSV files (*.csv);;All files (*)",
        )
        if not output_path:
            return
        try:
            path = self.paper_trade_import_service.write_template(output_path)
        except FileExistsError:
            QMessageBox.warning(
                self,
                "Paper 成交範本未覆寫",
                "目標檔案已存在；為避免覆蓋你已填寫的資料，請另存新檔。",
            )
            return
        except (OSError, ValueError) as exc:
            logger.error("Paper trade CSV template export failed: %s", exc)
            QMessageBox.warning(self, "Paper 成交範本匯出失敗", str(exc))
            return
        QMessageBox.information(
            self,
            "Paper 成交範本已建立",
            f"已建立空白欄位範本：\n{path}\n\n請填入真實成交後，再使用『匯入 Paper 成交 CSV』預覽與確認。",
        )

    def _show_import_trades_dialog(self) -> None:
        """預覽並在二次確認後匯入 Broker CSV；取消或失敗不寫入。"""
        source_path, _ = QFileDialog.getOpenFileName(
            self,
            "選擇交易 CSV",
            "",
            "CSV files (*.csv);;All files (*)",
        )
        if not source_path:
            return
        try:
            existing_ids = tuple(
                str(trade.trade_id) for trade in self.portfolio_service.list_trades()
            )
            preview = self.trade_import_service.preview_csv(
                source_path,
                existing_trade_ids=existing_ids,
            )
        except Exception as exc:
            logger.error("Trade CSV preview failed: %s", exc)
            QMessageBox.warning(self, "交易匯入無法預覽", str(exc))
            return

        error_text = "; ".join(
            f"第 {row.row_number} 列：{', '.join(row.errors)}"
            for row in preview.invalid_rows[:5]
        )
        if not preview.ready_to_import:
            detail = error_text or "沒有可匯入的交易列。"
            QMessageBox.warning(
                self,
                "交易匯入被阻擋",
                f"預覽 {len(preview.rows)} 列，沒有全部通過驗證。\n{detail}",
            )
            return

        summary = (
            f"來源：{Path(source_path).name}\n"
            f"SHA-256：{preview.source_hash}\n"
            f"可匯入：{len(preview.valid_rows)} 列\n\n"
            "按『是』後才會寫入既有 Portfolio 交易紀錄；"
            "這不是券商下單。"
        )
        if QMessageBox.question(
            self,
            "確認匯入交易",
            summary,
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        try:
            imported = self.trade_import_service.commit(
                preview,
                self.portfolio_service,
                confirm=True,
            )
        except Exception as exc:
            logger.error("Trade CSV commit failed: %s", exc)
            QMessageBox.warning(self, "交易匯入失敗", str(exc))
            return
        self.refresh_all()
        self.portfolioUpdated.emit()
        QMessageBox.information(
            self,
            "交易匯入完成",
            f"已匯入 {len(imported)} 筆交易；持倉已重新驗證。",
        )

    def _clear_floating_pnl_distribution(self, message: str) -> None:
        """讀取中或失敗時移除舊快照的損益家數。"""

        self.floating_pnl_distribution_status.setText(message)
        for label in self.floating_pnl_distribution_counts.values():
            label.setText("—")
        for bar in self.floating_pnl_distribution_bars.values():
            bar.setRange(0, 1)
            bar.setValue(0)
            bar.setAccessibleDescription("")
            bar.setVisible(False)

    def _render_floating_pnl_distribution(
        self, active_positions: Sequence[Any]
    ) -> None:
        """只統計同一 PortfolioDTO 中可核對的原始持倉損益狀態。"""

        counts = {"positive": 0, "negative": 0, "zero": 0, "unknown": 0}
        for position in active_positions:
            unrealized_pnl = self._current_position_pnl(
                getattr(position, "quote_freshness_status", None),
                getattr(position, "quote_data_date", None),
                getattr(position, "current_price", None),
                getattr(position, "unrealized_pnl", None),
            )
            if unrealized_pnl is None:
                counts["unknown"] += 1
            elif unrealized_pnl > 0:
                counts["positive"] += 1
            elif unrealized_pnl < 0:
                counts["negative"] += 1
            else:
                counts["zero"] += 1

        denominator = len(active_positions)
        self.floating_pnl_distribution_counts["positive"].setText(
            str(counts["positive"])
        )
        self.floating_pnl_distribution_counts["negative"].setText(
            str(counts["negative"])
        )
        self.floating_pnl_distribution_counts["zero"].setText(str(counts["zero"]))
        self.floating_pnl_distribution_counts["unknown"].setText(
            str(counts["unknown"])
        )
        if denominator == 0:
            self.floating_pnl_distribution_status.setText(
                "成功快照｜活躍持倉 0 檔，無比例可繪；等權家數、毛額未扣費稅，"
                "非資金權重／投資報酬／風險。"
            )
            for bar in self.floating_pnl_distribution_bars.values():
                bar.setRange(0, 1)
                bar.setValue(0)
                bar.setAccessibleDescription("沒有活躍持倉，無比例可繪。")
                bar.setVisible(False)
            return

        self.floating_pnl_distribution_status.setText(
            f"同一持倉快照｜活躍持倉 {denominator} 檔；各檔等權計數，"
            "毛額未扣費稅，不代表資金權重／投資報酬／風險。"
        )
        for state, count in counts.items():
            bar = self.floating_pnl_distribution_bars[state]
            bar.setRange(0, denominator)
            bar.setValue(count)
            bar.setAccessibleDescription(
                f"{count}／{denominator} 檔活躍持倉；僅表示家數比例。"
            )
            bar.setVisible(True)

    def _load_portfolio_summary(self, portfolio: PortfolioDTO | None = None):
        """讀取持倉摘要，並更新頂部卡片"""
        try:
            if portfolio is None:
                portfolio = self.portfolio_service.get_portfolio()
                if not isinstance(portfolio, PortfolioDTO):
                    raise TypeError("PortfolioService.get_portfolio must return PortfolioDTO")
            elif hasattr(self, "_load_portfolio_summary") and not getattr(self, "_in_portfolio_summary_sync", False):
                self._in_portfolio_summary_sync = True
                try:
                    self._load_portfolio_summary(portfolio)
                finally:
                    self._in_portfolio_summary_sync = False
            active_count = portfolio.active_positions
            total_invested = portfolio.total_invested_amount
            realized_pnl = portfolio.total_realized_pnl
            active_positions = [
                position
                for position in getattr(portfolio, "positions", [])
                if position.is_holding
            ]
            self._render_floating_pnl_distribution(active_positions)

            # 現金帳與資產負債尚未進入 Phase 4.1 MVP，不能把投入金額加上已實現損益冒充 NAV。
            # 這裡只顯示有可用最新價格的持倉市值；缺價格時明確保留 N/A。
            marked_value = Decimal("0")
            priced_count = 0
            unpriced_codes: list[str] = []
            price_dates: set[str] = set()
            undated_count = 0
            for position in active_positions:
                raw_price = getattr(position, "current_price", None)
                try:
                    quantity = Decimal(str(position.quantity))
                    price = Decimal(str(raw_price)) if raw_price is not None else Decimal("NaN")
                except Exception:
                    price = Decimal("NaN")
                    quantity = Decimal("0")
                if not price.is_finite() or price <= 0 or not quantity.is_finite() or quantity < 0:
                    unpriced_codes.append(str(position.stock_code))
                    continue
                marked_value += quantity * price
                priced_count += 1
                price_date = self._valuation_date_for_position(position)
                if price_date:
                    price_dates.add(price_date)
                else:
                    undated_count += 1

            if unpriced_codes and self._v2_workspace_mounted:
                self.card_net_val.update_value(f"未知（{len(unpriced_codes)} 檔缺少報價）")
                self.card_net_val.set_tone(MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning)
            elif priced_count and (undated_count or len(price_dates) != 1):
                self.card_net_val.update_value("未知（估值日期缺件或不一致）")
                self.card_net_val.set_tone(MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning)
            elif priced_count and not unpriced_codes:
                marked_value = marked_value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                self.card_net_val.update_value(f"TWD {marked_value:,.2f}")
                self.card_net_val.set_tone(MIDNIGHT_ANALYST.accent, MIDNIGHT_ANALYST.text_primary)
            elif priced_count:
                self.card_net_val.update_value(f"未知（{len(unpriced_codes)} 檔缺少報價）")
                self.card_net_val.set_tone(MIDNIGHT_ANALYST.status_warning, MIDNIGHT_ANALYST.status_warning)
            elif not active_positions:
                self.card_net_val.update_value("—（尚無持倉）")
                self.card_net_val.set_tone(MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
            else:
                self.card_net_val.update_value("—（缺最新價格）")
                self.card_net_val.set_tone(MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_muted)
            self.card_invested.update_value(f"TWD {total_invested:,.2f}")

            # P&L 色彩區分
            pnl_text = f"TWD {realized_pnl:+,.2f}"
            self.card_pnl.update_value(pnl_text)
            if realized_pnl > 0:
                self.card_pnl.set_tone(MIDNIGHT_ANALYST.market_up, MIDNIGHT_ANALYST.market_up)
            elif realized_pnl < 0:
                self.card_pnl.set_tone(MIDNIGHT_ANALYST.market_down, MIDNIGHT_ANALYST.market_down)
            else:
                self.card_pnl.set_tone(MIDNIGHT_ANALYST.border, MIDNIGHT_ANALYST.text_primary)

            self.card_positions.update_value(f"{active_count} 檔")
            top_symbols = "、".join(
                f"{position.stock_code} {position.stock_name}" for position in active_positions[:5]
            )
            suffix = f"｜{top_symbols}" if top_symbols else ""
            if len(active_positions) > 5:
                suffix += f" 等 {len(active_positions)} 檔"
            pricing_summary = ""
            if active_positions:
                pricing_summary = f"｜已標記市值 {priced_count}/{len(active_positions)} 檔"
                if unpriced_codes:
                    pricing_summary += f"｜缺最新價：{', '.join(unpriced_codes[:3])}"
                if len(unpriced_codes) > 3:
                    pricing_summary += f" 等 {len(unpriced_codes)} 檔"
                if price_dates:
                    pricing_summary += f"｜價格截至 {', '.join(sorted(price_dates))}"
            self.active_positions_summary_label.setText(
                f"活躍持倉：{active_count} 檔{suffix}{pricing_summary}"
            )
        except Exception as e:
            self._clear_floating_pnl_distribution(
                "持倉摘要讀取失敗；損益家數未知。"
            )
            logger.error("Failed to load portfolio summary: %s", e)

    def _load_positions_table(self, portfolio: PortfolioDTO | None = None):
        """加載衍生持倉列表，並執行非同步推薦引擎 Monitor 檢查"""
        try:
            if portfolio is None:
                portfolio = self.portfolio_service.get_portfolio()
                if not isinstance(portfolio, PortfolioDTO):
                    raise TypeError("PortfolioService.get_portfolio must return PortfolioDTO")
            positions = list(portfolio.positions)
            self._position_current_snapshots = {}
            self._position_presentations = {}

            if not positions:
                df = pd.DataFrame(columns=[
                    "證券代號", "證券名稱", "持有股數", "平均成本", "目前價格",
                    "行情資料日", "行情日期狀態",
                    "投入金額（毛額，未扣費稅）", "未實現損益（毛額，未扣費稅）",
                    "未實現損益%（毛額）", "已實現損益（毛額，未扣費稅）",
                    "來源脈絡", "進場分數", "目前分數", "狀態監控", "監控原因",
                    "動作適合度", "Advice 動作（研究）", "Position Health", "Health 來源",
                    "權重差距(bp)", "失效條件", "_position_id",
                    "_unrealized_pnl_pct_direction",
                ])
            else:
                data = []
                for p in positions:
                    snapshot = self._current_snapshot_for_position(p.stock_code, p)
                    position_id = str(getattr(p, "position_id", "") or "").strip()
                    if position_id:
                        self._position_current_snapshots[position_id] = (
                            str(getattr(p, "stock_code", "") or "").strip(),
                            snapshot,
                        )
                    monitor_result = self.condition_monitor.evaluate(p, snapshot)
                    monitor_reason = "；".join(monitor_result.reasons)
                    presentation = self.presentation_service.from_position(
                        p,
                        condition_result=monitor_result,
                    )
                    if position_id:
                        self._position_presentations[position_id] = presentation
                    health = self._health_for_position(p)
                    health_action = (
                        health.display_action
                        if health is not None
                        else position_health_action_label("WATCH")
                    )
                    health_source = (
                        health.source_status
                        if health is not None
                        else "未精確對應"
                    )
                    invalidation_text = "；".join(presentation.invalidation_conditions) or "未提供"
                    presentation_text = format_decision_presentation(presentation)

                    pnl_pct_str = "-"
                    if p.unrealized_pnl_pct is not None:
                        pnl_pct_str = f"{p.unrealized_pnl_pct * 100:+.2f}%"

                    # 這兩欄描述上方同一個 PositionDTO.current_price；不可把
                    # ConditionMonitor 的另讀 snapshot 日期貼到持倉標記價格上。
                    quote_data_date_text = self._position_quote_date_text(
                        getattr(p, "quote_data_date", None), self._to_finite_decimal(p.current_price)
                    )
                    raw_quote_status = getattr(p, "quote_freshness_status", None)
                    quote_status_text = self._position_quote_status_text(raw_quote_status, quote_data_date_text)

                    data.append({
                        "證券代號": p.stock_code,
                        "證券名稱": p.stock_name,
                        "持有股數": p.quantity,
                        "平均成本": p.average_cost,
                        "目前價格": p.current_price if p.current_price is not None else "-",
                        "行情資料日": quote_data_date_text,
                        "行情日期狀態": quote_status_text,
                        "_quote_freshness_status": raw_quote_status,
                        "投入金額（毛額，未扣費稅）": p.invested_amount,
                        "未實現損益（毛額，未扣費稅）": (
                            p.unrealized_pnl if p.unrealized_pnl is not None else "-"
                        ),
                        "未實現損益%（毛額）": pnl_pct_str,
                        "_unrealized_pnl_pct_direction": p.unrealized_pnl_pct,
                        "已實現損益（毛額，未扣費稅）": p.realized_pnl,
                        "來源脈絡": monitor_result.source_label,
                        "進場分數": monitor_result.entry_total_score,
                        "目前分數": monitor_result.current_total_score,
                        "狀態監控": monitor_result.label,
                        "監控原因": monitor_reason,
                        # Position Health 是本表的持倉 action authority；沒有
                        # exact receipt row 時維持 WATCH/unknown。舊 Advice
                        # 只作明確分離的研究欄位，避免悄悄填回 HOLD。
                        "動作適合度": (
                            health.display_action
                            if health is not None
                            else position_health_action_label("WATCH")
                        ),
                        "Advice 動作（研究）": decision_action_label(
                            presentation.action_suitability
                        ),
                        "Position Health": health_action,
                        "Health 來源": health_source,
                        "權重差距(bp)": presentation.weight_gap_bp if presentation.weight_gap_bp is not None else "未知",
                        "失效條件": invalidation_text,
                        # 只供返回來源時把可排序的 table row 對回同一個
                        # PositionDTO；不讓 UI 以 stock code 猜 identity。
                        "_position_id": str(p.position_id),
                        "_tooltip": presentation_text,
                    })
                df = pd.DataFrame(data)

            self.positions_model = PandasTableModel(
                df,
                market_direction_columns={
                    "未實現損益（毛額，未扣費稅）",
                    "已實現損益（毛額，未扣費稅）",
                },
                market_direction_value_columns={
                    "未實現損益%（毛額）": "_unrealized_pnl_pct_direction",
                },
            )
            # 隱藏內部輔助欄位；_position_id 讓排序後的 table row 仍能
            # 精確回到同一 PositionDTO，_tooltip 則只供畫面提示。
            internal_columns = {
                "_position_id",
                "_tooltip",
                "_unrealized_pnl_pct_direction",
                "_quote_freshness_status",
            }
            if internal_columns.intersection(df.columns):
                self.positions_model.setVisibleColumns(
                    [col for col in df.columns if col not in internal_columns]
                )

            self.positions_table.setModel(self.positions_model)
            delegate = getattr(self, "_portfolio_num_delegate", None)
            if delegate is not None and hasattr(self.positions_model, "getVisibleColumns"):
                vis_cols = self.positions_model.getVisibleColumns()
                for c_idx, c_name in enumerate(vis_cols):
                    if c_name in {
                        "持有股數", "平均成本", "目前價格",
                        "投入金額（毛額，未扣費稅）", "未實現損益（毛額，未扣費稅）",
                        "已實現損益（毛額，未扣費稅）", "進場分數", "目前分數",
                    }:
                        self.positions_table.setItemDelegateForColumn(c_idx, delegate)
            # 排序會重排 model，但 QTableView 隱藏狀態按列號保存，必須依新順序重篩。
            self.positions_model.layoutChanged.connect(self._apply_positions_filter)
            sel_model = self.positions_table.selectionModel()
            if sel_model is not None:
                sel_model.selectionChanged.connect(
                    lambda *_args: self._sync_selected_stock_inspector()
                )
            self.positions_table.resizeColumnsToContents()
            clamp_table_column_widths(self.positions_table)
            self._configure_holding_columns()
            for col_name, min_w in (
                ("投入金額（毛額，未扣費稅）", 150),
                ("未實現損益（毛額，未扣費稅）", 150),
                ("已實現損益（毛額，未扣費稅）", 140),
            ):
                if col_name in self.positions_model._visible_columns:
                    c_idx = self.positions_model._visible_columns.index(col_name)
                    if self.positions_table.columnWidth(c_idx) < min_w:
                        self.positions_table.setColumnWidth(c_idx, min_w)
            if "行情日期狀態" in self.positions_model._visible_columns:
                quote_status_col = self.positions_model._visible_columns.index("行情日期狀態")
                if self.positions_table.columnWidth(quote_status_col) < 220:
                    self.positions_table.setColumnWidth(quote_status_col, 220)
            for p in positions:
                pid = str(getattr(p, "position_id", "") or "").strip()
                code = str(getattr(p, "stock_code", "") or "").strip()
                raw_qd = getattr(p, "quote_data_date", None)
                q_date = date.fromisoformat(str(raw_qd)) if isinstance(raw_qd, str) and raw_qd.strip() else (raw_qd if isinstance(raw_qd, date) else None)
                q_price = getattr(p, "current_price", None)
                existing = self._position_current_snapshots.get(pid) if pid else None
                if pid and code and q_date is not None and q_price is not None and (existing is None or existing[1].quote_data_date is None):
                    self._position_current_snapshots[pid] = (
                        code,
                        PortfolioCurrentSnapshot(
                            current_regime=None,
                            current_total_score=None,
                            current_price=q_price,
                            quote_data_date=q_date,
                            quote_freshness_status=str(getattr(p, "quote_freshness_status", "") or "current"),
                        ),
                    )
            if hasattr(self, "_load_portfolio_summary") and not getattr(self, "_in_portfolio_summary_sync", False):
                self._in_portfolio_summary_sync = True
                try:
                    self._load_portfolio_summary(portfolio)
                finally:
                    self._in_portfolio_summary_sync = False
            # 空帳仍保留零列模型與上方明確空狀態摘要；隱藏空表並顯示 EmptyStateCard。
            self.positions_table.setVisible(bool(positions))
            if hasattr(self, "portfolio_visual_strip"):
                self.portfolio_visual_strip.update_positions(positions)
            if hasattr(self, "positions_empty_card"):
                self.positions_empty_card.setVisible(not bool(positions))
            # 少量持倉時表格不占用大片空白，讓下方操作與證據更容易到達。
            # 保留表頭、兩列及水平捲軸；多筆持倉恢復原本可伸展的表格。
            if len(positions) <= (5 if self._v2_workspace_mounted else 2):
                visible_rows = max(2, len(positions))
                compact_height = (
                    self.positions_table.horizontalHeader().sizeHint().height()
                    + self.positions_table.verticalHeader().defaultSectionSize() * visible_rows
                    + self.positions_table.horizontalScrollBar().sizeHint().height()
                    + self.positions_table.frameWidth() * 2
                    + 8
                )
                # 兩列下限由共用表格樣式維護；少量列明確使用內容高度。
                self.positions_table.setFixedHeight(max(120, compact_height))
            else:
                self.positions_table.setMinimumHeight(0)
                self.positions_table.setMaximumHeight(16777215)
                ensure_visible_rows(self.positions_table, 2)
            self._apply_positions_filter()
            self._render_selected_position_presentation()

            # 設定 Tooltip 提示以符合條件監控體驗
            # 這裡我們可以設置雙擊或滑鼠懸停 tooltip

        except Exception as e:
            logger.error("Failed to load positions table: %s", e)
            import traceback
            traceback.print_exc()

    def _current_snapshot_for_position(
        self,
        stock_code: str,
        position: Any | None = None,
    ) -> Optional[PortfolioCurrentSnapshot]:
        """只讀取價格與持倉來源摘要；缺 current score 時由 monitor 保守標示待更新。"""
        observation_reader = getattr(
            self.portfolio_service, "get_current_price_observation", None
        )
        try:
            observation = observation_reader(stock_code) if callable(observation_reader) else None
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not read dated quote for %s: %s", stock_code, exc)
            observation = None
        raw_price = getattr(observation, "price", None)
        current_price = (
            raw_price
            if isinstance(raw_price, (Decimal, int, float, str)) and not isinstance(raw_price, bool)
            else None
        )
        raw_quote_date = getattr(observation, "data_date", None)
        quote_data_date = (
            raw_quote_date
            if isinstance(raw_quote_date, date) and not isinstance(raw_quote_date, datetime)
            else None
        )
        raw_expected_date = getattr(observation, "expected_date", None)
        quote_expected_date = (
            raw_expected_date
            if isinstance(raw_expected_date, date) and not isinstance(raw_expected_date, datetime)
            else None
        )
        raw_source_id = getattr(observation, "source_id", "")
        raw_source_hash = getattr(observation, "source_snapshot_hash", "")
        raw_freshness = getattr(observation, "freshness_status", "unverified")
        source_summary = getattr(position, "source_summary", {}) if position is not None else {}
        if not isinstance(source_summary, dict):
            source_summary = {}
        current_regime = str(source_summary.get("current_regime") or "")
        current_total_score = source_summary.get("current_total_score")
        return PortfolioCurrentSnapshot(
            current_regime=current_regime,
            current_total_score=current_total_score,
            current_price=current_price,
            quote_data_date=quote_data_date,
            quote_source_id=raw_source_id if isinstance(raw_source_id, str) else "",
            quote_source_snapshot_hash=(raw_source_hash if isinstance(raw_source_hash, str) else ""),
            quote_freshness_status=(
                raw_freshness if isinstance(raw_freshness, str) else "unverified"
            ),
            quote_expected_date=quote_expected_date,
        )

    def _cached_current_snapshot_for_position(
        self,
        position: object | None,
        stock_code: str,
    ) -> PortfolioCurrentSnapshot | None:
        """Return only the quote snapshot rendered for this exact position row."""
        position_id = str(getattr(position, "position_id", "") or "").strip()
        code = str(stock_code or "").strip()
        if not position_id or not code:
            return None
        cached = self._position_current_snapshots.get(position_id)
        if cached is None or cached[0] != code:
            return None
        snapshot = cached[1]
        return snapshot if isinstance(snapshot, PortfolioCurrentSnapshot) else None

    def _cached_position_quote_date(
        self,
        position: object | None,
        stock_code: str,
    ) -> str:
        snapshot = self._cached_current_snapshot_for_position(position, stock_code)
        quote_date = snapshot.quote_data_date if snapshot is not None else None
        if not isinstance(quote_date, date) or isinstance(quote_date, datetime):
            return ""
        try:
            today = taiwan_market_today()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Could not validate quote date for %s: %s", stock_code, exc)
            return ""
        if not isinstance(today, date) or isinstance(today, datetime) or quote_date > today:
            return ""
        return quote_date.isoformat()

    def _presentation_for_position(
        self,
        position: object | None,
        stock_code: str = "",
    ) -> Any | None:
        """依 position identity 取得呈現；同股多列時不退回股票代號猜測。"""

        if position is not None:
            position_id = str(getattr(position, "position_id", "") or "").strip()
            if position_id:
                presentation = self._position_presentations.get(position_id)
                if presentation is not None:
                    return presentation

        code = str(stock_code or "").strip()
        portfolio = self._last_portfolio_dto
        if not code or portfolio is None:
            return None
        candidates = [
            candidate
            for candidate in portfolio.positions
            if str(getattr(candidate, "stock_code", "") or "").strip() == code
        ]
        if len(candidates) != 1:
            return None
        position_id = str(getattr(candidates[0], "position_id", "") or "").strip()
        return self._position_presentations.get(position_id) if position_id else None

    def _render_selected_position_focus(self, position: object | None) -> None:
        """以選中原件摘要部位欄位；不從缺值推導或計算交易結論。"""

        if position is None:
            portfolio = self._last_portfolio_dto
            positions = tuple(getattr(portfolio, "positions", ()) or ())
            if positions:
                text = "尚未選取持倉列；表格中的部位資料尚未綁定到單一 position identity。"
            else:
                text = "目前沒有可摘要的持倉列；成本、現價、損益與 Health／Exit 均未知。"
            self.position_focus_label.setText(text)
            self.position_focus_label.setToolTip("")
            self.position_focus_label.setAccessibleDescription("")
            return

        def value_text(value: object) -> str:
            if value is None:
                return "未知"
            if isinstance(value, bool):
                return "未知"
            try:
                number = Decimal(str(value))
            except Exception:
                return "未知"
            if not number.is_finite():
                return "未知"
            return format(number, ",f")

        original_amounts: list[str] = []

        def money_text(label: str, value: object) -> str:
            if value is None or isinstance(value, bool):
                original_amounts.append(f"{label}：未知")
                return "未知"
            try:
                number = Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError):
                original_amounts.append(f"{label}：未知")
                return "未知"
            if not number.is_finite():
                original_amounts.append(f"{label}：未知")
                return "未知"

            exact_value = format(number, "f")
            original_amounts.append(f"{label}：{exact_value}")
            if number.is_zero():
                rounded = Decimal("0.00")
            else:
                parts = number.as_tuple()
                required_precision = max(
                    28,
                    len(parts.digits) + 2,
                    number.adjusted() + 3,
                )
                try:
                    with localcontext() as context:
                        context.prec = required_precision
                        rounded = number.quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP
                        )
                except (InvalidOperation, OverflowError):
                    # 極端精度也保留原有限值，不把格式化失敗冒充成零。
                    return f"TWD {format(number, ',f')}"

            # 細於一分的非零值不可在摘要中被四捨五入成 0.00。
            if not number.is_zero() and rounded.is_zero():
                return f"TWD {format(number, ',f')}"
            rendered = f"{rounded:,.2f}"
            if rounded != number:
                return f"約 TWD {rendered}"
            return f"TWD {rendered}"

        code = str(getattr(position, "stock_code", "") or "未知")
        name = str(getattr(position, "stock_name", "") or "名稱未提供")
        quantity = value_text(getattr(position, "quantity", None))
        average_cost = money_text(
            "平均成本（TWD）", getattr(position, "average_cost", None)
        )
        current_price = money_text(
            "目前價格（TWD）", getattr(position, "current_price", None)
        )
        unrealized_pnl = money_text(
            "未實現損益（毛額，TWD）", getattr(position, "unrealized_pnl", None)
        )
        quote_date = self._cached_position_quote_date(position, code) or "未知"
        source_type = str(getattr(position, "source_type", "") or "未提供")
        source_id = str(getattr(position, "source_id", "") or "未提供")
        health = self._health_for_position(position)
        health_text = (
            f"Paper Health：{health.display_action}（{health.decision_date}；"
            f"來源狀態 {health.source_status}，唯讀）"
            if health is not None
            else "Paper Health：觀察／未知（沒有與此 position_id 精確對應的列）"
        )
        self.position_focus_label.setText(
            f"{code} {name}｜持有 {quantity} 股｜平均成本 {average_cost}｜"
            f"目前價格 {current_price}｜未實現損益（毛額）{unrealized_pnl}\n"
            f"報價資料日：{quote_date}｜持倉來源：{source_type} / {source_id}\n"
            f"{health_text}；這是來源狀態摘要，不構成交易動作。"
        )
        exact_amount_text = (
            "完整原始金額（TWD；可核對摘要顯示值）：\n"
            + "\n".join(original_amounts)
        )
        self.position_focus_label.setToolTip(exact_amount_text)
        self.position_focus_label.setAccessibleDescription(exact_amount_text)

    def _render_selected_position_presentation(self) -> None:
        """把共用 Advice 與 exact Position Health projection 顯示在明細區。"""

        code = str(self.selected_stock_code or "").strip()
        selected_position = self._selected_position_for_current_row()
        self._render_selected_position_focus(selected_position)
        self._sync_selected_stock_inspector()
        presentation = self._presentation_for_position(selected_position, code)
        health = self._health_for_position(selected_position)
        health_text = (
            "Paper Position Health（共用唯讀 projection）\n"
            + format_position_health_presentation(health)
            if health is not None
            else (
                "Paper Position Health：觀察／未知。"
                "目前 receipt 沒有與此 position_id 精確對應的列；"
                "不以 stock code 猜測 identity，也不把缺資料當成 HOLD。"
            )
        )
        if presentation is None:
            self.position_presentation_label.setText(
                "研究路徑：" + format_research_workflow_path() +
                "\n選取持倉列後顯示共用 Health／Exit 與權重來源；缺值維持未知。\n\n"
                + health_text
            )
            return
        self.position_presentation_label.setText(
            f"研究路徑：{format_research_workflow_path()}\n"
            "共用呈現契約（唯讀）\n" + format_decision_presentation(presentation)
            + "\n\n"
            + health_text
        )

    def _load_trades_history(self):
        """讀取交易明細；正式 MainWindow 模式在背景讀取及建立資料投影。"""

        if self._closing:
            return
        stock_code = self._trade_history_stock_code()
        if self.async_refresh:
            self._start_trade_history_worker(stock_code)
            return

        try:
            frame = _load_trade_history_frame(self.portfolio_service, stock_code)
        except Exception as e:
            logger.error("Failed to load trades history: %s", e)
            self.trades_table.setEnabled(True)
            self.trade_filter_status_label.setText(
                f"交易歷史載入失敗｜{self._trade_history_scope_label(stock_code)}｜{_first_error_line(str(e))}"
            )
            self._sync_selected_trade_action()
            return
        self._apply_trade_history_frame(frame, stock_code)

    @staticmethod
    def _trade_history_scope_label(stock_code: str) -> str:
        return f"目前只顯示：{stock_code}" if stock_code else "顯示全部交易歷史"

    def _trade_history_stock_code(self) -> str:
        if self._trade_history_filter_override is not None:
            return self._trade_history_filter_override
        return self.selected_stock_code

    def _apply_trade_history_filter(self) -> None:
        stock_code = self.trade_filter_input.text().strip().upper()
        if stock_code and not re.fullmatch(r"[0-9A-Z]+", stock_code):
            self.trade_filter_status_label.setText("請輸入完整股票代號。")
            return
        self._trade_history_filter_override = stock_code
        self._load_trades_history()

    @staticmethod
    def _empty_trade_history_frame() -> pd.DataFrame:
        return pd.DataFrame(columns=_TRADE_HISTORY_COLUMNS)

    def _set_empty_trade_history_model(self) -> None:
        self.trades_model = PandasTableModel(self._empty_trade_history_frame())
        self.trades_model.setVisibleColumns(
            [column for column in _TRADE_HISTORY_COLUMNS if column != "_trade_id"]
        )
        self.trades_table.setModel(self.trades_model)
        self._sync_selected_trade_action()

    def _start_trade_history_worker(self, stock_code: str) -> None:
        if self._closing:
            return
        self._trade_history_generation += 1
        generation = self._trade_history_generation
        previous_worker = self._trade_history_worker
        self._trade_history_worker = None
        if previous_worker is not None:
            if previous_worker not in self._retired_trade_history_workers:
                self._retired_trade_history_workers.append(previous_worker)
            try:
                previous_worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                self._retired_trade_history_workers.remove(previous_worker)

        preserve_previous = (
            self.trades_model is not None
            and self._trade_history_applied_filter == stock_code
        )
        if not preserve_previous:
            self._trade_history_applied_filter = None
            self._set_empty_trade_history_model()

        previous_count = self.trades_model.rowCount() if preserve_previous else 0
        scope = self._trade_history_scope_label(stock_code)
        if previous_count:
            self.trade_filter_status_label.setText(
                f"交易歷史更新中；暫留前次 {previous_count} 筆｜{scope}"
            )
        else:
            self.trade_filter_status_label.setText(f"交易歷史載入中｜{scope}")
        self.clear_trade_filter_button.setEnabled(bool(stock_code))
        self.trades_table.setEnabled(False)
        self.delete_selected_trade_button.setEnabled(False)

        worker = TaskWorker(
            _load_trade_history_frame,
            self.portfolio_service,
            stock_code,
        )
        self._trade_history_worker = worker
        self._trade_history_worker_context[worker] = (generation, stock_code)
        worker.finished.connect(self._on_trade_history_worker_finished)
        worker.error.connect(self._on_trade_history_worker_error)
        worker.cancelled.connect(self._on_trade_history_worker_cancelled)
        worker.native_thread_finished.connect(self._on_trade_history_worker_native_finished)
        try:
            worker.start()
        except Exception as exc:  # noqa: BLE001 - thread startup is a UI boundary
            self._handle_trade_history_error(
                generation,
                stock_code,
                worker,
                f"{type(exc).__name__}: {exc}",
            )
            self._release_trade_history_worker(worker)

    def _trade_history_request_is_current(
        self,
        generation: int,
        stock_code: str,
        worker: TaskWorker,
    ) -> bool:
        return (
            not self._closing
            and generation == self._trade_history_generation
            and stock_code == self._trade_history_stock_code()
            and worker is self._trade_history_worker
        )

    def _trade_history_worker_signal_context(
        self,
    ) -> tuple[TaskWorker, int, str] | None:
        worker = self.sender()
        if not isinstance(worker, TaskWorker):
            return None
        context = self._trade_history_worker_context.get(worker)
        if context is None:
            return None
        generation, stock_code = context
        return worker, generation, stock_code

    def _on_trade_history_worker_finished(self, frame: object) -> None:
        context = self._trade_history_worker_signal_context()
        if context is None:
            return
        worker, generation, stock_code = context
        if not self._trade_history_request_is_current(generation, stock_code, worker):
            return
        if not isinstance(frame, pd.DataFrame):
            self._handle_trade_history_error(
                generation,
                stock_code,
                worker,
                "交易歷史 worker 未回傳 DataFrame",
            )
            return
        try:
            self._apply_trade_history_frame(frame, stock_code)
        except Exception as exc:  # noqa: BLE001 - rendering remains a UI boundary
            self._handle_trade_history_error(
                generation,
                stock_code,
                worker,
                f"{type(exc).__name__}: {exc}",
            )

    def _on_trade_history_worker_error(self, message: str) -> None:
        context = self._trade_history_worker_signal_context()
        if context is None:
            return
        worker, generation, stock_code = context
        self._handle_trade_history_error(generation, stock_code, worker, message)

    def _on_trade_history_worker_cancelled(self) -> None:
        context = self._trade_history_worker_signal_context()
        if context is None:
            return
        worker, generation, stock_code = context
        if not self._trade_history_request_is_current(generation, stock_code, worker):
            return
        self.trades_table.setEnabled(True)
        self.trade_filter_status_label.setText(
            f"交易歷史讀取已取消｜{self._trade_history_scope_label(stock_code)}"
        )
        self._sync_selected_trade_action()

    def _handle_trade_history_error(
        self,
        generation: int,
        stock_code: str,
        worker: TaskWorker,
        message: str,
    ) -> None:
        if not self._trade_history_request_is_current(generation, stock_code, worker):
            return
        error_line = _first_error_line(message)
        logger.error("Failed to load trades history: %s", error_line)
        self.trades_table.setEnabled(True)
        previous_count = (
            self.trades_model.rowCount()
            if self._trade_history_applied_filter == stock_code and self.trades_model is not None
            else 0
        )
        if previous_count:
            self.trade_filter_status_label.setText(
                f"交易歷史更新失敗；暫留前次 {previous_count} 筆｜"
                f"{self._trade_history_scope_label(stock_code)}｜{error_line}"
            )
        else:
            self.trade_filter_status_label.setText(
                f"交易歷史載入失敗；尚無結果｜"
                f"{self._trade_history_scope_label(stock_code)}｜{error_line}"
            )
        self.clear_trade_filter_button.setEnabled(bool(stock_code))
        self._sync_selected_trade_action()

    def _apply_trade_history_frame(self, frame: pd.DataFrame, stock_code: str) -> None:
        self.selected_trade_id = ""
        self.trades_model = PandasTableModel(frame)
        self.trades_model.setVisibleColumns(
            [column for column in frame.columns if column != "_trade_id"]
        )
        self.trades_table.setModel(self.trades_model)
        self.trades_table.resizeColumnsToContents()
        clamp_table_column_widths(self.trades_table)
        self.trades_table.setEnabled(True)
        selection_model = self.trades_table.selectionModel()
        if selection_model is not None:
            selection_model.selectionChanged.connect(self._sync_selected_trade_action)
        self._trade_history_applied_filter = stock_code
        count = len(frame)
        self.trade_filter_status_label.setText(
            f"{self._trade_history_scope_label(stock_code)}｜{count} 筆"
        )
        self.clear_trade_filter_button.setEnabled(bool(stock_code))
        self._sync_selected_trade_action()

    def _release_trade_history_worker(self, worker: TaskWorker) -> None:
        if self._trade_history_worker is worker:
            self._trade_history_worker = None
        self._trade_history_worker_context.pop(worker, None)
        if worker in self._retired_trade_history_workers:
            self._retired_trade_history_workers.remove(worker)
        worker.deleteLater()

    def _on_trade_history_worker_native_finished(self) -> None:
        context = self._trade_history_worker_signal_context()
        if context is not None:
            worker, _, _ = context
            self._release_trade_history_worker(worker)

    def _cancel_trade_history_requests(self) -> None:
        self._trade_history_generation += 1
        worker = self._trade_history_worker
        self._trade_history_worker = None
        if worker is None:
            return
        if worker not in self._retired_trade_history_workers:
            self._retired_trade_history_workers.append(worker)
        try:
            worker.cancel(cooperative=True, wait=False)
        except RuntimeError:
            self._retired_trade_history_workers.remove(worker)

    def _selected_trade_record(self) -> Optional[Dict[str, Any]]:
        """取得目前表格中選取的原始交易，避免將衍生持倉列當作可刪除紀錄。"""
        if not self.trades_model:
            return None
        selection_model = self.trades_table.selectionModel()
        if selection_model is None:
            return None
        selected_rows = selection_model.selectedRows()
        if not selected_rows:
            return None

        row = selected_rows[0].row()
        df = self.trades_model.getDataFrame()
        if row < 0 or row >= len(df) or "_trade_id" not in df.columns:
            return None

        trade_id = str(df.iloc[row]["_trade_id"] or "").strip()
        if not trade_id:
            return None
        return {
            "trade_id": trade_id,
            "stock_code": str(df.iloc[row].get("證券代號", "")).strip(),
            "stock_name": str(df.iloc[row].get("證券名稱", "")).strip(),
            "side": str(df.iloc[row].get("買賣", "")).strip(),
            "quantity": df.iloc[row].get("交易股數", ""),
            "price": df.iloc[row].get("單價", ""),
        }

    def _sync_selected_trade_action(self, *_args) -> None:
        """同步單筆刪除按鈕，未選取交易時永遠不可按。"""
        record = self._selected_trade_record()
        self.selected_trade_id = str(record["trade_id"]) if record is not None else ""
        self.delete_selected_trade_button.setEnabled(record is not None)
        if record is None:
            self.trade_selection_hint_label.setText("選取一筆交易後，可安全刪除該筆紀錄。")
            return
        self.trade_selection_hint_label.setText(
            f"已選取：{record['stock_code']} {record['stock_name']}｜刪除後會重算持倉。"
        )

    def _delete_selected_trade(self) -> None:
        """以可見按鈕刪除單筆選取交易；實際寫入仍交由 service 驗證。"""
        record = self._selected_trade_record()
        if record is None:
            QMessageBox.information(self, "請先選取交易", "請先在交易歷史選取一筆交易紀錄。")
            return
        self._confirm_and_delete_trade(record)

    def _clear_trade_history_filter(self):
        if self._v2_workspace_mounted:
            self._trade_history_filter_override = ""
            self.trade_filter_input.clear()
            self._load_trades_history()
            return
        self.selected_stock_code = ""
        self._load_trades_history()
        self._load_journal_entries()

    def _load_journal_entries(self):
        """加載交易日記列表"""
        stock_code = self.selected_stock_code
        if self.async_refresh:
            if self._visible_secondary_tab != "journal":
                return
            self._set_journal_message("正在背景讀取覆盤日記…")
            service = self.journal_service
            self._queue_section_read(
                "journal", lambda: service.list_journal_entries(stock_code=stock_code),
                self._render_journal_entries, self._journal_read_failed,
            )
            return
        try:
            self._render_journal_entries(self.journal_service.list_journal_entries(stock_code=stock_code))
        except Exception as e:
            self._journal_read_failed(str(e))

    def _set_journal_message(self, message: str) -> None:
        self.journal_list.clear()
        item = QListWidgetItem(message)
        item.setFlags(Qt.NoItemFlags)
        self.journal_list.addItem(item)

    def _journal_read_failed(self, message: str) -> None:
        logger.error("Failed to load journal entries: %s", message)
        self._set_journal_message("覆盤日記讀取失敗；目前無法判定是否已有筆記。請重新整理或檢查診斷。")

    def _render_journal_entries(self, entries) -> None:
        if not entries:
            self._set_journal_message("目前無相關的覆盤日記筆記。您可點擊下方「新增日記」開始記錄您的交易心法！")
            return
        self.journal_list.clear()
        for entry in entries:
            time_str = datetime.fromisoformat(entry.created_at).strftime("%Y-%m-%d %H:%M")
            display_text = f"【{entry.title}】 - {time_str}\n"
            if entry.stock_code:
                display_text += f"關聯股票：{entry.stock_code}\n"
            display_text += f"{entry.body}\n" + "-" * 40
            item = QListWidgetItem(display_text)
            item.setData(Qt.UserRole, entry.journal_id)
            self.journal_list.addItem(item)

    def _on_position_selected(self, index):
        """當使用者選中某個持倉部位時，連動右側明細"""
        if not self.positions_model:
            self.btn_stock_research.setEnabled(False)
            for btn_name in ("btn_broker_research", "btn_timeline_research"):
                btn = getattr(self, btn_name, None)
                if btn is not None:
                    btn.setEnabled(False)
            return

        df = self.positions_model.getDataFrame()
        row = index.row()
        if row < len(df):
            code = df.iloc[row]["證券代號"]
            # 如果是空占位符則不理會
            if code == "-":
                self.selected_stock_code = ""
            else:
                self.selected_stock_code = str(code).strip()

            logger.info("Selected position stock: %s", self.selected_stock_code)
            has_code = bool(self.selected_stock_code)
            self.btn_stock_research.setEnabled(has_code)
            for btn_name in ("btn_broker_research", "btn_timeline_research"):
                btn = getattr(self, btn_name, None)
                if btn is not None:
                    btn.setEnabled(has_code)
            if self._v2_workspace_mounted and self.width() < 900 and not self._show_narrow_holding_detail:
                scroll = self.portfolio_advanced_scroll.verticalScrollBar()
                self._holding_list_scroll_value = scroll.value()
                scroll.setValue(0)
            self._show_narrow_holding_detail = has_code
            self._render_portfolio_compact_context(self._last_portfolio_dto)
            self._render_selected_position_presentation()
            if not self.async_refresh or self._visible_secondary_tab == "transactions":
                self._load_trades_history()
            self._load_journal_entries()
            if not self.async_refresh or self._visible_secondary_tab in ("monitor", "chip", "lifecycle"):
                self._update_monitoring_tab()

    def _show_selected_stock_trades(self) -> None:
        """使用同一個已選部位的代號，沿原交易歷史查詢路徑讀取。"""
        position = self._selected_position_for_current_row()
        code = str(getattr(position, "stock_code", "") or "").strip()
        if not code or code != self.selected_stock_code:
            return
        if self._v2_workspace_mounted:
            self.trade_filter_input.setText(code)
            self._apply_trade_history_filter()
            self._set_portfolio_detail_tab("transactions")
        else:
            self._load_trades_history()
            self._set_portfolio_detail_tab("transactions")

    def _selected_position_for_current_row(self) -> object | None:
        """取得目前選取列背後的 PositionDTO，不以同股第一列代替。"""

        if self._last_portfolio_dto is None or self.positions_model is None:
            return None
        selection = self.positions_table.selectionModel()
        selected_rows = selection.selectedRows() if selection else []
        if len(selected_rows) != 1:
            return None
        return self._position_for_table_row(
            self.positions_model.getDataFrame(),
            selected_rows[0].row(),
        )

    def _selected_position_name(self) -> str:
        """從目前顯示的持倉 model 取得名稱，不重新查詢或重算。"""

        if not self.positions_model or not self.selected_stock_code:
            return ""
        selected_position = self._selected_position_for_current_row()
        if selected_position is not None:
            return str(getattr(selected_position, "stock_name", "") or "").strip()
        frame = self.positions_model.getDataFrame()
        if "證券代號" not in frame.columns:
            return ""
        matching_rows = [
            row_number
            for row_number, value in enumerate(frame["證券代號"])
            if str(value).strip() == self.selected_stock_code
        ]
        if len(matching_rows) == 1:
            return str(frame.iloc[matching_rows[0]].get("證券名稱", "") or "").strip()
        return ""

    def _validated_recommendation_result_id(self, position: object | None, stock_code: str) -> str:
        """只有保存結果精確包含目前股票時，才回傳可串接的結果 ID。

        ``PositionDTO.source_id`` 是泛用 lineage 欄位，可能指向回測、人工
        持倉或其他 provider；不可只依字串形狀或同股／同日巧合升格為
        continuity candidate identity。新保存結果必須通過 canonical query
        的 integrity 與 typed execution 檢查；舊 DTO 只走明確的唯讀相容讀取。
        """

        source_type = str(getattr(position, "source_type", "") or "").strip()
        source_id = str(getattr(position, "source_id", "") or "").strip()
        code = str(stock_code or "").strip()
        if source_type != "recommendation_result" or not source_id or not code:
            return ""
        # result id 是既有儲存庫的檔名；組合讀取路徑前先拒絕 traversal／歧義值。
        if Path(source_id).name != source_id or source_id in {".", ".."}:
            return ""

        source_summary = getattr(position, "source_summary", {})
        if not isinstance(source_summary, Mapping):
            source_summary = {}

        config = getattr(self.portfolio_service, "config", None)
        if config is None:
            return ""
        try:
            queries = build_recommendation_execution_queries(config)
            read_model = queries.get(source_id)
        except Exception:
            # Canonical identity／integrity 無法判定時，不允許舊路徑救援。
            return ""

        if read_model is not None and read_model.execution is not None:
            execution = read_model.execution
            if (
                read_model.result_id != source_id
                or execution.result_id != source_id
                or execution.status is not ExecutionStatus.COMPLETED
                or read_model.integrity_basis
                != "canonical_payload_and_index_verified"
                or execution.decision is None
            ):
                return ""
            matches = tuple(item for item in execution.items if item.stock_code == code)
            if len(matches) != 1:
                return ""
            identity = _canonical_recommendation_identity_facts(execution, code)
            if identity is None:
                return ""
            summary_identity = dict(identity)
            # Portfolio source summary 的 decision_date 寫入 Context.as_of_date；
            # request/result config 的 decision_date 是另一個獨立保存日期。
            summary_identity["decision_date"] = identity["as_of_date"]
            if not _summary_matches_saved_identity(source_summary, summary_identity):
                return ""
            if _claims_canonical_trade_summary(source_summary):
                if not _canonical_trade_summary_matches_execution(
                    position,
                    source_summary,
                    execution,
                    read_model,
                    code,
                ):
                    return ""
            elif not _position_snapshot_matches_saved_identity(position, identity):
                return ""
            return source_id

        # canonical query 若回傳了未知 read model，不能把它當成 legacy。
        if read_model is not None and read_model.legacy_result is None:
            return ""
        try:
            legacy = queries.get_legacy_original_payload(
                source_id,
                allow_unindexed_legacy=True,
            )
        except Exception:
            # canonical identity claim 或完整性錯誤一律維持拒絕。
            return ""
        if legacy is None or not isinstance(legacy.payload, Mapping):
            return ""
        payload = legacy.payload
        saved_result_id = payload.get("result_id")
        if type(saved_result_id) is not str or saved_result_id.strip() != source_id:
            return ""
        recommendations = _payload_rows(payload.get("recommendations"))
        if any(
            _saved_recommendation_alias_conflicts_for_code(row, code)
            for row in recommendations
        ):
            # 有效列不可遮蔽另一列對同一要求股票的雙語別名矛盾。
            return ""
        matches = tuple(
            row
            for row in recommendations
            if _saved_recommendation_stock_code(row) == code
        )
        # 重複列會讓 source-to-candidate 對應不明確，只允許單一精確保存列升格。
        if len(matches) != 1:
            return ""

        legacy_result = (
            read_model.legacy_result if read_model is not None else None
        )
        if legacy_result is None:
            try:
                mutable_payload = _mutable_json_value(payload)
                if not isinstance(mutable_payload, dict):
                    return ""
                legacy_result = RecommendationResultDTO.from_dict(mutable_payload)
            except (TypeError, ValueError, KeyError):
                legacy_result = None
        if legacy_result is not None and _known_legacy_trade_summary_matches(
            position,
            source_summary,
            legacy_result,
            code,
        ):
            return source_id
        if _claims_canonical_trade_summary(source_summary):
            # 未由 canonical query 驗證的 canonical claim 不可借 legacy row 升格。
            return ""

        result_config = payload.get("config")
        run_context = payload.get("run_context")
        if not isinstance(result_config, Mapping):
            result_config = {}
        if not isinstance(run_context, Mapping):
            run_context = {}
        as_of_date = _consistent_fact(
            (result_config.get("as_of_date"), run_context.get("as_of_date"))
        )
        decision_date = _consistent_fact(
            (
                result_config.get("decision_date"),
                run_context.get("decision_date"),
            )
        )
        data_date = _consistent_fact(
            (result_config.get("data_date"), run_context.get("data_date"))
        )
        if data_date == "":
            data_date = _consistent_fact(
                (
                    result_config.get("data_as_of_date"),
                    run_context.get("data_as_of_date"),
                )
            )
        if None in (as_of_date, decision_date, data_date):
            return ""
        identity = {
            "result_id": source_id,
            "stock_code": code,
            "as_of_date": as_of_date,
            "decision_date": decision_date or as_of_date,
            "data_date": data_date,
        }
        for field_name in ("source_snapshot_id", "source_snapshot_hash"):
            value = _consistent_fact(
                (result_config.get(field_name), run_context.get(field_name))
            )
            if value is None:
                return ""
            identity[field_name] = value
        if not _summary_matches_saved_identity(source_summary, identity):
            return ""
        if not _position_snapshot_matches_saved_identity(position, identity):
            return ""
        return source_id

    def _position_for_table_row(self, frame: pd.DataFrame, row_number: int) -> object | None:
        """以隱藏 position identity 把可排序表格列對回目前 DTO。"""

        portfolio = self._last_portfolio_dto
        if portfolio is None or row_number < 0 or row_number >= len(frame):
            return None

        row = frame.iloc[row_number]
        position_id = str(row.get("_position_id", "") or "").strip()
        if position_id:
            return next(
                (
                    position
                    for position in portfolio.positions
                    if str(getattr(position, "position_id", "") or "").strip() == position_id
                ),
                None,
            )

        # 舊的／測試替身 model 可能沒有內部 identity 欄位；只有在目前
        # stock code 對應唯一 PositionDTO 時才容許保守相容。
        code = str(row.get("證券代號", "") or "").strip()
        candidates = [
            position
            for position in portfolio.positions
            if str(getattr(position, "stock_code", "") or "").strip() == code
        ]
        return candidates[0] if len(candidates) == 1 else None

    def _open_scenario_stock_research(self, code: str) -> None:
        """進個股時保留封存頁本身，返回不取新帳本或當前持倉。"""
        panel = self.portfolio_research_scenario_widget
        comparison = panel.current_comparison
        if comparison is None or not panel.current_artifact_id:
            return
        from app_module.portfolio_research_scenario_artifact import encode_scenario_artifact, scenario_artifact_id
        if scenario_artifact_id(encode_scenario_artifact(comparison)) != panel.current_artifact_id:
            panel.status_label.setText("目前是尚未保存的比較預覽；請先另存研究假設，再開啟所選股票研究。")
            return
        universe = set(comparison.request.candidate_symbols) | {row.stock_code for row in comparison.account.positions}
        if code not in universe:
            return
        self.stockResearchRequested.emit(ResearchStockContextDTO(
            stock_code=code, identity_status="unlinked",
            decision_date=comparison.scenarios[0].result.decision_date,
            data_date=comparison.account.as_of_date,
            source_snapshot_id=panel.current_artifact_id,
            source_snapshot_hash=comparison.account.source_hash,
            source_kind="portfolio_research_scenario", source_label="配置研究封存（舊證據假設）",
            source_workspace="portfolio",
            portfolio_scenario_ref=PortfolioScenarioStockReference(
                comparison.account.account_kind, comparison.account.portfolio_id, panel.current_artifact_id,
            ),
        ))

    def _open_selected_stock_research(self, index=None) -> None:
        """持倉雙擊／明確按鈕共用的個股研究報告入口。"""

        if index is not None and getattr(index, "isValid", lambda: False)():
            self._on_position_selected(index)
        code = str(self.selected_stock_code or "").strip()
        if not code:
            self.portfolio_refresh_status_label.setText("請先選取一檔持倉，再查看個股研究報告。")
            self.btn_stock_research.setEnabled(False)
            return
        position = self._selected_position_for_current_row()
        presentation = self._presentation_for_position(position, code)
        # 按鈕通常應有單一選取列；選取不存在或不明確時，不靜默代入同股第一列。
        position_source_summary = getattr(position, "source_summary", {}) if position is not None else {}
        if not isinstance(position_source_summary, Mapping):
            position_source_summary = {}
        validated_result_id = self._validated_recommendation_result_id(position, code)
        identity_status = "linked" if validated_result_id else "unlinked"
        if validated_result_id:
            data_date = presentation.data_as_of_date if presentation is not None else ""
        else:
            data_date = self._cached_position_quote_date(position, code)
        self.stockResearchRequested.emit(
            ResearchStockContextDTO(
                stock_code=code,
                stock_name=self._selected_position_name(),
                decision_date=str(position_source_summary.get("decision_date", "") or ""),
                data_date=data_date,
                result_id=validated_result_id,
                identity_status=identity_status,
                source_snapshot_id=str(position_source_summary.get("source_snapshot_id", "") or ""),
                source_snapshot_hash=str(
                    position_source_summary.get("source_snapshot_hash", "")
                    if _claims_canonical_trade_summary(position_source_summary)
                    else getattr(position, "source_snapshot_hash", "")
                    or position_source_summary.get("source_snapshot_hash", "")
                    or ""
                ),
                source_id=str(getattr(position, "source_id", "") or ""),
                source_label="持倉管理／共用證據詳情",
                source_kind=str(getattr(position, "source_type", "") or "portfolio"),
                source_workspace="portfolio",
                ml_scope_mode="" if validated_result_id else "current_stock_research",
            )
        )

    def select_stock(self, stock_code: str, result_id: str | None = None) -> bool:
        """返回持倉頁時定位既有列，保留交易歷史篩選狀態。"""

        if not self.positions_model:
            return False
        code = str(stock_code).strip()
        frame = self.positions_model.getDataFrame()
        if "證券代號" not in frame.columns:
            return False
        matching_rows = [
            row_number
            for row_number, value in enumerate(frame["證券代號"])
            if str(value).strip() == code
        ]
        if not matching_rows:
            return False

        requested_result_id = str(result_id or "").strip()
        if not requested_result_id:
            # 沒有 result identity 的舊／unlinked context 維持 stock-only
            # 相容，但同股多列時不猜第一列。
            if len(matching_rows) != 1:
                return False
            selected_row = matching_rows[0]
        else:
            exact_rows = []
            for row_number in matching_rows:
                position = self._position_for_table_row(frame, row_number)
                validated_result_id = self._validated_recommendation_result_id(
                    position,
                    code,
                )
                if validated_result_id == requested_result_id:
                    exact_rows.append(row_number)
            # 明示 result_id 卻沒有唯一 exact match 時，禁止退回同股選取。
            if len(exact_rows) != 1:
                return False
            selected_row = exact_rows[0]

        self.positions_table.selectRow(selected_row)
        self._on_position_selected(self.positions_model.index(selected_row, 0))
        return True

    def _show_position_context_menu(self, pos):
        """右鍵選單操作"""
        index = self.positions_table.indexAt(pos)
        if not index.isValid() or not self.positions_model:
            return

        df = self.positions_model.getDataFrame()
        row = index.row()
        stock_code = df.iloc[row]["證券代號"]
        stock_name = df.iloc[row]["證券名稱"]

        if stock_code == "-":
            return

        menu = QMenu(self)

        action_journal = menu.addAction("為此部位寫日記...")
        action_research = menu.addAction("查看個股研究報告")
        action_history = menu.addAction("只查看此股交易歷史")
        action_clear_filter = menu.addAction("顯示全部交易歷史")

        action = menu.exec(self.positions_table.viewport().mapToGlobal(pos))
        if action == action_research:
            # 右鍵選單的 index 不一定先改變表格選取；先綁定被點擊的實體列，
            # 再共用按鈕入口，避免同股多 position 沿用舊選取。
            self.positions_table.selectRow(row)
            self._on_position_selected(self.positions_model.index(row, 0))
            self.selected_stock_code = str(stock_code).strip()
            self.btn_stock_research.setEnabled(True)
            self._open_selected_stock_research()
        elif action == action_journal:
            self._show_add_journal_dialog(stock_code)
        elif action == action_history:
            if self._v2_workspace_mounted:
                self.trade_filter_input.setText(str(stock_code))
                self._apply_trade_history_filter()
                self._set_portfolio_detail_tab("transactions")
            else:
                self.selected_stock_code = stock_code
                self._load_trades_history()
                self._load_journal_entries()
        elif action == action_clear_filter:
            self._clear_trade_history_filter()

    def _record_general_trade(self) -> None:
        if self._v2_workspace_mounted:
            self._show_record_trade_dialog(stock_code="")
        else:
            self._show_record_trade_dialog()

    def _record_selected_position_trade(self) -> None:
        if self.portfolio_account_selector.currentData() != "manual":
            return
        selected = self._selected_position_for_current_row()
        stock_code = str(getattr(selected, "stock_code", "") or "").strip()
        if stock_code and stock_code != "未知":
            self._show_record_trade_dialog(stock_code=stock_code)

    def _show_record_trade_dialog(self, *, stock_code: str | None = None):
        """顯示手動記錄交易對話框"""
        dialog = AddTradeDialog(self.recommendation_service, self)
        # 如果當前有選中股票，則預填
        prefill = self.selected_stock_code if stock_code is None else stock_code
        if prefill:
            dialog.code_input.setText(prefill)
            dialog._auto_query_stock_name()

        if dialog.exec() == QDialog.Accepted:
            data = dialog.get_trade_data()
            try:
                self.portfolio_service.record_trade(
                    stock_code=data["stock_code"],
                    stock_name=data["stock_name"],
                    side=data["side"],
                    quantity=data["quantity"],
                    price=data["price"],
                    trade_date=data["trade_date"],
                    fees=data["fees"],
                    taxes=data["taxes"],
                    source_type=data["source_type"],
                    source_id=data["source_id"],
                    notes=data["notes"]
                )
                QMessageBox.information(self, "成功", f"成功記錄 {data['stock_name']} 的交易紀錄！")
                self.refresh_all()
                self.portfolioUpdated.emit()
            except Exception as e:
                QMessageBox.critical(self, "記錄交易失敗", f"無法記入交易，領域規則校驗失敗：\n{e}")

    def _show_add_journal_dialog(self, stock_code: str = ""):
        """顯示日記新增對話框"""
        dialog = AddJournalDialog(stock_code or self.selected_stock_code, self)
        if dialog.exec() == QDialog.Accepted:
            data = dialog.get_journal_data()
            try:
                self.journal_service.add_journal_entry(
                    title=data["title"],
                    body=data["body"],
                    stock_code=data["stock_code"]
                )
                QMessageBox.information(self, "成功", "日記筆記已成功記入覆盤歷史！")
                self._load_journal_entries()
            except Exception as e:
                QMessageBox.critical(self, "新增日記失敗", f"無法新增日記：\n{e}")

    def _show_trade_context_menu(self, pos):
        """交易歷史表格的右鍵刪除選單"""
        index = self.trades_table.indexAt(pos)
        if not index.isValid() or not self.trades_model:
            return

        self.trades_table.selectRow(index.row())
        record = self._selected_trade_record()
        if record is None:
            return

        menu = QMenu(self)
        action_delete = menu.addAction("刪除此交易紀錄")

        action = menu.exec(self.trades_table.viewport().mapToGlobal(pos))
        if action == action_delete:
            self._confirm_and_delete_trade(record)

    def _confirm_and_delete_trade(self, record: Dict[str, Any]) -> None:
        """二次確認後刪除一筆原始交易，並將合法性判斷留在 PortfolioService。"""
        confirm = QMessageBox.question(
            self,
            "確認刪除單筆交易",
            (
                f"確定刪除這筆 {record['stock_name']} 的 {record['side']} "
                f"({record['quantity']} 股，@{record['price']}) 紀錄嗎？\n\n"
                "系統會依剩餘交易重新計算持倉與平均成本；若會造成超賣或不合法持倉，刪除會被拒絕且原始資料會保留。"
            ),
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return

        try:
            deleted = self.portfolio_service.delete_trade(str(record["trade_id"]))
            if not deleted:
                QMessageBox.warning(self, "交易已變更", "找不到這筆交易；請重新整理後再試一次。")
                self.refresh_all()
                return
            if self._trade_history_stock_code() == record["stock_code"]:
                # 目前表格已按此股票過濾；排除剛刪除的列後沒有其他列，就回到全部歷史。
                # 不在 GUI thread 為了這個判斷再同步掃描整份交易帳本。
                if self.trades_model is None or self.trades_model.rowCount() <= 1:
                    if self._v2_workspace_mounted:
                        self._trade_history_filter_override = ""
                        self.trade_filter_input.clear()
                    else:
                        self.selected_stock_code = ""
            QMessageBox.information(self, "已刪除", "交易紀錄已移除，持倉與平均成本已依剩餘交易重新計算。")
            self.refresh_all()
            self.portfolioUpdated.emit()
        except PortfolioValidationError as error:
            QMessageBox.critical(self, "刪除被保護", str(error))
        except Exception as error:
            QMessageBox.critical(self, "刪除失敗", f"發生非預期錯誤：\n{error}")

    def _show_journal_context_menu(self, pos):
        """日記列表的右鍵選單"""
        item = self.journal_list.itemAt(pos)
        if not item:
            return

        journal_id = item.data(Qt.UserRole)
        if not journal_id:
            return

        menu = QMenu(self)
        action_delete = menu.addAction("刪除此篇日記筆記")

        action = menu.exec(self.journal_list.viewport().mapToGlobal(pos))
        if action == action_delete:
            confirm = QMessageBox.question(
                self, "二次確認",
                "您確定要刪除這篇日記筆記嗎？此操作無法還原。",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            )
            if confirm == QMessageBox.Yes:
                try:
                    self.journal_service.delete_journal_entry(journal_id)
                    QMessageBox.information(self, "成功", "日記已成功刪除！")
                    self._load_journal_entries()
                except Exception as e:
                    QMessageBox.critical(self, "刪除失敗", f"無法刪除日記：\n{e}")

    def _show_clear_all_dialog(self):
        """一鍵重置清空持倉與日記數據"""
        # 第一層確認
        confirm1 = QMessageBox.warning(
            self, "極度危險警告",
            "【注意】這將會永久清空您所有的手動交易紀錄與覆盤日記！\n此操作無法還原，您確定要清空嗎？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm1 != QMessageBox.Yes:
            return

        # 第二層確認以保證安全
        confirm2 = QMessageBox.warning(
            self, "最終確認",
            "為了您的資料安全，請進行最終確認：您真的要【刪除所有持倉數據與日記】嗎？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No
        )
        if confirm2 == QMessageBox.Yes:
            try:
                self.portfolio_service.clear_all_data()
                self.journal_service.clear_all_journals()
                QMessageBox.information(self, "重置成功", "已成功清空所有的持倉交易紀錄與交易日記！現在是乾淨狀態。")
                self.selected_stock_code = ""
                self.refresh_all()
                self.portfolioUpdated.emit()
            except Exception as e:
                QMessageBox.critical(self, "清空失敗", f"發生錯誤：\n{e}")

    def _update_monitoring_tab(self, portfolio: PortfolioDTO | None = None):
        """連動並更新「策略與價格監控」分頁"""
        if self.async_refresh:
            self._cancel_section_read("monitor")
            if self._applied_portfolio_generation != self._refresh_generation:
                self._clear_monitoring_details()
                self.lbl_mon_status.setText("等待本次持倉載入…")
                return
        position_dto = None
        if self.selected_stock_code:
            try:
                source_positions = (
                    list(portfolio.positions)
                    if portfolio is not None
                    else list(self._last_portfolio_dto.positions)
                    if self._last_portfolio_dto is not None
                    else self.portfolio_service.list_positions()
                )
                for p in source_positions:
                    if p.stock_code == self.selected_stock_code:
                        position_dto = p
                        break
            except Exception as e:
                logger.error("Error retrieving position for monitoring: %s", e)

        if position_dto is None:
            self._clear_monitoring_details()
            return

        snapshot = self._cached_current_snapshot_for_position(position_dto, position_dto.stock_code)
        health = self._health_for_position(position_dto)
        if self.async_refresh:
            self._clear_monitoring_details()
            tab = self._visible_secondary_tab
            if tab == "chip":
                self.lbl_chip_detail_empty.setText("正在背景讀取籌碼監控…")
                self._queue_section_read(
                    "monitor", lambda: self.chip_service.get_stock_chip_summary(position_dto.stock_code, period_days=5),
                    self._render_chip_monitoring, self._monitor_read_failed,
                )
            elif tab == "lifecycle":
                if health is not None:
                    self._render_position_health_lifecycle(health)
                else:
                    self.lbl_lifecycle_status.setText("正在背景讀取生命週期回顧…")
                    self._queue_section_read(
                        "monitor", lambda: self.portfolio_feedback_service.build_position_feedback(
                            position_dto, condition_result=self.condition_monitor.evaluate(position_dto, snapshot),
                        ),
                        self._render_lifecycle_feedback, self._monitor_read_failed,
                    )
            elif tab == "monitor":
                self.lbl_mon_status.setText("正在背景讀取持倉監控…")
                self._queue_section_read(
                    "monitor", lambda: self._read_position_monitoring(position_dto, snapshot),
                    lambda result: self._apply_position_monitoring(position_dto, snapshot, result),
                    self._monitor_read_failed,
                )
            return

        try:
            result = self.condition_monitor.evaluate(position_dto, snapshot)
            self._update_lifecycle_review(position_dto, result, health=health)
            self._render_monitor_status(position_dto, snapshot, result)
            self._render_monitor_strategy(position_dto, *self._read_monitor_strategy(position_dto))
        except Exception as exc:
            logger.error("Failed to update monitoring tab UI: %s", exc)
            return
        try:
            self._render_chip_monitoring(self.chip_service.get_stock_chip_summary(position_dto.stock_code, period_days=5))
        except Exception as exc:
            logger.error("Failed to update chip monitoring UI values: %s", exc)

    def _read_position_monitoring(self, position, snapshot):
        result = self.condition_monitor.evaluate(position, snapshot)
        return (result, *self._read_monitor_strategy(position))

    def _apply_position_monitoring(self, position, snapshot, result) -> None:
        status, version_id, version = result
        self._render_monitor_status(position, snapshot, status)
        self._render_monitor_strategy(position, version_id, version)

    def _monitor_read_failed(self, message: str) -> None:
        logger.error("Failed to read position monitoring: %s", message)
        self._clear_monitoring_details()
        if self._visible_secondary_tab == "chip":
            self.lbl_chip_detail_empty.setText(f"籌碼監控讀取失敗：{message}")
        elif self._visible_secondary_tab == "lifecycle":
            self.lbl_lifecycle_status.setText(f"生命週期回顧讀取失敗：{message}")
        else:
            self.lbl_mon_status.setText(f"持倉監控讀取失敗：{message}")

    def _clear_monitoring_details(self) -> None:
        # 清空 labels
        self.lbl_mon_entry_price.setText("-")
        self.lbl_mon_current_price.setText("-")
        self.lbl_mon_pnl_pct.setText("-")
        self.lbl_mon_pnl_pct.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )
        self.lbl_mon_stop_loss.setText("-")
        self.lbl_mon_stop_loss.setStyleSheet("color: white;")
        self.lbl_mon_take_profit.setText("-")
        self.lbl_mon_take_profit.setStyleSheet("color: white;")
        self.lbl_mon_status.setText("-")
        self.lbl_mon_status.setStyleSheet("color: white;")

        self.lbl_strat_id.setText("-")
        self.lbl_strat_version.setText("-")
        self.lbl_strat_params.setText("-")
        self.lbl_strat_perf.setText("-")

        self._clear_lifecycle_labels()

        # 清空籌碼監控
        self.lbl_chip_risk_level.setText("-")
        self.lbl_chip_risk_level.setStyleSheet("color: white;")
        self.lbl_chip_consecutive.setText("-")
        self.lbl_chip_consecutive.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )
        self.lbl_chip_net_5d.setText("-")
        self.lbl_chip_net_5d.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )
        self.lbl_chip_concentration.setText("-")
        self.lbl_chip_reasons.setText("-")
        self.chip_detail_table.setModel(None)
        self.chip_detail_table.setVisible(False)
        self.lbl_chip_detail_empty.setText("目前沒有可顯示的分點明細")
        self.lbl_chip_detail_empty.setVisible(True)

    def _render_monitor_status(self, position_dto, snapshot, monitor_result) -> None:
        details = monitor_result.details

        # 價格對照
        self.lbl_mon_entry_price.setText(f"TWD {position_dto.average_cost:,.2f}")
        display_price = (
            snapshot.current_price
            if snapshot is not None and snapshot.current_price is not None
            else position_dto.current_price
        )
        if display_price is not None:
            price_text = f"TWD {display_price:,.2f}"
            quote_date = snapshot.quote_data_date if snapshot is not None else None
            freshness = (
                str(snapshot.quote_freshness_status or "unverified")
                if snapshot is not None
                else "unverified"
            )
            if quote_date is not None:
                price_text += (
                    f"（行情資料日：{quote_date.isoformat()}；"
                    f"日期狀態：{_quote_freshness_status_text(freshness)}）"
                )
            else:
                price_text += "（行情資料日未知；僅供損益觀察）"
            quote_evidence_check = getattr(
                self.condition_monitor, "has_current_quote_evidence", None
            )
            if snapshot is not None and not (
                callable(quote_evidence_check) and quote_evidence_check(snapshot)
            ):
                price_text += "；僅供損益觀察"
            self.lbl_mon_current_price.setText(price_text)
        else:
            self.lbl_mon_current_price.setText("-")

        if position_dto.unrealized_pnl_pct is not None:
            pnl_pct = position_dto.unrealized_pnl_pct * 100
            self.lbl_mon_pnl_pct.setText(f"{pnl_pct:+.2f}%")
            if pnl_pct > 0:
                self.lbl_mon_pnl_pct.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: bold;"
                )
            elif pnl_pct < 0:
                self.lbl_mon_pnl_pct.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: bold;"
                )
            else:
                self.lbl_mon_pnl_pct.setStyleSheet(
                    f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
                )
        else:
            self.lbl_mon_pnl_pct.setText("-")
            self.lbl_mon_pnl_pct.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
            )

        # 停損
        stop_loss_pct = details.get("stop_loss_pct")
        if stop_loss_pct is not None:
            sl_price = position_dto.average_cost * (1.0 - abs(stop_loss_pct))
            self.lbl_mon_stop_loss.setText(f"TWD {sl_price:,.2f} (-{stop_loss_pct * 100:.1f}%)")
            if details.get("stop_loss_triggered"):
                self.lbl_mon_stop_loss.setStyleSheet(f"color: {MIDNIGHT_ANALYST.danger}; font-weight: bold;")
            else:
                self.lbl_mon_stop_loss.setStyleSheet("color: white;")
        else:
            self.lbl_mon_stop_loss.setText("- (未設定)")
            self.lbl_mon_stop_loss.setStyleSheet("color: white;")

        # 停利
        take_profit_pct = details.get("take_profit_pct")
        if take_profit_pct is not None:
            tp_price = position_dto.average_cost * (1.0 + abs(take_profit_pct))
            self.lbl_mon_take_profit.setText(f"TWD {tp_price:,.2f} (+{take_profit_pct * 100:.1f}%)")
            if details.get("take_profit_triggered"):
                self.lbl_mon_take_profit.setStyleSheet(f"color: {MIDNIGHT_ANALYST.success}; font-weight: bold;")
            else:
                self.lbl_mon_take_profit.setStyleSheet("color: white;")
        else:
            self.lbl_mon_take_profit.setText("- (未設定)")
            self.lbl_mon_take_profit.setStyleSheet("color: white;")

        # 監控判定
        self.lbl_mon_status.setText(monitor_result.label)
        if monitor_result.status == "invalid":
            self.lbl_mon_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.danger}; border: 1px solid {MIDNIGHT_ANALYST.danger}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        elif monitor_result.status == "warning":
            self.lbl_mon_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.warning}; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        elif monitor_result.status == "valid":
            self.lbl_mon_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.success}; border: 1px solid {MIDNIGHT_ANALYST.success}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        else:
            self.lbl_mon_status.setStyleSheet("color: white;")

    def _read_monitor_strategy(self, position_dto):
        source_type = position_dto.source_type
        source_id = position_dto.source_id

        version_id = None
        if source_type == "strategy_version":
            version_id = source_id
        elif source_type == "backtest_run":
            # 第一層：從 source_summary 讀取 promoted_version_id
            version_id = position_dto.source_summary.get("promoted_version_id")

            # 第二層：從 BacktestRunRepository 讀取 promoted_version_id
            if not version_id:
                try:
                    from app_module.backtest_repository import BacktestRunRepository
                    run_repo = BacktestRunRepository(self.portfolio_service.config)
                    run_obj = run_repo.get_run(source_id)
                    if run_obj and run_obj.promoted_version_id:
                        version_id = run_obj.promoted_version_id
                except Exception as ex:
                    logger.debug("Failed to lookup promoted_version_id from BacktestRunRepository for run_id %s: %s", source_id, ex)

            # 第三層：遍歷策略版本列表，比對 source_run_id == source_id
            if not version_id:
                try:
                    versions = self.strategy_version_service.list_versions()
                    for v in versions:
                        if v.get("source_run_id") == source_id:
                            version_id = v.get("version_id")
                            break
                except Exception as ex:
                    logger.debug("Failed to lookup version_id by source_run_id in StrategyVersionService: %s", ex)
        version = self.strategy_version_service.get_version(version_id) if version_id else None
        return version_id, version

    def _render_monitor_strategy(self, position_dto, version_id, version_obj) -> None:
        self.lbl_strat_id.setText("-")
        self.lbl_strat_version.setText("-")
        self.lbl_strat_params.setText("-")
        self.lbl_strat_perf.setText("-")
        source_type, source_id = position_dto.source_type, position_dto.source_id
        if version_id:
            if version_obj:
                self.lbl_strat_id.setText(f"{version_obj.strategy_id} (ID: {version_id})")
                self.lbl_strat_version.setText(f"版本: {version_obj.strategy_version} / 升級時間: {version_obj.promoted_at[:16].replace('T', ' ')}")

                param_lines = [f"{k}: {v}" for k, v in version_obj.params.items()]
                self.lbl_strat_params.setText(", ".join(param_lines) if param_lines else "預設參數")

                perf = version_obj.backtest_summary
                self.lbl_strat_perf.setText(
                    format_strategy_version_backtest_summary(perf)
                )
            else:
                self.lbl_strat_id.setText(f"策略版本來源 (ID: {version_id})")
                self.lbl_strat_version.setText("未找到對應的策略版本資料")
        elif source_type == "backtest_run":
            # 雖是 backtest_run 但尚未升級為策略版本
            self.lbl_strat_id.setText(f"回測執行來源: {position_dto.source_summary.get('run_name') or '未命名'} (ID: {source_id})")
            self.lbl_strat_version.setText("該回測執行尚未升級為正式策略版本")
            self.lbl_strat_params.setText(f"策略: {position_dto.source_summary.get('strategy_id', '-')}")
            self.lbl_strat_perf.setText(f"回測狀態: {position_dto.source_summary.get('validation_status') or '未驗證'}")
        elif source_type == "recommendation_result":
            profile_id = position_dto.source_summary.get("profile_id", "")
            self.lbl_strat_id.setText(f"推薦引擎: {profile_id}")
            self.lbl_strat_version.setText(f"推薦批次 ID: {source_id}")
            self.lbl_strat_params.setText(f"進場分數: {position_dto.source_summary.get('total_score', '-')}")
            self.lbl_strat_perf.setText(f"適用市場體制 (Regime): {position_dto.source_summary.get('regime', '未指定')}")
        else:
            self.lbl_strat_id.setText("手動建立，無推薦 / 回測來源")
            self.lbl_strat_version.setText(f"來源類型: {source_type or '手動交易'}")
            if source_id:
                self.lbl_strat_version.setText(self.lbl_strat_version.text() + f" (ID: {source_id})")

    def _render_chip_monitoring(self, chip_summary) -> None:
        usable_event_count = chip_summary.get("usable_event_count")
        chip_events_unavailable = (
            chip_summary.get("lots_available") is False
            or (
                isinstance(usable_event_count, int)
                and not isinstance(usable_event_count, bool)
                and usable_event_count == 0
            )
        )
        concentration_status = chip_summary.get("concentration_status")
        concentration_denominator_missing = False
        accumulated_buy = chip_summary.get("accumulated_buy")
        accumulated_sell = chip_summary.get("accumulated_sell")
        if accumulated_buy is not None and accumulated_sell is not None:
            try:
                concentration_denominator_missing = (
                    Decimal(str(accumulated_buy))
                    + Decimal(str(accumulated_sell))
                ) == 0
            except (InvalidOperation, TypeError, ValueError):
                pass

        # 籌碼評級
        risk_level = chip_summary.get('risk_level', 'neutral')
        risk_text = (
            "資料不足"
            if chip_events_unavailable
            else self._chip_risk_label(risk_level)
        )
        self.lbl_chip_risk_level.setText(risk_text)
        self.lbl_chip_risk_level.setToolTip(
            f"raw risk_level: {risk_level}"
            f"\nlots_available: {chip_summary.get('lots_available', '未提供')}"
            f"\nusable_event_count: {usable_event_count if usable_event_count is not None else '未提供'}"
        )
        if not chip_events_unavailable and risk_level == 'bearish':
            self.lbl_chip_risk_level.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.danger}; border: 1px solid {MIDNIGHT_ANALYST.danger}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        elif not chip_events_unavailable and risk_level == 'bullish':
            self.lbl_chip_risk_level.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.success}; border: 1px solid {MIDNIGHT_ANALYST.success}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        else:
            self.lbl_chip_risk_level.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")

        # 連續買賣超
        consecutive = chip_summary.get('consecutive_days', 0)
        if chip_events_unavailable:
            self.lbl_chip_consecutive.setText("資料不足")
            self.lbl_chip_consecutive.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
            )
        elif consecutive > 0:
            self.lbl_chip_consecutive.setText(f"連續 {consecutive} 天淨買超")
            self.lbl_chip_consecutive.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: bold;"
            )
        elif consecutive < 0:
            self.lbl_chip_consecutive.setText(f"連續 {abs(consecutive)} 天淨賣超")
            self.lbl_chip_consecutive.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: bold;"
            )
        else:
            self.lbl_chip_consecutive.setText("0 天")
            self.lbl_chip_consecutive.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
            )

        # 近 5 日累計淨買賣超
        net_qty = chip_summary.get('accumulated_net', 0)
        if chip_events_unavailable:
            self.lbl_chip_net_5d.setText("資料不足")
            self.lbl_chip_net_5d.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
            )
        elif net_qty > 0:
            net_lots = net_qty / 1000.0
            self.lbl_chip_net_5d.setText(f"{net_lots:+.1f} 張")
            self.lbl_chip_net_5d.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: bold;"
            )
        elif net_qty < 0:
            net_lots = net_qty / 1000.0
            self.lbl_chip_net_5d.setText(f"{net_lots:+.1f} 張")
            self.lbl_chip_net_5d.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: bold;"
            )
        else:
            net_lots = net_qty / 1000.0
            self.lbl_chip_net_5d.setText(f"{net_lots:+.1f} 張")
            self.lbl_chip_net_5d.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
            )

        # 集中度
        concentration = chip_summary.get('concentration', 0.0)
        if (
            chip_events_unavailable
            or concentration_status == "unavailable"
            or concentration_denominator_missing
        ):
            self.lbl_chip_concentration.setText("資料不足")
        else:
            self.lbl_chip_concentration.setText(f"{concentration:.2%}")
        quality = chip_summary.get("quality_counts") or {}
        self.lbl_chip_concentration.setToolTip(
            "集中度以張數 / 股數等價 quantity 計算；不直接使用千元金額。"
            f"\nobserved: {quality.get('observed', 0)}"
            f"\nestimated: {quality.get('estimated', 0)}"
            f"\nunavailable: {quality.get('unavailable', 0)}"
        )

        # 警示原因
        reasons = chip_summary.get('risk_reasons', [])
        self.lbl_chip_reasons.setText(
            "；".join(reasons)
            if reasons
            else ("資料不足" if chip_events_unavailable else "正常")
        )

        # 分點明細
        details = chip_summary.get('branch_details', [])
        detail_data = []
        for d in details:
            detail_data.append({
                '分點名稱': d['display_name'],
                '買進張數': d['buy_qty'] / 1000.0,
                '賣出張數': d['sell_qty'] / 1000.0,
                '淨買賣超': d['net_qty'] / 1000.0
            })
        df_detail = pd.DataFrame(detail_data) if detail_data else pd.DataFrame(columns=['分點名稱', '買進張數', '賣出張數', '淨買賣超'])
        detail_model = PandasTableModel(df_detail)
        self.chip_detail_table.setModel(detail_model)
        if detail_data:
            self.lbl_chip_detail_empty.setVisible(False)
            self.chip_detail_table.setVisible(True)
            self.chip_detail_table.resizeColumnsToContents()
            clamp_table_column_widths(self.chip_detail_table)
            self.chip_detail_table.resizeRowsToContents()
            visible_rows = min(5, len(detail_data))
            table_height = (
                self.chip_detail_table.horizontalHeader().sizeHint().height()
                + self.chip_detail_table.verticalHeader().defaultSectionSize()
                * visible_rows
                + self.chip_detail_table.horizontalScrollBar().sizeHint().height()
                + self.chip_detail_table.frameWidth() * 2
                + 8
            )
            self.chip_detail_table.setMinimumHeight(0)
            self.chip_detail_table.setMaximumHeight(max(96, table_height))
        else:
            self.chip_detail_table.setVisible(False)
            self.lbl_chip_detail_empty.setVisible(True)
            self.lbl_chip_detail_empty.setText("目前沒有可顯示的分點明細")

    def _position_price_date(self, position_dto) -> str:
        summary = getattr(position_dto, "source_summary", {}) or {}
        for key in ("current_price_date", "price_as_of_date", "latest_price_date", "as_of_date"):
            value = summary.get(key)
            if value:
                return str(value)
        return str(getattr(position_dto, "last_trade_date", "") or "")

    def _chip_risk_label(self, raw_risk: Any) -> str:
        mapping = {
            "bearish": "偏空",
            "bullish": "偏多",
            "neutral": "中性",
            "low": "低",
            "medium": "中",
            "high": "高",
            "extreme": "極高",
        }
        return mapping.get(str(raw_risk).lower(), str(raw_risk))

    def _clear_lifecycle_labels(self) -> None:
        self.lbl_lifecycle_status.setText("-")
        self.lbl_lifecycle_status.setStyleSheet("color: white;")
        self.lbl_lifecycle_source.setText("-")
        self.lbl_lifecycle_execution.setText("-")
        self.lbl_lifecycle_signal.setText("-")
        self.lbl_lifecycle_market.setText("-")
        self.lbl_lifecycle_data_quality.setText("-")
        self.lbl_lifecycle_tokens.setText("-")

    def _update_lifecycle_review(
        self,
        position_dto,
        monitor_result,
        *,
        health: PositionHealthPresentationDTO | None = None,
    ) -> None:
        if health is not None:
            self._render_position_health_lifecycle(health)
            return

        try:
            report = self.portfolio_feedback_service.build_position_feedback(
                position_dto, condition_result=monitor_result,
            )
            self._render_lifecycle_feedback(report)
        except Exception as exc:
            logger.error("Failed to update lifecycle review: %s", exc)
            self.lbl_lifecycle_status.setText("生命週期回顧不可用")
            self.lbl_lifecycle_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.warning}; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")

    def _render_lifecycle_feedback(self, report) -> None:
        from app_module.portfolio_feedback_service import FeedbackCategory
        from app_module.strategy_lifecycle_service import GateStatus

        if report.thesis_status == GateStatus.FAIL:
            self.lbl_lifecycle_status.setText("假設失效 / 需要覆盤")
            self.lbl_lifecycle_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.danger}; border: 1px solid {MIDNIGHT_ANALYST.danger}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        elif report.thesis_status == GateStatus.DEGRADED:
            self.lbl_lifecycle_status.setText("證據降級 / 持續觀察")
            self.lbl_lifecycle_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.warning}; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
        else:
            self.lbl_lifecycle_status.setText("假設仍成立")
            self.lbl_lifecycle_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.success}; border: 1px solid {MIDNIGHT_ANALYST.success}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")

        self.lbl_lifecycle_source.setText(report.source_label)
        self.lbl_lifecycle_execution.setText(self._format_lifecycle_category(report.items, FeedbackCategory.EXECUTION))
        self.lbl_lifecycle_signal.setText(self._format_lifecycle_category(report.items, FeedbackCategory.SIGNAL))
        self.lbl_lifecycle_market.setText(self._format_lifecycle_category(report.items, FeedbackCategory.MARKET))
        self.lbl_lifecycle_data_quality.setText(self._format_lifecycle_category(report.items, FeedbackCategory.DATA_QUALITY))
        legacy_tokens = "；".join(report.summary_tokens) if report.summary_tokens else "-"
        health_status = (
            self._position_health_read_model.source_status
            if self._position_health_read_model is not None
            else "unknown"
        )
        self.lbl_lifecycle_tokens.setText(
            f"Position Health 未精確對應（source={health_status}）；"
            f"以下 legacy feedback 僅供研究：{legacy_tokens}"
        )

    def _render_position_health_lifecycle(
        self,
        health: PositionHealthPresentationDTO,
    ) -> None:
        """在 Portfolio 顯示與 Workbench 相同的 health state projection。"""

        state_styles = {
            "HOLD": (
                "持有（HOLD）",
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.success}; border: 1px solid {MIDNIGHT_ANALYST.success}; padding: 2px 6px; border-radius: 4px; font-weight: bold;",
            ),
            "WATCH": (
                "觀察／未知（WATCH）",
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.warning}; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 2px 6px; border-radius: 4px; font-weight: bold;",
            ),
            "REDUCE_CANDIDATE": (
                "減碼候選（REDUCE_CANDIDATE）",
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.warning}; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 2px 6px; border-radius: 4px; font-weight: bold;",
            ),
            "EXIT_CANDIDATE": (
                "退出候選（EXIT_CANDIDATE）",
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.danger}; border: 1px solid {MIDNIGHT_ANALYST.danger}; padding: 2px 6px; border-radius: 4px; font-weight: bold;",
            ),
        }
        status_text, style = state_styles.get(
            health.action_suitability,
            ("觀察／未知（WATCH）", "color: white;"),
        )
        self.lbl_lifecycle_status.setText(status_text)
        self.lbl_lifecycle_status.setStyleSheet(style)
        self.lbl_lifecycle_source.setText(
            f"Paper receipt；來源狀態："
            f"{_position_health_status_text(health.source_status, dimension='source')}；"
            f"identity={health.position_id or '未知'}；cohort={health.cohort_key or '未知'}"
        )
        self.lbl_lifecycle_source.setToolTip(
            f"原始來源狀態碼：{health.source_status}"
        )
        self.lbl_lifecycle_execution.setText(
            "proposal-only；不自動平倉、不下單、不修改 allocation。"
        )
        self.lbl_lifecycle_signal.setText(
            f"條件：{_position_health_status_text(health.condition_status, dimension='condition')}；"
            f"Thesis：{_position_health_status_text(health.thesis_status, dimension='evidence')}；"
            f"Metrics：{_position_health_status_text(health.metrics_status, dimension='evidence')}"
        )
        self.lbl_lifecycle_signal.setToolTip(
            f"原始狀態碼：condition={health.condition_status}；"
            f"thesis={health.thesis_status}；metrics={health.metrics_status}"
        )
        self.lbl_lifecycle_market.setText(
            f"決策日={health.decision_date}；available_at={health.available_at or '未知'}"
        )
        self.lbl_lifecycle_data_quality.setText(
            f"資料品質：{_position_health_status_text(health.quality, dimension='evidence')}；"
            f"進場來源：{_position_health_status_text(health.entry_lineage_status, dimension='lineage')}；"
            f"人工 review={'需要' if health.review_required else '未標記'}"
        )
        self.lbl_lifecycle_data_quality.setToolTip(
            f"原始狀態碼：quality={health.quality}；"
            f"entry_lineage={health.entry_lineage_status}"
        )
        self.lbl_lifecycle_tokens.setText(
            f"Why：{health.why}\nWhy not："
            + ("；".join(health.why_not) if health.why_not else "未提供")
        )

    def _format_lifecycle_category(self, items, category) -> str:
        matched = [item for item in items if item.category == category]
        if not matched:
            return "-"
        parts = []
        for item in matched:
            evidence = ", ".join(f"{key}={value}" for key, value in item.evidence.items())
            parts.append(f"{item.status.value}: {item.reason}" + (f" ({evidence})" if evidence else ""))
        return "；".join(parts)

    def _on_drill_down_chip_clicked(self):
        """下鑽詳細主力流向"""
        if not self.selected_stock_code:
            QMessageBox.warning(self, "提示", "請先選擇要下鑽的持倉個股")
            return
            
        parent = self.parent()
        while parent is not None:
            if hasattr(parent, 'show_smart_money_flow_for_stock'):
                parent.show_smart_money_flow_for_stock(self.selected_stock_code)
                return
            parent = parent.parent()
            
        QMessageBox.warning(self, "提示", "未找到 MainWindow 主視圖，無法完成下鑽")

    def _reflow_inspector_actions(self) -> None:
        layout = getattr(self, "_inspector_action_layout", None)
        buttons = getattr(self, "_inspector_action_buttons", ())
        if not isinstance(layout, QGridLayout) or not buttons:
            return
        card_width = self.selected_stock_inspector_card.width()
        if card_width <= 0:
            card_width = (
                max(0, self.width() - 40)
                if self.width() < 900
                else int(self.width() * 0.38)
            )
        margins = self._inspector_root.contentsMargins()
        available_width = card_width - margins.left() - margins.right()
        button_width = max(btn.sizeHint().width() for btn in buttons)
        spacing = layout.horizontalSpacing()
        cols = max(1, min(len(buttons), (available_width + spacing) // (button_width + spacing)))
        if getattr(self, "_inspector_action_cols", 0) == cols:
            return
        self._inspector_action_cols = cols
        for btn in buttons:
            layout.removeWidget(btn)
        for col in range(5):
            layout.setColumnStretch(col, 1 if col < cols else 0)
        for idx, btn in enumerate(buttons):
            layout.addWidget(btn, idx // cols, idx % cols)

    def _reflow_secondary_actions(self) -> None:
        layout = getattr(self, "_secondary_actions_layout", None)
        buttons = getattr(self, "_secondary_action_buttons", ())
        if not isinstance(layout, QGridLayout) or not buttons:
            return
        avail = (
            self.manual_positions_list_panel.width()
            if hasattr(self, "manual_positions_list_panel")
            and self.manual_positions_list_panel.width() > 0
            else self.width()
        )
        if avail <= 0:
            cols = 3
        elif avail < 460:
            cols = 2
        elif avail < 900:
            cols = 3
        else:
            cols = 6
        if getattr(self, "_secondary_action_cols", 0) == cols:
            return
        self._secondary_action_cols = cols
        for btn in buttons:
            layout.removeWidget(btn)
        for col in range(6):
            layout.setColumnStretch(col, 1 if col < cols else 0)
        for idx, btn in enumerate(buttons):
            layout.addWidget(btn, idx // cols, idx % cols)

    def _reflow_paper_research_actions(self) -> None:
        layout = getattr(self, "_paper_research_btn_grid", None)
        buttons = getattr(self, "_paper_research_buttons", ())
        if not isinstance(layout, QGridLayout) or not buttons:
            return
        avail = (
            self.paper_research_actions_bar.width()
            if hasattr(self, "paper_research_actions_bar")
            and self.paper_research_actions_bar.width() > 0
            else self.width()
        )
        if avail <= 0:
            cols = 3
        elif avail < 260:
            cols = 1
        elif avail < 410:
            cols = 2
        else:
            cols = 3
        if getattr(self, "_paper_research_btn_cols", 0) == cols:
            return
        self._paper_research_btn_cols = cols
        for btn in buttons:
            layout.removeWidget(btn)
        for col in range(3):
            layout.setColumnStretch(col, 1 if col < cols else 0)
        for idx, btn in enumerate(buttons):
            layout.addWidget(btn, idx // cols, idx % cols)

    def _open_selected_broker_research(self) -> None:
        """從手動登錄帳選中持倉開啟唯讀分點籌碼；只帶有效報價日或空字串。"""
        position = self._selected_position_for_current_row()
        code = str(getattr(position, "stock_code", "") or "").strip() if position is not None else ""
        if not code or code != str(self.selected_stock_code or "").strip():
            return
        as_of_date = (
            self._valuation_date_for_position(position)
            or self._cached_position_quote_date(position, code)
            or ""
        )
        self.brokerResearchRequested.emit(code, as_of_date)

    def _open_selected_timeline_research(self) -> None:
        """從手動登錄帳選中持倉開啟唯讀研究紀錄時間軸。"""
        position = self._selected_position_for_current_row()
        code = str(getattr(position, "stock_code", "") or "").strip() if position is not None else ""
        if not code or code != str(self.selected_stock_code or "").strip():
            return
        self.timelineResearchRequested.emit(code)

    def _selected_user_declared_row(self) -> Any | None:
        ud_widget = getattr(self, "user_declared_research_widget", None)
        if ud_widget is None:
            return None
        selection = ud_widget.holdings_table.selectionModel()
        selected_rows = selection.selectedRows() if selection is not None else []
        if len(selected_rows) != 1:
            return None
        return ud_widget.table_model.row_at(selected_rows[0].row())

    def _sync_user_declared_research_actions(self, *_args: Any) -> None:
        row = self._selected_user_declared_row()
        code = str(getattr(row, "stock_code", "") or "").strip() if row is not None else ""
        enabled = bool(code)
        if hasattr(self, "user_declared_broker_research_btn"):
            self.user_declared_broker_research_btn.setEnabled(enabled)
        if hasattr(self, "user_declared_timeline_research_btn"):
            self.user_declared_timeline_research_btn.setEnabled(enabled)

    def _open_user_declared_broker_research(self) -> None:
        """從聲明持倉研究選定列開啟唯讀分點籌碼；不假造估值日。"""
        row = self._selected_user_declared_row()
        code = str(getattr(row, "stock_code", "") or "").strip() if row is not None else ""
        if not code:
            return
        market_date = getattr(row, "market_as_of_date", None)
        as_of_str = (
            market_date.isoformat()
            if isinstance(market_date, date) and not isinstance(market_date, datetime)
            else ""
        )
        self.brokerResearchRequested.emit(code, as_of_str)

    def _open_user_declared_timeline_research(self) -> None:
        """從聲明持倉研究選定列開啟唯讀研究紀錄時間軸。"""
        row = self._selected_user_declared_row()
        code = str(getattr(row, "stock_code", "") or "").strip() if row is not None else ""
        if not code:
            return
        self.timelineResearchRequested.emit(code)

    def _set_paper_snapshot_model(self, model: PandasTableModel) -> None:
        self.paper_snapshot_table.setModel(model)
        selection = self.paper_snapshot_table.selectionModel()
        if selection is not None:
            selection.selectionChanged.connect(self._sync_paper_research_actions)
        self._sync_paper_research_actions()

    def _selected_paper_snapshot_row(self) -> tuple[str, str] | None:
        """讀取 Paper snapshot 選取列的 (stock_code, snapshot_date)；不偽造 position_id。"""
        model = self.paper_snapshot_table.model()
        selection = self.paper_snapshot_table.selectionModel()
        selected_rows = selection.selectedRows() if selection is not None else []
        if model is None or not hasattr(model, "getDataFrame") or len(selected_rows) != 1:
            return None
        df = model.getDataFrame()
        row_idx = selected_rows[0].row()
        if not (0 <= row_idx < len(df)) or "證券代號" not in df.columns:
            return None
        code = str(df.iloc[row_idx].get("證券代號", "") or "").strip()
        if not code or code in {"-", "N/A", "未知"}:
            return None
        raw_date = str(df.iloc[row_idx].get("日期", "") or "").strip()
        snapshot_date = ""
        if raw_date and raw_date not in {"-", "N/A", "未知"}:
            try:
                if date.fromisoformat(raw_date).isoformat() == raw_date:
                    snapshot_date = raw_date
            except ValueError:
                snapshot_date = ""
        return code, snapshot_date

    def _sync_paper_research_actions(self, *_args: Any) -> None:
        enabled = self._selected_paper_snapshot_row() is not None
        for btn_name in (
            "paper_open_research_btn",
            "paper_broker_research_btn",
            "paper_timeline_research_btn",
        ):
            btn = getattr(self, btn_name, None)
            if btn is not None:
                btn.setEnabled(enabled)

    def _open_paper_stock_research(self, index: Any = None) -> None:
        """模擬帳唯讀個股研究入口；不偽造 position_id 或混入真實帳本。"""
        if index is not None and getattr(index, "isValid", lambda: False)():
            self.paper_snapshot_table.selectRow(index.row())
        selected = self._selected_paper_snapshot_row()
        if selected is None:
            return
        code, snapshot_date = selected
        readiness = getattr(self, "_paper_readiness", None)
        snapshot_id = str(getattr(readiness, "latest_snapshot_id", "") or "").strip()
        portfolio_id = str(getattr(self.paper_readiness_service, "portfolio_id", "") or "").strip()
        self.stockResearchRequested.emit(
            ResearchStockContextDTO(
                stock_code=code,
                decision_date=snapshot_date,
                data_date=snapshot_date,
                result_id="",
                identity_status="unlinked",
                source_snapshot_id=snapshot_id,
                source_id=portfolio_id,
                source_kind="paper_portfolio_snapshot",
                source_label="模擬帳唯讀研究入口（不代表實際交易建議）",
                source_workspace="portfolio",
                ml_scope_mode="current_stock_research",
            )
        )

    def _open_paper_broker_research(self) -> None:
        selected = self._selected_paper_snapshot_row()
        if selected is None:
            return
        code, snapshot_date = selected
        self.brokerResearchRequested.emit(code, snapshot_date)

    def _open_paper_timeline_research(self) -> None:
        selected = self._selected_paper_snapshot_row()
        if selected is None:
            return
        code, _snapshot_date = selected
        self.timelineResearchRequested.emit(code)

    def capture_origin_state(self) -> dict[str, Any]:
        """擷取目前持倉工作區與選列精確身份，供跨頁返回嚴格還原。"""
        account_kind = (
            str(self.portfolio_account_selector.currentData() or "manual")
            if hasattr(self, "portfolio_account_selector")
            else "manual"
        )
        if getattr(self, "_v2_section_enabled", False) and getattr(self, "_current_v2_section", None):
            section = str(self._current_v2_section)
        else:
            section = "paper" if account_kind == "paper" else "positions"

        current_tab_widget = (
            self.portfolio_detail_tabs.currentWidget()
            if hasattr(self, "portfolio_detail_tabs")
            else None
        )
        right_tab_key = ""
        if current_tab_widget is getattr(self, "_audit_tab_widget", None):
            right_tab_key = "audit"
        else:
            for key, widget in getattr(self, "_portfolio_detail_tab_widgets", {}).items():
                if widget is current_tab_widget:
                    right_tab_key = key
                    break

        stress_tab_index = (
            int(self.stress_workspace_tabs.currentIndex())
            if hasattr(self, "stress_workspace_tabs")
            else 0
        )

        position_id: str | None = None
        stock_code = ""
        has_selection = False
        holding_id = ""
        revision_number: int | None = None
        paper_snapshot_date = ""
        paper_snapshot_id = ""

        if account_kind == "manual":
            position = self._selected_position_for_current_row()
            if position is not None:
                has_selection = True
                pid = str(getattr(position, "position_id", "") or "").strip()
                position_id = pid or None
                stock_code = str(getattr(position, "stock_code", "") or "").strip()
            else:
                stock_code = str(getattr(self, "selected_stock_code", "") or "").strip()
        elif account_kind == "user_declared":
            row = self._selected_user_declared_row()
            if row is not None:
                has_selection = True
                holding_id = str(
                    getattr(row, "holding_id", "")
                    or getattr(getattr(row, "record", None), "holding_id", "")
                    or ""
                ).strip()
                position_id = holding_id or None
                revision_number = getattr(getattr(row, "record", None), "revision_number", None)
                stock_code = str(getattr(row, "stock_code", "") or "").strip()
        elif account_kind == "paper":
            paper_sel = self._selected_paper_snapshot_row()
            if paper_sel is not None:
                has_selection = True
                stock_code, paper_snapshot_date = paper_sel
                readiness = getattr(self, "_paper_readiness", None)
                paper_snapshot_id = str(getattr(readiness, "latest_snapshot_id", "") or "").strip()

        ud_widget = getattr(self, "user_declared_research_widget", None)
        scroll = {
            "page": (
                int(self.portfolio_advanced_scroll.verticalScrollBar().value())
                if hasattr(self, "portfolio_advanced_scroll")
                else 0
            ),
            "positions_table": (
                int(self.positions_table.verticalScrollBar().value())
                if hasattr(self, "positions_table")
                else 0
            ),
            "paper_snapshot_table": (
                int(self.paper_snapshot_table.verticalScrollBar().value())
                if hasattr(self, "paper_snapshot_table")
                else 0
            ),
            "paper_scroll": (
                int(self.paper_scroll_area.verticalScrollBar().value())
                if hasattr(self, "paper_scroll_area")
                else 0
            ),
            "user_declared_scroll": (
                int(self.user_declared_research_scroll_area.verticalScrollBar().value())
                if hasattr(self, "user_declared_research_scroll_area")
                else 0
            ),
            "user_declared_table": (
                int(ud_widget.holdings_table.verticalScrollBar().value())
                if ud_widget is not None and hasattr(ud_widget, "holdings_table")
                else 0
            ),
        }

        return {
            "section": section,
            "subtab": {
                "right_widget": right_tab_key,
                "stress_workspace_tabs": stress_tab_index,
            },
            "account_kind": account_kind,
            "position_id": position_id,
            "stock_code": stock_code,
            "has_selection": has_selection,
            "holding_id": holding_id,
            "revision_number": revision_number,
            "paper_snapshot_date": paper_snapshot_date,
            "paper_snapshot_id": paper_snapshot_id,
            "narrow_holding_detail": bool(getattr(self, "_show_narrow_holding_detail", False)),
            "scroll": scroll,
        }

    def restore_origin_state(self, state: dict[str, Any]) -> bool:
        """嚴格核對原持倉身份與子分頁狀態；若原部位已異動或移除則 fail closed 回傳 False。"""
        if not isinstance(state, Mapping):
            return False
        account_kind = str(state.get("account_kind") or "").strip()
        if account_kind not in {"manual", "user_declared", "paper"}:
            return False
        section = str(state.get("section") or "").strip()
        if not section:
            section = "paper" if account_kind == "paper" else "positions"
        subtab = state.get("subtab") if isinstance(state.get("subtab"), Mapping) else {}
        right_tab_key = str(subtab.get("right_widget") or "").strip()
        stress_tab_idx = subtab.get("stress_workspace_tabs")
        stock_code = str(state.get("stock_code") or "").strip()
        position_id = state.get("position_id")
        expected_pid = str(position_id).strip() if position_id is not None else ""
        has_selection = bool(state.get("has_selection"))

        target_row: int | None = None
        if account_kind == "manual":
            if has_selection:
                if not stock_code or not self.positions_model:
                    return False
                df = self.positions_model.getDataFrame()
                if "證券代號" not in df.columns:
                    return False
                matches: list[int] = []
                for row_idx in range(len(df)):
                    if self.positions_table.isRowHidden(row_idx):
                        continue
                    row_code = str(df.iloc[row_idx].get("證券代號", "") or "").strip()
                    if row_code != stock_code:
                        continue
                    pos = self._position_for_table_row(df, row_idx)
                    if expected_pid:
                        pos_pid = str(getattr(pos, "position_id", "") or "").strip()
                        if pos is not None and pos_pid == expected_pid:
                            matches.append(row_idx)
                    else:
                        matches.append(row_idx)
                if len(matches) != 1:
                    return False
                target_row = matches[0]
        elif account_kind == "user_declared":
            ud_widget = getattr(self, "user_declared_research_widget", None)
            if ud_widget is None:
                return False
            if has_selection:
                expected_hid = str(state.get("holding_id") or expected_pid).strip()
                expected_rev = state.get("revision_number")
                model = ud_widget.table_model
                matches = []
                for row_idx in range(model.rowCount()):
                    row = model.row_at(row_idx)
                    if row is None or row.stock_code != stock_code:
                        continue
                    row_hid = str(
                        getattr(row, "holding_id", "")
                        or getattr(getattr(row, "record", None), "holding_id", "")
                        or ""
                    ).strip()
                    if expected_hid and row_hid != expected_hid:
                        continue
                    if expected_rev is not None and row.record.revision_number != expected_rev:
                        continue
                    matches.append(row_idx)
                if len(matches) != 1:
                    return False
                target_row = matches[0]
        elif account_kind == "paper":
            if has_selection:
                model = self.paper_snapshot_table.model()
                if model is None or not hasattr(model, "getDataFrame") or not stock_code:
                    return False
                expected_snap_id = str(state.get("paper_snapshot_id") or "").strip()
                current_snap_id = str(
                    getattr(getattr(self, "_paper_readiness", None), "latest_snapshot_id", "") or ""
                ).strip()
                if expected_snap_id and current_snap_id != expected_snap_id:
                    return False
                expected_snap_date = str(state.get("paper_snapshot_date") or "").strip()
                df = model.getDataFrame()
                if "證券代號" not in df.columns:
                    return False
                matches = []
                for row_idx in range(len(df)):
                    row_code = str(df.iloc[row_idx].get("證券代號", "") or "").strip()
                    if row_code != stock_code:
                        continue
                    if expected_snap_date:
                        row_date = str(df.iloc[row_idx].get("日期", "") or "").strip()
                        if row_date != expected_snap_date:
                            continue
                    matches.append(row_idx)
                if len(matches) != 1:
                    return False
                target_row = matches[0]

        if not self.isVisible():
            self._preserve_state_on_next_show = True

        if getattr(self, "_v2_section_enabled", False) and section in self._V2_SECTION_TAB_KEYS:
            preferred = right_tab_key if right_tab_key else None
            if not self._activate_v2_section(
                section,
                account=account_kind,
                preferred_tab=preferred,
                defer_sync=True,
            ):
                return False
        else:
            account_index = self.portfolio_account_selector.findData(account_kind)
            if account_index >= 0 and self.portfolio_account_selector.currentIndex() != account_index:
                self.portfolio_account_selector.setCurrentIndex(account_index)
            if right_tab_key:
                self._set_portfolio_detail_tab(right_tab_key)

        if (
            isinstance(stress_tab_idx, int)
            and hasattr(self, "stress_workspace_tabs")
            and 0 <= stress_tab_idx < self.stress_workspace_tabs.count()
        ):
            self.stress_workspace_tabs.setCurrentIndex(stress_tab_idx)

        if account_kind == "manual":
            if has_selection and target_row is not None and self.positions_model is not None:
                self.positions_table.selectRow(target_row)
                self._on_position_selected(self.positions_model.index(target_row, 0))
                self._show_narrow_holding_detail = bool(state.get("narrow_holding_detail", False))
                self._sync_holding_detail_visibility()
            else:
                selection = self.positions_table.selectionModel()
                if selection is not None:
                    selection.clearSelection()
                self.selected_stock_code = ""
                if hasattr(self, "btn_stock_research"):
                    self.btn_stock_research.setEnabled(False)
                self._show_narrow_holding_detail = False
                self._render_selected_position_presentation()
        elif account_kind == "user_declared":
            ud_widget = self.user_declared_research_widget
            if has_selection and target_row is not None:
                ud_widget.holdings_table.selectRow(target_row)
                ud_widget._on_row_selected(ud_widget.table_model.index(target_row, 0))
            else:
                ud_widget.holdings_table.clearSelection()
                ud_widget._clear_selection_state()
            self._sync_user_declared_research_actions()
        elif account_kind == "paper":
            if has_selection and target_row is not None:
                model = self.paper_snapshot_table.model()
                self.paper_snapshot_table.selectRow(target_row)
                if model is not None:
                    self.paper_snapshot_table.setCurrentIndex(model.index(target_row, 0))
            else:
                self.paper_snapshot_table.clearSelection()
            self._sync_paper_research_actions()

        scroll = state.get("scroll") if isinstance(state.get("scroll"), Mapping) else {}

        def _apply_scroll() -> None:
            if getattr(self, "_closing", False):
                return
            ud_w = getattr(self, "user_declared_research_widget", None)
            targets = (
                ("page", getattr(self, "portfolio_advanced_scroll", None)),
                ("positions_table", getattr(self, "positions_table", None)),
                ("paper_snapshot_table", getattr(self, "paper_snapshot_table", None)),
                ("paper_scroll", getattr(self, "paper_scroll_area", None)),
                ("user_declared_scroll", getattr(self, "user_declared_research_scroll_area", None)),
                (
                    "user_declared_table",
                    getattr(ud_w, "holdings_table", None) if ud_w is not None else None,
                ),
            )
            for key, widget in targets:
                val = scroll.get(key)
                if isinstance(val, int) and widget is not None and hasattr(widget, "verticalScrollBar"):
                    widget.verticalScrollBar().setValue(val)

        _apply_scroll()
        QTimer.singleShot(0, self, _apply_scroll)
        return True
