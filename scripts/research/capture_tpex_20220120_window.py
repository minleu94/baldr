"""一次保存 2022-01-20 研究窗口的上櫃法人官方事後原件。"""
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from scripts.research.capture_tpex_20220119_flow import OUT as PRIOR, BASE
from scripts.research.compare_flow_period_candidates import read_gzip

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/tpex_flow_20220120_window_v1'
CANDIDATE = ROOT / 'output/tasks/p0-ml-research-20261215/t86_period_candidates/tpex-2022-v1.json.gz'
PIN = '89fe67e3e26517539d187ed54d73fa923454fd227437cb3793a06f8eb4e97ecc'
PRIOR_SHA = 'f8bfe7f546f7e48b85d56fae86818fd5d92d3e6cdd71c158a3e25bc1849317a4'
PRIOR_RECEIPT_SHA = 'd427d8627c129399583784516aa91d553651198601f492431ce9c3f5014f662f'


def validate(payload, day):
    if payload.get('date') != day.replace('-', '') or str(payload.get('stat', '')).lower() != 'ok':
        raise ValueError('unexpected date or status')
    tables = [table for table in payload.get('tables', []) if isinstance(table, dict)
              and isinstance(table.get('data'), list) and table['data']
              and all(isinstance(row, list) and len(row) >= 24 for row in table['data'])]
    if len(tables) != 1:
        raise ValueError('unexpected table')
    fields = tables[0].get('fields')
    if not isinstance(fields, list) or len(fields) < 24 or fields[0] != '代號' or fields[10] != '買賣超股數' or fields[13] != '買賣超股數':
        raise ValueError('unexpected field order')
    rows = tables[0]['data']
    symbols = [str(row[0]).strip() for row in rows]
    if any(not symbol for symbol in symbols) or len(symbols) != len(set(symbols)):
        raise ValueError('invalid or duplicate code')
    return rows


def main():
    candidate = read_gzip(CANDIDATE, PIN)
    days = [item for item in candidate['days'] if item['decision_at'].startswith('2022-01-20T')]
    if len(days) != 1 or len(days[0]['window']) != 21 or len(set(days[0]['window'])) != 21:
        raise ValueError('invalid window')
    window = days[0]['window']
    receipt_raw = (PRIOR / 'receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != PRIOR_RECEIPT_SHA:
        raise ValueError('prior receipt changed')
    prior_receipt = json.loads(receipt_raw)
    prior_raw = (PRIOR / 'tpex_20220119.json').read_bytes()
    if hashlib.sha256(prior_raw).hexdigest() != PRIOR_SHA or prior_receipt['sha256'] != PRIOR_SHA:
        raise ValueError('prior raw changed')
    validate(json.loads(prior_raw.decode('utf-8-sig')), '2022-01-19')
    OUT.mkdir(parents=True, exist_ok=False)
    results = []
    for day in window:
        if day == '2022-01-19':
            results.append({'day': day, 'status': 'reused', 'raw_sha256': PRIOR_SHA,
                            'observed_at_utc': prior_receipt['observed_at_utc'],
                            'path': str(PRIOR / 'tpex_20220119.json')})
            continue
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
                path = OUT / (day + '.json.gz')
                with path.open('xb') as saved, gzip.GzipFile(fileobj=saved, mode='wb', mtime=0) as zipped:
                    zipped.write(raw)
                results.append({'day': day, 'status': 'captured', 'source_url': url,
                                'http_status': response.status, 'observed_at_utc': observed,
                                'raw_sha256': hashlib.sha256(raw).hexdigest(), 'raw_bytes': len(raw),
                                'compressed_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                'compressed_bytes': path.stat().st_size, 'rows': len(rows), 'path': str(path)})
        except Exception as exc:
            results.append({'day': day, 'status': 'failed', 'error_class': type(exc).__name__,
                            'failure_observed_at_utc': datetime.now(timezone.utc).isoformat()})
        time.sleep(0.5)
    manifest = {'decision_day': '2022-01-20', 'window': window, 'results': results,
                'candidate_sha256': PIN, 'candidate_only': True, 'formal_pit': False,
                'training_authorized': False, 'promotion_eligible': False,
                'limitation': '事後取得官方報表；不證當年首版、身分連續或資料用途授權'}
    path = OUT / 'manifest.json'
    with path.open('x', encoding='utf8') as saved:
        json.dump(manifest, saved, ensure_ascii=False, sort_keys=True, indent=2)
    print(json.dumps({'manifest': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                      'counts': {status: sum(r['status'] == status for r in results)
                                 for status in ('captured', 'reused', 'failed')},
                      'compressed_bytes': sum(r.get('compressed_bytes', 0) for r in results)}, sort_keys=True))


if __name__ == '__main__':
    main()
