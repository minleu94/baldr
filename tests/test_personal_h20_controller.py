"""驗證 PersonalH20Controller 的世代作廢、來源核驗、PIT 特徵日守衛與無 ui_qt.main 反向依賴。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app_module.research_session import ResearchStockContextDTO


def test_personal_h20_controller_has_no_reverse_import_of_main() -> None:
    code = (
        "import sys; "
        "import ui_qt.personal_h20_controller as mod; "
        "assert 'ui_qt.main' not in sys.modules; "
        "assert hasattr(mod, 'PersonalH20Controller')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_personal_h20_controller_clear_and_cancel_semantics() -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctrl = PersonalH20Controller()
    cancelled: list[tuple[bool, bool]] = []

    class _FakeWorker:
        def isRunning(self) -> bool:
            return True

        def cancel(self, *, cooperative: bool = True, wait: bool = False) -> None:
            cancelled.append((cooperative, wait))

    cleared = {"chart": 0, "summary": 0, "text": ""}
    workspace = SimpleNamespace(
        report_view=SimpleNamespace(
            clear_personal_h20_price_chart=lambda: cleared.__setitem__("chart", cleared["chart"] + 1),
            personal_h20_label=SimpleNamespace(setText=lambda text: cleared.__setitem__("text", text)),
        ),
        clear_personal_h20_saved_summary=lambda: cleared.__setitem__("summary", cleared["summary"] + 1),
    )

    ctrl.worker = _FakeWorker()
    ctrl.saved_evidence = object()
    g0 = ctrl.generation
    ctrl.clear_product(workspace)

    assert ctrl.generation == g0 + 1
    assert ctrl.worker is not None  # 保留參考直到 native_thread_finished 才釋放，避免 QThread 提早銷毀
    assert ctrl.saved_evidence is None
    assert cancelled == [(True, False)]
    assert cleared["chart"] == 1
    assert cleared["summary"] == 1
    assert "等待此股受驗預測" in cleared["text"]


def test_personal_h20_controller_saved_feature_date_pit_guard() -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctx = ResearchStockContextDTO(stock_code="2330", decision_date="2026-09-14", data_date="2026-09-11")
    sel = SimpleNamespace(
        symbol="2330",
        sample_id="s1",
        prediction_id="p1",
        capture_sha256="sha256:" + "a" * 64,
        manifest_sha256="m1",
        candidate_id="c1",
        contract_hash="h1",
        cycle_id="cy1",
    )
    ref = SimpleNamespace(
        manifest_sha256="m1",
        cycle_id="cy1",
        decision_date="2026-09-14",
    )
    valid_cohort = SimpleNamespace(
        manifest_sha256="m1",
        candidate_id="c1",
        contract_hash="h1",
        cycle_id="cy1",
        decision_date="2026-09-14",
        rows=(
            SimpleNamespace(
                symbol="2330",
                status="available",
                sample_id="s1",
                prediction_id="p1",
                capture_sha256="sha256:" + "a" * 64,
                decision_date="2026-09-14",
                source_date="2026-09-11",
                feature_as_of_date="2026-09-11",
            ),
        ),
    )
    assert PersonalH20Controller.saved_feature_date(ctx, sel, ref, cohort=valid_cohort) == "2026-09-11"

    # Look-ahead guard: feature_as_of_date >= decision_date rejected!
    future_cohort = SimpleNamespace(
        **{
            **valid_cohort.__dict__,
            "rows": (
                SimpleNamespace(
                    **{**valid_cohort.rows[0].__dict__, "feature_as_of_date": "2026-09-14"}
                ),
            ),
        }
    )
    assert PersonalH20Controller.saved_feature_date(ctx, sel, ref, cohort=future_cohort) == ""


def test_personal_h20_controller_rejects_mismatched_bookmark_origin(tmp_path: Path) -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctrl = PersonalH20Controller()
    ctx = ResearchStockContextDTO(stock_code="2382", source_kind="personal_h20_research_bookmark")
    assert (
        ctrl.bookmark_origin_for_context(
            ctx, get_configuration=lambda: (tmp_path, tmp_path / "cfg.json")
        )
        is None
    )


def test_personal_h20_controller_handle_bookmark_context_rejects_mismatched_origin(
    tmp_path: Path,
) -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller, PersonalH20HostPort

    ctrl = PersonalH20Controller()
    recorded: list[tuple[object, object, bool]] = []
    workspace = SimpleNamespace(
        report_view=SimpleNamespace(
            _closing=False,
            clear_personal_h20_price_chart=lambda: None,
            personal_h20_label=SimpleNamespace(setText=lambda _t: None),
        ),
        clear_personal_h20_saved_summary=lambda: None,
        set_personal_h20_saved_evidence=lambda ev, *, context, retry_allowed=True: recorded.append(
            (ev, context, retry_allowed)
        ),
    )
    host = PersonalH20HostPort(
        get_workspace=lambda: workspace,
        get_research_widget=lambda: None,
        get_watchlist_service=lambda: None,
        get_watchlist_view=lambda: None,
        get_report_service=lambda: None,
        get_parent_widget=lambda: None,
        is_shutdown_requested=lambda: False,
        get_configuration=lambda: (tmp_path, tmp_path / "cfg.json"),
        get_sqlite_read_root=lambda: None,
        show_status=lambda _m: None,
        open_stock_research_context=lambda _c: None,
        ensure_loading_visible=lambda: None,
        get_refresh_button=lambda: None,
        get_loading_label=lambda: None,
        get_cancel_read_button=lambda: None,
        get_loading_timer=lambda: None,
        get_read_started_at=lambda: 0.0,
        set_read_started_at=lambda _v: None,
        get_read_phase=lambda: "",
        set_read_phase=lambda _v: None,
        dialog_cls=lambda *a, **k: None,
    )
    ctx = ResearchStockContextDTO(stock_code="2382", source_kind="personal_h20_research_bookmark")
    ctrl.handle_bookmark_context(host, ctx)

    assert len(recorded) == 1
    ev, saved_ctx, retry_allowed = recorded[0]
    assert saved_ctx == ctx
    assert retry_allowed is False
    assert getattr(ev, "status", None) == "unavailable"
    assert getattr(ev, "reason", None) == "personal_h20_bookmark_origin_identity_mismatch"


def test_mainwindow_shutdown_dependencies_invokes_h20_cancel_all_workers() -> None:
    from ui_qt.main import MainWindow
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctrl = PersonalH20Controller()
    cancelled: list[str] = []

    class _FakeWorker:
        def __init__(self, name: str) -> None:
            self._name = name

        def isRunning(self) -> bool:
            return True

        def cancel(self, *, cooperative: bool = True, wait: bool = False) -> None:
            assert cooperative is True
            assert wait is False
            cancelled.append(self._name)

    ctrl.worker = _FakeWorker("product")
    ctrl.cohort_worker = _FakeWorker("cohort")
    ctrl.bookmark_worker = _FakeWorker("bookmark")
    ctrl.return_worker = _FakeWorker("return")

    stopped = []
    stub_window = SimpleNamespace(
        _h20_controller=ctrl,
        _personal_h20_loading_timer=SimpleNamespace(stop=lambda: stopped.append(True)),
        _record_shutdown_message=lambda _m: None,
    )
    MainWindow._request_shutdown_dependencies(stub_window, send_cancel=True)

    assert stopped == [True]
    assert cancelled == ["product", "cohort", "bookmark", "return"]
    assert ctrl.cancel_requested is True

@pytest.mark.parametrize("shutdown", [True, False])
def test_cohort_late_callbacks_do_not_touch_closed_ui(tmp_path, monkeypatch, shutdown) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent, QObject, QTimer, Signal
    from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget
    from shiboken6 import isValid
    from ui_qt.personal_h20_controller import PersonalH20Controller, PersonalH20HostPort

    app = QApplication.instance() or QApplication([])
    assert app is not None
    ctrl = PersonalH20Controller()
    closing = False

    class Widget(QWidget):
        def __init__(self):
            super().__init__()
            self._closing = False
            self.summary_label = QLabel(self)
            self.scope_verification = QLabel(self)

        def clear_error_summary_text(self):
            pass

    class Worker(QObject):
        progress = Signal(str, int)
        finished = Signal(object)
        error = Signal(str)
        native_thread_finished = Signal()

        def __init__(self, *args, **kwargs):
            super().__init__()

        def start(self):
            pass

    widget = Widget()
    timer = QTimer()
    timer.setInterval(10000)
    loading = QLabel()
    refresh = QPushButton()
    cancel = QPushButton()
    events = []
    monkeypatch.setattr("ui_qt.workers.task_worker.TaskWorker", Worker)
    host = PersonalH20HostPort(
        get_workspace=lambda: None, get_research_widget=lambda: widget,
        get_watchlist_service=lambda: None, get_watchlist_view=lambda: None,
        get_report_service=lambda: None, get_parent_widget=lambda: None,
        is_shutdown_requested=lambda: closing,
        get_configuration=lambda: (tmp_path, tmp_path / "cfg.json"),
        get_sqlite_read_root=lambda: tmp_path, show_status=events.append,
        open_stock_research_context=lambda _c: None, ensure_loading_visible=lambda: None,
        get_refresh_button=lambda: refresh, get_loading_label=lambda: loading,
        get_cancel_read_button=lambda: cancel, get_loading_timer=lambda: timer,
        get_read_started_at=lambda: 0.0, set_read_started_at=lambda _v: None,
        get_read_phase=lambda: "", set_read_phase=lambda _v: events.append(_v),
        dialog_cls=lambda *a, **k: None,
    )
    ctrl.refresh_cohort(host)
    worker = ctrl.cohort_worker
    assert worker is not None and timer.isActive()
    events.clear()
    if shutdown:
        closing = True
    else:
        widget.deleteLater()
        QCoreApplication.sendPostedEvents(widget, QEvent.DeferredDelete)
        assert not isValid(widget)
    worker.progress.emit("late", 1)
    worker.finished.emit(object())
    worker.error.emit("late error")
    worker.native_thread_finished.emit()
    assert ctrl.cohort_worker is None
    assert not timer.isActive()
    assert events == []
    assert not refresh.isEnabled()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
