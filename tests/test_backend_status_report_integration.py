"""同程序的更新總覽與個股報告必須在來源變動後重新讀取。"""

from datetime import datetime
from decimal import Decimal
import sqlite3
from zoneinfo import ZoneInfo

from app_module.official_attention_report_provider import OfficialAttentionReportProvider
from app_module.portfolio_service import PortfolioService
from app_module.quanta_monthly_sales_report_provider import QuantaMonthlySalesReportProvider
from app_module.stock_research_report_service import StockResearchReportReadService
from app_module.twse_operating_summary_report_provider import OperatingSummaryReportProvider
from app_module.update_service import UpdateService
from tests.test_technical_indicator_incremental_recovery import _config_with_prices


def test_overview_then_report_refreshes_price_and_portfolio_sources(tmp_path):
    config = _config_with_prices(tmp_path)
    now = datetime(2025, 10, 4, 14, tzinfo=ZoneInfo("Asia/Taipei"))
    portfolio = PortfolioService(config, now_provider=lambda: now)
    for code, price in (("2330", 100), ("2317", 50)):
        portfolio.record_trade(
            stock_code=code, stock_name=code, side="buy", quantity=100,
            price=price, trade_date="2025-09-01", trade_id=f"b09-{code}",
        )
    updater = UpdateService(config)
    reader = StockResearchReportReadService(
        config, clock=lambda: now, portfolio_service=portfolio,
        official_attention_provider=OfficialAttentionReportProvider(),
        operating_summary_provider=OperatingSummaryReportProvider(),
        quanta_monthly_sales_provider=QuantaMonthlySalesReportProvider(),
        freshness_status_path=tmp_path / "missing-freshness.json",
    )
    old_overview = updater.check_data_overview()
    old_report = reader.read_report(
        "2330", as_of_date="2025-10-04", price_limit=190,
        include_saved_source_options=False, include_current_ownership=False,
    )
    assert old_overview["daily_data"]["latest_date"] == "2025-09-23"
    assert old_overview["daily_data"]["total_records"] == 380
    assert old_report.price_points[-1].data_date == "2025-09-23"
    assert old_report.price_points[-1].close_price == Decimal("105")
    assert old_report.position is not None
    assert old_report.position.exposure_bp == 6667
    historical_report = reader.read_report(
        "2330", as_of_date="2025-09-25", price_limit=190,
        include_saved_source_options=False, include_current_ownership=False,
    )
    assert historical_report.position is None

    # 只改隔離行情與隔離交易紀錄，模擬兩個來源的新版本。
    with sqlite3.connect(config.db_file) as connection:
        connection.execute(
            'INSERT INTO daily_prices (日期, 證券代號, 開盤價, 最高價, 最低價, 收盤價, 成交股數) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            ("20250924", "2330", 110, 115, 108, 112, 1200),
        )
    portfolio.record_trade(
        stock_code="2317", stock_name="2317", side="buy", quantity=100,
        price=50, trade_date="2025-09-02", trade_id="b09-2317-next",
    )

    new_overview = updater.check_data_overview()
    new_report = reader.read_report(
        "2330", as_of_date="2025-10-04", price_limit=190,
        include_saved_source_options=False, include_current_ownership=False,
    )
    assert new_overview["daily_data"]["latest_date"] == "2025-09-24"
    assert new_overview["daily_data"]["total_records"] == 381
    assert new_report.price_points[-1].data_date == "2025-09-24"
    assert new_report.price_points[-1].close_price == Decimal("112")
    assert new_report.position is not None
    assert new_report.position.exposure_bp == 5000
    assert old_report.price_points[-1].data_date == "2025-09-23"
    assert old_report.position.exposure_bp == 6667
