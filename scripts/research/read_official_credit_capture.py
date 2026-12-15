"""依實際擷取時鐘讀取九日官方信用原件，不回溯宣稱 PIT。"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

from scripts.research.audit_credit_gap_versions import integer
from scripts.research.capture_official_credit_gap import OUT, validate

RECEIPT_SHA = "3bf8a5023e81a8e324d58eb08f861da6e56adf1fb07894ccefd6bb8b4249739b"


def read_report(folder: Path, *, venue: str, report_date: str,
                decision_at: datetime, receipt_sha256: str = RECEIPT_SHA) -> dict[str, dict] | None:
    """驗證並一次讀取某日報表；尚未擷取時回傳 None。"""
    if decision_at.utcoffset() is None:
        raise ValueError("decision clock must be timezone aware")
    receipt_raw = (folder / "capture_receipt.json").read_bytes()
    if hashlib.sha256(receipt_raw).hexdigest() != receipt_sha256:
        raise ValueError("capture receipt hash mismatch")
    receipt = json.loads(receipt_raw)
    if receipt.get("candidate_only") is not True or receipt.get("formal_pit") is not False:
        raise ValueError("invalid capture scope")
    entries = [r for r in receipt["receipts"] if r.get("venue") == venue and r.get("requested_date") == report_date]
    if len(entries) != 1:
        raise ValueError("missing or ambiguous report")
    entry = entries[0]
    if "error_type" in entry:
        raise ValueError("capture failed")
    observed = datetime.fromisoformat(entry["observed_at_utc"])
    if observed.utcoffset() is None:
        raise ValueError("naive capture clock")
    report_day = datetime.strptime(report_date, '%Y%m%d').date()
    taipei = timezone(timedelta(hours=8))
    if observed.astimezone(taipei).date() < report_day:
        raise ValueError("capture predates report")
    if observed > decision_at:
        return None
    path = (folder / entry["file"]).resolve()
    if not path.is_relative_to(folder.resolve()):
        raise ValueError("source escapes capture directory")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("source hash mismatch")
    data = json.loads(raw)
    detail = validate(data, venue, report_date)
    if detail["rows"] != entry["rows"]:
        raise ValueError("row count mismatch")
    table = next(t for t in data["tables"] if t.get("fields") == detail["fields"])
    margin_previous = 5 if venue == "twse" else 2
    short_today, short_previous = (12, 11) if venue == "twse" else (14, 10)
    result = {}
    for row in table['data']:
        symbol = str(row[0]).strip()
        result[symbol] = {"venue": venue, "report_date": report_date, "symbol": symbol,
                          "observed_at": observed.isoformat(), "source_sha256": entry["sha256"],
                          "margin_today_raw": integer(row[6]), "margin_previous_raw": integer(row[margin_previous]),
                          "short_today_raw": integer(row[short_today]), "short_previous_raw": integer(row[short_previous]),
                          "unit_status": "not_fully_proven_do_not_convert", "formal_pit": False,
                          "limitation": "actual capture time only; no proof of historical first publication or revision"}
    return result


def read_row(folder: Path, *, venue: str, report_date: str, symbol: str,
             decision_at: datetime, receipt_sha256: str = RECEIPT_SHA) -> dict | None:
    report = read_report(folder, venue=venue, report_date=report_date,
                         decision_at=decision_at, receipt_sha256=receipt_sha256)
    return report.get(symbol) if report is not None else None


def _compare_rows(first: dict | None, second: dict | None) -> dict:
    result = {}
    for name in ('margin', 'short'):
        a = first[name + '_today_raw'] if first else None
        b = second[name + '_previous_raw'] if second else None
        if a is None or b is None:
            status, value = 'missing_or_not_yet_observed', None
        elif a != b:
            status, value = 'source_conflict', None
        else:
            status, value = 'equal_raw_proxy', a
        result[name] = {'status': status, 'raw_value': value}
    return result


def reconcile_report_pair(folder: Path, *, venue: str, report_date: str, next_report_date: str,
                          symbols: list[str], decision_at: datetime, sessions: list[str],
                          receipt_sha256: str = RECEIPT_SHA, include_evidence: bool = False,
                          next_folder: Path | None = None, next_receipt_sha256: str | None = None) -> dict[str, dict]:
    """固定外部候選清單並各讀報表一次；不以未來報表決定歷史母體。"""
    if ((next_folder is None) != (next_receipt_sha256 is None)
            or type(include_evidence) is not bool or not symbols or len(set(symbols)) != len(symbols) or any(not s.strip() for s in symbols)
            or not sessions or sessions != sorted(set(sessions))):
        raise ValueError('invalid symbols or calendar')
    for day in sessions:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError('invalid session date')
    try:
        current = datetime.strptime(report_date, '%Y%m%d').date().isoformat()
        following = datetime.strptime(next_report_date, '%Y%m%d').date().isoformat()
        index = sessions.index(current)
    except ValueError as exc:
        raise ValueError('invalid report date or missing calendar session') from exc
    if index + 1 >= len(sessions) or sessions[index + 1] != following:
        raise ValueError('reports are not adjacent sessions')
    first = read_report(folder, venue=venue, report_date=report_date,
                        decision_at=decision_at, receipt_sha256=receipt_sha256) or {}
    second = read_report(next_folder if next_folder is not None else folder, venue=venue, report_date=next_report_date,
                         decision_at=decision_at,
                         receipt_sha256=next_receipt_sha256 if next_receipt_sha256 is not None else receipt_sha256) or {}
    results = {}
    for symbol in symbols:
        a, b = first.get(symbol), second.get(symbol)
        values = _compare_rows(a, b)
        if not include_evidence:
            results[symbol] = values
            continue
        evidence = [{'report_date': row['report_date'], 'source_sha256': row['source_sha256'],
                     'observed_at': row['observed_at']} if row else None for row in (a, b)]
        available_at = max(datetime.fromisoformat(row['observed_at']) for row in (a, b)).isoformat() if a and b else None
        results[symbol] = {'venue': venue, 'symbol': symbol, 'values': values, 'sources': evidence,
                           'available_at': available_at, 'candidate_only': True, 'formal_pit': False,
                           'promotion_eligible': False, 'tier': 'C_proxy',
                           'unit_status': 'not_fully_proven_do_not_convert'}
        if venue == 'twse':
            # TWSE 說明優先參考次日報表的前日餘額；獨立保留，不覆寫嚴格比對。
            results[symbol]['twse_preferred_prior_proxy'] = {
                'report_date': next_report_date, 'observed_at': b['observed_at'] if b else None,
                'source_sha256': b['source_sha256'] if b else None,
                'margin_raw': b['margin_previous_raw'] if b else None,
                'short_raw': b['short_previous_raw'] if b else None,
                'policy': 'later_report_prior_balance', 'tier': 'C_proxy', 'formal_pit': False}
    return results


def reconcile_adjacent(folder: Path, *, venue: str, report_date: str, next_report_date: str,
                       symbol: str, decision_at: datetime, sessions: list[str],
                       receipt_sha256: str = RECEIPT_SHA) -> dict:
    """按實際擷取時間比對相鄰報表；衝突或缺欄不傳回可用值。

    呼叫端須證明交易日曆完整；報表單位、來源修訂與證券身分仍未被本函式驗證。
    """
    if not sessions or sessions != sorted(set(sessions)):
        raise ValueError('invalid session calendar')
    for day in sessions:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError('invalid session date')
    try:
        current = datetime.strptime(report_date, '%Y%m%d').date().isoformat()
        following = datetime.strptime(next_report_date, '%Y%m%d').date().isoformat()
        index = sessions.index(current)
    except ValueError as exc:
        raise ValueError('invalid report date or missing calendar session') from exc
    if index + 1 >= len(sessions) or sessions[index + 1] != following:
        raise ValueError('reports are not adjacent sessions')
    first = read_row(folder, venue=venue, report_date=report_date, symbol=symbol,
                     decision_at=decision_at, receipt_sha256=receipt_sha256)
    second = read_row(folder, venue=venue, report_date=next_report_date, symbol=symbol,
                      decision_at=decision_at, receipt_sha256=receipt_sha256)
    return {'venue': venue, 'symbol': symbol, 'report_date': report_date,
            'next_report_date': next_report_date, 'decision_at': decision_at.isoformat(),
            'values': _compare_rows(first, second), 'source_sha256': [row['source_sha256'] if row else None for row in (first, second)],
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '未核單位與證券身分；比較結果僅能從兩份原件均取得後使用，非歷史首版證明'}


if __name__ == "__main__":
    import sys
    result = read_row(OUT, venue=sys.argv[1], report_date=sys.argv[2], symbol=sys.argv[3],
                      decision_at=datetime.fromisoformat(sys.argv[4]))
    print(json.dumps(result, ensure_ascii=False))
