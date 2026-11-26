"""隔離 SQLite 驗證保存報告不重讀基本面與籌碼候補。"""
from datetime import datetime, timezone
from decimal import Decimal
import sqlite3

from PySide6.QtWidgets import QApplication, QLabel, QScrollArea, QTableView

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.stock_research_report_snapshot_codec import create_stock_research_report_projection_snapshot
from tests.test_stock_research_report_service import _config
from ui_qt.views.stock_research_report_view import StockResearchReportView


def _seed(database):
    with sqlite3.connect(database) as db:
        db.executescript('''
            ALTER TABLE fundamental_monthly_revenues ADD COLUMN metric_name TEXT;
            ALTER TABLE fundamental_monthly_revenues ADD COLUMN period_basis TEXT;
            ALTER TABLE fundamental_monthly_revenues ADD COLUMN basis_verified INTEGER;
            CREATE TABLE institutional_flows (stock_code TEXT, decision_date TEXT, available_date TEXT,
                foreign_investor_net TEXT, investment_trust_net TEXT, dealer_net TEXT, quality TEXT, source_version TEXT);
            CREATE TABLE credit_transactions (stock_code TEXT, decision_date TEXT, available_date TEXT,
                margin_balance TEXT, short_balance TEXT, quality TEXT, source_version TEXT);
            CREATE TABLE tdcc_shareholding (stock_code TEXT, decision_date TEXT, available_date TEXT,
                large_holder_ratio_bp TEXT, retail_holder_ratio_bp TEXT, dispersion_index_bp TEXT,
                shareholding_tiers TEXT, quality TEXT, source_version TEXT);
        ''')
        db.execute('INSERT INTO fundamental_monthly_revenues VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            ('2330','2026-07','2026-07-31','2026-08-10','2026-08-11','12345',
             'mops.monthly_revenue_static_snapshot','v1','observed','revenue','monthly_flow',1))
        db.execute('INSERT INTO fundamental_statement_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
            ('2330','income','2026-Q2','2026-06-30','2026-08-12','2026-08-13','4000','營業收入','4321',
             'MOPS_T57','mops-t57-round6-test|evidence_index_sha256=' + 'a'*64,'observed'))
        db.execute('INSERT INTO institutional_flows VALUES (?,?,?,?,?,?,?,?)',
            ('2330','2026-09-08','2026-09-08','1111','2222','3333','observed','v1'))
        db.execute('INSERT INTO credit_transactions VALUES (?,?,?,?,?,?,?)',
            ('2330','2026-09-08','2026-09-08','4444','5555','observed','v1'))
        db.execute('INSERT INTO tdcc_shareholding VALUES (?,?,?,?,?,?,?,?,?)',
            ('2330','2026-09-08','2026-09-08','6000','2000','3000','[]','observed','v1'))
        db.execute('INSERT INTO broker_flows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
            ('20260908','保存分點','2330','台積電',1200,200,1000,'120','20','100','branch',1,1))


