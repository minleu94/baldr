"""核對 2317 籌碼缺口與既存交易所事後事件原件。"""
from datetime import datetime
import hashlib
import json
from pathlib import Path

from scripts.research.audit_warmup_capital_terms import OFFICIAL

ROOT = Path(__file__).resolve().parents[2]
PROBE = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/nine-year-chip-four-samples-v2/probe.log'
PROBE_SHA = '895680cc8177390e8fe08365e542f9f35c4a823ce366521786985bd45d75c56e'


def main():
    probe_raw = PROBE.read_bytes()
    if hashlib.sha256(probe_raw).hexdigest() != PROBE_SHA:
        raise ValueError('probe hash mismatch')
    observed = json.loads(probe_raw)['results']['2317']
    raw_root = OFFICIAL.parent
    index_raw = (raw_root.parent / 'raw_index.jsonl').read_bytes()
    index = [json.loads(line) for line in index_raw.splitlines()]
    output = []
    for family, year, field, date_value in (
            ('twse.TWTAUU.capital_reduction_result', 2018, '恢復買賣日期', '107/10/26'),
            ('twse.TWTAWU.halt_resume', 2025, '暫停交易日期', '114/07/30')):
        relative = f'raw/{family}/year={year}/response.json'
        entries = [row for row in index if row.get('response_path') == relative]
        if len(entries) != 1 or entries[0].get('http_headers_used_as_publication_time') is not False:
            raise ValueError('invalid source lineage')
        entry = entries[0]
        raw = (raw_root / family / f'year={year}' / 'response.json').read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if entry.get('response_sha256') != 'sha256:' + digest:
            raise ValueError('source hash mismatch')
        captured = datetime.fromisoformat(entry['retrieved_at'])
        if captured.utcoffset() is None:
            raise ValueError('invalid source clock')
        doc = json.loads(raw)
        fields = doc['fields']
        symbol_field = '股票代號' if family.startswith('twse.TWTAUU') else '證券代號'
        rows = [dict(zip(fields, row, strict=True)) for row in doc['data']
                if row[fields.index(symbol_field)].strip() == '2317' and row[fields.index(field)] == date_value]
        if len(rows) != 1:
            raise ValueError('official event missing or ambiguous')
        output.append({'family': family, 'row': rows[0], 'observed_at': captured.isoformat(),
                       'source_sha256': digest, 'lineage_only': entry.get('lineage_only')})
    print(json.dumps({'symbol': '2317', 'missing_dates': {table: item['missing_dates'] for table, item in observed.items()},
                      'official_events': output, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False, 'limitations': ['官方年度報表於事後取得，不證明歷史可得或完整事件',
                      '2018 停買賣期間另依公告轉載佐證；不能因無法人列推定買賣超為零',
                      '信用資料可能有餘額變動，無列不代表無餘額']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
