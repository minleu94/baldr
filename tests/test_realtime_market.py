from __future__ import annotations

from decimal import Decimal
import json
import threading
import time

import pytest

from app_module.market_index_reference import (
    INDEX_SPECS, MarketIndexReferenceService, build_index_quote, fetch_yahoo_index_quotes,
)
from app_module.realtime_market import RealtimeMarketService, aggregate_candles, parse_candle, parse_quote


class _Socket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, value: str) -> None:
        self.sent.append(json.loads(value))


def _message(service: RealtimeMarketService, event: str, data: dict, **extra: object) -> None:
    service._on_message(service._epoch, json.dumps({"event": event, "data": data, **extra}))


def test_parse_quote_keeps_trial_and_missing_values_separate() -> None:
    quote = parse_quote({
        "symbol": "2330", "date": "2026-12-08", "lastPrice": 100.25,
        "isTrial": True, "lastTrade": {"price": 100},
        "bids": [{"price": 100.1, "size": 12}], "asks": [],
    })
    assert quote is not None
    assert quote.last_price == Decimal("100.25")
    assert quote.last_trade == Decimal("100")
    assert quote.is_trial
    assert quote.bids[0].price == Decimal("100.1")
    assert quote.volume is None
    assert quote.asks == ()


def test_quote_does_not_display_nonpositive_prices_or_negative_sizes() -> None:
    quote = parse_quote({
        "symbol": "2330", "lastPrice": 0, "change": "-1", "changePercent": "-0.5",
        "lastTrade": {"price": -1}, "total": {"tradeVolume": -1},
        "bids": [{"price": 0, "size": -2}],
    })
    assert quote is not None
    assert quote.last_price is None and quote.last_trade is None and quote.volume is None
    assert quote.bids[0].price is None and quote.bids[0].size is None
    assert quote.change == Decimal("-1") and quote.change_percent == Decimal("-0.5")


def test_candle_requires_timezone_and_valid_ohlc() -> None:
    payload = {"date": "2026-12-08T09:01:00+08:00", "open": "100.10", "high": "101",
               "low": "99", "close": "100.5", "volume": 10}
    candle = parse_candle(payload)
    assert candle is not None
    assert candle.open == Decimal("100.10")
    assert candle.volume == 10
    assert parse_candle({**payload, "date": "2026-12-08T09:01:00"}) is None
    assert parse_candle({**payload, "high": "99"}) is None


def test_subscription_switch_waits_for_ack_and_rejects_late_stock_data() -> None:
    service = RealtimeMarketService()
    socket = _Socket()
    service._socket = socket
    service._wanted = ("2330", "2317")
    service._focus = "2330"
    service._reconcile()
    assert len(socket.sent) == 3
    service._reconcile()
    assert len(socket.sent) == 3

    _message(service, "subscribed", {"id": "a", "channel": "aggregates", "symbol": "2330"})
    _message(service, "subscribed", {"id": "b", "channel": "aggregates", "symbol": "2317"})
    _message(service, "subscribed", {"id": "c", "channel": "candles", "symbol": "2330"})
    service._wanted = ("2317",)
    service._focus = "2317"
    service._reconcile()
    assert [entry["data"]["id"] for entry in socket.sent if entry["event"] == "unsubscribe"] == ["a", "c"]
    _message(service, "data", {"symbol": "2330", "lastPrice": 10}, channel="aggregates", id="a")
    assert "2330" not in service.snapshot().quotes
    _message(service, "data", {"symbol": "2317", "date": "2026-12-08", "lastPrice": 20}, channel="aggregates", id="b")
    assert service.snapshot().quotes["2317"].last_price == Decimal("20")
    _message(service, "data", {"symbol": "2317", "lastPrice": 99}, channel="aggregates", id="old")
    assert service.snapshot().quotes["2317"].last_price == Decimal("20")


def test_snapshot_cannot_overwrite_newer_stream_or_previous_day() -> None:
    service = RealtimeMarketService()
    service._wanted = ("2330",)
    stream = parse_quote({"symbol": "2330", "date": "2026-12-08", "lastPrice": "100", "lastUpdated": 200})
    old = parse_quote({"symbol": "2330", "date": "2026-12-08", "lastPrice": "90", "lastUpdated": 100}, source="snapshot")
    yesterday = parse_quote({"symbol": "2330", "date": "2026-12-07", "lastPrice": "80", "lastUpdated": 300}, source="snapshot")
    service._accept_quote(stream, from_stream=True)
    service._accept_quote(old, from_stream=False)
    service._accept_quote(yesterday, from_stream=False)
    assert service.snapshot().quotes["2330"].last_price == Decimal("100")


