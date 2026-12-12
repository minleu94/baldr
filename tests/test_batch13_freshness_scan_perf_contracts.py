"""第 13 批 Freshness 歷史掃描優化契約與等價性測試。

驗證：
1. 技術指標最新日覆蓋檢查在標準索引表走 covering index，且與原全表 GROUP BY 結果完全一致。
2. 含 NULL 代號或無標準索引的舊表會自動退回原完整查詢，結果維持一致。
3. Phase 3C 候選表重複鍵檢查在標準 UNIQUE BINARY 索引＋日期索引且無 NULL 鍵時走索引快路徑，
   存在 NULL 鍵、非 BINARY collation 或缺 UNIQUE 索引時仍正確計算重複鍵數。
"""

from __future__ import annotations

from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import time

from data_module.config import TWStockConfig
from data_module.db_manager import DBManager
from scripts.scheduled import data_freshness_probe as probe


def _make_db(tmp_path: Path, name: str) -> tuple[DBManager, Path]:
    root = tmp_path / name
    cfg = TWStockConfig(data_root=root / "data", output_root=root / "output")
    mgr = DBManager(cfg)
    return mgr, mgr.db_path


def _legacy_technical_coverage(conn: sqlite3.Connection) -> tuple[int, int]:
    row = conn.execute(
        '''WITH latest AS (
               SELECT MAX("日期") AS latest_date FROM daily_prices
           ), eligible AS (
               SELECT "證券代號" AS stock_code
               FROM daily_prices
               GROUP BY "證券代號"
               HAVING COUNT(*) >= 30
                  AND MAX("日期") = (SELECT latest_date FROM latest)
           ), covered AS (
               SELECT DISTINCT "證券代號" AS stock_code
               FROM technical_indicators
               WHERE "日期" = (SELECT latest_date FROM latest)
           )
           SELECT (SELECT COUNT(*) FROM eligible),
                  (SELECT COUNT(*) FROM eligible e JOIN covered c ON c.stock_code=e.stock_code)'''
    ).fetchone()
    return int(row[0] or 0), int(row[1] or 0)


def _legacy_phase3c_duplicates(conn: sqlite3.Connection, table: str) -> int:
    row = conn.execute(
        f'SELECT COUNT(*) FROM ('
        f'SELECT "stock_code", "decision_date", COUNT(*) AS n FROM "{table}" '
        f'GROUP BY "stock_code", "decision_date" HAVING n > 1)'
    ).fetchone()
    return int(row[0] or 0)


def test_phase3c_binary_index_does_not_override_column_collation() -> None:
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.executescript("""
            CREATE TABLE candidate (stock_code TEXT COLLATE NOCASE, decision_date TEXT);
            CREATE UNIQUE INDEX candidate_binary ON candidate (stock_code COLLATE BINARY, decision_date);
            CREATE INDEX candidate_dates ON candidate (decision_date);
            INSERT INTO candidate VALUES ('aaa', '2026-01-02'), ('AAA', '2026-01-02');
        """)
        assert not probe._has_binary_index_prefix(
            conn, "candidate", ("stock_code", "decision_date"), unique_exact=True,
        )
        assert probe._phase3c_duplicate_key_count(conn, "candidate") == _legacy_phase3c_duplicates(conn, "candidate") == 1


