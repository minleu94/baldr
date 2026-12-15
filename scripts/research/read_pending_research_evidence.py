"""Validate an immutable retrospective evidence bundle before reading it."""
from datetime import datetime
import gzip
import hashlib
import json
from pathlib import Path

from scripts.research.build_pending_research_evidence import DEST

MANIFEST_SHA = 'b412e2bce01739b2850369ec67b30186570113c61f49962aa25ee14ca2286554'


def read_bundle(folder: Path, *, manifest_sha256: str, asof: datetime) -> dict:
    if asof.utcoffset() is None:
        raise ValueError('asof timezone required')
    manifest_raw = (folder / 'manifest.json').read_bytes()
    if hashlib.sha256(manifest_raw).hexdigest() != manifest_sha256:
        raise ValueError('manifest hash mismatch')
    manifest = json.loads(manifest_raw)
    generated = datetime.fromisoformat(manifest['generated_at_utc'])
    if generated.utcoffset() is None:
        raise ValueError('invalid generation clock')
    if asof < generated:
        raise ValueError('bundle not yet generated')
    raw = (folder / 'evidence.json.gz').read_bytes()
    if len(raw) != manifest['bytes'] or hashlib.sha256(raw).hexdigest() != manifest['sha256']:
        raise ValueError('evidence hash mismatch')
    doc = json.loads(gzip.decompress(raw))
    if (doc.get('schema') != 'baldr.pending_research_evidence.v1'
            or doc.get('candidate_only') is not True or doc.get('formal_pit') is not False
            or doc.get('promotion_eligible') is not False or doc.get('counts') != manifest['counts']
            or doc.get('report_sha256') != manifest['report_sha256']
            or doc.get('generated_at_utc') != manifest['generated_at_utc']
            or len(doc['rows']) != manifest['counts']['slots']
            or any(row['outcome_status'] != 'pending' for row in doc['rows'])):
        raise ValueError('invalid evidence scope')
    for row in doc['rows']:
        sources = [item['retrospective_official_price'] for item in row['endpoints'].values()]
        sources.append(row['event_lead'])
        for item in sources:
            if item is not None:
                observed = datetime.fromisoformat(item['observed_at'])
                if observed.utcoffset() is None or observed > generated or observed > asof:
                    raise ValueError('source clock crosses bundle generation')
    return doc


def main():
    now = datetime.now().astimezone()
    doc = read_bundle(DEST, manifest_sha256=MANIFEST_SHA, asof=now)
    print(json.dumps({'counts': doc['counts'], 'generated_at_utc': doc['generated_at_utc'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}))


if __name__ == '__main__':
    main()
