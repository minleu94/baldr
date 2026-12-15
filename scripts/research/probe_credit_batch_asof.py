"""事後可得官方報表的批次代理遮罩；不宣稱歷史 PIT。"""
from collections import Counter
from datetime import datetime
import json
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_credit_proxy_matrix import FEATURES, credit_proxy_rows
from ml_module.research_feature_matrix_qualification import qualify_matrix
from scripts.research.capture_official_credit_gap import DAYS, OUT
from scripts.research.read_official_credit_capture import read_report, reconcile_report_pair


def main() -> None:
    cutoff = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    earlier = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    sessions = [datetime.strptime(day, '%Y%m%d').date().isoformat() for day in DAYS]
    totals = {}
    for venue in ('twse', 'tpex'):
        counts = Counter()
        for day, next_day in zip(DAYS, DAYS[1:]):
            first = read_report(OUT, venue=venue, report_date=day, decision_at=cutoff)
            if not first:
                raise ValueError('missing observed report')
            # 這個母體僅為事後已取得的報表列，並非當時市場普通股母體。
            symbols = sorted(first)
            args = dict(venue=venue, report_date=day, next_report_date=next_day,
                        sessions=sessions, symbols=symbols)
            later = reconcile_report_pair(OUT, **args, decision_at=cutoff, include_evidence=True)
            old = reconcile_report_pair(OUT, **args, decision_at=earlier)
            if day == DAYS[0]:
                matrix_rows, intervals = credit_proxy_rows(later, decision_at=cutoff, report_date=day,
                                                           next_report_date=next_day)
                records = [SimpleNamespace(feature_id=name, formal_training_eligible=True, is_numeric_feature=True)
                           for name in FEATURES.values()]
                with sqlite3.connect(':memory:') as db:
                    create_research_ledger(db)
                    append_intervals(db, intervals)
                    matrix = qualify_matrix(db, matrix_rows, records)
                counts['matrix_formal_rows'] = int(matrix['formal_rows'].sum())
                counts['matrix_main_rows'] = int(matrix['main_rows'].sum())
                counts['matrix_proxy_rows'] = int(matrix['proxy_rows'].sum())
                counts['matrix_candidate_rows'] = len(matrix_rows)
                if counts['matrix_formal_rows'] or counts['matrix_main_rows']:
                    raise ValueError('proxy data entered main or formal matrix')
            for symbol in symbols:
                record = later[symbol]
                if record['available_at'] is not None:
                    assert datetime.fromisoformat(record['available_at']) <= cutoff
                    assert all(source and len(source['source_sha256']) == 64 for source in record['sources'])
                    counts['both_sources_traced'] += 1
                for feature in ('margin', 'short'):
                    counts[feature + ':' + record['values'][feature]['status']] += 1
                    counts[feature + ':earlier_available'] += int(old[symbol][feature]['raw_value'] is not None)
            counts['candidate_rows'] += len(symbols)
        totals[venue] = counts
    print(json.dumps({'decision': cutoff.isoformat(), 'earlier': earlier.isoformat(), 'counts': totals,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後取得的報表列含非普通股，不是歷史母體',
                                      '未驗單位或來源修訂，同值僅供 C 級代理',
                                      '候選清單在較早截止之後才形成，較早結果只作時間閘門驗證']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
