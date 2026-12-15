"""Match frozen pending price gaps against previously recorded event leads."""
from collections import Counter
from datetime import datetime
import gzip
import hashlib
import json
import math
import sqlite3

from scripts.research.audit_pending_price_presence import FOLDER, PRICE_DB
from scripts.research.audit_warmup_corporate_pause_leads import LEADS
from scripts.research.audit_official_split_references import TPEX_DIR, TPEX_SHA
from scripts.research.read_5314_split_asof import read_terms
from scripts.research.v27_trial_registration import validate_pending


def main():
    raw = (FOLDER / 'report.json.gz').read_bytes()
    if hashlib.sha256(raw).hexdigest() != json.loads((FOLDER / 'hashes.json').read_text())['outputs']['report.json.gz']:
        raise ValueError('report hash mismatch')
    doc = json.loads(gzip.decompress(raw))
    validate_pending(doc)
    slots = [row for row in doc['pending'] if row['horizon'] == 20 and row['model'] == 'lgbm']
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    official = read_terms(TPEX_DIR, archive_sha256=TPEX_SHA, asof=after)
    if official is None:
        raise ValueError('official source unavailable')
    relevant = [row['decision'] for row in slots if row['symbol'] == '5314']
    if relevant:
        latest = datetime.fromisoformat(max(relevant) + 'T21:20:00+08:00')
        if read_terms(TPEX_DIR, archive_sha256=TPEX_SHA, asof=latest) is not None:
            raise ValueError('unexpected retrospective source clock')
    counts, matches, no_lead = Counter(), [], 0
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
                if valid:
                    continue
                hits = [lead for lead in LEADS if lead['symbol'] == row['symbol']
                        and lead['start'] <= row[field] <= lead['end']]
                if len(hits) > 1:
                    raise ValueError('ambiguous lead')
                if not hits:
                    no_lead += 1
                    continue
                lead = hits[0]
                hit = {'symbol': row['symbol'], 'decision': row['decision'], 'endpoint': field, 'day': row[field],
                       'kind': lead['kind'], 'lead_url': lead['url'], 'official_5314_terms_match': False}
                if row['symbol'] == '5314':
                    if not official['pause_start'] <= row[field] < official['resume_date']:
                        raise ValueError('official pause mismatch')
                    hit['official_5314_terms_match'] = True
                    hit['official_archive_known_from'] = official['archive_known_from']
                    hit['official_source_sha256'] = official['source_sha256']
                counts[row['symbol']] += 1
                matches.append(hit)
    print(json.dumps({'slots': len(slots), 'lead_matches': len(matches), 'no_recorded_lead': no_lead,
                      'by_symbol': dict(counts), 'matches': matches,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['most leads are retrospective third-party references, not verified raw notices',
                                      '5314 raw source observed only in 2026, not at decision time',
                                      'no conclusion for unmatched slots or actual execution']}, ensure_ascii=True))


if __name__ == '__main__':
    main()
