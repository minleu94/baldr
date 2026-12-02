"""Paper 對照不得混用帳本、日期或未驗證基準。"""

import json
import sqlite3
from decimal import Decimal
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QPushButton

from ui_qt.views.portfolio_view import (
    _PaperNavComparisonWidget,
    _read_baseline_target_weights_bp,
    _read_benchmark_nav_series,
    _read_paper_nav_series,
    PortfolioView,
)
from ui_qt.widgets.portfolio_bars import PortfolioWeightChart


def test_comparison_readers_filter_identity_and_future_dates(tmp_path):
    db = tmp_path / "paper.sqlite"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE paper_portfolio_snapshots (snapshot_id TEXT, portfolio_id TEXT, decision_date TEXT, source_result_id TEXT, total_value TEXT)")
        conn.executemany("INSERT INTO paper_portfolio_snapshots VALUES (?, ?, ?, ?, ?)", [
            ("a", "p1", "2026-01-01", "result-1", "100"),
            ("b", "p2", "2026-01-01", "result-2", "999"),
            ("c", "p1", "2026-01-03", "result-1", "120"),
        ])
        conn.execute("CREATE TABLE paper_equal_weight_benchmark (benchmark_id TEXT, decision_date TEXT, total_value TEXT)")
        conn.executemany("INSERT INTO paper_equal_weight_benchmark VALUES (?, ?, ?)", [
            ("ew1", "2026-01-01", "100"), ("ew2", "2026-01-01", "999"),
            ("ew1", "2026-01-03", "110"),
        ])
    assert _read_paper_nav_series(db, "p1", "2026-01-02") == [("2026-01-01", Decimal("100"))]
    assert _read_paper_nav_series(db, None, "2026-01-02") == []
    assert _read_benchmark_nav_series(db, "ew1", "2026-01-02") == [("2026-01-01", Decimal("100"))]
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"source_result_id": "result-1", "decision_date": "2026-01-01", "allocations": [{"stock_code": "2330", "target_weight_bp": 3000}]}), encoding="utf-8")
    args = dict(state_db_path=db, portfolio_id="p1", snapshot_id="a", snapshot_date="2026-01-01")
    assert _read_baseline_target_weights_bp(baseline, **args) == {"2330": 3000}
    args["portfolio_id"] = "p2"
    assert _read_baseline_target_weights_bp(baseline, **args) is None
    args["portfolio_id"] = "p1"
    baseline.write_text(json.dumps({"source_result_id": "other", "decision_date": "2026-01-01", "allocations": [{"stock_code": "2330", "target_weight_bp": 3000}]}), encoding="utf-8")
    assert _read_baseline_target_weights_bp(baseline, **args) is None


def test_chart_rebases_only_on_common_dates():
    app = QApplication.instance() or QApplication([])
    chart = _PaperNavComparisonWidget()
    chart.set_series(
        [("2026-01-01", Decimal("100")), ("2026-01-02", Decimal("110")), ("2026-01-03", Decimal("121"))],
        [("2026-01-02", Decimal("200")), ("2026-01-03", Decimal("220"))],
    )
    assert chart._paper_pct == [("2026-01-02", Decimal("0.00")), ("2026-01-03", Decimal("10.00"))]
    assert chart._bench_pct == [("2026-01-02", Decimal("0.00")), ("2026-01-03", Decimal("10.00"))]
    chart.set_series([("2026-01-01", Decimal("100")), ("2026-01-02", Decimal("110"))], [("2026-01-02", Decimal("200"))])
    assert chart._paper_pct == chart._bench_pct == []
    chart.close()


def test_weight_axis_uses_the_same_column_as_the_weight_tracks():
    app = QApplication.instance() or QApplication([])
    chart = PortfolioWeightChart("權重", "實際與目標")
    chart.set_rows([("2330", 1000, 1500), ("2317", 8500, None)])
    chart.show()
    track = chart._rows.itemAtPosition(1, 1).widget()
    for width in (380, 780):
        chart.resize(width, 220)
        app.processEvents()
        assert chart.weight_axis.x() == track.x()
        assert chart.weight_axis.width() == track.width()
    chart.set_rows([])
    assert chart.weight_axis.isHidden()
    chart.close()


def test_group_navigation_does_not_switch_accounts_implicitly():
    app = QApplication.instance() or QApplication([])
    chosen = []
    buttons = {key: QPushButton() for key in ("trade_review", "health_monitor", "stress", "audit")}
    host = SimpleNamespace(
        _detail_group_buttons=buttons,
        _v2_section_enabled=True,
        _current_v2_section="positions",
        _V2_SECTION_TAB_KEYS=PortfolioView._V2_SECTION_TAB_KEYS,
        portfolio_account_selector=SimpleNamespace(currentData=lambda: "manual"),
        _set_portfolio_detail_tab=chosen.append,
    )
    PortfolioView._sync_detail_group_availability(host)
    assert buttons["stress"].isEnabled()
    assert buttons["health_monitor"].isEnabled()
    PortfolioView._activate_portfolio_detail_group(host, "stress")
    assert chosen == ["stress"]
    PortfolioView._activate_portfolio_detail_group(host, "health_monitor")
    assert chosen == ["stress", "monitor"]

    chosen.clear()
    host._current_v2_section = "paper"
    PortfolioView._sync_detail_group_availability(host)
    assert not buttons["stress"].isEnabled()
    assert not buttons["health_monitor"].isEnabled()
    PortfolioView._activate_portfolio_detail_group(host, "stress")
    assert chosen == []
    for button in buttons.values():
        button.close()
