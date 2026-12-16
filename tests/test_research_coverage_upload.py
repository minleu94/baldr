from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
import json
import sqlite3
from types import SimpleNamespace

import pytest

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_coverage_upload import upload_qualified_rows, upload_qualified_training_rows
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_training_dataset import TrainingCandidate


def test_upload_occurs_only_after_coverage_and_contains_only_qualified_rows():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    rows = [FeatureRow(day, symbol, {'x': Decimal('1') if symbol == 'a' else None})
            for day in days for symbol in ('a', 'b')]
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    calls = []
    def upload(payload, digest):
        calls.append(json.loads(payload))
        return digest
    kwargs = dict(sessions=days, expected_universe={day: ['a', 'b'] for day in days},
                  cutoff=days[-1] + timedelta(days=1), evidence_verified=lambda interval, day: True,
                  upload=upload)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'x', days[0], days[-1], 'A', 'proof', 'test')])
        result = upload_qualified_rows(db, rows, [record], **kwargs)
        assert result['rows'] == 21 and result['candidate_rows'] == 42
        assert {item['symbol'] for item in calls[0]['rows']} == {'a'}
        assert calls[0]['formal_pit'] is False
        calls.clear()
        with pytest.raises(ValueError, match='cutoff'):
            upload_qualified_rows(db, rows, [record], **{**kwargs, 'cutoff': days[-1]})
        assert not calls
        altered = [FeatureRow(item.day, item.symbol, {'x': None}) if item.day == days[-1] else item
                   for item in rows]
        with pytest.raises(ValueError, match='coverage gate'):
            upload_qualified_rows(db, altered, [record], **kwargs)
        assert not calls
        with pytest.raises(ValueError, match='universe symbols'):
            upload_qualified_rows(db, rows[:-1], [record], **kwargs)
        assert not calls
        with pytest.raises(ValueError, match='coverage gate'):
            upload_qualified_rows(db, rows, [record], **{**kwargs, 'evidence_verified': lambda item, day: False})
        assert not calls


def test_proxy_upload_requires_source_evidence_before_upload():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    rows = [FeatureRow(day, 'a', {'x': Decimal(1)}) for day in days]
    record = SimpleNamespace(feature_id='x', formal_training_eligible=False, is_numeric_feature=True)
    calls = []
    def upload(payload, digest):
        calls.append(payload)
        return digest
    kwargs = dict(sessions=days, expected_universe={day: ['a'] for day in days},
                  cutoff=days[-1] + timedelta(days=1), mode='proxy_sensitivity', upload=upload)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'x', days[0], days[-1], 'C', 'proof', 'proxy')])
        with pytest.raises(ValueError):
            upload_qualified_rows(db, rows, [record], evidence_verified=lambda item, day: False, **kwargs)
        assert not calls
        result = upload_qualified_rows(db, rows, [record], evidence_verified=lambda item, day: True, **kwargs)
        assert result['rows'] == 21 and len(calls) == 1


