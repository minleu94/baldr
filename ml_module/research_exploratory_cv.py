"""從隔離事後候選組建時間折；不修改嚴格 PIT 訓練路徑。"""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation

TAIPEI = timezone(timedelta(hours=8))
FEATURES = ('amount_ratio_5_20', 'mean_intraday_range_20')
FLOW_FEATURES = ('foreign_net_turnover_ratio_5', 'foreign_net_turnover_ratio_20',
                 'foreign_positive_buy_streak', 'trust_net_turnover_ratio_5',
                 'trust_net_turnover_ratio_20', 'trust_positive_buy_streak')
CREDIT_FEATURES = ('margin_balance_change_20', 'short_balance_change_20')


def prepare_fold(document, *, start, end, purge_sessions=20, feature_mode='price', flow_lag=None,
                 require_flow_lag=None, require_credit_lag=None):
    """前擴訓練、交易日 purge、成熟時鐘，預測名單不讀未來目標。"""
    if (not isinstance(start, date) or not isinstance(end, date) or start > end
            or type(purge_sessions) is not int or purge_sessions < 0
            or feature_mode not in ('price', 'flow', 'flow_credit')
            or flow_lag not in (None, '1', '2') or require_flow_lag not in (None, '1', '2')
            or require_credit_lag not in (None, '1', '2')
            or (feature_mode in ('flow', 'flow_credit') and flow_lag is None)
            or (feature_mode == 'price' and flow_lag is not None)
            or (feature_mode in ('flow', 'flow_credit') and require_flow_lag not in (None, flow_lag))
            or (feature_mode == 'flow_credit' and require_credit_lag != flow_lag)
            or (require_credit_lag is not None and (flow_lag or require_flow_lag) != require_credit_lag)
            or document.get('metadata', {}).get('formal_pit') is not False
            or document.get('metadata', {}).get('cloud_upload_authorized') is not False):
        raise ValueError('invalid exploratory scope')
    days = document['days']
    sessions = [date.fromisoformat(item['day']) for item in days]
    if sessions != sorted(set(sessions)) or start not in sessions or end not in sessions:
        raise ValueError('invalid session calendar')
    first = sessions.index(start)
    if first < purge_sessions:
        raise ValueError('insufficient purge history')
    latest_train = sessions[first - purge_sessions] if purge_sessions else start
    cutoff = datetime.combine(start, time.min, TAIPEI)
    selected_lag = flow_lag if feature_mode in ('flow', 'flow_credit') else require_flow_lag
    training, prediction, counts = [], [], Counter()
    for day, batch in zip(sessions, days, strict=True):
        if date.fromisoformat(batch['window_last']) >= day:
            raise ValueError('feature window crosses decision')
        group = 'training' if day < latest_train else 'prediction' if start <= day <= end else None
        if group is None:
            continue
        if group == 'training' and batch['group'] != 'train':
            raise ValueError('training uses outer test')
        if len({row['symbol'] for row in batch['rows']}) != len(batch['rows']):
            raise ValueError('duplicate symbol')
        stamp = datetime.combine(day, time(21, 20), TAIPEI)
        for row in batch['rows']:
            counts[group + '_universe'] += 1
            values = row.get('features', {})
            try:
                numbers = tuple(Decimal(values[name]) for name in FEATURES)
                if any(not value.is_finite() for value in numbers):
                    raise ValueError('nonfinite')
            except (InvalidOperation, TypeError, ValueError, KeyError):
                counts[group + '_missing_features'] += 1
                continue
            if selected_lag is not None:
                try:
                    flow = row['flow_lags'][selected_lag]
                    if any(flow[name]['source_state'] not in ('listed', 'otc') for name in FLOW_FEATURES):
                        raise ValueError('missing or ambiguous flow')
                    if len({flow[name]['source_state'] for name in FLOW_FEATURES}) != 1:
                        raise ValueError('mixed market flow')
                    flow_numbers = tuple(Decimal(flow[name]['value']) for name in FLOW_FEATURES)
                    if any(not value.is_finite() for value in flow_numbers):
                        raise ValueError('nonfinite flow')
                except (InvalidOperation, TypeError, ValueError, KeyError):
                    counts[group + '_missing_flow'] += 1
                    continue
                if feature_mode in ('flow', 'flow_credit'):
                    numbers += flow_numbers
            if require_credit_lag is not None:
                try:
                    credit = row['credit_factor_lags'][require_credit_lag]['values']
                    credit_numbers = tuple(Decimal(credit[name]) for name in CREDIT_FEATURES)
                    if any(not value.is_finite() for value in credit_numbers):
                        raise ValueError('nonfinite credit')
                except (InvalidOperation, TypeError, ValueError, KeyError):
                    counts[group + '_missing_credit'] += 1
                    continue
                if feature_mode == 'flow_credit':
                    numbers += credit_numbers
            projected = {'decision_at': stamp, 'symbol': row['symbol'], 'features': numbers}
            if group == 'prediction':
                # 不讀候選狀態、目標及結果時鐘；標籤未解不可改變預測池。
                prediction.append(projected)
                continue
            if row.get('candidate_state') != 'eligible_assumption':
                counts['training_unresolved'] += 1
                continue
            maturity = datetime.fromisoformat(row['assumed_label_maturity_at'])
            if maturity.utcoffset() is None or maturity <= stamp:
                raise ValueError('invalid maturity')
            if maturity >= cutoff:
                counts['training_not_mature'] += 1
                continue
            target = Decimal(row['target'])
            if not target.is_finite():
                raise ValueError('invalid target')
            training.append({**projected, 'target': target, 'assumed_maturity_at': maturity})
    names = FEATURES + (FLOW_FEATURES if feature_mode in ('flow', 'flow_credit') else ())
    if feature_mode == 'flow_credit':
        names += CREDIT_FEATURES
    return {'train': training, 'predict': prediction, 'counts': dict(counts), 'cutoff': cutoff,
            'feature_names': names, 'feature_mode': feature_mode, 'flow_lag': flow_lag,
            'require_flow_lag': require_flow_lag,
            'require_credit_lag': require_credit_lag,
            'candidate_only': True, 'formal_pit': False, 'cloud_upload_authorized': False,
            'training_authorized': False, 'promotion_eligible': False}
