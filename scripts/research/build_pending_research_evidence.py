"""Build an immutable evidence index for frozen multi-horizon pending slots.

This index is retrospective and never supplies execution prices to a backtest.
"""
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path
import sqlite3

from scripts.research.audit_pending_price_presence import FOLDER, PRICE_DB, ROOT
from scripts.research.probe_tpex_recovered_prices_asof import DAYS
from scripts.research.recovered_tpex_price_catalog import read_recovered
from scripts.research.read_5314_official_notice import OUT as NOTICE_OUT, RECEIPT_SHA as NOTICE_SHA, read_notice
from scripts.research.v27_trial_registration import validate_pending

DEST = ROOT / 'output/tasks/p0-ml-research-20261215/pending_research_evidence_v1'


def assemble(slots, presence, source_rows, action):
    """Bind only explicit as-of source rows; absent/conflicting sources stay pending."""
    result = []
    for slot in slots:
        endpoints = {}
        for name in ('entry', 'scheduled_exit'):
            key = (slot['symbol'], slot[name])
            status = presence[key]
            evidence = source_rows.get(key)
            endpoints[name] = {'day': slot[name], 'current_db_open': status,
                               'retrospective_official_price': evidence}
        action_evidence = None
        if (slot['symbol'] == '5314' and action is not None
                and action['terms']['pause_start'] <= slot['scheduled_exit'] <= action['terms']['pause_end']):
            action_evidence = {'kind': 'share_exchange_pause', 'observed_at': action['observed_at'],
                               'body_sha256': action['body_sha256'], 'terms': action['terms']}
        result.append({'slot': slot, 'endpoints': endpoints, 'event_lead': action_evidence,
                       'outcome_status': 'pending', 'reason': 'price_presence_is_not_execution_or_settlement'})
    return result


def main():
    raw = (FOLDER / 'report.json.gz').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != json.loads((FOLDER / 'hashes.json').read_text())['outputs']['report.json.gz']:
        raise ValueError('report hash mismatch')
    report = json.loads(gzip.decompress(raw))
    validate_pending(report)
    slots = report['pending']
    keys = {(row['symbol'], row[name]) for row in slots for name in ('entry', 'scheduled_exit')}
    presence = {}
    with sqlite3.connect(PRICE_DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        for symbol, day in sorted(keys):
            rows = db.execute('SELECT "開盤價" FROM daily_prices WHERE "證券代號"=? AND "日期"=?',
                              (symbol, day.replace('-', ''))).fetchall()
            if len(rows) > 1:
                raise ValueError('duplicate price')
            try:
                valid = bool(rows and rows[0][0] is not None and math.isfinite(float(rows[0][0]))
                             and float(rows[0][0]) > 0)
            except (TypeError, ValueError):
                valid = False
            presence[(symbol, day)] = 'positive' if valid else 'missing_or_invalid'
    grouped = defaultdict(set)
    for symbol, day in keys:
        if day in DAYS and presence[(symbol, day)] != 'positive':
            grouped[day].add(symbol)
    now = datetime.now(timezone.utc)
    sources = {}
    for day, symbols in sorted(grouped.items()):
        data = read_recovered(day=day, symbols=sorted(symbols), known_at=now)
        for symbol, item in data['rows'].items():
            sources[(symbol, day)] = item
    action = read_notice(NOTICE_OUT, receipt_sha256=NOTICE_SHA, asof=now)
    rows = assemble(slots, presence, sources, action)
    counts = Counter()
    for row in rows:
        counts['slots'] += 1
        counts['slots_with_official_quote'] += int(any(item['retrospective_official_price'] is not None
                                                      for item in row['endpoints'].values()))
        counts['slots_with_5314_exchange'] += int(row['event_lead'] is not None)
        counts['pending'] += int(row['outcome_status'] == 'pending')
    document = {'schema': 'baldr.pending_research_evidence.v1', 'report_sha256': digest,
                'generated_at_utc': now.isoformat(), 'counts': dict(counts), 'rows': rows,
                'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                'limitations': ['retrospective sources are never backdated', 'no execution or actual returns',
                                'source calendar, benchmarks, actions and universe remain incomplete']}
    if DEST.exists():
        raise FileExistsError('destination already exists')
    DEST.mkdir(parents=True, exist_ok=False)
    packed = gzip.compress(json.dumps(document, sort_keys=True, separators=(',', ':')).encode('utf8'), mtime=0)
    with (DEST / 'evidence.json.gz').open('xb') as stream:
        stream.write(packed)
    manifest = {'sha256': hashlib.sha256(packed).hexdigest(), 'bytes': len(packed),
                'report_sha256': digest, 'counts': dict(counts), 'generated_at_utc': now.isoformat(),
                'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
    with (DEST / 'manifest.json').open('x', encoding='utf8') as stream:
        json.dump(manifest, stream, indent=2)
    print(json.dumps(manifest))


if __name__ == '__main__':
    main()
