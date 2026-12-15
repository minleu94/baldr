"""以各自決策時鐘盤點多個當期名錄之行情原件候選覆蓋。"""
from collections import Counter
from datetime import date, datetime, time, timedelta
import json
from pathlib import Path

from scripts.research.audit_price_custody_window import ROOTS, available_receipts
from scripts.research.colab_shards import sessions
from scripts.research.read_prospective_company_listings import read_listings
from scripts.research.read_prospective_universe import TAIPEI

ROOT = Path('output/formal_daily_publications/pit_denominator')


def summarize_windows(calendar: list[date], both_days: set[date]) -> dict:
    if len(calendar) < 60:
        raise ValueError('calendar too short')
    return {str(window): {'first': calendar[-window].isoformat(),
                          'both_market_candidate_days': sum(day in both_days for day in calendar[-window:]),
                          'missing_days': [day.isoformat() for day in calendar[-window:] if day not in both_days]}
            for window in (5, 20, 60)}


def main() -> None:
    output = []
    for path in sorted(ROOT.glob('*/denominator.json')):
        day = date.fromisoformat(path.parent.name[:10])
        cutoff = datetime.combine(day, time(21, 20), TAIPEI)
        try:
            cohort = read_listings(path, decision_at=cutoff)
        except ValueError as exc:
            output.append({'day': day.isoformat(), 'run': path.parent.name, 'status': 'denominator_unverified',
                           'reason': str(exc)[:150]})
            continue
        calendar = [date.fromisoformat(d) for d in sessions(day - timedelta(days=120), day)][-60:]
        if len(calendar) < 60 or calendar[-1] != day:
            raise ValueError('incomplete calendar')
        both, venue_counts = set(), Counter()
        for event_day in calendar:
            ready = []
            for venue in ('twse', 'tpex'):
                receipts = available_receipts(ROOTS, venue=venue, day=event_day, cutoff=cutoff)
                exists = any(item['raw_exists'] for item in receipts)
                ready.append(exists)
                venue_counts[venue + (':candidate' if exists else ':missing')] += 1
            if all(ready):
                both.add(event_day)
        output.append({'day': day.isoformat(), 'run': path.parent.name, 'status': 'candidate_metadata_only',
                       'company_candidates': len(cohort['companies']), 'denominator_sha256': cohort['denominator_sha256'],
                       'venue_counts_60': dict(venue_counts), 'windows': summarize_windows(calendar, both)})
    if not output:
        raise ValueError('no envelopes')
    print(json.dumps({'decisions': output, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅驗收據自身及檔案存在，未驗 raw 雜湊、欄位、逐股值及完整性',
                                      '候選來源時鐘僅截至各次決策；不證官方首版、可交易性或正式 PIT',
                                      '當期公司名錄非全歷史母體；未排序或訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
