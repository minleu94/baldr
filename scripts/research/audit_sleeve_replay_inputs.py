"""盤點封存 V27 名單能否取得持有窗口資料，不計算或篩選績效。"""
from __future__ import annotations

from bisect import bisect_left
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "output/tasks/ml-arena-routing-100-20261118/data"
REPORT = ROOT / "output/tasks/colab-adjusted-v27-20261215/evidence/result2/report.json.gz"
PINS = {
    "report": "1de4121484e301d03cbcce0d2c1c374e16ec664f9ad7873d8373c9e15c591f3b",
    "prices": "e6d62952d85e9d8f3204c98af810848c37c43f54d4a37a2e3d9439cde9407165",
    "actions": "45303417d6a66f6f8fb5c5e7802e1d40980e5a079fb790d6967f9e09745427f4",
}


def read_pinned(path: Path, digest: str) -> dict:
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("input hash mismatch")
    return json.loads(gzip.decompress(raw))


def valid_bar(bar: object) -> bool:
    if not isinstance(bar, list) or len(bar) < 6:
        return False
    try:
        def parse(value: object) -> Decimal:
            text = str(value).strip()
            if "," in text:
                if not re.fullmatch(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?", text):
                    raise ValueError("invalid grouping")
                text = text.replace(",", "")
            return Decimal(text)
        op, close = parse(bar[0]), parse(bar[3])
        return op.is_finite() and close.is_finite() and op > 0 and close > 0
    except (InvalidOperation, ValueError):
        return False


def inspect(report: dict, prices: dict, actions: dict, horizon: int = 20) -> dict:
    if horizon < 1 or not report.get("candidate_only") or report.get("formal_pit") is not False:
        raise ValueError("invalid scope")
    calendar = sorted(prices["top300_by_day"])
    if not calendar:
        raise ValueError("empty calendar")
    positions = {day: i for i, day in enumerate(calendar)}
    action_keys = set()
    for event in actions["events"]:
        event_day = event["event_date"]
        if event_day < calendar[0]:
            continue
        index = bisect_left(calendar, event_day)
        if index < len(calendar):
            action_keys.add((calendar[index], str(event["symbol"])))
    out: dict[str, dict[str, int]] = {}
    for model in ("hgb_combined", "lgbm_combined"):
        for fold in ("2022", "2023", "2024", "2025"):
            counts: Counter[str] = Counter()
            for day, row in report["folds"][fold]["fits"][model]["daily"].items():
                symbols = row["top"]
                if len(symbols) != 10 or len(set(symbols)) != 10:
                    raise ValueError("invalid top ten")
                index = positions.get(day)
                if index is None or index + horizon + 1 >= len(calendar):
                    counts["missing_calendar"] += 1
                    continue
                window = calendar[index + 1:index + horizon + 2]
                # 已成熟的舊 OOF 和開發窗口不跨各自退出截止日。
                stop = "2024-12-31" if fold != "2025" else "2026-10-05"
                if window[-1] > stop:
                    counts["past_maturity_boundary"] += 1
                    continue
                missing_entry = any(not valid_bar(prices["prices"].get(symbol, {}).get(window[0]))
                                    for symbol in symbols)
                missing_exit = any(not valid_bar(prices["prices"].get(symbol, {}).get(window[-1]))
                                   for symbol in symbols)
                missing_middle = any(not valid_bar(prices["prices"].get(symbol, {}).get(d))
                                     for symbol in symbols for d in window[1:-1])
                missing = missing_entry or missing_middle or missing_exit
                corporate = any((d, symbol) in action_keys for symbol in symbols for d in window)
                counts["total_matured"] += 1
                counts["missing_price_window"] += int(missing)
                counts["missing_entry"] += int(missing_entry)
                counts["missing_intermediate"] += int(missing_middle)
                counts["missing_exit"] += int(missing_exit)
                counts["action_in_window"] += int(corporate)
                counts["both_missing_and_action"] += int(missing and corporate)
                counts["no_missing_or_recorded_action"] += int(not missing and not corporate)
            out[f"{model}:{fold}"] = dict(counts)
    return {"horizon": horizon, "counts": out, "candidate_only": True, "formal_pit": False,
            "limitations": ["僅檢查封存檔內有無報價與已收錄事件，不證明可成交、事件完整或資料當時可得",
                            "同日名單與持有窗口高度重疊；不可據此推估獨立樣本數或績效",
                            "這不是依事後事件挑選的回測樣本"]}


def main() -> None:
    report = read_pinned(REPORT, PINS["report"])
    prices = read_pinned(DATA / "top300_rich_ohlcv_2017_202611.json.gz", PINS["prices"])
    actions = read_pinned(DATA / "twse_tpex_corp_actions_2017_202611.json.gz", PINS["actions"])
    print(json.dumps(inspect(report, prices, actions), ensure_ascii=False))


if __name__ == "__main__":
    main()
