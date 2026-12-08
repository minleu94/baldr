"""綜合選股｜大盤盤勢偵測與中長線主力策略圖卡（唯讀研究候選引擎）。

嚴格遵守 Baldr 共用規範：
1. 僅以 sqlite mode=ro 唯讀查詢，不寫入或重建正式資料庫。
2. 核心數值計算、波動率、回撤與排序全數使用 Decimal（嚴禁裸 float 回流策略決策）。
3. 所有中長線策略圖卡皆明示「研究候選（candidate_only / 非正式 PIT）」，缺值維持 None 不補 0。
4. 回測參考標籤嚴格沿用 2026-12-07 Colab Purged Walk-Forward（OOF 2022–2024、30bp、TWSE TRI）實測值。
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sqlite3
from typing import Mapping

from app_module.screener_custom_engine import (
    _connect_ro,
    _iso_date,
    _pick,
    _table_columns,
    _to_decimal,
)

_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_SQRT_252 = Decimal("252").sqrt()


@dataclass(frozen=True)
class MarketRegimeSummary:
    """大盤位階與波動判讀摘要（供短線／中長線圖卡盤勢建議使用）。"""

    regime_key: str  # "bull" | "sideways" | "bear" | "unknown"
    regime_label: str
    as_of_date: str
    index_name: str
    close: Decimal | None
    close_vs_ma60_pct: Decimal | None
    vol_20d_ann_pct: Decimal | None
    guidance_text: str
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class StrategyCardCandidateRow:
    """策略圖卡展開後的單檔候選列（對齊 DailyRecommendationList 欄位口徑）。"""

    stock_code: str
    stock_name: str
    close_price: Decimal | None
    score: Decimal
    reasons: str
    vol_240_ann_pct: Decimal | None = None
    max_dd_240_pct: Decimal | None = None
    rev_yoy_pct: Decimal | None = None
    dividend_yield_pct: Decimal | None = None


@dataclass(frozen=True)
class StrategyCardPayload:
    """單張主力策略圖卡的狀態、歷史 OOF 參考與即時候選名單。"""

    card_id: str
    track: str  # "short" | "long"
    title: str
    horizon_label: str
    oof_reference: str
    win_rate_reference: str
    regime_advice: str
    badge_text: str
    as_of_date: str
    universe_count: int
    candidates: tuple[StrategyCardCandidateRow, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class LongHorizonCardsBundle:
    """大盤盤勢＋中長線兩張主力策略圖卡的完整唯讀快照。"""

    as_of_date: str
    regime: MarketRegimeSummary
    cards: tuple[StrategyCardPayload, ...]
    warnings: tuple[str, ...] = ()


def _decimal_std(values: list[Decimal]) -> Decimal | None:
    n = len(values)
    if n < 2:
        return None
    mean = sum(values, _ZERO) / Decimal(n)
    var = sum((v - mean) * (v - mean) for v in values) / Decimal(n)
    if var < _ZERO:
        return _ZERO
    return var.sqrt()


def _rank_percentile_decimal(
    items: Mapping[str, Decimal],
    *,
    higher_is_better: bool = True,
) -> dict[str, Decimal]:
    """將各股指標做截面百分位排序（0..100，Decimal 精確運算）。"""
    if not items:
        return {}
    ordered = sorted(items.items(), key=lambda kv: kv[1], reverse=not higher_is_better)
    n = len(ordered)
    if n == 1:
        return {ordered[0][0]: Decimal("50")}
    denom = Decimal(n - 1)
    out: dict[str, Decimal] = {}
    for idx, (sym, _val) in enumerate(ordered):
        out[sym] = (Decimal(idx) / denom) * _HUNDRED
    return out


def _regime_advice_for_card(card_id: str, regime_key: str) -> str:
    table: dict[str, dict[str, str]] = {
        "short_daily": {
            "bull": "盤勢配合：依凍結短線規則正常檢視",
            "sideways": "盤整輪動：精選高流動性標的，嚴守停損",
            "bear": "高波動修正：建議縮減曝險或啟用門控",
            "unknown": "盤勢未就緒：請先確認大盤資料日",
        },
        "long_lowvol_def": {
            "bull": "穩健底倉（多頭建議與成長卡並行）",
            "sideways": "盤整主力（高勝率防禦首選）",
            "bear": "核心避風港（高波動修正首選防禦）",
            "unknown": "研究候選（盤勢未就緒，請核對資料）",
        },
        "long_quality_growth": {
            "bull": "多頭進攻（提高成長比重防落後大盤）",
            "sideways": "衛星配置（精選獲利續強標的）",
            "bear": "保守縮減（修正期以防禦卡為主）",
            "unknown": "研究候選（盤勢未就緒，請核對資料）",
        },
    }
    return table.get(card_id, {}).get(regime_key, "研究參考")


def detect_market_regime(db_path: Path) -> MarketRegimeSummary:
    """唯讀讀取 market_indices 判斷最新 TAIEX 位階與 20 日年化波動率。"""
    if not db_path.exists():
        return MarketRegimeSummary(
            regime_key="unknown",
            regime_label="盤勢未就緒",
            as_of_date="",
            index_name="",
            close=None,
            close_vs_ma60_pct=None,
            vol_20d_ann_pct=None,
            guidance_text="找不到正式資料庫，無法判讀當前大盤位階；策略圖卡維持研究檢視。",
            warnings=("db_not_found",),
        )
    try:
        conn = _connect_ro(db_path)
    except sqlite3.Error:
        return MarketRegimeSummary(
            regime_key="unknown",
            regime_label="盤勢未就緒",
            as_of_date="",
            index_name="",
            close=None,
            close_vs_ma60_pct=None,
            vol_20d_ann_pct=None,
            guidance_text="資料庫暫時無法唯讀開啟，無法判讀大盤位階。",
            warnings=("db_open_failed",),
        )
    try:
        cols = _table_columns(conn, "market_indices")
        d_col = _pick(cols, "日期", "Date", "date")
        n_col = _pick(cols, "指數名稱", "index_name", "name")
        c_col = _pick(cols, "收盤指數", "Close", "close")
        if not (d_col and c_col):
            return MarketRegimeSummary(
                regime_key="unknown",
                regime_label="盤勢未就緒",
                as_of_date="",
                index_name="",
                close=None,
                close_vs_ma60_pct=None,
                vol_20d_ann_pct=None,
                guidance_text="market_indices 缺少日期或收盤指數欄位。",
                warnings=("market_indices_schema_missing",),
            )

        index_name = "發行量加權股價指數"
        rows: list[sqlite3.Row] = []
        if n_col:
            for candidate_name in ("發行量加權股價指數", "TAIEX", "加權指數"):
                rows = conn.execute(
                    f'SELECT "{d_col}" AS d, "{c_col}" AS c FROM market_indices '
                    f'WHERE "{n_col}" = ? AND "{c_col}" IS NOT NULL '
                    f'ORDER BY "{d_col}" DESC LIMIT 65',
                    (candidate_name,),
                ).fetchall()
                if rows:
                    index_name = candidate_name
                    break
            if not rows:
                rows = conn.execute(
                    f'SELECT "{d_col}" AS d, "{c_col}" AS c, "{n_col}" AS n FROM market_indices '
                    f'WHERE "{c_col}" IS NOT NULL ORDER BY "{d_col}" DESC LIMIT 65'
                ).fetchall()
                if rows:
                    index_name = str(rows[0]["n"] or "大盤指數")
        else:
            rows = conn.execute(
                f'SELECT "{d_col}" AS d, "{c_col}" AS c FROM market_indices '
                f'WHERE "{c_col}" IS NOT NULL ORDER BY "{d_col}" DESC LIMIT 65'
            ).fetchall()

        series: list[tuple[str, Decimal]] = []
        for r in reversed(rows):
            val = _to_decimal(r["c"])
            if val is not None and val > _ZERO:
                series.append((_iso_date(r["d"]), val))

        if len(series) < 25:
            return MarketRegimeSummary(
                regime_key="unknown",
                regime_label="盤勢資料不足",
                as_of_date=series[-1][0] if series else "",
                index_name=index_name,
                close=series[-1][1] if series else None,
                close_vs_ma60_pct=None,
                vol_20d_ann_pct=None,
                guidance_text="大盤歷史列不足，暫不自動判讀盤勢。",
                warnings=("insufficient_market_history",),
            )

        as_of = series[-1][0]
        latest_close = series[-1][1]
        ma_window = series[-60:] if len(series) >= 60 else series
        ma60 = sum((p for _, p in ma_window), _ZERO) / Decimal(len(ma_window))
        vs_ma60_pct = ((latest_close / ma60) - _ONE) * _HUNDRED

        rets20: list[Decimal] = []
        tail21 = series[-21:]
        for i in range(1, len(tail21)):
            prev_p = tail21[i - 1][1]
            curr_p = tail21[i][1]
            if prev_p > _ZERO:
                rets20.append((curr_p / prev_p) - _ONE)
        std20 = _decimal_std(rets20)
        vol20_ann_pct = (std20 * _SQRT_252 * _HUNDRED) if std20 is not None else None

        high_vol = vol20_ann_pct is not None and vol20_ann_pct >= Decimal("22")
        if latest_close < ma60 and (vs_ma60_pct <= Decimal("-3") or high_vol):
            key = "bear"
            label = "高波動修正"
            guidance = (
                "大盤位於季線下方且波動放大：短線建議減碼／嚴守門控；"
                "中長線以「低波動＋配息」防禦卡為主軸。"
            )
        elif latest_close >= ma60 and not high_vol:
            key = "bull"
            label = "多頭趨勢"
            guidance = (
                "大盤站穩季線上且波動受控：短線依凍結規則正常檢視；"
                "中長線可「防禦底倉＋獲利成長」雙軌並行。"
            )
        else:
            key = "sideways"
            label = "盤整輪動"
            guidance = (
                "大盤處於季線附近震盪或高檔高波動：短線精選高流動性標的；"
                "中長線優先配置「低波動＋配息」，搭配成長衛星。"
            )

        return MarketRegimeSummary(
            regime_key=key,
            regime_label=label,
            as_of_date=as_of,
            index_name=index_name,
            close=latest_close.quantize(Decimal("0.01")),
            close_vs_ma60_pct=vs_ma60_pct.quantize(Decimal("0.01")),
            vol_20d_ann_pct=vol20_ann_pct.quantize(Decimal("0.01")) if vol20_ann_pct is not None else None,
            guidance_text=guidance,
            warnings=(),
        )
    except (sqlite3.Error, InvalidOperation):
        return MarketRegimeSummary(
            regime_key="unknown",
            regime_label="盤勢判讀失敗",
            as_of_date="",
            index_name="",
            close=None,
            close_vs_ma60_pct=None,
            vol_20d_ann_pct=None,
            guidance_text="讀取大盤指數時發生例外，請稍後重試。",
            warnings=("market_regime_query_error",),
        )
    finally:
        conn.close()


def evaluate_long_horizon_cards(
    db_path: Path,
    *,
    top_k: int = 15,
    liquid_universe_limit: int = 300,
) -> LongHorizonCardsBundle:
    """唯讀掃描最新 Top-300 高流動性母體，產出兩張中長線主力策略圖卡（研究候選）。"""
    regime = detect_market_regime(db_path)
    if not db_path.exists():
        return LongHorizonCardsBundle(
            as_of_date="",
            regime=regime,
            cards=(),
            warnings=("db_not_found",),
        )
    try:
        conn = _connect_ro(db_path)
    except sqlite3.Error:
        return LongHorizonCardsBundle(
            as_of_date="",
            regime=regime,
            cards=(),
            warnings=("db_open_failed",),
        )

    try:
        dp_cols = _table_columns(conn, "daily_prices")
        c_code = _pick(dp_cols, "證券代號", "stock_code", "Code")
        c_name = _pick(dp_cols, "證券名稱", "stock_name", "Name")
        c_date = _pick(dp_cols, "日期", "Date", "data_date")
        c_close = _pick(dp_cols, "收盤價", "Close", "close_price")
        c_amt = _pick(dp_cols, "成交金額", "amount", "turnover")
        c_vol = _pick(dp_cols, "成交股數", "Volume", "volume")
        if not (c_code and c_date and c_close):
            return LongHorizonCardsBundle(
                as_of_date="",
                regime=regime,
                cards=(),
                warnings=("daily_prices_schema_missing",),
            )

        # 1. 取最近 245 個交易日清單（走日期索引，唯讀）
        date_rows = conn.execute(
            f'SELECT DISTINCT "{c_date}" AS d FROM daily_prices '
            f'WHERE "{c_date}" IS NOT NULL ORDER BY "{c_date}" DESC LIMIT 245'
        ).fetchall()
        if not date_rows:
            return LongHorizonCardsBundle(
                as_of_date="",
                regime=regime,
                cards=(),
                warnings=("no_daily_prices",),
            )
        raw_dates_desc = [r["d"] for r in date_rows]
        latest_raw = raw_dates_desc[0]
        as_of_iso = _iso_date(latest_raw)
        cutoff_20_raw = raw_dates_desc[min(19, len(raw_dates_desc) - 1)]
        cutoff_240_raw = raw_dates_desc[-1]

        # 2. 先從最近 20 個交易日選出高流動性 Top-300 母體（與 Colab 研究口徑一致）
        amt_expr = f'"{c_amt}"' if c_amt else (f'"{c_vol}"' if c_vol else "1")
        name_expr = f'MAX("{c_name}")' if c_name else "''"
        liq_rows = conn.execute(
            f'SELECT "{c_code}" AS sym, {name_expr} AS nm, '
            f'AVG(CAST(REPLACE(CAST({amt_expr} AS TEXT), ",", "") AS REAL)) AS avg_liq '
            f'FROM daily_prices '
            f'WHERE "{c_date}" >= ? AND "{c_date}" <= ? AND "{c_close}" IS NOT NULL '
            f'GROUP BY "{c_code}" '
            f'HAVING COUNT(*) >= 10 '
            f'ORDER BY avg_liq DESC LIMIT ?',
            (cutoff_20_raw, latest_raw, int(liquid_universe_limit)),
        ).fetchall()
        symbols = [str(r["sym"]).strip() for r in liq_rows if r["sym"]]
        stock_names: dict[str, str] = {
            str(r["sym"]).strip(): str(r["nm"] or "").strip()
            for r in liq_rows
            if r["sym"]
        }
        if not symbols:
            return LongHorizonCardsBundle(
                as_of_date=as_of_iso,
                regime=regime,
                cards=(),
                warnings=("empty_liquid_universe",),
            )

        # 3. 讀取 Top-300 過去 245 日收盤價，以 Decimal 計算 240 日波動與最大回撤
        placeholders = ",".join("?" for _ in symbols)
        hist_rows = conn.execute(
            f'SELECT "{c_code}" AS sym, "{c_date}" AS d, "{c_close}" AS c '
            f'FROM daily_prices '
            f'WHERE "{c_code}" IN ({placeholders}) AND "{c_date}" >= ? AND "{c_date}" <= ? '
            f'ORDER BY "{c_code}", "{c_date}" ASC',
            (*symbols, cutoff_240_raw, latest_raw),
        ).fetchall()
        closes_by_sym: dict[str, list[Decimal]] = {}
        for r in hist_rows:
            sym = str(r["sym"]).strip()
            val = _to_decimal(r["c"])
            if val is not None and val > _ZERO:
                closes_by_sym.setdefault(sym, []).append(val)

        latest_close_map: dict[str, Decimal] = {}
        vol240_map: dict[str, Decimal] = {}
        mdd240_map: dict[str, Decimal] = {}
        for sym, seq in closes_by_sym.items():
            latest_close_map[sym] = seq[-1]
            if len(seq) < 60:
                continue
            rets: list[Decimal] = []
            run_max = seq[0]
            min_dd = _ZERO
            for i in range(1, len(seq)):
                p_prev = seq[i - 1]
                p_curr = seq[i]
                if p_prev > _ZERO:
                    rets.append((p_curr / p_prev) - _ONE)
                if p_curr > run_max:
                    run_max = p_curr
                if run_max > _ZERO:
                    dd = (p_curr / run_max) - _ONE
                    if dd < min_dd:
                        min_dd = dd
            std_d = _decimal_std(rets)
            if std_d is not None:
                vol240_map[sym] = (std_d * _SQRT_252 * _HUNDRED).quantize(Decimal("0.01"))
                mdd240_map[sym] = (min_dd * _HUNDRED).quantize(Decimal("0.01"))

        # 4. 唯讀讀取估值表（先讀正式表，再補讀現況觀測表 valuation_metric；若無則維持 None 不補 0）
        div_yield_map: dict[str, Decimal] = {}
        div_yield_dates: dict[str, str] = {}
        pe_map: dict[str, Decimal] = {}
        pe_dates: dict[str, str] = {}
        val_cols = _table_columns(conn, "fundamental_valuation_metrics")
        if {"stock_code", "metric_name", "value", "as_of_date"}.issubset(val_cols):
            val_rows = conn.execute(
                f'SELECT stock_code, metric_name, value, as_of_date '
                f'FROM fundamental_valuation_metrics '
                f'WHERE stock_code IN ({placeholders}) AND as_of_date <= ? '
                f'ORDER BY as_of_date ASC',
                (*symbols, as_of_iso),
            ).fetchall()
            for r in val_rows:
                sym = str(r["stock_code"]).strip()
                mname = str(r["metric_name"] or "").strip().lower()
                row_date = str(r["as_of_date"] or "").strip()
                v = _to_decimal(r["value"])
                if v is None:
                    continue
                if mname in ("dividend_yield", "dividend_yield_pct", "殖利率"):
                    if sym not in div_yield_dates or row_date >= div_yield_dates[sym]:
                        div_yield_map[sym] = v
                        div_yield_dates[sym] = row_date
                elif mname in ("pe", "pe_ratio", "本益比") and v > _ZERO:
                    if sym not in pe_dates or row_date >= pe_dates[sym]:
                        pe_map[sym] = v
                        pe_dates[sym] = row_date

        cur_val_cols = _table_columns(conn, "fundamental_current_observations")
        if {"stock_code", "kind", "item_code", "value", "as_of_date"}.issubset(cur_val_cols):
            obs_order = "ORDER BY as_of_date ASC, observed_at ASC" if "observed_at" in cur_val_cols else "ORDER BY as_of_date ASC"
            cur_rows = conn.execute(
                f'SELECT stock_code, item_code, value, as_of_date '
                f'FROM fundamental_current_observations '
                f'WHERE kind = ? AND stock_code IN ({placeholders}) AND as_of_date <= ? '
                f'{obs_order}',
                ("valuation_metric", *symbols, as_of_iso),
            ).fetchall()
            for r in cur_rows:
                sym = str(r["stock_code"]).strip()
                mname = str(r["item_code"] or "").strip().lower()
                row_date = str(r["as_of_date"] or "").strip()
                v = _to_decimal(r["value"])
                if v is None:
                    continue
                if mname in ("dividend_yield", "dividend_yield_pct", "殖利率"):
                    if sym not in div_yield_dates or row_date >= div_yield_dates[sym]:
                        div_yield_map[sym] = v
                        div_yield_dates[sym] = row_date
                elif mname in ("pe", "pe_ratio", "本益比") and v > _ZERO:
                    if sym not in pe_dates or row_date >= pe_dates[sym]:
                        pe_map[sym] = v
                        pe_dates[sym] = row_date

        # 5. 唯讀讀取月營收表（排除 quality='degraded'，計算最新期 YoY%）
        rev_yoy_map: dict[str, Decimal] = {}
        rev_streak_map: dict[str, int] = {}
        rev_cols = _table_columns(conn, "fundamental_monthly_revenues")
        if {"stock_code", "period", "revenue"}.issubset(rev_cols):
            q_filter = "AND COALESCE(quality, '') != 'degraded'" if "quality" in rev_cols else ""
            av_filter = "AND (available_date IS NULL OR available_date <= ?)" if "available_date" in rev_cols else ""
            params: list[object] = list(symbols)
            if av_filter:
                params.append(as_of_iso)
            rev_rows = conn.execute(
                f'SELECT stock_code, period, revenue '
                f'FROM fundamental_monthly_revenues '
                f'WHERE stock_code IN ({placeholders}) {q_filter} {av_filter} '
                f'ORDER BY stock_code, period ASC',
                tuple(params),
            ).fetchall()
            rev_by_sym: dict[str, dict[str, Decimal]] = {}
            for r in rev_rows:
                sym = str(r["stock_code"]).strip()
                per = str(r["period"] or "").strip()
                rv = _to_decimal(r["revenue"])
                if sym and len(per) >= 7 and rv is not None and rv > _ZERO:
                    rev_by_sym.setdefault(sym, {})[per[:7]] = rv

            for sym, pmap in rev_by_sym.items():
                periods = sorted(pmap.keys())
                if not periods:
                    continue
                yoy_seq: list[Decimal] = []
                for p in periods[-6:]:
                    try:
                        yr, mo = int(p[:4]), int(p[5:7])
                    except ValueError:
                        continue
                    prev_key = f"{yr - 1:04d}-{mo:02d}"
                    prev_rv = pmap.get(prev_key)
                    if prev_rv is not None and prev_rv > _ZERO:
                        yoy_seq.append(((pmap[p] / prev_rv) - _ONE) * _HUNDRED)
                if yoy_seq:
                    rev_yoy_map[sym] = yoy_seq[-1].quantize(Decimal("0.01"))
                    streak = 0
                    for v in reversed(yoy_seq):
                        if v > _ZERO:
                            streak += 1
                        else:
                            break
                    rev_streak_map[sym] = streak

        # === 圖卡 1：中長線防禦｜低波動＋穩定配息（H120–H240）===
        vol_rank = _rank_percentile_decimal(vol240_map, higher_is_better=False)
        mdd_rank = _rank_percentile_decimal(mdd240_map, higher_is_better=True)  # 越接近 0 越大
        div_rank = _rank_percentile_decimal(div_yield_map, higher_is_better=True)

        def_scored: list[StrategyCardCandidateRow] = []
        for sym in symbols:
            if sym not in vol_rank or sym not in mdd_rank:
                continue
            v_pct = vol_rank[sym]
            m_pct = mdd_rank[sym]
            d_pct = div_rank.get(sym)
            if d_pct is not None:
                score = (v_pct * Decimal("0.45") + m_pct * Decimal("0.25") + d_pct * Decimal("0.30")).quantize(Decimal("0.1"))
            else:
                score = (v_pct * Decimal("0.60") + m_pct * Decimal("0.40")).quantize(Decimal("0.1"))
            reasons = [
                f"低波動 {vol240_map[sym]}%+",
                f"240日回撤 {mdd240_map[sym]}%",
            ]
            if sym in div_yield_map:
                reasons.append(f"殖利率 {div_yield_map[sym].quantize(Decimal('0.01'))}%+")
            def_scored.append(
                StrategyCardCandidateRow(
                    stock_code=sym,
                    stock_name=stock_names.get(sym, ""),
                    close_price=latest_close_map.get(sym),
                    score=score,
                    reasons="、".join(reasons),
                    vol_240_ann_pct=vol240_map.get(sym),
                    max_dd_240_pct=mdd240_map.get(sym),
                    dividend_yield_pct=div_yield_map.get(sym),
                )
            )
        def_scored.sort(key=lambda r: (r.score, r.stock_code), reverse=True)
        def_warnings: list[str] = ["candidate_only_research_not_formal_pit"]
        if not div_yield_map:
            def_warnings.append("dividend_yield_source_sparse_fallback_lowvol_mdd")

        def_card = StrategyCardPayload(
            card_id="long_lowvol_def",
            track="long",
            title="中長線防禦｜低波動＋穩定配息",
            horizon_label="H120–H240（半年～1 年）",
            oof_reference="H120 +10.67%｜H180 +9.56%",
            win_rate_reference="勝率 63%–67%",
            regime_advice=_regime_advice_for_card("long_lowvol_def", regime.regime_key),
            badge_text="研究候選・Colab OOF 冠軍規則",
            as_of_date=as_of_iso,
            universe_count=len(symbols),
            candidates=tuple(def_scored[:top_k]),
            warnings=tuple(def_warnings),
        )

        # === 圖卡 2：中長線成長｜基本面營收與獲利成長（H180–H360）===
        pos_rev = {s: v for s, v in rev_yoy_map.items() if v > _ZERO}
        rev_rank = _rank_percentile_decimal(pos_rev, higher_is_better=True)
        growth_scored: list[StrategyCardCandidateRow] = []
        for sym, r_pct in rev_rank.items():
            streak = rev_streak_map.get(sym, 0)
            streak_bonus = min(Decimal(streak) * Decimal("5"), Decimal("20"))
            vol_bonus = vol_rank.get(sym, Decimal("50")) * Decimal("0.20")
            score = min(Decimal("99.9"), (r_pct * Decimal("0.65") + vol_bonus + streak_bonus)).quantize(Decimal("0.1"))
            reasons = [f"月營收 YoY +{rev_yoy_map[sym]}%+"]
            if streak >= 2:
                reasons.append(f"連 {streak} 月成長+")
            if sym in pe_map:
                reasons.append(f"PE {pe_map[sym].quantize(Decimal('0.1'))}")
            if sym in vol240_map:
                reasons.append(f"波動 {vol240_map[sym]}%")
            growth_scored.append(
                StrategyCardCandidateRow(
                    stock_code=sym,
                    stock_name=stock_names.get(sym, ""),
                    close_price=latest_close_map.get(sym),
                    score=score,
                    reasons="、".join(reasons),
                    vol_240_ann_pct=vol240_map.get(sym),
                    rev_yoy_pct=rev_yoy_map.get(sym),
                )
            )
        growth_scored.sort(key=lambda r: (r.score, r.stock_code), reverse=True)
        growth_card = StrategyCardPayload(
            card_id="long_quality_growth",
            track="long",
            title="中長線成長｜基本面成長動能",
            horizon_label="H180–H360（9 個月～1.5 年）",
            oof_reference="H180 +3.58%｜H360 +0.60%",
            win_rate_reference="勝率 39%–43%（高盈虧比）",
            regime_advice=_regime_advice_for_card("long_quality_growth", regime.regime_key),
            badge_text="研究候選・H360 勝大盤規則",
            as_of_date=as_of_iso,
            universe_count=len(symbols),
            candidates=tuple(growth_scored[:top_k]),
            warnings=("candidate_only_research_not_formal_pit",),
        )

        return LongHorizonCardsBundle(
            as_of_date=as_of_iso,
            regime=regime,
            cards=(def_card, growth_card),
            warnings=(),
        )
    except (sqlite3.Error, InvalidOperation):
        return LongHorizonCardsBundle(
            as_of_date="",
            regime=regime,
            cards=(),
            warnings=("long_horizon_query_error",),
        )
    finally:
        conn.close()