def test_candle_cache_starts_new_day_and_rejects_old_day() -> None:
    service = RealtimeMarketService()
    base = {"open": 100, "high": 100, "low": 100, "close": 100, "volume": 1}
    first = parse_candle({**base, "date": "2026-12-07T13:30:00+08:00"})
    second = parse_candle({**base, "date": "2026-12-08T09:00:00+08:00"})
    assert first is not None and second is not None
    service._accept_candle(first)
    service._accept_candle(second)
    service._accept_candle(first)
    assert service.snapshot().candles == (second,)


def test_connection_reconnects_with_current_subscriptions_and_stops(monkeypatch) -> None:
    sockets = []

    class FakeSocket:
        def __init__(self, _url, *, on_open, on_message, on_close, on_error):
            self.on_open, self.on_message, self.on_close = on_open, on_message, on_close
            self.closed = threading.Event()
            self.active = {}
            sockets.append(self)

        def run_forever(self, **_kwargs):
            self.on_open(self)
            self.on_message(self, json.dumps({"event": "authenticated"}))
            self.closed.wait(10)
            self.on_close(self, 1000, "closed")

        def send(self, raw):
            message = json.loads(raw)
            if message["event"] == "subscribe":
                data = message["data"]
                identifier = f"{data['channel']}-{data['symbol']}"
                self.active[identifier] = data
                self.on_message(self, json.dumps({"event": "subscribed", "data": {**data, "id": identifier}}))
                if data["channel"] == "aggregates":
                    self.on_message(self, json.dumps({"event": "data", "channel": "aggregates", "id": identifier,
                                                       "data": {"symbol": data["symbol"], "lastPrice": 123}}))
            elif message["event"] == "unsubscribe":
                identifier = message["data"]["id"]
                self.active.pop(identifier, None)
                self.on_message(self, json.dumps({"event": "unsubscribed", "data": {"id": identifier}}))

        def close(self):
            self.closed.set()

    class FakeResponse:
        status_code = 200

        def __init__(self, url):
            self.url = url

        def raise_for_status(self):
            pass

        def json(self, **_kwargs):
            symbol = self.url.rsplit("/", 1)[-1]
            if "/quote/" in self.url:
                return {"symbol": symbol, "lastPrice": 122}
            if "/candles/" in self.url:
                return {"symbol": symbol, "data": []}
            return {"market": symbol, "data": []}

    monkeypatch.setattr("websocket.WebSocketApp", FakeSocket)
    monkeypatch.setattr("requests.get", lambda url, **_kwargs: FakeResponse(url))
    factory = lambda: ({"base_url": "wss://test", "sdk_token": "test"},
                       {"base_url": "https://test", "sdk_token": "test"})
    service = RealtimeMarketService(session_factory=factory)

    def wait_until(condition, timeout=5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if condition():
                return True
            time.sleep(.01)
        return False

    try:
        service.set_symbols(["2330", "2317"], "2330")
        assert wait_until(lambda: len(service._active) == 3 and len(service.snapshot().quotes) == 2)
        service.set_symbols(["2317"], "2317")
        assert wait_until(lambda: set(service._active) == {("aggregates", "2317"), ("candles", "2317")})
        service.set_symbols([], "")
        assert wait_until(lambda: not service._active)
        service.set_symbols(["2317"], "2317")
        assert wait_until(lambda: set(service._active) == {("aggregates", "2317"), ("candles", "2317")})
        assert len(sockets) == 1
        service.retry()
        assert wait_until(lambda: len(sockets) >= 2 and service.snapshot().status == "connected")
        assert wait_until(lambda: set(service._active) == {("aggregates", "2317"), ("candles", "2317")})
        sockets[-1].close()
        assert wait_until(lambda: len(sockets) >= 3 and service.snapshot().status == "connected")
        assert wait_until(lambda: set(service._active) == {("aggregates", "2317"), ("candles", "2317")})
        assert service.snapshot().quotes["2317"].last_price == Decimal("123")
    finally:
        service.close()
        if service._thread is not None:
            service._thread.join(5)
        assert service._thread is None or not service._thread.is_alive()


def test_market_index_reference_service_lifecycle_and_decimal_precision() -> None:
    quote = build_index_quote(
        "^TWII", "台股加權", "TW", last_price="38976.80", previous_close="39032.40",
    )
    assert quote.status == "ok"
    assert quote.change == Decimal("-55.60")
    assert quote.change_percent is not None and quote.change_percent < 0
    missing = build_index_quote("^SOX", "費城半導體", "US", last_price=None, previous_close="9000")
    assert missing.status == "unavailable" and missing.last_price is None

    calls = 0

    def fake_fetcher(specs):
        nonlocal calls
        calls += 1
        return tuple(
            build_index_quote(sym, name, market, last_price="105", previous_close="100")
            for sym, name, market in specs
        )

    service = MarketIndexReferenceService(fetcher=fake_fetcher, poll_interval_seconds=60.0)
    try:
        service.start()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and service.snapshot().status != "ready":
            time.sleep(0.01)
        snap = service.snapshot()
        assert snap.status == "ready"
        assert len(snap.quotes) == len(INDEX_SPECS)
        assert snap.quotes[0].symbol == "^TWII"
        assert snap.quotes[0].change == Decimal("5")
        assert calls >= 1
        service.pause()
        assert service.snapshot().status == "idle"
        before_refresh = calls
        service.refresh()
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and calls == before_refresh:
            time.sleep(0.01)
        assert calls > before_refresh
    finally:
        service.close()
        if service._thread is not None:
            service._thread.join(3)
        assert service._thread is None or not service._thread.is_alive()


def test_market_index_discards_inflight_result_after_pause() -> None:
    started = threading.Event()
    release = threading.Event()
    calls = []

    def fetcher(specs):
        calls.append(1)
        started.set()
        assert release.wait(3)
        return tuple(build_index_quote(s, n, m, last_price="105", previous_close="100") for s, n, m in specs)

    service = MarketIndexReferenceService(fetcher=fetcher, poll_interval_seconds=60)
    try:
        service.start()
        assert started.wait(3)
        service.pause()
        release.set()
        deadline = time.monotonic() + 3
        while service._last_fetch_monotonic == 0 and time.monotonic() < deadline:
            time.sleep(.01)
        time.sleep(.1)
        assert service.snapshot().status == "idle"
        assert service.snapshot().updated_at is None
        assert len(calls) == 1
    finally:
        release.set()
        service.close()
        if service._thread:
            service._thread.join(3)
        assert service._thread is None or not service._thread.is_alive()


def test_yahoo_reference_uses_regular_previous_close_and_cooperates_with_pause(monkeypatch) -> None:
    calls = []

    class Ticker:
        def __init__(self, symbol):
            calls.append(symbol)
            self.fast_info = {"lastPrice": 105, "previousClose": 90, "regularMarketPreviousClose": 100}

    monkeypatch.setattr("yfinance.Ticker", Ticker)
    quotes = fetch_yahoo_index_quotes(INDEX_SPECS, cancelled=lambda: len(calls) >= 2)
    assert [q.symbol for q in quotes] == [INDEX_SPECS[0][0]]
    assert quotes[0].change == Decimal("5")


def test_yahoo_pause_during_previous_close_does_not_start_timezone_read(monkeypatch) -> None:
    cancelled = threading.Event()
    keys = []

    class Info:
        def get(self, key, default=None):
            keys.append(key)
            if key == "lastPrice":
                return 105
            if key == "regularMarketPreviousClose":
                cancelled.set()
                return 100
            return default

    class Ticker:
        def __init__(self, _symbol):
            self.fast_info = Info()

    monkeypatch.setattr("yfinance.Ticker", Ticker)
    assert fetch_yahoo_index_quotes(INDEX_SPECS[:1], cancelled=cancelled.is_set) == ()
    assert keys == ["lastPrice", "regularMarketPreviousClose"]


def test_fifty_one_stocks_fit_one_socket_and_provider_error_stops_retry() -> None:
    service = RealtimeMarketService()
    socket = _Socket()
    service._socket = socket
    service._wanted = tuple(f"{2000 + i}" for i in range(51))
    service._focus = service._wanted[-1]
    service._reconcile()
    assert len(socket.sent) == 52
    _message(service, "error", {"code": 1001, "message": "Subscription limit exceeded"})
    assert service.snapshot().status == "error"
    assert "額度" in service.snapshot().message
    service._reconcile()
    assert len(socket.sent) == 52
    service._retry_after = time.monotonic() + 60
    service.retry()
    assert service._terminal_error_message == ""
    assert service._retry_after > time.monotonic() + 55


def test_old_focus_rate_limit_pauses_requests_for_new_focus() -> None:
    service = RealtimeMarketService()
    old_key = (1, "2330", 1)
    service._epoch, service._focus, service._focus_revision = 1, "2317", 2
    service._bootstrap_key = old_key
    service._rest_config = {"base_url": "https://test", "sdk_token": "test"}
    service._pause_bootstrap_after_limit(old_key)
    assert service._retry_after > time.monotonic() + 55
    assert service._bootstrap_key is None
    assert "一分鐘" in service.snapshot().bootstrap_message
    service._start_bootstrap()
    assert service._bootstrap_thread is None
    service.retry()
    service._start_bootstrap()
    assert service._bootstrap_thread is None


def test_rejected_socket_does_not_reconnect_until_manual_retry(monkeypatch) -> None:
    sockets = []

    class Socket:
        def __init__(self, _url, *, on_open, on_message, on_close, on_error):
            self.on_open, self.on_message, self.on_close = on_open, on_message, on_close
            self.closed = threading.Event()
            sockets.append(self)

        def run_forever(self, **_kwargs):
            self.on_open(self)
            self.on_message(self, json.dumps({"event": "authenticated"}))
            self.closed.wait(6)
            self.on_close(self, 1000, "closed")

        def send(self, raw):
            message = json.loads(raw)
            if message["event"] == "subscribe":
                if self is sockets[0]:
                    self.on_message(self, json.dumps({"event": "error", "code": 1001,
                                                      "data": {"message": "Subscription limit exceeded"}}))
                else:
                    data = message["data"]
                    self.on_message(self, json.dumps({"event": "subscribed", "data": {**data, "id": data["channel"]}}))

        def close(self):
            self.closed.set()

    monkeypatch.setattr("websocket.WebSocketApp", Socket)
    service = RealtimeMarketService(session_factory=lambda: (
        {"base_url": "wss://test", "sdk_token": "test"},
        {"base_url": "https://test", "sdk_token": "test"},
    ))
    monkeypatch.setattr(service, "_start_bootstrap", lambda: None)
    try:
        service.set_symbols(["2330"], "2330")
        deadline = time.monotonic() + 4
        while service.snapshot().status != "error" and time.monotonic() < deadline:
            time.sleep(.01)
        assert service.snapshot().status == "error"
        time.sleep(1.2)
        assert len(sockets) == 1
        service.retry()
        deadline = time.monotonic() + 4
        while len(sockets) < 2 and time.monotonic() < deadline:
            time.sleep(.01)
        assert len(sockets) == 2
    finally:
        service.close()
        if service._thread:
            service._thread.join(5)
        assert service._thread is None or not service._thread.is_alive()


@pytest.mark.parametrize("interval", (0, -1, True, 1.5))
def test_aggregation_rejects_invalid_intervals(interval) -> None:
    with pytest.raises(ValueError, match="正整數"):
        aggregate_candles((), interval)


def test_aggregation_sorts_bars_and_does_not_invent_missing_volume() -> None:
    first = parse_candle({"date": "2026-12-08T09:00:00+08:00", "open": "10", "high": "12", "low": "9", "close": "11", "volume": 10})
    second = parse_candle({"date": "2026-12-08T09:02:00+08:00", "open": "11", "high": "13", "low": "10", "close": "12"})
    assert first is not None and second is not None
    result = aggregate_candles((second, first), 5)
    assert len(result) == 1
    assert (result[0].open, result[0].close, result[0].volume) == (Decimal("10"), Decimal("12"), None)


def test_aggregate_candles_combines_minute_bars_with_decimal_precision() -> None:
    c1 = parse_candle({"date": "2026-12-08T09:00:00+08:00", "open": "100.0", "high": "102.0", "low": "99.5", "close": "101.0", "volume": 10})
    c2 = parse_candle({"date": "2026-12-08T09:02:00+08:00", "open": "101.0", "high": "103.5", "low": "100.5", "close": "103.0", "volume": 15})
    c3 = parse_candle({"date": "2026-12-08T09:05:00+08:00", "open": "103.0", "high": "104.0", "low": "102.0", "close": "102.5", "volume": 8})
    assert c1 is not None and c2 is not None and c3 is not None
    bars_5m = aggregate_candles((c1, c2, c3), 5)
    assert len(bars_5m) == 2
    assert bars_5m[0].time == c1.time
    assert bars_5m[0].open == Decimal("100.0")
    assert bars_5m[0].high == Decimal("103.5")
    assert bars_5m[0].low == Decimal("99.5")
    assert bars_5m[0].close == Decimal("103.0")
    assert bars_5m[0].volume == 25
    assert bars_5m[1].time == c3.time and bars_5m[1].volume == 8


def test_backoff_is_not_skipped_by_set_symbols_wake() -> None:
    timestamps: list[float] = []

    def failing_factory():
        timestamps.append(time.monotonic())
        if len(timestamps) == 1:
            # 模擬連線期間外部呼叫 set_symbols()，提前設定 _wake。
            service.set_symbols(["IX0001", "0050"], "IX0001")
        raise RuntimeError("模擬連線失敗")

    service = RealtimeMarketService(session_factory=failing_factory)
    try:
        service.set_symbols(["IX0001"], "IX0001")
        deadline = time.monotonic() + 4.0
        while len(timestamps) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
        assert len(timestamps) >= 2
        assert timestamps[1] - timestamps[0] >= 1.7
    finally:
        service.close()
        if service._thread is not None:
            service._thread.join(5)
        assert service._thread is None or not service._thread.is_alive()


def test_backoff_exits_promptly_on_retry_and_close() -> None:
    attempts: list[float] = []

    def failing_factory():
        attempts.append(time.monotonic())
        raise TimeoutError("富邦行情連線逾時，將稍後重試")

    service = RealtimeMarketService(session_factory=failing_factory)
    try:
        service.set_symbols(["IX0001"], "IX0001")
        deadline = time.monotonic() + 2.0
        while len(attempts) < 1 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(attempts) == 1
        retry_at = time.monotonic()
        service.retry()
        deadline = time.monotonic() + 1.5
        while len(attempts) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(attempts) == 2
        assert attempts[1] - retry_at < 0.8
        assert "逾時" in service.snapshot().message or service.snapshot().status == "connecting"
    finally:
        service.close()
        if service._thread is not None:
            service._thread.join(3)
        assert service._thread is None or not service._thread.is_alive()


def test_parse_handshake_output_ignores_banner_and_validates_payload() -> None:
    from app_module.realtime_market import _HANDSHAKE_MARKER, _parse_handshake_output

    raw = (
        "sdk startup banner\n"
        + _HANDSHAKE_MARKER
        + json.dumps({
            "ok": True,
            "socket_config": {"base_url": "wss://example/ws", "sdk_token": "tok-a"},
            "rest_config": {"base_url": "https://example/rest", "sdk_token": "tok-b"},
        })
        + "\n"
    )
    socket_cfg, rest_cfg = _parse_handshake_output(raw)
    assert socket_cfg == {"base_url": "wss://example/ws", "sdk_token": "tok-a"}
    assert rest_cfg == {"base_url": "https://example/rest", "sdk_token": "tok-b"}
    with pytest.raises(RuntimeError, match="登入失敗"):
        _parse_handshake_output(_HANDSHAKE_MARKER + json.dumps({"ok": False, "error": "富邦行情登入失敗"}))
    with pytest.raises(RuntimeError, match="未回傳有效設定"):
        _parse_handshake_output("no marker here")

def test_isolated_handshake_drains_large_child_output(monkeypatch) -> None:
    import subprocess
    import sys

    from app_module import realtime_market as market

    payload = {
        "ok": True,
        "socket_config": {"base_url": "wss://example/ws", "sdk_token": "fake"},
        "rest_config": {"base_url": "https://example/rest", "sdk_token": "fake"},
    }
    original_popen = subprocess.Popen
    child_script = (
        "print('x' * 200000, flush=True); "
        f"print({(market._HANDSHAKE_MARKER + json.dumps(payload))!r}, flush=True)"
    )
    monkeypatch.setattr(market, "load_fubon_readonly_runtime", lambda *_: object())
    monkeypatch.setattr(
        market.subprocess, "Popen",
        lambda _args, **kwargs: original_popen([sys.executable, "-c", child_script], **kwargs),
    )
    socket_config, rest_config = market._new_fubon_session_isolated(timeout=5)
    assert socket_config == payload["socket_config"]
    assert rest_config == payload["rest_config"]


def test_isolated_handshake_cancellation_reaps_child(monkeypatch) -> None:
    import subprocess
    import sys

    from app_module import realtime_market as market

    original_popen = subprocess.Popen
    children = []

    def spawn(_args, **kwargs):
        child = original_popen([sys.executable, "-c", "import time; time.sleep(30)"], **kwargs)
        children.append(child)
        return child

    monkeypatch.setattr(market, "load_fubon_readonly_runtime", lambda *_: object())
    monkeypatch.setattr(market.subprocess, "Popen", spawn)
    deadline = time.monotonic() + 0.4
    with pytest.raises(market._HandshakeCancelled):
        market._new_fubon_session_isolated(timeout=5, cancel_check=lambda: time.monotonic() >= deadline)
    assert len(children) == 1 and children[0].poll() is not None

def test_index_subscription_uses_indices_channel_and_server_timestamp() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    service = RealtimeMarketService()
    socket = _Socket()
    service._socket = socket
    service._wanted = ("IX0001", "0050")
    service._focus = "IX0001"
    service._reconcile()
    assert {tuple(entry["data"][k] for k in ("channel", "symbol"))
            for entry in socket.sent} == {
        ("indices", "IX0001"), ("aggregates", "0050"), ("candles", "IX0001"),
    }
    _message(service, "subscribed", {"id": "ix", "channel": "indices", "symbol": "IX0001"})
    stamp = int(datetime(2026, 12, 29, 9, 15, tzinfo=ZoneInfo("Asia/Taipei")).timestamp()) * 1_000_000
    index_data = {"symbol": "IX0001", "type": "INDEX", "index": "38700.125", "time": stamp}
    _message(service, "data", index_data, channel="indices", id="ix")
    quote = service.snapshot().quotes["IX0001"]
    assert quote.last_price == Decimal("38700.125")
    assert quote.market_date == "2026-12-29"
    assert quote.source_timestamp == stamp
    assert quote.change_percent is None and quote.volume is None
    _message(service, "data", {**index_data, "index": 1, "time": stamp - 1_000_000},
             channel="indices", id="ix")
    _message(service, "data", {**index_data, "index": 2}, channel="indices", id="old")
    assert service.snapshot().quotes["IX0001"] == quote
    service._wanted = ("0050",)
    service._focus = "0050"
    service._reconcile()
    assert any(entry["event"] == "unsubscribe" and entry["data"]["id"] == "ix"
               for entry in socket.sent)

def test_overview_bootstrap_fills_only_missing_quote_without_overwriting_stream(monkeypatch) -> None:
    from types import SimpleNamespace
    import requests

    service = RealtimeMarketService()
    service._wanted = ("IX0001", "0050", "0055")
    service._focus = "IX0001"
    service._quotes["IX0001"] = parse_quote({
        "symbol": "IX0001", "date": "2026-12-29", "lastPrice": 38000,
    })
    service._quotes["0050"] = parse_quote({
        "symbol": "0050", "date": "2026-12-29", "lastPrice": 90,
    })
    requested = []
    def fetch(url, **kwargs):
        symbol = url.rsplit("/", 1)[-1]
        requested.append(symbol)
        return SimpleNamespace(status_code=200, raise_for_status=lambda: None,
                               json=lambda **_: {"symbol": symbol, "date": "2026-12-29", "lastPrice": "37.9"})
    monkeypatch.setattr(requests, "get", fetch)
    service._load_watchlist_snapshots(
        (service._epoch, service._focus, service._focus_revision), "https://example.test", {},
    )
    assert requested == ["0055"]
    assert service.snapshot().quotes["0055"].last_price == Decimal("37.9")
    assert service.snapshot().quotes["0055"].source == "snapshot"
    assert service.snapshot().quotes["0050"].last_price == Decimal("90")
