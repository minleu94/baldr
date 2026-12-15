"""Classify missing H5 endpoint projections without writing stock-level data."""
from collections import Counter, defaultdict
from datetime import date, datetime
import argparse
from decimal import Decimal
import base64
import gzip
import hashlib
import hmac
import io
import json
import re

from colab_distribution.incremental_worker import encode
from ml_module.research_incremental_horizons import DailyOpenClose, HorizonLabelQueue
from scripts.research.colab_shards import ROOT, inventory, sha, stamp
from scripts.research.read_official_price_custody import read_opens, read_quote_activity
from scripts.research.run_horizon_label_colab import action_leads

EXPECTED = '62e59480763e5ed93adc56c115b36c1496d7110165b5f3cfe35a88a6e47796c3'


def classify(row):
    symbol = row['entity_id']
    if not re.fullmatch('[0-9]{4}', symbol) or symbol.startswith('0'):
        return 'outside_four_digit_universe', None
    if row['quality_blocked_mask']:
        return 'quality_blocked', None
    if row['staleness_mask']:
        return 'staleness_flagged', None
    prices = {v['feature_id']: v['value_int'] for v in row['values']
              if v['scale'] == 2 and v['unit'] == 'TWD/share'}
    pair = [prices.get('daily_prices.' + name) for name in ('開盤價', '收盤價')]
    valid = [type(value) is int and value > 0 for value in pair]
    if not all(valid):
        reason = ('missing_or_invalid_both' if not any(valid) else
                  'missing_or_invalid_close' if valid[0] else 'missing_or_invalid_open')
        return reason, None
    return 'projected', pair


def observe_reappearance(unresolved, projected, current_day, positions, resolved):
    """記錄排定退出日之後第一個存在投影的日期；不推定可成交。"""
    for item in unresolved:
        identity = (item['decision_day'], item['symbol'])
        if (identity not in resolved and current_day > item['scheduled_exit_day']
                and item['symbol'] in projected):
            resolved[identity] = {'lag': positions[current_day] - positions[item['scheduled_exit_day']],
                                  'day': current_day, 'opening': projected[item['symbol']].opening,
                                  'entry_day': item['entry_day'], 'entry_open': item['entry_open']}


def classify_reappearance_actions(entry_day, exit_day, alias, events):
    """僅標示既有事件命中；缺命中不表示事件完整或清白。"""
    dates = [date.fromisoformat(day) for day, symbol, _ in events
             if symbol == alias and entry_day <= date.fromisoformat(day) <= exit_day]
    if any(day > entry_day for day in dates):
        return 'detected_after_entry'
    return 'detected_entry_only' if dates else 'no_match_unknown'


