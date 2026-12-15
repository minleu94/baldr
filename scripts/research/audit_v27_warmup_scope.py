"""唯讀估算封存 V27 候選日受七日缺價重暖機影響，不計算績效。"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned

TAIEX = 'fd074c20dcd252b0be263b6156011227142ab12f0b37b65870715669a7542cef'
TRI = '6da64ca6e4ece12274e541d80dd52240135ff69891cb380610bd410922b010d3'


def csv_dates(path: Path, pin: str, *, positive_field: str | None = None) -> set[str]:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != pin:
        raise ValueError('calendar source hash mismatch')
    rows = csv.DictReader(io.StringIO(gzip.decompress(raw).decode('utf-8')))
    if positive_field:
        from decimal import Decimal, InvalidOperation
        result = set()
        for row in rows:
            try:
                if Decimal(row[positive_field].replace(',', '')) > 0:
                    result.add(row['date'])
            except (InvalidOperation, AttributeError):
                continue
        return result
    return {row['date'] for row in rows}


def measure(calendar: list[str], prices: dict, members: dict, *, reset_missing: int = 7) -> dict:
    if reset_missing < 1 or calendar != sorted(set(calendar)):
        raise ValueError('invalid calendar or reset threshold')
    index = {day: i for i, day in enumerate(calendar)}
    member_sets = {day: set(symbols) for day, symbols in members.items()}
    counts: Counter = Counter()
    years = defaultdict(Counter)
    affected_symbols: set[str] = set()
    for symbol, date_map in prices.items():
        observed = sorted(day for day, row in date_map.items() if len(row) >= 6)
        prior = None
        since_reset = 0
        reset_seen = False
        for all_index, day in enumerate(observed):
            if day not in index:
                raise ValueError('price date outside calendar')
            if prior is not None and index[day] - prior - 1 >= reset_missing:
                since_reset = 0
                reset_seen = True
                counts['reset_events'] += 1
            since_reset += 1
            prior = index[day]
            if day < '2018-01-01' or symbol not in member_sets.get(day, set()) or all_index < 20:
                continue
            year = years[day[:4]]
            counts['legacy_candidate_rows'] += 1
            year['legacy_candidate_rows'] += 1
            if reset_seen and since_reset <= 20:
                counts['return20_warmup_rows'] += 1
                year['return20_warmup_rows'] += 1
                affected_symbols.add(symbol)
            if reset_seen and since_reset <= 60:
                counts['return60_warmup_rows'] += 1
                year['return60_warmup_rows'] += 1
            if reset_seen and since_reset <= 120:
                counts['return120_warmup_rows'] += 1
                year['return120_warmup_rows'] += 1
    return {'counts': counts, 'by_decision_year': years, 'affected_return20_symbols': len(affected_symbols)}


def main() -> None:
    doc = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    if doc.get('schema') != 'baldr.top300_rich_ohlcv.v1':
        raise ValueError('unexpected price schema')
    sessions = set(doc['top300_by_day'])
    sessions |= csv_dates(DATA / 'taiex_daily_2017_202611.csv.gz', TAIEX)
    sessions |= csv_dates(DATA / 'twse_tri_mfi94u_201701_202611.csv.gz', TRI, positive_field='tri_close')
    for daily in doc['prices'].values():
        sessions.update(day for day, row in daily.items() if len(row) >= 6)
    result = measure(sorted(sessions), doc['prices'], doc['top300_by_day'])
    result.update({'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                   'calendar_sessions': len(sessions), 'prices_sha256': PINS['prices'],
                   'taiex_sha256': TAIEX, 'tri_sha256': TRI,
                   'limitations': ['封存候選母體與事後行情未證明 PIT、完整日曆或停牌原因',
                                   '僅按六欄列是否存在估算，未驗 OHLCV 數值、公司行動及實際模型資料列',
                                   '只計重置後候選列；舊模型的 r60/r120 可能原本亦因總歷史不足而缺失',
                                   '股票日重複且非獨立樣本；不代表績效變動']})
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
