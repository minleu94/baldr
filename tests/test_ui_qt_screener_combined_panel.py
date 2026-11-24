"""綜合名單可閱讀已核對投影並在窄版返回原選取。"""

from PySide6.QtWidgets import QApplication

from app_module.screener_lens_projection import LensCandidate, LensResult, LensSourcePin, project_combined_lenses
from ui_qt.widgets.screener_combined_panel import ScreenerCombinedPanel


def test_narrow_detail_returns_to_same_stock_and_exposes_source_evidence() -> None:
    app = QApplication.instance() or QApplication([])
    pin = LensSourcePin("技術母體", "sha-a", "2026-11-20", "2026-11-19")
    rows = (LensCandidate("2330", "match", reasons=("均線上穿",), warnings=("研究用",)),)
    result = LensResult("ma", "均線", "q1", pin, rows, 1, 1, True, True, True)
    panel = ScreenerCombinedPanel()
    panel.set_projection(project_combined_lenses((result,)))
    panel.set_compact(True)
    panel.table.setCurrentIndex(panel.model.index(0, 0))
    assert panel.table.isHidden()
    assert not panel.detail.isHidden()
    assert "均線上穿" in panel.evidence_text.toPlainText()
    assert "sha-a" in panel.evidence_text.toPlainText()
    requests: list[str] = []
    panel.lens_requested.connect(requests.append)
    panel.lens_buttons.itemAt(0).widget().click()
    assert requests == ["ma"]
    panel.return_to_list()
    assert panel.table.currentIndex().row() == 0
    assert not panel.table.isHidden()
    panel.close()
    app.processEvents()
