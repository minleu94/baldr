"""唯讀載入已封存的停復牌研究事件，保留未確認市場配對的限制。"""
from __future__ import annotations

import csv
from datetime import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

from ml_module.research_tradability_events import TradingEvent


def load_events(archive: Path, receipt: Path) -> tuple[list[TradingEvent], dict[str, int]]:
    pins = json.loads(receipt.read_text(encoding="utf8"))
    if hashlib.sha256(archive.read_bytes()).hexdigest() != pins["archive_sha256"]:
        raise ValueError("archive hash mismatch")
    name = "observed_halt_resume_events_in_path_universe_v2.csv.gz"
    with ZipFile(archive) as bundle:
        raw = bundle.read(name)
    if hashlib.sha256(raw).hexdigest() != pins["artifact_hashes"][name]["sha256"]:
        raise ValueError("event hash mismatch")
    rows = list(csv.DictReader(io.StringIO(gzip.decompress(raw).decode("utf8"))))
    if len(rows) != pins["artifact_hashes"][name]["row_count"]:
        raise ValueError("event count mismatch")
    result = []
    for row in rows:
        # 生效時間的保守代理不能證明當時公告已發布。
        if row["availability_basis"] != "official_publication_timestamp":
            continue
        if row["revision_availability_ambiguous"].lower() != "false":
            continue
        if row["effective_precision"] != "second" or row["effective_timezone_status"] != "explicit_plus08_offset_verified":
            continue
        kind = {"trading_halt": "halt", "trading_resume": "resume"}.get(row["event_type"])
        if kind is None or not row["source_record_hash"]:
            continue
        try:
            effective, available = datetime.fromisoformat(row["effective_at"]), datetime.fromisoformat(row["available_at"])
        except ValueError:
            continue
        if effective.utcoffset() is None or available.utcoffset() is None:
            continue
        result.append(TradingEvent(row["symbol"], row["venue"], kind, effective, available, row["source_record_hash"]))
    return result, {"source_rows": len(rows), "time_qualified": len(result), "excluded": len(rows)-len(result)}


if __name__ == "__main__":
    import sys
    print(json.dumps(load_events(Path(sys.argv[1]), Path(sys.argv[2]))[1]))
