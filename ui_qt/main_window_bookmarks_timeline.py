"""MainWindow 研究收藏、原排名書籤與研究時間軸回訪協調。"""

from __future__ import annotations

from dataclasses import replace as dataclass_replace
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMessageBox

from app_module.research_evidence_comparison_service import ResearchEvidenceComparison
from app_module.research_session import ResearchStockContextDTO
from app_module.research_timeline_service import ResearchTimelineEntry
from ui_qt.main_window_navigation_returns import _HistoricalResearchReturn


def favorite_stock_detail(window: Any, value: object) -> None:
    """純自選只保存代號與名稱；不把研究脈絡降格成研究書籤。"""

    from ui_qt.workers.task_worker import TaskWorker

    workspace = window.stock_research_workspace
    service = window.watchlist_service
    if (
        type(value) is not ResearchStockContextDTO
        or service is None
        or getattr(window, "_shutdown_close_requested", False)
        or value != workspace._active_detail_context()
    ):
        return
    previous = getattr(window, "_detail_favorite_worker", None)
    if previous is not None and previous.isRunning():
        window.statusBar().showMessage("純自選保存中，請等候完成。")
        return
    worker = TaskWorker(
        service.add_stocks,
        [{"stock_code": value.stock_code, "stock_name": value.stock_name}],
        source="manual",
        watchlist_id="default",
    )
    window._detail_favorite_worker = worker

    def finished(count: object) -> None:
        if not getattr(window, "_shutdown_close_requested", False):
            window._stock_lookup_watchlist_dirty = True
            window._refresh_stock_lookup_watchlist(force=True)
            window.statusBar().showMessage(
                f"{value.stock_code} 純自選已處理（新增 {count}）；原研究條件需另存研究書籤。"
            )

    def cleanup() -> None:
        if getattr(window, "_detail_favorite_worker", None) is worker:
            window._detail_favorite_worker = None
        worker.deleteLater()

    worker.finished.connect(finished)
    worker.error.connect(
        lambda message: window.statusBar().showMessage("純自選未保存：" + str(message).splitlines()[0])
    )
    worker.native_thread_finished.connect(cleanup)
    worker.start()


def prepare_stock_detail_backtest(window: Any, value: object) -> None:
    """由一般個股研究預填單股代號至回測頁。"""

    workspace = window.stock_research_workspace
    if (
        type(value) is not ResearchStockContextDTO
        or value != workspace._live_general_backtest_context()
        or getattr(window, "_shutdown_close_requested", False)
    ):
        return
    if window.backtest_view.prepare_stock_research(value):
        window.product_shell.activate_route("backtests")
        window.statusBar().showMessage("只預填單股代號；請檢查回測自身資料、期間與成本後執行。")
    else:
        window.statusBar().showMessage("回測頁尚忙或一般來源不符；未變更設定。")


def compare_price_stock_detail(window: Any, value: object) -> None:
    """只把目前原頁可重建的精確選取加入其既有比較籃。"""

    from app_module.daily_market_technical_universe_price_comparison_v1 import (
        DailyMarketTechnicalUniversePriceSelectionV1,
    )

    workspace = window.stock_research_workspace
    daily = window.recommendation_view.daily_market_research_view
    view = daily.technical_price_view
    if (
        type(value) is not DailyMarketTechnicalUniversePriceSelectionV1
        or getattr(window, "_shutdown_close_requested", False)
        or not workspace._is_price_research_active()
        or value != getattr(workspace.price_research_view, "_origin_selection", None)
        or view.busy
    ):
        return
    state = view._state
    try:
        current = DailyMarketTechnicalUniversePriceSelectionV1.from_page(
            state.query, state.page, value.stock_code
        )
        if current.to_dict() != value.to_dict():
            raise ValueError("原查詢與選取已改變")
    except (AttributeError, TypeError, ValueError):
        window.statusBar().showMessage(
            "原比較頁身份已改變；請先返回原來源再加入比較，未用同股其他版本替代。"
        )
        return
    for row in range(view.results_model.rowCount()):
        item = view.results_model.row_at(row)
        if item.technical_row.stock_code == value.stock_code:
            view.table.setCurrentIndex(view.results_model.index(row, 0))
            view.add_selected_to_comparison()
            window.statusBar().showMessage(view.status.text())
            return


