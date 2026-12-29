"""產業題材觀察排行卡、成員卡與九項指標卡渲染控制器（無 View 類別反向匯入）。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app_module.theme_daily_service import ThemeDailyRow
from app_module.theme_research_presentation import build_theme_research_presentation
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.industry_theme import formatters as _theme_fmt


def leader_value_and_coverage(ranking_type: str, row: ThemeDailyRow) -> tuple[str, int, int]:
    coverage = row.coverage
    if ranking_type == "return":
        return (_theme_fmt.display_decimal(row.mean_return_pct, suffix=" %"), coverage.returns, coverage.members)
    if ranking_type == "turnover":
        value = row.turnover_twd
        if value is not None and value.is_finite() and abs(value) >= Decimal("100000000"):
            display = f"{value / Decimal('100000000'):,.2f} 億元 TWD"
        elif value is not None and value.is_finite() and abs(value) >= Decimal("10000"):
            display = f"{value / Decimal('10000'):,.2f} 萬元 TWD"
        else:
            display = _theme_fmt.display_decimal(value, suffix=" TWD")
        return (display, coverage.turnover, coverage.members)
    if ranking_type == "institutional":
        value = _theme_fmt.display_optional_int(row.institutional_net_shares)
        if value != "未提供":
            value += " 股"
        return value, coverage.institutional_shares, coverage.members
    if ranking_type == "volume":
        return (_theme_fmt.display_decimal(row.volume_multiple_5d, suffix=" 倍"), coverage.volume_history, coverage.members)
    return "資料不足", 0, coverage.members


def leader_original_value(ranking_type: str, row: ThemeDailyRow) -> str:
    if ranking_type == "return":
        return _theme_fmt.decimal_tooltip(row.mean_return_pct, suffix=" %")
    if ranking_type == "turnover":
        return _theme_fmt.decimal_tooltip(row.turnover_twd, suffix=" TWD")
    if ranking_type == "institutional":
        value = _theme_fmt.integer_tooltip(row.institutional_net_shares)
        return value if value == "未提供" else value + " 股"
    if ranking_type == "volume":
        return _theme_fmt.decimal_tooltip(row.volume_multiple_5d, suffix=" 倍")
    return "資料不足"


def clear_ranking_cards(view: Any) -> None:
    view._ranking_card_buttons.clear()
    view._ranking_card_columns = 0
    _theme_fmt.clear_widget_layout(view.ranking_cards_layout)


def arrange_ranking_cards(view: Any, *, force: bool = False) -> None:
    avail_w = max(view.ranking_group.width(), view.width() - 48)
    columns = 2 if avail_w >= 640 else 1
    if not force and columns == view._ranking_card_columns:
        return
    cards = view.ranking_cards_widget.findChildren(
        QFrame,
        "industryThemeRankingCard",
        options=Qt.FindChildOption.FindDirectChildrenOnly,
    )
    for card in cards:
        view.ranking_cards_layout.removeWidget(card)
    while view.ranking_cards_layout.count():
        item = view.ranking_cards_layout.takeAt(0)
        del item
    for col in range(2):
        view.ranking_cards_layout.setColumnStretch(col, 1 if col < columns else 0)
    for index, card in enumerate(cards):
        view.ranking_cards_layout.addWidget(card, index // columns, index % columns)
    view._ranking_card_columns = columns


def add_ranking_card(
    view: Any,
    *,
    position: str,
    chain_name: str,
    theme_name: str,
    value: str,
    coverage: str,
    raw_value: str,
    ranking_type: str,
    row_index: int,
    raw_numeric: object = None,
    max_abs_numeric: Decimal = Decimal(0),
) -> None:
    color = MIDNIGHT_ANALYST.accent
    if ranking_type == "return":
        metric_value = view._rows_by_theme[(chain_name, theme_name)].mean_return_pct
        if metric_value is not None:
            color = (
                MIDNIGHT_ANALYST.market_up if metric_value > 0 else
                MIDNIGHT_ANALYST.market_down if metric_value < 0 else
                MIDNIGHT_ANALYST.market_flat
            )
    elif ranking_type == "institutional":
        metric_value = view._rows_by_theme[(chain_name, theme_name)].institutional_net_shares
        if metric_value is not None:
            color = (
                MIDNIGHT_ANALYST.market_up if metric_value > 0 else
                MIDNIGHT_ANALYST.market_down if metric_value < 0 else
                MIDNIGHT_ANALYST.market_flat
            )
    card = QFrame(view.ranking_cards_widget)
    card.setObjectName("industryThemeRankingCard")
    card.setFrameShape(QFrame.Shape.StyledPanel)
    card_layout = QVBoxLayout(card)
    card_layout.setContentsMargins(12, 9, 12, 9)
    card_layout.setSpacing(6)

    head_row = QHBoxLayout()
    head_row.setContentsMargins(0, 0, 0, 0)
    head_row.setSpacing(8)
    pos_color = (
        MIDNIGHT_ANALYST.market_up
        if position.startswith("高")
        else (
            MIDNIGHT_ANALYST.market_down
            if position.startswith("低")
            else (MIDNIGHT_ANALYST.warning if position == "兩端重疊" else color)
        )
    )
    pos_pill = QLabel(position, card)
    pos_pill.setStyleSheet(
        f"background: {MIDNIGHT_ANALYST.surface_1}; color: {pos_color}; "
        f"border: 1px solid {pos_color}; border-radius: 4px; "
        "padding: 1px 6px; font-size: 11px; font-weight: 800;"
    )
    pos_pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    title = QLabel(f"{chain_name}／{theme_name}", card)
    title.setAccessibleName(f"排行{position}題材")
    title.setWordWrap(True)
    title.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 700; border: none;"
    )
    open_button = QPushButton("查看題材")
    open_button.setObjectName("industryThemeRankingCardOpen")
    open_button.setProperty("variant", "secondary")
    open_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    open_button.setAccessibleName(f"查看排行{position}題材 {chain_name}／{theme_name}")
    open_button.setToolTip("點擊切換上方「步驟 2」檢視此題材的指標與成員")
    open_button.setProperty("themeSnapshotIdentity", view._snapshot.identity_sha256)
    open_button.setProperty("rankedChainName", chain_name)
    open_button.setProperty("rankedThemeName", theme_name)
    open_button.clicked.connect(
        lambda _checked=False, identity=view._snapshot.identity_sha256,
        chain=chain_name, theme=theme_name: view._select_ranked_theme(
            identity, chain, theme
        )
    )
    head_row.addWidget(pos_pill, 0)
    head_row.addWidget(title, 1)
    head_row.addWidget(open_button, 0)
    card_layout.addLayout(head_row)

    metrics_row = QHBoxLayout()
    metrics_row.setContentsMargins(0, 0, 0, 0)
    metrics_row.setSpacing(10)
    value_label = QLabel(value, card)
    value_label.setAccessibleName(f"排行{position}觀察值")
    value_label.setTextFormat(Qt.TextFormat.PlainText)
    value_label.setStyleSheet(
        f"color: {color}; font-size: 19px; font-weight: 800; border: none;"
    )
    coverage_label = QLabel(f"成員覆蓋：{coverage}", card)
    coverage_label.setAccessibleName(f"排行{position}成員覆蓋")
    coverage_label.setWordWrap(True)
    coverage_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
    )
    metrics_row.addWidget(value_label, 1)
    metrics_row.addWidget(coverage_label, 0, Qt.AlignmentFlag.AlignVCenter)
    card_layout.addLayout(metrics_row)

    if max_abs_numeric > 0 and raw_numeric is not None:
        try:
            num_d = Decimal(str(raw_numeric))
            if num_d.is_finite():
                ratio_pct = max(4, min(100, round(float(abs(num_d) / max_abs_numeric) * 100)))
                if ranking_type in {"return", "institutional"}:
                    signed = ratio_pct if num_d > 0 else (-ratio_pct if num_d < 0 else 0)
                    card_layout.addWidget(
                        _theme_fmt.create_bidirectional_bar(signed, color, height=7, parent=card)
                    )
                else:
                    card_layout.addWidget(
                        _theme_fmt.create_proportional_bar(ratio_pct, 100, color, height=6, parent=card)
                    )
        except Exception:
            pass

    card.setToolTip(f"{chain_name}／{theme_name}\n原值：{raw_value}\n覆蓋：{coverage}")
    card.setStyleSheet(
        f"QFrame#industryThemeRankingCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
    )
    view.ranking_cards_layout.addWidget(card)
    view._ranking_card_buttons.append(open_button)
    open_button.setProperty("rankingRowIndex", row_index)


def render_leaderboard(
    view: Any,
    *,
    obs_value_role: int,
    obs_directional_role: int,
    build_presentation_fn: Any = build_theme_research_presentation,
) -> None:
    presentation = view._presentation
    if presentation is None or view._snapshot is None:
        view.ranking_table.setRowCount(0)
        clear_ranking_cards(view)
        view.ranking_empty_label.setText("尚未載入題材觀察排行。")
        view.ranking_empty_label.show()
        return
    direction = view.sorting_direction_combo.currentData()
    if direction is True or direction == "both":
        ascending_presentation = view._ascending_presentation
        if ascending_presentation is None:
            try:
                ascending_presentation = build_presentation_fn(view._snapshot, ascending=True)
            except Exception as exc:
                view.ranking_table.setRowCount(0)
                clear_ranking_cards(view)
                view.ranking_empty_label.setText("低值觀察排序無法產生；沒有沿用舊排行。")
                view.ranking_empty_label.show()
                first_line = str(exc).splitlines()[0] if str(exc).splitlines() else ""
                view.status_label.setText(f"低值觀察排序失敗；沒有沿用舊排行：{first_line}")
                return
            view._ascending_presentation = ascending_presentation
        if direction is True:
            presentation = ascending_presentation
    ranking_type = view.ranking_type_combo.currentData()
    row_sets = {
        "return": presentation.return_leaders,
        "turnover": presentation.turnover_leaders,
        "institutional": presentation.institutional_leaders,
        "volume": presentation.volume_leaders,
    }
    leaders = row_sets.get(ranking_type, ())
    positions = [str(rank) for rank in range(1, len(leaders) + 1)]
    if direction == "both" and view._ascending_presentation is not None:
        low_sets = {
            "return": view._ascending_presentation.return_leaders,
            "turnover": view._ascending_presentation.turnover_leaders,
            "institutional": view._ascending_presentation.institutional_leaders,
            "volume": view._ascending_presentation.volume_leaders,
        }
        high = leaders[:2]
        low = low_sets.get(ranking_type, ())[:2]
        high_keys = {(row.chain_name, row.theme_name) for row in high}
        low_keys = {(row.chain_name, row.theme_name) for row in low}
        leaders = high + tuple(row for row in low if (row.chain_name, row.theme_name) not in high_keys)
        positions = ["兩端重疊" if (row.chain_name, row.theme_name) in low_keys else f"高 {rank}" for rank, row in enumerate(high, 1)]
        positions += [f"低 {rank}" for rank, row in enumerate(low, 1) if (row.chain_name, row.theme_name) not in high_keys]
        if len(leaders) == 1:
            positions = ["單一觀察"]
    view.ranking_table.setRowCount(len(leaders))
    clear_ranking_cards(view)
    if not leaders:
        view.ranking_empty_label.setText("此欄資料不足：沒有對應值與成員覆蓋完整的題材可列入排行。")
        view.ranking_empty_label.show()
    else:
        view.ranking_empty_label.hide()
    field_map = {
        "return": "mean_return_pct",
        "turnover": "turnover_twd",
        "institutional": "institutional_net_shares",
        "volume": "volume_multiple_5d",
    }
    active_field = field_map.get(str(ranking_type))
    max_abs_val = Decimal(0)
    if active_field:
        for row in leaders:
            raw = getattr(row, active_field, None)
            if raw is not None:
                try:
                    d_val = abs(Decimal(str(raw)))
                    if d_val.is_finite() and d_val > max_abs_val:
                        max_abs_val = d_val
                except Exception:
                    pass
    for rank, row in enumerate(leaders, start=1):
        value, available, members = leader_value_and_coverage(str(ranking_type), row)
        cov_txt = _theme_fmt.coverage_label(available, members)
        values = (positions[rank - 1], row.chain_name, row.theme_name, value, cov_txt)
        for column, text in enumerate(values):
            item = QTableWidgetItem(text)
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            if column == 3:
                item.setToolTip(leader_original_value(str(ranking_type), row))
                raw = getattr(row, active_field, None) if active_field else None
                item.setData(obs_value_role, str(raw) if raw is not None else None)
                item.setData(obs_directional_role, str(ranking_type) in {"return", "institutional"})
            view.ranking_table.setItem(rank - 1, column, item)
        raw_num = getattr(row, active_field, None) if active_field else None
        add_ranking_card(
            view,
            position=positions[rank - 1],
            chain_name=row.chain_name,
            theme_name=row.theme_name,
            value=value,
            coverage=cov_txt,
            raw_value=leader_original_value(str(ranking_type), row),
            ranking_type=str(ranking_type),
            row_index=rank - 1,
            raw_numeric=raw_num,
            max_abs_numeric=max_abs_val,
        )
    arrange_ranking_cards(view, force=True)
    view.ranking_table.resizeRowsToContents()


def clear_member_cards(view: Any) -> None:
    view._member_card_buttons.clear()
    view._member_card_frames.clear()
    view._member_card_columns = 0
    _theme_fmt.clear_widget_layout(view.member_cards_layout)


def arrange_member_cards(view: Any) -> None:
    if not view._member_card_frames:
        return
    width = view.member_cards_widget.width()
    columns = 1 if width < 600 else 2 if width < 980 else 3
    if columns == view._member_card_columns and view.member_cards_layout.count() == len(view._member_card_frames):
        return
    for card in view._member_card_frames:
        view.member_cards_layout.removeWidget(card)
    while view.member_cards_layout.count():
        item = view.member_cards_layout.takeAt(0)
        del item
    for index, card in enumerate(view._member_card_frames):
        view.member_cards_layout.addWidget(card, index // columns, index % columns)
    for column in range(3):
        view.member_cards_layout.setColumnStretch(column, int(column < columns))
    view._member_card_columns = columns


def render_member_cards(view: Any, stock_ids: tuple[str, ...]) -> None:
    clear_member_cards(view)
    snapshot = view._snapshot
    for page_row, stock_code in enumerate(stock_ids):
        code_item = view.member_table.item(page_row, 0)
        name_item = view.member_table.item(page_row, 1)
        tier_item = view.member_table.item(page_row, 2)
        basis_item = view.member_table.item(page_row, 3)
        if code_item is None or name_item is None or tier_item is None or basis_item is None:
            continue
        card = QFrame(view.member_cards_widget)
        card.setObjectName("industryThemeMemberCard")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card.setAccessibleName(f"題材成員 {stock_code} {name_item.text()}")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        card_layout = QHBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 8, 8)
        card_layout.setSpacing(8)
        information = QVBoxLayout()
        information.setContentsMargins(0, 0, 0, 0)
        information.setSpacing(4)
        head_row = QHBoxLayout()
        head_row.setContentsMargins(0, 0, 0, 0)
        head_row.setSpacing(6)
        code_lbl = QLabel(stock_code, card)
        code_lbl.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent}; font-size: 14px; font-weight: 800; border: none;"
        )
        title = QLabel(name_item.text(), card)
        title.setAccessibleName(f"成員股票 {stock_code} 名稱")
        title.setWordWrap(True)
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 700; border: none;"
        )
        head_row.addWidget(code_lbl, 0)
        head_row.addWidget(title, 1)
        tier_text = tier_item.text().strip()
        tier_color = _theme_fmt.tier_accent_color(tier_text)
        card.setProperty("tierAccentColor", tier_color)
        if tier_text and tier_text != "未提供":
            tier_pill = QLabel(tier_text, card)
            tier_pill.setStyleSheet(
                f"background: {MIDNIGHT_ANALYST.surface_3}; color: {tier_color}; "
                f"border: 1px solid {tier_color}; border-radius: 4px; "
                "padding: 1px 6px; font-size: 10.5px; font-weight: 700;"
            )
            head_row.addWidget(tier_pill, 0)
        basis_raw = basis_item.text().strip()
        basis_short = (
            basis_raw.split("；", 1)[0]
            if "；" in basis_raw and len(basis_raw) > 36
            else basis_raw
        )
        detail = QLabel(f"鏈別：{tier_text} ｜ 來源：{basis_short}", card)
        detail.setAccessibleName(f"成員股票 {stock_code} 分類依據")
        detail.setWordWrap(True)
        detail.setTextFormat(Qt.TextFormat.PlainText)
        detail.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 10.5px; border: none;")
        detail.setToolTip(f"鏈別位置：{tier_text}\n完整分類依據：{basis_item.toolTip()}")
        card.setToolTip(f"{stock_code} {name_item.text()}\n鏈別位置：{tier_text}\n分類依據：{basis_item.toolTip()}")
        information.addLayout(head_row)
        information.addWidget(detail)
        card_layout.addLayout(information, 1)
        select_button = QPushButton("選取")
        select_button.setObjectName("industryThemeSelectMemberCard")
        select_button.setAccessibleName(f"選取題材成員 {stock_code} {name_item.text()}")
        select_button.setCheckable(True)
        identity = snapshot.identity_sha256 if snapshot is not None else ""
        select_button.setProperty("themeSnapshotIdentity", identity)
        select_button.setProperty("memberStockCode", stock_code)
        select_button.clicked.connect(
            lambda _checked=False, code=stock_code, expected_identity=identity:
            view._select_member_card(code, expected_identity)
        )
        card_layout.addWidget(select_button)
        card.setStyleSheet(
            f"QFrame#industryThemeMemberCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; }}"
        )
        view._member_card_frames.append(card)
        view._member_card_buttons[stock_code] = select_button
    arrange_member_cards(view)
    view._refresh_member_action()


def clear_metric_cards(view: Any) -> None:
    view.metrics_card_labels.clear()
    view.metrics_cards_group.setVisible(False)
    view.theme_detail_splitter.setMinimumHeight(0)
    view._metric_card_columns = 0
    for layout in view.metrics_card_rows:
        _theme_fmt.clear_widget_layout(layout)
    view._metric_card_widgets.clear()


def toggle_metrics_table(view: Any, expanded: bool) -> None:
    view.metrics_table.setVisible(expanded)
    view.metrics_detail_toggle.setText("收合九項指標原表" if expanded else "檢視九項指標原表（展開）")
    rows = (len(view._metric_card_widgets) + view._metric_card_columns - 1) // max(view._metric_card_columns, 1)
    cards_height = rows * 108 + max(0, rows - 1) * 6 + 36
    table_height = view.metrics_table.minimumHeight() if expanded else 0
    view.theme_detail_splitter.setMinimumHeight(cards_height + table_height + 60 if view._metric_card_widgets else 0)


def arrange_metric_cards(view: Any) -> None:
    columns = 3 if view.metrics_group.width() >= 640 else 2
    if columns == view._metric_card_columns:
        return
    for card in view._metric_card_widgets:
        for layout in view.metrics_card_rows:
            layout.removeWidget(card)
    for layout in view.metrics_card_rows:
        while layout.count():
            item = layout.takeAt(0)
            del item
    for index, card in enumerate(view._metric_card_widgets):
        view.metrics_card_rows[index // columns].addWidget(card, 1)
    view._metric_card_columns = columns
    rows = (len(view._metric_card_widgets) + columns - 1) // columns
    cards_height = rows * 108 + max(0, rows - 1) * 6 + 36
    view.metrics_cards_group.setMinimumHeight(cards_height)
    table_height = 0 if view.metrics_table.isHidden() else view.metrics_table.minimumHeight()
    view.theme_detail_splitter.setMinimumHeight(cards_height + table_height + 60)
    view.metrics_cards_group.updateGeometry()


def render_metric_cards(view: Any, metrics: tuple[tuple[str, str, str, str], ...]) -> None:
    clear_metric_cards(view)
    for label, displayed_value, coverage, tooltip in metrics:
        is_missing = displayed_value == "未提供"
        card = QWidget(view.metrics_cards_group)
        card.setObjectName("industryThemeMetricCard")
        card.setMinimumHeight(68 if is_missing else 108)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 6 if is_missing else 8, 10, 6 if is_missing else 8)
        card_layout.setSpacing(3)

        title = QLabel(label, card)
        title.setAccessibleName(f"{label}指標名稱")
        title.setWordWrap(True)
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_muted if is_missing else MIDNIGHT_ANALYST.text_secondary}; "
            "font-size: 11px; font-weight: 600;"
        )

        value_color = MIDNIGHT_ANALYST.text_muted if is_missing else MIDNIGHT_ANALYST.text_primary
        if not is_missing:
            if any(k in label for k in ("漲跌幅", "法人流向淨")):
                cleaned = displayed_value.replace(",", "").replace("%", "").replace(" ", "")
                try:
                    num = Decimal(cleaned)
                    if num > 0:
                        value_color = MIDNIGHT_ANALYST.market_up
                    elif num < 0:
                        value_color = MIDNIGHT_ANALYST.market_down
                    else:
                        value_color = MIDNIGHT_ANALYST.market_flat
                except Exception:
                    pass
            elif "比例" in label:
                value_color = MIDNIGHT_ANALYST.accent

        value = QLabel(displayed_value, card)
        value.setAccessibleName(f"{label}觀察值")
        value.setWordWrap(True)
        value.setTextFormat(Qt.TextFormat.PlainText)
        if is_missing:
            value.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 12px; font-weight: 500;")
        else:
            value_size = "15px" if "成交金額" in label else "17px"
            value.setStyleSheet(f"color: {value_color}; font-size: {value_size}; font-weight: 800;")

        unit_hint_label: QLabel | None = None
        if not is_missing and "價格成交金額" in label:
            try:
                raw_num = Decimal(displayed_value.replace(",", ""))
                if raw_num.is_finite() and abs(raw_num) >= Decimal("100000000"):
                    unit_hint_label = QLabel(f"≈ {raw_num / Decimal('100000000'):,.2f} 億元", card)
                elif raw_num.is_finite() and abs(raw_num) >= Decimal("10000"):
                    unit_hint_label = QLabel(f"≈ {raw_num / Decimal('10000'):,.2f} 萬元", card)
            except Exception:
                unit_hint_label = None

        cov_color = MIDNIGHT_ANALYST.text_muted
        if not is_missing and "/" in coverage:
            parts = [p.replace("位成員", "").strip() for p in coverage.split("/", 1)]
            if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                cov_color = (
                    MIDNIGHT_ANALYST.success
                    if int(parts[0]) >= int(parts[1]) and int(parts[1]) > 0
                    else MIDNIGHT_ANALYST.warning
                )

        denominator = QLabel(f"覆蓋：{coverage}", card)
        denominator.setAccessibleName(f"{label}覆蓋數")
        denominator.setWordWrap(True)
        denominator.setTextFormat(Qt.TextFormat.PlainText)
        denominator.setStyleSheet(f"color: {cov_color}; font-size: 10.5px; font-weight: 600;")

        inline_bar: QWidget | None = None
        if not is_missing:
            if "／" in displayed_value and any(k in label for k in ("上漲／下跌／平盤", "買超／賣超／持平")):
                counts_raw = [p.strip() for p in displayed_value.split("／")]
                if len(counts_raw) == 3 and all(p.isdigit() for p in counts_raw):
                    inline_bar = _theme_fmt.create_stacked_bar(
                        (
                            (int(counts_raw[0]), MIDNIGHT_ANALYST.market_up),
                            (int(counts_raw[1]), MIDNIGHT_ANALYST.market_down),
                            (int(counts_raw[2]), MIDNIGHT_ANALYST.market_flat),
                        ),
                        height=6,
                        parent=card,
                    )
            elif "比例" in label and displayed_value.endswith("%"):
                try:
                    pct_num = max(0, min(100, round(float(displayed_value.rstrip("%").strip()))))
                    inline_bar = _theme_fmt.create_proportional_bar(
                        pct_num, 100, MIDNIGHT_ANALYST.accent, height=6, parent=card
                    )
                except ValueError:
                    inline_bar = None

        widgets_to_add: list[QWidget] = [title, value]
        if unit_hint_label is not None:
            unit_hint_label.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.accent}; font-size: 12px; font-weight: 700;"
            )
            unit_hint_label.setToolTip(tooltip)
            widgets_to_add.append(unit_hint_label)
        if inline_bar is not None:
            widgets_to_add.append(inline_bar)
        widgets_to_add.append(denominator)
        for widget in widgets_to_add:
            widget.setToolTip(tooltip)
            card_layout.addWidget(widget)
        card.setToolTip(tooltip)
        if is_missing:
            card.setStyleSheet(
                "QWidget#industryThemeMetricCard { "
                f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 5px; }}"
            )
        else:
            card.setStyleSheet(
                "QWidget#industryThemeMetricCard { "
                f"background-color: {MIDNIGHT_ANALYST.surface_2}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 5px; }}"
            )
        view._metric_card_widgets.append(card)
        view.metrics_card_labels.append((title, value, denominator))
    arrange_metric_cards(view)
    view.metrics_cards_group.setVisible(bool(metrics))
