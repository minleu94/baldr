"""比對封存研究包缺價鍵與現有正式庫；唯讀，不推定歷史可得性。"""
from __future__ import annotations

from collections import Counter
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
from zipfile import ZipFile

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, REPORT, read_pinned, valid_bar

DB = Path("F:/Min/Python/Project/FA_Data/sqlite/twstock.db")
EVENTS = Path("output/ml_arena_liquid150_observed_halt_resume_crosswalk_20261109_v2")
TPEX = Path("output/ml_arena_tpex_halt_resume_window_candidates_20261109_v1")


def event_index(folder: Path) -> dict[str, list[tuple[str, str]]]:
    receipt = json.loads((folder / "build_receipt.json").read_text(encoding="utf8"))
    archive = (folder / "arena_liquid150_observed_halt_resume_crosswalk_v2.zip").read_bytes()
    if hashlib.sha256(archive).hexdigest() != receipt["archive_sha256"]:
        raise ValueError("event archive hash mismatch")
    name = "observed_halt_resume_events_in_path_universe_v2.csv.gz"
    with ZipFile(io.BytesIO(archive)) as source:
        raw = source.read(name)
    if hashlib.sha256(raw).hexdigest() != receipt["artifact_hashes"][name]["sha256"]:
        raise ValueError("event file hash mismatch")
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode("utf8"))))
    if len(rows) != receipt["artifact_hashes"][name]["row_count"]:
        raise ValueError("event row count mismatch")
    result: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        if row["event_type"] in ("trading_halt", "trading_resume") and row["event_date"]:
            result.setdefault(row["symbol"], []).append((row["event_date"], row["event_type"]))
    return result


def event_hint(events: list[tuple[str, str]], day: str) -> str:
    """僅判斷封存事件是否有線索，不視為決策當時可得或完整停牌區間。"""
    prior = [(d, kind) for d, kind in events if d <= day]
    if not prior:
        return "no_recorded_prior_event"
    latest = max(d for d, _ in prior)
    kinds = {kind for d, kind in prior if d == latest}
    if latest == day:
        return "event_on_missing_day"
    if kinds == {"trading_halt"}:
        return "prior_halt_no_later_recorded_resume"
    if kinds == {"trading_resume"}:
        return "last_recorded_event_resume"
    return "same_day_halt_resume_ambiguous"


def tpex_event_index(folder: Path) -> dict[str, list[tuple[str, str]]]:
    receipt = json.loads((folder / "build_receipt.json").read_text(encoding="utf8"))
    raw_archive = (folder / receipt["archive"]).read_bytes()
    if hashlib.sha256(raw_archive).hexdigest() != receipt["archive_sha256"]:
        raise ValueError("TPEx archive hash mismatch")
    with ZipFile(io.BytesIO(raw_archive)) as archive:
        raw = archive.read("tpex_halt_resume_events_2020_2024.csv.gz")
    if hashlib.sha256(raw).hexdigest() != receipt["counts"]["event_members_sha256"]:
        raise ValueError("TPEx member hash mismatch")
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode("utf8"))))
    if len(rows) != receipt["counts"]["raw_event_rows"]:
        raise ValueError("TPEx event row count mismatch")
    result: dict[str, list[tuple[str, str]]] = {}
    for row in rows:
        if row["event_type"] in ("trading_halt", "trading_resume") and row["event_date_local_candidate"]:
            result.setdefault(row["symbol"], []).append((row["event_date_local_candidate"], row["event_type"]))
    return result


def main() -> None:
    report = read_pinned(REPORT, PINS["report"])
    prices = read_pinned(DATA / "top300_rich_ohlcv_2017_202611.json.gz", PINS["prices"])
    calendar = sorted(prices["top300_by_day"])
    indices = {day: index for index, day in enumerate(calendar)}
    missing: dict[tuple[str, str], set[str]] = {}
    for model in ("hgb_combined", "lgbm_combined"):
        for day, item in report["folds"]["2024"]["fits"][model]["daily"].items():
            i = indices[day]
            if i + 21 >= len(calendar) or calendar[i + 21] > "2024-12-31":
                continue
            for symbol in item["top"]:
                for offset, current in enumerate(calendar[i + 1:i + 22]):
                    if not valid_bar(prices["prices"].get(symbol, {}).get(current)):
                        role = "entry" if offset == 0 else "exit" if offset == 20 else "intermediate"
                        missing.setdefault((current, symbol), set()).add(role)
    counts: Counter[str] = Counter()
    hints: Counter[str] = Counter()
    tpex_hints: Counter[str] = Counter()
    tpex_matches = []
    bad_by_symbol: Counter[str] = Counter()
    examples = []
    event_rows = event_index(EVENTS)
    tpex_rows = tpex_event_index(TPEX)
    with sqlite3.connect(DB.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        for (day, symbol), roles in missing.items():
            hints[event_hint(event_rows.get(symbol, []), day)] += 1
            hint = event_hint(tpex_rows.get(symbol, []), day)
            tpex_hints[hint] += 1
            if hint != "no_recorded_prior_event":
                relevant = [(d, kind) for d, kind in tpex_rows.get(symbol, []) if d <= day]
                last = max(d for d, _ in relevant)
                tpex_matches.append({"day": day, "symbol": symbol, "hint": hint,
                                     "latest_event_date": last,
                                     "latest_event_types": sorted({kind for d, kind in relevant if d == last})})
            row = db.execute('SELECT "開盤價", "收盤價" FROM daily_prices WHERE "日期"=? AND "證券代號"=?',
                             (day.replace("-", ""), symbol)).fetchone()
            if row is None:
                state = "absent_in_current_db"
            elif valid_bar([row[0], None, None, row[1], None, None]):
                state = "valid_open_close_in_current_db"
            else:
                state = "invalid_open_or_close_in_current_db"
                if len(examples) < 5:
                    examples.append({"day": day, "symbol": symbol, "open": repr(row[0]), "close": repr(row[1])})
                counts["invalid_open_null"] += int(row[0] is None)
                counts["invalid_close_null"] += int(row[1] is None)
                counts["invalid_open_zero"] += int(row[0] == 0)
                counts["invalid_close_zero"] += int(row[1] == 0)
            bad_by_symbol[symbol] += 1
            counts[state] += 1
            for role in roles:
                counts[state + ":" + role] += 1
    print(json.dumps({"fold": "2024", "models": ["hgb_combined", "lgbm_combined"],
                      "unique_missing_day_symbol_pairs": len(missing), "counts": dict(counts),
                      "retrospective_event_hints": dict(hints),
                      "tpex_historical_event_hints": dict(tpex_hints),
                      "tpex_candidate_matches": sorted(tpex_matches, key=lambda item: (item["day"], item["symbol"])),
                      "unique_symbols": len(bad_by_symbol), "largest_symbol_counts": bad_by_symbol.most_common(10),
                      "invalid_examples": examples,
                      "limitations": ["現行正式庫是事後快照，無法證明歷史時點可得或無修訂",
                                      "事件檔僅為路徑母體交叉表，非完整停復牌歷史，事件可得時間未證明",
                                      "TPEx 歷史候選未驗證市場身分、即時可得時間或每日可成交性",
                                      "事件線索不證明停牌，缺行情不等於停牌或下市", "不同窗口和進出場角色可重疊"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
