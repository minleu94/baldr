"""Attach verified, retrospectively observed halt rows to frozen pending slots."""
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json

from scripts.research.build_pending_research_evidence import DEST as BASE, ROOT
from scripts.research.read_pending_research_evidence import MANIFEST_SHA, read_bundle
from scripts.research.read_20240822_halt_asof import read_events

DEST = ROOT / 'output/tasks/p0-ml-research-20261215/pending_20240822_halt_overlay_v1'


def attach(rows, events):
    result = []
    for row in rows:
        symbol = row['slot']['symbol']
        if symbol not in events:
            continue
        halts = [event for event in events[symbol] if event.kind == 'halt']
        if len(halts) != 1:
            raise ValueError('missing or ambiguous halt')
        event = halts[0]
        for endpoint, item in row['endpoints'].items():
            if item['day'] == event.effective_at.date().isoformat() and item['current_db_open'] == 'missing_or_invalid':
                result.append({'slot': row['slot'], 'endpoint': endpoint, 'kind': 'halt_candidate',
                               'event_effective_at': event.effective_at.isoformat(),
                               'source_observed_at': event.available_at.isoformat(),
                               'source_sha256': event.evidence_id, 'outcome_status': 'pending'})
    return result


def main():
    now = datetime.now(timezone.utc)
    base = read_bundle(BASE, manifest_sha256=MANIFEST_SHA, asof=now)
    events = {symbol: read_events(symbol, now) for symbol in ('2887', '2888')}
    rows = attach(base['rows'], events)
    if not rows:
        raise ValueError('no matched missing slots')
    counts = Counter(f"{row['slot']['symbol']}:{row['endpoint']}" for row in rows)
    doc = {'schema': 'baldr.pending_halt_overlay.v1', 'base_manifest_sha256': MANIFEST_SHA,
           'generated_at_utc': now.isoformat(), 'rows': rows, 'counts': dict(counts),
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['annual events observed retrospectively', 'no actual fills or returns',
                           'resume event alone does not prove tradability']}
    if DEST.exists():
        raise FileExistsError('destination exists')
    DEST.mkdir(parents=True, exist_ok=False)
    packed = gzip.compress(json.dumps(doc, sort_keys=True, separators=(',', ':')).encode(), mtime=0)
    with (DEST / 'overlay.json.gz').open('xb') as stream:
        stream.write(packed)
    manifest = {'sha256': hashlib.sha256(packed).hexdigest(), 'bytes': len(packed), 'count': len(rows),
                'counts': dict(counts), 'generated_at_utc': now.isoformat(),
                'base_manifest_sha256': MANIFEST_SHA, 'candidate_only': True,
                'formal_pit': False, 'promotion_eligible': False}
    with (DEST / 'manifest.json').open('x', encoding='utf8') as stream:
        json.dump(manifest, stream, indent=2)
    print(json.dumps(manifest))


if __name__ == '__main__':
    main()
