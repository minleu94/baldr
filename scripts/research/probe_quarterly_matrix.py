"""唯讀直接 PDF 證據與逐股季報代理矩陣；不產出訓練資料。"""
from __future__ import annotations

from collections import Counter
import csv
from datetime import date
import json
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace

from ml_module.pit_interval_qualification import QualificationInterval, append_intervals, create_research_ledger
from ml_module.research_feature_matrix_qualification import FeatureRow, qualify_matrix
from ml_module.research_quarterly_factors import factors
from scripts.research.read_quarterly_evidence import PIN, read_asof_many_with_exclusions

NAMES = ('gross_margin_yoy_change', 'operating_margin_yoy_change',
         'operating_income_yoy_growth', 'net_income_yoy_growth')


def quarter_age(period: str, decision: date) -> int:
    year, quarter = period.split('-Q')
    if len(year) != 4 or not year.isdigit() or quarter not in ('1', '2', '3', '4'):
        raise ValueError('invalid indexed quarter')
    age = (decision.year - int(year)) * 4 + (decision.month - 1) // 3 + 1 - int(quarter)
    if age < 1:
        raise ValueError('indexed quarter is not before decision quarter')
    return age


def select_values(rows: list[dict], decision: date) -> tuple[str | None, int | None, dict, str | None]:
    periods = sorted({row['period'] for row in rows}, reverse=True)
    if not periods:
        return None, None, {}, None
    try:
        age = quarter_age(periods[0], decision)
        values = factors(rows, periods[0], decision)
    except (ValueError, ArithmeticError):
        return None, None, {}, 'invalid_or_ambiguous_quarterly_factors'
    return periods[0], age, values, None


def main() -> None:
    if len(sys.argv) != 5 or sys.argv[4] != '--retrospective-assumption':
        raise ValueError('explicit --retrospective-assumption required; historical custody not established')
    index, root, decision = Path(sys.argv[1]), Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
    with index.open(encoding='utf-8-sig', newline='') as stream:
        symbols = sorted({row['stock_code'] for row in csv.DictReader(stream)})
    if not symbols:
        raise ValueError('empty index')
    batch, rejected = read_asof_many_with_exclusions(index, decision, symbols, evidence_root=root,
                                                     retrospective_assumption=True)
    feature_rows, intervals = [], []
    counts = Counter()
    selected_periods = Counter()
    sensitivity = {limit: Counter() for limit in (1, 2, 3)}
    for symbol in symbols:
        rows = batch[symbol]
        # 不能挑選較早有資料的季度替代最新已知季度，避免依結果選樣。
        period, age, values, factor_error = select_values(rows, decision)
        reason = rejected.get(symbol) or factor_error
        counts['excluded_source_symbols'] += int(symbol in rejected)
        counts['excluded_factor_symbols'] += int(factor_error is not None)
        if period:
            selected_periods[period] += 1
        for limit, bucket in sensitivity.items():
            bucket['invalid_source_or_factor'] += int(reason is not None)
            bucket['no_indexed_period'] += int(age is None and reason is None)
            bucket['stale'] += int(age is not None and age > limit)
            bucket['fresh_any_factor'] += int(age is not None and age <= limit and bool(values))
            bucket['fresh_all_four'] += int(age is not None and age <= limit and all(name in values for name in NAMES))
        counts['any_factor'] += int(bool(values))
        counts['all_four_factors'] += int(all(name in values for name in NAMES))
        feature_rows.append(FeatureRow(decision, symbol, {'quarter.' + k: v for k, v in values.items()}))
        for name in NAMES:
            counts[name] += int(name in values)
            intervals.append(QualificationInterval(symbol, 'quarter.' + name, decision, decision,
                                                   'D', 'sha256:' + PIN,
                                                   'unverified_observation_clock' if name in values else (reason or 'missing')))
    with sqlite3.connect(':memory:') as ledger:
        create_research_ledger(ledger)
        append_intervals(ledger, intervals)
        definitions = [SimpleNamespace(feature_id='quarter.' + name, formal_training_eligible=False,
                                       is_numeric_feature=True) for name in NAMES]
        result = qualify_matrix(ledger, feature_rows, definitions)
        matrix = {'shape': list(result['bits'].shape), 'dtype': str(result['bits'].dtype),
                  'formal_rows': int(result['formal_rows'].sum()), 'main_rows': int(result['main_rows'].sum()),
                  'proxy_complete_rows': int(result['proxy_rows'].sum())}
        if matrix['proxy_complete_rows'] or matrix['main_rows'] or matrix['formal_rows']:
            raise ValueError('unverified observation clock must not qualify')
    print(json.dumps({'decision': decision.isoformat(), 'symbols': len(symbols), 'counts': counts,
                      'latest_indexed_periods': selected_periods, 'matrix': matrix,
                      'freshness_sensitivity_quarters': sensitivity,
                      'retrospective_assumption': True, 'training_eligible': False,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅 direct 證據索引所列股票，非完整母體',
                                      '引用原件雜湊核對不等於重新解析 PDF 或證明更早版本不存在',
                                      '最新索引季度不證明已涵蓋最新實際申報；假設性數值不得授予 C 訓練遮罩',
                                      '新鮮度上限僅供敏感度分析，不是已接受政策或新訓練遮罩',
                                      '未輸出模型資料、未證明投資結果']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
