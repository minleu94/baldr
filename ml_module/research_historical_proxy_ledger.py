"""將 C 代理候選映射到既有逐欄研究契約，不授予訓練資格。"""
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Callable, Mapping, Sequence

from ml_module.pit_interval_qualification import QualificationInterval
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_historical_proxy import FIELDS, TAIPEI


def build_proxy_ledger_candidate(candidate: Mapping, records: Sequence, *,
                                 unit_verified: Callable[[str, str, Mapping], bool] | None = None) -> dict:
    """為已產生的候選建立單日 C 區間及可核對的來源封套。

    區間與封套僅供研究組裝；呼叫端仍須驗證來源、母體與資料權利。
    本函式不回傳可放行訓練或上傳的證據驗證器。
    """
    decision = candidate.get('decision_at')
    if (candidate.get('tier') != 'C_proxy_only' or candidate.get('formal_pit') is not False
            or candidate.get('promotion_eligible') is not False
            or not isinstance(decision, datetime) or decision.utcoffset() is None
            or not isinstance(candidate.get('symbol'), str) or not candidate['symbol'].strip()):
        raise ValueError('invalid proxy candidate')
    names = {name: f'{table}.{name}' for table, fields in FIELDS.items() for name in fields}
    record_ids = [record.feature_id for record in records]
    if len(record_ids) != len(set(record_ids)):
        raise ValueError('duplicate feature records')
    by_id = {record.feature_id: record for record in records}
    source_day = candidate['source_day']
    values, intervals, envelopes = {}, [], {}
    excluded = dict(candidate['excluded'])
    for name, value in candidate['values'].items():
        feature = names.get(name)
        if feature is None:
            raise ValueError('unknown candidate feature')
        if feature not in by_id:
            continue
        if not by_id[feature].is_numeric_feature:
            raise ValueError('feature not authorized as numeric research input')
        proof = candidate['source_evidence'].get(name)
        if not proof:
            raise ValueError('missing source evidence')
        if (unit_verified is None or not isinstance(getattr(by_id[feature], 'unit', None), str)
                or unit_verified(feature, by_id[feature].unit, candidate) is not True):
            excluded[name] = 'unit_unverified'
            continue
        payload = {'symbol': candidate['symbol'], 'feature_id': feature,
                   'decision_at': decision.isoformat(), 'source_day': source_day.isoformat(),
                   'lag_sessions': candidate['lag_sessions'], 'value': str(value),
                   'source_evidence': proof, 'tier': 'C_proxy_only'}
        raw = json.dumps(payload, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()
        evidence_id = 'sha256:' + hashlib.sha256(raw).hexdigest()
        day = decision.astimezone(TAIPEI).date()
        intervals.append(QualificationInterval(candidate['symbol'], feature, day, day, 'C', evidence_id,
                                               'retrospective_source_assumption'))
        values[feature] = value
        envelopes[evidence_id] = payload
    return {'row': FeatureRow(decision.astimezone(TAIPEI).date(), candidate['symbol'], values),
            'intervals': intervals, 'evidence': envelopes, 'excluded': excluded,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'training_authorized': False}


def verify_proxy_research_evidence(interval: QualificationInterval, decision_at: datetime, *,
                                   envelope: Mapping, research_at: datetime, sessions: Sequence[date],
                                   source_verified: Callable[[Mapping, datetime], bool]) -> bool:
    """核實 C 候選封套及事後來源，供隔離敏感度驗證使用。

    來源可於決策之後取得，但必須不晚於研究時鐘。source_verified 必須
    獨立核對來源值、證券身分、單位、用途授權與版本，不能僅檢查雜湊。
    成功只支持 C 敏感度，不證實資料在歷史決策時可得。
    """
    if (interval.tier != 'C' or decision_at.utcoffset() is None or research_at.utcoffset() is None
            or not callable(source_verified) or research_at < decision_at):
        return False
    try:
        raw = json.dumps(envelope, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode()
        day = decision_at.astimezone(TAIPEI).date()
        source_day = date.fromisoformat(envelope['source_day'])
        lag = envelope['lag_sessions']
        value = Decimal(envelope['value'])
        if (interval.evidence_id != 'sha256:' + hashlib.sha256(raw).hexdigest()
                or envelope['tier'] != 'C_proxy_only' or envelope['symbol'] != interval.symbol
                or envelope['feature_id'] != interval.feature_id
                or datetime.fromisoformat(envelope['decision_at']) != decision_at
                or interval.start != day or interval.end != day
                or type(lag) is not int or lag not in (1, 2)
                or not sessions or list(sessions) != sorted(set(sessions))
                or day not in sessions or sessions.index(day) < lag
                or sessions[sessions.index(day) - lag] != source_day
                or not value.is_finite() or value != value.to_integral_value()):
            return False
        sources = envelope['source_evidence']
        if not isinstance(sources, list) or not sources:
            return False
        for source in sources:
            observed = datetime.fromisoformat(source['observed_at'])
            available = source.get('available_date')
            if (observed.utcoffset() is None or observed.astimezone(TAIPEI).date() < source_day
                    or observed > research_at
                    or source['observed_after_decision'] is not (observed > decision_at)
                    or not source['source'] or not source['version']):
                return False
            if available and datetime.combine(date.fromisoformat(available) + timedelta(days=1),
                                               time.min, TAIPEI) > decision_at:
                return False
        return source_verified(envelope, research_at) is True
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError):
        return False
