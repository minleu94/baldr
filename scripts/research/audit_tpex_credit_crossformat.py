"""核對同報表日的 TPEx 舊格式與既有官方快照，僅作跨格式診斷。"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path

from scripts.research.audit_credit_gap_versions import integer
from scripts.research.capture_official_credit_gap import validate
from scripts.research.v27_observed import credit_endpoints

FOLDER = Path("output/tasks/p0-ml-research-20261215/official_credit_dec_overlap_v1")
RECEIPT_SHA = "307adb2619ab0025e299fe407566d95480c6e548fc3c9bbf97e100c8d34b681b"
DAYS = {"20261203": "2026-12-04T20:00:00+08:00", "20261204": "2026-12-05T20:00:00+08:00",
        "20261208": "2026-12-09T20:00:00+08:00"}


def compare(old: dict[str, int | None], rows: list[list]) -> dict:
    legacy = {str(row[0]).strip(): integer(row[6]) for row in rows}
    counts: Counter[str] = Counter()
    examples = []
    for symbol in sorted(legacy.keys() & old.keys()):
        a, b = legacy[symbol], old[symbol]
        status = "missing" if a is None or b is None else "equal_after_times_1000" if a * 1000 == b else "different"
        counts[status] += 1
        if status == "different" and len(examples) < 5:
            examples.append({"symbol": symbol, "legacy_raw": a, "tier1_shares": b})
    return {"legacy_symbols": len(legacy), "tier1_symbols": len(old), "common": len(legacy.keys() & old.keys()),
            "legacy_only": len(legacy.keys() - old.keys()), "tier1_only": len(old.keys() - legacy.keys()),
            "counts": dict(counts), "examples": examples}


def main() -> None:
    raw_receipt = (FOLDER / "capture_receipt.json").read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError("capture receipt hash mismatch")
    receipt = json.loads(raw_receipt)
    results = {}
    for day, cutoff in DAYS.items():
        entries = [r for r in receipt["receipts"] if r.get("venue") == "tpex" and r.get("requested_date") == day]
        if len(entries) != 1 or "error_type" in entries[0]:
            raise ValueError("legacy capture unavailable")
        entry = entries[0]
        source = (FOLDER / entry["file"]).resolve()
        if not source.is_relative_to(FOLDER.resolve()):
            raise ValueError("source escapes folder")
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("legacy hash mismatch")
        doc = json.loads(raw)
        detail = validate(doc, "tpex", day)
        table = next(t for t in doc["tables"] if t.get("fields") == detail["fields"])
        iso_day = f"{day[:4]}-{day[4:6]}-{day[6:]}"
        values, pins = credit_endpoints(Path("output/pit_snapshots/credit_sbl"), (iso_day, iso_day),
                                        datetime.fromisoformat(cutoff))
        if iso_day not in values:
            raise ValueError("Tier-1 report missing at cutoff")
        results[iso_day] = {**compare(values[iso_day], table["data"]), "tier1_pin": pins[iso_day],
                            "legacy_sha256": entry["sha256"], "legacy_observed_at": entry["observed_at_utc"]}
    print(json.dumps({"results": results, "candidate_only": True, "formal_pit": False,
                      "limitation": "新舊格式取樣時間不同；數值一致不證明歷史版本、證券別或其他欄位單位"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
