"""隔離研究：依已提供交易日序列成熟 H 天開盤至開盤標籤。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Callable, Mapping

TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class DailyOpenClose:
    opening: Decimal
    closing: Decimal


@dataclass(frozen=True)
class ActionObservation:
    status: str
    observed_at: datetime
    evidence_ref: str
    reference_factor: Decimal | None = None


class HorizonLabelQueue:
    """T 收盤決策、T+1 開盤進場、T+1+H 開盤退出；不模擬交易。"""

    def __init__(self, holding_sessions: int):
        if type(holding_sessions) is not int or holding_sessions < 1:
            raise ValueError('invalid holding horizon')
        self.holding_sessions = holding_sessions
        self._days: list[date] = []
        self._pending: list[dict] = []
        self._unresolved: list[dict] = []

    def advance(self, day: date, bars: Mapping[str, DailyOpenClose], *,
                action_observations: Mapping[str, ActionObservation] | None = None,
                known_at: datetime | None = None, action_verified: Callable | None = None) -> dict:
        """消費一天後輸出已成熟標籤及當日特徵；日曆完整性須由呼叫端證明。"""
        if (type(day) is not date or (self._days and day <= self._days[-1])
                or not isinstance(bars, Mapping)):
            raise ValueError('invalid or out-of-order session')
        for symbol, bar in bars.items():
            if (not isinstance(symbol, str) or not symbol.strip() or not isinstance(bar, DailyOpenClose)
                    or any(not isinstance(value, Decimal) or not value.is_finite() or value <= 0
                           for value in (bar.opening, bar.closing))):
                raise ValueError('invalid price observation')
        actions = {} if action_observations is None else action_observations
        if (not isinstance(actions, Mapping) or (action_verified is not None and not callable(action_verified))
                or (known_at is not None and
                (not isinstance(known_at, datetime) or known_at.utcoffset() is None
                 or known_at.astimezone(TAIPEI).date() < day))):
            raise ValueError('invalid action observation scope')
        for symbol, observation in actions.items():
            if (not isinstance(symbol, str) or not symbol.strip() or not isinstance(observation, ActionObservation)
                    or observation.status not in ('clear', 'action') or not observation.evidence_ref.strip()
                    or (observation.reference_factor is not None and
                        (not isinstance(observation.reference_factor, Decimal)
                         or not observation.reference_factor.is_finite() or observation.reference_factor <= 0
                         or observation.status != 'action'))
                    or not isinstance(observation.observed_at, datetime) or observation.observed_at.utcoffset() is None):
                raise ValueError('invalid action observation')
        status_cache = {}
        def action_status(symbol):
            if symbol not in status_cache:
                observation = actions.get(symbol)
                verified = (observation is not None and known_at is not None
                            and observation.observed_at <= known_at and action_verified is not None
                            and (observation.status != 'clear' or
                                 observation.observed_at >= datetime.combine(day, time(13, 30), TAIPEI))
                            and action_verified(day, symbol, observation, known_at) is True)
                status_cache[symbol] = observation.status if verified else 'unknown'
            return status_cache[symbol]
        index = len(self._days)
        for symbol in {item['symbol'] for item in self._pending
                       if item['entry_index'] <= index <= item['exit_index']}:
            action_status(symbol)
        matured, excluded, pending = [], [], []
        for item in self._pending:
            if item['entry_index'] == index:
                bar = bars.get(item['symbol'])
                if bar is None:
                    excluded.append({'decision_day': item['decision_day'], 'symbol': item['symbol'],
                                     'reason': 'scheduled_entry_missing'})
                    continue
                item['entry_open'] = bar.opening
                item['entry_day'] = day
            if item['entry_index'] <= index <= item['exit_index']:
                status = action_status(item['symbol'])
                if status != 'unknown':
                    stamp = actions[item['symbol']].observed_at
                    if item['latest_used_action_observed_at'] is None or stamp > item['latest_used_action_observed_at']:
                        item['latest_used_action_observed_at'] = stamp
                if status == 'action':
                    item['action_seen'] = True
                    if index == item['entry_index']:
                        item['action_on_entry'] = True
                    else:
                        item['action_after_entry'] = True
                        factor = actions[item['symbol']].reference_factor
                        if factor is None:
                            item['factor_missing'] = True
                        else:
                            item['reference_factor'] *= factor
                elif status == 'unknown':
                    item['action_unknown'] = True
            if item['exit_index'] == index:
                bar = bars.get(item['symbol'])
                if bar is None:
                    unresolved = {'decision_day': item['decision_day'], 'entry_day': item['entry_day'],
                                  'entry_open': item['entry_open'], 'feature': item['feature'],
                                  'scheduled_exit_day': day, 'symbol': item['symbol'],
                                  'latest_used_action_observed_at': item['latest_used_action_observed_at'],
                                  'reason': 'scheduled_exit_missing'}
                    excluded.append(unresolved)
                    self._unresolved.append(unresolved.copy())
                    continue
                matured.append({'decision_day': item['decision_day'], 'entry_day': item['entry_day'],
                                'exit_day': day, 'symbol': item['symbol'], 'feature': item['feature'],
                                'price_only_target': bar.opening / item['entry_open'] - 1,
                                'action_status': ('action' if item['action_seen'] else
                                                  'unknown' if item['action_unknown'] else 'clear'),
                                'action_on_entry': item['action_on_entry'],
                                'action_after_entry': item['action_after_entry'],
                                'latest_used_action_observed_at': item['latest_used_action_observed_at'],
                                'reference_factor_sensitivity': (
                                    bar.opening / (item['entry_open'] * item['reference_factor']) - 1
                                    if item['action_after_entry'] and not item['factor_missing'] else None),
                                'training_eligible': False})
            else:
                pending.append(item)
        self._pending = pending
        features = {symbol: bar.closing / bar.opening - 1 for symbol, bar in bars.items()}
        for symbol, feature in features.items():
            self._pending.append({'symbol': symbol, 'decision_day': day, 'feature': feature,
                                  'entry_index': index + 1, 'exit_index': index + 1 + self.holding_sessions,
                                  'action_seen': False, 'action_unknown': False,
                                  'action_on_entry': False, 'action_after_entry': False,
                                  'latest_used_action_observed_at': None,
                                  'factor_missing': False, 'reference_factor': Decimal(1)})
        self._days.append(day)
        return {'day': day, 'features': features, 'matured': matured, 'excluded': excluded,
                'pending_count': len(self._pending), 'unresolved_count': len(self._unresolved),
                'holding_sessions': self.holding_sessions,
                'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                'limitations': ['provided sessions and prices are not independently verified',
                                'missing exit is unresolved, not an assumed zero or delisting settlement',
                                'action status depends on caller-supplied complete verified evidence',
                                'reference-price ratio is only sensitivity; cash and rights terms remain unresolved',
                                'price-only target ignores costs and execution; never training eligible']}

    def unresolved(self) -> tuple[dict, ...]:
        """供後續明確公司行動／缺價處置；不自動以復牌價替代。"""
        return tuple(item.copy() for item in self._unresolved)
