"""決策工作台首頁 Hero 視覺圖卡與下方三欄追蹤區建構器。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.info_button import InfoButton
from ui_qt.widgets.workbench_visuals import (
    _HomeBreadthDonutWidget,
    _HomeDualForceBarWidget,
    _HomeProgressStripWidget,
)


def build_home_hero_visuals(view: Any, parent_layout: QVBoxLayout) -> None:
    """建立符合設計階層的首頁雙欄 Hero：左側可用度與下一步，右側市場結論與廣度圖。"""

    split = QWidget()
    split.setObjectName("homeHeroSplitWidget")
    split_layout = QBoxLayout(QBoxLayout.LeftToRight, split)
    split_layout.setContentsMargins(0, 4, 0, 2)
    split_layout.setSpacing(12)
    view.home_hero_split_widget = split
    view.home_hero_split_layout = split_layout

    # ---- 左欄：資料可用度總覽 + 今日建議下一步（與頂部重複，預設隱藏讓右欄視覺圖卡全寬展開）----
    left_col = QWidget()
    left_col.setObjectName("homeHeroLeftColumn")
    left_col.setMinimumWidth(260)
    left_col.setMaximumWidth(380)
    left_col.hide()
    left_layout = QVBoxLayout(left_col)
    left_layout.setContentsMargins(0, 0, 0, 0)
    left_layout.setSpacing(10)
    view.home_hero_left_column = left_col

    avail_card = QFrame()
    avail_card.setObjectName("homeAvailabilityCard")
    avail_card.setStyleSheet(
        f"QFrame#homeAvailabilityCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    avail_layout = QVBoxLayout(avail_card)
    avail_layout.setContentsMargins(12, 10, 12, 10)
    avail_layout.setSpacing(6)
    avail_header = QHBoxLayout()
    avail_title = QLabel("資料可用度總覽")
    avail_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 800; border: none;"
    )
    avail_header.addWidget(avail_title)
    avail_header.addWidget(InfoButton("home_data_availability"))
    avail_header.addStretch()
    avail_layout.addLayout(avail_header)

    view.home_avail_index_row = view._make_home_avail_row("大盤指數：未知")
    view.home_avail_decision_row = view._make_home_avail_row("保存決策：尚未載入")
    view.home_avail_stock_row = view._make_home_avail_row("個股資料：未知")
    for row in (
        view.home_avail_index_row,
        view.home_avail_decision_row,
        view.home_avail_stock_row,
    ):
        avail_layout.addWidget(row)
    left_layout.addWidget(avail_card)

    next_card = QFrame()
    next_card.setObjectName("homeNextStepCard")
    next_card.setStyleSheet(
        f"QFrame#homeNextStepCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    next_layout = QVBoxLayout(next_card)
    next_layout.setContentsMargins(12, 10, 12, 10)
    next_layout.setSpacing(6)
    next_title = QLabel("今日建議下一步")
    next_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 800; border: none;"
    )
    next_layout.addWidget(next_title)

    btn_style = (
        f"QPushButton {{ text-align: left; padding: 7px 10px; "
        f"background: {MIDNIGHT_ANALYST.surface_1}; color: {MIDNIGHT_ANALYST.text_primary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; font-weight: 600; }}"
        f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; background: {MIDNIGHT_ANALYST.surface_3}; }}"
        f"QPushButton:disabled {{ color: {MIDNIGHT_ANALYST.text_muted}; }}"
    )
    view.home_next_step_1_btn = QPushButton("1. 檢視市場結論與每日決策")
    view.home_next_step_1_btn.setObjectName("homeNextStep1Button")
    view.home_next_step_1_btn.setStyleSheet(btn_style)
    view.home_next_step_1_btn.clicked.connect(
        lambda: view.navigate_to_drilldown_target("daily_decision")
    )
    view.home_next_step_2_btn = QPushButton("2. 檢查個股資料狀態與更新")
    view.home_next_step_2_btn.setObjectName("homeNextStep2Button")
    view.home_next_step_2_btn.setStyleSheet(btn_style)
    view.home_next_step_2_btn.clicked.connect(view._open_home_next_step_2)
    next_layout.addWidget(view.home_next_step_1_btn)
    next_layout.addWidget(view.home_next_step_2_btn)
    left_layout.addWidget(next_card)
    left_layout.addStretch()

    # ---- 右欄：市場結論與廣度圖 ----
    right_card = QFrame()
    right_card.setObjectName("homeMarketConclusionHero")
    right_card.setStyleSheet(
        f"QFrame#homeMarketConclusionHero {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    right_layout = QVBoxLayout(right_card)
    right_layout.setContentsMargins(12, 8, 12, 8)
    right_layout.setSpacing(6)
    view.home_hero_right_card = right_card

    hero_header = QHBoxLayout()
    hero_header.setSpacing(8)
    hero_title = QLabel("市場結論")
    hero_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13pt; font-weight: 800; border: none;"
    )
    view.home_hero_date_pill = view._make_home_status_pill("尚未載入", "unknown")
    view.home_hero_date_pill.setObjectName("homeHeroDatePill")
    view.home_open_daily_decision_btn = QPushButton("查看每日決策 →")
    view.home_open_daily_decision_btn.setObjectName("homeOpenDailyDecisionButton")
    view.home_open_daily_decision_btn.setProperty("variant", "primary")
    view.home_open_daily_decision_btn.setMinimumHeight(30)
    view.home_open_daily_decision_btn.clicked.connect(
        lambda: view.navigate_to_drilldown_target("daily_decision")
    )
    hero_header.addWidget(hero_title)
    hero_header.addWidget(view.home_hero_date_pill)
    hero_header.addStretch()
    hero_header.addWidget(view.home_open_daily_decision_btn)
    right_layout.addLayout(hero_header)

    view.home_hero_regime_summary_label = QLabel(
        "尚未載入今日總覽快照；請按「唯讀重新整理」或前往「資料與更新」檢查（空白不代表無風險，此摘要非交易建議）。"
    )
    view.home_hero_regime_summary_label.setObjectName("homeHeroRegimeSummary")
    view.home_hero_regime_summary_label.setWordWrap(True)
    view.home_hero_regime_summary_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 600; border: none;"
    )
    right_layout.addWidget(view.home_hero_regime_summary_label)

    # 空快照時的單一收斂引導列（提供唯讀刷新與資料狀態入口，保留不同來源的未知／風險提示）
    view.home_empty_readiness_actions = QFrame()
    view.home_empty_readiness_actions.setObjectName("homeEmptyReadinessActions")
    view.home_empty_readiness_actions.setStyleSheet(
        f"QFrame#homeEmptyReadinessActions {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
    )
    empty_act_l = QHBoxLayout(view.home_empty_readiness_actions)
    empty_act_l.setContentsMargins(10, 6, 10, 6)
    empty_act_l.setSpacing(8)
    empty_act_hint = QLabel(
        "各域目前為未知或尚未載入；空白不代表無風險或過期。",
        view.home_empty_readiness_actions,
    )
    empty_act_hint.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;"
    )
    empty_act_l.addWidget(empty_act_hint, 1)
    view.home_empty_refresh_btn = QPushButton("唯讀重新整理", view.home_empty_readiness_actions)
    view.home_empty_refresh_btn.setObjectName("homeEmptyReadinessRefreshBtn")
    view.home_empty_refresh_btn.setProperty("variant", "primary")
    view.home_empty_refresh_btn.clicked.connect(view.refresh_dashboard)
    empty_act_l.addWidget(view.home_empty_refresh_btn)
    view.home_empty_data_btn = QPushButton("檢查資料狀態 →", view.home_empty_readiness_actions)
    view.home_empty_data_btn.setObjectName("homeEmptyReadinessDataBtn")
    view.home_empty_data_btn.setProperty("variant", "secondary")
    view.home_empty_data_btn.clicked.connect(lambda: view.navigate_to_drilldown_target("update"))
    empty_act_l.addWidget(view.home_empty_data_btn)
    right_layout.addWidget(view.home_empty_readiness_actions)

    visual_row = QFrame()
    visual_row.setObjectName("homeMarketVisualRow")
    visual_row.setStyleSheet(
        f"QFrame#homeMarketVisualRow {{ background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
    )
    visual_layout = QBoxLayout(QBoxLayout.LeftToRight, visual_row)
    visual_layout.setContentsMargins(10, 8, 10, 8)
    visual_layout.setSpacing(12)
    view.home_market_visual_row = visual_row
    view.home_market_visual_layout = visual_layout

    # 市場廣度子面板
    breadth_panel = QWidget()
    breadth_layout = QVBoxLayout(breadth_panel)
    breadth_layout.setContentsMargins(0, 0, 0, 0)
    breadth_layout.setSpacing(8)
    breadth_heading = QLabel("市場廣度概況")
    breadth_heading.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10pt; font-weight: 800; border: none;"
    )
    breadth_layout.addWidget(breadth_heading)

    view.home_breadth_bar_frame = QFrame()
    view.home_breadth_bar_frame.setObjectName("homeBreadthStackedBar")
    view.home_breadth_bar_frame.setMinimumHeight(24)
    view.home_breadth_bar_frame.setMaximumHeight(26)
    view.home_breadth_bar_frame.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px;"
    )
    bar_layout = QHBoxLayout(view.home_breadth_bar_frame)
    bar_layout.setContentsMargins(2, 2, 2, 2)
    bar_layout.setSpacing(2)
    view.home_breadth_bar_layout = bar_layout
    view.home_breadth_seg_up = QLabel("")
    view.home_breadth_seg_up.setAlignment(Qt.AlignCenter)
    view.home_breadth_seg_up.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.market_up}; color: {MIDNIGHT_ANALYST.text_primary}; font-size: 8.5pt; font-weight: 700; border-radius: 3px;"
    )
    view.home_breadth_seg_down = QLabel("")
    view.home_breadth_seg_down.setAlignment(Qt.AlignCenter)
    view.home_breadth_seg_down.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.market_down}; color: #052e16; font-size: 8.5pt; font-weight: 700; border-radius: 3px;"
    )
    view.home_breadth_seg_flat = QLabel("")
    view.home_breadth_seg_flat.setAlignment(Qt.AlignCenter)
    view.home_breadth_seg_flat.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8pt; font-weight: 700; border-radius: 3px;"
    )
    view.home_breadth_unknown_label = QLabel("漲跌家數：未知（尚未載入完整分類資料）")
    view.home_breadth_unknown_label.setAlignment(Qt.AlignCenter)
    view.home_breadth_unknown_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;"
    )
    bar_layout.addWidget(view.home_breadth_seg_up)
    bar_layout.addWidget(view.home_breadth_seg_down)
    bar_layout.addWidget(view.home_breadth_seg_flat)
    bar_layout.addWidget(view.home_breadth_unknown_label)
    breadth_layout.addWidget(view.home_breadth_bar_frame)

    donut_row = QHBoxLayout()
    donut_row.setSpacing(12)
    view.home_breadth_donut = _HomeBreadthDonutWidget()
    donut_row.addWidget(view.home_breadth_donut, 0, Qt.AlignVCenter)
    legend_col = QVBoxLayout()
    legend_col.setSpacing(4)
    view.home_breadth_up_legend = QLabel("● 上漲家數：未知")
    view.home_breadth_up_legend.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.market_up}; font-size: 9.5pt; font-weight: 700; border: none;"
    )
    view.home_breadth_down_legend = QLabel("● 下跌家數：未知")
    view.home_breadth_down_legend.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.market_down}; font-size: 9.5pt; font-weight: 700; border: none;"
    )
    view.home_breadth_flat_legend = QLabel("● 平盤家數：未知")
    view.home_breadth_flat_legend.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9.5pt; font-weight: 600; border: none;"
    )
    legend_col.addStretch()
    legend_col.addWidget(view.home_breadth_up_legend)
    legend_col.addWidget(view.home_breadth_down_legend)
    legend_col.addWidget(view.home_breadth_flat_legend)
    legend_col.addStretch()
    donut_row.addLayout(legend_col, 1)
    breadth_layout.addLayout(donut_row)
    visual_layout.addWidget(breadth_panel, 5)

    # 右側市場結構與 KPI 2x2 方格（誠實呈現 DTO，不繪製假盤中曲線）
    stats_panel = QFrame()
    stats_panel.setObjectName("homeMarketStatsPanel")
    stats_panel.setStyleSheet(
        "QFrame#homeMarketStatsPanel { background: transparent; border: none; }"
    )
    stats_layout = QVBoxLayout(stats_panel)
    stats_layout.setContentsMargins(0, 0, 0, 0)
    stats_layout.setSpacing(6)

    kpi_grid = QGridLayout()
    kpi_grid.setContentsMargins(0, 0, 0, 0)
    kpi_grid.setSpacing(8)

    def _make_kpi_tile(obj_name: str, caption_text: str) -> tuple[QFrame, QVBoxLayout]:
        tile = QFrame()
        tile.setObjectName(obj_name)
        tile.setStyleSheet(
            f"QFrame#{obj_name} {{ background: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
        )
        tl = QVBoxLayout(tile)
        tl.setContentsMargins(10, 7, 10, 7)
        tl.setSpacing(3)
        cap = QLabel(caption_text)
        cap.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; font-weight: 700; border: none;"
        )
        tl.addWidget(cap)
        return tile, tl

    tile_idx, tl_idx = _make_kpi_tile("homeKpiIndexTile", "加權指數 (TAIEX)")
    view.home_kpi_index_value = QLabel("未知")
    view.home_kpi_index_value.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13.5pt; font-weight: 800; border: none;"
    )
    view.home_kpi_index_ret = QLabel("5日 / 20日：未知")
    view.home_kpi_index_ret.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 700; border: none;"
    )
    view.home_kpi_index_ma = QLabel("月線 / 季線乖離：未知")
    view.home_kpi_index_ma.setWordWrap(True)
    view.home_kpi_index_ma.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;"
    )
    tl_idx.addWidget(view.home_kpi_index_value)
    tl_idx.addWidget(view.home_kpi_index_ret)
    tl_idx.addWidget(view.home_kpi_index_ma)
    tl_idx.addStretch()

    tile_reg, tl_reg = _make_kpi_tile("homeKpiRegimeTile", "盤勢與多空力道")
    view.home_kpi_regime_value = QLabel("未知")
    view.home_kpi_regime_value.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.status_info}; font-size: 12pt; font-weight: 800; border: none;"
    )
    view.home_kpi_force_bar = _HomeDualForceBarWidget()
    view.home_kpi_regime_sub = QLabel("ADX / +DI / -DI：未知")
    view.home_kpi_regime_sub.setWordWrap(True)
    view.home_kpi_regime_sub.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;"
    )
    tl_reg.addWidget(view.home_kpi_regime_value)
    tl_reg.addWidget(view.home_kpi_force_bar)
    tl_reg.addWidget(view.home_kpi_regime_sub)
    tl_reg.addStretch()

    tile_rot, tl_rot = _make_kpi_tile("homeKpiRotationTile", "產業輪動極值 (20日超額)")
    view.home_kpi_rot_lead = QLabel("▲ 領先：未知")
    view.home_kpi_rot_lead.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.market_up}; font-size: 9.5pt; font-weight: 800; border: none;"
    )
    view.home_kpi_rot_lag = QLabel("▼ 落後：未知")
    view.home_kpi_rot_lag.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.market_down}; font-size: 9.5pt; font-weight: 800; border: none;"
    )
    view.home_kpi_rot_spread = QLabel("強弱差：未知")
    view.home_kpi_rot_spread.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;"
    )
    tl_rot.addWidget(view.home_kpi_rot_lead)
    tl_rot.addWidget(view.home_kpi_rot_lag)
    tl_rot.addWidget(view.home_kpi_rot_spread)
    tl_rot.addStretch()

    tile_ev, tl_ev = _make_kpi_tile("homeKpiEvidenceTile", "研究候補與證據成熟度")
    view.home_kpi_ev_value = QLabel("尚未載入")
    view.home_kpi_ev_value.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11pt; font-weight: 800; border: none;"
    )
    view.home_kpi_ev_bar = _HomeProgressStripWidget()
    view.home_kpi_ev_sub = QLabel("篩選與歷史回測追蹤：等待載入")
    view.home_kpi_ev_sub.setWordWrap(True)
    view.home_kpi_ev_sub.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;"
    )
    tl_ev.addWidget(view.home_kpi_ev_value)
    tl_ev.addWidget(view.home_kpi_ev_bar)
    tl_ev.addWidget(view.home_kpi_ev_sub)
    tl_ev.addStretch()

    kpi_grid.addWidget(tile_idx, 0, 0)
    kpi_grid.addWidget(tile_reg, 0, 1)
    kpi_grid.addWidget(tile_rot, 1, 0)
    kpi_grid.addWidget(tile_ev, 1, 1)
    kpi_grid.setColumnStretch(0, 1)
    kpi_grid.setColumnStretch(1, 1)
    stats_layout.addLayout(kpi_grid, 1)

    view.home_hero_stats_primary = QLabel("基準／盤勢：未知")
    view.home_hero_stats_primary.hide()
    view.home_hero_stats_secondary = QLabel("研究候補與歷史證據：尚未載入")
    view.home_hero_stats_secondary.hide()
    stats_note = QLabel("不產生盤中曲線；基準點位、報酬或家數缺值一律顯示未知。")
    stats_note.setWordWrap(True)
    stats_note.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 7.8pt; border: none;"
    )
    stats_layout.addWidget(stats_note)
    visual_layout.addWidget(stats_panel, 7)

    right_layout.addWidget(visual_row, 1)

    split_layout.addWidget(left_col, 4)
    split_layout.addWidget(right_card, 8)
    parent_layout.addWidget(split)


def build_home_bottom_trio(view: Any, parent_layout: QVBoxLayout) -> None:
    """在追蹤區呈現候選、題材與捷徑。"""

    trio = QWidget()
    trio.setObjectName("homeBottomTrioWidget")
    trio_layout = QBoxLayout(QBoxLayout.LeftToRight, trio)
    trio_layout.setContentsMargins(0, 0, 0, 0)
    trio_layout.setSpacing(10)
    view.home_bottom_trio_widget = trio
    view.home_bottom_trio_layout = trio_layout

    # 1. 今日研究候選與訊號焦點
    watch_card = QFrame()
    watch_card.setObjectName("homeWatchlistSummaryCard")
    watch_card.setStyleSheet(
        f"QFrame#homeWatchlistSummaryCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    watch_layout = QVBoxLayout(watch_card)
    watch_layout.setContentsMargins(12, 10, 12, 10)
    watch_layout.setSpacing(6)
    w_head = QBoxLayout(QBoxLayout.LeftToRight)
    watch_identity = QHBoxLayout()
    w_title = QLabel("今日研究候選焦點")
    w_title.setWordWrap(True)
    w_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 800; border: none;"
    )
    view.home_watchlist_title_label = w_title
    view.home_watchlist_count_label = QLabel("尚未載入")
    view.home_watchlist_count_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;"
    )
    w_open_btn = QPushButton("前往綜合選股 →")
    w_open_btn.setObjectName("homeOpenRecommendationFocusButton")
    w_open_btn.setProperty("variant", "ghost")
    w_open_btn.clicked.connect(lambda: view.navigate_to_drilldown_target("recommendation"))
    watch_identity.addWidget(w_title)
    watch_identity.addWidget(view.home_watchlist_count_label)
    watch_identity.addStretch(1)
    w_head.addLayout(watch_identity, 1)
    w_head.addWidget(w_open_btn, 0, Qt.AlignLeft)
    watch_layout.addLayout(w_head)

    view.home_candidate_controls_layout.removeWidget(view.home_candidate_preview)
    watch_layout.addWidget(view.home_candidate_preview)
    view.daily_journey_details_panel.content_layout.removeWidget(view.home_candidate_selector_row)
    watch_layout.addWidget(view.home_candidate_selector_row)
    watch_layout.addWidget(view.daily_candidate_advice_button, 0, Qt.AlignLeft)
    view.home_candidate_action_reason = QLabel("候選資料尚未載入，請重新整理狀態。")
    view.home_candidate_action_reason.setWordWrap(True)
    view.home_candidate_action_reason.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt;"
    )
    watch_layout.addWidget(view.home_candidate_action_reason)

    view.home_watchlist_rows_container = QWidget()
    view.home_watchlist_rows_layout = QVBoxLayout(view.home_watchlist_rows_container)
    view.home_watchlist_rows_layout.setContentsMargins(0, 0, 0, 0)
    view.home_watchlist_rows_layout.setSpacing(4)
    watch_layout.addWidget(view.home_watchlist_rows_container, 1)
    watch_layout.addStretch()

    # 2. 產業強弱輪動與題材
    theme_card = QFrame()
    theme_card.setObjectName("homeThemeHighlightCard")
    theme_card.setStyleSheet(
        f"QFrame#homeThemeHighlightCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    theme_layout = QVBoxLayout(theme_card)
    theme_layout.setContentsMargins(12, 10, 12, 10)
    theme_layout.setSpacing(6)
    t_head = QBoxLayout(QBoxLayout.LeftToRight)
    theme_identity = QHBoxLayout()
    t_title = QLabel("產業輪動與題材強弱")
    t_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 800; border: none;"
    )
    view.home_theme_card_date_label = QLabel("未載入版本")
    view.home_theme_card_date_label.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Preferred)
    view.home_theme_card_date_label.setMinimumWidth(96)
    view.home_theme_card_date_label.setMaximumWidth(16777215)
    view.home_theme_card_date_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;"
    )
    t_open_btn = QPushButton("前往題材 →")
    t_open_btn.setObjectName("homeOpenThemeFocusButton")
    t_open_btn.setProperty("variant", "ghost")
    t_open_btn.clicked.connect(view._open_home_industry_themes)
    theme_identity.addWidget(t_title)
    theme_identity.addWidget(view.home_theme_card_date_label)
    theme_identity.addStretch(1)
    t_head.addLayout(theme_identity, 1)
    t_head.addWidget(t_open_btn, 0, Qt.AlignRight)
    theme_layout.addLayout(t_head)
    view.home_trio_card_headers = (w_head, t_head)

    view.home_theme_rows_container = QWidget()
    view.home_theme_rows_layout = QVBoxLayout(view.home_theme_rows_container)
    view.home_theme_rows_layout.setContentsMargins(0, 0, 0, 0)
    view.home_theme_rows_layout.setSpacing(4)
    theme_layout.addWidget(view.home_theme_rows_container, 1)

    # 3. 持倉與觀察提醒 + 2x2 工作區捷徑
    sec_card = QFrame()
    sec_card.setObjectName("homeSecondaryActionsCard")
    sec_card.setStyleSheet(
        f"QFrame#homeSecondaryActionsCard {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    sec_layout = QVBoxLayout(sec_card)
    sec_layout.setContentsMargins(12, 10, 12, 10)
    sec_layout.setSpacing(6)
    sec_title = QLabel("提醒重點與工作區捷徑")
    sec_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 10.5pt; font-weight: 800; border: none;"
    )
    sec_layout.addWidget(sec_title)

    reminders = QHBoxLayout()
    reminders.setSpacing(6)
    for key, label in (("review", "查看待判讀"), ("warning", "查看警告")):
        button = QPushButton(label, sec_card)
        button.setObjectName(f"workbenchHomeReminder_{key}")
        button.setProperty("variant", "secondary")
        button.clicked.connect(
            lambda _checked=False, target=key: view._on_summary_block_clicked(target)
        )
        reminders.addWidget(button)
    sec_layout.addLayout(reminders)

    view.home_alert_rows_container = QWidget()
    view.home_alert_rows_layout = QVBoxLayout(view.home_alert_rows_container)
    view.home_alert_rows_layout.setContentsMargins(0, 0, 0, 2)
    view.home_alert_rows_layout.setSpacing(4)
    sec_layout.addWidget(view.home_alert_rows_container)

    tile_style = (
        f"QPushButton {{ text-align: left; padding: 6px 10px; "
        f"background: transparent; color: {MIDNIGHT_ANALYST.text_primary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 5px; "
        "font-size: 9pt; font-weight: 500; }"
        f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; background: {MIDNIGHT_ANALYST.surface_3}; }}"
        f"QPushButton:disabled {{ color: {MIDNIGHT_ANALYST.text_muted}; }}"
    )
    view.home_goto_watchlist_btn = QPushButton("自選名單 →")
    view.home_goto_watchlist_btn.setObjectName("homeGotoWatchlistButton")
    view.home_goto_watchlist_btn.setToolTip("進入自選與研究名單")
    view.home_goto_watchlist_btn.setStyleSheet(tile_style)
    view.home_goto_watchlist_btn.clicked.connect(
        lambda: view.navigate_to_drilldown_target("watchlist")
    )
    view.home_goto_data_status_btn = QPushButton("資料狀態 →")
    view.home_goto_data_status_btn.setObjectName("homeGotoDataStatusButton")
    view.home_goto_data_status_btn.setToolTip("檢視各資料來源與更新限制")
    view.home_goto_data_status_btn.setStyleSheet(tile_style)
    view.home_goto_data_status_btn.clicked.connect(
        lambda: view.navigate_to_drilldown_target("update")
    )
    view.home_research_evidence_button.setText("研究證據 →")
    view.home_research_evidence_button.setStyleSheet(tile_style)
    view.home_advanced_button.setText("完整工作台")
    view.home_advanced_button.setStyleSheet(tile_style)

    nav_grid = QGridLayout()
    nav_grid.setContentsMargins(0, 2, 0, 0)
    nav_grid.setSpacing(6)
    nav_grid.addWidget(view.home_goto_watchlist_btn, 0, 0)
    nav_grid.addWidget(view.home_goto_data_status_btn, 0, 1)
    nav_grid.addWidget(view.home_research_evidence_button, 1, 0)
    nav_grid.addWidget(view.home_advanced_button, 1, 1)
    sec_layout.addLayout(nav_grid)

    view.home_toggle_diag_btn = QPushButton("展開完整研究明細與診斷")
    view.home_toggle_diag_btn.setObjectName("homeToggleFullDiagnosticsButton")
    view.home_toggle_diag_btn.setProperty("variant", "ghost")
    view.home_toggle_diag_btn.clicked.connect(view._toggle_home_full_diagnostics)
    sec_layout.addWidget(view.home_toggle_diag_btn)
    sec_layout.addStretch()

    trio_layout.addWidget(watch_card, 4)
    trio_layout.addWidget(theme_card, 4)
    trio_layout.addWidget(sec_card, 4)
    view._home_trio_cards = (watch_card, theme_card, sec_card)
    parent_layout.insertWidget(0, trio)
    view._render_home_theme_highlight_card(view._theme_research_snapshot)
    view._render_home_alert_rows(None)


def sync_home_visual_orientation(view: Any) -> None:
    """依目前視窗寬度調整首頁 Hero、狀態列與底部三欄排版方向。"""

    width = view.overview_scroll_area.viewport().width()
    if width <= 0:
        width = view.width()
    narrow = width < 960
    if hasattr(view, "home_readiness_top_layout"):
        view.home_readiness_top_layout.setDirection(
            QBoxLayout.TopToBottom if width < 1020 else QBoxLayout.LeftToRight
        )
    if hasattr(view, "home_top_status_strip_layout"):
        strip_cols = 1 if width < 520 else (2 if width < 820 else 3)
        if strip_cols != getattr(view, "_home_top_strip_columns", 3):
            view._home_top_strip_columns = strip_cols
            pills = (
                view.home_top_pill_decision,
                view.home_top_pill_market,
                view.home_top_pill_stock,
            )
            for p in pills:
                view.home_top_status_strip_layout.removeWidget(p)
            for idx, p in enumerate(pills):
                view.home_top_status_strip_layout.addWidget(p, idx // strip_cols, idx % strip_cols)
    if hasattr(view, "today_action_header_layout"):
        view.today_action_header_layout.setDirection(
            QBoxLayout.TopToBottom if width < 820 else QBoxLayout.LeftToRight
        )
    if hasattr(view, "home_hero_split_layout"):
        view.home_hero_split_layout.setDirection(
            QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight
        )
        view.home_hero_left_column.setMaximumWidth(16777215 if narrow else 380)
    if hasattr(view, "home_market_visual_layout"):
        view.home_market_visual_layout.setDirection(
            QBoxLayout.TopToBottom if width < 780 else QBoxLayout.LeftToRight
        )
    if hasattr(view, "home_bottom_trio_layout"):
        for header in view.home_trio_card_headers:
            header.setDirection(
                QBoxLayout.TopToBottom if width < 1020 else QBoxLayout.LeftToRight
            )
        cards = view.home_bottom_trio_layout
        trio_cards = getattr(view, "_home_trio_cards", ())
        row_width = sum(
            max(card.minimumWidth(), card.minimumSizeHint().width()) for card in trio_cards
        ) + cards.spacing() * max(0, len(trio_cards) - 1)
        cards.setDirection(
            QBoxLayout.TopToBottom if width < max(820, row_width + 42) else QBoxLayout.LeftToRight
        )
