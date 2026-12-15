"""信用研究來源整合，不推斷代號身分或跨來源單位。"""
from collections import defaultdict
from datetime import date
import heapq

from scripts.research.chip_join_view import joined_rows
from scripts.research.read_credit_gap_series import full_gap_candidates


def credit_rows(historical, recent, *, first, last, decision_at):
    """保留官方市場與庫原列，僅以日期代碼連結候選，衝突不自動合併。"""
    if date.fromisoformat(first) > date.fromisoformat(last) or decision_at.utcoffset() is None:
        raise ValueError('invalid range or cutoff')
    official = defaultdict(list)
    for venue in ('twse', 'tpex'):
        for row in full_gap_candidates(venue, decision_at):
            raw = row['report_date']
            day = date.fromisoformat(raw[:4] + '-' + raw[4:6] + '-' + raw[6:]).isoformat()
            if first <= day <= last:
                official[(day, row['symbol'])].append(row)
    left = (((row['date'], row['symbol']), 'database', row)
            for row in joined_rows(historical, recent, table='credit_transactions', first=first, last=last))
    right = ((key, 'official', rows) for key, rows in sorted(official.items()))
    pending = None
    for key, kind, value in heapq.merge(left, right):
        if pending is not None and pending['identity'] != key:
            yield pending
            pending = None
        if pending is None:
            pending = {'identity': key, 'database': None, 'official': [],
                       'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
        pending[kind] = value
    if pending is not None:
        yield pending


def qualify_official_field(item, *, field, venue, decision_at, verify_identity, verify_unit):
    """回傳逐欄 C／D，避免不同市場或未驗單位的數值直接進矩陣。"""
    if field not in ('margin', 'short') or venue not in ('twse', 'tpex') or decision_at.utcoffset() is None:
        raise ValueError('invalid feature scope')
    sources = [row for row in item['official'] if row['venue'] == venue]
    result = {'tier': 'D', 'value': None, 'reason': 'missing_or_ambiguous_source', 'formal_pit': False}
    if len(sources) != 1 or len(item['official']) != 1:
        return result
    row = sources[0]
    field_value = row['values'][field]
    if field_value['status'] != 'equal_raw_proxy' or type(field_value['raw_value']) is not int:
        return {**result, 'reason': field_value['status']}
    if row['available_at'] is None or row['available_at'] > decision_at:
        return {**result, 'reason': 'not_yet_available'}
    if verify_identity(item['identity'], venue, decision_at) is not True:
        return {**result, 'reason': 'identity_unverified'}
    if verify_unit(row, field) is not True:
        return {**result, 'reason': 'unit_unverified'}
    return {'tier': 'C', 'value': field_value['raw_value'], 'reason': 'retrospective_proxy',
            'available_at': row['available_at'], 'source_hashes': row['source_hashes'],
            'formal_pit': False, 'promotion_eligible': False}


def main():
    import argparse
    from datetime import datetime
    import json
    import sqlite3
    from scripts.research.probe_join_v27_coverage import OLD, NEW
    parser = argparse.ArgumentParser(description='唯讀串流整合信用來源')
    parser.add_argument('--first', default='2017-01-01')
    parser.add_argument('--last', default='2026-12-14')
    parser.add_argument('--decision-at', required=True)
    args = parser.parse_args()
    cutoff = datetime.fromisoformat(args.decision_at)
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        for row in credit_rows(old, recent, first=args.first, last=args.last, decision_at=cutoff):
            print(json.dumps(row, ensure_ascii=True, default=lambda value: value.isoformat(), separators=(',', ':')))


if __name__ == '__main__':
    main()