def open_timeline_legacy(window: Any, tab_key: str) -> None:
    """沿同一 Portfolio 服務保留原筆記編輯與生命週期研究。"""

    view = window.portfolio_view
    select = getattr(view, "select_v2_section", None)
    if tab_key not in {"journal", "lifecycle"} or not callable(select):
        return
    focused = QApplication.focusWidget()
    timeline = window.research_timeline_view
    window.product_shell._timeline_return_focus = (
        focused if focused is not None and timeline.isAncestorOf(focused) else timeline.entries_table
    )
    if select("journal"):
        window._select_main_workspace("portfolio")
        view._set_portfolio_detail_tab(tab_key)
        window.product_shell.portfolio_section_changed("journal")
        window.product_shell._timeline_legacy_open = True
        window.product_shell._refresh_navigation()


def open_recent_research(window: Any, value: object) -> None:
    """從首頁近期研究選取對應時間軸項目。"""

    if type(value) is not ResearchTimelineEntry or getattr(window, "_shutdown_close_requested", False):
        return
    if window.research_timeline_view.select_entry(value):
        window.product_shell.activate_route("journal")
    else:
        window.statusBar().showMessage(
            "研究時間軸已重新讀取，原首頁項目不再是目前選取；請到時間軸明選。"
        )


def open_recent_report_original(window: Any, value: object) -> None:
    """首頁明選保存報告；沿原時間軸核驗，返回仍回原首頁。"""

    if (
        type(value) is not ResearchTimelineEntry
        or getattr(window, "_shutdown_close_requested", False)
        or value.kind != "report"
        or not isinstance(value.data_date, str)
        or not value.data_date.strip()
        or not isinstance(value.source_identity, str)
        or not value.source_identity.strip()
    ):
        return
    if not window.research_timeline_view.select_entry(value):
        window.statusBar().showMessage(
            "研究時間軸已重新讀取，原首頁項目不再是目前選取；請到時間軸明選。"
        )
        return
    window.product_shell.activate_route("journal")
    window._open_timeline_original(value, return_route="overview")


def timeline_evidence_workspace_changed(window: Any, _index: int) -> None:
    """離開研究時間軸時取消未完成的對照 worker 並關閉模擬對話框。"""

    timeline = getattr(window, "research_timeline_view", None)
    if (
        timeline is None
        or getattr(window, "_shutdown_close_requested", False)
        or window.workspace_stack.currentWidget() is window.workspace_widgets["research_timeline"]
    ):
        return
    timeline.invalidate_evidence_comparison()
    dialog = getattr(window, "_research_paper_prerequisite_dialog", None)
    if dialog is not None:
        dialog.close()
    worker = getattr(window, "_timeline_comparison_worker", None)
    if worker is not None and worker.isRunning():
        worker.cancel(cooperative=True, wait=False)


def compare_timeline_evidence(window: Any, value: object) -> None:
    """明選後背景讀取獨立現況；不替換原筆記、日期或來源脈絡。"""

    from ui_qt.workers.task_worker import TaskWorker

    if type(value) is not ResearchTimelineEntry or getattr(window, "_shutdown_close_requested", False):
        return
    timeline = window.research_timeline_view
    if (
        timeline.selected_entry is not value
        or window.workspace_stack.currentWidget() is not window.workspace_widgets["research_timeline"]
    ):
        timeline.set_evidence_comparison_error(value, "請在研究時間軸明選原筆記後重新對照。")
        return
    revision = timeline.evidence_comparison_revision
    catalog_view = getattr(window, "industry_theme_map_view", None)
    catalog_root = getattr(catalog_view, "_catalog_root", None)
    if not isinstance(catalog_root, Path):
        catalog_root = None
    previous = getattr(window, "_timeline_comparison_worker", None)
    if previous is not None and previous.isRunning():
        previous.cancel(cooperative=True, wait=False)
    worker = TaskWorker(
        window.research_evidence_comparison_service.read,
        value,
        theme_catalog_root=catalog_root,
    )
    window._timeline_comparison_worker = worker
    workers = getattr(window, "_timeline_comparison_workers", None)
    if workers is None:
        workers = window._timeline_comparison_workers = set()
    workers.add(worker)

    def current() -> bool:
        return (
            not getattr(window, "_shutdown_close_requested", False)
            and getattr(window, "_timeline_comparison_worker", None) is worker
            and timeline.selected_entry is value
            and timeline.evidence_comparison_revision == revision
        )

    def failed(message: str) -> None:
        if current():
            timeline.set_evidence_comparison_error(
                value, str(message).splitlines()[0], expected_revision=revision
            )

    def apply(result: object) -> None:
        if not current():
            return
        if window.workspace_stack.currentWidget() is not window.workspace_widgets["research_timeline"]:
            failed("已離開研究時間軸；返回後請重新對照。")
        elif value.kind == "theme" and getattr(catalog_view, "_catalog_root", None) != catalog_root:
            failed("題材版本目錄已變更；請重新對照。")
        elif type(result) is ResearchEvidenceComparison:
            timeline.set_evidence_comparison(value, result, expected_revision=revision)
        else:
            failed("唯讀對照回傳型別無效。")

    def cleanup() -> None:
        workers.discard(worker)
        if getattr(window, "_timeline_comparison_worker", None) is worker:
            window._timeline_comparison_worker = None
        worker.deleteLater()

    worker.finished.connect(apply)
    worker.error.connect(failed)
    worker.cancelled.connect(lambda: failed("讀取已取消；可重新對照。"))
    worker.native_thread_finished.connect(cleanup)
    worker.start()


