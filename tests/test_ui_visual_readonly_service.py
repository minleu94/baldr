"""覆盤統計分組、自選視覺條日期／Decimal 計算與四元件唯讀服務契約測試。"""

from __future__ import annotations

from decimal import Decimal
import os
from pathlib import Path
import sqlite3

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app_module.ui_visual_readonly_service import (
    normalize_trade_date_iso,
    read_industry_rotation_series,
    read_industry_rotation_windows,
    read_outcomes_stats,
    read_regime_breadth_history,
    read_watchlist_visual_snapshot,
    resolve_twstock_db_path,
)
from data_module.config import TWStockConfig
from ui_qt.widgets.outcomes_stats_panel import OutcomesStatsPanel


@pytest.fixture
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


def _create_outcomes_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE evidence_events (
                event_id TEXT PRIMARY KEY,
                source_type TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE evidence_outcomes (
                outcome_id TEXT PRIMARY KEY,
                event_id TEXT NOT NULL,
                window_days INTEGER NOT NULL,
                return_basis TEXT NOT NULL,
                forward_return_bp INTEGER,
                benchmark_excess_bp INTEGER,
                industry_excess_bp INTEGER,
                outcome_status TEXT NOT NULL,
                data_quality TEXT NOT NULL
            )
            """
        )
        conn.executemany(
            "INSERT INTO evidence_events(event_id, source_type) VALUES (?, ?)",
            [
                ("ev_1", "recommendation_result"),
                ("ev_2", "recommendation_result"),
                ("ev_3", "watchlist_event"),
            ],
        )
        conn.executemany(
            """
            INSERT INTO evidence_outcomes(
                outcome_id, event_id, window_days, return_basis,
                forward_return_bp, benchmark_excess_bp, industry_excess_bp,
                outcome_status, data_quality
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                # 同事件 ev_1 跨天期：H5 (+2%), H20 (+10%)
                ("o1_h5", "ev_1", 5, "close_to_close_event_date", 200, 100, 50, "ready", "observed"),
                ("o1_h20", "ev_1", 20, "close_to_close_event_date", 1000, 400, None, "ready", "observed"),
                # 同事件同天期不同口徑：H20 next_open_to_close (+15%)，不可混入 close_to_close
                ("o1_h20_open", "ev_1", 20, "next_open_to_close", 1500, 700, 300, "ready", "observed"),
                # ev_2 H20 虧損 (-5%) 且缺大盤與產業基準，品質 degraded
                ("o2_h20", "ev_2", 20, "close_to_close_event_date", -500, None, None, "ready", "degraded"),
                # ev_3 H20 待成熟
                ("o3_h20", "ev_3", 20, "close_to_close_event_date", None, None, None, "pending", "unknown"),
                # H60 全部缺基準，原始報酬仍可統計
                ("o1_h60", "ev_1", 60, "close_to_close_event_date", 1200, None, None, "ready", "degraded"),
            ],
        )
        conn.commit()
    finally:
        conn.close()


def test_outcomes_stats_groups_by_window_days_and_return_basis_without_mixing(tmp_path: Path) -> None:
    db_path = tmp_path / "sqlite" / "twstock.db"
    _create_outcomes_db(db_path)

    # 預設應選 H20 + close_to_close_event_date（不混入 H5、H60 或 next_open_to_close）
    h20 = read_outcomes_stats(db_path)
    assert h20.status == "ok"
    assert h20.selected_window_days == 20
    assert h20.selected_return_basis == "close_to_close_event_date"
    assert h20.available_windows == (5, 20, 60)
    assert h20.available_bases == ("close_to_close_event_date", "next_open_to_close")
    assert h20.matured_count == 2
    assert h20.pending_count == 1
    assert h20.win_rate_pct == Decimal("50.0")
    assert h20.avg_return_pct == Decimal("2.50")  # (+10% + -5%) / 2
    assert h20.profit_factor_ratio == Decimal("2.00")  # avg_win 10 / avg_loss 5
    assert h20.total_profit_factor == Decimal("2.00")
    assert h20.observed_count == 1
    assert h20.degraded_count == 1
    # 基準超額僅計算有基準的 1 筆 (+4%)，缺基準的 1 筆不補 0
    assert h20.benchmark_available_count == 1
    assert h20.benchmark_missing_count == 1
    assert h20.avg_benchmark_excess_pct == Decimal("4.00")
    assert h20.industry_excess_available_count == 0
    assert h20.industry_excess_missing_count == 2
    assert h20.avg_industry_excess_pct is None

    # 切換同天期另一口徑 next_open_to_close
    h20_open = read_outcomes_stats(db_path, window_days=20, return_basis="next_open_to_close")
    assert h20_open.matured_count == 1
    assert h20_open.avg_return_pct == Decimal("15.00")

    # 切換 H5
    h5 = read_outcomes_stats(db_path, window_days=5)
    assert h5.matured_count == 1
    assert h5.avg_return_pct == Decimal("2.00")

    # 切換 H60：全缺基準時，原始報酬可用，超額報酬為 None
    h60 = read_outcomes_stats(db_path, window_days=60)
    assert h60.matured_count == 1
    assert h60.avg_return_pct == Decimal("12.00")
    assert h60.benchmark_available_count == 0
    assert h60.benchmark_missing_count == 1
    assert h60.avg_benchmark_excess_pct is None


