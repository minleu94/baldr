from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pandas as pd
from PySide6.QtCore import qInstallMessageHandler
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

from app_module.research_run_comparison_service import (
    ComparabilityStatus,
    NormalizedEquityResult,
)
from tests.test_ui_qt_unified_screener_workspace import _workspace
from tests.test_ui_qt_watchlist_product_layout import _View as _WatchlistView
from ui_qt.views.research_console_view import ResearchConsoleView
from ui_qt.views.research_lab.run_registry_compare_widget import (
    RunRegistryCompareWidget,
    _NormalizedEquityChart,
)
from ui_qt.views.runtime_view import RuntimeView
from ui_qt.views.watchlist_product_layout import WatchlistProductLayout
from ui_qt.views.workbench_view import UnifiedDecisionWorkbenchView
from ui_qt.widgets.personal_h20_research_widget import PersonalH20ResearchWidget
from ui_qt.widgets.screener_context_header import ScreenerContextHeader
from ui_qt.widgets.status_badge import ContextBanner, StatusBadge


def test_frontend_optimization_views_render_at_800x680_without_qss_warnings(
    tmp_path: Path,
) -> None:
    app = QApplication.instance() or QApplication([])
    messages: list[str] = []
    previous_handler = qInstallMessageHandler(
        lambda _kind, _context, message: messages.append(message)
    )
    screens: list[tuple[str, QWidget]] = []
    workbench: UnifiedDecisionWorkbenchView | None = None
    workspace = None
    try:
        shared = QWidget()
        shared_layout = QVBoxLayout(shared)
        for tone in ("neutral", "info", "success", "warning", "error"):
            shared_layout.addWidget(StatusBadge("狀態", tone=tone))
        shared_layout.addWidget(ContextBanner("唯讀研究脈絡", tone="info"))
        screens.append(("shared-status", shared))

        screens.append(("screener-context", ScreenerContextHeader()))

        class _WidgetCollector:
            def addWidget(self, _widget: QWidget) -> None:
                return

        host, workspace, _pages = _workspace(_WidgetCollector())
        workspace._timer.stop()
        workspace._reveal_timer.stop()
        screens.append(("unified-screener", host.main_splitter))

        workbench = UnifiedDecisionWorkbenchView(auto_refresh=False)
        screens.append(("workbench", workbench))

        registry_scroll = QScrollArea()
        registry_scroll.setWidgetResizable(True)
        registry_scroll.setWidget(RunRegistryCompareWidget(object()))
        screens.append(("registry-compare", registry_scroll))
        screens.append(("h20-research", PersonalH20ResearchWidget()))

        watchlist_view = _WatchlistView()
        watchlist_layout = WatchlistProductLayout(watchlist_view)
        assert watchlist_layout.install()
        screens.append(("watchlist", watchlist_view))

        screens.append(("research-console", ResearchConsoleView(auto_refresh=False)))
        screens.append(("runtime", RuntimeView()))

        dates = ("2026-01-02", "2026-01-05", "2026-01-06")
        chart = _NormalizedEquityChart()
        assert chart.set_result(
            NormalizedEquityResult(
                normalized={
                    "run-a": pd.DataFrame({"date": dates, "normalized_value": [10000, 10200, 10100]}),
                    "run-b": pd.DataFrame({"date": dates, "normalized_value": [10000, 9900, 10400]}),
                },
                date_intersection=list(dates),
                excluded_dates={"run-a": [], "run-b": []},
            ),
            status=ComparabilityStatus.COMPARABLE,
            run_labels={"run-a": "A", "run-b": "B"},
        )
        screens.append(("normalized-equity-chart", chart))

        image_root = tmp_path / "frontend-layout"
        image_root.mkdir()
        for name, widget in screens:
            widget.resize(800, 680)
            widget.show()
            app.processEvents()
            assert (widget.width(), widget.height()) == (800, 680), name
            assert widget.grab().save(str(image_root / f"{name}.png")), name
    finally:
        if workbench is not None:
            workbench.begin_shutdown()
        if workspace is not None:
            workspace._timer.stop()
            workspace._reveal_timer.stop()
            workspace.host.deleteLater()
        for _name, widget in reversed(screens):
            widget.close()
            widget.deleteLater()
        app.processEvents()
        qInstallMessageHandler(previous_handler)

    assert not [message for message in messages if "Could not parse stylesheet" in message]
