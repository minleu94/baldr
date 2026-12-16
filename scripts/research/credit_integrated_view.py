"""信用研究來源整合，不推斷代號身分或跨來源單位。"""
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
import heapq

from scripts.research.chip_join_view import joined_rows
from scripts.research.read_credit_gap_series import full_gap_candidates


def credit_rows(historical, recent, *, first, last, decision_at, order='date'):
    """保留官方市場與庫原列，僅以日期代碼連結候選，衝突不自動合併。"""
    if (date.fromisoformat(first) > date.fromisoformat(last) or decision_at.utcoffset() is None
            or order not in ('date', 'symbol')):
        raise ValueError('invalid range or cutoff')
    official = defaultdict(list)
    for venue in ('twse', 'tpex'):
        for row in full_gap_candidates(venue, decision_at):
            raw = row['report_date']
            day = date.fromisoformat(raw[:4] + '-' + raw[4:6] + '-' + raw[6:]).isoformat()
            if first <= day <= last:
                official[(day, row['symbol'])].append(row)
    def sort_key(day, symbol):
        return (day, symbol) if order == 'date' else (symbol, day)

    left = ((sort_key(row['date'], row['symbol']), 'database', row)
            for row in joined_rows(historical, recent, table='credit_transactions', first=first, last=last,
                                   order=order))
    right = ((sort_key(day, symbol), 'official', rows)
             for (day, symbol), rows in sorted(official.items(), key=lambda item: sort_key(*item[0])))
    pending = None
    for key, kind, value in heapq.merge(left, right):
        day, symbol = key if order == 'date' else (key[1], key[0])
        identity = (day, symbol)
        if pending is not None and pending['identity'] != identity:
            yield pending
            pending = None
        if pending is None:
            pending = {'identity': identity, 'database': None, 'official': [],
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
    try:
        report_day = date.fromisoformat(row['report_date'])
        identity_day, identity_symbol = item['identity']
        if (report_day.isoformat() != identity_day or row['symbol'] != identity_symbol
                or report_day > decision_at.astimezone(timezone(timedelta(hours=8))).date()):
            return {**result, 'reason': 'source_identity_or_date_mismatch'}
    except (KeyError, TypeError, ValueError):
        return {**result, 'reason': 'source_identity_or_date_mismatch'}
    database = item.get('database')
    if database is not None:
        try:
            if (database['date'], database['symbol']) != tuple(item['identity']):
                return {**result, 'reason': 'database_identity_mismatch'}
            sources_by_name = database['sources']
            if not isinstance(sources_by_name, dict) or not sources_by_name:
                raise ValueError('missing database provenance')
            column = {'margin': 'margin_balance', 'short': 'short_balance'}[field]
            for source in sources_by_name.values():
                raw_value = source['values'][column]
                if raw_value is None:
                    continue
                observed = datetime.fromisoformat(source['observed_at'])
                if observed.utcoffset() is None:
                    raise ValueError('naive database observation')
                available = source.get('available_date')
                if available:
                    floor = datetime.combine(date.fromisoformat(available) + timedelta(days=1),
                                             time.min, timezone(timedelta(hours=8)))
                    observed = max(observed, floor)
                if observed <= decision_at:
                    # 兩邊單位與版本未對帳時，即使數字相等也不推定同值。
                    return {**result, 'reason': 'database_overlap_unreconciled'}
        except (KeyError, TypeError, ValueError, OverflowError):
            return {**result, 'reason': 'database_provenance_unverified'}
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


def summarize(rows):
    """逐日串流計數，所有官方欄位僅保留原始核對狀態，不推定 PIT。"""
    days = defaultdict(Counter)
    for row in rows:
        day, _ = row['identity']
        count = days[day]
        count['candidate_identities'] += 1
        count['database_identities'] += row['database'] is not None
        count['official_identities'] += bool(row['official'])
        count['database_and_official'] += row['database'] is not None and bool(row['official'])
        count['ambiguous_venues'] += len(row['official']) > 1
        if row['database'] is not None:
            database = row['database']
            for source in database['sources']:
                count[f'database_source:{source}'] += 1
            for field in ('margin_balance', 'short_balance'):
                status = database['fields'][field]['status']
                count[f'database:{field}:{status}'] += 1
        for source in row['official']:
            for field in ('margin', 'short'):
                status = source['values'][field]['status']
                count[f"{source['venue']}:{field}:{status}"] += 1
    return {'days': {day: dict(count) for day, count in sorted(days.items())},
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['source identity and units not verified',
                            'official report status is retrospective candidate, not PIT qualification',
                            'candidate identities are not an established ordinary-share universe']}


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
    parser.add_argument('--order', choices=('symbol', 'date'), default='symbol',
                        help='預設依代碼索引串流；需要日期排序時可明示 date')
    parser.add_argument('--summary', action='store_true', help='只輸出逐日計數，不儲存逐股來源列')
    args = parser.parse_args()
    cutoff = datetime.fromisoformat(args.decision_at)
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        rows = credit_rows(old, recent, first=args.first, last=args.last, decision_at=cutoff, order=args.order)
        if args.summary:
            print(json.dumps(summarize(rows), ensure_ascii=True, separators=(',', ':')))
        else:
            for row in rows:
                print(json.dumps(row, ensure_ascii=True, default=lambda value: value.isoformat(), separators=(',', ':')))


if __name__ == '__main__':
    main()
