"""結合信用端點與二十日法人／行情的回溯代理覆蓋，不產生模型預測。"""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from types import SimpleNamespace

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from ml_module.research_training_dataset import TrainingCandidate, assemble_training_rows
from ml_module.research_pit_coverage import coverage_from_matrix
from scripts.research.colab_shards import sessions
from scripts.research.probe_tpex_credit_proxy import CUTOFF, run as credit_proxy
from scripts.research.v27_observed import NAMES, clock, credit_factors, factors, partial_factors, read_day

DB = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")


def price_decimal(value: object) -> Decimal | None:
    text = str(value).strip()
    if "," in text:
        if not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", text):
            return None
        text = text.replace(",", "")
    try:
        number = Decimal(text)
        return number if number.is_finite() and number > 0 else None
    except InvalidOperation:
        return None


def main() -> None:
    proxy = credit_proxy(include_rows=True)
    rows = proxy.pop("proxy_rows")
    symbols = set(rows)
    if not symbols or proxy["main_mask_count"] != 0 or proxy["proxy_mask_count"] != len(symbols):
        raise ValueError("invalid credit proxy or mask")
    day = date(2026, 12, 14)
    calendar = [d for d in sessions(day - timedelta(days=90), day) if d not in {"2026-07-10", "2026-10-23"}]
    if len(calendar) < 22 or calendar[-1] != day.isoformat():
        raise ValueError("incomplete calendar")
    window = calendar[-21:-1]
    if calendar[-22] != "2026-11-13" or window[-1] != "2026-12-11":
        raise ValueError("credit endpoints do not match requested 20-session window")
    prices = {}
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        records = db.execute('SELECT "日期", "證券代號", "收盤價", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                             (window[0].replace("-", ""), window[-1].replace("-", "")))
        for raw_day, raw_symbol, close, amount in records:
            text, symbol = str(raw_day), str(raw_symbol)
            if symbol not in symbols or len(text) != 8:
                continue
            c, a = price_decimal(close), price_decimal(amount)
            if c is not None and a is not None:
                prices[(text[:4] + "-" + text[4:6] + "-" + text[6:], symbol)] = {"close": c, "amount": a}
    candidate = configured_candidate_db_path()
    if candidate is None:
        raise ValueError("candidate path missing")
    history = {symbol: [] for symbol in symbols}
    receipts = []
    with sqlite3.connect(Path(candidate).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for item in window:
            data, receipt = read_day(db, item, CUTOFF, symbols)
            receipts.append(receipt)
            stamp = clock(receipt["observed_at"])
            for symbol in symbols:
                history[symbol].append((data.get(symbol), prices.get((item, symbol)), stamp))
    counts: Counter[str] = Counter()
    missing_by_day: Counter[str] = Counter()
    bad_quality_by_day: Counter[str] = Counter()
    missing_price_by_day: Counter[str] = Counter()
    symbols_missing_flow = set()
    symbols_missing_price = set()
    matrix_rows = []
    intervals = []
    for symbol, series in history.items():
        for sample_day, (flow, bar, _) in zip(window, series, strict=True):
            if flow is None:
                missing_by_day[sample_day] += 1
                symbols_missing_flow.add(symbol)
            elif flow.get("quality") not in {"degraded", "accepted", "good", "verified"}:
                bad_quality_by_day[sample_day] += 1
            if bar is None:
                missing_price_by_day[sample_day] += 1
                symbols_missing_price.add(symbol)
        partial, _ = partial_factors(series, day.isoformat())
        matrix_rows.append(FeatureRow(day, symbol, {'research_flow.' + key: value for key, value in partial.items()}))
        for name in NAMES:
            intervals.append(QualificationInterval(symbol, 'research_flow.' + name, day, day,
                                                   'C' if name in partial else 'D', 'flow-diagnostic',
                                                   'retrospective_proxy' if name in partial else 'missing'))
        if (NAMES[0] in partial and NAMES[3] in partial
                and all(flow is not None and flow.get("source_version") == "tpex-official-3itrade"
                        for flow, _, _ in series[-5:])):
            counts["credit_plus_5day_flow_proxy"] += 1
        try:
            factors(series, day.isoformat())
            values = credit_factors(series, rows[symbol]["old_shares"], rows[symbol]["new_shares"])
            if values is None:
                raise ValueError("market_or_credit_mismatch")
            counts["joint_proxy_complete"] += 1
        except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
            counts["excluded:" + str(exc).split(":", 1)[0]] += 1
    receipt_sha = hashlib.sha256(json.dumps(receipts, sort_keys=True).encode()).hexdigest()
    with sqlite3.connect(':memory:') as ledger:
        create_research_ledger(ledger)
        append_intervals(ledger, intervals)
        definitions = [SimpleNamespace(feature_id='research_flow.' + name, formal_training_eligible=False,
                                       is_numeric_feature=True) for name in NAMES]
        matrix = qualify_matrix(ledger, matrix_rows, definitions)
        matrix_counts = {'shape': list(matrix['bits'].shape), 'dtype': str(matrix['bits'].dtype),
                         'formal_rows': int(matrix['formal_rows'].sum()),
                         'main_rows': int(matrix['main_rows'].sum()),
                         'proxy_complete_rows': int(matrix['proxy_rows'].sum())}
        candidates = [TrainingCandidate(row, CUTOFF, None) for row in matrix_rows]
        shared = dict(sessions=[day, day + timedelta(days=1)], training_cutoff=CUTOFF + timedelta(hours=3))
        main = assemble_training_rows(ledger, candidates, definitions, **shared)
        sensitive = assemble_training_rows(ledger, candidates, definitions, mode='proxy_sensitivity', **shared)
        assembly = {'main_excluded': main['excluded'], 'proxy_excluded': sensitive['excluded'],
                    'main_excluded_rows': len(main['excluded_rows']),
                    'proxy_excluded_rows': len(sensitive['excluded_rows']),
                    'training_rows': len(main['rows']) + len(sensitive['rows'])}
        coverage = {mode: coverage_from_matrix(matrix, mode=mode, sessions=[day],
                                                expected_universe={day: sorted(symbols)},
                                                expected_features=[record.feature_id for record in definitions])
                    for mode in ('main', 'proxy_sensitivity')}
    print(json.dumps({"decision": day.isoformat(), "cutoff": CUTOFF.isoformat(), "candidates": len(symbols),
                      "counts": dict(counts), "flow_window": window, "flow_receipt_sha256": receipt_sha,
                      "gap_details": {"missing_flow_rows_by_day": dict(missing_by_day),
                                      "bad_quality_rows_by_day": dict(bad_quality_by_day),
                                      "missing_price_rows_by_day": dict(missing_price_by_day),
                                      "symbols_with_missing_flow": len(symbols_missing_flow),
                                      "symbols_with_missing_price": len(symbols_missing_price)},
                      "flow_receipts": receipts, "credit_source": {k: proxy[k] for k in
                          ("old_observed_at", "old_snapshot_sha256", "new_endpoint", "later_comparison_observed_at")},
                      "main_training_mask_count": proxy["main_mask_count"], "flow_matrix": matrix_counts,
                      "assembly_probe": assembly,
                      "coverage_probe": coverage,
                      "candidate_only": True, "formal_pit": False,
                      "promotion_eligible": False,
                      "limitations": ["回溯單位核對在決策日後完成", "四碼並非普通股證明",
                                      "行情來源版本與時鐘未完整驗證", "未使用模型、未建立績效"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
