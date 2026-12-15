"""將固定版 V27 研究來源轉成還原價實驗版本，不修改原始封存檔。"""
from __future__ import annotations

import hashlib


EXPECTED = "562b441973a729cc927f3fa6b2563884a045d327264fe7e5c69d058425120da0"


def transform(source: bytes) -> bytes:
    if hashlib.sha256(source).hexdigest() != EXPECTED:
        raise ValueError("unexpected stage2 source")
    text = source.decode("utf-8")
    substitutions = {
        '        dates = sorted(date_map)':
        '        dates = sorted(day for day, row in date_map.items() if len(row) >= 6)',
        '    prices: dict[str, dict[str, tuple[Decimal | None, Decimal | None, Decimal | None]]] = {}':
        '    from causal_adjusted_prices import adjusted_closes\n'
        '    early_factors = base._load_corporate_actions(corp_path, sorted(calendar_set))\n'
        '    factors_by_symbol = {}\n'
        '    for (sym, event_day), factor in early_factors.items():\n'
        '        factors_by_symbol.setdefault(sym, {})[event_day] = float(factor)\n'
        '    prices: dict[str, dict[str, tuple[Decimal | None, Decimal | None, Decimal | None]]] = {}',
        '        rets1 = [0.0] + [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]':
        '        adj = adjusted_closes(dates, closes, factors_by_symbol.get(str(symbol), {}))\n'
        '        rets1 = [0.0] + [adj[i] / adj[i - 1] - 1.0 for i in range(1, len(adj))]',
        '            r5 = closes[i] / closes[i - 5] - 1.0': '            r5 = adj[i] / adj[i - 5] - 1.0',
        '            r20 = closes[i] / closes[i - 20] - 1.0': '            r20 = adj[i] / adj[i - 20] - 1.0',
        '            r60 = closes[i] / closes[i - 60] - 1.0 if i >= 60 else np.nan': '            r60 = adj[i] / adj[i - 60] - 1.0 if i >= 60 else np.nan',
        '            r120 = closes[i] / closes[i - 120] - 1.0 if i >= 120 else np.nan': '            r120 = adj[i] / adj[i - 120] - 1.0 if i >= 120 else np.nan',
        '            high240 = closes[i] / max(closes[max(0, i - 239):i + 1]) - 1.0 if i >= 60 else np.nan':
        '            high240 = adj[i] / max(adj[max(0, i - 239):i + 1]) - 1.0 if i >= 60 else np.nan',
    }
    for old, new in substitutions.items():
        if text.count(old) != 1:
            raise ValueError("source transformation mismatch")
        text = text.replace(old, new)
    return text.encode("utf-8")
