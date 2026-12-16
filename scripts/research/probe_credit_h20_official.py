"""兩市場 H20 事後信用端點，保留無證身分與缺口。"""
from collections import Counter
from datetime import date, datetime
import argparse
import ctypes
import hashlib
import json

from scripts.research.capture_official_credit_gap import ROOT
from scripts.research.colab_shards import sessions
from scripts.research.credit_proxy_features import reduction_over_sessions
from scripts.research.read_credit_gap_series import december_credit_candidates
from scripts.research.read_official_credit_capture import read_report, reconcile_report_pair

START = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_h20_start_v1'
SHA = '0700667b4075156e5380bedbce9fdfdfdd77de7effd85da4cf4f9ad32a106ea3'


def process_io():
    """Windows 程序邏輯 I/O；不代表實體 SSD 流量。"""
    counters = (ctypes.c_uint64 * 6)()
    if not ctypes.windll.kernel32.GetProcessIoCounters(ctypes.c_void_p(-1), ctypes.byref(counters)):
        raise OSError('process IO counters unavailable')
    return counters[3], counters[4]


def main():
    parser = argparse.ArgumentParser()
    emit = parser.add_mutually_exclusive_group()
    emit.add_argument('--emit-proxy-features', action='store_true',
                      help='將事後候選寫入 v1 固定隔離路徑，不能作歷史 PIT 訓練')
    emit.add_argument('--emit-proxy-features-v2', action='store_true',
                      help='依目前日期精度規則另存 v2，不覆寫 v1')
    args = parser.parse_args()
    emitting = args.emit_proxy_features or args.emit_proxy_features_v2
    version = 'v2' if args.emit_proxy_features_v2 else 'v1'
    io_start = process_io() if emitting else None
    cutoff = datetime.fromisoformat('2026-12-16T06:00:00+08:00')
    calendar = [date.fromisoformat(day) for day in sessions(date(2026, 11, 16), date(2026, 12, 15))]
    output = {}
    eligible_tpex = set()
    tpex_balances = {}
    for venue in ('twse', 'tpex'):
        raw = read_report(START, venue=venue, report_date='20261116', decision_at=cutoff, receipt_sha256=SHA)
        symbols = sorted(raw)
        beginning = reconcile_report_pair(START, venue=venue, report_date='20261116', next_report_date='20261117',
                 symbols=symbols, decision_at=cutoff, sessions=[d.isoformat() for d in calendar],
                 receipt_sha256=SHA, include_evidence=True)
        end = {row['symbol']: row for row in december_credit_candidates(venue, cutoff)
               if row['report_date'] == '20261214'}
        counts = Counter()
        for symbol in symbols:
            first = beginning[symbol]
            first['report_date'] = '20261116'
            first['source_hashes'] = tuple(s['source_sha256'] for s in first['sources'] if s)
            if first['available_at']:
                first['available_at'] = datetime.fromisoformat(first['available_at'])
            for field in ('margin', 'short'):
                result = (reduction_over_sessions(first, end[symbol], field=field, decision_at=cutoff,
                          sessions=calendar, horizon=20) if symbol in end else {'tier': 'D', 'reason': 'end_missing'})
                counts[field + ':' + result['tier']] += 1
                if venue == 'tpex' and field == 'margin' and result['tier'] == 'C':
                    eligible_tpex.add(symbol)
                    tpex_balances[symbol] = (first['values']['margin']['raw_value'],
                                             end[symbol]['values']['margin']['raw_value'])
        output[venue] = {'starting_candidates': len(symbols), 'counts': dict(counts)}
    from pathlib import Path
    import sqlite3
    from data_module.phase3c_backfill_runner import configured_candidate_db_path
    from scripts.research.v27_observed import read_day, partial_factors, credit_factors
    from scripts.research.probe_joint_credit_flow import price_decimal, DB
    path = configured_candidate_db_path()
    flow_window = [day.isoformat() for day in calendar[:20]]
    coverage = Counter({symbol: 0 for symbol in eligible_tpex})
    missing_days = []
    history = {symbol: [] for symbol in eligible_tpex}
    prices = {}
    flow_receipts = []
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as price_db:
        price_db.execute('PRAGMA query_only=ON')
        sql = 'SELECT "日期", "證券代號", "收盤價", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?'
        for day, symbol, close, amount in price_db.execute(sql, (flow_window[0].replace('-', ''), flow_window[-1].replace('-', ''))):
            if symbol not in eligible_tpex:
                continue
            close, amount = price_decimal(close), price_decimal(amount)
            if close is not None and amount is not None:
                prices[(str(day), symbol)] = {'close': close, 'amount': amount}
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for day in flow_window:
            try:
                rows, receipt = read_day(db, day, cutoff, eligible_tpex)
            except ValueError:
                missing_days.append(day)
                rows, receipt = {}, {'observed_at': cutoff.isoformat()}
            flow_receipts.append({'day': day, **receipt})
            for symbol, row in rows.items():
                if row.get('source_version') == 'tpex-official-3itrade':
                    coverage[symbol] += 1
            for symbol in eligible_tpex:
                history[symbol].append((rows.get(symbol), prices.get((day.replace('-', ''), symbol)),
                                        datetime.fromisoformat(receipt['observed_at'])))
    feature_coverage = Counter()
    candidate_rows = []
    for symbol, series in history.items():
        values, reasons = partial_factors(series, '2026-12-14')
        feature_coverage['all_six'] += len(values) == 6
        feature_coverage['both_five_day'] += all(name in values for name in (
            'foreign_net_turnover_ratio_5', 'trust_net_turnover_ratio_5'))
        pair = None
        if len(values) == 6:
            old, new = tpex_balances[symbol]
            pair = credit_factors(series, old * 1000, new * 1000)
            feature_coverage['all_eight'] += pair is not None
        if emitting:
            from scripts.research.v27_observed import CREDIT
            features = {name: str(value) for name, value in values.items()}
            if pair is not None:
                features.update({name: str(value) for name, value in zip(CREDIT, pair, strict=True)})
            input_bytes = json.dumps(series, sort_keys=True, ensure_ascii=True, default=str,
                                     separators=(',', ':')).encode()
            candidate_rows.append({'symbol': symbol, 'venue_candidate': 'tpex',
                                   'report_date': '2026-12-14', 'observed_cutoff': cutoff.isoformat(),
                                   'features': features, 'missing_reasons': reasons,
                                   'input_series_sha256': hashlib.sha256(input_bytes).hexdigest(),
                                   'source_qualification': 'retrospective_unverified_identity_and_unit',
                                   'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False})
        for reason in set(reasons.values()):
            feature_coverage['reason:' + reason] += 1
    if emitting:
        candidate_rows.sort(key=lambda row: row['symbol'])
        document = {'schema': 'baldr.p0.tpex-v27-proxy-features.' + version, 'rows': candidate_rows,
                    'source_window': flow_window, 'flow_receipts': flow_receipts,
                    'credit_start_receipt_sha256': SHA, 'credit_end_receipt_sha256':
                    'd5e7198590e75b9a9cb4fa346b60e1335056ef0b8b0d79ed22e7fdf956f21ec2',
                    'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                    'limitations': ['source cutoff is 2026-12-16; not available on report date',
                                    'current price database may be revised; input fingerprints are not source proofs',
                                    'security identity and units unverified',
                                    'credit shares conversion times 1000 is a sensitivity assumption',
                                    'not eligible for main model or promotion']}
        payload = (json.dumps(document, ensure_ascii=True, sort_keys=True, separators=(',', ':'), default=str) + '\n').encode()
        target = ROOT / f'output/tasks/p0-ml-research-20261215/tpex_v27_proxy_features_20261214_{version}.json'
        with target.open('xb') as stream:
            stream.write(payload)
        if target.read_bytes() != payload:
            raise ValueError('proxy feature readback mismatch')
        io_end = process_io()
        print(json.dumps({'proxy_rows': len(candidate_rows), 'complete_eight': feature_coverage['all_eight'],
                          'bytes': len(payload), 'sha256': hashlib.sha256(payload).hexdigest(),
                          'process_logical_read_bytes': io_end[0] - io_start[0],
                          'process_logical_write_bytes': io_end[1] - io_start[1],
                          'formal_pit': False}), flush=True)
    print(json.dumps({'cutoff': cutoff.isoformat(), 'from': '20261116', 'to': '20261214',
                      'horizon_sessions': 20, 'venues': output, 'candidate_only': True,
                      'tpex_flow_intersection': {'credit_candidates': len(eligible_tpex),
                          'all_20_rows': sum(n == 20 for n in coverage.values()),
                          'at_least_15_rows': sum(n >= 15 for n in coverage.values()),
                          'missing_receipt_days': missing_days, 'window': flow_window,
                          'feature_coverage': dict(feature_coverage)},
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['retrospective capture', 'identity and unit not independently verified',
                                      'tpex margin raw times 1000 uses cross-format sensitivity assumption',
                                      'no intermediate tradability or model performance']}))


if __name__ == '__main__':
    main()
