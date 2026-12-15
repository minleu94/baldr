"""將事後官方信用比對結果接入隔離 PIT 矩陣；不授主要研究資格。"""
from datetime import datetime, timezone, timedelta
import hashlib
import re

from ml_module.pit_interval_qualification import QualificationInterval
from ml_module.research_feature_matrix_qualification import FeatureRow

TAIPEI = timezone(timedelta(hours=8))
FEATURES = {'margin': 'credit_proxy.margin_balance_raw', 'short': 'credit_proxy.short_balance_raw'}


def credit_proxy_rows(records: dict, *, decision_at: datetime, report_date: str,
                      next_report_date: str) -> tuple[list[FeatureRow], list[QualificationInterval]]:
    """產生兩個原始欄位的日級 C/D 遮罩；同日取得因時間精度不足保守拒絕。"""
    if decision_at.utcoffset() is None or not records:
        raise ValueError('invalid decision or empty candidate set')
    for value in (report_date, next_report_date):
        if not re.fullmatch(r'\d{8}', value):
            raise ValueError('invalid report date')
        datetime.strptime(value, '%Y%m%d')
    if report_date >= next_report_date:
        raise ValueError('invalid report order')
    decision_day = decision_at.astimezone(TAIPEI).date()
    venues = {record.get('venue') for record in records.values()}
    if len(venues) != 1 or not venues <= {'twse', 'tpex'}:
        raise ValueError('invalid or mixed venue')
    rows, intervals = [], []
    for symbol, record in records.items():
        if (not isinstance(symbol, str) or not symbol.strip() or record.get('symbol') != symbol
                or record.get('candidate_only') is not True or record.get('formal_pit') is not False
                or record.get('promotion_eligible') is not False or record.get('tier') != 'C_proxy'
                or record.get('unit_status') != 'not_fully_proven_do_not_convert'):
            raise ValueError('invalid proxy scope')
        sources = record.get('sources')
        if not isinstance(sources, list) or len(sources) != 2:
            raise ValueError('missing pair provenance')
        stamps, hashes = [], []
        for source, expected in zip(sources, (report_date, next_report_date), strict=True):
            if source is None:
                continue
            digest = source.get('source_sha256')
            stamp = datetime.fromisoformat(source['observed_at'])
            if (source.get('report_date') != expected or not isinstance(digest, str)
                    or not re.fullmatch(r'[0-9a-f]{64}', digest) or stamp.utcoffset() is None
                    or stamp > decision_at or stamp.astimezone(TAIPEI).date() < datetime.strptime(expected, '%Y%m%d').date()):
                raise ValueError('invalid source evidence')
            stamps.append(stamp)
            hashes.append(digest)
        ready = len(stamps) == 2
        day_safe = ready and max(stamps).astimezone(TAIPEI).date() < decision_day
        available = record.get('available_at')
        if (ready and (not isinstance(available, str) or datetime.fromisoformat(available) != max(stamps))
                or not ready and available is not None):
            raise ValueError('invalid available clock')
        values = {}
        for key, feature in FEATURES.items():
            item = record['values'][key]
            status, raw = item['status'], item['raw_value']
            if status not in ('equal_raw_proxy', 'source_conflict', 'missing_or_not_yet_observed'):
                raise ValueError('invalid comparison status')
            if status == 'equal_raw_proxy':
                if not ready or type(raw) is not int:
                    raise ValueError('value lacks observed provenance')
                values[feature] = raw
            else:
                if raw is not None:
                    raise ValueError('unusable value must be absent')
                values[feature] = None
            evidence = hashlib.sha256(('|'.join([symbol, report_date, next_report_date, key, *hashes])).encode()).hexdigest()
            qualified = status == 'equal_raw_proxy' and day_safe
            reason = 'same_day_evidence_not_day_safe' if status == 'equal_raw_proxy' and not day_safe else status
            intervals.append(QualificationInterval(symbol, feature, decision_day, decision_day,
                             'C' if qualified else 'D', evidence, reason))
        rows.append(FeatureRow(decision_day, symbol, values))
    return rows, intervals
