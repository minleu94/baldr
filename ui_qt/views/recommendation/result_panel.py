"""RecommendationView 結果面板建構器（上方摘要、操作列與個人化設定區）。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QBoxLayout,
    QCheckBox,
    QComboBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.layout_helpers import (
    create_scroll_area,
    set_scroll_content_constraints,
)
from ui_qt.widgets.decision_continuity_controls import (
    PersonalRecommendationChoiceControlsWidget,
)


def create_result_panel(self) -> QWidget:
    """創建結果面板"""
    panel = QWidget()
    layout = QVBoxLayout(panel)
    # 結果在窄版研究區由外層 scroll area 承接，不能讓所有控制項的
    # sizeHint 把整個面板最小寬度鎖死，否則 390px 視窗無法重排。
    set_scroll_content_constraints(panel, horizontal_scroll=False)
    layout.setSpacing(10)

    context_header = QHBoxLayout()
    self.research_context_header_layout = context_header
    self.research_context_summary_label = QLabel(
        "在左側選策略風格，分析後列行情資料日與候選數。查閱歷史名單請展開「回看已保存結果」。"
    )
    self.research_context_summary_label.setWordWrap(True)
    self.research_context_summary_label.setAccessibleName(
        "本次推薦行情資料日與候選數量"
    )
    self.research_context_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; "
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border-left: 4px solid {MIDNIGHT_ANALYST.accent}; padding: 7px; font-size: 12px;"
    )
    context_header.addWidget(self.research_context_summary_label, stretch=1)
    self.conditions_dirty_indicator = QLabel("條件已變更，待重新查詢")
    self.conditions_dirty_indicator.setObjectName("recommendationConditionsDirtyIndicator")
    self.conditions_dirty_indicator.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.status_warning_bg}; color: {MIDNIGHT_ANALYST.warning}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.warning}; border-radius: {MIDNIGHT_ANALYST.radius_badge}px; "
        "padding: 3px 8px; font-size: 11px; font-weight: 700;"
    )
    self.conditions_dirty_indicator.setToolTip("左側策略風格或條件已調整；目前表格仍保留先前結果，請重新執行分析。")
    self.conditions_dirty_indicator.hide()
    context_header.addWidget(self.conditions_dirty_indicator)
    self.research_context_toggle = QToolButton()
    self.research_context_toggle.setText("本次資料日期與來源")
    self.research_context_toggle.setCheckable(True)
    self.research_context_toggle.setAccessibleName("展開本次資料日期與來源")
    self.research_context_toggle.setToolTip(
        "展開可核對本次決策日、資料日、Profile、來源與結果 ID；不會重新執行分析。"
    )
    self.research_context_toggle.toggled.connect(self._toggle_research_context)
    context_header.addWidget(self.research_context_toggle)
    layout.addLayout(context_header)

    self.research_context_label = QLabel(
        "研究上下文：尚未執行；選取結果後顯示標的、區間、決策日、資料日、來源與 Profile。"
    )
    self.research_context_label.setWordWrap(True)
    self.research_context_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.research_context_label.setAccessibleName("推薦分析研究上下文")
    self.research_context_label.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        ""
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; padding: 8px;"
    )
    self.research_context_label.setVisible(False)
    layout.addWidget(self.research_context_label)

    saved_result_history_toggle = QToolButton()
    self.saved_result_history_toggle = saved_result_history_toggle
    saved_result_history_toggle.setObjectName("savedRecommendationHistoryToggle")
    saved_result_history_toggle.setText("回看已保存結果")
    saved_result_history_toggle.setCheckable(True)
    saved_result_history_toggle.setArrowType(Qt.ArrowType.RightArrow)
    saved_result_history_toggle.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    )
    saved_result_history_toggle.setAccessibleName("展開回看已保存推薦結果")
    saved_result_history_toggle.setToolTip(
        "展開後可讀取今日排程結果或明選一筆已保存結果；不會重新執行推薦。"
    )
    saved_result_history_toggle.toggled.connect(
        self._toggle_saved_result_history
    )
    layout.addWidget(saved_result_history_toggle)

    saved_result_history_widget = QWidget()
    saved_result_history_widget.setObjectName("savedRecommendationHistoryControls")
    self.saved_result_history_widget = saved_result_history_widget
    saved_result_history_layout = QVBoxLayout(saved_result_history_widget)
    saved_result_history_layout.setContentsMargins(12, 2, 0, 2)
    saved_result_history_layout.setSpacing(6)

    saved_result_select_row = QHBoxLayout()
    self.saved_result_select_row = saved_result_select_row
    self.saved_result_row = saved_result_select_row
    self.saved_source_combo = QComboBox()
    self.saved_source_combo.setObjectName("savedRecommendationSourceChoice")
    self.saved_source_combo.setAccessibleName("選擇已核驗保存推薦來源")
    self.saved_source_combo.setMinimumHeight(32)
    self.saved_source_combo.setMinimumWidth(0)
    self.saved_source_combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    self.saved_source_combo.addItem("請先讀取可用來源", None)
    self.saved_source_combo.currentIndexChanged.connect(self._on_saved_source_changed)
    saved_result_select_row.addWidget(self.saved_source_combo, 1)
    self.refresh_saved_sources_button = QPushButton("讀取可用來源")
    self.refresh_saved_sources_button.setEnabled(self.config is not None)
    self.refresh_saved_sources_button.clicked.connect(self._refresh_saved_sources)
    saved_result_select_row.addWidget(self.refresh_saved_sources_button)
    saved_result_history_layout.addLayout(saved_result_select_row)

    self.saved_result_workflow_hint = QLabel(
        "回看舊結果：先讀取可用來源，再選一筆並讀取；今天的排程結果可直接查看。"
    )
    self.saved_result_workflow_hint.setObjectName(
        "savedRecommendationWorkflowHint"
    )
    self.saved_result_workflow_hint.setWordWrap(True)
    self.saved_result_workflow_hint.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.saved_result_workflow_hint.setAccessibleName(
        "已保存推薦結果讀取步驟"
    )
    self.saved_result_workflow_hint.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; padding: 0 2px;"
    )
    saved_result_history_layout.addWidget(self.saved_result_workflow_hint)

    saved_result_actions_row = QHBoxLayout()
    self.saved_result_actions_row = saved_result_actions_row
    self.load_daily_recommendation_button = QPushButton("讀取今日排程結果")
    self.load_daily_recommendation_button.setObjectName("loadDailyScheduledRecommendation")
    self.load_daily_recommendation_button.setAccessibleName("讀取今日排程保存推薦結果")
    self.load_daily_recommendation_button.setToolTip(
        "讀取今日排程已保存的研究候選；不重新執行、不寫入證據或交易。"
    )
    self.load_daily_recommendation_button.setEnabled(self.config is not None)
    self.load_daily_recommendation_button.clicked.connect(
        self._load_latest_scheduled_recommendation
    )
    saved_result_actions_row.addWidget(self.load_daily_recommendation_button)
    self.cancel_saved_source_button = QPushButton("取消讀取")
    self.cancel_saved_source_button.setEnabled(False)
    self.cancel_saved_source_button.setVisible(False)
    self.cancel_saved_source_button.clicked.connect(self._cancel_saved_source_read)
    saved_result_actions_row.addWidget(self.cancel_saved_source_button)
    self.saved_result_id_input = QLineEdit()
    self.saved_result_id_input.setObjectName("savedRecommendationResultId")
    self.saved_result_id_input.setPlaceholderText("輸入完整結果 ID；只讀取這一筆")
    self.saved_result_id_input.setAccessibleName("讀取單筆已保存推薦結果 ID")
    self.saved_result_id_input.setClearButtonEnabled(True)
    # 保留舊單筆入口 ABI；日常操作由已核驗選項帶入完整 ID。
    self.saved_result_id_input.setVisible(False)
    saved_result_actions_row.addWidget(self.saved_result_id_input)
    self.load_saved_result_button = QPushButton("讀取所選結果")
    self.load_saved_result_button.setObjectName("loadSavedRecommendationResult")
    self.load_saved_result_button.setAccessibleName("讀取選中的已保存推薦結果")
    self.load_saved_result_button.setToolTip(
        "選擇已核驗保存來源，再讀回完全相同的結果身份；不重新執行推薦。"
    )
    self.load_saved_result_button.setEnabled(self.config is not None)
    self.load_saved_result_button.clicked.connect(
        self._load_saved_recommendation_result
    )
    saved_result_actions_row.addWidget(self.load_saved_result_button)
    self.saved_research_to_workbench_button = QPushButton("送至 Workbench 作研究")
    self.saved_research_to_workbench_button.setObjectName("savedResearchToWorkbench")
    self.saved_research_to_workbench_button.setProperty("variant", "secondary")
    self.saved_research_to_workbench_button.setToolTip(
        "只允許將明選且 canonical 已核驗的單筆保存推薦送到 Workbench 的獨立研究區；"
        "保留原決策日／資料日，不列為今日排程 Advice，不寫入研究決定。"
    )
    self.saved_research_to_workbench_button.setEnabled(False)
    self.saved_research_to_workbench_button.clicked.connect(
        self._send_saved_research_to_workbench
    )
    saved_result_actions_row.addWidget(self.saved_research_to_workbench_button)
    saved_result_actions_row.addStretch(1)
    saved_result_history_layout.addLayout(saved_result_actions_row)
    saved_result_history_widget.setVisible(False)
    layout.addWidget(saved_result_history_widget)

    # 標題只承載閱讀層級與欄位展開；結果操作另列，避免標題被按鈕切碎。
    title_layout = QHBoxLayout()
    self.result_heading_layout = title_layout
    title = QLabel("推薦結果與風險判讀")
    self.result_title_label = title
    title_font = QFont()
    title_font.setPointSize(12)
    title_font.setBold(True)
    title.setFont(title_font)
    title_layout.addWidget(title)
    title_layout.addStretch()

    self.result_columns_toggle = QPushButton("顯示延伸欄位")
    self.result_columns_toggle.setCheckable(True)
    self.result_columns_toggle.setToolTip(
        "展開或收合校準資格、來源版本與其他完整結果欄位；不會變更原始結果。"
    )
    self.result_columns_toggle.setVisible(False)
    self.result_columns_toggle.toggled.connect(self._set_result_columns_expanded)
    title_layout.addWidget(self.result_columns_toggle)
    layout.addLayout(title_layout)

    self.result_status_label = QLabel(
        "尚未分析｜先確認左側策略設定與資料日期，再按「執行推薦分析」。"
    )
    self.result_status_label.setWordWrap(True)
    self.result_status_label.setAccessibleName("推薦分析結果判讀摘要")
    self.result_status_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border-left: 3px solid {MIDNIGHT_ANALYST.accent}; "
        "border-radius: 4px; padding: 7px 9px; font-size: 12px;"
    )
    layout.addWidget(self.result_status_label)

    result_actions_layout = QHBoxLayout()
    self.result_title_layout = result_actions_layout
    # 保存結果按鈕
    self.save_result_btn = QPushButton("保存推薦結果")
    self.save_result_btn.setVisible(False)  # 初始隱藏
    self.save_result_btn.clicked.connect(self._save_recommendation_result)
    if self.config:
        result_actions_layout.addWidget(self.save_result_btn)

    # 加入觀察清單按鈕
    self.add_to_watchlist_btn = QPushButton("加入觀察清單")
    self.add_to_watchlist_btn.setVisible(False)  # 初始隱藏
    self.add_to_watchlist_btn.setEnabled(False)
    self.add_to_watchlist_btn.clicked.connect(self._add_selected_to_watchlist)
    if self.watchlist_service:
        result_actions_layout.addWidget(self.add_to_watchlist_btn)

    # 從已顯示的推薦列進入單股研究；只傳遞目前結果的 metadata，不重新執行推薦。
    self.stock_research_btn = QPushButton("查看個股研究")
    self.stock_research_btn.setVisible(False)
    self.stock_research_btn.setEnabled(False)
    self.stock_research_btn.setToolTip("選取一檔結果股票後，帶著原決策／資料日期查看個股研究。")
    self.stock_research_btn.clicked.connect(self._open_selected_stock_research)
    result_actions_layout.addWidget(self.stock_research_btn)

    # 研究與匯出不是日常第一步，但保留所有既有動作並集中到可展開區。
    self.research_actions_toggle = QToolButton()
    self.research_actions_toggle.setText("研究與匯出")
    self.research_actions_toggle.setCheckable(True)
    self.research_actions_toggle.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextOnly
    )
    self.research_actions_toggle.setSizePolicy(
        QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed
    )
    self.research_actions_toggle.setMinimumWidth(92)
    self.research_actions_toggle.setAccessibleName("展開推薦研究與匯出動作")
    self.research_actions_toggle.setToolTip(
        "展開批次回測、推薦回放與 Excel 匯出；這些動作不會改寫目前推薦結果。"
    )
    self.research_actions_toggle.toggled.connect(self._toggle_research_actions)
    self.research_actions_toggle.setVisible(False)
    result_actions_layout.addWidget(self.research_actions_toggle)
    self.research_actions_widget = QWidget()
    research_panel = QVBoxLayout(self.research_actions_widget)
    research_panel.setContentsMargins(0, 0, 0, 0)
    self.research_scope = QLabel()
    self.research_scope.setTextFormat(Qt.TextFormat.PlainText)
    self.research_scope.setWordWrap(True)
    self.research_scope.setAccessibleName("批次回測與推薦回放的輸入範圍")
    research_panel.addWidget(self.research_scope)
    self.research_actions_layout = QHBoxLayout()
    research_panel.addLayout(self.research_actions_layout)
    self.research_actions_layout.setContentsMargins(0, 0, 0, 0)
    self.research_actions_layout.setSpacing(6)
    self.research_actions_widget.setVisible(False)

    # 送 Research Lab 批次回測按鈕（Phase 3.3）
    self.send_to_backtest_btn = QPushButton("送 Research Lab 批次回測")
    self.send_to_backtest_btn.setToolTip("使用目前推薦名單建立批次研究輸入；這是回測今日名單，不是重播推薦邏輯。")
    self.send_to_backtest_btn.setVisible(False)  # 初始隱藏
    self.send_to_backtest_btn.clicked.connect(self._send_to_backtest)
    self.research_actions_layout.addWidget(self.send_to_backtest_btn)

    self.send_profile_to_portfolio_backtest_btn = QPushButton("送 Research Lab 推薦回放")
    self.send_profile_to_portfolio_backtest_btn.setToolTip(
        "重播整套 Profile/Config，在歷史日期重新產生推薦；不是只回測今日名單。"
        "升降級判讀需保存 Research Run / Evidence 後人工審核。"
    )
    self.send_profile_to_portfolio_backtest_btn.setVisible(False)
    self.send_profile_to_portfolio_backtest_btn.clicked.connect(
        self._send_profile_to_portfolio_backtest
    )
    self.research_actions_layout.addWidget(self.send_profile_to_portfolio_backtest_btn)

    # 📊 匯出 Excel 按鈕
    self.export_report_btn = QPushButton("匯出 Excel")
    self.export_report_btn.setVisible(False)
    self.export_report_btn.clicked.connect(self._export_current_recommendation)
    self.research_actions_layout.addWidget(self.export_report_btn)

    layout.addLayout(result_actions_layout)
    layout.addWidget(self.research_actions_widget)

    personal_capture_row = QHBoxLayout()
    self.personal_capture_row = personal_capture_row
    self.personal_prediction_capture_status_label = QLabel(
        "個人模型擷取：保存並驗證推薦結果後，依當次模式判斷是否建立。"
    )
    self.personal_prediction_capture_status_label.setObjectName(
        "personalPredictionCaptureStatus"
    )
    self.personal_prediction_capture_status_label.setWordWrap(True)
    self.personal_prediction_capture_status_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.personal_prediction_capture_status_label.setAccessibleName(
        "個人模型擷取狀態"
    )
    personal_capture_row.addWidget(
        self.personal_prediction_capture_status_label, 1
    )
    self.personal_prediction_capture_retry_button = QPushButton(
        "建立／重試個人模型擷取"
    )
    self.personal_prediction_capture_retry_button.setObjectName(
        "personalPredictionCaptureRetry"
    )
    self.personal_prediction_capture_retry_button.setToolTip(
        "只使用目前已保存並驗證的結果；不重新執行推薦或套用今日模式。"
    )
    self.personal_prediction_capture_retry_button.setEnabled(False)
    self.personal_prediction_capture_retry_button.clicked.connect(
        self._retry_personal_prediction_capture
    )
    personal_capture_row.addWidget(
        self.personal_prediction_capture_retry_button
    )
    self.personal_research_toggle = QToolButton()
    self.personal_research_toggle.setText("個人模型擷取與評估（進階）")
    self.personal_research_toggle.setCheckable(True)
    self.personal_research_toggle.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    self.personal_research_toggle.setAccessibleName("展開個人模型擷取與 Stage C 評估")
    layout.addWidget(self.personal_research_toggle)
    self.personal_capture_widget = QWidget()
    self.personal_capture_widget.setLayout(personal_capture_row)
    self.personal_capture_widget.setVisible(False)
    layout.addWidget(self.personal_capture_widget)

    personal_assessment_group = QGroupBox("個人模型評估（唯讀）")
    personal_assessment_group.setObjectName("personalModelAssessmentControls")
    personal_assessment_layout = QVBoxLayout(personal_assessment_group)
    personal_assessment_layout.setContentsMargins(8, 6, 8, 6)
    self.personal_model_assessment_intro_label = QLabel(
        "Stage C 沒有 result→summary 索引。請明確選擇目前已核驗結果的 capture 與日摘要 JSON；"
        "本頁不搜尋資料夾、不猜 latest。"
    )
    self.personal_model_assessment_intro_label.setWordWrap(True)
    self.personal_model_assessment_intro_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    personal_assessment_layout.addWidget(self.personal_model_assessment_intro_label)

    capture_path_row = QHBoxLayout()
    self.assessment_capture_path_row = capture_path_row
    capture_path_row.addWidget(QLabel("Personal capture"))
    self.personal_model_assessment_capture_path = QLineEdit()
    self.personal_model_assessment_capture_path.setObjectName(
        "personalModelAssessmentCapturePath"
    )
    self.personal_model_assessment_capture_path.setReadOnly(True)
    self.personal_model_assessment_capture_path.setAccessibleName(
        "明確選取個人模型 capture 路徑"
    )
    self.personal_model_assessment_capture_path.setPlaceholderText(
        "請明確選擇此已保存結果的 capture JSON"
    )
    capture_path_row.addWidget(self.personal_model_assessment_capture_path, 1)
    self.personal_model_assessment_capture_button = QPushButton(
        "選擇 capture…"
    )
    self.personal_model_assessment_capture_button.setObjectName(
        "personalModelAssessmentChooseCapture"
    )
    self.personal_model_assessment_capture_button.clicked.connect(
        self._choose_personal_model_assessment_capture
    )
    capture_path_row.addWidget(self.personal_model_assessment_capture_button)
    personal_assessment_layout.addLayout(capture_path_row)

    summary_path_row = QHBoxLayout()
    self.assessment_summary_path_row = summary_path_row
    summary_path_row.addWidget(QLabel("Stage C 日摘要"))
    self.personal_model_assessment_summary_path = QLineEdit()
    self.personal_model_assessment_summary_path.setObjectName(
        "personalModelAssessmentSummaryPath"
    )
    self.personal_model_assessment_summary_path.setReadOnly(True)
    self.personal_model_assessment_summary_path.setAccessibleName(
        "明確選取 Stage C 日摘要路徑"
    )
    self.personal_model_assessment_summary_path.setPlaceholderText(
        "尚未選擇 Stage C summary JSON"
    )
    summary_path_row.addWidget(self.personal_model_assessment_summary_path, 1)
    self.personal_model_assessment_summary_button = QPushButton(
        "選擇 Stage C summary…"
    )
    self.personal_model_assessment_summary_button.setObjectName(
        "personalModelAssessmentChooseSummary"
    )
    self.personal_model_assessment_summary_button.clicked.connect(
        self._choose_personal_model_assessment_summary
    )
    summary_path_row.addWidget(self.personal_model_assessment_summary_button)
    personal_assessment_layout.addLayout(summary_path_row)

    assessment_action_row = QHBoxLayout()
    self.assessment_action_row = assessment_action_row
    self.personal_model_assessment_read_button = QPushButton(
        "讀取指定評估"
    )
    self.personal_model_assessment_read_button.setObjectName(
        "personalModelAssessmentRead"
    )
    self.personal_model_assessment_read_button.setToolTip(
        "以目前 exact saved result、明示 personal capture、個人 capture root 與明示 Stage C summary 唯讀驗證；不會寫入或尋找其他摘要。"
    )
    self.personal_model_assessment_read_button.clicked.connect(
        self._read_personal_model_assessment
    )
    assessment_action_row.addWidget(
        self.personal_model_assessment_read_button, 0, Qt.AlignLeft
    )
    assessment_action_row.addStretch(1)
    personal_assessment_layout.addLayout(assessment_action_row)

    self.personal_model_assessment_status_label = QLabel(
        "尚未執行評估：載入已保存結果後，明確選擇其 capture 與 Stage C summary JSON。"
    )
    self.personal_model_assessment_status_label.setObjectName(
        "personalModelAssessmentStatus"
    )
    self.personal_model_assessment_status_label.setWordWrap(True)
    self.personal_model_assessment_status_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    self.personal_model_assessment_status_label.setAccessibleName(
        "個人模型評估狀態"
    )
    personal_assessment_layout.addWidget(
        self.personal_model_assessment_status_label
    )

    self.personal_model_assessment_details = QTextEdit()
    self.personal_model_assessment_details.setObjectName(
        "personalModelAssessmentDetails"
    )
    self.personal_model_assessment_details.setReadOnly(True)
    self.personal_model_assessment_details.setAccessibleName(
        "個人模型評估身份與範圍明細"
    )
    self.personal_model_assessment_details.setPlaceholderText(
        "成功讀取後，這裡會列出 assessment identity、scope、metrics 與缺件診斷。"
    )
    self.personal_model_assessment_details.setMinimumHeight(150)
    self.personal_model_assessment_details.setMaximumHeight(360)
    personal_assessment_layout.addWidget(
        self.personal_model_assessment_details
    )
    self.personal_model_assessment_safety_label = QLabel(
        "個人來源僅供研究，非官方歷史可得時間證明；決策日至後續收盤的標籤不是成交損益。"
        "目前證據不足；此處只顯示評估，不寫入或自動切換模型。"
    )
    self.personal_model_assessment_safety_label.setObjectName(
        "personalModelAssessmentSafety"
    )
    self.personal_model_assessment_safety_label.setWordWrap(True)
    personal_assessment_layout.addWidget(
        self.personal_model_assessment_safety_label
    )
    self.personal_assessment_group = personal_assessment_group
    personal_assessment_group.setVisible(False)
    self.personal_research_toggle.toggled.connect(self.personal_capture_widget.setVisible)
    self.personal_research_toggle.toggled.connect(personal_assessment_group.setVisible)
    layout.addWidget(personal_assessment_group)

    self.personal_model_assessment_capture_path.textChanged.connect(
        self._on_personal_model_assessment_path_changed
    )
    self.personal_model_assessment_summary_path.textChanged.connect(
        self._on_personal_model_assessment_path_changed
    )
    self._refresh_personal_model_assessment_controls()

    personal_policy_group = QGroupBox("個人推薦模式")
    self.personal_policy_group = personal_policy_group
    personal_policy_group.setObjectName("personalRecommendationPolicyControls")
    personal_policy_header = QWidget()
    personal_policy_header_layout = QHBoxLayout(personal_policy_header)
    personal_policy_header_layout.setContentsMargins(0, 0, 0, 0)
    self.personal_policy_toggle = QToolButton()
    self.personal_policy_toggle.setText("個人推薦模式（選用設定）")
    self.personal_policy_toggle.setCheckable(True)
    self.personal_policy_toggle.setChecked(False)
    self.personal_policy_toggle.setArrowType(Qt.ArrowType.RightArrow)
    self.personal_policy_toggle.setAccessibleName("展開個人推薦模式設定")
    self.personal_policy_toggle.setToolTip(
        "設定個人規則排序或已驗證候選模式；目前生效模式會一直顯示在右側。"
    )
    self.personal_policy_summary_label = QLabel("")
    self.personal_policy_summary_label.setObjectName(
        "personalRecommendationPolicySummary"
    )
    self.personal_policy_summary_label.setWordWrap(True)
    self.personal_policy_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    personal_policy_header_layout.addWidget(self.personal_policy_toggle)
    personal_policy_header_layout.addWidget(
        self.personal_policy_summary_label, 1
    )
    self.personal_policy_toggle.toggled.connect(
        self._set_personal_policy_expanded
    )
    personal_policy_group.setVisible(False)
    layout.addWidget(personal_policy_header)
    personal_policy_layout = QVBoxLayout(personal_policy_group)
    personal_policy_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    personal_policy_group.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
    personal_policy_layout.setContentsMargins(8, 6, 8, 6)
    personal_policy_row = QHBoxLayout()
    self.personal_policy_row = personal_policy_row
    self.personal_policy_mode_combo = QComboBox()
    self.personal_policy_mode_combo.setObjectName("personalRecommendationMode")
    self.personal_policy_mode_combo.addItem("規則排序（個人紀錄）", "rule_only")
    self.personal_policy_mode_combo.addItem(
        "個人校準機率（需選擇已驗證候選）",
        "personal_calibrated_probability",
    )
    initial_mode_index = self.personal_policy_mode_combo.findData(
        getattr(self._personal_use_policy, "mode", "rule_only")
    )
    if initial_mode_index >= 0:
        self.personal_policy_mode_combo.setCurrentIndex(initial_mode_index)
    # 候選只由 app-level bounded inventory 提供；UI 不解析候選 JSON。
    model_item = self.personal_policy_mode_combo.model().item(1)
    if model_item is not None:
        model_item.setEnabled(
            getattr(self._personal_use_policy, "mode", "")
            == "personal_calibrated_probability"
        )
    personal_policy_row.addWidget(self.personal_policy_mode_combo)
    self.personal_policy_confirm_button = QPushButton("確認並保存設定")
    self.personal_policy_confirm_button.setObjectName("personalRecommendationPolicyConfirm")
    self.personal_policy_confirm_button.clicked.connect(
        self._confirm_personal_use_policy
    )
    personal_policy_row.addWidget(self.personal_policy_confirm_button)
    self.personal_policy_one_shot_button = QPushButton("本次以規則模式執行")
    self.personal_policy_one_shot_button.setObjectName(
        "personalRecommendationOneShotRuleOnly"
    )
    self.personal_policy_one_shot_button.clicked.connect(
        self._confirm_rule_only_for_next_run
    )
    self.personal_policy_one_shot_button.setVisible(False)
    personal_policy_row.addWidget(self.personal_policy_one_shot_button)
    personal_policy_layout.addLayout(personal_policy_row)
    self.personal_policy_status_label = QLabel("")
    self.personal_policy_status_label.setObjectName("personalRecommendationPolicyStatus")
    self.personal_policy_status_label.setWordWrap(True)
    self.personal_policy_status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    self.personal_policy_mode_combo.currentIndexChanged.connect(
        lambda *_args: self._sync_personal_policy_controls()
    )
    personal_policy_layout.addWidget(self.personal_policy_status_label)
    self._sync_personal_policy_controls()

    history_row = QBoxLayout(QBoxLayout.LeftToRight)
    self.personal_policy_history_row = history_row
    history_selector_row = QBoxLayout(QBoxLayout.LeftToRight)
    history_selector_row.setContentsMargins(0, 0, 0, 0)
    self.personal_policy_history_selector_row = history_selector_row
    self.personal_policy_history_label = QLabel("已保存版本")
    self.personal_policy_history_label.setObjectName(
        "personalRecommendationPolicyHistoryLabel"
    )
    self.personal_policy_history_label.setMinimumWidth(0)
    self.personal_policy_history_label.setMinimumHeight(
        self.personal_policy_history_label.sizeHint().height()
    )
    self.personal_policy_history_combo = QComboBox()
    self.personal_policy_history_combo.setObjectName(
        "personalRecommendationPolicyHistory"
    )
    self.personal_policy_history_combo.setAccessibleName("已保存版本")
    self.personal_policy_history_combo.setAccessibleDescription(
        "選擇要回退的個人推薦設定歷史版本；完整版本標籤可透過工具提示讀取。"
    )
    self.personal_policy_history_combo.setMinimumWidth(0)
    self.personal_policy_history_combo.setMinimumContentsLength(18)
    self.personal_policy_history_combo.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    self.personal_policy_history_combo.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Fixed,
    )
    self.personal_policy_history_combo.setMinimumHeight(
        self.personal_policy_history_combo.sizeHint().height()
    )
    self.personal_policy_history_combo.setEnabled(False)
    self.personal_policy_history_label.setBuddy(
        self.personal_policy_history_combo
    )
    history_selector_row.addWidget(self.personal_policy_history_label)
    history_selector_row.addWidget(self.personal_policy_history_combo, 1)
    history_selector_host = QWidget()
    history_selector_host.setLayout(history_selector_row)
    history_selector_row.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    history_row.addWidget(history_selector_host, 1)

    history_actions_row = QBoxLayout(QBoxLayout.LeftToRight)
    history_actions_row.setContentsMargins(0, 0, 0, 0)
    self.personal_policy_history_actions_row = history_actions_row
    self.personal_policy_history_refresh_button = QPushButton("讀取歷史版本")
    self.personal_policy_history_refresh_button.setObjectName(
        "personalRecommendationPolicyHistoryRefresh"
    )
    self.personal_policy_history_refresh_button.setAccessibleName(
        "讀取歷史版本"
    )
    self.personal_policy_history_refresh_button.setAccessibleDescription(
        "安全檢查本機已封存的個人推薦設定歷史版本。"
    )
    self.personal_policy_history_refresh_button.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Fixed,
    )
    self.personal_policy_history_refresh_button.setMinimumHeight(
        self.personal_policy_history_refresh_button.sizeHint().height()
    )
    self.personal_policy_history_refresh_button.setEnabled(
        self.personal_policy_path is not None
    )
    self.personal_policy_history_refresh_button.clicked.connect(
        self._refresh_personal_policy_history
    )
    history_actions_row.addWidget(self.personal_policy_history_refresh_button)
    self.personal_policy_rollback_button = QPushButton("回退到所選版本")
    self.personal_policy_rollback_button.setObjectName(
        "personalRecommendationPolicyRollback"
    )
    self.personal_policy_rollback_button.setAccessibleName("回退到所選版本")
    self.personal_policy_rollback_button.setAccessibleDescription(
        "以新版本記錄所選設定，保留既有歷史版本。"
    )
    self.personal_policy_rollback_button.setSizePolicy(
        QSizePolicy.Policy.Expanding,
        QSizePolicy.Policy.Fixed,
    )
    self.personal_policy_rollback_button.setMinimumHeight(
        self.personal_policy_rollback_button.sizeHint().height()
    )
    self.personal_policy_rollback_button.setEnabled(False)
    self.personal_policy_rollback_button.clicked.connect(
        self._rollback_to_selected_personal_policy
    )
    history_actions_row.addWidget(self.personal_policy_rollback_button)
    history_actions_host = QWidget()
    history_actions_host.setLayout(history_actions_row)
    history_actions_row.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    history_row.addWidget(history_actions_host)
    self.personal_policy_history_combo.currentTextChanged.connect(
        self._update_personal_policy_history_accessibility
    )
    # 兩個 host 掛入同一個 group 後才能建立跨 host 的 Tab 順序。
    personal_policy_layout.addLayout(history_row)
    QWidget.setTabOrder(
        self.personal_policy_history_combo,
        self.personal_policy_history_refresh_button,
    )
    QWidget.setTabOrder(
        self.personal_policy_history_refresh_button,
        self.personal_policy_rollback_button,
    )
    self.personal_policy_history_status_label = QLabel(
        "歷史設定只會由已知封存目錄逐筆驗證；回退會建立新版本。"
    )
    self.personal_policy_history_status_label.setObjectName(
        "personalRecommendationPolicyHistoryStatus"
    )
    self.personal_policy_history_status_label.setWordWrap(True)
    self.personal_policy_history_status_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    personal_policy_layout.addWidget(self.personal_policy_history_status_label)

    source_path_row = QHBoxLayout()
    self.personal_source_path_row = source_path_row
    self.personal_source_database_label = QLabel(
        "個人研究來源 SQLite（明確選擇）"
    )
    self.personal_source_database_label.setWordWrap(True)
    self.personal_source_database_label.setMinimumWidth(0)
    source_path_row.addWidget(self.personal_source_database_label)
    self.personal_source_database_input = QLineEdit(
        self._personal_source_database_saved_path
    )
    self.personal_source_database_input.setObjectName(
        "personalRecommendationSourceDatabasePath"
    )
    self.personal_source_database_input.setMinimumHeight(
        self.personal_source_database_input.sizeHint().height()
    )
    self.personal_source_database_input.setPlaceholderText(
        "輸入或選擇 SQLite 絕對路徑；不會從 DATA_ROOT 自動推定同意"
    )
    self.personal_source_database_input.setClearButtonEnabled(True)
    source_path_row.addWidget(self.personal_source_database_input, 1)
    self.personal_source_database_browse_button = QPushButton("選擇 DB…")
    self.personal_source_database_browse_button.setObjectName(
        "personalRecommendationSourceDatabaseBrowse"
    )
    self.personal_source_database_browse_button.clicked.connect(
        self._browse_personal_source_database
    )
    source_path_row.addWidget(self.personal_source_database_browse_button)
    personal_policy_layout.addLayout(source_path_row)
    self.personal_source_time_check_button = QPushButton("檢查指定來源與候選")
    self.personal_source_time_check_button.setObjectName(
        "personalRecommendationSourceTimeCheck"
    )
    self.personal_source_time_check_button.clicked.connect(
        self._inspect_personal_source_time_binding
    )
    personal_policy_layout.addWidget(self.personal_source_time_check_button)
    self.personal_source_time_trust_checkbox = QCheckBox(
        "我明確信任以上指定 SQLite 的資料時間來源"
    )
    self.personal_source_time_trust_checkbox.setObjectName(
        "personalRecommendationSourceTimeTrust"
    )
    self.personal_source_time_trust_checkbox.setAccessibleDescription(
        "此信任僅供個人研究，不代表官方歷史 PIT。"
    )
    self.personal_source_time_trust_checkbox.setToolTip(
        "我明確信任以上指定 SQLite 的資料時間來源；僅供個人研究，不代表官方歷史 PIT。"
    )
    self.personal_source_time_trust_checkbox.setEnabled(False)
    self.personal_source_time_trust_checkbox.toggled.connect(
        lambda *_args: self._sync_personal_policy_controls()
    )
    personal_policy_layout.addWidget(self.personal_source_time_trust_checkbox)
    self.personal_source_time_trust_note = QLabel(
        "此信任僅供個人研究，不代表官方歷史 PIT。"
    )
    self.personal_source_time_trust_note.setWordWrap(True)
    self.personal_source_time_trust_note.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    personal_policy_layout.addWidget(self.personal_source_time_trust_note)
    self.personal_source_time_status_label = QLabel(
        "預設不信任任何資料庫來源，個人校準保持停用；請明確檢查來源後再另行確認。"
    )
    self.personal_source_time_status_label.setObjectName(
        "personalRecommendationSourceTimeStatus"
    )
    self.personal_source_time_status_label.setWordWrap(True)
    self.personal_source_time_status_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    personal_policy_layout.addWidget(self.personal_source_time_status_label)
    self.personal_source_database_input.textChanged.connect(
        self._clear_personal_source_time_preview
    )

    self.personal_candidate_combo = QComboBox()
    self.personal_candidate_combo.setObjectName("personalRecommendationCandidate")
    self.personal_candidate_combo.setEnabled(False)
    self.personal_candidate_combo.currentIndexChanged.connect(
        self._inspect_selected_personal_candidate
    )
    candidate_row = QHBoxLayout()
    self.personal_candidate_row = candidate_row
    candidate_row.addWidget(QLabel("校準候選"))
    candidate_row.addWidget(self.personal_candidate_combo, 1)
    self.personal_candidate_refresh_button = QPushButton("讀取候選清冊")
    self.personal_candidate_refresh_button.setObjectName(
        "personalRecommendationCandidateRefresh"
    )
    self.personal_candidate_refresh_button.clicked.connect(
        self._load_personal_candidate_inventory
    )
    candidate_row.addWidget(self.personal_candidate_refresh_button)
    personal_policy_layout.addLayout(candidate_row)
    self.personal_candidate_status_label = QLabel(
        "候選只會從明示資料/輸出 root 的唯讀清冊載入。"
        "選取後會重算 artifact/lineage pins；不會反序列化模型。"
    )
    self.personal_candidate_status_label.setObjectName(
        "personalRecommendationCandidateStatus"
    )
    self.personal_candidate_status_label.setWordWrap(True)
    self.personal_candidate_status_label.setTextInteractionFlags(
        Qt.TextInteractionFlag.TextSelectableByMouse
    )
    personal_policy_layout.addWidget(self.personal_candidate_status_label)
    self._sync_personal_policy_controls()
    layout.addWidget(personal_policy_group)


    from ui_qt.views.recommendation.result_panel_sections import build_result_splitter_section

    build_result_splitter_section(self, panel, layout)
    return panel
