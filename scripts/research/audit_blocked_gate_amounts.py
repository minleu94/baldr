"""診斷 blocked gate 的行情檔；不解除 gate、不建立訓練資料。"""
from collections import Counter
import csv
from datetime import date, datetime
import hashlib
import json
from pathlib import Path

from scripts.research.audit_price_gate_receipts import DATA, verify_files
from scripts.research.read_prospective_company_listings import read_listings


def audit(*, include_values: bool = False) -> dict:
    cutoff = datetime.fromisoformat('2026-10-08T21:20:00+08:00')
    denominator = Path('output/formal_daily_publications/pit_denominator/2026-10-08-run-5848be7ca1ce4f2b/denominator.json')
    cohort = read_listings(denominator, decision_at=cutoff)['companies']
    gates = Path('output/paper_execution_eod_replay/dependency_gate')
    results = {}
    for day in ('2026-09-09', '2026-09-10', '2026-09-11'):
        paths = list(gates.glob('dependency_gate_' + day.replace('-', '') + '*_attempt1.json'))
        if len(paths) != 1:
            raise ValueError('missing or ambiguous gate')
        gate = json.loads(paths[0].read_bytes())
        observed = datetime.fromisoformat(gate['observed_at'])
        expected_blockers = (['quick_update_status_not_success:running',
                              'quick_update_receipt_checked_date_not_target',
                              'quick_update_receipt_checked_at_invalid:missing',
                              'quick_update_twse_step_not_passed',
                              'quick_update_sqlite_sync_step_not_passed',
                              'freshness_status_not_passed:degraded',
                              'freshness_receipt_update_date_not_target'] if day == '2026-09-09'
                             else ['freshness_status_not_passed:degraded'])
        if (gate['target_date'] != day or observed.utcoffset() is None or observed > cutoff
                or gate['status'] != 'blocked' or gate['ready'] is not False
                or gate['blockers'] != expected_blockers):
            raise ValueError('gate scope or blockers changed')
        fresh = DATA / 'output/scheduled/data_freshness' / (day.replace('-', '') + '_data_freshness.log')
        raw = fresh.read_bytes()
        if 'sha256:' + hashlib.sha256(raw).hexdigest() != gate['freshness_status_hash']:
            raise ValueError('freshness log hash mismatch')
        doc = json.loads(raw)
        checked = datetime.fromisoformat(doc['checked_at'])
        gate_checked = datetime.fromisoformat(gate['freshness_checked_at'])
        if (checked.utcoffset() is None or gate_checked.utcoffset() is None or checked != gate_checked
                or checked > observed or doc['status'] != 'degraded'
                or doc['checks']['daily_prices_latest_date'] != day.replace('-', '')):
            raise ValueError('freshness scope mismatch')
        if set(verify_files(gate, DATA, day).values()) != {'raw_bytes_match_receipt'}:
            raise ValueError('gate price files differ')
        venues, collected = {}, {}
        for venue, folder in (('twse', 'daily_price'), ('tpex', 'daily_price_tpex')):
            symbols = {symbol for symbol, item in cohort.items() if item['market'] == venue}
            found = {symbol: [] for symbol in symbols}
            with (DATA / folder / (day.replace('-', '') + '.csv')).open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.DictReader(stream)
                if not {'證券代號', '成交金額'} <= set(reader.fieldnames or ()):
                    raise ValueError('missing columns')
                for row in reader:
                    if venue == 'tpex' and row.get('日期') != day.replace('-', ''):
                        raise ValueError('wrong source day')
                    symbol = row['證券代號'].strip()
                    if symbol in found:
                        found[symbol].append(row['成交金額'].strip())
            counts = Counter()
            for symbol, values in found.items():
                if len(values) != 1:
                    counts['missing' if not values else 'duplicate'] += 1
                elif not values[0].isascii() or not values[0].isdigit() or int(values[0]) <= 0:
                    counts['invalid_amount'] += 1
                else:
                    counts['positive_amount_candidate'] += 1
                    collected[symbol] = int(values[0])
            venues[venue] = dict(counts)
        results[day] = {'freshness_sha256': hashlib.sha256(raw).hexdigest(), 'warnings': doc['warnings'],
                        'gate_observed_at': observed.isoformat(), 'gate_status': gate['status'],
                        'gate_blockers': gate['blockers'], 'venues': venues}
        if include_values:
            results[day]['unverified_amounts'] = collected
    return {'results': results, 'candidate_count': len(cohort), 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['gate 仍為 blocked；不授訓練資格',
                                      '當日名錄事後回看有選樣偏差，非歷史母體',
                                      '收據與現存 CSV 一致不證官方原件、當時版本完整或可交易性']}


def main() -> None:
    print(json.dumps(audit(), ensure_ascii=False))


if __name__ == '__main__':
    main()
