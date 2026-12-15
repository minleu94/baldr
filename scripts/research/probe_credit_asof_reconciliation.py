"""以既有官方擷取原件檢查決策時鐘與衝突拒絕。"""
from datetime import datetime
import json

from scripts.research.capture_official_credit_gap import OUT
from scripts.research.read_official_credit_capture import reconcile_adjacent


def main() -> None:
    args = dict(venue='twse', report_date='20261118', next_report_date='20261119',
                sessions=['2026-11-18', '2026-11-19'])
    historical = reconcile_adjacent(OUT, **args, symbol='3714',
                                    decision_at=datetime.fromisoformat('2026-12-14T21:20:00+08:00'))
    after = reconcile_adjacent(OUT, **args, symbol='3714',
                               decision_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    control = reconcile_adjacent(OUT, **args, symbol='2330',
                                 decision_at=datetime.fromisoformat('2026-12-16T09:00:00+08:00'))
    if (historical['values']['margin']['raw_value'] is not None
            or after['values']['margin']['status'] != 'source_conflict'):
        raise ValueError('time or conflict guard failure')
    print(json.dumps({'historical_cutoff': historical, 'after_capture_conflict': after,
                      'after_capture_control': control}, ensure_ascii=False))


if __name__ == '__main__':
    main()
