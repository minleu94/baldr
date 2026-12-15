"""將固定 MOPS 更正原件與現行資料庫逐版本比對，不修改或回填。"""
from collections import Counter
from datetime import datetime
import json
import re
import sqlite3

from scripts.research.audit_f22_acceleration import DB
from scripts.research.read_2371_revenue_revision import OUT, read_revision


def classify(value, notice):
    if isinstance(value, str) and re.fullmatch(r'[0-9]+', value):
        value = int(value)
    if type(value) is not int:
        return 'noninteger_or_missing'
    if value == notice['before_value']:
        return 'equals_announced_before'
    if value == notice['after_value']:
        return 'equals_announced_after'
    return 'different_value'


def main():
    cutoff = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    notice = read_revision(OUT, known_at=cutoff)
    if notice is None:
        raise ValueError('公告當時不可讀')
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        rows = db.execute('''SELECT revenue, announced_date, available_date, source_version, quality
                             FROM fundamental_monthly_revenues WHERE stock_code=? AND period=?
                             ORDER BY available_date, source_version''', ('2371', '2024-06')).fetchall()
    counts = Counter(classify(row[0], notice) for row in rows)
    print(json.dumps({'notice': notice, 'rows': [{'value': value, 'announced_date': announced,
                       'available_date': available, 'source_version': source, 'quality': quality,
                       'comparison': classify(value, notice)} for value, announced, available, source, quality in rows],
                      'counts': dict(counts), 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['僅比對現行庫與事後公告值；無法證明當時可得或不存在其他版本',
                                      '不修改正式庫、不回填訓練資料']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
