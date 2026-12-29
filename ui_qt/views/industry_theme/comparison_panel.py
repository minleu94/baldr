"""產業題材雙版本原值比較面板控制器（接收明確 View 狀態介面，不反向匯入 View 類別）。"""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtWidgets import QFileDialog

from app_module.theme_research_presentation import (
    ThemeReturnVersionObservation,
    build_theme_return_two_version_presentation,
)
from app_module.theme_research_snapshot import ThemeResearchSnapshot
from ui_qt.workers.task_worker import TaskWorker


def comparison_display_value(value: Decimal | None) -> str:
    """長原值只縮短畫面字串；完整 Decimal 仍保留於 DTO 與提示。"""
    if value is None:
        return "未知"
    original = str(value)
    if value == 0 and ("E" in original or len(original) > 14):
        return "0（完整原值見提示）"
    if len(original) <= 14:
        return original
    shortened = format(value, ".4f")
    if Decimal(shortened) == 0:
        shortened = format(value, ".4E")
    return f"約{shortened}（完整原值見提示）"


def toggle_comparison(view: Any, expanded: bool) -> None:
    if view._closed or view._busy or view._snapshot is None:
        expanded = False
        blocker = QSignalBlocker(view.comparison_toggle)
        view.comparison_toggle.setChecked(False)
        del blocker
    view.comparison_group.setVisible(expanded)
    view.comparison_toggle.setText(
        "雙版本題材原值比較（收合）" if expanded else "雙版本題材原值比較（展開）"
    )


def clear_comparison_coverage(view: Any) -> None:
    """清除沒有有效題材選取時的覆蓋圖形與狀態。"""
    for bar, status in zip(
        view.comparison_coverage_bars, view.comparison_coverage_status_labels,
    ):
        bar.setVisible(False)
        bar.setRange(0, 1)
        bar.setValue(0)
        bar.setFormat("")
        bar.setAccessibleDescription("尚未選擇題材")
        status.clear()
        status.setAccessibleDescription("")
        status.setVisible(False)


def render_comparison_coverage(
    view: Any, index: int, observation: ThemeReturnVersionObservation,
) -> None:
    """只用同版報酬覆蓋計數呈現中性比例，不推定缺值為零。"""
    bar = view.comparison_coverage_bars[index]
    status = view.comparison_coverage_status_labels[index]
    bar.setVisible(False)
    bar.setRange(0, 1)
    bar.setValue(0)
    bar.setFormat("")
    bar.setAccessibleDescription("報酬覆蓋未知")
    status.setVisible(False)
    row_present = observation.row_present
    available = observation.returns_coverage
    members = observation.member_count
    if row_present is True and type(available) is int and type(members) is int and members > 0:
        exact = f"報酬覆蓋 {available} / {members} 位成員"
        bar.setRange(0, members)
        bar.setValue(available)
        bar.setFormat(exact)
        bar.setAccessibleDescription(exact)
        bar.setVisible(True)
        return
    if row_present is True and type(members) is int and members == 0:
        message = "報酬覆蓋：不適用（0 位成員；比例未知）"
    else:
        message = "報酬覆蓋：未知（無報表列或覆蓋不可用）"
    status.setText(message)
    status.setAccessibleDescription(message)
    status.setVisible(True)


def update_comparison_controls(view: Any) -> None:
    available = (
        not view._closed and not view._busy and view._snapshot is not None
        and view._comparison_worker is None
    )
    view.comparison_choose_button.setEnabled(available)
    view.comparison_load_button.setEnabled(available and view._comparison_paths is not None)
    view.comparison_toggle.setEnabled(available)
    loaded = view._comparison_snapshots is not None and not view._closed
    view.comparison_chain_filter.setEnabled(loaded)
    view.comparison_theme_filter.setEnabled(loaded)


def invalidate_comparison(view: Any, *, clear_paths: bool = True, collapse: bool = True) -> None:
    """使舊雙版本回呼失效並清除原值；主版本變動時一律呼叫。"""
    view._comparison_generation += 1
    if view._comparison_worker is not None:
        view._comparison_worker.cancel(cooperative=True, wait=False)
    view._comparison_result = None
    view._comparison_error = ""
    view._comparison_snapshots = None
    view._comparison_presentation = None
    if clear_paths:
        view._comparison_paths = None
    view.comparison_status.setText("尚未明選雙版本。")
    clear_comparison_coverage(view)
    for label in view.comparison_version_labels:
        label.setText("尚未讀取版本。")
    blockers = [
        QSignalBlocker(view.comparison_chain_filter),
        QSignalBlocker(view.comparison_theme_filter),
    ]
    view.comparison_chain_filter.clear()
    view.comparison_theme_filter.clear()
    view.comparison_chain_filter.addItem("尚未選擇", None)
    view.comparison_theme_filter.addItem("尚未選擇", None)
    del blockers
    if collapse:
        blocker = QSignalBlocker(view.comparison_toggle)
        view.comparison_toggle.setChecked(False)
        del blocker
        toggle_comparison(view, False)
    update_comparison_controls(view)


