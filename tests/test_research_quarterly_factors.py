from decimal import Decimal
from datetime import date
from ml_module.research_quarterly_factors import factors


def test_quarterly_evidence_and_yoy():
    rows = []
    for period, revenue, profit in (("2025-Q2", "100", "10"), ("2026-Q2", "200", "30")):
        for code, value in (("4000", revenue), ("6900", profit)):
            rows.append(dict(period=period, statement="income_statement", item=code, value=value,
                             basis="single_quarter", proof_verified=True, available_date="2026-08-15"))
    out = factors(rows, "2026-Q2", date(2026, 8, 15))
    assert out["operating_margin_yoy_change"] == Decimal("0.05")
    assert out["operating_income_yoy_growth"] == Decimal("2")
    rows[-1]["proof_verified"] = False
    assert "operating_income_yoy_growth" not in factors(rows, "2026-Q2", date(2026, 8, 15))
    assert factors(rows, "2026-Q2", date(2026, 8, 14)) == {}


def test_q4_derived_only_when_all_same_code_quarters_available():
    rows = []
    for year in (2024, 2025):
        for q, value in ((1, 10), (2, 20), (3, 30), (4, 100)):
            rows.append(dict(period=f"{year}-Q{q}", statement="income_statement", item="6900", value=str(value),
                             basis="annual_ytd" if q == 4 else "single_quarter", proof_verified=True,
                             available_date="2026-01-01"))
    assert factors(rows, "2025-Q4", date(2026, 1, 1))["operating_income_yoy_growth"] == 0
    rows[-1]["restated"] = "true"
    assert factors(rows, "2025-Q4", date(2026, 1, 1)) == {}
    rows[-1]["restated"] = "false"
    rows[-2]["available_date"] = "2026-01-02"
    assert factors(rows, "2025-Q4", date(2026, 1, 1)) == {}
