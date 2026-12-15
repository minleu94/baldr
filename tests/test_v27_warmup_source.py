import hashlib
import gzip
import json
import sys
import types
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from scripts.research.v27_adjusted_source import EXPECTED
from scripts.research.v27_warmup_source import transform


def test_pinned_source_builds_separate_warmup_variant():
    path = Path('output/tasks/ml-arena-stage2-20261123/src/stage2_features.py')
    if not path.exists():
        pytest.skip('固定研究來源不在此工作區')
    source = path.read_bytes()
    assert hashlib.sha256(source).hexdigest() == EXPECTED
    revised = transform(source)
    assert b'from research_causal_price_features import PriceBar, build_price_features' in revised
    assert b'calendar_set.update(day for day, row in day_map.items() if len(row) >= 6)' in revised
    assert b'"return_20" not in features' in revised
    assert b'rets1 = [0.0]' not in revised
    compile(revised, 'stage2_warmup.py', 'exec')
    assert path.read_bytes() == source


def test_rejects_unpinned_source():
    with pytest.raises(ValueError):
        transform(b'unknown')


def test_warmup_variant_builds_dataset_and_drops_only_immature_symbol_days(tmp_path, monkeypatch):
    import colab_distribution.causal_adjusted_prices as adjustment
    import ml_module.research_causal_price_features as features

    source = Path('output/tasks/ml-arena-stage2-20261123/src/stage2_features.py').read_bytes()
    days = [(date(2024, 1, 1) + timedelta(days=i)).isoformat() for i in range(130)]
    bars = {day: ['100', '100', '100', '100', '1000', '100000'] for day in days}
    prices = {'a': {day: row for i, (day, row) in enumerate(bars.items()) if not 30 <= i < 37},
              'b': bars}
    top = {'schema': 'baldr.top300_rich_ohlcv.v1', 'prices': prices,
           'top300_by_day': {day: ['a', 'b'] for day in days}}
    with gzip.open(tmp_path / 'top300_rich_ohlcv_2017_202611.json.gz', 'wt', encoding='utf-8') as file:
        json.dump(top, file)
    base = types.ModuleType('arena_v16_v20_engine_v2')
    base._load_taiex = lambda path: {day: (Decimal(100), Decimal(100)) for day in days}
    base._load_tri = lambda path: {day: Decimal(100) for day in days}
    base._load_corporate_actions = lambda path, calendar: {}
    base._decimal = lambda value, allow_none: Decimal(value)
    base.build_market_features = lambda prices: {}
    monkeypatch.setitem(sys.modules, 'arena_v16_v20_engine_v2', base)
    monkeypatch.setitem(sys.modules, 'causal_adjusted_prices', adjustment)
    monkeypatch.setitem(sys.modules, 'research_causal_price_features', features)
    module = types.ModuleType('test_stage2_warm')
    exec(compile(transform(source), 'stage2_warm.py', 'exec'), module.__dict__)
    module.verify_manifest = lambda data_dir, manifest: {}
    module._read_feature_bundle = lambda path: {'by_day': {}}
    result = module.build_dataset(tmp_path, tmp_path / 'manifest.json')
    actual = set(zip(result['days'].tolist(), result['symbols'].tolist()))
    assert (days[20], 'a') in actual
    assert (days[37], 'a') not in actual
    assert (days[56], 'a') not in actual
    assert (days[57], 'a') in actual
    assert (days[37], 'b') in actual
    assert result['X'].shape[1] == 26
    assert all(end > start for start, end in zip(result['days'], result['exits']))
    base._load_corporate_actions = lambda path, calendar: {('b', days[50]): Decimal('0.5')}
    adjusted = module.build_dataset(tmp_path, tmp_path / 'manifest.json')
    rows = {(day, sym): value for day, sym, value in zip(adjusted['days'], adjusted['symbols'], adjusted['avgvol20'])}
    assert rows[(days[49], 'b')] == 1000
    assert rows[(days[50], 'b')] != rows[(days[50], 'b')]
    assert rows[(days[68], 'b')] != rows[(days[68], 'b')]
    assert rows[(days[69], 'b')] == 1000
    assert rows[(days[69], 'a')] == 1000
