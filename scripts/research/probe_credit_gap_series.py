"""驗證固定股票在不同觀測時鐘下的九日候選資料。"""
from collections import Counter
from datetime import datetime
import json

from scripts.research.read_credit_gap_series import read_gap_series


def main():
    results = {}
    for cutoff in ('2026-12-14T21:20:00+08:00', '2026-12-16T09:00:00+08:00'):
        results[cutoff] = {}
        for venue, symbols in (('twse', ['2330', '2317', '3714']), ('tpex', ['6488', '8069'])):
            data = read_gap_series(venue=venue, symbols=symbols, decision_at=datetime.fromisoformat(cutoff))
            counts = Counter()
            anomalies = []
            for day, records in data['series'].items():
                for symbol in symbols:
                    for field in ('margin', 'short'):
                        item = records[symbol]['values'][field]
                        counts[field + ':' + item['status']] += 1
                        if item['status'] == 'source_conflict':
                            anomalies.append({'date': day, 'symbol': symbol, 'field': field})
            results[cutoff][venue] = {'counts': dict(counts), 'conflicts': anomalies}
    print(json.dumps({'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False}, ensure_ascii=False))


if __name__ == '__main__':
    main()
