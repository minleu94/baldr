"""Read-only matching of pending slots to already captured TPEx price evidence."""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import hashlib
import json
import math
import sqlite3

from scripts.research.audit_pending_price_presence import FOLDER, PRICE_DB
from scripts.research.probe_tpex_recovered_prices_asof import DAYS
from scripts.research.recovered_tpex_price_catalog import read_recovered
from scripts.research.v27_trial_registration import validate_pending


def main():
    raw = (FOLDER / 'report.json.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest() != json.loads((FOLDER / 'hashes.json').read_text())['outputs']['report.json.gz']:
        raise ValueError('report hash mismatch')
    doc = json.loads(gzip.decompress(raw))
    validate_pending(doc)
    slots = [row for row in doc['pending'] if row['horizon'] == 20 and row['model'] == 'lgbm']
    targets = defaultdict(list)
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for row in slots:
            for field in ('entry', 'scheduled_exit'):
                values = db.execute('SELECT "開盤價" FROM daily_prices WHERE "證券代號"=? AND "日期"=?',
                                    (row['symbol'], row[field].replace('-', ''))).fetchall()
                if len(values) > 1:
                    raise ValueError('duplicate price')
                try:
                    valid = bool(values and values[0][0] is not None and math.isfinite(float(values[0][0]))
                                 and float(values[0][0]) > 0)
                except (TypeError, ValueError):
                    valid = False
                if not valid:
                    targets[row[field]].append((row['symbol'], row['decision'], field))
    late = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    results, counts = {}, Counter()
    for day, keys in sorted(targets.items()):
        if day not in DAYS:
            counts['outside_fixed_nine_days'] += len(keys)
            continue
        symbols = sorted({symbol for symbol, _, _ in keys})
        old_cutoff = datetime.fromisoformat(max(decision for _, decision, _ in keys) + 'T21:20:00+08:00')
        before = read_recovered(day=day, symbols=symbols, known_at=old_cutoff)
        after = read_recovered(day=day, symbols=symbols, known_at=late)
        if before['rows']:
            raise ValueError('source unexpectedly available historically')
        recovered = sum(symbol in after['rows'] for symbol, _, _ in keys)
        conflict = sum(symbol in after['conflicts'] for symbol, _, _ in keys)
        counts['recovered_retrospective_slots'] += recovered
        counts['unresolved_in_catalog_slots'] += len(keys) - recovered
        counts['conflict_slots'] += conflict
        results[day] = {'slots': len(keys), 'unique_symbols': len(symbols), 'historical_readable': len(before['rows']),
                        'retrospective_recovered_slots': recovered, 'unresolved_slots': len(keys)-recovered}
    print(json.dumps({'slots': len(slots), 'missing_endpoint_slots': sum(map(len, targets.values())),
                      'counts': dict(counts), 'days': results, 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['retrospective official prices do not prove historical version or executable fills',
                                      'no outcome values replaced or performance computed',
                                      'only nine pre-existing captured TPEx dates checked']}))


if __name__ == '__main__':
    main()
