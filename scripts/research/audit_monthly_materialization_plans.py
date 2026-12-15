"""以既有產品規劃器唯讀重驗兩份快照；不套用、不寫入資料庫。"""
from collections import Counter
import json

from data_module.current_monthly_revenue_materialization import plan_current_revenue
from scripts.research.audit_monthly_snapshot_pair import FILES, RAW_DIRS


def main() -> None:
    results = []
    for snapshot, raw_dir in zip(FILES, RAW_DIRS, strict=True):
        plan = plan_current_revenue(snapshot.resolve(), raw_html_dir=raw_dir.resolve())
        custody = plan.custody
        results.append({'snapshot_sha256': custody['snapshot_sha256'], 'raw_row_count': custody['raw_row_count'],
                        'normalized_record_count': custody['normalized_record_count'],
                        'units': custody['unit'], 'period_basis': custody['period_basis'],
                        'basis_verified': custody['basis_verified'],
                        'formal_pit_eligible': custody['formal_pit_eligible'],
                        'aggregate_feature_eligible': custody['aggregate_feature_eligible'],
                        'artifacts': [{key: item[key] for key in ('market', 'period', 'sha256', 'rows',
                                                                  'source_unit', 'source_available_at')}
                                      for item in custody['raw_artifacts']],
                        'normalized_items': dict(Counter(row['item_code'] for row in plan.records))})
    print(json.dumps({'plans': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['歷史來源版本不含獨立 source_available_at',
                                      '來源與單位重驗不證當時母體、首版或完整修訂',
                                      '僅規劃，未呼叫套用或寫入資料庫']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