def check_timeline_paper_prerequisites(window: Any, value: object) -> None:
    """重核原件後，依明選證據開啟人工確認模擬或既有前置檢查。"""

    if type(value) is not ResearchTimelineEntry or getattr(window, "_shutdown_close_requested", False):
        return
    timeline = window.research_timeline_view
    if (
        timeline.selected_entry is not value
        or window.workspace_stack.currentWidget() is not window.workspace_widgets["research_timeline"]
    ):
        return
    revision = timeline.evidence_comparison_revision

    def current() -> bool:
        return (
            not getattr(window, "_shutdown_close_requested", False)
            and timeline.selected_entry is value
            and timeline.evidence_comparison_revision == revision
            and window.workspace_stack.currentWidget() is window.workspace_widgets["research_timeline"]
        )

    def apply(result: object) -> None:
        if not current() or not isinstance(result, tuple) or len(result) != 2:
            return
        from app_module.research_paper_ui_composition import configured_research_paper_simulation
        from ui_qt.widgets.research_paper_prerequisite_dialog import (
            ResearchPaperPrerequisiteDialog,
        )

        inputs = getattr(window, "paper_checkpoint_account_inputs", None)
        try:
            composition = configured_research_paper_simulation(
                settings=window.application_settings,
                entry=value,
                timeline_service=window.research_timeline_service,
                account_service=getattr(window, "paper_checkpoint_account_service", None),
                personal_paths=getattr(inputs, "personal_paths", None),
                protected_roots=(
                    Path(window.config.data_root),
                    Path(window.config.output_root),
                    window.application_settings.resource_root,
                ),
            )
        except (OSError, TypeError, ValueError) as exc:
            window.statusBar().showMessage(f"Paper 證據設定無法核驗：{str(exc).splitlines()[0]}")
            return

        previous = getattr(window, "_research_paper_prerequisite_dialog", None)
        if previous is not None:
            previous.close()
            if previous.isVisible():
                window.statusBar().showMessage("原 Paper 模擬仍在執行，請待保存核驗完成。")
                return
        dialog: Any
        if composition is None:
            dialog = ResearchPaperPrerequisiteDialog(value, parent=window)
        else:
            from ui_qt.widgets.research_paper_simulation_dialog import (
                ResearchPaperSimulationDialog,
            )

            dialog = ResearchPaperSimulationDialog(
                value, composition.provider, composition.producer_factory, parent=window
            )
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        window._research_paper_prerequisite_dialog = dialog

        def closed(_result: int) -> None:
            if getattr(window, "_research_paper_prerequisite_dialog", None) is dialog:
                window._research_paper_prerequisite_dialog = None

        def open_paper_status() -> None:
            if current() and getattr(window, "_research_paper_prerequisite_dialog", None) is dialog:
                dialog.close()
                window.product_shell.activate_route("paper")

        dialog.finished.connect(closed)
        dialog.paperStatusRequested.connect(open_paper_status)
        if composition is not None:
            def produced(_result: object) -> None:
                if current():
                    window.statusBar().showMessage(
                        "Paper 模擬已保存到原帳本；研究原件與 Forward 資格維持原狀。"
                    )

            dialog.paperProduced.connect(produced)
            dialog.returnToEntryRequested.connect(
                lambda original: timeline.select_entry(original)
                if current() and original is value
                else None
            )
        dialog.open()

    window._verify_timeline_entry(value, apply, evidence_baseline=True)


