"""固定兩市場與時間點驗證 gate 綁定的隔離行情讀取。"""
from datetime import date, datetime
import hashlib
import json
from pathlib import Path

from scripts.research.audit_price_gate_receipts import DATA, GATES
from scripts.research.read_price_gate_asof import read_amounts


def main() -> None:
    result = {}
    for day, filename, cutoff in [('2026-09-21', 'dependency_gate_20260921T130003281060Z_attempt1.json', '2026-09-21T21:20:00+08:00'),
                                   ('2026-09-09', 'dependency_gate_20260909T130002712871Z_attempt1.json', '2026-09-09T21:20:00+08:00')]:
        path = GATES / filename
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        result[day] = {}
        for venue, symbol in (('twse', '2330'), ('tpex', '6488')):
            data = read_amounts(path, receipt_sha256=digest, data_root=DATA, day=date.fromisoformat(day),
                                venue=venue, symbols=[symbol], known_at=datetime.fromisoformat(cutoff))
            result[day][venue] = {'observed_count': len(data['rows']), 'pending': data['pending'],
                                  'evidence': data.get('evidence')}
    print(json.dumps({'results': result, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitation': '收據雜湊為現場計算；不證明官方原件、完整母體或 PIT'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
