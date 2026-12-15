"""從固定歷史來源產生隔離版本，保留極端虧損且不改寫原件。"""
import hashlib

PIN = 'e711e5716b0cb0dc261c6a5d3d8769c4e26def43ebc38d79429bb467088eec72'
OLD = b'if -0.99 < sr < 10.0:'
NEW = b'if -1.0 <= sr < 10.0:'
OLD_COMMENT = '# 過濾極端資料異常 (> 1000% 或 <= -99%)'.encode('utf8')
NEW_COMMENT = '# 保留接近全損的有效價格；超過 1000% 仍列待查'.encode('utf8')


def transform(raw: bytes, *, warmup: bool = False) -> bytes:
    if hashlib.sha256(raw).hexdigest() != PIN or raw.count(OLD) != 1 or raw.count(OLD_COMMENT) != 1:
        raise ValueError('unexpected historical horizon source')
    result = raw.replace(OLD, NEW, 1).replace(OLD_COMMENT, NEW_COMMENT, 1)
    if not warmup:
        return result

    # The historical worker constructs these features itself; the Stage-2
    # warmup transform does not apply to it. Keep the original file immutable.
    text = result.decode('utf-8')
    def replace_once(old: str, new: str) -> None:
        nonlocal text
        if text.count(old) != 1:
            raise ValueError('unexpected historical horizon warmup structure')
        text = text.replace(old, new, 1)

    replace_once('        rets1 = np.zeros(k, dtype=np.float64)',
                 '        segment_start = np.zeros(k, dtype=np.int64)\n'
                 '        for j in range(1, k):\n'
                 '            segment_start[j] = j if valid_cal_idx[j] - valid_cal_idx[j - 1] - 1 >= 7 else segment_start[j - 1]\n'
                 '        rets1 = np.zeros(k, dtype=np.float64)')
    replace_once('        for i in range(1, k):\n            c_prev =',
                 '        for i in range(1, k):\n            if segment_start[i] == i:\n                continue\n            c_prev =')
    replace_once('            adj_close[i] = adj_close[i - 1] * (1.0 + rets1[i])',
                 '            adj_close[i] = closes[i] if segment_start[i] == i else adj_close[i - 1] * (1.0 + rets1[i])')
    replace_once('            if i < 20 or day not in needed_days:',
                 '            age = i - int(segment_start[i])\n            if age < 20 or day not in needed_days:')
    start = text.index('            # LongTerm_Trend_Mom (8)')
    end = text.index('            # Dividend_Yield_Proxy (2)', start)
    block = text[start:end]
    for n in (60, 120, 240):
        block = block.replace(f'i >= {n}', f'age >= {n}')
    block = block.replace('dist_hi240 = adj_close[i] / float(np.max(win_hi)) - 1.0 if age >= 60',
                          'dist_hi240 = adj_close[i] / float(np.max(win_hi)) - 1.0 if age >= 239')
    text = text[:start] + block + text[end:]
    replace_once('            if cidx >= 240:', '            if cidx >= 240 and age >= 240:')
    replace_once('                amt_f = max(1.0, float(raw[5]))',
                 '                amt_f = float(raw[5])\n                if not math.isfinite(amt_f) or amt_f <= 0:\n                    amt_f = np.nan')
    return text.encode('utf-8')
