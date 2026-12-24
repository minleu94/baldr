"""驗證 StockResearchReportDialog 抽離後的相容性、無循環依賴與訊號轉發。"""

from __future__ import annotations

import subprocess
import sys

from PySide6.QtWidgets import QApplication

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_dialog_old_and_new_entries_are_identical_and_no_circular_import() -> None:
    from ui_qt.views import stock_research_report_view as report_view
    from ui_qt.views.stock_research import dialog as dialog_mod

    assert report_view.StockResearchReportDialog is dialog_mod.StockResearchReportDialog

    for order in (
        "import ui_qt.views.stock_research.dialog as d; import ui_qt.views.stock_research_report_view as v; assert d.StockResearchReportDialog is v.StockResearchReportDialog",
        "import ui_qt.views.stock_research_report_view as v; import ui_qt.views.stock_research.dialog as d; assert d.StockResearchReportDialog is v.StockResearchReportDialog",
    ):
        completed = subprocess.run(
            [sys.executable, "-c", order],
            capture_output=True,
            text=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stderr or completed.stdout


def test_dialog_open_context_signal_forwarding_and_close() -> None:
    _app()
    from ui_qt.views.stock_research.dialog import StockResearchReportDialog

    class _StubService:
        def read_report(self, stock_code, *, context=None, cancel_callback=None):
            del context, cancel_callback
            return StockResearchReportDTO(stock_code=str(stock_code))

    dialog = StockResearchReportDialog(
        _StubService(),  # type: ignore[arg-type]
        ResearchStockContextDTO(stock_code="2330", stock_name="台積電"),
        stock_codes=("2330", "2317"),
    )
    assert dialog.windowTitle() == "個股研究報告｜2330"

    dialog.set_context(ResearchStockContextDTO(stock_code="2317", stock_name="鴻海"))
    assert dialog.windowTitle() == "個股研究報告｜2317"

    dialog.report_view.activeStockChanged.emit("2454")
    assert dialog.windowTitle() == "個股研究報告｜2454"

    import time

    dialog.report_view.request_close()
    dialog.close()
    deadline = time.monotonic() + 3.0
    while dialog.is_busy() and time.monotonic() < deadline:
        _app().processEvents()
        time.sleep(0.01)
    assert not dialog.is_busy()
