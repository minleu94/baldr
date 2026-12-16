"""只對前批缺失的三日各重試一次，保留原始失敗記錄。"""
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from scripts.research.capture_tpex_20220120_window import OUT, BASE, validate

PIN = '4a91f8b9702a405ddd59be8ec61d150be68115ae2b1fda051fa2c622b9c12b49'
RETRY = OUT.parent / 'tpex_flow_20220120_window_retry_v1'


def main():
    raw = (OUT / 'manifest.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('original manifest changed')
    previous = json.loads(raw)
    missing = [row['day'] for row in previous['results'] if row['status'] == 'failed']
    if missing != ['2021-12-21', '2021-12-23', '2021-12-27']:
        raise ValueError('unexpected retry scope')
    RETRY.mkdir(parents=True, exist_ok=False)
    results = []
    for day in missing:
        d = date.fromisoformat(day)
        url = BASE + '?' + urlencode({'l': 'zh-tw', 'o': 'json',
                                     'd': f'{d.year - 1911}/{d.month:02}/{d.day:02}', 'se': 'AL'})
        try:
            with urlopen(Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'}), timeout=20) as response:
                raw = response.read(12_000_001)
                observed = datetime.now(timezone.utc).isoformat()
                if len(raw) > 12_000_000:
                    raise ValueError('response too large')
                rows = validate(json.loads(raw.decode('utf-8-sig')), day)
                path = RETRY / (day + '.json.gz')
                with path.open('xb') as saved, gzip.GzipFile(fileobj=saved, mode='wb', mtime=0) as zipped:
                    zipped.write(raw)
                results.append({'day': day, 'status': 'captured', 'source_url': url,
                                'http_status': response.status, 'observed_at_utc': observed,
                                'raw_sha256': hashlib.sha256(raw).hexdigest(), 'raw_bytes': len(raw),
                                'compressed_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                'compressed_bytes': path.stat().st_size, 'rows': len(rows)})
        except Exception as exc:
            results.append({'day': day, 'status': 'failed', 'error_class': type(exc).__name__,
                            'failure_observed_at_utc': datetime.now(timezone.utc).isoformat()})
    manifest = {'original_manifest_sha256': PIN, 'results': results, 'candidate_only': True,
                'formal_pit': False, 'training_authorized': False}
    path = RETRY / 'manifest.json'
    with path.open('x', encoding='utf8') as saved:
        json.dump(manifest, saved, ensure_ascii=False, sort_keys=True, indent=2)
    print(json.dumps({'manifest_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                      'counts': {status: sum(row['status'] == status for row in results)
                                 for status in ('captured', 'failed')}}, sort_keys=True))


if __name__ == '__main__':
    main()
