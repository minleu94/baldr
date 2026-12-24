"""驗證 StockPriceChartWidget 抽離後的舊入口相容性與無反向依賴。"""

from __future__ import annotations

import subprocess
import sys


def test_stock_price_chart_old_and_new_entries_share_exact_class() -> None:
    from ui_qt.views import daily_market_technical_price_stock_v1_view as daily_tech_view
    from ui_qt.views import stock_research_report_view as report_view
    from ui_qt.widgets import stock_price_chart as chart_module

    assert report_view.StockPriceChartWidget is chart_module.StockPriceChartWidget
    assert daily_tech_view.StockPriceChartWidget is chart_module.StockPriceChartWidget
    assert report_view._price_direction_color is chart_module._price_direction_color
    assert report_view._chart_grid_tick_values is chart_module._chart_grid_tick_values
    assert report_view._chart_moving_average_text is chart_module._chart_moving_average_text
    assert report_view._chart_exact_decimal_text is chart_module._chart_exact_decimal_text
    assert report_view._chart_integer_text is chart_module._chart_integer_text
    assert report_view._volume_scale_text is chart_module._volume_scale_text
    assert report_view._price_chart_range_text is chart_module._price_chart_range_text
    assert report_view._ohlc_point_completeness_text is chart_module._ohlc_point_completeness_text


def test_stock_price_chart_module_has_no_reverse_view_import() -> None:
    code = (
        "import sys; "
        "import ui_qt.widgets.stock_price_chart as mod; "
        "view_mods = [name for name in sys.modules if name == 'ui_qt.views' or name.startswith('ui_qt.views.')]; "
        "assert not view_mods, f'unexpected view imports: {view_mods}'; "
        "assert hasattr(mod, 'StockPriceChartWidget')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
