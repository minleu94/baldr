"""比較兩種籌碼來源讀取順序的程序 I/O，結果不含股價或代碼。"""
from collections import Counter
import ctypes
import hashlib
import json
import sqlite3
import time
from ctypes import wintypes

from scripts.research.chip_join_view import joined_rows
from scripts.research.probe_join_v27_coverage import OLD, NEW


def io_counts():
    counters = (ctypes.c_uint64 * 6)()
    if not ctypes.windll.kernel32.GetProcessIoCounters(wintypes.HANDLE(-1), ctypes.byref(counters)):
        raise ctypes.WinError()
    return counters[3], counters[4]


def main():
    results = {}
    for order in ('date', 'symbol'):
        with sqlite3.connect(OLD.as_uri() + '?mode=ro', uri=True) as old, sqlite3.connect(NEW.as_uri() + '?mode=ro', uri=True) as recent:
            for db in (old, recent):
                db.execute('PRAGMA query_only=ON')
                db.execute('PRAGMA temp_store=MEMORY')
            start = time.perf_counter()
            before = io_counts()
            checksum, count, source_counts = 0, 0, Counter()
            for row in joined_rows(old, recent, table='institutional_flows',
                                   first='2026-08-24', last='2026-08-28', order=order):
                canonical = json.dumps(row, sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode()
                checksum = (checksum + int.from_bytes(hashlib.sha256(canonical).digest(), 'big')) % (1 << 256)
                count += 1
                source_counts['+'.join(sorted(row['sources']))] += 1
            after = io_counts()
            results[order] = {'rows': count, 'multiset_sha256_sum': f'{checksum:064x}',
                              'source_counts': dict(source_counts),
                              'read_transfer_bytes': after[0] - before[0],
                              'write_transfer_bytes': after[1] - before[1],
                              'elapsed_seconds': round(time.perf_counter() - start, 3)}
    if (results['date']['rows'] != results['symbol']['rows']
            or results['date']['multiset_sha256_sum'] != results['symbol']['multiset_sha256_sum']
            or results['date']['source_counts'] != results['symbol']['source_counts']):
        raise ValueError('stream output mismatch')
    print(json.dumps({'results': results, 'candidate_only': True, 'formal_pit': False,
                      'promotion_eligible': False,
                      'limitations': ['single five-day window, first order may warm filesystem cache',
                                      'process logical transfer counts are not physical SSD writes',
                                      'full-history performance and source qualification remain unverified']}))


if __name__ == '__main__':
    main()
