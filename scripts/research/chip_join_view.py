"""唯讀串流接合歷史與近期籌碼，衝突保留來源，不授 PIT 資格。"""
from __future__ import annotations

import heapq
import sqlite3
from datetime import date, datetime, time, timedelta, timezone

FIELDS = {
    'institutional_flows': ('foreign_investor_buy', 'foreign_investor_sell', 'foreign_investor_net',
                            'investment_trust_buy', 'investment_trust_sell', 'investment_trust_net',
                            'dealer_buy', 'dealer_sell', 'dealer_net'),
    'credit_transactions': ('margin_purchase', 'margin_balance', 'short_sale', 'short_balance'),
}
PROXY_FLOW_VERSIONS = frozenset(('twse-T86.v1', 'tpex-3insti-web.v1'))


def _tag(cursor, name, order):
    for row in cursor:
        day, symbol = row[0], row[1]
        key = (day, symbol) if order == 'date' else (symbol, day)
        yield key, name, row[2:]


def joined_rows(historical: sqlite3.Connection, recent: sqlite3.Connection, *, table: str,
                first: str, last: str, order: str = 'date', symbols=None):
    """按日期或代碼串流原始列，重疊差異逐欄保留，時間資格另行判斷。"""
    if (table not in FIELDS or order not in ('date', 'symbol')
            or date.fromisoformat(first).isoformat() != first or date.fromisoformat(last).isoformat() != last or first > last):
        raise ValueError('invalid table or dates')
    fields = FIELDS[table]
    if symbols is not None:
        symbols = list(symbols)
        if order != 'symbol' or any(not isinstance(s, str) or not s for s in symbols):
            raise ValueError('symbol filtering requires symbol ordering')
        symbols = sorted(set(symbols))
    streams = []
    for name, db in (('historical', historical), ('recent', recent)):
        if db.execute('PRAGMA query_only').fetchone()[0] != 1:
            raise ValueError('read-only query required')
        columns = {row[1] for row in db.execute(f'PRAGMA table_info({table})')}
        available = 'available_date' if 'available_date' in columns else 'NULL'
        sort_columns = 'decision_date, stock_code' if order == 'date' else 'stock_code, decision_date'
        index_hint = ''
        if order == 'symbol':
            expected = f'sqlite_autoindex_{table}_1'
            indexes = {row[1] for row in db.execute(f'PRAGMA index_list({table})')}
            if expected in indexes:
                indexed_columns = [row[2] for row in db.execute(f'PRAGMA index_info({expected})')]
                if indexed_columns == ['stock_code', 'decision_date']:
                    index_hint = f' INDEXED BY {expected}'
        base = (f"SELECT decision_date, stock_code, source_version, observed_at, quality, {available}, "
                + ', '.join(fields) + f" FROM {table}{index_hint} WHERE ")
        if symbols is None:
            query = base + f"decision_date BETWEEN ? AND ? ORDER BY {sort_columns}"
            streams.append(_tag(db.execute(query, (first, last)), name, order))
        else:
            query = base + "stock_code=? AND decision_date BETWEEN ? AND ? ORDER BY decision_date"
            def filtered(connection=db, sql=query, source=name):
                for symbol in symbols:
                    yield from _tag(connection.execute(sql, (symbol, first, last)), source, order)
            streams.append(filtered())
    pending = None
    for key, source, values in heapq.merge(*streams):
        day, symbol = key if order == 'date' else (key[1], key[0])
        identity = (day, symbol)
        if pending is not None and pending['identity'] != identity:
            yield _finish(pending, fields)
            pending = None
        if pending is None:
            pending = {'identity': identity, 'sources': {}}
        if source in pending['sources']:
            raise ValueError('duplicate source identity')
        pending['sources'][source] = values
    if pending is not None:
        yield _finish(pending, fields)


def _finish(item, fields):
    sources = item['sources']
    values = {name: dict(zip(fields, row[4:], strict=True)) for name, row in sources.items()}
    merged = {}
    for field in fields:
        present = [v[field] for v in values.values() if v[field] is not None]
        merged[field] = {'value': present[0] if present and all(v == present[0] for v in present) else None,
                         'status': 'missing' if not present else 'equal' if len(present) > 1 and all(v == present[0] for v in present)
                         else 'single_source' if len(present) == 1 else 'conflict'}
    return {'date': item['identity'][0], 'symbol': item['identity'][1], 'fields': merged,
            'sources': {name: {'source_version': row[0], 'observed_at': row[1], 'quality': row[2],
                               'available_date': row[3], 'values': values[name]} for name, row in sources.items()},
            'tier': 'unqualified', 'formal_pit': False}


def v27_proxy_row(item, *, sessions, decision_at):
    """轉成 V27 法人研究輸入，所有時鐘取自原列與給定交易日曆。"""
    from scripts.research.v27_observed import clock
    taipei = timezone(timedelta(hours=8))
    if decision_at.utcoffset() is None or not sessions or list(sessions) != sorted(set(sessions)):
        raise ValueError('invalid clock or sessions')
    day = date.fromisoformat(item['date'])
    if day not in sessions or sessions.index(day) + 1 >= len(sessions):
        return None
    if len(item['sources']) != 1:
        return None
    source = next(iter(item['sources'].values()))
    if source['source_version'] not in PROXY_FLOW_VERSIONS or source['quality'] not in {'degraded', 'accepted', 'good', 'verified'}:
        return None
    try:
        observed = clock(source['observed_at'])
        next_session = sessions[sessions.index(day) + 1]
        available_day = date.fromisoformat(source['available_date']) if source['available_date'] else None
        # 日期精度無法證明當日哪個時間可用；有明示日期時最早延至隔日。
        available_floor = available_day + timedelta(days=1) if available_day else next_session
        known_at = max(observed, datetime.combine(max(next_session, available_floor), time.min, taipei))
        foreign = item['fields']['foreign_investor_net']
        trust = item['fields']['investment_trust_net']
        if (known_at > decision_at or any(x['status'] != 'single_source' or type(x['value']) is not int
                                          for x in (foreign, trust))):
            return None
    except (TypeError, ValueError, KeyError):
        return None
    return {'source_version': source['source_version'], 'quality': source['quality'],
            'foreign_investor_net': foreign['value'], 'investment_trust_net': trust['value'],
            'first_observed_at': observed.isoformat(), 'available_at': known_at.isoformat(),
            'available_date': available_day.isoformat() if available_day else next_session.isoformat(), 'tier': 'C_proxy_only',
            'formal_pit': False, 'promotion_eligible': False}


def main():
    import argparse
    import json
    from scripts.research.audit_historical_chip_clocks import DB as OLD
    from scripts.research.probe_chip_boundary_asof import RECENT as NEW
    parser = argparse.ArgumentParser(description='唯讀串流籌碼來源視圖')
    parser.add_argument('--table', choices=tuple(FIELDS), required=True)
    parser.add_argument('--first', default='2017-01-01')
    parser.add_argument('--last', default='2026-12-14')
    parser.add_argument('--order', choices=('date', 'symbol'), default='symbol',
                        help='symbol 使用代碼日期索引，date 按日期排序')
    args = parser.parse_args()
    with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
        for db in (old, recent):
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA temp_store=MEMORY')
        for row in joined_rows(old, recent, table=args.table, first=args.first, last=args.last, order=args.order):
            print(json.dumps(row, ensure_ascii=True, separators=(',', ':')))


if __name__ == '__main__':
    main()
