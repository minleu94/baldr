"""產業題材版本庫瀏覽與背景掃描面板控制器（無 View 類別反向匯入）。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QFileDialog

from app_module.theme_snapshot_catalog import ThemeSnapshotCatalogResult
from ui_qt.workers.task_worker import TaskWorker


def choose_catalog_root(view: Any) -> None:
    if view._closed or view._busy or view._catalog_scan_worker is not None:
        return
    selected = QFileDialog.getExistingDirectory(
        view,
        "更換本機題材版本庫位置",
        str(view._catalog_root) if view._catalog_root is not None else "",
    )
    if not selected:
        return
    selected_root = Path(selected).resolve()
    view.configure_catalog_root(selected_root)
    view.catalogRootSelected.emit(selected_root)


def configure_catalog_root(view: Any, root: Path | None) -> None:
    """設定版本庫位置並背景刷新可讀版本清單。"""
    if root is not None and not isinstance(root, Path):
        raise TypeError("root 必須是 pathlib.Path 或 None")
    view._catalog_root = root
    view.catalog_root_label.setText(str(root) if root is not None else "尚未設定")
    if root is None:
        clear_catalog_version_list(view, "尚未設定版本庫位置。")
    elif not root.is_dir():
        clear_catalog_version_list(view, "這個版本庫路徑目前不存在，沒有可選版本。")
    else:
        view.refresh_catalog_versions()
    view._update_controls()


def clear_catalog_version_list(view: Any, message: str) -> None:
    view._catalog_entries = ()
    view.catalog_list_status_label.setToolTip("")
    view.catalog_list_status_label.setAccessibleDescription(message)
    blocker = QSignalBlocker(view.catalog_version_combo)
    view.catalog_version_combo.clear()
    view.catalog_version_combo.addItem("目前沒有可選版本", None)
    del blocker
    view.catalog_list_status_label.setText(message)


def refresh_catalog_versions(view: Any, *, list_snapshots_fn: Callable[..., Any]) -> bool:
    """在背景讀取且完整驗證版本庫中的歷史題材版本。"""
    root = view._catalog_root
    if (
        view._closed or view._busy or view._catalog_scan_worker is not None
        or root is None
    ):
        return False
    if not root.is_dir():
        clear_catalog_version_list(view, "這個版本庫路徑目前不存在，沒有可選版本。")
        view._update_controls()
        return False
    view._catalog_scan_generation += 1
    generation = view._catalog_scan_generation
    view._catalog_scan_result = None
    view._catalog_scan_error = ""
    view.catalog_list_status_label.setText("正在驗證版本庫中的已保存版本…")
    worker = TaskWorker(
        list_snapshots_fn,
        root,
        known_at=datetime.now(timezone.utc),
    )
    view._catalog_scan_worker = worker
    view._catalog_scan_worker_generation = generation
    worker.finished.connect(
        view._receive_catalog_scan_result, Qt.ConnectionType.QueuedConnection
    )
    worker.error.connect(
        view._receive_catalog_scan_error, Qt.ConnectionType.QueuedConnection
    )
    worker.cancelled.connect(
        view._receive_catalog_scan_cancelled, Qt.ConnectionType.QueuedConnection
    )
    worker.native_thread_finished.connect(
        view._finish_catalog_scan, Qt.ConnectionType.QueuedConnection
    )
    view._update_controls()
    try:
        worker.start()
    except Exception as exc:
        view._catalog_scan_worker = None
        view._catalog_scan_worker_generation = None
        view.catalog_list_status_label.setText(
            f"版本清單無法啟動讀取：{str(exc).splitlines()[0]}"
        )
        worker.deleteLater()
        view._update_controls()
        return False
    return True


def finish_catalog_scan(view: Any, worker: Any) -> None:
    if worker is not view._catalog_scan_worker:
        return
    result = view._catalog_scan_result
    error = view._catalog_scan_error
    view._catalog_scan_worker = None
    view._catalog_scan_worker_generation = None
    view._catalog_scan_result = None
    view._catalog_scan_error = ""
    try:
        if view._closed:
            return
        if error:
            clear_catalog_version_list(view, "版本清單讀取失敗：" + error.splitlines()[0])
        elif not isinstance(result, ThemeSnapshotCatalogResult):
            clear_catalog_version_list(view, "版本清單沒有回傳可核驗的讀取結果。")
        else:
            render_catalog_version_list(view, result)
    finally:
        view._update_controls()
        worker.deleteLater()


def render_catalog_version_list(view: Any, result: ThemeSnapshotCatalogResult) -> None:
    view._catalog_entries = result.entries
    blocker = QSignalBlocker(view.catalog_version_combo)
    view.catalog_version_combo.clear()
    if not result.entries:
        view.catalog_version_combo.addItem("目前沒有可讀版本", None)
    else:
        view.catalog_version_combo.addItem(
            f"選擇版本（{len(result.entries)} 個已核驗）", None
        )
        for index, entry in enumerate(result.entries):
            kind = (
                "價量研究" if entry.schema == "baldr.theme_research_snapshot.v1"
                else "法人流向（櫃買）"
            )
            mapping = entry.snapshot.mapping
            covered_themes = len({(row.chain_name, row.theme_name) for row in mapping})
            covered_stocks = len({row.stock_id for row in mapping})
            warning_count = len(entry.snapshot.report.warnings)
            quality = "已核驗／無提醒" if warning_count == 0 else f"已核驗／{warning_count} 項提醒"
            label = (
                f"{entry.data_date.isoformat()}｜{kind}｜"
                f"{covered_themes} 個題材／{covered_stocks} 檔股票｜{quality}"
            )
            view.catalog_version_combo.addItem(label, index)
            details = (
                f"資料日：{entry.data_date.isoformat()}\n"
                f"版本類型：{kind}\n"
                f"映射涵蓋：{covered_themes} 個產業鏈／題材組合、{covered_stocks} 檔股票\n"
                f"讀取品質：已通過完整版本 reader；{warning_count} 項資料提醒\n"
                f"保存時間：{entry.saved_completed_at.isoformat()}\n"
                f"版本識別：{entry.identity_sha256}"
            )
            view.catalog_version_combo.setItemData(
                view.catalog_version_combo.count() - 1,
                details,
                Qt.ItemDataRole.ToolTipRole,
            )
    del blocker
    if not result.entries:
        if result.limited:
            message = (
                "版本庫候選超過安全檢查範圍，沒有宣稱清單完整："
                + (result.limit_reason or "讀取上限已達")
            )
        elif result.candidate_count:
            message = (
                f"找到 {result.candidate_count} 個版本候選，但都未通過讀取驗證；"
                "停留查看拒絕原因，或確認版本檔是否完整。"
            )
        else:
            message = "目前版本庫沒有已保存的題材版本。"
    else:
        message = f"已核驗 {result.verified_count} 個可讀版本。"
        rejected = len(result.rejections)
        if rejected:
            message += f"另有 {rejected} 個候選未通過驗證（停留查看原因）。"
        if result.limited:
            message += "已達安全檢查上限，清單可能不完整。"
    rejection_details = "\n".join(
        f"{item.path}：{item.reason}"
        for item in result.rejections[:8]
    )
    if len(result.rejections) > 8:
        rejection_details += f"\n另有 {len(result.rejections) - 8} 個拒絕原因未顯示。"
    view.catalog_list_status_label.setToolTip(rejection_details)
    view.catalog_list_status_label.setAccessibleDescription(
        message + ("\n" + rejection_details if rejection_details else "")
    )
    view.catalog_list_status_label.setText(message)
    if view._snapshot is None and not view._busy and result.entries and view.catalog_version_combo.count() > 1:
        view.catalog_version_combo.setCurrentIndex(1)
        view._load_selected_catalog_version()


def load_selected_catalog_version(view: Any) -> None:
    if view._closed or view._busy:
        return
    selected = view.catalog_version_combo.currentData(Qt.ItemDataRole.UserRole)
    if type(selected) is not int or not 0 <= selected < len(view._catalog_entries):
        view.status_label.setText("先從已核驗版本清單選擇一個版本。")
        return
    entry = view._catalog_entries[selected]
    view.load_snapshot(
        entry.manifest_path,
        expected_identity_sha256=entry.identity_sha256,
    )
