"""Read-only current-session projection for the three desktop landing pages."""
from __future__ import annotations

import math
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from typing import Any

from data_module.company_registry import INDUSTRY_CODE_TO_CATEGORY
from data_module.config import TWStockConfig
from data_module.phase3c_backfill_runner import configured_candidate_db_path

Row = dict[str, Any]


def number(value: Any) -> float | None:
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def change(a: Any, b: Any) -> float | None:
    return (a / b - 1) * 100 if a is not None and b else None


def history(db: sqlite3.Connection, code: str, day: str, *, include_ma_warmup: bool = False) -> list[Row]:
    columns = {row[1] for row in db.execute("PRAGMA table_info(market_indices)")} if code == "TAIEX" else set()
    index_prices = "開盤價,最高價,最低價" if {"開盤價", "最高價", "最低價"} <= columns else "NULL,NULL,NULL"
    index_volume = "成交量" if "成交量" in columns else "NULL"
    sql = (f"SELECT 日期,收盤指數,{index_prices},{index_volume} FROM market_indices "
           "WHERE 指數名稱=? AND 日期<=?" if code == "TAIEX" else
           "SELECT 日期,收盤價,開盤價,最高價,最低價,成交股數 FROM daily_prices "
           "WHERE 證券代號=? AND 日期<=?")
    result = []
    # 今日總覽一年視窗最多 250 筆，另讀 60 筆截止日前行情供均線暖機。
    limit = 310 if include_ma_warmup else 250
    for d, p, o, h, low, vol in db.execute(sql + " ORDER BY 日期 DESC LIMIT ?", (code, day, limit)):
        if re.fullmatch(r"[0-9]{8}", str(d)) and (number(p) or 0) > 0:
            result.append(dict(d=f"{str(d)[4:6]}/{str(d)[6:]}", day=str(d), c=number(p), o=number(o),
                               h=number(h), l=number(low), vol=change_volume(vol), raw_volume=number(vol)))
    return result[::-1]


def change_volume(v: Any) -> float | None:
    value = number(v)
    return value / 1000 if value is not None else None


def _read_candidate_institutional_flows(
    candidate_path: Path,
    code: str,
    iso: str,
) -> list[tuple[Any, ...]]:
    """唯讀查詢隔離候選庫的 institutional_flows，供正式庫落後時補充顯示。"""
    if not candidate_path.is_file():
        return []
    try:
        with closing(
            sqlite3.connect(candidate_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        ) as cdb:
            cdb.execute("PRAGMA query_only=ON")
            has_tbl = cdb.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='institutional_flows'"
            ).fetchone()
            if not has_tbl:
                return []
            return cdb.execute(
                "SELECT decision_date,foreign_investor_net,investment_trust_net,dealer_net,quality,available_date "
                "FROM institutional_flows WHERE stock_code=? AND decision_date<=? "
                "AND (available_date IS NULL OR available_date<=?) ORDER BY decision_date DESC LIMIT 10",
                (code, iso, iso),
            ).fetchall()
    except Exception:
        return []


def detail(
    db: sqlite3.Connection,
    code: str,
    day: str,
    tables: set[str],
    *,
    candidate_db_path: Path | None = None,
) -> Row:
    iso = datetime.strptime(day, "%Y%m%d").date().isoformat()
    item: Row = dict(bars=history(db, code, day))
    flows: list[tuple[Any, ...]] = []
    flow_source = "formal"
    if "institutional_flows" in tables:
        flows = db.execute(
            "SELECT decision_date,foreign_investor_net,investment_trust_net,dealer_net,quality,available_date "
            "FROM institutional_flows WHERE stock_code=? AND decision_date<=? "
            "AND (available_date IS NULL OR available_date<=?) ORDER BY decision_date DESC LIMIT 10",
            (code, iso, iso)).fetchall()
    if candidate_db_path is not None:
        cand_flows = _read_candidate_institutional_flows(candidate_db_path, code, iso)
        if cand_flows and (not flows or str(cand_flows[0][0]) > str(flows[0][0])):
            flows = cand_flows
            flow_source = "candidate"
    if flows:
        row = flows[0]
        item["flows"] = [[r[0], *(change_volume(v) for v in r[1:4]), r[4]] for r in flows]
        item.update(
            flowDay=row[0],
            flow=change_volume(row[1]),
            trust=change_volume(row[2]),
            dealer=change_volume(row[3]),
            quality=row[4],
            flowAvailableDate=row[5],
            flowAvailableDates=[r[5] for r in flows],
            flowSource=flow_source,
        )
    if "fundamental_monthly_revenues" in tables:
        revenues: Row = {}
        for period, amount in db.execute(
                "SELECT period,revenue FROM fundamental_monthly_revenues WHERE stock_code=? "
                "AND available_date<=? AND period<=? ORDER BY period DESC,available_date DESC",
                (code, iso, iso[:7])):
            if re.fullmatch(r"[0-9]{4}-[0-9]{2}", str(period)):
                revenues.setdefault(period, number(amount))
        if revenues:
            months = []
            for month in list(revenues)[:12]:
                previous = revenues.get(str(int(month[:4])-1) + month[4:])
                months.append((month, revenues[month], previous, change(revenues[month], previous)))
            item.update(month=months[0][0], revenue=months[0][1], prior=months[0][2],
                        rev=months[0][3], months=months)
    return item


