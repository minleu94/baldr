from types import SimpleNamespace

from ui_qt.views.update.source_update_coordinator import (
    SourceUpdateRequest,
    run_broker_branch_merge_and_sync,
    run_daily_merge_and_sync,
)


class _Service:
    def __init__(self):
        self.config = SimpleNamespace()
        self.calls = []

    def update_daily(self, start, end):
        self.calls.append(("update_daily", start, end))
        return {"success": True, "message": "TWSE", "updated_dates": [start]}

    def sync_source_to_sqlite(self, source, start, end):
        self.calls.append(("sync", source, start, end))
        return {"success": True, "synced_records": 12}

    def calculate_technical_indicators(self, **kwargs):
        self.calls.append(("indicators", kwargs))
        return {"success": True}

    def update_market(self, start, end):
        self.calls.append(("market", start, end))
        return {"success": True}


class _FailedTWSEService(_Service):
    def update_daily(self, start, end):
        self.calls.append(("update_daily", start, end))
        return {
            "success": False,
            "message": "TWSE transport error",
            "failed_dates": [start],
        }


def test_daily_source_update_keeps_twse_tpex_sqlite_indicator_order() -> None:
    service = _Service()
    progress = []
    request = SourceUpdateRequest("daily", "2026-07-01", "2026-07-10")

    result = request.execute(
        service,
        update_tpex_daily_prices=lambda start, end: {
            "success": True,
            "message": "TPEX",
            "updated_dates": [end],
        },
        tpex_warning_messages=lambda result: [],
        progress_callback=lambda message, pct: progress.append((message, pct)),
    )

    assert [call[0] for call in service.calls] == ["update_daily", "sync", "indicators"]
    assert result["success"] is True
    assert result["updated_dates"] == ["2026-07-01", "2026-07-10"]
    assert result["synced_records"] == 12
    assert result["sqlite_sync"] == {
        "success": True,
        "synced_records": 12,
        "source": "daily_price_files",
        "table": "daily_prices",
    }
    assert progress[:3] == [
        ("更新 TWSE 每日股價", 15),
        ("更新 TPEX 每日收盤行情", 30),
        ("同步每日股價到 SQLite", 55),
    ]


def test_simple_source_update_maps_market_without_daily_side_effects() -> None:
    service = _Service()
    result = SourceUpdateRequest("market", "2026-07-01", "2026-07-10").execute(
        service,
        update_tpex_daily_prices=lambda *_: (_ for _ in ()).throw(AssertionError()),
        tpex_warning_messages=lambda _: [],
    )

    assert result == {"success": True}
    assert service.calls == [("market", "2026-07-01", "2026-07-10")]


def test_daily_source_update_maps_technical_progress_and_finishes_at_100() -> None:
    service = _Service()
    progress = []

    def calculate_technical_indicators(**kwargs):
        callback = kwargs.get("progress_callback")
        if callback:
            callback("technical inner", 5)
            callback("technical inner", 100)
        return {"success": True, "message": "technical ok"}

    service.calculate_technical_indicators = calculate_technical_indicators
    result = SourceUpdateRequest("daily", "2026-07-01", "2026-07-10").execute(
        service,
        update_tpex_daily_prices=lambda start, end: {"success": True, "message": "TPEX"},
        tpex_warning_messages=lambda result: [],
        progress_callback=lambda message, percentage: progress.append((message, percentage)),
    )

    assert result["success"] is True
    assert ("technical inner", 86) in progress
    assert ("technical inner", 99) in progress
    assert progress[-1] == ("每日資料更新完成", 100)


def test_daily_source_update_maps_twse_and_tpex_api_progress() -> None:
    service = _Service()
    progress = []

    def update_daily(start, end, progress_callback=None):
        service.calls.append(("update_daily", start, end))
        if progress_callback:
            progress_callback("TWSE API 下載 20260702（1/2）", 50)
        return {"success": True, "message": "TWSE"}

    def update_tpex(start, end, progress_callback=None):
        if progress_callback:
            progress_callback("TPEX API 下載 20260702（1/2）", 50)
        return {"success": True, "message": "TPEX"}

    service.update_daily = update_daily
    request = SourceUpdateRequest("daily", "2026-07-01", "2026-07-10")
    result = request.execute(
        service,
        update_tpex_daily_prices=update_tpex,
        tpex_warning_messages=lambda _result: [],
        progress_callback=lambda message, percentage: progress.append(
            (message, percentage)
        ),
    )

    assert result["success"] is True
    assert ("TWSE API 下載 20260702（1/2）", 23) in progress
    assert ("TPEX API 下載 20260702（1/2）", 40) in progress