def start_original_verification(
    window: Any, reader: Any, arguments: tuple[Any, ...], completed: Any
) -> None:
    """原件回訪共用同一可取消、可收尾的背景讀取生命週期。"""

    from ui_qt.workers.task_worker import TaskWorker

    if getattr(window, "_shutdown_close_requested", False):
        return
    previous = getattr(window, "_timeline_original_worker", None)
    if previous is not None and previous.isRunning():
        previous.cancel(cooperative=True, wait=False)
    worker = TaskWorker(reader, *arguments)
    window._timeline_original_worker = worker
    workers = getattr(window, "_timeline_original_workers", None)
    if workers is None:
        workers = window._timeline_original_workers = set()
    workers.add(worker)

    def current() -> bool:
        return (
            not getattr(window, "_shutdown_close_requested", False)
            and getattr(window, "_timeline_original_worker", None) is worker
        )

    def apply(value: object) -> None:
        if current():
            completed(value)

    def failed(message: str) -> None:
        if current():
            window.statusBar().showMessage("原版本回訪未完成；保留原畫面：" + str(message).splitlines()[0])

    def cleanup() -> None:
        workers.discard(worker)
        if getattr(window, "_timeline_original_worker", None) is worker:
            window._timeline_original_worker = None
        worker.deleteLater()

    worker.finished.connect(apply)
    worker.error.connect(failed)
    worker.native_thread_finished.connect(cleanup)
    window.statusBar().showMessage("正在重新核對所選筆記、修訂與原來源…")
    worker.start()


def open_timeline_original(
    window: Any, value: object, *, return_route: str = "journal"
) -> None:
    """從研究時間軸核驗並開啟原保存報告、價格書籤或題材版本。"""

    if (
        type(value) is not ResearchTimelineEntry
        or return_route not in {"journal", "overview"}
        or (
            return_route == "overview"
            and (
                value.kind != "report"
                or not isinstance(value.data_date, str)
                or not value.data_date.strip()
                or not isinstance(value.source_identity, str)
                or not value.source_identity.strip()
            )
        )
    ):
        return
    entry = value
    timeline = window.research_timeline_view

    def apply(result: object) -> None:
        if (
            timeline._selected is not entry
            or window.workspace_stack.currentWidget() is not window.workspace_widgets["research_timeline"]
        ):
            return
        if not isinstance(result, tuple) or len(result) != 2:
            return
        note, price_state = result
        window._timeline_detail_view_state = timeline.capture_view_state()
        window._timeline_detail_entry = None
        if entry.kind == "report":
            window.stock_research_workspace.show_saved_report_snapshot(note.snapshot)
            window._select_main_workspace("stock_research")
            window._timeline_detail_entry = entry
            window.product_shell.set_detail_origin(return_route)
        elif entry.kind == "price":
            window._timeline_pending_price_entry = entry
            window._open_price_bookmark_state(price_state)
        elif entry.kind == "theme":
            window._open_theme_note_snapshot(note.snapshot_identity_sha256)

    window._verify_timeline_entry(entry, apply)


def save_technical_official_bookmark(window: Any, value: object) -> None:
    """保存原查詢收藏；成功後刷新觀察清單，不產生最新研究。"""

    from app_module.daily_market_technical_official_disposition_bookmark_v1 import (
        DailyMarketTechnicalOfficialDispositionBookmarkV1,
    )
    from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import (
        DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
    )
    from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import (
        DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
    )
    from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import (
        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
    )
    from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import (
        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
    )
    from ui_qt.workers.task_worker import TaskWorker

    if type(value) not in (
        DailyMarketTechnicalOfficialDispositionBookmarkV1,
        DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
        DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
    ):
        return
    service = getattr(window, "watchlist_service", None)
    if service is None or getattr(window, "_shutdown_close_requested", False):
        return
    view = (
        window.technical_official_revenue_research_view
        if type(value)
        in (
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
            DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
        )
        else window.technical_official_ma_research_view
        if type(value) is DailyMarketTechnicalOfficialDispositionMaBookmarkV1
        else window.technical_official_research_view
    )
    worker = TaskWorker(service.add_research_bookmark, value)
    workers = getattr(window, "_technical_official_bookmark_workers", None)
    if workers is None:
        workers = set()
        window._technical_official_bookmark_workers = workers
    workers.add(worker)
    view.bookmark_button.setEnabled(False)

    def completed(result: object) -> None:
        if getattr(window, "_shutdown_close_requested", False):
            return
        view.bookmark_button.setEnabled(True)
        message = f"股票 {value.stock_code} 的原研究收藏：{getattr(result, 'message', '收藏結果未提供')}"
        view.status_label.setText(message)
        window.statusBar().showMessage(message)
        watchlist = getattr(window, "watchlist_view", None)
        refresh = getattr(watchlist, "_load_watchlist", None)
        if callable(refresh):
            refresh()

    def failed(message: str) -> None:
        if getattr(window, "_shutdown_close_requested", False):
            return
        view.status_label.setText(f"收藏失敗：{message}")
        window.statusBar().showMessage(f"收藏失敗：{message}")

    def native_finished() -> None:
        if not getattr(window, "_shutdown_close_requested", False):
            view.bookmark_button.setEnabled(True)

    worker.finished.connect(completed)
    worker.error.connect(failed)
    worker.native_thread_finished.connect(native_finished)
    worker.native_thread_finished.connect(lambda: workers.discard(worker))
    worker.native_thread_finished.connect(worker.deleteLater)
    worker.start()