def choose_comparison_snapshots(view: Any) -> None:
    if (view._closed or view._busy or view._snapshot is None
            or view._comparison_worker is not None):
        return
    original_generation = view._generation
    original_snapshot = view._snapshot
    invalidate_comparison(view, collapse=False)
    view.comparison_status.setText("請依序明選兩份題材 manifest。")
    first_name, _ = QFileDialog.getOpenFileName(
        view, "選取雙版本比較的第一個 manifest", "",
        "題材版本 manifest (*.json);;所有檔案 (*.*)",
    )
    if not first_name:
        view.comparison_status.setText("已取消雙版本明選；比較已清除。")
        return
    second_name, _ = QFileDialog.getOpenFileName(
        view, "選取雙版本比較的第二個 manifest", "",
        "題材版本 manifest (*.json);;所有檔案 (*.*)",
    )
    if not second_name:
        view.comparison_status.setText("已取消雙版本明選；比較已清除。")
        return
    if (view._closed or view._busy or view._generation != original_generation
            or view._snapshot is not original_snapshot
            or view._comparison_worker is not None):
        invalidate_comparison(view)
        return
    view._comparison_paths = (Path(first_name), Path(second_name))
    view._load_comparison_snapshots()


def load_comparison_snapshots(view: Any, *, reader_fn: Callable[..., Any]) -> None:
    paths = view._comparison_paths
    if (view._closed or view._busy or view._snapshot is None
            or view._comparison_worker is not None or paths is None):
        return
    view._comparison_generation += 1
    generation = view._comparison_generation
    view._comparison_snapshots = None
    view._comparison_presentation = None
    view._comparison_result = None
    view._comparison_error = ""
    view.comparison_status.setText("正在分別驗讀明選的兩個 manifest…")
    clear_comparison_coverage(view)
    for label in view.comparison_version_labels:
        label.setText("版本讀取中。")
    worker = TaskWorker(reader_fn, *paths)
    view._comparison_worker = worker
    view._comparison_worker_generation = generation
    worker.finished.connect(view._receive_comparison_result, Qt.ConnectionType.QueuedConnection)
    worker.error.connect(view._receive_comparison_error, Qt.ConnectionType.QueuedConnection)
    worker.cancelled.connect(view._receive_comparison_cancelled, Qt.ConnectionType.QueuedConnection)
    worker.native_thread_finished.connect(view._finish_comparison_load, Qt.ConnectionType.QueuedConnection)
    update_comparison_controls(view)
    try:
        worker.start()
    except Exception as exc:
        view._comparison_worker = None
        view._comparison_worker_generation = None
        view._comparison_result = None
        view._comparison_error = ""
        invalidate_comparison(view, clear_paths=False, collapse=False)
        view.comparison_status.setText(f"雙版本讀取無法啟動：{exc}")
        worker.deleteLater()
        update_comparison_controls(view)


