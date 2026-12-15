"""唯讀核對增量管線兩個已確認颱風休市日前後的固定日曆。"""
from datetime import date
import json

from scripts.research.colab_shards import sessions


def main() -> None:
    windows = {}
    for name, start, end in [('july', date(2026, 7, 9), date(2026, 7, 13)),
                             ('october', date(2026, 10, 22), date(2026, 10, 27))]:
        windows[name] = list(sessions(start, end))
    if windows != {'july': ['2026-07-09', '2026-07-13'], 'october': ['2026-10-22', '2026-10-27']}:
        raise ValueError('unexpected calendar windows')
    print(json.dumps({'windows': windows, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitation': '僅核對兩段日期，不證明完整年度日曆或其他臨時休市'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
