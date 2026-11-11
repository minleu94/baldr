import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog, QListWidgetItem, QTextEdit

from app_module.research_history_lookup import ResearchHistoryEntry
from ui_qt.views.backtest.result_panel import ResearchHistoryLookupWidget


def test_selected_run_shows_metadata_evidence_summary_and_keeps_raw_metadata(monkeypatch):
    app = QApplication.instance() or QApplication([])
    metadata = {
        "run_id": "fixture-run",
        "run_type": "single_backtest",
        "start_date": "2026-01-01",
        "end_date": "2026-06-30",
        "universe": ["2330", "2317"],
        "fee_bp_x100": 1425,
        "slippage_bp_x100": 500,
        "data_cutoff_date": "2026-06-30",
        "data_fingerprint": "sha256:fixture",
        "data_manifest": {
            "qualification": {"historical_pit_eligible": False}
        },
        "benchmark_results": {"taiex": {"total_return": "0.1"}},
    }
    entry = ResearchHistoryEntry(
        source_kind="registry",
        run_type="single_backtest",
        run_id="fixture-run",
        run_name="Fixture",
        stock_code="",
        start_date=metadata["start_date"],
        end_date=metadata["end_date"],
        created_at="2026-07-01",
        metadata_sha256="a" * 64,
        context_sha256="b" * 64,
        metadata_json=json.dumps(metadata),
        result_supported=True,
        unsupported_reason="",
    )
    widget = ResearchHistoryLookupWidget(object(), lambda _entry: None)
    item = QListWidgetItem("Fixture")
    item.setData(Qt.ItemDataRole.UserRole, entry)
    widget.entries.addItem(item)
    widget.entries.setCurrentRow(0)

    status = widget.status.text()
    assert "期間 2026-01-01～2026-06-30" in status
    assert "母體 2 檔（成員完整性未核）" in status
    assert "費率 14.25 bp／滑價 5 bp" in status
    assert "歷史 PIT 宣告 保存值為 false" in status
    assert "同期／同母體相容性未核" in status
    assert "樣本／outcome 成熟度未由本 run metadata 核驗" in status
    assert "不授予比較資格、有效績效或正式接受" in status

    opened: list[str] = []
    monkeypatch.setattr(
        QDialog,
        "exec",
        lambda dialog: opened.append(dialog.findChild(QTextEdit).toPlainText()),
    )
    widget.metadata_button.click()
    assert opened and "--- 保存證據摘要 ---" in opened[0]
    assert "metadata hash：" + "a" * 64 in opened[0]
    assert json.dumps(metadata) in opened[0]
    widget.close()
