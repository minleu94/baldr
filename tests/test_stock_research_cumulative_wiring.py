"""回歸測試：個股研究基本面現況表分 kind 查詢、月營收跨源累計、估值接線與 YTD 推算單季。"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import sqlite3
from types import SimpleNamespace
from pathlib import Path

from app_module.stock_research_report_dtos import StockFundamentalObservationDTO
from app_module.stock_research_report_service import StockResearchReportReadService
from data_module.current_fundamental_snapshots import (
    ensure_current_observation_schema,
    insert_observations,
)
from ui_qt.widgets.stock_research_deep_visuals import (
    FundamentalDeepDashboardWidget,
    _valuation_summary,
    extract_profitability_series,
    extract_valuation_history_series,
)


def test_current_observations_split_by_kind_prevents_statement_crowding(tmp_path: Path) -> None:
    """當個股季報項目超過 500 筆時，月營收與估值不應被 LIMIT 500 擠出。"""
    db_file = tmp_path / "twstock.db"
    conn = sqlite3.connect(db_file)
    try:
        ensure_current_observation_schema(conn)
        rows: list[dict[str, str]] = []
        observed = "2026-12-14T02:00:00+00:00"
        # 寫入 520 筆 2026-Q3 季報項目（ASCII 排序 '2026-Q3' > '2026-11' 與 '2026-12-07'）
        for idx in range(520):
            rows.append({
                "stock_code": "2330",
                "kind": "statement_item",
                "period": "2026-Q3",
                "as_of_date": "2026-09-30",
                "item_code": f"income_statement:item_{idx:03d}",
                "item_name": f"income_statement:年初累計:項目{idx:03d}",
                "value": "1000",
                "unit": "TWD",
                "observed_at": observed,
                "source": "mops.current_statement_html.income",
                "source_version": "mops-current-statement-html.v3:twse:income:sha256:" + ("a" * 64) + f":captured_at:{observed}",
                "market": "twse",
                "period_basis": "year_to_date_cumulative",
                "basis_verified": "1",
                "aggregate_feature_eligible": "0",
                "source_available_at": observed,
            })
        rows.append({
            "stock_code": "2330",
            "kind": "monthly_revenue",
            "period": "2026-11",
            "as_of_date": "2026-11-30",
            "item_code": "revenue",
            "item_name": "當月營收",
            "value": "300000000000",
            "unit": "TWD",
            "observed_at": observed,
            "source": "mops.monthly_revenue_static_snapshot",
            "source_version": "mops-static-twse-2026-11-sha256-" + ("b" * 16),
            "market": "twse",
            "period_basis": "monthly_flow",
            "basis_verified": "0",
            "aggregate_feature_eligible": "0",
            "source_available_at": observed,
        })
        rows.append({
            "stock_code": "2330",
            "kind": "valuation_metric",
            "period": "2026-12-07",
            "as_of_date": "2026-12-07",
            "item_code": "pe",
            "item_name": "本益比",
            "value": "24.5",
            "unit": "ratio",
            "observed_at": observed,
            "source": "twse.openapi.bwibbu_all",
            "source_version": "twse.openapi.bwibbu_all:2026-12-07:sha256:" + ("c" * 64),
            "market": "twse",
            "period_basis": "period_end",
            "basis_verified": "0",
            "aggregate_feature_eligible": "0",
            "source_available_at": observed,
        })
        insert_observations(conn, rows)
        conn.commit()
    finally:
        conn.close()

    from zoneinfo import ZoneInfo

    cfg = SimpleNamespace(db_file=db_file, output_root=None)
    svc = StockResearchReportReadService(
        cfg,
        clock=lambda: datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc),
    )
    taipei_today = datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc).astimezone(ZoneInfo("Asia/Taipei")).date()
    with svc._open_read_session():
        observations, _sources, _industry = svc._read_fundamentals(
            "2330",
            taipei_today,
            include_current=True,
        )
    kinds = {item.kind for item in observations}
    assert "monthly_revenue" in kinds
    assert "valuation_metric" in kinds
    assert "statement_item" in kinds


def test_valuation_metric_kind_wired_to_history_and_summary() -> None:
    """fundamental_current_observations 的 valuation_metric 應能進入估值歷史圖與摘要。"""
    dtos = tuple(
        StockFundamentalObservationDTO(
            kind="valuation_metric",
            label="本益比",
            metric_name="pe",
            period=f"2026-12-0{day}",
            as_of_date=f"2026-12-0{day}",
            available_at=f"2026-12-0{day}T12:00:00+00:00",
            observed_at=f"2026-12-0{day}T12:00:00+00:00",
            value=Decimal(f"{20 + day}.5"),
            unit="ratio",
            source_id="sqlite.fundamental_current_observations",
            source_version=f"twse.openapi.bwibbu_all:2026-12-0{day}:sha256:" + ("d" * 64),
            quality="degraded",
            period_basis="period_end",
            basis_verified=False,
        )
        for day in (1, 2, 3, 4, 5)
    )
    pts, lbl = extract_valuation_history_series(dtos, (), as_of="2026-12-14", include_unverified=True)
    assert lbl == "本益比 PE"
    assert len(pts) == 5
    summary, excluded = _valuation_summary(dtos, "2026-12-14")
    assert excluded == 0
    assert "25.50 倍｜資料日 2026-12-05" in summary[0][1]


def test_consecutive_mops_ytd_derives_single_quarter_margins_and_eps() -> None:
    """連續同版 MOPS HTML v3 年初累計季報，趨勢模式應能同時推算單季三率與 EPS。"""
    ver_q1 = "mops-current-statement-html.v3:twse:income:sha256:" + ("1" * 64) + ":captured_at:2026-12-14T00:00:00+00:00"
    ver_q2 = "mops-current-statement-html.v3:twse:income:sha256:" + ("2" * 64) + ":captured_at:2026-12-14T00:00:00+00:00"

    def _row(period: str, ver: str, name: str, val: str, unit: str = "TWD") -> StockFundamentalObservationDTO:
        return StockFundamentalObservationDTO(
            kind="statement_item",
            label=f"income_statement:年初累計:{name}",
            metric_name=f"income_statement:年初累計:{name}",
            period=period,
            as_of_date="2026-03-31" if period.endswith("Q1") else "2026-06-30",
            available_at="2026-08-15T00:00:00+00:00",
            observed_at="2026-12-14T00:00:00+00:00",
            value=Decimal(val),
            unit=unit,
            source_id="sqlite.fundamental_current_observations",
            source_version=ver,
            quality="observed",
            period_basis="year_to_date_cumulative",
            basis_verified=True,
        )

    rows = (
        _row("2026-Q1", ver_q1, "營業收入", "1000"),
        _row("2026-Q1", ver_q1, "營業毛利（毛損）淨額", "400"),
        _row("2026-Q1", ver_q1, "營業利益（損失）", "300"),
        _row("2026-Q1", ver_q1, "本期淨利（淨損）", "200"),
        _row("2026-Q1", ver_q1, "基本每股盈餘（元）", "2.00", "TWD/share"),
        _row("2026-Q2", ver_q2, "營業收入", "3000"),
        _row("2026-Q2", ver_q2, "營業毛利（毛損）淨額", "1400"),
        _row("2026-Q2", ver_q2, "營業利益（損失）", "1100"),
        _row("2026-Q2", ver_q2, "本期淨利（淨損）", "800"),
        _row("2026-Q2", ver_q2, "基本每股盈餘（元）", "8.00", "TWD/share"),
    )
    strict = extract_profitability_series(rows, (), as_of="2026-12-14", include_unverified=False)
    assert all(p.period_basis == "year_to_date_cumulative" for p in strict)

    trend = extract_profitability_series(rows, (), as_of="2026-12-14", include_unverified=True)
    q_pts = {p.period: p for p in trend if p.period_basis == "quarterly"}
    assert "2026-Q1" in q_pts and "2026-Q2" in q_pts
    # Q2 單季：rev=2000, gp=1000 -> gm=50%, op=800 -> om=40%, net=600 -> nm=30%, eps=6.00
    assert q_pts["2026-Q2"].gross_margin == Decimal("50")
    assert q_pts["2026-Q2"].operating_margin == Decimal("40")
    assert q_pts["2026-Q2"].net_margin == Decimal("30")
    assert q_pts["2026-Q2"].eps == Decimal("6.00")


def test_dashboard_kpi2_stitched_12m_revenue_and_strict_toggle() -> None:
    """趨勢模式應顯示跨源拼接近 12 月累計營收，取消勾選後退回嚴格未提供。"""
    from PySide6.QtWidgets import QApplication, QFrame, QLabel

    _app = QApplication.instance() or QApplication([])
    verified_rows = tuple(
        StockFundamentalObservationDTO(
            kind="monthly_revenue",
            label="當月營收",
            metric_name="revenue",
            period=f"2026-{m:02d}",
            as_of_date=f"2026-{m:02d}-28",
            available_at=f"2026-{m:02d}-28",
            observed_at="2026-12-14T00:00:00+00:00",
            value=Decimal("100000000"),
            unit="TWD",
            source_id="sqlite.fundamental_current_observations",
            source_version="v1",
            quality="observed",
            period_basis="monthly_flow",
            basis_verified=True,
        )
        for m in range(7, 12)
    )
    sql_rows = tuple(
        {
            "period": p,
            "revenue": 100000,
            "unit": "千元",
            "source": "mops.monthly_revenue_static_snapshot",
            "source_version": "legacy",
            "quality": "observed",
            "available_date": "2026-06-30",
        }
        for p in ("2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06")
    )
    widget = FundamentalDeepDashboardWidget(
        fundamentals=verified_rows,
        valuations=(),
        sql_monthly_rows=sql_rows,
        as_of="2026-12-14",
    )
    try:
        card = widget.findChild(QFrame, "fundamentalKpiCumRev")
        assert card is not None
        texts_trend = [lbl.text() for lbl in card.findChildren(QLabel)]
        assert any("12.0 億" in t for t in texts_trend)
        assert any("跨源拼接" in t for t in texts_trend)

        widget.unverified_toggle.setChecked(False)
        texts_strict = [lbl.text() for lbl in card.findChildren(QLabel)]
        assert any("5.0 億" in t for t in texts_strict)
    finally:
        widget.close()


def test_profitability_chart_tooltip_groups_periods_and_hides_sha256() -> None:
    """獲利能力圖表 tooltip 應分組彙整期別並精簡長 sha256／captured_at 來源字串。"""
    from PySide6.QtWidgets import QApplication
    from ui_qt.widgets.stock_research_deep_visuals import ProfitabilityChartWidget, ProfitabilityPoint

    _app = QApplication.instance() or QApplication([])
    mops_ver = (
        "mops-current-statement-html.v3:twse:income:sha256:"
        + ("a" * 64)
        + ":captured_at:2026-12-14T22:18:10+00:00"
    )
    points = (
        ProfitabilityPoint(
            "2023-Q4", "歷季財報", Decimal("5.0"), Decimal("3.0"), Decimal("2.5"), Decimal("3.8"),
            source_id="financial_data.income_statement_csv", source_version="", period_basis="quarterly",
            verified=False,
        ),
        ProfitabilityPoint(
            "2024-Q1", "推算單季", Decimal("6.0"), Decimal("3.5"), Decimal("3.0"), Decimal("3.5"),
            source_id="sqlite.fundamental_current_observations", source_version=mops_ver, period_basis="quarterly",
            verified=False,
        ),
        ProfitabilityPoint(
            "2026-Q3", "推算單季", Decimal("6.1"), Decimal("3.8"), Decimal("3.1"), Decimal("5.5"),
            source_id="sqlite.fundamental_current_observations", source_version=mops_ver, period_basis="quarterly",
            verified=False,
        ),
    )
    chart = ProfitabilityChartWidget(points)
    try:
        tip = chart.toolTip()
        assert "sha256" not in tip
        assert "captured_at" not in tip
        assert "2023-Q4｜歷史損益表 CSV（歷季財報）" in tip
        assert "2024-Q1～2026-Q3｜MOPS 現況財報（推算單季）" in tip
        assert len(tip.splitlines()) == 3
    finally:
        chart.close()
