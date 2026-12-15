"""讀取已封存名錄候選，輸出保守的現行名錄歷史期間。"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path

from ml_module.research_issuer_identity import IssuerEpisode


def load_candidates(folder: Path) -> tuple[list[IssuerEpisode], dict[str, int]]:
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf8"))
    names = ("current_issuer_rosters.csv.gz", "issuer_termination_events_2014_2026.csv.gz")
    data = []
    for name in names:
        path = folder / name
        raw = path.read_bytes()
        expected = manifest["artifacts"][name]
        if hashlib.sha256(raw).hexdigest() != expected["sha256"]:
            raise ValueError("source hash mismatch")
        with gzip.open(path, "rt", encoding="utf8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        if len(rows) != expected["row_count"]:
            raise ValueError("source row count mismatch")
        data.append(rows)
    roster, terminations = data
    terminated = {row["code"] for row in terminations}
    counts: dict[str, int] = {}
    for row in roster:
        counts[row["code"]] = counts.get(row["code"], 0) + 1
    episodes = []
    for row in roster:
        code = row["code"]
        if not code or counts[code] != 1 or code in terminated or not row["listing_date"] or not row["source_capture_at"] or not row["source_sha256"]:
            continue
        listing = datetime.fromisoformat(row["listing_date"][:10]).date()
        captured_at = datetime.fromisoformat(row["source_capture_at"])
        if captured_at.utcoffset() is None:
            continue
        captured = captured_at.astimezone(timezone(timedelta(hours=8))).date()
        if listing > captured:
            continue
        episodes.append(IssuerEpisode(code, listing, None, row["source_sha256"], coverage_through=captured,
                                      available_at=captured_at))
    return episodes, {"roster_rows": len(roster), "termination_rows": len(terminations),
                      "accepted_candidates": len(episodes), "excluded_roster_rows": len(roster)-len(episodes)}


if __name__ == "__main__":
    import sys
    print(json.dumps(load_candidates(Path(sys.argv[1]))[1], ensure_ascii=False))
