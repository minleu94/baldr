"""
回測配置面板
包含所有實驗模式、策略預設、輸入來源、策略風控參數、參數最佳化與進階驗證等配置控制項
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QFrame, QLabel,
    QPushButton, QGroupBox, QProgressBar,
    QLineEdit, QDoubleSpinBox, QComboBox,
    QFormLayout, QSpinBox, QCheckBox, QSizePolicy, QToolButton
)
from PySide6.QtCore import Qt, QDate, QTimer
from PySide6.QtGui import QFont
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.date_filter_edit import TodayAnchoredDateEdit
from ui_qt.views.backtest.helpers import RESEARCH_LAB_MODES
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.utils.date_format import taipei_qdate


RESEARCH_LAB_MODE_HINTS = {
    "single_stock": {
        "use_case": "檢查單一標的套用指定策略後的交易表現與交易明細",
        "input_source": "股票代號、策略參數、日期區間",
    },
    "batch_stock": {
        "use_case": "比較同一策略在多檔候選股票上的差異，找出穩定標的",
        "input_source": "候選池或選股清單、策略參數、日期區間",
    },
    "fixed_basket": {
        "use_case": "逐檔研究固定股票清單在指定期間內的表現（不是共享現金組合）",
        "input_source": "固定股票清單、配置與風控參數、日期區間",
    },
    "recommendation_replay": {
        "use_case": "把推薦結果送入 Research Lab，驗證推薦邏輯的歷史表現；成交固定 next-session-open.v2",
        "input_source": "推薦 Profile、推薦結果與回放設定；停損停利固定為百分比模式",
    },
    "strategy_research": {
        "use_case": "比較策略模板、參數最佳化與 Walk-forward 驗證結果，整理可追溯的升級證據",
        "input_source": "策略模板、參數集、研究 run、最佳化結果或 Walk-forward 結果",
    },
}


class BacktestConfigPanel(QWidget):
    """回測配置面板 (左側控制面板)"""

    # 主視窗桌面版優先留出結果／圖表空間；超長選項仍可在控件內查看。
    CONTROL_MIN_WIDTH = 260

    def __init__(self, parent_view, parent=None):
        """初始化配置面板

        Args:
            parent_view: 父視圖 BacktestView 實例，用於獲取服務和回調方法
            parent: 父窗口
        """
        super().__init__(parent)
        self.parent_view = parent_view
        # 先行注入以避免 _setup_ui 中 callback 呼叫 parent_view 導致的時序問題
        parent_view.config_panel = self
        self.parameter_descriptions = getattr(parent_view, "parameter_descriptions", {})
        self._replay_mode_active = False
        self._replay_execution_price_index: int | None = None
        self._replay_stop_profit_mode_index: int | None = None
        self._replay_execution_price_tooltip: str | None = None
        self._replay_stop_profit_mode_tooltip: str | None = None
        # 這是純呈現狀態；切換時只改 widget visibility，不呼叫模式切換或套用方法。
        self._guided_details_visible = False

        self._setup_ui()

    def _stabilize_combo_width(self, combo: QComboBox, minimum_width: int | None = None) -> None:
        """讓長文字下拉欄位在左側設定面板內有穩定寬度。"""
        combo.setMinimumWidth(minimum_width or self.CONTROL_MIN_WIDTH)
        combo.setMinimumContentsLength(18)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)

    def _setup_ui(self):
        self.setMinimumWidth(520)
        self.setSizePolicy(QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Preferred)

        config_layout = QVBoxLayout(self)
        config_layout.setSpacing(4)
        config_layout.setContentsMargins(6, 4, 6, 4)

        # 實驗模式群組
        mode_group = QGroupBox("實驗模式")
        mode_layout = QVBoxLayout()
        mode_layout.setContentsMargins(6, 5, 6, 5)
        mode_layout.setSpacing(3)
        self.research_lab_mode_combo = QComboBox()
        for mode in RESEARCH_LAB_MODES:
            self.research_lab_mode_combo.addItem(mode["label"], mode["id"])
        self._stabilize_combo_width(self.research_lab_mode_combo)
        self.research_lab_mode_hint = QLabel(self._research_lab_mode_hint_text(0))
        self.research_lab_mode_hint.setWordWrap(True)
        self.research_lab_mode_hint.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        self.config_guided_summary_label = QLabel(
            "必填：標的／清單、日期與策略；資金成本保留於畫面，進階風控可按下方展開。"
        )
        self.config_guided_summary_label.setWordWrap(True)
        self.config_guided_summary_label.setAccessibleName("回測設定白話摘要")
        self.config_guided_summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
            f"border-radius: {MIDNIGHT_ANALYST.radius_sm}px; padding: 5px 8px; font-size: 9pt;"
        )
        self.guided_readability_toggle = QToolButton()
        self.guided_readability_toggle.setText("顯示進階研究設定")
        self.guided_readability_toggle.setCheckable(True)
        self.guided_readability_toggle.setAccessibleName("顯示進階研究設定")
        self.guided_readability_toggle.setToolTip(
            "只展開或收合進階欄位，不會切換研究模式、套用策略或重設任何參數。"
        )
        self.guided_readability_toggle.toggled.connect(self._toggle_guided_details)
        self.config_guided_summary_label.setVisible(False)
        mode_top_row = QHBoxLayout()
        mode_top_row.setContentsMargins(0, 0, 0, 0)
        mode_top_row.setSpacing(6)
        mode_top_row.addWidget(self.research_lab_mode_combo, 1)
        mode_top_row.addWidget(self.guided_readability_toggle)
        mode_layout.addLayout(mode_top_row)
        mode_layout.addWidget(self.research_lab_mode_hint)
        mode_layout.addWidget(self.config_guided_summary_label)
        mode_group.setLayout(mode_layout)
        config_layout.addWidget(mode_group)
        self.research_lab_mode_combo.currentIndexChanged.connect(self._on_research_lab_mode_changed)

        # 目前回測設定脈絡卡：第一眼看懂模式、標的、區間與交易成本口徑
        self.config_quick_context_card = QFrame(self)
        self.config_quick_context_card.setObjectName("backtestConfigQuickContextCard")
        self.config_quick_context_card.setStyleSheet(
            f"QFrame#backtestConfigQuickContextCard {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_2};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        qctx_layout = QVBoxLayout(self.config_quick_context_card)
        qctx_layout.setContentsMargins(10, 8, 10, 8)
        qctx_layout.setSpacing(3)
        qctx_title = QLabel("目前設定摘要（待執行參數）", self.config_quick_context_card)
        qctx_title.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.accent};"
        )
        self.config_quick_context_label = QLabel("尚未讀取設定", self.config_quick_context_card)
        self.config_quick_context_label.setObjectName("backtestConfigQuickContextLabel")
        self.config_quick_context_label.setWordWrap(True)
        self.config_quick_context_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        qctx_layout.addWidget(qctx_title)
        qctx_layout.addWidget(self.config_quick_context_label)
        config_layout.addWidget(self.config_quick_context_card)
        self.config_quick_context_card.hide()

        registry_error = getattr(self.parent_view, "research_run_service_error", None)
        if registry_error:
            self.research_registry_status_label = QLabel(
                "研究 Registry 儲存目前不可用；回測與唯讀證據仍可使用，"
                f"但保存／歷史比較暫停。原因：{registry_error}"
            )
            self.research_registry_status_label.setWordWrap(True)
            self.research_registry_status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.research_registry_status_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.status_warning}; background: #221a10; border: 1px solid #92400e; "
                "border-radius: 6px; padding: 6px;"
            )
            config_layout.addWidget(self.research_registry_status_label)
        else:
            self.research_registry_status_label = None

        # ========== 策略預設區塊 ==========
        if self.parent_view.preset_service:
            self.strategy_preset_group = QGroupBox("策略來源 / 預設")
            preset_layout = QVBoxLayout()

            preset_row = QHBoxLayout()
            self.preset_combo = QComboBox()
            self.preset_combo.setEditable(False)
            self._stabilize_combo_width(self.preset_combo)
            preset_row.addWidget(self.preset_combo)

            preset_btn_row = QHBoxLayout()
            self.save_preset_btn = QPushButton("儲存")
            self.save_preset_btn.setMaximumWidth(60)
            self.save_preset_btn.clicked.connect(lambda: self.parent_view._save_preset())
            preset_btn_row.addWidget(self.save_preset_btn)

            self.load_preset_btn = QPushButton("載入")
            self.load_preset_btn.setMaximumWidth(60)
            self.load_preset_btn.clicked.connect(lambda: self.parent_view._load_preset())
            preset_btn_row.addWidget(self.load_preset_btn)

            self.delete_preset_btn = QPushButton("刪除")
            self.delete_preset_btn.setMaximumWidth(60)
            self.delete_preset_btn.clicked.connect(lambda: self.parent_view._delete_preset())
            preset_btn_row.addWidget(self.delete_preset_btn)

            preset_layout.addLayout(preset_row)
            preset_layout.addLayout(preset_btn_row)
            self.strategy_preset_group.setLayout(preset_layout)
            config_layout.addWidget(self.strategy_preset_group)

            # 填滿預設下拉選單 (這會由 parent_view 的方法執行)
            self.parent_view._populate_preset_combo()
        else:
            self.strategy_preset_group = None
            self.preset_combo = None
            self.save_preset_btn = None
            self.load_preset_btn = None
            self.delete_preset_btn = None

        # ========== 輸入來源 ==========
        self.input_source_group = QGroupBox("輸入來源")
        config_form = self._input_source_form = QFormLayout()
        config_form.setContentsMargins(6, 5, 6, 5)
        config_form.setVerticalSpacing(4)

        # 建立股票選擇容器
        self.stock_selection_container = QWidget()
        stock_selection_layout = QFormLayout(self.stock_selection_container)
        stock_selection_layout.setContentsMargins(0, 0, 0, 0)

        # 股票代號（支援單一/清單模式；上層「實驗模式」已決定單股或清單時隱藏重複列並維持左緣切齊）
        self.stock_mode_combo = QComboBox()
        self.stock_mode_combo.addItems(["單一股票", "選股清單"])
        self.stock_mode_combo.currentTextChanged.connect(self._on_stock_mode_changed)
        self._stabilize_combo_width(self.stock_mode_combo)
        stock_selection_layout.addRow("模式:", self.stock_mode_combo)
        stock_selection_layout.setRowVisible(0, False)

        # 單一股票輸入
        self.stock_code_input = QLineEdit()
        self.stock_code_input.setPlaceholderText("例如：2330")
        stock_selection_layout.addRow("股票代號:", self.stock_code_input)

        # 選股清單（初始隱藏）
        self.watchlist_widget = QWidget()
        watchlist_layout = QVBoxLayout(self.watchlist_widget)
        watchlist_row = QHBoxLayout()
        self.watchlist_combo = QComboBox()
        self.watchlist_combo.setEditable(False)
        self._stabilize_combo_width(self.watchlist_combo)
        watchlist_row.addWidget(QLabel("清單:"))
        watchlist_row.addWidget(self.watchlist_combo)
        watchlist_btn = QPushButton("管理")
        watchlist_btn.setMaximumWidth(60)
        watchlist_btn.clicked.connect(lambda: self.parent_view._manage_watchlists())
        watchlist_row.addWidget(watchlist_btn)
        watchlist_layout.addLayout(watchlist_row)
        self.watchlist_status_label = QLabel("")
        self.watchlist_status_label.setObjectName("backtestWatchlistStatusLabel")
        self.watchlist_status_label.setAccessibleName("選股清單讀取狀態")
        self.watchlist_status_label.setWordWrap(True)
        self.watchlist_status_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.status_warning}; font-size: {MIDNIGHT_ANALYST.font_size_caption}pt;"
        )
        self.watchlist_status_label.hide()
        watchlist_layout.addWidget(self.watchlist_status_label)
        self.watchlist_widget.setVisible(False)
        stock_selection_layout.addRow(self.watchlist_widget)

        config_form.addRow(self.stock_selection_container)

        # 填滿 watchlist (由 parent_view 方法執行)
        self.parent_view._populate_watchlist_combo()

        # 日期範圍
        today_taipei = taipei_qdate()
        self.start_date = TodayAnchoredDateEdit()
        self.start_date.setDate(today_taipei.addYears(-1))
        self.start_date.setCalendarPopup(True)
        self.start_date.setDisplayFormat("yyyy-MM-dd")
        config_form.addRow("開始日期:", self.start_date)

        self.end_date = TodayAnchoredDateEdit()
        self.end_date.setDate(today_taipei)
        self.end_date.setCalendarPopup(True)
        self.end_date.setDisplayFormat("yyyy-MM-dd")
        config_form.addRow("結束日期:", self.end_date)

        self.input_source_group.setLayout(config_form)
        config_layout.addWidget(self.input_source_group)

        # ========== 策略與風控：資金成本 / 執行 ==========
        self.risk_cost_group = QGroupBox("策略與風控：資金成本 / 執行")
        risk_form = QFormLayout()

        # 初始資金
        self.capital_input = QDoubleSpinBox()
        self.capital_input.setRange(10000, 100000000)
        self.capital_input.setValue(1000000)
        self.capital_input.setPrefix("$ ")
        self.capital_input.setDecimals(0)
        if 'capital' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['capital']['tooltip_lines'])
            self.capital_input.setToolTip(tooltip_text)
        capital_box = QVBoxLayout()
        capital_box.setContentsMargins(0, 0, 0, 0)
        capital_box.setSpacing(3)
        capital_box.addWidget(self.capital_input)
        capital_presets_row = QHBoxLayout()
        capital_presets_row.setContentsMargins(0, 0, 0, 0)
        capital_presets_row.setSpacing(4)
        for label, amount in (("100萬", 1_000_000), ("300萬", 3_000_000), ("500萬", 5_000_000), ("1000萬", 10_000_000)):
            btn = QPushButton(label)
            btn.setObjectName(f"backtestCapitalPreset_{amount}")
            btn.setProperty("density", "compact")
            btn.setAccessibleName(f"將初始資金設為 {label}")
            btn.clicked.connect(lambda _checked=False, value=amount: self.capital_input.setValue(value))
            capital_presets_row.addWidget(btn)
        capital_box.addLayout(capital_presets_row)
        risk_form.addRow("初始資金:", capital_box)

        # 交易單位（預設零股 1 股，避免 100 萬本金遇到股價 > 1,000 元之高價股直接 0 成交）
        self.trade_unit_combo = QComboBox()
        self.trade_unit_combo.setObjectName("backtestTradeUnitCombo")
        self.trade_unit_combo.setAccessibleName("回測交易單位")
        self.trade_unit_combo.addItem("零股（1 股，支援高價股）", 1)
        self.trade_unit_combo.addItem("整張（1,000 股，台股標準）", 1000)
        self.trade_unit_combo.setCurrentIndex(0)
        self.trade_unit_combo.setToolTip(
            "整張（1,000 股）遇到股價高於「本金 ÷ 1,000」時會無法成交並顯示 0 筆；"
            "零股（1 股）可正常測試高價股與小額本金。"
        )
        self._stabilize_combo_width(self.trade_unit_combo)
        risk_form.addRow("交易單位:", self.trade_unit_combo)

        # 手續費
        self.fee_bps_input = QDoubleSpinBox()
        self.fee_bps_input.setRange(0, 1000)
        self.fee_bps_input.setValue(14.25)
        self.fee_bps_input.setSuffix(" bps")
        self.fee_bps_input.setDecimals(2)
        if 'fee_bps' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['fee_bps']['tooltip_lines'])
            self.fee_bps_input.setToolTip(tooltip_text)
        risk_form.addRow("手續費:", self.fee_bps_input)

        # 滑價
        self.slippage_bps_input = QDoubleSpinBox()
        self.slippage_bps_input.setRange(0, 1000)
        self.slippage_bps_input.setValue(5.0)
        self.slippage_bps_input.setSuffix(" bps")
        self.slippage_bps_input.setDecimals(2)
        if 'slippage_bps' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['slippage_bps']['tooltip_lines'])
            self.slippage_bps_input.setToolTip(tooltip_text)
        risk_form.addRow("滑價:", self.slippage_bps_input)

        # 執行價格
        self.execution_price_combo = QComboBox()
        self.execution_price_combo.addItems(["下一根K開盤價 (next_open)", "當根K收盤價 (close)"])
        self.execution_price_combo.setCurrentIndex(0)
        self._stabilize_combo_width(self.execution_price_combo)
        self.execution_price_combo.setMinimumWidth(320)
        if 'execution_price' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['execution_price']['tooltip_lines'])
            self.execution_price_combo.setToolTip(tooltip_text)
        risk_form.addRow("執行價格:", self.execution_price_combo)

        # 停損停利模式
        self.stop_profit_mode_combo = QComboBox()
        self.stop_profit_mode_combo.addItems(["百分比模式", "ATR 倍數模式"])
        self.stop_profit_mode_combo.setCurrentIndex(0)
        self.stop_profit_mode_combo.currentTextChanged.connect(self._on_stop_profit_mode_changed)
        self._stabilize_combo_width(self.stop_profit_mode_combo)
        if 'stop_profit_mode' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['stop_profit_mode']['tooltip_lines'])
            self.stop_profit_mode_combo.setToolTip(tooltip_text)
        risk_form.addRow("停損停利模式:", self.stop_profit_mode_combo)

        # 停損（%）
        self.stop_loss_input = QDoubleSpinBox()
        self.stop_loss_input.setRange(0, 50)
        self.stop_loss_input.setValue(0)
        self.stop_loss_input.setSuffix("%")
        self.stop_loss_input.setDecimals(2)
        self.stop_loss_input.setSpecialValueText("關閉")
        if 'stop_loss_pct' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['stop_loss_pct']['tooltip_lines'])
            self.stop_loss_input.setToolTip(tooltip_text)
        risk_form.addRow("停損 (%):", self.stop_loss_input)

        # 停利（%）
        self.take_profit_input = QDoubleSpinBox()
        self.take_profit_input.setRange(0, 100)
        self.take_profit_input.setValue(0)
        self.take_profit_input.setSuffix("%")
        self.take_profit_input.setDecimals(2)
        self.take_profit_input.setSpecialValueText("關閉")
        if 'take_profit_pct' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['take_profit_pct']['tooltip_lines'])
            self.take_profit_input.setToolTip(tooltip_text)
        risk_form.addRow("停利 (%):", self.take_profit_input)

        # 停損（ATR）
        self.stop_loss_atr_input = QDoubleSpinBox()
        self.stop_loss_atr_input.setRange(0, 10)
        self.stop_loss_atr_input.setValue(0)
        self.stop_loss_atr_input.setSuffix(" × ATR")
        self.stop_loss_atr_input.setDecimals(2)
        self.stop_loss_atr_input.setSpecialValueText("關閉")
        self.stop_loss_atr_input.setVisible(False)
        if 'stop_loss_atr' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['stop_loss_atr']['tooltip_lines'])
            self.stop_loss_atr_input.setToolTip(tooltip_text)
        risk_form.addRow("停損 (ATR):", self.stop_loss_atr_input)

        # 停利（ATR）
        self.take_profit_atr_input = QDoubleSpinBox()
        self.take_profit_atr_input.setRange(0, 20)
        self.take_profit_atr_input.setValue(0)
        self.take_profit_atr_input.setSuffix(" × ATR")
        self.take_profit_atr_input.setDecimals(2)
        self.take_profit_atr_input.setSpecialValueText("關閉")
        self.take_profit_atr_input.setVisible(False)
        if 'take_profit_atr' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['take_profit_atr']['tooltip_lines'])
            self.take_profit_atr_input.setToolTip(tooltip_text)
        risk_form.addRow("停利 (ATR):", self.take_profit_atr_input)

        self.risk_assumption_summary = QLabel()
        self.risk_assumption_summary.setWordWrap(True)
        self.risk_assumption_summary.setAccessibleName("資金與成本假設摘要")
        self.risk_assumption_summary.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            "border-radius: 5px; padding: 6px; font-size: 12px;"
        )
        self._risk_details_visible = False
        self.risk_details_toggle = QToolButton()
        self.risk_details_toggle.setText("修改資金與風控設定")
        self.risk_details_toggle.setCheckable(True)
        self.risk_details_toggle.setAccessibleName("修改資金與風控設定")
        self.risk_details_toggle.setToolTip(
            "只展開資金、成本、成交與停損停利欄位；不會重設目前值。"
        )
        self.risk_details_toggle.toggled.connect(self._toggle_risk_details)
        self.risk_advanced_widget = QWidget()
        self.risk_advanced_widget.setLayout(risk_form)
        self.risk_advanced_widget.setVisible(False)
        risk_layout = QVBoxLayout()
        risk_layout.setContentsMargins(6, 5, 6, 5)
        risk_layout.setSpacing(4)
        risk_layout.addWidget(self.risk_assumption_summary)
        risk_layout.addWidget(self.risk_details_toggle)
        risk_layout.addWidget(self.risk_advanced_widget)
        self.risk_cost_group.setLayout(risk_layout)
        for control in (
            self.capital_input,
            self.trade_unit_combo,
            self.fee_bps_input,
            self.slippage_bps_input,
            self.execution_price_combo,
            self.stop_profit_mode_combo,
            self.stop_loss_input,
            self.take_profit_input,
            self.stop_loss_atr_input,
            self.take_profit_atr_input,
        ):
            if hasattr(control, "valueChanged"):
                control.valueChanged.connect(self._update_risk_assumption_summary)
            elif hasattr(control, "currentTextChanged"):
                control.currentTextChanged.connect(self._update_risk_assumption_summary)
        self._update_risk_assumption_summary()
        config_layout.addWidget(self.risk_cost_group)

        # ========== 部位 Sizing 配置 ==========
        self.sizing_group = QGroupBox("策略與風控：部位 Sizing")
        sizing_form = QFormLayout()

        self.sizing_mode_combo = QComboBox()
        self.sizing_mode_combo.addItems(["全倉", "固定金額", "風險百分比"])
        self.sizing_mode_combo.currentTextChanged.connect(self._on_sizing_mode_changed)
        self._stabilize_combo_width(self.sizing_mode_combo)
        if 'sizing_mode' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['sizing_mode']['tooltip_lines'])
            self.sizing_mode_combo.setToolTip(tooltip_text)
        sizing_form.addRow("Sizing 模式:", self.sizing_mode_combo)

        self.fixed_amount_input = QDoubleSpinBox()
        self.fixed_amount_input.setRange(10000, 10000000)
        self.fixed_amount_input.setValue(100000)
        self.fixed_amount_input.setPrefix("$ ")
        self.fixed_amount_input.setDecimals(0)
        self.fixed_amount_input.setVisible(False)
        if 'fixed_amount' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['fixed_amount']['tooltip_lines'])
            self.fixed_amount_input.setToolTip(tooltip_text)
        sizing_form.addRow("固定金額:", self.fixed_amount_input)

        self.risk_pct_input = QDoubleSpinBox()
        self.risk_pct_input.setRange(0.1, 10)
        self.risk_pct_input.setValue(2.0)
        self.risk_pct_input.setSuffix("%")
        self.risk_pct_input.setDecimals(1)
        self.risk_pct_input.setVisible(False)
        if 'risk_pct' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['risk_pct']['tooltip_lines'])
            self.risk_pct_input.setToolTip(tooltip_text)
        sizing_form.addRow("風險百分比:", self.risk_pct_input)

        self.sizing_group.setLayout(sizing_form)
        config_layout.addWidget(self.sizing_group)

        # ========== 部位管理配置 ==========
        self.position_mgmt_group = QGroupBox("策略與風控：部位管理")
        position_mgmt_form = QFormLayout()

        self.max_positions_input = QSpinBox()
        self.max_positions_input.setRange(0, 50)
        self.max_positions_input.setValue(0)
        self.max_positions_input.setSpecialValueText("無限制")
        if 'max_positions' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['max_positions']['tooltip_lines'])
            self.max_positions_input.setToolTip(tooltip_text)
        position_mgmt_form.addRow("最大持有部位數:", self.max_positions_input)

        self.position_sizing_combo = QComboBox()
        self.position_sizing_combo.addItems(["等權重", "分數加權", "波動調整"])
        self.position_sizing_combo.setCurrentIndex(0)
        self._stabilize_combo_width(self.position_sizing_combo)
        if 'position_sizing' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['position_sizing']['tooltip_lines'])
            self.position_sizing_combo.setToolTip(tooltip_text)
        position_mgmt_form.addRow("部位加權方式:", self.position_sizing_combo)

        self.allow_pyramid_checkbox = QCheckBox("允許加碼（金字塔式建倉）")
        self.allow_pyramid_checkbox.setChecked(False)
        if 'allow_pyramid' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['allow_pyramid']['tooltip_lines'])
            self.allow_pyramid_checkbox.setToolTip(tooltip_text)
        position_mgmt_form.addRow(self.allow_pyramid_checkbox)

        self.allow_reentry_checkbox = QCheckBox("允許重新進場")
        self.allow_reentry_checkbox.setChecked(True)
        self.allow_reentry_checkbox.toggled.connect(self._on_allow_reentry_changed)
        if 'allow_reentry' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['allow_reentry']['tooltip_lines'])
            self.allow_reentry_checkbox.setToolTip(tooltip_text)
        position_mgmt_form.addRow(self.allow_reentry_checkbox)

        self.reentry_cooldown_input = QSpinBox()
        self.reentry_cooldown_input.setRange(0, 30)
        self.reentry_cooldown_input.setValue(5)
        self.reentry_cooldown_input.setSuffix(" 天")
        if 'reentry_cooldown_days' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['reentry_cooldown_days']['tooltip_lines'])
            self.reentry_cooldown_input.setToolTip(tooltip_text)
        position_mgmt_form.addRow("重新進場冷卻天數:", self.reentry_cooldown_input)

        self.position_mgmt_group.setLayout(position_mgmt_form)
        config_layout.addWidget(self.position_mgmt_group)

        # ========== 市場限制配置 ==========
        self.market_constraints_group = QGroupBox("策略與風控：市場限制")
        market_constraints_form = QFormLayout()

        self.enable_limit_checkbox = QCheckBox("啟用漲跌停限制")
        self.enable_limit_checkbox.setChecked(True)
        if 'enable_limit' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['enable_limit']['tooltip_lines'])
            self.enable_limit_checkbox.setToolTip(tooltip_text)
        market_constraints_form.addRow(self.enable_limit_checkbox)

        self.enable_volume_checkbox = QCheckBox("啟用成交量約束")
        self.enable_volume_checkbox.setChecked(True)
        if 'enable_volume' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['enable_volume']['tooltip_lines'])
            self.enable_volume_checkbox.setToolTip(tooltip_text)
        market_constraints_form.addRow(self.enable_volume_checkbox)

        self.max_participation_input = QDoubleSpinBox()
        self.max_participation_input.setRange(0.1, 50)
        self.max_participation_input.setValue(5.0)
        self.max_participation_input.setSuffix("%")
        self.max_participation_input.setDecimals(1)
        if 'max_participation' in self.parameter_descriptions:
            tooltip_text = '\n'.join(self.parameter_descriptions['max_participation']['tooltip_lines'])
            self.max_participation_input.setToolTip(tooltip_text)
        market_constraints_form.addRow("最大參與率:", self.max_participation_input)

        self.market_constraints_group.setLayout(market_constraints_form)
        config_layout.addWidget(self.market_constraints_group)

        # ========== 策略與風控：策略配置 ==========
        self.strategy_config_group = QGroupBox("策略與風控：策略配置")
        strategy_layout = QVBoxLayout()
        strategy_layout.setContentsMargins(6, 5, 6, 5)
        strategy_layout.setSpacing(4)

        self.strategy_selector_label = QLabel("策略：")
        strategy_layout.addWidget(self.strategy_selector_label)
        self.strategy_combo = QComboBox()
        self._stabilize_combo_width(self.strategy_combo)
        strategy_layout.addWidget(self.strategy_combo)

        self.strategy_guided_summary_label = QLabel(
            "選擇要檢查的策略；詳細參數與技術說明可按「顯示進階研究設定」。"
        )
        self.strategy_guided_summary_label.setWordWrap(True)
        self.strategy_guided_summary_label.setAccessibleName("策略選擇白話摘要")
        self.strategy_guided_summary_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        strategy_layout.addWidget(self.strategy_guided_summary_label)

        self.params_widget = QWidget()
        self.params_layout = QFormLayout(self.params_widget)
        strategy_layout.addWidget(self.params_widget)

        self.strategy_desc = QLabel()
        self.strategy_desc.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
        )
        self.strategy_desc.setWordWrap(True)
        strategy_layout.addWidget(self.strategy_desc)
        self.rule_card_button = QPushButton("查看版本化規則說明")
        self.rule_card_button.setAccessibleName("查看目前回測設定的版本化規則說明")
        self.rule_card_button.clicked.connect(self.parent_view._show_strategy_rule_card)
        strategy_layout.addWidget(self.rule_card_button)

        self.strategy_combo.currentTextChanged.connect(lambda: self.parent_view._on_strategy_changed())
        self.strategy_combo.currentTextChanged.connect(
            lambda _text: self._update_strategy_guided_summary()
        )
        self.strategy_combo.currentTextChanged.connect(
            lambda _text: self._apply_readability_visibility()
        )

        self.strategy_config_group.setLayout(strategy_layout)
        config_layout.addWidget(self.strategy_config_group)

        # 填滿策略 (由 parent_view 的方法執行)
        self.parent_view._populate_strategy_combo()
        self.parent_view._on_strategy_changed()
        self._update_strategy_guided_summary()
        for control in (
            self.stock_mode_combo,
            self.stock_code_input,
            self.watchlist_combo,
            self.start_date,
            self.end_date,
            self.strategy_combo,
            self.research_lab_mode_combo,
            self.capital_input,
            self.fee_bps_input,
            self.slippage_bps_input,
            self.execution_price_combo,
        ):
            if hasattr(control, "textChanged"):
                control.textChanged.connect(self._update_config_quick_context)
            elif hasattr(control, "dateChanged"):
                control.dateChanged.connect(self._update_config_quick_context)
            elif hasattr(control, "valueChanged"):
                control.valueChanged.connect(self._update_config_quick_context)
            elif hasattr(control, "currentTextChanged"):
                control.currentTextChanged.connect(self._update_config_quick_context)
        self._update_config_quick_context()

        # ========== 參數最佳化區塊 ==========
        if self.parent_view.optimizer_service:
            self.optimization_group = QGroupBox("進階驗證：參數最佳化")
            self.optimization_group.setCheckable(True)
            self.optimization_group.setChecked(False)
            self.optimization_group.toggled.connect(self._on_optimization_toggled)
            optimization_layout = QVBoxLayout()

            objective_row = QHBoxLayout()
            objective_row.addWidget(QLabel("目標指標:"))
            self.objective_combo = QComboBox()
            self.objective_combo.addItems(["夏普比率", "年化報酬率", "CAGR-MDD權衡"])
            self._stabilize_combo_width(self.objective_combo)
            if 'optimization_objective' in self.parameter_descriptions:
                tooltip_text = '\n'.join(self.parameter_descriptions['optimization_objective']['tooltip_lines'])
                self.objective_combo.setToolTip(tooltip_text)
            objective_row.addWidget(self.objective_combo)
            optimization_layout.addLayout(objective_row)

            worker_row = QHBoxLayout()
            worker_row.addWidget(QLabel("工作線程數:"))
            self.optimizer_worker_count = QSpinBox()
            self.optimizer_worker_count.setRange(1, 8)
            default_workers = min(max(1, getattr(self.parent_view.optimizer_service, "max_workers", 1)), 8)
            self.optimizer_worker_count.setValue(default_workers)
            self.optimizer_worker_count.setToolTip(
                "參數最佳化使用 ThreadPoolExecutor，保守限制 1 到 8 個工作線程。"
            )
            worker_row.addWidget(self.optimizer_worker_count)
            worker_row.addStretch()
            optimization_layout.addLayout(worker_row)

            self.optimizer_runtime_hint = QLabel(
                "最佳化會先預載單股資料；SQLite 啟用時優先讀 SQLite，缺資料或讀取失敗才 fallback CSV。"
                "目前使用 ThreadPool，不是 ProcessPool；大型範圍執行前會先顯示組合數與取消提示。"
            )
            self.optimizer_runtime_hint.setWordWrap(True)
            self.optimizer_runtime_hint.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
            )
            optimization_layout.addWidget(self.optimizer_runtime_hint)

            self.optimization_params_widget = QWidget()
            self.optimization_params_widget.setMinimumWidth(320)
            self.optimization_params_layout = QFormLayout(self.optimization_params_widget)
            optimization_layout.addWidget(self.optimization_params_widget)

            self.strategy_combo.currentTextChanged.connect(lambda: self.parent_view._update_optimization_params_form())

            # 使用 QTimer 延遲更新，確保 UI 初始化完成後再繪製
            QTimer.singleShot(
                100,
                self,
                lambda: self.parent_view._update_optimization_params_form(),
            )

            self.optimize_btn = QPushButton("執行參數掃描")
            self.optimize_btn.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_primary}; border: 1px solid {MIDNIGHT_ANALYST.accent}; border-radius: 4px; padding: 4px 12px;")
            self.optimize_btn.clicked.connect(lambda: self.parent_view._execute_optimization())
            self.optimize_btn.setAccessibleName("參數最佳化相容執行按鈕")
            self.optimize_btn.setToolTip("目前由下方唯一主要執行按鈕依模式觸發；此相容按鈕不在畫面顯示")
            self.optimize_btn.setVisible(False)
            optimization_layout.addWidget(self.optimize_btn)

            self.optimization_group.setLayout(optimization_layout)
            config_layout.addWidget(self.optimization_group)
        else:
            self.optimization_group = None
            self.objective_combo = None
            self.optimizer_worker_count = None
            self.optimizer_runtime_hint = None
            self.optimization_params_widget = None
            self.optimization_params_layout = None
            self.optimize_btn = None

        # ========== Walk-forward 驗證區塊 ==========
        if self.parent_view.walkforward_service:
            self.wf_group = QGroupBox("進階驗證：Walk-forward 驗證")
            self.wf_group.setCheckable(True)
            self.wf_group.setChecked(False)
            self.wf_group.toggled.connect(self._on_wf_group_toggled)
            wf_layout = QVBoxLayout()

            wf_mode_row = QHBoxLayout()
            wf_mode_row.addWidget(QLabel("模式:"))
            self.wf_mode_combo = QComboBox()
            self.wf_mode_combo.addItems(["Train-Test Split", "Walk-forward"])
            self._stabilize_combo_width(self.wf_mode_combo)
            if 'walkforward_mode' in self.parameter_descriptions:
                tooltip_text = '\n'.join(self.parameter_descriptions['walkforward_mode']['tooltip_lines'])
                self.wf_mode_combo.setToolTip(tooltip_text)
            wf_mode_row.addWidget(self.wf_mode_combo)
            wf_layout.addLayout(wf_mode_row)

            self.wf_split_widget = QWidget()
            wf_split_layout = QFormLayout(self.wf_split_widget)
            self.wf_train_ratio = QDoubleSpinBox()
            self.wf_train_ratio.setRange(0.1, 0.9)
            self.wf_train_ratio.setValue(0.7)
            self.wf_train_ratio.setSingleStep(0.1)
            self.wf_train_ratio.setDecimals(1)
            self.wf_train_ratio.setSuffix(" (訓練比例)")
            wf_split_layout.addRow("訓練/測試比例:", self.wf_train_ratio)
            wf_layout.addWidget(self.wf_split_widget)

            self.wf_wf_widget = QWidget()
            wf_wf_layout = QFormLayout(self.wf_wf_widget)
            self.wf_train_months = QSpinBox()
            self.wf_train_months.setRange(1, 24)
            self.wf_train_months.setValue(6)
            wf_wf_layout.addRow("訓練期（月）:", self.wf_train_months)

            self.wf_test_months = QSpinBox()
            self.wf_test_months.setRange(1, 12)
            self.wf_test_months.setValue(3)
            wf_wf_layout.addRow("測試期（月）:", self.wf_test_months)

            self.wf_step_months = QSpinBox()
            self.wf_step_months.setRange(1, 12)
            self.wf_step_months.setValue(3)
            wf_wf_layout.addRow("步進（月）:", self.wf_step_months)

            self.wf_wf_widget.setVisible(False)
            wf_layout.addWidget(self.wf_wf_widget)

            def on_wf_mode_changed(mode):
                if mode == "Train-Test Split":
                    self.wf_split_widget.setVisible(True)
                    self.wf_wf_widget.setVisible(False)
                else:
                    self.wf_split_widget.setVisible(False)
                    self.wf_wf_widget.setVisible(True)

            self.wf_mode_combo.currentTextChanged.connect(on_wf_mode_changed)

            self.wf_execute_btn = QPushButton("執行驗證")
            self.wf_execute_btn.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_primary}; border: 1px solid {MIDNIGHT_ANALYST.status_warning}; border-radius: 4px; padding: 4px 12px;")
            self.wf_execute_btn.clicked.connect(lambda: self.parent_view._execute_walkforward())
            self.wf_execute_btn.setAccessibleName("Walk-forward 相容執行按鈕")
            self.wf_execute_btn.setToolTip("目前由下方唯一主要執行按鈕依模式觸發；此相容按鈕不在畫面顯示")
            self.wf_execute_btn.setVisible(False)
            wf_layout.addWidget(self.wf_execute_btn)

            self.wf_group.setLayout(wf_layout)
            config_layout.addWidget(self.wf_group)
        else:
            self.wf_group = None
            self.wf_mode_combo = None
            self.wf_split_widget = None
            self.wf_train_ratio = None
            self.wf_wf_widget = None
            self.wf_train_months = None
            self.wf_test_months = None
            self.wf_step_months = None
            self.wf_execute_btn = None

        # ========== 推薦回放設定 ==========
        self.recommendation_portfolio_group = QGroupBox("推薦回放設定")
        self.recommendation_portfolio_group.setMinimumWidth(320)
        self.recommendation_portfolio_group.setCheckable(True)
        self.recommendation_portfolio_group.setChecked(False)
        recommendation_portfolio_layout = QVBoxLayout()

        profile_row = QHBoxLayout()
        profile_row.addWidget(QLabel("Profile:"))
        self.recommendation_portfolio_profile_label = QLabel("尚未從推薦頁載入")
        profile_row.addWidget(self.recommendation_portfolio_profile_label)
        profile_row.addStretch()
        recommendation_portfolio_layout.addLayout(profile_row)

        recommendation_portfolio_form = QFormLayout()
        self.recommendation_portfolio_top_n = QSpinBox()
        self.recommendation_portfolio_top_n.setRange(1, 50)
        self.recommendation_portfolio_top_n.setValue(5)
        recommendation_portfolio_form.addRow("每次推薦檔數:", self.recommendation_portfolio_top_n)

        self.recommendation_portfolio_max_stocks = QSpinBox()
        self.recommendation_portfolio_max_stocks.setRange(10, 500)
        self.recommendation_portfolio_max_stocks.setValue(50)
        self.recommendation_portfolio_max_stocks.setSingleStep(10)
        recommendation_portfolio_form.addRow("每期候選上限:", self.recommendation_portfolio_max_stocks)

        self.recommendation_portfolio_holding_days = QSpinBox()
        self.recommendation_portfolio_holding_days.setRange(1, 60)
        self.recommendation_portfolio_holding_days.setValue(5)
        recommendation_portfolio_form.addRow("持有天數:", self.recommendation_portfolio_holding_days)

        self.recommendation_portfolio_rebalance = QComboBox()
        self.recommendation_portfolio_rebalance.addItems(["每週重播", "只跑一次"])
        self._stabilize_combo_width(self.recommendation_portfolio_rebalance)
        self.recommendation_portfolio_rebalance.setToolTip(
            "每週重播：在回測期間依週期重新執行推薦並調整持股。\n"
            "只跑一次：只在起始日建立一次推薦組合，後續不再重播推薦。"
        )
        recommendation_portfolio_form.addRow("重播頻率:", self.recommendation_portfolio_rebalance)

        self.recommendation_portfolio_allocation = QComboBox()
        self.recommendation_portfolio_allocation.addItems(["等權配置", "分數加權"])
        self._stabilize_combo_width(self.recommendation_portfolio_allocation)
        self.recommendation_portfolio_allocation.setToolTip(
            "等權配置：入選股票平均分配資金。\n"
            "分數加權：依推薦分數提高高分股票權重，會讓資金更集中。"
        )
        recommendation_portfolio_form.addRow("資金配置:", self.recommendation_portfolio_allocation)
        recommendation_portfolio_layout.addLayout(recommendation_portfolio_form)

        self.execute_recommendation_portfolio_btn = QPushButton("執行推薦回放")
        self.execute_recommendation_portfolio_btn.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_primary}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; padding: 4px 12px;")
        self.execute_recommendation_portfolio_btn.clicked.connect(lambda: self.parent_view._execute_recommendation_portfolio_backtest())
        self.execute_recommendation_portfolio_btn.setAccessibleName("推薦回放相容執行按鈕")
        self.execute_recommendation_portfolio_btn.setToolTip("目前由下方唯一主要執行按鈕觸發；此相容按鈕不在畫面顯示")
        self.execute_recommendation_portfolio_btn.setVisible(False)
        recommendation_portfolio_layout.addWidget(self.execute_recommendation_portfolio_btn)

        # 推薦組合回測保存與歷史管理
        if self.parent_view.portfolio_run_repository:
            portfolio_btn_row = QHBoxLayout()
            self.save_portfolio_result_btn = QPushButton("保存推薦回放")
            self.save_portfolio_result_btn.setEnabled(False)
            self.save_portfolio_result_btn.clicked.connect(lambda: self.parent_view._save_recommendation_portfolio_result())
            portfolio_btn_row.addWidget(self.save_portfolio_result_btn)

            self.delete_portfolio_result_btn = QPushButton("刪除推薦回放")
            self.delete_portfolio_result_btn.setEnabled(False)
            self.delete_portfolio_result_btn.clicked.connect(lambda: self.parent_view._delete_recommendation_portfolio_result())
            portfolio_btn_row.addWidget(self.delete_portfolio_result_btn)

            self.promote_portfolio_result_btn = QPushButton("升級策略版本")
            self.promote_portfolio_result_btn.setEnabled(False)
            self.promote_portfolio_result_btn.clicked.connect(lambda: self.parent_view._promote_recommendation_portfolio_result())
            portfolio_btn_row.addWidget(self.promote_portfolio_result_btn)
            recommendation_portfolio_layout.addLayout(portfolio_btn_row)

            portfolio_history_row = QHBoxLayout()
            portfolio_history_row.addWidget(QLabel("歷史記錄:"))
            self.portfolio_history_combo = QComboBox()
            self._stabilize_combo_width(self.portfolio_history_combo)
            self.portfolio_history_combo.currentIndexChanged.connect(lambda idx: self.parent_view._on_portfolio_history_changed(idx))
            self.portfolio_history_combo.activated.connect(lambda idx: self.parent_view._on_portfolio_history_activated(idx))
            portfolio_history_row.addWidget(self.portfolio_history_combo)
            self.retry_portfolio_history_btn = QPushButton("重試載入")
            self.retry_portfolio_history_btn.setVisible(False)
            self.retry_portfolio_history_btn.clicked.connect(lambda: self.parent_view._retry_portfolio_history_load())
            portfolio_history_row.addWidget(self.retry_portfolio_history_btn)
            recommendation_portfolio_layout.addLayout(portfolio_history_row)
        else:
            self.save_portfolio_result_btn = None
            self.delete_portfolio_result_btn = None
            self.promote_portfolio_result_btn = None
            self.portfolio_history_combo = None
            self.retry_portfolio_history_btn = None

        self.recommendation_portfolio_group.setLayout(recommendation_portfolio_layout)
        config_layout.addWidget(self.recommendation_portfolio_group)

        # ========== 執行與下一步 ==========
        execute_row = QHBoxLayout()
        self.execute_btn = QPushButton("執行實驗")
        self.execute_btn.setMinimumHeight(40)
        self.execute_btn.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.app_bg}; font-weight: bold; border-radius: 4px; padding: 6px 16px;")
        self.execute_btn.setAccessibleName("主要執行回測")
        self.execute_btn.setToolTip("依目前研究模式與最佳化／Walk-forward 選擇執行唯一主要動作")
        self.execute_btn.clicked.connect(lambda: self.parent_view._execute_backtest())
        execute_row.addWidget(self.execute_btn)

        # 保存結果按鈕
        if self.parent_view.run_repository:
            self.save_result_btn = QPushButton("保存結果")
            self.save_result_btn.setMaximumWidth(100)
            self.save_result_btn.setEnabled(False)
            self.save_result_btn.setToolTip("完成單股回測後可保存成 Registry run。")
            self.save_result_btn.clicked.connect(lambda: self.parent_view._save_backtest_result())
            execute_row.addWidget(self.save_result_btn)
        else:
            self.save_result_btn = None

        # Promote 按鈕
        if self.parent_view.promotion_service:
            self.promote_btn = QPushButton("升級為策略版本")
            self.promote_btn.setMaximumWidth(120)
            self.promote_btn.setEnabled(False)
            self.promote_btn.setToolTip("先保存回測結果後，才能進入策略版本升級條件檢查。")
            self.promote_btn.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_primary}; border: 1px solid {MIDNIGHT_ANALYST.accent}; font-weight: bold; border-radius: 4px;")
            self.promote_btn.clicked.connect(lambda: self.parent_view._promote_backtest_result())
            execute_row.addWidget(self.promote_btn)
        else:
            self.promote_btn = None

        # 進度列與狀態
        progress_widget = QWidget()
        progress_layout = QVBoxLayout(progress_widget)
        progress_layout.setContentsMargins(0, 0, 0, 0)
        progress_layout.setSpacing(2)

        self.progress_label = QLabel("")
        self.progress_label.setVisible(False)
        self.progress_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10pt;")
        progress_layout.addWidget(self.progress_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        progress_layout.addWidget(self.progress_bar)

        # 取消執行按鈕
        self.cancel_btn = QPushButton("取消執行")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.setMinimumHeight(30)
        self.cancel_btn.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.danger}; color: white; font-weight: bold; border-radius: 4px;")
        self.cancel_btn.clicked.connect(lambda: self.parent_view._on_cancel_clicked())
        progress_layout.addWidget(self.cancel_btn)

        # 並行開關 (防呆：僅在批次選股模式顯示)
        self.parallel_checkbox = QCheckBox("啟用多核心並行 (僅適用大批次回測)")
        self.parallel_checkbox.setChecked(False)
        self.parallel_checkbox.setVisible(False)

        execution_group = QGroupBox("執行與下一步")
        self.execution_group = execution_group
        self._config_layout = config_layout
        execution_layout = QVBoxLayout()
        execution_layout.setContentsMargins(8, 6, 8, 6)
        execution_layout.setSpacing(6)
        execution_layout.addWidget(self.parallel_checkbox)
        self.execution_intent_label = QLabel()
        self.execution_intent_label.setWordWrap(True)
        self.execution_intent_label.setAccessibleName("本次執行意圖")
        self.execution_intent_label.setToolTip("說明主要執行按鈕目前會執行的工作與輸入母體")
        self.execution_intent_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; "
            f"background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
            "border-radius: 5px; padding: 6px; font-size: 12px;"
        )
        execution_layout.addWidget(self.execution_intent_label)
        execution_layout.addLayout(execute_row)
        execution_layout.addWidget(progress_widget)
        execution_group.setLayout(execution_layout)
        config_layout.addWidget(execution_group)

        # 將核心欄位（輸入來源、策略配置、資金成本）置頂，避免摘要與預設清單把代號和日期擠出首屏
        for anchor, widget in (
            (1, self.input_source_group),
            (2, self.strategy_config_group),
            (3, self.risk_cost_group),
        ):
            config_layout.removeWidget(widget)
            config_layout.insertWidget(anchor, widget)

        self.single_pane_results_btn = QPushButton("查看實驗結果 →", self)
        self.single_pane_results_btn.setObjectName("backtestConfigFooterViewResults")
        self.single_pane_results_btn.setProperty("variant", "secondary")
        self.single_pane_results_btn.setToolTip("在窄視窗切換至實驗結果與圖表頁")
        self.single_pane_results_btn.clicked.connect(
            lambda: self.parent_view._set_config_panel_collapsed(True)
        )
        self.single_pane_results_btn.hide()
        config_layout.addWidget(self.single_pane_results_btn)

        config_layout.addStretch()
        self._apply_readability_visibility()

    # ========== UI 內部事件處理 ==========

    def _toggle_guided_details(self, checked: bool) -> None:
        """展開／收合進階設定；絕不重跑模式切換或重設控制項。"""

        self._guided_details_visible = bool(checked)
        self._apply_readability_visibility()
        self.guided_readability_toggle.setText(
            "隱藏進階研究設定" if checked else "顯示進階研究設定"
        )

    def _toggle_risk_details(self, checked: bool) -> None:
        """只展開資金／風控控制項，不修改任何控制項值。"""

        self._risk_details_visible = bool(checked)
        details_widget = getattr(self, "risk_advanced_widget", None)
        if details_widget is not None:
            details_widget.setVisible(bool(checked))
        toggle = getattr(self, "risk_details_toggle", None)
        if toggle is not None:
            toggle.setText(
                "隱藏資金與風控設定" if checked else "修改資金與風控設定"
            )

    @staticmethod
    def _set_visibility_if_widget(widget: object, visible: bool) -> None:
        """只對真正 Qt widget 套用純呈現 visibility，保留舊 mock contract。"""

        if isinstance(widget, QWidget):
            widget.setVisible(bool(visible))

    def use_product_layout(self) -> None:
        self.input_source_group.setTitle("基本設定")
        self.strategy_config_group.setTitle("策略細節")
        self._input_source_form.addRow(self.strategy_selector_label, self.strategy_combo)
        self._input_source_form.addRow(self.parallel_checkbox)
        self._apply_readability_visibility()

    def _apply_readability_visibility(self, mode_id: str | None = None) -> None:
        """依目前模式和純呈現開關調整可見性。"""

        advanced = bool(self._guided_details_visible)
        mode_id = str(
            mode_id or self.research_lab_mode_combo.currentData() or "single_stock"
        )
        is_replay = mode_id == "recommendation_replay"
        supports_advanced_research = mode_id in {
            "single_stock",
            "batch_stock",
            "fixed_basket",
            "strategy_research",
        }

        strategy_preset_group = getattr(self, "strategy_preset_group", None)
        if strategy_preset_group is not None:
            # 預設載入／保存是既有日常入口，保留其可見性；更深的驗證仍由開關控制。
            strategy_preset_group.setVisible(supports_advanced_research)
        if self.input_source_group is not None:
            self.input_source_group.setVisible(True)
        if self.risk_cost_group is not None:
            # 資金、手續費、滑價和回放固定契約是每日判讀需要的假設。
            self.risk_cost_group.setVisible(True)
        risk_advanced_widget = getattr(self, "risk_advanced_widget", None)
        if risk_advanced_widget is not None:
            self._set_visibility_if_widget(
                risk_advanced_widget, bool(getattr(self, "_risk_details_visible", False))
            )
        if self.sizing_group is not None:
            self._set_visibility_if_widget(self.sizing_group, advanced and not is_replay)
        if self.position_mgmt_group is not None:
            self._set_visibility_if_widget(
                self.position_mgmt_group, advanced and not is_replay
            )
        if self.market_constraints_group is not None:
            self._set_visibility_if_widget(
                self.market_constraints_group, advanced and not is_replay
            )
        if self.strategy_config_group is not None:
            self._set_visibility_if_widget(self.strategy_config_group, not is_replay)
        self.strategy_selector_label.setVisible(not is_replay)
        self.strategy_combo.setVisible(not is_replay)
        if hasattr(self, "params_widget") and self.params_widget is not None:
            optimization_group = getattr(self, "optimization_group", None)
            optimization_checked = bool(
                optimization_group is not None
                and optimization_group.isChecked()
            )
            self._set_visibility_if_widget(
                self.params_widget,
                advanced and not optimization_checked and not is_replay,
            )
        if hasattr(self, "strategy_desc") and self.strategy_desc is not None:
            self._set_visibility_if_widget(
                self.strategy_desc, advanced and not is_replay
            )
        optimization_group = getattr(self, "optimization_group", None)
        if optimization_group is not None:
            self._set_visibility_if_widget(
                optimization_group,
                advanced and mode_id in {"single_stock", "strategy_research"}
            )
        wf_group = getattr(self, "wf_group", None)
        if wf_group is not None:
            self._set_visibility_if_widget(
                wf_group,
                advanced and mode_id in {"single_stock", "strategy_research"}
            )
        recommendation_group = getattr(self, "recommendation_portfolio_group", None)
        if recommendation_group is not None:
            self._set_visibility_if_widget(recommendation_group, is_replay)

    def selected_lot_size(self) -> int:
        """回傳目前選擇的交易單位股數（1=零股、1000=整張）。"""
        combo = getattr(self, "trade_unit_combo", None)
        if combo is None:
            return 1000
        data = combo.currentData()
        if isinstance(data, int) and not isinstance(data, bool) and data >= 1:
            return data
        return 1000

    def _update_config_quick_context(self, *_args) -> None:
        """即時同步目前回測設定摘要卡（模式、標的、日期區間與成本口徑）。"""

        label = getattr(self, "config_quick_context_label", None)
        if label is None:
            return
        mode_text = self.research_lab_mode_combo.currentText().strip() or "未選擇"
        stock_mode = self.stock_mode_combo.currentText().strip() if hasattr(self, "stock_mode_combo") else "單一股票"
        if stock_mode == "單一股票":
            code = self.stock_code_input.text().strip() if hasattr(self, "stock_code_input") else ""
            target_text = f"單股 {code}" if code else "單股（尚未輸入代號）"
        else:
            wl = self.watchlist_combo.currentText().strip() if hasattr(self, "watchlist_combo") else ""
            target_text = f"清單「{wl or '未選'}」"
        start_str = self.start_date.date().toString("yyyy-MM-dd") if hasattr(self, "start_date") else "未知"
        end_str = self.end_date.date().toString("yyyy-MM-dd") if hasattr(self, "end_date") else "未知"
        strategy_name = self.strategy_combo.currentText().strip() if hasattr(self, "strategy_combo") else "未選擇"
        fee_bps = self.fee_bps_input.value() if hasattr(self, "fee_bps_input") else 0.0
        slip_bps = self.slippage_bps_input.value() if hasattr(self, "slippage_bps_input") else 0.0
        capital = self.capital_input.value() if hasattr(self, "capital_input") else 0.0
        lot_text = "零股(1股)" if self.selected_lot_size() == 1 else f"整張({self.selected_lot_size():,}股)"
        label.setText(
            f"模式：{mode_text}｜標的：{target_text}\n"
            f"策略：{strategy_name}｜區間：{start_str} ～ {end_str}\n"
            f"資金：${capital:,.0f}｜單位：{lot_text}｜成本：手續費 {fee_bps:g} bps + 滑價 {slip_bps:g} bps"
        )

    def _update_risk_assumption_summary(self, *_args) -> None:
        """以目前控制項值更新白話成本／資金摘要；只做呈現格式化。"""
        self._update_config_quick_context()

        label = getattr(self, "risk_assumption_summary", None)
        if label is None:
            return
        capital = self.capital_input.value()
        lot_text = "零股（1 股）" if self.selected_lot_size() == 1 else f"整張（{self.selected_lot_size():,} 股）"
        fee_bps = self.fee_bps_input.value()
        slippage_bps = self.slippage_bps_input.value()
        execution = self.execution_price_combo.currentText()
        stop_mode = self.stop_profit_mode_combo.currentText()
        if stop_mode == "百分比模式":
            stop_loss = self.stop_loss_input.text()
            take_profit = self.take_profit_input.text()
        else:
            stop_loss = self.stop_loss_atr_input.text()
            take_profit = self.take_profit_atr_input.text()
        label.setText(
            f"假設：資金 ${capital:,.0f}｜單位「{lot_text}」｜手續費 {fee_bps:g} bps｜"
            f"滑價 {slippage_bps:g} bps｜成交「{execution}」｜"
            f"停損停利「{stop_mode}」：停損 {stop_loss}、停利 {take_profit}。"
        )

    def _update_strategy_guided_summary(self) -> None:
        """更新策略選擇的白話提示，不改策略配置。"""

        label = getattr(self, "strategy_guided_summary_label", None)
        combo = getattr(self, "strategy_combo", None)
        if label is None or combo is None:
            return
        strategy_name = combo.currentText().strip() or "尚未選擇"
        label.setText(
            f"目前策略：{strategy_name}。先用目前設定執行回測；"
            "詳細參數與技術說明可按「顯示進階研究設定」。"
        )

    def _research_lab_mode_hint_text(self, index: int) -> str:
        """建立 Research Lab 模式提示文字。"""
        if index < 0 or index >= len(RESEARCH_LAB_MODES):
            return ""
        mode = RESEARCH_LAB_MODES[index]
        hint = RESEARCH_LAB_MODE_HINTS.get(mode["id"], {})
        use_case = hint.get("use_case", mode["description"])
        input_source = hint.get("input_source", mode["primary_input"])
        return f"適合：{use_case}｜輸入來源：{input_source}"

    def _on_research_lab_mode_changed(self, index: int):
        """更新 Research Lab 模式提示並調整 UI 狀態。"""
        self.research_lab_mode_hint.setText(self._research_lab_mode_hint_text(index))
        if index >= 0 and index < len(RESEARCH_LAB_MODES):
            mode = RESEARCH_LAB_MODES[index]
            self._update_ui_state_by_mode(mode["id"])
            sync = getattr(self.parent_view, "_on_research_lab_mode_changed", None)
            if callable(sync):
                sync(mode["id"])

    def _update_ui_state_by_mode(self, mode_id: str):
        """根據 Research Lab 模式調整左側配置面板的顯示狀態。"""
        is_single = (mode_id == "single_stock")
        is_batch = (mode_id == "batch_stock")
        is_fixed = (mode_id == "fixed_basket")
        is_replay = (mode_id == "recommendation_replay")
        is_research = (mode_id == "strategy_research")

        # 1. 策略預設群組
        if self.strategy_preset_group:
            self.strategy_preset_group.setVisible(is_single or is_batch or is_fixed or is_research)

        # 2. 輸入來源群組
        if self.input_source_group:
            self.input_source_group.setVisible(True)
            self.stock_selection_container.setVisible(not is_replay)
            # 自動切換單一/清單下拉選單
            if is_single:
                self.stock_mode_combo.blockSignals(True)
                self.stock_mode_combo.setCurrentText("單一股票")
                self.stock_mode_combo.blockSignals(False)
                self._on_stock_mode_changed("單一股票")
            elif is_batch or is_fixed:
                self.stock_mode_combo.blockSignals(True)
                self.stock_mode_combo.setCurrentText("選股清單")
                self.stock_mode_combo.blockSignals(False)
                self._on_stock_mode_changed("選股清單")

        # 3. 策略與風控群組
        if self.risk_cost_group:
            # 推薦回放仍會讀取資金、費用、滑價與停損停利；不能因隱藏群組
            # 讓使用者看不到實際假設。
            self.risk_cost_group.setVisible(True)
        if self.sizing_group:
            self.sizing_group.setVisible(not is_replay)
        if self.position_mgmt_group:
            self.position_mgmt_group.setVisible(not is_replay)
        if self.market_constraints_group:
            self.market_constraints_group.setVisible(not is_replay)
        if self.strategy_config_group:
            self.strategy_config_group.setVisible(not is_replay)

        # 4. 推薦回放群組
        if self.recommendation_portfolio_group:
            self.recommendation_portfolio_group.setVisible(is_replay)
            if is_replay:
                self.recommendation_portfolio_group.setChecked(True)
        self._apply_recommendation_replay_contract(is_replay)

        # 5. 進階參數最佳化群組
        if self.optimization_group:
            self.optimization_group.setVisible(is_single or is_research)
            # 策略研究由使用者明確選擇一次操作；不可同時預設最佳化與 WF。
            self.optimization_group.setChecked(False)

        # 6. 進階 Walk-forward 驗證群組
        if self.wf_group:
            self.wf_group.setVisible(is_single or is_research)
            self.wf_group.setChecked(False)

        # 7. 並行開關 (防呆：僅在批次選股模式下顯示)
        if hasattr(self, 'parallel_checkbox') and self.parallel_checkbox:
            self.parallel_checkbox.setVisible(is_batch)

        self._update_execute_button_text()
        self._apply_readability_visibility(mode_id)

    def update_execution_intent(self, mode_id: str | None = None) -> None:
        """在唯一主要 CTA 附近說明本次執行意圖與輸入母體。"""
        mode = mode_id or str(self.research_lab_mode_combo.currentData() or "single_stock")
        if self.optimization_group and self.optimization_group.isChecked():
            intent = "本次將執行參數最佳化：以目前單一標的與日期區間掃描保留的參數範圍。"
        elif self.wf_group and self.wf_group.isChecked():
            intent = "本次將執行 Walk-forward 驗證：以目前單一標的與日期區間切出訓練／測試期。"
        else:
            intent_map = {
                "single_stock": "本次將執行單股回測：以股票代號、策略參數與日期區間為輸入。",
                "batch_stock": "本次將執行批次回測：以候選池／選股清單逐檔比較，非共享現金組合。",
                "fixed_basket": "本次將執行固定清單逐檔回測：以固定股票清單逐檔跑，非共享現金組合。",
                "recommendation_replay": "本次將執行推薦回放：以已載入推薦 Profile／結果與 replay 設定為輸入。",
                "strategy_research": "本次將執行策略研究回測：依目前單股／清單與策略研究設定執行。",
            }
            intent = intent_map.get(mode, "本次將依目前研究模式執行回測。")
        if hasattr(self, "execution_intent_label"):
            self.execution_intent_label.setText(intent)
            self.execute_btn.setAccessibleDescription(intent)

    def _apply_recommendation_replay_contract(self, is_replay: bool) -> None:
        """顯示並鎖定推薦回放實際使用的執行契約。"""
        if not hasattr(self, "execution_price_combo"):
            return

        if is_replay:
            if not self._replay_mode_active:
                self._replay_execution_price_index = self.execution_price_combo.currentIndex()
                self._replay_stop_profit_mode_index = self.stop_profit_mode_combo.currentIndex()
                self._replay_execution_price_tooltip = self.execution_price_combo.toolTip()
                self._replay_stop_profit_mode_tooltip = self.stop_profit_mode_combo.toolTip()
            self._replay_mode_active = True
            next_open_index = self.execution_price_combo.findText("下一根K開盤價 (next_open)")
            if next_open_index >= 0:
                self.execution_price_combo.setCurrentIndex(next_open_index)
            self.execution_price_combo.setEnabled(False)
            self.execution_price_combo.setToolTip(
                "推薦回放固定使用 next-session-open.v2：訊號於下一個可交易 session 開盤成交。"
            )

            percent_index = self.stop_profit_mode_combo.findText("百分比模式")
            if percent_index >= 0:
                self.stop_profit_mode_combo.setCurrentIndex(percent_index)
            self.stop_profit_mode_combo.setEnabled(False)
            self.stop_profit_mode_combo.setToolTip(
                "推薦回放固定使用百分比停損／停利；ATR 倍數模式不適用於此回放契約。"
            )
            self.risk_cost_group.setTitle(
                "策略與風控：資金成本 / 執行（推薦回放固定 next-session-open.v2）"
            )
            return

        if not self._replay_mode_active:
            return
        if self._replay_execution_price_index is not None:
            self.execution_price_combo.setCurrentIndex(self._replay_execution_price_index)
        if self._replay_stop_profit_mode_index is not None:
            self.stop_profit_mode_combo.setCurrentIndex(self._replay_stop_profit_mode_index)
        self.execution_price_combo.setEnabled(True)
        self.stop_profit_mode_combo.setEnabled(True)
        self.execution_price_combo.setToolTip(self._replay_execution_price_tooltip or "")
        self.stop_profit_mode_combo.setToolTip(self._replay_stop_profit_mode_tooltip or "")
        self.risk_cost_group.setTitle("策略與風控：資金成本 / 執行")
        self._replay_mode_active = False
        self._replay_execution_price_tooltip = None
        self._replay_stop_profit_mode_tooltip = None

    def _on_stock_mode_changed(self, mode: str):
        """股票模式切換"""
        if mode == "單一股票":
            self.stock_code_input.setVisible(True)
            self.watchlist_widget.setVisible(False)
        else:
            self.stock_code_input.setVisible(False)
            self.watchlist_widget.setVisible(True)

    def _on_stop_profit_mode_changed(self, mode: str):
        """停損停利模式切換"""
        if mode == "百分比模式":
            self.stop_loss_input.setVisible(True)
            self.take_profit_input.setVisible(True)
            self.stop_loss_atr_input.setVisible(False)
            self.take_profit_atr_input.setVisible(False)
        else:
            self.stop_loss_input.setVisible(False)
            self.take_profit_input.setVisible(False)
            self.stop_loss_atr_input.setVisible(True)
            self.take_profit_atr_input.setVisible(True)

    def _on_allow_reentry_changed(self, checked: bool):
        """允許重新進場切換"""
        self.reentry_cooldown_input.setEnabled(checked)

    def _on_sizing_mode_changed(self, mode: str):
        """Sizing 模式切換"""
        if mode == "固定金額":
            self.fixed_amount_input.setVisible(True)
            self.risk_pct_input.setVisible(False)
        elif mode == "風險百分比":
            self.fixed_amount_input.setVisible(False)
            self.risk_pct_input.setVisible(True)
        else:
            self.fixed_amount_input.setVisible(False)
            self.risk_pct_input.setVisible(False)

    def _update_execute_button_text(self):
        """根據進階選項更新執行按鈕文字"""
        opt_checked = self.optimization_group.isChecked() if self.optimization_group else False
        wf_checked = self.wf_group.isChecked() if self.wf_group else False
        mode = str(self.research_lab_mode_combo.currentData() or "single_stock")

        if opt_checked:
            self.execute_btn.setText("執行參數最佳化")
        elif wf_checked:
            self.execute_btn.setText("執行 Walk-forward 驗證")
        elif mode == "single_stock":
            self.execute_btn.setText("執行單股回測")
        elif mode == "batch_stock":
            self.execute_btn.setText("執行批次回測")
        elif mode == "fixed_basket":
            self.execute_btn.setText("執行固定清單逐檔回測")
        elif mode == "recommendation_replay":
            self.execute_btn.setText("執行推薦回放")
        elif mode == "strategy_research":
            self.execute_btn.setText("執行策略研究回測")
        else:
            self.execute_btn.setText("執行實驗")
        self.update_execution_intent(mode)

    def _on_wf_group_toggled(self, checked: bool):
        """Walk-forward 驗證區塊勾選狀態變更"""
        if checked and self.optimization_group and self.optimization_group.isChecked():
            # 讓 optimization 的 False signal 正常流過，恢復 params_widget
            # 並清理暫存的最佳化欄位；blockSignals 會讓原本表單卡在隱藏狀態。
            self.optimization_group.setChecked(False)
        self._update_execute_button_text()

    def _on_optimization_toggled(self, checked: bool):
        """參數最佳化區塊勾選狀態變更"""
        if checked and self.wf_group and self.wf_group.isChecked():
            self.wf_group.setChecked(False)
        self._update_execute_button_text()
        if checked:
            self.params_widget.setVisible(False)
            self.parent_view._update_optimization_params_form()
        else:
            self._restore_standard_params_form()

    def _restore_standard_params_form(self) -> None:
        """退出最佳化模式時恢復一般策略參數表單。"""
        self.params_widget.setVisible(True)
        if self.optimization_params_layout:
            while self.optimization_params_layout.count():
                child = self.optimization_params_layout.takeAt(0)
                widget = child.widget()
                if widget:
                    widget.deleteLater()
