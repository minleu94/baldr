"""為既有價格敏感度標示持有窗口內的事後公司行動線索。"""
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from datetime import date
import hashlib
import json

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.build_p0_unresolved_reconciliation import slot_key
from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
PRICE_SHA = '1315a81a1738be440c4a5556c1a4fab929d40bbbcfdf37c08ba8bb1f8c06bb12'


def annotate(rows, events):
    """只標來源已有的事件；無命中仍不代表已證明沒有公司行動。"""
    grouped = defaultdict(list)
    for event in events:
        symbol, day = str(event['symbol']), event['event_date']
        if not symbol or date.fromisoformat(day).isoformat() != day:
            raise ValueError('invalid action identity')
        grouped[symbol].append(event)
    dates = {}
    for symbol, values in grouped.items():
        values.sort(key=lambda row: row['event_date'])
        dates[symbol] = [row['event_date'] for row in values]
    result, seen, counts = [], set(), Counter()
    for row in rows:
        slot = row['slot']
        key = slot_key(slot)
        if key in seen or row['strict_state'] != 'pending':
            raise ValueError('duplicate or non-pending slot')
        seen.add(key)
        symbol, first, last = slot['symbol'], slot['entry'], slot['scheduled_exit']
        if date.fromisoformat(first) > date.fromisoformat(last):
            raise ValueError('invalid holding window')
        available_days = dates.get(symbol, [])
        start, end = bisect_left(available_days, first), bisect_right(available_days, last)
        matched = grouped.get(symbol, [])[start:end]
        counts['with_recorded_action' if matched else 'no_action_found_in_this_source'] += 1
        result.append({'slot': slot, 'recorded_actions': matched, 'action_status':
                       'recorded_action' if matched else 'unknown_not_proven_clear',
                       'strict_state': 'pending'})
    return result, dict(counts)


def main():
    raw = (BASE / 'pending_price_sensitivity_v1.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != PRICE_SHA:
        raise ValueError('price sensitivity hash mismatch')
    data = json.loads(raw)
    if (data['schema'] != 'baldr.p0.pending-price-sensitivity.v1' or data['formal_pit'] is not False
            or data['promotion_eligible'] is not False or data['training_eligible'] is not False):
        raise ValueError('invalid sensitivity scope')
    actions = read_pinned(DATA / 'twse_tpex_corp_actions_2017_202611.json.gz', PINS['actions'])
    rows, counts = annotate(data['rows'], actions['events'])
    if len(rows) != 3010 or sum(counts.values()) != len(rows):
        raise ValueError('unexpected scope')
    doc = {'schema': 'baldr.p0.pending-price-action-overlay.v1', 'rows': rows, 'counts': counts,
           'price_sensitivity_sha256': PRICE_SHA, 'action_archive_sha256': PINS['actions'],
           'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False, 'training_eligible': False,
           'limitations': ['events are retrospective candidates and do not establish historical availability',
                           'recorded date is included from entry through scheduled exit, inclusive',
                           'missing source event does not prove the holding period was free of actions',
                           'no adjustment, actual fill, training label or portfolio result is computed',
                           'source archive capture availability is not independently established here']}
    payload = (json.dumps(doc, ensure_ascii=True, sort_keys=True, separators=(',', ':')) + '\n').encode()
    target = BASE / 'pending_price_action_overlay_v1.json'
    with target.open('xb') as stream:
        stream.write(payload)
    if target.read_bytes() != payload:
        raise ValueError('readback mismatch')
    print(json.dumps({'rows': len(rows), 'counts': counts, 'sha256': hashlib.sha256(payload).hexdigest(),
                      'bytes': len(payload)}))


if __name__ == '__main__':
    main()
