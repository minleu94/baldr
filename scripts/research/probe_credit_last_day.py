"""核對隔離報表的最後缺口；不寫正式庫、不推定歷史時鐘。"""
from collections import Counter
from datetime import datetime
import json
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import append_intervals, create_research_ledger
from ml_module.research_credit_proxy_matrix import FEATURES, credit_proxy_rows
from ml_module.research_feature_matrix_qualification import qualify_matrix
from scripts.research.capture_official_credit_gap import OUT, ROOT
from scripts.research.read_official_credit_capture import read_report, reconcile_report_pair

NEXT = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_20261201_v1'
NEXT_SHA = '2765499f80ec200843eb5bbf593625ff3b9e2e7f18a1f18338f3f286fc661db7'


def main() -> None:
    cutoff = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    early = datetime.fromisoformat('2026-12-14T21:20:00+08:00')
    result = {}
    for venue in ('twse', 'tpex'):
        first = read_report(OUT, venue=venue, report_date='20261130', decision_at=cutoff)
        if not first:
            raise ValueError('missing first report')
        kwargs = dict(venue=venue, report_date='20261130', next_report_date='20261201',
                      symbols=sorted(first), sessions=['2026-11-30', '2026-12-01'],
                      next_folder=NEXT, next_receipt_sha256=NEXT_SHA, include_evidence=True)
        records = reconcile_report_pair(OUT, **kwargs, decision_at=cutoff)
        old = reconcile_report_pair(OUT, **kwargs, decision_at=early)
        rows, intervals = credit_proxy_rows(records, decision_at=cutoff, report_date='20261130',
                                            next_report_date='20261201')
        columns = [SimpleNamespace(feature_id=name, formal_training_eligible=True, is_numeric_feature=True)
                   for name in FEATURES.values()]
        with sqlite3.connect(':memory:') as db:
            create_research_ledger(db)
            append_intervals(db, intervals)
            matrix = qualify_matrix(db, rows, columns)
        counts = Counter()
        for symbol, item in records.items():
            for field in FEATURES:
                counts[field + ':' + item['values'][field]['status']] += 1
                counts[field + ':earlier_available'] += int(old[symbol]['values'][field]['raw_value'] is not None)
                if venue == 'twse' and item['values'][field]['status'] == 'source_conflict':
                    counts[field + ':twse_preferred_available'] += int(
                        item['twse_preferred_prior_proxy'][field + '_raw'] is not None)
        result[venue] = {'candidates': len(rows), 'formal': int(matrix['formal_rows'].sum()),
                         'main': int(matrix['main_rows'].sum()), 'proxy_both': int(matrix['proxy_rows'].sum()),
                         'counts': counts}
        if result[venue]['formal'] or result[venue]['main']:
            raise ValueError('代理來源不可進入主要研究或正式遮罩')
    print(json.dumps({'decision_at': cutoff.isoformat(), 'earlier': early.isoformat(), 'venues': result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitation': '事後報表母體、單位及歷史首版均未證明；只供隔離代理診斷'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
