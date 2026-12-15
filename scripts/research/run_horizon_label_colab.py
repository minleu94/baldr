"""以已授權的去識別分片於私人 Colab 診斷多天期標籤覆蓋。"""
from __future__ import annotations

import base64
import argparse
from datetime import date
from decimal import Decimal
import gzip
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess

from scripts.research.colab_budget import initialize, reserve, settle
from scripts.research.colab_shards import ROOT, inventory, project
from scripts.research.run_colab_incremental import invoke, usage
from scripts.research.run_v27_trees import transfer
from scripts.research.capture_twse_action_window_20261120 import OUT as ACTION_DIR, URL as ACTION_URL, PARAMS, parse
from scripts.research.capture_tpex_action_window_20261120 import OUT as TPEX_DIR, URL as TPEX_URL, PARAMS as TPEX_PARAMS, parse as parse_tpex

SOURCE = ROOT / 'ml_module/research_incremental_horizons.py'


def _action_source(folder, url, params, parser):
    receipt_raw = (folder / 'receipt.json').read_bytes()
    receipt = json.loads(receipt_raw)
    raw = (folder / 'response.json').read_bytes()
    if (receipt['endpoint'] != url or receipt['params'] != params
            or receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False
            or hashlib.sha256(raw).hexdigest() != receipt['response_sha256']
            or len(raw) != receipt['response_bytes']):
        raise ValueError('action source mismatch')
    from datetime import datetime
    observed = datetime.fromisoformat(receipt['finished_at_utc'])
    started = datetime.fromisoformat(receipt['started_at_utc'])
    if observed.utcoffset() is None or started.utcoffset() is None or started > observed:
        raise ValueError('invalid action source clock')
    rows = parser(raw)
    if len(rows) != receipt['rows']:
        raise ValueError('action source row count mismatch')
    return rows, {'endpoint': url, 'observed_at': observed.isoformat(),
                  'source_sha256': receipt['response_sha256'],
                  'receipt_sha256': hashlib.sha256(receipt_raw).hexdigest()}


