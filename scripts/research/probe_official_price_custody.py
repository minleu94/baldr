"""核驗 9/14 的早期與後續決策時鐘。"""
from collections import Counter
from datetime import date, datetime
import json

from scripts.research.read_official_price_custody import read_amounts


def main() -> None:
    output = {}
    for stamp in ('2026-09-14T14:00:00+08:00', '2026-12-11T21:20:00+08:00'):
        output[stamp] = {}
        for venue, symbols in (('twse', ['2330', '2317']), ('tpex', ['6488', '8069'])):
            result = read_amounts(day=date(2026, 9, 14), venue=venue, symbols=symbols, known_at=datetime.fromisoformat(stamp))
            output[stamp][venue] = {'rows': len(result['rows']), 'pending': dict(Counter(result['pending'].values())),
                                     'evidence': result.get('evidence')}
    print(json.dumps({'results': output, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitation': '原件與收據驗證不證正式 PIT、完整母體或可交易性'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
