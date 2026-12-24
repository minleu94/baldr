"""驗證 summary_tab.py 可不依賴 StockResearchReportView 獨立建構摘要骨架與四項摘要卡。"""

from __future__ import annotations

import subprocess
import sys

from PySide6.QtWidgets import QApplication, QGroupBox, QVBoxLayout, QWidget

from app_module.stock_research_report_dtos import StockResearchReportDTO


def _app() -> QApplication:
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    assert isinstance(instance, QApplication)
    return instance


def test_summary_tab_has_no_reverse_view_import() -> None:
    code = (
        "import sys; "
        "import ui_qt.views.stock_research.summary_tab as mod; "
        "assert 'ui_qt.views.stock_research_report_view' not in sys.modules; "
        "assert hasattr(mod, 'build_summary_shell')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_build_summary_shell_and_render_facets_standalone() -> None:
    _app()
    from ui_qt.views.stock_research.summary_tab import (
        build_summary_shell,
        render_summary_facets,
    )

    focused: list[str] = []
    h20_clicks: list[bool] = []
    host = QWidget()
    layout = QVBoxLayout(host)
    widgets = build_summary_shell(
        layout,
        on_focus_section=focused.append,
        on_request_personal_h20=lambda: h20_clicks.append(True),
        on_toggle_five_questions=lambda _checked: None,
        on_toggle_summary_details=lambda _checked: None,
        on_toggle_summary_sources=lambda _checked: None,
    )
    assert widgets.summary_focus is not None
    assert "latest_price" in widgets.summary_values

    widgets.overview_open_chart_button.click()
    assert focused == ["main_chart"]

    render_summary_facets(
        widgets.summary_facets_layout,
        StockResearchReportDTO(stock_code="2330"),
        on_focus_section=focused.append,
    )
    assert host.findChild(QGroupBox, "stockResearchSummaryFacet_營收") is not None
    assert host.findChild(QGroupBox, "stockResearchSummaryFacet_法人") is not None
    assert host.findChild(QGroupBox, "stockResearchSummaryFacet_信用") is not None
    assert host.findChild(QGroupBox, "stockResearchSummaryFacet_集保") is not None
