"""當期現況與公司名錄交叉診斷；不推定未列限制即為可交易。"""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path

from scripts.research.read_prospective_company_listings import read_listings
from ml_module.research_tradability_events import TradingEvent, observed_status

TAIPEI = timezone(timedelta(hours=8))

ROOT = Path('output/tasks/p0-ml-research-20261215/current_status_20261216_v1/cms_20261215T182724240162Z-f836382991')
DENOMINATOR = Path('output/tasks/p0-ml-research-20261215/prospective_denominator_20261216_v3/denominator.json')


def main() -> None:
    root = ROOT.resolve()
    now = datetime.now(timezone.utc)
    manifest = json.loads((root / 'manifest.json').read_bytes())
    snapshot_raw = (root / 'snapshot.json').read_bytes()
    if manifest['snapshot_sha256'] != 'sha256:' + hashlib.sha256(snapshot_raw).hexdigest():
        raise ValueError('snapshot digest mismatch')
    snapshot = json.loads(snapshot_raw)
    if (snapshot['scope'] != 'current_only' or snapshot['pit_eligible'] is not False
            or snapshot['partial_failure'] is not False):
        raise ValueError('unexpected status scope')
    sources = manifest['raw_sources']
    if len(sources) != 15 or len({item['source_id'] for item in sources}) != len(sources):
        raise ValueError('unexpected source inventory')
    for item in sources:
        raw = Path(item['raw_path']).resolve()
        captured = datetime.fromisoformat(item['captured_at'])
        if (not raw.is_relative_to(root) or item['status'] != 'captured' or item['parse_status'] != 'parsed'
                or captured.utcoffset() is None or captured > now
                or item['raw_sha256'] != 'sha256:' + hashlib.sha256(raw.read_bytes()).hexdigest()):
            raise ValueError('invalid raw source evidence')
    cohort = read_listings(DENOMINATOR, decision_at=now)['companies']
    status_by_key = {}
    for item in snapshot['securities']:
        key = (item['market'], item['symbol'])
        if key in status_by_key:
            raise ValueError('duplicate market/symbol')
        status_by_key[key] = item
    listing, restriction, missing = Counter(), Counter(), 0
    possible_suspension = set()
    notice_states = Counter()
    notice_and_event_states = Counter()
    source_by_id = {item['source_id']: item for item in sources}
    for symbol, company in cohort.items():
        item = status_by_key.get((company['market'], symbol))
        if item is None:
            missing += 1
            notice_states['unknown'] += 1
            notice_and_event_states['unknown'] += 1
            continue
        listing[item['listing_status']] += 1
        for kind in {entry['restriction_type'] for entry in item['trading_restrictions']}:
            restriction[kind] += 1
        if any(entry['restriction_type'] in ('trading_suspension', 'trading_suspension_notice',
                                             'trading_suspension_event')
               for entry in item['trading_restrictions']):
            possible_suspension.add(symbol)
        events, notice_events = [], []
        for entry in item['trading_restrictions']:
            if entry['restriction_type'] not in ('trading_suspension_notice', 'trading_suspension_event'):
                continue
            source = source_by_id.get(entry['source_id'])
            observed = datetime.fromisoformat(entry['observed_at'])
            if (source is None or entry['raw_sha256'] != source['raw_sha256']
                    or observed != datetime.fromisoformat(source['captured_at'])):
                raise ValueError('notice source linkage mismatch')
            if entry.get('effective_from'):
                effective = datetime.combine(date.fromisoformat(entry['effective_from']) + timedelta(days=1),
                                             time.min, TAIPEI)
                event = TradingEvent(symbol, company['market'], 'halt', effective, observed, source['raw_sha256'])
                events.append(event)
                if entry['restriction_type'] == 'trading_suspension_notice':
                    notice_events.append(event)
            if entry.get('resumed_on'):
                resume = datetime.combine(date.fromisoformat(entry['resumed_on']) + timedelta(days=1),
                                          time.min, TAIPEI)
                event = TradingEvent(symbol, company['market'], 'resume', resume, observed, source['raw_sha256'])
                events.append(event)
                if entry['restriction_type'] == 'trading_suspension_notice':
                    notice_events.append(event)
        notice_states[observed_status(symbol, company['market'], now, notice_events)] += 1
        notice_and_event_states[observed_status(symbol, company['market'], now, events)] += 1
    print(json.dumps({'observed_at': now.isoformat(), 'cohort_count': len(cohort),
                      'snapshot_missing': missing, 'listing_status': dict(listing),
                      'restriction_reported_by_type': dict(restriction),
                      'conservative_any_suspension_report': len(possible_suspension),
                      'all_other_candidates_tradability_unknown': len(cohort) - len(possible_suspension),
                      'notice_only_research_states': dict(notice_states),
                      'notice_and_events_research_states': dict(notice_and_event_states),
                      'snapshot_sha256': manifest['snapshot_sha256'], 'sources_verified': len(sources),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['現況或近期來源，不證每筆限制今日有效或歷史 PIT',
                                      '停牌報告含已恢復與歷史事件，僅作過度保守排除線索',
                                      '公告及事件來源不保證完整，停牌狀態非實際停牌認證',
                                      '缺少限制不證可交易，種類可重疊；未排名或訓練',
                                      '未獨立重解析全部來源或核完整普通股與執行容量']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
