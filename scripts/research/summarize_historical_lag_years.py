"""彙總既有分季收據，核對日曆及雜湊，無需重掃市場庫。"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from scripts.research.map_historical_chip_lags import CALENDAR, calendar_days

BASE = Path('output/tasks/p0-ml-research-20261215/evidence')


def main():
    calendar = calendar_days(CALENDAR.read_bytes())
    all_days = {}
    result = {}
    sources = []
    for year in range(2017, 2027):
        if year == 2017:
            paths = [BASE / 'historical-lag-map-2017q1-v1/read.log']
            paths += [BASE / f'historical-lag-map-2017q2q4-v1/q{q}.log' for q in (2, 3, 4)]
        else:
            paths = [BASE / f'historical-lag-map-{year}-v1/q{q}.log' for q in range(1, 5)]
        totals = Counter()
        days = {}
        for path in paths:
            summary = json.loads((path.parent / 'summary.json').read_bytes())
            match = [r for r in summary['results'] if Path(r['log_path']).name == path.name]
            if len(match) != 1 or match[0]['status'] != 'pass' or match[0]['active_processes_before_close'] != 0:
                raise ValueError('unverified receipt')
            raw = path.read_bytes()
            doc = json.loads(raw)
            if doc['candidate_only'] is not True or doc['formal_pit'] is not False:
                raise ValueError('unexpected qualification')
            for day, counts in doc['days'].items():
                if day in all_days or not day.startswith(str(year)):
                    raise ValueError('duplicate or wrong year')
                all_days[day] = True
                days[day] = counts
                totals.update(counts)
            totals['process_read_bytes'] += doc['process_read_bytes']
            totals['process_write_bytes'] += doc['process_write_bytes']
            sources.append({'log': str(path).replace('\\', '/'),
                            'sha256': hashlib.sha256(raw).hexdigest(),
                            'receipt_sha256': hashlib.sha256((path.parent / 'summary.json').read_bytes()).hexdigest()})
        result[str(year)] = {'sessions': len(days), 'totals': dict(totals),
                             'zero_price_sessions': sorted(d for d, v in days.items() if not v.get('price_candidates'))}
    expected = {d for d in calendar if '2017-01-01' <= d <= '2026-12-14'}
    actual = set(all_days)
    print(json.dumps({'years': result, 'source_receipts': sources,
                      'missing_calendar_days': sorted(expected - actual),
                      'unexpected_calendar_days': sorted(actual - expected),
                      'candidate_only': True, 'formal_pit': False,
                      'limitations': ['calendar not independently verified for unscheduled closures',
                                      '2026 official credit gap not integrated into these two database counts',
                                      'not a qualified training universe']}, sort_keys=True))


if __name__ == '__main__':
    main()
