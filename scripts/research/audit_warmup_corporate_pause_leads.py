"""比對缺價鍵與事後找到的換股停止買賣線索；不授予 PIT 或生成績效。"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/warmup-missing-recovery-v1/audit.log'
INPUT_SHA256 = 'a2e65a4f115b397344dc369aaf2fdd9ff307f17edda67592c25bd96ba8aa0881'

# 以下是事後網頁閱讀所得候選，不視為已保存的原始公告或同時點可得資料。
LEADS = (
    {'symbol': '3481', 'start': '2022-09-29', 'end': '2022-10-07', 'kind': 'capital_reduction',
     'url': 'https://www.yuanta.com.tw/eYuanta/Securities/News/GetAPItem?Type=StockTodayNews&id=202209280101039'},
    {'symbol': '3481', 'start': '2023-08-17', 'end': '2023-08-25', 'kind': 'capital_reduction',
     'url': 'https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=08848423-0af5-4385-a2fb-3794616931d3'},
    {'symbol': '6415', 'start': '2022-07-06', 'end': '2022-07-12', 'kind': 'denomination_change',
     'url': 'https://www.cna.com.tw/news/afe/202206210327.aspx'},
    {'symbol': '8249', 'start': '2024-10-09', 'end': '2024-10-18', 'kind': 'capital_reduction',
     'url': 'https://m.esunsec.com.tw/news/instant-detail.aspx?id=%7B4DA2264F-D465-4916-8046-2B0E5379F239%7D'},
    {'symbol': '6949', 'start': '2026-08-27', 'end': '2026-09-04', 'kind': 'denomination_change',
     'url': 'https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=0ba183d6-61c4-4032-b575-ffd0be1f7de7'},
    {'symbol': '6919', 'start': '2025-07-14', 'end': '2025-07-20', 'kind': 'denomination_change',
     'url': 'https://www.moneydj.com/KMDJ/News/NewsViewer.aspx?a=5e1f109f-c4fe-4243-a6e4-5f784f79d651'},
    {'symbol': '8103', 'start': '2025-11-27', 'end': '2025-12-05', 'kind': 'capital_reduction',
     'url': 'https://www.moneydj.com/KMDJ/News/NewsViewer.aspx?a=395ec1fc-3873-45e6-a911-4c9d1733ece8'},
    {'symbol': '5314', 'start': '2025-03-20', 'end': '2025-03-28', 'kind': 'denomination_change',
     'url': 'https://www.yuanta.com.tw/eYuanta/Securities/News/GetAPItem?Type=StockTodayNews&id=202503050140344'},
    {'symbol': '5314', 'start': '2025-08-12', 'end': '2025-08-12', 'kind': 'trading_halt',
     'url': 'https://www.moneydj.com/kmdj/news/newsviewer.aspx?a=d0341158-fe45-4704-8b34-2973172f9851'},
    {'symbol': '5314', 'start': '2025-10-14', 'end': '2025-10-14', 'kind': 'trading_halt',
     'url': 'https://money.udn.com/money/amp/story/5607/9067878'},
    {'symbol': '5314', 'start': '2025-12-08', 'end': '2025-12-08', 'kind': 'trading_halt',
     'url': 'https://money.udn.com/money/story/5607/9185521?from=edn_search_result'},
    {'symbol': '5478', 'start': '2023-12-21', 'end': '2023-12-21', 'kind': 'trading_halt',
     'url': 'https://gfe-desktop.cnyes.com/news/id/5415896'},
    {'symbol': '3037', 'start': '2022-02-22', 'end': '2022-02-22', 'kind': 'trading_halt',
     'url': 'https://investoredu.twse.com.tw/FileSystem/FileUpload/fa4214cf-f5f9-4d6f-898a-e9cf0946c588.pdf'},
)


def match(keys, leads=LEADS):
    matched = []
    seen = set()
    for row in keys:
        key = (row['day'], row['symbol'])
        if key in seen:
            raise ValueError('duplicate missing key')
        seen.add(key)
        choices = [lead for lead in leads if lead['symbol'] == row['symbol'] and lead['start'] <= row['day'] <= lead['end']]
        if len(choices) > 1:
            raise ValueError('ambiguous leads')
        if choices:
            matched.append({'day': row['day'], 'symbol': row['symbol'], 'roles': row['roles'],
                            'kind': choices[0]['kind'], 'source_url': choices[0]['url']})
    return matched


def main():
    raw = INPUT.read_bytes()
    if hashlib.sha256(raw).hexdigest() != INPUT_SHA256:
        raise ValueError('source audit hash mismatch')
    data = json.loads(raw)
    if (data.get('candidate_only') is not True or data.get('formal_pit') is not False
            or len(data['keys']) != data['unique_keys']):
        raise ValueError('invalid audit scope')
    matches = match(data['keys'])
    print(json.dumps({'total_keys': data['unique_keys'], 'matched_keys': len(matches),
                      'by_symbol': dict(Counter(row['symbol'] for row in matches)), 'matches': matches,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後第三方轉載線索，尚未保存並驗證原始公告與歷史取得時鐘',
                                      '停止買賣不處理股數、現金、除權及股東權益，不能直接用舊價接續',
                                      '線索比對不能證明其他日期或全部母體完整']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
