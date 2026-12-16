from datetime import date, timedelta
from decimal import Decimal

import pytest

from ml_module.research_pit_coverage import CoverageRow, coverage_report


def row(day, symbol, eligible, industry="unknown"):
    return CoverageRow("flow", symbol, date.fromisoformat(day), eligible, "unknown", industry, "unknown")


def test_coverage_counts_include_missing_and_cliff():
    rows = [row("2026-01-02", "a", True), row("2026-01-02", "b", True, "tech"),
            row("2026-01-05", "a", False), row("2026-01-05", "b", True, "tech")]
    result = coverage_report(rows)
    assert result["blocked"]
    assert result["cliffs"][0]["drop_percentage_points"] == "50.0"
    assert result["dimensions"]["year"] == [{"feature": "flow", "group": "2026", "candidates": 4, "eligible": 3}]
    assert result["dimensions"]["symbol"] == [
        {"feature": "flow", "group": "a", "candidates": 2, "eligible": 1},
        {"feature": "flow", "group": "b", "candidates": 2, "eligible": 2}]
    assert result["dimensions"]["industry"][0]["group"] == "tech"
    assert any(x["group"] == "unknown" for x in result["dimensions"]["industry"])


def test_threshold_strict_and_duplicate_rejected():
    rows = [row("2026-01-02", "a", True), row("2026-01-05", "a", False)]
    report = coverage_report(rows, cliff_pp=Decimal(100))
    assert report['blocked'] and not report['cliffs']
    assert report['gate_status'] == 'zero_eligible'
    with pytest.raises(ValueError, match="duplicate"):
        coverage_report(rows + [rows[0]])


def test_matrix_modes_and_calendar_fail_closed():
    import numpy as np
    from ml_module.research_pit_coverage import coverage_from_matrix
    day = date(2026, 1, 2)
    matrix = {'features': ['flow'], 'identities': [(day, 'a'), (day, 'b')],
              'bits': np.array([[2], [4]], dtype=np.uint8)}
    main = coverage_from_matrix(matrix, mode='main', sessions=[day])
    proxy = coverage_from_matrix(matrix, mode='proxy_sensitivity', sessions=[day])
    assert main['dimensions']['day'][0]['eligible'] == 1
    assert proxy['dimensions']['day'][0]['eligible'] == 2
    assert main['gate_status'] == 'insufficient_history'
    assert not main['cliff_gate_ready']
    assert not main['cliff_check_passed']
    assert main['dimensions']['industry'][0]['group'] == 'unknown'
    with pytest.raises(ValueError, match='calendar'):
        coverage_from_matrix(matrix, mode='main', sessions=[day, date(2026, 1, 5)])


def test_corrupted_qualification_bits_cannot_inflate_coverage():
    import numpy as np
    from ml_module.research_pit_coverage import coverage_from_matrix

    day = date(2026, 1, 2)
    for bits in (np.array([[-2]], dtype=np.int8), np.array([[2.9]], dtype=np.float64),
                 np.array([[10]], dtype=np.uint8)):
        matrix = {'features': ['flow'], 'identities': [(day, 'a')], 'bits': bits}
        with pytest.raises(ValueError, match='invalid qualification matrix'):
            coverage_from_matrix(matrix, mode='main')


def test_missing_feature_row_is_not_silently_removed_from_denominator():
    d1, d2 = date(2026, 1, 2), date(2026, 1, 5)
    rows = [CoverageRow(feature, symbol, day, True, 'unknown', 'unknown', 'unknown')
            for day in (d1, d2) for symbol in ('a', 'b') for feature in ('flow', 'credit')]
    report = coverage_report(rows, sessions=[d1, d2])
    assert not report['cliff_check_passed']
    assert report['gate_status'] == 'insufficient_history'
    assert report['training_upload_blocked']
    with pytest.raises(ValueError, match='missing feature row'):
        coverage_report(rows[:-1], sessions=[d1, d2])
    universe = {d1: ['a', 'b'], d2: ['a', 'b']}
    kwargs = dict(sessions=[d1, d2], expected_universe=universe, expected_features=['flow', 'credit'])
    assert not coverage_report(rows, **kwargs)['declared_scope_cliff_check_passed']
    without_symbol = [item for item in rows if not (item.day == d2 and item.symbol == 'b')]
    with pytest.raises(ValueError, match='universe symbols'):
        coverage_report(without_symbol, **kwargs)
    without_feature = [item for item in rows if item.feature != 'credit']
    with pytest.raises(ValueError, match='feature list'):
        coverage_report(without_feature, **kwargs)
    assert not coverage_report(rows, sessions=[d1, d2])['declared_scope_cliff_check_passed']


