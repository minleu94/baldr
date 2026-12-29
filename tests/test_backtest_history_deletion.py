import os
from types import SimpleNamespace
from unittest.mock import MagicMock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QListWidget, QListWidgetItem, QMessageBox

from ui_qt.views.backtest.history_deletion import delete_history_runs, describe_history_deletion
from ui_qt.views.backtest_view import BacktestView


@pytest.fixture
def qapp():
    return QApplication.instance() or QApplication([])


def test_batch_delete_reports_exact_successes_and_failures_without_real_io():
    repo = MagicMock()
    repo.load_run.side_effect = [SimpleNamespace(run_name="甲"), SimpleNamespace(run_name="乙"), None]
    repo.delete_run.side_effect = [True, False, RuntimeError("unavailable")]
    result = delete_history_runs(repo, ["a", "", "b", "c"], MagicMock())
    assert result.deleted_ids == ("a",)
    assert result.failed_names == ("乙", "c")
    assert describe_history_deletion(result) == ("warning", "部分成功", "成功刪除 1 個結果\n失敗 2 個結果:\n乙\nc")


def test_rejected_confirmation_never_calls_repository_delete(qapp, monkeypatch):
    view = BacktestView(MagicMock(), config=None)
    repo = MagicMock()
    view.run_repository = repo
    view.result_panel.history_list = QListWidget(view)
    item = QListWidgetItem("原結果")
    item.setData(Qt.ItemDataRole.UserRole, "run-a")
    view.history_list.addItem(item)
    item.setSelected(True)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.No)
    try:
        view._delete_history_runs()
        repo.delete_run.assert_not_called()
        repo.load_run.assert_not_called()
    finally:
        view.close()
