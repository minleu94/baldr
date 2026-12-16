"""巢狀訓練擬合前，按折次重算完整聲明母體的 PIT 覆蓋。"""
from dataclasses import dataclass
from datetime import datetime
from typing import Callable, Mapping, Sequence

from ml_module.research_feature_matrix_qualification import qualify_matrix
from ml_module.research_pit_coverage import coverage_from_matrix
from ml_module.research_training_dataset import TAIPEI


@dataclass(frozen=True)
class NestedCoverageGate:
    connection: object
    records: Sequence
    expected_universe: Mapping
    feature_verified: Callable

    def verify_rows(self, *, rows: Sequence, candidates: Sequence, features: Sequence[str], mode: str) -> None:
        """逐列重驗決策時的全部特徵資格，不用整體覆蓋率代替。"""
        if (not callable(self.feature_verified) or mode not in ('main', 'proxy_sensitivity')
                or list(features) != [record.feature_id for record in self.records]):
            raise ValueError('invalid nested qualification scope')
        indexed = {(item.decision_at, item.feature_row.symbol): item for item in candidates}
        if len(indexed) != len(candidates):
            raise ValueError('duplicate nested qualification candidate')
        keys = [(row.get('decision_at'), row.get('symbol')) for row in rows]
        if not keys or len(set(keys)) != len(keys) or any(key not in indexed for key in keys):
            raise ValueError('nested qualification rows missing or duplicated')
        selected = [indexed[key] for key in keys]
        stamps = {}
        for item in selected:
            stamp = item.decision_at
            if (not isinstance(stamp, datetime) or stamp.utcoffset() is None
                    or stamp.astimezone(TAIPEI).date() != item.feature_row.day):
                raise ValueError('invalid nested qualification decision clock')
            stamps[(item.feature_row.day, item.feature_row.symbol)] = stamp
        def verified(interval, day):
            return self.feature_verified(interval, stamps[(day, interval.symbol)]) is True
        matrix = qualify_matrix(self.connection, [item.feature_row for item in selected], self.records,
                                evidence_verified=verified, require_proxy_evidence=True)
        qualified = matrix['main_rows' if mode == 'main' else 'proxy_rows']
        if not qualified.all():
            raise ValueError('nested fold contains unqualified feature row')

    def verify(self, *, cutoff: datetime, candidates: Sequence, sessions: Sequence, features: Sequence[str], mode: str) -> dict:
        """僅讀訓練截止前資料；來源、母體及日曆真實性仍須由呼叫端證明。"""
        if (cutoff.utcoffset() is None or not callable(self.feature_verified)
                or list(features) != [record.feature_id for record in self.records]):
            raise ValueError('invalid nested coverage scope')
        local_day = cutoff.astimezone(TAIPEI).date()
        days = [day for day in sessions if day < local_day]
        if not days or any(day not in self.expected_universe for day in days):
            raise ValueError('nested coverage calendar or universe incomplete')
        day_set = set(days)
        selected = [item for item in candidates if item.feature_row.day in day_set]
        identities = [(item.feature_row.day, item.feature_row.symbol) for item in selected]
        if len(set(identities)) != len(identities):
            raise ValueError('duplicate nested coverage identity')
        stamps = {}
        for item in selected:
            stamp = item.decision_at
            if (stamp.utcoffset() is None or stamp >= cutoff
                    or stamp.astimezone(TAIPEI).date() != item.feature_row.day):
                raise ValueError('invalid nested coverage decision clock')
            stamps[(item.feature_row.day, item.feature_row.symbol)] = stamp
        def verified(interval, day):
            return self.feature_verified(interval, stamps[(day, interval.symbol)]) is True
        matrix = qualify_matrix(self.connection, [item.feature_row for item in selected], self.records,
                                evidence_verified=verified, require_proxy_evidence=True)
        report = coverage_from_matrix(matrix, mode=mode, sessions=days,
                                      expected_universe={day: self.expected_universe[day] for day in days},
                                      expected_features=list(features))
        if report['training_upload_blocked']:
            raise ValueError('nested coverage gate blocked fit: ' + report['gate_status'])
        return report
