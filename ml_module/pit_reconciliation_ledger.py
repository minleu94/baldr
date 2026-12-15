"""將來源比對診斷寫入隔離資格帳本，不自動授予正式 PIT。"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import sqlite3

from ml_module.pit_interval_qualification import QualificationInterval, append_interval
from ml_module.pit_source_reconciliation import SourceObservation, reconcile


def record_reconciliation(db: sqlite3.Connection, *, feature_id: str, symbol: str,
                          decision_at: datetime, observations: list[SourceObservation]) -> tuple[int | None, str]:
    """每個決策日記錄研究候選或拒絕原因，來源憑證不由此函式驗證。"""
    if any(item.symbol != symbol for item in observations):
        raise ValueError("symbol mismatch")
    value, status = reconcile(observations, decision_at)
    day = decision_at.astimezone(timezone(timedelta(hours=8))).date()
    identity = "|".join(sorted(item.evidence_id or "missing" for item in observations))
    evidence_id = "sha256:" + hashlib.sha256(identity.encode("utf8")).hexdigest()
    interval = QualificationInterval(symbol, feature_id, day, day,
                                     "C" if status == "observed" else "D",
                                     evidence_id, status)
    append_interval(db, interval)
    return value, status