def _change_database(database):
    with sqlite3.connect(database) as db:
        # 每個來源都加入未來、後補舊期及同日修訂；全部只寫入 tmp_path。
        for period, available, value in [('2026-10','2026-11-06','90001'),
                                          ('2026-06','2026-08-01','90002'),
                                          ('2026-07','2026-08-11','90003')]:
            db.execute('INSERT INTO fundamental_monthly_revenues VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                ('2330',period,period+'-01',available,available,value,
                 'mops.monthly_revenue_static_snapshot','revision','observed','revenue','monthly_flow',1))
        for period, available, value in [('2026-Q3','2026-11-06','91001'),
                                          ('2026-Q1','2026-08-01','91002'),
                                          ('2026-Q2','2026-08-13','91003')]:
            db.execute('INSERT INTO fundamental_statement_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                ('2330','income',period,'2026-06-30',available,available,'4000','營業收入',value,'MOPS_T57','revision','observed'))
        for day, available, value in [('2026-10-01','2026-10-01',92001),
                                       ('2026-09-01','2026-09-01',92002),
                                       ('2026-09-08','2026-09-08',92003)]:
            db.execute('INSERT INTO institutional_flows VALUES (?,?,?,?,?,?,?,?)',
                ('2330',day,available,str(value),'2','3','observed','revision'))
            db.execute('INSERT INTO credit_transactions VALUES (?,?,?,?,?,?,?)',
                ('2330',day,available,str(value),'5','observed','revision'))
            db.execute('INSERT INTO tdcc_shareholding VALUES (?,?,?,?,?,?,?,?,?)',
                ('2330',day,available,str(value),'2','3','[]','observed','revision'))
            db.execute('INSERT INTO broker_flows VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (day.replace('-',''), '後加分點', '2330','台積電',value,1,value-1,'1','1','0','branch',1,1))


def _section_state(view, page):
    scroll = view.findChild(QScrollArea, 'stockResearchScroll_' + page)
    assert scroll is not None
    labels = sorted(label.text() for label in scroll.findChildren(QLabel))
    tables = []
    for table in scroll.findChildren(QTableView):
        model = table.model()
        if model is None:
            continue
        rows = tuple(tuple(str(model.data(model.index(r, c)) or '') for c in range(model.columnCount()))
                     for r in range(model.rowCount()))
        tables.append((table.objectName(), rows))
    return labels, sorted(tables, key=repr)


def test_saved_sqlite_report_stays_fixed_after_backfills_and_revisions(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    config = _config(tmp_path)
    _seed(config.db_file)
    service = StockResearchReportReadService(config, clock=lambda: datetime(2026, 11, 1, tzinfo=timezone.utc))
    report = service.read_report('2330', as_of_date='2026-09-08', include_saved_source_options=False)
    assert report.fundamentals and report.institutional and report.credit and report.shareholding and report.flows
    assert any(item.value == Decimal('12345000') for item in report.fundamentals)
    assert any(item.kind == 'statement_item' and item.value == Decimal('4321') for item in report.fundamentals)
    assert any(item.value == Decimal('1111') for item in report.institutional)
    assert any(item.value == Decimal('4444') for item in report.credit)
    assert any(item.value == Decimal('6000') for item in report.shareholding)
    assert report.flows[0].branch_name == '保存分點'
    context = ResearchStockContextDTO(stock_code='2330', source_kind='current_stock_research')
    snapshot = create_stock_research_report_projection_snapshot(report, context)
    calls = []
    for name in ('_read_fundamentals_history_candidate_unqualified', '_read_flows_history_candidate_unqualified'):
        original = getattr(service, name)
        def tracked(*args, _name=name, _original=original, **kwargs):
            result = _original(*args, **kwargs)
            calls.append((_name, kwargs.get('as_of_date'), result))
            return result
        monkeypatch.setattr(service, name, tracked)

    def saved_state():
        view = StockResearchReportView(service, saved_snapshot_only=True)
        try:
            view.show_saved_report_snapshot(snapshot)
            view._render_fundamental(view._loaded_report)
            view._render_flows(view._loaded_report)
            app.processEvents()
            assert view.get_loaded_report_snapshot().identity_sha256 == snapshot.identity_sha256
            return _section_state(view, 'fundamental'), _section_state(view, 'flows')
        finally:
            assert view.request_close()
            view.close()

    before = saved_state()
    assert calls == []
    assert all(value in repr(before) for value in ('12,345,000', '4,321', '保存分點', '1,111', '4,444', '60.00%'))
    _change_database(config.db_file)
    after = saved_state()
    assert calls == [] and after == before

    normal = StockResearchReportView(service)
    try:
        normal._render_fundamental(report)
        normal._render_flows(report)
        assert [name for name, _, _ in calls] == [
            '_read_fundamentals_history_candidate_unqualified', '_read_flows_history_candidate_unqualified']
        assert all(cutoff == report.as_of for _, cutoff, _ in calls)
        fundamental, flows = calls[0][2], calls[1][2]
        assert any(str(row['revenue']) == '90003' for row in fundamental['monthly_revenues'])
        assert any(str(row['revenue']) == '90002' for row in fundamental['monthly_revenues'])
        assert any(str(row['value']) == '91003' for row in fundamental['statement_items'])
        assert any(str(row['value']) == '91002' for row in fundamental['statement_items'])
        assert any(str(row['foreign_investor_net']) == '92003' for row in flows['institutional'])
        assert any(str(row['margin_balance']) == '92003' for row in flows['credit'])
        assert any(str(row['large_holder_ratio_bp']) == '92003' for row in flows['shareholding'])
        assert any(row['branch_name'] == '後加分點' for row in flows['broker_summary'])
        assert any(str(row['foreign_investor_net']) == '92002' for row in flows['institutional'])
        assert any(str(row['margin_balance']) == '92002' for row in flows['credit'])
        assert any(str(row['large_holder_ratio_bp']) == '92002' for row in flows['shareholding'])
        assert not any(str(row['revenue']) == '90001' for row in fundamental['monthly_revenues'])
        assert not any(str(row['foreign_investor_net']) == '92001' for row in flows['institutional'])
        assert not any(str(row['value']) == '91001' for row in fundamental['statement_items'])
        assert not any(str(row['margin_balance']) == '92001' for row in flows['credit'])
        assert not any(str(row['large_holder_ratio_bp']) == '92001' for row in flows['shareholding'])
    finally:
        assert normal.request_close()
        normal.close()
        app.processEvents()