def connect_research_bookmark_routes(window: Any, recommendation: Any, watchlist: Any) -> None:
    """收藏通知只刷新觀察清單；最新研究必須由使用者另行要求。"""

    daily = recommendation.daily_market_research_view
    daily.bookmarkSaved.connect(lambda *_args: watchlist._load_watchlist())
    watchlist.latestResearchRequested.connect(window._open_latest_bookmark_research)
    watchlist.technicalBookmarkStateReady.connect(window._open_technical_bookmark_state)
    watchlist.technicalPriceBookmarkStateReady.connect(window._open_price_bookmark_state)
    watchlist.technicalOfficialBookmarkReady.connect(window._open_technical_official_bookmark)
    watchlist.technicalOfficialMaBookmarkReady.connect(window._open_technical_official_ma_bookmark)
    watchlist.technicalOfficialRevenueBookmarkReady.connect(
        window._open_technical_official_revenue_bookmark
    )
    composite_ready = getattr(watchlist, "technicalCompositeBookmarkReady", None)
    if callable(getattr(composite_ready, "connect", None)):
        composite_ready.connect(window._open_composite_research_bookmark)


def save_composite_research_bookmark(window: Any, value: object) -> None:
    """保存複合官方技術條件研究收藏。"""

    from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
    )
    from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
    )
    from ui_qt.workers.task_worker import TaskWorker

    if type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
        writer_name = "add_composite_research_bookmark_v2"
        reader_name = "read_composite_research_bookmark_v2"
        view_name = "technical_official_composite_price_research_view"
    elif type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
        writer_name = "add_composite_research_bookmark"
        reader_name = "read_composite_research_bookmark"
        view_name = "technical_official_composite_research_view"
    else:
        return
    service = getattr(window, "watchlist_service", None)
    watchlist = getattr(window, "watchlist_view", None)
    writer = getattr(service, writer_name, None)
    reader = getattr(service, reader_name, None)
    signal = getattr(watchlist, "technicalCompositeBookmarkReady", None)
    view = getattr(window, view_name, None)
    if (
        not callable(writer)
        or not callable(reader)
        or not callable(getattr(signal, "connect", None))
        or view is None
        or getattr(window, "_shutdown_close_requested", False)
    ):
        if view is not None:
            view.status_label.setText("複合收藏未保存：Watchlist typed storage／decode 路由未就緒。")
        return
    worker = TaskWorker(writer, value)
    workers = getattr(window, "_technical_official_bookmark_workers", None)
    if workers is None:
        workers = set()
        window._technical_official_bookmark_workers = workers
    workers.add(worker)
    view.bookmark_button.setEnabled(False)

    def completed(result: object) -> None:
        if getattr(window, "_shutdown_close_requested", False):
            return
        view.bookmark_button.setEnabled(True)
        message = getattr(result, "message", "複合收藏結果未提供")
        view.status_label.setText(f"複合研究收藏：{message}")
        refresh = getattr(watchlist, "_load_watchlist", None)
        if callable(refresh):
            refresh()

    def failed(message: str) -> None:
        if not getattr(window, "_shutdown_close_requested", False):
            view.status_label.setText(f"複合收藏失敗：{message}")

    def native_finished() -> None:
        if not getattr(window, "_shutdown_close_requested", False):
            view.bookmark_button.setEnabled(True)

    worker.finished.connect(completed)
    worker.error.connect(failed)
    worker.native_thread_finished.connect(native_finished)
    worker.native_thread_finished.connect(lambda: workers.discard(worker))
    worker.native_thread_finished.connect(worker.deleteLater)
    worker.start()


