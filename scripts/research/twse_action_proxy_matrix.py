"""將官方快照的報表標籤接上隔離 C/D 逐格資格，不推斷股數變動。"""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from ml_module.pit_interval_qualification import QualificationInterval
from ml_module.research_feature_matrix_qualification import FeatureRow
from scripts.research.read_twse_action_vintage import read_actions

TAIPEI = timezone(timedelta(hours=8))
FEATURE = 'twse_action.report_label_is_dividend'


def proxy_rows(root: Path, *, event_day: date, symbols: list[str], decision_at: datetime,
               max_age: timedelta) -> tuple[list[FeatureRow], list[QualificationInterval]]:
    """日期級遮罩至少延至來源擷取台北日的次日，不推斷同日較早時刻可用。"""
    result = read_actions(root, day=event_day, symbols=symbols, known_at=decision_at, max_age=max_age)
    day = decision_at.astimezone(TAIPEI).date()
    snapshot = result.get('snapshot')
    stamp = datetime.fromisoformat(snapshot['observed_at']) if snapshot else None
    if stamp is not None and (stamp.utcoffset() is None or stamp > decision_at):
        raise ValueError('invalid snapshot clock')
    evidence = 'sha256:' + snapshot['source_sha256'] if snapshot else 'no-eligible-snapshot'
    rows, intervals = [], []
    for symbol in symbols:
        observed = result['rows'].get(symbol)
        reason = result['pending'].get(symbol)
        if observed is not None:
            if stamp is None:
                raise ValueError('observed row without snapshot')
            if observed['label'] not in ('息', '權', '權息'):
                raise ValueError('unexpected source label')
            reason = 'reported_label_proxy' if stamp.astimezone(TAIPEI).date() < day else 'same_day_evidence_not_day_safe'
        if reason is None:
            raise ValueError('missing row and exclusion reason')
        qualified = reason == 'reported_label_proxy'
        value = int(observed['label'] == '息') if qualified else None
        rows.append(FeatureRow(day, symbol, {FEATURE: value}))
        intervals.append(QualificationInterval(symbol, FEATURE, day, day, 'C' if qualified else 'D', evidence, reason))
    return rows, intervals
