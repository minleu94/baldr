from decimal import Decimal
from types import SimpleNamespace

from ui_qt.views.industry_theme.heatmap_order import heatmap_metric_value, order_heatmap_rows


def test_heatmap_order_preserves_coverage_and_high_low_page_order():
    def row(value, coverage):
        return SimpleNamespace(
            chain_name='產業', theme_name=f'{value:02}',
            mean_return_pct=Decimal(value), turnover_twd=Decimal(value * 10),
            coverage=SimpleNamespace(members=2, returns=coverage, turnover=coverage, institutional_shares=coverage),
        )

    rows = [row(value, 2) for value in range(20)] + [row(50, 1)]
    ordered, max_turnover = order_heatmap_rows(rows, 'return')
    assert [int(item.theme_name) for item in ordered] == list(range(19, 10, -1)) + list(range(8, -1, -1)) + [10, 9, 50]
    assert max_turnover == Decimal(190)
    assert heatmap_metric_value(ordered[-1], 'return') == (False, None)
