"""檢查封存除權息事件能否連到既有競技場保留的原始類別。"""
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from scripts.research.audit_corporate_action_schema import PIN, SOURCE

ARCHIVE = Path('output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip')
MEMBER = 'corporate_action_factors_all_sources.csv.gz'


def compare(events: list[dict], rows: list[dict]) -> dict:
    index = defaultdict(list)
    for row in rows:
        index[(row['symbol'], row['effective_date'])].append(row)
    counts, labels, sources = Counter(), Counter(), Counter()
    for event in events:
        if event['event_type'] != 'ex_right_dividend':
            continue
        matches = index[(event['symbol'], event['event_date'])]
        if not matches:
            counts['no_same_key'] += 1
            continue
        if len(matches) != 1:
            counts['ambiguous_same_key'] += 1
            continue
        row = matches[0]
        if row['event_type'] != 'ex_right_dividend_result':
            counts['different_event_type'] += 1
            continue
        try:
            same = (Decimal(str(event['pre_close'])) == Decimal(row['pre_event_price'])
                    and Decimal(str(event['post_ref'])) == Decimal(row['official_reference_price']))
        except (InvalidOperation, ValueError):
            same = False
        if not same:
            counts['price_mismatch_or_invalid'] += 1
            continue
        counts['matching_key_and_prices'] += 1
        labels[row['action_label'] or 'missing'] += 1
        sources[event['source'] + '|' + row['source_name']] += 1
    return {'counts': dict(counts), 'matched_action_labels': dict(labels), 'matched_source_pairs': dict(sources)}


def main() -> None:
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('corporate action archive hash mismatch')
    with ZipFile(ARCHIVE) as archive:
        member = archive.read(MEMBER)
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(member).decode('utf-8-sig'), newline='')))
    result = compare(json.loads(gzip.decompress(raw))['events'], rows)
    print(json.dumps({'source_sha256': PIN, 'member_sha256': hashlib.sha256(member).hexdigest(),
                      'member_rows': len(rows), **result, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['成員雜湊為此次計算，未逐項核驗官方原始回應',
                                      '鍵與價格相同不證明來源獨立、歷史版本或相同股數條件',
                                      '類別不直接改訓練資料或放寬暖機']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