def delayed_price_sensitivity(items):
    """按呼叫端事先核對的兩端價計算描述數值，不構成交易或標籤。"""
    returns = []
    for item in items:
        entry, exit_price = item['entry_open'], item['opening']
        if (not isinstance(entry, Decimal) or not isinstance(exit_price, Decimal)
                or not entry.is_finite() or not exit_price.is_finite() or entry <= 0 or exit_price <= 0):
            raise ValueError('invalid scenario prices')
        returns.append(exit_price / entry - 1)
    if not returns:
        raise ValueError('empty scenario')
    returns.sort()
    def empirical(percent):
        return returns[(len(returns) - 1) * percent // 100]
    return {'slots': len(returns), 'median': str(empirical(50)), 'p10': str(empirical(10)),
            'p90': str(empirical(90)), 'negative_slots': sum(value < 0 for value in returns),
            'quantile_method': 'sorted value at floor((n-1)*p)',
            'label_status': 'pending', 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['hypothetical opening prices are not proven executable',
                            'unadjusted corporate actions, costs and account sizing omitted',
                            'only reappearing slots included; missing cases cause selection bias',
                            'no model selection or trading performance inference']}


def classify_official_open(symbol, opening, sources):
    values = [source['rows'][symbol] for source in sources.values() if symbol in source['rows']]
    if len(values) > 1:
        return 'ambiguous_two_venues'
    if len(values) == 1:
        return 'open_equal' if values[0] == opening else 'open_differs'
    return 'open_not_found_or_not_custodied'


def main():
    import win32crypt
    parser = argparse.ArgumentParser()
    parser.add_argument('--official-custody', action='store_true')
    parser.add_argument('--action-leads', action='store_true')
    parser.add_argument('--delayed-sensitivity', action='store_true')
    parser.add_argument('--all-matured-custody', action='store_true')
    args = parser.parse_args()
    if args.delayed_sensitivity and not (args.official_custody and args.action_leads):
        raise ValueError('sensitivity requires official custody and action leads')
    key = ROOT / 'output/colab_incremental/identity.dpapi'
    secret = win32crypt.CryptUnprotectData(key.read_bytes(), None, None, None, 1)[1]
    plan, catalog = inventory(date(2026, 11, 20), date(2026, 12, 14), secret, 10)
    queue, reports, totals = HorizonLabelQueue(5), [], Counter()
    aliases, missing_exits = {}, defaultdict(Counter)
    opening_by_day, matured_slots = {}, []
    days = [date.fromisoformat(item[0]) for item in plan['items']]
    positions = {day: index for index, day in enumerate(days)}
    reappeared = {}
    for day, key in plan['items']:
        _, (path, expected, count, cutoff) = catalog[key]
        raw = path.read_bytes()
        if sha(raw) != expected:
            raise ValueError('shard hash mismatch')
        seen, projected, reasons = set(), [], {}
        with gzip.open(io.BytesIO(raw)) as stream:
            for line in stream:
                row = json.loads(line)
                symbol = row['entity_id']
                if (symbol in seen or row['event_date'] != day or row['family'] != 'daily_prices'
                        or row['schema_version'] != 'ml-pit-observation.v1'
                        or stamp(row['available_at']) > cutoff or stamp(row['source_available_at']) > cutoff):
                    raise ValueError('invalid source observation')
                seen.add(symbol)
                status, values = classify(row)
                if status == 'outside_four_digit_universe':
                    continue
                alias = hmac.digest(secret, symbol.encode(), 'sha256')[:16].hex()
                if alias in aliases and aliases[alias] != symbol:
                    raise ValueError('ambiguous alias')
                aliases[alias] = symbol
                reasons[alias] = status
                if values is not None:
                    projected.append([alias, *values])
        if len(seen) != count or not projected:
            raise ValueError('source coverage mismatch')
        blob = gzip.compress(encode(sorted(projected)), compresslevel=1, mtime=0)
        reports.append({'day': day, 'key': key, 'sha256': hashlib.sha256(blob).hexdigest(),
                        'count': len(projected), 'blob': base64.b64encode(blob).decode('ascii')})
        bars = {alias: DailyOpenClose(Decimal(opening) / 100, Decimal(closing) / 100)
                for alias, opening, closing in projected}
        if args.all_matured_custody:
            opening_by_day.update({(date.fromisoformat(day), alias): bar.opening for alias, bar in bars.items()})
        output = queue.advance(date.fromisoformat(day), bars)
        if args.all_matured_custody:
            matured_slots.extend(output['matured'])
        observe_reappearance(queue.unresolved(), bars, date.fromisoformat(day), positions, reappeared)
        for item in output['excluded']:
            totals[item['reason'] + ':' + reasons.get(item['symbol'], 'no_source_row')] += 1
            if item['reason'] == 'scheduled_exit_missing':
                missing_exits[day][item['symbol']] += 1
        totals['matured'] += len(output['matured'])
    payload = gzip.compress(json.dumps(reports, sort_keys=True, separators=(',', ':')).encode(), mtime=0)
    if hashlib.sha256(payload).hexdigest() != EXPECTED:
        raise ValueError('projection differs from prior Colab diagnostic')
    if totals['matured'] != 21130 or sum(v for k, v in totals.items() if k.startswith('scheduled_exit_missing:')) != 250:
        raise ValueError('baseline mismatch')
    custody = None
    if args.official_custody:
        custody_counts, reason_pairs, by_day = Counter(), Counter(), {}
        for day, missing in sorted(missing_exits.items()):
            symbols = sorted({aliases[alias] for alias in missing} | {'2330', '6488'})
            cutoff = datetime.fromisoformat(day + 'T21:20:00+08:00')
            sources = {venue: read_quote_activity(day=date.fromisoformat(day), venue=venue, symbols=symbols, known_at=cutoff)
                       for venue in ('twse', 'tpex')}
            day_counts = Counter()
            for alias, weight in missing.items():
                symbol = aliases[alias]
                present = [venue for venue, source in sources.items() if source['rows'].get(symbol) == 'valid_open']
                available = sum('evidence' in source for source in sources.values())
                if len(present) == 2:
                    kind = 'ambiguous_two_venues'
                elif len(present) == 1:
                    kind = 'one_open_both_sources' if available == 2 else 'one_open_other_source_unavailable'
                else:
                    kind = 'no_open_both_sources' if available == 2 else 'no_open_incomplete_sources'
                custody_counts[kind] += weight
                if not present:
                    reason_pairs[(sources['twse']['rows'].get(symbol, sources['twse']['pending'].get(symbol, 'missing')),
                                  sources['tpex']['rows'].get(symbol, sources['tpex']['pending'].get(symbol, 'missing')))] += weight
                day_counts[kind] += weight
            by_day[day] = {'counts': dict(day_counts), 'source_evidence':
                           {venue: source.get('evidence') for venue, source in sources.items()},
                           'control_open_present': {'twse_2330': sources['twse']['rows'].get('2330') == 'valid_open',
                                                    'tpex_6488': sources['tpex']['rows'].get('6488') == 'valid_open'}}
        if sum(custody_counts.values()) != 250:
            raise ValueError('custody slots mismatch')
        custody = {'counts': dict(custody_counts),
                   'no_open_reason_pairs': [{'twse': key[0], 'tpex': key[1], 'slots': value}
                                            for key, value in sorted(reason_pairs.items())], 'by_day': by_day,
                   'cutoff': 'same day 21:20 Asia/Taipei',
                   'limitations': ['retained source is a quote, not proof of execution or historical first version',
                                   'symbol identity, settlement and event coverage are not established']}
    lags = Counter(item['lag'] for item in reappeared.values())
    no_future = sum(item['scheduled_exit_day'] == days[-1] for item in queue.unresolved()
                    if (item['decision_day'], item['symbol']) not in reappeared)
    reappearance = {'first_lag_sessions': dict(sorted(lags.items())), 'reappeared': len(reappeared),
                    'not_observed_by_window_end': 250 - len(reappeared), 'no_followup_session': no_future,
                    'followup_but_no_projection': 250 - len(reappeared) - no_future,
                    'window_end': days[-1].isoformat(),
                    'limitations': ['positive projection is not an executable quote or actual sale',
                                    'window-end censorship includes exits with no subsequent observed session',
                                    'company actions and identity continuity remain unverified']}
    if args.action_leads:
        action_doc = json.loads(action_leads(secret, include_tpex=True))
        action_counts = Counter(classify_reappearance_actions(item['entry_day'], item['day'], alias,
                                                              action_doc['pairs'])
                                for (_, alias), item in reappeared.items())
        if sum(action_counts.values()) != len(reappeared):
            raise ValueError('action counts mismatch')
        reappearance['retrospective_action_leads'] = {'counts': dict(action_counts),
            'observed_at': action_doc['observed_at'], 'sources': action_doc['sources'],
            'limitations': ['no match is not action clearance', 'no execution or settlement is inferred']}
    if args.official_custody:
        by_reappearance_day = defaultdict(list)
        for (_, alias), item in reappeared.items():
            by_reappearance_day[item['day']].append(('exit', aliases[alias], item['opening']))
            by_reappearance_day[item['entry_day']].append(('entry', aliases[alias], item['entry_open']))
        reappearance_checks, entry_checks, evidence = Counter(), Counter(), {}
        for event_day, items in sorted(by_reappearance_day.items()):
            symbols = sorted({symbol for _, symbol, _ in items} | {'2330', '6488'})
            cutoff = datetime.fromisoformat(event_day.isoformat() + 'T21:20:00+08:00')
            sources = {venue: read_opens(day=event_day, venue=venue, symbols=symbols, known_at=cutoff)
                       for venue in ('twse', 'tpex')}
            evidence[event_day.isoformat()] = {'sources': {venue: source.get('evidence')
                                                          for venue, source in sources.items()},
                                               'controls': {'twse_2330': '2330' in sources['twse']['rows'],
                                                            'tpex_6488': '6488' in sources['tpex']['rows']}}
            for endpoint, symbol, opening in items:
                found = [source['rows'][symbol] for source in sources.values() if symbol in source['rows']]
                if len(found) > 1:
                    reason = 'ambiguous_two_venues'
                elif len(found) == 1:
                    reason = 'open_equal' if found[0] == opening else 'open_differs'
                else:
                    reason = 'open_not_found_or_not_custodied'
                (entry_checks if endpoint == 'entry' else reappearance_checks)[reason] += 1
        if sum(reappearance_checks.values()) != len(reappeared) or sum(entry_checks.values()) != len(reappeared):
            raise ValueError('reappearance count mismatch')
        reappearance['official_custody'] = {'exit_counts': dict(reappearance_checks),
                                             'entry_counts': dict(entry_checks), 'by_day': evidence,
                                             'cutoff': 'same day 21:20 Asia/Taipei'}
    if args.delayed_sensitivity:
        if (reappearance['official_custody']['entry_counts'] != {'open_equal': len(reappeared)}
                or reappearance['official_custody']['exit_counts'] != {'open_equal': len(reappeared)}):
            raise ValueError('scenario requires all entry and exit source values to agree')
        reappearance['delayed_price_sensitivity'] = delayed_price_sensitivity(reappeared.values())
    all_matured = None
    if args.all_matured_custody:
        needed = defaultdict(set)
        for row in matured_slots:
            needed[row['entry_day']].add(row['symbol'])
            needed[row['exit_day']].add(row['symbol'])
        classified, evidence = {}, {}
        for day, day_aliases in sorted(needed.items()):
            symbols = sorted({aliases[alias] for alias in day_aliases} | {'2330', '6488'})
            cutoff = datetime.fromisoformat(day.isoformat() + 'T21:20:00+08:00')
            sources = {venue: read_opens(day=day, venue=venue, symbols=symbols, known_at=cutoff)
                       for venue in ('twse', 'tpex')}
            evidence[day.isoformat()] = {'sources': {venue: source.get('evidence')
                                                     for venue, source in sources.items()},
                                          'controls': {'twse_2330': '2330' in sources['twse']['rows'],
                                                       'tpex_6488': '6488' in sources['tpex']['rows']}}
            for alias in day_aliases:
                classified[(day, alias)] = classify_official_open(aliases[alias], opening_by_day[(day, alias)], sources)
        endpoint_counts, joint_counts = Counter(), Counter()
        for row in matured_slots:
            entry = classified[(row['entry_day'], row['symbol'])]
            exit_status = classified[(row['exit_day'], row['symbol'])]
            endpoint_counts['entry:' + entry] += 1
            endpoint_counts['exit:' + exit_status] += 1
            joint_counts['both_equal' if entry == exit_status == 'open_equal' else 'one_or_both_unverified'] += 1
        if len(matured_slots) != 21130 or sum(joint_counts.values()) != len(matured_slots):
            raise ValueError('matured custody denominator mismatch')
        all_matured = {'slots': len(matured_slots), 'endpoint_counts': dict(endpoint_counts),
                       'joint_counts': dict(joint_counts), 'by_day': evidence,
                       'cutoff': 'each endpoint day 21:20 Asia/Taipei',
                       'limitations': ['quote equality does not prove execution, identity, action or PIT',
                                       'slots overlap and are not independent samples']}
    print(json.dumps({'counts': dict(totals), 'custody': custody, 'reappearance': reappearance,
                      'all_matured_official_custody': all_matured,
                      'projection_sha256': EXPECTED, 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['classification is relative to supplied shard and projection rules',
                                      'no source row does not prove a halt, delisting or data absence elsewhere',
                                      'no prices, labels, or stock identities are exported']}))


if __name__ == '__main__':
    main()
