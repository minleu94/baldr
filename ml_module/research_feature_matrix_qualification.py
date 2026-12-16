"""將逐日區間資格套用到研究特徵矩陣，未知值預設拒絕。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import sqlite3
from typing import Callable, Mapping, Sequence

import numpy as np

from ml_module.feature_eligibility import FeatureEligibilityRecord
from ml_module.pit_interval_qualification import QualificationInterval, eligible, lookup_intervals

FORMAL = 1
MAIN = 2
PROXY = 4


@dataclass(frozen=True)
class FeatureRow:
    day: date
    symbol: str
    values: Mapping[str, Decimal | int | None]


def qualify_matrix(connection: sqlite3.Connection, rows: Sequence[FeatureRow],
                   records: Sequence[FeatureEligibilityRecord], *,
                   evidence_verified: Callable[[QualificationInterval, date], bool] | None = None,
                   require_proxy_evidence: bool = False) -> dict:
    """產生逐格 uint8 權限位元與全必需特徵皆合格的逐列遮罩。

    A/B 僅在每個決策日的外部證據驗證通過後放行；C 只標示代理敏感度。
    預設 C 僅為未驗證的代理候選；供訓練或上傳時必須設為 require_proxy_evidence。
    呼叫端負責提供當時母體、完整來源和可信證據驗證器。
    """
    names = [record.feature_id for record in records]
    if type(require_proxy_evidence) is not bool or not names or len(set(names)) != len(names):
        raise ValueError('必需特徵須非空且唯一')
    identities = [(row.day, row.symbol) for row in rows]
    if len(set(identities)) != len(identities) or any(not row.symbol.strip() for row in rows):
        raise ValueError('股票日期須非空且唯一')
    bits = np.zeros((len(rows), len(records)), dtype=np.uint8)
    reasons: list[list[str]] = []
    for i, row in enumerate(rows):
        day_reasons = []
        for j, record in enumerate(records):
            value = row.values.get(record.feature_id)
            if (type(value) not in (int, Decimal) or isinstance(value, Decimal) and not value.is_finite()):
                day_reasons.append('missing_or_invalid_value')
                continue
            matches = lookup_intervals(connection, row.symbol, record.feature_id, row.day)
            if len(matches) != 1:
                day_reasons.append('missing_interval' if not matches else 'overlapping_intervals')
                continue
            item = matches[0]
            verified = False
            if (item.tier in ('A', 'B') or item.tier == 'C' and require_proxy_evidence) and evidence_verified is not None:
                verified = evidence_verified(item, row.day) is True
            check = lambda _item: verified
            if eligible(record, matches, row.symbol, row.day, formal=True, evidence_verified=check):
                bits[i, j] |= FORMAL
            if eligible(record, matches, row.symbol, row.day, formal=False, evidence_verified=check):
                bits[i, j] |= MAIN
            if (item.tier == 'C' and (not require_proxy_evidence or verified)
                    and eligible(record, matches, row.symbol, row.day, formal=False, include_proxy=True)):
                bits[i, j] |= PROXY
            day_reasons.append('eligible' if bits[i, j] else 'ineligible_feature_or_evidence')
        reasons.append(day_reasons)
    return {'features': names, 'identities': identities, 'bits': bits, 'reasons': reasons,
            'formal_rows': np.all((bits & FORMAL) != 0, axis=1),
            'main_rows': np.all((bits & MAIN) != 0, axis=1),
            'proxy_rows': np.all((bits & (MAIN | PROXY)) != 0, axis=1),
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
