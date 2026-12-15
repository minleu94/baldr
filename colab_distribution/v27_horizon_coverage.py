"""Fixed-input horizon coverage diagnostic; no fitting or performance claims."""
import gzip
import json
from pathlib import Path

import numpy as np

HORIZONS = (5, 10, 20, 60, 120, 180, 240, 360)


def build(module):
    module.HORIZONS = HORIZONS
    original = module._observed_factor
    financial = set(module.FAMILY_MAP['Fundamental_Quarterly'])

    def observed(row, name, day):
        if name in financial and row and row.get('available_dates', {}).get(name) == day:
            return np.nan
        return original(row, name, day)

    module._observed_factor = observed
    return module.build_multi_horizon_dataset(Path('data'), Path('input_license_manifest.json'), Path('.'))


def describe(ds, names):
    years = np.char.substr(ds['days'], 0, 4) if hasattr(np.char, 'substr') else np.array([d[:4] for d in ds['days']])
    result = {}
    for year in sorted(set(years)):
        mask = years == year
        result[str(year)] = {
            'rows': int(mask.sum()),
            'days': int(len(set(ds['days'][mask]))),
            'finite_features': dict(zip(names, np.isfinite(ds['X'][mask]).sum(axis=0).astype(int).tolist())),
            'finite_labels': {str(h): int(np.isfinite(ds['Y'][h][mask]).sum()) for h in HORIZONS},
        }
    return result


def compare(before, after, names):
    def keys(ds):
        result = np.char.add(np.char.add(ds['days'], '|'), ds['symbols'])
        if len(np.unique(result)) != len(result):
            raise ValueError('duplicate stock/day')
        return result
    a, b = keys(before), keys(after)
    common, ia, ib = np.intersect1d(a, b, assume_unique=True, return_indices=True)
    x, y = before['X'][ia], after['X'][ib]
    both = np.isfinite(x) & np.isfinite(y)
    different = both & ~np.isclose(x, y, rtol=1e-6, atol=1e-7)
    return {'common_rows': len(common), 'before_only_rows': len(a) - len(common),
            'after_only_rows': len(b) - len(common),
            'changed_finite_ranks': dict(zip(names, different.sum(axis=0).astype(int).tolist())),
            'became_missing': dict(zip(names, (np.isfinite(x) & ~np.isfinite(y)).sum(axis=0).astype(int).tolist())),
            'became_finite': dict(zip(names, (~np.isfinite(x) & np.isfinite(y)).sum(axis=0).astype(int).tolist()))}


def main():
    import legacy_before
    import legacy
    if legacy_before.ALL_FEATURES != legacy.ALL_FEATURES:
        raise ValueError('feature schema differs')
    before = build(legacy_before)
    after = build(legacy)
    result = {'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'fit_count': 0, 'calendar': 'unverified_union_of_source_dates',
              'rank_comparison': 'cross-sectional ranks; population changes can affect all ranks',
              'before': describe(before, legacy.ALL_FEATURES), 'after': describe(after, legacy.ALL_FEATURES),
              'paired': compare(before, after, legacy.ALL_FEATURES),
              'input_hashes_before': before['hashes'], 'input_hashes_after': after['hashes']}
    with gzip.open('report.json.gz', 'wt', encoding='utf-8') as stream:
        json.dump(result, stream, allow_nan=False)


if __name__ == '__main__':
    main()