def action_leads(secret, *, include_tpex=False):
    rows, twse = _action_source(ACTION_DIR, ACTION_URL, PARAMS, parse)
    sources = [twse]
    if include_tpex:
        tpex_rows, tpex = _action_source(TPEX_DIR, TPEX_URL, TPEX_PARAMS, parse_tpex)
        rows.extend(tpex_rows)
        sources.append(tpex)
    from datetime import datetime
    observed = max(datetime.fromisoformat(item['observed_at']) for item in sources)
    factors = {}
    for row in rows:
        key = (row['day'], hmac.digest(secret, row['symbol'].encode(), 'sha256')[:16].hex())
        pre, ref = row['pre_close'], row['reference_price']
        factor = str(Decimal(ref) / Decimal(pre)) if pre is not None and ref is not None else None
        factors.setdefault(key, []).append(factor)
    pairs = [[day, alias, values[0] if len(values) == 1 else None]
             for (day, alias), values in sorted(factors.items())]
    source_hash = hashlib.sha256(json.dumps(sources, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return json.dumps({'pairs': pairs, 'observed_at': observed.isoformat(),
                       'source_sha256': source_hash, 'sources': sources},
                      sort_keys=True, separators=(',', ':')).encode()


def make_payload(plan, catalog, secret):
    """只保留既有授權投影；來源及個股資料不寫入本機新檔。"""
    rows = []
    for day, key in plan['items']:
        blob, count, _ = project(*catalog[key], secret)
        rows.append({'day': day, 'key': key, 'sha256': hashlib.sha256(blob).hexdigest(),
                     'count': count, 'blob': base64.b64encode(blob).decode('ascii')})
    return gzip.compress(json.dumps(rows, sort_keys=True, separators=(',', ':')).encode(), mtime=0)


def validate_summary(report, days, *, require_action_counts=True):
    if set(report) != {'5', '20'}:
        raise ValueError('invalid horizons')
    for horizon in ('5', '20'):
        item = report[horizon]
        daily = item['daily']
        if [row['day'] for row in daily] != list(days):
            raise ValueError('summary calendar mismatch')
        keys = ('decisions', 'matured', 'entry_missing', 'exit_missing')
        if (any(type(item.get(k)) is not int or item[k] < 0 for k in keys)
                or any(type(row.get(k)) is not int or row[k] < 0 for row in daily
                       for k in (*keys, 'pending', 'unresolved'))
                or any(sum(row[key] for row in daily) != item[key] for key in keys)
                or not daily or daily[-1]['unresolved'] != item['exit_missing']
                or item['decisions'] != item['matured'] + item['entry_missing']
                   + item['exit_missing'] + daily[-1]['pending']):
            raise ValueError('summary counts do not reconcile')
        status_keys = ('action_clear', 'action_seen', 'action_unknown')
        if (require_action_counts and
                (any(type(item.get(k)) is not int or item[k] < 0 for k in status_keys)
                 or sum(item[k] for k in status_keys) != item['matured'])):
            raise ValueError('action counts do not reconcile')
        if (require_action_counts and
                (type(item.get('action_entry_only')) is not int or item['action_entry_only'] < 0
                 or type(item.get('action_after_entry')) is not int or item['action_after_entry'] < 0
                 or item['action_entry_only'] + item['action_after_entry'] != item['action_seen'])):
            raise ValueError('action timing counts do not reconcile')
        if (require_action_counts and (type(item.get('reference_factor_calculated')) is not int
                or not 0 <= item['reference_factor_calculated'] <= item['action_after_entry'])):
            raise ValueError('reference factor counts do not reconcile')


def main():
    import win32crypt
    parser = argparse.ArgumentParser()
    parser.add_argument('--twse-action-leads', action='store_true')
    parser.add_argument('--tpex-action-leads', action='store_true')
    args = parser.parse_args()
    key = ROOT / 'output/colab_incremental/identity.dpapi'
    secret = win32crypt.CryptUnprotectData(key.read_bytes(), None, None, None, 1)[1]
    plan, catalog = inventory(date(2026, 11, 20), date(2026, 12, 14), secret, 10)
    source = SOURCE.read_bytes()
    source_sha = hashlib.sha256(source).hexdigest()
    actions = action_leads(secret, include_tpex=args.tpex_action_leads) if args.twse_action_leads or args.tpex_action_leads else None
    action_sha = hashlib.sha256(actions).hexdigest() if actions is not None else None
    before, _, active = usage()
    if active or before < Decimal(1):
        raise RuntimeError('busy or insufficient CU')
    session = 'baldr-horizon-label-' + secrets.token_hex(5)
    budget_path = ROOT / 'output/tasks/colab-budget-20261215/budget.sqlite'
    with sqlite3.connect(budget_path) as db:
        initialize(db, 2500)
        reserve(db, session, 100)
        print(json.dumps({'session': session, 'days': len(plan['items']),
                          'source_sha256': source_sha, 'action_payload_sha256': action_sha,
                          'balance_before': str(before)}), flush=True)
        try:
            invoke(['new', '--session', session], timeout=120)
            _, rate, active = usage()
            if active != 1 or rate / 6 > Decimal(1):
                raise RuntimeError('CU projection or active sessions')
            payload = make_payload(plan, catalog, secret)
            payload_sha = hashlib.sha256(payload).hexdigest()
            print(json.dumps({'payload_bytes': len(payload), 'payload_sha256': payload_sha}), flush=True)
            transfer(session, payload_sha, payload)
            transfer(session, source_sha, source)
            if actions is not None:
                transfer(session, action_sha, actions)
            code = f'payload_sha={payload_sha!r}\nsource_sha={source_sha!r}\naction_sha={action_sha!r}\n' + '''
import base64, collections, datetime, decimal, gzip, hashlib, json, pathlib
def checked(name):
    raw=pathlib.Path('/content',name).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==name
    return raw
namespace={'__name__':'horizon_research'}
import sys, types
module=types.ModuleType('horizon_research')
sys.modules[module.__name__]=module
exec(compile(checked(source_sha),'horizon_research.py','exec'),module.__dict__)
rows=json.loads(gzip.decompress(checked(payload_sha)))
action_doc=json.loads(checked(action_sha)) if action_sha else None
action_pairs=set(map(tuple,action_doc['pairs'])) if action_doc else set()
observed=datetime.datetime.fromisoformat(action_doc['observed_at']) if action_doc else None
queues={h:module.HorizonLabelQueue(h) for h in (5,20)}
summary={str(h):{'decisions':0,'matured':0,'entry_missing':0,'exit_missing':0,
                 'action_clear':0,'action_seen':0,'action_unknown':0,
                 'action_entry_only':0,'action_after_entry':0,'reference_factor_calculated':0,
                 'reference_delta_sum':'0','reference_delta_min':None,'reference_delta_max':None,'daily':[]} for h in queues}
for item in rows:
    blob=base64.b64decode(item['blob'],validate=True)
    assert hashlib.sha256(blob).hexdigest()==item['sha256']
    raw=json.loads(gzip.decompress(blob))
    assert len(raw)==item['count'] and len({r[0] for r in raw})==len(raw)
    bars={r[0]:module.DailyOpenClose(decimal.Decimal(r[1])/100,decimal.Decimal(r[2])/100) for r in raw}
    for h, queue in queues.items():
        day=datetime.date.fromisoformat(item['day'])
        actions={symbol:module.ActionObservation('action',observed,action_doc['source_sha256'],
                 decimal.Decimal(factor) if factor is not None else None)
                 for action_day,symbol,factor in action_pairs if action_day==item['day']} if action_doc else None
        out=queue.advance(day,bars,action_observations=actions,known_at=observed,
                          action_verified=(lambda *args: True) if action_doc else None)
        counts=collections.Counter(x['reason'] for x in out['excluded'])
        target=summary[str(h)]
        target['decisions']+=len(out['features'])
        target['matured']+=len(out['matured'])
        target['entry_missing']+=counts['scheduled_entry_missing']
        target['exit_missing']+=counts['scheduled_exit_missing']
        actions=collections.Counter(row['action_status'] for row in out['matured'])
        target['action_clear']+=actions['clear']
        target['action_seen']+=actions['action']
        target['action_unknown']+=actions['unknown']
        target['action_entry_only']+=sum(row['action_on_entry'] and not row['action_after_entry'] for row in out['matured'])
        target['action_after_entry']+=sum(row['action_after_entry'] for row in out['matured'])
        changes=[row['reference_factor_sensitivity']-row['price_only_target'] for row in out['matured']
                 if row['reference_factor_sensitivity'] is not None]
        target['reference_factor_calculated']+=len(changes)
        target['reference_delta_sum']=str(decimal.Decimal(target['reference_delta_sum'])+sum(changes,decimal.Decimal(0)))
        if changes:
            old_min=decimal.Decimal(target['reference_delta_min']) if target['reference_delta_min'] is not None else min(changes)
            old_max=decimal.Decimal(target['reference_delta_max']) if target['reference_delta_max'] is not None else max(changes)
            target['reference_delta_min']=str(min(old_min,*changes))
            target['reference_delta_max']=str(max(old_max,*changes))
        target['daily'].append({'day':item['day'],'decisions':len(out['features']),
            'matured':len(out['matured']),'entry_missing':counts['scheduled_entry_missing'],
            'exit_missing':counts['scheduled_exit_missing'],'pending':out['pending_count'],
            'unresolved':out['unresolved_count']})
print('BALDR_HORIZON_LABEL='+json.dumps({'summary':summary,'payload_sha256':payload_sha,
    'source_sha256':source_sha,'action_payload_sha256':action_sha,
    'action_source':{'source_sha256':action_doc['source_sha256'],'observed_at':action_doc['observed_at'],
                     'sources':action_doc['sources'],'pairs':len(action_pairs)} if action_doc else None,
    'days':len(rows),'candidate_only':True,'formal_pit':False,
    'promotion_eligible':False},sort_keys=True))
'''
            result = invoke(['exec', '--session', session, '--timeout', '120'], code.encode(), 135)
            matches = re.findall(r'BALDR_HORIZON_LABEL=(\{[^\n]+\})', result)
            if len(matches) != 1:
                raise ValueError('missing remote receipt')
            report = json.loads(matches[0])
            if (report.get('payload_sha256') != payload_sha or report.get('source_sha256') != source_sha
                    or report.get('days') != len(plan['items']) or report.get('candidate_only') is not True
                    or report.get('action_payload_sha256') != action_sha
                    or report.get('formal_pit') is not False or report.get('promotion_eligible') is not False
                    or set(report.get('summary', {})) != {'5', '20'}):
                raise ValueError('invalid remote receipt')
            validate_summary(report['summary'], [item[0] for item in plan['items']])
            print(json.dumps(report, sort_keys=True), flush=True)
        finally:
            for _ in range(3):
                try:
                    invoke(['stop', '--session', session], timeout=40)
                except (RuntimeError, subprocess.TimeoutExpired):
                    pass
                try:
                    after, _, active = usage()
                except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                    continue
                print(json.dumps({'balance_after': str(after), 'active_after': active}), flush=True)
                if active == 0:
                    if after <= before:
                        settle(db, session, int(((before - after) * 100).to_integral_value(rounding='ROUND_CEILING')))
                    break
            else:
                raise RuntimeError('verify session release')


if __name__ == '__main__':
    main()
