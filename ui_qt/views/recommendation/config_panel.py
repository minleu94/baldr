"""RecommendationView 策略設定面板建構、策略傾向評估與設定收集。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST

def create_config_panel(self) -> QWidget:
    """創建策略配置面板"""
    panel = QWidget()
    layout = QVBoxLayout(panel)
    layout.setSpacing(10)
    layout.setContentsMargins(10, 10, 10, 10)  # 設置邊距，確保內容不會貼邊

    # 標題和模式切換
    title_layout = QHBoxLayout()
    title = QLabel("策略配置")
    title_font = QFont()
    title_font.setPointSize(12)
    title_font.setBold(True)
    title.setFont(title_font)
    title_layout.addWidget(title)
    title_layout.addStretch()

    # 模式切換按鈕
    self.mode_btn = QPushButton("切換至進階模式")
    self.mode_btn.setCheckable(False)
    self.mode_btn.clicked.connect(self._toggle_mode)
    title_layout.addWidget(self.mode_btn)
    layout.addLayout(title_layout)

    self.guided_steps_label = QLabel(
        "使用順序：1 選策略風格 → 2 確認資料日期與假設 → "
        "3 執行 → 4 判讀結果與風險 → 5 保存或加入觀察清單"
    )
    self.guided_steps_label.setWordWrap(True)
    self.guided_steps_label.setAccessibleName("推薦分析使用順序")
    self.guided_steps_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 7px; font-size: 12px;"
    )
    layout.addWidget(self.guided_steps_label)

    # 市場狀態顯示
    regime_group = QGroupBox("市場狀態")
    regime_layout = QVBoxLayout()
    self.regime_label = QLabel("檢測中...")
    self.regime_label.setWordWrap(True)
    self.regime_label.setVisible(False)
    self.regime_label.setStyleSheet("font-size: 12px;")
    self.regime_summary_label = QLabel("市場狀態：檢測中；判讀日期：待確認。")
    self.regime_summary_label.setWordWrap(True)
    self.regime_summary_label.setAccessibleName("市場狀態白話摘要")
    self.regime_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px;"
    )
    regime_layout.addWidget(self.regime_summary_label)
    self.regime_details_toggle = QToolButton()
    self.regime_details_toggle.setText("查看市場狀態詳情")
    self.regime_details_toggle.setCheckable(True)
    self.regime_details_toggle.setAccessibleName("展開市場狀態詳情")
    self.regime_details_toggle.setToolTip(
        "展開信心、分數、來源與限制；不會重新判讀市場或改變策略設定。"
    )
    self.regime_details_toggle.toggled.connect(self._toggle_regime_details)
    regime_layout.addWidget(self.regime_details_toggle)
    regime_layout.addWidget(self.regime_label)
    self.data_assumption_label = QLabel(
        "資料摘要：價格／指標更新日期以推薦執行結果為準；若不足，結果會明示原因與可做動作。"
    )
    self.data_assumption_label.setWordWrap(True)
    self.data_assumption_label.setAccessibleName("推薦分析資料與假設摘要")
    self.data_assumption_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    regime_layout.addWidget(self.data_assumption_label)
    regime_group.setLayout(regime_layout)
    layout.addWidget(regime_group)

    # Regime → Profile 建議（Phase 3.2）
    self.regime_suggestion_group = QGroupBox("策略建議")
    suggestion_layout = QVBoxLayout()
    self.regime_suggestion_label = QLabel("")
    self.regime_suggestion_label.setWordWrap(True)
    self.regime_suggestion_label.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; "
        "padding: 8px; font-size: 12px; line-height: 140%;"
    )
    suggestion_layout.addWidget(self.regime_suggestion_label)

    # 一鍵套用按鈕
    self.apply_suggestion_btn = QPushButton("一鍵套用建議 Profile")
    self.apply_suggestion_btn.setVisible(False)
    self.apply_suggestion_btn.clicked.connect(self._apply_suggested_profile)
    suggestion_layout.addWidget(self.apply_suggestion_btn)

    self.regime_suggestion_group.setLayout(suggestion_layout)
    self.regime_suggestion_group.setVisible(False)  # 初始隱藏，等待 Regime 檢測

    # 保存建議的 Profile ID（用於一鍵套用）
    self.suggested_profile_id: Optional[str] = None

    # 新手模式：Profile 選擇（只在新手模式顯示）
    self.profile_group = QGroupBox("1. 選擇策略風格（Profile）")
    profile_layout = QVBoxLayout()
    self.profile_purpose_label = QLabel(
        "先選一種研究目的即可開始：不同風格會帶入既有的指標、篩選與風險假設。"
        "不確定時可先選與目前市場狀態相符的建議。"
    )
    self.profile_purpose_label.setWordWrap(True)
    self.profile_purpose_label.setAccessibleName("策略風格用途說明")
    self.profile_purpose_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    profile_layout.addWidget(self.profile_purpose_label)
    self.profile_combo = QComboBox()
    self._populate_profile_combo()
    self.profile_combo.currentIndexChanged.connect(self._on_profile_selected)
    profile_layout.addWidget(self.profile_combo)

    self.profile_details_toggle = QToolButton()
    self.profile_details_toggle.setText("查看策略依據與詳細設定說明")
    self.profile_details_toggle.setCheckable(True)
    self.profile_details_toggle.setAccessibleName("展開策略依據與詳細設定說明")
    self.profile_details_toggle.setToolTip(
        "只展開說明，不會切換研究模式，也不會套用或重設任何設定。"
    )
    self.profile_details_toggle.toggled.connect(self._toggle_profile_details)
    profile_layout.addWidget(self.profile_details_toggle)

    self.profile_summary_label = QLabel(
        "尚未選擇策略風格；請先選擇 Profile，再執行推薦分析。"
    )
    self.profile_summary_label.setWordWrap(True)
    self.profile_summary_label.setAccessibleName("策略風格白話摘要")
    self.profile_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; "
        f"background: {MIDNIGHT_ANALYST.surface_2}; padding: 7px; font-size: 12px;"
    )
    profile_layout.addWidget(self.profile_summary_label)

    self.save_custom_profile_btn = QPushButton("保存目前設定為自訂 Profile")
    self.save_custom_profile_btn.clicked.connect(self._on_save_custom_profile_clicked)
    profile_layout.addWidget(self.save_custom_profile_btn)

    # Profile 說明
    self.profile_desc_label = QLabel("")
    self.profile_desc_label.setWordWrap(True)
    self.profile_desc_label.setStyleSheet("""
        QLabel {
            background-color: #2d2d2d;
            color: #e0e0e0;
            padding: 8px;
            border-radius: 4px;
            font-size: 0.9em;
            line-height: 1.4;
        }
    """)
    # 保留原始完整說明文字供相容測試與進階檢視；日常畫面由白話摘要取代。
    self.profile_desc_label.setVisible(False)
    profile_layout.addWidget(self.profile_desc_label)
    self.profile_group.setLayout(profile_layout)
    layout.addWidget(self.profile_group)

    # 建議內容屬於可追溯研究資訊；預設只留入口，避免把主要執行動作推到首屏之外。
    scope_row = QHBoxLayout()
    scope_row.addWidget(QLabel("研究股票範圍："))
    self.research_scope_input = QLineEdit()
    self.research_scope_input.setClearButtonEnabled(True)
    self.research_scope_input.setObjectName("recommendationResearchScope")
    self.research_scope_input.setPlaceholderText("留空沿用全部；指定代碼以逗號分隔，例如1477")
    self.research_scope_input.setAccessibleName("指定研究股票範圍")
    scope_row.addWidget(self.research_scope_input)
    layout.addLayout(scope_row)
    self.execute_btn = QPushButton("執行推薦分析")
    self.execute_btn.setMinimumHeight(34)
    self.execute_btn.setProperty("variant", "primary")
    self.execute_btn.clicked.connect(self._execute_recommendation)
    self.execute_btn.setAccessibleName("主要執行推薦分析")
    layout.addWidget(self.execute_btn)

    self.regime_suggestion_toggle = QToolButton()
    self.regime_suggestion_toggle.setText("查看策略建議")
    self.regime_suggestion_toggle.setCheckable(True)
    self.regime_suggestion_toggle.setAccessibleName("展開策略建議")
    self.regime_suggestion_toggle.setToolTip(
        "展開目前市場狀態對應的研究建議；不會自動套用 Profile。"
    )
    self.regime_suggestion_toggle.toggled.connect(self._toggle_regime_suggestion)
    self.regime_suggestion_toggle.setVisible(False)
    layout.addWidget(self.regime_suggestion_toggle)
    layout.addWidget(self.regime_suggestion_group)

    self.profile_advanced_group = QGroupBox("進階：Profile 與策略技術細節")
    profile_advanced_layout = QVBoxLayout()
    self.profile_advanced_label = QLabel(
        "選擇 Profile 後，這裡會顯示完整來源狀態、適用 Regime、權重與篩選條件。"
    )
    self.profile_advanced_label.setWordWrap(True)
    self.profile_advanced_label.setTextFormat(Qt.RichText)
    self.profile_advanced_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.profile_advanced_label.setAccessibleName("Profile 進階技術細節")
    self.profile_advanced_label.setStyleSheet("font-size: 12px;")
    profile_advanced_layout.addWidget(self.profile_advanced_label)
    self.profile_advanced_group.setLayout(profile_advanced_layout)
    self.profile_advanced_group.setVisible(False)
    layout.addWidget(self.profile_advanced_group)

    # 策略傾向提示區（新增）
    # 保留既有標題，讓舊導覽與測試仍能以原名稱找到這個區塊。
    self.strategy_tendency_group = QGroupBox("目前策略傾向摘要")
    strategy_tendency_layout = QVBoxLayout()
    self.strategy_tendency_label = QLabel("請選擇技術指標和圖形模式")
    self.strategy_tendency_label.setWordWrap(True)
    self.strategy_tendency_label.setStyleSheet("""
        QLabel {
            background-color: #f0f0f0;
            padding: 8px;
            border-radius: 4px;
            font-weight: bold;
        }
    """)
    strategy_tendency_layout.addWidget(self.strategy_tendency_label)
    self.strategy_tendency_group.setLayout(strategy_tendency_layout)
    layout.addWidget(self.strategy_tendency_group)

    # 技術指標配置（按交易意圖分類）- 進階模式才顯示
    tech_group = QGroupBox("技術指標")
    tech_layout = QVBoxLayout()

    # 趨勢類
    trend_label = QLabel("趨勢 (Trend)")
    trend_font = QFont()
    trend_font.setBold(True)
    trend_label.setFont(trend_font)
    tech_layout.addWidget(trend_label)

    self.ma_check = self._create_checkbox_with_tooltip(
        "移動平均線",
        'ma',
        'technical',
        checked=True
    )
    tech_layout.addWidget(self.ma_check)
    self.ma_check.toggled.connect(self._update_strategy_tendency)

    self.adx_check = self._create_checkbox_with_tooltip(
        "ADX",
        'adx',
        'technical',
        checked=True
    )
    tech_layout.addWidget(self.adx_check)
    self.adx_check.toggled.connect(self._update_strategy_tendency)

    self.macd_check = self._create_checkbox_with_tooltip(
        "MACD",
        'macd',
        'technical',
        checked=True
    )
    tech_layout.addWidget(self.macd_check)
    self.macd_check.toggled.connect(self._update_strategy_tendency)

    # 動能類
    momentum_label = QLabel("動能 (Momentum)")
    momentum_font = QFont()
    momentum_font.setBold(True)
    momentum_label.setFont(momentum_font)
    tech_layout.addWidget(momentum_label)

    self.rsi_check = self._create_checkbox_with_tooltip(
        "RSI",
        'rsi',
        'technical',
        checked=True
    )
    tech_layout.addWidget(self.rsi_check)
    self.rsi_check.toggled.connect(self._update_strategy_tendency)

    self.kd_check = self._create_checkbox_with_tooltip(
        "KD",
        'kd',
        'technical',
        checked=False
    )
    tech_layout.addWidget(self.kd_check)
    self.kd_check.toggled.connect(self._update_strategy_tendency)

    # 波動/風險類
    volatility_label = QLabel("波動 / 風險 (Volatility)")
    volatility_font = QFont()
    volatility_font.setBold(True)
    volatility_label.setFont(volatility_font)
    tech_layout.addWidget(volatility_label)

    self.bollinger_check = self._create_checkbox_with_tooltip(
        "布林通道",
        'bollinger',
        'technical',
        checked=False
    )
    tech_layout.addWidget(self.bollinger_check)
    self.bollinger_check.toggled.connect(self._update_strategy_tendency)

    self.atr_check = self._create_checkbox_with_tooltip(
        "ATR",
        'atr',
        'technical',
        checked=False
    )
    tech_layout.addWidget(self.atr_check)
    self.atr_check.toggled.connect(self._update_strategy_tendency)

    tech_group.setLayout(tech_layout)
    layout.addWidget(tech_group)
    self.tech_group = tech_group  # 保存引用以便切換顯示

    # 圖形模式配置（按交易意圖分類）- 進階模式才顯示
    pattern_group = QGroupBox("圖形模式")
    pattern_layout = QVBoxLayout()

    # 反轉類（看漲反轉）
    reversal_label = QLabel("反轉 (Bullish Reversal)")
    reversal_font = QFont()
    reversal_font.setBold(True)
    reversal_label.setFont(reversal_font)
    pattern_layout.addWidget(reversal_label)

    self.pattern_w_bottom = self._create_checkbox_with_tooltip(
        "W底",
        'w_bottom',
        'pattern',
        checked=True
    )
    pattern_layout.addWidget(self.pattern_w_bottom)
    self.pattern_w_bottom.toggled.connect(self._update_strategy_tendency)

    self.pattern_head_shoulder_bottom = self._create_checkbox_with_tooltip(
        "頭肩底",
        'head_shoulder_bottom',
        'pattern',
        checked=True
    )
    pattern_layout.addWidget(self.pattern_head_shoulder_bottom)
    self.pattern_head_shoulder_bottom.toggled.connect(self._update_strategy_tendency)

    self.pattern_double_bottom = self._create_checkbox_with_tooltip(
        "雙底",
        'double_bottom',
        'pattern',
        checked=True
    )
    pattern_layout.addWidget(self.pattern_double_bottom)
    self.pattern_double_bottom.toggled.connect(self._update_strategy_tendency)

    self.pattern_v_reversal = self._create_checkbox_with_tooltip(
        "V形反轉",
        'v_reversal',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_v_reversal)
    self.pattern_v_reversal.toggled.connect(self._update_strategy_tendency)

    self.pattern_rounding_bottom = self._create_checkbox_with_tooltip(
        "圓底",
        'rounding_bottom',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_rounding_bottom)
    self.pattern_rounding_bottom.toggled.connect(self._update_strategy_tendency)

    # 上漲延續類
    continuation_label = QLabel("上漲延續 (Bullish Continuation)")
    continuation_font = QFont()
    continuation_font.setBold(True)
    continuation_label.setFont(continuation_font)
    pattern_layout.addWidget(continuation_label)

    self.pattern_flag = self._create_checkbox_with_tooltip(
        "旗形",
        'flag',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_flag)
    self.pattern_flag.toggled.connect(self._update_strategy_tendency)

    self.pattern_wedge = self._create_checkbox_with_tooltip(
        "楔形",
        'wedge',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_wedge)
    self.pattern_wedge.toggled.connect(self._update_strategy_tendency)

    # 盤整/區間類
    consolidation_label = QLabel("盤整 / 區間 (Consolidation)")
    consolidation_font = QFont()
    consolidation_font.setBold(True)
    consolidation_label.setFont(consolidation_font)
    pattern_layout.addWidget(consolidation_label)

    self.pattern_rectangle = self._create_checkbox_with_tooltip(
        "矩形",
        'rectangle',
        'pattern',
        checked=True
    )
    pattern_layout.addWidget(self.pattern_rectangle)
    self.pattern_rectangle.toggled.connect(self._update_strategy_tendency)

    self.pattern_triangle = self._create_checkbox_with_tooltip(
        "三角形",
        'triangle',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_triangle)
    self.pattern_triangle.toggled.connect(self._update_strategy_tendency)

    # 下跌訊號類（用於反向篩選）
    bearish_label = QLabel("下跌訊號 (Bearish Signal)")
    bearish_font = QFont()
    bearish_font.setBold(True)
    bearish_label.setFont(bearish_font)
    pattern_layout.addWidget(bearish_label)

    self.pattern_head_shoulder_top = self._create_checkbox_with_tooltip(
        "頭肩頂",
        'head_shoulder_top',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_head_shoulder_top)
    self.pattern_head_shoulder_top.toggled.connect(self._update_strategy_tendency)

    self.pattern_double_top = self._create_checkbox_with_tooltip(
        "雙頂",
        'double_top',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_double_top)
    self.pattern_double_top.toggled.connect(self._update_strategy_tendency)

    self.pattern_rounding_top = self._create_checkbox_with_tooltip(
        "圓頂",
        'rounding_top',
        'pattern',
        checked=False
    )
    pattern_layout.addWidget(self.pattern_rounding_top)
    self.pattern_rounding_top.toggled.connect(self._update_strategy_tendency)

    pattern_group.setLayout(pattern_layout)
    layout.addWidget(pattern_group)
    self.pattern_group = pattern_group  # 保存引用以便切換顯示

    # 篩選條件 - 進階模式才顯示
    filter_group = QGroupBox("篩選條件")
    filter_layout = QVBoxLayout()

    # 最小漲幅
    price_layout = QHBoxLayout()
    price_label = QLabel("最小漲幅:")
    price_label.setToolTip("只保留近期漲幅達到此百分比以上的股票；0% 表示不套用此條件。")
    price_layout.addWidget(price_label)
    self.price_change_min = QDoubleSpinBox()
    self.price_change_min.setRange(0.0, 100.0)
    self.price_change_min.setValue(0.0)
    self.price_change_min.setDecimals(1)
    self.price_change_min.setSuffix("%")
    self.price_change_min.setToolTip(price_label.toolTip())
    price_layout.addWidget(self.price_change_min)
    filter_layout.addLayout(price_layout)

    # 最小成交量比率
    volume_layout = QHBoxLayout()
    volume_label = QLabel("最小成交量比率:")
    volume_label.setToolTip("以目前成交量相對近期平均量衡量；1.0 倍表示不要求放量，高於 1.0 代表需放量。")
    volume_layout.addWidget(volume_label)
    self.volume_ratio_min = QDoubleSpinBox()
    self.volume_ratio_min.setRange(0.1, 10.0)
    self.volume_ratio_min.setValue(1.0)
    self.volume_ratio_min.setDecimals(1)
    self.volume_ratio_min.setSuffix(" 倍")
    self.volume_ratio_min.setToolTip(volume_label.toolTip())
    volume_layout.addWidget(self.volume_ratio_min)
    filter_layout.addLayout(volume_layout)

    # 月營收 YOY% 最低門檻
    yoy_layout = QHBoxLayout()
    yoy_label = QLabel("月營收 YOY下限:")
    yoy_label.setToolTip("只保留月營收年增率 (YoY%) 大於等於此數值的個股；-100% 代表不套用。")
    yoy_layout.addWidget(yoy_label)
    self.revenue_yoy_min = QDoubleSpinBox()
    self.revenue_yoy_min.setRange(-100.0, 1000.0)
    self.revenue_yoy_min.setValue(-100.0)
    self.revenue_yoy_min.setDecimals(1)
    self.revenue_yoy_min.setSuffix("%")
    self.revenue_yoy_min.setToolTip(yoy_label.toolTip())
    yoy_layout.addWidget(self.revenue_yoy_min)
    filter_layout.addLayout(yoy_layout)

    # 本益比 PE 最高門檻
    pe_layout = QHBoxLayout()
    pe_label = QLabel("本益比 PE 上限:")
    pe_label.setToolTip("只保留本益比 (PE Ratio) 小於等於此數值的個股；999 倍代表不套用。")
    pe_layout.addWidget(pe_label)
    self.pe_ratio_max = QDoubleSpinBox()
    self.pe_ratio_max.setRange(0.0, 999.0)
    self.pe_ratio_max.setValue(999.0)
    self.pe_ratio_max.setDecimals(1)
    self.pe_ratio_max.setSuffix(" 倍")
    self.pe_ratio_max.setToolTip(pe_label.toolTip())
    pe_layout.addWidget(self.pe_ratio_max)
    filter_layout.addLayout(pe_layout)

    # 產業篩選
    industry_layout = QHBoxLayout()
    industry_layout.addWidget(QLabel("產業:"))
    self.industry_filter = QComboBox()
    self.industry_filter.addItem("全部")
    # 從 IndustryMapper 獲取產業列表
    mapper = getattr(self.recommendation_service, "industry_mapper", None)
    mapping_issue = getattr(mapper, "company_mapping_issue", "")
    try:
        if mapper is not None:
            industries = mapper.get_all_industries()
            for industry in sorted(industries):
                self.industry_filter.addItem(industry)
    except Exception as e:
        print(f"[RecommendationView] 載入產業列表失敗: {e}")
    industry_layout.addWidget(self.industry_filter)
    filter_layout.addLayout(industry_layout)
    if isinstance(mapping_issue, str) and mapping_issue:
        self.industry_filter.setEnabled(False)
        self.industry_filter.setToolTip(mapping_issue)
        industry_status = QLabel(
            mapping_issue + "；產業篩選暫不可用。請至「資料與更新」檢查公司名錄。"
        )
        industry_status.setObjectName("industryFilterUnavailableReason")
        industry_status.setWordWrap(True)
        filter_layout.addWidget(industry_status)

    filter_group.setLayout(filter_layout)
    layout.addWidget(filter_group)
    self.filter_group = filter_group  # 保存引用以便切換顯示

    # 排名門檻 - 進階模式才顯示
    ranking_group = QGroupBox("排名門檻")
    ranking_layout = QVBoxLayout()

    # 門檻模式
    mode_layout = QHBoxLayout()
    mode_layout.addWidget(QLabel("門檻模式:"))
    self.threshold_mode_combo = QComboBox()
    self.threshold_mode_combo.addItem("固定門檻", "fixed")
    self.threshold_mode_combo.addItem("百分位排名", "quantile")
    self.threshold_mode_combo.setToolTip("固定門檻使用絕對分數；百分位排名會依當次合格母體排序後取前段股票。")
    mode_layout.addWidget(self.threshold_mode_combo)
    ranking_layout.addLayout(mode_layout)

    # 最低百分位
    percentile_layout = QHBoxLayout()
    self.percentile_label = QLabel("最低百分位%:")
    percentile_layout.addWidget(self.percentile_label)
    self.min_percentile_bp_spin = QDoubleSpinBox()
    self.min_percentile_bp_spin.setRange(0.0, 100.0)
    self.min_percentile_bp_spin.setValue(80.0)
    self.min_percentile_bp_spin.setDecimals(1)
    self.min_percentile_bp_spin.setSuffix("%")
    self.min_percentile_bp_spin.setToolTip("百分位排名模式下，保留達到此百分位以上的股票。80% 約代表前 20%。")
    percentile_layout.addWidget(self.min_percentile_bp_spin)
    self.percentile_container = QWidget()
    self.percentile_container_layout = QHBoxLayout(self.percentile_container)
    self.percentile_container_layout.setContentsMargins(0, 0, 0, 0)
    self.percentile_container_layout.addLayout(percentile_layout)
    ranking_layout.addWidget(self.percentile_container)

    # 最小母體數
    universe_layout = QHBoxLayout()
    self.universe_label = QLabel("最小母體數:")
    universe_layout.addWidget(self.universe_label)
    self.min_universe_size_spin = QSpinBox()
    self.min_universe_size_spin.setRange(2, 1000)
    self.min_universe_size_spin.setValue(20)
    self.min_universe_size_spin.setToolTip("百分位排名至少需要的合格股票母體數；不足時會拒絕執行，避免排名失真。")
    universe_layout.addWidget(self.min_universe_size_spin)
    self.universe_container = QWidget()
    self.universe_container_layout = QHBoxLayout(self.universe_container)
    self.universe_container_layout.setContentsMargins(0, 0, 0, 0)
    self.universe_container_layout.addLayout(universe_layout)
    ranking_layout.addWidget(self.universe_container)

    # 排名方法
    method_layout = QHBoxLayout()
    self.method_label = QLabel("排名方法:")
    method_layout.addWidget(self.method_label)
    self.ranking_method_combo = QComboBox()
    self.ranking_method_combo.addItem("最近名次法", "nearest_rank")
    self.ranking_method_combo.setToolTip("最近名次法會依排序名次決定百分位門檻，適合小到中型股票池。")
    method_layout.addWidget(self.ranking_method_combo)
    self.method_container = QWidget()
    self.method_container_layout = QHBoxLayout(self.method_container)
    self.method_container_layout.setContentsMargins(0, 0, 0, 0)
    self.method_container_layout.addLayout(method_layout)
    ranking_layout.addWidget(self.method_container)

    ranking_group.setLayout(ranking_layout)
    layout.addWidget(ranking_group)
    self.ranking_group = ranking_group  # 保存引用以便切換顯示

    # 連接事件
    self.threshold_mode_combo.currentIndexChanged.connect(self._on_threshold_mode_changed)
    self._on_threshold_mode_changed(0)

    # 合作式取消：只送出取消請求，讓背景工作自行收尾並釋放資源。
    self.cancel_execution_btn = QPushButton("取消分析")
    self.cancel_execution_btn.setVisible(False)
    self.cancel_execution_btn.setEnabled(False)
    self.cancel_execution_btn.setAccessibleName("取消推薦分析")
    self.cancel_execution_btn.setToolTip("送出安全取消請求；背景工作完成收尾後才會結束。")
    self.cancel_execution_btn.clicked.connect(self._cancel_recommendation)
    layout.addWidget(self.cancel_execution_btn)

    # 進度條
    self.progress_bar = QProgressBar()
    self.progress_bar.setRange(0, 100)
    self.progress_bar.setValue(0)
    self.progress_bar.setVisible(False)
    layout.addWidget(self.progress_bar)

    # 進度文本
    self.progress_label = QLabel("")
    self.progress_label.setVisible(False)
    self.progress_label.setAccessibleName("推薦分析進度訊息")
    layout.addWidget(self.progress_label)

    # 即使進度回呼暫停，也持續顯示可量化階段、耗時與最後活動時間。
    self.execution_status_label = QLabel("狀態：尚未執行")
    self.execution_status_label.setObjectName("recommendationExecutionStatus")
    self.execution_status_label.setWordWrap(True)
    self.execution_status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.execution_status_label.setAccessibleName("推薦分析執行狀態")
    layout.addWidget(self.execution_status_label)

    layout.addStretch()

    # 初始設置：新手模式隱藏進階選項
    self._update_mode_ui()

    return panel


def update_strategy_tendency(self):
    """根據當前選擇的指標/圖形，動態更新策略傾向提示"""
    self._mark_conditions_dirty()
    # 收集已勾選的技術指標
    selected_indicators = []
    if self.ma_check.isChecked():
        selected_indicators.append(self.technical_descriptions['ma'])
    if self.adx_check.isChecked():
        selected_indicators.append(self.technical_descriptions['adx'])
    if self.macd_check.isChecked():
        selected_indicators.append(self.technical_descriptions['macd'])
    if self.rsi_check.isChecked():
        selected_indicators.append(self.technical_descriptions['rsi'])
    if self.kd_check.isChecked():
        selected_indicators.append(self.technical_descriptions['kd'])
    if self.bollinger_check.isChecked():
        selected_indicators.append(self.technical_descriptions['bollinger'])
    if self.atr_check.isChecked():
        selected_indicators.append(self.technical_descriptions['atr'])

    # 收集已勾選的圖形模式
    selected_patterns = []
    if self.pattern_w_bottom.isChecked():
        selected_patterns.append(self.pattern_descriptions['w_bottom'])
    if self.pattern_head_shoulder_bottom.isChecked():
        selected_patterns.append(self.pattern_descriptions['head_shoulder_bottom'])
    if self.pattern_double_bottom.isChecked():
        selected_patterns.append(self.pattern_descriptions['double_bottom'])
    if self.pattern_v_reversal.isChecked():
        selected_patterns.append(self.pattern_descriptions['v_reversal'])
    if self.pattern_rounding_bottom.isChecked():
        selected_patterns.append(self.pattern_descriptions['rounding_bottom'])
    if self.pattern_flag.isChecked():
        selected_patterns.append(self.pattern_descriptions['flag'])
    if self.pattern_wedge.isChecked():
        selected_patterns.append(self.pattern_descriptions['wedge'])
    if self.pattern_rectangle.isChecked():
        selected_patterns.append(self.pattern_descriptions['rectangle'])
    if self.pattern_triangle.isChecked():
        selected_patterns.append(self.pattern_descriptions['triangle'])
    if self.pattern_head_shoulder_top.isChecked():
        selected_patterns.append(self.pattern_descriptions['head_shoulder_top'])
    if self.pattern_double_top.isChecked():
        selected_patterns.append(self.pattern_descriptions['double_top'])
    if self.pattern_rounding_top.isChecked():
        selected_patterns.append(self.pattern_descriptions['rounding_top'])

    # 計算策略傾向
    if not selected_indicators and not selected_patterns:
        tendency_text = "請選擇技術指標和圖形模式"
        tendency_icon = ""
        tendency_color = "#666666"
    else:
        # 統計各類別數量
        trend_count = sum(1 for ind in selected_indicators if ind['category'] == 'Trend')
        momentum_count = sum(1 for ind in selected_indicators if ind['category'] == 'Momentum')
        volatility_count = sum(1 for ind in selected_indicators if ind['category'] == 'Volatility')

        reversal_count = sum(1 for pat in selected_patterns if pat['category'] == 'Reversal')
        continuation_count = sum(1 for pat in selected_patterns if pat['category'] == 'Continuation')
        consolidation_count = sum(1 for pat in selected_patterns if pat['category'] == 'Consolidation')

        # 判斷策略傾向
        # 趨勢策略：Trend 類指標權重較高
        if trend_count >= 2 and (momentum_count + volatility_count) <= 2:
            tendency_text = "目前選擇偏向：趨勢追蹤策略"
            tendency_icon = ""
            tendency_color = "#16a34a"
        # 反轉策略：Momentum + Reversal 類為主
        elif (momentum_count >= 1 and reversal_count >= 2) or (reversal_count >= 3):
            tendency_text = "目前選擇偏向：反轉策略"
            tendency_icon = ""
            tendency_color = "#2563eb"
        # 盤整策略：Volatility / Consolidation 為主
        elif (volatility_count >= 1 and consolidation_count >= 1) or consolidation_count >= 2:
            tendency_text = "目前選擇偏向：盤整 / 區間策略"
            tendency_icon = ""
            tendency_color = "#6d28d9"
        # 延續策略：Continuation 為主
        elif continuation_count >= 1 and trend_count >= 1:
            tendency_text = "目前選擇偏向：趨勢延續策略"
            tendency_icon = ""
            tendency_color = "#16a34a"
        # 混合策略
        else:
            tendency_text = "目前選擇偏向：混合策略（可能不穩定）"
            tendency_icon = ""
            tendency_color = "#dc2626"

    # 更新標籤
    self.strategy_tendency_label.setText(tendency_text)
    self.strategy_tendency_label.setStyleSheet(f"""
        QLabel {{
            background-color: {tendency_color}15;
            color: {tendency_color};
            padding: 8px;
            border-radius: 4px;
            font-weight: bold;
            border: 1px solid {tendency_color}40;
        }}
    """)


def collect_config(self) -> Dict[str, Any]:
    """收集策略配置（新手模式使用 Profile 配置，進階模式使用 UI 配置）"""
    # 如果在新手模式下且已選擇 Profile，使用 Profile 配置
    if self.is_beginner_mode and self.current_profile:
        profile = self.profiles.get(self.current_profile)
        if profile:
            config = self._config_for_runtime(deepcopy(profile['config']))
            # 添加 Regime 信息
            config['regime'] = self.strategy_config.get('regime')
            config['recommendation_ranking'] = {'threshold_mode': 'fixed'}
            return config

    # 進階模式或未選擇 Profile：使用 UI 配置
    # 技術指標
    momentum = {
        'enabled': self.rsi_check.isChecked() or self.macd_check.isChecked() or self.kd_check.isChecked(),
        'rsi': {'enabled': self.rsi_check.isChecked(), 'period': 14},
        'macd': {'enabled': self.macd_check.isChecked(), 'fast': 12, 'slow': 26, 'signal': 9},
        'kd': {'enabled': self.kd_check.isChecked()}
    }

    trend = {
        'enabled': self.ma_check.isChecked() or self.adx_check.isChecked(),
        'adx': {'enabled': self.adx_check.isChecked(), 'period': 14},
        'ma': {'enabled': self.ma_check.isChecked(), 'windows': [5, 10, 20, 60]}
    }

    volatility = {
        'enabled': self.bollinger_check.isChecked() or self.atr_check.isChecked(),
        'bollinger': {'enabled': self.bollinger_check.isChecked(), 'window': 20, 'std': 2},
        'atr': {'enabled': self.atr_check.isChecked(), 'period': 14}
    }

    # 圖形模式
    patterns = []
    if self.pattern_w_bottom.isChecked():
        patterns.append('W底')
    if self.pattern_head_shoulder_bottom.isChecked():
        patterns.append('頭肩底')
    if self.pattern_double_bottom.isChecked():
        patterns.append('雙底')
    if self.pattern_v_reversal.isChecked():
        patterns.append('V形反轉')
    if self.pattern_rounding_bottom.isChecked():
        patterns.append('圓底')
    if self.pattern_rectangle.isChecked():
        patterns.append('矩形')
    if self.pattern_triangle.isChecked():
        patterns.append('三角形')
    if self.pattern_flag.isChecked():
        patterns.append('旗形')
    if self.pattern_wedge.isChecked():
        patterns.append('楔形')
    if self.pattern_head_shoulder_top.isChecked():
        patterns.append('頭肩頂')
    if self.pattern_double_top.isChecked():
        patterns.append('雙頂')
    if self.pattern_rounding_top.isChecked():
        patterns.append('圓頂')

    # 信號組合
    technical_indicators = []
    if momentum['enabled']:
        technical_indicators.append('momentum')
    if trend['enabled']:
        technical_indicators.append('trend')
    if volatility['enabled']:
        technical_indicators.append('volatility')

    # 篩選條件
    filters = {
        'price_change_min': self.price_change_min.value(),
        'price_change_max': 100.0,
        'volume_ratio_min': self.volume_ratio_min.value(),
        'rsi_min': 0,
        'rsi_max': 100,
        'industry': self.industry_filter.currentText(),
        'monthly_revenue_yoy_min': self.revenue_yoy_min.value(),
        'pe_ratio_max': self.pe_ratio_max.value()
    }

    # 排名門檻
    threshold_mode = self.threshold_mode_combo.currentData()
    ranking_config = {
        'threshold_mode': threshold_mode
    }
    if threshold_mode == "quantile":
        ranking_config.update({
            'recommendation_min_percentile_bp': int(self.min_percentile_bp_spin.value() * 100),
            'recommendation_min_universe_size': self.min_universe_size_spin.value(),
            'recommendation_ranking_method': self.ranking_method_combo.currentData()
        })

    config = {
        'technical': {
            'momentum': momentum,
            'volatility': volatility,
            'trend': trend
        },
        'patterns': {
            'selected': patterns
        },
        'signals': {
            'technical_indicators': technical_indicators,
            'volume_conditions': ['increasing'],
            'weights': {'pattern': 0.30, 'technical': 0.50, 'volume': 0.20}
        },
        'filters': filters,
        'recommendation_ranking': ranking_config,
        'regime': self.strategy_config.get('regime')
    }
    return config
