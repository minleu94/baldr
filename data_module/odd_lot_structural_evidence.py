"""核對上市日線缺價與零股統計；不寫入行情或授予正式資料資格。

此模組只核對呼叫端提供的 capture 內容、hash 與時間是否一致。呼叫端
仍須驗證 capture receipt 的來源、保存完整性及其與決策的綁定。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import hashlib
import json
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo


_TAIPEI = ZoneInfo('Asia/Taipei')
_MAX_BYTES = 8 * 1024 * 1024
_PATHS = {
    'daily': {'/exchangeReport/MI_INDEX', '/rwd/zh/afterTrading/MI_INDEX'},
    'intraday': {'/exchangeReport/TWTC7U'},
    'afterhours': {'/exchangeReport/TWT53U'},
}
_NAMES = ('成交股數', '成交筆數', '成交金額')
_OHLC = ('開盤價', '最高價', '最低價', '收盤價')


@dataclass(frozen=True)
class SourceCapture:
    url: str
    status: int
    received_at: datetime
    body: bytes
    sha256: str


@dataclass(frozen=True)
class StructuralGapAssessment:
    status: str
    reason: str
    latest_evidence_at: datetime | None = None
    daily_totals: tuple[int, int, int] | None = None


def assess_odd_lot_only_gap(
    *, symbol: str, session: date, decision_at: datetime,
    daily: SourceCapture, intraday: SourceCapture, afterhours: SourceCapture,
) -> StructuralGapAssessment:
    """以三份官方回應作逐鍵對照；未知或無法驗證時永不標成可排除。"""
    try:
        if not isinstance(symbol, str) or not symbol.isascii() or not symbol.isalnum() or not 4 <= len(symbol) <= 6:
            raise ValueError('symbol_invalid')
        if not isinstance(session, date) or isinstance(session, datetime):
            raise ValueError('session_invalid')
        if not isinstance(decision_at, datetime) or decision_at.tzinfo is None or decision_at.utcoffset() is None:
            raise ValueError('decision_time_invalid')
        decision = decision_at.astimezone(timezone.utc)
        if session > decision.astimezone(_TAIPEI).date():
            raise ValueError('session_after_decision')
        captures = {'daily': daily, 'intraday': intraday, 'afterhours': afterhours}
        rows: dict[str, dict[str, object]] = {}
        received: list[datetime] = []
        for kind, capture in captures.items():
            if not isinstance(capture, SourceCapture):
                raise ValueError('capture_invalid')
            if not isinstance(capture.received_at, datetime) or capture.received_at.tzinfo is None or capture.received_at.utcoffset() is None:
                raise ValueError('capture_time_invalid')
            when = capture.received_at.astimezone(timezone.utc)
            if when > decision or when.astimezone(_TAIPEI).date() < session:
                raise ValueError('capture_outside_decision_window')
            earliest = datetime.combine(session, time(13, 30) if kind == 'intraday' else time(14, 30), tzinfo=_TAIPEI)
            if when < earliest.astimezone(timezone.utc):
                raise ValueError('capture_before_market_close')
            received.append(when)
            url = urlsplit(capture.url)
            query = parse_qs(url.query, keep_blank_values=True)
            if (url.scheme != 'https' or url.netloc != 'www.twse.com.tw'
                or url.path not in _PATHS[kind] or url.fragment
                or query.get('date') != [session.strftime('%Y%m%d')]
                or query.get('response') != ['json']
                or query.get('type' if kind == 'daily' else 'selectType') != ['ALL']
                or set(query) != {'date', 'response', 'type' if kind == 'daily' else 'selectType'}):
                raise ValueError('capture_url_invalid')
            if type(capture.status) is not int or capture.status != 200:
                raise ValueError('capture_http_invalid')
            if not isinstance(capture.body, bytes) or not 0 < len(capture.body) <= _MAX_BYTES:
                raise ValueError('capture_body_invalid')
            digest = hashlib.sha256(capture.body).hexdigest()
            if capture.sha256 != digest:
                raise ValueError('capture_hash_mismatch')
            payload = json.loads(capture.body.decode('utf-8-sig'))
            if not isinstance(payload, dict) or payload.get('stat') != 'OK' or payload.get('date') != session.strftime('%Y%m%d'):
                raise ValueError('source_date_or_status_invalid')
            tables = payload.get('tables') if kind == 'daily' else [payload]
            if not isinstance(tables, list):
                raise ValueError('source_schema_invalid')
            matches: list[dict[str, object]] = []
            required = ('證券代號', *_NAMES, *(_OHLC if kind == 'daily' else ()))
            for table in tables:
                if not isinstance(table, dict):
                    continue
                fields, data = table.get('fields'), table.get('data')
                if not isinstance(fields, list) or len(fields) != len(set(fields)) or not all(name in fields for name in required) or not isinstance(data, list):
                    continue
                indices = {name: fields.index(name) for name in required}
                for row in data:
                    if not isinstance(row, list) or len(row) != len(fields):
                        raise ValueError('source_row_invalid')
                    if row[indices['證券代號']] == symbol:
                        matches.append({name: row[index] for name, index in indices.items()})
            if len(matches) != 1:
                raise ValueError('source_symbol_missing_or_ambiguous')
            rows[kind] = matches[0]
        if any(rows['daily'][name] != '--' for name in _OHLC):
            raise ValueError('daily_ohlc_not_fully_absent')
        shares, trades, amount = _NAMES
        totals = {
            kind: (_parse_count(row[shares]), _parse_count(row[trades]), _parse_count(row[amount]))
            for kind, row in rows.items()
        }
        if any(value <= 0 for value in totals['daily']) or any(
            totals['daily'][i] != totals['intraday'][i] + totals['afterhours'][i]
            for i in range(3)
        ) or any(not (all(value == 0 for value in part) or all(value > 0 for value in part))
                 for part in (totals['intraday'], totals['afterhours'])):
            raise ValueError('odd_lot_totals_do_not_match')
        return StructuralGapAssessment('candidate_odd_lot_only', 'three_source_totals_match', max(received), totals['daily'])
    except (ValueError, TypeError, KeyError, UnicodeError, json.JSONDecodeError) as error:
        return StructuralGapAssessment('unknown', str(error) or type(error).__name__)


def _parse_count(value: object) -> int:
    if not isinstance(value, str):
        raise ValueError('source_total_invalid')
    text = value.replace(',', '')
    if not text.isascii() or not text.isdigit() or len(text) > 18:
        raise ValueError('source_total_invalid')
    return int(text)
