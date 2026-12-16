"""產生 2022 事後探索規則預測；不讀外折結果、不擬合或授權上傳。"""
from datetime import date
import gzip
import hashlib
import json

from ml_module.research_exploratory_cv import FEATURES, prepare_fold
from ml_module.research_frozen_evaluation import freeze_predictions
from ml_module.research_trial_registry import canonical_hash
from scripts.research.audit_sleeve_replay_inputs import read_pinned
from scripts.research.build_h20_exploratory_fold_input import DESTINATION as INPUT
from scripts.research.build_universe_top300_diff import process_io

INPUT_SHA = 'ba1e897ba0084324b3885412c54e402d5127e8c320e5e576247f58c5da2bd2f9'
OUTPUT = INPUT.with_name('h20_rule_low_range_predictions_2022_v1.json.gz')
SPEC = {'rule': 'negative_mean_intraday_range_20', 'input_sha256': INPUT_SHA,
        'features': list(FEATURES), 'test_start': '2022-01-03', 'test_end': '2022-12-30',
        'tie_break': 'ascending_symbol', 'asof': 'T-1', 'research_only': True}


def score_rows(rows):
    """固定以較低的過去日內振幅為較高分；不讀取或使用結果。"""
    return {(row['decision_at'], row['symbol']): -row['features'][1] for row in rows}


def main():
    before = process_io()
    doc = read_pinned(INPUT, INPUT_SHA)
    fold = prepare_fold(doc, start=date(2022, 1, 3), end=date(2022, 12, 30))
    predictions = fold['predict']
    spec_sha = canonical_hash(SPEC)
    raw, raw_sha = freeze_predictions(predictions, score_rows(predictions),
                                      model_spec_sha256=spec_sha, feature_names=FEATURES)
    with OUTPUT.open('xb') as destination, gzip.GzipFile(fileobj=destination, mode='wb', mtime=0) as zipped:
        zipped.write(raw)
    compressed = hashlib.sha256()
    with OUTPUT.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            compressed.update(chunk)
    after = process_io()
    print(json.dumps({'rows': len(predictions), 'universe': fold['counts']['prediction_universe'],
        'missing_features': fold['counts']['prediction_missing_features'], 'spec': SPEC,
        'spec_sha256': spec_sha, 'predictions_sha256': raw_sha, 'gzip_sha256': compressed.hexdigest(),
        'bytes': OUTPUT.stat().st_size, 'process_logical_read_bytes': after[0]-before[0],
        'process_logical_write_bytes': after[1]-before[1], 'candidate_only': True,
        'formal_pit': False, 'cloud_upload_authorized': False, 'promotion_eligible': False,
        'limitations': ['retrospective generated prediction, not a historical frozen forecast',
                        'input source rights, universe, issuer identity and PIT unresolved',
                        'not legacy V27 rule; no fit, outcomes, returns, costs or performance']}, sort_keys=True))


if __name__ == '__main__':
    main()
