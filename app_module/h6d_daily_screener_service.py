"""H6d 每日跨標的選股服務（流動性 Top 200＋多頭回檔＋品質動能＋因果月營收＋大盤季線降倉）。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, DecimalException
import sqlite3
from pathlib import Path
from typing import Any

from decision_module.strategies.baldr_trend_pullback_contract import (
    DEFAULT_HOLD_SESSIONS,
    DEFAULT_MA20_SUPPORT_RATIO,
    DEFAULT_MAX_DAILY_PCT_CHANGE,
    DEFAULT_MIN_ATR_PCT,
    MOMENTUM_LOOKBACK,
    STRATEGY_ID,
    STRATEGY_VERSION,
)

SCHEMA_VERSION = "h6d-daily-screener.v1"
DEFAULT_LIQUIDITY_TOP_N = 200
DEFAULT_TOP_K = 3
BULL_MAX_SLOTS = 10
BEAR_MAX_SLOTS = 3


def _to_pos_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        num = Decimal(str(value).replace(",", "").strip())
        return num if num.is_finite() and num > 0 else None
    except (DecimalException, TypeError, ValueError):
        return None


def _to_date_key(value: str | date) -> str:
    if isinstance(value, date):
        return value.strftime("%Y%m%d")
    cleaned = str(value).strip().replace("-", "")
    if len(cleaned) != 8 or not cleaned.isdigit():
        raise ValueError(f"無效日期格式：{value}")
    return cleaned


def _date_key_to_iso(key: str) -> str:
    return f"{key[:4]}-{key[4:6]}-{key[6:8]}"


def _add_one_day_iso(iso_date: str) -> str | None:
    try:
        parsed = date.fromisoformat(iso_date[:10])
    except ValueError:
        return None
    return (parsed + timedelta(days=1)).isoformat()


@dataclass(frozen=True)
class H6dScreenerConfig:
    liquidity_top_n: int = DEFAULT_LIQUIDITY_TOP_N
    top_k: int = DEFAULT_TOP_K
    bull_max_slots: int = BULL_MAX_SLOTS
    bear_max_slots: int = BEAR_MAX_SLOTS
    hold_sessions: int = DEFAULT_HOLD_SESSIONS
    require_revenue_yoy_positive: bool = True
    allow_announced_date_proxy: bool = True


class H6dDailyScreenerService:
    """唯讀讀取 SQLite 正式行情／指標／大盤／月營收，產出當日 H6d 候選名單。"""

    def __init__(self, db_path: Path | str, config: H6dScreenerConfig | None = None) -> None:
        self.db_path = Path(db_path)
        self.config = config or H6dScreenerConfig()

    def _connect_ro(self) -> sqlite3.Connection:
        uri = self.db_path.resolve(strict=True).as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        conn.execute("PRAGMA query_only=ON")
        return conn

    def resolve_latest_date(self) -> str:
        with self._connect_ro() as conn:
            row = conn.execute("SELECT MAX(日期) FROM market_indices").fetchone()
            if not row or not row[0]:
                raise ValueError("market_indices 沒有可用交易日")
            return _to_date_key(str(row[0]))

    def _load_market_regime(self, conn: sqlite3.Connection, decision_key: str) -> dict[str, Any]:
        rows = conn.execute(
            """
            SELECT 日期, MAX(CAST(收盤指數 AS REAL))
            FROM market_indices
            WHERE 日期 <= ? AND (指數名稱 IN ('TAIEX', '發行量加權股價指數', '加權股價指數') OR 指數名稱 IS NULL)
            GROUP BY 日期
            ORDER BY 日期 DESC
            LIMIT 60
            """,
            (decision_key,),
        ).fetchall()
        if not rows:
            rows = conn.execute(
                """
                SELECT 日期, MAX(CAST(收盤指數 AS REAL))
                FROM market_indices
                WHERE 日期 <= ?
                GROUP BY 日期
                ORDER BY 日期 DESC
                LIMIT 60
                """,
                (decision_key,),
            ).fetchall()
        closes = [_to_pos_decimal(r[1]) for r in rows if _to_pos_decimal(r[1]) is not None]
        if len(closes) < 40 or closes[0] is None:
            return {
                "regime": "UNKNOWN",
                "taiex_close": None,
                "taiex_ma60": None,
                "recommended_max_slots": self.config.bear_max_slots,
                "exposure_ratio_pct": int(
                    (Decimal(self.config.bear_max_slots) / Decimal(self.config.bull_max_slots)) * Decimal("100")
                ),
                "note": "大盤資料不足 40 日，採保守空頭槽位上限",
            }
        latest_close = closes[0]
        valid_closes = [c for c in closes if c is not None]
        ma60 = (sum(valid_closes, Decimal("0")) / Decimal(len(valid_closes))).quantize(Decimal("0.01"))
        is_bull = latest_close > ma60
        slots = self.config.bull_max_slots if is_bull else self.config.bear_max_slots
        return {
            "regime": "BULL" if is_bull else "BEAR",
            "taiex_date": _date_key_to_iso(str(rows[0][0])),
            "taiex_close": str(latest_close.quantize(Decimal("0.01"))),
            "taiex_ma60": str(ma60),
            "recommended_max_slots": slots,
            "exposure_ratio_pct": int((Decimal(slots) / Decimal(self.config.bull_max_slots)) * Decimal("100")),
            "note": "大盤站上季線（建議標準 100% 槽位）" if is_bull else "大盤跌破季線（建議縮減至 30% 槽位、保留現金防守）",
        }

    def _load_causal_revenue_yoy(
        self,
        conn: sqlite3.Connection,
        symbols: list[str],
        decision_iso: str,
    ) -> dict[str, tuple[Decimal, str, str]]:
        """回傳 symbol -> (yoy_decimal, period, clock_source)，嚴格避免未來函數。"""
        if not symbols:
            return {}
        placeholders = ",".join("?" for _ in symbols)
        rows = conn.execute(
            f"""
            SELECT stock_code, period, announced_date, available_date, revenue
            FROM fundamental_monthly_revenues
            WHERE quality = 'observed' AND stock_code IN ({placeholders})
            """,
            symbols,
        ).fetchall()

        # 依 (symbol, period) 保留最早可見紀錄
        by_sym_period: dict[tuple[str, str], tuple[Decimal, str, str]] = {}
        for sym, period, ann_dt, avail_dt, rev_raw in rows:
            rev_val = _to_pos_decimal(rev_raw)
            if rev_val is None or not period or len(str(period)) < 7:
                continue
            period_str = str(period)[:7]
            avail_str = str(avail_dt or "").strip()[:10]
            ann_str = str(ann_dt or "").strip()[:10]
            clock_source: str | None = None
            eff_date: str | None = None
            if len(avail_str) == 10 and avail_str <= decision_iso:
                clock_source = "available_date"
                eff_date = avail_str
            elif self.config.allow_announced_date_proxy and len(ann_str) == 10:
                proxy_dt = _add_one_day_iso(ann_str)
                if proxy_dt is not None and proxy_dt <= decision_iso:
                    clock_source = "announced_date_plus_1d_proxy"
                    eff_date = proxy_dt
            if clock_source is None or eff_date is None:
                continue
            key = (str(sym), period_str)
            existing = by_sym_period.get(key)
            if existing is None or eff_date < existing[2]:
                by_sym_period[key] = (rev_val, clock_source, eff_date)

        # 對每檔股票找最新可見期別及其去年同期
        latest_by_sym: dict[str, tuple[str, Decimal, str]] = {}
        for (sym, period_str), (rev_val, clock_src, _eff) in by_sym_period.items():
            prev = latest_by_sym.get(sym)
            if prev is None or period_str > prev[0]:
                latest_by_sym[sym] = (period_str, rev_val, clock_src)

        result: dict[str, tuple[Decimal, str, str]] = {}
        for sym, (period_str, rev_val, clock_src) in latest_by_sym.items():
            try:
                prev_year_period = f"{int(period_str[:4]) - 1:04d}{period_str[4:]}"
            except ValueError:
                continue
            prior = by_sym_period.get((sym, prev_year_period))
            if prior is None or prior[0] <= Decimal("0"):
                continue
            yoy = ((rev_val / prior[0]) - Decimal("1")).quantize(Decimal("0.0001"))
            result[sym] = (yoy, period_str, clock_src)
        return result

    def screen(self, decision_date: str | date | None = None) -> dict[str, Any]:
        with self._connect_ro() as conn:
            decision_key = (
                self.resolve_latest_date()
                if decision_date is None
                else _to_date_key(decision_date)
            )
            decision_iso = _date_key_to_iso(decision_key)
            regime_info = self._load_market_regime(conn, decision_key)

            # 1. 取最近 65 個交易日（涵蓋 20 日流動性均額與 60 日動能）
            date_rows = conn.execute(
                """
                SELECT DISTINCT 日期 FROM daily_prices
                WHERE 日期 <= ?
                ORDER BY 日期 DESC
                LIMIT 65
                """,
                (decision_key,),
            ).fetchall()
            recent_dates = sorted(str(r[0]) for r in date_rows if r[0])
            if not recent_dates or recent_dates[-1] != decision_key:
                raise ValueError(f"daily_prices 缺少決策日 {decision_iso} 行情")
            min_date_key = recent_dates[0]
            liq_dates = set(recent_dates[-20:])

            # 2. 計算動態 Top-N 流動性母體（排除 00xx ETF，僅保留 4 碼普通股）
            liq_rows = conn.execute(
                """
                SELECT 證券代號, 日期, 證券名稱, 成交金額, 成交股數, 收盤價
                FROM daily_prices
                WHERE 日期 >= ? AND 日期 <= ?
                  AND length(證券代號) = 4
                  AND substr(證券代號, 1, 2) != '00'
                ORDER BY 證券代號, 日期
                """,
                (min_date_key, decision_key),
            ).fetchall()

            history_by_sym: dict[str, list[tuple[str, Decimal]]] = {}
            amt_20_by_sym: dict[str, list[Decimal]] = {}
            name_by_sym: dict[str, str] = {}
            for sym, dt_k, name, amt_raw, vol_raw, close_raw in liq_rows:
                sym_s = str(sym)
                close_d = _to_pos_decimal(close_raw)
                if close_d is None:
                    continue
                if name:
                    name_by_sym[sym_s] = str(name)
                history_by_sym.setdefault(sym_s, []).append((str(dt_k), close_d))
                if str(dt_k) in liq_dates:
                    amt_d = _to_pos_decimal(amt_raw)
                    if amt_d is None:
                        vol_d = _to_pos_decimal(vol_raw)
                        if vol_d is not None:
                            amt_d = close_d * vol_d
                    if amt_d is not None:
                        amt_20_by_sym.setdefault(sym_s, []).append(amt_d)

            ranked_liq: list[tuple[Decimal, str]] = []
            for sym_s, amts in amt_20_by_sym.items():
                if len(amts) < 15:
                    continue
                series = history_by_sym.get(sym_s, [])
                if not series or series[-1][0] != decision_key:
                    continue
                avg_amt = sum(amts, Decimal("0")) / Decimal(len(amts))
                ranked_liq.append((avg_amt, sym_s))
            ranked_liq.sort(key=lambda item: (-item[0], item[1]))
            top_symbols = [sym_s for _, sym_s in ranked_liq[: self.config.liquidity_top_n]]
            liq_rank_map = {sym_s: idx + 1 for idx, sym_s in enumerate(top_symbols)}
            avg_amt_map = {sym_s: amt for amt, sym_s in ranked_liq[: self.config.liquidity_top_n]}

            # 3. 讀取當日技術指標（MA5, MA20, MA60, ATR）
            ti_map: dict[str, tuple[Decimal | None, Decimal | None, Decimal | None, Decimal | None]] = {}
            if top_symbols:
                placeholders = ",".join("?" for _ in top_symbols)
                ti_rows = conn.execute(
                    f"""
                    SELECT 證券代號, MA5, MA20, MA60, ATR
                    FROM technical_indicators
                    WHERE 日期 = ? AND 證券代號 IN ({placeholders})
                    """,
                    [decision_key, *top_symbols],
                ).fetchall()
                for sym, ma5_r, ma20_r, ma60_r, atr_r in ti_rows:
                    ti_map[str(sym)] = (
                        _to_pos_decimal(ma5_r),
                        _to_pos_decimal(ma20_r),
                        _to_pos_decimal(ma60_r),
                        _to_pos_decimal(atr_r),
                    )

            # 4. 因果月營收 YoY
            rev_yoy_map = self._load_causal_revenue_yoy(conn, top_symbols, decision_iso)

        # 5. 逐檔執行 H6d 規則評估（Decimal）
        exclusions: dict[str, int] = {
            "missing_indicators_or_history": 0,
            "trend_not_bullish": 0,
            "not_in_pullback_zone": 0,
            "low_atr_volatility": 0,
            "revenue_yoy_missing_or_non_positive": 0,
        }
        passed: list[dict[str, Any]] = []
        for sym_s in top_symbols:
            series = history_by_sym.get(sym_s, [])
            ti = ti_map.get(sym_s)
            if ti is None or len(series) < MOMENTUM_LOOKBACK + 1:
                exclusions["missing_indicators_or_history"] += 1
                continue
            ma5, ma20, ma60, atr = ti
            if ma5 is None or ma20 is None or ma60 is None or atr is None:
                exclusions["missing_indicators_or_history"] += 1
                continue

            close_val = series[-1][1]
            prev_close = series[-2][1]
            close_60 = series[-(MOMENTUM_LOOKBACK + 1)][1]
            pct_chg = (close_val / prev_close) - Decimal("1")
            mom_60 = (close_val / close_60) - Decimal("1")
            atr_pct = atr / close_val

            if not (close_val > ma60 and ma20 > ma60 and mom_60 > Decimal("0")):
                exclusions["trend_not_bullish"] += 1
                continue
            if not (
                close_val < ma5
                and close_val > (ma20 * DEFAULT_MA20_SUPPORT_RATIO)
                and pct_chg <= DEFAULT_MAX_DAILY_PCT_CHANGE
            ):
                exclusions["not_in_pullback_zone"] += 1
                continue
            if atr_pct <= DEFAULT_MIN_ATR_PCT:
                exclusions["low_atr_volatility"] += 1
                continue

            rev_entry = rev_yoy_map.get(sym_s)
            if self.config.require_revenue_yoy_positive:
                if rev_entry is None or rev_entry[0] <= Decimal("0"):
                    exclusions["revenue_yoy_missing_or_non_positive"] += 1
                    continue

            qmom = (mom_60 / atr_pct).quantize(Decimal("0.0001"))
            reasons = [
                "多頭排列（Close>MA60 且 MA20>MA60）",
                "短線回檔低接（Close<MA5、守住 MA20×0.97、不追高）",
                f"品質動能 {qmom}（60日動能 {(mom_60 * Decimal('100')).quantize(Decimal('0.01'))}% / ATR% {(atr_pct * Decimal('100')).quantize(Decimal('0.01'))}%）",
            ]
            if rev_entry is not None:
                reasons.append(
                    f"月營收年增 {(rev_entry[0] * Decimal('100')).quantize(Decimal('0.01'))}%（期別 {rev_entry[1]}）"
                )
            passed.append({
                "stock_code": sym_s,
                "stock_name": name_by_sym.get(sym_s, ""),
                "liquidity_rank": liq_rank_map[sym_s],
                "avg_amount_20d_twd": str(avg_amt_map[sym_s].quantize(Decimal("1"))),
                "close": str(close_val.quantize(Decimal("0.01"))),
                "daily_pct_change_pct": str((pct_chg * Decimal("100")).quantize(Decimal("0.01"))),
                "mom_60_pct": str((mom_60 * Decimal("100")).quantize(Decimal("0.01"))),
                "atr_pct": str((atr_pct * Decimal("100")).quantize(Decimal("0.01"))),
                "quality_momentum": str(qmom),
                "revenue_yoy_pct": str((rev_entry[0] * Decimal("100")).quantize(Decimal("0.01"))) if rev_entry else None,
                "revenue_period": rev_entry[1] if rev_entry else None,
                "revenue_clock_source": rev_entry[2] if rev_entry else None,
                "planned_hold_sessions": self.config.hold_sessions,
                "reasons": reasons,
            })

        passed.sort(key=lambda item: (-Decimal(item["quality_momentum"]), item["liquidity_rank"], item["stock_code"]))
        selected = passed[: self.config.top_k]
        for idx, item in enumerate(selected, start=1):
            item["rank"] = idx

        return {
            "schema_version": SCHEMA_VERSION,
            "strategy_id": STRATEGY_ID,
            "strategy_version": STRATEGY_VERSION,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "decision_date": decision_iso,
            "regime": regime_info,
            "universe_policy": f"dynamic_top_{self.config.liquidity_top_n}_ordinary_ex_etf",
            "universe_evaluated_count": len(top_symbols),
            "passed_before_top_k_count": len(passed),
            "selected_count": len(selected),
            "candidates": selected,
            "exclusion_counts": exclusions,
            "broker_execution": False,
            "formal_pit_claimed": False,
        }
