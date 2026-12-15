"""唯讀查找既有固定公司行動包是否覆蓋暖機缺價的換股線索。"""
from __future__ import annotations

import json
import hashlib
from pathlib import Path

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned

WINDOWS = (('3481', '2022-09-01', '2022-10-31'), ('3481', '2023-08-01', '2023-09-30'),
           ('2317', '2018-10-01', '2018-11-30'),
           ('6415', '2022-06-01', '2022-08-01'), ('8249', '2024-09-01', '2024-11-30'),
           ('8103', '2025-11-01', '2025-12-31'), ('6919', '2025-07-01', '2025-08-01'),
           ('5314', '2025-03-01', '2025-04-30'), ('6949', '2026-08-01', '2026-09-30'))
OFFICIAL = Path('F:/Min/Python/Project/FA_Data/output/release_v4/official_market_events/runs/'
                'official-market-events-7f720e66aa7a1001a2b8f014/raw/twse.TWTAUU.capital_reduction_result')


def main():
    data = read_pinned(DATA / 'twse_tpex_corp_actions_2017_202611.json.gz', PINS['actions'])
    result = []
    for symbol, start, end in WINDOWS:
        rows = [row for row in data['events'] if str(row.get('symbol')) == symbol
                and start <= str(row.get('event_date', '')) <= end]
        result.append({'symbol': symbol, 'start': start, 'end': end, 'rows': rows})
    official = []
    index_path = OFFICIAL.parent.parent / 'raw_index.jsonl'
    index_raw = index_path.read_bytes()
    indexed = [json.loads(line) for line in index_raw.splitlines()]
    for year, symbol, date in ((2018, '2317', '107/10/26'), (2022, '3481', '111/10/11'), (2023, '3481', '112/08/28'),
                               (2024, '8249', '113/10/21'), (2025, '8103', '114/12/08')):
        raw = (OFFICIAL / f'year={year}' / 'response.json').read_bytes()
        path = f'raw/twse.TWTAUU.capital_reduction_result/year={year}/response.json'
        provenance = [item for item in indexed if item.get('response_path') == path]
        if (len(provenance) != 1 or provenance[0].get('response_sha256') != 'sha256:' + hashlib.sha256(raw).hexdigest()
                or provenance[0].get('http_headers_used_as_publication_time') is not False):
            raise ValueError('raw lineage mismatch')
        response = json.loads(raw)
        fields = response['fields']
        rows = [dict(zip(fields, row, strict=True)) for row in response['data']
                if row[fields.index('股票代號')] == symbol and row[fields.index('恢復買賣日期')] == date]
        if len(rows) != 1:
            raise ValueError('official response missing or ambiguous row')
        official.append({'year': year, 'symbol': symbol, 'response_sha256': hashlib.sha256(raw).hexdigest(),
                         'retrieved_at': provenance[0]['retrieved_at'],
                         'lineage_only': provenance[0].get('lineage_only', False),
                         'source_url': provenance[0]['source_url'],
                         'fields': fields, 'row': rows[0]})
    print(json.dumps({'source_sha256': PINS['actions'], 'windows': result, 'official_raw_rows': official,
                      'raw_index_sha256': hashlib.sha256(index_raw).hexdigest(),
                      'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['封存列不證明公告首版、可得時間、完整來源或實際現金支付',
                                      '僅查指定事件日期，不推定其他日期沒有公司行動']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
