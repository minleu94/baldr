"""整合固定九日 TPEx 補抓與較早封存，不生成可成交報價。"""
from datetime import datetime

from ml_module.research_price_versions import reconcile_versions
from scripts.research.probe_tpex_recovered_prices_asof import DAYS, PINS
from scripts.research.read_archived_tpex_20240124_asof import ARCHIVE, ARCHIVE_SHA, read_archived
from scripts.research.read_tpex_price_capture_asof import read_prices


def read_recovered(*, day: str, symbols: list[str], known_at: datetime) -> dict:
    """僅查已固定來源；同時點版本衝突時保留 pending。"""
    if day not in DAYS:
        raise ValueError('date is outside recovered catalog')
    folder = DAYS[day]
    sources = {'recapture': read_prices(folder, receipt_sha256=PINS[folder], day=day,
                                        symbols=symbols, known_at=known_at)}
    if day == '2024-01-24':
        sources['archive'] = read_archived(ARCHIVE, archive_sha256=ARCHIVE_SHA, symbols=symbols, known_at=known_at)
    return reconcile_versions(sources, day=day, symbols=symbols, known_at=known_at)
