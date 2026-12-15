"""P2-A（回測圖表單圖按需建立、同資料版本免重繪、隱藏延遲渲染、快速切換與回退）回歸測試。"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from data_module.config import TWStockConfig
from ui_qt.views.backtest_view import BacktestView


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def _make_view(tmp_path: Path) -> BacktestView:
    config = TWStockConfig(
        data_root=tmp_path / "data",
        output_root=tmp_path / "output",
    )
    return BacktestView(
        backtest_service=SimpleNamespace(config=config),
        config=config,
        defer_initial_history_load=True,
    )


def _sample_series(points: int = 40, offset: float = 0.0) -> tuple[pd.Series, pd.Series]:
    dates = pd.date_range("2025-01-02", periods=points, freq="B")
    equity = pd.Series([1_000_000.0 + offset + i * 1000.0 for i in range(points)], index=dates)
    peak = equity.cummax()
    dd = (equity - peak) / peak
    return equity, dd


def test_p2a_creates_only_visible_chart_and_lazily_creates_subtabs(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path)
    panel = view.result_panel
    view.show()
    qapp.processEvents()

    equity, dd = _sample_series(40)
    panel.queue_chart_plot("equity_chart", equity)
    panel.queue_chart_plot("drawdown_chart", dd)
    panel.queue_chart_plot("return_hist", [0.01, -0.02, 0.03])
    panel.queue_chart_plot("holding_hist", [5, 10, 15])
    assert len(panel._chart_widgets) == 0

    # 首次開啟圖表頁：只建立當前可見的 equity_chart
    panel.focus_result_tab("charts")
    qapp.processEvents()
    assert set(panel._chart_widgets.keys()) == {"equity_chart"}
    assert "equity_chart" not in panel._pending_chart_plots
    assert "drawdown_chart" in panel._pending_chart_plots

    # 切至回撤曲線子頁：才按需建立 drawdown_chart 並回放待繪資料
    panel.chart_tabs.setCurrentIndex(1)
    qapp.processEvents()
    assert set(panel._chart_widgets.keys()) == {"equity_chart", "drawdown_chart"}
    assert "drawdown_chart" not in panel._pending_chart_plots
    assert "return_hist" in panel._pending_chart_plots

    view.begin_shutdown()
    view.close()


def test_p2a_same_version_skips_redraw_and_hidden_chart_defers_plot(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path)
    panel = view.result_panel
    view.show()
    qapp.processEvents()

    equity_v1, dd_v1 = _sample_series(40, offset=0.0)
    panel.queue_chart_plot("equity_chart", equity_v1)
    panel.focus_result_tab("charts")
    qapp.processEvents()

    # 包裝 equity_chart.plot 計數
    calls = {"equity": 0}
    orig_plot = panel._chart_widgets["equity_chart"].plot

    def _counted(*args: Any, **kwargs: Any) -> Any:
        calls["equity"] += 1
        return orig_plot(*args, **kwargs)

    panel._chart_widgets["equity_chart"].plot = _counted

    # 1) 同資料版本重複送入 -> 0 次重繪
    panel.queue_chart_plot("equity_chart", equity_v1)
    qapp.processEvents()
    assert calls["equity"] == 0

    # 2) 切到摘要頁（隱藏圖表）並送入新版資料 -> 0 次立即繪製，暫存待繪
    panel.focus_result_tab("summary")
    qapp.processEvents()
    equity_v2, _ = _sample_series(40, offset=5000.0)
    panel.queue_chart_plot("equity_chart", equity_v2)
    qapp.processEvents()
    assert calls["equity"] == 0
    assert "equity_chart" in panel._pending_chart_plots

    # 3) 切回圖表頁 -> 立即繪製新版資料（恰 1 次）
    panel.focus_result_tab("charts")
    qapp.processEvents()
    assert calls["equity"] == 1
    assert "equity_chart" not in panel._pending_chart_plots

    # 4) invalidate 後即使送回同資料版本，仍應重繪
    panel.invalidate_current_chart_result("等待新結果")
    panel.queue_chart_plot("equity_chart", equity_v2)
    qapp.processEvents()
    assert calls["equity"] == 2

    view.begin_shutdown()
    view.close()


def test_p2a_portfolio_charts_lazy_and_rapid_switch_no_instance_leak(
    qapp: QApplication, tmp_path: Path
) -> None:
    view = _make_view(tmp_path)
    panel = view.result_panel
    view.show()
    qapp.processEvents()

    equity, dd = _sample_series(30)
    panel.queue_portfolio_chart_plot("portfolio_equity_chart", equity)
    panel.queue_portfolio_chart_plot("portfolio_drawdown_chart", dd)

    panel.focus_result_tab("recommendation")
    qapp.processEvents()
    assert set(panel._portfolio_chart_widgets.keys()) == {"portfolio_equity_chart"}

    # 快速連續切換 15 次，實例數絕不膨脹
    for i in range(15):
        panel.focus_result_tab("charts")
        panel.chart_tabs.setCurrentIndex(i % 4)
        panel.focus_result_tab("recommendation")
        panel.portfolio_chart_tabs.setCurrentIndex(i % 2)
        panel.focus_result_tab("summary")
    qapp.processEvents()

    assert len(panel._chart_widgets) == 4
    assert len(panel._portfolio_chart_widgets) == 2

    view.begin_shutdown()
    view.close()


def test_p2a_eager_rollback_env_creates_all_charts_immediately(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BALDR_BACKTEST_EAGER_CHARTS", "1")
    view = _make_view(tmp_path)
    panel = view.result_panel
    view.show()
    qapp.processEvents()

    panel.focus_result_tab("charts")
    qapp.processEvents()
    assert len(panel._chart_widgets) == 4

    panel.focus_result_tab("recommendation")
    qapp.processEvents()
    assert len(panel._portfolio_chart_widgets) == 2

    view.begin_shutdown()
    view.close()


def test_p2a_heatmap_summary_preview_and_original_equity_gate_and_dedup(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from decimal import Decimal
    from ui_qt.widgets.backtest_outcome_summary import OriginalEquityPreview

    view = _make_view(tmp_path)
    panel = view.result_panel
    view.show()
    qapp.processEvents()

    equity, _dd = _sample_series(45)
    heatmap_calls = {"count": 0}
    orig_hm_set = panel.monthly_heatmap.set_equity_series

    def _count_hm(series: Any) -> None:
        heatmap_calls["count"] += 1
        orig_hm_set(series)

    panel.monthly_heatmap.set_equity_series = _count_hm  # type: ignore[method-assign]
    panel.focus_result_tab("summary")
    qapp.processEvents()
    panel.update_monthly_heatmap(equity)
    assert heatmap_calls["count"] == 0
    assert panel._monthly_heatmap_dirty is True

    panel.focus_result_tab("charts")
    qapp.processEvents()
    assert heatmap_calls["count"] == 1
    assert panel._monthly_heatmap_dirty is False

    # 同資料版本再呼 summary_equity_preview 不重複重建
    panel.focus_result_tab("summary")
    qapp.processEvents()
    panel.update_summary_equity_preview(equity)
    first_series = panel.summary_equity_preview._series
    panel.update_summary_equity_preview(equity)
    assert panel.summary_equity_preview._series is first_series

    # OriginalEquityPreview 同點列略過 update()
    preview = OriginalEquityPreview(view)
    upd_calls = {"count": 0}
    orig_upd = preview.update
    preview.update = lambda *a, **kw: (upd_calls.__setitem__("count", upd_calls["count"] + 1), orig_upd(*a, **kw))[1]  # type: ignore[method-assign]
    pts = (("2025-01-02", Decimal("100")), ("2025-01-03", Decimal("105")))
    preview.set_points(pts)
    preview.set_points(pts)
    assert upd_calls["count"] == 1

    view.begin_shutdown()
    view.close()


def test_p2a_sql_widgets_defer_init_and_offload_to_worker(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time
    from decimal import Decimal
    from ui_qt.widgets.outcomes_stats_panel import OutcomesStatsPanel, OutcomesStatsSummary
    from ui_qt.widgets.regime_breadth_strip import RegimeBreadthStripWidget, RegimeBreadthPoint
    from ui_qt.widgets.industry_rotation_chart import IndustryRotationChartWidget, IndustryRotationItem

    outcomes_calls = {"count": 0}
    regime_calls = {"count": 0}
    ind_calls = {"count": 0}

    def _fake_outcomes(*_a: Any, **_kw: Any) -> OutcomesStatsSummary:
        outcomes_calls["count"] += 1
        return OutcomesStatsSummary(12, 3, Decimal("58.3"), Decimal("2.4"), Decimal("1.9"), Decimal("1.6"), (Decimal("2.4"),), ())

    def _fake_regime(*_a: Any, **_kw: Any) -> list[RegimeBreadthPoint]:
        regime_calls["count"] += 1
        return [
            RegimeBreadthPoint(f"2026-10-{d:02d}", "趨勢追蹤", "bull", Decimal("60.0"))
            for d in range(1, 10)
        ]

    def _fake_ind(*_a: Any, **_kw: Any) -> tuple[list[IndustryRotationItem], str, str]:
        ind_calls["count"] += 1
        return ([IndustryRotationItem("半導體", Decimal("3.2"), 1, 1)], "2026-09-01", "2026-10-01")

    monkeypatch.setattr("ui_qt.widgets.outcomes_stats_panel.load_outcomes_stats", _fake_outcomes)
    monkeypatch.setattr("ui_qt.widgets.regime_breadth_strip.load_regime_breadth_history", _fake_regime)
    monkeypatch.setattr("ui_qt.widgets.industry_rotation_chart.query_industry_rotation_windows", _fake_ind)

    outcomes = OutcomesStatsPanel(db_path=tmp_path / "a.db")
    regime = RegimeBreadthStripWidget(db_path=tmp_path / "b.db")
    industry = IndustryRotationChartWidget()
    try:
        industry.refresh()

        # 建構與隱藏狀態下均不可在主執行緒觸發 SQLite 查詢
        assert outcomes_calls["count"] == 0
        assert regime_calls["count"] == 0
        assert ind_calls["count"] == 0

        outcomes.show()
        regime.show()
        industry.show()
        deadline = time.monotonic() + 2.0
        while (
            (outcomes._worker is not None or regime._worker is not None or industry._worker is not None)
            and time.monotonic() < deadline
        ):
            qapp.processEvents()
            time.sleep(0.005)
        qapp.processEvents()

        assert outcomes_calls["count"] == 1
        assert outcomes.matured_count == 12
        assert regime_calls["count"] == 1
        assert regime.point_count == 9
        assert ind_calls["count"] == 1
        assert industry.item_count == 1

        # 同條件重刷產業圖應命中快取
        industry.refresh()
        assert ind_calls["count"] == 1
    finally:
        for w in (outcomes, regime, industry):
            w.begin_shutdown()
            w.close()
        qapp.processEvents()


def test_p2a_webengine_and_static_pixmap_caches_and_shutdown(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import date, timedelta
    from decimal import Decimal
    from app_module.stock_research_chart_payload import StockChartPayloadDTO
    from app_module.stock_research_report_dtos import StockPricePointDTO
    from ui_qt.widgets.realtime_minute_chart import RealtimeMinuteChart
    from ui_qt.widgets.lightweight_stock_chart import LightweightStockChartWidget
    from ui_qt.views.stock_research_report_view import StockPriceChartWidget
    from ui_qt.widgets.stock_research_deep_visuals import (
        ValuationHistoryChartWidget,
        TdccTierComparisonWidget,
        ValuationBandPoint,
    )
    from ui_qt.views.taiex_history_view import TaiexHistoryChart
    from ui_qt.views.research_lab.run_registry_compare_widget import _NormalizedEquityChart

    # RealtimeMinuteChart：建構時不建立 QWebEngineView，隱藏時設 _dirty
    rt_chart = RealtimeMinuteChart()
    assert rt_chart.web_view is None
    rt_chart.set_candles("2330", (), "等待")
    assert rt_chart._dirty is True
    rt_chart.begin_shutdown()
    rt_chart.close()

    # LightweightStockChartWidget：隱藏閘門 + 同範圍保留 zoom/pan
    lw_chart = LightweightStockChartWidget()
    pts = tuple(
        StockPricePointDTO(
            data_date=(date(2026, 1, 1) + timedelta(days=i)).isoformat(),
            open_price=Decimal(100 + i),
            high_price=Decimal(102 + i),
            low_price=Decimal(99 + i),
            close_price=Decimal(101 + i),
            volume=1000,
        )
        for i in range(10)
    )
    payload = StockChartPayloadDTO(
        stock_code="2330",
        cutoff_date=pts[-1].data_date,
        report_as_of=pts[-1].data_date,
        price_points=pts,
    )
    lw_chart.set_data(payload)
    if lw_chart.web_view is not None:
        assert lw_chart._pending_send is True
        assert lw_chart._page_loading is False
        lw_chart._chart_bridge.reportVisibleDateRange(pts[2].data_date, pts[8].data_date)
        lw_chart.set_data(payload)
        assert lw_chart._pending_visible_range == (pts[2].data_date, pts[8].data_date)
    lw_chart.begin_shutdown()
    assert lw_chart.web_view is None
    lw_chart.close()

    # StockPriceChartWidget 版本化快取鍵與清理
    sp_chart = StockPriceChartWidget()
    sp_chart.resize(400, 220)
    sp_chart.set_points(pts)
    sp_chart.show()
    qapp.processEvents()
    key1 = sp_chart._static_cache_key
    assert key1 is not None and len(key1) == 4
    sp_chart.clear_render_cache()
    assert sp_chart._static_cache_key is None
    sp_chart.close()

    # ValuationHistoryChartWidget / TdccTierComparisonWidget / TaiexHistoryChart / _NormalizedEquityChart
    val_pts = [
        ValuationBandPoint(f"2026-0{i}-01", "pe", Decimal(15 + i), "twse", True, "twse|ratio")
        for i in range(1, 6)
    ]
    val_chart = ValuationHistoryChartWidget(val_pts, "本益比", ())
    val_chart.resize(400, 200)
    val_chart.show()
    qapp.processEvents()
    assert val_chart._static_pixmap is not None
    val_chart.clear_render_cache()
    assert val_chart._static_pixmap is None
    val_chart.close()

    tdcc = TdccTierComparisonWidget([{"decision_date": "2026-10-01", "large_holder_ratio_bp": 5500, "retail_holder_ratio_bp": 2200}])
    tdcc.resize(400, 170)
    tdcc.show()
    qapp.processEvents()
    assert tdcc._static_pixmap is not None
    tdcc.close()

    taiex = TaiexHistoryChart()
    taiex.resize(400, 300)
    taiex.clear_render_cache()
    taiex.close()

    norm = _NormalizedEquityChart()
    norm.clear_render_cache()
    norm.close()
