"""Add stock/day pending-outcome evidence to a pinned legacy sensitivity worker."""
import hashlib

PIN = 'd891072667194f12be11851f95c3d6b93bfbe3349d60a9bc42f393e8f32ddefa'


def transform(raw: bytes) -> bytes:
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError('unexpected horizon worker')
    old = b'                  features=old.ALL_FEATURES, shape=x.shape)'
    new = b'                  features=old.ALL_FEATURES, shape=x.shape, pending=[])'
    marker = b'                    values[k] = evaluate(y[sl][p], raw[sl][p])'
    replacement = marker + b'''
                    for rank, pos in enumerate(p, 1):
                        yy, rr = y[sl][pos], raw[sl][pos]
                        if not (np.isfinite(yy) and np.isfinite(rr)):
                            report["pending"].append(dict(fold=year, horizon=h, model=k,
                                decision=cal[i], entry=cal[i+1], scheduled_exit=cal[i+h+1],
                                symbol=str(symbols[pos]), rank=rank,
                                missing_target=not bool(np.isfinite(yy)), missing_raw=not bool(np.isfinite(rr))))'''
    if raw.count(old) != 1 or raw.count(marker) != 1:
        raise ValueError('unexpected horizon worker structure')
    return raw.replace(old, new, 1).replace(marker, replacement, 1)
