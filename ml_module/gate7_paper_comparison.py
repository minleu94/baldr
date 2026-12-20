"""Gate 7 同池研究帳本。撮合證據由呼叫端驗證，預設一律待驗。"""
from __future__ import annotations

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from fractions import Fraction
from pathlib import Path
from typing import Mapping

TOP_ARMS = ('manual_rule', 'scheduled_rule', 'a0', 'v27_hgb')
ARMS = (*TOP_ARMS, 'equal_weight')
BP = Decimal(10000)
TAIPEI = timezone(timedelta(hours=8))


@dataclass(frozen=True)
class Score:
    symbol: str
    rank: int
    available_at: datetime
    data_through: date
    source_available_at: datetime


@dataclass(frozen=True)
class Target:
    arm: str
    symbol: str
    weight: Fraction


@dataclass(frozen=True)
class Comparison:
    roster: tuple[str, ...]
    common: tuple[str, ...]
    missing: Mapping[str, tuple[str, ...]]
    targets: tuple[Target, ...]
    cutoff: datetime
    entry_day: date
    observation_only: bool = False


def build_comparison(roster: tuple[str, ...], scores: Mapping[str, tuple[Score, ...]],
                     *, cutoff: datetime, signal_day: date, sessions: tuple[date, ...]) -> Comparison:
    """依原始排名保留共同池；同分順序由上游唯一 rank 固定。"""
    if (len(roster) != 150 or len(set(roster)) != 150 or any(not s for s in roster)
            or set(scores) != set(TOP_ARMS) or cutoff.utcoffset() != timedelta(hours=8)
            or sessions != tuple(sorted(set(sessions))) or cutoff.date() not in sessions
            or sessions.index(cutoff.date()) == 0 or sessions.index(cutoff.date()) + 1 >= len(sessions)
            or sessions[sessions.index(cutoff.date()) - 1] != signal_day):
        raise ValueError('母體、策略或 T-1 截止無效')
    maps: dict[str, dict[str, Score]] = {}
    for arm in TOP_ARMS:
        rows = scores[arm]
        if (len({r.symbol for r in rows}) != len(rows) or len({r.rank for r in rows}) != len(rows)
                or any(type(r.rank) is not int or r.rank <= 0 or r.available_at.utcoffset() is None
                       or r.source_available_at.utcoffset() is None
                       or r.source_available_at > r.available_at or r.available_at > cutoff
                       or r.source_available_at.astimezone(TAIPEI).date() < signal_day
                       or r.data_through != signal_day for r in rows)):
            raise ValueError('排名重複或資料超過共同截止')
        maps[arm] = {r.symbol: r for r in rows}
    common = tuple(s for s in roster if s in maps['manual_rule'] and s in maps['a0'])
    if len(common) < 10:
        raise ValueError('共同池不足十檔')
    if not all(s in maps['v27_hgb'] for s in common):
        raise ValueError('V27 HGB 未完整覆蓋共同池')
    targets = []
    for arm in TOP_ARMS:
        top = sorted((s for s in common if s in maps[arm]), key=lambda s: maps[arm][s].rank)[:10]
        if len(top) < 10:
            raise ValueError('策略共同池可評分股票不足十檔')
        targets.extend(Target(arm, s, Fraction(1, 10)) for s in top)
    targets.extend(Target('equal_weight', s, Fraction(1, len(common))) for s in common)
    missing = {a: tuple(s for s in roster if s not in maps[a]) for a in TOP_ARMS}
    return Comparison(roster, common, missing, tuple(targets), cutoff, sessions[sessions.index(cutoff.date()) + 1])


@dataclass(frozen=True)
class Match:
    price: Decimal
    shares: int
    matched_at: datetime
    available_at: datetime
    source_ref: str
    restriction_clear: bool
    prepaid: bool = False
    requires_prepayment: bool = False
    venue: str = 'unknown'
    symbol: str = ''
    side: str = ''
    action_clear: bool = False


def _valid_match(m: Match | None, day: date, as_of: datetime, symbol: str, side: str) -> bool:
    return bool(m and m.venue == 'intraday_odd_lot' and m.symbol == symbol and m.side == side
                and isinstance(m.price, Decimal) and m.price.is_finite() and m.price > 0
                and type(m.shares) is int and 0 < m.shares < 1000 and m.source_ref.strip()
                and m.matched_at.utcoffset() is not None and m.available_at.utcoffset() is not None
                and m.matched_at.astimezone(TAIPEI).date() == day
                and time(9, 10) <= m.matched_at.astimezone(TAIPEI).time() <= time(13, 30)
                and m.matched_at <= m.available_at <= as_of
                and type(m.restriction_clear) is bool and m.restriction_clear
                and type(m.action_clear) is bool and m.action_clear
                and type(m.prepaid) is bool and type(m.requires_prepayment) is bool
                and (not m.requires_prepayment or m.prepaid))


