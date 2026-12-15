"""按實際擷取時鐘讀取 TPEx 停復交易官方原始列。"""
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

from ml_module.research_tradability_events import TradingEvent, observed_status

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/ml_arena_tpex_halt_resume_history_20261109_v2'
ARCHIVE_SHA = '6ada0b56e09b53d777d432951fdc62acc7279119cd40b368721e1d0a60e202db'
RECEIPT_SHA = 'e079c5f9a0d92edd9f15db0c71c4760138e90e7c57e934e40c21f736373e50a9'
TAIPEI = timezone(timedelta(hours=8))


def to_trading_events(rows: list[dict]) -> list[TradingEvent]:
    """保留原件事件時鐘與取得時鐘；復牌不推論為完整可成交。"""
    result = []
    for row in rows:
        if (row.get('candidate_only') is not True or row.get('formal_pit') is not False
                or row.get('promotion_eligible') is not False or row.get('security_type') != '上櫃股票'):
            raise ValueError('invalid event scope or security type')
        active = [(kind, row[kind + '_date_raw'], row[kind + '_time_raw']) for kind in ('halt', 'resume')
                  if row[kind + '_date_raw'] != '-']
        if len(active) != 1:
            raise ValueError('ambiguous event row')
        kind, day, clock = active[0]
        try:
            roc, month, date = (int(value) for value in day.split('/'))
            hour, minute = (int(value) for value in clock.split(':'))
            effective = datetime(roc + 1911, month, date, hour, minute, tzinfo=TAIPEI)
            observed = datetime.fromisoformat(row['observed_at'])
        except (TypeError, ValueError) as exc:
            raise ValueError('invalid event clock') from exc
        if (observed.utcoffset() is None or not isinstance(row.get('symbol'), str) or not row['symbol'].strip()
                or not isinstance(row.get('source_sha256'), str) or not re.fullmatch('[0-9a-f]{64}', row['source_sha256'])):
            raise ValueError('invalid event provenance')
        result.append(TradingEvent(row['symbol'], 'TPEx', kind, effective, observed, row['source_sha256']))
    return result


def read_events(folder: Path, *, receipt_sha256: str, archive_sha256: str, year: int,
                symbol: str, asof: datetime) -> list[dict]:
    if type(year) is not int or not 2014 <= year <= 2026 or not symbol.strip() or asof.utcoffset() is None:
        raise ValueError('invalid scope')
    receipt_raw = (folder / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(receipt_raw)
    if (receipt['archive_sha256'] != archive_sha256 or receipt['formal_database_written'] is not False
            or receipt['model_trained'] is not False):
        raise ValueError('invalid capture scope')
    name = f'raw/tpex_sprc_historical_{year}.json'
    entries = [item for item in receipt['requests'] if item.get('raw_path') == name
               and item.get('capture_status') == 'captured_http_200']
    if len(entries) != 1:
        raise ValueError('missing source capture')
    entry = entries[0]
    observed = datetime.fromisoformat(entry['finished_at_utc'])
    if observed.utcoffset() is None:
        raise ValueError('invalid capture clock')
    if observed > asof:
        return []
    archive = (folder / receipt['archive_path']).resolve()
    if not archive.is_relative_to(folder.resolve()):
        raise ValueError('archive escapes folder')
    packed = archive.read_bytes()
    if hashlib.sha256(packed).hexdigest() != archive_sha256:
        raise ValueError('archive hash mismatch')
    with ZipFile(io.BytesIO(packed)) as z:
        raw = z.read(name)
    if hashlib.sha256(raw).hexdigest() != entry['sha256'] or len(raw) != entry['received_bytes']:
        raise ValueError('raw source mismatch')
    doc = json.loads(raw)
    if str(doc.get('stat', '')).lower() != 'ok' or str(doc.get('date')) != str(year):
        raise ValueError('invalid source date')
    wanted = ('有價證券類別', '有價證券代號', '暫停交易日期', '暫停交易時間', '恢復交易日期', '恢復交易時間')
    tables = [table for table in doc['tables'] if all(field in table.get('fields', []) for field in wanted)]
    if len(tables) != 1:
        raise ValueError('invalid source table')
    table = tables[0]
    records = []
    for row in table['data']:
        item = dict(zip(table['fields'], row, strict=True))
        if str(item['有價證券代號']).strip() != symbol:
            continue
        records.append({'symbol': symbol, 'security_type': item['有價證券類別'],
                        'halt_date_raw': item['暫停交易日期'], 'halt_time_raw': item['暫停交易時間'],
                        'resume_date_raw': item['恢復交易日期'], 'resume_time_raw': item['恢復交易時間'],
                        'observed_at': observed.isoformat(), 'source_sha256': entry['sha256'],
                        'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                        'limitation': '事件時間非公告時間；原件事後取得，不推定區間完整或同日可成交'})
    return records


def main():
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    before = datetime.fromisoformat('2025-01-01T00:00:00+08:00')
    output = {}
    for year, symbol in ((2023, '5478'), (2025, '5314')):
        kwargs = dict(receipt_sha256=RECEIPT_SHA, archive_sha256=ARCHIVE_SHA, year=year, symbol=symbol)
        events = to_trading_events(read_events(OUT, **kwargs, asof=after))
        output[symbol] = {'historical_count': len(read_events(OUT, **kwargs, asof=before)),
                          'observed': read_events(OUT, **kwargs, asof=after),
                          'converted_count': len(events),
                          'historical_status': observed_status(symbol, 'TPEx', before, events),
                          'current_status': observed_status(symbol, 'TPEx', after, events)}
    print(json.dumps(output, ensure_ascii=False))


if __name__ == '__main__':
    main()
