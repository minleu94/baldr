"""依截止時點整合多份來源版本，差異不以較新值覆寫。"""
from datetime import datetime
import re
from typing import Mapping, Sequence

from ml_module.research_price_overlay import _price_pair


def reconcile_versions(sources: Mapping[str, Mapping], *, day: str, symbols: Sequence[str],
                       known_at: datetime) -> dict:
    if (known_at.utcoffset() is None or not sources or not symbols or len(set(symbols)) != len(symbols)
            or any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols)):
        raise ValueError('invalid version scope')
    for name, source in sources.items():
        if (not isinstance(name, str) or not name.strip() or source.get('day') != day
                or datetime.fromisoformat(source['known_at']) != known_at
                or source.get('candidate_only') is not True or source.get('formal_pit') is not False
                or source.get('promotion_eligible') is not False or not isinstance(source.get('rows'), Mapping)
                or not isinstance(source.get('pending'), list)
                or set(source['rows']) & set(source['pending'])
                or set(source['rows']) | set(source['pending']) != set(symbols)
                or len(source['pending']) != len(set(source['pending']))):
            raise ValueError('version candidate coverage mismatch')
    rows, pending, conflicts = {}, [], {}
    for symbol in symbols:
        versions = []
        for name, source in sources.items():
            row = source['rows'].get(symbol)
            if row is None:
                continue
            observed = datetime.fromisoformat(row['observed_at'])
            digest = row.get('source_sha256')
            if (observed.utcoffset() is None or observed > known_at or not isinstance(digest, str)
                    or not re.fullmatch('[0-9a-f]{64}', digest)):
                raise ValueError('invalid version evidence')
            versions.append((observed, name, _price_pair(row), digest))
        versions.sort(key=lambda item: (item[0], item[1]))
        if not versions:
            pending.append(symbol)
        elif len({item[2] for item in versions}) != 1:
            pending.append(symbol)
            conflicts[symbol] = [{'source': name, 'observed_at': stamp.isoformat(),
                                  'open_raw': str(prices[0]), 'close_raw': str(prices[1]), 'source_sha256': digest}
                                 for stamp, name, prices, digest in versions]
        else:
            stamp, name, prices, digest = versions[0]
            rows[symbol] = {'open_raw': str(prices[0]), 'close_raw': str(prices[1]),
                            'observed_at': stamp.isoformat(), 'source_sha256': digest,
                            'matching_sources': [item[1] for item in versions]}
    return {'day': day, 'known_at': known_at.isoformat(), 'rows': rows, 'pending': pending,
            'conflicts': conflicts, 'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
            'limitation': '僅合併明示截止前的事後來源；不能證明歷史首版、可成交或單位'}
