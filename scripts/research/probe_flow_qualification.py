"""真實收據加逐股行情的唯讀診斷；所得 C 級僅供代理敏感度。"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger, decision_mask
from ml_module.research_feature_matrix_qualification import FeatureRow, MAIN, PROXY, qualify_matrix
from ml_module.research_pit_coverage import CoverageRow, coverage_report
from scripts.research.colab_shards import sessions
from scripts.research.probe_dynamic_universe import probe
from scripts.research.v27_observed import NAMES, clock, partial_factors, read_day

PRICE_DB = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")
ISSUERS = Path("output/historical_issuer_denominator_research/arena_issuer_identity_candidates_20261108_v3")


def run(decision: date) -> dict:
    universe = probe(PRICE_DB, ISSUERS, decision, include_ranked=True, allow_retrospective=True)
    symbols = universe["ranked"]
    if not symbols:
        raise ValueError("empty candidate universe")
    calendar = [d for d in sessions(decision - timedelta(days=90), decision)
                if d not in {"2026-07-10", "2026-10-23"}]
    if len(calendar) < 21 or calendar[-1] != decision.isoformat():
        raise ValueError("incomplete calendar")
    days = calendar[-21:-1]
    cutoff = datetime.fromisoformat(decision.isoformat() + "T21:20:00+08:00")
    candidate_db = configured_candidate_db_path()
    if candidate_db is None:
        raise ValueError("candidate database not configured")
    history = {symbol: [] for symbol in symbols}
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        values = db.execute('SELECT "日期", "證券代號", "收盤價", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                            (days[0].replace("-", ""), days[-1].replace("-", ""))).fetchall()
    prices = {(str(day)[:4] + "-" + str(day)[4:6] + "-" + str(day)[6:8], str(sym)): {"close": close, "amount": amount}
              for day, sym, close, amount in values if str(sym) in history and len(str(day)) == 8}
    sources = []
    with sqlite3.connect(Path(candidate_db).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for day in days:
            try:
                rows, receipt = read_day(db, day, cutoff, set(symbols))
                stamp = clock(receipt["observed_at"])
            except (ValueError, KeyError, TypeError) as exc:
                rows, stamp = {}, cutoff
                receipt = {"day": day, "failure": str(exc).split(":", 1)[0]}
            sources.append(receipt)
            for symbol in symbols:
                history[symbol].append((rows.get(symbol), prices.get((day, symbol)), stamp))
    receipt_id = "sha256:" + hashlib.sha256(json.dumps(sources, sort_keys=True).encode()).hexdigest()
    items = []
    feature_rows = []
    reasons: Counter[str] = Counter()
    for symbol in symbols:
        result, failures = partial_factors(history[symbol], decision.isoformat())
        feature_rows.append(FeatureRow(decision, symbol, {'research_flow.' + k: v for k, v in result.items()}))
        for name in NAMES:
            tier = "C" if name in result else "D"
            reason = "candidate_observed_price_provenance_unverified" if tier == "C" else failures[name]
            reasons[reason] += 1
            items.append(QualificationInterval(symbol, "research_flow." + name, decision, decision,
                                               tier, receipt_id, reason))
    with sqlite3.connect(":memory:") as db:
        create_research_ledger(db)
        append_intervals(db, items)
        masks = {}
        report_rows = []
        records = []
        for name in NAMES:
            record = SimpleNamespace(feature_id="research_flow." + name, formal_training_eligible=False,
                                     is_numeric_feature=True)
            records.append(record)
            main, _ = decision_mask(db, record, symbols, decision, formal=False)
            proxy, _ = decision_mask(db, record, symbols, decision, formal=False, include_proxy=True)
            masks[name] = {"main": sum(main), "proxy_sensitivity": sum(proxy)}
            report_rows.extend(CoverageRow(name, sym, decision, bool(ok), "unknown", "unknown", "unknown")
                               for sym, ok in zip(symbols, main, strict=True))
        matrix = qualify_matrix(db, feature_rows, records)
        for j, name in enumerate(NAMES):
            if (int(((matrix['bits'][:, j] & MAIN) != 0).sum()) != masks[name]['main']
                    or int(((matrix['bits'][:, j] & (MAIN | PROXY)) != 0).sum()) != masks[name]['proxy_sensitivity']):
                raise ValueError('matrix_and_ledger_mask_disagree')
        matrix_counts = {'shape': list(matrix['bits'].shape), 'dtype': str(matrix['bits'].dtype),
                         'formal_rows': int(matrix['formal_rows'].sum()),
                         'main_rows': int(matrix['main_rows'].sum()),
                         'proxy_complete_rows': int(matrix['proxy_rows'].sum())}
    return {"decision": decision.isoformat(), "cutoff": cutoff.isoformat(), "days": days,
            "candidate_count": len(symbols), "source_receipt_id": receipt_id,
            "source_receipts": sources,
            "reason_counts_stock_features": dict(reasons), "masks": masks, "matrix": matrix_counts,
            "coverage": coverage_report(report_rows),
            "limitations": ["決策日後擷取的現行名錄回溯候選，有存活偏差，非當日已知母體", "資料庫行情修訂及來源時鐘未核實",
                            "候選收據可驗雜湊但並非官方原始版本證明", "帳本僅存在記憶體，不授予正式 PIT"],
            "candidate_only": True, "formal_pit": False, "promotion_eligible": False}


if __name__ == "__main__":
    print(json.dumps(run(date(2026, 11, 6)), ensure_ascii=False))
