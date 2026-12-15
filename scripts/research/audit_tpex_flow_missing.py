"""核對 12/09 舊候選缺列與事後官方報表；不以缺列補零。"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from data_module.phase3c_backfill_runner import configured_candidate_db_path
from scripts.research.capture_tpex_flow_diagnostic import OUT, validate
from scripts.research.probe_tpex_credit_proxy import run as credit_proxy
from scripts.research.v27_observed import read_day

RECEIPT_SHA = "d1dbe19f997cceef8216c71fecfa585ca8775f57e2c8ff0460dbbc4165cedf48"


def signed_int(value: object) -> int | None:
    text = str(value).strip()
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)", text):
        return None
    return int(text.replace(",", ""))


def main() -> None:
    raw_receipt = (OUT / "receipt.json").read_bytes()
    if hashlib.sha256(raw_receipt).hexdigest() != RECEIPT_SHA:
        raise ValueError("receipt changed")
    receipt = json.loads(raw_receipt)
    raw = (OUT / "tpex_20261209.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt["sha256"]:
        raise ValueError("raw hash mismatch")
    source = {str(row[0]).strip(): row for row in validate(json.loads(raw))}
    source_zero_counts: Counter[str] = Counter()
    for row in source.values():
        quantities = [signed_int(row[i]) for i in (8, 9, 10, 11, 12, 13, 20, 21, 22)]
        if any(value is None for value in quantities):
            source_zero_counts["any_quantity_unparseable"] += 1
        elif all(value == 0 for value in quantities):
            source_zero_counts["all_three_actor_buy_sell_net_zero"] += 1
        else:
            source_zero_counts["at_least_one_quantity_nonzero"] += 1
    proxy = credit_proxy(include_rows=True)
    symbols = set(proxy["proxy_rows"])
    cutoff = datetime.fromisoformat("2026-12-14T21:20:00+08:00")
    path = configured_candidate_db_path()
    if path is None:
        raise ValueError("candidate database missing")
    with sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        observed, pin = read_day(db, "2026-12-09", cutoff, symbols)
    counts: Counter[str] = Counter()
    examples = []
    for symbol in sorted(symbols):
        old, later = observed.get(symbol), source.get(symbol)
        if old is None:
            if later is None:
                counts["missing_candidate_and_later_source"] += 1
            else:
                foreign, trust = signed_int(later[10]), signed_int(later[13])
                state = "unknown_value" if foreign is None or trust is None else "both_zero" if foreign == trust == 0 else "nonzero"
                counts["missing_candidate_later_present:" + state] += 1
                if len(examples) < 5:
                    examples.append({"symbol": symbol, "foreign_raw": foreign, "trust_raw": trust})
        elif later is None:
            counts["candidate_present_later_missing"] += 1
        elif old.get("source_version") != "tpex-official-3itrade":
            counts["candidate_venue_mismatch"] += 1
        else:
            for key, index in (("foreign_investor_net", 10), ("investment_trust_net", 13)):
                old_value, later_value = old.get(key), signed_int(later[index])
                state = "unknown" if type(old_value) is not int or later_value is None else "equal" if old_value == later_value else "different"
                counts[key + ":" + state] += 1
            counts["candidate_and_later_present"] += 1
    print(json.dumps({"day": "2026-12-09", "universe": len(symbols), "counts": dict(counts),
                      "candidate_receipt": pin, "later_observed_at": receipt["observed_at_utc"],
                      "later_source_all_rows_by_quantity": dict(source_zero_counts),
                      "later_source_sha256": receipt["sha256"], "examples_missing_candidate": examples,
                      "candidate_only": True, "formal_pit": False,
                      "limitation": "事後原件只供診斷，不能倒填至決策時點；缺列不等於零，市場身分尚未核實"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
