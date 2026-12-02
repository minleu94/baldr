"""沿明確選取的已保存帳本瀏覽與另存研究配置假設。"""

from __future__ import annotations

import re
import sqlite3
from typing import Any

from PySide6.QtCore import QSignalBlocker, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app_module.portfolio_allocation_dtos import AllocationWeightContract
from app_module.portfolio_research_scenario_repository import SavedPortfolioResearchScenario
from app_module.portfolio_research_scenario_service import PortfolioResearchScenarioComparison
from app_module.portfolio_research_scenario_workspace import PortfolioResearchScenarioWorkspace
from app_module.portfolio_research_registry import ScenarioRegistryEntry, ScenarioRegistrySelection
from app_module.portfolio_research_initial_source import (
    InitialPortfolioResearchCandidate,
    InitialPortfolioResearchCatalogue,
    InitialPortfolioResearchSelection,
    InitialPortfolioAccountCatalogue,
    InitialPortfolioAccountIdentity,
)
from ui_qt.workers.task_worker import TaskWorker
from ui_qt.widgets.layout_helpers import ensure_visible_rows
from ui_qt.widgets.portfolio_bars import PortfolioWeightChart
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


class PortfolioResearchScenarioWidget(QWidget):
    """必須明選帳種、portfolio 與 artifact；只沿 frozen workspace 讀寫。"""

    stockResearchRequested = Signal(str)
    accountContextSelected = Signal(object)

    def __init__(
        self,
        workspace: PortfolioResearchScenarioWorkspace | None,
        disabled_reason: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.workspace = workspace
        self.disabled_reason = disabled_reason
        self._generation = 0
        self._worker: TaskWorker | None = None
        self._worker_action: str | None = None
        self._worker_generation = 0
        self._pending: tuple[int, str, tuple[Any, ...]] | None = None
        self._closing = False
        self._updating_artifact_combo = False
        self._updating_initial_source_combo = False
        self._current_saved: SavedPortfolioResearchScenario | None = None
        self._current_artifact_id = ""
        self._preview_comparison: PortfolioResearchScenarioComparison | None = None
        self._registry_register_expected: SavedPortfolioResearchScenario | None = None
        self._registry_open_selection: ScenarioRegistrySelection | None = None
        self._initial_catalogue: InitialPortfolioResearchCatalogue | None = None
        self._applying_initial_account = False
        self._initial_preview: PortfolioResearchScenarioComparison | None = None
        self._initial_preview_selection: InitialPortfolioResearchSelection | None = None
        self._initial_preview_symbols: tuple[str, ...] = ()
        self._target_symbols: tuple[str, ...] = ()
        self.target_spinboxes: dict[str, QSpinBox] = {}
        self._saved_option_labels: dict[str, str] = {}

        layout = QVBoxLayout(self)
        self.saved_research_panel = CollapsibleSectionPanel("開啟已保存研究", parent=self)
        identity_group = QWidget(self.saved_research_panel)
        identity_layout = QFormLayout(identity_group)
        identity_layout.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.account_kind_combo = QComboBox(identity_group)
        self.account_kind_combo.addItem("請選帳種", None)
        for kind in ("manual", "user_declared", "paper"):
            self.account_kind_combo.addItem(kind, kind)
        self.account_kind_combo.currentIndexChanged.connect(self._on_identity_changed)
        identity_layout.addRow("帳種", self.account_kind_combo)

        self.portfolio_id_edit = QLineEdit(identity_group)
        self.portfolio_id_edit.setPlaceholderText("請輸入 exact portfolio_id")
        self.portfolio_id_edit.textChanged.connect(self._on_identity_changed)
        identity_layout.addRow("Portfolio ID", self.portfolio_id_edit)

        saved_controls = QHBoxLayout()
        self.load_saved_button = QPushButton("載入已保存情境", identity_group)
        self.load_saved_button.clicked.connect(self.load_saved)
        saved_controls.addWidget(self.load_saved_button)
        self.saved_artifact_combo = QComboBox(identity_group)
        self.saved_artifact_combo.setAccessibleName("已保存情境 artifact ID")
        self.saved_artifact_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.saved_artifact_combo.setMinimumContentsLength(12)
        self.saved_artifact_combo.addItem("請選擇已保存研究", None)
        self.saved_artifact_combo.currentIndexChanged.connect(self._on_artifact_selection_changed)
        saved_controls.addWidget(self.saved_artifact_combo, 1)
        self.open_button = QPushButton("開啟所選", identity_group)
        self.open_button.clicked.connect(self.open_selected)
        saved_controls.addWidget(self.open_button)
        self.register_button = QPushButton("登錄研究紀錄", identity_group)
        self.register_button.clicked.connect(self.register_current_saved)
        identity_layout.addRow("已保存情境", saved_controls)
        archive_actions = QHBoxLayout()
        self.copy_artifact_button = QPushButton("複製識別碼", identity_group)
        self.copy_artifact_button.clicked.connect(self._copy_selected_artifact_id)
        archive_actions.addWidget(self.copy_artifact_button)
        archive_actions.addStretch()
        identity_layout.addRow(archive_actions)
        self.saved_research_panel.content_layout.addWidget(identity_group)
        layout.addWidget(self.saved_research_panel)

        self.initial_research_panel = CollapsibleSectionPanel("新建研究", collapsed=True, parent=self)
        initial_group = QWidget(self.initial_research_panel)
        initial_layout = QFormLayout(initial_group)
        initial_layout.setRowWrapPolicy(QFormLayout.WrapLongRows)
        account_controls = QHBoxLayout()
        self.load_initial_accounts_button = QPushButton("找出已核策略帳", initial_group)
        self.load_initial_accounts_button.clicked.connect(self.load_initial_accounts)
        account_controls.addWidget(self.load_initial_accounts_button)
        self.initial_account_combo = QComboBox(initial_group)
        self.initial_account_combo.setAccessibleName("初次研究已核策略帳選擇")
        self.initial_account_combo.addItem("請先找出帳戶，再明確選一筆", None)
        self.initial_account_combo.currentIndexChanged.connect(self._on_initial_account_changed)
        account_controls.addWidget(self.initial_account_combo, 1)
        initial_layout.addRow("步驟 1｜選策略帳", account_controls)
        account_hint = QLabel(
            "選帳戶只會帶入下面三個識別碼；仍須選同日 Health 收據並完成精確重核。"
            "沒有帳戶時可手動輸入完整識別碼。", initial_group,
        )
        account_hint.setWordWrap(True)
        initial_layout.addRow(account_hint)
        self.initial_strategy_id_edit = QLineEdit(initial_group)
        self.initial_strategy_id_edit.setPlaceholderText("請明確輸入 strategy_id")
        self.initial_strategy_id_edit.textChanged.connect(self._on_initial_identity_changed)
        initial_layout.addRow("Strategy ID", self.initial_strategy_id_edit)
        self.initial_strategy_version_edit = QLineEdit(initial_group)
        self.initial_strategy_version_edit.setPlaceholderText("請明確輸入 strategy_version_id")
        self.initial_strategy_version_edit.textChanged.connect(self._on_initial_identity_changed)
        initial_layout.addRow("Strategy version", self.initial_strategy_version_edit)
        self.initial_namespace_edit = QLineEdit(initial_group)
        self.initial_namespace_edit.setPlaceholderText("請明確輸入 paper account namespace")
        self.initial_namespace_edit.textChanged.connect(self._on_initial_identity_changed)
        initial_layout.addRow("Paper namespace", self.initial_namespace_edit)

        self.load_initial_sources_button = QPushButton("載入成對來源候選", initial_group)
        self.load_initial_sources_button.clicked.connect(self.load_initial_sources)
        initial_layout.addRow("步驟 2｜核成對來源", self.load_initial_sources_button)
        self.initial_source_combo = QComboBox(initial_group)
        self.initial_source_combo.setAccessibleName("初次研究成對來源選擇")
        self.initial_source_combo.addItem("請先載入並明確選擇來源", None)
        self.initial_source_combo.currentIndexChanged.connect(self._on_initial_source_changed)
        initial_layout.addRow("成對來源候選", self.initial_source_combo)

        self.initial_candidate_symbols_edit = QLineEdit(initial_group)
        self.initial_candidate_symbols_edit.setPlaceholderText("輸入原帳本已持有且有同源 Health／行情的股票")
        self.initial_candidate_symbols_edit.textChanged.connect(self._on_initial_candidates_changed)
        candidate_controls = QHBoxLayout()
        self.initial_use_account_positions_check = QCheckBox("使用所選帳本全部持股", initial_group)
        self.initial_use_account_positions_check.setToolTip(
            "比較時從所選 exact checkpoint 帶入持股；每檔仍須通過同日 Health 與行情核驗。"
        )
        self.initial_use_account_positions_check.toggled.connect(self._on_initial_use_account_positions_changed)
        candidate_controls.addWidget(self.initial_use_account_positions_check)
        candidate_controls.addWidget(self.initial_candidate_symbols_edit, 1)
        initial_layout.addRow("步驟 3｜候選股票", candidate_controls)
        initial_buttons = QHBoxLayout()
        self.initial_compare_button = QPushButton("比較初次研究情境", initial_group)
        self.initial_compare_button.clicked.connect(self.compare_initial)
        initial_buttons.addWidget(self.initial_compare_button)
        self.initial_save_button = QPushButton("另存初次研究結果", initial_group)
        self.initial_save_button.clicked.connect(self.save_initial)
        initial_buttons.addWidget(self.initial_save_button)
        self.send_account_context_button = QPushButton(
            "傳至 Workbench 顯示帳戶背景", initial_group
        )
        self.send_account_context_button.setToolTip(
            "只傳送目前明選且已核驗的 Paper snapshot 供背景顯示；不接入 Advice、"
            "不建立風險預算，也不代表來源或 Gate 已獲接受。"
        )
        self.send_account_context_button.clicked.connect(
            self._send_initial_account_context
        )
        self.send_account_context_button.hide()
        initial_buttons.addWidget(self.send_account_context_button)
        initial_layout.addRow("步驟 4／5｜比較、保存", initial_buttons)
        self.initial_sources_status_label = QLabel(
            "未載入成對來源；請明確選擇策略、版本與帳本 namespace，再選全部持股或輸入股票代碼。",
            initial_group,
        )
        self.initial_sources_status_label.setWordWrap(True)
        self.initial_sources_status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.initial_sources_status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.initial_sources_status_label.setAccessibleName("初次來源選擇與比較狀態")
        initial_layout.addRow(self.initial_sources_status_label)
        self.initial_research_panel.content_layout.addWidget(initial_group)
        layout.addWidget(self.initial_research_panel)

        self.status_label = QLabel(
            disabled_reason or "尚未載入情境；不會自動選取或套用 latest。", self
        )
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setAccessibleName("人選研究情境狀態")
        layout.addWidget(self.status_label)
        self.scope_notice_label = QLabel(
            "依已保存情境事實重研究；原時鐘不變，不代表今日帳本或重新核驗來源，不下單。",
            self,
        )
        self.scope_notice_label.setWordWrap(True)
        self.scope_notice_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.scope_notice_label)

        self.account_summary_label = QLabel("尚無已開啟帳本。", self)
        self.account_summary_label.setWordWrap(True)
        self.account_summary_label.setTextFormat(Qt.TextFormat.PlainText)
        self.account_summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.account_summary_label.setAccessibleName("已保存帳本來源與時鐘")
        self.original_account_panel = CollapsibleSectionPanel("原帳戶及來源", collapsed=True, parent=self)
        self.original_account_panel.content_layout.addWidget(self.account_summary_label)
        self.valuation_summary_label = QLabel("精確現金與 NAV 尚未載入。", self)
        self.valuation_summary_label.setWordWrap(True)
        self.valuation_summary_label.setTextFormat(Qt.TextFormat.PlainText)
        self.valuation_summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.valuation_summary_label.setAccessibleName("已保存帳本精確估值")
        layout.addWidget(self.valuation_summary_label)

        self.positions_table = QTableWidget(0, 4, self)
        self.positions_table.setHorizontalHeaderLabels(("股票代碼", "原股數", "原標記價格", "原市場價值"))
        self.positions_table.setAccessibleName("已保存帳本原持倉")
        self.positions_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.original_account_panel.content_layout.addWidget(self.positions_table)
        ensure_visible_rows(self.positions_table, 5)

        self._chart_comparison: PortfolioResearchScenarioComparison | None = None
        self.scenario_weight_selector = QComboBox(self)
        self.scenario_weight_selector.setAccessibleName("要顯示的配置情境")
        self.scenario_weight_selector.currentIndexChanged.connect(self._render_weight_chart)
        layout.addWidget(self.scenario_weight_selector)
        self.scenario_weight_chart = PortfolioWeightChart(
            "原帳與情境目標", "橫條為情境請求，短線為原帳權重", self,
        )
        self.scenario_weight_chart.set_rows([], empty="開啟原封存後顯示情境權重。")
        layout.addWidget(self.scenario_weight_chart)

        self.target_panel = CollapsibleSectionPanel("編輯明示目標（整數 bp，含現金）", collapsed=True, parent=self)
        target_group = QWidget(self.target_panel)
        target_layout = QVBoxLayout(target_group)
        self.target_table = QTableWidget(0, 2, target_group)
        self.target_table.setHorizontalHeaderLabels(("股票代碼", "目標權重 bp"))
        self.target_table.setAccessibleName("人選研究明示目標權重")
        self.target_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        target_layout.addWidget(self.target_table)
        ensure_visible_rows(self.target_table, 5)
        cash_row = QHBoxLayout()
        cash_row.addWidget(QLabel("現金目標權重 bp", target_group))
        self.cash_weight_spin = QSpinBox(target_group)
        self.cash_weight_spin.setRange(0, 10000)
        self.cash_weight_spin.setKeyboardTracking(False)
        self.cash_weight_spin.valueChanged.connect(self._on_target_changed)
        cash_row.addWidget(self.cash_weight_spin)
        cash_row.addStretch(1)
        target_layout.addLayout(cash_row)
        self.target_status_label = QLabel("請先開啟一份已保存情境。", target_group)
        self.target_status_label.setWordWrap(True)
        self.target_status_label.setTextFormat(Qt.TextFormat.PlainText)
        target_layout.addWidget(self.target_status_label)
        target_actions = QHBoxLayout()
        self.compare_button = QPushButton("重新比較", target_group)
        self.compare_button.clicked.connect(self.compare_target)
        target_actions.addWidget(self.compare_button)
        self.save_button = QPushButton("另存研究假設", target_group)
        self.save_button.clicked.connect(self.save_target)
        target_actions.addWidget(self.save_button)
        target_layout.addLayout(target_actions)
        self.target_panel.content_layout.addWidget(target_group)

        self.scenario_table = QTableWidget(0, 11, self)
        self.scenario_table.setHorizontalHeaderLabels((
            "情境", "股票代碼／名稱", "請求 bp", "目標 bp", "現有 bp", "差額 bp",
            "可執行 bp", "可執行股數", "可執行金額", "估計成本", "診斷",
        ))
        self.scenario_table.setAccessibleName("已保存與新目標研究情境比較")
        self.scenario_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.scenario_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.scenario_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.scenario_table.itemSelectionChanged.connect(self._on_scenario_selection_changed)
        result_header = self.scenario_table.horizontalHeader()
        for visual_index, (column, width) in enumerate((
            (0, 86), (1, 118), (4, 81), (3, 81), (5, 81),
            (7, 95), (9, 92), (8, 96), (2, 81), (6, 90), (10, 200),
        )):
            result_header.moveSection(result_header.visualIndex(column), visual_index)
            self.scenario_table.setColumnWidth(column, width)
        layout.insertWidget(layout.indexOf(self.scenario_weight_selector), self.scenario_table, 1)
        ensure_visible_rows(self.scenario_table, 5)
        self.scenario_summary_label = QLabel("尚無情境出口與診斷。", self)
        self.scenario_summary_label.setWordWrap(True)
        self.scenario_summary_label.setTextFormat(Qt.TextFormat.PlainText)
        self.scenario_summary_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.scenario_summary_label.setAccessibleName("各情境風控與現金出口")
        layout.insertWidget(layout.indexOf(self.scenario_table), self.scenario_summary_label)

        action_row = QHBoxLayout()
        self.cancel_button = QPushButton("取消讀取／比較", self)
        self.cancel_button.clicked.connect(self.cancel_current_operation)
        action_row.addWidget(self.cancel_button)
        self.stock_research_button = QPushButton("開啟所選股票研究", self)
        self.stock_research_button.clicked.connect(self._open_selected_stock_research)
        action_row.addWidget(self.register_button)
        action_row.addWidget(self.stock_research_button)
        layout.addLayout(action_row)
        layout.addWidget(self.target_panel)
        layout.addWidget(self.original_account_panel)
        layout.addStretch(1)

        if disabled_reason and workspace is None:
            self.account_kind_combo.setEnabled(False)
            self.portfolio_id_edit.setEnabled(False)
        if workspace is None or not bool(getattr(workspace, "can_create_initial", False)):
            self.initial_sources_status_label.setText(
                disabled_reason or "初次策略／Health 來源尚未配置。"
            )
        elif not bool(getattr(workspace, "can_save", False)):
            self.initial_sources_status_label.setText(
                "初次來源可讀取與比較；目前資料路由唯讀，不能保存。"
            )
        self._sync_enabled()

    @property
    def current_comparison(self) -> PortfolioResearchScenarioComparison | None:
        """回傳目前預覽或原始 saved comparison，不暴露可變設定。"""

        if self._initial_preview is not None:
            return self._initial_preview
        if self._preview_comparison is not None:
            return self._preview_comparison
        return self._current_saved.comparison if self._current_saved is not None else None

    @property
    def current_artifact_id(self) -> str:
        """預覽仍綁原封存 ID；成功另存後才改為新 ID。"""

        return self._current_artifact_id

    def load_saved(self) -> None:
        identity = self._selected_identity()
        if identity is None:
            self.status_label.setText("請明確選取帳種並輸入 portfolio_id。")
            return
        if self.workspace is None:
            self.status_label.setText(self.disabled_reason or "研究情境 workspace 尚未配置。")
            return
        self._queue("list", identity)

    def load_initial_sources(self) -> None:
        if self._is_save_action(self._worker_action):
            return
        identity = self._selected_initial_identity()
        if identity is None:
            self.initial_sources_status_label.setText(
                "請明確輸入 strategy_id、strategy_version_id 與 paper account namespace。"
            )
            return
        if self.workspace is None or not bool(getattr(self.workspace, "can_create_initial", False)):
            self.initial_sources_status_label.setText(
                self.disabled_reason or "初次策略／Health 來源尚未配置。"
            )
            self._sync_enabled()
            return
        self._initial_catalogue = None
        self._clear_initial_preview()
        self._updating_initial_source_combo = True
        blocker = QSignalBlocker(self.initial_source_combo)
        self.initial_source_combo.clear()
        self.initial_source_combo.addItem("請明確選擇成對來源", None)
        del blocker
        self._updating_initial_source_combo = False
        self._queue("initial_list", identity)

    def load_initial_accounts(self) -> None:
        if self._is_save_action(self._worker_action):
            return
        if self.workspace is None or not bool(getattr(self.workspace, "can_create_initial", False)):
            self.initial_sources_status_label.setText(
                self.disabled_reason or "初次策略帳來源尚未配置。"
            )
            return
        self._queue("initial_accounts", ())

    def compare_initial(self) -> None:
        if self._is_save_action(self._worker_action):
            return
        selection = self._selected_initial_selection()
        symbols = self._initial_candidate_symbols()
        if selection is None:
            self.initial_sources_status_label.setText(
                "請先載入候選並明確選取同策略、同版本、同 namespace 的來源對。"
            )
            return
        if symbols is None:
            self.initial_sources_status_label.setText(
                "請勾選所選帳本全部持股，或輸入至少一個不重複的股票代碼；多檔以逗號分隔。"
            )
            return
        if self.workspace is None or not bool(getattr(self.workspace, "can_create_initial", False)):
            self.initial_sources_status_label.setText(
                self.disabled_reason or "初次策略／Health 來源尚未配置。"
            )
            self._sync_enabled()
            return

        # 共用結果表若仍顯示舊 artifact，不能讓新初次比較沿用該 artifact 身分下鑽。
        self._current_saved = None
        self._current_artifact_id = ""
        self._preview_comparison = None
        self._initial_preview = None
        self._initial_preview_selection = None
        self._initial_preview_symbols = ()
        self.send_account_context_button.hide()
        self._clear_artifact_ids()
        self._clear_display()
        self._queue("initial_compare", (selection, symbols, self.initial_use_account_positions_check.isChecked()))

    def save_initial(self) -> None:
        if self._is_save_action(self._worker_action):
            return
        if (
            self.workspace is None
            or not bool(getattr(self.workspace, "can_create_initial", False))
            or not bool(getattr(self.workspace, "can_save", False))
        ):
            self.initial_sources_status_label.setText(
                self.disabled_reason or "目前來源路由不可另存初次研究結果。"
            )
            self._sync_enabled()
            return
        selection = self._selected_initial_selection()
        symbols = self._initial_candidate_symbols()
        comparison = self._initial_preview
        if (
            selection is None
            or comparison is None
            or self._initial_preview_selection != selection
            or self._initial_preview_symbols != symbols
        ):
            self.initial_sources_status_label.setText(
                "來源或候選股票已變更；請重新比較後才能另存。"
            )
            self._sync_enabled()
            return
        self._queue("initial_save", (selection, comparison))

    def open_selected(self) -> None:
        identity = self._selected_identity()
        artifact_id = self.saved_artifact_combo.currentData()
        if identity is None or not isinstance(artifact_id, str) or not artifact_id:
            self.status_label.setText("請先載入清單，並明確選取 artifact ID。")
            return
        if self.workspace is None:
            self.status_label.setText(self.disabled_reason or "研究情境 workspace 尚未配置。")
            return
        self._queue("open", (artifact_id, *identity))

    def register_current_saved(self) -> None:
        """明確登錄目前 exact saved artifact；不隨保存自動寫入 Registry。"""

        if self._closing:
            return
        if self._is_save_action(self._worker_action):
            return
        identity = self._selected_identity()
        saved = self._current_saved
        if (
            self.workspace is None
            or not bool(getattr(self.workspace, "can_register", False))
        ):
            self.status_label.setText("目前 Registry 路由不可寫入；已保存情境仍可照常讀取。")
            self._sync_enabled()
            return
        if (
            saved is None
            or identity != (saved.comparison.account.account_kind, saved.comparison.account.portfolio_id)
            or self._current_artifact_id != saved.artifact_id
            or self.saved_artifact_combo.currentData() != saved.artifact_id
            or self._preview_comparison is not None
            or self._initial_preview is not None
        ):
            self.status_label.setText("請先 exact 開啟已保存情境；預覽不能登錄。")
            self._sync_enabled()
            return
        self._registry_register_expected = saved
        self._queue(
            "register",
            (saved.artifact_id, identity[0], identity[1]),
        )

    def open_registered(self, selection: ScenarioRegistrySelection) -> None:
        """沿 Registry 明確選取 exact 重開原 artifact，不建立或比較情境。"""

        if self._closing:
            self.status_label.setText("面板正在關閉；不再開啟 Registry 原件。")
            return
        if self._is_save_action(self._worker_action):
            self.status_label.setText("Registry 寫入作業進行中；完成前不可切換來源。")
            return
        if not isinstance(selection, ScenarioRegistrySelection):
            self.status_label.setText("Registry selection 型別不符；未開啟任何 artifact。")
            return
        if self.workspace is None or not callable(getattr(self.workspace, "open_registered", None)):
            self.status_label.setText(self.disabled_reason or "Registry exact reader 尚未配置。")
            return

        self._invalidate_pending_work()
        self._registry_open_selection = selection
        blockers = (
            QSignalBlocker(self.account_kind_combo),
            QSignalBlocker(self.portfolio_id_edit),
        )
        self.account_kind_combo.setCurrentIndex(
            self.account_kind_combo.findData(selection.account_kind)
        )
        self.portfolio_id_edit.setText(selection.portfolio_id)
        del blockers
        self._current_saved = None
        self._current_artifact_id = ""
        self._preview_comparison = None
        self._clear_artifact_ids()
        self._clear_display()
        self.status_label.setText(
            f"正在透過 Registry exact 重開明確選取的原件：{selection.record_id}……"
        )
        self._queue("registry_open", (selection,))

    def compare_target(self) -> None:
        identity = self._selected_identity()
        target = self._current_target_contract()
        if identity is None or self._current_saved is None or not self._current_artifact_id:
            self.status_label.setText("請先 exact 開啟一份已保存情境。")
            return
        if target is None:
            self.target_status_label.setText("各股票與現金權重合計必須正好為 10000 bp。")
            return
        if self.workspace is None:
            self.status_label.setText(self.disabled_reason or "研究情境 workspace 尚未配置。")
            return
        self._queue("compare", (self._current_artifact_id, *identity, target))

    def save_target(self) -> None:
        if self._is_save_action(self._worker_action):
            return
        if self.workspace is None or not self.workspace.can_save:
            self.status_label.setText("目前資料路由為唯讀；可查看與比較，不能另存。")
            self._sync_enabled()
            return
        if self._preview_comparison is None or self._current_saved is None:
            self.status_label.setText("請先比較明示 target，完成預覽後才能另存。")
            return
        identity = self._selected_identity()
        if identity is None:
            self.status_label.setText("目前帳本選取已失效，不能另存。")
            return
        self._queue("save", (self._current_artifact_id, self._preview_comparison, *identity))

    def restore_artifact(self, artifact_id: str, stock_code: str) -> bool:
        """只在目前 exact artifact 的原股票 universe 中恢復選取。"""

        comparison = self.current_comparison
        if (
            not isinstance(artifact_id, str)
            or artifact_id != self._current_artifact_id
            or comparison is None
            or not isinstance(stock_code, str)
            or stock_code not in self._stock_universe(comparison)
        ):
            return False
        for row_index in range(self.scenario_table.rowCount()):
            item = self.scenario_table.item(row_index, 1)
            if item is not None and item.data(Qt.ItemDataRole.UserRole) == stock_code:
                self.scenario_table.selectRow(row_index)
                self.scenario_table.setCurrentCell(row_index, 1)
                return True
        return False

    def cancel_current_operation(self) -> None:
        worker = self._worker
        if worker is None or self._is_save_action(self._worker_action):
            return
        self._generation += 1
        self._pending = None
        self._registry_open_selection = None
        try:
            worker.cancel(cooperative=True, wait=False)
        except RuntimeError:
            pass
        self.status_label.setText("已送出合作式取消；未完成結果不會套用。")
        self._sync_enabled()

    def begin_shutdown(self) -> None:
        self._closing = True
        self._pending = None
        if self._worker is not None and not self._is_save_action(self._worker_action):
            self._generation += 1
            self._registry_open_selection = None
            try:
                self._worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                pass

    def has_running_worker(self) -> bool:
        # finished(object) 早於 native QThread 完成；直到 native slot 才釋放參照。
        return self._worker is not None

    def closeEvent(self, event: QCloseEvent) -> None:
        self.begin_shutdown()
        if self.has_running_worker():
            event.ignore()
            return
        event.accept()

    def _selected_identity(self) -> tuple[str, str] | None:
        account_kind = self.account_kind_combo.currentData()
        portfolio_id = self.portfolio_id_edit.text()
        if (
            not isinstance(account_kind, str)
            or account_kind not in {"manual", "user_declared", "paper"}
            or not isinstance(portfolio_id, str)
            or not portfolio_id.strip()
        ):
            return None
        return account_kind, portfolio_id

    def _selected_initial_identity(self) -> tuple[str, str, str] | None:
        values = (
            self.initial_strategy_id_edit.text().strip(),
            self.initial_strategy_version_edit.text().strip(),
            self.initial_namespace_edit.text().strip(),
        )
        return values if all(values) else None

    def _selected_initial_selection(self) -> InitialPortfolioResearchSelection | None:
        selection = self.initial_source_combo.currentData()
        identity = self._selected_initial_identity()
        if not isinstance(selection, InitialPortfolioResearchSelection) or identity is None:
            return None
        checkpoint = selection.checkpoint
        if (checkpoint.strategy_id, checkpoint.strategy_version_id, checkpoint.account_namespace) != identity:
            return None
        return selection

    def _initial_candidate_symbols(self) -> tuple[str, ...] | None:
        if self.initial_use_account_positions_check.isChecked():
            return ()
        text = self.initial_candidate_symbols_edit.text().strip()
        symbols = tuple(item for item in re.split(r"[,，;；\s]+", text) if item)
        if not symbols or len(set(symbols)) != len(symbols):
            return None
        return symbols

    @staticmethod
    def _is_save_action(action: str | None) -> bool:
        # 這些操作可能已提交持久化寫入；完成前不可切換身分或取消。
        return action in {"save", "initial_save", "register"}

    def _clear_initial_preview(self) -> None:
        had_initial_display = self._initial_preview is not None and self._current_saved is None
        self._initial_preview = None
        self._initial_preview_selection = None
        self._initial_preview_symbols = ()
        self.send_account_context_button.hide()
        if had_initial_display:
            self._clear_display()

    def _on_identity_changed(self, *_args: Any) -> None:
        if self._is_save_action(self._worker_action):
            return
        self._invalidate_pending_work()
        self._current_saved = None
        self._current_artifact_id = ""
        self._preview_comparison = None
        self._clear_artifact_ids()
        self._clear_display()
        self.status_label.setText("帳種或 portfolio_id 已變更；請重新載入並明確選取。")
        self._sync_enabled()

    @Slot(str)
    def _on_initial_identity_changed(self, *_args: Any) -> None:
        if self._is_save_action(self._worker_action):
            return
        if not self._applying_initial_account:
            blocker = QSignalBlocker(self.initial_account_combo)
            self.initial_account_combo.setCurrentIndex(0)
            del blocker
        self._invalidate_pending_work()
        self._initial_catalogue = None
        self._clear_initial_preview()
        self._updating_initial_source_combo = True
        blocker = QSignalBlocker(self.initial_source_combo)
        self.initial_source_combo.clear()
        self.initial_source_combo.addItem("請先載入並明確選擇來源", None)
        del blocker
        self._updating_initial_source_combo = False
        self.initial_sources_status_label.setText(
            "策略、版本或 namespace 已變更；請重新載入成對來源候選。"
        )
        self._sync_enabled()

    @Slot(int)
    def _on_initial_account_changed(self, *_args: Any) -> None:
        if self._is_save_action(self._worker_action):
            return
        account = self.initial_account_combo.currentData()
        if not isinstance(account, InitialPortfolioAccountIdentity):
            return
        self._applying_initial_account = True
        try:
            blockers = (
                QSignalBlocker(self.initial_strategy_id_edit),
                QSignalBlocker(self.initial_strategy_version_edit),
                QSignalBlocker(self.initial_namespace_edit),
            )
            self.initial_strategy_id_edit.setText(account.strategy_id)
            self.initial_strategy_version_edit.setText(account.strategy_version_id)
            self.initial_namespace_edit.setText(account.account_namespace)
            del blockers
            self._on_initial_identity_changed()
        finally:
            self._applying_initial_account = False
        self.initial_sources_status_label.setText(
            "已選策略帳；請按步驟 2 載入同帳本、同日 Health 成對來源。"
        )

    @Slot(str)
    def _on_initial_candidates_changed(self, *_args: Any) -> None:
        if self._is_save_action(self._worker_action):
            return
        self._invalidate_pending_work()
        self._clear_initial_preview()
        self.initial_sources_status_label.setText(
            "候選股票已變更；請重新比較初次研究情境。"
        )
        self._sync_enabled()

    @Slot(bool)
    def _on_initial_use_account_positions_changed(self, _checked: bool) -> None:
        self._on_initial_candidates_changed()

    @Slot(int)
    def _on_initial_source_changed(self, *_args: Any) -> None:
        if self._updating_initial_source_combo or self._is_save_action(self._worker_action):
            return
        self._invalidate_pending_work()
        self._clear_initial_preview()
        self.initial_sources_status_label.setText(
            "成對來源選擇已變更；請重新比較初次研究情境。"
            if isinstance(self.initial_source_combo.currentData(), InitialPortfolioResearchSelection)
            else "尚未明確選取成對來源。"
        )
        self._sync_enabled()

    @Slot(int)
    def _on_artifact_selection_changed(self, *_args: Any) -> None:
        if self._updating_artifact_combo or self._is_save_action(self._worker_action):
            return
        self._invalidate_pending_work()
        self._current_saved = None
        self._current_artifact_id = ""
        self._preview_comparison = None
        self._clear_initial_preview()
        self._clear_display()
        selected = self.saved_artifact_combo.currentData()
        self.status_label.setText(
            "已選取 artifact；按「開啟所選」exact 重讀。"
            if isinstance(selected, str)
            else "尚未 exact 開啟 artifact。"
        )
        self._sync_enabled()

    @Slot(int)
    def _on_target_changed(self, _value: int) -> None:
        if self._is_save_action(self._worker_action):
            return
        self._generation += 1
        self._pending = None
        if self._worker is not None and not self._is_save_action(self._worker_action):
            try:
                self._worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                pass
        self._preview_comparison = None
        if self._current_saved is not None:
            self._render_comparison(self._current_saved.comparison)
            self.target_status_label.setText(
                self.target_status_label.text() + " 預覽已清除，原已保存比較仍可查看。"
            )
        self._sync_enabled()

    @Slot()
    def _on_scenario_selection_changed(self) -> None:
        selected = self.scenario_table.currentRow() >= 0
        self.stock_research_button.setEnabled(
            selected
            and bool(self._current_artifact_id)
            and self._worker is None
            and not self._closing
        )

    @Slot()
    def _open_selected_stock_research(self) -> None:
        if self._worker is not None or self._closing or not self._current_artifact_id:
            return
        row = self.scenario_table.currentRow()
        if row < 0:
            return
        item = self.scenario_table.item(row, 1)
        symbol = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        comparison = self.current_comparison
        if isinstance(symbol, str) and comparison is not None and symbol in self._stock_universe(comparison):
            self.stockResearchRequested.emit(symbol)

    def _invalidate_pending_work(self) -> None:
        self._generation += 1
        self._pending = None
        self._registry_register_expected = None
        self._registry_open_selection = None
        if self._worker is not None and not self._is_save_action(self._worker_action):
            try:
                self._worker.cancel(cooperative=True, wait=False)
            except RuntimeError:
                pass

    def _queue(self, action: str, args: tuple[Any, ...]) -> None:
        if self._closing or self.workspace is None:
            return
        if self._is_save_action(self._worker_action):
            self.status_label.setText("持久化寫入進行中；完成前不可切換身分或啟動其他操作。")
            return
        if action != "register":
            self._registry_register_expected = None
        if action != "registry_open":
            self._registry_open_selection = None
        self._generation += 1
        generation = self._generation
        if self._worker is not None:
            self._pending = (generation, action, args)
            if not self._is_save_action(self._worker_action):
                try:
                    self._worker.cancel(cooperative=True, wait=False)
                except RuntimeError:
                    pass
            self.status_label.setText("正在收尾前一項操作；新操作將在 worker 完成後開始。")
            self._sync_enabled()
            return
        self._launch(generation, action, args)

    def _launch(self, generation: int, action: str, args: tuple[Any, ...]) -> None:
        if self._closing or generation != self._generation or self.workspace is None:
            return
        if action == "list":
            account_kind, portfolio_id = args
            task = TaskWorker(_list_saved_task, self.workspace, account_kind, portfolio_id)
            self.status_label.setText("正在有界載入最多 25 份已保存情境……")
        elif action == "open":
            artifact_id, account_kind, portfolio_id = args
            task = TaskWorker(_open_exact_task, self.workspace, artifact_id, account_kind, portfolio_id)
            self.status_label.setText("正在 exact 重讀明確選取的 artifact……")
        elif action == "compare":
            artifact_id, account_kind, portfolio_id, target = args
            task = TaskWorker(
                _compare_target_task, self.workspace, artifact_id, account_kind, portfolio_id, target
            )
            self.status_label.setText("正在沿原封存帳本比較明示 target……")
        elif action == "save":
            artifact_id, comparison, account_kind, portfolio_id = args
            task = TaskWorker(
                _save_target_task, self.workspace, artifact_id, comparison, account_kind, portfolio_id
            )
            self.status_label.setText("正在另存研究假設；寫入期間不可取消或切換帳本。")
        elif action == "register":
            artifact_id, account_kind, portfolio_id = args
            task = TaskWorker(
                _register_saved_task, self.workspace, artifact_id, account_kind, portfolio_id
            )
            self.status_label.setText("正在登錄已保存研究紀錄；寫入期間不可取消或切換帳本。")
        elif action == "registry_open":
            (selection,) = args
            task = TaskWorker(_open_registered_task, self.workspace, selection)
            self.status_label.setText("正在透過 Registry exact 重開指定原件；不比較、不另存。")
        elif action == "initial_list":
            strategy_id, strategy_version_id, account_namespace = args
            task = TaskWorker(
                _list_initial_sources_task,
                self.workspace,
                strategy_id,
                strategy_version_id,
                account_namespace,
            )
            self.initial_sources_status_label.setText("正在載入同策略、同版本、同 namespace 的成對來源……")
        elif action == "initial_accounts":
            task = TaskWorker(_list_initial_accounts_task, self.workspace)
            self.initial_sources_status_label.setText("正在只讀找出已核策略帳……")
        elif action == "initial_compare":
            selection, candidate_symbols, use_all_account_positions = args
            task = TaskWorker(
                _compare_initial_task,
                self.workspace,
                selection,
                candidate_symbols,
                use_all_account_positions,
            )
            self.initial_sources_status_label.setText("正在依選定的策略與 Health 原件進行初次比較……")
        elif action == "initial_save":
            selection, comparison = args
            task = TaskWorker(_save_initial_task, self.workspace, selection, comparison)
            self.initial_sources_status_label.setText("正在保存初次研究結果；寫入期間不可取消或切換來源。")
        else:
            raise ValueError("portfolio_research_scenario_action_invalid")
        self._worker = task
        self._worker_action = action
        self._worker_generation = generation
        task.finished.connect(self._on_worker_finished, Qt.ConnectionType.QueuedConnection)
        task.error.connect(self._on_worker_error, Qt.ConnectionType.QueuedConnection)
        task.cancelled.connect(self._on_worker_cancelled, Qt.ConnectionType.QueuedConnection)
        task.native_thread_finished.connect(
            self._on_worker_native_finished, Qt.ConnectionType.QueuedConnection
        )
        self._sync_enabled()
        task.start()

    @Slot(object)
    def _on_worker_finished(self, value: object) -> None:
        action = self._worker_action
        generation = self._worker_generation
        if action is None:
            return
        if not self._is_save_action(action) and (self._closing or generation != self._generation):
            return
        if action == "list":
            if not isinstance(value, dict) or any(
                not isinstance(artifact_id, str) or not isinstance(label, str)
                for artifact_id, label in value.items()
            ):
                self.status_label.setText("已保存清單回傳格式不符；未套用。")
                return
            self._saved_option_labels = value
            self._replace_artifact_ids(tuple(value))
            self.status_label.setText(
                f"已載入 {len(value)} 份已保存研究。請選一筆開啟。"
                if value else "目前沒有已保存情境；未查詢或套用 latest。"
            )
        elif action == "initial_accounts":
            if (
                not isinstance(value, InitialPortfolioAccountCatalogue)
                or not isinstance(value.accounts, tuple)
                or len(value.accounts) > 25
                or type(value.truncated) is not bool
                or type(value.unavailable_count) is not int
                or value.unavailable_count < 0
                or not isinstance(value.blockers, tuple)
                or any(not isinstance(item, str) for item in value.blockers)
                or any(
                    not isinstance(item, InitialPortfolioAccountIdentity)
                    or not item.strategy_id or not item.strategy_version_id or not item.account_namespace
                    for item in value.accounts
                )
                or len({
                    (item.strategy_id, item.strategy_version_id, item.account_namespace)
                    for item in value.accounts
                }) != len(value.accounts)
            ):
                self.initial_sources_status_label.setText("策略帳清單回傳格式不符；未套用。")
                return
            blocker = QSignalBlocker(self.initial_account_combo)
            self.initial_account_combo.clear()
            self.initial_account_combo.addItem("請明確選一筆已核策略帳", None)
            for item in value.accounts:
                self.initial_account_combo.addItem(
                    f"{item.strategy_id}｜{item.strategy_version_id}｜{item.account_namespace[-12:]}", item,
                )
                self.initial_account_combo.setItemData(
                    self.initial_account_combo.count() - 1,
                    f"strategy={item.strategy_id}; version={item.strategy_version_id}; "
                    f"namespace={item.account_namespace}; 帳戶已核，Health／行情仍待精確核對",
                    Qt.ItemDataRole.ToolTipRole,
                )
            del blocker
            more = "；清單已截斷" if value.truncated else ""
            unavailable = f"；另有 {value.unavailable_count} 筆帳戶未通過身分讀取" if value.unavailable_count else ""
            blockers = f"；來源狀態：{', '.join(value.blockers)}" if value.blockers else ""
            self.initial_sources_status_label.setText(
                f"找到 {len(value.accounts)} 筆已核策略帳{more}{unavailable}{blockers}；"
                "請明選一筆，再載入成對來源。帳戶已核不代表 Health 或行情可用。"
                if value.accounts else
                f"目前沒有可選的已核策略帳{unavailable}{blockers}；可保留手動輸入，但不會猜選其他帳戶。"
            )
        elif action == "initial_list":
            identity = self._selected_initial_identity()
            if (
                not isinstance(value, InitialPortfolioResearchCatalogue)
                or type(value.truncated) is not bool
                or not isinstance(value.candidates, tuple)
                or type(value.later_day_receipts) is not int
                or value.later_day_receipts < 0
                or identity is None
            ):
                self.initial_sources_status_label.setText("成對來源清單回傳格式不符；未套用。")
                return
            candidates = value.candidates
            if any(
                not isinstance(candidate, InitialPortfolioResearchCandidate)
                or not isinstance(candidate.label, str)
                or not candidate.label
                or not isinstance(candidate.selection, InitialPortfolioResearchSelection)
                or (
                    candidate.selection.checkpoint.strategy_id,
                    candidate.selection.checkpoint.strategy_version_id,
                    candidate.selection.checkpoint.account_namespace,
                ) != identity
                for candidate in candidates
            ):
                self._initial_catalogue = None
                self.initial_sources_status_label.setText(
                    "候選來源與明示策略、版本或 namespace 不一致；未套用。"
                )
                return
            self._initial_catalogue = value
            self._updating_initial_source_combo = True
            blocker = QSignalBlocker(self.initial_source_combo)
            self.initial_source_combo.clear()
            self.initial_source_combo.addItem("請明確選擇成對來源", None)
            for candidate in candidates:
                checkpoint = candidate.selection.checkpoint
                health_reference = candidate.selection.health_reference
                label = (
                    f"{candidate.label}｜operation {checkpoint.operation_id}｜"
                    f"snapshot {checkpoint.snapshot_id}｜Health {health_reference.receipt_id}"
                )
                self.initial_source_combo.addItem(label, candidate.selection)
                index = self.initial_source_combo.count() - 1
                self.initial_source_combo.setItemData(
                    index,
                    f"strategy={checkpoint.strategy_id}; version={checkpoint.strategy_version_id}; "
                    f"namespace={checkpoint.account_namespace}; operation={checkpoint.operation_id}; "
                    f"snapshot={checkpoint.snapshot_id}; Health receipt={health_reference.receipt_id}; "
                    f"Health SHA={health_reference.receipt_sha256}",
                    Qt.ItemDataRole.ToolTipRole,
                )
            del blocker
            self._updating_initial_source_combo = False
            truncation = "；清單已截斷" if value.truncated else ""
            late = (
                f"；另有 {value.later_day_receipts} 份 Health 在評估日後才保存，不能倒填原日可得時間"
                if value.later_day_receipts else ""
            )
            self.initial_sources_status_label.setText(
                f"已載入 {len(candidates)} 組同來源候選{truncation}{late}；"
                "請明選一組，再勾選所選帳本全部持股，或輸入有同源 Health／行情的持股代碼。"
                if candidates else
                f"沒有可用的成對來源候選{truncation}{late}；未選取或套用其他來源。"
            )
        elif action == "open":
            if not isinstance(value, SavedPortfolioResearchScenario):
                self.status_label.setText("exact read 回傳型別不符；未套用。")
                return
            expected_id = self.saved_artifact_combo.currentData()
            identity = self._selected_identity()
            account = value.comparison.account
            if (
                value.artifact_id != expected_id
                or identity != (account.account_kind, account.portfolio_id)
            ):
                self.status_label.setText("exact artifact 或帳本 identity 已改變；讀取結果未套用。")
                return
            self._apply_saved(value)
            self.status_label.setText("已開啟所選研究。")
        elif action == "registry_open":
            selection = self._registry_open_selection
            if not isinstance(value, SavedPortfolioResearchScenario) or selection is None:
                self.status_label.setText("Registry exact read 回傳型別或 selection 不符；未套用。")
                return
            account = value.comparison.account
            identity = self._selected_identity()
            if (
                selection != self._registry_open_selection
                or identity != (selection.account_kind, selection.portfolio_id)
                or value.artifact_id != selection.artifact_id
                or (account.account_kind, account.portfolio_id)
                != (selection.account_kind, selection.portfolio_id)
                or PortfolioResearchScenarioWorkspace.artifact_id(value.comparison)
                != selection.artifact_id
            ):
                self.status_label.setText("Registry selection、原 artifact 或帳本 identity 不一致；未套用。")
                return
            self._apply_saved(value)
            self._replace_artifact_ids((value.artifact_id, *self._listed_artifact_ids()))
            self.status_label.setText(
                f"已由 Registry exact 重開原研究紀錄 {selection.record_id}；artifact 未變更。"
            )
        elif action == "compare":
            if not isinstance(value, PortfolioResearchScenarioComparison):
                self.status_label.setText("比較結果型別不符；未套用。")
                return
            if self._current_saved is None or value.account != self._current_saved.comparison.account:
                self.status_label.setText("比較結果帳本與目前封存不同；未套用。")
                return
            self._preview_comparison = value
            self._render_comparison(value)
            self.target_status_label.setText("預覽尚未保存；原始 artifact 與原時鐘仍保留。")
            self.status_label.setText("已完成明示 target 比較；尚未另存。")
        elif action == "initial_compare":
            if not isinstance(value, PortfolioResearchScenarioComparison):
                self.initial_sources_status_label.setText("初次比較回傳型別不符；未套用。")
                return
            # 原 artifact 會排序候選代碼；預覽先沿同一 codec 正規化，保存讀回才能逐值核對。
            from app_module.portfolio_research_scenario_artifact import decode_scenario_artifact, encode_scenario_artifact
            value = decode_scenario_artifact(encode_scenario_artifact(value))
            selection = self._selected_initial_selection()
            symbols = self._initial_candidate_symbols()
            checkpoint = selection.checkpoint if selection is not None else None
            expected_symbols = (
                tuple(sorted(position.stock_code for position in value.account.positions))
                if symbols == () else symbols
            )
            if (
                selection is None
                or symbols is None
                or checkpoint is None
                or value.account.account_kind != "paper"
                or value.account.portfolio_id != checkpoint.account_namespace
                or value.account.snapshot_id != checkpoint.snapshot_id
                or value.request.account_kind != "paper"
                or value.request.portfolio_id != checkpoint.account_namespace
                or value.request.snapshot_id != checkpoint.snapshot_id
                or not expected_symbols
                or set(value.request.candidate_symbols) != set(expected_symbols)
                or len(value.request.candidate_symbols) != len(expected_symbols)
            ):
                self.initial_sources_status_label.setText(
                    "初次比較結果與目前來源 namespace 或候選股票不一致；未套用。"
                )
                return
            self._initial_preview = value
            self._initial_preview_selection = selection
            self._initial_preview_symbols = symbols
            self.send_account_context_button.setVisible(value.account.account_kind == "paper")
            self._render_comparison(value)
            self.initial_sources_status_label.setText(
                "初次比較已完成，尚未保存；未綁定舊 artifact，保存前不能從此預覽下鑽。"
            )
        elif action == "save":
            if not isinstance(value, SavedPortfolioResearchScenario):
                self.status_label.setText("另存結果型別不符；請以清單 exact 重讀。")
                return
            identity = self._selected_identity()
            if (
                self._preview_comparison is None
                or value.comparison != self._preview_comparison
                or identity != (value.comparison.account.account_kind, value.comparison.account.portfolio_id)
                or PortfolioResearchScenarioWorkspace.artifact_id(value.comparison) != value.artifact_id
            ):
                self.status_label.setText("另存回傳內容與目前預覽、帳本或 canonical artifact ID 不符。")
                return
            self._apply_saved(value)
            self._replace_artifact_ids((value.artifact_id, *self._listed_artifact_ids()))
            self.status_label.setText(
                f"研究假設已另存並選取新 artifact：{value.artifact_id}；來源帳本與時鐘未改寫。"
            )
        elif action == "initial_save":
            if not isinstance(value, SavedPortfolioResearchScenario):
                self.initial_sources_status_label.setText("初次研究另存結果型別不符；請重新載入來源。")
                return
            selection = self._selected_initial_selection()
            comparison = self._initial_preview
            if (
                selection is None
                or comparison is None
                or self._initial_preview_selection != selection
                or value.comparison != comparison
                or value.comparison.account.account_kind != "paper"
                or value.comparison.account.portfolio_id != selection.checkpoint.account_namespace
                or value.comparison.account.snapshot_id != selection.checkpoint.snapshot_id
                or value.comparison.request.account_kind != "paper"
                or value.comparison.request.portfolio_id != selection.checkpoint.account_namespace
                or value.comparison.request.snapshot_id != selection.checkpoint.snapshot_id
                or PortfolioResearchScenarioWorkspace.artifact_id(value.comparison) != value.artifact_id
            ):
                self.initial_sources_status_label.setText(
                    "初次另存回傳內容與目前來源、比較或 canonical artifact ID 不符。"
                )
                return
            # 首次保存回原封存流程時同步同一帳種／帳戶，避免借用先前手動帳欄位。
            identity_blockers = (QSignalBlocker(self.account_kind_combo), QSignalBlocker(self.portfolio_id_edit))
            self.account_kind_combo.setCurrentIndex(self.account_kind_combo.findData(value.comparison.account.account_kind))
            self.portfolio_id_edit.setText(value.comparison.account.portfolio_id)
            del identity_blockers
            self._apply_saved(value)
            self._replace_artifact_ids((value.artifact_id, *self._listed_artifact_ids()))
            self.initial_sources_status_label.setText(
                f"初次研究已保存並選取新 artifact：{value.artifact_id}；可沿原保存流程重開、改 target 或選股。"
            )
        elif action == "register":
            expected = self._registry_register_expected
            if type(value) is not ScenarioRegistryEntry or expected is None:
                self.status_label.setText("Registry 登錄回傳型別或原件狀態不符；原 artifact 保留。")
                return
            account = expected.comparison.account
            try:
                value.selection()
                verified = (
                    self._current_saved == expected
                    and self._current_artifact_id == expected.artifact_id
                    and self.saved_artifact_combo.currentData() == expected.artifact_id
                    and self._selected_identity() == (account.account_kind, account.portfolio_id)
                    and self._preview_comparison is None
                    and self._initial_preview is None
                    and value.artifact_id == expected.artifact_id
                    and value.account_kind == account.account_kind
                    and value.portfolio_id == account.portfolio_id
                    and value.snapshot_id == account.snapshot_id
                    and value.decision_at == expected.comparison.decision_at
                    and value.source_saved_at == expected.saved_at
                    and value.input_hash == expected.comparison.input_hash
                )
            except (AttributeError, TypeError, ValueError):
                verified = False
            if not verified:
                self.status_label.setText("Registry 引用與目前 exact saved identity／artifact 不符；原件未變更。")
                return
            self.status_label.setText(
                f"已登錄 Registry 研究紀錄：{value.record_id}；原 artifact 保持 {value.artifact_id}。"
            )
        self._sync_enabled()

    @Slot(str)
    def _on_worker_error(self, message: str) -> None:
        action = self._worker_action
        generation = self._worker_generation
        if not self._is_save_action(action) and (self._closing or generation != self._generation):
            return
        identity = self._selected_identity()
        account_label = (
            f"{identity[0]}／{identity[1]}" if identity is not None else "未選取帳本"
        )
        artifact_label = self._current_artifact_id or "未 exact 開啟"
        bounded_message = message.replace("\r", " ").replace("\n", " ")[:500]
        operation = (
            "Registry 登錄失敗" if action == "register"
            else "Registry exact 重開失敗" if action == "registry_open"
            else "另存失敗" if self._is_save_action(action)
            else "讀取或比較失敗"
        )
        message_text = (
            f"{operation}；帳本 {account_label}；artifact {artifact_label}；"
            f"原件仍保留，未套用未完成結果。原因：{bounded_message}"
        )
        self.status_label.setText(message_text)
        if isinstance(action, str) and action.startswith("initial_"):
            self.initial_sources_status_label.setText(message_text)
        self._sync_enabled()

    @Slot()
    def _on_worker_cancelled(self) -> None:
        if (
            not self._is_save_action(self._worker_action)
            and not self._closing
            and self._worker_generation == self._generation
        ):
            self.status_label.setText("操作已取消；未套用未完成結果。")
            if isinstance(self._worker_action, str) and self._worker_action.startswith("initial_"):
                self.initial_sources_status_label.setText("初次來源操作已取消；未套用未完成結果。")

    @Slot()
    def _on_worker_native_finished(self) -> None:
        worker = self._worker
        if worker is None:
            return
        action = self._worker_action
        worker.deleteLater()
        self._worker = None
        self._worker_action = None
        if action == "register":
            self._registry_register_expected = None
        if action == "registry_open":
            self._registry_open_selection = None
        pending = self._pending
        self._pending = None
        self._sync_enabled()
        if (
            pending is not None
            and not self._closing
            and pending[0] == self._generation
        ):
            self._launch(*pending)

    def _apply_saved(self, saved: SavedPortfolioResearchScenario) -> None:
        self._saved_option_labels[saved.artifact_id] = _saved_option_label(saved)
        self.saved_research_panel.set_collapsed(True)
        self.initial_research_panel.set_collapsed(True)
        self._current_saved = saved
        self._current_artifact_id = saved.artifact_id
        self._preview_comparison = None
        self._initial_preview = None
        self._initial_preview_selection = None
        self._initial_preview_symbols = ()
        self.send_account_context_button.hide()
        self._initialize_target_controls(saved.comparison)
        self._render_comparison(saved.comparison)
        self._select_artifact_id(saved.artifact_id)

    def _initialize_target_controls(self, comparison: PortfolioResearchScenarioComparison) -> None:
        symbols = self._stock_universe(comparison)
        target = comparison.request.explicit_weights or comparison.account.current_weights
        self._target_symbols = tuple(sorted(symbols))
        self.target_spinboxes = {}
        self.target_table.setRowCount(len(self._target_symbols))
        blockers = []
        for row_index, symbol in enumerate(self._target_symbols):
            self.target_table.setItem(row_index, 0, QTableWidgetItem(symbol))
            spin = QSpinBox(self.target_table)
            spin.setRange(0, 10000)
            spin.setKeyboardTracking(False)
            blockers.append(QSignalBlocker(spin))
            spin.setValue(target.weight_for(symbol))
            spin.valueChanged.connect(self._on_target_changed)
            self.target_table.setCellWidget(row_index, 1, spin)
            self.target_spinboxes[symbol] = spin
        blockers.append(QSignalBlocker(self.cash_weight_spin))
        self.cash_weight_spin.setValue(target.cash_weight_bp)
        del blockers
        self._update_target_status()

    def _current_target_contract(self) -> AllocationWeightContract | None:
        if self._current_saved is None:
            return None
        try:
            return AllocationWeightContract(
                {symbol: self.target_spinboxes[symbol].value() for symbol in self._target_symbols},
                self.cash_weight_spin.value(),
            )
        except (KeyError, ValueError):
            return None

    def _update_target_status(self) -> None:
        contract = self._current_target_contract()
        if contract is None:
            total = sum(spin.value() for spin in self.target_spinboxes.values()) + self.cash_weight_spin.value()
            delta = 10000 - total
            direction = "尚差" if delta > 0 else "超出"
            self.target_status_label.setText(
                f"含現金合計 {total:,} bp，{direction} {abs(delta):,} bp。比較前需合計 10,000 bp。"
            )
        else:
            self.target_status_label.setText("目前明示 target 合計 10000 bp；此設定只供研究，不會下單。")

    def _render_comparison(self, comparison: PortfolioResearchScenarioComparison) -> None:
        selected_scenario = self.scenario_weight_selector.currentData()
        self._chart_comparison = comparison
        scenario_labels = {"maintain": "維持", "equal_weight": "候選等權", "explicit_target": "明示目標"}
        with QSignalBlocker(self.scenario_weight_selector):
            self.scenario_weight_selector.clear()
            for scenario in comparison.scenarios:
                self.scenario_weight_selector.addItem(
                    scenario_labels.get(scenario.scenario_kind, scenario.scenario_kind),
                    scenario.scenario_kind,
                )
            index = self.scenario_weight_selector.findData(selected_scenario)
            self.scenario_weight_selector.setCurrentIndex(max(0, index))
        self._render_weight_chart()
        account = comparison.account
        self.account_summary_label.setText(
            f"帳種：{account.account_kind}｜Portfolio ID：{account.portfolio_id}｜"
            f"Snapshot：{account.snapshot_id}｜as of：{account.as_of_date}｜"
            f"來源可得：{account.available_at.isoformat()}｜決策時鐘：{comparison.decision_at.isoformat()}\n"
            f"來源 SHA：{account.source_hash}｜研究來源 SHA：{comparison.research_source_hash}｜"
            f"輸入 SHA：{comparison.input_hash}"
        )
        self.valuation_summary_label.setText(
            f"{account.portfolio_id}｜原快照日 {account.as_of_date}\n"
            f"精確現金：{str(account.valuation.cash_amount)}｜精確 NAV：{str(account.valuation.total_value)}"
        )
        positions = account.valuation.positions
        self.positions_table.setRowCount(len(positions))
        for row_index, position in enumerate(positions):
            values = (
                position.stock_code,
                str(position.quantity),
                str(position.mark_price),
                str(position.market_value),
            )
            for column, value in enumerate(values):
                self.positions_table.setItem(row_index, column, self._exact_item(value))

        rows = [
            (scenario.scenario_kind, row)
            for scenario in comparison.scenarios
            for row in scenario.result.projection.rows
        ]
        self.scenario_table.setRowCount(len(rows))
        for row_index, (scenario_kind, row) in enumerate(rows):
            values = (
                scenario_labels.get(scenario_kind, scenario_kind),
                f"{row.stock_code}／{row.stock_name}",
                str(row.rule_requested_weight_bp),
                str(row.target_weight_bp),
                "未提供" if row.current_weight_bp is None else str(row.current_weight_bp),
                "未提供" if row.gap_weight_bp is None else str(row.gap_weight_bp),
                "未提供" if row.executable_weight_bp is None else str(row.executable_weight_bp),
                "未提供" if row.executable_shares is None else str(row.executable_shares),
                str(row.executable_amount),
                str(row.estimated_cost),
                "；".join(row.diagnostics) if row.diagnostics else "未提供",
            )
            for column, value in enumerate(values):
                display_value = (
                    "；".join(_scenario_reason_text(item) for item in row.diagnostics)
                    if column == 10 and row.diagnostics
                    else value
                )
                item = self._exact_item(display_value)
                if column == 0:
                    item.setToolTip(scenario_kind)
                elif column == 1:
                    item.setData(Qt.ItemDataRole.UserRole, row.stock_code)
                elif column == 10 and row.diagnostics:
                    item.setToolTip(value)
                self.scenario_table.setItem(row_index, column, item)
        self.scenario_table.clearSelection()
        self.scenario_table.setCurrentCell(-1, -1)
        summaries = []
        raw_summaries = []
        for scenario in comparison.scenarios:
            projection = scenario.result.projection
            label = scenario_labels.get(scenario.scenario_kind, scenario.scenario_kind)
            action_text = _scenario_action_text(projection.advice_action)
            reasons_text = (
                "；".join(_scenario_reason_text(item) for item in projection.reasons)
                if projection.reasons else "未提供"
            )
            raw_reasons = "；".join(projection.reasons) if projection.reasons else "未提供"
            summaries.append(
                f"{label}｜建議：{action_text}｜"
                f"交易後現金：{str(projection.post_cost_cash_amount)}｜"
                f"估計總成本：{str(projection.total_estimated_cost)}｜說明：{reasons_text}"
            )
            raw_summaries.append(
                f"{label}｜{projection.advice_action}｜{raw_reasons}"
            )
        self.scenario_summary_label.setText("\n".join(summaries) if summaries else "尚無情境出口與診斷。")
        self.scenario_summary_label.setToolTip("\n".join(raw_summaries) if raw_summaries else "")
        self._update_target_status()
        self._on_scenario_selection_changed()

    def _render_weight_chart(self, _index: int = -1) -> None:
        comparison = self._chart_comparison
        if comparison is None:
            self.scenario_weight_chart.set_rows([], empty="開啟原封存後顯示情境權重。")
            return
        kind = self.scenario_weight_selector.currentData()
        for scenario in comparison.scenarios:
            if scenario.scenario_kind != kind:
                continue
            projection = scenario.result.projection
            rows = [(
                "現金",
                scenario.result.requested_weights.cash_weight_bp,
                comparison.account.current_weights.cash_weight_bp,
            )]
            rows.extend(
                (row.stock_code, row.rule_requested_weight_bp, row.current_weight_bp)
                for row in projection.rows
            )
            self.scenario_weight_chart.set_rows(rows)
            return
        self.scenario_weight_chart.set_rows([])

    @staticmethod
    def _exact_item(value: str) -> QTableWidgetItem:
        item = QTableWidgetItem(value)
        item.setToolTip(value)
        return item

    @staticmethod
    def _stock_universe(comparison: PortfolioResearchScenarioComparison) -> set[str]:
        return (
            set(comparison.request.candidate_symbols)
            | set(comparison.account.current_weights.symbol_weights_bp)
            | {row.stock_code for row in comparison.account.positions}
            | {row.stock_code for row in comparison.account.valuation.positions}
        )

    def _replace_artifact_ids(self, artifact_ids: tuple[str, ...]) -> None:
        bounded = tuple(dict.fromkeys(artifact_ids))[:25]
        self._updating_artifact_combo = True
        blocker = QSignalBlocker(self.saved_artifact_combo)
        self.saved_artifact_combo.clear()
        self.saved_artifact_combo.addItem("請選擇已保存研究", None)
        for artifact_id in bounded:
            self.saved_artifact_combo.addItem(
                self._saved_option_labels.get(artifact_id, f"資料待核對｜{artifact_id[-8:]}"),
                artifact_id,
            )
            self.saved_artifact_combo.setItemData(
                self.saved_artifact_combo.count() - 1, artifact_id, Qt.ItemDataRole.ToolTipRole
            )
        if self._current_artifact_id and self._current_artifact_id in bounded:
            self.saved_artifact_combo.setCurrentIndex(
                self.saved_artifact_combo.findData(self._current_artifact_id)
            )
        else:
            self.saved_artifact_combo.setCurrentIndex(0)
        del blocker
        self._updating_artifact_combo = False

    def _select_artifact_id(self, artifact_id: str) -> None:
        self._updating_artifact_combo = True
        blocker = QSignalBlocker(self.saved_artifact_combo)
        index = self.saved_artifact_combo.findData(artifact_id)
        if index < 0:
            self.saved_artifact_combo.addItem(artifact_id, artifact_id)
            index = self.saved_artifact_combo.findData(artifact_id)
        self.saved_artifact_combo.setCurrentIndex(index)
        del blocker
        self._updating_artifact_combo = False

    def _listed_artifact_ids(self) -> tuple[str, ...]:
        return tuple(
            str(self.saved_artifact_combo.itemData(index))
            for index in range(self.saved_artifact_combo.count())
            if isinstance(self.saved_artifact_combo.itemData(index), str)
        )

    def _clear_artifact_ids(self) -> None:
        self._saved_option_labels.clear()
        self._updating_artifact_combo = True
        blocker = QSignalBlocker(self.saved_artifact_combo)
        self.saved_artifact_combo.clear()
        self.saved_artifact_combo.addItem("請選擇已保存研究", None)
        del blocker
        self._updating_artifact_combo = False

    def _clear_display(self) -> None:
        self._chart_comparison = None
        with QSignalBlocker(self.scenario_weight_selector):
            self.scenario_weight_selector.clear()
        self._render_weight_chart()
        self._initial_preview = None
        self._initial_preview_selection = None
        self._initial_preview_symbols = ()
        self.send_account_context_button.hide()
        self.account_summary_label.setText("尚無已開啟帳本。")
        self.valuation_summary_label.setText("精確現金與 NAV 尚未載入。")
        self.positions_table.setRowCount(0)
        self.scenario_table.setRowCount(0)
        self.scenario_summary_label.setText("尚無情境出口與診斷。")
        self.target_table.setRowCount(0)
        self.target_spinboxes = {}
        self._target_symbols = ()
        blocker = QSignalBlocker(self.cash_weight_spin)
        self.cash_weight_spin.setValue(0)
        del blocker
        self.target_status_label.setText("請先開啟一份已保存情境。")
        self.stock_research_button.setEnabled(False)

    def _sync_enabled(self) -> None:
        has_result = self._chart_comparison is not None
        for widget in (
            self.valuation_summary_label, self.scenario_summary_label,
            self.scenario_weight_selector, self.scenario_weight_chart,
            self.scenario_table, self.original_account_panel, self.stock_research_button,
        ):
            widget.setVisible(has_result)
        self.target_panel.setVisible(self._current_saved is not None)
        self.register_button.setVisible(self._current_saved is not None)
        self.cancel_button.setVisible(self._worker is not None)
        self.copy_artifact_button.setEnabled(isinstance(self.saved_artifact_combo.currentData(), str))
        if self.workspace is None:
            self.load_saved_button.setEnabled(False)
            self.open_button.setEnabled(False)
            self.register_button.setEnabled(False)
            self.compare_button.setEnabled(False)
            self.save_button.setEnabled(False)
            self.cancel_button.setEnabled(False)
            self.stock_research_button.setEnabled(False)
            self.load_initial_accounts_button.setEnabled(False)
            self.initial_account_combo.setEnabled(False)
            self.initial_strategy_id_edit.setEnabled(False)
            self.initial_strategy_version_edit.setEnabled(False)
            self.initial_namespace_edit.setEnabled(False)
            self.load_initial_sources_button.setEnabled(False)
            self.initial_source_combo.setEnabled(False)
            self.initial_candidate_symbols_edit.setEnabled(False)
            self.initial_compare_button.setEnabled(False)
            self.initial_save_button.setEnabled(False)
            self.send_account_context_button.setEnabled(False)
            return
        locked = self._is_save_action(self._worker_action)
        identity = self._selected_identity() is not None
        selected_id = isinstance(self.saved_artifact_combo.currentData(), str)
        busy = self._worker is not None
        self.account_kind_combo.setEnabled(not locked and not self._closing)
        self.portfolio_id_edit.setEnabled(not locked and not self._closing)
        self.load_saved_button.setEnabled(identity and not locked and not self._closing)
        self.saved_artifact_combo.setEnabled(not locked and not self._closing)
        self.open_button.setEnabled(selected_id and not busy and not self._closing)
        has_saved = self._current_saved is not None and bool(self._current_artifact_id)
        current_saved_identity = (
            (self._current_saved.comparison.account.account_kind,
             self._current_saved.comparison.account.portfolio_id)
            if self._current_saved is not None else None
        )
        self.register_button.setEnabled(
            bool(getattr(self.workspace, "can_register", False))
            and has_saved
            and self._current_artifact_id == self.saved_artifact_combo.currentData()
            and self._selected_identity() == current_saved_identity
            and self._preview_comparison is None
            and self._initial_preview is None
            and not busy
            and not self._closing
        )
        self.target_table.setEnabled(has_saved and not locked and not self._closing)
        self.cash_weight_spin.setEnabled(has_saved and not locked and not self._closing)
        self.compare_button.setEnabled(
            has_saved and self._current_target_contract() is not None and not busy and not self._closing
        )
        can_save = bool(getattr(self.workspace, "can_save", False))
        self.save_button.setEnabled(
            can_save and self._preview_comparison is not None and has_saved and not busy and not self._closing
        )
        self.cancel_button.setEnabled(
            busy and not locked and not self._closing
        )
        self.stock_research_button.setEnabled(
            self.scenario_table.currentRow() >= 0
            and bool(self._current_artifact_id)
            and self._worker is None
            and not self._closing
        )
        can_create_initial = bool(getattr(self.workspace, "can_create_initial", False))
        initial_identity = self._selected_initial_identity() is not None
        initial_selection = self._selected_initial_selection() is not None
        initial_symbols = self._initial_candidate_symbols() is not None
        self.load_initial_accounts_button.setEnabled(
            can_create_initial and not busy and not locked and not self._closing
        )
        self.initial_account_combo.setEnabled(can_create_initial and not locked and not self._closing)
        self.initial_strategy_id_edit.setEnabled(not locked and not self._closing)
        self.initial_strategy_version_edit.setEnabled(not locked and not self._closing)
        self.initial_namespace_edit.setEnabled(not locked and not self._closing)
        self.load_initial_sources_button.setEnabled(
            can_create_initial and initial_identity and not busy and not locked and not self._closing
        )
        self.initial_source_combo.setEnabled(
            can_create_initial and not locked and not self._closing
        )
        self.initial_candidate_symbols_edit.setEnabled(
            can_create_initial and initial_selection
            and not self.initial_use_account_positions_check.isChecked()
            and not locked and not self._closing
        )
        self.initial_use_account_positions_check.setEnabled(
            can_create_initial and initial_selection and not locked and not self._closing
        )
        self.initial_compare_button.setEnabled(
            can_create_initial and initial_selection and initial_symbols and not busy and not self._closing
        )
        self.initial_save_button.setEnabled(
            can_create_initial
            and bool(getattr(self.workspace, "can_save", False))
            and self._initial_preview is not None
            and self._initial_preview_selection == self._selected_initial_selection()
            and self._initial_preview_symbols == self._initial_candidate_symbols()
            and not busy
            and not self._closing
        )
        self.send_account_context_button.setEnabled(
            self._initial_preview is not None
            and self._initial_preview.account.account_kind == "paper"
            and self._initial_preview_selection == self._selected_initial_selection()
            and self._initial_preview_symbols == self._initial_candidate_symbols()
            and not busy
            and not self._closing
        )

    @Slot()
    def _copy_selected_artifact_id(self) -> None:
        artifact_id = self.saved_artifact_combo.currentData()
        if isinstance(artifact_id, str):
            QApplication.clipboard().setText(artifact_id)

    def _send_initial_account_context(self) -> None:
        comparison = self._initial_preview
        if (
            comparison is None
            or comparison.account.account_kind != "paper"
            or self._initial_preview_selection != self._selected_initial_selection()
            or self._initial_preview_symbols != self._initial_candidate_symbols()
            or comparison.account.portfolio_id != comparison.request.portfolio_id
            or comparison.account.snapshot_id != comparison.request.snapshot_id
            or comparison.request.account_kind != "paper"
        ):
            self.initial_sources_status_label.setText(
                "來源選取或候選已變更；未傳送，請重新比較目前來源。"
            )
            self._clear_initial_preview()
            self._sync_enabled()
            return
        self.accountContextSelected.emit(comparison)
        self.initial_sources_status_label.setText(
            "已將明選 Paper snapshot 傳至 Workbench 作背景顯示；仍不會成為 Advice 輸入。"
        )


