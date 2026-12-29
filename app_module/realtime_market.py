"""富邦台股即時行情的有界、唯讀記憶體服務。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Mapping
from zoneinfo import ZoneInfo

from data_module.fubon_readonly_runtime import load_fubon_readonly_runtime


_TAIPEI = ZoneInfo("Asia/Taipei")
_SYMBOL = re.compile(r"^[0-9A-Za-z]{4,6}$")
_MAX_SYMBOLS = 51
_MAX_CANDLES = 400
_MAX_MESSAGE_BYTES = 131_072
_HANDSHAKE_FLAG = "--session-handshake"
_HANDSHAKE_MARKER = "__BALDR_FUBON_SESSION__:"
_HANDSHAKE_TIMEOUT_SECONDS = 12.0


class _HandshakeCancelled(Exception):
    """背景連線握手在完成前已被關閉、重試或清空訂閱取消。"""


@dataclass(frozen=True)
class QuoteLevel:
    price: Decimal | None
    size: int | None


@dataclass(frozen=True)
class LiveQuote:
    symbol: str
    name: str
    market_date: str
    last_price: Decimal | None
    change: Decimal | None
    change_percent: Decimal | None
    volume: int | None
    bids: tuple[QuoteLevel, ...]
    asks: tuple[QuoteLevel, ...]
    is_trial: bool
    is_close: bool
    last_trade: Decimal | None
    source_timestamp: int | None
    received_at: datetime
    received_monotonic: float
    source: str


@dataclass(frozen=True)
class MinuteCandle:
    time: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int | None


@dataclass(frozen=True)
class MarketSnapshot:
    status: str
    message: str
    quotes: Mapping[str, LiveQuote]
    focus: str
    candles: tuple[MinuteCandle, ...]
    candle_revision: int
    bootstrap_message: str = ""


def _decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def _integer(value: object) -> int | None:
    value_decimal = _decimal(value)
    if value_decimal is None or value_decimal != value_decimal.to_integral_value():
        return None
    return int(value_decimal)


def _positive_price(value: object) -> Decimal | None:
    price = _decimal(value)
    return price if price is not None and price > 0 else None


def _nonnegative_integer(value: object) -> int | None:
    number = _integer(value)
    return number if number is not None and number >= 0 else None


def _levels(value: object) -> tuple[QuoteLevel, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(
        QuoteLevel(_positive_price(item.get("price")), _nonnegative_integer(item.get("size")))
        for item in value[:5] if isinstance(item, dict)
    )


def parse_quote(payload: Mapping[str, Any], *, received_at: datetime | None = None,
                source: str = "stream") -> LiveQuote | None:
    """來源資料的缺值保持未知，價格只轉為 Decimal。"""
    symbol = str(payload.get("symbol") or "").strip()
    if not _SYMBOL.fullmatch(symbol):
        return None
    total = payload.get("total")
    total = total if isinstance(total, dict) else {}
    last_trade = payload.get("lastTrade")
    last_trade = last_trade if isinstance(last_trade, dict) else {}
    return LiveQuote(
        symbol=symbol,
        name=str(payload.get("name") or ""),
        market_date=str(payload.get("date") or ""),
        last_price=_positive_price(payload.get("lastPrice")),
        change=_decimal(payload.get("change")),
        change_percent=_decimal(payload.get("changePercent")),
        volume=_nonnegative_integer(total.get("tradeVolume")),
        bids=_levels(payload.get("bids")),
        asks=_levels(payload.get("asks")),
        is_trial=payload.get("isTrial") is True,
        is_close=payload.get("isClose") is True,
        last_trade=_positive_price(last_trade.get("price")),
        source_timestamp=_integer(payload.get("lastUpdated")),
        received_at=received_at or datetime.now(_TAIPEI),
        received_monotonic=time.monotonic(),
        source=source,
    )


def parse_index_quote(payload: Mapping[str, Any]) -> LiveQuote | None:
    """富邦 indices 頻道使用 index 與微秒時間戳，缺少漲跌資料保留未知。"""
    if payload.get("symbol") != "IX0001" or payload.get("type") != "INDEX":
        return None
    price = _positive_price(payload.get("index"))
    timestamp = _integer(payload.get("time"))
    if price is None or timestamp is None or timestamp <= 0:
        return None
    try:
        market_date = datetime.fromtimestamp(timestamp // 1_000_000, _TAIPEI).date().isoformat()
    except (OverflowError, OSError, ValueError):
        return None
    return parse_quote({
        "symbol": "IX0001",
        "date": market_date,
        "lastPrice": price,
        "lastUpdated": timestamp,
    }, source="stream")


def parse_candle(payload: Mapping[str, Any]) -> MinuteCandle | None:
    """只接受有時區的分鐘 K 與有效 OHLC。"""
    try:
        timestamp = datetime.fromisoformat(str(payload.get("date") or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None:
        return None
    prices = tuple(_decimal(payload.get(key)) for key in ("open", "high", "low", "close"))
    if any(value is None or value <= 0 for value in prices):
        return None
    opening, high, low, close = prices
    assert opening is not None and high is not None and low is not None and close is not None
    if high < max(opening, close, low) or low > min(opening, close, high):
        return None
    seconds = int((timestamp.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds())
    volume = _integer(payload.get("volume"))
    return MinuteCandle(seconds, opening, high, low, close, volume if volume is None or volume >= 0 else None)


def aggregate_candles(candles: tuple[MinuteCandle, ...], interval_minutes: int) -> tuple[MinuteCandle, ...]:
    """依台北時間將 1 分 K 聚合為指定分鐘週期（Decimal 精度）。"""
    if type(interval_minutes) is not int or interval_minutes < 1:
        raise ValueError("分鐘週期必須為正整數")
    ordered = tuple(sorted(candles, key=lambda item: item.time))
    if interval_minutes == 1 or not ordered:
        return ordered
    buckets: dict[int, list[MinuteCandle]] = {}
    for candle in ordered:
        dt = datetime.fromtimestamp(candle.time, _TAIPEI)
        minute_of_day = dt.hour * 60 + dt.minute
        bucket_minute = (minute_of_day // interval_minutes) * interval_minutes
        bucket_dt = dt.replace(hour=bucket_minute // 60, minute=bucket_minute % 60, second=0, microsecond=0)
        bucket_ts = int((bucket_dt.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)).total_seconds())
        buckets.setdefault(bucket_ts, []).append(candle)
    aggregated: list[MinuteCandle] = []
    for bucket_ts in sorted(buckets):
        group = buckets[bucket_ts]
        opening = group[0].open
        closing = group[-1].close
        high = max(item.high for item in group)
        low = min(item.low for item in group)
        volumes = [item.volume for item in group if item.volume is not None]
        total_volume = sum(volumes) if len(volumes) == len(group) else None
        aggregated.append(MinuteCandle(bucket_ts, opening, high, low, closing, total_volume))
    return tuple(aggregated)


def _build_fubon_session_configs() -> tuple[dict[str, str], dict[str, str]]:
    """使用既有憑證解析與 SDK 登入，僅取行情傳輸所需的純字串設定。"""
    from keyring import get_password
    from fubon_neo.sdk import FubonSDK, Mode

    credentials = load_fubon_readonly_runtime(os.environ, get_password)
    if credentials is None:
        raise RuntimeError("缺少富邦行情憑證")
    sdk = FubonSDK()
    result = sdk.apikey_login(
        credentials.personal_id, credentials.api_key, credentials.cert_path, credentials.cert_pass,
    )
    if not result.is_success:
        raise RuntimeError("富邦行情登入失敗，請檢查憑證與權限")
    sdk.init_realtime(Mode.Normal)
    raw_socket_config = dict(sdk.marketdata.websocket_client.stock.config)
    raw_rest_config = dict(sdk.marketdata.rest_client.stock.config)
    # SDK 2.5 將已展開版本與商品路徑的 WebSocket URL 放在 url。
    socket_base_url = raw_socket_config.get("url") or raw_socket_config.get("base_url")
    socket_token = raw_socket_config.get("sdk_token")
    rest_base_url = raw_rest_config.get("base_url")
    rest_token = raw_rest_config.get("sdk_token")
    if not socket_token or not socket_base_url:
        raise RuntimeError("富邦行情連線設定不完整")
    if not rest_token or not rest_base_url:
        raise RuntimeError("富邦行情查詢設定不完整")
    return (
        {"base_url": str(socket_base_url), "sdk_token": str(socket_token)},
        {"base_url": str(rest_base_url), "sdk_token": str(rest_token)},
    )


def _stop_process(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            pass
    except OSError:
        pass


def _parse_handshake_output(stdout_text: str) -> tuple[dict[str, str], dict[str, str]]:
    payload: dict[str, Any] | None = None
    for line in stdout_text.splitlines():
        if line.startswith(_HANDSHAKE_MARKER):
            raw = line[len(_HANDSHAKE_MARKER):].strip()
            decoded = json.loads(raw)
            if isinstance(decoded, dict):
                payload = decoded
    if payload is None:
        raise RuntimeError("富邦行情連線程序未回傳有效設定")
    if payload.get("ok") is not True:
        message = str(payload.get("error") or "富邦行情連線失敗，將稍後重試")
        raise RuntimeError(message)
    socket_config = payload.get("socket_config")
    rest_config = payload.get("rest_config")
    if (not isinstance(socket_config, dict) or not isinstance(rest_config, dict)
            or not socket_config.get("base_url") or not socket_config.get("sdk_token")
            or not rest_config.get("base_url") or not rest_config.get("sdk_token")):
        raise RuntimeError("富邦行情連線設定不完整")
    return (
        {"base_url": str(socket_config["base_url"]), "sdk_token": str(socket_config["sdk_token"])},
        {"base_url": str(rest_config["base_url"]), "sdk_token": str(rest_config["sdk_token"])},
    )


def _new_fubon_session_isolated(
    *, timeout: float = _HANDSHAKE_TIMEOUT_SECONDS,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[dict[str, str], dict[str, str]]:
    """在獨立子程序執行富邦 SDK 連線握手，避免 Rust 核心佔用 GIL 凍結 GUI。"""
    from keyring import get_password

    if load_fubon_readonly_runtime(os.environ, get_password) is None:
        raise RuntimeError("缺少富邦行情憑證")
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if not getattr(sys, "frozen", False):
        repo_root = str(Path(__file__).resolve().parent.parent)
        existing_pythonpath = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = f"{repo_root}{os.pathsep}{existing_pythonpath}" if existing_pythonpath else repo_root
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
    proc = subprocess.Popen(
        [sys.executable, "-m", "app_module.realtime_market", _HANDSHAKE_FLAG],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        creationflags=creationflags,
    )
    deadline = time.monotonic() + timeout
    try:
        while True:
            if cancel_check is not None and cancel_check():
                _stop_process(proc)
                raise _HandshakeCancelled()
            if time.monotonic() >= deadline:
                _stop_process(proc)
                raise TimeoutError("富邦行情連線逾時，將稍後重試")
            try:
                stdout_text, _ = proc.communicate(timeout=min(0.1, max(0.001, deadline - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                continue
        if cancel_check is not None and cancel_check():
            raise _HandshakeCancelled()
        return _parse_handshake_output(stdout_text)
    finally:
        _stop_process(proc)
        if proc.stdout is not None:
            proc.stdout.close()


def _new_fubon_session() -> tuple[dict[str, Any], dict[str, Any]]:
    """預設富邦行情連線工廠；以隔離島程序避免主程序 GIL 被 SDK 凍結。"""
    return _new_fubon_session_isolated()


class RealtimeMarketService:
    """單一 WebSocket，事件寫入有界快取，供 UI 定時讀取。"""

    def __init__(self, session_factory: Callable[[], tuple[dict[str, Any], dict[str, Any]]] = _new_fubon_session):
        self._session_factory = session_factory
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._closed = False
        self._wanted: tuple[str, ...] = ()
        self._focus = ""
        self._focus_revision = 0
        self._status = "idle"
        self._message = "選取股票後連接富邦行情"
        self._quotes: dict[str, LiveQuote] = {}
        self._candles: dict[int, MinuteCandle] = {}
        self._candle_revision = 0
        self._snapshot_revision = -1
        self._snapshot_candles: tuple[MinuteCandle, ...] = ()
        self._epoch = 0
        self._socket: Any = None
        self._socket_thread: threading.Thread | None = None
        self._rest_config: dict[str, Any] | None = None
        self._authenticated = False
        self._connect_started = 0.0
        self._active: dict[tuple[str, str], str] = {}
        self._pending: dict[tuple[str, str], float] = {}
        self._removing: dict[str, tuple[tuple[str, str], float]] = {}
        self._bootstrap_thread: threading.Thread | None = None
        self._bootstrap_key: tuple[int, str, int] | None = None
        self._last_bootstrap = 0.0
        self._retry_after = 0.0
        self._connection_attempts = 0
        self._authenticated_at = 0.0
        self._reconnect_requested = False
        self._bootstrap_message = ""
        self._terminal_error_message = ""

    def set_symbols(self, symbols: tuple[str, ...] | list[str], focus: str = "") -> None:
        cleaned = tuple(dict.fromkeys(str(item).strip().upper() for item in symbols))
        cleaned = tuple(item for item in cleaned if _SYMBOL.fullmatch(item))[:_MAX_SYMBOLS]
        focus = str(focus or "").strip().upper()
        if focus not in cleaned:
            focus = ""
        with self._lock:
            if self._closed:
                return
            if focus != self._focus:
                self._focus_revision += 1
                self._candles.clear()
                self._candle_revision += 1
                self._bootstrap_message = (
                    "行情快照已達流量限制，將在一分鐘後重試"
                    if focus and time.monotonic() < self._retry_after
                    else "正在讀取報價與當日分鐘 K" if focus else ""
                )
            self._wanted = cleaned
            self._focus = focus
            self._quotes = {key: value for key, value in self._quotes.items() if key in cleaned}
            if cleaned and self._thread is None:
                self._thread = threading.Thread(target=self._run, name="fubon-market", daemon=True)
                self._thread.start()
        self._wake.set()

    def overview_history(self, symbol: str) -> dict[str, Any]:
        """共用已登入的唯讀連線，僅由背景工作讀取最近分 K。"""
        import requests

        with self._lock:
            if (self._closed or not self._rest_config or symbol not in self._wanted
                    or symbol not in {"IX0001", "0050", "0052", "0055"}
                    or time.monotonic() < self._retry_after):
                return {}
            config = dict(self._rest_config)
        today = datetime.now(_TAIPEI).date()
        try:
            response = requests.get(
                f"{str(config['base_url']).rstrip('/')}/historical/candles/{symbol}",
                headers={"X-SDK-TOKEN": str(config["sdk_token"])},
                params={"timeframe": "1", "from": (today - timedelta(days=14)).isoformat(),
                        "to": today.isoformat()}, timeout=(3, 8),
            )
            if response.status_code == 429:
                with self._lock:
                    self._retry_after = max(self._retry_after, time.monotonic() + 60)
            response.raise_for_status()
            payload = response.json(parse_float=Decimal)
            if not isinstance(payload, dict) or payload.get("symbol") != symbol:
                return {}
            return {"minutes": tuple(bar for row in payload.get("data", [])
                                     if isinstance(row, dict) and (bar := parse_candle(row)))}
        except (requests.RequestException, ValueError, TypeError):
            return {}

    def snapshot(self) -> MarketSnapshot:
        with self._lock:
            if self._snapshot_revision != self._candle_revision:
                self._snapshot_candles = tuple(self._candles[key] for key in sorted(self._candles))
                self._snapshot_revision = self._candle_revision
            return MarketSnapshot(
                self._status, self._message, dict(self._quotes), self._focus,
                self._snapshot_candles, self._candle_revision,
                self._bootstrap_message,
            )

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._wanted = ()
        self._wake.set()

    def retry(self) -> None:
        with self._lock:
            if not self._closed:
                self._connection_attempts = 0
                self._bootstrap_key = None
                self._terminal_error_message = ""
                self._reconnect_requested = True
        self._wake.set()

    def _set_status(self, status: str, message: str) -> None:
        with self._lock:
            self._status, self._message = status, message

    def _should_abort_handshake(self) -> bool:
        with self._lock:
            return self._closed or self._reconnect_requested or not self._wanted

    def _wait_backoff(self, seconds: float) -> None:
        """等待完整退避時間；一般 set_symbols() 不得提前打斷重試退避。"""
        deadline = time.monotonic() + seconds
        while True:
            self._wake.clear()
            with self._lock:
                if self._closed or self._reconnect_requested or not self._wanted:
                    return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return
            self._wake.wait(remaining)

    def _run(self) -> None:
        backoff = 2.0
        idle_since = 0.0
        while True:
            with self._lock:
                closed, wanted, socket = self._closed, self._wanted, self._socket
                reconnect_requested = self._reconnect_requested
                terminal_error = self._terminal_error_message
                self._reconnect_requested = False
            if closed:
                self._disconnect()
                return
            if reconnect_requested:
                self._disconnect()
                socket = None
                backoff = 2.0
            if not wanted:
                if socket is not None:
                    if not idle_since:
                        idle_since = time.monotonic()
                    try:
                        if self._authenticated:
                            self._reconcile()
                    except Exception:
                        self._disconnect()
                    if time.monotonic() - idle_since >= 5:
                        self._disconnect()
                self._set_status("idle", "行情已暫停")
                with self._lock:
                    self._connection_attempts = 0
                self._wake.wait(0.25)
                self._wake.clear()
                continue
            idle_since = 0.0
            if terminal_error:
                if socket is not None:
                    self._disconnect()
                self._set_status("error", terminal_error)
                self._wake.wait(1.0)
                self._wake.clear()
                continue
            if socket is None:
                with self._lock:
                    if self._connection_attempts >= 5:
                        self._status = "error"
                        self._message = "行情連線多次失敗，請檢查憑證後按重新連線"
                        paused = True
                    else:
                        self._connection_attempts += 1
                        paused = False
                if paused:
                    self._wake.wait(1.0)
                    self._wake.clear()
                    continue
                self._set_status("connecting", "正在連接富邦行情")
                try:
                    if self._session_factory is _new_fubon_session:
                        socket_config, rest_config = _new_fubon_session_isolated(
                            cancel_check=self._should_abort_handshake,
                        )
                    else:
                        socket_config, rest_config = self._session_factory()
                    with self._lock:
                        if self._closed or self._reconnect_requested or not self._wanted:
                            continue
                    self._connect(socket_config, rest_config)
                except _HandshakeCancelled:
                    continue
                except Exception as exc:
                    if isinstance(exc, TimeoutError):
                        message = str(exc) or "富邦行情連線逾時，將稍後重試"
                    elif isinstance(exc, RuntimeError):
                        message = str(exc)
                    else:
                        message = "富邦行情連線失敗，將稍後重試"
                    self._set_status("error", message)
                    self._wait_backoff(backoff)
                    backoff = min(backoff * 2, 30.0)
                continue
            with self._lock:
                authenticated = self._authenticated
                thread = self._socket_thread
                connect_started = self._connect_started
            if thread is None or not thread.is_alive():
                self._disconnect()
                self._set_status("disconnected", "行情連線中斷，正在重連")
                self._wait_backoff(backoff)
                backoff = min(backoff * 2, 30.0)
                continue
            if not authenticated and time.monotonic() - connect_started > 10:
                self._disconnect()
                self._set_status("disconnected", "富邦行情驗證逾時，正在重連")
                self._wait_backoff(backoff)
                backoff = min(backoff * 2, 30.0)
                continue
            if authenticated:
                with self._lock:
                    if self._status == "idle":
                        self._status, self._message = "connected", "富邦行情已連線"
                if time.monotonic() - self._authenticated_at >= 60:
                    with self._lock:
                        self._connection_attempts = 0
                    backoff = 2.0
                try:
                    self._reconcile()
                    self._start_bootstrap()
                except Exception:
                    self._disconnect()
                    self._set_status("disconnected", "行情訂閱中斷，正在重連")
                    self._wait_backoff(backoff)
                    backoff = min(backoff * 2, 30.0)
            self._wake.wait(0.25)
            self._wake.clear()

    def _connect(self, socket_config: dict[str, Any], rest_config: dict[str, Any]) -> None:
        import websocket

        with self._lock:
            self._epoch += 1
            epoch = self._epoch
            self._rest_config = rest_config
            self._authenticated = False
            self._connect_started = time.monotonic()
            self._active.clear()
            self._pending.clear()
            self._removing.clear()
            self._bootstrap_key = None
            self._quotes.clear()
            self._candles.clear()
            self._candle_revision += 1
            self._bootstrap_message = (
                "行情快照已達流量限制，將在一分鐘後重試"
                if self._focus and time.monotonic() < self._retry_after
                else "正在讀取報價與當日分鐘 K" if self._focus else ""
            )

        def on_open(ws: Any) -> None:
            ws.send(json.dumps({"event": "auth", "data": {"sdkToken": socket_config["sdk_token"]}}))

        def on_message(_ws: Any, message: str) -> None:
            self._on_message(epoch, message)

        def on_close(_ws: Any, _code: Any, _reason: Any) -> None:
            with self._lock:
                if epoch == self._epoch:
                    self._authenticated = False
            self._wake.set()

        def on_error(_ws: Any, _error: Any) -> None:
            self._wake.set()

        ws = websocket.WebSocketApp(
            str(socket_config["base_url"]), on_open=on_open, on_message=on_message,
            on_close=on_close, on_error=on_error,
        )
        thread = threading.Thread(
            target=ws.run_forever, kwargs={"ping_interval": 30, "ping_timeout": 10},
            name="fubon-websocket", daemon=True,
        )
        with self._lock:
            self._socket, self._socket_thread = ws, thread
        thread.start()

    def _disconnect(self) -> None:
        with self._lock:
            socket, self._socket = self._socket, None
            self._epoch += 1
            self._authenticated = False
            self._active.clear()
            self._pending.clear()
            self._removing.clear()
            self._rest_config = None
        if socket is not None:
            try:
                socket.close()
            except Exception:
                pass

    def _on_message(self, epoch: int, raw: str) -> None:
        if not isinstance(raw, str) or len(raw) > _MAX_MESSAGE_BYTES:
            return
        try:
            message = json.loads(raw, parse_float=Decimal)
        except (TypeError, ValueError):
            return
        if not isinstance(message, dict):
            return
        event, data = message.get("event"), message.get("data")
        with self._lock:
            if epoch != self._epoch or self._closed:
                return
            if event == "authenticated":
                self._authenticated = True
                self._authenticated_at = time.monotonic()
                self._status, self._message = "connected", "富邦行情已連線"
            elif event == "subscribed":
                for row in data if isinstance(data, list) else [data]:
                    if isinstance(row, dict):
                        key = (str(row.get("channel") or ""), str(row.get("symbol") or ""))
                        identifier = str(row.get("id") or "")
                        if identifier and key[0] in {"aggregates", "candles", "indices"}:
                            self._pending.pop(key, None)
                            self._active[key] = identifier
            elif event == "unsubscribed":
                for row in data if isinstance(data, list) else [data]:
                    if isinstance(row, dict):
                        self._removing.pop(str(row.get("id") or ""), None)
            elif event == "error":
                error_data = data if isinstance(data, dict) else {}
                code = message.get("code") or error_data.get("code")
                if str(code) in {"1001", "1003", "429"}:
                    reason = "富邦行情訂閱或連線額度已達上限"
                else:
                    reason = "富邦行情訂閱或驗證遭拒絕"
                self._terminal_error_message = f"{reason}；請檢查額度、權限與代號後按重新連線"
                self._status, self._message = "error", self._terminal_error_message
            elif event == "data" and isinstance(data, dict):
                symbol = str(data.get("symbol") or "")
                channel = message.get("channel")
                key = (str(channel or ""), symbol)
                if self._active.get(key) != str(message.get("id") or ""):
                    return
                if channel == "aggregates" and symbol in self._wanted:
                    self._accept_quote(parse_quote(data, source="stream"), from_stream=True)
                elif channel == "indices" and symbol in self._wanted:
                    self._accept_quote(parse_index_quote(data), from_stream=True)
                elif channel == "candles" and symbol == self._focus:
                    candle = parse_candle(data)
                    if candle is not None:
                        self._accept_candle(candle)
        self._wake.set()

    def _accept_quote(self, quote: LiveQuote | None, *, from_stream: bool) -> None:
        if quote is None or quote.symbol not in self._wanted:
            return
        current = self._quotes.get(quote.symbol)
        if current is not None:
            if quote.market_date and current.market_date and quote.market_date < current.market_date:
                return
            if quote.market_date == current.market_date:
                if quote.source_timestamp is not None and current.source_timestamp is not None:
                    if quote.source_timestamp < current.source_timestamp:
                        return
                elif not from_stream:
                    return
        self._quotes[quote.symbol] = quote

    def _accept_candle(self, candle: MinuteCandle) -> None:
        if self._candles:
            current_day = datetime.fromtimestamp(max(self._candles), _TAIPEI).date()
            candle_day = datetime.fromtimestamp(candle.time, _TAIPEI).date()
            if candle_day < current_day:
                return
            if candle_day > current_day:
                self._candles.clear()
        if self._candles.get(candle.time) == candle:
            return
        self._candles[candle.time] = candle
        if len(self._candles) > _MAX_CANDLES:
            del self._candles[min(self._candles)]
        self._candle_revision += 1

    def _reconcile(self) -> None:
        with self._lock:
            wanted = {("indices" if symbol == "IX0001" else "aggregates", symbol)
                      for symbol in self._wanted}
            if self._focus:
                wanted.add(("candles", self._focus))
            socket = self._socket
            now = time.monotonic()
            if any(now - sent > 12 for sent in self._pending.values()) or any(
                now - sent > 12 for _key, sent in self._removing.values()
            ):
                raise RuntimeError("subscription acknowledgement timeout")
            messages: list[dict[str, Any]] = []
            for key, identifier in tuple(self._active.items()):
                if key not in wanted:
                    messages.append({"event": "unsubscribe", "data": {"id": identifier}})
                    self._active.pop(key, None)
                    self._removing[identifier] = (key, now)
            removing_keys = {entry[0] for entry in self._removing.values()}
            for key in sorted(wanted - set(self._active) - set(self._pending) - removing_keys):
                channel, symbol = key
                messages.append({"event": "subscribe", "data": {"channel": channel, "symbol": symbol}})
                self._pending[key] = now
        for message in messages:
            with self._lock:
                if self._terminal_error_message or self._closed:
                    return
            socket.send(json.dumps(message))

    def _start_bootstrap(self) -> None:
        with self._lock:
            if not self._focus or self._rest_config is None:
                return
            key = (self._epoch, self._focus, self._focus_revision)
            if self._bootstrap_key == key or (self._bootstrap_thread is not None and self._bootstrap_thread.is_alive()):
                return
            now = time.monotonic()
            if now < max(self._last_bootstrap + 1.0, self._retry_after):
                return
            self._bootstrap_key = key
            self._last_bootstrap = now
            config = dict(self._rest_config)
            thread = threading.Thread(target=self._bootstrap, args=(key, config), name="fubon-snapshot", daemon=True)
            self._bootstrap_thread = thread
            thread.start()

    def _bootstrap(self, key: tuple[int, str, int], config: dict[str, Any]) -> None:
        import requests

        epoch, symbol, focus_revision = key
        base = str(config["base_url"]).rstrip("/")
        headers = {"X-SDK-TOKEN": str(config["sdk_token"])}
        try:
            quote_response = requests.get(f"{base}/intraday/quote/{symbol}", headers=headers, timeout=(3, 6))
            if quote_response.status_code == 429:
                self._pause_bootstrap_after_limit(key)
                return
            quote_response.raise_for_status()
            quote_data = quote_response.json(parse_float=Decimal)
            with self._lock:
                if key != (self._epoch, self._focus, self._focus_revision) or self._closed:
                    return
                if isinstance(quote_data, dict) and quote_data.get("symbol") == symbol:
                    self._accept_quote(parse_quote(quote_data, source="snapshot"), from_stream=False)
            candle_response = requests.get(
                f"{base}/intraday/candles/{symbol}", headers=headers, params={"timeframe": "1"}, timeout=(3, 6),
            )
            if candle_response.status_code == 429:
                self._pause_bootstrap_after_limit(key)
                return
            candle_response.raise_for_status()
            candle_data = candle_response.json(parse_float=Decimal)
            with self._lock:
                if (epoch != self._epoch or symbol != self._focus
                        or focus_revision != self._focus_revision or self._closed):
                    return
                if isinstance(candle_data, dict) and candle_data.get("symbol") == symbol:
                    rows = candle_data.get("data")
                    if isinstance(rows, list):
                        for row in rows[-_MAX_CANDLES:]:
                            candle = parse_candle(row) if isinstance(row, dict) else None
                            if candle is not None and candle.time not in self._candles:
                                self._accept_candle(candle)
                self._bootstrap_message = "" if self._candles else "當日分鐘 K 尚無資料"
            try:
                self._load_watchlist_snapshots(key, base, headers)
            except (requests.RequestException, ValueError, KeyError, TypeError):
                pass
        except (requests.RequestException, ValueError, KeyError, TypeError):
            with self._lock:
                if key == (self._epoch, self._focus, self._focus_revision):
                    self._bootstrap_message = "無法讀取行情快照，可按重新連線再試"
        finally:
            self._wake.set()

    def _pause_bootstrap_after_limit(self, key: tuple[int, str, int]) -> None:
        with self._lock:
            # The provider limits requests across symbols.  Even a response for a
            # previous focus must pause new requests after the user switches stocks.
            self._retry_after = max(self._retry_after, time.monotonic() + 60)
            if self._bootstrap_key == key:
                self._bootstrap_key = None
            if self._focus:
                self._bootstrap_message = "行情快照已達流量限制，將在一分鐘後重試"

    def _load_watchlist_snapshots(self, key: tuple[int, str, int], base: str,
                                  headers: dict[str, str]) -> None:
        """兩市快照只補尚未有資料的自選列。"""
        import requests

        with self._lock:
            if len(self._wanted) <= 1:
                return
            overview = "IX0001" in self._wanted
        if overview:
            self._load_overview_quotes(key, base, headers)
            return
        for market in ("TSE", "OTC"):
            with self._lock:
                if key != (self._epoch, self._focus, self._focus_revision) or self._closed:
                    return
            response = requests.get(f"{base}/snapshot/quotes/{market}", headers=headers, timeout=(3, 6))
            if response.status_code == 429:
                self._pause_bootstrap_after_limit(key)
                return
            response.raise_for_status()
            payload = response.json(parse_float=Decimal)
            if not isinstance(payload, dict) or payload.get("market") != market:
                continue
            rows = payload.get("data")
            if not isinstance(rows, list):
                continue
            with self._lock:
                if key != (self._epoch, self._focus, self._focus_revision) or self._closed:
                    return
                for row in rows:
                    if not isinstance(row, dict):
                        continue
                    symbol = str(row.get("symbol") or "")
                    if symbol not in self._wanted or symbol in self._quotes:
                        continue
                    projected = dict(row, date=payload.get("date"), total={"tradeVolume": row.get("tradeVolume")})
                    self._accept_quote(parse_quote(projected, source="snapshot"), from_stream=False)


    def _load_overview_quotes(self, key: tuple[int, str, int], base: str,
                              headers: dict[str, str]) -> None:
        """總覽僅補四張卡片缺少的即時快照，避免等低成交頻率的串流更新。"""
        import requests

        for symbol in ("IX0001", "0050", "0052", "0055"):
            with self._lock:
                if key != (self._epoch, self._focus, self._focus_revision) or self._closed:
                    return
                if symbol not in self._wanted or symbol in self._quotes:
                    continue
            try:
                response = requests.get(f"{base}/intraday/quote/{symbol}", headers=headers, timeout=(3, 6))
                if response.status_code == 429:
                    self._pause_bootstrap_after_limit(key)
                    return
                response.raise_for_status()
                payload = response.json(parse_float=Decimal)
            except (requests.RequestException, ValueError):
                continue
            with self._lock:
                if key != (self._epoch, self._focus, self._focus_revision) or self._closed:
                    return
                if isinstance(payload, dict) and payload.get("symbol") == symbol:
                    self._accept_quote(parse_quote(payload, source="snapshot"), from_stream=False)


def _cli_main(argv: list[str]) -> int:
    if argv != [_HANDSHAKE_FLAG]:
        return 2
    try:
        socket_config, rest_config = _build_fubon_session_configs()
        payload: dict[str, Any] = {
            "ok": True,
            "socket_config": socket_config,
            "rest_config": rest_config,
        }
    except RuntimeError as exc:
        payload = {"ok": False, "error": str(exc)}
    except Exception:
        payload = {"ok": False, "error": "富邦行情連線失敗，將稍後重試"}
    sys.stdout.write(f"\n{_HANDSHAKE_MARKER}{json.dumps(payload, ensure_ascii=False)}\n")
    sys.stdout.flush()
    return 0 if payload.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(_cli_main(sys.argv[1:]))
