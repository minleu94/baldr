"""多組自選不得混用預設清單或套用晚到的另一組資料。"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox

from app_module.watchlist_service import WatchlistService
from ui_qt.views.watchlist_view import WatchlistView


def _service(tmp_path: Path) -> WatchlistService:
    config = SimpleNamespace(
        output_root=tmp_path,
        resolve_output_path=lambda name: tmp_path / name,
    )
    service = WatchlistService(config)
    service.query_stock_names = lambda codes: {code: f"測試 {code}" for code in codes}
    return service


def _close(app: QApplication, view: WatchlistView) -> None:
    view.begin_shutdown()
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        app.processEvents()
        if view.begin_shutdown():
            break
        time.sleep(.01)
    assert view.begin_shutdown()
    view.close()
    app.processEvents()


def test_nondefault_snapshot_batch_and_clear_never_touch_default(monkeypatch, tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    service = _service(tmp_path)
    service.add_stocks([{"stock_code": "2330", "stock_name": "預設股"}])
    group = service.create_watchlist("另一組")
    service.add_stocks([{"stock_code": "2454", "stock_name": "另一組股票"}], watchlist_id=group)
    monkeypatch.setattr(QMessageBox, "question", lambda *_args, **_kwargs: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *_args, **_kwargs: QMessageBox.Ok)
    view = WatchlistView(service)
    try:
        view.refresh_from_external(group)
        assert view._review_snapshot is not None
        assert list(view.stocks_model.getDataFrame()["證券代號"]) == ["2454"]
        assert view.get_stock_codes() == ["2454"]
        sent = []
        view.sendToBacktestRequested.connect(sent.append)
        view._send_to_research_lab()
        assert sent[0]["stock_list"] == ["2454"]
        assert view.technical_bookmark_controls.watchlist_id == group
        assert view.price_bookmark_controls.watchlist_id == group
        view._clear_watchlist()
        assert service.get_stock_codes(watchlist_id=group) == []
        assert service.get_stock_codes() == ["2330"]
    finally:
        _close(app, view)


def test_clear_refuses_if_group_changes_during_confirmation(monkeypatch, tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    service = _service(tmp_path)
    service.add_stocks([{"stock_code": "2330", "stock_name": "預設股"}])
    group = service.create_watchlist("另一組")
    service.add_stocks([{"stock_code": "2454", "stock_name": "另一組股票"}], watchlist_id=group)
    view = WatchlistView(service)
    try:
        view.refresh_from_external(group)

        def switch_during_confirmation(*_args, **_kwargs):
            view.refresh_from_external("default")
            return QMessageBox.Yes

        monkeypatch.setattr(QMessageBox, "question", switch_during_confirmation)
        view._clear_watchlist()
        assert service.get_stock_codes() == ["2330"]
        assert service.get_stock_codes(watchlist_id=group) == ["2454"]
    finally:
        _close(app, view)


def test_group_creation_collision_never_overwrites_existing_group(monkeypatch, tmp_path: Path) -> None:
    service = _service(tmp_path)

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 8, 9, 0, tzinfo=tz)

    monkeypatch.setattr("app_module.watchlist_service.datetime", FixedDatetime)
    monkeypatch.setattr("app_module.watchlist_service.uuid4", lambda: SimpleNamespace(hex="a" * 32))
    group = service.create_watchlist("第一組")
    service.add_stocks([{"stock_code": "2330", "stock_name": "原股票"}], watchlist_id=group)
    with pytest.raises(FileExistsError):
        service.create_watchlist("不應覆寫")
    assert service.get_stock_codes(watchlist_id=group) == ["2330"]
    assert next(row for row in service.list_watchlists() if row["watchlist_id"] == group)["name"] == "第一組"


def test_personal_cow_lists_new_groups_and_keeps_original_source(tmp_path: Path) -> None:
    from app_module.personal_watchlist_service import build_watchlist_service
    from tests.test_baldr_b04_watchlist_review_state import _active

    config, service, _payload = _active(tmp_path)
    source = Path(config.personal_watchlist_source)
    before = source.read_bytes()
    default_codes = service.get_stock_codes()
    group = service.create_watchlist("獨立組")
    service.add_stocks([{"stock_code": "2454", "stock_name": "另一組股票"}], watchlist_id=group)
    reopened = build_watchlist_service(config)
    assert {row["watchlist_id"] for row in reopened.list_watchlists()} == {"default", group}
    assert reopened.get_stock_codes(watchlist_id=group) == ["2454"]
    assert reopened.get_stock_codes() == default_codes
    assert source.read_bytes() == before


def test_personal_review_save_is_isolated_to_the_selected_group(tmp_path: Path) -> None:
    from tests.test_baldr_b04_watchlist_review_state import _active

    app = QApplication.instance() or QApplication([])
    config, service, _payload = _active(tmp_path)
    source = Path(config.personal_watchlist_source)
    source_before = source.read_bytes()
    default_row = next(row for row in service.get_stocks() if row["stock_code"] == "2330")
    default_review = service.get_review_state("2330", default_row["review_source_identity"])
    group = service.create_watchlist("私人研究")
    service.add_stocks(
        [{"stock_code": "2330", "stock_name": "另一組同股", "source_id": "different-source"}],
        source="recommendation", watchlist_id=group,
    )
    view = WatchlistView(service)
    try:
        view.refresh_from_external(group)
        view.stocks_table.selectRow(0)
        app.processEvents()
        review = view._observation_review
        assert review is not None and review.writable
        view._save_observation_review("另一組的理由", "confirmed", review)
        group_row = service.get_stocks(watchlist_id=group)[0]
        saved = service.get_review_state("2330", group_row["review_source_identity"], watchlist_id=group)
        assert saved.reason == "另一組的理由" and saved.state == "confirmed"
        assert service.get_review_state("2330", default_row["review_source_identity"]) == default_review
        assert source.read_bytes() == source_before
    finally:
        _close(app, view)


def test_missing_group_fails_closed_instead_of_using_default(monkeypatch, tmp_path: Path) -> None:
    app = QApplication.instance() or QApplication([])
    service = _service(tmp_path)
    service.add_stocks([{"stock_code": "2330", "stock_name": "預設股"}])
    group = service.create_watchlist("即將移除")
    view = WatchlistView(service)
    try:
        view.refresh_from_external(group)
        assert service.delete_watchlist(group)
        view.refresh_from_external(group)
        assert not view._group_is_available()
        with pytest.raises(RuntimeError):
            view.get_stock_codes()
        view._clear_watchlist()
        assert service.get_stock_codes() == ["2330"]
    finally:
        _close(app, view)