_SCENARIO_ACTION_LABELS: dict[str, str] = {
    "HOLD": "維持現況",
    "ADD_CANDIDATE": "加碼候選",
    "REDUCE": "減碼",
    "REBALANCE": "再平衡",
    "BUY": "買進",
    "SELL": "賣出",
}

_SCENARIO_REASON_LABELS: dict[str, str] = {
    "rule_only_research_scenario": "僅規則研究情境",
    "single_position_cap_applied": "已套用單檔上限",
    "buy_blocked_by_lot_liquidity_or_cash": "買進受整股／流動性或現金限制",
    "buy_lot_liquidity_or_cash_cap_applied": "已套用整股／流動性或現金上限",
    "explicit_target_applied": "已套用明示目標",
    "no_rebalance_needed": "無需調整",
}


def _scenario_action_text(action: str) -> str:
    raw = str(action or "").strip()
    return _SCENARIO_ACTION_LABELS.get(raw.upper(), raw or "未知")


def _scenario_reason_text(reason: str) -> str:
    raw = str(reason or "").strip()
    return _SCENARIO_REASON_LABELS.get(raw, raw or "未提供")


def _saved_option_label(saved: SavedPortfolioResearchScenario) -> str:
    comparison = saved.comparison
    account = comparison.account
    scenario = "含明示目標" if comparison.request.explicit_weights is not None else "基礎情境"
    return f"{account.as_of_date}｜{account.portfolio_id}｜{scenario}｜{saved.artifact_id[-8:]}"


