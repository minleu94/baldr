"""Read one retrospective TPEx stop-trading notice without backdating knowledge."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re

from ml_module.research_tradability_events import TradingEvent
from scripts.research.read_5371_exchange_notice import Text

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/tpex-5371-stop-notice-v1'
RECEIPT_SHA = '9246e0fb562d60c731067b4db8dc9d83ce92421592647a776fe5333901cff175'


def read_stop_notice(folder: Path, *, known_at: datetime) -> TradingEvent | None:
    if known_at.utcoffset() is None:
        raise ValueError('known_at must be timezone aware')
    raw_receipt = (folder / 'receipt.json').read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError('receipt hash mismatch')
    receipt = json.loads(raw_receipt)
    observed = datetime.fromisoformat(receipt['observed_at_utc'])
    if observed.utcoffset() is None or receipt['formal_database_written'] is not False or receipt['model_trained'] is not False:
        raise ValueError('invalid capture')
    if known_at < observed:
        return None
    raw = (folder / 'source.html').read_bytes()
    if len(raw) != receipt['bytes'] or hashlib.sha256(raw).hexdigest() != receipt['sha256']:
        raise ValueError('source hash mismatch')
    parser = Text()
    parser.feed(raw.decode('utf8'))
    content = re.sub(r'\s+', '', ''.join(parser.parts))
    required = ('發文日期：中華民國115年08月04日', '停止股票櫃檯買賣日期：自115年8月24日起',
                '股份轉換基準日：115年9月3日', '有價證券種類：普通股股票', '中光電(5371)')
    if any(token not in content for token in required):
        raise ValueError('notice terms mismatch')
    # The notice supplies a date, not an intraday time. Midnight Taipei conservatively
    # covers the full calendar date; it does not claim an official timestamp.
    start = datetime(2026, 8, 24, tzinfo=timezone(timedelta(hours=8)))
    return TradingEvent('5371', 'TPEx', 'halt', start, observed, receipt['sha256'])