def snapshot(
    path: Path,
    code: str = "",
    day: str = "",
    *,
    candidate_db_path: Path | None = None,
) -> Row:
    resolved_candidate = candidate_db_path
    if resolved_candidate is None:
        try:
            default_formal = (Path(TWStockConfig().data_root) / "sqlite" / "twstock.db").resolve()
            if path.resolve() == default_formal:
                cand = configured_candidate_db_path()
                if cand is not None and cand.is_file():
                    resolved_candidate = cand
        except Exception:
            resolved_candidate = None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if code:
            return detail(db, code, day, tables, candidate_db_path=resolved_candidate)
        days = [r[0] for r in db.execute("SELECT DISTINCT 日期 FROM daily_prices ORDER BY 日期 DESC LIMIT 6")]
        if not days:
            raise ValueError("empty daily prices")
        day = str(days[0])
        companies = {r[0]: r[1:] for r in db.execute(
            "SELECT symbol,industry,market FROM company_master")} if "company_master" in tables else {}
        prices: dict[str, Row] = {}
        groups: dict[str, list[float]] = defaultdict(list)
        for d in reversed(days):
            for key, name, close, vol, pe in db.execute(
                    "SELECT 證券代號,證券名稱,收盤價,成交股數,本益比 FROM daily_prices WHERE 日期=?", (d,)):
                if not re.fullmatch("[A-Z0-9]{4,10}", str(key)) or (number(close) or 0) <= 0:
                    continue
                prices.setdefault(key, {})[d] = (number(close), change_volume(vol), name, number(pe))
        stocks = []
        for key, rows in prices.items():
            if day not in rows:
                continue
            p, v, name, pe = rows[day]
            industry, market = companies.get(key, ("", ""))
            sector = INDUSTRY_CODE_TO_CATEGORY.get(str(industry).zfill(2), "未分類")
            prev = rows.get(days[1], [None])[0] if len(days)>1 else None
            week = rows.get(days[5], [None])[0] if len(days)==6 else None
            volumes = [r[1] for date, r in rows.items() if date != day and r[1] is not None]
            avg = sum(volumes)/5 if len(volumes)==5 else None
            ch = change(p, prev)
            if ch is not None and sector != "未分類":
                groups[sector].append(ch)
            stocks.append(dict(id=key, name=name or key, sector=sector, p=p, prev=prev,
                               market={"TWSE":"上市","TPEX":"上櫃"}.get(market,"台股"),
                               ch=ch, v=v, pe=pe if pe and pe>0 else None, w=change(p, week),
                               ratio=round(v/avg,2) if avg and v is not None else None,
                               mini=[r[0] for r in rows.values()]))
        stocks.sort(key=lambda r: (r["v"] or 0)*r["p"], reverse=True)
        indices = []
        if "market_indices" in tables and len(days)>1:
            pair = list(db.execute("SELECT 日期,收盤指數 FROM market_indices WHERE 指數名稱='TAIEX' "
                                   "AND 日期 IN (?,?) ORDER BY 日期 DESC", days[:2]))
            if len(pair)==2 and all(number(r[1]) for r in pair):
                p, prev = map(lambda r: float(r[1]), pair)
                indices.append(dict(name="加權指數", id="TAIEX", p=p, prev=prev,
                                    ch=change(p, prev), bars=history(db,"TAIEX",day,include_ma_warmup=True)))
        for key in ("0050","0052","0055"):
            etf = next((s for s in stocks if s["id"]==key and s["prev"]), None)
            if etf:
                indices.append(dict(etf, bars=history(db,key,day,include_ma_warmup=True)))
        sectors = sorted([(k,sum(values)/len(values)) for k,values in groups.items()],
                         key=lambda pair: -pair[1])
        return dict(day=day, stocks=stocks, indices=indices, sectors=sectors)