def _list_saved_task(
    workspace: PortfolioResearchScenarioWorkspace,
    account_kind: str,
    portfolio_id: str,
    cancel_callback=None,
) -> dict[str, str]:
    list_summaries = getattr(workspace, "list_saved_summaries", None)
    if callable(list_summaries):
        summaries = list_summaries(
            account_kind=account_kind,
            portfolio_id=portfolio_id,
            cancel_callback=cancel_callback,
        )
        if isinstance(summaries, dict):
            return summaries
    artifact_ids = workspace.list_saved(
        account_kind=account_kind,
        portfolio_id=portfolio_id,
        cancel_callback=cancel_callback,
    )
    options = {}
    for artifact_id in artifact_ids:
        if cancel_callback is not None and cancel_callback():
            raise InterruptedError("研究操作已取消")
        try:
            saved = workspace.open_exact(
                artifact_id, account_kind=account_kind, portfolio_id=portfolio_id,
                cancel_callback=cancel_callback,
            )
        except InterruptedError:
            raise
        except (ValueError, OSError, sqlite3.Error):
            options[artifact_id] = f"資料待核對｜{artifact_id[-8:]}"
        else:
            options[artifact_id] = _saved_option_label(saved)
    return options


def _open_exact_task(
    workspace: PortfolioResearchScenarioWorkspace,
    artifact_id: str,
    account_kind: str,
    portfolio_id: str,
    cancel_callback=None,
) -> SavedPortfolioResearchScenario:
    return workspace.open_exact(
        artifact_id,
        account_kind=account_kind,
        portfolio_id=portfolio_id,
        cancel_callback=cancel_callback,
    )


