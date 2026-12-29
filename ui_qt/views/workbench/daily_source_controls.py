"""今日候選來源與導覽控制項。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QToolButton, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def build_daily_source_controls(journey_details_layout, parent_panel, callbacks):
    components = SimpleNamespace()
    source_details_row = QWidget()
    components.daily_source_details_row = source_details_row
    source_details_layout = QHBoxLayout(source_details_row)
    source_details_layout.setContentsMargins(0, 0, 0, 0)
    source_details_layout.setSpacing(8)
    source_details_label = QLabel("來源核對")
    source_details_label.setAccessibleName("每日推薦來源核對區")
    source_details_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: 700;"
    )
    source_details_layout.addWidget(source_details_label)
    components.daily_detail_button = QToolButton()
    components.daily_detail_button.setObjectName("dailySourceDetailsToggle")
    components.daily_detail_button.setAutoRaise(True)
    components.daily_detail_button.setCheckable(True)
    components.daily_detail_button.setToolButtonStyle(
        Qt.ToolButtonStyle.ToolButtonTextBesideIcon
    )
    components.daily_detail_button.setArrowType(Qt.ArrowType.RightArrow)
    components.daily_detail_button.setText("展開來源／範圍／排除")
    components.daily_detail_button.setAccessibleName(
        "展開每日來源詳情：本次推薦來源、候選範圍、篩選與排除"
    )
    components.daily_detail_button.setToolTip(
        "查看本次推薦結果、來源、候選範圍、篩選排除及證據狀態。唯讀，不會重新執行推薦。"
    )
    components.daily_detail_button.toggled.connect(callbacks._toggle_daily_detail)
    source_details_layout.addWidget(components.daily_detail_button)
    source_details_layout.addStretch(1)
    journey_details_layout.addWidget(source_details_row)

    candidate_selector_row = QWidget()
    components.home_candidate_selector_row = candidate_selector_row
    candidate_selector_layout = QHBoxLayout(candidate_selector_row)
    candidate_selector_layout.setContentsMargins(0, 0, 0, 0)
    candidate_selector_layout.setSpacing(8)
    candidate_selector_label = QLabel("研究股票")
    candidate_selector_label.setAccessibleName("每日候選研究股票選擇說明")
    components.daily_candidate_selector = QComboBox()
    components.daily_candidate_selector.setAccessibleName("每日候選研究股票明選")
    components.daily_candidate_selector.setMinimumContentsLength(10)
    components.daily_candidate_selector.setMinimumWidth(0)
    components.daily_candidate_selector.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    components.daily_candidate_selector.addItem("請選擇研究股票", None)
    components.daily_candidate_selector.setEnabled(False)
    components.daily_candidate_selector.currentIndexChanged.connect(
        callbacks._on_daily_candidate_selection_changed
    )
    candidate_selector_layout.addWidget(candidate_selector_label)
    candidate_selector_layout.addWidget(components.daily_candidate_selector, 1)
    journey_details_layout.addWidget(candidate_selector_row)

    actions_row = QWidget()
    components.daily_action_row = actions_row
    components.daily_action_layout = QHBoxLayout(actions_row)
    components.daily_action_layout.setContentsMargins(0, 0, 0, 0)
    components.daily_action_layout.setSpacing(8)
    components.daily_candidate_button = QPushButton("開啟候選研究報告")
    components.daily_candidate_button.setProperty("variant", "primary")
    components.daily_candidate_button.setStyleSheet(
        f"QPushButton:disabled {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_muted}; border-color: {MIDNIGHT_ANALYST.border}; }}"
    )
    components.daily_candidate_button.setAccessibleName("開啟每日候選個股研究報告")
    components.daily_candidate_button.setToolTip(
        "以每日候選的股票代號、決策日與來源 identity 開啟既有個股研究報告；不新增觀察清單。"
    )
    components.daily_candidate_button.clicked.connect(callbacks._open_daily_candidate_research)
    candidate_selector_layout.addWidget(components.daily_candidate_button)
    components.daily_saved_result_button = QPushButton("讀回這筆保存的推薦結果")
    components.daily_saved_result_button.setProperty("variant", "secondary")
    components.daily_saved_result_button.setEnabled(False)
    components.daily_saved_result_button.setStyleSheet(
        f"QPushButton:disabled {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"color: {MIDNIGHT_ANALYST.text_muted}; border-color: {MIDNIGHT_ANALYST.border}; }}"
    )
    components.daily_saved_result_button.setAccessibleName("明選原保存推薦結果唯讀回訪")
    components.daily_saved_result_button.setToolTip(
        "只按原結果ID讀回保存時的候選與日期；不是今日推薦，不重跑分析或補齊缺資料。"
    )
    components.daily_saved_result_button.clicked.connect(callbacks._open_daily_saved_result)
    components.daily_saved_result_row = QWidget(parent_panel)
    components.daily_saved_result_row.setObjectName("dailySavedRecommendationRow")
    saved_result_layout = QHBoxLayout(components.daily_saved_result_row)
    saved_result_layout.setContentsMargins(0, 0, 0, 0)
    saved_result_layout.setSpacing(8)
    saved_result_label = QLabel("回訪原保存結果")
    saved_result_label.setAccessibleName("回訪原保存推薦結果入口")
    saved_result_layout.addWidget(saved_result_label)
    saved_result_layout.addWidget(components.daily_saved_result_button)
    saved_result_layout.addStretch(1)
    components.daily_saved_result_row.hide()
    journey_details_layout.addWidget(components.daily_saved_result_row)
    components.daily_watchlist_button = QPushButton("查看既有觀察清單")
    components.daily_watchlist_button.setProperty("variant", "secondary")
    components.daily_watchlist_button.setAccessibleName("查看既有觀察清單")
    components.daily_watchlist_button.setToolTip(
        "查看既有觀察清單；Workbench 不會因每日候選自動新增或修改清單。"
    )
    components.daily_watchlist_button.clicked.connect(
        lambda: callbacks.navigate_to_drilldown_target("watchlist")
    )
    components.daily_evidence_button = QPushButton("查看證據成熟度")
    components.daily_evidence_button.setProperty("variant", "secondary")
    components.daily_evidence_button.setAccessibleName("查看每日證據成熟度")
    components.daily_evidence_button.setToolTip(
        "切到既有證據頁查看範圍、身份與各成熟度窗口；不執行重算。"
    )
    components.daily_evidence_button.clicked.connect(lambda: callbacks.select_subtab("Evidence"))
    components.daily_candidate_advice_button = QPushButton("查看這檔策略判讀")
    components.daily_candidate_advice_button.setProperty("variant", "secondary")
    components.daily_candidate_advice_button.setAccessibleName("查看所選每日候選的同源策略判讀")
    components.daily_candidate_advice_button.setToolTip(
        "只在 Advice 列與所選候選的 result ID、股票、決策日及資料日完全相同時開啟；"
        "不相符、缺值或重複時不跳轉，也不推定有建議。"
    )
    components.daily_candidate_advice_button.setEnabled(False)
    components.daily_candidate_advice_button.hide()
    components.daily_candidate_advice_button.clicked.connect(callbacks._open_daily_candidate_advice)
    for button in (
        components.daily_watchlist_button,
        components.daily_evidence_button,
    ):
        components.daily_action_layout.addWidget(button)
    components.daily_action_layout.addStretch()
    journey_details_layout.addWidget(actions_row)

    return components
