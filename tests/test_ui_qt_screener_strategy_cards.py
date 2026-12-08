"""綜合選股｜大盤盤勢、短線／中長線主力策略圖卡與天期優先條件工坊測試。"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import sqlite3

import pytest
from PySide6.QtWidgets import QApplication

from app_module.screener_strategy_cards import (
    detect_market_regime,
    evaluate_long_horizon_cards,
)
from ui_qt.views.daily_recommendation_list import DailyRecommendationList
from ui_qt.widgets.screener_custom_filter_panel import ScreenerCustomFilterWorkspace


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    assert isinstance(app, QApplication)
    return app


def _create_isolated_screener_db(db_path: Path, *, bear_market: bool = False) -> Path:
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE market_indices (
                日期 TEXT,
                指數名稱 TEXT,
                收盤指數 REAL
            );
            CREATE TABLE daily_prices (
                日期 TEXT,
                證券代號 TEXT,
                證券名稱 TEXT,
                成交股數 REAL,
                成交金額 REAL,
                收盤價 REAL
            );
            CREATE TABLE fundamental_valuation_metrics (
                stock_code TEXT,
                as_of_date TEXT,
                metric_name TEXT,
                value REAL
            );
            CREATE TABLE fundamental_monthly_revenues (
                stock_code TEXT,
                period TEXT,
                available_date TEXT,
                revenue REAL,
                quality TEXT
            );
            """
        )
        # 產生 65 個交易日 TAIEX
        for i in range(65):
            day = f"2026{(i // 22) + 8:02d}{(i % 22) + 1:02d}"
            if bear_market:
                # 前 45 天穩定 22000，後 20 天大幅震盪下跌至 18500
                close = 22000.0 if i < 45 else (20000.0 - (i - 45) * 80.0 + (600.0 if i % 2 == 0 else -600.0))
            else:
                close = 20000.0 + i * 25.0
            conn.execute("INSERT INTO market_indices VALUES (?, ?, ?)", (day, "TAIEX", close))

        # 兩檔股票：2412 低波動穩健 + 高殖利率；9999 高波動 + 高營收成長；8888 degraded 營收應被排除
        for i in range(65):
            day = f"2026{(i // 22) + 8:02d}{(i % 22) + 1:02d}"
            p_low = 120.0 + i * 0.05
            p_high = 100.0 * (1.0 + (0.06 if i % 2 == 0 else -0.04))
            p_deg = 50.0 + (2.0 if i % 2 == 0 else -1.5)
            conn.execute("INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?)", (day, "2412", "中華電", 5000000, 600000000, p_low))
            conn.execute("INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?)", (day, "9999", "高成長股", 4000000, 400000000, p_high))
            conn.execute("INSERT INTO daily_prices VALUES (?, ?, ?, ?, ?, ?)", (day, "8888", "降級營收股", 3000000, 150000000, p_deg))

        conn.execute("INSERT INTO fundamental_valuation_metrics VALUES ('2412', '2026-10-01', 'dividend_yield', 4.8)")
        conn.execute("INSERT INTO fundamental_valuation_metrics VALUES ('9999', '2026-10-01', 'dividend_yield', 1.0)")
        conn.execute("INSERT INTO fundamental_valuation_metrics VALUES ('9999', '2026-10-01', 'pe', 15.2)")

        # 月營收：9999 連續三個月 YoY +50%；8888 標記 degraded 不可納入成長排序
        for mo in (7, 8, 9):
            conn.execute("INSERT INTO fundamental_monthly_revenues VALUES ('9999', ?, '2025-10-10', 1000, 'observed')", (f"2025-{mo:02d}",))
            conn.execute("INSERT INTO fundamental_monthly_revenues VALUES ('9999', ?, '2026-10-10', 1500, 'observed')", (f"2026-{mo:02d}",))
            conn.execute("INSERT INTO fundamental_monthly_revenues VALUES ('8888', ?, '2025-10-10', 1000, 'observed')", (f"2025-{mo:02d}",))
            conn.execute("INSERT INTO fundamental_monthly_revenues VALUES ('8888', ?, '2026-10-10', 5000, 'degraded')", (f"2026-{mo:02d}",))

        conn.commit()
    finally:
        conn.close()
    return db_path


def test_detect_market_regime_bull_bear_and_missing(tmp_path: Path) -> None:
    missing = detect_market_regime(tmp_path / "missing.db")
    assert missing.regime_key == "unknown"

    bull_db = _create_isolated_screener_db(tmp_path / "bull.db", bear_market=False)
    bull = detect_market_regime(bull_db)
    assert bull.regime_key == "bull"
    assert isinstance(bull.close, Decimal)
    assert bull.close_vs_ma60_pct is not None and bull.close_vs_ma60_pct > 0

    bear_db = _create_isolated_screener_db(tmp_path / "bear.db", bear_market=True)
    bear = detect_market_regime(bear_db)
    assert bear.regime_key == "bear"
    assert bear.close_vs_ma60_pct is not None and bear.close_vs_ma60_pct < 0


