"""Gate 7 隔離重播。只接收綁定雜湊的行情與情境，禁止向現況服務補值。"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
import json
import csv
import io
from typing import Any

import pandas as pd

from app_module.recommendation.evaluation_driver import evaluate_candidate_staged
from app_module.recommendation.input_preparation import minimum_recommendation_history_rows
from app_module.recommendation_run_support import configured_volume_change_min_percent
from app_module.recommendation.score_projection import project_legacy_recommendation_score
from decision_module.derived_market_features import enrich_latest_market_features
from decision_module.recommendation.contracts import RecommendationItem
from decision_module.recommendation.evaluate import (
    CandidateSeed, IndustryChangeSourceKind, IndustryContextFact, RecommendationEvaluationPolicy,
    RecommendationEvaluator, SourceFactKind, SourceFactResponse,
)


def replay_reference_scores(raw: bytes) -> dict[str, Any]:
    """以固定歷史 CSV 重播價格分數後段，產業情境缺失，僅供研究。"""
    digest = sha256(raw).hexdigest()
    if digest != '58c4b998c632529b8a353fb58d9516cab688810968c838771bf0c67dc8296845':
        raise ValueError('reference CSV hash mismatch')
    records = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    if len(records) != 145 or len({r['symbol'] for r in records}) != 145:
        raise ValueError('reference universe mismatch')
    policy = RecommendationEvaluationPolicy(
        invocation_id='gate7-reference-' + digest, decision_date=date(2026, 12, 17),
        decision_date_text='2026-12-17', top_n=10, industry_context_required=False,
    )
    evaluator = RecommendationEvaluator()
    outcomes = []
    for row in records:
        if (row['decision_session'], row['last_signal_session'], row['formal_credit']) != (
            '2026-12-17', '2026-12-16', 'false'
        ):
            raise ValueError('reference clock or credit mismatch')
        symbol = row['symbol']
        value = row['strategy_score']
        projection = project_legacy_recommendation_score(value, include_quantile_score_bp=False) if value else None
        seed = CandidateSeed(
            policy.invocation_id, symbol, symbol, 60, bool(value),
            item=RecommendationItem(stock_code=symbol, rule_score=projection.contract_value) if projection else None,
            score=projection.score if projection else None,
        )

        def missing_fact(request: Any) -> SourceFactResponse:
            raise ValueError('historical industry context unavailable')

        outcomes.append(evaluate_candidate_staged(evaluator, seed, policy, missing_fact))
    batch = evaluator.evaluate_batch_result(tuple(outcomes), policy)
    return {'source_sha256': digest, 'formal_credit': False,
            'context_mode': 'historical_price_only_industry_missing',
            'top10': tuple(item.stock_code for item in batch.decision.items),
            'evaluation': batch, 'rows': records}


def replay_scheduled_rule(bundle: bytes, expected_sha256: str, *, cutoff: date,
                          decision_session: date, configurator: Any) -> dict[str, Any]:
    """沿用排程參數與固定排名。呼叫端須獨立取得批次雜湊。"""
    digest = sha256(bundle).hexdigest()
    if digest != expected_sha256:
        raise ValueError("bundle hash mismatch")
    data = json.loads(bundle)
    # 交易日序列與來源首次可得時鐘均由同一雜湊綁定。
    sessions = [date.fromisoformat(s) for s in data['trading_sessions']]
    if sessions != sorted(set(sessions)) or decision_session not in sessions or sessions.index(decision_session) == 0 or sessions[sessions.index(decision_session) - 1] != cutoff:
        raise ValueError('invalid trading calendar T-1')
    available = datetime.fromisoformat(data['available_at'])
    deadline = datetime.fromisoformat(data['decision_at'])
    if (available.utcoffset() is None or deadline.utcoffset() != timedelta(hours=8)
            or available > deadline or deadline.date() != decision_session
            or available.astimezone(deadline.tzinfo).date() < cutoff):
        raise ValueError('invalid availability clock')
    if cutoff >= decision_session or data['cutoff'] != cutoff.isoformat():
        raise ValueError("invalid T-1 cutoff")
    if data['decision_session'] != decision_session.isoformat():
        raise ValueError("decision session mismatch")
    universe = data['universe']
    if not universe or len(set(universe)) != len(universe):
        raise ValueError("empty or duplicate universe")
    if set(data['prices']) != set(universe):
        raise ValueError("price universe mismatch")
    from scripts.scheduled.run_scheduled_recommendation_snapshot import _runtime_config
    config = _runtime_config(data['config'])
    minimum = minimum_recommendation_history_rows(config)
    if config.get('recommendation_ranking', {}).get('threshold_mode', 'fixed') != 'fixed':
        raise ValueError('fixed ranking required')
    filters = config.get('filters', {})
    pe = Decimal(str(filters.get('pe_ratio_max', '999')))
    revenue = Decimal(str(filters.get('monthly_revenue_yoy_min', '-100')))
    if pe < 999 or revenue > -100:
        raise ValueError("fundamental gates require separately bound PIT implementation")
    policy = RecommendationEvaluationPolicy(
        invocation_id='gate7-isolated-' + digest, decision_date=decision_session,
        decision_date_text=decision_session.isoformat(), top_n=10,
        volume_change_min_percent=configured_volume_change_min_percent(config),
        industry_context_required=not data.get('historical_price_only', False),
    )
    evaluator = RecommendationEvaluator()
    outcomes = []
    rows = []
    for symbol in universe:
        frame = pd.DataFrame(data['prices'][symbol])
        if frame.empty or '日期' not in frame:
            raise ValueError('missing price history: ' + symbol)
        dates = [date.fromisoformat(str(v)[:10]) for v in frame['日期']]
        if (len(dates) < minimum or dates != sorted(set(dates)) or dates[-1] != cutoff
                or not set(dates).issubset(sessions)):
            raise ValueError('invalid history dates: ' + symbol)
        if '證券代號' not in frame or set(frame['證券代號'].astype(str)) != {symbol}:
            raise ValueError('price symbol mismatch: ' + symbol)
        frame = enrich_latest_market_features(frame)
        result = configurator.generate_recommendations(frame, deepcopy(config))
        volume = Decimal(str(frame.iloc[-1]['成交量變化率%']))
        item = score = None
        if not result.empty:
            latest = result.iloc[-1]
            raw = latest.get('FinalScore', latest.get('TotalScore', latest.get('綜合評分')))
            projection = project_legacy_recommendation_score(raw, include_quantile_score_bp=False)
            item = RecommendationItem(stock_code=symbol, rule_score=projection.contract_value)
            score = projection.score
        seed = CandidateSeed(policy.invocation_id, symbol, symbol, len(frame),
                             not result.empty, latest_volume_change_percent=volume,
                             item=item, score=score)

        def read_fact(request: Any) -> SourceFactResponse:
            if request.kind != SourceFactKind.INDUSTRY_CONTEXT:
                raise ValueError('unsupported source fact')
            fact = data['industry'][symbol]
            stamp = datetime.fromisoformat(fact['available_at'])
            if (stamp.utcoffset() is None or stamp > deadline
                    or date.fromisoformat(fact['data_through']) > cutoff):
                raise ValueError('industry fact after cutoff')
            change = fact.get('first_change_percent')
            if change is not None and not Decimal(str(change)).is_finite():
                raise ValueError('invalid industry change')
            return SourceFactResponse(request=request, value=IndustryContextFact(
                industries=tuple(fact['industries']),
                first_industry_change_percent=Decimal(str(change)) if change is not None else None,
                first_industry_change_source_kind=(IndustryChangeSourceKind.LEGACY_DECIMAL
                    if change is not None else IndustryChangeSourceKind.UNAVAILABLE),
            ))

        outcome = evaluate_candidate_staged(evaluator, seed, policy, read_fact)
        outcomes.append(outcome)
        rows.append({'symbol': symbol, 'score': str(score.ordering_value) if score else None,
                     'status': outcome.status, 'reasons': outcome.reason_codes})
    batch = evaluator.evaluate_batch_result(tuple(outcomes), policy)
    return {'source_sha256': digest, 'cutoff': cutoff.isoformat(),
            'decision_session': decision_session.isoformat(), 'formal_credit': False,
            'context_mode': ('historical_price_only_industry_missing' if data.get('historical_price_only', False)
                             else 'bound_industry'),
            'top10': tuple(item.stock_code for item in batch.decision.items),
            'rows': rows, 'evaluation': batch}
