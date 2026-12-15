"""將月營收時間與新鮮度檢查接入隔離矩陣，僅允許事後代理。"""
from datetime import date, datetime
import hashlib
import json

from ml_module.pit_interval_qualification import QualificationInterval
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_monthly_revenue import TAIPEI, RevenueObservation, revenue_features_with_freshness

FEATURES = ('revenue_mom', 'revenue_yoy', 'revenue_yoy_acceleration', 'revenue_avg3_vs_avg12')


def revenue_proxy_rows(observations: dict[str, list[RevenueObservation]], *, decision_at: datetime,
                       max_age_months: int) -> tuple[list[FeatureRow], list[QualificationInterval]]:
    """完整候選均保留；C 僅為代理敏感度，來源與母體須另驗。"""
    if (decision_at.utcoffset() is None or not observations or type(max_age_months) is not int
            or max_age_months < 1):
        raise ValueError('invalid decision clock or candidate universe')
    day = decision_at.astimezone(TAIPEI).date()
    rows, intervals = [], []
    for symbol, source in observations.items():
        if not isinstance(symbol, str) or not symbol.strip() or not isinstance(source, list):
            raise ValueError('invalid symbol or observations')
        # 只在已知時鐘後檢查數值與期別；未來版本內容不應改變先前結果。
        visible = []
        invalid = False
        for item in source:
            if (not isinstance(item, RevenueObservation) or not isinstance(item.available_at, datetime)
                    or item.available_at.utcoffset() is None):
                invalid = True
                break
            if item.available_at <= decision_at:
                visible.append(item)
        if not invalid:
            invalid = any(not isinstance(item.period, str) or type(item.announced_date) is not date
                          or not isinstance(item.source_ref, str) for item in visible)
        if not invalid:
            try:
                result = revenue_features_with_freshness(visible, decision_at, max_age_months=max_age_months)
            except ValueError:
                invalid = True
        if invalid:
            payload = json.dumps([symbol, decision_at.isoformat(), 'invalid_revenue_observation'],
                                 ensure_ascii=False, separators=(',', ':')).encode('utf8')
            digest = hashlib.sha256(payload).hexdigest()
            values = {}
            for name in FEATURES:
                feature = 'revenue_proxy.' + name
                values[feature] = None
                intervals.append(QualificationInterval(symbol, feature, day, day, 'D', digest,
                                                       'invalid_revenue_observation'))
            rows.append(FeatureRow(day, symbol, values))
            continue
        eligible = [item for item in visible if item.announced_date < day]
        # 日級帳本不能表達日內可得時間，任一輸入同日取得時不授日級 C。
        day_safe = all(item.available_at.astimezone(TAIPEI).date() < day for item in eligible)
        receipt = sorted((item.period, str(item.value), item.announced_date.isoformat(),
                          item.available_at.isoformat(), item.source_ref) for item in eligible)
        payload = json.dumps([symbol, day.isoformat(), max_age_months, receipt], ensure_ascii=False,
                             separators=(',', ':')).encode('utf8')
        digest = hashlib.sha256(payload).hexdigest()
        values = {}
        for name in FEATURES:
            feature = 'revenue_proxy.' + name
            value = result['values'].get(name)
            values[feature] = value if day_safe else None
            qualified = value is not None and day_safe
            reason = ('same_day_input_not_day_safe' if value is not None and not day_safe else
                      'retrospective_revenue_proxy' if qualified else
                      result['status'] if result['status'] != 'eligible_values' else 'missing_factor_inputs')
            intervals.append(QualificationInterval(symbol, feature, day, day, 'C' if qualified else 'D',
                                                   digest, reason))
        rows.append(FeatureRow(day, symbol, values))
    return rows, intervals
