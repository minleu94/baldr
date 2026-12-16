"""限定事後情境外折的資料組裝；不變更正式或嚴格研究路徑。"""
from collections import Counter
from datetime import datetime
from decimal import Decimal
from typing import Callable, Mapping, Sequence


def _aware(value):
    return isinstance(value, datetime) and value.utcoffset() is not None


def assemble_exploratory_fold(rows: Sequence[Mapping], *, cutoff: datetime, research_at: datetime,
                              feature_names: Sequence[str], source_verified: Callable) -> dict:
    """分開假設時鐘與實際取得時鐘；測試集不讀取或輸出未來標籤。

    呼叫端須固定輸入與分母並核實來源、假設及上傳權利；回傳不授雲端
    上傳或正式資格。訓練資料僅接受明示的已成熟價格情境。
    """
    names = tuple(feature_names)
    if (not _aware(cutoff) or not _aware(research_at) or cutoff > research_at
            or not names or len(set(names)) != len(names)
            or any(not isinstance(n, str) or not n for n in names)
            or not callable(source_verified)):
        raise ValueError('invalid exploratory fold scope')
    train, test, excluded = [], [], Counter()
    identities = set()
    for row in rows:
        decision = row.get('decision_at')
        symbol = row.get('symbol')
        if not _aware(decision) or decision > research_at or not isinstance(symbol, str) or not symbol.strip():
            raise ValueError('invalid decision identity')
        key = (decision, symbol)
        if key in identities:
            raise ValueError('duplicate decision identity')
        identities.add(key)
        available, observed = row.get('feature_assumed_available_at'), row.get('feature_source_observed_at')
        values = row.get('features')
        if (not _aware(available) or not _aware(observed) or available > decision or observed > research_at
                or not isinstance(values, Mapping)
                or not isinstance(row.get('feature_source_ref'), str) or not row['feature_source_ref'].strip()):
            excluded['invalid_feature_provenance_or_clock'] += 1
            continue
        feature_evidence = {key: row[key] for key in ('decision_at', 'symbol', 'features',
                            'feature_assumed_available_at', 'feature_source_observed_at', 'feature_source_ref')}
        if source_verified('feature', feature_evidence, research_at) is not True:
            excluded['feature_source_unverified'] += 1
            continue
        if any(name not in values or not isinstance(values[name], Decimal)
               or not values[name].is_finite() for name in names):
            excluded['feature_missing'] += 1
            continue
        projected = {'decision_at': decision, 'symbol': symbol,
                     'features': tuple(values[name] for name in names)}
        if decision >= cutoff:
            # 任何測試列結果都不得影響進入候選池或預測。
            test.append(projected)
            continue
        outcome = row.get('outcome')
        if not isinstance(outcome, Mapping) or outcome.get('scenario_state') != 'price_only_assumption':
            excluded['outcome_unresolved'] += 1
            continue
        maturity, source_at = outcome.get('assumed_maturity_at'), outcome.get('source_observed_at')
        if not _aware(maturity) or maturity <= decision or not _aware(source_at) or source_at > research_at:
            excluded['invalid_outcome_clock'] += 1
            continue
        if maturity >= cutoff:
            excluded['outcome_not_mature'] += 1
            continue
        target = outcome.get('assumed_net_return')
        if not isinstance(target, Decimal) or not target.is_finite():
            excluded['invalid_outcome_value'] += 1
            continue
        if source_verified('outcome', row, research_at) is not True:
            excluded['outcome_source_unverified'] += 1
            continue
        train.append({**projected, 'target': target, 'assumed_maturity_at': maturity,
                      'outcome_source_observed_at': source_at})
    return {'features': names, 'train': train, 'test': test, 'excluded': dict(excluded),
            'input_rows': len(rows), 'candidate_only': True, 'formal_pit': False,
            'cloud_upload_authorized': False, 'promotion_eligible': False,
            'basis': 'retrospective_assumed_clocks_and_price_scenario'}
