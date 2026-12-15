"""建立獨立 V27 暖機研究來源；不覆寫封存程式或既有實驗。"""
from scripts.research.v27_adjusted_source import transform as adjusted_transform


def transform(source: bytes, *, legacy_volume: bool = False) -> bytes:
    text = adjusted_transform(source).decode('utf-8')
    old = '    calendar_set = set(taiex) | set(tri_close) | set(top_by_day)\n'
    new = (old + '    for day_map in top["prices"].values():\n'
           '        calendar_set.update(day for day, row in day_map.items() if len(row) >= 6)\n')
    if text.count(old) != 1:
        raise ValueError('unexpected calendar location')
    text = text.replace(old, new)
    old_amount = '            amounts.append(max(1.0, float(amount)))'
    if text.count(old_amount) != 1:
        raise ValueError('unexpected amount location')
    text = text.replace(old_amount, '            amounts.append(float(amount))')
    start_marker = '        adj = adjusted_closes(dates, closes, factors_by_symbol.get(str(symbol), {}))\n'
    end_marker = '        tech[str(symbol)] = fmap\n'
    if text.count(start_marker) != 1 or text.count(end_marker) != 1:
        raise ValueError('unexpected feature location')
    start, end = text.index(start_marker), text.index(end_marker)
    replacement = '''        from research_causal_price_features import PriceBar, build_price_features
        feature_bars = {}
        for day, high, low, close, volume, amount in zip(dates, highs, lows, closes, volumes, amounts):
            values = tuple(Decimal(str(x).replace(",", "")) for x in (high, low, close, volume, amount))
            if all(v.is_finite() and v > 0 for v in values) and values[1] <= values[2] <= values[0]:
                feature_bars[day] = PriceBar(*values)
        factors = {day: Decimal(str(value)) for day, value in factors_by_symbol.get(str(symbol), {}).items()}
        warm = build_price_features(sorted(calendar_set), feature_bars, factors)
        fmap, vmap = {}, {}
        names = ("return_5", "return_20", "return_60", "return_120", "vol_20", "vol_60", "range_20", "amihud_20", "distance_high_240", "dollar_volume_ratio_5_20")
        for day, item in warm.items():
            features = item["features"]
            if day < "2018-01-01" or "return_20" not in features:
                continue
            fmap[day] = tuple(float(features[k]) if k in features else np.nan for k in names)
            vmap[day] = float(features["average_volume_20"])
'''
    if not legacy_volume:
        replacement = replacement.replace('float(features["average_volume_20"])',
                                          'float(features["average_volume_20"]) if "average_volume_20" in features else np.nan')
    return (text[:start] + replacement + text[end:]).encode('utf-8')