def test_technical_coverage_indexed_parity_and_query_plan(tmp_path: Path) -> None:
    _, db_path = _make_db(tmp_path, "main")

    base_day = date(2026, 1, 1)
    days = [(base_day + timedelta(days=i)).isoformat() for i in range(60)]
    latest = days[-1]

    with closing(sqlite3.connect(db_path)) as conn, conn:
        # 10 檔滿 60 天且最新日有技指；5 檔滿 30 天但最新日缺技指；
        # 4 檔只有 29 天（不合格）；3 檔有 40 天但最新日停牌缺價（不合格）
        price_rows = []
        ti_rows = []
        for idx in range(10):
            code = f"20{idx:02d}"
            price_rows.extend((d, code) for d in days)
            ti_rows.append((latest, code))
        for idx in range(5):
            code = f"30{idx:02d}"
            price_rows.extend((d, code) for d in days[-30:])
        for idx in range(4):
            code = f"40{idx:02d}"
            price_rows.extend((d, code) for d in days[-29:])
            ti_rows.append((latest, code))
        for idx in range(3):
            code = f"50{idx:02d}"
            price_rows.extend((d, code) for d in days[:40])
            ti_rows.append((latest, code))
        conn.executemany('INSERT INTO daily_prices ("日期", "證券代號") VALUES (?, ?)', price_rows)
        conn.executemany('INSERT INTO technical_indicators ("日期", "證券代號") VALUES (?, ?)', ti_rows)

    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as conn:
        assert probe._has_binary_index_prefix(conn, "daily_prices", ("日期",))
        assert probe._has_binary_index_prefix(conn, "daily_prices", ("證券代號",))
        fast = probe._technical_indicator_latest_coverage(conn)
        legacy = _legacy_technical_coverage(conn)
        assert fast == legacy == (15, 10)

        plan_rows = conn.execute(
            '''EXPLAIN QUERY PLAN
               WITH latest_codes AS (
                   SELECT DISTINCT "證券代號" AS stock_code
                   FROM daily_prices
                   WHERE "日期" = ?
               ), eligible AS (
                   SELECT lc.stock_code
                   FROM latest_codes lc
                   WHERE EXISTS (
                       SELECT 1
                       FROM daily_prices dp
                       WHERE dp."證券代號" = lc.stock_code
                       LIMIT 1 OFFSET 29
                   )
               ), covered AS (
                   SELECT DISTINCT "證券代號" AS stock_code
                   FROM technical_indicators
                   WHERE "日期" = ?
               )
               SELECT (SELECT COUNT(*) FROM eligible),
                      (SELECT COUNT(*) FROM eligible e JOIN covered c ON c.stock_code = e.stock_code)''',
            (latest, latest),
        ).fetchall()
        plan_text = " | ".join(str(r[3]) for r in plan_rows)
        assert "SCAN daily_prices" not in plan_text
        assert "SEARCH" in plan_text


def test_technical_coverage_fallbacks_on_null_code_and_unindexed_table(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    days = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(35)]
    latest = days[-1]

    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute('CREATE TABLE daily_prices ("日期" TEXT, "證券代號" TEXT)')
        conn.execute('CREATE TABLE technical_indicators ("日期" TEXT, "證券代號" TEXT)')
        conn.executemany('INSERT INTO daily_prices VALUES (?, ?)', [(d, "2330") for d in days])
        conn.executemany('INSERT INTO daily_prices VALUES (?, ?)', [(d, None) for d in days])
        conn.execute('INSERT INTO technical_indicators VALUES (?, ?)', (latest, "2330"))

    with closing(sqlite3.connect(db_path)) as conn:
        assert probe._technical_indicator_latest_coverage(conn) == _legacy_technical_coverage(conn) == (2, 1)

    # 補上索引但保留 NULL 代號：仍需退回並與原查詢等價
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute('CREATE INDEX idx_dp_date ON daily_prices ("日期")')
        conn.execute('CREATE INDEX idx_dp_code ON daily_prices ("證券代號", "日期")')
        assert probe._technical_indicator_latest_coverage(conn) == _legacy_technical_coverage(conn) == (2, 1)


