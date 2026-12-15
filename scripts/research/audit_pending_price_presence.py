"""Read-only current database presence check for frozen pending H20 slots."""
from collections import Counter
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[2]
FOLDER = ROOT / 'output/tasks/colab-warmup-horizon-pending-20261216/evidence/warmup-horizon-pending-v1'
PRICE_DB = Path('F:/Min/Python/Project/FA_Data/sqlite/twstock.db')


def main():
    raw = (FOLDER / 'report.json.gz').read_bytes()
    hashes = json.loads((FOLDER / 'hashes.json').read_text())
    if hashlib.sha256(raw).hexdigest() != hashes['outputs']['report.json.gz']:
        raise ValueError('report hash mismatch')
    doc = json.loads(gzip.decompress(raw))
    from scripts.research.v27_trial_registration import validate_pending
    validate_pending(doc)
    slots = [item for item in doc['pending'] if item['horizon'] == 20 and item['model'] == 'lgbm']
    if not slots:
        raise ValueError('no selected pending slots')
    counts, examples, missing_days, missing_details = Counter(), [], Counter(), Counter()
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for item in slots:
            states = []
            for field in ('entry', 'scheduled_exit'):
                rows = db.execute('SELECT "開盤價", "收盤價", "成交股數" FROM daily_prices WHERE "證券代號" = ? AND "日期" = ?',
                                  (item['symbol'], item[field].replace('-', ''))).fetchall()
                if len(rows) > 1:
                    raise ValueError('duplicate price rows')
                try:
                    value = float(rows[0][0]) if rows else None
                    state = 'positive_open' if value is not None and math.isfinite(value) and value > 0 else 'missing_or_invalid'
                except (TypeError, ValueError):
                    state = 'missing_or_invalid'
                if state == 'missing_or_invalid':
                    if not rows:
                        missing_details[field + ':no_database_row'] += 1
                    else:
                        missing_details[field + ':database_row_bad_open'] += 1
                        try:
                            if rows[0][1] is not None and math.isfinite(float(rows[0][1])) and float(rows[0][1]) > 0:
                                missing_details[field + ':bad_open_positive_close'] += 1
                        except (TypeError, ValueError):
                            pass
                states.append(state)
            key = '/'.join(states)
            counts[key] += 1
            for field, state in zip(('entry', 'scheduled_exit'), states, strict=True):
                if state == 'missing_or_invalid':
                    missing_days[item[field]] += 1
            if len(examples) < 8:
                examples.append({'decision': item['decision'], 'symbol': item['symbol'],
                                 'entry': item['entry'], 'scheduled_exit': item['scheduled_exit'],
                                 'entry_status': states[0], 'exit_status': states[1]})
        whole_market_gaps = []
        for day, affected in sorted(missing_days.items()):
            count = db.execute('SELECT count(*) FROM daily_prices WHERE "日期" = ?', (day.replace('-', ''),)).fetchone()[0]
            if count == 0:
                whole_market_gaps.append({'day': day, 'pending_slots': affected})
    print(json.dumps({'scope': 'h20_lgbm_selected_pending_slots', 'slots': len(slots), 'counts': dict(counts),
                      'missing_details': dict(missing_details),
                      'whole_market_missing_dates': whole_market_gaps,
                      'examples': examples, 'report_sha256': hashlib.sha256(raw).hexdigest(),
                      'limitations': ['current database presence only; not historical source version',
                                      'positive open does not prove executable trade',
                                      'benchmark and corporate actions not verified',
                                      'no missing outcomes are replaced'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}))


if __name__ == '__main__':
    main()
