"""MainWindow 個人 H20 模型研究完整流程控制器（無 ui_qt.main 反向依賴）。

集中擁有以下完整執行路徑：
- 書籤開啟、書籤來源核驗、背景重驗、過期回呼丟棄與圖表旁路投影
- 保存母體下鑽、cohort 刷新、重核與取消
- 單股報告的 H20 產品讀取
- 個人收藏背景準備與寫入
- 另開一般現況研究視窗
- 同次核驗返回與視窗關閉時的合作式 worker 取消
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import time
from typing import Any

from PySide6.QtCore import QObject, Qt
from shiboken6 import isValid

from app_module.research_session import ResearchStockContextDTO


@dataclass(frozen=True)
class PersonalH20HostPort:
    """MainWindow 提供給 PersonalH20Controller 的明確介面，避免反向依賴 MainWindow。"""

    get_workspace: Callable[[], Any]
    get_research_widget: Callable[[], Any]
    get_watchlist_service: Callable[[], Any]
    get_watchlist_view: Callable[[], Any]
    get_report_service: Callable[[], Any]
    get_parent_widget: Callable[[], Any]
    is_shutdown_requested: Callable[[], bool]
    get_configuration: Callable[[], tuple[Path, Path]]
    get_sqlite_read_root: Callable[[], Path | None]
    show_status: Callable[[str], None]
    open_stock_research_context: Callable[[ResearchStockContextDTO], None]
    ensure_loading_visible: Callable[[], None]
    get_refresh_button: Callable[[], Any]
    get_loading_label: Callable[[], Any]
    get_cancel_read_button: Callable[[], Any]
    get_loading_timer: Callable[[], Any]
    get_read_started_at: Callable[[], float]
    set_read_started_at: Callable[[float], None]
    get_read_phase: Callable[[], str]
    set_read_phase: Callable[[str], None]
    dialog_cls: Callable[..., Any]

    def ui_available(self, *objects: Any) -> bool:
        """回呼執行前確認視窗與指定 Qt 元件尚可安全存取。"""
        return not self.is_shutdown_requested() and all(
            not isinstance(obj, QObject) or isValid(obj)
            for obj in (self.get_parent_widget(), *objects)
        )


class PersonalH20Controller:
    """集中管理個人 H20 保存清單、書籤重開、證據重核、背景 worker 與取消生命週期。"""

    def __init__(self) -> None:
        self.generation: int = 0
        self.cohort_generation: int = 0
        self.cancel_requested: bool = False
        self.worker: Any = None
        self.cohort_worker: Any = None
        self.bookmark_worker: Any = None
        self.return_worker: Any = None
        self.saved_context: Any = None
        self.saved_reference: Any = None
        self.saved_evidence: Any = None
        self.bookmark_origin: tuple[Any, ...] | None = None
        self.bookmark_evidence: Any = None
        self.cohort_reference: Any = None
        self.cohort_view: Any = None
        self.origin_view: Any = None
        self.research_origin: Any = None
        self.current_research_dialogs: dict[tuple[str, ...], Any] = {}

    def clear_product(self, workspace: Any = None) -> None:
        """作廢目前 H20 產品讀取世代、合作式取消進行中 worker 並清理呈現。"""

        self.generation += 1
        worker = self.worker
        if worker is not None:
            try:
                if hasattr(worker, "isRunning") and worker.isRunning():
                    worker.cancel(wait=False)
            except RuntimeError:
                pass
        self.saved_context = None
        self.saved_reference = None
        self.saved_evidence = None
        self.bookmark_evidence = None
        if workspace is not None and (not isinstance(workspace, QObject) or isValid(workspace)):
            report_view = getattr(workspace, "report_view", None)
            if isinstance(report_view, QObject) and not isValid(report_view):
                return
            clear_chart = getattr(report_view, "clear_personal_h20_price_chart", None)
            if callable(clear_chart):
                clear_chart()
            label = getattr(report_view, "personal_h20_label", None)
            if label is not None and (not isinstance(label, QObject) or isValid(label)) and hasattr(label, "setText"):
                label.setText("個人 H20 模型：等待此股受驗預測")
            clear_summary = getattr(workspace, "clear_personal_h20_saved_summary", None)
            if callable(clear_summary):
                clear_summary()

    def open_bookmark_state(
        self,
        value: object,
        *,
        shutdown_requested: bool,
        get_configuration: Callable[[], tuple[Path, Path]],
        on_open_context: Callable[[ResearchStockContextDTO], None],
        on_status_message: Callable[[str], None],
    ) -> ResearchStockContextDTO | None:
        """只沿收藏控制項已核的原版本開啟歷史研究。"""

        from app_module.recommendation.personal_h20_bookmark_product_evidence import (
            project_personal_h20_bookmark_product_evidence,
        )
        from app_module.recommendation.personal_h20_research_bookmark import (
            PersonalH20ResearchBookmarkState,
        )

        if not isinstance(value, PersonalH20ResearchBookmarkState) or shutdown_requested:
            return None
        try:
            project_personal_h20_bookmark_product_evidence(value)
            market_root, config_path = get_configuration()
        except (OSError, TypeError, ValueError) as exc:
            on_status_message("原 H20 收藏無法核驗：" + str(exc)[:300])
            return None
        bookmark, row = value.bookmark, value.selected_row
        context = ResearchStockContextDTO(
            stock_code=row.symbol,
            decision_date=bookmark.decision_date,
            data_date=row.source_date or "",
            result_id="",
            identity_status="personal_research_only",
            source_snapshot_id=bookmark.cycle_id,
            source_snapshot_hash=bookmark.manifest_sha256,
            profile_id=bookmark.source_candidate_id,
            source_id=bookmark.bookmark_id,
            source_version=bookmark.source_contract_hash,
            source_kind="personal_h20_research_bookmark",
            source_label="原版本個人 H20 研究收藏；效果與自然結果尚待核驗",
            source_workspace="watchlist",
        )
        self.bookmark_origin = (context, value, market_root, config_path)
        on_open_context(context)
        return context

    def bookmark_origin_for_context(
        self,
        context: object,
        *,
        get_configuration: Callable[[], tuple[Path, Path]],
    ) -> tuple[Any, ...] | None:
        """核對書籤來源的 10 項精確欄位與設定錨點。"""

        from app_module.recommendation.personal_h20_research_bookmark import (
            PersonalH20ResearchBookmarkState,
        )

        origin = self.bookmark_origin
        if (
            getattr(context, "source_kind", None) != "personal_h20_research_bookmark"
            or not isinstance(origin, tuple)
            or len(origin) != 4
            or origin[0] != context
            or not isinstance(origin[1], PersonalH20ResearchBookmarkState)
        ):
            return None
        bookmark = origin[1].bookmark
        try:
            configured = get_configuration() == (origin[2], origin[3])
        except (OSError, TypeError, ValueError):
            configured = False
        if (
            not configured
            or getattr(context, "source_workspace", None) != "watchlist"
            or getattr(context, "stock_code", None) != bookmark.stock_code
            or getattr(context, "source_id", None) != bookmark.bookmark_id
            or getattr(context, "source_snapshot_hash", None) != bookmark.manifest_sha256
            or getattr(context, "source_snapshot_id", None) != bookmark.cycle_id
            or getattr(context, "source_version", None) != bookmark.source_contract_hash
            or getattr(context, "profile_id", None) != bookmark.source_candidate_id
            or getattr(context, "decision_date", None) != bookmark.decision_date
        ):
            return None
        return origin

    def handle_bookmark_context(
        self,
        host: PersonalH20HostPort,
        context: object,
        *,
        force: bool = False,
    ) -> None:
        """收藏摘要與報告獨立；重驗只讀原 bookmark，不碰 current reference。"""

        from app_module.recommendation.personal_h20_bookmark_product_evidence import (
            project_personal_h20_bookmark_product_evidence,
        )
        from app_module.recommendation.personal_h20_price_chart import (
            PersonalH20BookmarkVerifiedViewV1,
            personal_h20_bookmark_identity_sha256,
            project_personal_h20_bookmark_price_chart,
        )
        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )
        from app_module.recommendation.personal_h20_research_bookmark import (
            PersonalH20ResearchBookmarkState,
        )
        from scripts.scheduled.personal_h20_bookmark_read_session import (
            read_personal_h20_research_bookmark_view_with_session,
        )
        from ui_qt.workers.task_worker import TaskWorker

        workspace = host.get_workspace()
        if workspace is None:
            return
        origin = self.bookmark_origin_for_context(
            context,
            get_configuration=host.get_configuration,
        )
        if origin is None:
            self.clear_product(workspace)
            workspace.set_personal_h20_saved_evidence(
                PersonalH20ProductEvidence(
                    stock_code=str(getattr(context, "stock_code", "") or "unknown"),
                    status="unavailable",
                    reason="personal_h20_bookmark_origin_identity_mismatch",
                ),
                context=context,
                retry_allowed=False,
            )
            return
        if host.is_shutdown_requested() or workspace.report_view._closing:
            return
        _context, state, market_root, config_path = origin
        bookmark = state.bookmark
        sqlite_read_root = host.get_sqlite_read_root()
        self.clear_product(workspace)
        generation = self.generation

        def current() -> bool:
            if not host.ui_available(workspace, workspace.report_view, workspace.personal_h20_saved_summary):
                return False
            latest_origin = self.bookmark_origin_for_context(
                context,
                get_configuration=host.get_configuration,
            )
            return (
                generation == self.generation
                and not host.is_shutdown_requested()
                and not workspace.report_view._closing
                and workspace.report_view.context == context
                and host.get_sqlite_read_root() == sqlite_read_root
                and latest_origin is not None
                and latest_origin[1].bookmark.to_dict() == bookmark.to_dict()
            )

        def publish(value: object) -> None:
            if not current():
                return
            view = workspace.report_view
            chart_projection = None
            chart_reason_code: str | None = None
            if type(value) is PersonalH20BookmarkVerifiedViewV1:
                checked_state = value.state
                try:
                    if type(checked_state) is not PersonalH20ResearchBookmarkState:
                        raise ValueError("personal_h20_bookmark_recheck_state_invalid")
                    if checked_state.bookmark.to_dict() != bookmark.to_dict():
                        raise ValueError("personal_h20_bookmark_recheck_identity_mismatch")
                    evidence = project_personal_h20_bookmark_product_evidence(checked_state)
                except (TypeError, ValueError) as exc:
                    evidence = PersonalH20ProductEvidence(
                        bookmark.stock_code, "unavailable", str(exc)
                    )
                else:
                    self.bookmark_origin = (context, checked_state, market_root, config_path)
                    try:
                        chart_projection = project_personal_h20_bookmark_price_chart(
                            checked_state,
                            value.price_chart,
                            stock_code=bookmark.stock_code,
                        )
                    except (TypeError, ValueError):
                        # 圖表旁路失敗不得改變已核收藏 evidence。
                        chart_projection = None
                        chart_reason_code = (
                            value.price_chart_reason_code or "chart_observer_failed"
                        )
                    else:
                        chart_reason_code = value.price_chart_reason_code
            elif isinstance(value, PersonalH20ResearchBookmarkState):
                try:
                    if value.bookmark.to_dict() != bookmark.to_dict():
                        raise ValueError("personal_h20_bookmark_recheck_identity_mismatch")
                    evidence = project_personal_h20_bookmark_product_evidence(value)
                except (TypeError, ValueError) as exc:
                    evidence = PersonalH20ProductEvidence(
                        bookmark.stock_code, "unavailable", str(exc)
                    )
                else:
                    self.bookmark_origin = (context, value, market_root, config_path)
            elif (
                isinstance(value, PersonalH20ProductEvidence)
                and value.stock_code == bookmark.stock_code
            ):
                evidence = value
            else:
                evidence = PersonalH20ProductEvidence(
                    bookmark.stock_code,
                    "unavailable",
                    "personal_h20_bookmark_reader_invalid_state",
                )
            self.bookmark_evidence = evidence
            workspace.set_personal_h20_saved_evidence(evidence, context=context)
            if (
                view._loaded_report is not None
                and view._loaded_report.stock_code == bookmark.stock_code
                and view._loaded_request_context == context
                and view.context == context
            ):
                view.set_personal_h20_evidence(evidence)
            if type(value) is PersonalH20BookmarkVerifiedViewV1:
                view.set_personal_h20_price_chart(
                    chart_projection,
                    context=context,
                    expected_capture_sha256=bookmark.selected_row.capture_sha256,
                    expected_origin_identity_sha256=personal_h20_bookmark_identity_sha256(
                        bookmark
                    ),
                    reason_code=chart_reason_code,
                )
            if evidence.status == "available":
                workspace.personal_h20_saved_summary.setText(
                    workspace.personal_h20_saved_summary.text()
                    + "\n原保存研究收藏："
                    + evidence.reason
                )

        if not force:
            publish(state)
            return
        workspace.show_personal_h20_saved_loading(
            context, feature_date=state.selected_row.feature_as_of_date or ""
        )
        workspace.set_personal_h20_saved_busy(True)
        worker = TaskWorker(
            read_personal_h20_research_bookmark_view_with_session,
            bookmark,
            config_path=config_path,
            market_root=market_root,
            sqlite_read_root=sqlite_read_root,
            progress_callback=lambda message: worker.progress.emit(message, 0),
        )
        self.worker = worker
        worker.progress.connect(
            lambda message, _percent: workspace.personal_h20_saved_summary.setText(
                "正在重驗原收藏：" + message
            )
            if current()
            else None
        )
        worker.finished.connect(publish)
        worker.error.connect(
            lambda message: publish(
                PersonalH20ProductEvidence(
                    bookmark.stock_code,
                    "unavailable",
                    str(message).splitlines()[0][:300]
                    or "personal_h20_bookmark_recheck_failed",
                )
            )
        )

        def cleanup() -> None:
            if self.worker is worker:
                self.worker = None
                if host.ui_available(workspace, workspace.report_view):
                    workspace.set_personal_h20_saved_busy(False)

        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def saved_origin_for_context(
        self,
        context: object,
        *,
        get_configuration: Callable[[], tuple[Path, Path]],
    ) -> tuple[object, object] | None:
        """只接受目前已核驗母體中精確選取的保存 H20 列。"""

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductReference,
        )
        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchSelection,
        )

        if getattr(context, "source_kind", None) != "personal_h20_saved_cohort":
            return None
        origin = self.research_origin
        if not isinstance(origin, tuple) or len(origin) != 3 or origin[0] != context:
            return None
        _, selection, reference = origin
        if not isinstance(selection, PersonalH20ResearchSelection) or not isinstance(
            reference, PersonalH20ProductReference
        ):
            return None
        try:
            market_root, _config_path = get_configuration()
            activation = reference.activation
            pins_match = (
                getattr(context, "source_workspace", None) == "recommendation"
                and getattr(context, "identity_status", None) == "personal_research_only"
                and getattr(context, "stock_code", None) == selection.symbol
                and getattr(context, "source_id", None) == selection.prediction_id
                and getattr(context, "source_snapshot_id", None)
                == selection.cycle_id
                == reference.cycle_id
                and getattr(context, "source_snapshot_hash", None)
                == selection.manifest_sha256
                == reference.manifest_sha256
                and getattr(context, "profile_id", None)
                == selection.candidate_id
                == activation.candidate_id
                and getattr(context, "source_version", None)
                == selection.contract_hash
                == activation.model_contract_hash
                and getattr(context, "decision_date", None) == reference.decision_date
                and bool(getattr(context, "data_date", None))
                and len(selection.capture_sha256) == 71
                and selection.capture_sha256.startswith("sha256:")
                and all(
                    char in "0123456789abcdef" for char in selection.capture_sha256[7:]
                )
                and activation.enabled
                and Path(activation.market_root) == market_root
            )
        except (AttributeError, OSError, TypeError, ValueError):
            return None
        return (selection, reference) if pins_match else None

    @staticmethod
    def saved_feature_date(
        context: object,
        selection: object,
        reference: object,
        *,
        cohort: object,
    ) -> str:
        """從同一份已核驗 cohort 回填預測特徵日，不猜測缺失日期。"""

        if cohort is None or (
            getattr(cohort, "manifest_sha256", None)
            != getattr(selection, "manifest_sha256", None)
            or getattr(cohort, "manifest_sha256", None)
            != getattr(reference, "manifest_sha256", None)
            or getattr(cohort, "candidate_id", None)
            != getattr(selection, "candidate_id", None)
            or getattr(cohort, "contract_hash", None)
            != getattr(selection, "contract_hash", None)
            or getattr(cohort, "cycle_id", None) != getattr(selection, "cycle_id", None)
            or getattr(cohort, "decision_date", None)
            != getattr(reference, "decision_date", None)
        ):
            return ""
        for row in getattr(cohort, "rows", ()):
            if row.symbol != getattr(selection, "symbol", None):
                continue
            feature_date = str(row.feature_as_of_date or "")
            if (
                row.status != "available"
                or row.sample_id != getattr(selection, "sample_id", None)
                or row.prediction_id != getattr(selection, "prediction_id", None)
                or row.capture_sha256 != getattr(selection, "capture_sha256", None)
                or row.decision_date != getattr(context, "decision_date", None)
                or row.source_date != getattr(context, "data_date", None)
                or not feature_date
            ):
                return ""
            try:
                if date.fromisoformat(feature_date) >= date.fromisoformat(
                    str(getattr(context, "decision_date", ""))
                ):
                    return ""
            except (TypeError, ValueError):
                return ""
            return feature_date
        return ""

    def handle_context_changed(
        self,
        host: PersonalH20HostPort,
        context: object,
        *,
        force: bool = False,
    ) -> None:
        """對精確保存 H20 下鑽獨立讀取；報告分域成功與否不影響此路徑。"""

        if getattr(context, "source_kind", None) == "personal_h20_research_bookmark":
            self.handle_bookmark_context(host, context, force=force)
            return

        workspace = host.get_workspace()
        if (
            workspace is None
            or getattr(context, "source_kind", None) != "personal_h20_saved_cohort"
        ):
            self.clear_product(workspace)
            return
        if host.is_shutdown_requested() or workspace.report_view._closing:
            self.clear_product(workspace)
            return
        origin = self.saved_origin_for_context(
            context,
            get_configuration=host.get_configuration,
        )
        if origin is None:
            self.clear_product(workspace)
            from app_module.recommendation.personal_h20_product_evidence import (
                PersonalH20ProductEvidence,
            )

            workspace.set_personal_h20_saved_evidence(
                PersonalH20ProductEvidence(
                    stock_code=str(getattr(context, "stock_code", "") or "unknown"),
                    status="unavailable",
                    reason="saved_h20_selection_reference_pin_mismatch",
                ),
                context=context,
                retry_allowed=False,
            )
            return
        selection, reference = origin
        worker = self.worker
        same_read = (
            self.saved_context == context
            and self.saved_reference == reference
            and (
                self.saved_evidence is not None
                or (worker is not None and not worker.isFinished())
            )
        )
        if same_read and not force:
            return
        self.clear_product(workspace)
        self.saved_context = context
        self.saved_reference = reference
        cohort = getattr(host.get_research_widget(), "_cohort", None)
        workspace.show_personal_h20_saved_loading(
            context,
            feature_date=self.saved_feature_date(
                context, selection, reference, cohort=cohort
            ),
        )
        market_root, config_path = host.get_configuration()
        self.start_saved_product_read(
            host,
            context,
            selection,
            reference,
            market_root=market_root,
            config_path=config_path,
        )

    def recheck_saved_evidence(self, host: PersonalH20HostPort) -> None:
        """由明確按鈕重驗目前保存來源，不重新選 latest。"""

        workspace = host.get_workspace()
        context = getattr(getattr(workspace, "report_view", None), "context", None)
        if getattr(context, "source_kind", None) == "personal_h20_research_bookmark":
            self.handle_bookmark_context(host, context, force=True)
            return
        if (
            workspace is None
            or context is None
            or getattr(context, "source_kind", None) != "personal_h20_saved_cohort"
        ):
            return
        origin = self.saved_origin_for_context(
            context,
            get_configuration=host.get_configuration,
        )
        if origin is None:
            return
        if self.origin_view is not None:
            self.clear_product(workspace)
            workspace.show_personal_h20_saved_loading(context)
            self.refresh_cohort(host, origin[0], open_research=True)
            return
        self.handle_context_changed(host, context, force=True)

    def start_saved_product_read(
        self,
        host: PersonalH20HostPort,
        context: object,
        selection: object,
        reference: object,
        *,
        market_root: Path,
        config_path: Path,
    ) -> None:
        """啟動保存來源單股證據背景核驗與圖表投影。"""

        from app_module.recommendation.personal_h20_price_chart import (
            PersonalH20SelectedProductProjectionV1,
            personal_h20_reference_identity_sha256,
        )
        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )
        from app_module.recommendation.personal_h20_verified_cohort_view import (
            PersonalH20VerifiedCohortView,
        )
        from scripts.scheduled.personal_h20_daily_hook import (
            project_personal_h20_verified_cohort_selection_with_chart_reference,
            read_personal_h20_product_for_stock_with_session,
        )
        from ui_qt.workers.task_worker import TaskWorker

        workspace = host.get_workspace()
        view = workspace.report_view
        generation = self.generation
        stock_code = str(getattr(context, "stock_code", ""))
        sqlite_read_root = host.get_sqlite_read_root()
        cohort_view = self.origin_view
        use_verified_view = (
            type(cohort_view) is PersonalH20VerifiedCohortView
            and cohort_view is self.cohort_view
            and cohort_view.reference == reference
            and sqlite_read_root is not None
        )

        def current() -> bool:
            if not host.ui_available(workspace, view, workspace.personal_h20_saved_summary):
                return False
            try:
                configured = host.get_configuration() == (market_root, config_path)
            except (OSError, TypeError, ValueError):
                configured = False
            return (
                generation == self.generation
                and not view._closing
                and not host.is_shutdown_requested()
                and view.context == context
                and self.saved_origin_for_context(
                    context, get_configuration=host.get_configuration
                )
                == (selection, reference)
                and self.saved_context == context
                and self.saved_reference == reference
                and host.get_sqlite_read_root() == sqlite_read_root
                and configured
                and (
                    not use_verified_view
                    or (
                        self.origin_view is cohort_view
                        and self.cohort_view is cohort_view
                    )
                )
            )

        def checked_evidence(value: object) -> PersonalH20ProductEvidence:
            if not isinstance(value, PersonalH20ProductEvidence):
                return PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason="saved_h20_reader_returned_invalid_evidence",
                )
            if value.stock_code != stock_code:
                return PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason="saved_h20_reader_stock_mismatch",
                )
            if value.status == "available" and (
                value.candidate_id != getattr(selection, "candidate_id", None)
                or value.sample_id != getattr(selection, "sample_id", None)
                or value.prediction_id != getattr(selection, "prediction_id", None)
                or value.decision_date != getattr(reference, "decision_date", None)
                or value.decision_date != getattr(context, "decision_date", None)
                or value.source_date != getattr(context, "data_date", None)
                or getattr(selection, "symbol", None) != stock_code
            ):
                return PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason="saved_h20_evidence_does_not_match_selected_pins",
                )
            return value

        def publish(value: object) -> None:
            if not current():
                return
            price_chart_projection = None
            if type(value) is PersonalH20SelectedProductProjectionV1:
                price_chart_projection = value.price_chart
                value = value.evidence
            evidence = checked_evidence(value)
            self.saved_evidence = evidence
            workspace.set_personal_h20_saved_evidence(evidence, context=context)
            view.set_personal_h20_evidence(evidence)
            if use_verified_view:
                chart_reason_code = (
                    None
                    if price_chart_projection is not None
                    else getattr(
                        getattr(cohort_view, "price_chart", None), "reason_code", None
                    )
                    or "chart_observer_failed"
                )
                workspace.report_view.set_personal_h20_price_chart(
                    price_chart_projection,
                    context=context,
                    expected_capture_sha256=getattr(selection, "capture_sha256", ""),
                    expected_origin_identity_sha256=personal_h20_reference_identity_sha256(
                        reference
                    ),
                    reason_code=chart_reason_code,
                )
            if use_verified_view and evidence.status == "available":
                workspace.personal_h20_saved_summary.setText(
                    workspace.personal_h20_saved_summary.text()
                    + f"\n沿用完整名單核驗（UTC）：{cohort_view.completed_at_utc.isoformat()}；來源未持續監測。"
                )
            workspace.set_personal_h20_saved_busy(True)

        if use_verified_view:
            worker = TaskWorker(
                project_personal_h20_verified_cohort_selection_with_chart_reference,
                cohort_view,
                selection,
                config_path=config_path,
                market_root=market_root,
                sqlite_read_root=sqlite_read_root,
            )
        else:
            worker = TaskWorker(
                read_personal_h20_product_for_stock_with_session,
                config_path,
                stock_code=stock_code,
                market_root=market_root,
                expected_reference=reference,
                sqlite_read_root=sqlite_read_root,
                require_sqlite_copy=True,
                progress_callback=lambda message: worker.progress.emit(message, 0),
            )
        self.worker = worker
        workspace.set_personal_h20_saved_busy(True)
        worker.progress.connect(
            lambda message, _percent: workspace.personal_h20_saved_summary.setText(
                "正在核驗所選保存來源：" + message
            )
            if current()
            else None
        )
        worker.finished.connect(publish)
        worker.error.connect(
            lambda message: publish(
                PersonalH20ProductEvidence(
                    stock_code=stock_code,
                    status="unavailable",
                    reason=str(message).splitlines()[0][:300]
                    or "saved_h20_reader_failed",
                )
            )
        )

        def cleanup() -> None:
            if self.worker is worker:
                self.worker = None
                if host.ui_available(workspace, workspace.report_view):
                    workspace.set_personal_h20_saved_busy(False)

        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def load_product(self, host: PersonalH20HostPort, report: object) -> None:
        """對已載入報告讀取或回填個人 H20 產品證據。"""

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )
        from app_module.stock_research_report_dtos import StockResearchReportDTO
        from scripts.scheduled.personal_h20_daily_hook import (
            read_personal_h20_product_for_stock_with_session,
        )
        from ui_qt.workers.task_worker import TaskWorker

        workspace = host.get_workspace()
        if workspace is None or not isinstance(report, StockResearchReportDTO):
            self.clear_product(workspace)
            return
        view = workspace.report_view
        context = view._loaded_request_context
        if (
            context is None
            or view._loaded_report is not report
            or context.stock_code != report.stock_code
        ):
            self.clear_product(workspace)
            return
        if context.source_kind == "personal_h20_research_bookmark":
            evidence = self.bookmark_evidence
            if (
                evidence is not None
                and self.bookmark_origin_for_context(
                    context, get_configuration=host.get_configuration
                )
                is not None
            ):
                view.set_personal_h20_evidence(evidence)
            return
        if context.source_kind == "personal_h20_saved_cohort":
            origin = self.saved_origin_for_context(
                context, get_configuration=host.get_configuration
            )
            if origin is None:
                self.handle_context_changed(host, context)
                return
            selection, reference = origin
            if self.saved_context != context or self.saved_reference != reference:
                self.handle_context_changed(host, context)
            evidence = self.saved_evidence
            if (
                evidence is not None
                and self.saved_context == context
                and self.saved_reference == reference
                and getattr(selection, "symbol", None) == report.stock_code
            ):
                view.set_personal_h20_evidence(evidence)
            return
        existing_worker = self.worker
        if existing_worker is not None and existing_worker.isRunning():
            host.show_status("H20 保存來源仍在核驗或安全收尾，請稍候。")
            return
        self.clear_product(workspace)
        generation = self.generation
        market_root, config_path = host.get_configuration()
        sqlite_read_root = host.get_sqlite_read_root()
        expected_reference = None
        if context.source_kind == "personal_h20_saved_cohort":
            origin_tuple = self.research_origin
            if origin_tuple is None or origin_tuple[0] != context:
                return
            expected_reference = origin_tuple[2]
        worker = TaskWorker(
            read_personal_h20_product_for_stock_with_session,
            config_path,
            stock_code=report.stock_code,
            market_root=market_root,
            expected_reference=expected_reference,
            sqlite_read_root=sqlite_read_root,
            require_sqlite_copy=True,
            progress_callback=lambda message: worker.progress.emit(message, 0),
        )
        self.worker = worker
        button = getattr(view, "personal_h20_load_button", None)
        if button is not None:
            button.setEnabled(False)
            view.personal_h20_label.setText("個人 H20 模型：正在背景核驗保存來源。")

        def current() -> bool:
            return (
                generation == self.generation
                and host.ui_available(workspace, view, button)
                and not view._closing
                and view._loaded_report is report
                and view._loaded_request_context == context
                and host.get_sqlite_read_root() == sqlite_read_root
            )

        def apply(result: object) -> None:
            if not current():
                return
            if isinstance(result, PersonalH20ProductEvidence):
                view.set_personal_h20_evidence(result)

        worker.finished.connect(apply)
        worker.progress.connect(
            lambda message, _percent: host.show_status("正在核驗 H20 保存來源：" + message)
            if current()
            else None
        )

        def failed(message: str) -> None:
            if not current():
                return
            view.set_personal_h20_evidence(
                PersonalH20ProductEvidence(
                    stock_code=report.stock_code,
                    status="unavailable",
                    reason=str(message),
                )
            )
            host.show_status("此股 H20 保存來源讀取失敗；摘要已列原因，未使用其他日期預測。")

        worker.error.connect(failed)
        worker.native_thread_finished.connect(
            lambda: button.setEnabled(True) if button is not None and current() else None
        )

        def clear_ref() -> None:
            if self.worker is worker:
                self.worker = None

        worker.native_thread_finished.connect(clear_ref)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def save_research(self, host: PersonalH20HostPort, selection: object) -> None:
        """先背景重驗原版本，再以不可取消的短 COW 寫入保存收藏。"""

        from app_module.daily_market_research_bookmark import (
            DailyMarketResearchBookmarkMutationResult,
        )
        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductReference,
        )
        from app_module.recommendation.personal_h20_research_bookmark import (
            PersonalH20ResearchBookmark,
        )
        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchSelection,
        )
        from scripts.scheduled.personal_h20_bookmark_prepare import (
            prepare_personal_h20_research_bookmark,
        )
        from ui_qt.workers.task_worker import TaskWorker

        widget = host.get_research_widget()
        reference = self.cohort_reference
        previous = self.bookmark_worker
        if (
            widget is None
            or widget._closing
            or host.is_shutdown_requested()
            or not widget.isEnabled()
            or not isinstance(selection, PersonalH20ResearchSelection)
            or not widget._accepted(selection)
            or not isinstance(reference, PersonalH20ProductReference)
            or (previous is not None and previous.isRunning())
        ):
            return
        market_root, config_path = host.get_configuration()
        sqlite_read_root = host.get_sqlite_read_root()
        service = host.get_watchlist_service()
        if not callable(getattr(service, "add_research_bookmark", None)):
            widget.bookmark_status_label.setText("個人觀察清單來源不可用；未保存收藏。")
            return
        widget.set_bookmark_busy(True)
        widget.bookmark_status_label.setText("正在重新核驗原保存版本；尚未寫入收藏。")

        def widget_available() -> bool:
            return host.ui_available(widget, widget.table, widget.bookmark_status_label) and not widget._closing

        def current() -> bool:
            if not widget_available():
                return False
            item = widget.table.currentItem()
            try:
                configured = host.get_configuration() == (market_root, config_path)
            except (OSError, TypeError, ValueError):
                configured = False
            return (
                not widget._closing
                and not host.is_shutdown_requested()
                and configured
                and host.get_sqlite_read_root() == sqlite_read_root
                and self.cohort_reference == reference
                and item is not None
                and item.data(Qt.ItemDataRole.UserRole) == selection
                and bool(widget.table.selectedItems())
                and widget._accepted(selection)
            )

        def cleanup(worker: Any) -> None:
            if self.bookmark_worker is worker:
                self.bookmark_worker = None
                if widget_available():
                    widget.set_bookmark_busy(False)

        def prepared(value: object) -> None:
            if not current():
                if widget_available():
                    widget.bookmark_status_label.setText(
                        "選取或來源已變動；未寫入收藏，請重新選取。"
                    )
                return
            if not isinstance(value, PersonalH20ResearchBookmark) or value.selected_row != selection:
                widget.bookmark_status_label.setText("收藏準備結果無法核驗；未寫入。")
                return
            widget.bookmark_status_label.setText(
                "原版本已核驗，正在保存收藏；寫入送出後會安全完成。"
            )
            mutation = TaskWorker(service.add_research_bookmark, value)
            self.bookmark_worker = mutation

            def saved(result: object) -> None:
                if not widget_available():
                    return
                if (
                    not isinstance(result, DailyMarketResearchBookmarkMutationResult)
                    or result.bookmark_id != value.bookmark_id
                ):
                    widget.bookmark_status_label.setText(
                        "保存結果無法核驗；請重新整理觀察清單確認。"
                    )
                    return
                widget.bookmark_status_label.setText(
                    f"{value.stock_code}：{result.message}。"
                )
                if result.status in {"added", "already_present"}:
                    watchlist_view = host.get_watchlist_view()
                    refresh = getattr(watchlist_view, "_load_watchlist", None)
                    if host.ui_available(watchlist_view) and callable(refresh):
                        refresh()

            mutation.finished.connect(saved)
            mutation.error.connect(
                lambda message: widget.bookmark_status_label.setText(
                    "保存失敗：" + str(message)[:300]
                )
                if widget_available()
                else None
            )
            mutation.native_thread_finished.connect(lambda: cleanup(mutation))
            mutation.native_thread_finished.connect(mutation.deleteLater)
            mutation.start()

        worker = TaskWorker(
            prepare_personal_h20_research_bookmark,
            config_path,
            market_root=market_root,
            expected_reference=reference,
            selection=selection,
            sort_descending=widget.sort_combo.currentIndex() == 0,
            scroll_position=widget.table.verticalScrollBar().value(),
            sqlite_read_root=sqlite_read_root,
            require_sqlite_copy=True,
            progress_callback=lambda message: worker.progress.emit(message, 0),
        )
        self.bookmark_worker = worker
        worker.progress.connect(
            lambda message, _percent: widget.bookmark_status_label.setText(
                "正在核驗收藏來源：" + message
            )
            if current()
            else None
        )
        worker.finished.connect(prepared)
        worker.error.connect(
            lambda message: widget.bookmark_status_label.setText(
                "未保存收藏：" + str(message)[:300]
            )
            if widget_available()
            else None
        )
        worker.native_thread_finished.connect(lambda: cleanup(worker))
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def request_research(self, host: PersonalH20HostPort, selection: object) -> None:
        """從已核驗保存母體下鑽開啟個股研究。"""

        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchSelection,
        )

        widget = host.get_research_widget()
        if (
            isinstance(selection, PersonalH20ResearchSelection)
            and widget is not None
            and widget.isEnabled()
            and widget.restore_selection(selection)
        ):
            cohort = widget._cohort
            reference = self.cohort_reference
            if cohort is None or reference is None or host.is_shutdown_requested():
                return
            row = next(
                (item for item in cohort.rows if item.symbol == selection.symbol),
                None,
            )
            if row is None or row.status != "available":
                return
            # 同次完整核驗的 view 可供下鑽；reference 仍由背景 worker 重核。
            context = ResearchStockContextDTO(
                stock_code=row.symbol,
                decision_date=row.decision_date,
                data_date=row.source_date or "",
                result_id="",
                identity_status="personal_research_only",
                source_snapshot_id=cohort.cycle_id,
                source_snapshot_hash=cohort.manifest_sha256,
                profile_id=cohort.candidate_id,
                source_id=row.prediction_id,
                source_version=cohort.contract_hash,
                source_kind="personal_h20_saved_cohort",
                source_label="已保存個人 H20 毛報酬模型研究；效果未成熟",
                source_workspace="recommendation",
            )
            self.research_origin = (context, selection, reference)
            self.origin_view = self.cohort_view
            host.open_stock_research_context(context)

    def refresh_cohort(
        self,
        host: PersonalH20HostPort,
        selection: object = None,
        *,
        open_research: bool = False,
    ) -> None:
        """背景完整核驗保存名單，並保留單一進行中讀取與取消安全收尾。"""

        from app_module.recommendation.personal_h20_research_cohort import (
            PersonalH20ResearchCohort,
            PersonalH20ResearchSelection,
        )
        from app_module.recommendation.personal_h20_verified_cohort_view import (
            PersonalH20VerifiedCohortView,
            assert_personal_h20_verified_cohort_view,
        )
        from scripts.scheduled.personal_h20_daily_hook import (
            read_personal_h20_verified_cohort_view,
        )
        from ui_qt.workers.task_worker import TaskWorker

        widget = host.get_research_widget()
        if widget is None or widget._closing or host.is_shutdown_requested():
            return
        previous = self.cohort_worker
        if previous is not None:
            # TaskWorker.finished/error 早於 native_thread_finished；保持單一讀取
            # 到原背景執行緒真正結束，避免重複切頁或連點另開來源副本。
            host.ensure_loading_visible()
            return
        widget.clear_error_summary_text()
        loading_label = host.get_loading_label()
        if loading_label is not None:
            loading_label.show()
        self.cohort_generation += 1
        generation = self.cohort_generation
        product_generation = self.generation
        research_origin = self.research_origin
        report_view = getattr(host.get_workspace(), "report_view", None)
        research_context = getattr(report_view, "context", None)
        expected_reference = None
        if selection is not None:
            origin = self.research_origin
            if isinstance(origin, tuple) and len(origin) == 3 and origin[1] == selection:
                expected_reference = origin[2]
            else:
                expected_reference = self.cohort_reference
        market_root, config_path = host.get_configuration()
        sqlite_read_root = host.get_sqlite_read_root()
        refresh_button = host.get_refresh_button()
        loading_timer = host.get_loading_timer()
        cancel_button = host.get_cancel_read_button()
        if sqlite_read_root is None:
            widget.setEnabled(True)
            if refresh_button is not None:
                refresh_button.setEnabled(True)
            if loading_timer is not None:
                loading_timer.stop()
                if cancel_button is not None:
                    cancel_button.setEnabled(False)
                if loading_label is not None:
                    loading_label.setText("尚未設定安全副本目錄；本次讀取未開始。")
                    loading_label.hide()
            widget.summary_label.setText("尚未設定 H20 安全副本目錄；未開始讀取原來源。")
            return
        widget.setEnabled(False)
        if loading_label is not None:
            loading_label.show()
        self.cancel_requested = False
        if refresh_button is not None:
            refresh_button.setEnabled(False)
        host.set_read_started_at(time.monotonic())
        host.set_read_phase("準備原保存名單")
        if loading_timer is not None:
            if loading_label is not None:
                loading_label.setText("正在核驗原保存來源，已等待 0 秒；尚未完成。")
            if cancel_button is not None:
                cancel_button.setEnabled(True)
                cancel_button.show()
            loading_timer.start()
            host.ensure_loading_visible()
        if selection is None:
            widget.summary_label.setText(
                "正在完整核驗保存名單；完成前保留上次核驗結果，暫時不可下鑽。"
            )
        else:
            widget.summary_label.setText("正在核對所選保存名單版本；完成前保留原清單與選取…")
        worker = TaskWorker(
            read_personal_h20_verified_cohort_view,
            config_path,
            market_root=market_root,
            sqlite_read_root=sqlite_read_root,
            progress_callback=lambda message: worker.progress.emit(message, 0),
        )
        self.cohort_worker = worker
        outcome_delivered = False

        def widget_available() -> bool:
            return host.ui_available(
                widget, widget.summary_label, widget.scope_verification,
                loading_timer, loading_label, cancel_button, refresh_button,
            ) and not widget._closing

        def current() -> bool:
            return (
                generation == self.cohort_generation
                and widget_available()
                and host.get_configuration() == (market_root, config_path)
                and host.get_sqlite_read_root() == sqlite_read_root
                and self.cohort_worker is worker
                and (
                    not open_research
                    or (
                        self.generation == product_generation
                        and self.research_origin == research_origin
                        and getattr(report_view, "context", None) == research_context
                    )
                )
            )

        def progress(message: str, _percentage: int) -> None:
            if current():
                host.set_read_phase(message)
                if loading_timer is not None:
                    loading_timer.timeout.emit()

        worker.progress.connect(progress)

        def notify_recheck_failure(reason: str) -> None:
            if not open_research or research_context is None or not current():
                return
            from app_module.recommendation.personal_h20_product_evidence import (
                PersonalH20ProductEvidence,
            )

            workspace = host.get_workspace()
            evidence = PersonalH20ProductEvidence(
                stock_code=str(getattr(research_context, "stock_code", "unknown")),
                status="unavailable",
                reason=reason,
            )
            self.saved_context = research_context
            self.saved_reference = expected_reference
            self.saved_evidence = evidence
            workspace.set_personal_h20_saved_evidence(evidence, context=research_context)
            workspace.set_personal_h20_saved_busy(False)

        def apply(result: object) -> None:
            nonlocal outcome_delivered
            if not current():
                return
            outcome_delivered = True
            if loading_timer is not None:
                loading_timer.stop()
                if cancel_button is not None:
                    cancel_button.setEnabled(False)
                if loading_label is not None:
                    loading_label.setText("來源讀取已返回，正在核對名單與選取身份。")
            if type(result) is not PersonalH20VerifiedCohortView:
                widget.setEnabled(True)
                widget.summary_label.setText("保存名單回傳格式無法核驗；原清單與選取已保留。")
                notify_recheck_failure("saved_h20_full_recheck_invalid_view")
                host.show_status("保存模型名單回傳格式無法核驗；未替換目前名單。")
                return
            try:
                assert_personal_h20_verified_cohort_view(result)
            except (TypeError, ValueError):
                widget.setEnabled(True)
                widget.summary_label.setText("保存名單完整核驗身份無效；未替換上次結果。")
                notify_recheck_failure("saved_h20_full_recheck_invalid_identity")
                return
            reference, cohort = result.reference, result.cohort
            if not isinstance(cohort, PersonalH20ResearchCohort):
                widget.setEnabled(True)
                widget.summary_label.setText("保存名單內容無法核驗；原清單與選取已保留。")
                notify_recheck_failure("saved_h20_full_recheck_invalid_cohort")
                host.show_status("保存模型名單內容無法核驗；未替換目前名單。")
                return
            if selection is not None and (
                expected_reference is None or reference != expected_reference
            ):
                widget.setEnabled(True)
                widget.summary_label.setText(
                    "原保存名單版本已變動；已保留原清單與選取，未開啟新版本。"
                )
                notify_recheck_failure("saved_h20_full_recheck_reference_changed")
                host.show_status("原保存模型名單版本已變動；保留原清單與選取，未以新版本替代。")
                return
            self.cohort_reference = reference
            self.cohort_view = result
            widget.set_cohort(cohort)
            total_count = len(cohort.rows)
            available_count = sum(row.status == "available" for row in cohort.rows)
            unknown_count = sum(row.status == "unknown" for row in cohort.rows)
            widget.setEnabled(True)
            if loading_timer is not None:
                elapsed = int(time.monotonic() - host.get_read_started_at())
                verification = (
                    f"原保存名單已核驗：{total_count} 列；可研究 {available_count} 列、"
                    f"未知 {unknown_count} 列，耗時 {elapsed} 秒。\n"
                    f"核驗完成時間（UTC）：{result.completed_at_utc.isoformat()}；下鑽沿用此次核驗，來源未持續監測。"
                )
                if loading_label is not None:
                    loading_label.setText(verification)
                    loading_label.hide()
                widget.scope_verification.setText(verification)
                widget.scope_verification.show()
                widget.summary_label.setToolTip(
                    f"{widget.summary_label.toolTip()}\n{verification}"
                )
            if selection is None:
                return
            if not isinstance(selection, PersonalH20ResearchSelection) or not widget.restore_selection(
                selection
            ):
                notify_recheck_failure("saved_h20_full_recheck_selection_restore_failed")
                host.show_status("原模型／母體／日期／預測 pins 已變動或缺件；無法精確返回或下鑽。")
                return
            if not open_research:
                return
            row = next(row for row in cohort.rows if row.symbol == selection.symbol)
            context = ResearchStockContextDTO(
                stock_code=row.symbol,
                decision_date=row.decision_date,
                data_date=row.source_date or "",
                result_id="",
                identity_status="personal_research_only",
                source_snapshot_id=cohort.cycle_id,
                source_snapshot_hash=cohort.manifest_sha256,
                profile_id=cohort.candidate_id,
                source_id=row.prediction_id,
                source_version=cohort.contract_hash,
                source_kind="personal_h20_saved_cohort",
                source_label="已保存個人 H20 毛報酬模型研究；效果未成熟",
                source_workspace="recommendation",
            )
            self.research_origin = (context, selection, reference)
            self.origin_view = result
            host.open_stock_research_context(context)

        def failed(message: str) -> None:
            nonlocal outcome_delivered
            if current():
                outcome_delivered = True
                if loading_timer is not None:
                    loading_timer.stop()
                    if cancel_button is not None:
                        cancel_button.setEnabled(False)
                    if loading_label is not None:
                        loading_label.setText(
                            "原保存名單核驗失敗，背景工作正在安全收尾；完整原因見下方提示。"
                        )
                widget.setEnabled(True)
                detail = str(message)
                notify_recheck_failure(detail[:300])
                if selection is None:
                    summary_prefix = "本次完整核驗失敗；上次名單若存在只代表上次完成時的結果："
                    widget.set_error_summary_text(summary_prefix + detail, summary_prefix)
                    host.show_status("原保存模型名單無法核驗；不以其他日期或QA樣本代替。")
                else:
                    summary_prefix = "原保存名單重新核驗失敗；已保留原清單與選取："
                    widget.set_error_summary_text(summary_prefix + detail, summary_prefix)
                    host.show_status("原保存模型名單重新核驗失敗；保留原清單與選取。")

        worker.finished.connect(apply)
        worker.error.connect(failed)

        def cleanup() -> None:
            if self.cohort_worker is worker:
                if loading_timer is not None and (not isinstance(loading_timer, QObject) or isValid(loading_timer)):
                    loading_timer.stop()
                if widget_available() and not outcome_delivered:
                    widget.setEnabled(True)
                    if loading_timer is not None:
                        if cancel_button is not None:
                            cancel_button.setEnabled(False)
                        if loading_label is not None:
                            if self.cancel_requested:
                                loading_label.setText(
                                    "名單讀取已取消；未套用本次未完成結果。"
                                )
                            else:
                                loading_label.setText(
                                    "本次讀取已過期；未套用未完成結果。"
                                )
                if widget_available() and refresh_button is not None:
                    refresh_button.setEnabled(True)
                if widget_available() and cancel_button is not None:
                    cancel_button.hide()
                self.cancel_requested = False
                self.cohort_worker = None

        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()

    def open_current_research(
        self,
        host: PersonalH20HostPort,
        context: ResearchStockContextDTO,
    ) -> None:
        """為已核驗的 H20 摘要另開一般現況報告，不改寫原研究工作區。"""

        if host.is_shutdown_requested():
            return
        workspace = host.get_workspace()
        service = host.get_report_service()
        if workspace is None or service is None:
            host.show_status("目前個股研究視窗尚未就緒；原 H20 報告保持不變。")
            return
        report_view = workspace.report_view
        report = report_view._loaded_report
        if (
            report_view._closing
            or report_view.context != context
            or report_view._loaded_request_context != context
            or report is None
            or report.stock_code != context.stock_code
            or report.research_context.get("source_kind") != context.source_kind
        ):
            host.show_status("原 H20 報告已變更或尚未完成核驗；未開啟另一份行情報告。")
            return

        if context.source_kind == "personal_h20_saved_cohort":
            origin = self.saved_origin_for_context(
                context, get_configuration=host.get_configuration
            )
            evidence = self.saved_evidence
            from app_module.recommendation.personal_h20_verified_cohort_view import (
                PersonalH20VerifiedCohortView,
                assert_personal_h20_verified_cohort_view,
                project_personal_h20_verified_cohort_selection,
            )

            cohort_view = self.origin_view
            if (
                origin is None
                or self.saved_context != context
                or self.saved_reference != origin[1]
                or type(cohort_view) is not PersonalH20VerifiedCohortView
                or cohort_view is not self.cohort_view
                or cohort_view.reference != origin[1]
            ):
                host.show_status("原 H20 名單或來源設定已變更；請重新核驗名單後再開目前資料。")
                return
            try:
                assert_personal_h20_verified_cohort_view(cohort_view)
                projected = project_personal_h20_verified_cohort_selection(
                    cohort_view, origin[0]
                )
                if projected != evidence:
                    raise ValueError("saved_h20_view_evidence_mismatch")
                market_root, config_path = host.get_configuration()
                sqlite_read_root = host.get_sqlite_read_root()
                if sqlite_read_root is None:
                    raise ValueError("saved_h20_sqlite_read_root_unavailable")
                from scripts.scheduled.personal_h20_daily_hook import (
                    project_personal_h20_verified_cohort_selection_with_reference,
                )

                reference_checked = (
                    project_personal_h20_verified_cohort_selection_with_reference(
                        cohort_view,
                        origin[0],
                        config_path=config_path,
                        market_root=market_root,
                        sqlite_read_root=sqlite_read_root,
                    )
                )
                if reference_checked != evidence:
                    raise ValueError("saved_h20_reference_recheck_evidence_mismatch")
            except (OSError, TypeError, ValueError):
                host.show_status("原 H20 來源或設定已變更；未開啟目前行情報告。")
                return
        elif context.source_kind == "personal_h20_research_bookmark":
            origin = self.bookmark_origin_for_context(
                context, get_configuration=host.get_configuration
            )
            evidence = self.bookmark_evidence
            if origin is None:
                host.show_status("原 H20 收藏或來源設定已變更；未開啟目前行情報告。")
                return
        else:
            return

        from app_module.recommendation.personal_h20_product_evidence import (
            PersonalH20ProductEvidence,
        )

        if (
            not isinstance(evidence, PersonalH20ProductEvidence)
            or evidence.stock_code != context.stock_code
            or evidence.status != "available"
            or evidence.gross_return_bp is None
            or report_view._personal_h20_evidence != evidence
        ):
            host.show_status("這筆 H20 預測尚未核驗為可用；目前行情入口保持停用。")
            return

        key = (
            context.source_kind,
            context.stock_code,
            context.source_id,
            context.source_snapshot_id,
            context.source_snapshot_hash,
        )
        existing = self.current_research_dialogs.get(key)
        if existing is not None:
            try:
                existing.show()
                existing.raise_()
                existing.activateWindow()
                return
            except RuntimeError:
                self.current_research_dialogs.pop(key, None)

        # 重新建構乾淨 context；不複製 H20 預測、capture、來源 pin 或原日期。
        current_context = ResearchStockContextDTO(
            stock_code=context.stock_code,
            stock_name=context.stock_name,
            source_kind="explicit_latest_stock_research",
            source_label="目前個股行情與資料（與保存 H20 分開）",
            source_workspace="stock_research",
            ml_scope_mode="current_stock_research",
        )
        dialog = host.dialog_cls(
            service,
            current_context,
            stock_codes=(context.stock_code,),
            current_research_notice=(
                "此視窗讀取目前一般個股研究來源。原保存 H20 沒有綁定同版本價格／技術圖表；"
                "本視窗不補寫或改變 H20 預測，關閉後返回原 H20 報告。"
            ),
            parent=host.get_parent_widget(),
        )
        self.current_research_dialogs[key] = dialog

        def forget_dialog(_destroyed: object = None) -> None:
            if self.current_research_dialogs.get(key) is dialog:
                self.current_research_dialogs.pop(key, None)

        dialog.destroyed.connect(forget_dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        host.show_status(
            f"已另開 {context.stock_code} 目前行情；原保存 H20 報告保持不變。"
        )

    def return_to_verified_view(
        self,
        host: PersonalH20HostPort,
        context: ResearchStockContextDTO,
    ) -> bool:
        """同次檢視返回只重核小型 reference；不重建資料副本。"""

        from app_module.recommendation.personal_h20_verified_cohort_view import (
            PersonalH20VerifiedCohortView,
        )
        from scripts.scheduled.personal_h20_daily_hook import (
            project_personal_h20_verified_cohort_selection_with_reference,
        )
        from ui_qt.workers.task_worker import TaskWorker

        cohort_view = self.origin_view
        origin = self.research_origin
        widget = host.get_research_widget()
        sqlite_root = host.get_sqlite_read_root()
        if (
            type(cohort_view) is not PersonalH20VerifiedCohortView
            or cohort_view is not self.cohort_view
            or not isinstance(origin, tuple)
            or len(origin) != 3
            or origin[0] != context
            or origin[2] != cohort_view.reference
            or widget is None
            or sqlite_root is None
        ):
            return False
        market_root, config_path = host.get_configuration()
        generation = self.cohort_generation
        product_generation = self.generation
        report_view = getattr(host.get_workspace(), "report_view", None)
        previous = self.return_worker
        if previous is not None and previous.isRunning():
            previous.cancel(wait=False)
        worker = TaskWorker(
            project_personal_h20_verified_cohort_selection_with_reference,
            cohort_view,
            origin[1],
            config_path=config_path,
            market_root=market_root,
            sqlite_read_root=sqlite_root,
        )
        self.return_worker = worker
        widget.setEnabled(False)
        host.show_status("正在核對原保存名單身份；沿用同次完整核驗結果。")

        def current() -> bool:
            return (
                host.ui_available(widget, widget.summary_label, report_view)
                and not widget._closing
                and self.return_worker is worker
                and generation == self.cohort_generation
                and product_generation == self.generation
                and getattr(report_view, "context", None) == context
                and self.research_origin == origin
                and self.origin_view is cohort_view
                and self.cohort_view is cohort_view
                and host.get_configuration() == (market_root, config_path)
                and host.get_sqlite_read_root() == sqlite_root
            )

        def apply(_evidence: object) -> None:
            if not current():
                return
            widget.setEnabled(True)
            if widget.restore_selection(origin[1]):
                host.show_status("已返回原保存名單與股票；沿用同次核驗，未重新複製來源。")
            else:
                host.show_status("原選取無法定位；未以同股其他版本替代。")

        def failed(message: str) -> None:
            if current():
                widget.setEnabled(True)
                widget.summary_label.setText(
                    "原名單身份重核失敗；上次結果未更新：" + str(message)[:300]
                )

        def cleanup() -> None:
            if self.return_worker is worker:
                self.return_worker = None
                if host.ui_available(widget) and generation == self.cohort_generation and not widget._closing:
                    widget.setEnabled(True)

        worker.finished.connect(apply)
        worker.error.connect(failed)
        worker.native_thread_finished.connect(cleanup)
        worker.native_thread_finished.connect(worker.deleteLater)
        worker.start()
        return True

    def cancel_all_workers(self) -> None:
        """關閉視窗時合作式取消所有活躍 H20 背景讀取並作廢世代。"""

        self.generation += 1
        self.cohort_generation += 1
        self.cancel_requested = True
        for worker in (
            self.worker,
            self.cohort_worker,
            self.bookmark_worker,
            self.return_worker,
        ):
            if worker is not None:
                try:
                    if hasattr(worker, "isRunning") and worker.isRunning():
                        worker.cancel(cooperative=True, wait=False)
                except RuntimeError:
                    pass
