"""獨立驗證 ui_qt.widgets.workbench_visuals 繪圖與輔助元件及舊入口相容性。"""

from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from ui_qt.widgets.workbench_visuals import (
    _ContentSizedAdviceTextBrowser,
    _HomeBreadthDonutWidget,
    _HomeDivergingBarWidget,
    _HomeDualForceBarWidget,
    _HomeProgressStripWidget,
    _HomeResponsiveResizeFilter,
    _WorkbenchTabs,
)


def _ensure_app() -> QApplication:
    app = QApplication.instance()
    if isinstance(app, QApplication):
        return app
    return QApplication([])


def test_workbench_visuals_has_no_reverse_import_of_workbench_view() -> None:
    source = Path("ui_qt/widgets/workbench_visuals.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            assert "workbench_view" not in node.module
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "workbench_view" not in alias.name

    code = (
        "import sys; "
        "import ui_qt.widgets.workbench_visuals as mod; "
        "assert 'ui_qt.views.workbench_view' not in sys.modules; "
        "assert hasattr(mod, '_HomeBreadthDonutWidget')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_old_and_new_workbench_visual_classes_are_identical() -> None:
    from ui_qt.views import workbench_view as view_mod
    from ui_qt.widgets import workbench_visuals as vis_mod

    for name in (
        "_WorkbenchTabs",
        "_ContentSizedAdviceTextBrowser",
        "_HomeBreadthDonutWidget",
        "_HomeResponsiveResizeFilter",
        "_HomeDualForceBarWidget",
        "_HomeProgressStripWidget",
        "_HomeDivergingBarWidget",
    ):
        assert getattr(view_mod, name) is getattr(vis_mod, name)


def test_drawing_widgets_render_valid_and_missing_states() -> None:
    _ensure_app()

    donut = _HomeBreadthDonutWidget()
    donut.resize(120, 120)
    donut.set_counts(None, None, None)
    assert "未知" in donut.toolTip()
    assert not donut.grab().isNull()

    donut.set_counts(600, 300, 100, quality="observed")
    assert "1,000 家" in donut.toolTip()
    assert not donut.grab().isNull()

    dual = _HomeDualForceBarWidget()
    dual.resize(160, 10)
    dual.set_values(None, None)
    assert not dual.grab().isNull()
    dual.set_values(28.5, 14.2)
    assert not dual.grab().isNull()

    strip = _HomeProgressStripWidget()
    strip.resize(160, 8)
    strip.set_ratio(None)
    assert not strip.grab().isNull()
    strip.set_ratio(0.75)
    assert strip._ratio == 0.75
    assert not strip.grab().isNull()

    div_pos = _HomeDivergingBarWidget(125, 250)
    div_pos.resize(100, 12)
    assert not div_pos.grab().isNull()
    div_neg = _HomeDivergingBarWidget(-80, 250)
    div_neg.resize(100, 12)
    assert not div_neg.grab().isNull()

    tabs = _WorkbenchTabs()
    p1, p2 = QLabel("page 1"), QLabel("page 2")
    tabs.addTab(p1, "一")
    tabs.addTab(p2, "二")
    tabs.setCurrentWidget(p2)
    assert tabs.currentWidget() is p2

    browser = _ContentSizedAdviceTextBrowser()
    browser.resize(240, 100)
    browser.setPlainText("測試內容\n" * 6)
    browser._fit_document_height()
    assert browser.minimumHeight() >= 80

    resized: list[int] = []
    host = QWidget()
    flt = _HomeResponsiveResizeFilter(host, on_resize=lambda: resized.append(1))
    assert flt.eventFilter(host, QEvent(QEvent.Type.Resize)) is False
    assert resized == [1]

    for w in (donut, dual, strip, div_pos, div_neg, tabs, browser, host):
        w.close()
