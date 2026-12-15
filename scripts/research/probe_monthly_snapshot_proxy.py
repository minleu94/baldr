"""以來源聲明時間做月營收快照敏感度，不賦予 PIT 訓練資格。"""
from collections import Counter
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
import json
import hashlib
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from data_module.current_monthly_revenue_materialization import plan_current_revenue

from scripts.research.audit_monthly_snapshot_pair import FILES, RAW_DIRS, audit, read
from scripts.research.read_prospective_company_listings import read_listings

TAIPEI = timezone(timedelta(hours=8))
RUNS = {'2026-09-10': '2026-09-10-run-37d76dd6b0a443d7',
        '2026-09-11': '2026-09-11-run-1a8892b089b04410',
        '2026-10-08': '2026-10-08-run-5848be7ca1ce4f2b'}
FEATURES = ('snapshot_revenue.mom', 'snapshot_revenue.yoy', 'snapshot_revenue.yoy_acceleration')


def proxy_values(values, prior_values=None):
    def parse(value):
        try:
            result = Decimal(value)
            return result if result.is_finite() else None
        except (InvalidOperation, TypeError, ValueError):
            return None
    if values is None:
        return dict.fromkeys(FEATURES)
    current, previous, year_ago = (parse(item) for item in values)
    if current is None or current < 0:
        return dict.fromkeys(FEATURES)
    mom = current / previous - 1 if previous is not None and previous > 0 else None
    yoy = current / year_ago - 1 if year_ago is not None and year_ago > 0 else None
    acceleration = None
    if prior_values is not None and yoy is not None:
        prior_current, _, prior_year = (parse(item) for item in prior_values)
        if (prior_current is not None and prior_current >= 0 and previous is not None
                and prior_current == previous and prior_year is not None and prior_year > 0):
            acceleration = yoy - (prior_current / prior_year - 1)
    return {FEATURES[0]: mom, FEATURES[1]: yoy, FEATURES[2]: acceleration}


def select_snapshot(snapshots: list, decision: datetime):
    if decision.utcoffset() is None:
        raise ValueError('decision timezone required')
    visible = []
    for rows, meta in snapshots:
        stamp = datetime.fromisoformat(meta['fetched_at'])
        if stamp.utcoffset() is None:
            raise ValueError('snapshot timezone required')
        if stamp.astimezone(TAIPEI).date() < decision.astimezone(TAIPEI).date():
            visible.append((stamp, rows, meta))
    if not visible:
        return None
    latest = max(item[0] for item in visible)
    matches = [item for item in visible if item[0] == latest]
    if len(matches) != 1:
        raise ValueError('ambiguous snapshot clock')
    return matches[0][1], matches[0][2]


def main() -> None:
    verified = audit()
    snapshots = [read(path) for path in FILES]
    if [meta['sha256'] for _, meta in snapshots] != [verified['early']['sha256'], verified['late']['sha256']]:
        raise ValueError('snapshot changed after source verification')
    early_plan = plan_current_revenue(FILES[0].resolve(), raw_html_dir=RAW_DIRS[0].resolve())
    july_rows, july_meta = read(FILES[0], period='2026-07')
    if early_plan.custody['snapshot_sha256'] != july_meta['sha256']:
        raise ValueError('prior period source changed after verification')
    results = {}
    for day, run in RUNS.items():
        decision = datetime.fromisoformat(day + 'T21:20:00+08:00')
        candidates = read_listings(Path('output/formal_daily_publications/pit_denominator') / run / 'denominator.json',
                                   decision_at=decision)['companies']
        # 帳本僅有日精度，保守地不使用同日聲明取得的快照。
        selected = select_snapshot(snapshots, decision)
        if selected is None:
            results[day] = {'candidates': len(candidates), 'available_snapshot': None}
            continue
        rows, meta = selected
        prior_selected = select_snapshot([(july_rows, july_meta)], decision)
        prior_rows = prior_selected[0] if prior_selected else {}
        combined_evidence = hashlib.sha256((meta['sha256'] + july_meta['sha256']).encode('ascii')).hexdigest()
        counts = Counter()
        matrix_rows, intervals = [], []
        for symbol, company in candidates.items():
            values = rows.get((company['market'], symbol))
            if values is None:
                counts['missing_snapshot_row'] += 1
            features = proxy_values(values, prior_rows.get((company['market'], symbol)))
            if values is not None and any(features[name] is None for name in FEATURES[:2]):
                counts['invalid_or_missing_value'] += 1
            if all(features[name] is not None for name in FEATURES[:2]):
                counts['mom_and_yoy_proxy_values'] += 1
            matrix_rows.append(FeatureRow(decision.date(), symbol, features))
            for name, value in features.items():
                intervals.append(QualificationInterval(symbol, name, decision.date(), decision.date(),
                                 'C' if value is not None else 'D', combined_evidence if name == FEATURES[2] else meta['sha256'],
                                 'snapshot_proxy' if value is not None else 'missing_or_invalid'))
        with sqlite3.connect(':memory:') as db:
            create_research_ledger(db)
            append_intervals(db, intervals)
            records = [SimpleNamespace(feature_id=name, formal_training_eligible=False, is_numeric_feature=True)
                       for name in FEATURES]
            matrix = qualify_matrix(db, matrix_rows, records)
            matrix_summary = {'formal_rows': int(matrix['formal_rows'].sum()),
                              'main_rows': int(matrix['main_rows'].sum()),
                              'proxy_complete_rows': int(matrix['proxy_rows'].sum()),
                              'proxy_cells_by_feature': {name: int(((matrix['bits'][:, index] & 4) != 0).sum())
                                                         for index, name in enumerate(FEATURES)}}
        results[day] = {'candidates': len(candidates), 'available_snapshot': meta, 'counts': dict(counts),
                        'matrix': matrix_summary}
    print(json.dumps({'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['來源時間為快照聲明而非獨立收據；僅代理敏感度',
                                      '名錄不證普通股、歷史身分或交易資格',
                                      '以七、八月同頁前月與去年同月計代理，非獨立歷史首版或完整四因子',
                                      '不向舊版本補缺；不輸出模型資料或績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
