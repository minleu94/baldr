"""只讀本機每日行情，按來源雜湊決定需要投影的增量。"""
from __future__ import annotations

import gzip
import io
import hmac
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from colab_distribution.incremental_worker import encode, sha

ROOT = Path(__file__).resolve().parents[2]
CALENDAR = ROOT / "output/tasks/arena-shadow-forward-20261122/evidence/trading_calendar_2026.json"
PIN = "5b9f9c26fac7bdc5eb356236d3cc9c09ee678636ee4dfa33e76f7dc904948927"
TZ = timezone(timedelta(hours=8))
WORKER = ROOT / "colab_distribution/incremental_worker.py"
# 年度預排日曆不含臨時停市；依證券商公會的事後公告補上已確認日期。
# https://www.twsa.org.tw/F01/F011.html （115-07-10、115-10-28 公告）
# 此清單不保證涵蓋其他臨時停市，使用者仍須核驗所需時段。
OBSERVED_EMERGENCY_CLOSURES_2026 = frozenset({"2026-07-10", "2026-10-23"})


def stamp(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("timezone_required")
    return t.astimezone(TZ)


def sessions(start, end):
    raw = CALENDAR.read_bytes()
    if sha(raw) != PIN or start.year != 2026 or end.year != 2026 or start > end:
        raise ValueError("unverified_calendar")
    closed = {r["Date"] for r in json.loads(raw)["parsed_rows"]
              if not any(k in r["Name"] + r["Description"] for k in ("開始交易", "最後交易"))}
    closed.update(OBSERVED_EMERGENCY_CLOSURES_2026)
    while start <= end:
        if start.weekday() < 5 and start.isoformat() not in closed:
            yield start.isoformat()
        start += timedelta(days=1)


def select_shard(folder, day):
    # 只採當日晚間 21:20 前收妥的第一個完整版本，週末重跑不能替代原觀測。
    cutoff = datetime.fromisoformat(day+"T21:20:00+08:00")
    choices = []
    for receipt in folder.glob("*/terminal_receipt.json"):
        r = json.loads(receipt.read_bytes())
        if r.get("status") != "completed_research_only" or r.get("event_date") != day:
            continue
        observed = stamp(r["completed_at"])
        if observed.date().isoformat() == day and observed <= cutoff:
            choices.append((observed, receipt, r))
    if not choices:
        raise ValueError(f"no_eligible_run:{day}")
    observed, path, r = min(choices)
    directory = path.parent / "adapter/all_field_enriched"
    content = (directory / "manifest.json").read_bytes()
    if "sha256:" + sha(content) != r["adapted_manifest_sha256"]:
        raise ValueError(f"manifest_hash:{day}")
    m = json.loads(content)
    safety = m["safety"]
    if (safety["research_only"] is not True or safety["candidate_only"] is not True
            or safety["formal_training_allowed"] is not False or safety["excluded_leakage_included"]
            or safety["unreviewed_included"] or stamp(m["decision_at"]) > observed):
        raise ValueError(f"unsafe_manifest:{day}")
    shard, = m["shards"]
    expected = f"shards/{day[:4]}/observations.jsonl.gz"
    if (shard["path"] != expected or stamp(shard["max_available_at"]) > stamp(m["decision_at"])
            or not re.fullmatch("sha256:[0-9a-f]{64}", shard["file_sha256"])
            or shard["row_count"] != m["row_count"]):
        raise ValueError(f"invalid_shard:{day}")
    return (directory / expected, shard["file_sha256"][7:], shard["row_count"], stamp(m["decision_at"]))


def inventory(start, end, secret, minimum):
    if len(secret) < 32 or minimum < 3:
        raise ValueError("invalid_key_or_minimum")
    root = Path(json.loads((ROOT / "output/ml_research_storage.json").read_bytes())["active_root"])
    policy = sha(encode(["daily-oc-v1", PIN, sha(WORKER.read_bytes()), sha(Path(__file__).read_bytes()),
                         hmac.digest(secret, b"projection-version", "sha256").hex()]))
    catalog = {}
    for day in sessions(start, end):
        source = select_shard(root / "daily_source_rows" / day, day)
        identity = sha(encode(["oc-v1", day, source[1], source[3].isoformat(),
                               hmac.digest(secret, b"projection-version", "sha256").hex()]))
        catalog[identity] = (day, source)
    items = [[d, key] for key, (d, _) in catalog.items()]
    if not items:
        raise ValueError("empty_window")
    return dict(policy=policy, items=items, minimum=minimum), catalog


def project(day, source, secret):
    path, digest, count, cutoff = source
    raw = path.read_bytes()
    if sha(raw) != digest:
        raise ValueError(f"shard_hash:{day}")
    rows = []
    seen = set()
    with gzip.open(io.BytesIO(raw)) as stream:
        for line in stream:
            r = json.loads(line)
            symbol = r["entity_id"]
            if (symbol in seen or r["event_date"] != day or r["family"] != "daily_prices"
                    or r["schema_version"] != "ml-pit-observation.v1"
                    or stamp(r["available_at"]) > cutoff or stamp(r["source_available_at"]) > cutoff):
                raise ValueError(f"inconsistent_observation:{day}")
            seen.add(symbol)
            if (not re.fullmatch("[0-9]{4}", symbol) or symbol.startswith("0")
                    or r["quality_blocked_mask"] or r["staleness_mask"]):
                continue
            prices = {v["feature_id"]: v["value_int"] for v in r["values"]
                      if v["scale"] == 2 and v["unit"] == "TWD/share"}
            pair = [prices.get("daily_prices."+name) for name in ("開盤價", "收盤價")]
            if all(type(x) is int and x > 0 for x in pair):
                alias = hmac.digest(secret, symbol.encode(), "sha256")[:16].hex()
                rows.append([alias, *pair])
    if len(seen) != count or not rows:
        raise ValueError(f"coverage:{day}")
    return gzip.compress(encode(sorted(rows)), compresslevel=1, mtime=0), len(rows), len(raw)
