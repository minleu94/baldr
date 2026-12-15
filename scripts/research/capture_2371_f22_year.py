"""擷取 2371 的 2024 年 F22 搜尋原件，僅供事後版本查核。"""
from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path

from scripts.harvest_mops_monthly_revenue_events import fetch_ezsearch_window

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/mops-f22-2371-year-2024-v1'


def summarize(doc):
    rows = doc.get('data')
    if not isinstance(rows, list) or any(row.get('COMPANY_ID') != '2371' for row in rows):
        raise ValueError('公司搜尋結果不符')
    by_subject = Counter(str(row.get('SUBJECT', '')).strip() for row in rows)
    june = [{'date': row.get('CDATE'), 'time': row.get('CTIME'), 'subject': row.get('SUBJECT'),
             'link': row.get('HYPERLINK')} for row in rows if '113年6月' in str(row.get('SUBJECT', ''))]
    return {'rows': len(rows), 'status': doc.get('status'), 'subject_counts': dict(by_subject),
            'june_subject_rows': june, 'possible_row_limit': len(rows) >= 1000}


def main():
    OUT.mkdir(parents=True, exist_ok=False)
    started = datetime.now(timezone.utc)
    status, raw, doc = fetch_ezsearch_window('sii', date(2024, 1, 1), date(2024, 12, 31), company_id='2371')
    observed = datetime.now(timezone.utc)
    if status != 200:
        raise ValueError('HTTP 查詢失敗')
    result = summarize(doc)
    with (OUT / 'source.json').open('xb') as file:
        file.write(raw)
    receipt = {'symbol': '2371', 'year': 2024, 'radio_cm': '2', 'item': 'F22', 'http_status': status,
               'started_at_utc': started.isoformat(), 'observed_at_utc': observed.isoformat(),
               'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
               'result': result, 'formal_database_written': False, 'model_trained': False,
               'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
               'limitations': ['事後查詢不證明公告事件或版本清單完整',
                               'F22 詳頁可能顯示目前版本，事件日期不證明目前數值當時已存在',
                               '沒有向歷史日期回填數值或訓練']}
    with (OUT / 'receipt.json').open('x', encoding='utf8') as file:
        json.dump(receipt, file, ensure_ascii=False, sort_keys=True)
    print(json.dumps(receipt, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
