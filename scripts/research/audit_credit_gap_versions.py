"""核對隔離信用原件雜湊，觀察相鄰報表前日欄與前一日今日欄差異。"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re

from scripts.research.capture_official_credit_gap import DAYS, OUT, validate


def integer(value: object) -> int | None:
    text = str(value).strip()
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)", text):
        return None
    return int(text.replace(",", ""))


def main() -> None:
    receipt_path = OUT / "capture_receipt.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("formal_pit") is not False or receipt.get("candidate_only") is not True:
        raise ValueError("invalid capture scope")
    tables = {}
    for record in receipt["receipts"]:
        if "error_type" in record:
            raise ValueError("capture incomplete")
        venue, day = record["venue"], record["requested_date"]
        key = venue, day
        if key in tables:
            raise ValueError("duplicate capture")
        path = (OUT / record["file"]).resolve()
        if not path.is_relative_to(OUT.resolve()):
            raise ValueError("source path escapes capture directory")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != record["sha256"]:
            raise ValueError("raw hash mismatch")
        doc = json.loads(raw)
        detail = validate(doc, venue, day)
        if detail["rows"] != record["rows"]:
            raise ValueError("row count mismatch")
        table = next(t for t in doc["tables"] if t.get("fields") == detail["fields"])
        tables[key] = {str(row[0]).strip(): row for row in table["data"]}
    if set(tables) != {(v, d) for v in ("twse", "tpex") for d in DAYS}:
        raise ValueError("capture date or venue missing")
    summary = {}
    examples = []
    for venue in ("twse", "tpex"):
        aggregate: Counter[str] = Counter()
        for day, next_day in zip(DAYS, DAYS[1:]):
            before, after = tables[(venue, day)], tables[(venue, next_day)]
            for symbol in before.keys() & after.keys():
                for category, first_index, next_index in (("margin", 6, 5 if venue == "twse" else 2),
                                                          ("short", 12 if venue == "twse" else 14,
                                                           11 if venue == "twse" else 10)):
                    a, b = integer(before[symbol][first_index]), integer(after[symbol][next_index])
                    state = "missing" if a is None or b is None else "equal" if a == b else "different"
                    aggregate[category + "_" + state] += 1
                    if state == "different" and len(examples) < 6:
                        examples.append({"venue": venue, "day": day, "next_day": next_day,
                                         "symbol": symbol, "category": category, "today": a, "next_prior": b})
            aggregate["common_symbol_pairs"] += len(before.keys() & after.keys())
        summary[venue] = dict(aggregate)
    print(json.dumps({"capture_receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
                      "verified_raw_files": len(tables), "pairwise_comparison": summary,
                      "difference_examples": examples, "candidate_only": True, "formal_pit": False,
                      "limitation": "相鄰報表不一致可能有調帳、轉市場或其他原因；目前版本不代表原發布版本"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
