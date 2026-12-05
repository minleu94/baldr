"""Baldr 效能止卡與視覺救火收尾截圖驗證腳本（1920x1080 深色主題＋繁體中文，產出 7 張救火截圖）。"""
from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
import shutil
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.capture_final_polish import _prepare_slice, _prepare_theme_root, _pump, _wait_for  # noqa: E402

OUT_DIR = REPO_ROOT / "docs" / "ui_audit" / "screenshots_rescue"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    temp_dir = Path(tempfile.mkdtemp(prefix="baldr_rescue_"))
    try:
        sliced_db, iso_date, _stocks = _prepare_slice(temp_dir)
        print(f"[DATA_SOURCE] RESCUE_SLICE ({iso_date}) -> {sliced_db}")

        os.environ["DATA_ROOT"] = str(temp_dir)
        os.environ["BALDR_TWSTOCK_DB_PATH"] = str(sliced_db)

        from PySide6.QtCore import QDate
        from PySide6.QtGui import QFont
        from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton
        from app_module.dtos import PortfolioDTO, PositionDTO
        from ui_qt.main import MainWindow, _drain_qt_deferred_deletes
        from ui_qt.theme import build_global_stylesheet
        from ui_qt.theme.fonts import register_qt_chinese_fonts
        from ui_qt.utils.date_format import taipei_today_str
        from ui_qt.widgets.stock_research_deep_visuals import QuarterlyEpsChartWidget, SynchronizedFlowsChartWidget

        QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.StandardButton.Ok)

        app = QApplication.instance() or QApplication(sys.argv)
        families = register_qt_chinese_fonts()
        if families:
            preferred = next((f for f in families if "JhengHei" in f or "Noto Sans TC" in f), families[0])
            app.setFont(QFont(preferred, 10))
        app.setStyleSheet(build_global_stylesheet())

        window = MainWindow()
        window.resize(1920, 1080)
        window.show()
        _pump(250)

        # 1. r01_overview_clean.png (主頁柔色精簡版、無截字)
        window._select_main_workspace("workbench")
        _pump(200)
        wb = window.workbench_view
        assert not hasattr(wb, "regime_breadth_strip"), "01 今日總覽不應再顯示 regime_breadth_strip"
        print("[ASSERT r01] regime_breadth_strip removed")
        window.grab().save(str(OUT_DIR / "r01_overview_clean.png"))

        # 2. r02_screener_checkbox_spinbox.png (未勾選框清晰、數值框無吃字)
        window._select_main_workspace("recommendation")
        _pump(150)
        sw = window.unified_screener_workspace
        sw._custom_screener_button.click()
        _pump(150)
        cw = sw.custom_filter_workspace
        _wait_for(lambda: cw._as_of_date is not None, timeout_s=15.0, desc="screener snapshot")
        preset_btn = next((b for b in cw.findChildren(QPushButton) if "20日動能強勢" in b.text()), None)
        assert preset_btn is not None
        preset_btn.click()
        _pump(80)
        cw.apply_button.click()
        _wait_for(lambda: cw._worker is None and cw._has_queried, timeout_s=25.0, desc="screener query")
        _pump(150)
        assert cw.result_model.rowCount() > 0
        print(f"[ASSERT r02] screener rows={cw.result_model.rowCount()}")
        window.grab().save(str(OUT_DIR / "r02_screener_checkbox_spinbox.png"))

        # 3. r03_stock_ch1_synced.png (頂部與底部狀態列正確顯示 2330、集保顯示 % 非基點)
        window._select_main_workspace("stock_research")
        _pump(150)
        srw = window.stock_research_workspace
        srw.report_view.stock_search.setText("2330")
        srw.report_view._load_from_search()
        _wait_for(lambda: srw.report_view._loaded_report is not None and srw.report_view._active_code == "2330", timeout_s=25.0, desc="2330 report")
        _pump(250)
        srw.report_view.tabs.setCurrentIndex(0)
        _pump(150)
        assert "2330" in srw.context_identity_label.text()
        assert "尚未選取" not in srw.context_identity_label.text()
        print(f"[ASSERT r03] header='{srw.context_identity_label.text()}'")
        window.grab().save(str(OUT_DIR / "r03_stock_ch1_synced.png"))

        # 4. r04_stock_ch3_eps_2026.png (EPS 完整涵蓋至 2026、原表完全收合)
        srw.report_view.tabs.setCurrentIndex(2)
        _pump(200)
        eps_w = srw.report_view.findChild(QuarterlyEpsChartWidget)
        assert eps_w is not None and any("2026" in p.period for p in eps_w._points), "EPS 應包含 2026 期別"
        assert all(abs(float(p.eps or 0)) <= 200.0 for p in eps_w._points)
        print(f"[ASSERT r04] eps_pts={len(eps_w._points)}, latest={eps_w._points[-1].period}:{eps_w._points[-1].eps}")
        window.grab().save(str(OUT_DIR / "r04_stock_ch3_eps_2026.png"))

        # 5. r05_stock_ch4_chips_3cards.png (三層獨立卡片籌碼圖、無右軸撞車)
        srw.report_view.tabs.setCurrentIndex(3)
        _pump(200)
        fl_w = srw.report_view.findChild(SynchronizedFlowsChartWidget)
        assert fl_w is not None and len(fl_w._days) > 0
        print(f"[ASSERT r05] chips 3-cards days={len(fl_w._days)}")
        window.grab().save(str(OUT_DIR / "r05_stock_ch4_chips_3cards.png"))

        # 6. r06_portfolio_synced_width.png (投入金額完整顯示、市值同步)
        window._select_main_workspace("portfolio")
        _pump(200)
        pv = window.portfolio_view
        _wait_for(lambda: getattr(pv, "_loading", False) is False, timeout_s=10.0, desc="portfolio ready")
        test_positions = [
            PositionDTO(position_id="p1", portfolio_id="demo", stock_code="2330", stock_name="台積電", quantity=1000, average_cost=Decimal("850"), invested_amount=Decimal("850000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-06-01", last_trade_date="2026-06-01", source_type="recommendation", source_id="d1", source_snapshot_hash="h1", source_summary={"label": "推薦分析"}, trade_ids=["t1"], current_price=Decimal("1050"), unrealized_pnl=Decimal("200000"), unrealized_pnl_pct=Decimal("23.53"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p2", portfolio_id="demo", stock_code="2454", stock_name="聯發科", quantity=400, average_cost=Decimal("1200"), invested_amount=Decimal("480000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-07-01", last_trade_date="2026-07-01", source_type="recommendation", source_id="d2", source_snapshot_hash="h2", source_summary={"label": "推薦分析"}, trade_ids=["t2"], current_price=Decimal("1350"), unrealized_pnl=Decimal("60000"), unrealized_pnl_pct=Decimal("12.50"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p3", portfolio_id="demo", stock_code="2317", stock_name="鴻海", quantity=2000, average_cost=Decimal("210"), invested_amount=Decimal("420000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-08-01", last_trade_date="2026-08-01", source_type="watchlist", source_id="d3", source_snapshot_hash="h3", source_summary={"label": "觀察清單"}, trade_ids=["t3"], current_price=Decimal("185"), unrealized_pnl=Decimal("-50000"), unrealized_pnl_pct=Decimal("-11.90"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p4", portfolio_id="demo", stock_code="2308", stock_name="台達電", quantity=600, average_cost=Decimal("380"), invested_amount=Decimal("228000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-09-01", last_trade_date="2026-09-01", source_type="recommendation", source_id="d4", source_snapshot_hash="h4", source_summary={"label": "推薦分析"}, trade_ids=["t4"], current_price=Decimal("410"), unrealized_pnl=Decimal("18000"), unrealized_pnl_pct=Decimal("7.89"), quote_data_date=iso_date, quote_freshness_status="current"),
            PositionDTO(position_id="p5", portfolio_id="demo", stock_code="2603", stock_name="長榮", quantity=1000, average_cost=Decimal("220"), invested_amount=Decimal("220000"), realized_pnl=Decimal("0"), is_holding=True, opened_at="2026-10-01", last_trade_date="2026-10-01", source_type="watchlist", source_id="d5", source_snapshot_hash="h5", source_summary={"label": "觀察清單"}, trade_ids=["t5"], current_price=Decimal("195"), unrealized_pnl=Decimal("-25000"), unrealized_pnl_pct=Decimal("-11.36"), quote_data_date=iso_date, quote_freshness_status="current"),
        ]
        demo_portfolio = PortfolioDTO(
            portfolio_id="demo", portfolio_name="終局驗證組合",
            total_positions=5, active_positions=5, positions=test_positions,
            total_invested_amount=Decimal("2198000"), total_realized_pnl=Decimal("0"), updated_at=iso_date,
        )
        pv._load_positions_table(demo_portfolio)
        _pump(200)
        assert pv.portfolio_visual_strip.item_count == 5 and "5 檔" in pv.card_positions.value_label.text()
        assert pv.card_net_val.value_label.text().startswith("TWD "), f"unexpected net_val: {pv.card_net_val.value_label.text()}"
        print(f"[ASSERT r06] portfolio 5 positions, net_val='{pv.card_net_val.value_label.text()}'")
        window.grab().save(str(OUT_DIR / "r06_portfolio_synced_width.png"))

        # 7. r07_backtest_heatmap_colored_equity.png (熱力圖恢復紅綠階梯、上方權益圖實際畫出曲線)
        window._select_main_workspace("backtest")
        _pump(150)
        bv = window.backtest_view
        bv.stock_code_input.setText("2330")
        end_qd = QDate.fromString(taipei_today_str(), "yyyy-MM-dd")
        bv.start_date.setDate(end_qd.addYears(-3))
        bv.end_date.setDate(end_qd)
        bv.execute_btn.click()
        _wait_for(lambda: getattr(bv, "summary_equity_preview", None) is not None and bv.summary_equity_preview.point_count > 100, timeout_s=35.0, desc="3Y backtest")
        bv.result_panel._jump_to_charts_tab()
        _pump(400)
        assert bv.result_panel.monthly_heatmap.year_count >= 2
        assert bv.result_panel._chart_widgets_initialized is True
        assert "當次回測結果" in bv.chart_current_source_label.text(), f"unexpected src: {bv.chart_current_source_label.text()}"
        print(f"[ASSERT r07] heatmap years={bv.result_panel.monthly_heatmap.year_count}, src='{bv.chart_current_source_label.text()}'")
        window.grab().save(str(OUT_DIR / "r07_backtest_heatmap_colored_equity.png"))

        window.close()
        _pump(150)
        _drain_qt_deferred_deletes(app, (window,))
        del window
        app.quit()
        del app
        print(f"[DONE] 7 rescue screenshots saved to {OUT_DIR}")
        return 0
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


if __name__ == "__main__":
    rc = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(rc)