def test_twenty_session_baseline_detects_gradual_cliff_and_requires_full_window():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    rows = [CoverageRow('flow', str(symbol), day, i < 19 or symbol < 8,
                        'unknown', 'unknown', 'unknown')
            for i, day in enumerate(days) for symbol in range(10)]
    kwargs = dict(sessions=days, expected_universe={d: list(map(str, range(10))) for d in days},
                  expected_features=['flow'])
    report = coverage_report(rows, **kwargs)
    assert report['cliffs'][0]['day'] == days[19].isoformat()
    assert report['rolling_20_cliffs'][0]['day'] == days[20].isoformat()
    assert Decimal(report['rolling_20_cliffs'][0]['drop_percentage_points']) == Decimal(19)
    assert report['blocked'] and not report['declared_scope_cliff_check_passed']
    assert report['training_upload_blocked']
    stable = [CoverageRow(item.feature, item.symbol, item.day, True, item.size_bucket,
                          item.industry, item.lifecycle) for item in rows]
    passed = coverage_report(stable, **kwargs)
    assert passed['declared_scope_cliff_check_passed'] and not passed['training_upload_blocked']
    short = [item for item in stable if item.day != days[-1]]
    short_kwargs = dict(sessions=days[:-1], expected_universe={d: kwargs['expected_universe'][d] for d in days[:-1]},
                        expected_features=['flow'])
    assert not coverage_report(short, **short_kwargs)['cliff_gate_ready']


def test_categories_must_agree_across_features_for_same_stock_day():
    day = date(2026, 1, 2)
    rows = [CoverageRow('flow', 'a', day, True, 'small', 'tech', 'listed'),
            CoverageRow('credit', 'a', day, False, 'small', 'finance', 'listed')]
    with pytest.raises(ValueError, match='inconsistent categories'):
        coverage_report(rows)
    # 分類可隨日期變動；呼叫端仍須證明分類在各決策日時可得。
    rows[1] = CoverageRow('credit', 'a', day, False, 'small', 'tech', 'listed')
    assert len(coverage_report(rows)['dimensions']['symbol']) == 2


def test_joint_coverage_cliff_blocks_even_if_each_feature_is_stable():
    import numpy as np
    from ml_module.research_pit_coverage import coverage_from_matrix

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    identities = [(day, str(symbol)) for day in days for symbol in range(20)]
    # Both features remain at 50%; their overlap falls from 50% to 0%.
    bits = np.array([[2 if symbol < 10 else 0,
                      2 if (symbol < 10 if day != days[-1] else symbol >= 10) else 0]
                     for day in days for symbol in range(20)], dtype=np.uint8)
    matrix = {'features': ['price', 'fundamental'], 'identities': identities, 'bits': bits}
    result = coverage_from_matrix(matrix, mode='main', sessions=days,
                                  expected_universe={day: list(map(str, range(20))) for day in days},
                                  expected_features=matrix['features'])
    assert result['feature_cliff_check_passed']
    assert result['feature_declared_scope_cliff_check_passed']
    assert result['joint_rows']['cliffs'][0]['day'] == days[-1].isoformat()
    assert result['joint_rows']['dimensions']['day'][-1]['eligible'] == 0
    assert result['blocked'] and result['training_upload_blocked']
    assert not result['cliff_check_passed'] and not result['declared_scope_cliff_check_passed']
    assert result['gate_status'] == 'cliff_detected'


def test_zero_eligible_blocks_even_without_percentage_point_cliff():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    rows = [CoverageRow('flow', str(symbol), day, symbol == 0 and day != days[-1],
                        'unknown', 'unknown', 'unknown')
            for day in days for symbol in range(10)]
    result = coverage_report(rows, sessions=days,
                             expected_universe={day: list(map(str, range(10))) for day in days},
                             expected_features=['flow'])
    assert not result['cliffs'] and not result['rolling_20_cliffs']
    assert result['zero_eligible_days'] == [{'feature': 'flow', 'day': days[-1].isoformat()}]
    assert result['gate_status'] == 'zero_eligible' and result['training_upload_blocked']


def test_zero_joint_coverage_blocks_even_with_stable_individual_features():
    import numpy as np
    from ml_module.research_pit_coverage import coverage_from_matrix

    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(21)]
    identities = [(day, str(symbol)) for day in days for symbol in range(20)]
    bits = np.array([[2 if symbol < 10 else 0, 2 if symbol >= 10 else 0]
                     for day in days for symbol in range(20)], dtype=np.uint8)
    matrix = {'features': ['a', 'b'], 'identities': identities, 'bits': bits}
    report = coverage_from_matrix(matrix, mode='main', sessions=days,
                                  expected_universe={d: list(map(str, range(20))) for d in days},
                                  expected_features=['a', 'b'])
    assert report['feature_declared_scope_cliff_check_passed']
    assert report['gate_status'] == 'zero_eligible' and report['training_upload_blocked']
    assert len(report['joint_rows']['zero_eligible_days']) == 21