def test_watchlist_visual_snapshot_handles_mixed_date_formats_zero_and_missing(tmp_path: Path) -> None:
    assert normalize_trade_date_iso(20261110) == "2026-11-10"
    assert normalize_trade_date_iso("20261110") == "2026-11-10"
    assert normalize_trade_date_iso("2026-12-03") == "2026-12-03"
    assert normalize_trade_date_iso("2026/12/03") == "2026-12-03"
    assert normalize_trade_date_iso("bad-date") is None

    db_path = tmp_path / "sqlite" / "twstock.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE company_master (stock_code TEXT, industry TEXT)")
        conn.execute("INSERT INTO company_master VALUES ('2330', '半導體'), ('2317', '電子'), ('9999', '測試')")
        conn.execute('CREATE TABLE daily_prices ("證券代號" TEXT, "日期" TEXT, "收盤價" TEXT)')
        # 故意混用 '20261110'（字典序大於 '2026-12-03'）與 '2026-12-03'
        conn.executemany(
            'INSERT INTO daily_prices VALUES (?, ?, ?)',
            [
                ("2330", "20261110", "100.0"),
                ("2330", "2026-12-03", "105.0"),  # 最新日應為 12-03，漲幅 +5.00%
                ("2317", "20261110", "0"),        # 零價不應除以零或當作有效基準
                ("2317", "2026-12-03", "200.0"),
                ("9999", "20261110", "50.0"),
                ("9999", "2026-12-03", "--"),     # 缺值不應補零
                ("1111", "2026/11/10", "100"),
                ("1111", "2026/12/01", "105"),    # 舊日漲幅不得當作最新交易日
                ("2222", "20261201", "100"),
                ("2222", "2026-12-03 00:00:00", "110"),
            ],
        )
        conn.commit()
    finally:
        conn.close()

    res = read_watchlist_visual_snapshot(["2330", "2317", "9999", "1111", "2222"], db_path)
    assert res.status == "ok"
    assert res.latest_trade_date == "2026-12-03"
    assert res.industries["2330"] == "半導體"
    assert res.changes_pct["2222"] == Decimal("10.00")
    assert isinstance(res.changes_pct["2222"], Decimal)
    assert "2330" not in res.changes_pct
    assert "1111" not in res.changes_pct
    assert "2317" not in res.changes_pct
    assert "9999" not in res.changes_pct


def test_readonly_services_respect_custom_config_and_report_missing_or_error(tmp_path: Path) -> None:
    cfg = TWStockConfig(data_root=tmp_path / "custom_root", output_root=tmp_path / "out")
    resolved = resolve_twstock_db_path(config=cfg)
    assert resolved == tmp_path / "custom_root" / "sqlite" / "twstock.db"

    assert read_regime_breadth_history(config=cfg).status == "missing_db"
    assert read_watchlist_visual_snapshot(["2330"], config=cfg).status == "missing_db"
    assert read_outcomes_stats(config=cfg).status == "missing_db"
    assert read_industry_rotation_windows(config=cfg).status == "missing_db"
    assert read_industry_rotation_series(resolved, "半導體", "2026-01-01", "2026-01-10") == ()

    # 損壞的 SQLite 檔應回報 error 而非未捕獲例外
    resolved.parent.mkdir(parents=True, exist_ok=True)
    resolved.write_bytes(b"not a valid sqlite file")
    assert read_outcomes_stats(config=cfg).status == "error"
    assert read_regime_breadth_history(config=cfg).status == "error"


def test_outcomes_stats_panel_switches_horizon_and_shows_missing_db(qapp: QApplication, tmp_path: Path) -> None:
    missing_panel = OutcomesStatsPanel(db_path=tmp_path / "no_such.db")
    missing_panel._apply_summary(read_outcomes_stats(tmp_path / "no_such.db"))
    assert "找不到" in missing_panel.empty_label.text()
    missing_panel.begin_shutdown()
    missing_panel.close()
    missing_panel.deleteLater()

    db_path = tmp_path / "sqlite" / "twstock.db"
    _create_outcomes_db(db_path)
    panel = OutcomesStatsPanel(db_path=db_path)
    panel._apply_summary(read_outcomes_stats(db_path))
    assert panel.matured_count == 2
    assert panel._window_buttons[20].isChecked()
    assert "大盤超額平均 +4.00%" in panel.quality_benchmark_strip.text()
    assert "缺基準 1 筆" in panel.quality_benchmark_strip.text()
    assert "平均盈虧比" in panel._kpi_cards["pf_med"][0].parentWidget().findChildren(type(panel.empty_label))[0].text()
    panel.begin_shutdown()
    panel.close()
    panel.deleteLater()
    qapp.processEvents()
