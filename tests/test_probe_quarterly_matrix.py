from datetime import date
import sys

import pytest

from scripts.research.probe_quarterly_matrix import select_values, main


def test_ambiguous_factor_excludes_one_symbol():
    row = {'period': '2024-Q2', 'statement': 'income_statement', 'item': '4000',
           'basis': 'single_quarter', 'proof_verified': True, 'available_date': '2024-08-14', 'value': '100'}
    assert select_values([row, row], date(2024, 10, 1)) == (None, None, {}, 'invalid_or_ambiguous_quarterly_factors')
    period, age, _, reason = select_values([row], date(2024, 10, 1))
    assert (period, age, reason) == ('2024-Q2', 2, None)


def test_historical_proxy_requires_explicit_assumption_before_reading(monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['probe', 'missing.csv', 'missing-root', '2026-10-05'])
    with pytest.raises(ValueError, match='retrospective-assumption'):
        main()
