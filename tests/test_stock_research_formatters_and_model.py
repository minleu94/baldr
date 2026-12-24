"""驗證 StockReportTableModel 與純呈現格式器抽離後的行為與舊入口相容性。"""

from __future__ import annotations

from decimal import Decimal
import subprocess
import sys

from PySide6.QtCore import Qt


def test_table_model_and_formatters_old_and_new_entries_identical() -> None:
    from ui_qt.views import stock_research_report_view as report_view
    from ui_qt.views.stock_research import formatters as fmt_mod
    from ui_qt.views.stock_research import table_model as tm_mod

    assert report_view.StockReportTableModel is tm_mod.StockReportTableModel
    for name in (
        "_quality_label",
        "_decimal_text",
        "_integer_text",
        "_percent_text",
        "_bp_text",
        "_metric_text",
        "_stock_chart_metadata_text",
        "_report_conclusion",
        "_advice_summary",
    ):
        assert getattr(report_view, name) is getattr(fmt_mod, name)


def test_stock_report_table_model_standalone_behavior() -> None:
    from ui_qt.views.stock_research.table_model import StockReportTableModel

    model = StockReportTableModel(
        ("日期", "收盤價"),
        (("2026-09-04", "105.50"),),
        tooltips=(("日期提示", "精確值 105.5000"),),
        numeric_columns=(1,),
        foregrounds=((None, "#ef4444"),),
    )
    assert model.rowCount() == 1
    assert model.columnCount() == 2
    assert model.headerData(0, Qt.Horizontal, Qt.DisplayRole) == "日期"
    assert model.headerData(0, Qt.Vertical, Qt.DisplayRole) == "1"
    idx0 = model.index(0, 0)
    idx1 = model.index(0, 1)
    assert model.data(idx0, Qt.DisplayRole) == "2026-09-04"
    assert model.data(idx1, Qt.ToolTipRole) == "精確值 105.5000"
    assert model.data(idx1, Qt.TextAlignmentRole) == (Qt.AlignRight | Qt.AlignVCenter)
    assert model.data(idx1, Qt.ForegroundRole) is not None


def test_formatters_module_has_no_reverse_view_import_or_direct_qt_import() -> None:
    import ast
    from pathlib import Path

    fmt_path = Path(__file__).resolve().parents[1] / "ui_qt" / "views" / "stock_research" / "formatters.py"
    tree = ast.parse(fmt_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("PySide6")
            assert not node.module.startswith("ui_qt.views.stock_research_report_view")
        elif isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("PySide6")

    code = (
        "import sys; "
        "import ui_qt.views.stock_research.formatters as mod; "
        "assert 'ui_qt.views.stock_research_report_view' not in sys.modules; "
        "assert mod._decimal_text(None) == '—'"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_formatter_decimal_and_percent_output() -> None:
    from ui_qt.views.stock_research.formatters import _bp_text, _decimal_text, _percent_text

    assert _decimal_text(Decimal("1234.5")) == "1,234.50"
    assert _percent_text(Decimal("0.0525")) == "+5.25%"
    assert _bp_text(150) == "150 bp"
