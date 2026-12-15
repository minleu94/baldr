"""讀取事後擷取的 3037 官方日期公告；不倒填原始取得時間。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from pathlib import Path

from ml_module.research_tradability_events import TradingEvent, observed_status
from scripts.research.capture_3037_halt_notices import OUT, SOURCES

RECEIPT_SHA256 = 'e88ed356e2c794153cbc561afada5f1f3d7d472272896b8675e598d786f00103'
TAIPEI = timezone(timedelta(hours=8))


def read_notices(folder: Path, expected_sha256: str, asof: datetime) -> list[TradingEvent]:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    raw = (folder / 'capture_receipt.json').read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(raw)
    if (receipt.get('schema') != 'baldr.official-dated-halt-notices.v1'
            or receipt.get('candidate_only') is not True or receipt.get('formal_pit') is not False
            or receipt.get('promotion_eligible') is not False or len(receipt['entries']) != len(SOURCES)):
        raise ValueError('invalid receipt scope')
    result = []
    for entry, (kind, publication, effective, url) in zip(receipt['entries'], SOURCES, strict=True):
        if (entry['kind'] != kind or entry['symbol'] != '3037' or entry['market'] != 'TWSE'
                or entry['publication_date_only'] != publication or entry['effective_date'] != effective
                or entry['url'] != url or entry['file'] != kind + '.pdf'):
            raise ValueError('unexpected notice identity')
        observed = datetime.fromisoformat(entry['observed_at_utc'])
        if observed.utcoffset() is None or observed.astimezone(TAIPEI).date() < date.fromisoformat(publication):
            raise ValueError('invalid capture clock')
        payload = (folder / entry['file']).read_bytes()
        if not payload.startswith(b'%PDF-') or len(payload) != entry['bytes'] or hashlib.sha256(payload).hexdigest() != entry['sha256']:
            raise ValueError('notice hash mismatch')
        if observed <= asof:
            # 09:00 是交易時段界線，不是公告發布時刻；取得時間仍用實際擷取時間。
            effective_at = datetime.combine(date.fromisoformat(effective), time(9), TAIPEI)
            result.append(TradingEvent('3037', 'TWSE', kind, effective_at, observed, entry['sha256']))
    return result


def main():
    historic = datetime.fromisoformat('2022-02-22T09:00:00+08:00')
    now = datetime.now(timezone.utc)
    past_events = read_notices(OUT, RECEIPT_SHA256, historic)
    current_events = read_notices(OUT, RECEIPT_SHA256, now)
    print(json.dumps({'historic_asof': historic.isoformat(), 'historic_events': len(past_events),
                      'historic_status': observed_status('3037', 'TWSE', historic, past_events),
                      'read_at': now.isoformat(), 'current_events': len(current_events),
                      'current_status': observed_status('3037', 'TWSE', now, current_events),
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitation': '日期公告無歷史發布時刻；取得時間為 2026 年，復牌不證明現在可交易'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
