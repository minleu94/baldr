from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QBoxLayout, QSplitter,
    QTextEdit, QLabel, QListWidget, QGroupBox, QListWidgetItem, QSizePolicy,
    QScrollArea, QFrame, QPushButton, QComboBox, QProgressBar, QTabWidget
)
from PySide6.QtCore import Qt, Slot, QTimer
from PySide6.QtGui import QColor, QFont
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.layout_helpers import (
    bind_scroll_area_viewport_width,
    create_more_actions_button,
    ensure_visible_rows,
    set_scroll_content_constraints,
)
from ui_qt.widgets.a0_prospective_dashboard_widget import A0ProspectiveDashboardWidget
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel, EmptyStatePanel
from ui_qt.theme import MIDNIGHT_ANALYST
from app_module.a0_prospective_read_service import A0DashboardSnapshotDTO
from app_module.dtos.runtime_dtos import (
    RuntimeStateSnapshotDTO,
    RuntimeHealthSnapshotDTO,
    RuntimeEventDTO,
    ScheduledOperationStatusDTO,
    ScheduledOperationsSnapshotDTO,
    EnvironmentReadinessSnapshotDTO,
)
from app_module.decision_capture_status_reader import (
    DecisionCaptureRunStatus,
    DecisionCaptureStage,
)

STATE_LABELS = {
    "IDLE": "閒置",
    "DISPATCHED": "已派發",
    "THINKING": "思考中",
    "VALIDATING": "驗證中",
    "APPROVED": "已核准",
    "ERROR": "錯誤",
    "RECOVERY": "復原中",
    "HALTED": "治理暫停",
}

EVENT_LABELS = {
    "test_start": "測試開始",
    "agent_output_received": "收到 agent 輸出",
    "validation_passed": "驗證通過",
    "validation_rejected": "驗證拒絕",
    "governance_violation": "治理規則違反",
}

ERROR_LABELS = {
    "JSONDecodeError": "JSON 格式錯誤",
    "SchemaViolation": "Schema 違規",
    "GovernanceViolation": "治理規則違反",
}

SEVERITY_LABELS = {
    "INFO": "資訊",
    "WARNING": "警告",
    "CRITICAL": "重大",
}

OPERATION_STATE_LABELS = {
    "operational": "正常",
    "guarded": "安全邊界中",
    "attention": "需要注意",
    "unavailable": "無法判定",
    "observed": "已觀測",
}
MAX_RENDERED_RUNTIME_EVENTS = 500
RUNTIME_EVENT_SCROLL_COALESCE_MS = 16
DEFAULT_HEALTH_SCOPE_NOTE = (
    "治理暫停或拒絕率升高只代表 agent / governance workflow 狀態，"
    "不代表日常營運排程或主 App 一般功能失敗。"
)
EVENT_LOG_READ_STATE_LABELS = {
    "observed": "已讀取",
    "missing": "尚未建立",
    "degraded": "部分無法解析",
    "unavailable": "無法讀取",
}
ENVIRONMENT_STATE_LABELS = {
    "ready": "可用",
    "attention": "需要處理",
    "unavailable": "無法使用",
}
ENVIRONMENT_PATH_STATE_LABELS = {
    "ready": "可用",
    "ready_to_create": "待建立（不由此頁建立）",
    "attention": "需要處理",
    "unavailable": "無法使用",
}


