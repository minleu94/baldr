from unittest.mock import MagicMock

from ui_qt.views.watchlist.column_sizing import fit_watchlist_columns


def test_column_sizing_samples_only_first_fifty_and_applies_minimum():
    table, model, header, cell_metrics, header_metrics, clamp = [MagicMock() for _ in range(6)]
    table.horizontalHeader.return_value = header
    table.fontMetrics.return_value = cell_metrics
    header.fontMetrics.return_value = header_metrics
    cell_metrics.horizontalAdvance.side_effect = lambda text: len(text) * 2
    header_metrics.horizontalAdvance.return_value = 10
    header.sectionSize.return_value = 0
    model.rowCount.return_value = 1000
    model.column_values.return_value = ["A"] * 50 + ["Z" * 10000] * 950

    fit_watchlist_columns(table, model, ("證券代號",), clamp)

    assert cell_metrics.horizontalAdvance.call_count == 50
    assert header.resizeSection.call_args_list[0].args == (0, 38)
    assert header.resizeSection.call_args_list[-1].args == (0, 80)
    clamp.assert_called_once_with(table)
