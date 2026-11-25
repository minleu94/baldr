"""綜合選股工作區與各研究來源共用的導覽契約。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app_module.screener_lens_projection import LensResult
from ui_qt.theme import MIDNIGHT_ANALYST


ScreenerWorkflowStage = Literal["source", "conditions", "results"]
ScreenerSourceState = Literal[
    "not_loaded", "loading", "verified", "stale", "degraded", "failed", "cancelled", "unknown"
]
ScreenerQueryState = Literal[
    "not_ready", "ready", "needs_query", "running", "complete", "failed", "cancelled", "unknown"
]
ScreenerWorkflowMode = Literal["verify_then_query", "configure_then_verify_query", "unknown"]


@dataclass(frozen=True, slots=True)
class ScreenerVersionIdentity:
    """來源原有版本身份與資料日；未知不推定為相同版本。"""

    label: str
    decision_date: str | None
    identity: str | None
    data_date: str | None = None


def same_screener_version(
    result: ScreenerVersionIdentity | None,
    selected: ScreenerVersionIdentity | None,
) -> bool | None:
    """只依明確身份比較；日期相同不足以證明是同一版本。"""

    if result is None or selected is None:
        return None
    if (
        not result.identity or result.identity != result.identity.strip()
        or not selected.identity or selected.identity != selected.identity.strip()
    ):
        return None
    if result.identity != selected.identity:
        return False
    if result.decision_date and selected.decision_date and result.decision_date != selected.decision_date:
        return None
    if result.data_date and selected.data_date and result.data_date != selected.data_date:
        return None
    return True


@dataclass(frozen=True, slots=True)
class ScreenerWorkflowSnapshot:
    """來源 owner 對既有狀態的唯讀投影；不在工作區保存第二份來源狀態。"""

    source_state: ScreenerSourceState
    source_summary: str
    workflow_mode: ScreenerWorkflowMode
    result_version: ScreenerVersionIdentity | None
    selected_version: ScreenerVersionIdentity | None
    quality: str | None
    conditions_summary: str
    conditions_changed: bool | None
    query_state: ScreenerQueryState
    results_summary: str
    research_decision_date: str | None = None
    source_cutoff_date: str | None = None


class ScreenerWorkflowProvider(Protocol):
    """讓工作區以固定入口導覽來源，而不猜測來源 widget 名稱。"""

    def screener_workflow_snapshot(self) -> ScreenerWorkflowSnapshot:
        """依目前權威來源狀態回報顯示摘要。"""
        ...

    def screener_workflow_target(self, stage: ScreenerWorkflowStage) -> QWidget | None:
        """回傳來源、條件或結果步驟中可定位的既有控制。"""
        ...

    def screener_workflow_open(self, stage: ScreenerWorkflowStage) -> bool:
        """展開並定位既有控制，不讀取來源、不改條件、不執行查詢。"""
        ...

    def screener_workflow_execute(self) -> bool:
        """重查目前結果綁定的已核驗來源，不以候選 metadata 替換。"""
        ...


class ScreenerLensResultsProvider(Protocol):
    """來源 owner 對已完成且已核實的全母體組合結果提供非阻塞讀取。"""

    def screener_lens_cache_identity(self) -> str | None:
        """同步回傳已完成組合快取身份；快取內容或來源版本變動時必須改變。

        尚未套用的控制項變動不改寫舊快取身份，讓使用者仍可閱讀上次結果。
        """
        ...

    def screener_lens_cached_results(self) -> tuple[LensResult, ...] | None:
        """只讀已完成結果，不啟動核驗、查詢或背景工作。"""
        ...

    def screener_lens_select_cached(self, lens_id: str) -> bool:
        """只切換精確同版本的已完成結果；無結果時拒絕而不重新查詢。"""
        ...


class ScreenerWorkflowContextProvider(Protocol):
    """沿用既有導覽方式的來源，提供不帶動作的摘要與候選計數。"""

    def screener_workflow_context_snapshot(self) -> ScreenerWorkflowSnapshot:
        ...

    def screener_workflow_candidate_count(self) -> int | None:
        ...


class ScreenerLensCurrentRestoreProvider(Protocol):
    """可選：來源擁有切換組合前的目前條件與閱讀位置。"""

    def screener_lens_restore_current(self) -> bool:
        """同步回復來源原頁與選取，不啟動新查詢。"""
        ...


class ScreenerQualityGuardProvider(Protocol):
    """可選：來源在工作區內要求正式品質快照；切換政策不執行查詢。"""

    def screener_set_quality_required(self, required: bool) -> None:
        ...

    def screener_quality_ready(self) -> bool:
        ...

    def screener_stock_quality_evidence(self, stock_code: str) -> str | None:
        """回讀目前選股及品質快照綁定的逐股證據；不啟動查詢。"""
        ...


@dataclass(slots=True)
class ScreenerEmptyStateWidgets:
    """綜合選股來源頁共用的誠實空態面板元件集合。"""

    card: QFrame
    icon_badge: QLabel
    title_label: QLabel
    description_label: QLabel
    cta_button: QPushButton
    footer: QFrame
    warning_label: QLabel
    source_meta_label: QLabel


def build_screener_empty_state_panel(
    container: QWidget,
    *,
    object_name: str,
    icon_symbol: str,
    cta_callback: Callable[[], object],
) -> ScreenerEmptyStateWidgets:
    """在既有的空態佔位容器內建立專業且誠實的無結果引導卡與警語列。"""

    container.setObjectName(object_name)
    root = QVBoxLayout(container)
    root.setContentsMargins(4, 6, 4, 4)
    root.setSpacing(6)

    card = QFrame(container)
    card.setObjectName("screenerEmptyStateCard")
    card.setFrameShape(QFrame.Shape.StyledPanel)
    card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    card.setStyleSheet(
        f"QFrame#screenerEmptyStateCard {{ background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 8px; }}"
    )
    card_layout = QVBoxLayout(card)
    card_layout.setContentsMargins(16, 14, 16, 14)
    card_layout.setSpacing(8)

    icon_badge = QLabel("", card)
    icon_badge.setObjectName("screenerEmptyStateIcon")
    icon_badge.setFixedSize(48, 48)
    icon_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
    icon_badge.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: 24px; color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 15px; font-weight: 700;"
    )
    # 空態已有文字與操作指引，避免以字元拼貼充當圖示。
    icon_badge.hide()

    title_label = QLabel("尚無結果", card)
    title_label.setObjectName("screenerEmptyStateTitle")
    title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    title_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 700; border: 0;"
    )

    description_label = QLabel("", card)
    description_label.setObjectName("screenerEmptyStateDescription")
    description_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    description_label.setWordWrap(True)
    description_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; border: 0;"
    )

    cta_button = QPushButton("選擇並核驗資料 →", card)
    cta_button.setObjectName("screenerEmptyStateAction")
    cta_button.setMinimumHeight(34)
    cta_button.setStyleSheet(
        f"QPushButton#screenerEmptyStateAction {{ background: {MIDNIGHT_ANALYST.accent}; "
        f"color: {MIDNIGHT_ANALYST.app_bg}; border: 0; border-radius: 6px; "
        "font-size: 13px; font-weight: 700; padding: 6px 18px; } "
        f"QPushButton#screenerEmptyStateAction:hover {{ background: {MIDNIGHT_ANALYST.accent_hover}; }}"
    )
    cta_button.clicked.connect(lambda _checked=False: cta_callback())

    card_layout.addWidget(icon_badge, 0, Qt.AlignmentFlag.AlignHCenter)
    card_layout.addWidget(title_label)
    card_layout.addWidget(description_label)
    card_layout.addWidget(cta_button, 0, Qt.AlignmentFlag.AlignHCenter)
    root.addWidget(card, 1)

    footer = QFrame(container)
    footer.setObjectName("screenerEmptyStateFooter")
    footer.setFrameShape(QFrame.Shape.StyledPanel)
    footer.setStyleSheet(
        f"QFrame#screenerEmptyStateFooter {{ background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
    )
    footer_layout = QHBoxLayout(footer)
    footer_layout.setContentsMargins(10, 5, 10, 5)
    footer_layout.setSpacing(8)
    warning_label = QLabel("⚠ 提醒：資料尚未核驗前，篩選結果可能不完整或不準確。", footer)
    warning_label.setObjectName("screenerEmptyStateWarning")
    warning_label.setWordWrap(True)
    warning_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.warning}; font-size: 11px; border: 0;")
    source_meta_label = QLabel("", footer)
    source_meta_label.setObjectName("screenerEmptyStateSourceMeta")
    source_meta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    source_meta_label.setWordWrap(True)
    source_meta_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: 0;"
    )
    footer_layout.addWidget(warning_label, 1)
    footer_layout.addWidget(source_meta_label, 0)
    root.addWidget(footer, 0)

    return ScreenerEmptyStateWidgets(
        card=card,
        icon_badge=icon_badge,
        title_label=title_label,
        description_label=description_label,
        cta_button=cta_button,
        footer=footer,
        warning_label=warning_label,
        source_meta_label=source_meta_label,
    )


def update_screener_empty_state_panel(
    widgets: ScreenerEmptyStateWidgets,
    *,
    source_name: str,
    verified: bool,
    decision_date: str | None = None,
) -> None:
    """依來源是否已核驗誠實更新無結果卡片與底部限制列，不預填假日期或假狀態。"""

    if not verified:
        widgets.title_label.setText("尚無結果")
        widgets.description_label.setText(
            f"請先選擇並核驗「{source_name}」資料，確認資料可用後再進行篩選。"
        )
        widgets.cta_button.setText("選擇並核驗資料 →")
        widgets.warning_label.setText("⚠ 提醒：資料尚未核驗前，篩選結果可能不完整或不準確。")
        widgets.warning_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.warning}; font-size: 11px; border: 0;"
        )
        widgets.source_meta_label.setText(f"資料來源：{source_name}（尚未核驗版本）")
        return

    widgets.title_label.setText("目前沒有符合條件的股票")
    widgets.description_label.setText(
        "已核驗來源在目前篩選條件與未知資料政策下沒有符合標的；可調整篩選條件或切換來源版本後重新查詢。"
    )
    widgets.cta_button.setText("調整篩選條件 →")
    widgets.warning_label.setText(
        "已核驗目前保存版本；未知資料政策與資料可得時間限制仍依原表列示。"
    )
    widgets.warning_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: 0;"
    )
    date_part = decision_date or "日期未知"
    widgets.source_meta_label.setText(f"資料來源：{source_name}（決策日 {date_part}；各項資料日依來源顯示）")
