"""用固定 TPEx 回應重播六月流動性缺口，輸出隔離研究診斷。"""
from datetime import date
import gzip
import json
from pathlib import Path
import sqlite3

from scripts.research.build_universe_daily_candidate_2022 import (
    CALENDAR, CALENDAR_SHA, NEW, OUT, ROOT, amount, calendar_days, candidate, digest, make_day,
)


def main() -> None:
    gap = "2022-06-08"
    source = OUT.parent / "official_tpex_missing_days_retry_20220608_v1"
    receipt = json.loads((source / "capture_receipt.json").read_bytes())["reports"][0]
    raw_path = source / receipt["file"]
    if receipt["requested_date"] != gap or digest(raw_path) != receipt["sha256"]:
        raise ValueError("official candidate receipt mismatch")
    manifest = json.loads((ROOT / "docs/06_qa/ML_P0_MANIFEST.json").read_bytes())
    pin = next(row["sha256"] for row in manifest["artifacts"] if Path(row["path"]).name == OUT.name)
    if digest(OUT) != pin:
        raise ValueError("fixed universe candidate mismatch")
    raw = json.loads(raw_path.read_bytes())
    if raw["date"] != gap.replace("-", ""):
        raise ValueError("official response date mismatch")
    table, = raw["tables"]
    columns = [field.strip() for field in table["fields"]]
    symbol_column = columns.index("代號")
    amount_column = columns.index("成交金額(元)")
    source_amounts = {}
    for row in table["data"]:
        symbol = row[symbol_column].strip()
        value = amount(row[amount_column])
        if candidate(symbol) and value is not None:
            if symbol in source_amounts:
                raise ValueError("duplicate official candidate")
            source_amounts[symbol] = value

    if digest(CALENDAR) != CALENDAR_SHA:
        raise ValueError("fixed calendar mismatch")
    calendar = calendar_days(CALENDAR.read_bytes())
    gap_index = calendar.index(gap)
    dates = calendar[gap_index + 1:gap_index + 21]
    source_days = calendar[gap_index - 19:gap_index + 21]
    prices = {day: {} for day in source_days}
    with sqlite3.connect(NEW.as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for day_key, symbol, value in db.execute(
            'SELECT "日期", "證券代號", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
            tuple(day.replace("-", "") for day in (source_days[0], source_days[-1])),
        ):
            key = str(day_key)
            day = date(int(key[:4]), int(key[4:6]), int(key[6:])).isoformat()
            if day not in prices:
                continue
            if symbol in prices[day]:
                raise ValueError("duplicate local candidate")
            prices[day][symbol] = amount(value)

    with gzip.open(OUT, "rt", encoding="utf-8") as stream:
        baseline = {item["day"]: item for item in json.load(stream)["days"] if item["day"] in dates}
    updates = {
        symbol: value for symbol, value in source_amounts.items()
        if prices[gap].get(symbol) is None
    }
    result = []
    for day in dates:
        saved = baseline[day]
        old = [row["symbol"] for row in saved["rows"] if row["old_top300"]]
        snapshot = {row["symbol"]: row["snapshot_2026_category"] for row in saved["rows"]}
        position = calendar.index(day)
        prior = calendar[position - 20:position]
        history = [prices[item] for item in prior]
        before = make_day(day, history, prices[day], old, snapshot)
        if before != saved:
            raise ValueError(f"local baseline differs from pinned universe on {day}")
        overlay = [({**prices[item], **updates} if item == gap else prices[item]) for item in prior]
        after = make_day(day, overlay, prices[day], old, snapshot)
        result.append({"day": day, "before": before["counts"], "after": after["counts"]})
    print(json.dumps({
        "source_sha256": receipt["sha256"], "universe_sha256": pin,
        "positive_candidate_amounts_added": len(updates), "days": result,
        "candidate_only": True, "formal_pit": False, "training_authorized": False,
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