def open_composite_research_bookmark(window: Any, value: object) -> None:
    """還原已驗證的複合技術研究收藏。"""

    from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
    )
    from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
    )

    if type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
        view_name = "technical_official_composite_price_research_view"
    elif type(value) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
        view_name = "technical_official_composite_research_view"
    else:
        return
    view = getattr(window, view_name, None)
    if view is None or getattr(window, "_shutdown_close_requested", False):
        return
    if not view.restore_bookmark(value):
        return
    recommendation = getattr(window, "workspace_widgets", {}).get("recommendation")
    tabs = getattr(recommendation, "result_source_tabs", None)
    if tabs is not None:
        tabs.setCurrentWidget(view)
    window._select_main_workspace("recommendation")


def open_technical_official_revenue_bookmark(window: Any, value: object) -> None:
    """沿原月營收收藏核驗，保留來源、篩選與原結果頁。"""

    from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import (
        DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
    )
    from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import (
        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
    )
    from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import (
        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
    )

    if (
        type(value)
        not in (
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
            DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
        )
        or getattr(window, "_shutdown_close_requested", False)
    ):
        return
    view = getattr(window, "technical_official_revenue_research_view", None)
    if view is None:
        return
    if isinstance(
        value,
        (
            DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
            DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
        ),
    ):
        service = getattr(window, "watchlist_service", None)
        if service is None:
            return
        try:
            saved = service.get_research_bookmark(value.bookmark_id)
            if (
                not isinstance(
                    saved,
                    (
                        DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
                        DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
                    ),
                )
                or type(saved) is not type(value)
                or saved.to_dict() != value.to_dict()
            ):
                raise ValueError("每日月營收收藏與實際保存內容不符")
        except (TypeError, ValueError) as exc:
            window.statusBar().showMessage(f"每日月營收收藏無法核驗：{exc}")
            return
    if not view.restore_bookmark(value):
        window.statusBar().showMessage("月營收研究頁尚忙；原研究保留，請稍後重開收藏。")
        return
    window._select_main_workspace("recommendation")
    window.recommendation_view.result_source_tabs.setCurrentWidget(view)


def open_technical_official_ma_bookmark(window: Any, value: object) -> None:
    """專用 MA 頁一次核驗原收藏，保留同源查詢與跨頁比較。"""

    from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import (
        DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
    )

    if (
        type(value) is not DailyMarketTechnicalOfficialDispositionMaBookmarkV1
        or getattr(window, "_shutdown_close_requested", False)
    ):
        return
    view = getattr(window, "technical_official_ma_research_view", None)
    if view is None:
        return
    if not view.restore_bookmark(value):
        window.statusBar().showMessage("四均線研究頁尚忙；原研究保留，請稍後重開收藏。")
        return
    window._select_main_workspace("recommendation")
    window.recommendation_view.result_source_tabs.setCurrentWidget(view)


def open_price_bookmark_state(window: Any, value: object) -> None:
    """交接同次收藏核驗的價格頁，不再重開第二遍來源。"""

    from app_module.daily_market_technical_universe_price_bookmark_v1 import (
        DailyMarketTechnicalUniversePriceBookmarkStateV1,
    )

    if (
        type(value) is not DailyMarketTechnicalUniversePriceBookmarkStateV1
        or getattr(window, "_shutdown_close_requested", False)
    ):
        return
    recommendation = getattr(window, "recommendation_view", None)
    daily = getattr(recommendation, "daily_market_research_view", None)
    view = getattr(daily, "technical_price_view", None)
    if view is None or getattr(daily, "_shutting_down", True):
        return
    if not view.restore_bookmark_state(value):
        window.statusBar().showMessage(
            "價格研究頁尚忙或來源不符；原表格保留，請稍後重新核驗收藏。"
        )
        return
    window._select_main_workspace("recommendation")
    recommendation.result_source_tabs.setCurrentWidget(daily)
    if not view.open_selected_stock():
        window.statusBar().showMessage(
            "已還原原價格研究；請選取原股票再開同源個股，未改讀一般價庫。"
        )


