"""Conservatively read retained TWSE 2887/2888 halt/resume rows by capture time."""
from datetime import datetime, timedelta, timezone
import hashlib
import json

from ml_module.research_tradability_events import TradingEvent, observed_status
from scripts.research.audit_warmup_capital_terms import OFFICIAL

INDEX_SHA = '28b0d4c4f1b446fb442e3275b3e13c8d6b4a9a979cced32cae407856b6bbac09'
SOURCE_SHA = 'c697fea9420f7235ebd2859b7f6dee1fb5358081a35da0f79bb082cf392f1d49'
FAMILY = 'twse.TWTAWU.halt_resume'
TAIPEI = timezone(timedelta(hours=8))


def read_events(symbol: str, asof: datetime) -> list[TradingEvent]:
    if symbol not in {'2887', '2888'} or asof.utcoffset() is None:
        raise ValueError('unsupported symbol or asof')
    root = OFFICIAL.parent
    index_raw = (root.parent / 'raw_index.jsonl').read_bytes()
    if hashlib.sha256(index_raw).hexdigest() != INDEX_SHA:
        raise ValueError('source index hash mismatch')
    path = f'raw/{FAMILY}/year=2024/response.json'
    entries = [row for row in map(json.loads, index_raw.splitlines()) if row.get('response_path') == path]
    if (len(entries) != 1 or entries[0].get('response_sha256') != 'sha256:' + SOURCE_SHA
            or entries[0].get('http_headers_used_as_publication_time') is not False):
        raise ValueError('source lineage mismatch')
    observed = datetime.fromisoformat(entries[0]['retrieved_at'])
    if observed.utcoffset() is None:
        raise ValueError('invalid source clock')
    if asof < observed:
        return []
    raw = (root / FAMILY / 'year=2024' / 'response.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError('source hash mismatch')
    doc = json.loads(raw)
    fields = doc['fields']
    rows = [dict(zip(fields, row, strict=True)) for row in doc['data']
            if str(row[fields.index('證券代號')]).strip() == symbol
            and row[fields.index('暫停交易日期')] == '113/08/22']
    if len(rows) != 1:
        raise ValueError('missing or ambiguous event')
    row = rows[0]
    if (row['暫停交易時間'] != '8:00' or row['恢復交易日期'] != '113/08/23'
            or row['恢復交易時間'] != '8:00'):
        raise ValueError('unexpected event times')
    return [TradingEvent(symbol, 'TWSE', 'halt', datetime(2024, 8, 22, 8, tzinfo=TAIPEI), observed, SOURCE_SHA),
            TradingEvent(symbol, 'TWSE', 'resume', datetime(2024, 8, 23, 8, tzinfo=TAIPEI), observed, SOURCE_SHA)]


def main():
    before = datetime(2024, 8, 22, 9, tzinfo=TAIPEI)
    after = datetime.now(timezone.utc)
    out = {}
    for symbol in ('2887', '2888'):
        early = read_events(symbol, before)
        later = read_events(symbol, after)
        out[symbol] = {'before_count': len(early), 'after_count': len(later),
                       'historical_status': observed_status(symbol, 'TWSE', before, early),
                       'current_status': observed_status(symbol, 'TWSE', after, later),
                       'source_available_at': later[0].available_at.isoformat()}
    print(json.dumps({'events': out, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['annual source captured retrospectively',
                                      'resume does not prove execution or current tradability']}))


if __name__ == '__main__':
    main()
