"""讀回下一交易日可見的少量籌碼候選；不授 PIT 或身分資格。"""
from datetime import date, datetime
import hashlib
import json
import sqlite3

from scripts.research.colab_shards import sessions
from scripts.research.historical_issuer_crosswalk import ROOT
from scripts.research.probe_chip_boundary_asof import RECENT
from scripts.research.read_historical_chip_asof import read_asof

SYMBOLS = ('2330', '2317', '6488', '8069')
EVENT = date(2026, 11, 17)
NEXT = date(2026, 11, 18)


def main():
    if list(sessions(EVENT, NEXT)) != [EVENT.isoformat(), NEXT.isoformat()]:
        raise ValueError('supplied session boundary mismatch')
    output = []
    with sqlite3.connect(RECENT.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        for clock in ('09:00:00', '21:20:00'):
            cutoff = datetime.fromisoformat(f'{NEXT.isoformat()}T{clock}+08:00')
            for symbol in SYMBOLS:
                for table in ('institutional_flows', 'credit_transactions'):
                    result = read_asof(db, table=table, symbol=symbol, first=EVENT, last=EVENT, decision_at=cutoff)
                    if len(result['rows']) > 1:
                        raise ValueError('duplicate candidate')
                    output.append({'symbol': symbol, 'table': table, 'decision_at': cutoff.isoformat(),
                                   'candidate': result['rows'][0] if result['rows'] else None,
                                   'excluded': result['excluded'], 'formal_pit': False})
    counts = {clock: sum(item['candidate'] is not None for item in output if item['decision_at'].endswith(clock + '+08:00'))
              for clock in ('09:00:00', '21:20:00')}
    doc = {'schema': 'baldr.p0.nov17-chip-clock-candidates.v1', 'rows': output, 'counts': counts,
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
           'limitations': ['four fixed symbols are not a market universe or representative sample',
                           'database recorded clock is not an independent original-source timestamp',
                           'identity, source version, units and supplied session calendar are unverified',
                           'readback is not a qualified feature matrix or training dataset']}
    payload = (json.dumps(doc, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = ROOT / 'output/tasks/p0-ml-research-20261215/nov17_chip_clock_candidates_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('output readback mismatch')
    print(json.dumps({'counts': counts, 'rows': len(output), 'bytes': len(payload),
                      'sha256': hashlib.sha256(payload).hexdigest()}))


if __name__ == '__main__':
    main()
