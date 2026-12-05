import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QTimer, Qt
from PySide6.QtWidgets import QApplication, QPushButton, QTableWidget

from app_module.storage_overview import StorageArtifact, StorageLocation, StorageOverview
from ui_qt.views.storage_overview_view import StorageOverviewView
from ui_qt.workers.task_worker import running_task_workers


def app() -> QApplication:
    instance = QApplication.instance()
    return instance if instance is not None else QApplication(sys.argv)


def test_missing_inventory_status_names_path_and_does_not_claim_completion(tmp_path: Path) -> None:
    app()
    missing = tmp_path / "_internal" / "dist"
    view = StorageOverviewView({}, None, package_root=missing)
    view._apply(StorageOverview((), (), False, str(missing),
                               f"套件根不可用；未執行盤點：{missing}（路徑不存在）"))
    assert str(missing) in view.status_label.text()
    assert "盤點未完成" in view.status_label.text()
    assert "有界盤點完成" not in view.status_label.text()
    assert view._inventory_target() == str(missing)
    view.close()


def test_incomplete_package_size_is_marked_partial_and_tables_read_only(tmp_path: Path) -> None:
    app()
    package = tmp_path / "_internal"
    view = StorageOverviewView({}, None, package_root=package)
    overview = StorageOverview((), (StorageArtifact("_internal", 0, False,
        "含連結／重解析點；未跟隨，大小不完整，保留"),), False,
        str(package), "套件根有界盤點完成；含不可讀或未跟隨連結項，大小不完整", True)
    view._apply(overview)
    assert str(package) in view.status_label.text()
    assert "大小不完整" in view.status_label.text()
    assert view.artifacts_table.item(0, 1).text() == "0.00"
    assert view.artifacts_table.item(0, 2).text() == "否／部分"
    assert view.locations_table.editTriggers() == QTableWidget.NoEditTriggers
    assert view.artifacts_table.editTriggers() == QTableWidget.NoEditTriggers
    assert not any(any(word in button.text() for word in ("刪除", "清除", "移除"))
                   for button in view.findChildren(QPushButton))
    view.close()


def test_success_status_distinguishes_inventory_from_capacity_roots(tmp_path: Path) -> None:
    app()
    package = tmp_path / "_internal"
    package.mkdir()
    view = StorageOverviewView({}, None, package_root=package)
    view._apply(StorageOverview((), (StorageArtifact("_internal", 0, True,
        "已量測；引用與保留狀態尚未核對"),), False,
        str(package), "套件根有界盤點完成", True))
    assert str(package) in view.status_label.text()
    assert "清理須另行核對引用" in view.status_label.text()
    view.close()


