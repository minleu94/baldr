from copy import deepcopy

import pytest

from scripts.research.build_p0_registry_lifecycle_evidence import classify


def inputs():
    failed = {'run_id': 'baldr-v27-8b8bf2de75', 'planned': 112, 'completed': 0,
              'planned_without_completion': [f'key-{n}' for n in range(112)]}
    synthetic = {'run_id': 'baldr-v27-72e362ea4e', 'planned': 40, 'completed': 10,
                 'planned_without_completion': [f'2023:key-{n}' for n in range(30)]}
    audit = {'schema': 'baldr.p0.registry-audit.v1', 'formal_pit': False,
             'lifecycle': {'runs': [failed, synthetic]}}
    log = ('baldr-v27-8b8bf2de75 trial_plan_registered 112 planned_not_actual '
           'ready = retry(cell, RECORD_LAYER_FAILURE remaining 586.76 delta 0.00 active 0 '
           'verified 12 113997174')
    summary = {'results': [{'name': 'horizons', 'status': 'fail', 'process_tree_closed': True,
                            'active_processes_before_close': 0}]}
    receipt = {'session': synthetic['run_id'], 'synthetic_only': True, 'planned': 40, 'reported_fits': 10}
    report = {'folds': {'2022': {'fits': {f'model-{n}': {} for n in range(10)}}}}
    return audit, log, summary, receipt, report


def test_unreported_plans_remain_unknown_despite_context():
    result = classify(*inputs())
    assert result['planned_without_completion_total'] == 142
    assert result['all_unreported_still_unknown'] is True
    assert result['formal_pit'] is False


def test_rejects_missing_failure_or_wrong_report():
    audit, log, summary, receipt, report = inputs()
    with pytest.raises(ValueError, match='failure trace'):
        classify(audit, log.replace('RECORD_LAYER_FAILURE', ''), summary, receipt, report)
    wrong = deepcopy(report)
    wrong['folds']['2023'] = wrong['folds'].pop('2022')
    with pytest.raises(ValueError, match='synthetic report'):
        classify(audit, log, summary, receipt, wrong)
