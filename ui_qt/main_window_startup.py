"""桌面應用程式啟動、主題套用、版本識別文字與啟動失敗清理協調器（無 MainWindow 反向匯入）。"""

from __future__ import annotations

import logging
import os
from pathlib import Path
import sys
import traceback
from typing import Any, Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from app_module.application_bootstrap import ApplicationSettings
from app_module.build_identity import BuildIdentity, detect_build_identity
from ui_qt.theme import build_global_stylesheet
from ui_qt.theme.fonts import (
    preferred_qt_chinese_font_family,
    register_qt_chinese_fonts,
)


def configure_console_streams() -> None:
    """讓 Windows 非 UTF-8 console 不會因為啟動訊息而中止 App。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if not callable(reconfigure):
            continue
        try:
            reconfigure(encoding="utf-8", errors="backslashreplace")
        except (OSError, ValueError):
            # Console／test capture stream 可能不允許重新設定；啟動流程
            # 仍應繼續，真正的 exception 會由 crash diagnostics 記錄。
            continue


def apply_app_theme(app: QApplication) -> None:
    """套用 Fusion、中文字體、深色調色盤與全域 QSS。"""
    app.setStyle("Fusion")
    loaded_families = register_qt_chinese_fonts()
    preferred_family = preferred_qt_chinese_font_family(loaded_families)
    if preferred_family:
        font = QFont(preferred_family, app.font().pointSize())
        app.setFont(font)
    from ui_qt.theme.qss import build_dark_palette

    app.setPalette(build_dark_palette())
    app.setStyleSheet(build_global_stylesheet())


def format_build_identity_display(
    build_identity: BuildIdentity,
    *,
    explicit_build_identity: bool,
) -> str:
    """依來源驗證結果組出主視窗標題與狀態列顯示的版本文字。"""
    if (
        build_identity.channel in {"development", "release"}
        and build_identity.source_commit != "unknown"
    ):
        if explicit_build_identity:
            readable_version = build_identity.version.partition("+")[0]
        else:
            from ui_qt.utils.date_format import taipei_today_str

            readable_version = taipei_today_str()
        channel_label = "開發版" if build_identity.channel == "development" else "發布版"
        return f"{readable_version}｜{channel_label}"
    if build_identity.channel == "unverified" or build_identity.source_commit == "unknown":
        return "未核實版本｜請檢查程式來源"
    return build_identity.display_text


def format_build_identity_tooltip(
    build_identity: BuildIdentity,
    application_settings: ApplicationSettings,
) -> str:
    """組出包含版本、commit、依賴鎖與資料路徑的狀態列提示文字。"""
    return (
        f"版本：{build_identity.version}\n"
        f"通道：{build_identity.channel}\n"
        f"來源 commit：{build_identity.source_commit}\n"
        f"含未提交變更：{'是' if build_identity.dirty else '否'}\n"
        f"依賴鎖 SHA-256：{build_identity.dependency_lock_sha256 or '未知'}\n"
        f"設定：{application_settings.config_path}\n"
        f"行情：{application_settings.environment['DATA_ROOT']}\n"
        f"輸出：{application_settings.environment['OUTPUT_ROOT']}\n"
        f"執行狀態：{application_settings.runtime_state_root}\n"
        f"研究紀錄：{application_settings.ml_registry_repository_root}\n"
        f"程式資源：{application_settings.resource_root}"
    )


def cleanup_startup(
    app: QApplication,
    controller: Any,
    *,
    drain_deferred_deletes_fn: Callable[[QApplication, tuple[Any, ...]], None],
    record_diagnostic_fn: Callable[..., Any],
) -> None:
    """不顯示半成品視窗，沿既有合作式關閉流程等待 worker 結束。"""
    window = controller.window
    controller.dismiss()
    if window is None:
        return
    try:
        window.hide()
        window.close()
    except RuntimeError:
        record_diagnostic_fn("startup_cleanup_skipped_deleted_window")
        return
    try:
        close_finalizing = getattr(window, "_shutdown_close_finalizing", True)
    except RuntimeError:
        record_diagnostic_fn("startup_cleanup_skipped_deleted_window")
        return
    if not close_finalizing:
        timer = QTimer()
        timer.setInterval(50)

        def quit_after_close_finalizes() -> None:
            try:
                finalizing = window._shutdown_close_finalizing
            except RuntimeError:
                finalizing = True
            if finalizing:
                app.quit()

        timer.timeout.connect(quit_after_close_finalizes)
        timer.start()
        app.exec()
        timer.stop()
    try:
        drain_deferred_deletes_fn(app, (window,))
    except RuntimeError:
        record_diagnostic_fn("startup_cleanup_drain_stopped_invalid_object")


def _show_first_setup_notice(window: Any, application_settings: ApplicationSettings) -> None:
    def show_first_setup() -> None:
        box = QMessageBox(window)
        box.setWindowTitle("baldr 首次資料設定")
        box.setText(
            f"目前使用空資料根：{application_settings.environment['DATA_ROOT']}\n"
            f"請在 {application_settings.config_path} 明示 DATA_ROOT 與 OUTPUT_ROOT 後重開。\n"
            "私人資料與模型請沿原設定成對選定；未設定不會自動啟用。"
        )
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        box.show()

    QTimer.singleShot(250, show_first_setup)


def validate_main_window_init_args(
    *,
    daily_market_snapshot_root: str | Path | None,
    daily_market_snapshot_cohort_id: str | None,
    original_stock_ranking_root: str | Path | None,
) -> None:
    """驗證 MainWindow 明示來源參數配對與非空契約。"""
    if (daily_market_snapshot_root is None) != (daily_market_snapshot_cohort_id is None):
        raise ValueError(
            "daily_market_snapshot_root 與 daily_market_snapshot_cohort_id 必須一起明示"
        )
    for name, value in (
        ("daily_market_snapshot_root", daily_market_snapshot_root),
        ("daily_market_snapshot_cohort_id", daily_market_snapshot_cohort_id),
        ("original_stock_ranking_root", original_stock_ranking_root),
    ):
        if value is not None and not str(value).strip():
            raise ValueError(f"{name} 不可為空")
    if original_stock_ranking_root is not None and daily_market_snapshot_root is None:
        raise ValueError("original_stock_ranking_root 必須搭配明示每日研究快照 root／cohort")


def bind_assembled_services(window: Any, services: Any) -> None:
    """將 assemble_main_window_services 的結果一次性綁定至 MainWindow。"""
    for attr in (
        "config",
        "personal_policy_config_path",
        "calendar_daily_acceptances",
        "calendar_daily_acceptance_error",
        "daily_monthly_revenue_research_reader",
        "daily_monthly_revenue_research_reader_factory",
        "daily_monthly_revenue_research_exact_reader_factory",
        "screening_service",
        "industry_strength_service",
        "regime_service",
        "recommendation_service",
        "update_service",
        "backtest_service",
        "broker_flow_service",
        "research_session_store",
        "journal_storage_selection",
        "journal_service",
        "decision_continuity_controller",
        "watchlist_service",
        "universe_service",
        "stock_research_ml_registry",
        "daily_market_snapshot_root",
        "daily_market_snapshot_cohort_id",
        "original_stock_ranking_root",
        "daily_market_research_screener_service",
        "stock_research_report_service",
        "decision_outcome_journey_service",
    ):
        setattr(window, attr, getattr(services, attr))
    window._stock_research_ml_registry_warning = services.stock_research_ml_registry_warning
    window._apply_personal_portfolio_bundle(services.personal_portfolio)
    if services.watchlist_storage_status is not None:
        window.watchlist_storage_status = services.watchlist_storage_status


def create_company_mapping_warning(window: Any, recommendation_service: Any, config: Any) -> Any:
    """若公司名錄缺件，建立狀態列永久提示標籤。"""
    from PySide6.QtWidgets import QLabel

    mapper = getattr(recommendation_service, "industry_mapper", None)
    mapping_issue = getattr(mapper, "company_mapping_issue", "")
    if not (isinstance(mapping_issue, str) and mapping_issue):
        return None
    company_file = config.meta_data_dir / "companies.csv"
    reason = (
        mapping_issue + "；產業篩選暫不可用。"
        "請至「資料與更新」檢查公司名錄：" + str(company_file)
    )
    warning = QLabel("公司名錄缺件｜產業篩選不可用", window)
    warning.setObjectName("companyMappingWarning")
    warning.setAccessibleName(reason)
    warning.setToolTip(reason)
    window.statusBar().addPermanentWidget(warning)
    return warning


def run_desktop_app(
    *,
    application_settings: ApplicationSettings | None,
    build_identity: BuildIdentity | None,
    startup_controller: Any,
    window_factory: Callable[..., Any],
    set_startup_controller: Callable[[Any], None],
    get_startup_controller: Callable[[], Any],
    set_crash_log_path: Callable[[Path | None], None],
    install_crash_diagnostics_fn: Callable[[], Path | None],
    record_diagnostic_fn: Callable[..., Any],
    record_exception_fn: Callable[..., Any],
    drain_deferred_deletes_fn: Callable[[QApplication, tuple[Any, ...]], None],
    apply_theme_fn: Callable[[QApplication], None] = apply_app_theme,
    configure_streams_fn: Callable[[], None] = configure_console_streams,
) -> int:
    """執行桌面應用程式啟動與事件迴圈生命週期。"""
    if application_settings is None:
        from baldr_launcher import initialize_application

        application_settings = initialize_application()
    if build_identity is None:
        build_identity = detect_build_identity(repository_root=application_settings.resource_root)
    previous_startup = get_startup_controller()
    set_startup_controller(startup_controller)
    crash_log_path = install_crash_diagnostics_fn()
    set_crash_log_path(crash_log_path)

    configure_streams_fn()
    print("[Main] 開始啟動應用程序...")
    if crash_log_path is not None:
        print(f"[Main] Crash diagnostics: {crash_log_path}")

    app: QApplication | None = None
    try:
        print("[Main] 正在創建 QApplication...")
        app = QApplication.instance() or QApplication(sys.argv)
        app.setOrganizationName("TechnicalAnalysis")
        app.setApplicationName("TechnicalAnalysis")
        print("[Main] QApplication 創建成功")

        icon_path = application_settings.resource_root / "ui_qt" / "app_icon.png"
        if icon_path.exists():
            icon_path_abs = icon_path.resolve()
            app.setWindowIcon(QIcon(str(icon_path_abs)))
            print(f"[Main] 應用程序 icon 設置完成: {icon_path_abs}")
        else:
            print(f"[Main] 警告: Icon 檔案不存在: {icon_path}")

        apply_theme_fn(app)
        print("[Main] Midnight Analyst 樣式設置完成")

        try:
            print("[Main] 正在創建主窗口...")
            window = window_factory(
                application_settings=application_settings,
                build_identity=build_identity,
            )
            if application_settings.configured and os.environ.get("BALDR_CLASSIC_UI") != "1":
                try:
                    from ui_qt.widgets.research_digest import install

                    install(window)
                except Exception:
                    logging.getLogger(__name__).exception("Current market data unavailable")
            if not application_settings.configured:
                _show_first_setup_notice(window, application_settings)
            print("[Main] 主窗口創建成功")

            print("[Main] 正在顯示主窗口...")
            if startup_controller is not None:
                startup_controller.ready(window)
            else:
                window.show()
            print("[Main] 主窗口顯示成功")
            print("[Main] 應用程序準備就緒，進入事件循環...")
        except Exception as e:
            from ui_qt.startup_view import StartupCancelled

            if startup_controller is not None:
                cleanup_startup(
                    app,
                    startup_controller,
                    drain_deferred_deletes_fn=drain_deferred_deletes_fn,
                    record_diagnostic_fn=record_diagnostic_fn,
                )
            if isinstance(e, StartupCancelled):
                return 0
            record_exception_fn("main_window_initialization", e)
            print("[Main] 錯誤：創建主窗口失敗")
            print(f"[Main] 錯誤類型: {type(e).__name__}")
            print(f"[Main] 錯誤訊息: {str(e)}")
            print(f"[Main] 詳細堆疊追蹤:\n{traceback.format_exc()}")
            return 1

        record_diagnostic_fn("qapplication_exec_started")
        print("[Main] 開始運行應用程序事件循環...")
        exit_code = app.exec()
        record_diagnostic_fn("qapplication_exec_returned", exit_code=exit_code)
        print(f"[Main] 應用程序退出，退出碼: {exit_code}")
        # closeEvent 只會隱藏／接受主視窗；若把 QObject 留到 Python
        # interpreter shutdown，PySide6／Qt6 可能在 native teardown 卡住。
        drain_deferred_deletes_fn(app, (window,))
        return int(exit_code)
    except Exception as e:
        record_exception_fn("application_startup", e)
        if startup_controller is not None and app is not None:
            cleanup_startup(
                app,
                startup_controller,
                drain_deferred_deletes_fn=drain_deferred_deletes_fn,
                record_diagnostic_fn=record_diagnostic_fn,
            )
        print("[Main] 錯誤：應用程序啟動失敗")
        print(f"[Main] 錯誤類型: {type(e).__name__}")
        print(f"[Main] 錯誤訊息: {str(e)}")
        print(f"[Main] 詳細堆疊追蹤:\n{traceback.format_exc()}")
        return 1
    finally:
        set_startup_controller(previous_startup)
