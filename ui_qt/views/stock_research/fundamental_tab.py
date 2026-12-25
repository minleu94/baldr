"""個股研究報告「基本面／營收財報」分頁建構器（無 View 反向依賴）。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from app_module.stock_research_report_dtos import StockResearchReportDTO
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.views.stock_research.formatters import (
    _comparison_value_text,
    _fundamental_basis_tooltip,
    _fundamental_missing_source_notices,
    _latest_monthly_revenue_observation,
    _metric_text,
)
from ui_qt.views.stock_research.tab_primitives import (
    add_table,
    missing_panel,
    wrapped_label,
)
from ui_qt.widgets.stock_research_deep_visuals import FundamentalDeepDashboardWidget
from ui_qt.widgets.stock_research_tab_cards import (
    FundamentalPairedComparisonCard,
    FundamentalSummaryStrip,
)
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel


def render_fundamental_tab(
    layout: QVBoxLayout,
    report: StockResearchReportDTO,
    *,
    parent: QWidget,
    saved_snapshot_only: bool,
    saved_projection_snapshot: object,
    service: object,
    heading_widget: QWidget | None = None,
) -> None:
    """渲染基本面／營收財報分頁內容。"""

    if heading_widget is not None:
        layout.addWidget(heading_widget)
    monthly_dates = sorted(
        {
            item.available_at or item.announced_date
            for item in report.fundamentals
            if item.kind == "monthly_revenue" and (item.available_at or item.announced_date)
        }
    )
    quarterly_dates = sorted(
        {
            item.available_at or item.announced_date
            for item in report.fundamentals
            if item.kind not in {"monthly_revenue", "valuation", "valuation_metric"}
            and (item.available_at or item.announced_date)
        }
    )
    valuation_dates = sorted(
        {
            item.available_at or item.announced_date
            for item in report.fundamentals
            if item.kind in {"valuation", "valuation_metric"}
            and (item.available_at or item.announced_date)
        }
    )
    cadence_banner = QFrame(parent)
    cadence_banner.setObjectName("fundamentalCadenceBanner")
    cadence_banner.setStyleSheet(
        f"QFrame#fundamentalCadenceBanner {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border}; border-radius: {MIDNIGHT_ANALYST.radius_sm}px; }}"
    )
    cadence_layout = QHBoxLayout(cadence_banner)
    cadence_layout.setContentsMargins(10, 5, 10, 5)
    cadence_text = (
        f"資料頻率與可得日分離｜"
        f"月頻（月營收 available_date）：{monthly_dates[-1] if monthly_dates else '未知'}｜"
        f"季頻（財報 available_date）：{quarterly_dates[-1] if quarterly_dates else '未知'}｜"
        f"估值基準（available_date）：{valuation_dates[-1] if valuation_dates else '未知'}"
    )
    cadence_label = wrapped_label(cadence_text)
    cadence_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 9pt; border: none;"
    )
    cadence_layout.addWidget(cadence_label)
    layout.addWidget(cadence_banner)
    for message in _fundamental_missing_source_notices(report.sources):
        layout.addWidget(wrapped_label(message))

    valuations = tuple(
        item for item in report.fundamentals if item.kind in {"valuation", "valuation_metric"}
    )
    sql_monthly_rows: tuple[dict[str, object], ...] = ()
    sql_statement_rows: tuple[dict[str, object], ...] = ()
    sql_valuation_rows: tuple[dict[str, object], ...] = ()
    hist_reader = getattr(service, "_read_fundamentals_history_candidate_unqualified", None)
    if (
        not saved_snapshot_only
        and saved_projection_snapshot is None
        and callable(hist_reader)
        and getattr(report, "stock_code", "")
    ):
        try:
            as_of = report.as_of or None
            hist = hist_reader(report.stock_code, as_of_date=as_of)
            if isinstance(hist, dict):
                sql_monthly_rows = tuple(hist.get("monthly_revenues", ()) or ())
                sql_statement_rows = tuple(hist.get("statement_items", ()) or ())
                sql_valuation_rows = tuple(hist.get("valuation_metrics", ()) or ())
        except Exception:  # noqa: BLE001
            pass

    if report.fundamentals or sql_monthly_rows or sql_statement_rows or sql_valuation_rows:
        try:
            dashboard = FundamentalDeepDashboardWidget(
                fundamentals=report.fundamentals,
                valuations=valuations,
                sql_monthly_rows=sql_monthly_rows,
                sql_statement_rows=sql_statement_rows,
                sql_valuation_rows=sql_valuation_rows,
                as_of=report.as_of,
                parent=parent,
            )
            layout.addWidget(dashboard)
        except Exception:  # noqa: BLE001
            layout.addWidget(wrapped_label("基本面圖卡暫時無法顯示；下方仍保留報告原表。"))
    else:
        latest_rev, rev_ambiguous = _latest_monthly_revenue_observation(report.fundamentals)
        layout.addWidget(
            FundamentalSummaryStrip(
                latest_revenue=latest_rev,
                revenue_text=_metric_text(latest_rev) if latest_rev is not None else "目前缺件",
                revenue_ambiguous=rev_ambiguous,
                comparisons=report.fundamental_comparisons,
                valuations=valuations,
                comparison_value_fn=_comparison_value_text,
                parent=parent,
            )
        )

    total_raw = len(sql_monthly_rows) + len(sql_statement_rows)
    if total_raw > 0:
        raw_panel = CollapsibleSectionPanel(
            f"▸ 展開核對原始明細表（共 {total_raw} 筆）",
            collapsed=True,
            parent=parent,
        )
        raw_panel.setObjectName("fundamentalRawDetailsPanel")
        raw_panel_populated = {"done": False}

        def _on_raw_panel_toggled(
            checked: bool,
            btn=raw_panel.toggle_button,
            n=total_raw,
            _panel=raw_panel,
            _m_rows=sql_monthly_rows,
            _s_rows=sql_statement_rows,
            _state=raw_panel_populated,
        ) -> None:
            btn.setText(f"{'▾ 收合' if checked else '▸ 展開'}核對原始明細表（共 {n} 筆）")
            if checked and not _state["done"]:
                _state["done"] = True
                if _m_rows:
                    _panel.content_layout.addWidget(
                        wrapped_label(
                            "月營收歷史候補原值：單位、來源及期間基礎未由此查詢核實；不納入回測口徑。"
                        )
                    )
                    tbl_m = add_table(
                        _panel.content_layout,
                        ("月份", "原值（單位未核）", "來源", "版本", "品質", "可得日"),
                        tuple(
                            (
                                str(row.get("period") or "—"),
                                f"{float(row['revenue']):,.0f}"
                                if isinstance(row.get("revenue"), (int, float))
                                else str(
                                    row.get("revenue") if row.get("revenue") is not None else "未知"
                                ),
                                str(row.get("source") or "未知"),
                                str(row.get("source_version") or "未知"),
                                str(row.get("quality") or "未知"),
                                str(row.get("available_date") or "未知"),
                            )
                            for row in _m_rows
                        ),
                        240,
                        object_name="fundamentalCandidateMonthlyTable",
                        numeric_columns=(1,),
                    )
                    tbl_m.verticalHeader().setVisible(False)
                if _s_rows:
                    _panel.content_layout.addWidget(
                        wrapped_label(
                            "財報歷史候補原值：來源單位與期間基礎未由此查詢核實；僅供核對。"
                        )
                    )
                    tbl_s = add_table(
                        _panel.content_layout,
                        ("期間", "項目", "原值（單位未核）", "來源", "品質", "可得日"),
                        tuple(
                            (
                                str(row.get("period") or "未知"),
                                str(row.get("item_name") or "未知"),
                                f"{float(row['value']):,.2f}"
                                if isinstance(row.get("value"), (int, float))
                                else str(
                                    row.get("value") if row.get("value") is not None else "未知"
                                ),
                                str(row.get("source") or "未知"),
                                str(row.get("quality") or "未知"),
                                str(row.get("available_date") or "未知"),
                            )
                            for row in _s_rows
                        ),
                        240,
                        object_name="fundamentalCandidateStatementTable",
                        numeric_columns=(2,),
                    )
                    tbl_s.verticalHeader().setVisible(False)

        raw_panel.toggle_button.toggled.connect(_on_raw_panel_toggled)
        layout.addWidget(raw_panel)

    represented: set[tuple[str, str, str, str]] = set()
    if report.fundamental_comparisons:
        comparisons = report.fundamental_comparisons
        layout.addWidget(
            FundamentalPairedComparisonCard(
                comparisons,
                comparison_value_fn=_comparison_value_text,
                parent=parent,
            )
        )
        represented = {
            (
                item.current_source_id,
                item.current_source_version,
                item.metric_name,
                item.current_period,
            )
            for item in comparisons
        }

    source_details = QWidget()
    source_details.setObjectName("fundamentalSourceDetails")
    source_layout = QVBoxLayout(source_details)
    source_layout.setContentsMargins(0, 0, 0, 0)
    for source in report.sources:
        if source.source_id.startswith(
            (
                "official.twse.operating_summary.",
                "official.issuer.financial_comparison.",
                "official.issuer.quanta.monthly_sales.",
            )
        ):
            source_layout.addWidget(wrapped_label("\n".join((source.source_label, *source.limitations))))
            if source.status == "unavailable":
                layout.addWidget(
                    wrapped_label(f"{source.source_label}：缺少已核原件；不以月營收替代半年財報。")
                )
    source_toggle = QToolButton()
    source_toggle.setObjectName("fundamentalSourceDetailsToggle")
    source_toggle.setText("來源、單位與使用限制（展開）")
    source_toggle.setCheckable(True)
    source_toggle.toggled.connect(source_details.setVisible)
    if source_layout.count() == 0:
        source_toggle.hide()
    source_details.hide()
    if not report.fundamentals:
        layout.addWidget(missing_panel("沒有可用的公告／可得日基本面 row；不補零。"))
        layout.addWidget(source_toggle)
        layout.addWidget(source_details)
        layout.addStretch()
        return

    remaining = tuple(
        item
        for item in report.fundamentals
        if (item.source_id, item.source_version, item.metric_name, item.period) not in represented
    )
    monthly = tuple(item for item in remaining if item.kind == "monthly_revenue")

    def add_monthly_table(target: QVBoxLayout) -> None:
        add_table(
            target,
            ("項目", "值／原披露單位", "期間", "公告日", "資料可得時間"),
            tuple(
                (
                    item.label,
                    _metric_text(item),
                    item.period or "—",
                    item.announced_date or "缺公告時間",
                    item.available_at or "—",
                )
                for item in monthly
            ),
            240,
            tooltips=tuple(tuple(_fundamental_basis_tooltip(item) for _ in range(5)) for item in monthly),
            object_name="fundamentalMonthlyRevenueTable",
            balanced_columns=True,
            numeric_columns=(1,),
        )

    if 0 < len(monthly) <= 12:
        values = QVBoxLayout()
        add_monthly_table(values)
        layout.insertLayout(0, values)
    elif monthly:
        monthly_table_details = QWidget()
        monthly_table_details.setObjectName("fundamentalMonthlyRevenueTableDetails")
        monthly_table_layout = QVBoxLayout(monthly_table_details)
        monthly_table_layout.setContentsMargins(0, 0, 0, 0)
        monthly_table_toggle = QToolButton()
        monthly_table_toggle.setObjectName("fundamentalMonthlyRevenueTableToggle")
        monthly_table_toggle.setCheckable(True)
        monthly_table_toggle.setAccessibleName("展開逐筆月營收原值與來源明細")
        monthly_table_toggle.setToolTip(
            "表格保留原報告的值、期間與可得時間；欄位提示可核對資料日、品質與來源。"
        )
        monthly_populated = {"done": False}

        def update_monthly_table_toggle(
            expanded: bool,
            _m=monthly,
            _lay=monthly_table_layout,
            _det=monthly_table_details,
            _state=monthly_populated,
        ) -> None:
            action = "收合" if expanded else "展開"
            monthly_table_toggle.setText(f"{action}逐筆月營收原值與來源明細（{len(_m)} 筆）")
            monthly_table_toggle.setAccessibleName(f"{action}逐筆月營收原值與來源明細")
            if expanded and not _state["done"]:
                _state["done"] = True
                add_monthly_table(_lay)
            _det.setVisible(expanded)

        monthly_table_toggle.toggled.connect(update_monthly_table_toggle)
        update_monthly_table_toggle(False)
        layout.addWidget(monthly_table_toggle)
        layout.addWidget(monthly_table_details)

    remaining = tuple(item for item in remaining if item.kind != "monthly_revenue")
    rows = tuple(
        (
            {
                "monthly_revenue": "月營收",
                "statement_item": "財報項目",
                "valuation": "估值",
                "valuation_metric": "估值",
            }.get(item.kind, item.kind),
            item.label,
            item.period or "—",
            item.as_of_date or "—",
            item.announced_date or ("缺公告時間" if item.kind == "monthly_revenue" else "—"),
            item.available_at or "—",
            _metric_text(item),
            item.quality,
            item.source_version or "—",
        )
        for item in remaining
    )
    value_tooltips = tuple(
        tuple(_fundamental_basis_tooltip(item) if column in {6, 7, 8} else "" for column in range(9))
        for item in remaining
    )
    raw_drawer = CollapsibleSectionPanel(
        f"展開完整財報原表、可得時間與口徑稽核（{len(rows)} 筆）",
        collapsed=True,
    )
    raw_drawer.setObjectName("fundamentalRawDetailsDrawer")
    raw_drawer_populated = {"done": False}

    def _populate_raw_drawer(
        expanded: bool,
        _drawer: CollapsibleSectionPanel = raw_drawer,
        _state: dict[str, bool] = raw_drawer_populated,
        _report: StockResearchReportDTO = report,
        _rows: tuple[tuple[str, ...], ...] = rows,
        _tips: tuple[tuple[str, ...], ...] = value_tooltips,
        _src_toggle: QToolButton = source_toggle,
        _src_details: QWidget = source_details,
    ) -> None:
        if not expanded or _state["done"]:
            return
        _state["done"] = True
        if _report.fundamental_comparisons:
            first = _report.fundamental_comparisons[0]
            comparison_rows = tuple(
                (
                    item.label,
                    _comparison_value_text(item.current_value, item.value_unit),
                    _comparison_value_text(item.prior_value, item.value_unit),
                    _comparison_value_text(item.change_value, item.change_unit),
                )
                for item in _report.fundamental_comparisons
            )
            comparison_tips = tuple(
                tuple(item.note for _ in range(4)) for item in _report.fundamental_comparisons
            )
            add_table(
                _drawer.content_layout,
                ("項目", first.current_period, first.prior_period, "同比變化"),
                comparison_rows,
                200,
                tooltips=comparison_tips,
            )
        if _rows:
            add_table(
                _drawer.content_layout,
                ("類型", "項目", "期間", "資料日", "公告日", "資料可得時間", "值", "品質", "版本"),
                _rows,
                360,
                tooltips=_tips,
            )
        _drawer.content_layout.addWidget(_src_toggle)
        _drawer.content_layout.addWidget(_src_details)
        _drawer.content_layout.addWidget(
            wrapped_label(
                "已核單位的金額才顯示幣別及原披露單位；百萬元整數不表示個位元精度。來源單位未核或金額無法解析時，值欄明示不可用，原件仍保留。"
                "值欄提示說明期間基礎、基礎核實與特徵彙總資格。"
                + (
                    "具名比較只依其已核來源方法計算，不授其他累計、策略或聚合特徵資格。"
                    if _report.fundamental_comparisons
                    else "未核實或不具彙總資格時，不推算累計或比率。"
                )
                + "目前查閱含已實際觀測的官方快照；歷史日期查詢只使用符合可得日限制的資料。"
                "現況快照沒有原公告日，不作歷史回測證據；各項資料日期可能不同。"
            )
        )

    raw_drawer.toggle_button.toggled.connect(_populate_raw_drawer)
    layout.addWidget(raw_drawer)
    layout.addStretch()
