"""按實際擷取時鐘讀取九日信用缺口，逐股逐日保留狀態與來源。"""
from datetime import datetime
import argparse
import json

from scripts.research.capture_official_credit_gap import DAYS, OUT, ROOT
from scripts.research.read_official_credit_capture import read_report, reconcile_report_pair, _compare_rows

NEXT = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_20261201_v1'
NEXT_SHA = '2765499f80ec200843eb5bbf593625ff3b9e2e7f18a1f18338f3f286fc661db7'
DEC_OVERLAP = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_dec_overlap_v1'
DEC_OVERLAP_SHA = '307adb2619ab0025e299fe407566d95480c6e548fc3c9bbf97e100c8d34b681b'
DEC_REMAINING = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_dec_remaining_v1'
DEC_REMAINING_SHA = 'd5e7198590e75b9a9cb4fa346b60e1335056ef0b8b0d79ed22e7fdf956f21ec2'
DEC_DAYS = ('20261201', '20261202', '20261203', '20261204', '20261207', '20261208',
            '20261209', '20261210', '20261211', '20261214', '20261215')


def december_credit_candidates(venue: str, decision_at: datetime):
    """逐日串接已保管的十二月報表，按實際擷取時鐘核對相鄰日。"""
    if venue not in ('twse', 'tpex') or decision_at.utcoffset() is None:
        raise ValueError('invalid credit scope')
    previous = None
    for day in DEC_DAYS:
        if day == '20261201':
            folder, sha = NEXT, NEXT_SHA
        elif day in ('20261203', '20261204', '20261208') or (day == '20261207' and venue == 'twse'):
            folder, sha = DEC_OVERLAP, DEC_OVERLAP_SHA
        else:
            folder, sha = DEC_REMAINING, DEC_REMAINING_SHA
        current = read_report(folder, venue=venue, report_date=day, decision_at=decision_at, receipt_sha256=sha)
        if previous:
            for symbol, row in previous.items():
                other = (current or {}).get(symbol)
                values = _compare_rows(row, other)
                stamps = [datetime.fromisoformat(r['observed_at']) for r in (row, other) if r]
                yield dict(venue=venue, symbol=symbol, report_date=row['report_date'], values=values,
                           available_at=max(stamps) if other else None,
                           source_hashes=tuple(r['source_sha256'] for r in (row, other) if r),
                           tier='C' if any(v['raw_value'] is not None for v in values.values()) else 'D',
                           candidate_only=True, formal_pit=False, promotion_eligible=False)
        previous = current


def daily_credit_candidates(venue: str, decision_at: datetime):
    """逐日採用當份信用報表代碼，次份僅作核對，避免首日名單排除後續新增列。"""
    if venue not in ('twse', 'tpex') or decision_at.utcoffset() is None:
        raise ValueError('invalid credit scope')
    previous = None
    for day in (*DAYS, '20261201'):
        last = day == '20261201'
        current = read_report(NEXT if last else OUT, venue=venue, report_date=day,
                              decision_at=decision_at, **({'receipt_sha256': NEXT_SHA} if last else {}))
        if previous:
            for symbol, row in previous.items():
                other = (current or {}).get(symbol)
                values = _compare_rows(row, other)
                stamps = [datetime.fromisoformat(r['observed_at']) for r in (row, other) if r]
                yield dict(venue=venue, symbol=symbol, report_date=row['report_date'],
                           values=values, available_at=max(stamps) if other else None,
                           source_hashes=tuple(r['source_sha256'] for r in (row, other) if r),
                           tier='C' if any(v['raw_value'] is not None for v in values.values()) else 'D',
                           candidate_only=True, formal_pit=False, promotion_eligible=False)
        previous = current


def full_gap_candidates(venue: str, decision_at: datetime):
    """依時間串接 11/18–12/14 的各日官方研究候選。"""
    yield from daily_credit_candidates(venue, decision_at)
    yield from december_credit_candidates(venue, decision_at)


def read_gap_series(*, venue: str, symbols: list[str], decision_at: datetime) -> dict:
    """固定呼叫端母體，按九個交易日返回 C 級代理或未完成狀態。"""
    if (venue not in ('twse', 'tpex') or decision_at.utcoffset() is None or not symbols
            or len(set(symbols)) != len(symbols) or any(not isinstance(s, str) or not s.strip() for s in symbols)):
        raise ValueError('invalid credit series scope')
    days = (*DAYS, '20261201')
    sessions = [datetime.strptime(day, '%Y%m%d').date().isoformat() for day in days]
    series = {}
    for day, following in zip(days, days[1:]):
        args = dict(venue=venue, report_date=day, next_report_date=following, symbols=symbols,
                    sessions=sessions, decision_at=decision_at, include_evidence=True)
        if following == '20261201':
            args.update(next_folder=NEXT, next_receipt_sha256=NEXT_SHA)
        series[day] = reconcile_report_pair(OUT, **args)
    return {'venue': venue, 'decision_at': decision_at.isoformat(), 'symbols': list(symbols),
            'report_dates': list(DAYS), 'series': series, 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['僅固定九日事後來源；呼叫端需證明日曆、證券身分及母體',
                            '原始單位及歷史首版未證明；衝突與缺失不得補零或直接作正式訓練']}


def main():
    parser = argparse.ArgumentParser(description='唯讀輸出九日官方信用代理列')
    parser.add_argument('--venue', choices=('twse', 'tpex'), required=True)
    parser.add_argument('--decision-at', required=True, help='含時區的資料可見截止時間')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--december', action='store_true')
    group.add_argument('--full-gap', action='store_true')
    args = parser.parse_args()
    decision = datetime.fromisoformat(args.decision_at)
    reader = full_gap_candidates if args.full_gap else december_credit_candidates if args.december else daily_credit_candidates
    for row in reader(args.venue, decision):
        if row['available_at'] is not None:
            row['available_at'] = row['available_at'].isoformat()
        print(json.dumps(row, sort_keys=True, ensure_ascii=True))


if __name__ == '__main__':
    main()