def costs(gross: Decimal, *, sell: bool, ordinary: bool = True) -> tuple[Decimal, Decimal, Decimal]:
    if not isinstance(gross, Decimal) or not gross.is_finite() or gross <= 0:
        raise ValueError('成交金額無效')
    fee = max(Decimal(20), (gross * Decimal('4.98') / BP).quantize(Decimal(1), rounding=ROUND_DOWN))
    tax = (gross * Decimal(30) / BP).quantize(Decimal(1), rounding=ROUND_DOWN) if sell and ordinary else Decimal(0)
    slip = gross * Decimal(15) / BP
    return fee, tax, slip


def entry_ledger(comparison: Comparison, *, capital: Decimal, entry_day: date, as_of: datetime,
                 matches: Mapping[str, Match], verified_sources: frozenset[str]) -> list[dict]:
    """以每袖本金配置整股，缺證據與不足配置留現金。各臂獨立計費。"""
    if (not isinstance(capital, Decimal) or not capital.is_finite() or capital <= 0
            or as_of.utcoffset() is None or entry_day != comparison.entry_day):
        raise ValueError('本金或時鐘無效')
    ledger = []
    for t in comparison.targets:
        budget = (capital * Decimal(t.weight.numerator) / Decimal(t.weight.denominator)).quantize(
            Decimal('0.01'), rounding=ROUND_DOWN)
        m = matches.get(t.symbol)
        row = dict(arm=t.arm, symbol=t.symbol, weight=t.weight, budget=budget, shares=0, entry_day=entry_day,
                   cash=budget, fee=Decimal(0), tax=Decimal(0), slippage=Decimal(0),
                   state='pending', formal_credit=False, source_ref=None)
        if (not comparison.observation_only and _valid_match(m, entry_day, as_of, t.symbol, 'buy')
                and m is not None and m.source_ref in verified_sources):
            qty = min(int(budget / m.price), m.shares)
            while qty > 0:
                gross = m.price * qty
                fee, tax, slip = costs(gross, sell=False)
                if gross + fee + slip <= budget:
                    row.update(shares=qty, cash=budget-gross-fee-slip, fee=fee, tax=tax,
                               slippage=slip, state='filled', source_ref=m.source_ref)
                    break
                qty = min(qty - 1, int((budget - fee) / (m.price * (1 + Decimal(15) / BP))))
            if qty <= 0:
                row['state'] = 'insufficient_allocation'
        ledger.append(row)
    for arm in ARMS:
        arm_rows = [r for r in ledger if r['arm'] == arm]
        if arm_rows:
            reserve = capital - sum((r['budget'] for r in arm_rows), Decimal(0))
            arm_rows[-1]['budget'] += reserve
            arm_rows[-1]['cash'] += reserve
    return ledger


@dataclass(frozen=True)
class CorporateClaim:
    amount: Decimal
    available_at: datetime
    source_ref: str
    symbol: str


def settle_position(row: dict, *, entry_day: date, exit_day: date, sessions: tuple[date, ...],
                    as_of: datetime, match: Match | None, verified_sources: frozenset[str],
                    ordinary: bool = True, corporate_receivable: CorporateClaim | None = None) -> dict:
    """未滿 H20、退出未驗或公司行動應收均保留曝險。"""
    result = dict(row, exit_state='pending', net_proceeds=None)
    if (row['entry_day'] != entry_day or as_of.utcoffset() is None or sessions != tuple(sorted(set(sessions)))
            or entry_day not in sessions or exit_day not in sessions):
        raise ValueError('交易日曆或時鐘無效')
    if (row['state'] != 'filled' or sessions.index(exit_day) - sessions.index(entry_day) < 20
            or as_of.astimezone(TAIPEI).date() < exit_day):
        return result
    if corporate_receivable is not None:
        claim = corporate_receivable
        if (not claim.amount.is_finite() or claim.amount < 0 or claim.available_at.utcoffset() is None
                or claim.available_at > as_of or claim.source_ref not in verified_sources
                or claim.symbol != row['symbol']):
            return result
        result.update(exit_state='receivable', receivable=claim.amount)
        return result
    if (not _valid_match(match, exit_day, as_of, row['symbol'], 'sell') or match is None
            or match.source_ref not in verified_sources or match.shares < row['shares']):
        return result
    gross = match.price * row['shares']
    fee, tax, slip = costs(gross, sell=True, ordinary=ordinary)
    result.update(exit_state='settled', net_proceeds=gross-fee-tax-slip,
                  exit_fee=fee, exit_tax=tax, exit_slippage=slip, exit_source=match.source_ref,
                  exit_gross=gross)
    return result


