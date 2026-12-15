"""從已驗證單季證據計算隔離研究因子。"""
from __future__ import annotations

from decimal import Decimal
from datetime import date


def factors(rows: list[dict], period: str, decision: date) -> dict[str, Decimal]:
    year, quarter = period.split("-Q")
    if quarter not in {"1", "2", "3", "4"}:
        raise ValueError("invalid quarter")
    prior = f"{int(year)-1:04d}-Q{quarter}"

    def value(target: str, codes: tuple[str, ...]) -> Decimal | None:
        for code in codes:
            def find(target_period: str, bases: tuple[str, ...]) -> Decimal | None:
                matching = [row for row in rows if row["period"] == target_period
                            and row["statement"] == "income_statement" and row["item"] == code
                            and row["basis"] in bases and row.get("proof_verified") is True
                            and date.fromisoformat(row["available_date"]) <= decision]
                if len(matching) > 1:
                    raise ValueError("ambiguous quarterly item")
                return Decimal(matching[0]["value"]) if matching else None

            direct = find(target, ("single_quarter", "single_quarter_and_ytd"))
            if direct is not None:
                return direct
            if target.endswith("-Q4"):
                # A restated annual or interim statement may use a different
                # accounting basis. Until versions can be reconciled, abstain.
                if any(row["period"].startswith(target[:4] + "-Q")
                       and row["statement"] == "income_statement" and row["item"] == code
                       and str(row.get("restated", "")).lower() == "true"
                       and date.fromisoformat(row["available_date"]) <= decision
                       for row in rows):
                    continue
                annual = find(target, ("annual_ytd",))
                parts = [find(target[:4] + "-Q" + str(q), ("single_quarter", "single_quarter_and_ytd"))
                         for q in (1, 2, 3)]
                if annual is not None and all(part is not None for part in parts):
                    return annual - sum((part for part in parts if part is not None), Decimal(0))
        return None

    result: dict[str, Decimal] = {}
    revenues = [value(target, ("4000",)) for target in (period, prior)]
    for name, codes, mode in (("gross_margin_yoy_change", ("5950", "5900"), "margin"),
                              ("operating_margin_yoy_change", ("6900",), "margin"),
                              ("operating_income_yoy_growth", ("6900",), "growth"),
                              ("net_income_yoy_growth", ("8200",), "growth")):
        current, previous = (value(target, codes) for target in (period, prior))
        if current is None or previous is None:
            continue
        if mode == "margin":
            a, b = revenues
            if a is not None and b is not None and a > 0 and b > 0:
                result[name] = current/a - previous/b
        elif previous != 0:
            result[name] = (current-previous)/abs(previous)
    return result
