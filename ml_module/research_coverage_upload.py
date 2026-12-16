"""Gate a qualified research payload before a caller can upload its contents."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
import sqlite3
from typing import Callable, Mapping, Sequence

from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from ml_module.research_pit_coverage import coverage_from_matrix
from ml_module.research_training_dataset import TAIPEI, TrainingCandidate, assemble_training_rows


def _training_exclusion_diagnostics(candidates: Sequence[TrainingCandidate], assembled: Mapping) -> dict:
    """Count actual exclusions per decision day without inferring label maturity."""
    reasons = ('feature_ineligible', 'outcome_missing', 'outcome_not_mature',
               'outcome_unverified', 'outcome_unresolved')
    daily = {}
    for candidate in candidates:
        day = candidate.feature_row.day.isoformat()
        bucket = daily.setdefault(day, Counter())
        bucket['candidates'] += 1
    for row in assembled['excluded_rows']:
        day = row['decision_at'].astimezone(TAIPEI).date().isoformat()
        reason = row['reason']
        if day not in daily or reason not in reasons:
            raise ValueError('invalid training exclusion diagnostics')
        daily[day][reason] += 1
    for row in assembled['rows']:
        day = row['decision_at'].astimezone(TAIPEI).date().isoformat()
        if day not in daily:
            raise ValueError('invalid training row diagnostics')
        daily[day]['included'] += 1
    result = []
    for day, bucket in sorted(daily.items()):
        if bucket['candidates'] != bucket['included'] + sum(bucket[key] for key in reasons):
            raise ValueError('training exclusion counts do not reconcile')
        result.append({'day': day, 'candidates': bucket['candidates'], 'included': bucket['included'],
                       'feature_eligible': bucket['candidates'] - bucket['feature_ineligible'],
                       'excluded': {reason: bucket[reason] for reason in reasons}})
    return {'by_day': result, 'label_maturity_inferred': False,
            'selection_bias_assessed': False,
            'limitations': 'counts alone do not establish expected label maturity or absence of selection bias'}


def upload_qualified_rows(connection: sqlite3.Connection, rows: Sequence[FeatureRow], records: Sequence, *,
                          sessions: Sequence[date], expected_universe: Mapping[date, Sequence[str]],
                          cutoff: date, evidence_verified: Callable, upload: Callable,
                          mode: str = 'main') -> dict:
    """Verify each cell, enforce declared coverage, then transmit only complete eligible rows.

    The caller must independently establish calendar/universe completeness, source clocks,
    evidence authenticity, permission to transmit the data and upload callback isolation.
    Day-level cutoff is exclusive and does not supply an intraday decision clock.
    This function does not establish formal PIT or model-promotion eligibility.
    """
    if (type(cutoff) is not date or not callable(evidence_verified) or not callable(upload)
            or mode not in ('main', 'proxy_sensitivity') or not sessions
            or any(day >= cutoff for day in sessions)):
        raise ValueError('invalid upload boundary or cutoff')
    matrix = qualify_matrix(connection, rows, records, evidence_verified=evidence_verified,
                            require_proxy_evidence=True)
    names = [record.feature_id for record in records]
    coverage = coverage_from_matrix(matrix, mode=mode, sessions=sessions,
                                    expected_universe=expected_universe, expected_features=names)
    if coverage['training_upload_blocked']:
        raise ValueError('coverage gate blocked upload')
    eligible = matrix['main_rows'] if mode == 'main' else matrix['proxy_rows']
    selected = []
    for index, row in enumerate(rows):
        if eligible[index]:
            selected.append({'day': row.day.isoformat(), 'symbol': row.symbol,
                             'values': [str(Decimal(row.values[name])) for name in names]})
    if not selected:
        raise ValueError('no eligible rows')
    selected.sort(key=lambda item: (item['day'], item['symbol']))
    payload = json.dumps({'schema': 'baldr.qualified_research_rows.v1', 'features': names,
                          'mode': mode, 'cutoff_exclusive': cutoff.isoformat(), 'rows': selected,
                          'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False},
                         sort_keys=True, separators=(',', ':')).encode('utf-8')
    digest = hashlib.sha256(payload).hexdigest()
    receipt = upload(payload, digest)
    if receipt != digest:
        raise ValueError('upload receipt hash mismatch')
    return {'sha256': digest, 'rows': len(selected), 'candidate_rows': len(rows),
            'coverage': coverage, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False}


def upload_qualified_training_rows(connection: sqlite3.Connection, candidates: Sequence[TrainingCandidate],
                                   records: Sequence, *, sessions: Sequence[date],
                                   coverage_sessions: Sequence[date],
                                   expected_universe: Mapping[date, Sequence[str]],
                                   training_cutoff: datetime, feature_verified: Callable,
                                   outcome_verified: Callable, upload: Callable,
                                   mode: str = 'main', stress: str | None = None) -> dict:
    """Upload feature-qualified rows with verified, mature labels after coverage preflight.

    The cutoff is exclusive. Calendar and universe completeness, evidence authenticity,
    transmission authorization, and callback isolation remain caller responsibilities.
    No formal PIT or model promotion is asserted.
    """
    if (not isinstance(training_cutoff, datetime) or training_cutoff.utcoffset() is None
            or not callable(feature_verified) or not callable(outcome_verified) or not callable(upload)
            or not coverage_sessions or not set(coverage_sessions).issubset(set(sessions))
            or any(day >= training_cutoff.astimezone(TAIPEI).date() for day in coverage_sessions)):
        raise ValueError('invalid coverage or training cutoff')
    stamps = {(item.feature_row.day, item.feature_row.symbol): item.decision_at for item in candidates}
    if len(stamps) != len(candidates):
        raise ValueError('duplicate candidate identities')
    assembled = assemble_training_rows(connection, candidates, records, sessions=sessions,
                                       training_cutoff=training_cutoff, feature_verified=feature_verified,
                                       outcome_verified=outcome_verified, mode=mode, stress=stress)
    def verify(interval, day):
        return feature_verified(interval, stamps[(day, interval.symbol)]) is True
    matrix = qualify_matrix(connection, [item.feature_row for item in candidates], records,
                            evidence_verified=verify, require_proxy_evidence=True)
    names = [record.feature_id for record in records]
    coverage = coverage_from_matrix(matrix, mode=mode, sessions=coverage_sessions,
                                    expected_universe=expected_universe, expected_features=names)
    if coverage['training_upload_blocked']:
        raise ValueError('coverage gate blocked upload')
    eligible = matrix['main_rows'] if mode == 'main' else matrix['proxy_rows']
    qualified = {matrix['identities'][index] for index, yes in enumerate(eligible) if yes}
    by_identity = {(item.feature_row.day, item.feature_row.symbol): item.feature_row for item in candidates}
    rows = assembled['rows']
    if not rows:
        raise ValueError('no eligible mature training rows')
    if any((item['decision_at'].astimezone(TAIPEI).date(), item['symbol']) not in qualified for item in rows):
        raise ValueError('qualification changed during preflight')
    for item in rows:
        identity = (item['decision_at'].astimezone(TAIPEI).date(), item['symbol'])
        source = by_identity[identity]
        if tuple(source.values.get(name) for name in names) != item['features']:
            raise ValueError('feature values changed during preflight')
    exclusions = _training_exclusion_diagnostics(candidates, assembled)
    serialized = [{'decision_at': item['decision_at'].isoformat(), 'symbol': item['symbol'],
                   'values': [str(value) for value in item['features']], 'target': str(item['target']),
                   'target_basis': item['target_basis'],
                   'label_available_at': item['label_available_at'].isoformat(),
                   'label_event_at': item['label_event_at'].isoformat()}
                  for item in rows]
    serialized.sort(key=lambda item: (item['decision_at'], item['symbol']))
    payload = json.dumps({'schema': 'baldr.qualified_training_rows.v1', 'features': names,
                          'mode': mode, 'stress': stress, 'training_cutoff_exclusive': training_cutoff.isoformat(),
                          'rows': serialized, 'exclusion_diagnostics': exclusions,
                          'candidate_only': True, 'formal_pit': False,
                          'promotion_eligible': False}, sort_keys=True, separators=(',', ':')).encode('utf-8')
    digest = hashlib.sha256(payload).hexdigest()
    if upload(payload, digest) != digest:
        raise ValueError('upload receipt hash mismatch')
    return {'sha256': digest, 'rows': len(rows), 'candidate_rows': len(candidates),
            'excluded': assembled['excluded'], 'exclusion_diagnostics': exclusions,
            'coverage': coverage, 'candidate_only': True,
            'formal_pit': False, 'promotion_eligible': False}
