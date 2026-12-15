"""本機只做分片選擇及必要的最小欄位投影，不在本機擬合。"""
import argparse
from datetime import date
import json
import secrets
import time

from scripts.research.colab_io import Meter
from scripts.research.colab_shards import inventory, project


def benchmark(start, end, disks):
    secret = secrets.token_bytes(32)
    meter = Meter(disks)
    try:
        before = meter.sample()
        time.sleep(1)
        result = {"idle": meter.delta(before)}
        for name in ("full", "cold_one_day", "one_day", "unchanged"):
            before = meter.sample()
            plan, catalog = inventory(start, end, secret, 10)
            ids = list(catalog)
            missing = {"full": ids, "cold_one_day": ids[-2:], "one_day": ids[-1:], "unchanged": []}[name]
            read = projected = rows = 0
            for key in missing:
                blob, n, size = project(*catalog[key], secret)
                read += size
                projected += len(blob)
                rows += n
            result[name] = dict(meter.delta(before), days=len(ids), projected_days=len(missing),
                                input_bytes=read, projected_bytes=projected, rows=rows)
        return result
    finally:
        meter.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", type=date.fromisoformat, required=True)
    parser.add_argument("--end", type=date.fromisoformat, required=True)
    parser.add_argument("--disk", action="append", required=True)
    args = parser.parse_args()
    print(json.dumps(benchmark(args.start, args.end, args.disk), indent=2))