def test_evaluate_long_horizon_cards_ranks_and_excludes_degraded(tmp_path: Path) -> None:
    db = _create_isolated_screener_db(tmp_path / "cards.db", bear_market=False)
    bundle = evaluate_long_horizon_cards(db, top_k=10)
    assert len(bundle.cards) == 2

    by_id = {c.card_id: c for c in bundle.cards}
    def_card = by_id["long_lowvol_def"]
    growth_card = by_id["long_quality_growth"]

    # 2412 低波動 + 高殖利率應排在低波動防禦卡第一名
    assert def_card.candidates[0].stock_code == "2412"
    assert isinstance(def_card.candidates[0].score, Decimal)
    assert "殖利率 4.80%+" in def_card.candidates[0].reasons

    # 9999 應入選成長卡，8888 degraded 列不得入選
    growth_codes = [r.stock_code for r in growth_card.candidates]
    assert "9999" in growth_codes
    assert "8888" not in growth_codes


def test_daily_recommendation_list_switches_strategy_cards(qapp: QApplication, tmp_path: Path) -> None:
    db = _create_isolated_screener_db(tmp_path / "ui_cards.db", bear_market=False)
    bundle = evaluate_long_horizon_cards(db, top_k=5)

    widget = DailyRecommendationList(tmp_path / "output", db_path_resolver=lambda: db)
    widget._apply_long_cards(bundle)

    assert "多頭趨勢" in widget.regime_badge.text()

    widget.select_strategy_card("long_lowvol_def")
    assert widget._active_card_id == "long_lowvol_def"
    assert not widget.open_result_button.isVisible()
    assert widget.table.model() is not None
    assert widget.table.model().rowCount() >= 2

    widget.select_strategy_card("long_quality_growth")
    assert widget._active_card_id == "long_quality_growth"
    assert widget.table.model().rowCount() == 1

    widget.select_strategy_card("short_daily")
    assert widget._active_card_id == "short_daily"
    widget.close()


def test_custom_filter_workspace_horizon_mode_and_long_presets(qapp: QApplication, tmp_path: Path) -> None:
    ws = ScreenerCustomFilterWorkspace(db_path_resolver=lambda: tmp_path / "missing.db")
    ws.set_horizon_mode("long")
    assert ws._horizon_mode == "long"
    assert "H120–H360" in ws.horizon_hint_label.text()

    ws.apply_preset("long_value_def")
    assert ws._active_preset_key == "long_value_def"
    keys = {s.key for s in ws.active_criteria()}
    assert {"pe", "pb", "avg_vol", "exclude_disposition"}.issubset(keys)

    ws.apply_preset("long_quality_growth")
    assert ws._active_preset_key == "long_quality_growth"
    keys_g = {s.key for s in ws.active_criteria()}
    assert {"ytd_rev_yoy", "rev_streak", "pe", "avg_vol", "exclude_disposition"}.issubset(keys_g)

    ws.apply_preset("clear")
    assert ws._active_preset_key is None
    assert ws.active_criteria() == ()

    ws.set_horizon_mode("short")
    assert ws._horizon_mode == "short"
    ws.close()


def test_evaluate_long_horizon_cards_reads_current_observations_yield(tmp_path: Path) -> None:
    from data_module.current_fundamental_snapshots import insert_observations

    db = _create_isolated_screener_db(tmp_path / "cur_obs_cards.db", bear_market=False)
    conn = sqlite3.connect(db)
    try:
        conn.execute("DELETE FROM fundamental_valuation_metrics")
        insert_observations(
            conn,
            [
                {
                    "stock_code": "2412",
                    "kind": "valuation_metric",
                    "period": "2026-10-15",
                    "as_of_date": "2026-10-15",
                    "item_code": "dividend_yield",
                    "item_name": "殖利率",
                    "value": "5.12",
                    "unit": "percent",
                    "observed_at": "2026-10-15T10:00:00+00:00",
                    "source": "twse.openapi.bwibbu_all",
                    "source_version": "twse.openapi.bwibbu_all:2026-10-15:sha256:test",
                    "market": "twse",
                    "period_basis": "period_end",
                    "basis_verified": "0",
                    "aggregate_feature_eligible": "0",
                    "source_available_at": "2026-10-15T10:00:00+00:00",
                }
            ],
        )
        conn.commit()
    finally:
        conn.close()

    bundle = evaluate_long_horizon_cards(db, top_k=10)
    by_id = {c.card_id: c for c in bundle.cards}
    def_card = by_id["long_lowvol_def"]
    assert def_card.candidates[0].stock_code == "2412"
    assert def_card.candidates[0].dividend_yield_pct == Decimal("5.12")
    assert "殖利率 5.12%+" in def_card.candidates[0].reasons
    assert "dividend_yield_source_sparse_fallback_lowvol_mdd" not in def_card.warnings