def summarize(comparison: Comparison, ledger: list[dict], *, capital: Decimal) -> dict[str, dict]:
    """各臂獨立計算成交額及費用；未驗與應收存在時不公布淨報酬。"""
    expected = {(t.arm, t.symbol): t.weight for t in comparison.targets}
    actual = {(r['arm'], r['symbol']): r['weight'] for r in ledger}
    if len(actual) != len(ledger) or actual != expected:
        raise ValueError('帳本缺列、重複或權重不符')
    result = {}
    for arm in ARMS:
        rows = [r for r in ledger if r['arm'] == arm]
        if not rows:
            continue
        zero = Decimal(0)
        budget = sum((r['budget'] for r in rows), zero)
        if budget != capital:
            raise ValueError('帳本金額與原始本金不符')
        cash = sum((r['cash'] for r in rows), zero)
        entry_fee = sum((r['fee'] for r in rows), zero)
        entry_slip = sum((r['slippage'] for r in rows), zero)
        buy = sum((r['budget']-r['cash']-r['fee']-r['slippage'] for r in rows if r['state'] == 'filled'), zero)
        sell = sum((r.get('exit_gross', zero) for r in rows), zero)
        fee = entry_fee + sum((r.get('exit_fee', zero) for r in rows), zero)
        tax = sum((r.get('exit_tax', zero) for r in rows), zero)
        slip = entry_slip + sum((r.get('exit_slippage', zero) for r in rows), zero)
        settled = all(r.get('exit_state') == 'settled' for r in rows if r['state'] == 'filled')
        complete = settled and all(r['state'] in ('filled', 'insufficient_allocation') for r in rows)
        proceeds = sum((r.get('net_proceeds') or zero for r in rows), zero)
        result[arm] = dict(turnover=buy+sell, commission=fee, tax=tax, slippage=slip,
                           retained_cash=cash, net_return=(cash+proceeds)/budget-1 if complete and budget else None)
    return result


def read_target_csv(path: Path) -> list[dict[str, str]]:
    """唯讀載入逐股對帳 CSV，保留來源字串供呼叫端驗證。"""
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def comparison_from_csv(path: Path, *, sha256: str, roster: tuple[str, ...], cutoff: datetime,
                        signal_day: date, sessions: tuple[date, ...]) -> Comparison:
    """唯讀驗證固定雜湊的五臂目標收據。"""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha256.lower():
        raise ValueError('目標 CSV SHA 不符')
    if (cutoff.utcoffset() != timedelta(hours=8) or sessions != tuple(sorted(set(sessions))) or cutoff.date() not in sessions
            or sessions.index(cutoff.date()) == 0 or sessions.index(cutoff.date()) + 1 >= len(sessions)
            or sessions[sessions.index(cutoff.date()) - 1] != signal_day
            or len(roster) != 150 or len(set(roster)) != 150):
        raise ValueError('母體或 T-1 交易日曆無效')
    entry = sessions[sessions.index(cutoff.date()) + 1]
    aliases = {'scheduled_rule_t1_offline': 'scheduled_rule', 'v27_hgb_t1_research': 'v27_hgb'}
    targets = []
    for row in csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))):
        arm = aliases.get(row['arm'], row['arm'])
        if (arm not in ARMS or row['symbol'] not in roster or row['decision_session'] != cutoff.date().isoformat()
                or row['last_price_signal_session'] != signal_day.isoformat()
                or row['planned_entry_session'] != entry.isoformat() or row['formal_credit'].lower() != 'false'
                or row['execution_evidence_status'] != 'pending'):
            raise ValueError('目標收據契約不符')
        targets.append(Target(arm, row['symbol'], Fraction(int(row['target_weight_numerator']),
                                                        int(row['target_weight_denominator']))))
    if len({(t.arm, t.symbol) for t in targets}) != len(targets):
        raise ValueError('目標重複')
    common = tuple(t.symbol for t in targets if t.arm == 'equal_weight')
    for arm in ARMS:
        group = [t for t in targets if t.arm == arm]
        n = len(common) if arm == 'equal_weight' else 10
        if (not n or len(group) != n or any(t.weight != Fraction(1, n) or t.symbol not in common for t in group)):
            raise ValueError('目標權重或共同池不符')
    # 目標表未證逐臂首次可得時鐘，只允許缺件對帳。
    return Comparison(roster, common, {'excluded': tuple(s for s in roster if s not in common)},
                      tuple(targets), cutoff, entry, observation_only=True)