def test_phase3c_duplicate_key_fast_path_and_fallbacks(tmp_path: Path) -> None:
    db, db_path = _make_db(tmp_path, "cand")
    db.ensure_phase3c_candidate_tables()

    with closing(sqlite3.connect(db_path)) as conn, conn:
        rows = [
            (f"{1000 + i}", f"2026-0{(i % 9) + 1}-{(i % 20) + 10:02d}")
            for i in range(200)
        ]
        conn.executemany(
            'INSERT INTO institutional_flows ("stock_code", "decision_date") VALUES (?, ?)',
            rows,
        )

    # 1. 標準 UNIQUE BINARY + 日期索引且無 NULL：快路徑回傳 0
    with closing(sqlite3.connect(db_path)) as conn:
        assert probe._has_binary_index_prefix(
            conn, "institutional_flows", ("stock_code", "decision_date"), unique_exact=True,
        )
        assert probe._phase3c_duplicate_key_count(conn, "institutional_flows") == 0
        assert _legacy_phase3c_duplicates(conn, "institutional_flows") == 0

    # 2. 插入 NULL 鍵重複列（SQLite PRIMARY KEY 在 rowid table 允許 NULL 重複）：必須精確檢出 3 組
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.executemany(
            'INSERT INTO institutional_flows ("stock_code", "decision_date") VALUES (?, ?)',
            [
                (None, "2026-12-11"),
                (None, "2026-12-11"),
                ("2330", None),
                ("2330", None),
                (None, None),
                (None, None),
                ("2331", None),  # 單筆不重複
            ],
        )
        assert (
            probe._phase3c_duplicate_key_count(conn, "institutional_flows")
            == _legacy_phase3c_duplicates(conn, "institutional_flows")
            == 3
        )

    # 3. 無 PRIMARY KEY 的舊表：自動退回完整 GROUP BY，正確檢出非 NULL 重複鍵
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute('CREATE TABLE legacy_flows ("stock_code" TEXT, "decision_date" TEXT)')
        conn.executemany(
            'INSERT INTO legacy_flows VALUES (?, ?)',
            [("2330", "2026-12-11"), ("2330", "2026-12-11"), ("2317", "2026-12-11")],
        )
        assert not probe._has_binary_index_prefix(
            conn, "legacy_flows", ("stock_code", "decision_date"), unique_exact=True,
        )
        assert (
            probe._phase3c_duplicate_key_count(conn, "legacy_flows")
            == _legacy_phase3c_duplicates(conn, "legacy_flows")
            == 1
        )

    # 4. 非 BINARY collation（NOCASE）唯一索引：不得走快路徑
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            'CREATE TABLE nocase_flows ('
            '"stock_code" TEXT COLLATE NOCASE, "decision_date" TEXT, '
            'PRIMARY KEY ("stock_code", "decision_date"))'
        )
        conn.execute('CREATE INDEX idx_nc_date ON nocase_flows ("decision_date")')
        assert not probe._has_binary_index_prefix(
            conn, "nocase_flows", ("stock_code", "decision_date"), unique_exact=True,
        )


def test_batch13_scale_speedup_parity(tmp_path: Path) -> None:
    """在多年度隔離資料量下驗證優化前後結果完全一致且掃描成本明顯下降。"""
    db, db_path = _make_db(tmp_path, "scale")
    db.ensure_phase3c_candidate_tables()

    base = date(2024, 1, 1)
    days = [(base + timedelta(days=i)).isoformat() for i in range(400)]
    latest = days[-1]

    with closing(sqlite3.connect(db_path)) as conn, conn:
        # 150 檔 × 400 天 = 60,000 列 daily_prices + 60,000 列 institutional_flows
        dp_rows = [(d, f"{1100 + s}") for s in range(150) for d in days]
        ti_rows = [(latest, f"{1100 + s}") for s in range(145)]
        if_rows = [(f"{1100 + s}", d) for s in range(150) for d in days]
        conn.executemany('INSERT INTO daily_prices ("日期", "證券代號") VALUES (?, ?)', dp_rows)
        conn.executemany('INSERT INTO technical_indicators ("日期", "證券代號") VALUES (?, ?)', ti_rows)
        conn.executemany('INSERT INTO institutional_flows ("stock_code", "decision_date") VALUES (?, ?)', if_rows)

    with closing(sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)) as conn:
        t0 = time.perf_counter()
        legacy_ti = _legacy_technical_coverage(conn)
        legacy_dup = _legacy_phase3c_duplicates(conn, "institutional_flows")
        legacy_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        fast_ti = probe._technical_indicator_latest_coverage(conn)
        fast_dup = probe._phase3c_duplicate_key_count(conn, "institutional_flows")
        fast_ms = (time.perf_counter() - t1) * 1000.0

    assert fast_ti == legacy_ti == (150, 145)
    assert fast_dup == legacy_dup == 0
    assert fast_ms < legacy_ms
