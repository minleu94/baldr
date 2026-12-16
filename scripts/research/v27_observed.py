"""V27 隔離研究臂。沿用凍結模型，只以收據可驗的法人觀測重算六欄。"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import closing
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from pathlib import Path

import numpy as np

VERSIONS = {"twse-official-T86", "tpex-official-3itrade"}
NAMES = tuple(f"{actor}_{suffix}" for actor in ("foreign", "trust")
              for suffix in ("net_turnover_ratio_5", "net_turnover_ratio_20", "positive_buy_streak"))
TAIPEI = timezone(timedelta(hours=8))
CREDIT = ("margin_balance_20d_reduction_rate", "institutional_buy_margin_reduction_sedimentation_20")
RAW_MARKET = frozenset(("market_return_20", "market_realized_vol_20_ann", "market_close_to_sma60", "market_drawdown_60"))


def clock(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("naive_clock")
    return stamp.astimezone(timezone.utc)


def read_day(conn, day, cutoff, symbols):
    # 先選 metadata，再單次讀取已凍結 payload，避免全庫複製、排序大型 JSON 或讀到後修版。
    records = conn.execute("""
        SELECT rowid, observed_at, observation_hash, row_count, source_versions, diagnostic_json
        FROM phase3c_source_observations WHERE source='institutional' AND decision_date=?
    """, (day,))
    eligible = [(clock(r[1]), r) for r in records if clock(r[1]) <= cutoff]
    if not eligible:
        raise ValueError(f"missing_or_late:{day}")
    stamp = max(t for t, _ in eligible)
    selected = [r for t, r in eligible if t == stamp]
    if len(selected) != 1:
        raise ValueError(f"ambiguous:{day}")
    key, _, digest, count, versions, diagnostic = selected[0]
    raw, = conn.execute("SELECT canonical_payload_json FROM phase3c_source_observations WHERE rowid=?",
                        (key,)).fetchone()
    diag = json.loads(diagnostic)
    if (digest != "sha256:" + hashlib.sha256(raw.encode()).hexdigest()
            or diag.get("status") != "RECONCILED" or diag.get("conflict_key_count") != 0
            or diag.get("decision_date") != day or diag.get("observation_hash") != digest
            or set(json.loads(versions)) != VERSIONS):
        raise ValueError(f"unverified:{day}")
    payload = json.loads(raw)
    if (payload.get("schema_version") != "phase3c-canonical-observation.v1"
            or clock(payload["observation_at"]) != stamp or len(payload["rows"]) != count):
        raise ValueError(f"invalid_payload:{day}")
    rows = {}
    for row in payload["rows"]:
        symbol = row["stock_code"]
        if symbol not in symbols:
            continue
        if symbol in rows or row["decision_date"] != day:
            raise ValueError(f"ambiguous_row:{day}")
        rows[symbol] = row
    return rows, {"day": day, "hash": digest, "observed_at": stamp.isoformat()}


def factors(series, day, *, allowed_versions=VERSIONS):
    if len(series) != 20:
        raise ValueError("incomplete_window")
    totals = _validated_totals(series, day, allowed_versions=allowed_versions)
    values = []
    for actor in (0, 1):
        for n in (5, 20):
            ratio = sum(t[actor] for t in totals[-n:]) / sum(t[2] for t in totals[-n:])
            values.append(ratio.quantize(Decimal("1e-12"), rounding=ROUND_HALF_UP))
        values.append(next((i for i, t in enumerate(reversed(totals)) if t[actor] <= 0), 20))
    return values


def _validated_totals(series, day, *, allowed_versions=VERSIONS):
    totals = []
    markets = set()
    decision_day = date.fromisoformat(day)
    for row, bar, stamp in series:
        if not row or row.get("quality") not in {"degraded", "accepted", "good", "verified"}:
            raise ValueError("missing_or_bad_row")
        markets.add(row["source_version"])
        # 日期精度的可得日沒有可驗時分，不得在該日決策直接使用。
        available_day = date.fromisoformat(row["available_date"]) if row.get("available_date") else None
        if (not clock(row["first_observed_at"]) <= clock(row["available_at"]) <= stamp
                or (available_day is not None and available_day >= decision_day)
                or (row.get("publication_at") and clock(row["publication_at"]) > stamp)):
            raise ValueError("invalid_availability")
        if not bar:
            raise ValueError("missing_price")
        close, amount = (Decimal(str(bar[k])) for k in ("close", "amount"))
        if not all(v.is_finite() and v > 0 for v in (close, amount)):
            raise ValueError("invalid_price")
        flows = [row[k] for k in ("foreign_investor_net", "investment_trust_net")]
        if any(type(v) is not int for v in flows):
            raise ValueError("invalid_flow")
        totals.append((flows[0] * close, flows[1] * close, amount))
    if len(markets) != 1 or not markets <= allowed_versions:
        raise ValueError("market_mismatch")
    return totals


def partial_factors(series, day, *, allowed_versions=VERSIONS):
    """逐窗口拒絕缺失，不讓 20 日缺口抹除完整 5 日代理值。"""
    if len(series) != 20:
        raise ValueError("incomplete_window")
    values, reasons = {}, {}
    try:
        totals = _validated_totals(series[-5:], day, allowed_versions=allowed_versions)
        for actor in (0, 1):
            name = NAMES[actor * 3]
            values[name] = (sum(t[actor] for t in totals) / sum(t[2] for t in totals)).quantize(
                Decimal("1e-12"), rounding=ROUND_HALF_UP)
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        for name in (NAMES[0], NAMES[3]):
            reasons[name] = str(exc).split(":", 1)[0]
    try:
        complete = factors(series, day, allowed_versions=allowed_versions)
        for index in (1, 2, 4, 5):
            values[NAMES[index]] = complete[index]
    except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
        for index in (1, 2, 4, 5):
            reasons[NAMES[index]] = str(exc).split(":", 1)[0]
    return values, reasons


def credit_endpoints(folder, endpoints, cutoff):
    """以報表日期配對 TPEx 張數。TWSE 無可驗報表日，禁止由抓取日期推算。"""
    from scripts.scheduled.capture_tier1_pit_snapshots import _credit_source_date

    found, pins = {}, {}
    previous = ""
    for line in (folder / "manifest.jsonl").read_bytes().splitlines():
        entry = json.loads(line)
        snap = entry["snapshot_date"]
        if snap > cutoff.astimezone(TAIPEI).date().isoformat():
            continue
        if entry["prev_entry_sha256"] != previous or entry["track"] != "credit_sbl":
            raise ValueError("credit_chain")
        previous = hashlib.sha256(line).hexdigest()
        if snap < endpoints[0]:
            continue
        daily = folder / "daily" / f"credit_sbl_snapshot_{snap.replace('-', '')}.json"
        data = daily.read_bytes()
        if hashlib.sha256(data).hexdigest() != entry["daily_sha256"]:
            raise ValueError("credit_daily_hash")
        doc = json.loads(data)
        if doc["snapshot_date"] != snap or clock(doc["generated_at"]) > cutoff:
            continue
        for pin in doc["sources"]:
            day = pin.get("verified_source_date")
            if day not in endpoints or pin["source_key"] != "tpex_11387_margin_balance":
                continue
            observed = clock(pin["observed_at"])
            if (pin["native_unit"] != "lots" or pin["kind"] != "credit_balance"
                    or observed > clock(doc["generated_at"])
                    or observed.astimezone(TAIPEI).date().isoformat() != snap or day > snap):
                raise ValueError("credit_unit_or_clock")
            path = (folder / pin["raw_file"]).resolve()
            if not path.is_relative_to((folder / "raw" / snap).resolve()):
                raise ValueError("credit_path")
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != pin["raw_sha256"]:
                raise ValueError("credit_raw_hash")
            rows = json.loads(raw)
            if len(rows) != pin["row_count"] or str(_credit_source_date(rows)) != day:
                raise ValueError("credit_report_date")
            values = {}
            for row in rows:
                symbol = row["SecuritiesCompanyCode"]
                if symbol in values:
                    raise ValueError("duplicate_credit_symbol")
                lots = str(row.get("MarginPurchaseBalance"))
                values[symbol] = int(lots) * 1000 if lots.isascii() and lots.isdigit() else None
            if day in found and found[day] != values:
                raise ValueError("conflicting_credit_snapshots")
            found[day] = values
            pins[day] = {"hash": pin["raw_sha256"], "observed_at": pin["observed_at"]}
    return found, pins


def credit_factors(series, old, new):
    """沿用 Stage 2 的股數與新台幣成交金額口徑，僅供已驗過法人窗口的普通股。"""
    if not old or new is None or series[0][0]["source_version"] != "tpex-official-3itrade":
        return None
    delta = Decimal(old - new)
    closes = [Decimal(str(bar["close"])) for _, bar, _ in series]
    flow = sum((row["foreign_investor_net"] + row["investment_trust_net"]) * price
               for (row, _, _), price in zip(series, closes, strict=True))
    turnover = sum(Decimal(str(bar["amount"])) for _, bar, _ in series)
    return tuple(v.quantize(Decimal("1e-12"), rounding=ROUND_HALF_UP)
                 for v in (delta / old, (flow + delta * sum(closes) / 20) / turnover))


def _rerank_eligible(matrix, names, rank):
    """輸入為原本全池的 midrank；重新排名時保留同分及市場原值。"""
    result = matrix.copy()
    for j, name in enumerate(names):
        if name not in RAW_MARKET:
            result[:, j] = rank(result[:, j])
    return result


def credit_diagnostic(audit, endpoints, cutoff, symbols, history, matrix, names, rank, model):
    # 另列八欄結果，避免改變固定六欄研究臂的追蹤條件。
    audit["credit_required"] = endpoints
    audit["credit_qualified"] = 0
    try:
        found, audit["credit_sources"] = credit_endpoints(
            Path("output/pit_snapshots/credit_sbl"), endpoints, cutoff)
        if len(found) != 2:
            audit["credit_status"] = "missing_verified_endpoint"
            return
        raw = np.full((len(symbols), 2), np.nan)
        for i, symbol in enumerate(symbols):
            if symbol in audit["excluded"]:
                continue
            pair = credit_factors(history[symbol], *(found[d].get(symbol) for d in endpoints))
            if pair is not None:
                raw[i] = pair
                audit["credit_qualified"] += 1
        keep = np.isfinite(raw).all(axis=1)
        if int(keep.sum()) < 5:
            audit["credit_status"] = "insufficient_eligible_universe"
            return
        eligible_symbols = [symbol for i, symbol in enumerate(symbols) if keep[i]]
        extra = _rerank_eligible(matrix[keep], names, rank)
        for j, name in enumerate(CREDIT):
            extra[:, names.index(name)] = rank(raw[keep, j])
        scores = np.asarray(model.predict(extra)).reshape(-1)
        if len(scores) != len(eligible_symbols) or not np.isfinite(scores).all():
            raise ValueError("invalid_credit_predictions")
        order = sorted(range(len(eligible_symbols)), key=lambda i: (-scores[i], eligible_symbols[i]))
        audit["credit_top5"] = [eligible_symbols[i] for i in order[:5]]
        audit["credit_status"] = "tpex_only_diagnostic"
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
        audit["credit_status"] = "blocked"
        audit["credit_reason"] = str(exc)


def observed_arm(day, receipt, symbols, sessions, prices, names, ranked, rank, model):
    from data_module.phase3c_backfill_runner import configured_candidate_db_path
    from data_module.p0_candidate_repository import validate_candidate_working_copy_path

    audit = dict(profile="v27_observed_flow_v2_eligible_universe", candidate_only=True, formal_pit=False,
                 promotion_eligible=False, credit_status="unverified_report_date_and_unit",
                 status="blocked", sources=[], excluded={}, qualified=0)
    try:
        if (len(set(symbols)) != len(symbols) or len(set(names)) != len(names)
                or not set(NAMES).issubset(names) or ranked.shape != (len(symbols), len(names))):
            raise ValueError("invalid_universe_or_matrix")
        cutoff = clock(receipt["materialized_at_utc"])
        if (receipt["decision_date"] != day or cutoff.astimezone(TAIPEI).date().isoformat() != day
                or sessions[-1] != day or len(sessions) < 21 or sessions != sorted(set(sessions))):
            raise ValueError("invalid_v2_cutoff_or_sessions")
        audit["cutoff"] = cutoff.isoformat()
        root = Path(os.environ.get("DATA_ROOT", "F:/Min/Python/Project/FA_Data"))
        path = validate_candidate_working_copy_path(configured_candidate_db_path(),
                    production_data_root=root, production_db_path=root / "sqlite/twstock.db")
        days = sessions[-21:-1]
        history = {s: [] for s in symbols}
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)) as conn:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            for d in days:
                rows, source = read_day(conn, d, cutoff, set(symbols))
                audit["sources"].append(source)
                stamp = clock(source["observed_at"])
                for s in symbols:
                    history[s].append((rows.get(s), prices.get(d, {}).get(s), stamp))
        raw = np.full((len(symbols), len(NAMES)), np.nan)
        with localcontext() as ctx:
            ctx.prec = 40
            for i, symbol in enumerate(symbols):
                try:
                    raw[i] = factors(history[symbol], day)
                    if not np.isfinite(raw[i]).all():
                        raise ValueError("nonfinite_factors")
                except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
                    audit["excluded"][symbol] = str(exc)
        audit["qualified"] = len(symbols) - len(audit["excluded"])
        audit["non_null"] = dict(zip(NAMES, np.isfinite(raw).sum(axis=0).tolist()))
        if audit["qualified"] < 5:
            raise ValueError("insufficient_eligible_universe")
        # 浮點僅用於封存 sklearn 研究模型，原始對照矩陣保持不變。
        keep = np.array([symbol not in audit["excluded"] for symbol in symbols], dtype=bool)
        eligible_symbols = [symbol for symbol, good in zip(symbols, keep, strict=True) if good]
        matrix = _rerank_eligible(ranked[keep], names, rank)
        for j, name in enumerate(NAMES):
            matrix[:, names.index(name)] = rank(raw[keep, j])
        scores = np.asarray(model.predict(matrix)).reshape(-1)
        if len(scores) != len(eligible_symbols) or not np.isfinite(scores).all():
            raise ValueError("invalid_predictions")
        order = sorted(range(len(eligible_symbols)), key=lambda i: (-scores[i], eligible_symbols[i]))
        audit["top5"] = [eligible_symbols[i] for i in order[:5]]
        audit["matrix_sha256"] = hashlib.sha256(matrix.tobytes()).hexdigest()
        audit["status"] = "scored"
        if len(sessions) >= 22:
            credit_diagnostic(audit, [sessions[-22], days[-1]], cutoff, eligible_symbols, history,
                              matrix, names, rank, model)
    except (sqlite3.Error, OSError, ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
        audit["reason"] = str(exc)
    return audit
