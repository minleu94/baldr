"""唯讀比較兩份 2026-08 月營收快照；不推定官方首版或訓練資格。"""
from collections import Counter
import csv
from datetime import datetime
import hashlib
import json
from pathlib import Path

from data_module.monthly_revenue_snapshot_harvester import parse_mops_monthly_revenue_snapshot_html

FILES = (
    Path('output/data_completion_20260909/monthly/fresh/mops_monthly_revenue_snapshot_2026-07_2026-08_2026-09-08.csv'),
    Path('F:/Min/Python/Project/FA_Data/output/monthly_revenue_mops_snapshots/mops_monthly_revenue_snapshot_2026-08_2026-08_2026-09-11.csv'),
)
FIELDS = ('current_month_revenue', 'previous_month_revenue', 'previous_year_month_revenue')
RAW_DIRS = (Path('output/data_completion_20260909/monthly/fresh/raw_html'),
            Path('F:/Min/Python/Project/FA_Data/output/monthly_revenue_mops_snapshots/raw_html'))


def read(path: Path, *, period: str = '2026-08') -> tuple[dict, dict]:
    raw = path.read_bytes()
    import io
    rows, clocks, versions = {}, set(), set()
    for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'), newline='')):
        if row['period'] != period:
            continue
        stamp = datetime.fromisoformat(row['fetched_at'].replace('Z', '+00:00'))
        if stamp.utcoffset() is None or row['market'] not in ('twse', 'tpex'):
            raise ValueError('invalid source clock or market')
        key = (row['market'], row['stock_code'])
        if key in rows:
            raise ValueError('duplicate snapshot key')
        rows[key] = tuple(row[field].strip() for field in FIELDS)
        clocks.add(stamp.isoformat())
        versions.add(row['source_version'])
    if not rows or len(clocks) != 1:
        raise ValueError('invalid snapshot')
    return rows, {'sha256': hashlib.sha256(raw).hexdigest(), 'fetched_at': next(iter(clocks)),
                  'rows': len(rows), 'versions': sorted(versions)}


def audit() -> dict:
    early, early_meta = read(FILES[0])
    late, late_meta = read(FILES[1])
    if datetime.fromisoformat(early_meta['fetched_at']) >= datetime.fromisoformat(late_meta['fetched_at']):
        raise ValueError('snapshot order mismatch')
    common = early.keys() & late.keys()
    changes = Counter(field for key in common for field, a, b in zip(FIELDS, early[key], late[key]) if a != b)
    source_checks = []
    import io
    for path, raw_dir in zip(FILES, RAW_DIRS, strict=True):
        snapshot = list(csv.DictReader(io.StringIO(path.read_bytes().decode('utf-8-sig'), newline='')))
        for market in ('twse', 'tpex'):
            selected = [r for r in snapshot if r['period'] == '2026-08' and r['market'] == market]
            versions = {r['source_version'] for r in selected}
            clocks = {r['fetched_at'] for r in selected}
            if len(versions) != 1 or len(clocks) != 1:
                raise ValueError('ambiguous snapshot provenance')
            version, fetched = next(iter(versions)), next(iter(clocks))
            html = (raw_dir / (market + '_2026-08.html')).read_text(encoding='utf-8-sig')
            digest = hashlib.sha256(html.encode('utf-8')).hexdigest()
            if version != f'mops-static-{market}-2026-08-sha256-{digest}':
                raise ValueError('source text hash mismatch')
            parsed, diagnostics = parse_mops_monthly_revenue_snapshot_html(
                html, market=market, period='2026-08', fetched_at=fetched, source_version=version)
            by_code = {r['stock_code']: r for r in parsed}
            if diagnostics or len(by_code) != len(parsed) or len(selected) != len(by_code):
                raise ValueError('source parse coverage mismatch')
            if any(by_code.get(row['stock_code']) != row for row in selected):
                raise ValueError('source parsed rows mismatch')
            source_checks.append({'snapshot_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                                  'market': market, 'source_text_sha256': digest, 'matched_rows': len(selected)})
    return {'early': early_meta, 'late': late_meta, 'common_keys': len(common),
                      'early_only': len(early.keys() - late.keys()), 'late_only': len(late.keys() - early.keys()),
                      'changed_by_field': dict(changes), 'source_checks': source_checks,
                      'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['列內擷取時鐘與來源版本為快照聲明，非獨立收據',
                                      '原件文字及解析與快照一致，不證官方首版、完整修訂或歷史母體',
                                      '僅比較同市場代碼交集，不輸出訓練資料']}


def main() -> None:
    print(json.dumps(audit(), ensure_ascii=False))


if __name__ == '__main__':
    main()
