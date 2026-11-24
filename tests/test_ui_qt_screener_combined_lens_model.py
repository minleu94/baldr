"""跨組合表格顯示 application 投影的確定命中與分母。"""

from PySide6.QtCore import Qt

from app_module.screener_lens_projection import LensCandidate, LensResult, LensSourcePin, project_combined_lenses
from ui_qt.models.screener_combined_lens_model import ScreenerCombinedLensModel


def test_table_uses_checked_projection_and_clears_without_fabricating_zero_rows() -> None:
    pin = LensSourcePin("source", "sha", "2026-11-20", "2026-11-19")
    first = LensResult("ma", "均線", "q1", pin, (LensCandidate("2330", "match"),), 1, 1, True, True, True)
    second = LensResult("kd", "KD", "q2", pin, (LensCandidate("2330", "match"),), 1, 1, True, True, True)
    model = ScreenerCombinedLensModel()
    model.set_projection(project_combined_lenses((first, second)))
    assert model.rowCount() == 1
    assert model.data(model.index(0, 0)) == "2330"
    assert model.data(model.index(0, 1)) == "2/2"
    assert model.data(model.index(0, 2)) == "均線、KD"
    assert model.data(model.index(0, 0), Qt.ItemDataRole.UserRole).lens_ids == ("ma", "kd")
    model.set_projection(None)
    assert model.rowCount() == 0
