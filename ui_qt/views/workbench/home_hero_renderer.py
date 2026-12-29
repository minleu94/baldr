"""決策工作台首頁 Hero 視覺圖卡、產業題材與候選預覽渲染器。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
import re
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from app_module.theme_research_presentation import build_theme_research_presentation
from app_module.theme_research_snapshot import ThemeResearchSnapshot
from app_module.workbench_dtos import WorkbenchDashboardDTO
from ui_qt.models.workbench_table_models import display_workbench_value
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.workbench_visuals import _HomeDivergingBarWidget


def render_home_theme_highlight_card(
    view: Any,
    snapshot: ThemeResearchSnapshot | None,
    *,
    dashboard: WorkbenchDashboardDTO | None = None,
) -> None:
    """渲染首頁產業輪動與題材強弱卡片。"""

    if not hasattr(view, "home_theme_rows_layout"):
        return
    view._clear_vbox(view.home_theme_rows_layout)
    active_dashboard = dashboard if dashboard is not None else getattr(view, "_dashboard", None)
    ind_rows, _, _, ind_date = view._extract_comparable_industries(active_dashboard)

    ref_date: date | None = None
    if active_dashboard is not None:
        ref_date = active_dashboard.evaluation_date or active_dashboard.as_of_date

    if snapshot is not None:
        snap_dev = view._format_date_deviation_tag(snapshot.report.data_date, ref_date)
        view.home_theme_card_date_label.setText(
            f"題材 {snapshot.report.data_date.isoformat()}（{snap_dev}）"
            if snap_dev
            else f"題材 {snapshot.report.data_date.isoformat()}"
        )
        presentation = build_theme_research_presentation(snapshot)
        leaders = list(presentation.return_leaders[:3]) or list(snapshot.report.rows[:3])
        for row in leaders:
            line = QFrame()
            line.setStyleSheet(
                f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
                "border-radius: 5px;"
            )
            row_layout = QHBoxLayout(line)
            row_layout.setContentsMargins(8, 4, 8, 4)
            row_layout.setSpacing(8)
            name = QLabel(f"{row.theme_name}")
            name.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt; font-weight: 700; border: none;"
            )
            name.setToolTip(f"{row.chain_name}／{row.theme_name}")
            ret = getattr(row, "mean_return_pct", None)
            coverage = row.coverage
            if (
                isinstance(ret, Decimal)
                and ret.is_finite()
                and type(coverage.members) is int
                and coverage.members > 0
                and coverage.returns == coverage.members
            ):
                ret_text = f"{ret:+.2f}%"
                ret_color = (
                    MIDNIGHT_ANALYST.market_up
                    if ret > 0
                    else MIDNIGHT_ANALYST.market_down
                    if ret < 0
                    else MIDNIGHT_ANALYST.market_flat
                )
            else:
                ret_text = "未知"
                ret_color = MIDNIGHT_ANALYST.text_muted
            ret_lbl = QLabel(ret_text)
            ret_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            ret_lbl.setMinimumWidth(54)
            ret_lbl.setStyleSheet(f"color: {ret_color}; font-size: 9pt; font-weight: 700; border: none;")
            cov_lbl = QLabel(f"{row.coverage.returns}/{row.coverage.members}")
            cov_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            cov_lbl.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8pt; border: none;")
            row_layout.addWidget(name, 1)
            row_layout.addWidget(ret_lbl)
            row_layout.addWidget(cov_lbl)
            view.home_theme_rows_layout.addWidget(line)
        if not ind_rows:
            if not leaders:
                empty = QLabel("目前版本尚無題材摘要列。")
                empty.setWordWrap(True)
                empty.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 9pt; border: none;")
                view.home_theme_rows_layout.addWidget(empty)
            view.home_theme_rows_layout.addStretch()
            return

    if ind_rows:
        if snapshot is None:
            ind_parsed: date | None = None
            if ind_date:
                try:
                    ind_parsed = date.fromisoformat(ind_date)
                except ValueError:
                    ind_parsed = None
            ind_dev = view._format_date_deviation_tag(ind_parsed, ref_date)
            if ind_date and ind_dev:
                view.home_theme_card_date_label.setText(f"20日超額 {ind_date}（{ind_dev}）")
            elif ind_date:
                view.home_theme_card_date_label.setText(f"20日超額 {ind_date}")
            else:
                view.home_theme_card_date_label.setText("20日超額 vs TAIEX")
        pick = ind_rows[:3] + (
            [r for r in ind_rows[-3:] if r not in ind_rows[:3]] if len(ind_rows) > 3 else []
        )
        max_abs_bp = max(abs(int(r["excess_20d_bp"])) for r in pick) or 1
        for r in pick:
            bp = int(r["excess_20d_bp"])
            pct = bp / 100.0
            name_str = str(r["industry_name"])
            line = QFrame()
            line.setStyleSheet(
                f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
                "border-radius: 5px;"
            )
            rl = QHBoxLayout(line)
            rl.setContentsMargins(8, 4, 8, 4)
            rl.setSpacing(8)
            n_lbl = QLabel(name_str)
            n_lbl.setFixedWidth(96)
            n_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 8.8pt; font-weight: 700; border: none;"
            )
            bar = _HomeDivergingBarWidget(bp, max_abs_bp)
            v_color = (
                MIDNIGHT_ANALYST.market_up
                if bp > 0
                else MIDNIGHT_ANALYST.market_down
                if bp < 0
                else MIDNIGHT_ANALYST.market_flat
            )
            v_lbl = QLabel(f"{pct:+.2f}%")
            v_lbl.setFixedWidth(56)
            v_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            v_lbl.setStyleSheet(f"color: {v_color}; font-size: 8.8pt; font-weight: 800; border: none;")
            rl.addWidget(n_lbl)
            rl.addWidget(bar, 1)
            rl.addWidget(v_lbl)
            view.home_theme_rows_layout.addWidget(line)
        view.home_theme_rows_layout.addStretch()
        return

    view.home_theme_card_date_label.setText("未載入版本")
    empty = QLabel("尚未載入題材版本與產業超額資料；可前往「產業與題材」選取保存版本。")
    empty.setWordWrap(True)
    empty.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 9pt; border: none;")
    view.home_theme_rows_layout.addWidget(empty)
    view.home_theme_rows_layout.addStretch()


def render_home_alert_rows(view: Any, dashboard: WorkbenchDashboardDTO | None) -> None:
    """渲染首頁自選觸發與持倉警示簡列。"""

    if not hasattr(view, "home_alert_rows_layout"):
        return
    view._clear_vbox(view.home_alert_rows_layout)
    alerts: list[tuple[str, str]] = []
    if dashboard is not None:
        daily = dashboard.daily_evidence
        if daily is not None:
            ws = str(getattr(daily, "watchlist_summary", "") or "").strip()
            ps = str(getattr(daily, "portfolio_summary", "") or "").strip()
            if ws and "未提供" not in ws and "無" not in ws:
                alerts.append(("info", ws.split("｜")[0].strip()))
            if ps and "未提供" not in ps and "無" not in ps:
                alerts.append(("warning", ps.split("｜")[0].strip()))
        for item in getattr(dashboard, "review_items", ())[:2]:
            title = str(getattr(item, "title", "") or "").strip()
            code = str(getattr(item, "code", "") or getattr(item, "stock_code", "")).strip()
            sev = str(getattr(item, "severity", "") or "info").lower()
            if code and title and len(alerts) < 3:
                alerts.append(("warning" if sev == "warning" else "info", f"{code}：{title}"))
    if not alerts:
        idle = QLabel(
            "尚未載入提醒；待資料就緒後將顯示自選觸發與持倉警示。"
            if dashboard is None
            else "目前無待覆盤之自選或持倉警示。"
        )
        idle.setWordWrap(True)
        idle.setStyleSheet(f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 8.5pt; border: none;")
        view.home_alert_rows_layout.addWidget(idle)
        return
    for tone, text in alerts[:3]:
        fg, bg, bd = (
            (MIDNIGHT_ANALYST.status_warning, "#221a10", "#92400e")
            if tone == "warning"
            else (MIDNIGHT_ANALYST.status_info, "#0b1c27", "#075985")
        )
        badge = QLabel(("▲ " if tone == "warning" else "● ") + text)
        badge.setWordWrap(True)
        badge.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {bd}; "
            "border-radius: 5px; padding: 4px 8px; font-size: 8.5pt; font-weight: 700;"
        )
        view.home_alert_rows_layout.addWidget(badge)


def render_home_redesign_widgets(
    view: Any, dashboard: WorkbenchDashboardDTO | None
) -> None:
    """渲染首頁 Hero KPI 方格、日期狀態膠囊與三欄追蹤摘要。"""

    if not hasattr(view, "home_top_pill_decision"):
        return

    if dashboard is None:
        view._set_home_status_pill(view.home_top_pill_decision, "保存決策：尚未載入", "unknown")
        view._set_home_status_pill(view.home_top_pill_market, "市場資料：未知", "unknown")
        view._set_home_status_pill(view.home_top_pill_stock, "個股資料：未知", "unknown")
        view._set_home_avail_row(view.home_avail_index_row, "大盤指數：未知 ？", "unknown")
        view._set_home_avail_row(view.home_avail_decision_row, "保存決策：尚未載入 ？", "unknown")
        view._set_home_avail_row(view.home_avail_stock_row, "個股資料：未知 ？", "unknown")
        view._set_home_status_pill(view.home_hero_date_pill, "尚未載入", "unknown")
        view.home_hero_regime_summary_label.setText(
            "尚未載入今日總覽快照；請按「唯讀重新整理」或前往「資料與更新」檢查（空白不代表無風險，此摘要非交易建議）。"
        )
        if hasattr(view, "home_empty_readiness_actions"):
            view.home_empty_readiness_actions.show()
        view.home_market_visual_row.hide()
        view._render_home_breadth_visuals(None)
        view.home_kpi_index_value.setText("未知")
        view.home_kpi_index_ret.setText("5日 / 20日：未知")
        view.home_kpi_index_ret.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 700; border: none;"
        )
        view.home_kpi_index_ma.setText("月線 / 季線乖離：未知")
        view.home_kpi_regime_value.setText("未知")
        view.home_kpi_force_bar.set_values(None, None)
        view.home_kpi_regime_sub.setText("ADX / +DI / -DI：未知")
        view.home_kpi_rot_lead.setText("▲ 領先：未知")
        view.home_kpi_rot_lag.setText("▼ 落後：未知")
        view.home_kpi_rot_spread.setText("強弱差：未知")
        view.home_kpi_ev_value.setText("尚未載入")
        view.home_kpi_ev_bar.set_ratio(None)
        view.home_kpi_ev_sub.setText("篩選與歷史回測追蹤：等待載入")
        view.home_hero_stats_primary.setText("基準／盤勢：未知")
        view.home_hero_stats_secondary.setText("研究候補與歷史證據：尚未載入")
        view._render_home_watchlist_preview_card(None)
        view._render_home_theme_highlight_card(view._theme_research_snapshot, dashboard=None)
        view._render_home_alert_rows(None)
        view._sync_home_collapsible_badges(None)
        view._sync_home_next_step_buttons()
        view._sync_home_visual_orientation()
        return

    if hasattr(view, "home_empty_readiness_actions"):
        view.home_empty_readiness_actions.hide()
    ref_date = dashboard.evaluation_date or dashboard.as_of_date
    snap_date = dashboard.snapshot_date
    snap_dev = view._format_date_deviation_tag(snap_date, ref_date)
    if snap_date is None:
        view._set_home_status_pill(view.home_top_pill_decision, "保存決策：尚未產生", "warning")
        view._set_home_avail_row(view.home_avail_decision_row, "保存決策：尚未產生", "warning")
        view._set_home_status_pill(view.home_hero_date_pill, "尚未產生保存結論", "warning")
    elif snap_date != ref_date or view._dashboard_stale:
        sd = snap_date.isoformat()
        dev_suffix = snap_dev or "已過期"
        view._set_home_status_pill(view.home_top_pill_decision, f"▲ 保存決策 {sd}（{dev_suffix}）", "warning")
        view._set_home_avail_row(view.home_avail_decision_row, f"保存決策：{sd}（{dev_suffix}）", "warning")
        view._set_home_status_pill(view.home_hero_date_pill, f"{sd} 快照（{dev_suffix}）", "warning")
    else:
        sd = snap_date.isoformat()
        view._set_home_status_pill(view.home_top_pill_decision, f"✓ 保存決策 {sd}", "ready")
        view._set_home_avail_row(view.home_avail_decision_row, f"保存決策：{sd} ✓", "ready")
        view._set_home_status_pill(view.home_hero_date_pill, f"{sd}（今日）", "ready")

    if hasattr(view, "home_watchlist_title_label"):
        if snap_date is not None and snap_dev:
            view.home_watchlist_title_label.setText(
                f"研究候選焦點（{snap_date.isoformat()}·{snap_dev}）"
            )
        elif snap_date is None:
            view.home_watchlist_title_label.setText("研究候選焦點（尚未保存今日快照）")
        else:
            view.home_watchlist_title_label.setText("今日研究候選焦點")

    if hasattr(view, "home_secondary_panel"):
        if snap_date is not None and snap_dev:
            view.home_secondary_panel.set_subtitle(
                f"資料來自 {snap_date.isoformat()}（{snap_dev}），非今日即時狀況；請先核對日期偏差"
            )
        else:
            view.home_secondary_panel.set_subtitle(
                "先看今日候選焦點與產業強弱，再決定要下鑽哪一檔或哪個工作區"
            )

    mkt_idx_date = dashboard.market_index_as_of_date
    if mkt_idx_date is not None:
        md = mkt_idx_date.isoformat()
        mkt_dev = view._format_date_deviation_tag(mkt_idx_date, ref_date)
        tone = "ready" if mkt_idx_date == ref_date else "warning"
        pill_txt = f"市場資料：{md}（{mkt_dev}）" if mkt_dev else f"市場資料：{md} ✓"
        avail_txt = f"大盤指數：{md}（{mkt_dev}）" if mkt_dev else f"大盤指數：{md} ✓"
        view._set_home_status_pill(view.home_top_pill_market, pill_txt, tone)
        view._set_home_avail_row(view.home_avail_index_row, avail_txt, tone)
    else:
        view._set_home_status_pill(view.home_top_pill_market, "市場資料：未知", "unknown")
        view._set_home_avail_row(view.home_avail_index_row, "大盤指數：未知 ？", "unknown")

    stk_date = dashboard.market_data_as_of_date
    if stk_date is not None:
        st = stk_date.isoformat()
        stk_dev = view._format_date_deviation_tag(stk_date, ref_date)
        stk_tone = "info" if not stk_dev else "warning"
        pill_txt = f"個股資料：{st}（{stk_dev}）" if stk_dev else f"個股資料：{st}"
        avail_txt = f"個股資料：{st}（{stk_dev}）" if stk_dev else f"個股資料：{st} ✓"
        view._set_home_status_pill(view.home_top_pill_stock, pill_txt, stk_tone)
        view._set_home_avail_row(view.home_avail_stock_row, avail_txt, stk_tone)
    else:
        view._set_home_status_pill(view.home_top_pill_stock, "個股資料：未知", "unknown")
        view._set_home_avail_row(view.home_avail_stock_row, "個股資料：未知 ？", "unknown")

    mc = (
        dashboard.market_context
        if snap_date is not None and isinstance(dashboard.market_context, Mapping)
        else {}
    )
    regime = mc.get("market_regime") if isinstance(mc.get("market_regime"), Mapping) else {}
    breadth = mc.get("market_breadth") if isinstance(mc.get("market_breadth"), Mapping) else {}
    view.home_market_visual_row.setVisible(bool(mc))
    regime_label = str(regime.get("regime_label") or "").strip()
    daily = dashboard.daily_evidence
    shared_headline = str(getattr(daily, "shared_decision_headline", "") or "").strip()
    if shared_headline and snap_date is not None:
        view.home_hero_regime_summary_label.setText(f"{shared_headline}（此摘要非交易建議）")
    elif regime_label:
        view.home_hero_regime_summary_label.setText(
            f"盤勢判定：{regime_label}｜可點右側查看每日決策深入研究（此摘要非交易建議）"
        )
    else:
        view.home_hero_regime_summary_label.setText(
            "市場狀態：未知｜空白不代表無風險（此摘要非交易建議）"
        )

    view._render_home_breadth_visuals(breadth)

    meta = regime.get("meta") if isinstance(regime.get("meta"), Mapping) else {}
    bench_close = None
    for key in ("taiex_close", "benchmark_close", "index_close", "close"):
        if meta.get(key) is not None:
            bench_close = meta.get(key)
            break
    close_num: float | None = None
    if bench_close is not None:
        try:
            close_num = float(bench_close)
            view.home_kpi_index_value.setText(f"{close_num:,.2f}")
        except (TypeError, ValueError):
            view.home_kpi_index_value.setText(str(bench_close))
    else:
        view.home_kpi_index_value.setText("未知")

    ind_rows, mkt_5d, mkt_20d, _ = view._extract_comparable_industries(dashboard)
    if mkt_5d is not None and mkt_20d is not None:
        view.home_kpi_index_ret.setText(f"5日 {mkt_5d/100.0:+.2f}% ｜ 20日 {mkt_20d/100.0:+.2f}%")
        ret_color = (
            MIDNIGHT_ANALYST.market_up
            if mkt_20d > 0
            else MIDNIGHT_ANALYST.market_down
            if mkt_20d < 0
            else MIDNIGHT_ANALYST.text_secondary
        )
        view.home_kpi_index_ret.setStyleSheet(
            f"color: {ret_color}; font-size: 8.8pt; font-weight: 800; border: none;"
        )
    else:
        view.home_kpi_index_ret.setText("5日 / 20日報酬：未知")
        view.home_kpi_index_ret.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 8.5pt; font-weight: 700; border: none;"
        )

    ma_parts: list[str] = []
    for ma_key, ma_name in (("ma20", "月線"), ("ma60", "季線")):
        raw_ma = meta.get(ma_key)
        if raw_ma is not None:
            try:
                ma_val = float(raw_ma)
                if close_num is not None and ma_val > 0:
                    bias = (close_num - ma_val) / ma_val * 100.0
                    ma_parts.append(f"{ma_name} {ma_val:,.0f} ({bias:+.1f}%)")
                else:
                    ma_parts.append(f"{ma_name} {ma_val:,.0f}")
            except (TypeError, ValueError):
                pass
    view.home_kpi_index_ma.setText(" · ".join(ma_parts) if ma_parts else "月線 / 季線：未提供")

    conf_bp = regime.get("regime_confidence")
    conf_str = f" · 匹配 {conf_bp / 100.0:.0f}%" if type(conf_bp) is int else ""
    view.home_kpi_regime_value.setText(f"{regime_label or '未知'}{conf_str}")
    plus_di = meta.get("plus_di")
    minus_di = meta.get("minus_di")
    adx = meta.get("adx")
    bb_bw = meta.get("bb_bandwidth")
    try:
        p_val = float(plus_di) if plus_di is not None else None
        m_val = float(minus_di) if minus_di is not None else None
    except (TypeError, ValueError):
        p_val, m_val = None, None
    view.home_kpi_force_bar.set_values(p_val, m_val)
    di_parts: list[str] = []
    if adx is not None:
        try:
            di_parts.append(f"ADX {float(adx):.1f}")
        except (TypeError, ValueError):
            pass
    if p_val is not None and m_val is not None:
        di_parts.append(f"+DI {p_val:.1f} / -DI {m_val:.1f}")
    if bb_bw is not None:
        try:
            di_parts.append(f"寬 {float(bb_bw):.1f}%")
        except (TypeError, ValueError):
            pass
    view.home_kpi_regime_sub.setText(" · ".join(di_parts) if di_parts else "ADX / DI 指標未提供")

    rot = mc.get("sector_rotation") if isinstance(mc.get("sector_rotation"), Mapping) else {}
    lead_name = str(rot.get("leading_sector") or (ind_rows[0]["industry_name"] if ind_rows else "")).strip()
    lag_name = str(rot.get("trailing_sector") or (ind_rows[-1]["industry_name"] if ind_rows else "")).strip()
    lead_bp = ind_rows[0]["excess_20d_bp"] if ind_rows else None
    lag_bp = ind_rows[-1]["excess_20d_bp"] if ind_rows else None
    spread_bp = rot.get("rotation_intensity_bp")
    if lead_name:
        lead_pct = f" ({lead_bp/100.0:+.1f}%)" if type(lead_bp) is int else ""
        view.home_kpi_rot_lead.setText(f"▲ {lead_name}{lead_pct}")
    else:
        view.home_kpi_rot_lead.setText("▲ 領先：未知")
    if lag_name:
        lag_pct = f" ({lag_bp/100.0:+.1f}%)" if type(lag_bp) is int else ""
        view.home_kpi_rot_lag.setText(f"▼ {lag_name}{lag_pct}")
    else:
        view.home_kpi_rot_lag.setText("▼ 落後：未知")
    if type(spread_bp) is int:
        view.home_kpi_rot_spread.setText(f"強弱擴散差 {spread_bp:,} bp")
    else:
        view.home_kpi_rot_spread.setText("強弱擴散差：未知")

    bp = breadth.get("breadth_ratio_bp")
    bp_text = f"{bp / 100.0:.1f}%" if type(bp) is int else "未知"
    if daily is not None:
        ratio = (daily.outcome_ready / daily.outcome_total) if daily.outcome_total > 0 else None
        pct_ev = f" ({ratio * 100.0:.1f}%)" if ratio is not None else ""
        view.home_kpi_ev_value.setText(
            f"候補 {daily.candidate_count} 檔 · 已成熟 {daily.outcome_ready}/{daily.outcome_total}"
        )
        view.home_kpi_ev_bar.set_ratio(ratio)
        view.home_kpi_ev_sub.setText(
            f"廣度多方比 {bp_text} · {display_workbench_value(daily.candidate_status)}{pct_ev}"
        )
    else:
        view.home_kpi_ev_value.setText("研究候補：尚未載入")
        view.home_kpi_ev_bar.set_ratio(None)
        view.home_kpi_ev_sub.setText(f"廣度多方比：{bp_text}")

    if bench_close is not None:
        view.home_hero_stats_primary.setText(f"{regime_label or '盤勢'}｜基準收盤 {bench_close}")
    elif regime_label:
        view.home_hero_stats_primary.setText(f"盤勢判定：{regime_label}（基準點位未提供）")
    else:
        view.home_hero_stats_primary.setText("基準／盤勢：未知")
    if daily is not None:
        view.home_hero_stats_secondary.setText(
            f"廣度多方比：{bp_text}\n"
            f"今日研究候補：{daily.candidate_count} 檔（{display_workbench_value(daily.candidate_status)}）\n"
            f"證據追蹤：已成熟 {daily.outcome_ready}／總計 {daily.outcome_total}"
        )
    else:
        view.home_hero_stats_secondary.setText(
            f"廣度多方比：{bp_text}\n今日研究候補與證據追蹤：尚未載入"
        )

    view._render_home_watchlist_preview_card(dashboard)
    view._render_home_theme_highlight_card(view._theme_research_snapshot, dashboard=dashboard)
    view._render_home_alert_rows(dashboard)
    view._sync_home_collapsible_badges(dashboard)
    view._sync_home_next_step_buttons()
    view._sync_home_visual_orientation()


def sync_home_collapsible_badges(
    view: Any, dashboard: WorkbenchDashboardDTO | None
) -> None:
    """更新首頁折疊區標題的狀態徽章摘要。"""

    if dashboard is None:
        view.home_secondary_panel.set_summary_badge("等待資料", "neutral")
        view.home_diagnostics_panel.set_summary_badge("展開查看來源與建議", "neutral")
        view.daily_journey_details_panel.set_summary_badge("尚未載入", "neutral")
        view.advanced_workbench_panel.set_summary_badge("唯讀診斷", "neutral")
        view.warnings_collapsible.set_summary_badge("0 則警告", "neutral")
        return
    daily = dashboard.daily_evidence
    cand_count = int(getattr(daily, "candidate_count", 0) or 0) if daily is not None else 0
    advice = dashboard.advice_dashboard
    rec_count = len(getattr(advice, "recommendations", ()) or ()) if advice is not None else 0
    warn_count = len(dashboard.warnings) + int(view._dashboard_stale)
    ready_count = int(getattr(daily, "outcome_ready", 0) or 0) if daily is not None else 0
    total_ev = int(getattr(daily, "outcome_total", 0) or 0) if daily is not None else 0

    view.home_secondary_panel.set_summary_badge(
        f"候選 {cand_count} 檔" if cand_count else "尚無候選",
        "info" if cand_count else "neutral",
    )
    diag_parts = []
    if rec_count:
        diag_parts.append(f"建議 {rec_count} 檔")
    elif cand_count:
        diag_parts.append(f"候選 {cand_count} 檔")
    if warn_count:
        diag_parts.append(f"警告 {warn_count} 則")
    view.home_diagnostics_panel.set_summary_badge(
        " · ".join(diag_parts) if diag_parts else "唯讀來源與診斷",
        "warning" if warn_count else ("info" if rec_count or cand_count else "neutral"),
    )
    view.daily_journey_details_panel.set_summary_badge(
        f"候選 {cand_count} 檔 · 證據 {ready_count}/{total_ev}",
        "info" if cand_count else "neutral",
    )
    view.advanced_workbench_panel.set_summary_badge(
        f"警告 {warn_count} 則" if warn_count else "唯讀診斷",
        "warning" if warn_count else "neutral",
    )
    view.warnings_collapsible.set_summary_badge(
        f"{warn_count} 則警告" if warn_count else "無警告",
        "warning" if warn_count else "success",
    )


def render_home_breadth_visuals(view: Any, breadth: Mapping[str, Any] | None) -> None:
    """渲染市場廣度堆疊條與圓環圖。"""

    if not isinstance(breadth, Mapping):
        view.home_breadth_donut.hide()
        view.home_breadth_donut.set_counts(None, None, None)
        view.home_breadth_seg_up.hide()
        view.home_breadth_seg_down.hide()
        view.home_breadth_seg_flat.hide()
        view.home_breadth_unknown_label.show()
        view.home_breadth_up_legend.setText("● 上漲家數：未知")
        view.home_breadth_down_legend.setText("● 下跌家數：未知")
        view.home_breadth_flat_legend.setText("● 平盤家數：未知")
        return
    adv = breadth.get("advancing")
    dec = breadth.get("declining")
    unc = breadth.get("unchanged")
    quality = str(breadth.get("quality") or "unknown")
    valid = (
        type(adv) is int
        and adv >= 0
        and type(dec) is int
        and dec >= 0
        and type(unc) is int
        and unc >= 0
        and (adv + dec + unc) > 0
    )
    if not valid:
        view.home_breadth_donut.hide()
        view.home_breadth_donut.set_counts(None, None, None, quality=quality)
        view.home_breadth_seg_up.hide()
        view.home_breadth_seg_down.hide()
        view.home_breadth_seg_flat.hide()
        view.home_breadth_unknown_label.show()
        view.home_breadth_up_legend.setText("● 上漲家數：未知")
        view.home_breadth_down_legend.setText("● 下跌家數：未知")
        view.home_breadth_flat_legend.setText("● 平盤家數：未知")
        return
    view.home_breadth_donut.show()
    total = adv + dec + unc
    adv_pct = adv * 100.0 / total
    dec_pct = dec * 100.0 / total
    unc_pct = unc * 100.0 / total
    view.home_breadth_unknown_label.hide()
    for seg, count, pct, label_text in (
        (view.home_breadth_seg_up, adv, adv_pct, f"漲 {adv_pct:.1f}%"),
        (view.home_breadth_seg_down, dec, dec_pct, f"跌 {dec_pct:.1f}%"),
        (view.home_breadth_seg_flat, unc, unc_pct, f"平 {unc_pct:.1f}%"),
    ):
        if count > 0:
            seg.setVisible(True)
            seg.setText(label_text if pct >= 12.0 else "")
            seg.setToolTip(f"{label_text or f'{pct:.1f}%'}（{count:,} 家）")
            view.home_breadth_bar_layout.setStretchFactor(seg, max(1, count))
        else:
            seg.setVisible(False)
    view.home_breadth_donut.set_counts(adv, dec, unc, quality=quality)
    view.home_breadth_up_legend.setText(f"● 上漲 {adv:,} 家 ({adv_pct:.1f}%)")
    view.home_breadth_down_legend.setText(f"● 下跌 {dec:,} 家 ({dec_pct:.1f}%)")
    view.home_breadth_flat_legend.setText(f"● 平盤 {unc:,} 家 ({unc_pct:.1f}%)")


def render_home_watchlist_preview_card(
    view: Any, dashboard: WorkbenchDashboardDTO | None
) -> None:
    """渲染首頁今日研究候選焦點預覽卡。"""

    view._clear_vbox(view.home_watchlist_rows_layout)
    rows: list[tuple[str, str, str, str, str]] = []
    if dashboard is not None:
        daily = dashboard.daily_evidence
        summary_meta = (
            view._parse_daily_candidate_meta(daily.stock_summary)
            if daily is not None
            else {}
        )
        advice = dashboard.advice_dashboard
        recs = tuple(getattr(advice, "recommendations", ())) if advice is not None else ()
        for item in recs[:5]:
            code = str(getattr(item, "stock_code", "") or getattr(item, "code", "")).strip()
            if not code:
                continue
            meta = summary_meta.get(code, {})
            name = str(getattr(item, "stock_name", "") or meta.get("name") or "").strip()
            ind = meta.get("industry", "")
            score = meta.get("score", "")
            why = getattr(item, "why_reasons", None)
            reason_raw = str(why[0]).strip() if why else meta.get("reason", "")
            short_tags = " · ".join(t.strip() for t in reason_raw.split("、")[:2] if t.strip())
            rows.append((code, name or "研究標的", ind, score, short_tags))
        if not rows and daily is not None:
            status_text = display_workbench_value(daily.candidate_status)
            for code in daily.candidate_symbols[:5]:
                c_str = str(code)
                meta = summary_meta.get(c_str, {})
                rows.append(
                    (
                        c_str,
                        meta.get("name") or "候補",
                        meta.get("industry", ""),
                        meta.get("score", "") or status_text,
                        "",
                    )
                )
        if not rows and isinstance(dashboard.portfolio_watchlist_summary, Mapping):
            trig = dashboard.portfolio_watchlist_summary.get("watchlist_triggers")
            if isinstance(trig, Mapping):
                for t_item in tuple(trig.get("triggers") or ())[:5]:
                    if isinstance(t_item, Mapping):
                        code = str(t_item.get("stock_code") or "").strip()
                        msg = str(
                            t_item.get("trigger_reason") or t_item.get("summary") or "觸發條件"
                        ).strip()
                        if code:
                            rows.append((code, msg, "", str(t_item.get("status") or "觀察"), ""))
    if not rows:
        view.home_watchlist_count_label.setText("暫無摘要")
        view.home_watchlist_rows_container.hide()
        return
    view.home_watchlist_rows_container.show()
    view.home_candidate_preview.hide()
    daily_total = (
        len(dashboard.daily_evidence.candidate_symbols)
        if dashboard is not None and dashboard.daily_evidence is not None
        else 0
    )
    if daily_total > len(rows):
        view.home_watchlist_count_label.setText(f"顯示 {len(rows)} / 共 {daily_total} 檔")
    else:
        view.home_watchlist_count_label.setText(f"顯示 {len(rows)} 檔")
    for code, name_text, ind_text, score_text, signal_text in rows:
        line = QFrame()
        line.setStyleSheet(
            f"background: {MIDNIGHT_ANALYST.surface_1}; border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; "
            "border-radius: 5px;"
        )
        outer_v = QVBoxLayout(line)
        outer_v.setContentsMargins(8, 4, 8, 4)
        outer_v.setSpacing(1)
        rl = QHBoxLayout()
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        c_lbl = QLabel(code)
        c_lbl.setMinimumWidth(42)
        c_lbl.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.accent}; font-size: 9.2pt; font-weight: 800; border: none;"
        )
        n_lbl = QLabel(name_text)
        n_lbl.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 9pt; font-weight: 700; border: none;"
        )
        rl.addWidget(c_lbl)
        rl.addWidget(n_lbl, 1)
        if ind_text:
            ind_pill = QLabel(ind_text)
            ind_pill.setStyleSheet(
                f"background: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; "
                f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: 4px; "
                "padding: 1px 5px; font-size: 7.8pt; font-weight: 600;"
            )
            rl.addWidget(ind_pill)
        if score_text:
            is_numeric_score = bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", score_text))
            badge_txt = f"{score_text} 分" if is_numeric_score else score_text
            s_lbl = QLabel(badge_txt)
            s_lbl.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            s_lbl.setMinimumWidth(46)
            s_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.status_info}; font-size: 8.5pt; font-weight: 800; border: none;"
            )
            rl.addWidget(s_lbl)
        outer_v.addLayout(rl)
        if signal_text:
            sig_lbl = QLabel(signal_text)
            sig_lbl.setWordWrap(True)
            sig_lbl.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_muted}; font-size: 7.8pt; border: none;"
            )
            outer_v.addWidget(sig_lbl)
        view.home_watchlist_rows_layout.addWidget(line)
    view.home_watchlist_rows_layout.addStretch()
