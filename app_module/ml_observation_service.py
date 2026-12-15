"""讀取隔離研究結果，供 ML 觀測頁顯示。"""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any


def read_observation(folder: Path) -> dict[str, Any]:
    """驗證報告雜湊及研究用途，不載入模型物件。"""
    pins_path = folder / "hashes.json"
    report_path = folder / "report.json.gz"
    if pins_path.stat().st_size > 1024 * 1024 or report_path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("research artifact exceeds limit")
    pins = json.loads(pins_path.read_text(encoding="utf-8"))
    compressed = report_path.read_bytes()
    if hashlib.sha256(compressed).hexdigest() != pins["outputs"]["report.json.gz"]:
        raise ValueError("report hash mismatch")
    with gzip.open(report_path, "rb") as stream:
        payload = stream.read(30 * 1024 * 1024 + 1)
    if len(payload) > 30 * 1024 * 1024:
        raise ValueError("decompressed report exceeds limit")
    report = json.loads(payload)
    if (report.get("candidate_only") is not True or report.get("formal_pit") is not False
            or report.get("promotion_eligible") is not False):
        raise ValueError("research boundary mismatch")
    folds = report.get("folds")
    if not isinstance(folds, dict):
        raise ValueError("unknown report schema")
    return {"scope": "research_only", "folds": {
        year: {"first": data["first"], "last": data["last"], "days": data["days"],
               "models": sorted(data["fits"])} for year, data in folds.items()}}