def _register_saved_task(
    workspace: PortfolioResearchScenarioWorkspace,
    artifact_id: str,
    account_kind: str,
    portfolio_id: str,
) -> ScenarioRegistryEntry:
    # Registry append cannot be cancelled after commit begins.
    return workspace.register_saved(
        artifact_id,
        account_kind=account_kind,
        portfolio_id=portfolio_id,
    )


def _open_registered_task(
    workspace: PortfolioResearchScenarioWorkspace,
    selection: ScenarioRegistrySelection,
    cancel_callback=None,
) -> SavedPortfolioResearchScenario:
    return workspace.open_registered(selection, cancel_callback=cancel_callback)


def _compare_target_task(
    workspace: PortfolioResearchScenarioWorkspace,
    artifact_id: str,
    account_kind: str,
    portfolio_id: str,
    target: AllocationWeightContract,
    cancel_callback=None,
) -> PortfolioResearchScenarioComparison:
    return workspace.compare_target(
        artifact_id,
        account_kind=account_kind,
        portfolio_id=portfolio_id,
        explicit_weights=target,
        cancel_callback=cancel_callback,
    )


def _save_target_task(
    workspace: PortfolioResearchScenarioWorkspace,
    artifact_id: str,
    comparison: PortfolioResearchScenarioComparison,
    account_kind: str,
    portfolio_id: str,
) -> SavedPortfolioResearchScenario:
    return workspace.save_target(
        artifact_id,
        comparison,
        account_kind=account_kind,
        portfolio_id=portfolio_id,
    )


