"""合成資料驗證 H20 標籤、巢狀選參與袖子之間的接線。"""
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal as D
import sqlite3
import json
import os
import pytest
from pathlib import Path
from types import SimpleNamespace

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow
from ml_module.research_frozen_sleeve_bridge import signals_from_frozen
from ml_module.research_frozen_evaluation import freeze_predictions
from ml_module.research_daily_diagnostics import sleeves_cscv_pbo
from ml_module.research_nested_selection import select_and_freeze_outer
from ml_module.research_nested_coverage_gate import NestedCoverageGate
from ml_module.research_nested_trees import TreeFitAdapter
from ml_module.research_outcome_labels import OutcomeEvidence
from ml_module.research_sleeve_backtest import CostPolicy, Quote, evaluate
from ml_module.research_training_dataset import TrainingCandidate, prepare_nested_folds


def test_h20_nested_model_predictions_reach_h20_sleeves(tmp_path, monkeypatch):
    tz = timezone(timedelta(hours=8))
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(100)]
    training_calendar = days[:75]
    candidates = []
    for i, day in enumerate(training_calendar):
        for symbol, offset in (('a', 0), ('b', 1)):
            decision = datetime.combine(day, time(21), tz)
            outcome = None
            if i + 21 < len(training_calendar):
                entry = datetime.combine(days[i + 1], time(9), tz)
                exit_at = datetime.combine(days[i + 21], time(9), tz)
                outcome = OutcomeEvidence(symbol, entry, exit_at, exit_at, 'filled',
                                          D(100), D(100 + offset + i % 3), 'synthetic', D(100))
            candidates.append(TrainingCandidate(FeatureRow(day, symbol, {'x': D(i + offset)}), decision, outcome))
    record = SimpleNamespace(feature_id='x', formal_training_eligible=True, is_numeric_feature=True)
    with sqlite3.connect(':memory:') as db:
        create_research_ledger(db)
        append_intervals(db, [QualificationInterval(s, 'x', days[0], days[-1], 'A', 'synthetic', 'test')
                              for s in ('a', 'b')])
        nested = prepare_nested_folds(db, candidates, [record], sessions=training_calendar,
                   outer_minimum_train=48, outer_test_size=3, inner_minimum_train=10,
                   inner_test_size=4, purge=21, embargo=1,
                   feature_verified=lambda item, when: True,
                   outcome_verified=lambda item, cutoff: True)['folds'][0]
    remote_receipt = os.environ.get('BALDR_H20_RECEIPT_PATH')
    adapter = TreeFitAdapter(('hgb', 'lgbm') if remote_receipt else ('hgb',))
    from ml_module import research_trial_registry
    from ml_module.research_nested_registry import NestedFitRegistrar
    monkeypatch.setattr(research_trial_registry, '_RESEARCH_ROOT', tmp_path.resolve())
    registry_path = tmp_path / 'master_trial_registry_v2.jsonl'
    hashes = json.loads(os.environ['BALDR_NESTED_SOURCE_HASHES']) if remote_receipt else {'data': 'c' * 64}
    registrar = NestedFitRegistrar(registry_path, run_id=os.environ.get('BALDR_NESTED_RUN_ID', 'local') + '-h20',
                                   outer_id='h20-outer-1', input_hashes=hashes)
    with sqlite3.connect(':memory:') as gate_db:
        create_research_ledger(gate_db)
        append_intervals(gate_db, [QualificationInterval(s, 'x', days[0], days[-1], 'A', 'synthetic', 'test')
                                   for s in ('a', 'b')])
        gate = NestedCoverageGate(gate_db, [record], {day: ('a', 'b') for day in training_calendar},
                                  lambda *_: True)
        # 整體覆蓋穩定 50% 可通過，但被夾帶的 b 訓練列仍不可擬合。
        denied = NestedCoverageGate(gate_db, [record], {day: ('a', 'b') for day in training_calendar},
                                    lambda interval, _: interval.symbol != 'b')
        with pytest.raises(ValueError, match='unqualified feature row'):
            select_and_freeze_outer(nested, candidates, sessions=training_calendar,
                         model_specs=adapter.spec_hashes, fit_model=adapter,
                         register_fit=registrar, coverage_gate=denied,
                         outcome_verified=lambda item, cutoff: True)
        assert not registry_path.exists()
        result = select_and_freeze_outer(nested, candidates, sessions=training_calendar,
                     model_specs=adapter.spec_hashes, fit_model=adapter,
                     register_fit=registrar, coverage_gate=gate,
                     outcome_verified=lambda item, cutoff: True)
    decision_days = sorted({row['decision_at'].date() for row in nested['outer']['test']})
    frozen = signals_from_frozen(result['outer_frozen'], result['outer_sha256'], top_n=1,
                                 sessions=days, decision_sessions=decision_days)
    quotes = {(day, symbol): Quote(D(100 + (i % 5 if symbol == 'a' else (i * 2) % 7)),
                                   D(100 + (i % 5 if symbol == 'a' else (i * 2) % 7)), True, True)
              for i, day in enumerate(days) for symbol in ('a', 'b')}
    evaluation_days = days[69:95]
    sleeve = evaluate(sessions=evaluation_days, signals=frozen['signals'], quotes=quotes, holding_sessions=20,
                      initial_cash=D(200000), costs=CostPolicy(10, 10, 0, D(0)))
    assert len(sleeve['trade_outcomes']) == len(decision_days) == 3
    assert all(item['state'] == 'filled' for item in sleeve['trade_outcomes'])
    assert sleeve['evaluation_contract']['holding_sessions'] == 20
    # 合成對照刻意選擇不同代號，只驗證凍結、同日曆袖子與 PBO 接線。
    selected_by_day = {signal.decision_date: signal.symbols[0] for signal in frozen['signals']}
    rule_scores = {(row['decision_at'], row['symbol']): D(int(row['symbol'] != selected_by_day[row['decision_at'].date()]))
                   for row in nested['outer']['test']}
    rule_raw, rule_sha = freeze_predictions(nested['outer']['test'], rule_scores,
                                            model_spec_sha256='b' * 64, feature_names=['x'])
    rule = signals_from_frozen(rule_raw, rule_sha, top_n=1, sessions=days, decision_sessions=decision_days)
    rule_sleeve = evaluate(sessions=evaluation_days, signals=rule['signals'], quotes=quotes, holding_sessions=20,
                           initial_cash=D(200000), costs=CostPolicy(10, 10, 0, D(0)))
    pbo = sleeves_cscv_pbo({'model': sleeve, 'synthetic_opposite': rule_sleeve},
                           sessions=[day.isoformat() for day in evaluation_days], blocks=2)
    assert pbo['splits'] == 2 and pbo['candidate_only'] and not pbo['promotion_eligible']
    rows = [json.loads(line) for line in registry_path.read_text(encoding='utf8').splitlines()]
    assert [row['details']['status'] for row in rows] == ['planned', 'fit_succeeded'] * (len(nested['inner']) * len(adapter.spec_hashes) + 1)
    assert not result['promotion_eligible'] and not sleeve['promotion_eligible']
    if remote_receipt:
        Path(remote_receipt).write_text(json.dumps({'rows': rows, 'selected_spec': result['selected_spec'],
            'outer_sha256': result['outer_sha256'], 'inner_folds': len(nested['inner']),
            'signals': len(frozen['signals']), 'filled': len(sleeve['trade_outcomes']),
            'holding_sessions': sleeve['evaluation_contract']['holding_sessions'],
            'synthetic_pbo_splits': pbo['splits']}), encoding='utf8')