def open_technical_official_bookmark(window: Any, value: object) -> None:
    """原 query fresh 重開，不轉成一般報告或最新來源。"""

    from app_module.daily_market_technical_official_disposition_bookmark_v1 import (
        DailyMarketTechnicalOfficialDispositionBookmarkV1,
    )

    if type(value) is not DailyMarketTechnicalOfficialDispositionBookmarkV1:
        return
    if getattr(window, "_shutdown_close_requested", False):
        return
    view = getattr(window, "technical_official_research_view", None)
    if view is None:
        return
    view.restore_bookmark(value)
    window._select_main_workspace("recommendation")
    window.recommendation_view.result_source_tabs.setCurrentWidget(view)


def open_technical_bookmark_state(window: Any, value: object) -> None:
    """還原觀察清單嚴格讀回的原技術研究收藏。"""

    from app_module.daily_market_technical_universe_v4_bookmark import (
        DailyMarketTechnicalUniverseV4BookmarkState,
    )

    if not isinstance(value, DailyMarketTechnicalUniverseV4BookmarkState):
        return
    recommendation = getattr(window, "recommendation_view", None)
    daily = getattr(recommendation, "daily_market_research_view", None)
    view = getattr(daily, "technical_universe_view", None)
    if view is None or getattr(daily, "_shutting_down", True):
        return
    view.restore_bookmark_state(value)
    window._select_main_workspace("recommendation")
    recommendation.result_source_tabs.setCurrentWidget(daily)


def original_ranking_bookmark_confirmation_text(
    window: Any, context: ResearchStockContextDTO
) -> str:
    """組合原排名研究收藏確認視窗的完整核對摘要。"""

    rank = context.rank_context
    report_view = getattr(
        getattr(window, "stock_research_workspace", None), "report_view", None
    )
    report = getattr(report_view, "_loaded_report", None)
    ranking = getattr(report, "original_ranking", None)
    label = str(getattr(ranking, "native_score_label", "") or "")
    rank_number = getattr(ranking, "rank", None)
    window_dates = "、".join(rank.comparison_window_dates)
    return (
        f"股票：{context.stock_code}｜模式：{'週' if rank.period == 'week' else '日'}／"
        f"{'強勢 Top' if rank.direction == 'strong' else '弱勢 Bottom'}｜"
        f"原名次：{rank_number if rank_number is not None else rank.selected_rank}｜"
        f"publisher 標籤：{label or '原標籤待報告核對'}\n"
        f"決策日：{rank.decision_date}｜實際比較日：{rank.comparison_date} → {rank.latest_date}\n"
        f"比較窗口：{window_dates}｜規則：{rank.comparison_window_rule}\n"
        f"研究母體 SHA-256：{rank.research_universe_sha256}\n"
        f"方法／版本：{rank.method_name} {rank.method_version}｜"
        f"契約 SHA-256：{rank.method_contract_sha256}\n"
        f"排名 manifest identity／SHA-256：{rank.rank_snapshot_id}／{rank.source_hash}\n"
        f"父快照 identity／SHA-256：{rank.parent_snapshot_id}／{rank.parent_snapshot_hash}"
    )