def _list_initial_sources_task(
    workspace: PortfolioResearchScenarioWorkspace,
    strategy_id: str,
    strategy_version_id: str,
    account_namespace: str,
    cancel_callback=None,
) -> InitialPortfolioResearchCatalogue:
    return workspace.list_initial_sources(
        strategy_id=strategy_id,
        strategy_version_id=strategy_version_id,
        account_namespace=account_namespace,
        cancel_callback=cancel_callback,
    )


def _list_initial_accounts_task(
    workspace: PortfolioResearchScenarioWorkspace,
    cancel_callback=None,
) -> InitialPortfolioAccountCatalogue:
    return workspace.list_initial_accounts(cancel_callback=cancel_callback)


def _compare_initial_task(
    workspace: PortfolioResearchScenarioWorkspace,
    selection: InitialPortfolioResearchSelection,
    candidate_symbols: tuple[str, ...],
    use_all_account_positions: bool,
    cancel_callback=None,
) -> PortfolioResearchScenarioComparison:
    return workspace.compare_initial(
        selection,
        candidate_symbols=candidate_symbols,
        use_all_account_positions=use_all_account_positions,
        explicit_weights=None,
        cancel_callback=cancel_callback,
    )


def _save_initial_task(
    workspace: PortfolioResearchScenarioWorkspace,
    selection: InitialPortfolioResearchSelection,
    comparison: PortfolioResearchScenarioComparison,
) -> SavedPortfolioResearchScenario:
    # 寫入可能已提交，因此不把合作取消 callback 傳入保存路徑。
    return workspace.save_initial(selection, comparison)
