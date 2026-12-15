"""唯讀重驗隔離月營收擷取的收據、原件與規劃器。"""
import argparse
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta

from data_module.current_monthly_revenue_materialization import plan_current_revenue


def day_level_ready(receipt: dict, decision_at: datetime) -> bool:
    if decision_at.utcoffset() is None:
        raise ValueError('decision timezone required')
    sources = receipt['raw_sources']
    if set(sources) != {'twse', 'tpex'}:
        raise ValueError('incomplete market sources')
    stamps = [datetime.fromisoformat(sources[market]['fetched_at'].replace('Z', '+00:00'))
              for market in ('twse', 'tpex')]
    completed = datetime.fromisoformat(receipt['captured_at_utc'].replace('Z', '+00:00'))
    if completed.utcoffset() is None or any(t.utcoffset() is None or t > completed for t in stamps):
        raise ValueError('invalid capture clock')
    taipei = timezone(timedelta(hours=8))
    return completed <= decision_at and completed.astimezone(taipei).date() < decision_at.astimezone(taipei).date()


def audit(capture: Path, *, decision_at: datetime | None = None) -> dict:
    root = capture.resolve()
    base = Path('output/tasks/p0-ml-research-20261215/prospective_monthly').resolve()
    if not root.is_relative_to(base):
        raise ValueError('capture outside isolated root')
    receipt_raw = (root / 'capture_receipt.json').read_bytes()
    receipt = json.loads(receipt_raw)
    complete = json.loads((root / 'capture_complete.json').read_bytes())
    if (complete['receipt_sha256'] != hashlib.sha256(receipt_raw).hexdigest()
            or receipt['status'] != 'candidate_prepared' or complete['status'] != 'captured'
            or receipt['formal_pit_eligible'] is not False or receipt['formal_database_written'] is not False):
        raise ValueError('invalid capture receipt')
    if decision_at is not None and not day_level_ready(receipt, decision_at):
        return {'status': 'not_available_at_declared_cutoff', 'candidate_only': True,
                'formal_pit': False, 'promotion_eligible': False}
    name = complete['candidate_file']
    if Path(name).name != name:
        raise ValueError('invalid candidate filename')
    snapshot = root / name
    if (hashlib.sha256(snapshot.read_bytes()).hexdigest() != complete['candidate_sha256']
            or complete['candidate_sha256'] != receipt['candidate_csv_sha256']):
        raise ValueError('snapshot digest mismatch')
    plan = plan_current_revenue(snapshot, raw_html_dir=root / 'raw_html')
    if plan.custody['snapshot_sha256'] != complete['candidate_sha256']:
        raise ValueError('plan snapshot mismatch')
    sources = []
    for item in plan.custody['raw_artifacts']:
        declared = receipt['raw_sources'][item['market']]
        if (item['sha256'] != declared['sha256'] or item['source_version'] != declared['source_version']
                or item['source_available_at'] is None):
            raise ValueError('raw source receipt mismatch')
        sources.append({k: item[k] for k in ('market', 'period', 'rows', 'sha256', 'source_available_at')})
    return {'status': 'verified_candidate', 'snapshot_sha256': complete['candidate_sha256'], 'sources': sources,
                      'raw_rows': plan.custody['raw_row_count'],
                      'normalized_records': plan.custody['normalized_record_count'],
                      'basis_verified': plan.custody['basis_verified'], 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['實際擷取時鐘非官方首次發布或完整修訂',
                                      '完成標記無獨立時間戳，日級檢查依收據聲明',
                                      '未驗歷史母體、可交易性及正式來源資格', '只規劃未寫入正式資料庫']}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('capture', type=Path)
    parser.add_argument('--decision-at')
    args = parser.parse_args()
    decision = datetime.fromisoformat(args.decision_at) if args.decision_at else None
    print(json.dumps(audit(args.capture, decision_at=decision), ensure_ascii=False))


if __name__ == '__main__':
    main()