def finish_comparison_load(view: Any, worker: Any) -> None:
    if worker is not view._comparison_worker:
        return
    generation = view._comparison_worker_generation
    result = view._comparison_result
    error = view._comparison_error
    view._comparison_worker = None
    view._comparison_worker_generation = None
    view._comparison_result = None
    view._comparison_error = ""
    try:
        if view._closed or generation != view._comparison_generation:
            return
        if error:
            invalidate_comparison(view, clear_paths=False, collapse=False)
            view.comparison_status.setText(
                "雙版本讀取失敗；比較已清除：" + error.splitlines()[0]
            )
            return
        if (type(result) is not tuple or len(result) != 2
                or any(type(item) is not ThemeResearchSnapshot for item in result)):
            invalidate_comparison(view, clear_paths=False, collapse=False)
            view.comparison_status.setText("雙版本讀取失敗；reader 未回傳兩份有效快照。")
            return
        first, second = result
        if first.identity_sha256 == second.identity_sha256:
            invalidate_comparison(view, clear_paths=False, collapse=False)
            view.comparison_status.setText(
                "雙版本讀取失敗；兩個 manifest 指向同一快照身份，已清除比較。"
            )
            return
        if view._snapshot is None:
            invalidate_comparison(view)
            return
        keys = {
            (item.chain_name, item.theme_name)
            for snapshot in (first, second)
            for item in (*snapshot.mapping, *snapshot.report.rows)
        }
        chains = sorted({chain for chain, _ in keys})
        blockers = [
            QSignalBlocker(view.comparison_chain_filter),
            QSignalBlocker(view.comparison_theme_filter),
        ]
        view.comparison_chain_filter.clear()
        view.comparison_chain_filter.addItem("選擇鏈", None)
        for chain in chains:
            view.comparison_chain_filter.addItem(chain, chain)
        view.comparison_theme_filter.clear()
        view.comparison_theme_filter.addItem("選擇題材", None)
        del blockers
        view._comparison_snapshots = (first, second)
        view.comparison_status.setText(
            "兩份明選 manifest 已分別驗讀。選擇鏈與題材以查看各自原值；"
            "讀取時間不是官方發布時間，亦不授歷史 PIT 或來源用途資格。"
        )
        populate_comparison_theme_filter(view)
    except Exception as exc:
        invalidate_comparison(view, clear_paths=False, collapse=False)
        view.comparison_status.setText(f"雙版本比較呈現失敗；比較已清除：{exc}")
    finally:
        update_comparison_controls(view)
        worker.deleteLater()


def populate_comparison_theme_filter(view: Any) -> None:
    snapshots = view._comparison_snapshots
    chain = view.comparison_chain_filter.currentData()
    blockers = [QSignalBlocker(view.comparison_theme_filter)]
    view.comparison_theme_filter.clear()
    view.comparison_theme_filter.addItem("選擇題材", None)
    if snapshots is not None and type(chain) is str:
        themes = sorted({
            theme for snapshot in snapshots
            for item in (*snapshot.mapping, *snapshot.report.rows)
            if item.chain_name == chain
            for theme in (item.theme_name,)
        })
        for theme in themes:
            view.comparison_theme_filter.addItem(theme, theme)
    del blockers
    render_comparison(view)


def render_comparison(view: Any) -> None:
    snapshots = view._comparison_snapshots
    chain = view.comparison_chain_filter.currentData()
    theme = view.comparison_theme_filter.currentData()
    if snapshots is None or type(chain) is not str or type(theme) is not str:
        clear_comparison_coverage(view)
        for label in view.comparison_version_labels:
            label.setText("讀取完成後請選擇鏈與題材。")
        return
    try:
        presentation = build_theme_return_two_version_presentation(
            snapshots[0], snapshots[1], chain_name=chain, theme_name=theme,
        )
    except Exception as exc:
        view._comparison_presentation = None
        view.comparison_status.setText(f"此題材無法呈現：{exc}")
        clear_comparison_coverage(view)
        for label in view.comparison_version_labels:
            label.setText("未知；此題材無法呈現。")
        return
    view._comparison_presentation = presentation
    for index, observation in enumerate(presentation.observations):
        render_comparison_coverage(view, index, observation)
        value = comparison_display_value(observation.mean_return_pct)
        coverage = (f"{observation.returns_coverage} / {observation.member_count} 位成員"
                    if observation.returns_coverage is not None else "未知")
        members = "、".join(observation.stock_ids) if observation.stock_ids else "未知"
        source_ids = "、".join(observation.source_ids) if observation.source_ids else "未知"
        label = view.comparison_version_labels[index]
        label.setText(
            f"明選版本 {index + 1}\n"
            f"鏈／題材：{observation.chain_name}／{observation.theme_name}\n"
            f"平均日漲跌幅（%）：{value}\n"
            f"報酬覆蓋：{coverage}\n"
            f"成員代碼：{members}\n"
            f"報表列：{'有' if observation.row_present else '無（覆蓋未知）'}\n"
            f"資料日：{observation.data_date}\n"
            f"映射版本／可得日：{observation.mapping_snapshot_date}／{observation.mapping_available_date}\n"
            f"讀取時間（known-at，非官方發布）：{observation.known_at}\n"
            f"題材列來源 ID：{source_ids}\n"
            f"manifest SHA-256：{observation.snapshot_identity}"
        )
        label.setToolTip(
            f"平均日漲跌幅完整原值（%）："
            f"{observation.mean_return_pct if observation.mean_return_pct is not None else '未知'}\n"
            f"題材列來源 ID：{source_ids}\n"
            f"manifest SHA-256：{observation.snapshot_identity}"
        )
    view.comparison_status.setText(
        "原值並列完成。兩版本成員集合可不同；未計算差額、變化率、排名或跨期績效。"
    )