class RuntimeView(QWidget):
    """
    Pure Render UI component for the Runtime Observatory.
    This view strictly depends ONLY on DTOs and has zero business logic or direct file IO.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self._user_observations = {
            "operations": "日常工作：未知，尚未讀取保存結果。",
            "environment": "資料與保存位置：未知，尚未檢查。",
            "governance": "治理任務：未知，尚未取得目前觀測。",
        }
        self._last_success_time_text = "未知（尚未讀取已保存結果）"
        self._affected_features_text = "尚未讀取日常排程與位置狀態（先確認下方來源）"
        self._setup_ui()

    def _setup_ui(self):
        # Runtime is also reachable from a narrow desktop viewport. Several
        # diagnostic labels/lists contain long paths and naturally report a
        # large horizontal size hint; if that hint is allowed to bubble up,
        # QMainWindow can refuse a 390 px resize before the navigation has a
        # chance to collapse. Keep the page horizontally yieldable and let
        # wrapped labels / list scrollbars handle the content at the actual
        # viewport width.
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.content_scroll = QScrollArea(self)
        self.content_scroll.setObjectName("runtimeContentScroll")
        self.content_scroll.setFrameShape(QFrame.NoFrame)
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.content_scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)

        content_widget = QWidget()
        content_widget.setObjectName("runtimeContentWidget")
        content_widget.setMinimumWidth(0)
        content_widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.content_widget = content_widget
        outer_layout.addWidget(self.content_scroll)
        self.content_scroll.setWidget(content_widget)
        bind_scroll_area_viewport_width(self.content_scroll, content_widget)

        main_layout = QVBoxLayout(content_widget)
        main_layout.setContentsMargins(10, 8, 10, 10)
        main_layout.setSpacing(6)
        set_scroll_content_constraints(content_widget)

        # 標題列（標題 + InfoButton）
        title_layout = QHBoxLayout()
        title = QLabel("運作狀態與下一步")
        title_font = QFont()
        title_font.setPointSize(19)
        title_font.setBold(True)
        title.setFont(title_font)
        title.setProperty("role", "page-title")
        title.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_primary}; padding-bottom: 4px;")
        title_layout.addWidget(title)
        title_layout.addStretch()
        info_btn = InfoButton("runtime_observatory", self)
        title_layout.addWidget(info_btn)
        main_layout.addLayout(title_layout)

        # 置頂固定摘要：受影響功能與最近成功時間（不需展開即一眼掌握）
        self.pinned_impact_card = QFrame(content_widget)
        self.pinned_impact_card.setObjectName("runtimePinnedImpactCard")
        self.pinned_impact_card.setMinimumWidth(0)
        self.pinned_impact_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Maximum)
        self.pinned_impact_card.setStyleSheet(
            f"QFrame#runtimePinnedImpactCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-left: 3px solid {MIDNIGHT_ANALYST.accent};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        pinned_layout = QBoxLayout(QBoxLayout.LeftToRight, self.pinned_impact_card)
        pinned_layout.setContentsMargins(10, 6, 10, 6)
        pinned_layout.setSpacing(12)
        self.pinned_affected_features_label = QLabel(
            f"受影響功能：{self._affected_features_text}",
            self.pinned_impact_card,
        )
        self.pinned_affected_features_label.setObjectName("runtimePinnedAffectedFeatures")
        self.pinned_affected_features_label.setWordWrap(True)
        self.pinned_affected_features_label.setMinimumWidth(0)
        self.pinned_affected_features_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.pinned_affected_features_label.setStyleSheet(
            f"font-size: 11px; font-weight: 600; color: {MIDNIGHT_ANALYST.text_primary}; border: none;"
        )
        self.pinned_last_success_label = QLabel(
            f"最近成功時間：{self._last_success_time_text}",
            self.pinned_impact_card,
        )
        self.pinned_last_success_label.setObjectName("runtimePinnedLastSuccessTime")
        self.pinned_last_success_label.setWordWrap(True)
        self.pinned_last_success_label.setMinimumWidth(0)
        self.pinned_last_success_label.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        self.pinned_last_success_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary}; border: none;"
        )
        pinned_layout.addWidget(self.pinned_affected_features_label, 1)
        pinned_layout.addWidget(self.pinned_last_success_label, 0)
        self._pinned_impact_layout = pinned_layout
        main_layout.addWidget(self.pinned_impact_card)

        # 三域健康度總覽卡：第一眼區分「日常排程」、「資料保存位置」與「治理 Runtime」
        self.overview_hero_card = QFrame(content_widget)
        self.overview_hero_card.setObjectName("runtimeOverviewHeroCard")
        self.overview_hero_card.setMinimumWidth(0)
        self.overview_hero_card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.overview_hero_card.setStyleSheet(
            f"QFrame#runtimeOverviewHeroCard {{"
            f" background-color: {MIDNIGHT_ANALYST.app_bg};"
            " border: none;"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        self._runtime_hero_layout = QBoxLayout(QBoxLayout.LeftToRight, self.overview_hero_card)
        self._runtime_hero_layout.setContentsMargins(0, 4, 0, 4)
        self._runtime_hero_layout.setSpacing(12)
        self._runtime_domain_widgets: dict[str, dict[str, QLabel]] = {}
        for dkey, dtitle in (
            ("schedule", "日常資料與排程就緒（已保存）"),
            ("storage", "資料與保存位置"),
            ("governance", "Agent 治理 Runtime"),
        ):
            box = QFrame(self.overview_hero_card)
            box.setObjectName(f"runtimeDomainCard_{dkey}")
            box.setMinimumWidth(0)
            box.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            box.setStyleSheet(
                f"QFrame#runtimeDomainCard_{dkey} {{"
                f" background-color: {MIDNIGHT_ANALYST.surface_1};"
                f" border: 1px solid {MIDNIGHT_ANALYST.border};"
                f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
                "}"
            )
            box_l = QVBoxLayout(box)
            box_l.setContentsMargins(14, 12, 14, 12)
            box_l.setSpacing(6)
            t_lbl = QLabel(dtitle, box)
            t_lbl.setStyleSheet(
                f"font-size: 13px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_secondary};"
            )
            t_lbl.setWordWrap(True)
            v_lbl = QLabel("尚未讀取", box)
            v_lbl.setObjectName(f"runtimeDomainValue_{dkey}")
            v_lbl.setStyleSheet(
                f"font-size: 16px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
            )
            v_lbl.setWordWrap(True)
            d_lbl = QLabel("尚未取得觀測資料", box)
            d_lbl.setObjectName(f"runtimeDomainDetail_{dkey}")
            d_lbl.setStyleSheet(
                f"font-size: 10px; color: {MIDNIGHT_ANALYST.text_muted};"
            )
            d_lbl.setWordWrap(True)
            box_l.addWidget(t_lbl)
            box_l.addWidget(v_lbl)
            box_l.addWidget(d_lbl)
            inspect = QPushButton("查看明細", box)
            inspect.setObjectName(f"runtimeDomainInspect_{dkey}")
            inspect.setAccessibleName(f"查看{dtitle}")
            inspect.setProperty("variant", "secondary")
            inspect.clicked.connect(lambda _checked=False, key=dkey: self._focus_domain(key))
            box_l.addWidget(inspect, 0, Qt.AlignLeft)
            self._runtime_hero_layout.addWidget(box, 2 if dkey == "schedule" else 1)
            self._runtime_domain_widgets[dkey] = {"value": v_lbl, "detail": d_lbl}
        main_layout.addWidget(self.overview_hero_card)

        self.impact_disclosure = CollapsibleSectionPanel(
            "唯讀影響摘要與完整來源說明（點擊展開）", collapsed=True, parent=content_widget
        )
        self.impact_label = QLabel()
        self.impact_label.setWordWrap(True)
        self.impact_label.setTextFormat(Qt.PlainText)
        self.impact_label.setMinimumWidth(0)
        self.impact_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.impact_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.impact_disclosure.content_layout.addWidget(self.impact_label)
        main_layout.addWidget(self.impact_disclosure)
        self._refresh_user_summary()

        self.runtime_section_tabs = QTabWidget(content_widget)
        self.runtime_section_tabs.setObjectName("runtimeSectionTabs")
        self.runtime_section_tabs.setDocumentMode(True)
        self.runtime_now_tab = QWidget(self.runtime_section_tabs)
        runtime_now_layout = QVBoxLayout(self.runtime_now_tab)
        runtime_now_layout.setContentsMargins(0, 6, 0, 0)
        runtime_now_layout.setSpacing(6)
        self.runtime_governance_tab = QWidget(self.runtime_section_tabs)
        runtime_governance_layout = QVBoxLayout(self.runtime_governance_tab)
        runtime_governance_layout.setContentsMargins(0, 6, 0, 0)
        runtime_governance_layout.setSpacing(6)
        self.runtime_diagnostics_tab = QWidget(self.runtime_section_tabs)
        runtime_diagnostics_layout = QVBoxLayout(self.runtime_diagnostics_tab)
        runtime_diagnostics_layout.setContentsMargins(0, 6, 0, 0)
        runtime_diagnostics_layout.setSpacing(6)
        self.runtime_section_tabs.addTab(self.runtime_now_tab, "現在與日常就緒")
        self.runtime_section_tabs.addTab(self.runtime_governance_tab, "排程與治理任務")
        self.runtime_section_tabs.addTab(self.runtime_diagnostics_tab, "工程診斷（位置與事件）")
        self.runtime_section_tabs.currentChanged.connect(
            lambda _index: self.content_scroll.verticalScrollBar().setValue(0)
        )
        main_layout.addWidget(self.runtime_section_tabs)

        self.scope_label = QLabel(
            "上方營運排程只讀取 OUTPUT_ROOT/scheduled 的已保存狀態；它不代表 Windows Task Scheduler 正在執行或已註冊。"
        )
        self.scope_label.setWordWrap(True)
        self.scope_label.setMinimumWidth(0)
        self.scope_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.scope_label.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 6px 8px;"
        )

        self.environment_group = QGroupBox("資料與保存位置（唯讀診斷）")
        self.environment_group.setMinimumWidth(0)
        self.environment_group.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        environment_layout = QVBoxLayout(self.environment_group)
        self.environment_summary_label = QLabel("路徑能力：尚未讀取")
        self.environment_summary_label.setMinimumWidth(0)
        self.environment_summary_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.environment_summary_label.setStyleSheet("font-weight: bold;")
        self.environment_summary_label.setWordWrap(True)
        self.environment_detail_label = QLabel(
            "只檢查既有路徑與 os.access hint；不建立目錄、不建立 probe 檔、不初始化 SQLite。"
        )
        self.environment_detail_label.setWordWrap(True)
        self.environment_detail_label.setMinimumWidth(0)
        self.environment_detail_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.environment_list = QListWidget()
        self.environment_list.setMinimumWidth(0)
        self.environment_list.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.environment_list.setWordWrap(True)
        self.environment_list.setUniformItemSizes(False)
        ensure_visible_rows(self.environment_list, 5)
        self.environment_details = QWidget()
        environment_details_layout = QVBoxLayout(self.environment_details)
        environment_details_layout.addWidget(self.environment_detail_label)
        environment_details_layout.addWidget(self.environment_list)
        self.environment_details_button = self._add_details(
            environment_layout, self.environment_details, "路徑與讀寫診斷",
            summary=self.environment_summary_label,
        )
        environment_layout.setContentsMargins(10, 4, 10, 6)
        runtime_diagnostics_layout.addWidget(self.environment_group)
        runtime_diagnostics_layout.addStretch(1)

        self.operations_group = QGroupBox("營運排程（已保存結果）")
        self.operations_group.setMinimumWidth(0)
        self.operations_group.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        operations_layout = QVBoxLayout(self.operations_group)
        self.operations_summary_label = QLabel("日常營運：尚未讀取已保存排程狀態")
        self.operations_summary_label.setMinimumWidth(0)
        self.operations_summary_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.operations_summary_label.setStyleSheet("font-weight: bold;")
        self.operations_detail_label = QLabel(
            "核心資料更新、推薦與 Paper Portfolio 與治理 Runtime 分開判讀；ML blocked / rule-only 可能是預期安全邊界。"
        )
        self.operations_detail_label.setWordWrap(True)
        self.operations_detail_label.setMinimumWidth(0)
        self.operations_detail_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.operations_capture_detail_label = QLabel(
            "選取排程列以查看其唯讀終態；未提供終端讀回時狀態未知。"
        )
        self.operations_capture_detail_label.setTextFormat(Qt.PlainText)
        self.operations_capture_detail_label.setWordWrap(True)
        self.operations_capture_detail_label.setMinimumWidth(0)
        self.operations_capture_detail_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.operations_list = QListWidget()
        self.operations_list.setMinimumWidth(0)
        self.operations_list.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.operations_list.setWordWrap(True)
        self.operations_list.setUniformItemSizes(False)
        self.operations_list.setViewportMargins(0, 2, 0, 4)
        ensure_visible_rows(self.operations_list, 5)
        self.operations_state_filter = QComboBox()
        self.operations_state_filter.setObjectName("operationsStateFilter")
        self.operations_state_filter.setAccessibleName("營運排程狀態篩選")
        self.operations_state_filter.setSizeAdjustPolicy(
            QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.operations_state_filter.setMinimumContentsLength(5)
        self.operations_state_filter.addItem("全部狀態", "all")
        for state, label in OPERATION_STATE_LABELS.items():
            self.operations_state_filter.addItem(label, state)
        self.operations_state_filter.currentIndexChanged.connect(
            self._render_scheduled_operations
        )
        operations_header_row = QHBoxLayout()
        operations_header_row.setContentsMargins(0, 0, 0, 0)
        operations_header_row.setSpacing(6)
        operations_header_row.addWidget(self.operations_summary_label, stretch=1)
        self.operations_distribution_label = QLabel(
            "本次已保存狀態快照：尚未讀取"
        )
        self.operations_distribution_label.setObjectName(
            "operationsDistributionLabel"
        )
        self.operations_distribution_label.setAccessibleName(
            "本次已保存工作狀態分布"
        )
        self.operations_distribution_label.setWordWrap(True)
        self.operations_distribution_label.setMinimumWidth(0)
        self.operations_distribution_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )
        self.operations_filter_more_button = create_more_actions_button(
            "展開排程狀態篩選與分布說明",
            targets=[self.operations_distribution_label, self.operations_state_filter],
            expanded=False,
            tooltip_collapsed="展開排程狀態篩選與分布說明",
            tooltip_expanded="收合排程狀態篩選與分布說明",
            object_name="runtimeOperationsFilterMoreButton",
            accessible_name="展開或收合營運排程狀態篩選與分布說明",
            parent=self.operations_group,
        )
        operations_header_row.addWidget(self.operations_filter_more_button, stretch=0)
        operations_layout.addLayout(operations_header_row)
        operations_layout.addWidget(self.operations_distribution_label)
        self.operations_distribution_bar = QWidget()
        self.operations_distribution_bar.setObjectName(
            "operationsDistributionBar"
        )
        self.operations_distribution_bar_layout = QHBoxLayout(
            self.operations_distribution_bar
        )
        self.operations_distribution_bar_layout.setContentsMargins(0, 0, 0, 0)
        self.operations_distribution_bar_layout.setSpacing(2)
        self._operations_distribution_segment_widgets = []
        self.operations_distribution_bar.setFixedHeight(10)
        self.operations_distribution_bar.hide()
        operations_layout.addWidget(self.operations_distribution_bar)
        operations_layout.addWidget(self.operations_state_filter)
        self.operations_empty_label = QLabel(
            "尚未讀取已保存排程狀態；上方卡片與此區僅顯示 OUTPUT_ROOT/scheduled 保存檔，不代表排程成功或失敗。"
        )
        self.operations_empty_label.setObjectName("runtimeOperationsEmptyLabel")
        self.operations_empty_label.setWordWrap(True)
        self.operations_empty_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; background: {MIDNIGHT_ANALYST.surface_1}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; padding: 8px 10px;"
        )
        operations_layout.addWidget(self.operations_empty_label)
        self.operations_list.hide()
        operations_layout.addWidget(self.operations_list)
        self.operations_details = QWidget()
        operations_details_layout = QVBoxLayout(self.operations_details)
        operations_details_layout.addWidget(self.scope_label)
        operations_details_layout.addWidget(self.operations_detail_label)
        operations_details_layout.addWidget(self.operations_capture_detail_label)
        self.operations_stage_chart = QWidget()
        self.operations_stage_chart_layout = QVBoxLayout(self.operations_stage_chart)
        self.operations_stage_chart_layout.setContentsMargins(0, 0, 0, 0)
        self.operations_stage_chart_layout.setSpacing(3)
        operations_details_layout.addWidget(self.operations_stage_chart)
        self.operations_raw_text = QTextEdit()
        self.operations_raw_text.setReadOnly(True)
        operations_details_layout.addWidget(self.operations_raw_text)
        self.operations_details_button = self._add_details(
            operations_layout, self.operations_details, "排程來源與原始診斷"
        )
        self._scheduled_operations_by_job_id = {}
        self._scheduled_operations = ()
        self.operations_list.currentItemChanged.connect(
            self._on_scheduled_operation_selection_changed
        )
        runtime_now_layout.addWidget(self.operations_group)

        self.a0_dashboard_panel = CollapsibleSectionPanel(
            "A0 前瞻追蹤看板（唯讀）", collapsed=True, parent=self.runtime_now_tab
        )
        self.a0_dashboard_widget = A0ProspectiveDashboardWidget(parent=self.a0_dashboard_panel)
        self.a0_dashboard_panel.content_layout.addWidget(self.a0_dashboard_widget)
        runtime_now_layout.addWidget(self.a0_dashboard_panel)
        runtime_now_layout.addStretch(1)

        splitter = QSplitter(Qt.Horizontal)
        splitter.setMinimumWidth(0)
        splitter.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        splitter.setMinimumHeight(360)
        self.main_splitter = splitter

        # ---------------------------------------------------------
        # Left Panel: FSM State & Context Overview
        # ---------------------------------------------------------
        left_panel = QWidget()
        left_panel.setMinimumWidth(0)
        left_panel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        left_layout = QVBoxLayout(left_panel)

        self.state_group = QGroupBox("任務狀態機")
        state_layout = QVBoxLayout(self.state_group)
        self.objective_label = QLabel("目前治理目標：尚未指派治理任務")
        self.status_label = QLabel("任務流程狀態：閒置")
        for label in (self.objective_label, self.status_label):
            label.setWordWrap(True)
            label.setMinimumWidth(0)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

        self._set_task_status_tone("info")

        state_layout.addWidget(self.objective_label)
        state_layout.addWidget(self.status_label)

        self.context_group = QGroupBox("Runtime Context 環境")
        ctx_layout = QVBoxLayout(self.context_group)
        self.context_text = QTextEdit()
        self.context_text.setReadOnly(True)
        self.context_text.setMinimumWidth(0)
        self.context_text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.context_text.setPlaceholderText("尚無 Runtime context。治理任務啟動後，這裡會顯示目前載入的上下文檔案。")
        ctx_layout.addWidget(self.context_text)

        left_layout.addWidget(self.state_group)
        left_layout.addWidget(self.context_group)

        # ---------------------------------------------------------
        # Right Panel: Governance Observability & Event Stream
        # ---------------------------------------------------------
        right_panel = QWidget()
        right_panel.setMinimumWidth(0)
        right_panel.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        right_layout = QVBoxLayout(right_panel)

        self.health_group = QGroupBox("治理 Runtime（獨立於日常排程）")
        health_layout = QVBoxLayout(self.health_group)
        self.health_state_label = QLabel("整體治理狀態：未知")
        self.rejection_rate_label = QLabel("驗證拒絕率：未知｜連續失敗次數：未知")
        self.last_violation_label = QLabel("最近重大違規：未知（尚未讀取）")
        for label in (
            self.health_state_label,
            self.rejection_rate_label,
            self.last_violation_label,
        ):
            label.setWordWrap(True)
            label.setMinimumWidth(0)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.last_violation_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted};"
        )
        self.health_scope_note_label = QLabel(DEFAULT_HEALTH_SCOPE_NOTE)
        self.health_scope_note_label.setWordWrap(True)
        self.health_scope_note_label.setMinimumWidth(0)
        self.health_scope_note_label.setSizePolicy(
            QSizePolicy.Ignored, QSizePolicy.Preferred
        )

        health_layout.addWidget(self.health_state_label)
        health_layout.addWidget(self.rejection_rate_label)
        health_layout.addWidget(self.last_violation_label)
        health_layout.addWidget(self.health_scope_note_label)

        self.events_group = QGroupBox("本次開啟後的治理事件流")
        events_layout = QVBoxLayout(self.events_group)
        self.event_empty_state = EmptyStatePanel(
            "尚無 Runtime 事件",
            "本次開啟後，治理 workflow 產生的事件會依時間順序顯示在下方；這不是完整歷史稽核查詢。"
        )
        events_layout.addWidget(self.event_empty_state)
        self.event_list = QListWidget()
        self.event_list.setMinimumWidth(0)
        self.event_list.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        self.event_list.setWordWrap(True)
        self.event_list.setUniformItemSizes(False)
        ensure_visible_rows(self.event_list, 5)
        self._event_scroll_timer = QTimer(self)
        self._event_scroll_timer.setSingleShot(True)
        self._event_scroll_timer.setInterval(RUNTIME_EVENT_SCROLL_COALESCE_MS)
        self._event_scroll_timer.timeout.connect(self._scroll_event_list_to_bottom)
        events_layout.addWidget(self.event_list)

        right_layout.addWidget(self.health_group)
        right_layout.addWidget(self.events_group)

        # Add panels to splitter
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)

        # 40% / 60% split ratio
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 6)

        self.governance_details_button = self._add_details(
            runtime_governance_layout, splitter, "治理任務、上下文與完整事件明細"
        )
        self.governance_details_button.setChecked(True)

    @staticmethod
    def _add_details(
        layout: QVBoxLayout, content: QWidget, title: str, *, summary: QLabel | None = None,
    ) -> QPushButton:
        """保留所有原始明細，只控制可見性。"""
        button = QPushButton(f"展開：{title}")
        button.setCheckable(True)
        button.setProperty("variant", "ghost")
        button.setAccessibleName(f"展開唯讀明細：{title}")
        button.setToolTip("只切換唯讀明細的顯示，不會重新讀取資料或啟動工作。")
        button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        def set_expanded(expanded: bool) -> None:
            content.setVisible(expanded)
            button.setText(f"{'收合' if expanded else '展開'}：{title}")
            button.setAccessibleName(
                f"{'收合' if expanded else '展開'}唯讀明細：{title}"
            )

        button.toggled.connect(set_expanded)
        if summary is None:
            layout.addWidget(button)
        else:
            button.setStyleSheet("QPushButton { min-height: 22px; padding: 2px 8px; }")
            actions = QHBoxLayout()
            actions.addWidget(summary, 1)
            actions.addWidget(button)
            layout.addLayout(actions)
        layout.addWidget(content)
        content.hide()
        return button

    def _focus_domain(self, key: str) -> None:
        """從目前狀態開啟對應既有來源，不啟動排程或更新。"""
        targets = {
            "schedule": (self.runtime_now_tab, self.operations_group),
            "storage": (self.runtime_diagnostics_tab, self.environment_group),
            "governance": (self.runtime_governance_tab, self.main_splitter),
        }
        target = targets.get(key)
        if target is None:
            return
        tab, widget = target
        self.runtime_section_tabs.setCurrentWidget(tab)
        self.content_scroll.ensureWidgetVisible(widget, 12, 24)
        widget.setFocus(Qt.ShortcutFocusReason)

    def _refresh_user_summary(self) -> None:
        if hasattr(self, "pinned_affected_features_label"):
            self.pinned_affected_features_label.setText(
                f"受影響功能：{self._affected_features_text}"
            )
        if hasattr(self, "pinned_last_success_label"):
            self.pinned_last_success_label.setText(
                f"最近成功時間：{self._last_success_time_text}"
            )
        self.impact_label.setText(
            "對使用者的影響（唯讀觀測）\n"
            + "\n".join(self._user_observations.values())
            + f"\n受影響功能：{self._affected_features_text}"
            + f"\n最後成功完成：{self._last_success_time_text}｜行情資料日：未知"
            + "\n下一步：先核對日常工作與資料日期；有未知或異常時展開明細。"
            + "本頁不啟動更新或修復；需要更新時到「數據更新」檢查。"
        )
        if hasattr(self, "_runtime_domain_widgets"):
            mapping = (
                ("schedule", self._user_observations.get("operations", "")),
                ("storage", self._user_observations.get("environment", "")),
                ("governance", self._user_observations.get("governance", "")),
            )
            for key, raw_text in mapping:
                widgets = self._runtime_domain_widgets.get(key)
                if not widgets:
                    continue
                head, _, tail = raw_text.partition("；")
                short_status = head.split("：", 1)[-1].strip() if "：" in head else (head or "未知")
                widgets["value"].setText(short_status[:48])
                widgets["detail"].setText(tail.strip() or raw_text)

    @staticmethod
    def _safe_capture_code(value: object) -> str | None:
        if (
            not isinstance(value, str)
            or not value
            or len(value) > 96
            or not value.isascii()
        ):
            return None
        if all(character.isalnum() or character in "_.:-" for character in value):
            return value
        return None

    @staticmethod
    def _capture_elapsed_text(value: object) -> str:
        max_elapsed_ms = 86_400_000
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            return "未知"
        if value > max_elapsed_ms:
            return f"≥{max_elapsed_ms} ms（已截限）"
        return f"{value} ms"

    @staticmethod
    def _capture_optional_bool_text(value: object) -> str:
        if value is True:
            return "是"
        if value is False:
            return "否"
        return "未知"

    @classmethod
    def _render_decision_capture_status(
        cls,
        operation: ScheduledOperationStatusDTO,
    ) -> str:
        if operation.job_id != "decision_evidence_capture":
            return "此工作沒有決策擷取終態資料。"

        capture = getattr(operation, "capture", None)
        if not isinstance(capture, DecisionCaptureRunStatus):
            return "決策擷取終態：未知（未提供 typed capture）。"

        read_state_labels = {
            "verified": "已驗證",
            "missing": "來源缺失",
            "unverified": "未驗證",
            "not_finalized": "尚未終結",
        }
        read_state = cls._safe_capture_code(capture.read_state)
        read_state_label = read_state_labels.get(read_state, "未知")
        run_id = cls._safe_capture_code(capture.run_id) or "未知"
        decision_date = capture.decision_date
        if (
            not isinstance(decision_date, str)
            or len(decision_date) != 10
            or decision_date[4] != "-"
            or decision_date[7] != "-"
            or any(character not in "0123456789" for character in decision_date[:4])
            or any(character not in "0123456789" for character in decision_date[5:7])
            or any(character not in "0123456789" for character in decision_date[8:])
        ):
            decision_date = "未知"
        completed_at = capture.completed_at
        if (
            not isinstance(completed_at, str)
            or not completed_at
            or len(completed_at) > 64
            or not all(
                character.isascii() and character in "0123456789TZ:+-."
                for character in completed_at
            )
        ):
            completed_at = "未知"
        receipt_sha256 = capture.receipt_sha256
        if (
            not isinstance(receipt_sha256, str)
            or len(receipt_sha256) != 64
            or any(character not in "0123456789abcdefABCDEF" for character in receipt_sha256)
        ):
            receipt_sha256 = "未知"

        reasons = []
        if isinstance(capture.failure_reasons, tuple):
            for reason in capture.failure_reasons[:32]:
                reasons.append(cls._safe_capture_code(reason) or "未知代碼")
        reason_text = "、".join(reasons) if reasons else "未提供"

        last_stage = cls._safe_capture_code(capture.last_stage) or "未知"
        unfinished_stages = []
        if isinstance(capture.unfinished_stages, tuple):
            unfinished_stages = [
                cls._safe_capture_code(stage) or "未知代碼"
                for stage in capture.unfinished_stages[:32]
            ]
        unfinished_text = "、".join(unfinished_stages) if unfinished_stages else "無"

        stage_lines = []
        if isinstance(capture.stages, tuple):
            for stage in capture.stages[:32]:
                if not isinstance(stage, DecisionCaptureStage):
                    continue
                stage_name = cls._safe_capture_code(stage.stage) or "未知"
                stage_state = cls._safe_capture_code(stage.state) or "未知"
                stage_lines.append(
                    f"{stage_name}｜{stage_state}｜耗時 "
                    f"{cls._capture_elapsed_text(stage.elapsed_ms)}"
                )
        stage_text = "\n".join(stage_lines) if stage_lines else "未提供"
        if isinstance(capture.stages, tuple) and len(capture.stages) > 32:
            stage_text += f"\n僅顯示前32筆；此終態共有{len(capture.stages)}筆已保存階段。"
        diagnostic = (
            cls._safe_capture_code(capture.diagnostic)
            if isinstance(capture.diagnostic, str) and capture.diagnostic.startswith("decision_capture_")
            else ""
        )

        snapshot_status = cls._safe_capture_code(capture.snapshot_status) or "未知"
        execution_status = (
            cls._safe_capture_code(capture.snapshot_execution_status) or "未知"
        )
        usage = "未證明；不可據此宣稱開盤前或自然證據資格"
        if (capture.read_state == "verified" and capture.temporal_status == "verified"
                and capture.research_only is True):
            if capture.capture_mode == "eod_research":
                usage = "收盤後研究；不具開盤前或自然證據資格"
            else:
                usage = "研究用途；不具開盤前或自然證據資格"
        wait = capture.reservation_wait_seconds
        wait_text = "未知"
        if (capture.read_state == "verified" and type(wait) is Decimal
                and wait.is_finite() and Decimal(0) <= wait <= Decimal(86400)):
            elapsed = int(wait)
            wait_text = f"{elapsed // 60} 分 {elapsed % 60:02d} 秒"
        return "\n".join(
            (
                f"決策擷取終態讀回：{read_state_label}（{read_state or 'unknown'}）",
                f"核驗診斷：{diagnostic or '未提供'}",
                f"run ID：{run_id}｜決策日：{decision_date}｜完成時間：{completed_at}",
                f"receipt SHA-256：{receipt_sha256}",
                f"時間用途：{usage}｜共用資源等待：{wait_text}",
                "snapshot 狀態："
                f"{snapshot_status}｜已保存："
                f"{cls._capture_optional_bool_text(capture.snapshot_saved)}",
                f"snapshot 執行狀態：{execution_status}",
                f"安全原因碼：{reason_text}｜最後階段：{last_stage}｜未完成階段：{unfinished_text}",
                f"階段耗時：\n{stage_text}",
            )
        )

    def _render_decision_capture_stages(
        self, operation: ScheduledOperationStatusDTO | None
    ) -> None:
        layout = self.operations_stage_chart_layout
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget() if item is not None else None
            del item
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        capture = getattr(operation, "capture", None) if operation is not None else None
        if (
            operation is None
            or operation.job_id != "decision_evidence_capture"
            or not isinstance(capture, DecisionCaptureRunStatus)
            or not isinstance(capture.stages, tuple)
            or not capture.stages
        ):
            self.operations_stage_chart.hide()
            return

        displayed = [
            stage for stage in capture.stages[:32]
            if isinstance(stage, DecisionCaptureStage)
        ]
        if not displayed:
            self.operations_stage_chart.hide()
            return
        cap_ms = 86_400_000
        values = [
            min(stage.elapsed_ms, cap_ms)
            for stage in displayed
            if type(stage.elapsed_ms) is int and stage.elapsed_ms >= 0
        ]
        scale_max = max(values, default=0)
        caption = QLabel("階段耗時（相對於本次顯示最長階段；不代表總耗時或成功）")
        caption.setWordWrap(True)
        caption.setMinimumWidth(0)
        layout.addWidget(caption)
        for stage in displayed:
            name = self._safe_capture_code(stage.stage) or "未知"
            state = self._safe_capture_code(stage.state) or "未知"
            elapsed = stage.elapsed_ms
            valid = type(elapsed) is int and elapsed >= 0
            shown_elapsed = self._capture_elapsed_text(elapsed)
            extra = []
            error_type = self._safe_capture_code(stage.error_type)
            if error_type:
                extra.append(f"錯誤類型：{error_type}")
            status = f"｜{'；'.join(extra)}" if extra else ""
            row = QWidget(self.operations_stage_chart)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(6)
            label = QLabel(f"{name}｜{state}｜{shown_elapsed}{status}")
            label.setWordWrap(True)
            label.setMinimumWidth(0)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            row_layout.addWidget(label, 2)
            bar = QProgressBar(row)
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            if valid and scale_max > 0:
                bar.setValue(min(1000, min(elapsed, cap_ms) * 1000 // scale_max))
            else:
                bar.setValue(0)
            bar.setVisible(valid)
            row_layout.addWidget(bar, 1)
            layout.addWidget(row)
        if len(capture.stages) > 32:
            layout.addWidget(QLabel(f"另有 {len(capture.stages) - 32} 個階段未顯示。"))
        self.operations_stage_chart.show()

    def _on_scheduled_operation_selection_changed(self, current, _previous) -> None:
        self._selected_scheduled_operation_id = (
            current.data(Qt.UserRole) if current is not None else None
        )
        if current is None:
            self.operations_capture_detail_label.setText(
                "選取排程列以查看其唯讀終態；未提供終端讀回時狀態未知。"
            )
            self._render_decision_capture_stages(None)
            return
        job_id = current.data(Qt.UserRole)
        operation = self._scheduled_operations_by_job_id.get(job_id)
        if operation is None:
            self.operations_capture_detail_label.setText(
                "此排程列的唯讀終態尚未取得。"
            )
            self._render_decision_capture_stages(None)
            return
        self.operations_capture_detail_label.setText(
            self._render_decision_capture_status(operation)
        )
        self._render_decision_capture_stages(operation)

    def _render_scheduled_operations(self, _index: int = -1) -> None:
        """依選取狀態純呈現已載入 DTO，並維持仍可見的原選取。"""
        selected = self.operations_list.currentItem()
        selected_id = selected.data(Qt.UserRole) if selected is not None else None
        filter_state = self.operations_state_filter.currentData()
        visible_operations = tuple(
            operation
            for operation in self._scheduled_operations
            if filter_state == "all" or operation.state == filter_state
        )

        self.operations_list.blockSignals(True)
        try:
            self.operations_list.clear()
            selected_item = None
            for operation in visible_operations:
                state_label = (
                    OPERATION_STATE_LABELS.get(operation.state, "未知")
                    if operation.read_state == "observed" else "來源未確認"
                )
                updated_text = (
                    operation.updated_at.astimezone().strftime("%Y-%m-%d %H:%M")
                    if operation.updated_at is not None
                    else "未知"
                )
                observed_icons = {"operational": "●", "guarded": "◈", "attention": "▲"}
                state_icon = observed_icons.get(operation.state, "○") if operation.read_state == "observed" else "○"
                item = QListWidgetItem(
                    f"{state_icon} {operation.label}｜{state_label}｜觀測時間：{updated_text}"
                )
                item.setForeground(
                    QColor(self._scheduled_operation_status_color(operation))
                )
                item.setData(Qt.UserRole, operation.job_id)
                item.setToolTip(
                    "\n".join(
                        (
                            f"job: {operation.job_id}",
                            f"state: {operation.state}",
                            f"raw_status: {operation.raw_status}",
                            f"lane: {operation.lane}",
                            f"read_state: {operation.read_state}",
                            f"timestamp_source: {operation.observed_at_source}",
                            f"source: {operation.source_path}",
                            f"diagnostic: {operation.diagnostic or 'none'}",
                        )
                    )
                )
                self.operations_list.addItem(item)
                if operation.job_id == selected_id:
                    selected_item = item
            if selected_item is not None:
                self.operations_list.setCurrentItem(selected_item)
        finally:
            self.operations_list.blockSignals(False)

        total_count = len(self._scheduled_operations)
        visible_count = len(visible_operations)
        has_rows = total_count > 0
        if hasattr(self, "operations_empty_label"):
            self.operations_empty_label.setVisible(not has_rows)
            self.operations_list.setVisible(has_rows)
        self.operations_summary_label.setText(
            f"{self._operations_overall_summary}｜目前顯示 {visible_count}/{total_count} 項"
        )
        if selected_item is not None:
            self._selected_scheduled_operation_id = selected_id
            # 清表與重選期間暫停 Qt 訊號；須用本次 DTO 重畫選列終態。
            self._on_scheduled_operation_selection_changed(selected_item, None)
        elif selected_id is not None:
            self._selected_scheduled_operation_id = None
            self._on_scheduled_operation_selection_changed(None, None)
        else:
            self._on_scheduled_operation_selection_changed(None, None)
        if visible_count == 0:
            empty_item = QListWidgetItem("此狀態沒有符合的營運工作。")
            empty_item.setFlags(Qt.NoItemFlags)
            self.operations_list.addItem(empty_item)
        target_rows = max(5, min(max(1, visible_count), 12))
        self.operations_list.setVerticalScrollBarPolicy(
            Qt.ScrollBarAlwaysOff if 0 < visible_count <= 12 else Qt.ScrollBarAsNeeded
        )
        ensure_visible_rows(self.operations_list, target_rows)

    @staticmethod
    def _scheduled_operation_status_color(
        operation: ScheduledOperationStatusDTO,
    ) -> str:
        """以共用狀態色輔助掃讀；文字狀態仍是判讀依據。"""

        if operation.read_state != "observed":
            return MIDNIGHT_ANALYST.text_muted
        return {
            "operational": MIDNIGHT_ANALYST.status_success,
            "guarded": MIDNIGHT_ANALYST.status_info,
            "attention": MIDNIGHT_ANALYST.status_warning,
            "unavailable": MIDNIGHT_ANALYST.text_muted,
        }.get(operation.state, MIDNIGHT_ANALYST.accent_warm)

    def _render_scheduled_operations_distribution(self, observed_at: datetime) -> None:
        """摘要單一已載入快照；未確認來源不計入任何已觀測狀態。"""
        self._clear_scheduled_operations_distribution_bar()
        labels = {
            "operational": ("正常", MIDNIGHT_ANALYST.accent),
            "guarded": ("安全邊界中", MIDNIGHT_ANALYST.info),
            "attention": ("需要注意", MIDNIGHT_ANALYST.warning),
            "unavailable": ("無法判定", MIDNIGHT_ANALYST.text_muted),
            "source_unconfirmed": ("來源未確認", MIDNIGHT_ANALYST.border),
            "unknown": ("未知狀態", MIDNIGHT_ANALYST.accent_warm),
        }
        counts = {key: 0 for key in labels}
        for operation in self._scheduled_operations:
            if operation.read_state != "observed":
                counts["source_unconfirmed"] += 1
            elif operation.state in {
                "operational", "guarded", "attention", "unavailable"
            }:
                counts[operation.state] += 1
            else:
                counts["unknown"] += 1

        parts = [f"{labels[key][0]} {counts[key]}" for key in labels]
        total_count = len(self._scheduled_operations)
        if observed_at.tzinfo is not None and observed_at.utcoffset() is not None:
            read_time = observed_at.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        else:
            read_time = "未知（時間未含時區）"
        self.operations_distribution_label.setText(
            "本次已保存狀態快照（非排程器執行紀錄）："
            + "｜".join(parts)
            + f"｜共 {total_count} 項｜本頁讀取時間：{read_time}"
        )
        if total_count == 0:
            self.operations_distribution_bar.hide()
            return

        for key, (label, color) in labels.items():
            count = counts[key]
            if count <= 0:
                continue
            segment = QFrame(self.operations_distribution_bar)
            segment.setObjectName(f"operationsDistributionSegment_{key}")
            segment.setAccessibleName(f"{label} {count}")
            segment.setProperty("count", count)
            segment.setFixedHeight(8)
            segment.setStyleSheet(f"background-color: {color}; border: 0px;")
            self.operations_distribution_bar_layout.addWidget(
                segment, max(1, count * 1000 // total_count)
            )
            self._operations_distribution_segment_widgets.append(segment)
        self.operations_distribution_bar.show()

    def _clear_scheduled_operations_distribution_bar(self) -> None:
        layout = self.operations_distribution_bar_layout
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget() if item is not None else None
            del item
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._operations_distribution_segment_widgets.clear()

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt override
        """窄版把治理雙欄改成單欄，避免文字被切在 viewport 外。"""

        super().resizeEvent(event)
        splitter = getattr(self, "main_splitter", None)
        if splitter is None:
            return

        desired_orientation = Qt.Vertical if self.width() < 720 else Qt.Horizontal
        if hasattr(self, "_pinned_impact_layout"):
            pinned_dir = QBoxLayout.TopToBottom if self.width() < 720 else QBoxLayout.LeftToRight
            if self._pinned_impact_layout.direction() != pinned_dir:
                self._pinned_impact_layout.setDirection(pinned_dir)
        if hasattr(self, "_runtime_hero_layout"):
            hero_dir = QBoxLayout.TopToBottom if self.width() < 720 else QBoxLayout.LeftToRight
            if self._runtime_hero_layout.direction() != hero_dir:
                self._runtime_hero_layout.setDirection(hero_dir)
        if splitter.orientation() != desired_orientation:
            splitter.setOrientation(desired_orientation)
            splitter.updateGeometry()

    def _set_task_status_tone(self, level: str) -> None:
        colors = {
            "info": (MIDNIGHT_ANALYST.status_info, "#0b1c27"),
            "success": (MIDNIGHT_ANALYST.status_success, "#0b2624"),
            "warning": (MIDNIGHT_ANALYST.status_warning, "#221a10"),
            "error": (MIDNIGHT_ANALYST.status_error, "#27162d"),
        }
        color, background = colors.get(level, colors["warning"])
        self.status_label.setProperty("statusLevel", level)
        self.status_label.setStyleSheet(
            f"color: {color}; background: {background}; "
            f"border-left: 3px solid {color}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; "
            "font-weight: bold; font-size: 14px; padding: 5px 8px;"
        )

    @Slot(RuntimeStateSnapshotDTO)
    def on_state_updated(self, dto: RuntimeStateSnapshotDTO) -> None:
        """Pure rendering slot for State Snapshot DTO"""
        objective = dto.task_objective
        if not objective or objective == "No task assigned":
            objective = "尚未指派治理任務"
        status = (
            STATE_LABELS[dto.task_status]
            if dto.task_read_state == "observed" and dto.task_status in STATE_LABELS
            else "未知（來源未確認）"
        )
        self.objective_label.setText(f"目前治理目標：{objective}")
        self.status_label.setText(f"任務流程狀態：{status}")
        task_status_level = (
            {
                "IDLE": "info",
                "DISPATCHED": "info",
                "THINKING": "info",
                "VALIDATING": "info",
                "APPROVED": "success",
                "ERROR": "error",
                "RECOVERY": "warning",
                "HALTED": "error",
            }.get(dto.task_status, "warning")
            if dto.task_read_state == "observed" and dto.task_status in STATE_LABELS
            else "warning"
        )
        self._set_task_status_tone(task_status_level)
        self.status_label.setToolTip(
            f"task_read_state: {dto.task_read_state}\n"
            f"raw_status: {dto.raw_task_status or dto.task_status}\n"
            + "\n".join(dto.diagnostics)
        )

        ctx_text = "目前上下文檔案：\n" + "\n".join(dto.active_context_files)
        if dto.context_read_state != "observed":
            ctx_text += "\n上下文來源未確認，不能視為已載入。"
        self.context_text.setText(ctx_text)
        self.context_text.setToolTip("\n".join(dto.diagnostics))
        self._user_observations["task"] = (
            f"任務流程：{status}；不代表日常資料更新成功。"
            if dto.task_read_state == "observed" and dto.task_status in STATE_LABELS
            else "任務流程：未知，來源未確認；不能視為正常。"
        )
        self._refresh_user_summary()

    @Slot(RuntimeHealthSnapshotDTO)
    def on_health_updated(self, dto: RuntimeHealthSnapshotDTO) -> None:
        """Pure rendering slot for Health Analytics DTO"""
        if dto.observation_scope != "current" or dto.event_log_read_state != "observed":
            self._user_observations["governance"] = "治理任務：目前狀態未知，歷史或無法讀取的事件不能證明目前健康。"
        elif not dto.is_healthy or dto.current_state.value in {"ERROR", "HALTED"} or dto.consecutive_failures >= 3 or dto.rejection_rate >= 0.5:
            self._user_observations["governance"] = "治理任務：需要處理；日常資料、推薦與持倉須分開檢查。"
        else:
            self._user_observations["governance"] = "治理任務：已取得目前觀測；不代表日常工作成功。"
        self._refresh_user_summary()
        if dto.observation_scope != "current" or dto.event_log_read_state != "observed":
            effective_dto = dto
            if dto.observation_scope == "current":
                effective_dto = replace(dto, observation_scope=(
                    "event_log_degraded" if dto.event_log_read_state == "degraded" else "event_log_unreadable"
                ))
            self._render_noncurrent_governance_health(effective_dto)
            return

        state_value = dto.current_state.value
        state_label = STATE_LABELS.get(state_value, state_value)
        high_risk = (
            state_value in {"ERROR", "HALTED"}
            or dto.rejection_rate >= 0.5
            or dto.consecutive_failures >= 3
            or not dto.is_healthy
        )
        state_color = (
            MIDNIGHT_ANALYST.status_error
            if high_risk
            else MIDNIGHT_ANALYST.status_success
        )
        self.health_state_label.setText(f"整體治理狀態：<font color='{state_color}'>{state_label}</font>")
        self.health_state_label.setStyleSheet("font-weight: bold;" if high_risk else "")

        rate_pct = dto.rejection_rate * 100
        trend_arrow = "↑" if dto.rejection_rate_trend == "UP" else ("↓" if dto.rejection_rate_trend == "DOWN" else "→")
        self.rejection_rate_label.setText(
            f"驗證拒絕率：{rate_pct:.1f}%（{trend_arrow}）｜連續失敗次數：{dto.consecutive_failures}"
            + (f"｜未來時間事件：{dto.future_event_count}" if dto.future_event_count else "")
            + self._event_log_read_suffix(dto)
        )
        self.health_scope_note_label.setText(
            DEFAULT_HEALTH_SCOPE_NOTE + self._event_log_read_note(dto)
        )

        if dto.last_critical_violation:
            msg = self._localize_message(dto.last_critical_violation.human_readable_message)
            self.last_violation_label.setText(f"最近重大違規：{msg}")
            self.last_violation_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.status_error}; font-weight: bold;"
            )
        else:
            self.last_violation_label.setText("最近重大違規：無")
            self.last_violation_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary};"
            )

    @Slot(ScheduledOperationsSnapshotDTO)
    def on_scheduled_operations_updated(self, dto: ScheduledOperationsSnapshotDTO) -> None:
        """純渲染已保存的日常營運狀態；不呼叫排程或資料更新。"""
        overall_label = OPERATION_STATE_LABELS.get(dto.overall_state, "未知")
        if any(operation.read_state != "observed" for operation in dto.operations):
            overall_label = "來源未確認，不能判定正常"
        elif not dto.operations or any(operation.state not in OPERATION_STATE_LABELS or operation.state == "unavailable" for operation in dto.operations):
            overall_label = "部分工作狀態未知"
        observed_success_times = [
            op.updated_at.astimezone()
            for op in dto.operations
            if op.read_state == "observed"
            and op.state in {"operational", "guarded"}
            and op.updated_at is not None
        ]
        if observed_success_times:
            self._last_success_time_text = max(observed_success_times).strftime("%Y-%m-%d %H:%M")
        elif any(op.read_state != "observed" for op in dto.operations):
            self._last_success_time_text = "未知（來源未確認）"
        else:
            self._last_success_time_text = "未知（此頁來源未提供成功完成日期）"

        affected_labels = [
            op.label
            for op in dto.operations
            if op.read_state != "observed" or op.state in {"attention", "unavailable"}
        ]
        if not dto.operations:
            self._affected_features_text = "尚未讀取日常工作（無法確認就緒狀態）"
        elif affected_labels:
            preview = "、".join(affected_labels[:3])
            extra = f" 等 {len(affected_labels)} 項" if len(affected_labels) > 3 else ""
            self._affected_features_text = f"{preview}{extra}（來源未確認或需注意）"
        else:
            self._affected_features_text = f"核心日常排程皆已就緒（{dto.core_ready_count}/{dto.core_job_count}）"

        self._user_observations["operations"] = (
            f"日常工作：{overall_label}（已保存結果）；不證明排程已啟動或今日資料已齊全。"
        )
        self._refresh_user_summary()
        self._operations_overall_summary = (
            f"日常營運：{overall_label}｜核心工作已就緒 "
            f"{dto.core_ready_count}/{dto.core_job_count}"
        )
        selected = self.operations_list.currentItem()
        selected_id = selected.data(Qt.UserRole) if selected is not None else None
        if selected_id is None:
            selected_id = getattr(self, "_selected_scheduled_operation_id", None)
        self._selected_scheduled_operation_id = selected_id
        self._scheduled_operations = tuple(dto.operations)
        self._scheduled_operations_by_job_id = {
            operation.job_id: operation for operation in dto.operations
        }
        self._render_scheduled_operations_distribution(dto.observed_at)
        self._render_scheduled_operations()
        self.operations_raw_text.setPlainText("\n\n".join(
            f"{operation.label}\njob: {operation.job_id}\nraw_status: {operation.raw_status}\n"
            f"lane: {operation.lane}\nread_state: {operation.read_state}\n"
            f"timestamp_source: {operation.observed_at_source}\nsource: {operation.source_path}\n"
            f"diagnostic: {operation.diagnostic or 'none'}"
            for operation in dto.operations
        ))

    @Slot(EnvironmentReadinessSnapshotDTO)
    def on_environment_readiness_updated(
        self,
        dto: EnvironmentReadinessSnapshotDTO,
    ) -> None:
        """純渲染正式路徑能力；不在 UI 嘗試建立或修復任何路徑。"""
        state_label = ENVIRONMENT_STATE_LABELS.get(dto.overall_state, dto.overall_state)
        self._user_observations["environment"] = (
            f"資料與保存位置：{state_label}；可讀提示不保證更新或保存一定成功。"
            if dto.overall_state in ENVIRONMENT_STATE_LABELS
            else "資料與保存位置：未知，不能判定可讀或可寫。"
        )
        self._refresh_user_summary()
        ready_count = sum(item.status in {"ready", "ready_to_create"} for item in dto.paths)
        self.environment_summary_label.setText(
            f"路徑能力：{state_label}｜可用或待建立 {ready_count}/{len(dto.paths)}"
        )
        probe_text = dto.write_probe.replace("_", " / ")
        self.environment_detail_label.setText(
            "只讀取既有路徑與 os.access hint；若已有 logger／Registry 檔案，另嘗試開啟寫入 handle（不寫入內容）；不建立目錄、不建立 probe 檔、不初始化 SQLite。"
            + (f"\nWrite probe：{probe_text}。" if dto.write_probe else "")
            + (f"\n診斷：{'、'.join(dto.diagnostics)}" if dto.diagnostics else "")
        )
        selected = self.environment_list.currentItem()
        selected_key = selected.data(Qt.UserRole) if selected is not None else None
        self.environment_list.clear()
        for path_status in dto.paths:
            status_label = ENVIRONMENT_PATH_STATE_LABELS.get(
                path_status.status,
                path_status.status,
            )
            readable = "是" if path_status.readable else "否"
            writable = (
                "未知"
                if path_status.writable is None
                else ("是" if path_status.writable else "否")
            )
            item = QListWidgetItem(
                f"{path_status.label}｜{status_label}｜讀 {readable}｜寫 {writable}"
            )
            item.setData(Qt.UserRole, path_status.key)
            item.setToolTip(
                "\n".join(
                    (
                        f"path: {path_status.path}",
                        f"kind: {path_status.kind}",
                        f"exists: {path_status.exists}",
                        f"parent_exists: {path_status.parent_exists}",
                        f"requires_write: {path_status.requires_write}",
                        f"diagnostic: {path_status.diagnostic or 'none'}",
                    )
                )
            )
            self.environment_list.addItem(item)
            if path_status.key == selected_key:
                self.environment_list.setCurrentItem(item)

    def _render_noncurrent_governance_health(
        self,
        dto: RuntimeHealthSnapshotDTO,
    ) -> None:
        if dto.observation_scope == "historical_only":
            state_label = "僅有歷史治理事件"
            detail = "目前未觀測到活躍治理 Runtime；歷史事件不能用來判定今天的營運狀態。"
        elif dto.observation_scope == "timestamp_invalid":
            state_label = "治理事件時間無法解析"
            detail = "治理事件缺少可信時間，不能用來判定目前狀態。"
        elif dto.observation_scope == "timestamp_future":
            state_label = "治理事件時間在未來"
            detail = "治理事件時間超出可接受時鐘誤差，不能用來判定目前狀態。"
        elif dto.observation_scope == "event_log_unreadable":
            state_label = "治理事件檔無法讀取"
            detail = "事件檔無法讀取，不能把它解讀為沒有治理事件或目前健康。"
        elif dto.observation_scope == "event_log_degraded":
            state_label = "治理事件檔部分無法解析"
            detail = "事件檔含無法解析的資料，不能據此宣稱治理 Runtime 健康。"
        else:
            state_label = "尚無治理事件"
            detail = "尚未觀測到治理 Runtime 事件。"
        self.health_state_label.setText(f"整體治理狀態：{state_label}")
        self.health_state_label.setStyleSheet("font-weight: bold;")
        self.rejection_rate_label.setText(
            f"歷史事件：{dto.historical_event_count}｜時間無法解析：{dto.timestamp_invalid_count}"
            f"｜未來時間：{dto.future_event_count}"
            + self._event_log_read_suffix(dto)
        )
        self.health_scope_note_label.setText(detail + self._event_log_read_note(dto))
        if dto.last_critical_violation:
            message = self._localize_message(dto.last_critical_violation.human_readable_message)
            self.last_violation_label.setText(f"最近歷史重大違規：{message}")
        else:
            self.last_violation_label.setText("最近歷史重大違規：無")
        historical = dto.observation_scope == "historical_only"
        color = (
            MIDNIGHT_ANALYST.status_info
            if historical
            else MIDNIGHT_ANALYST.text_secondary
        )
        self.last_violation_label.setStyleSheet(f"color: {color};")

    @Slot(RuntimeEventDTO)
    def on_event_received(self, dto: RuntimeEventDTO) -> None:
        """Pure rendering slot for appending event logs"""
        self.event_empty_state.hide()
        time_str = dto.timestamp.strftime("%H:%M:%S") if dto.timestamp is not None else "時間未知"
        severity_label = SEVERITY_LABELS.get(dto.severity.value, dto.severity.value)
        event_label = EVENT_LABELS.get(dto.event_type, dto.event_type)
        message = self._localize_message(dto.human_readable_message)
        item_text = f"[{time_str}] {severity_label}｜{dto.actor}｜{event_label}：{message}"

        item = QListWidgetItem(item_text)
        item.setToolTip(
            f"raw event_type: {dto.event_type}\n"
            f"raw timestamp: {dto.timestamp_raw or 'missing'}\n"
            f"payload: {dto.payload_preview}\n"
            f"message: {dto.human_readable_message}"
        )
        self.event_list.addItem(item)
        while self.event_list.count() > MAX_RENDERED_RUNTIME_EVENTS:
            self.event_list.takeItem(0)
        if not self._event_scroll_timer.isActive():
            self._event_scroll_timer.start()

    @Slot(object)
    def on_a0_dashboard_updated(self, dto: A0DashboardSnapshotDTO) -> None:
        self.a0_dashboard_widget.render_snapshot(dto)

    def _scroll_event_list_to_bottom(self) -> None:
        self.event_list.scrollToBottom()

    def _localize_message(self, message: str) -> str:
        localized = str(message or "")
        for raw, label in ERROR_LABELS.items():
            localized = localized.replace(raw, label)
        return localized

    @staticmethod
    def _event_log_read_suffix(dto: RuntimeHealthSnapshotDTO) -> str:
        if dto.event_log_read_state == "observed":
            return ""
        label = EVENT_LOG_READ_STATE_LABELS.get(
            dto.event_log_read_state,
            dto.event_log_read_state,
        )
        return f"｜事件檔：{label}"

    @staticmethod
    def _event_log_read_note(dto: RuntimeHealthSnapshotDTO) -> str:
        if dto.event_log_read_state == "observed":
            return ""
        detail = f" 事件檔讀取狀態：{dto.event_log_read_state}。"
        if dto.event_log_diagnostic:
            detail += f" 診斷：{dto.event_log_diagnostic}。"
        return detail
