"""只計數固定名單缺價窗口的潛在變化，不計績效、不篩掉缺失日。"""
from collections import Counter
from datetime import date, datetime
import csv
import gzip
import hashlib
import io
import json

from scripts.research.audit_warmup_corporate_pause_leads import INPUT, INPUT_SHA256, match
from scripts.research.audit_v27_warmup_result import WARM
from scripts.research.probe_archived_sleeve_signals import CALENDAR, CALENDAR_SHA
from scripts.research.probe_tpex_recovered_prices_asof import DAYS, PINS
from scripts.research.read_tpex_price_capture_asof import read_prices

REPORT_SHA = '1cf1f03d0302f8f9a12372b28a0afa68f4f98cf9a3aa19d7e4f5e41da97a3960'
BASELINE = {'2022:hgb_combined': 49, '2023:hgb_combined': 15, '2024:hgb_combined': 70,
            '2025:hgb_combined': 69, '2022:lgbm_combined': 44, '2023:lgbm_combined': 21,
            '2024:lgbm_combined': 67, '2025:lgbm_combined': 71}


def compare(report, calendar, missing, recovered):
    index = {day: i for i, day in enumerate(calendar)}
    out = {}
    for fold in ('2022', '2023', '2024', '2025'):
        for model in ('hgb_combined', 'lgbm_combined'):
            counts = Counter()
            for day, item in report['folds'][fold]['fits'][model]['daily'].items():
                pos = index[day]
                stop = '2024-12-31' if fold != '2025' else '2026-10-05'
                if pos + 21 >= len(calendar) or calendar[pos + 21] > stop:
                    continue
                if len(item['top']) != 10 or len(set(item['top'])) != 10:
                    raise ValueError('invalid fixed ranking')
                affected = {(d, s) for d in calendar[pos + 1:pos + 22] for s in item['top'] if (d, s) in missing}
                counts['mature_windows'] += 1
                counts['before_missing'] += int(bool(affected))
                counts['after_missing'] += int(bool(affected - recovered))
                counts['only_recovered_missing'] += int(bool(affected) and not (affected - recovered))
            out[fold + ':' + model] = dict(counts)
    return out


def main():
    audit_raw, report_raw, calendar_raw = INPUT.read_bytes(), (WARM / 'report.json.gz').read_bytes(), CALENDAR.read_bytes()
    if any(hashlib.sha256(data).hexdigest() != digest for data, digest in
           ((audit_raw, INPUT_SHA256), (report_raw, REPORT_SHA), (calendar_raw, CALENDAR_SHA))):
        raise ValueError('source digest mismatch')
    audit = json.loads(audit_raw)
    missing = {(row['day'], row['symbol']) for row in audit['keys']}
    if len(missing) != audit['unique_keys']:
        raise ValueError('missing-key coverage mismatch')
    cutoff = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    recovered = set()
    for day, folder in DAYS.items():
        symbols = sorted(symbol for d, symbol in missing if d == day)
        found = read_prices(folder, receipt_sha256=PINS[folder], day=day, symbols=symbols, known_at=cutoff)
        recovered.update((day, symbol) for symbol in found['rows'])
    lead_keys = {(row['day'], row['symbol']) for row in match(audit['keys'])}
    calendar = sorted({row['date'] for row in csv.DictReader(io.StringIO(gzip.decompress(calendar_raw).decode('utf8')))})
    result = compare(json.loads(gzip.decompress(report_raw)), calendar, missing, recovered)
    if any(result[key]['before_missing'] != expected for key, expected in BASELINE.items()):
        raise ValueError('baseline window counts do not match original price audit')
    print(json.dumps({'recovered_keys': len(recovered), 'unknown_keys': len(missing - recovered),
                      'event_lead_keys': len(lead_keys), 'price_and_lead_overlap': len(recovered & lead_keys),
                      'unexplained_by_either': len(missing - recovered - lead_keys), 'counts': result,
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後價格僅為存在性，不證明歷史版本或可成交', '窗口重疊且不得依事後缺失挑日期',
                                      '停牌及換股為事後線索，非完整官方證據；公司行動及其他來源仍未驗，沒有計算績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