def test_daily_source_update_stops_after_explicit_twse_failure() -> None:
    service = _FailedTWSEService()
    progress = []

    result = SourceUpdateRequest("daily", "2026-07-01", "2026-07-10").execute(
        service,
        update_tpex_daily_prices=lambda start, end: (_ for _ in ()).throw(
            AssertionError("TPEX must not run after TWSE failure")
        ),
        tpex_warning_messages=lambda result: [],
        progress_callback=lambda message, percentage: progress.append((message, percentage)),
    )

    assert result["success"] is False
    assert any("TWSE 每日股價缺少日期" in warning for warning in result["warnings"])
    assert [call[0] for call in service.calls] == ["update_daily"]
    assert progress == [
        ("更新 TWSE 每日股價", 15),
        ("TWSE 每日股價更新失敗，已停止後續寫入", 30),
    ]


def test_daily_sync_failure_stops_indicator_write() -> None:
    service = _Service()
    service.sync_source_to_sqlite = lambda *_args: {'success': False, 'message': '寫入失敗'}
    result = SourceUpdateRequest('daily', '2026-07-01', '2026-07-10').execute(
        service,
        update_tpex_daily_prices=lambda *_: {'success': True},
        tpex_warning_messages=lambda _: [],
    )
    assert result['success'] is False
    assert any('寫入失敗' in warning for warning in result['warnings'])
    assert not any(call[0] == 'indicators' for call in service.calls)


def test_industry_pending_capture_syncs_in_csv_mode() -> None:
    service = _Service()
    service.config = SimpleNamespace(use_sqlite=False)
    service._pending_industry_capture_manifests = ['capture.json']
    service.update_industry = lambda *_: {'success': True, 'capture_manifests': ['capture.json']}
    result = SourceUpdateRequest('industry', '2026-07-01', '2026-07-10').execute(
        service,
        update_tpex_daily_prices=lambda *_: {'success': True},
        tpex_warning_messages=lambda _: [],
    )
    assert result['success'] is True
    assert ('sync', 'industry_index', None, None) in service.calls


def test_subtab_sources_sync_sqlite_when_enabled() -> None:
    service = _Service()
    service.config = SimpleNamespace(use_sqlite=True)
    service.update_industry = lambda start, end: (
        service.calls.append(("industry", start, end))
        or {
            "success": False,
            "partial_capture": True,
            "captured_markets": ["TWSE"],
            "message": "industry partial",
        }
    )
    service.update_broker_branch = lambda start_date, end_date: (
        service.calls.append(("broker_branch", start_date, end_date))
        or {"success": True, "message": "broker ok", "updated_dates": [end_date]}
    )

    mkt_result = SourceUpdateRequest("market", "2026-07-01", "2026-07-10").execute(
        service,
        update_tpex_daily_prices=lambda s, e: {"success": True},
        tpex_warning_messages=lambda _r: [],
    )
    assert mkt_result["success"] is True
    assert ("sync", "market_index", None, None) in service.calls

    ind_result = SourceUpdateRequest("industry", "2026-07-01", "2026-07-10").execute(
        service,
        update_tpex_daily_prices=lambda s, e: {"success": True},
        tpex_warning_messages=lambda _r: [],
    )
    assert ind_result["partial_capture"] is True
    assert ("sync", "industry_index", None, None) in service.calls

    brk_result = SourceUpdateRequest("broker_branch", "2026-07-01", "2026-07-10").execute(
        service,
        update_tpex_daily_prices=lambda s, e: {"success": True},
        tpex_warning_messages=lambda _r: [],
    )
    assert brk_result["success"] is True
    assert ("sync", "broker_branch_files", "2026-07-01", "2026-07-10") in service.calls


def test_merge_and_sync_helpers_respect_no_op_and_preserve_progress() -> None:
    service = _Service()
    service.config = SimpleNamespace(use_sqlite=True)
    service.merge_daily_data = lambda *, force_all=False, progress_callback=None, cancel_callback=None: (
        progress_callback("寫入每日整合檔", 42) if progress_callback else None,
        service.calls.append(("merge_daily", force_all)),
        {"success": True, "no_op": not force_all, "total_records": 100},
    )[-1]
    service.merge_broker_branch_data = lambda *, progress_callback=None, cancel_callback=None: (
        service.calls.append(("merge_broker",)),
        {"success": True, "total_records": 25},
    )[-1]

    progress: list[tuple[str, int]] = []
    no_op_result = run_daily_merge_and_sync(
        service,
        force_all=False,
        progress_callback=lambda m, p: progress.append((m, p)),
    )
    assert no_op_result["sqlite_sync"]["table"] == "daily_prices"
    assert ("寫入每日整合檔", 42) in progress
    assert ("sync", "daily_price_files", None, None) in service.calls

    force_result = run_daily_merge_and_sync(service, force_all=True)
    assert force_result["sqlite_sync"]["table"] == "daily_prices"
    assert ("sync", "daily_price_files", None, None) in service.calls

    broker_result = run_broker_branch_merge_and_sync(service)
    assert broker_result["sqlite_sync"]["table"] == "broker_flows"
    assert ("sync", "broker_branch", None, None) in service.calls
