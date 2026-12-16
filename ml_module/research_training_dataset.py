"""隔離研究資料組裝；資格與標籤時間未經憑證核驗即拒絕。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import sqlite3
from typing import Callable, Sequence

from ml_module.feature_eligibility import FeatureEligibilityRecord
from ml_module.pit_interval_qualification import QualificationInterval
from ml_module.research_feature_matrix_qualification import FeatureRow, MAIN, PROXY, qualify_matrix
from ml_module.research_outcome_labels import OutcomeEvidence, build_outcome_label

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class TrainingCandidate:
    feature_row: FeatureRow
    decision_at: datetime
    outcome: OutcomeEvidence | None


def _feature_reasons(qualification: dict, index: int, mode: str) -> dict[str, str]:
    result = {}
    for j, name in enumerate(qualification['features']):
        bits = int(qualification['bits'][index, j])
        if bits & MAIN or mode == 'proxy_sensitivity' and bits & PROXY:
            result[name] = 'eligible'
        elif bits & PROXY:
            result[name] = 'proxy_only'
        else:
            result[name] = qualification['reasons'][index][j]
    return result


def assemble_training_rows(connection: sqlite3.Connection, candidates: Sequence[TrainingCandidate],
                           records: Sequence[FeatureEligibilityRecord], *, sessions: Sequence[date],
                           training_cutoff: datetime,
                           feature_verified: Callable[[QualificationInterval, datetime], bool] | None = None,
                           outcome_verified: Callable[[OutcomeEvidence, datetime], bool] | None = None,
                           mode: str = 'main', stress: str | None = None) -> dict:
    """先依特徵資格選候選，再排除截止前尚未成熟或未驗證的標籤。

    僅回傳 Decimal 研究資料；不作 fit、橫斷面排名、缺值補齊或正式晉升。
    呼叫端須證明日曆與候選母體完整、證據驗證器有效；停牌／下市缺標籤
    可能構成選樣偏誤，必須另外稽核，不能據此宣稱可交易績效。
    """
    if (training_cutoff.utcoffset() is None or not sessions or list(sessions) != sorted(set(sessions))
            or mode not in ('main', 'proxy_sensitivity') or (stress is not None and mode != 'proxy_sensitivity')
            or stress not in (None, 'loss_50_pct', 'loss_85_pct', 'loss_100_pct')):
        raise ValueError('invalid calendar, cutoff or research mode')
    session_positions = {day: index for index, day in enumerate(sessions)}
    stamps = {}
    for candidate in candidates:
        row, decision = candidate.feature_row, candidate.decision_at
        if (decision.utcoffset() is None or decision.astimezone(TAIPEI).date() != row.day
                or row.day not in session_positions or decision >= training_cutoff):
            raise ValueError('invalid decision date or training cutoff')
        if candidate.outcome is not None:
            outcome = candidate.outcome
            index = session_positions[row.day]
            if (outcome.symbol != row.symbol or outcome.entry_at.utcoffset() is None
                    or index + 1 >= len(sessions)
                    or outcome.entry_at.astimezone(TAIPEI).date() != sessions[index + 1]
                    or outcome.entry_at <= decision):
                raise ValueError('outcome identity or next-session entry mismatch')
        stamps[(row.day, row.symbol)] = decision
    def verify(interval: QualificationInterval, day: date) -> bool:
        decision = stamps[(day, interval.symbol)]
        return feature_verified is not None and feature_verified(interval, decision) is True
    qualification = qualify_matrix(connection, [c.feature_row for c in candidates], records,
                                   evidence_verified=verify, require_proxy_evidence=True)
    feature_mask = qualification['main_rows'] if mode == 'main' else qualification['proxy_rows']
    rows, excluded, excluded_rows = [], Counter(), []
    for i, candidate in enumerate(candidates):
        reason = None
        if not feature_mask[i]:
            reason = 'feature_ineligible'
        else:
            evidence = candidate.outcome
            if evidence is None:
                reason = 'outcome_missing'
            elif evidence.available_at.utcoffset() is None or evidence.available_at >= training_cutoff:
                reason = 'outcome_not_mature'
            elif outcome_verified is None or outcome_verified(evidence, training_cutoff) is not True:
                reason = 'outcome_unverified'
            else:
                label = build_outcome_label(evidence, known_at=training_cutoff, stress=stress)
                if label['net_return'] is None:
                    reason = 'outcome_unresolved'
        if reason is not None:
            excluded[reason] += 1
            excluded_rows.append({'decision_at': candidate.decision_at, 'symbol': candidate.feature_row.symbol,
                                  'reason': reason,
                                  'feature_reasons': _feature_reasons(qualification, i, mode)
                                  if reason == 'feature_ineligible' else {}})
            continue
        row = candidate.feature_row
        rows.append({'decision_at': candidate.decision_at, 'symbol': row.symbol,
                     'features': tuple(Decimal(row.values[name]) for name in qualification['features']),
                     'target': label['net_return'], 'target_basis': label['basis'],
                     'label_available_at': evidence.available_at, 'label_event_at': evidence.event_at})
    return {'features': qualification['features'], 'rows': rows, 'candidate_count': len(candidates),
            'feature_eligible_count': int(feature_mask.sum()), 'excluded': dict(excluded),
            'excluded_rows': excluded_rows,
            'mode': mode, 'stress': stress, 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False}


def prepare_validation_fold(connection: sqlite3.Connection, candidates: Sequence[TrainingCandidate],
                            records: Sequence[FeatureEligibilityRecord], *, sessions: Sequence[date],
                            test_start: date, test_end: date, training_cutoff: datetime, purge: int,
                            feature_verified: Callable[[QualificationInterval, datetime], bool] | None = None,
                            outcome_verified: Callable[[OutcomeEvidence, datetime], bool] | None = None,
                            mode: str = 'main', stress: str | None = None) -> dict:
    """單一時間折；測試候選只看當時特徵，不讀其標籤或退出結果。"""
    if (not sessions or list(sessions) != sorted(set(sessions)) or test_start not in sessions
            or test_end not in sessions or test_start > test_end or type(purge) is not int or purge < 0
            or training_cutoff.utcoffset() is None
            or training_cutoff > datetime.combine(test_start, datetime.min.time(), TAIPEI)):
        raise ValueError('invalid validation calendar, purge or cutoff')
    start_index = sessions.index(test_start)
    if start_index < purge:
        raise ValueError('insufficient purge calendar')
    train_dates = set(sessions[:start_index - purge])
    test_dates = set(sessions[start_index:sessions.index(test_end) + 1])
    identities = [(c.feature_row.day, c.feature_row.symbol) for c in candidates]
    if len(set(identities)) != len(identities):
        raise ValueError('duplicate stock and decision date')
    train_candidates = [c for c in candidates if c.feature_row.day in train_dates]
    test_candidates = [c for c in candidates if c.feature_row.day in test_dates]
    train = assemble_training_rows(connection, train_candidates, records, sessions=sessions,
                                   training_cutoff=training_cutoff, feature_verified=feature_verified,
                                   outcome_verified=outcome_verified, mode=mode, stress=stress)
    stamps = {}
    for item in test_candidates:
        row, decision = item.feature_row, item.decision_at
        if (decision.utcoffset() is None or decision.astimezone(TAIPEI).date() != row.day
                or decision < training_cutoff):
            raise ValueError('invalid test decision clock')
        stamps[(row.day, row.symbol)] = decision
    def verify(interval: QualificationInterval, day: date) -> bool:
        return feature_verified is not None and feature_verified(interval, stamps[(day, interval.symbol)]) is True
    test_qualification = qualify_matrix(connection, [item.feature_row for item in test_candidates], records,
                                        evidence_verified=verify, require_proxy_evidence=True)
    mask = test_qualification['main_rows'] if mode == 'main' else test_qualification['proxy_rows']
    test = [{'decision_at': item.decision_at, 'symbol': item.feature_row.symbol,
             'features': tuple(Decimal(item.feature_row.values[name]) for name in test_qualification['features'])}
            for i, item in enumerate(test_candidates) if mask[i]]
    test_excluded_rows = [{'decision_at': item.decision_at, 'symbol': item.feature_row.symbol,
                           'reason': 'feature_ineligible',
                           'feature_reasons': _feature_reasons(test_qualification, i, mode)}
                          for i, item in enumerate(test_candidates) if not mask[i]]
    if not train['rows'] or not test:
        raise ValueError('no eligible training or test candidates')
    return {'train': train, 'test': test, 'test_candidate_count': len(test_candidates),
            'test_feature_excluded': len(test_candidates) - len(test), 'test_start': test_start,
            'test_excluded_rows': test_excluded_rows,
            'test_end': test_end, 'training_cutoff': training_cutoff, 'purge': purge,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}


def prepare_nested_folds(connection: sqlite3.Connection, candidates: Sequence[TrainingCandidate],
                         records: Sequence[FeatureEligibilityRecord], *, sessions: Sequence[date],
                         outer_minimum_train: int, outer_test_size: int,
                         inner_minimum_train: int, inner_test_size: int, purge: int, embargo: int,
                         minimum_inner_folds: int = 2,
                         feature_verified: Callable[[QualificationInterval, datetime], bool] | None = None,
                         outcome_verified: Callable[[OutcomeEvidence, datetime], bool] | None = None,
                         mode: str = 'main', stress: str | None = None) -> dict:
    """準備巢狀 expanding folds；每折測試列無標籤，尚未執行評估或選參。"""
    params = (outer_minimum_train, outer_test_size, inner_minimum_train, inner_test_size,
              purge, embargo, minimum_inner_folds)
    if (not sessions or list(sessions) != sorted(set(sessions))
            or any(type(value) is not int for value in params)
            or min(params[:4]) < 1 or min(params[4:6]) < 0 or minimum_inner_folds < 1):
        raise ValueError('invalid nested fold calendar or parameters')
    identities = [(row.feature_row.day, row.feature_row.symbol) for row in candidates]
    if len(set(identities)) != len(identities):
        raise ValueError('duplicate stock and decision date')
    shared = dict(records=records, sessions=sessions, purge=purge, feature_verified=feature_verified,
                  outcome_verified=outcome_verified, mode=mode, stress=stress)
    result = []
    outer_start = outer_minimum_train + purge
    while outer_start + outer_test_size <= len(sessions):
        outer_day = sessions[outer_start]
        outer_cutoff = datetime.combine(outer_day, datetime.min.time(), TAIPEI)
        outer = prepare_validation_fold(connection, candidates, test_start=outer_day,
                                        test_end=sessions[outer_start + outer_test_size - 1],
                                        training_cutoff=outer_cutoff, **shared)
        # 內折不能使用外折 purge 與測試日期的候選。
        outer_training_dates = set(sessions[:outer_start - purge])
        inner_candidates = [c for c in candidates if c.feature_row.day in outer_training_dates]
        inner = []
        inner_start = inner_minimum_train + purge
        while inner_start + inner_test_size <= outer_start - purge:
            inner_day = sessions[inner_start]
            item = prepare_validation_fold(connection, inner_candidates, test_start=inner_day,
                                           test_end=sessions[inner_start + inner_test_size - 1],
                                           training_cutoff=datetime.combine(inner_day, datetime.min.time(), TAIPEI),
                                           **shared)
            # 後續對內折評估必須於外折截止前，且僅在預測鎖定後讀標籤。
            item['evaluation_latest_exclusive'] = outer_cutoff
            inner.append(item)
            inner_start += inner_test_size + embargo
        if len(inner) < minimum_inner_folds:
            raise ValueError('insufficient nested inner folds')
        result.append({'outer': outer, 'inner': inner})
        outer_start += outer_test_size + embargo
    if not result:
        raise ValueError('no nested outer folds')
    return {'folds': result, 'embargo': embargo, 'purge': purge,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': '未選參、未讀測試標籤或執行模型；候選與證據完整性仍須外部驗證'}