def test_storage_tables_are_grouped_and_long_cells_scroll_only_when_needed() -> None:
    app()
    view = StorageOverviewView({}, None)
    view.resize(640, 760)
    overview = StorageOverview(
        (
            StorageLocation(
                "資料位置",
                r"F:\長路徑\資料根",
                1024 * 1024 * 1024,
                400 * 1024 * 1024,
                "可讀；容量屬整個磁碟",
            ),
        ),
        (
            StorageArtifact(
                "保存版本",
                12 * 1024 * 1024,
                True,
                "已量測；引用與保留狀態尚未核對",
            ),
            StorageArtifact("不完整版本", 3 * 1024 * 1024, False, "大小不完整，保留"),
        ),
        False,
        r"F:\研究版本",
        "Trial 根有界盤點完成；含不可讀項目，大小不完整",
        True,
    )
    view._apply(overview)
    view.show()
    app().processEvents()

    assert view.locations_group.title() == "磁碟容量｜逐列查看可用空間，不跨位置相加"
    assert view.artifacts_group.title() == "明示根內盤點項目｜大小完整度與保留狀態"
    assert "磁碟位置 1 個" in view.locations_summary_label.text()
    assert "盤點項目 2 個；大小完整 1 個、部分或不完整 1 個" in (
        view.artifacts_summary_label.text()
    )
    assert view.locations_table.horizontalScrollBarPolicy() == (
        Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    assert view.artifacts_table.horizontalScrollBarPolicy() == (
        Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    assert view.locations_table.item(0, 1).toolTip() == r"F:\長路徑\資料根"
    assert view.artifacts_table.item(1, 3).toolTip() == "大小不完整，保留"
    assert view.locations_table.width() < sum(
        view.locations_table.columnWidth(index) for index in range(5)
    )
    assert view.locations_table.horizontalScrollBar().maximum() > 0
    view.close()


def test_real_worker_refresh_can_repeat_after_native_cleanup(tmp_path: Path) -> None:
    application = app()
    package = tmp_path / "_internal"
    package.mkdir()
    asset = package / "module.bin"
    asset.write_bytes(b"a" * (1024 * 1024))
    view = StorageOverviewView({}, None, package_root=package)

    def wait_until(predicate, timeout_ms: int = 2500) -> bool:
        if predicate():
            return True
        loop = QEventLoop()
        poll = QTimer()
        deadline = QTimer()
        poll.setInterval(5)
        poll.timeout.connect(lambda: loop.quit() if predicate() else None)
        deadline.setSingleShot(True)
        deadline.timeout.connect(loop.quit)
        poll.start()
        deadline.start(timeout_ms)
        loop.exec()
        poll.stop()
        deadline.stop()
        return predicate()

    try:
        view.refresh_button.click()
        assert wait_until(lambda: view._worker is None and view.refresh_button.isEnabled()
                          and not running_task_workers() and view._loaded), (
            view.status_label.text()
        )
        assert view.artifacts_table.rowCount() == 1, (
            view.status_label.text(),
            view.artifacts_summary_label.text(),
        )
        assert view.artifacts_table.item(0, 1).text() == "0.00"
        assert view.artifacts_table.item(0, 1).toolTip() == "1 MiB"
        asset.write_bytes(b"b" * (2 * 1024 * 1024))
        view.refresh_button.click()
        assert wait_until(lambda: view._worker is None and view.refresh_button.isEnabled()
                          and not running_task_workers()
                          and view.artifacts_table.rowCount() == 1
                          and view.artifacts_table.item(0, 1).toolTip() == "2 MiB"), (
            view.status_label.text()
        )
        assert view.artifacts_table.rowCount() == 1
        assert view.artifacts_table.item(0, 1).toolTip() == "2 MiB"
        assert "有界盤點完成" in view.status_label.text()
    finally:
        view.request_close()
        view.close()
        assert wait_until(lambda: not running_task_workers())
        application.processEvents()
    assert running_task_workers() == ()


def test_storage_view_stays_within_800x680_and_deduplicates_same_disk() -> None:
    from PySide6.QtWidgets import QProgressBar

    application = app()
    view = StorageOverviewView({}, None)
    view.resize(800, 680)
    overview = StorageOverview(
        (
            StorageLocation(
                "資料根",
                r"F:\Min\Python\Project\FA_Data",
                1000 * 1024 * 1024,
                300 * 1024 * 1024,
                "可讀",
                volume_id=10,
                volume_root="F:\\",
            ),
            StorageLocation(
                "輸出根",
                r"C:\Projects\repo\output",
                1000 * 1024 * 1024,
                315 * 1024 * 1024,
                "可讀",
                volume_id=10,
                volume_root="F:\\",
            ),
            StorageLocation(
                "系統根",
                r"C:\Users\archi\AppData",
                500 * 1024 * 1024,
                120 * 1024 * 1024,
                "可讀",
                volume_id=20,
                volume_root="C:\\",
            ),
        ),
        tuple(
            StorageArtifact(f"release_{i}", (i + 1) * 1024 * 1024, i % 2 == 0, "保留")
            for i in range(12)
        ),
        True,
        r"F:\Min\Python\Project\BaldrStorage",
        "盤點完成（已達上限）",
        True,
    )
    view._apply(overview)
    view.show()
    application.processEvents()

    assert view.minimumSizeHint().height() <= 680
    assert view.height() == 680
    # F: 兩個位置只顯示一條容量條，加上 C: 共 2 條
    bars = view.disk_bars_container.findChildren(QProgressBar)
    assert len(bars) == 2
    assert "315" in bars[0].format()
    assert "涵蓋 2 顆磁碟" in view.locations_summary_label.text()

    # 同層切換至「明示根盤點」與「引用與處置」
    assert view.section_tabs.count() == 3
    view.section_tabs.setCurrentIndex(1)
    application.processEvents()
    assert view.artifacts_table.isVisible()
    view.artifacts_filter_input.setText("release_11")
    assert not view.artifacts_table.isRowHidden(11)
    assert view.artifacts_table.isRowHidden(0)

    view.section_tabs.setCurrentIndex(2)
    application.processEvents()
    assert "已達上限" in view.references_detail_label.text()
    assert view.height() == 680
    view.close()
