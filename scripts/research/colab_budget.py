"""跨工作階段 CU 預留帳本，金額以百分之一 CU 為單位。"""
from __future__ import annotations

import sqlite3


def initialize(db: sqlite3.Connection, limit_centicu: int) -> None:
    if isinstance(limit_centicu, bool) or not isinstance(limit_centicu, int) or limit_centicu <= 0:
        raise ValueError("invalid budget")
    db.execute("CREATE TABLE IF NOT EXISTS budget (id INTEGER PRIMARY KEY CHECK(id=1), limit_centicu INTEGER NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, reserved INTEGER NOT NULL, spent INTEGER)")
    current = db.execute("SELECT limit_centicu FROM budget WHERE id=1").fetchone()
    if current and current[0] != limit_centicu:
        raise ValueError("budget differs from recorded limit")
    if not current:
        db.execute("INSERT INTO budget VALUES (1, ?)", (limit_centicu,))
    db.commit()


def reserve(db: sqlite3.Connection, run_id: str, centicu: int) -> None:
    if not run_id.strip() or isinstance(centicu, bool) or not isinstance(centicu, int) or centicu <= 0:
        raise ValueError("invalid reservation")
    if db.in_transaction:
        raise ValueError("existing transaction")
    try:
        db.execute("BEGIN IMMEDIATE")
        limit = db.execute("SELECT limit_centicu FROM budget WHERE id=1").fetchone()
        used = db.execute("SELECT COALESCE(SUM(COALESCE(spent, reserved)),0) FROM runs").fetchone()[0]
        if limit is None or used + centicu > limit[0]:
            raise ValueError("budget exceeded")
        db.execute("INSERT INTO runs VALUES (?, ?, NULL)", (run_id, centicu))
        db.commit()
    except BaseException:
        db.rollback()
        raise


def settle(db: sqlite3.Connection, run_id: str, centicu: int) -> None:
    if isinstance(centicu, bool) or not isinstance(centicu, int) or centicu < 0:
        raise ValueError("invalid usage")
    with db:
        cursor = db.execute("UPDATE runs SET spent=? WHERE run_id=? AND spent IS NULL", (centicu, run_id))
        if cursor.rowcount != 1:
            raise ValueError("unknown or settled run")