def test_training_upload_requires_decision_clock_and_mature_verified_labels(monkeypatch):
    tz = timezone(timedelta(hours=8))
    sessions = [date(2026, 1, 1) + timedelta(days=i) for i in range(24)]
    candidates = []
    for index, day in enumerate(sessions[:21]):
        decision = datetime.combine(day, time(21), tz)
        entry = datetime.combine(sessions[index + 1], time(9), tz)
        exit_at = datetime.combine(sessions[index + 2], time(9), tz)
        outcome = OutcomeEvidence('a', entry, exit_at, exit_at, 'filled', Decimal(100), Decimal(90),
                                  'proof', Decimal(100))
        candidates.append(TrainingCandidate(FeatureRow(day, 'a', {'x': Decimal(index)}), decision, outcome))
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    captured = []
    def upload(payload, digest):
        captured.append(json.loads(payload))
        return digest
    cutoff = datetime.combine(sessions[23], time.min, tz)
    kwargs = dict(sessions=sessions, coverage_sessions=sessions[:21],
                  expected_universe={day: ['a'] for day in sessions[:21]}, training_cutoff=cutoff,
                  feature_verified=lambda item, decision: decision.hour == 21,
                  outcome_verified=lambda item, until: item.available_at < until, upload=upload)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval('a', 'x', sessions[0], sessions[-1], 'A', 'proof', 'test')])
        result = upload_qualified_training_rows(db, candidates, [record], **kwargs)
        assert result['rows'] == 21 and len(captured[0]['rows']) == 21
        assert captured[0]['rows'][0]['target'] == '-0.1'
        assert all(item['label_available_at'] < cutoff.isoformat() for item in captured[0]['rows'])
        assert all(item['label_event_at'] <= item['label_available_at'] for item in captured[0]['rows'])
        diagnostics = captured[0]['exclusion_diagnostics']
        assert diagnostics == result['exclusion_diagnostics']
        assert not diagnostics['label_maturity_inferred'] and not diagnostics['selection_bias_assessed']
        assert sum(item['included'] for item in diagnostics['by_day']) == 21
        missing = list(candidates)
        missing[0] = TrainingCandidate(missing[0].feature_row, missing[0].decision_at, None)
        partial = upload_qualified_training_rows(db, missing, [record], **kwargs)
        first = captured[-1]['exclusion_diagnostics']['by_day'][0]
        assert partial['rows'] == 20 and first['feature_eligible'] == 1 and first['included'] == 0
        assert first['excluded']['outcome_missing'] == 1
        from scripts.research import colab_qualified_upload as bridge
        sent = []
        monkeypatch.setattr(bridge, 'transfer', lambda session, digest, payload: sent.append((session, digest, payload)))
        monkeypatch.setattr(bridge, 'invoke', lambda *args: 'BALDR_QUALIFIED=' + json.dumps({'sha256': sent[-1][1]}))
        bridge_kwargs = {key: value for key, value in kwargs.items() if key != 'upload'}
        remote = bridge.upload_to_session('baldr-test-123', db, candidates, [record], **bridge_kwargs)
        assert len(sent) == 1 and remote['sha256'] == sent[0][1]
        sent.clear()
        with pytest.raises(ValueError, match='no eligible mature'):
            bridge.upload_to_session('baldr-test-123', db, candidates, [record],
                                     **{**bridge_kwargs, 'outcome_verified': lambda item, until: False})
        assert not sent
        captured.clear()
        with pytest.raises(ValueError, match='no eligible mature'):
            upload_qualified_training_rows(db, candidates, [record],
                                           **{**kwargs, 'outcome_verified': lambda item, until: False})
        assert not captured
        with pytest.raises(ValueError, match='coverage or training cutoff'):
            upload_qualified_training_rows(db, candidates, [record],
                                           **{**kwargs, 'training_cutoff': datetime.combine(sessions[20], time.min, tz)})
        assert not captured
        count = [0]
        def changed_after_assembly(item, decision):
            count[0] += 1
            if count[0] == 22:
                candidates[0].feature_row.values['x'] = Decimal('999')
            return True
        with pytest.raises(ValueError, match='values changed'):
            upload_qualified_training_rows(db, candidates, [record],
                                           **{**kwargs, 'feature_verified': changed_after_assembly})
        assert not captured


def test_upload_rejects_joint_cliff_even_when_each_feature_coverage_is_stable():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    symbols = list(map(str, range(20)))
    rows = [FeatureRow(day, symbol, {'x': Decimal(1), 'y': Decimal(1)})
            for day in days for symbol in symbols]
    records = [SimpleNamespace(feature_id=name, formal_training_eligible=True, is_numeric_feature=True)
               for name in ('x', 'y')]
    intervals = []
    for symbol in range(10):
        intervals.append(QualificationInterval(str(symbol), 'x', days[0], days[-1], 'A', 'proof', 'test'))
        intervals.append(QualificationInterval(str(symbol), 'y', days[0],
                                               days[-1] if symbol < 4 else days[-2], 'A', 'proof', 'test'))
    for symbol in range(10, 16):
        intervals.append(QualificationInterval(str(symbol), 'y', days[-1], days[-1], 'A', 'proof', 'test'))
    calls = []
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, intervals)
        with pytest.raises(ValueError, match='coverage gate'):
            upload_qualified_rows(db, rows, records, sessions=days,
                                  expected_universe={day: symbols for day in days},
                                  cutoff=days[-1] + timedelta(days=1),
                                  evidence_verified=lambda item, day: True,
                                  upload=lambda payload, digest: calls.append(payload))
    assert not calls
