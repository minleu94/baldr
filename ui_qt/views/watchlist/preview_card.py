"""自選清單的個股快速預覽卡。"""

from types import SimpleNamespace

from PySide6.QtWidgets import (
    QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout,
)

from ui_qt.theme import MIDNIGHT_ANALYST


def build_selected_stock_preview_card(config, open_stock_analysis):
    parts = SimpleNamespace()
    card = QFrame()
    card.setObjectName("watchlistSelectedStockPreviewCard")
    card.setMinimumWidth(260)
    card.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
    card.setStyleSheet(
        f"QFrame#watchlistSelectedStockPreviewCard {{ background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; "
        f"border-radius: {MIDNIGHT_ANALYST.radius_panel}px; }}"
    )
    layout = QVBoxLayout(card)
    layout.setContentsMargins(14, 14, 14, 14)
    layout.setSpacing(10)

    # Header: eyebrow + source badge + title + meta
    top_row = QHBoxLayout()
    top_row.setSpacing(6)
    eyebrow = QLabel("個股快速預覽")
    eyebrow.setObjectName("watchlistPreviewEyebrow")
    eyebrow.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.accent}; font-size: 11px; font-weight: 700;"
    )
    top_row.addWidget(eyebrow)
    top_row.addStretch()
    parts.preview_source_badge = QLabel("未選取")
    parts.preview_source_badge.setObjectName("watchlistPreviewSourceBadge")
    parts.preview_source_badge.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 4px; "
        f"padding: 2px 8px; font-size: 11px; font-weight: 600;"
    )
    top_row.addWidget(parts.preview_source_badge)
    layout.addLayout(top_row)

    parts.preview_stock_title = QLabel("尚未選取個股")
    parts.preview_stock_title.setObjectName("watchlistPreviewStockTitle")
    parts.preview_stock_title.setWordWrap(True)
    parts.preview_stock_title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 17px; font-weight: 700;"
    )
    layout.addWidget(parts.preview_stock_title)

    parts.preview_stock_meta = QLabel("點選左側候選列，即可預覽保存來源、查看狀態與研究入口。")
    parts.preview_stock_meta.setObjectName("watchlistPreviewStockMeta")
    parts.preview_stock_meta.setWordWrap(True)
    parts.preview_stock_meta.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    layout.addWidget(parts.preview_stock_meta)

    # 當前行情和原研究保存快照分開顯示，避免把最新價格當成當時依據。
    parts.current_stock_preview = None
    parts._current_stock_preview_code = ""
    if config is not None and getattr(config, "db_file", None):
        from ui_qt.widgets.research_digest import StockPreview

        parts.current_stock_preview = StockPreview(config, card)
        parts.current_stock_preview.setObjectName("watchlistCurrentStockPreview")
        layout.addWidget(parts.current_stock_preview)

    # 原研究保存的價格與日期保留在自己的區塊。
    quote_frame = QFrame()
    quote_frame.setObjectName("watchlistPreviewQuoteFrame")
    quote_frame.setStyleSheet(
        f"QFrame#watchlistPreviewQuoteFrame {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 8px; }}"
    )
    quote_layout = QVBoxLayout(quote_frame)
    quote_layout.setContentsMargins(12, 10, 12, 10)
    quote_layout.setSpacing(6)

    parts.preview_price_label = QLabel("保存時收盤：尚未選取")
    parts.preview_price_label.setObjectName("watchlistPreviewPrice")
    parts.preview_price_label.setWordWrap(True)
    parts.preview_price_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 18px; font-weight: 700;"
    )
    quote_layout.addWidget(parts.preview_price_label)

    parts.preview_change_label = QLabel("漲跌幅：未知（候選池不預載日線報價，非 0）")
    parts.preview_change_label.setObjectName("watchlistPreviewChange")
    parts.preview_change_label.setWordWrap(True)
    parts.preview_change_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    quote_layout.addWidget(parts.preview_change_label)

    parts.preview_date_label = QLabel("行情資料日：未知｜決策日：未知")
    parts.preview_date_label.setObjectName("watchlistPreviewDate")
    parts.preview_date_label.setWordWrap(True)
    parts.preview_date_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px;"
    )
    quote_layout.addWidget(parts.preview_date_label)

    parts.preview_chart_notice = QLabel(
        "本區顯示研究保存時的行情與日期。缺值標為未知，不虛構價格或走勢。"
        + ("上方目前行情依各自資料日顯示。" if parts.current_stock_preview is not None else "")
    )
    parts.preview_chart_notice.setObjectName("watchlistPreviewChartNotice")
    parts.preview_chart_notice.setWordWrap(True)
    parts.preview_chart_notice.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_3}; color: {MIDNIGHT_ANALYST.text_muted}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; "
        f"padding: 8px 10px; font-size: 11px;"
    )
    quote_layout.addWidget(parts.preview_chart_notice)
    layout.addWidget(quote_frame)

    # Metadata Facts Grid (2 columns)
    facts_frame = QFrame()
    facts_frame.setObjectName("watchlistPreviewFactsFrame")
    facts_frame.setStyleSheet(
        f"QFrame#watchlistPreviewFactsFrame {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 8px; }}"
    )
    facts_grid = QGridLayout(facts_frame)
    facts_grid.setContentsMargins(12, 10, 12, 10)
    facts_grid.setHorizontalSpacing(10)
    facts_grid.setVerticalSpacing(6)

    def _make_fact(row_idx: int, col_idx: int, label_txt: str) -> QLabel:
        box = QVBoxLayout()
        box.setSpacing(1)
        k_lbl = QLabel(label_txt)
        k_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 11px;")
        v_lbl = QLabel("—")
        v_lbl.setWordWrap(True)
        v_lbl.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px; font-weight: 600;"
        )
        box.addWidget(k_lbl)
        box.addWidget(v_lbl)
        facts_grid.addLayout(box, row_idx, col_idx)
        return v_lbl

    parts.preview_fact_source = _make_fact(0, 0, "名單來源")
    parts.preview_fact_added = _make_fact(0, 1, "加入時間")
    parts.preview_fact_review = _make_fact(1, 0, "查看狀態")
    parts.preview_fact_result_id = _make_fact(1, 1, "保存來源鍵")
    parts.preview_fact_notes = _make_fact(2, 0, "研究備註")
    parts.preview_fact_saved_price = _make_fact(2, 1, "保存快照價")
    parts.preview_fact_review.setText("尚未選取")
    parts.preview_fact_source.setText("尚未選取")
    parts.preview_fact_saved_price.setText("尚未載入（非 0）")
    layout.addWidget(facts_frame)

    parts.preview_excerpt_label = QLabel(
        "選取任一候選股票後，下方按鈕可直接開啟完整個股研究報告。"
    )
    parts.preview_excerpt_label.setObjectName("watchlistPreviewExcerpt")
    parts.preview_excerpt_label.setWordWrap(True)
    parts.preview_excerpt_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px;"
    )
    layout.addWidget(parts.preview_excerpt_label)
    layout.addStretch(1)

    parts.preview_open_research_btn = QPushButton("開啟個股研究 →")
    parts.preview_open_research_btn.setObjectName("watchlistPreviewOpenResearchButton")
    parts.preview_open_research_btn.setProperty("variant", "primary")
    parts.preview_open_research_btn.setAccessibleName("從快速預覽開啟個股研究")
    parts.preview_open_research_btn.setMinimumHeight(38)
    parts.preview_open_research_btn.setEnabled(False)
    parts.preview_open_research_btn.clicked.connect(open_stock_analysis)
    layout.addWidget(parts.preview_open_research_btn)
    return card, parts
