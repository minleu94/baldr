"""產業鏈目錄、完整覆蓋漲跌格與成交金額樹狀圖渲染控制器（無 View 類別反向匯入）。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from PySide6.QtCore import Qt, QRect, QSignalBlocker
from PySide6.QtWidgets import QGroupBox, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from app_module.theme_daily_service import ThemeDailyRow
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.industry_theme import formatters as _theme_fmt


def chain_directory_shortcut_text(view: Any, row: ThemeDailyRow | None) -> str:
    if row is None:
        return "平均日漲跌幅：未提供｜題材報表列未提供"
    coverage = row.coverage
    value = row.mean_return_pct
    if (
        coverage.members > 0
        and coverage.returns == coverage.members
        and type(value) is Decimal
        and value.is_finite()
    ):
        displayed = _theme_fmt.display_decimal(value, suffix=" %")
    else:
        displayed = "漲跌未提供"
    return (
        f"平均日漲跌幅：{displayed}｜"
        f"{_theme_fmt.coverage_label(coverage.returns, coverage.members)}"
    )


def chain_directory_shortcut_tooltip(row: ThemeDailyRow) -> str:
    coverage = row.coverage
    value = row.mean_return_pct
    if (
        coverage.members > 0
        and coverage.returns == coverage.members
        and type(value) is Decimal
        and value.is_finite()
    ):
        return _theme_fmt.decimal_tooltip(value, suffix=" %")
    return (
        "漲跌未提供；沒有用其他來源或日期補值。\n"
        f"原始覆蓋：{_theme_fmt.coverage_label(coverage.returns, coverage.members)}"
    )


def render_chain_directory(view: Any) -> None:
    presentation = view._presentation
    snapshot = view._snapshot
    if presentation is None or snapshot is None or view._closed:
        view._clear_chain_directory()
        return

    view._clear_chain_directory()
    view._chain_directory_identity = snapshot.identity_sha256
    for chain_index, directory in enumerate(presentation.chains):
        themes = tuple(sorted(set(directory.themes)))
        card = QGroupBox(directory.chain_name, view.chain_directory_cards_widget)
        card.setObjectName("industryThemeChainDirectoryCard")
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        card_layout = QVBoxLayout(card)
        metadata = QLabel(
            f"{len(themes)} 個題材　｜　{len(set(directory.stock_ids))} 檔不重複成員"
        )
        metadata.setAccessibleName(f"{directory.chain_name}題材與成員數")
        metadata.setWordWrap(True)
        card_layout.addWidget(metadata)

        for theme_name in themes[:3]:
            key = (directory.chain_name, theme_name)
            row = view._rows_by_theme.get(key)
            button = QPushButton(theme_name)
            button.setObjectName("industryThemeChainDirectoryShortcut")
            button.setAccessibleName(f"{directory.chain_name}／{theme_name}題材捷徑")
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            if row is not None:
                button.setToolTip(chain_directory_shortcut_tooltip(row))
            value_label = QLabel(chain_directory_shortcut_text(view, row))
            value_label.setAccessibleName(f"{directory.chain_name}／{theme_name}漲跌觀察與覆蓋")
            value_label.setWordWrap(True)
            value_label.setTextFormat(Qt.TextFormat.PlainText)
            if row is not None:
                value_label.setToolTip(chain_directory_shortcut_tooltip(row))
            button.setProperty("themeSnapshotIdentity", snapshot.identity_sha256)
            button.setProperty("themeChainName", directory.chain_name)
            button.setProperty("themeName", theme_name)
            button.clicked.connect(view._on_chain_directory_shortcut_clicked)
            card_layout.addWidget(button)
            card_layout.addWidget(value_label)
            view._chain_directory_buttons.append(button)

        row_index, column_index = divmod(chain_index, 2)
        view.chain_directory_cards_layout.addWidget(card, row_index, column_index)
        view._chain_directory_cards.append(card)

    update_chain_directory_controls(view)


def toggle_chain_directory(view: Any, expanded: bool) -> None:
    if view._closed or view._busy or view._snapshot is None:
        expanded = False
        blocker = QSignalBlocker(view.chain_directory_button)
        view.chain_directory_button.setChecked(False)
        del blocker
    view.chain_directory_group.setVisible(expanded)
    view.chain_directory_button.setText(
        "瀏覽產業鏈目錄（收合）" if expanded else "瀏覽產業鏈目錄（展開）"
    )


def update_chain_directory_controls(view: Any) -> None:
    available = view._snapshot is not None and not view._closed and not view._busy
    view.chain_directory_button.setEnabled(available)
    for button in view._chain_directory_buttons:
        button.setEnabled(available)
    view.chain_directory_group.setEnabled(available)


def open_chain_directory_theme(
    view: Any, identity: str, chain_name: str, theme_name: str
) -> None:
    snapshot = view._snapshot
    presentation = view._presentation
    if (
        view._closed
        or view._busy
        or snapshot is None
        or presentation is None
        or identity != snapshot.identity_sha256
        or view._chain_directory_identity != snapshot.identity_sha256
    ):
        return
    directory = next(
        (item for item in presentation.chains if item.chain_name == chain_name),
        None,
    )
    if (
        directory is None
        or theme_name not in directory.themes
        or (chain_name, theme_name) not in view._rows_by_theme
    ):
        return
    chain_index = view.chain_filter.findData(chain_name)
    if chain_index < 0:
        return
    view.chain_filter.setCurrentIndex(chain_index)
    theme_index = view.theme_filter.findText(theme_name)
    if theme_index < 0:
        return
    view.theme_filter.setCurrentIndex(theme_index)
    view.chain_directory_button.setChecked(False)
    view.scroll_area.ensureWidgetVisible(view.metrics_group, 0, 0)
    view.scroll_area.ensureWidgetVisible(view.members_group, 0, 0)


def clear_return_tiles(view: Any) -> None:
    view._return_tile_identity = None
    view._return_tile_buttons.clear()
    _theme_fmt.clear_widget_layout(view.return_tiles_grid)
    view.return_tiles_summary.setText("尚未載入題材漲跌格。")
    view.return_tiles_group.setVisible(False)
    blocker = QSignalBlocker(view.return_tiles_toggle)
    view.return_tiles_toggle.setChecked(False)
    del blocker
    view.return_tiles_toggle.setText("瀏覽完整覆蓋漲跌格（展開）")
    view.return_tiles_toggle.setEnabled(False)


def render_return_tiles(view: Any) -> None:
    presentation = view._presentation
    snapshot = view._snapshot
    clear_return_tiles(view)
    if presentation is None or snapshot is None or view._closed:
        return
    view._return_tile_identity = snapshot.identity_sha256
    eligible = len(presentation.return_tiles)
    view.return_tiles_summary.setText(
        f"資料日：{snapshot.report.data_date.isoformat()}　｜　"
        f"完整覆蓋：{eligible} / {presentation.return_tile_total} 個報表題材列"
    )
    if not presentation.return_tiles:
        view.return_tiles_summary.setText(
            view.return_tiles_summary.text()
            + "　｜　目前沒有完整覆蓋且具有限漲跌值的題材。"
        )
        return
    filter_keys = set(view._theme_options[1:])
    selectable_tiles = tuple(
        tile for tile in presentation.return_tiles
        if (tile.chain_name, tile.theme_name) in filter_keys
        and (tile.chain_name, tile.theme_name) in view._rows_by_theme
    )
    if len(selectable_tiles) != eligible:
        view.return_tiles_summary.setText(
            view.return_tiles_summary.text()
            + f"　｜　可由既有篩選定位：{len(selectable_tiles)} 格"
        )
    if not selectable_tiles:
        view.return_tiles_summary.setText(
            view.return_tiles_summary.text() + "　｜　沒有對應的既有題材篩選選項。"
        )
    chain_labels = _theme_fmt.duplicate_theme_chain_labels(selectable_tiles)
    for tile in selectable_tiles:
        chain_label = chain_labels.get((tile.chain_name, tile.theme_name))
        visible_name = f"{chain_label}｜{tile.theme_name}" if chain_label else tile.theme_name
        button = QPushButton(
            f"{visible_name}\n{_theme_fmt.display_decimal(tile.mean_return_pct, suffix=' %')}"
        )
        button.setObjectName("industryThemeReturnTile")
        button.setCheckable(True)
        button.setMinimumHeight(68)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setAccessibleName(
            f"{tile.chain_name}／{tile.theme_name}，"
            f"平均日漲跌 {tile.mean_return_pct} 百分比，"
            f"完整覆蓋 {tile.returns_coverage} / {tile.members} 位成員"
        )
        button.setToolTip(
            f"{tile.chain_name}／{tile.theme_name}\n"
            f"原值：{tile.mean_return_pct} %\n"
            f"覆蓋：{tile.returns_coverage} / {tile.members} 位成員\n"
            f"資料日：{tile.data_date}\n"
            f"映射版本／可得：{tile.mapping_snapshot_date}／{tile.mapping_available_date}\n"
            f"讀取時間：{tile.known_at}\n"
            f"來源：{'、'.join(tile.source_ids) if tile.source_ids else '未提供'}\n"
            f"版本 SHA-256：{tile.snapshot_identity}"
        )
        button.setProperty("themeSnapshotIdentity", tile.snapshot_identity)
        button.setProperty("themeChainName", tile.chain_name)
        button.setProperty("themeName", tile.theme_name)
        if tile.mean_return_pct > 0:
            color = "#6F252B"  # chart-palette: treemap tile up
        elif tile.mean_return_pct < 0:
            color = "#25634A"  # chart-palette: treemap tile down
        else:
            color = MIDNIGHT_ANALYST.surface_3
        button.setStyleSheet(
            f"QPushButton {{ background-color: {color}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; padding: 6px; "
            f"font-weight: 600; }} QPushButton:focus {{ border: 2px solid {MIDNIGHT_ANALYST.warning}; }} "
            f"QPushButton:checked {{ border: 3px solid {MIDNIGHT_ANALYST.warning}; }}"
        )
        button.clicked.connect(view._on_return_tile_clicked)
        view._return_tile_buttons[(tile.chain_name, tile.theme_name)] = button
    arrange_return_tile_buttons(view)
    sync_return_tile_selection(view)
    update_return_tile_controls(view)


def arrange_return_tile_buttons(view: Any) -> None:
    for button in view._return_tile_buttons.values():
        view.return_tiles_grid.removeWidget(button)
    while view.return_tiles_grid.count():
        item = view.return_tiles_grid.takeAt(0)
        del item
    columns = 2 if view.width() < 760 else 4
    for index, button in enumerate(view._return_tile_buttons.values()):
        row_index, column_index = divmod(index, columns)
        view.return_tiles_grid.addWidget(button, row_index, column_index)
    for column in range(columns):
        view.return_tiles_grid.setColumnStretch(column, 1)


def sync_return_tile_selection(view: Any) -> None:
    chain_name = view.chain_filter.currentData()
    theme_index = view.theme_filter.currentIndex()
    selected_key = (
        view._theme_options[theme_index]
        if 0 < theme_index < len(view._theme_options) else None
    )
    if type(chain_name) is str and selected_key is not None:
        selected_key = (chain_name, selected_key[1])
    for key, button in view._return_tile_buttons.items():
        button.setChecked(key == selected_key)
    sync_turnover_treemap_selection(view)


def toggle_return_tiles(view: Any, expanded: bool) -> None:
    if view._closed or view._busy or view._snapshot is None:
        expanded = False
        blocker = QSignalBlocker(view.return_tiles_toggle)
        view.return_tiles_toggle.setChecked(False)
        del blocker
    view.return_tiles_group.setVisible(expanded)
    view.return_tiles_toggle.setText(
        "瀏覽完整覆蓋漲跌格（收合）" if expanded else "瀏覽完整覆蓋漲跌格（展開）"
    )


def update_return_tile_controls(view: Any) -> None:
    available = view._snapshot is not None and not view._closed and not view._busy
    view.return_tiles_toggle.setEnabled(available and bool(view._return_tile_buttons))
    view.return_tiles_group.setEnabled(available)
    for button in view._return_tile_buttons.values():
        button.setEnabled(available)
    if view._busy and view._snapshot is None:
        view.return_tiles_summary.setText("版本讀取中；題材漲跌格暫不顯示。")


def clear_turnover_treemap(view: Any) -> None:
    view._turnover_treemap_identity = None
    view._turnover_treemap_buttons.clear()
    view._turnover_zero_buttons.clear()
    view._turnover_tiles_by_key.clear()
    for button in view.turnover_treemap_canvas.findChildren(QPushButton):
        button.setEnabled(False)
        button.hide()
        button.deleteLater()
    _theme_fmt.clear_widget_layout(view.turnover_zero_buttons_layout)
    view.turnover_treemap_summary.setText("尚未載入成交金額面積圖。")
    view.turnover_zero_summary.setText("零成交金額：無。")
    view.turnover_treemap_group.setVisible(False)
    blocker = QSignalBlocker(view.turnover_treemap_toggle)
    view.turnover_treemap_toggle.setChecked(False)
    del blocker
    view.turnover_treemap_toggle.setText("瀏覽完整覆蓋成交金額面積圖（展開）")
    view.turnover_treemap_toggle.setEnabled(False)


def render_turnover_treemap(view: Any) -> None:
    presentation = view._presentation
    snapshot = view._snapshot
    clear_turnover_treemap(view)
    if presentation is None or snapshot is None or view._closed:
        return
    view._turnover_treemap_identity = snapshot.identity_sha256
    eligible = presentation.turnover_tiles
    view._turnover_tiles_by_key = {
        (tile.chain_name, tile.theme_name): tile for tile in eligible
    }
    positive = tuple(tile for tile in eligible if tile.turnover_twd > 0)
    zero = tuple(tile for tile in eligible if tile.turnover_twd == 0)
    filter_keys = set(view._theme_options[1:])
    all_selectable_positive = tuple(
        tile for tile in positive
        if (tile.chain_name, tile.theme_name) in filter_keys
        and (tile.chain_name, tile.theme_name) in view._rows_by_theme
    )
    selectable_positive = tuple(sorted(
        all_selectable_positive,
        key=lambda tile: (-tile.turnover_twd, tile.chain_name, tile.theme_name),
    )[:view._MAX_TURNOVER_AREA_TILES])
    chain_labels = _theme_fmt.duplicate_theme_chain_labels(selectable_positive)
    selectable_zero = tuple(
        tile for tile in zero
        if (tile.chain_name, tile.theme_name) in filter_keys
        and (tile.chain_name, tile.theme_name) in view._rows_by_theme
    )
    view.turnover_treemap_summary.setText(
        f"資料日：{snapshot.report.data_date.isoformat()}　｜　"
        f"完整覆蓋有效值：{len(eligible)} / {presentation.turnover_tile_total} 個報表題材列　｜　"
        f"正值面積：{len(positive)} 格　｜　零值：{len(zero)} 筆"
    )
    if len(all_selectable_positive) > len(selectable_positive):
        view.turnover_treemap_summary.setText(
            view.turnover_treemap_summary.text()
            + f"　｜　面積圖顯示成交金額前 {len(selectable_positive)} / {len(all_selectable_positive)} 格"
        )
    if len(all_selectable_positive) != len(positive) or len(selectable_zero) != len(zero):
        view.turnover_treemap_summary.setText(
            view.turnover_treemap_summary.text()
            + f"　｜　可由既有篩選定位：{len(all_selectable_positive) + len(selectable_zero)} 筆"
        )
    excluded = presentation.turnover_tile_total - len(eligible)
    view.turnover_treemap_summary.setText(
        view.turnover_treemap_summary.text()
        + f"　｜　覆蓋不全、缺值或非有限值：{excluded} 筆未畫面積"
    )
    view.turnover_treemap_canvas.setMinimumHeight(420 if len(selectable_positive) > 10 else 220)
    for tile in selectable_positive:
        display = _theme_fmt.turnover_area_label(tile.turnover_twd)
        chain_label = chain_labels.get((tile.chain_name, tile.theme_name))
        visible_name = (
            f"{tile.theme_name}\n{chain_label} · {display}"
            if chain_label else f"{tile.theme_name}\n{display}"
        )
        button = QPushButton(visible_name, view.turnover_treemap_canvas)
        button.setObjectName("industryThemeTurnoverTreemapTile")
        button.setCheckable(True)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setAccessibleName(
            f"{tile.chain_name}／{tile.theme_name}，成交金額 {tile.turnover_twd} TWD，"
            f"完整覆蓋 {tile.turnover_coverage} / {tile.members} 位成員"
        )
        button.setToolTip(_theme_fmt.turnover_tile_tooltip(tile))
        button.setProperty("themeSnapshotIdentity", tile.snapshot_identity)
        button.setProperty("themeChainName", tile.chain_name)
        button.setProperty("themeName", tile.theme_name)
        button.setStyleSheet(
            f"QPushButton {{ background-color: {MIDNIGHT_ANALYST.table_selected}; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 3px; padding: 3px; font-weight: 600; }} "
            f"QPushButton:focus {{ border: 2px solid {MIDNIGHT_ANALYST.warning}; }} "
            f"QPushButton:checked {{ border: 3px solid {MIDNIGHT_ANALYST.warning}; }}"
        )
        button.clicked.connect(view._on_turnover_tile_clicked)
        view._turnover_treemap_buttons[(tile.chain_name, tile.theme_name)] = button
    for tile in selectable_zero:
        button = QPushButton(f"{tile.chain_name}／{tile.theme_name}　0 TWD")
        button.setObjectName("industryThemeTurnoverZeroTile")
        button.setCheckable(True)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setAccessibleName(
            f"{tile.chain_name}／{tile.theme_name}，成交金額為零，沒有面積，"
            f"完整覆蓋 {tile.turnover_coverage} / {tile.members} 位成員"
        )
        button.setToolTip(_theme_fmt.turnover_tile_tooltip(tile) + "\n零值以文字列出，不占面積。")
        button.setProperty("themeSnapshotIdentity", tile.snapshot_identity)
        button.setProperty("themeChainName", tile.chain_name)
        button.setProperty("themeName", tile.theme_name)
        button.clicked.connect(view._on_turnover_tile_clicked)
        view._turnover_zero_buttons[(tile.chain_name, tile.theme_name)] = button
        view.turnover_zero_buttons_layout.addWidget(button)
    if zero:
        view.turnover_zero_summary.setText(
            "零成交金額（不占面積）：" + "、".join(
                f"{tile.chain_name}／{tile.theme_name}（覆蓋 {tile.turnover_coverage} / {tile.members} 位）"
                for tile in zero
            )
        )
    elif not eligible:
        view.turnover_zero_summary.setText("零成交金額：無；沒有完整覆蓋有效成交值。")
    arrange_turnover_treemap_buttons(view)
    sync_turnover_treemap_selection(view)
    update_turnover_treemap_controls(view)


def arrange_turnover_treemap_buttons(view: Any) -> None:
    buttons = view._turnover_treemap_buttons
    canvas = view.turnover_treemap_canvas
    if not buttons or canvas.width() <= 0 or canvas.height() <= 0:
        return
    values = tuple(sorted(
        ((key, view._turnover_tiles_by_key[key].turnover_twd)
         for key in buttons if key in view._turnover_tiles_by_key),
        key=lambda item: (-item[1], item[0]),
    ))
    rects = _theme_fmt.slice_turnover_rects(values, QRect(0, 0, canvas.width(), canvas.height()))
    for key, button in buttons.items():
        if key in rects:
            button.setGeometry(rects[key])


def sync_turnover_treemap_selection(view: Any) -> None:
    chain_name = view.chain_filter.currentData()
    theme_index = view.theme_filter.currentIndex()
    selected_key = view._theme_options[theme_index] if 0 < theme_index < len(view._theme_options) else None
    if type(chain_name) is str and selected_key is not None:
        selected_key = (chain_name, selected_key[1])
    for key, button in (*view._turnover_treemap_buttons.items(), *view._turnover_zero_buttons.items()):
        button.setChecked(key == selected_key)


def toggle_turnover_treemap(view: Any, expanded: bool) -> None:
    if view._closed or view._busy or view._snapshot is None:
        expanded = False
        blocker = QSignalBlocker(view.turnover_treemap_toggle)
        view.turnover_treemap_toggle.setChecked(False)
        del blocker
    view.turnover_treemap_group.setVisible(expanded)
    view.turnover_treemap_toggle.setText(
        "瀏覽完整覆蓋成交金額面積圖（收合）" if expanded
        else "瀏覽完整覆蓋成交金額面積圖（展開）"
    )


def update_turnover_treemap_controls(view: Any) -> None:
    available = view._snapshot is not None and not view._closed and not view._busy
    has_items = bool(view._turnover_treemap_buttons or view._turnover_zero_buttons)
    view.turnover_treemap_toggle.setEnabled(available and has_items)
    view.turnover_treemap_group.setEnabled(available)
    for button in (*view._turnover_treemap_buttons.values(), *view._turnover_zero_buttons.values()):
        button.setEnabled(available)
