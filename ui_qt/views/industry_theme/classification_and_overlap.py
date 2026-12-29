"""產業題材共用成員鄰域與分類成員探索控制器（無 View 類別反向匯入）。"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from app_module.theme_classification_presentation import (
    ThemeClassificationMember,
    ThemeClassificationPresentation,
    build_theme_classification_presentation,
)
from app_module.theme_overlap_presentation import build_theme_overlap_presentation
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.industry_theme import formatters as _theme_fmt


def classification_value(value: str) -> str:
    return value.strip() if value.strip() else "未提供"


def clear_theme_overlap(view: Any, *, collapse: bool) -> None:
    """清除舊版本／題材的鄰域卡，避免延遲點擊定位過期身份。"""
    if collapse:
        blocker = QSignalBlocker(view.theme_overlap_toggle)
        view.theme_overlap_toggle.setChecked(False)
        del blocker
        view.theme_overlap_toggle.setText("查看共用成員鄰域（展開）")
    view.theme_overlap_group.setVisible(False)
    view.theme_overlap_summary.setText("展開後顯示同版本題材的共用成員。")
    view.theme_overlap_context.clear()
    view._theme_overlap_identity = None
    view._theme_overlap_key = None
    for button in view._theme_overlap_buttons:
        button.setEnabled(False)
        button.hide()
    _theme_fmt.clear_widget_layout(view.theme_overlap_cards_layout)
    view._theme_overlap_buttons.clear()


def toggle_theme_overlap(
    view: Any, expanded: bool, *, build_overlap_fn: Any = build_theme_overlap_presentation
) -> None:
    if (view._closed or view._busy or view._snapshot is None
            or view.theme_filter.currentIndex() <= 0):
        expanded = False
        blocker = QSignalBlocker(view.theme_overlap_toggle)
        view.theme_overlap_toggle.setChecked(False)
        del blocker
    if expanded:
        render_theme_overlap(view, build_overlap_fn=build_overlap_fn)
    else:
        clear_theme_overlap(view, collapse=False)
    view.theme_overlap_group.setVisible(expanded)
    view.theme_overlap_toggle.setText(
        "查看共用成員鄰域（收合）" if expanded
        else "查看共用成員鄰域（展開）"
    )


def render_theme_overlap(
    view: Any,
    selected_key: tuple[str, str] | None = None,
    *,
    build_overlap_fn: Any = build_theme_overlap_presentation,
) -> None:
    clear_theme_overlap(view, collapse=False)
    snapshot = view._snapshot
    index = view.theme_filter.currentIndex()
    if snapshot is None or index <= 0 or index >= len(view._theme_options):
        return
    key = selected_key or view._theme_options[index]
    if key is None or view._theme_options[index] != key:
        return
    try:
        presentation = build_overlap_fn(snapshot, key[0], key[1])
    except (TypeError, ValueError) as exc:
        view.theme_overlap_summary.setText(
            f"此版本無法呈現共用成員鄰域：{str(exc).splitlines()[0]}"
        )
        return
    view._theme_overlap_identity = presentation.snapshot_identity_sha256
    view._theme_overlap_key = key
    view.theme_overlap_summary.setText(
        f"{presentation.chain_name}／{presentation.theme_name}："
        f"共用成員數／所選題材成員數；僅列前 {len(presentation.neighbors)} 個鄰居。"
    )
    view.theme_overlap_context.setText(
        f"鄰居共 {presentation.total_neighbors} 個，省略 {presentation.omitted_neighbors} 個　｜　"
        f"資料日 {presentation.data_date}　｜　映射快照日 {presentation.mapping_snapshot_date}　｜　"
        f"映射可得日 {presentation.mapping_available_date}　｜　"
        f"版本讀取時間 {presentation.known_at}　｜　"
        f"版本 SHA-256 {presentation.snapshot_identity_sha256}\n"
        "僅靜態分類重疊，非供應鏈、因果、歷史 PIT。"
    )
    mapping_fields = (
        ("stock_name", "股票名稱"),
        ("source_name", "來源"),
        ("source_tier", "來源層級"),
        ("assignment_method", "分配方法"),
        ("pit_mode", "PIT 模式"),
        ("evidence_note", "證據註記"),
        ("snapshot_date", "快照日"),
        ("available_date", "可得日"),
    )
    for card_index, neighbor in enumerate(presentation.neighbors):
        ids = neighbor.shared_stock_ids
        names = neighbor.shared_stock_names
        shared_list = "、".join(
            f"{stock_id} {name or '名稱未提供'}"
            for stock_id, name in zip(ids, names)
        )
        visible = "、".join(
            f"{stock_id} {name or '名稱未提供'}"
            for stock_id, name in list(zip(ids, names))[:2]
        )
        if len(ids) > 2:
            visible += f"、另 {len(ids) - 2} 檔"
        card = QFrame(view.theme_overlap_group)
        card.setObjectName("industryThemeOverlapNeighborCard")
        card.setFrameShape(QFrame.Shape.StyledPanel)
        card_layout = QVBoxLayout(card)
        button = QPushButton(f"{neighbor.chain_name}／{neighbor.theme_name}\n{visible}")
        button.setObjectName("industryThemeOverlapNeighborButton")
        button.setAccessibleName(
            f"定位共用成員題材 {neighbor.chain_name}／{neighbor.theme_name}"
        )
        button.setProperty("themeSnapshotIdentity", presentation.snapshot_identity_sha256)
        button.setProperty("themeSelectedKey", key)
        button.setProperty("themeChainName", neighbor.chain_name)
        button.setProperty("themeName", neighbor.theme_name)
        tooltip_lines = [
            f"完整共用股票：{shared_list}",
            f"所選題材成員：{presentation.selected_member_count} 檔",
        ]
        for shared_index, (stock_id, selected_row, neighbor_row) in enumerate(zip(
            ids,
            neighbor.selected_mapping_rows,
            neighbor.neighbor_mapping_rows,
        )):
            if shared_index >= 2:
                break
            tooltip_lines.append(f"\n共用股票 {stock_id}：")
            for side_label, row in (
                (f"所選題材 {key[0]}／{key[1]}", selected_row),
                (f"鄰居題材 {neighbor.chain_name}／{neighbor.theme_name}", neighbor_row),
            ):
                tooltip_lines.append(f"{side_label} 原分類列：")
                for field_name, field_label in mapping_fields:
                    value = getattr(row, field_name)
                    tooltip_lines.append(
                        f"  {field_label}：{value if value else '未提供'}"
                    )
        if len(ids) > 2:
            tooltip_lines.append(
                f"其餘 {len(ids) - 2} 檔可至所選與鄰居題材各自的「產業鏈／題材／成員分類」查看原列。"
            )
        tooltip_lines.extend((
            f"資料日：{presentation.data_date}",
            f"映射快照日：{presentation.mapping_snapshot_date}",
            f"映射可得日：{presentation.mapping_available_date}",
            f"版本讀取時間：{presentation.known_at}",
            f"版本 SHA-256：{presentation.snapshot_identity_sha256}",
            "僅靜態分類重疊，非供應鏈、因果、歷史 PIT。",
        ))
        button.setToolTip("\n".join(tooltip_lines))
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        button.clicked.connect(view._open_theme_overlap_neighbor)
        card_layout.addWidget(button)
        overlap_bar = QProgressBar(card)
        overlap_bar.setObjectName("industryThemeOverlapProgressBar")
        overlap_bar.setAccessibleName(
            f"{neighbor.chain_name}／{neighbor.theme_name}共用成員比例"
        )
        overlap_bar.setRange(0, presentation.selected_member_count)
        overlap_bar.setValue(len(ids))
        overlap_bar.setFormat("共用 %v / %m 檔")
        overlap_bar.setTextVisible(True)
        overlap_bar.setToolTip(
            f"共用成員數 {len(ids)}，所選題材有效成員數 {presentation.selected_member_count}。"
        )
        card_layout.addWidget(overlap_bar)
        view.theme_overlap_cards_layout.addWidget(card, card_index // 2, card_index % 2)
        view._theme_overlap_buttons.append(button)
    if not presentation.neighbors:
        view.theme_overlap_summary.setText(
            f"{presentation.chain_name}／{presentation.theme_name} 沒有同版本共用成員題材。"
        )


def clear_classification_explorer(view: Any, *, collapse: bool) -> None:
    """清除舊分類投影，避免選取或版本替換後留下過期成員。"""
    clear_member_l1_filter(view, render_table=True)
    view._classification_l1_filter_buttons.clear()
    view._classification_l1_active_filter_button = None
    view._classification_l1_reset_button = None
    view._classification_members_base_status = None
    if collapse:
        blocker = QSignalBlocker(view.classification_explorer_toggle)
        view.classification_explorer_toggle.setChecked(False)
        del blocker
        view.classification_explorer_toggle.setText("查看所選題材分類成員（展開）")
    view.classification_explorer_group.setVisible(False)
    view.classification_hierarchy_label.setText("尚未選擇題材。")
    view.classification_members_status.setText("展開後顯示分類成員。")
    view._classification_explorer_identity = None
    view._classification_explorer_key = None
    _theme_fmt.clear_widget_layout(view.classification_members_layout)


def clear_member_l1_filter(view: Any, *, render_table: bool) -> None:
    had_filter = view._member_l1_filter_stock_ids is not None
    view._member_l1_filter_stock_ids = None
    view._member_l1_filter_label = None
    view._classification_l1_active_filter_button = None
    for button in view._classification_l1_filter_buttons:
        button.setChecked(False)
    if view._classification_l1_reset_button is not None:
        view._classification_l1_reset_button.setEnabled(False)
    if (had_filter and render_table and view._snapshot is not None
            and view._member_theme_key is not None):
        view._member_page_index = 0
        view._render_member_page()


def update_classification_l1_filter_buttons(view: Any) -> None:
    snapshot = view._snapshot
    available = (
        snapshot is not None and not view._closed and not view._busy
        and view._classification_explorer_identity == snapshot.identity_sha256
        and view._classification_explorer_key == view._member_theme_key
    )
    for button in view._classification_l1_filter_buttons:
        button.setChecked(button is view._classification_l1_active_filter_button)
        button.setEnabled(available)
    if view._classification_l1_reset_button is not None:
        view._classification_l1_reset_button.setEnabled(
            available and view._member_l1_filter_stock_ids is not None
        )


def apply_classification_l1_filter(
    view: Any,
    category_values: tuple[str, ...],
    include_missing: bool,
    label: str,
    snapshot_identity: str,
    theme_key: tuple[str, str],
    button: QPushButton,
    checked: bool,
) -> None:
    snapshot = view._snapshot
    if (
        view._closed or view._busy or snapshot is None
        or snapshot.identity_sha256 != snapshot_identity
        or view._classification_explorer_identity != snapshot_identity
        or view._classification_explorer_key != theme_key
        or view._member_snapshot_identity != snapshot_identity
        or view._member_theme_key != theme_key
    ):
        return
    if not checked:
        reset_classification_l1_filter(view, snapshot_identity, theme_key)
        return
    try:
        presentation = build_theme_classification_presentation(
            snapshot, theme_key[0], theme_key[1]
        )
    except (TypeError, ValueError):
        clear_member_l1_filter(view, render_table=True)
        view.classification_members_status.setText(
            "目前分類版本無法核對；已還原完整題材成員表。"
        )
        update_classification_l1_filter_buttons(view)
        return
    if presentation.snapshot_identity_sha256 != snapshot_identity:
        return

    selected_ids = tuple(
        member.stock_id
        for member in presentation.members
        if member.l1_industry_category in category_values
        and (not include_missing or not member.l1_industry_category.strip())
        and (include_missing or bool(member.l1_industry_category.strip()))
    )
    selected_id_set = set(selected_ids)
    visible_ids = tuple(
        stock_id for stock_id in view._member_stock_ids
        if stock_id in selected_id_set
    )
    if not selected_ids or len(visible_ids) != len(selected_ids):
        clear_member_l1_filter(view, render_table=True)
        view.classification_members_status.setText(
            "分類列與目前題材成員清單無法完整核對；已還原完整成員表。"
        )
        update_classification_l1_filter_buttons(view)
        return

    view._member_l1_filter_stock_ids = visible_ids
    view._member_l1_filter_label = label
    view._classification_l1_active_filter_button = button
    view._member_page_index = 0
    view._render_member_page()
    view.classification_members_status.setText(
        f"{view._classification_members_base_status or ''}\n"
        f"目前篩選：{label}；符合 {len(visible_ids)} / "
        f"本題材 {len(view._member_stock_ids)} 位。"
    )
    update_classification_l1_filter_buttons(view)
    content = view.scroll_area.widget()
    if content is not None:
        table_top = view.member_table.mapTo(
            content, view.member_table.rect().topLeft()
        ).y()
        view.scroll_area.verticalScrollBar().setValue(max(0, table_top - 8))


def reset_classification_l1_filter(
    view: Any, snapshot_identity: str, theme_key: tuple[str, str],
) -> None:
    snapshot = view._snapshot
    if (
        view._closed or view._busy or snapshot is None
        or snapshot.identity_sha256 != snapshot_identity
        or view._classification_explorer_identity != snapshot_identity
        or view._classification_explorer_key != theme_key
        or view._member_snapshot_identity != snapshot_identity
        or view._member_theme_key != theme_key
    ):
        return
    clear_member_l1_filter(view, render_table=True)
    view.classification_members_status.setText(
        view._classification_members_base_status or "目前顯示完整題材分類成員。"
    )
    update_classification_l1_filter_buttons(view)


def toggle_classification_explorer(view: Any, expanded: bool) -> None:
    if (view._closed or view._busy or view._snapshot is None
            or view.theme_filter.currentIndex() <= 0):
        expanded = False
        blocker = QSignalBlocker(view.classification_explorer_toggle)
        view.classification_explorer_toggle.setChecked(False)
        del blocker
    if expanded:
        render_classification_explorer(view)
    else:
        clear_classification_explorer(view, collapse=False)
    view.classification_explorer_group.setVisible(expanded)
    view.classification_explorer_toggle.setText(
        "查看所選題材分類成員（收合）" if expanded
        else "查看所選題材分類成員（展開）"
    )


def add_classification_l1_summary(
    view: Any, presentation: ThemeClassificationPresentation, total: int,
) -> None:
    """用目前題材的 typed members 顯示有界 L1 列數摘要。"""
    counts: dict[str, int] = {}
    missing_count = 0
    missing_values: dict[str, int] = {}
    for member in presentation.members:
        category = member.l1_industry_category
        if not category.strip():
            missing_count += 1
            missing_values[category] = missing_values.get(category, 0) + 1
            continue
        counts[category] = counts.get(category, 0) + 1

    ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    shown = ordered[:8]
    omitted = ordered[8:]
    card = QGroupBox("L1 產業組成（分類列數／本題材分類列總數）")
    card.setObjectName("industryThemeClassificationL1Summary")
    card.setAccessibleName("目前題材各 L1 產業的分類列數摘要")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(6, 6, 6, 6)
    layout.setSpacing(3)
    dates = QLabel(
        f"資料日 {presentation.data_date}；Mapping 日期 "
        f"{presentation.mapping_snapshot_date}／{presentation.mapping_available_date}"
    )
    dates.setObjectName("industryThemeClassificationL1Dates")
    dates.setWordWrap(True)
    dates.setTextFormat(Qt.TextFormat.PlainText)
    layout.addWidget(dates)
    note = QLabel(
        "點選類別查看下方成員；依同一版本的分類列計數，"
        "不代表權重、供應關係或歷史 PIT。"
    )
    note.setObjectName("industryThemeClassificationL1Note")
    note.setWordWrap(True)
    note.setTextFormat(Qt.TextFormat.PlainText)
    note_row = QHBoxLayout()
    note_row.addWidget(note, 1)
    theme_key = (presentation.chain_name, presentation.theme_name)
    reset_button = QPushButton("全部成員")
    reset_button.setObjectName("industryThemeClassificationL1Reset")
    reset_button.setAccessibleName("還原完整題材成員清單")
    reset_button.setToolTip("清除 L1 類別篩選，還原此題材完整成員清單。")
    reset_button.clicked.connect(
        lambda _checked=False, identity=presentation.snapshot_identity_sha256,
        key=theme_key: reset_classification_l1_filter(view, identity, key)
    )
    note_row.addWidget(reset_button)
    layout.addLayout(note_row)
    view._classification_l1_reset_button = reset_button

    def add_bar(
        label_text: str,
        count: int,
        tooltip: str,
        category_values: tuple[str, ...],
        include_missing: bool = False,
    ) -> None:
        row = QHBoxLayout()
        category_label = QPushButton(label_text)
        category_label.setObjectName("industryThemeClassificationL1Category")
        category_label.setFixedWidth(190)
        category_label.setFixedHeight(23)
        display_label_text = QFontMetrics(category_label.font()).elidedText(
            label_text, Qt.TextElideMode.ElideRight, 190
        ).replace("&", "&&")
        category_label.setText(display_label_text)
        category_label.setAccessibleName(label_text)
        category_label.setAccessibleDescription(
            "按下以依此題材版本的原始 L1 分類篩選下方成員表。"
        )
        category_label.setToolTip(tooltip)
        category_label.setFlat(True)
        category_label.setCheckable(True)
        category_label.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        category_label.setCursor(Qt.CursorShape.PointingHandCursor)
        category_label.setStyleSheet(
            f"QPushButton {{ text-align: left; color: {MIDNIGHT_ANALYST.text_primary}; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 3px; "
            f"padding-left: 4px; }} "
            f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.border}; }} "
            f"QPushButton:checked {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        bar = QProgressBar()
        bar.setObjectName("industryThemeClassificationL1Bar")
        bar.setAccessibleName(f"{label_text}分類列數")
        bar.setRange(0, total)
        bar.setValue(count)
        bar.setFormat("%v / %m 列")
        bar.setTextVisible(True)
        bar.setToolTip(tooltip)
        bar.setStyleSheet(
            f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 3px; text-align: center; color: {MIDNIGHT_ANALYST.text_primary}; }} "
            f"QProgressBar::chunk {{ background-color: {MIDNIGHT_ANALYST.accent}; }}"
        )
        row.addWidget(category_label)
        row.addWidget(bar, 1)
        layout.addLayout(row)
        category_label.clicked.connect(
            lambda checked=False, values=category_values,
            missing=include_missing, text=label_text,
            identity=presentation.snapshot_identity_sha256, key=theme_key,
            button=category_label:
            apply_classification_l1_filter(
                view, values, missing, text, identity, key, button, checked
            )
        )
        view._classification_l1_filter_buttons.append(category_label)

    for category, count in shown:
        add_bar(
            f"「{category}」", count,
            f"來源原值：{category!r}；{count} / {total} 筆分類列；同一題材與版本。",
            (category,),
        )
    if omitted:
        tooltip_limit = 12
        omitted_rows = "；".join(
            f"{category!r} {count} 列" for category, count in omitted[:tooltip_limit]
        )
        omitted_remaining = len(omitted) - min(len(omitted), tooltip_limit)
        if omitted_remaining:
            omitted_rows += (
                f"；另有 {omitted_remaining} 個 L1 類別，請至下方完整成員表查看"
            )
        add_bar(
            f"其他（合併 {len(omitted)} 個 L1 類別）",
            sum(count for _, count in omitted),
            f"合併其餘 {len(omitted)} 個 L1 類別；逐類計數：{omitted_rows}。",
            tuple(category for category, _count in omitted),
        )
    if missing_count:
        missing_values_limit = 12
        missing_value_rows = "；".join(
            f"{category!r} {count} 列"
            for category, count in sorted(missing_values.items())[:missing_values_limit]
        )
        missing_values_remaining = max(0, len(missing_values) - missing_values_limit)
        if missing_values_remaining:
            missing_value_rows += (
                f"；另有 {missing_values_remaining} 種空白原值，請至下方完整成員表查看"
            )
        add_bar(
            "未提供（欄位空白）", missing_count,
            f"L1 產業欄位原值為空白：{missing_count} / {total} 筆分類列；"
            f"各空白原值計數：{missing_value_rows}。",
            tuple(missing_values),
            include_missing=True,
        )
    if total == 0:
        empty = QLabel("本題材沒有可計數的分類列。")
        empty.setObjectName("industryThemeClassificationL1Empty")
        layout.addWidget(empty)
    update_classification_l1_filter_buttons(view)
    view.classification_members_layout.addWidget(card)


def render_classification_explorer(view: Any) -> None:
    """依目前 typed mapping 投影靜態階層，不推導方向或關係。"""
    clear_classification_explorer(view, collapse=False)
    snapshot = view._snapshot
    index = view.theme_filter.currentIndex()
    if snapshot is None or index <= 0 or index >= len(view._theme_options):
        return
    key = view._theme_options[index]
    if key is None:
        return
    try:
        presentation = build_theme_classification_presentation(snapshot, key[0], key[1])
    except (TypeError, ValueError):
        view.classification_hierarchy_label.setText(f"{key[0]}　›　{key[1]}")
        view.classification_members_status.setText(
            "此版本缺少可展開的原始分類列；下方既有成員表仍可使用。"
        )
        return

    view._classification_explorer_identity = presentation.snapshot_identity_sha256
    view._classification_explorer_key = key
    view.classification_hierarchy_label.setText(
        f"產業鏈：{presentation.chain_name}　›　題材：{presentation.theme_name}\n"
        "靜態分類層級；不表示供應、客戶、資金或因果方向。"
    )
    total = len(presentation.members)
    add_classification_l1_summary(view, presentation, total)
    displayed_members = presentation.members[:view._classification_explorer_member_limit]
    members_by_tier: dict[str, list[ThemeClassificationMember]] = {}
    tier_totals: dict[str, int] = {}
    for member in presentation.members:
        tier = classification_value(member.chain_tier)
        tier_totals[tier] = tier_totals.get(tier, 0) + 1
    for member in displayed_members:
        tier = classification_value(member.chain_tier)
        members_by_tier.setdefault(tier, []).append(member)

    for tier, members in members_by_tier.items():
        tier_group = QGroupBox(
            f"成員分類位置：{tier}（圖中 {len(members)} / 共 {tier_totals[tier]} 位）"
        )
        tier_group.setObjectName("industryThemeClassificationTier")
        tier_group.setAccessibleName(
            f"成員分類位置 {tier}，圖中 {len(members)} 位，共 {tier_totals[tier]} 位"
        )
        tier_layout = QGridLayout(tier_group)
        tier_layout.setContentsMargins(6, 6, 6, 6)
        tier_layout.setHorizontalSpacing(6)
        tier_layout.setVerticalSpacing(4)
        for member_index, member in enumerate(members):
            stock_name = classification_value(member.stock_name)
            button = QPushButton(f"{member.stock_id}　{stock_name}")
            button.setObjectName("industryThemeClassificationMemberButton")
            button.setAccessibleName(
                f"分類成員 {member.stock_id} {stock_name}，位置 {tier}；"
                "按下後定位下方題材成員卡片或資料表"
            )
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setProperty("classificationSnapshotIdentity", presentation.snapshot_identity_sha256)
            button.setProperty("classificationChainName", key[0])
            button.setProperty("classificationThemeName", key[1])
            button.setProperty("classificationStockId", member.stock_id)
            button.setToolTip(
                f"股票：{member.stock_id}　{stock_name}\n"
                f"市場：{classification_value(member.market_type)}\n"
                f"L1 產業：{classification_value(member.l1_industry_category)}\n"
                f"分類位置：{tier}\n"
                f"主要分類：{'是' if member.is_primary else '否'}\n"
                f"分配方法：{classification_value(member.assignment_method)}\n"
                f"來源：{classification_value(member.source_name)}\n"
                f"來源層級：{classification_value(member.source_tier)}\n"
                f"PIT 模式：{classification_value(member.pit_mode)}\n"
                f"證據：{classification_value(member.evidence_note)}\n"
                f"映射資料日：{classification_value(member.snapshot_date)}\n"
                f"可得日期：{classification_value(member.available_date)}\n"
                f"版本 SHA-256：{presentation.snapshot_identity_sha256}\n"
                "按下只定位下方既有題材成員，不會開啟個股研究。"
            )
            button.clicked.connect(view._focus_classification_member)
            tier_layout.addWidget(button, member_index // 3, member_index % 3)
        view.classification_members_layout.addWidget(tier_group)

    shown = len(displayed_members)
    remaining = total - shown
    view._classification_members_base_status = (
        f"顯示 {shown} / {total} 位分類成員；資料日 {presentation.data_date}；"
        f"讀取時間 {presentation.known_at}；"
        f"映射版本／可得日 {presentation.mapping_snapshot_date}／"
        f"{presentation.mapping_available_date}；歷史 PIT 資格旗標 "
        f"{'是' if presentation.historical_pit_eligible else '否'}；版本 SHA-256 "
        f"{presentation.snapshot_identity_sha256}。"
        + (f"其餘 {remaining} 位請在下方既有題材成員表查閱。" if remaining else "")
    )
    view.classification_members_status.setText(view._classification_members_base_status)
