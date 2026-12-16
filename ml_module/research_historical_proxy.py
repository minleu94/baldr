"""將事後取得的歷史籌碼列轉為隔離敏感度候選，不更改實際觀察時鐘。"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Mapping

TAIPEI = timezone(timedelta(hours=8))
FIELDS = {'institutional_flows': ('foreign_investor_net', 'investment_trust_net', 'dealer_net'),
          'credit_transactions': ('margin_balance', 'short_balance')}


def historical_proxy_features(mapped: Mapping, *, decision_at: datetime, lag: int,
                              sessions: tuple[date, ...],
                              allowed_versions: Mapping[str, frozenset[str]]) -> dict:
    """將逐股來源映射為 C 候選，衝突、缺值、版本與明示晚可得逐欄拒絕。

    映射須由共同交易日曆產出。真正擷取時鐘維持原值，若晚於決策則明示
    回補假設；T-1 假設不能證明歷史版本。此函式不授 PIT 或上傳資格。
    """
    if (decision_at.utcoffset() is None or lag not in (1, 2)
            or decision_at.astimezone(TAIPEI).date().isoformat() != mapped.get('decision_day')
            or not isinstance(mapped.get('symbol'), str) or not mapped['symbol'].strip()):
        raise ValueError('invalid decision scope')
    part = mapped['lags'][str(lag)]
    source_day = date.fromisoformat(part['source_day'])
    decision_day = decision_at.astimezone(TAIPEI).date()
    if (not sessions or list(sessions) != sorted(set(sessions))
            or decision_day not in sessions or sessions.index(decision_day) < lag
            or sessions[sessions.index(decision_day) - lag] != source_day):
        raise ValueError('source date must precede decision')
    values, evidence, excluded = {}, {}, {}
    for table, names in FIELDS.items():
        item = part['tables'][table]
        sources = item['sources']
        for name in names:
            value = item['fields'][name]
            reason = None
            stamps = []
            if value['status'] not in ('single_source', 'equal'):
                reason = value['status']
            elif type(value['value']) is not int:
                reason = 'non_integer_value'
            elif not sources:
                reason = 'missing_source'
            else:
                source_values = [source['values'].get(name) for source in sources.values()
                                 if source['values'].get(name) is not None]
                if (not source_values or any(type(v) is not int or v != value['value'] for v in source_values)
                        or value['status'] != ('single_source' if len(source_values) == 1 else 'equal')):
                    excluded[name] = 'source_value_mismatch'
                    continue
                for source_name, source in sources.items():
                    if source['values'].get(name) is None:
                        continue
                    try:
                        observed = datetime.fromisoformat(source['observed_at'])
                        available_text = source.get('available_date')
                        available_day = date.fromisoformat(available_text) if available_text else None
                        if observed.utcoffset() is None or observed.astimezone(TAIPEI).date() < source_day:
                            raise ValueError('timezone required')
                        if source['source_version'] not in allowed_versions.get(table, frozenset()):
                            reason = 'source_version_unapproved'
                        elif available_day and datetime.combine(available_day + timedelta(days=1),
                                                                time.min, TAIPEI) > decision_at:
                            reason = 'declared_availability_after_decision'
                        stamps.append({'source': source_name, 'version': source['source_version'],
                                       'observed_at': observed.isoformat(),
                                       'available_date': available_text,
                                       'observed_after_decision': observed > decision_at})
                    except (KeyError, TypeError, ValueError):
                        reason = 'invalid_source_clock'
                        break
                if not stamps and reason is None:
                    reason = 'no_field_provenance'
            if reason:
                excluded[name] = reason
            else:
                values[name] = Decimal(value['value'])
                evidence[name] = stamps
    return {'decision_at': decision_at, 'symbol': mapped['symbol'], 'source_day': source_day,
            'lag_sessions': lag, 'values': values, 'source_evidence': evidence, 'excluded': excluded,
            'tier': 'C_proxy_only', 'formal_pit': False, 'promotion_eligible': False,
            'limitations': ['retrospective availability assumption, historical revision not proven',
                            'identity, units, calendar, corporate actions and license not verified']}