def save_original_ranking_bookmark(window: Any, value: object) -> None:
    """經使用者確認後，收藏報告目前 context 指向的原排名版本。"""

    context = window._coerce_stock_research_context(value)
    if context is None or context.rank_context is None:
        window.statusBar().showMessage("原排名收藏 context 不完整；未保存。")
        return
    rank = context.rank_context
    if rank.selected_stock_code != context.stock_code:
        window.statusBar().showMessage("原排名收藏股票身份不一致；已拒絕保存。")
        return
    service = getattr(window, "watchlist_service", None)
    add_bookmark = getattr(service, "add_rank_research_bookmark", None)
    if not callable(add_bookmark):
        window.statusBar().showMessage("觀察清單服務不支援版本化原排名收藏；未保存。")
        return
    config = getattr(window, "config", None)
    db_path = getattr(config, "db_file", None) or getattr(config, "sqlite_db_file", None)
    if not db_path:
        window.statusBar().showMessage("未配置原排名核驗資料庫；未保存。")
        return
    try:
        from app_module.daily_market_research_bookmark import (
            create_original_stock_ranking_bookmark_from_context,
        )

        bookmark = create_original_stock_ranking_bookmark_from_context(
            context,
            db_path=db_path,
            sort_key=rank.sort_key,
            descending=rank.descending,
            filter_state=rank.filter_state,
        )
    except Exception as exc:
        code = str(getattr(exc, "code", "") or "").strip()
        reason = f"{code}: {exc}" if code else f"{type(exc).__name__}: {exc}"
        window.statusBar().showMessage(f"原排名來源已拒絕或版本不符；未收藏。原因：{reason}")
        return
    detail = window._original_ranking_bookmark_confirmation_text(context)
    if (
        QMessageBox.question(
            window,
            "確認收藏此原排名研究",
            f"將目前報告所指向的原始排名版本加入觀察清單？\n\n{detail}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        != QMessageBox.StandardButton.Yes
    ):
        window.statusBar().showMessage("已取消原排名收藏；觀察清單未變更。")
        return
    try:
        result = add_bookmark(bookmark)
    except Exception as exc:
        window.statusBar().showMessage(f"原排名收藏保存失敗：{type(exc).__name__}: {exc}。")
        return
    status = str(getattr(result, "status", "") or "")
    if status == "conflict":
        message = str(getattr(result, "message", "") or "收藏身份衝突")
        window.statusBar().showMessage(f"{message}；未覆寫既有收藏。")
        return
    if status not in {"added", "already_present"}:
        window.statusBar().showMessage(str(getattr(result, "message", "原排名收藏未能保存。")))
        return
    watchlist_view = getattr(window, "watchlist_view", None)
    refresh = getattr(watchlist_view, "_load_watchlist", None)
    if callable(refresh):
        refresh()
    bookmark_id = str(
        getattr(result, "source_id", "")
        or getattr(result, "bookmark_id", "")
        or getattr(bookmark, "bookmark_id", "")
    )
    window.statusBar().showMessage(
        f"{'已收藏' if status == 'added' else '此原排名已收藏'} {context.stock_code}；"
        f"來源 ID：{bookmark_id or '已核驗'}。"
    )


def open_current_stock_quote(window: Any, value: object) -> None:
    """開啟目前個股最新行情研究。"""

    context = window._coerce_stock_research_context(value)
    if context is not None:
        window._open_latest_bookmark_research(
            dataclass_replace(context, source_kind="explicit_latest_stock_research")
        )


def open_latest_bookmark_research(window: Any, value: object) -> None:
    """使用者明選另開最新可用資料，同時保留返回歷史原件的路線。"""

    context = window._coerce_stock_research_context(value)
    if context is not None and context.source_kind in {
        "personal_h20_saved_cohort",
        "personal_h20_research_bookmark",
    }:
        window._open_personal_h20_current_research(context)
        return
    workspace = getattr(window, "stock_research_workspace", None)
    capture = getattr(workspace, "capture_historical_view", None)
    token = capture() if callable(capture) else None
    if context is not None and token is not None:
        original = token.saved_snapshot or token.price_selection
        if (
            original is None
            or original.stock_code != context.stock_code
            or window.workspace_stack.currentWidget() is not window.workspace_widgets["stock_research"]
        ):
            return
        shell = window.product_shell
        origin = shell._detail_origin or shell.route_id
        entry = getattr(window, "_timeline_detail_entry", None)
        latest = ResearchStockContextDTO(
            stock_code=context.stock_code,
            stock_name=context.stock_name,
            source_kind="explicit_latest_stock_research",
            source_label="使用者明確要求另開最新可用資料；可返回歷史原件",
            source_workspace="stock_research",
        )
        window._open_stock_research_context(latest)
        window._historical_research_return = _HistoricalResearchReturn(token, origin, entry, latest)
        shell.set_detail_origin(origin)
        shell.return_button.setText("← 返回歷史原件")
        return
    if context is not None and (
        context.rank_context is not None
        or context.source_kind == "explicit_latest_stock_research"
    ):
        latest_context = ResearchStockContextDTO(
            stock_code=context.stock_code,
            stock_name=context.stock_name,
            source_kind="explicit_latest_stock_research",
            source_label="使用者明確要求另開最新個股研究",
            source_workspace="stock_research",
        )
        window._open_stock_research_context(latest_context)
        window._select_main_workspace("stock_research")
        return
    recommendation = getattr(window, "recommendation_view", None)
    daily = getattr(recommendation, "daily_market_research_view", None)
    opener = getattr(daily, "open_latest_research", None)
    if context is None or not callable(opener):
        return
    opener(context)
    window._select_main_workspace("recommendation")
    recommendation.result_source_tabs.setCurrentWidget(daily)
