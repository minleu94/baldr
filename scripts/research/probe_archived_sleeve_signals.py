"""唯讀核對暖機報告的固定名單轉換，不執行績效回測。"""
import csv
from datetime import date, datetime, time, timedelta, timezone
import gzip
import hashlib
import io
import json

from ml_module.research_archived_sleeve_bridge import archived_top10_signals
from scripts.research.audit_v27_warmup_result import REGISTRY, SESSION, WARM, ROOT

CALENDAR_SHA = 'fd074c20dcd252b0be263b6156011227142ab12f0b37b65870715669a7542cef'
CALENDAR = ROOT / 'output/tasks/ml-arena-routing-100-20261118/data/taiex_daily_2017_202611.csv.gz'


def main():
    raw = (WARM / 'report.json.gz').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    pins = json.loads((WARM / 'hashes.json').read_text(encoding='utf-8'))
    if pins['outputs']['report.json.gz'] != digest:
        raise ValueError('report hash mismatch')
    registered = [json.loads(line) for line in REGISTRY.read_text(encoding='utf-8').splitlines()]
    completed = [r for r in registered if r['run_id'] == SESSION and r['fit_key'].startswith('completed:')]
    if len(completed) != 40 or any(r['evidence']['report_sha256'] != digest for r in completed):
        raise ValueError('registry report mismatch')
    calendar_raw = CALENDAR.read_bytes()
    if hashlib.sha256(calendar_raw).hexdigest() != CALENDAR_SHA:
        raise ValueError('calendar hash mismatch')
    records = list(csv.DictReader(io.StringIO(gzip.decompress(calendar_raw).decode('utf8'))))
    sessions = sorted({date.fromisoformat(row['date']) for row in records})
    report = json.loads(gzip.decompress(raw))
    counts = {}
    for fold in ('2022', '2023', '2024', '2025'):
        for model in ('hgb_combined', 'lgbm_combined'):
            daily = report['folds'][fold]['fits'][model]['daily']
            days = [date.fromisoformat(item) for item in daily]
            stamps = {day: datetime.combine(day, time(21, 20), timezone(timedelta(hours=8))) for day in days}
            result = archived_top10_signals(raw, digest, fold=fold, model=model,
                                            sessions=sessions, decision_stamps=stamps)
            counts[fold + ':' + model] = len(result['signals'])
    print(json.dumps({'report_sha256': digest, 'calendar_sha256': CALENDAR_SHA, 'counts': counts,
                      'assumed_clock': '21:20 Asia/Taipei; not observed', 'candidate_only': True,
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['報告不含完整分數或事前預測時間', '日曆來源完整性未證明',
                                      '未讀行情或計算績效']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
