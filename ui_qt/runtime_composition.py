"""Runtime Observatory 的 Qt composition coordinator。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_module.a0_prospective_read_service import A0ProspectiveReadService
from app_module.runtime_services.environment_readiness_service import (
    EnvironmentReadinessService,
)


@dataclass(frozen=True)
class RuntimeUiComposition:
    controller: Any
    bridge: Any
    view: Any
    timer: Any


def build_runtime_ui_composition(
    *,
    project_root: Path,
    parent: Any,
    dependencies: dict[str, Any],
    scheduled_output_root: Path | None = None,
    environment_roots: tuple[Path, Path] | None = None,
    defer_until_visible: bool = False,
) -> RuntimeUiComposition:
    controller_kwargs: dict[str, Any] = {
        "scheduled_output_root": scheduled_output_root,
    }
    if environment_roots is not None:
        service_factory = dependencies.get(
            "EnvironmentReadinessService",
            EnvironmentReadinessService,
        )
        controller_kwargs["environment_readiness_service"] = service_factory(
            environment_roots[0],
            environment_roots[1],
        )
    controller = dependencies["RuntimeController"](
        str(project_root / "runtime"),
        **controller_kwargs,
    )
    bridge = dependencies["QtRuntimeBridge"](controller.event_bus, parent)
    view = dependencies["RuntimeView"](parent=parent)
    bridge.state_updated.connect(view.on_state_updated)
    bridge.health_updated.connect(view.on_health_updated)
    bridge.event_received.connect(view.on_event_received)
    bridge.scheduled_operations_updated.connect(view.on_scheduled_operations_updated)
    environment_signal = getattr(bridge, "environment_readiness_updated", None)
    environment_slot = getattr(view, "on_environment_readiness_updated", None)
    if environment_signal is not None and callable(environment_slot):
        environment_signal.connect(environment_slot)
    timer = dependencies["QTimer"](parent)
    timer.timeout.connect(controller.poll_updates)

    a0_service: A0ProspectiveReadService | None = None
    if isinstance(project_root, Path) and callable(getattr(view, "on_a0_dashboard_updated", None)):
        a0_service = A0ProspectiveReadService(project_root)
        a0_widget = getattr(view, "a0_dashboard_widget", None)
        refresh_signal = getattr(a0_widget, "refresh_requested", None)
        if refresh_signal is not None:
            refresh_signal.connect(lambda: view.on_a0_dashboard_updated(a0_service.load_snapshot()))

    if defer_until_visible and callable(getattr(view, "installEventFilter", None)):
        from PySide6.QtCore import QEvent, QObject

        class _RuntimeVisibilityPollFilter(QObject):
            def __init__(self, target_view: Any) -> None:
                super().__init__(target_view)
                self._a0_loaded = False

            def _activate(self) -> None:
                controller.poll_updates()
                if a0_service is not None and not self._a0_loaded:
                    self._a0_loaded = True
                    view.on_a0_dashboard_updated(a0_service.load_snapshot())
                if not timer.isActive():
                    timer.start(1000)

            def eventFilter(self, watched: Any, event: Any) -> bool:
                if watched is view:
                    ev_type = event.type()
                    if ev_type == QEvent.Type.Show:
                        self._activate()
                    elif ev_type == QEvent.Type.Hide:
                        if timer.isActive():
                            timer.stop()
                return False

        visibility_filter = _RuntimeVisibilityPollFilter(view)
        view.installEventFilter(visibility_filter)
        view._runtime_visibility_poll_filter = visibility_filter
        if callable(getattr(view, "isVisible", None)) and view.isVisible():
            visibility_filter._activate()
    else:
        # 首次 render 不能等待 1 秒 timer，否則 Runtime 初始畫面會把所有唯讀
        # readiness 狀態顯示成「尚未讀取」。poll_updates 只發布已存在的 snapshot，
        # 不會建立目錄、probe 檔或初始化 SQLite。
        controller.poll_updates()
        if a0_service is not None:
            view.on_a0_dashboard_updated(a0_service.load_snapshot())
        timer.start(1000)
    return RuntimeUiComposition(
        controller=controller,
        bridge=bridge,
        view=view,
        timer=timer,
    )
