"""依固定缺價清冊擷取多個上櫃日報表，僅作隔離事後診斷。"""
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256
from scripts.research.capture_official_credit_gap import ROOT
from scripts.research.capture_tpex_20220504_prices import analyze

DAYS = ('2022-06-08', '2023-08-10', '2024-01-24', '2024-07-05', '2024-08-14',
        '2024-10-11', '2025-05-16', '2025-07-28')
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_tpex_missing_days_v1'
BASE = 'https://www.tpex.org.tw/web/stock/aftertrading/otc_quotes_no1430/stk_wn1430_result.php'


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--retry-20220608', action='store_true')
    args = parser.parse_args()
    days = ('2022-06-08',) if args.retry_20220608 else DAYS
    out = (ROOT / 'output/tasks/p0-ml-research-20261215/official_tpex_missing_days_retry_20220608_v1'
           if args.retry_20220608 else OUT)
    raw_audit = INPUT.read_bytes()
    if hashlib.sha256(raw_audit).hexdigest() != INPUT_SHA256:
        raise ValueError('missing-key source hash mismatch')
    keys = json.loads(raw_audit)['keys']
    out.mkdir(parents=True, exist_ok=False)
    reports = []
    for day in days:
        symbols = sorted({row['symbol'] for row in keys if row['day'] == day})
        if not symbols:
            raise ValueError('missing target candidates')
        d = date.fromisoformat(day)
        roc = f'{d.year - 1911:03d}/{d.month:02d}/{d.day:02d}'
        url = BASE + '?' + urlencode({'l': 'zh-tw', 'd': roc, 'se': 'AL', 's': '0,asc,0', 'o': 'json'})
        record = {'requested_date': day, 'url': url, 'requested_symbols': len(symbols)}
        try:
            request = Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
            with urlopen(request, timeout=30) as response:
                raw = response.read(5000001)
                record['observed_at_utc'] = datetime.now(timezone.utc).isoformat()
                if response.status != 200 or len(raw) > 5000000:
                    raise ValueError('invalid HTTP response')
            record['sha256'] = hashlib.sha256(raw).hexdigest()
            record['bytes'] = len(raw)
            record['file'] = day + '.json'
            (out / record['file']).write_bytes(raw)
            record['summary'] = analyze(json.loads(raw.decode('utf-8-sig')), symbols, day=day)
        except Exception as exc:
            record['error'] = type(exc).__name__ + ': ' + str(exc)[:120]
        reports.append(record)
        print(json.dumps(record, ensure_ascii=False), flush=True)
    receipt = {'reports': reports, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['事後取得不代表歷史版本或可成交', '只核對事先固定缺價鍵，不改正式資料庫']}
    (out / 'capture_receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf8')
    if any('error' in row for row in reports):
        raise ValueError('one or more captures failed; preserve receipt')


if __name__ == '__main__':
    main()
