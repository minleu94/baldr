"""九日信用代理連續性診斷；保留固定事後候選，衝突不補值。"""
from collections import Counter
from datetime import datetime
import json

from scripts.research.capture_official_credit_gap import DAYS, OUT, ROOT
from scripts.research.read_official_credit_capture import read_report, reconcile_report_pair

NEXT = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_20261201_v1'
NEXT_SHA = '2765499f80ec200843eb5bbf593625ff3b9e2e7f18a1f18338f3f286fc661db7'


def main():
    cutoff = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    early = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    all_days = (*DAYS, '20261201')
    sessions = [datetime.strptime(day, '%Y%m%d').date().isoformat() for day in all_days]
    result = {}
    for venue in ('twse', 'tpex'):
        first = read_report(OUT, venue=venue, report_date=DAYS[0], decision_at=cutoff)
        if not first:
            raise ValueError('missing initial report')
        # 固定首日事後報表候選，不宣稱當時普通股母體。
        symbols = sorted(first)
        complete = {symbol: {'margin': True, 'short': True} for symbol in symbols}
        by_day = {}
        for day, next_day in zip(all_days, all_days[1:]):
            args = dict(venue=venue, report_date=day, next_report_date=next_day,
                        sessions=sessions, symbols=symbols)
            if next_day == '20261201':
                args.update(next_folder=NEXT, next_receipt_sha256=NEXT_SHA)
            records = reconcile_report_pair(OUT, **args, decision_at=cutoff)
            before = reconcile_report_pair(OUT, **args, decision_at=early)
            counts = Counter()
            for symbol in symbols:
                for field in ('margin', 'short'):
                    value = records[symbol][field]
                    counts[field + ':' + value['status']] += 1
                    counts[field + ':before_available'] += int(before[symbol][field]['raw_value'] is not None)
                    complete[symbol][field] &= value['status'] == 'equal_raw_proxy'
            by_day[day] = dict(counts)
        result[venue] = {'candidates': len(symbols), 'margin_all_nine': sum(v['margin'] for v in complete.values()),
                         'short_all_nine': sum(v['short'] for v in complete.values()),
                         'both_all_nine': sum(v['margin'] and v['short'] for v in complete.values()),
                         'daily': by_day}
    print(json.dumps({'cutoff': cutoff.isoformat(), 'earlier': early.isoformat(), 'venues': result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['候選由事後報表選取且包含非普通股', '缺欄或衝突不填零、不跨日替代',
                                      '單位、歷史版本及實際當時可得性未證明，不能作主要訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
