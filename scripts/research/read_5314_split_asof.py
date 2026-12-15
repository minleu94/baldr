"""以封存完成時鐘讀取 TPEx 5314 面額變更原件。"""
from datetime import datetime, timedelta
import hashlib
import json
from pathlib import Path

from scripts.research.audit_official_split_references import TPEX_DIR, TPEX_SHA, archive, tpex_details


def read_terms(folder: Path, *, archive_sha256: str, asof: datetime) -> dict | None:
    if asof.utcoffset() is None:
        raise ValueError('timezone required')
    with archive(folder / 'tpex_action_reference_candidates_v1.zip', archive_sha256) as source:
        manifest = json.loads(source.read('manifest.json'))
        completed = datetime.fromisoformat(manifest['captured_at_utc'])
        if (completed.utcoffset() is None or manifest['qualification']['raw_source_candidates_only'] is not True
                or manifest['qualification']['historical_source_completeness_proven'] is not False):
            raise ValueError('invalid archive clock or scope')
        # 秒精度完成時間向後推一秒，避免截斷誤作較早取得。
        known_from = completed + timedelta(seconds=1)
        if asof < known_from:
            return None
        item = next(row for row in manifest['annual_response_receipts']
                    if row['response_path'] == 'raw/par_value_resume_reference_2025_attempt1.bin')
        raw = source.read(item['response_path'])
    if item['status'] != 'success' or hashlib.sha256(raw).hexdigest() != item['response_sha256']:
        raise ValueError('source receipt mismatch')
    table = json.loads(raw)['tables'][0]
    rows = [dict(zip(table['fields'], row, strict=True)) for row in table['data']
            if row[table['fields'].index('證券代號')].strip() == '5314'
            and row[table['fields'].index('恢復買賣日期')] == '1140331']
    if len(rows) != 1:
        raise ValueError('missing official row')
    terms = tpex_details(rows[0]['詳細資料'])
    if (terms.get('變更股票面額換股率') != '20.00000000'
            or terms.get('停止買賣日期') != '114/03/20'
            or terms.get('恢復買賣日期') != '114/03/31'):
        raise ValueError('unexpected official terms')
    return {'symbol': '5314', 'pause_start': '2025-03-20', 'resume_date': '2025-03-31',
            'new_shares_numerator': 20, 'old_shares_denominator': 1,
            'archive_known_from': known_from.isoformat(), 'source_sha256': item['response_sha256'],
            'cash_terms': None, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitations': '事後官方原件；未證明歷史發布時間、零股、現金條件或帳戶交易'}


def main():
    historical = datetime.fromisoformat('2025-03-31T09:00:00+08:00')
    after = datetime.fromisoformat('2026-12-16T09:00:00+08:00')
    print(json.dumps({'historical': read_terms(TPEX_DIR, archive_sha256=TPEX_SHA, asof=historical),
                      'after': read_terms(TPEX_DIR, archive_sha256=TPEX_SHA, asof=after)}, ensure_ascii=False))


if __name__ == '__main__':
    main()
