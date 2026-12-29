"""產業題材視覺探索卡、即時抽屜 Inspector 與底部預覽卡渲染器（無 View 類別反向匯入）。"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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
from ui_qt.views.industry_theme import cards_and_metrics as _theme_cards
from ui_qt.views.industry_theme import formatters as _theme_fmt


def apply_visual_pill_style(pill: QPushButton, text_color: str, active: bool) -> None:
    border = MIDNIGHT_ANALYST.accent if active else MIDNIGHT_ANALYST.border
    pill.setStyleSheet(
        f"QPushButton#industryThemeVisualPillButton {{ text-align: left; padding: 3px 6px; "
        f"font-size: 11px; color: {text_color}; background: {MIDNIGHT_ANALYST.surface_1}; "
        f"border: 1px solid {border}; border-radius: 5px; }}"
    )


def render_exploration_visuals(view: Any) -> None:
    if not hasattr(view, "visual_chain_grid"):
        return
    view._sync_version_loaded_badge()
    view._sync_exploration_split_direction()
    presentation = view._presentation
    snapshot = view._snapshot
    _theme_fmt.clear_widget_layout(view.visual_chain_grid)
    view._visual_chain_cards = []
    view._visual_chain_pill_buttons = []
    view._visual_chain_columns = 0
    if presentation is None or snapshot is None or view._closed:
        view._render_kpi_strip()
        view._render_visual_chain_filter_pills()
        view._render_visual_heatmap()
        view.visual_explorer_empty_label.show()
        view.visual_chains_expand_button.hide()
        render_exploration_context_guide(view)
        render_bottom_preview_cards(view)
        return
    chains = tuple(presentation.chains)
    if not chains:
        view._render_kpi_strip()
        view._render_visual_chain_filter_pills()
        view._render_visual_heatmap()
        view.visual_explorer_empty_label.show()
        view.visual_chains_expand_button.hide()
        render_exploration_context_guide(view)
        render_bottom_preview_cards(view)
        return
    view.visual_explorer_empty_label.hide()
    show_limit = len(chains) if view._visual_chains_expanded else 6
    visible_chains = chains[:show_limit]
    if len(chains) > 6:
        view.visual_chains_expand_button.setText(
            "收合產業鏈" if view._visual_chains_expanded else f"展開全部產業鏈 (共 {len(chains)} 條)"
        )
        view.visual_chains_expand_button.show()
    else:
        view.visual_chains_expand_button.hide()

    selected_chain = view.chain_filter.currentData()
    selected_key = (
        view._theme_options[view.theme_filter.currentIndex()]
        if 0 < view.theme_filter.currentIndex() < len(view._theme_options)
        else None
    )
    for directory in visible_chains:
        themes = tuple(sorted(set(directory.themes)))
        is_selected_chain = selected_chain == directory.chain_name
        card = QFrame(view.visual_chain_grid_host)
        card.setObjectName("industryThemeChainVisualCard")
        card.setMinimumWidth(0)
        card.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        border_color = MIDNIGHT_ANALYST.accent if is_selected_chain else MIDNIGHT_ANALYST.border
        card.setStyleSheet(
            f"QFrame#industryThemeChainVisualCard {{ background-color: {MIDNIGHT_ANALYST.surface_2}; "
            f"border: 1px solid {border_color}; border-radius: 8px; }}"
        )
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(10, 8, 10, 8)
        card_layout.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)
        name_label = QLabel(directory.chain_name, card)
        name_label.setWordWrap(True)
        name_label.setMinimumWidth(0)
        name_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 13px; font-weight: 700; border: none;"
        )
        enter_btn = QPushButton("篩選 →", card)
        enter_btn.setProperty("variant", "secondary")
        enter_btn.setMinimumWidth(0)
        enter_btn.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        enter_btn.clicked.connect(
            lambda _checked=False, cname=directory.chain_name: view._select_visual_chain(cname)
        )
        top_row.addWidget(name_label, 1)
        top_row.addWidget(enter_btn, 0)
        card_layout.addLayout(top_row)

        up_n = down_n = flat_n = unk_n = 0
        for tname in themes:
            row = view._rows_by_theme.get((directory.chain_name, tname))
            coverage = getattr(row, "coverage", None)
            members = getattr(coverage, "members", None)
            returns = getattr(coverage, "returns", None)
            val = getattr(row, "mean_return_pct", None) if row is not None else None
            if type(members) is not int or members <= 0 or returns != members:
                val = None
            if val is None or (isinstance(val, Decimal) and not val.is_finite()):
                unk_n += 1
            elif val > 0:
                up_n += 1
            elif val < 0:
                down_n += 1
            else:
                flat_n += 1
        meta_label = QLabel(
            f"{len(themes)} 個題材｜{len(set(directory.stock_ids))} 檔成員"
            f"｜題材平均漲跌：漲 {up_n} / 跌 {down_n} / 平 {flat_n} / 未知 {unk_n}",
            card,
        )
        meta_label.setWordWrap(True)
        meta_label.setMinimumWidth(0)
        meta_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;"
        )
        card_layout.addWidget(meta_label)
        card_layout.addWidget(
            _theme_fmt.create_chain_mini_breadth_bar(up_n, down_n, flat_n, unk_n, parent=card)
        )

        pills_grid = QGridLayout()
        pills_grid.setContentsMargins(0, 2, 0, 0)
        pills_grid.setSpacing(4)
        for idx, tname in enumerate(themes[:4]):
            row = view._rows_by_theme.get((directory.chain_name, tname))
            coverage = getattr(row, "coverage", None)
            members = getattr(coverage, "members", None)
            returns = getattr(coverage, "returns", None)
            val = getattr(row, "mean_return_pct", None) if row is not None else None
            if type(members) is not int or members <= 0 or returns != members:
                val = None
            if val is None or (isinstance(val, Decimal) and not val.is_finite()):
                ret_str, color = "未知", MIDNIGHT_ANALYST.text_secondary
            elif val > 0:
                ret_str, color = f"+{val:.1f}%", MIDNIGHT_ANALYST.market_up
            elif val < 0:
                ret_str, color = f"{val:.1f}%", MIDNIGHT_ANALYST.market_down
            else:
                ret_str, color = "0.0%", MIDNIGHT_ANALYST.market_flat
            pill = QPushButton(f"{tname} ({ret_str})", card)
            pill.setObjectName("industryThemeVisualPillButton")
            pill.setProperty("themeChainName", directory.chain_name)
            pill.setProperty("themeName", tname)
            pill.setProperty("pillTextColor", color)
            pill.setMinimumWidth(0)
            apply_visual_pill_style(pill, color, selected_key == (directory.chain_name, tname))
            pill.clicked.connect(
                lambda _checked=False, cname=directory.chain_name, tn=tname: (
                    view._select_visual_chain_and_theme(cname, tn)
                )
            )
            pills_grid.addWidget(pill, idx // 2, idx % 2)
            view._visual_chain_pill_buttons.append(pill)
        card_layout.addLayout(pills_grid)
        view._visual_chain_cards.append(card)

    view._relayout_visual_chain_cards()
    view._render_kpi_strip()
    view._render_visual_chain_filter_pills()
    view._render_visual_heatmap()
    view._set_visual_explorer_mode(view._visual_explorer_mode)
    render_exploration_context_guide(view)
    render_bottom_preview_cards(view)


def render_exploration_context_guide(view: Any) -> None:
    if not hasattr(view, "context_guide_title"):
        return
    selected_key = (
        view._theme_options[view.theme_filter.currentIndex()]
        if 0 < view.theme_filter.currentIndex() < len(view._theme_options)
        else None
    )
    chain_selected = view.chain_filter.currentData()
    for pill in getattr(view, "_visual_chain_pill_buttons", ()):
        cname = pill.property("themeChainName")
        tname = pill.property("themeName")
        p_color = str(pill.property("pillTextColor") or MIDNIGHT_ANALYST.text_primary)
        apply_visual_pill_style(pill, p_color, selected_key == (cname, tname))
    if selected_key is None or selected_key not in view._rows_by_theme:
        for layout_attr, host_attr in (
            ("context_guide_visual_layout", "context_guide_visual_host"),
            ("inspector_metrics_grid", "inspector_metrics_host"),
            ("inspector_members_layout", "inspector_members_host"),
            ("inspector_overlap_layout", "inspector_overlap_host"),
        ):
            if hasattr(view, layout_attr):
                _theme_fmt.clear_widget_layout(getattr(view, layout_attr))
                getattr(view, host_attr).hide()
        view.context_guide_title.setText(
            f"已選產業鏈：{chain_selected}" if chain_selected else "題材即時抽屜"
        )
        view.context_guide_body.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; border: none;"
        )
        view.context_guide_body.setText(
            "點選左側任一題材色塊，即可在此即時查看核心指標、資料覆蓋與成分股並直達個股研究。"
            if chain_selected
            else "點選左側盤面熱力色塊或上方焦點卡，立即展開題材指標與成分股清單。"
        )
        view.context_guide_steps.setText(
            "提示：點擊色塊不會跳頁捲動，可在此抽屜直接雙擊／點選成分股開啟個股研究。"
        )
        view.context_guide_jump_button.hide()
        return
    row = view._rows_by_theme[selected_key]
    cov = row.coverage
    ret = row.mean_return_pct
    if ret is not None and ret.is_finite():
        if ret > 0:
            ret_text, ret_color = f"+{ret:.2f}%", MIDNIGHT_ANALYST.market_up
        elif ret < 0:
            ret_text, ret_color = f"{ret:.2f}%", MIDNIGHT_ANALYST.market_down
        else:
            ret_text, ret_color = f"{ret:.2f}%", MIDNIGHT_ANALYST.market_flat
    else:
        ret_text, ret_color = "未提供", MIDNIGHT_ANALYST.text_muted
    view.context_guide_title.setText(f"{row.theme_name}｜{row.chain_name}")
    view.context_guide_body.setStyleSheet(
        f"color: {ret_color}; font-size: 17px; font-weight: 800; border: none;"
    )
    view.context_guide_body.setText(f"平均日漲幅：{ret_text}（非投資建議）")

    if hasattr(view, "inspector_metrics_grid"):
        _theme_fmt.clear_widget_layout(view.inspector_metrics_grid)
        turn_val, _, _ = _theme_cards.leader_value_and_coverage("turnover", row)
        inst_val, _, _ = _theme_cards.leader_value_and_coverage("institutional", row)
        vol_val, _, _ = _theme_cards.leader_value_and_coverage("volume", row)
        metric_cells = (
            ("成交金額", turn_val if cov.turnover > 0 else "未提供"),
            ("法人淨流向", inst_val if cov.institutional_shares > 0 else "未提供"),
            ("五日量能", vol_val if cov.volume_history > 0 else "未提供"),
            ("成分股覆蓋", f"{cov.returns}/{cov.members} 檔"),
        )
        for idx, (m_title, m_val) in enumerate(metric_cells):
            cell = QFrame(view.inspector_metrics_host)
            cell.setStyleSheet(
                f"QFrame {{ background: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 6px; }}"
            )
            cl = QVBoxLayout(cell)
            cl.setContentsMargins(8, 5, 8, 5)
            cl.setSpacing(1)
            t_lbl = QLabel(m_title, cell)
            t_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 10px; border: none;")
            v_lbl = QLabel(m_val, cell)
            v_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 12px; font-weight: 700; border: none;"
            )
            cl.addWidget(t_lbl)
            cl.addWidget(v_lbl)
            view.inspector_metrics_grid.addWidget(cell, idx // 2, idx % 2)
        view.inspector_metrics_host.show()

    if hasattr(view, "context_guide_visual_layout"):
        _theme_fmt.clear_widget_layout(view.context_guide_visual_layout)
        if cov.returns > 0 and (row.up_count + row.down_count + row.flat_count) > 0:
            breadth_hdr = QLabel(
                f"成員漲跌分布：漲 {row.up_count} · 跌 {row.down_count} · 平 {row.flat_count}",
                view.context_guide_visual_host,
            )
            breadth_hdr.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 600; border: none;"
            )
            view.context_guide_visual_layout.addWidget(breadth_hdr)
            view.context_guide_visual_layout.addWidget(
                _theme_fmt.create_stacked_bar(
                    (
                        (row.up_count, MIDNIGHT_ANALYST.market_up),
                        (row.down_count, MIDNIGHT_ANALYST.market_down),
                        (row.flat_count, MIDNIGHT_ANALYST.market_flat),
                    ),
                    height=8,
                    parent=view.context_guide_visual_host,
                )
            )
        for label_txt, avail_cnt in (
            ("報酬", cov.returns),
            ("成交額", cov.turnover),
            ("法人", cov.institutional_shares),
            ("量價", cov.volume_history),
        ):
            bar_row = QWidget(view.context_guide_visual_host)
            bar_row_layout = QHBoxLayout(bar_row)
            bar_row_layout.setContentsMargins(0, 0, 0, 0)
            bar_row_layout.setSpacing(6)
            lbl = QLabel(label_txt, bar_row)
            lbl.setFixedWidth(40)
            lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10.5px; border: none;")
            fill_col = (
                MIDNIGHT_ANALYST.success
                if cov.members > 0 and avail_cnt >= cov.members
                else (MIDNIGHT_ANALYST.warning if avail_cnt > 0 else MIDNIGHT_ANALYST.text_muted)
            )
            bar = _theme_fmt.create_proportional_bar(
                avail_cnt, max(1, cov.members), fill_col, height=5, parent=bar_row
            )
            cnt_lbl = QLabel(f"{avail_cnt}/{cov.members}", bar_row)
            cnt_lbl.setFixedWidth(36)
            cnt_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            cnt_lbl.setStyleSheet(f"color: {fill_col}; font-size: 10.5px; font-weight: 700; border: none;")
            bar_row_layout.addWidget(lbl)
            bar_row_layout.addWidget(bar, 1)
            bar_row_layout.addWidget(cnt_lbl)
            view.context_guide_visual_layout.addWidget(bar_row)
        view.context_guide_visual_host.show()

    if hasattr(view, "inspector_members_layout"):
        _theme_fmt.clear_widget_layout(view.inspector_members_layout)
        if row.stock_ids and view._snapshot is not None:
            identity = view._snapshot.identity_sha256
            key = (row.chain_name, row.theme_name)
            hdr = QLabel(
                f"成分股快覽  {min(6, len(row.stock_ids))} / {len(row.stock_ids)} 檔  ·  點股名看研究",
                view.inspector_members_host,
            )
            hdr.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; font-weight: 700; border: none;"
            )
            view.inspector_members_layout.addWidget(hdr)
            for stock_id in row.stock_ids[:6]:
                mapping_row = view._mapping_by_theme_stock.get((row.chain_name, row.theme_name, stock_id))
                stock_name = getattr(mapping_row, "stock_name", "") if mapping_row is not None else ""
                tier_label = (
                    getattr(mapping_row, "chain_position", "") or getattr(mapping_row, "tier", "")
                    if mapping_row is not None else ""
                )
                title = f"{stock_id} {stock_name}".strip()
                btn_label = f"{title}　｜　{tier_label}" if tier_label else title
                member_row = QWidget(view.inspector_members_host)
                actions = QHBoxLayout(member_row)
                actions.setContentsMargins(0, 0, 0, 0)
                actions.setSpacing(5)
                m_btn = QPushButton(f"{btn_label}  →", member_row)
                m_btn.setToolTip(f"{btn_label} · 開啟個股研究")
                m_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                m_btn.setObjectName("industryThemeInspectorMemberButton")
                m_btn.setMinimumWidth(0)
                m_btn.setStyleSheet(
                    f"QPushButton {{ text-align: left; padding: 5px 8px; border-radius: 6px; "
                    f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border}; "
                    f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 11.5px; font-weight: 600; }}"
                    f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; background: {MIDNIGHT_ANALYST.surface_3}; }}"
                )
                m_btn.clicked.connect(
                    lambda _checked=False, sid=stock_id, version=identity, origin=key:
                        view._open_inspector_member(sid, version, origin)
                )
                actions.addWidget(m_btn, 1)
                broker_btn = QPushButton("分點", member_row)
                broker_btn.setObjectName("industryThemeInspectorBrokerButton")
                broker_btn.setAccessibleName(f"{title} 查看分點")
                broker_btn.setToolTip(f"{title} · 以本版資料日為截止日查看分點")
                broker_btn.clicked.connect(
                    lambda _checked=False, sid=stock_id, version=identity, origin=key:
                        view._open_inspector_member(sid, version, origin, broker=True)
                )
                actions.addWidget(broker_btn)
                view.inspector_members_layout.addWidget(member_row)
            view.inspector_members_host.show()
        else:
            view.inspector_members_host.hide()

    if hasattr(view, "inspector_overlap_layout") and view._snapshot is not None:
        _theme_fmt.clear_widget_layout(view.inspector_overlap_layout)
        ov_btn = QPushButton("檢視同版本共用成員相關題材 →", view.inspector_overlap_host)
        ov_btn.setObjectName("industryThemeInspectorOpenOverlapButton")
        ov_btn.setMinimumWidth(0)
        ov_btn.setStyleSheet(
            f"QPushButton {{ text-align: left; padding: 4px 8px; border-radius: 8px; font-size: 11px; "
            f"background: transparent; border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"color: {MIDNIGHT_ANALYST.text_secondary}; }}"
            f"QPushButton:hover {{ border-color: {MIDNIGHT_ANALYST.accent}; color: {MIDNIGHT_ANALYST.text_primary}; }}"
        )
        ov_btn.clicked.connect(view._open_overlap_from_inspector)
        view.inspector_overlap_layout.addWidget(ov_btn)
        view.inspector_overlap_host.show()

    view.context_guide_steps.setText(
        f"成員總數：{cov.members} 檔｜報酬覆蓋 {cov.returns}/{cov.members}｜"
        f"成交 {cov.turnover}/{cov.members}｜法人 {cov.institutional_shares}/{cov.members}"
    )
    view.context_guide_jump_button.setText(
        "深入檢視全部 9 項指標與成分股 →" if view._focus_mode_enabled else "檢視完整 9 項指標與全部成分股 ↓"
    )
    view.context_guide_jump_button.show()
    view._sync_detail_breadcrumb()


def render_bottom_preview_cards(view: Any) -> None:
    if not hasattr(view, "preview_leaders_grid"):
        return
    _theme_fmt.clear_widget_layout(view.preview_leaders_grid)
    _theme_fmt.clear_widget_layout(view.preview_turnover_list_layout)
    if hasattr(view, "preview_coverage_bars_layout"):
        _theme_fmt.clear_widget_layout(view.preview_coverage_bars_layout)
    presentation = view._presentation
    snapshot = view._snapshot
    if presentation is None or snapshot is None or view._closed:
        view.preview_leaders_empty_label.show()
        view.preview_coverage_summary_label.setText("尚未載入版本覆蓋統計。")
        view.preview_turnover_empty_label.show()
        return

    leaders = presentation.return_leaders[:4]
    if not leaders:
        view.preview_leaders_empty_label.show()
    else:
        view.preview_leaders_empty_label.hide()
        max_leader_abs = max(
            (abs(r.mean_return_pct) for r in leaders if r.mean_return_pct is not None and r.mean_return_pct.is_finite()),
            default=Decimal(0),
        )
        for r_idx, row in enumerate(leaders):
            btn = QPushButton(f"{row.theme_name} ({row.chain_name})", view.preview_leaders_grid_host)
            btn.setProperty("variant", "secondary")
            btn.setMinimumWidth(0)
            btn.setStyleSheet("text-align: left; padding: 3px 6px; font-size: 11px;")
            btn.clicked.connect(
                lambda _checked=False, cname=row.chain_name, tn=row.theme_name: (
                    view._select_visual_chain_and_theme(cname, tn)
                )
            )
            cnt = QLabel(f"{row.coverage.members} 檔", view.preview_leaders_grid_host)
            cnt.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px; border: none;")
            val = row.mean_return_pct
            bar_pct = 0
            if val is not None and val.is_finite():
                if max_leader_abs > 0:
                    bar_pct = max(5, min(100, round(float(abs(val) / max_leader_abs) * 100)))
                if val > 0:
                    vtxt, vcol, state = f"+{val:.2f}%", MIDNIGHT_ANALYST.market_up, "偏強"
                elif val < 0:
                    vtxt, vcol, state = f"{val:.2f}%", MIDNIGHT_ANALYST.market_down, "轉弱"
                else:
                    vtxt, vcol, state = "0.00%", MIDNIGHT_ANALYST.market_flat, "持平"
            else:
                vtxt, vcol, state = "未提供", MIDNIGHT_ANALYST.text_muted, "未知"
            val_lbl = QLabel(vtxt, view.preview_leaders_grid_host)
            val_lbl.setStyleSheet(f"color: {vcol}; font-weight: 700; font-size: 11px; border: none;")
            st_lbl = QLabel(state, view.preview_leaders_grid_host)
            st_lbl.setStyleSheet(f"color: {vcol}; font-size: 11px; border: none;")
            strength_bar = _theme_fmt.create_proportional_bar(
                bar_pct, 100, vcol, height=6, parent=view.preview_leaders_grid_host
            )
            strength_bar.setMinimumWidth(52)
            view.preview_leaders_grid.addWidget(btn, r_idx, 0)
            view.preview_leaders_grid.addWidget(cnt, r_idx, 1)
            view.preview_leaders_grid.addWidget(val_lbl, r_idx, 2)
            view.preview_leaders_grid.addWidget(strength_bar, r_idx, 3)
            view.preview_leaders_grid.addWidget(st_lbl, r_idx, 4)

    rows = snapshot.report.rows
    total_themes = len(rows)
    ret_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.returns == r.coverage.members)
    turn_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.turnover == r.coverage.members)
    inst_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.institutional_shares == r.coverage.members)
    vol_full = sum(1 for r in rows if r.coverage.members > 0 and r.coverage.volume_history == r.coverage.members)
    view.preview_coverage_summary_label.setText(
        f"資料日：{snapshot.report.data_date.isoformat()}｜總題材 {total_themes} 個\n"
        f"完整覆蓋數：報酬 {ret_full}/{total_themes}｜成交 {turn_full}/{total_themes}｜"
        f"法人 {inst_full}/{total_themes}｜量價 {vol_full}/{total_themes}"
    )
    if hasattr(view, "preview_coverage_bars_layout") and total_themes > 0:
        for dim_name, full_cnt in (
            ("報酬", ret_full),
            ("成交", turn_full),
            ("法人", inst_full),
            ("量價", vol_full),
        ):
            crow = QWidget(view.preview_coverage_bars_host)
            cl = QHBoxLayout(crow)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setSpacing(6)
            dl = QLabel(dim_name, crow)
            dl.setFixedWidth(34)
            dl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 10.5px; border: none;")
            dcol = (
                MIDNIGHT_ANALYST.success
                if full_cnt == total_themes
                else (MIDNIGHT_ANALYST.warning if full_cnt > 0 else MIDNIGHT_ANALYST.text_muted)
            )
            dbar = _theme_fmt.create_proportional_bar(full_cnt, total_themes, dcol, height=5, parent=crow)
            dcnt = QLabel(f"{full_cnt}/{total_themes}", crow)
            dcnt.setFixedWidth(42)
            dcnt.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            dcnt.setStyleSheet(f"color: {dcol}; font-size: 10.5px; font-weight: 700; border: none;")
            cl.addWidget(dl)
            cl.addWidget(dbar, 1)
            cl.addWidget(dcnt)
            view.preview_coverage_bars_layout.addWidget(crow)
    t_leaders = presentation.turnover_leaders[:3]
    if not t_leaders:
        view.preview_turnover_empty_label.show()
    else:
        view.preview_turnover_empty_label.hide()
        max_turn = max(
            (r.turnover_twd for r in t_leaders if r.turnover_twd is not None and r.turnover_twd.is_finite()),
            default=Decimal(0),
        )
        for row in t_leaders:
            val, avail, members = _theme_cards.leader_value_and_coverage("turnover", row)
            item_lbl = QLabel(
                f"• <span style='color:{MIDNIGHT_ANALYST.text_primary};font-weight:600;'>{row.chain_name}／{row.theme_name}</span>："
                f"<span style='color:{MIDNIGHT_ANALYST.accent};font-weight:700;'>{val}</span> "
                f"<span style='color:{MIDNIGHT_ANALYST.text_muted};'>（覆蓋 {avail}/{members}）</span>",
                view.preview_turnover_list_host,
            )
            item_lbl.setTextFormat(Qt.TextFormat.RichText)
            item_lbl.setWordWrap(True)
            item_lbl.setMinimumWidth(0)
            item_lbl.setStyleSheet("font-size: 11px; border: none;")
            view.preview_turnover_list_layout.addWidget(item_lbl)
            if max_turn > 0 and row.turnover_twd is not None and row.turnover_twd.is_finite():
                turn_pct = max(4, min(100, round(float(row.turnover_twd / max_turn) * 100)))
                view.preview_turnover_list_layout.addWidget(
                    _theme_fmt.create_proportional_bar(
                        turn_pct, 100, MIDNIGHT_ANALYST.accent, height=4, parent=view.preview_turnover_list_host
                    )
                )
