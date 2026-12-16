"""Coverage of an explicitly supplied decision universe; unknown categories stay visible."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class CoverageRow:
    feature: str
    symbol: str
    day: date
    eligible: bool
    size_bucket: str
    industry: str
    lifecycle: str


def coverage_report(rows: Iterable[CoverageRow], *, cliff_pp: Decimal = Decimal("15"),
                    sessions: Sequence[date] | None = None,
                    expected_universe: Mapping[date, Sequence[str]] | None = None,
                    expected_features: Sequence[str] | None = None) -> dict:
    """Count coverage and detect adjacent and preceding-20-session percentage-point drops.

    The caller must supply the complete intended candidate universe and as-of categories.
    No attempt is made to infer whether the supplied universe or dates are complete.
    """
    if not cliff_pp.is_finite() or cliff_pp < 0 or cliff_pp > 100:
        raise ValueError("invalid cliff threshold")
    dimensions: dict[str, dict[tuple[str, str], list[int]]] = {
        name: {} for name in ("year", "symbol", "size_bucket", "industry", "lifecycle", "day")}
    seen: set[tuple[str, str, date]] = set()
    days_by_feature: dict[str, set[date]] = {}
    identity_categories: dict[tuple[date, str], tuple[str, str, str]] = {}
    for row in rows:
        if (not row.feature.strip() or not row.symbol.strip() or type(row.eligible) is not bool
                or not row.size_bucket.strip() or not row.industry.strip() or not row.lifecycle.strip()):
            raise ValueError("invalid coverage row")
        key = (row.feature, row.symbol, row.day)
        if key in seen:
            raise ValueError("duplicate feature/symbol/day")
        seen.add(key)
        days_by_feature.setdefault(row.feature, set()).add(row.day)
        identity = (row.day, row.symbol)
        categories = (row.size_bucket, row.industry, row.lifecycle)
        if identity in identity_categories and identity_categories[identity] != categories:
            raise ValueError("inconsistent categories for symbol/day")
        identity_categories[identity] = categories
        groups = {"year": str(row.day.year), "symbol": row.symbol, "size_bucket": row.size_bucket, "industry": row.industry,
                  "lifecycle": row.lifecycle, "day": row.day.isoformat()}
        for dimension, group in groups.items():
            count = dimensions[dimension].setdefault((row.feature, group), [0, 0])
            count[0] += 1
            count[1] += int(row.eligible)
    actual_days = sorted({key[2] for key in seen})
    features = {key[0] for key in seen}
    if expected_features is not None:
        if (not expected_features or any(not isinstance(name, str) or not name.strip() for name in expected_features)
                or len(set(expected_features)) != len(expected_features) or set(expected_features) != features):
            raise ValueError('expected feature list mismatch')
    by_identity: dict[tuple[date, str], set[str]] = {}
    by_day: dict[date, set[str]] = {}
    for feature, symbol, day in seen:
        by_identity.setdefault((day, symbol), set()).add(feature)
        by_day.setdefault(day, set()).add(symbol)
    if any(present != features for present in by_identity.values()):
        raise ValueError('missing feature row in supplied candidate universe')
    if expected_universe is not None:
        if not expected_universe or set(expected_universe) != set(actual_days):
            raise ValueError('expected universe dates mismatch')
        for day, symbols in expected_universe.items():
            if (not symbols or any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols)
                    or len(set(symbols)) != len(symbols)
                    or set(symbols) != by_day[day]):
                raise ValueError('expected universe symbols mismatch')
    if sessions is not None:
        if (not sessions or list(sessions) != sorted(set(sessions)) or list(sessions) != actual_days
                or any(days != set(sessions) for days in days_by_feature.values())):
            raise ValueError('calendar does not match feature coverage')
    results = {dimension: [{"feature": feature, "group": group, "candidates": count[0], "eligible": count[1]}
                           for (feature, group), count in sorted(groups.items())]
               for dimension, groups in dimensions.items()}
    cliffs = []
    previous: dict[str, dict] = {}
    for current in results["day"]:
        feature = current["feature"]
        if feature in previous:
            old = previous[feature]
            drop = Decimal(100) * (Decimal(old["eligible"]) / old["candidates"]
                                   - Decimal(current["eligible"]) / current["candidates"])
            # Compare cross-products, avoiding rounded division at the threshold.
            numerator = 100 * (old["eligible"] * current["candidates"] - current["eligible"] * old["candidates"])
            denominator = old["candidates"] * current["candidates"]
            if Decimal(numerator) > cliff_pp * denominator:
                cliffs.append({"feature": feature, "previous_day": old["group"], "day": current["group"],
                               "drop_percentage_points": str(drop), "reason": "EXIT_CLIFF_DETECTED"})
        previous[feature] = current
    rolling_cliffs = []
    daily_by_feature: dict[str, list[dict]] = {}
    for current in results['day']:
        daily_by_feature.setdefault(current['feature'], []).append(current)
    for feature, daily in daily_by_feature.items():
        for index in range(20, len(daily)):
            window = daily[index - 20:index]
            baseline = sum((Fraction(item['eligible'], item['candidates']) for item in window), Fraction()) / 20
            current = daily[index]
            drop = 100 * (baseline - Fraction(current['eligible'], current['candidates']))
            if drop > Fraction(cliff_pp):
                value = Decimal(drop.numerator) / Decimal(drop.denominator)
                rolling_cliffs.append({'feature': feature, 'day': current['group'],
                                       'baseline_first_day': window[0]['group'],
                                       'baseline_last_day': window[-1]['group'],
                                       'baseline_sessions': 20, 'drop_percentage_points': str(value),
                                       'reason': 'EXIT_CLIFF_DETECTED'})
    zero_eligible = [{'feature': item['feature'], 'day': item['group']}
                     for item in results['day'] if item['eligible'] == 0]
    status = ('cliff_detected' if cliffs or rolling_cliffs else 'zero_eligible' if zero_eligible
              else 'insufficient_history' if len(actual_days) < 21
              else 'calendar_not_supplied' if sessions is None else 'no_cliff_on_supplied_calendar')
    declared_pass = (status == 'no_cliff_on_supplied_calendar'
                     and expected_universe is not None and expected_features is not None)
    return {"dimensions": results, "cliffs": cliffs, 'rolling_20_cliffs': rolling_cliffs,
            'zero_eligible_days': zero_eligible,
            "blocked": bool(cliffs or rolling_cliffs or zero_eligible), 'gate_status': status,
            'cliff_gate_ready': sessions is not None and len(actual_days) >= 21,
            'cliff_check_passed': status == 'no_cliff_on_supplied_calendar',
            'expected_universe_checked': expected_universe is not None,
            'expected_features_checked': expected_features is not None,
            'declared_scope_cliff_check_passed': declared_pass,
            'training_upload_blocked': not declared_pass,
            "scope": "supplied candidate rows only; no calendar or universe completeness assertion"}


def coverage_from_matrix(matrix: Mapping, *, mode: str, categories: Mapping[tuple[date, str], Mapping] | None = None,
                         sessions: Sequence[date] | None = None,
                         expected_universe: Mapping[date, Sequence[str]] | None = None,
                         expected_features: Sequence[str] | None = None) -> dict:
    """以逐格資格位元統計；缺失分類明列 unknown，不推定完整母體。"""
    import numpy as np
    from ml_module.research_feature_matrix_qualification import FORMAL, MAIN, PROXY
    if mode not in ('main', 'proxy_sensitivity'):
        raise ValueError('invalid coverage mode')
    identities, names, bits = matrix['identities'], matrix['features'], matrix['bits']
    if (not names or len(set(names)) != len(names) or len(set(identities)) != len(identities)
            or not isinstance(bits, np.ndarray) or bits.dtype != np.dtype('uint8')
            or bits.shape != (len(identities), len(names))
            or np.any(bits & np.uint8(~(FORMAL | MAIN | PROXY) & 0xff))):
        raise ValueError('invalid qualification matrix')
    categories = categories or {}
    if not set(categories).issubset(set(identities)):
        raise ValueError('category identity outside matrix')
    allowed = MAIN if mode == 'main' else MAIN | PROXY
    def feature_rows():
        for i, (day, symbol) in enumerate(identities):
            group = categories.get((day, symbol), {})
            for j, name in enumerate(names):
                yield CoverageRow(name, symbol, day, bool(int(bits[i, j]) & allowed),
                                  group.get('size_bucket', 'unknown'), group.get('industry', 'unknown'),
                                  group.get('lifecycle', 'unknown'))
    report = coverage_report(feature_rows(), sessions=sessions, expected_universe=expected_universe,
                             expected_features=expected_features)
    # Per-feature rates can remain steady while their intersection collapses.
    # Measure exactly the all-required-features mask used to select training rows.
    joint_name = '__all_required_features__'
    def joint_rows():
        for i, (day, symbol) in enumerate(identities):
            group = categories.get((day, symbol), {})
            yield CoverageRow(joint_name, symbol, day, bool(np.all((bits[i] & allowed) != 0)),
                              group.get('size_bucket', 'unknown'), group.get('industry', 'unknown'),
                              group.get('lifecycle', 'unknown'))
    joint = coverage_report(joint_rows(), sessions=sessions, expected_universe=expected_universe,
                            expected_features=[joint_name] if expected_features is not None else None)
    report['joint_rows'] = joint
    report['feature_cliff_check_passed'] = report['cliff_check_passed']
    report['feature_declared_scope_cliff_check_passed'] = report['declared_scope_cliff_check_passed']
    report['cliff_check_passed'] = report['cliff_check_passed'] and joint['cliff_check_passed']
    report['declared_scope_cliff_check_passed'] = (
        report['declared_scope_cliff_check_passed'] and joint['declared_scope_cliff_check_passed'])
    if joint['gate_status'] == 'cliff_detected':
        report['gate_status'] = 'cliff_detected'
    elif joint['gate_status'] == 'zero_eligible' and report['gate_status'] != 'cliff_detected':
        report['gate_status'] = 'zero_eligible'
    report['training_upload_blocked'] = report['training_upload_blocked'] or joint['training_upload_blocked']
    report['blocked'] = report['blocked'] or joint['blocked']
    report.update(mode=mode, candidate_only=True, formal_pit=False, promotion_eligible=False)
    return report
