"""連結 H20 未解槽與固定上市事件原件；不推定實際結算。"""
from collections import Counter, defaultdict
from datetime import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, read_pinned
from scripts.research.audit_twse_action_label_lineage import ROOT as OFFICIAL, INDEX_PIN, SOURCE_ID, event_date, normalized_price
from scripts.research.build_universe_top300_diff import process_io

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
SCENARIOS = BASE / 'h20_oldpool_price_scenarios_2022_v1.json.gz'
SCENARIOS_SHA = 'd2d4d7d8b6e0f986eabeadd1bb2491f0c10dd92fbde8cb5d5db7e54d375f1b37'
OUT = BASE / 'h20_action_evidence_2022_v1.json.gz'


def official_events(root):
    raw_index = (root / 'raw_index.jsonl').read_bytes()
    if hashlib.sha256(raw_index).hexdigest() != INDEX_PIN:
        raise ValueError('official index changed')
    entries = [json.loads(line) for line in raw_index.splitlines()]
    result = defaultdict(list)
    for year in (2022, 2023):
        path = f'raw/{SOURCE_ID}/year={year}/response.json'
        hits = [row for row in entries if row.get('response_path') == path]
        if len(hits) != 1:
            raise ValueError('missing or ambiguous annual receipt')
        receipt = hits[0]
        raw = (root / path).read_bytes()
        stamp = datetime.fromisoformat(receipt['retrieved_at'])
        if (stamp.utcoffset() is None or receipt.get('http_status') != 200
                or receipt.get('http_headers_used_as_publication_time') is not False
                or receipt.get('response_sha256') != 'sha256:' + hashlib.sha256(raw).hexdigest()):
            raise ValueError('invalid annual receipt')
        doc = json.loads(raw)
        if doc.get('stat', '').upper() != 'OK':
            raise ValueError('official response failed')
        for values in doc['data']:
            item = dict(zip(doc['fields'], values, strict=True))
            key = (item['股票代號'].strip(), event_date(item['資料日期']))
            result[key].append({'record': item, 'observed_at': stamp.isoformat(),
                                'source_sha256': receipt['response_sha256']})
    return result


def event_evidence(event, official):
    key = (str(event['symbol']), event['event_date'])
    source = {'event': event, 'official_status': 'not_applicable_or_unverified', 'official_label': None}
    if event.get('event_type') != 'ex_right_dividend' or event.get('source') != 'twse.TWT49U':
        return source
    matches = official.get(key, [])
    if len(matches) != 1:
        source['official_status'] = 'missing_or_ambiguous'
        return source
    match = matches[0]
    values = (normalized_price(event.get('pre_close')), normalized_price(event.get('post_ref')))
    other = (normalized_price(match['record']['除權息前收盤價']), normalized_price(match['record']['除權息參考價']))
    if None in values or values != other:
        source['official_status'] = 'price_mismatch_or_invalid'
        return source
    return {**source, 'official_status': 'retrospective_raw_match',
            'official_label': match['record']['權/息'], 'official_observed_at': match['observed_at'],
            'official_source_sha256': match['source_sha256']}


def build(scenarios, actions, official):
    events = defaultdict(list)
    for event in actions:
        events[(str(event['symbol']), event['event_date'])].append(event)
    evidence, slots, counts = {}, [], Counter()
    for day in scenarios['days']:
        for slot in day['rows']:
            if slot['strict_state'] != 'pending':
                raise ValueError('strict state changed')
            if not slot['recorded_action_days']:
                continue
            keys = []
            for event_day in slot['recorded_action_days']:
                matches = events.get((slot['symbol'], event_day), [])
                if not matches:
                    raise ValueError('recorded event missing from archive')
                for item in matches:
                    raw = json.dumps(item, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()
                    key = hashlib.sha256(raw).hexdigest()
                    evidence.setdefault(key, event_evidence(item, official))
                    keys.append(key)
            # 日期可能有多筆事件，來源槽位已保留一筆日期對一筆原事件。
            if len(keys) != len(slot['recorded_action_days']):
                raise ValueError('duplicate event dates require explicit disambiguation')
            statuses = {evidence[key]['official_status'] for key in keys}
            counts['slots_with_events'] += 1
            for status in statuses:
                counts['slot_has:' + status] += 1
            slots.append({'decision_day': slot['decision_day'], 'symbol': slot['symbol'],
                          'entry_day': slot['entry_day'], 'scheduled_exit_day': slot['scheduled_exit_day'],
                          'event_ids': keys, 'strict_state': 'pending'})
    for value in evidence.values():
        counts['events:' + value['official_status']] += 1
        if value['official_label']:
            counts['official_label:' + value['official_label']] += 1
    return {'slots': slots, 'events': evidence, 'counts': dict(counts), 'candidate_only': True,
            'formal_pit': False, 'training_authorized': False, 'promotion_eligible': False,
            'limitations': ['official versions obtained after the events; not historical PIT',
                'matching code and reference prices do not prove issuer identity or actual entitlement',
                'unmatched events include non-listed sources, not evidence of no action',
                'label does not establish cash amount, stock delivery, execution or settlement']}


def main():
    before = process_io()
    raw = SCENARIOS.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SCENARIOS_SHA:
        raise ValueError('scenario hash mismatch')
    scenarios = json.loads(gzip.decompress(raw))
    if scenarios['metadata'].get('training_authorized') is not False:
        raise ValueError('invalid scenario scope')
    actions = read_pinned(DATA / 'twse_tpex_corp_actions_2017_202611.json.gz', PINS['actions'])
    result = build(scenarios, actions['events'], official_events(OFFICIAL))
    result['input_sha256'] = {'scenario': SCENARIOS_SHA, 'actions': PINS['actions'], 'official_index': INDEX_PIN}
    with OUT.open('xb') as raw_out, gzip.GzipFile(fileobj=raw_out, mode='wb', mtime=0) as zipped, \
            io.TextIOWrapper(zipped, encoding='utf8', newline='') as stream:
        json.dump(result, stream, sort_keys=True, separators=(',', ':'))
    out = OUT.read_bytes()
    saved = json.loads(gzip.decompress(out))
    if saved['counts'] != result['counts'] or len(saved['slots']) != len(result['slots']):
        raise ValueError('readback mismatch')
    after = process_io()
    print(json.dumps({'counts': result['counts'], 'bytes': len(out), 'sha256': hashlib.sha256(out).hexdigest(),
        'process_logical_read_bytes': after[0]-before[0], 'process_logical_write_bytes': after[1]-before[1],
        'candidate_only': True, 'formal_pit': False, 'training_authorized': False}, sort_keys=True))


if __name__ == '__main__':
    main()
