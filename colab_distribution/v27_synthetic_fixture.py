"""供 V27 雲端登錄測試使用的純合成資料，沒有市場資料。"""
import numpy as np

PRICE_NAMES = tuple(f'p{i}' for i in range(10))
CHIP_NAMES = tuple(f'c{i}' for i in range(8))
FUNDAMENTAL_NAMES = tuple(f'f{i}' for i in range(4))
MARKET_NAMES = tuple(f'm{i}' for i in range(4))
FEATURE_NAMES = PRICE_NAMES + CHIP_NAMES + FUNDAMENTAL_NAMES + MARKET_NAMES


def build_dataset(data_path, manifest_path):
    rng = np.random.default_rng(20261216)
    train, test = 80, 20
    days = np.array(['2021-12-01'] * train + ['2022-01-03'] * test)
    exits = np.array(['2021-12-20'] * train + ['2022-01-10'] * test)
    symbols = np.array([f'{i:04d}' for i in range(train)] + [f'{i:04d}' for i in range(test)])
    matrix = rng.normal(size=(train + test, len(FEATURE_NAMES)))
    target = matrix[:, 0] * 10 + matrix[:, 1] * 2
    return {'days': days, 'exits': exits, 'symbols': symbols, 'X': matrix, 'y': target,
            'hashes': {}, 'feature_names': FEATURE_NAMES}
