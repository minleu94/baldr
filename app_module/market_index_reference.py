"""台股與美股大盤指數的唯讀參考輪詢服務（Yahoo Finance，僅供盤中／盤後對照）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
import threading
import time
from typing import Callable, Mapping
from zoneinfo import ZoneInfo


_TAIPEI = ZoneInfo("Asia/Taipei")

INDEX_SPECS: tuple[tuple[str, str, str], ...] = (
    ("^TWII", "台股加權", "TW"),
    ("^GSPC", "S&P 500", "US"),
    ("^IXIC", "Nasdaq", "US"),
    ("^SOX", "費城半導體", "US"),
    ("^DJI", "道瓊工業", "US"),
    ("NQ=F", "那指期貨", "US"),
)


@dataclass(frozen=True)
class IndexReferenceQuote:
    """單一大盤指數的參考報價，價格與漲跌幅皆維持 Decimal 精度。"""

    symbol: str
    name: str
    market: str
    last_price: Decimal | None = None
    previous_close: Decimal | None = None
    change: Decimal | None = None
    change_percent: Decimal | None = None
    timezone_name: str = ""
    status: str = "pending"


@dataclass(frozen=True)
class IndexReferenceSnapshot:
    """台美大盤參考快照；明確標示研究／參考邊界。"""

    status: str
    message: str
    quotes: tuple[IndexReferenceQuote, ...]
    updated_at: datetime | None = None
    source: str = "Yahoo Finance（輪詢參考｜非即時交易依據）"
    historical_pit_eligible: bool = False


def _to_decimal(value: object) -> Decimal | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return result if result.is_finite() else None


def build_index_quote(
    symbol: str,
    name: str,
    market: str,
    *,
    last_price: object,
    previous_close: object,
    timezone_name: str = "",
) -> IndexReferenceQuote:
    """以 Decimal 計算漲跌點與漲跌幅；缺值時保持 None。"""
    last = _to_decimal(last_price)
    prev = _to_decimal(previous_close)
    if last is None or last <= 0:
        return IndexReferenceQuote(
            symbol=symbol,
            name=name,
            market=market,
            previous_close=prev,
            timezone_name=timezone_name,
            status="unavailable",
        )
    change: Decimal | None = None
    change_percent: Decimal | None = None
    if prev is not None and prev > 0:
        change = last - prev
        change_percent = (change / prev) * Decimal("100")
    return IndexReferenceQuote(
        symbol=symbol,
        name=name,
        market=market,
        last_price=last,
        previous_close=prev,
        change=change,
        change_percent=change_percent,
        timezone_name=timezone_name,
        status="ok",
    )


def fetch_yahoo_index_quotes(
    specs: tuple[tuple[str, str, str], ...] = INDEX_SPECS,
    *,
    cancelled: Callable[[], bool] | None = None,
) -> tuple[IndexReferenceQuote, ...]:
    """透過 yfinance 取得台美大盤指數最近報價（唯讀參考，不寫入正式資料）。"""
    import yfinance as yf

    results: list[IndexReferenceQuote] = []
    for symbol, name, market in specs:
        if cancelled is not None and cancelled():
            break
        try:
            ticker = yf.Ticker(symbol)
            if cancelled is not None and cancelled():
                break
            info: Mapping[str, object] = ticker.fast_info
            if cancelled is not None and cancelled():
                break
            last_price = info.get("lastPrice")
            if cancelled is not None and cancelled():
                break
            previous_close = info.get("regularMarketPreviousClose")
            if previous_close is None:
                if cancelled is not None and cancelled():
                    break
                previous_close = info.get("previousClose")
            if cancelled is not None and cancelled():
                break
            timezone_name = str(info.get("timezone") or "")
            if cancelled is not None and cancelled():
                break
            results.append(
                build_index_quote(
                    symbol,
                    name,
                    market,
                    last_price=last_price,
                    previous_close=previous_close,
                    timezone_name=timezone_name,
                )
            )
        except Exception:
            if cancelled is not None and cancelled():
                break
            results.append(
                IndexReferenceQuote(
                    symbol=symbol,
                    name=name,
                    market=market,
                    status="unavailable",
                )
            )
    return tuple(results)


class MarketIndexReferenceService:
    """以單一背景執行緒定時輪詢台美大盤指數，離頁即暫停。"""

    def __init__(
        self,
        fetcher: Callable[[tuple[tuple[str, str, str], ...]], tuple[IndexReferenceQuote, ...]] = fetch_yahoo_index_quotes,
        *,
        poll_interval_seconds: float = 30.0,
    ) -> None:
        self._fetcher = fetcher
        self._poll_interval = max(5.0, float(poll_interval_seconds))
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._active = False
        self._closed = False
        self._generation = 0
        self._force_refresh = False
        self._last_fetch_monotonic = 0.0
        self._status = "idle"
        self._message = "等待讀取台美大盤參考"
        self._updated_at: datetime | None = None
        self._quotes: tuple[IndexReferenceQuote, ...] = tuple(
            IndexReferenceQuote(symbol=symbol, name=name, market=market, status="pending")
            for symbol, name, market in INDEX_SPECS
        )

    def start(self) -> None:
        with self._lock:
            if self._closed:
                return
            was_active = self._active
            self._active = True
            if not was_active:
                self._generation += 1
                self._force_refresh = True
                if self._status == "idle":
                    self._status = "loading"
                    self._message = "正在讀取台美大盤參考…"
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="yahoo-index-ref", daemon=True,
                )
                self._thread.start()
        self._wake.set()

    def pause(self) -> None:
        with self._lock:
            if not self._active:
                return
            self._active = False
            self._generation += 1
            self._force_refresh = False
            self._status = "idle"
            self._message = "大盤參考已暫停"
        self._wake.set()

    def refresh(self) -> None:
        with self._lock:
            if self._closed:
                return
            if not self._active:
                self._generation += 1
            self._active = True
            self._force_refresh = True
            self._status = "loading"
            self._message = "正在更新台美大盤參考…"
            if self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="yahoo-index-ref", daemon=True,
                )
                self._thread.start()
        self._wake.set()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._active = False
            self._force_refresh = False
            self._generation += 1
        self._wake.set()

    def snapshot(self) -> IndexReferenceSnapshot:
        with self._lock:
            return IndexReferenceSnapshot(
                status=self._status,
                message=self._message,
                quotes=self._quotes,
                updated_at=self._updated_at,
            )

    def _run(self) -> None:
        while True:
            with self._lock:
                closed = self._closed
                active = self._active
                force = self._force_refresh
                generation = self._generation
                elapsed = time.monotonic() - self._last_fetch_monotonic
            if closed:
                return
            if not active:
                self._wake.wait()
                self._wake.clear()
                continue
            if not force and elapsed < self._poll_interval:
                wait_seconds = min(0.5, max(0.05, self._poll_interval - elapsed))
                self._wake.wait(wait_seconds)
                self._wake.clear()
                continue
            with self._lock:
                if not self._active or self._closed or generation != self._generation:
                    continue
                self._force_refresh = False
                self._last_fetch_monotonic = time.monotonic()
            try:
                if self._fetcher is fetch_yahoo_index_quotes:
                    def cancelled() -> bool:
                        with self._lock:
                            return self._closed or not self._active or generation != self._generation
                    quotes = fetch_yahoo_index_quotes(INDEX_SPECS, cancelled=cancelled)
                else:
                    quotes = self._fetcher(INDEX_SPECS)
            except Exception:
                with self._lock:
                    if self._closed:
                        return
                    if self._active and generation == self._generation:
                        self._status = "error"
                        self._message = "無法取得 Yahoo 大盤參考，將稍後重試"
                continue
            now = datetime.now(_TAIPEI)
            ok_count = sum(1 for item in quotes if item.status == "ok")
            with self._lock:
                if self._closed:
                    return
                if not self._active or generation != self._generation:
                    continue
                self._quotes = quotes
                self._updated_at = now
                if ok_count > 0:
                    self._status = "ready"
                    self._message = f"Yahoo 大盤參考｜本機讀取 {now:%H:%M:%S}｜{ok_count}/{len(quotes)} 指數有效（非交易依據）"
                else:
                    self._status = "error"
                    self._message = "Yahoo 大盤參考暫時無可用報價"
