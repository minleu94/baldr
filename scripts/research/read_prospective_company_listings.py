"""讀取已驗證當期封套中的掛牌日期；只建立隔離公司候選。"""
from collections import Counter, defaultdict
from datetime import datetime
import csv
import hashlib
import io
import json
from pathlib import Path
import re

from data_module.current_market_status_observation import parse_source_date
from scripts.research.read_prospective_universe import TAIPEI, read_universe


def parse_rows(rows: list[dict], *, market: str, expected: set[str], day) -> tuple[dict, dict]:
    field = {'twse': '上市日期', 'tpex': '上櫃日期'}[market]
    grouped = defaultdict(list)
    for row in rows:
        code = row.get('公司代號', '').strip()
        if code in expected:
            grouped[code].append(row)
    accepted, excluded = {}, {}
    for code in sorted(expected):
        if not re.fullmatch(r'[0-9]{4}', code):
            excluded[code] = 'non_four_digit_company'
            continue
        found = grouped[code]
        if len(found) != 1:
            excluded[code] = 'missing_or_ambiguous_company_row'
            continue
        listing = parse_source_date(found[0].get(field))
        if listing is None or listing > day:
            excluded[code] = 'invalid_or_future_listing_date'
            continue
        accepted[code] = {'market': market, 'listing_date': listing.isoformat()}
    return accepted, excluded


def read_listings(path: Path, *, decision_at: datetime) -> dict:
    universe = read_universe(path, decision_at=decision_at)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != universe['denominator_sha256']:
        raise ValueError('denominator changed after validation')
    payload = json.loads(raw)
    by_market = {entry['market']: entry for entry in payload['source_registry']}
    if set(by_market) != {'twse', 'tpex'}:
        raise ValueError('invalid source registry')
    accepted, excluded = {}, {}
    for market in ('twse', 'tpex'):
        entry = by_market[market]
        child = (path.parent / entry['csv_path']).resolve()
        if not child.is_relative_to(path.parent.resolve()):
            raise ValueError('source path escapes envelope')
        contents = child.read_bytes()
        if entry['csv_content_sha256'] != 'sha256:' + hashlib.sha256(contents).hexdigest():
            raise ValueError('company source hash mismatch')
        rows = list(csv.DictReader(io.StringIO(contents.decode('utf-8-sig'), newline='')))
        expected = {code for code, venue in universe['market_by_symbol'].items() if venue == market}
        good, bad = parse_rows(rows, market=market, expected=expected, day=decision_at.astimezone(TAIPEI).date())
        accepted.update(good)
        excluded.update(bad)
    return {'decision_at': decision_at.isoformat(), 'observed_at': universe['observed_at'],
            'denominator_sha256': universe['denominator_sha256'], 'companies': accepted, 'excluded': excluded,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '四碼及掛牌日期不證明普通股、同一歷史發行人、可交易性或已下市母體完整'}


if __name__ == '__main__':
    import sys
    result = read_listings(Path(sys.argv[1]), decision_at=datetime.fromisoformat(sys.argv[2]))
    print(json.dumps({'companies': len(result['companies']), 'excluded': dict(Counter(result['excluded'].values())),
                      'decision_at': result['decision_at'], 'denominator_sha256': result['denominator_sha256'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitation': result['limitation']}, ensure_ascii=False))
