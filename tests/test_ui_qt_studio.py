from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QStackedWidget, QWidget

from app_module.studio_snapshot import snapshot
from app_module.watchlist_service import WatchlistService
from ui_qt.widgets.research_digest import ResearchData, StockPreview, current_code


def test_projection(tmp_path: Path):
    path = tmp_path / "test.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE daily_prices(日期 TEXT,證券代號,證券名稱,收盤價,成交股數,本益比,開盤價,最高價,最低價);
        CREATE TABLE company_master(symbol, industry, market);
        INSERT INTO company_master VALUES('2330','24','TWSE');
        CREATE TABLE fundamental_monthly_revenues(stock_code,period,revenue,available_date);
        CREATE TABLE institutional_flows(stock_code,decision_date,foreign_investor_net,
            investment_trust_net,dealer_net,quality,available_date);
        INSERT INTO institutional_flows VALUES('2330','2026-12-05',1200,-300,NULL,'degraded',NULL),
            ('2330','2026-12-06',9900,0,0,'observed','2026-12-08');
        INSERT INTO fundamental_monthly_revenues VALUES
            ('2330','2025-11',100,'2025-12-01'),('2330','2026-11',130,'2026-12-01'),
            ('2330','2026-12',999,'2027-01-01');
        INSERT INTO daily_prices VALUES('20261206','0050','新股',100,NULL,0,NULL,NULL,NULL);
    """)
    for i in range(1,7):
        db.execute("INSERT INTO daily_prices VALUES(?,'2330','台積電',?,?,20,10,15,9)",
                   (f"2026120{i}",9+i,2000 if i==6 else 1000))
    db.commit()
    db.close()
    data = snapshot(path)
    assert data["indices"] == []
    stocks = {s["id"]: s for s in data["stocks"]}
    assert stocks["0050"]["ch"] is None
    assert stocks["2330"]["ratio"] == 2
    assert stocks["2330"]["w"] == 50
    assert data["sectors"][0][0] == "半導體業"
    detail = snapshot(path,"2330",data["day"])
    assert detail["rev"] == pytest.approx(30)
    assert detail["month"] == "2026-11"
    assert detail["bars"][-1]["vol"] == 2
    assert detail["flows"] == [["2026-12-05",1.2,-0.3,None,"degraded"]]
    assert len(detail["months"]) == 2


def test_scoped_actions(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    config = SimpleNamespace(output_root=tmp_path, resolve_output_path=lambda s: tmp_path/s,
                             db_file=tmp_path/"test.db")
    service = WatchlistService(config)
    shell = QStackedWidget()
    shell.addWidget(QWidget())
    shell.addWidget(QWidget())
    shell.setCurrentIndex(1)
    shell.config = config
    shell.watchlist_service = service
    shell.broker_flow_service = None
    bridge = ResearchData(shell)
    bridge.settings = QSettings(str(tmp_path/"notes.ini"),QSettings.Format.IniFormat)
    bridge.stocks = {"2330":{"name":"台積電"}}
    assert bridge.save("2330","觀察量能")
    assert not bridge.save("invalid","測試")
    assert bridge.track("2330",True)
    assert bridge.track("2330",True)
    assert len(service.get_stocks()) == 1
    monkeypatch.setattr(QMessageBox,"question",lambda *_: QMessageBox.StandardButton.Yes)
    assert bridge.track("2330",False)
    assert not service.get_stocks()
    assert bridge.settings.value("2330") == "觀察量能"
    bridge.epoch = 2
    bridge.accept(1,"",{"stocks":[{}]})
    assert bridge.stocks == {"2330":{"name":"台積電"}}
    bridge.close()
    assert app


def test_sector_selection_keeps_date_and_rejects_replaced_market(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QDialog, QTreeWidget, QLineEdit, QPushButton
    from ui_qt.widgets.research_digest import MarketOverview

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.config = SimpleNamespace(db_file=tmp_path/"quotes.sqlite")
    host.watchlist_service = host.broker_flow_service = None
    host.product_shell = SimpleNamespace(_show_global_search=lambda: None)
    opened = []
    host.open_branch_research = lambda code, day: opened.append((code, day))
    data = ResearchData(host)
    data.market = dict(day="20261214", sectors=[("半導體", 1.0)])
    data.stocks = {code: dict(id=code, name=code, sector="半導體", ch=ch,
                             w=-ch, market="上市") for code, ch in [("2303", 3), ("2330", -1)]}
    overview = MarketOverview(data)

    def choose(dialog):
        tree = dialog.findChild(QTreeWidget)
        search = dialog.findChild(QLineEdit)
        stock = dialog.findChild(StockPreview)
        branch = next(b for b in dialog.findChildren(QPushButton)
                      if b.text() == "分點明細" and not b.isHidden())
        assert tree.topLevelItem(0).text(0) == "2303"
        if opened:
            assert stock.code == "2330"
            data.market = dict(data.market, day="20261215")
            data.changed.emit("")
            return 2
        search.setText("3.00%")
        assert not branch.isEnabled() and not stock.code
        search.setText("2330")
        search.clear()
        assert branch.isEnabled() and stock.code == "2330"
        return 2

    monkeypatch.setattr(QDialog, "exec", choose)
    overview.members(0)
    overview.members(0)
    assert opened == [("2330", "2026-12-14")]
    data.close()
    overview.close()
    host.close()
    assert app


def test_market_index_history_uses_available_ohlc_and_handles_legacy_schema():
    import sqlite3
    from app_module.studio_snapshot import history
    from ui_qt.widgets.research_digest import Trend

    app = QApplication.instance() or QApplication([])
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE market_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL, 開盤價 REAL, 最高價 REAL, 最低價 REAL)")
    db.execute("INSERT INTO market_indices VALUES ('20261216', 'TAIEX', 100, 98, 102, 97)")
    rows = history(db, "TAIEX", "20261216")
    assert (rows[0]["o"], rows[0]["h"], rows[0]["l"]) == (98, 102, 97)
    chart = Trend()
    chart.plot(rows, candles=True, require_candles=True)
    assert chart.candles
    legacy = sqlite3.connect(":memory:")
    legacy.execute("CREATE TABLE market_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL)")
    legacy.execute("INSERT INTO market_indices VALUES ('20261216', 'TAIEX', 100)")
    chart.plot(history(legacy, "TAIEX", "20261216"), candles=True, require_candles=True)
    assert not chart.candles and chart.candles_required
    chart.close()
    db.close()
    legacy.close()
    assert app


def test_hidden_preview_drops_previous_session_on_snapshot_replacement():
    app = QApplication.instance() or QApplication([])
    preview = StockPreview(full=True)
    preview.set_stock("2330")
    preview.branch.setToolTip("previous source")
    preview.branch.setText("previous branch")
    preview.title.setText("previous quote")
    preview.plot.rows = [{"p": 123}]
    preview.broker.setEnabled(True)
    assert not preview.isVisible()
    preview.updated("")
    assert not preview.branch.toolTip()
    assert not preview.branch.text()
    assert "previous" not in preview.title.text()
    assert not preview.plot.rows
    assert not preview.broker.isEnabled()
    assert preview.code == "2330"
    preview.close()
    assert app


def test_inline_keeps_workspace_identity_and_inputs():
    from PySide6.QtWidgets import QVBoxLayout, QLineEdit
    app = QApplication.instance() or QApplication([])
    owner = QWidget()
    root = QVBoxLayout(owner)
    field = QLineEdit("2330")
    root.addWidget(field)
    preview = StockPreview(None, owner)
    root.addWidget(preview)
    preview.set_stock("2330")
    preview.set_stock("")
    assert owner.layout() is root and field.text() == "2330"
    assert not preview.code and preview.plot.isHidden() is False
    assert preview.price_card.isHidden()
    assert app


def test_page_finder_covers_all_routes_and_never_clicks_commands():
    from PySide6.QtWidgets import QVBoxLayout, QPushButton, QListWidget
    from ui_qt.main_window_coordinator import ROUTE_BY_ID
    from ui_qt.widgets.page_finder import GUIDES, PageFinder
    app = QApplication.instance() or QApplication([])
    assert set(ROUTE_BY_ID) <= set(GUIDES)
    for _, first, second in GUIDES.values():
        assert first in ROUTE_BY_ID and second in ROUTE_BY_ID
    shell = QWidget()
    shell.host = SimpleNamespace(workspace_stack=SimpleNamespace(currentWidget=lambda: shell))
    shell.route_id = "data"
    layout = QVBoxLayout(shell)
    button = QPushButton("測試操作")
    calls = []
    button.clicked.connect(lambda: calls.append(1))
    layout.addWidget(button)
    finder = PageFinder(shell)
    layout.addWidget(finder)
    shell.show()
    finder.open_finder()
    menu = finder.dialog.findChild(QListWidget)
    menu.itemClicked.emit(menu.item(0))
    assert not calls
    shell.close()
    app.processEvents()


def test_inline_research_only_accepts_current_general_lookups():
    current = SimpleNamespace(stock_code="2330", source_kind="explicit_latest_stock_research",
                              result_id="", decision_date="")
    report = SimpleNamespace(context=current)
    page = object()
    workspace = SimpleNamespace(report_view=report, general_report_page=page,
                                report_tabs=SimpleNamespace(currentWidget=lambda: report),
                                content_stack=SimpleNamespace(currentWidget=lambda: page))
    assert current_code(workspace) == "2330"
    current.result_id = "saved"
    assert current_code(workspace) == ""
    current.result_id = ""
    current.decision_date = "2026-11-01"
    assert current_code(workspace) == ""
    current.decision_date = ""
    current.source_kind = "daily_market_research_snapshot"
    assert current_code(workspace) == ""
    current.source_kind = "explicit_latest_stock_research"
    workspace.content_stack.currentWidget = lambda: object()
    assert current_code(workspace) == ""


def test_candidate_institutional_flows_fallback_and_isolation(tmp_path: Path):
    formal = tmp_path / "formal.db"
    db = sqlite3.connect(formal)
    db.executescript("""
        CREATE TABLE daily_prices(日期 TEXT,證券代號,證券名稱,收盤價,成交股數,本益比,開盤價,最高價,最低價);
        CREATE TABLE institutional_flows(stock_code,decision_date,foreign_investor_net,
            investment_trust_net,dealer_net,quality,available_date);
        INSERT INTO daily_prices VALUES('20261221','2330','台積電',1000,20000,20,990,1010,985);
        INSERT INTO institutional_flows VALUES('2330','2026-12-14',2186000,0,0,'degraded','2026-12-14');
    """)
    db.commit()
    db.close()

    cand = tmp_path / "candidate.db"
    cdb = sqlite3.connect(cand)
    cdb.executescript("""
        CREATE TABLE institutional_flows(stock_code,decision_date,foreign_investor_net,
            investment_trust_net,dealer_net,quality,available_date);
        INSERT INTO institutional_flows VALUES('2330','2026-12-21',3500000,-120000,50000,'observed','2026-12-21');
    """)
    cdb.commit()
    cdb.close()

    # Non-default temp DB must NOT auto-attach host candidate DB when candidate_db_path is omitted
    isolated = snapshot(formal, "2330", "20261221")
    assert isolated["flowSource"] == "formal"
    assert isolated["flows"][0][0] == "2026-12-14"

    # Explicit newer candidate DB triggers read-only fallback with candidate label
    with_cand = snapshot(formal, "2330", "20261221", candidate_db_path=cand)
    assert with_cand["flowSource"] == "candidate"
    assert with_cand["flows"][0][0] == "2026-12-21"
    assert with_cand["flows"][0][1] == pytest.approx(3500.0)

    # Older candidate DB does NOT override newer formal row
    older_cand = tmp_path / "older_candidate.db"
    odb = sqlite3.connect(older_cand)
    odb.executescript("""
        CREATE TABLE institutional_flows(stock_code,decision_date,foreign_investor_net,
            investment_trust_net,dealer_net,quality,available_date);
        INSERT INTO institutional_flows VALUES('2330','2026-12-10',999000,0,0,'observed','2026-12-10');
    """)
    odb.commit()
    odb.close()
    kept_formal = snapshot(formal, "2330", "20261221", candidate_db_path=older_cand)
    assert kept_formal["flowSource"] == "formal"
    assert kept_formal["flows"][0][0] == "2026-12-14"

def test_overview_daily_hover_updates_ohlc_and_moving_averages(tmp_path):
    from datetime import date, timedelta
    from decimal import Decimal

    from PySide6.QtCore import QEvent, QPoint
    from PySide6.QtTest import QTest
    from ui_qt.views.taiex_history_view import format_chart_price
    from ui_qt.widgets.research_digest import MarketOverview

    app = QApplication.instance() or QApplication([])
    host = QWidget()
    host.config = SimpleNamespace(db_file=tmp_path / "quotes.sqlite")
    host.watchlist_service = host.broker_flow_service = None
    host.product_shell = SimpleNamespace(_show_global_search=lambda: None)
    data = ResearchData(host)
    origin = date(2025, 12, 1)
    bars = []
    for i in range(310):
        units = Decimal("100.005") + i
        bars.append({
            "day": (origin + timedelta(days=i)).strftime("%Y%m%d"),
            "o": units - 1, "h": units + 2, "l": units - 2, "c": units,
            "raw_volume": 100 + i,
        })
    data.market = {"day": bars[-1]["day"], "indices": [
        {"id": "TAIEX", "name": "加權指數", "p": bars[-1]["c"],
         "prev": bars[-2]["c"], "ch": Decimal("0.25"), "bars": bars},
    ]}
    overview = MarketOverview(data)
    overview.resize(1200, 850)
    overview.show()
    app.processEvents()
    try:
        for period, count in ((2, 21), (3, 63), (4, 126), (5, 250)):
            overview.period.setCurrentIndex(period)
            app.processEvents()
            assert len(overview.plot.bars) == count
            latest = overview.chart_quote.text()
            left, top, right, *_ = overview.plot._plot_rect()
            # 切換期間後先移至另一個座標，避免同一 Qt 測試程序保留上次游標位置。
            QTest.mouseMove(overview.plot, QPoint(round((left + right) / 2), round(top + 25)))
            app.processEvents()
            QTest.mouseMove(overview.plot, QPoint(round(left), round(top + 25)))
            app.processEvents()
            first = bars[-count]
            assert str(overview.plot.bars[0].trade_date) in overview.chart_quote.text()
            assert f"開 {format_chart_price(first['o'], grouped=True)}" in overview.chart_quote.text()
            assert f"收 {format_chart_price(first['c'], grouped=True)}" in overview.chart_quote.text()
            assert f"高 {format_chart_price(first['h'], grouped=True)}" in overview.chart_quote.text()
            assert f"低 {format_chart_price(first['l'], grouped=True)}" in overview.chart_quote.text()
            expected_ma20 = sum((b["c"] for b in bars[-count-19:len(bars)-count+1]), Decimal(0)) / 20
            expected_ma60 = sum((b["c"] for b in bars[-count-59:len(bars)-count+1]), Decimal(0)) / 60
            assert f"MA20 {format_chart_price(expected_ma20, grouped=True)}" in overview.chart_quote.text()
            assert f"MA60 {format_chart_price(expected_ma60, grouped=True)}" in overview.chart_quote.text()
            assert overview.chart_quote.text() != latest
            QTest.mouseMove(overview.plot, QPoint(round(right-1), round(top+25)))
            app.processEvents()
            assert overview.chart_quote.text() == latest
            QApplication.sendEvent(overview.plot, QEvent(QEvent.Type.Leave))
            assert overview.chart_quote.text() == latest
        assert format_chart_price(Decimal("45136.22816666666666666667")) == "45136.23"
        assert format_chart_price(Decimal("100.005")) == "100.01"
        assert format_chart_price(None) == "—"
    finally:
        overview.close()
        data.close()
        host.close()

def test_overview_year_history_includes_bounded_ma_warmup():
    from datetime import date, timedelta
    from app_module.studio_snapshot import history

    with sqlite3.connect(":memory:") as db:
        db.execute(
            "CREATE TABLE market_indices (日期 TEXT, 指數名稱 TEXT, 收盤指數 REAL,"
            " 開盤價 REAL, 最高價 REAL, 最低價 REAL)"
        )
        origin = date(2025, 1, 1)
        for i in range(320):
            day = (origin + timedelta(days=i)).strftime("%Y%m%d")
            db.execute("INSERT INTO market_indices VALUES (?, 'TAIEX', ?, ?, ?, ?)",
                       (day, 100+i, 99+i, 101+i, 98+i))
        cutoff = (origin + timedelta(days=318)).strftime("%Y%m%d")
        rows = history(db, "TAIEX", cutoff, include_ma_warmup=True)
        assert len(rows) == 310 and rows[-1]["day"] == cutoff
        assert len(history(db, "TAIEX", cutoff)) == 250
        assert rows[60]["day"] == (origin + timedelta(days=69)).strftime("%Y%m%d")
