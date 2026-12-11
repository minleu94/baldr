"""唯讀利用候選表的日期索引，保留既有去除連字號的語意。"""

import sqlite3


def indexed_decision_dates(conn: sqlite3.Connection, table: str) -> str | None:
    """有 BINARY 日期前導索引時，以索引逐一尋找不同的原始日期值。"""
    usable_index = conn.execute(
        """
        SELECT 1
        FROM pragma_table_info(?) AS column_info
        JOIN pragma_index_list(?) AS index_info ON index_info.partial = 0
        JOIN pragma_index_xinfo(index_info.name) AS key_info ON key_info.seqno = 0
        WHERE column_info.name = 'decision_date' AND upper(column_info.type) = 'TEXT'
          AND key_info.name = column_info.name AND key_info.coll = 'BINARY'
        LIMIT 1
        """,
        (table, table),
    ).fetchone()
    if usable_index is None:
        return None

    # 呼叫端傳入固定的候選表。用相同 collation 保留每個不同的原始日期。
    date_column = '"decision_date" COLLATE BINARY'
    return f"""
        WITH RECURSIVE candidate_dates(value) AS (
            SELECT MIN({date_column}) FROM "{table}"
            UNION ALL
            SELECT (
                SELECT MIN({date_column}) FROM "{table}" WHERE {date_column} > previous.value
            )
            FROM candidate_dates AS previous WHERE previous.value IS NOT NULL
        )
    """


def latest_tdcc_candidate_date(conn: sqlite3.Connection) -> str | None:
    prefix = indexed_decision_dates(conn, "tdcc_shareholding")
    sql = (
        prefix + "SELECT MAX(REPLACE(value, '-', '')) FROM candidate_dates"
        if prefix is not None
        else """SELECT MAX(REPLACE("decision_date", '-', '')) FROM tdcc_shareholding"""
    )
    row = conn.execute(sql).fetchone()
    return None if row is None or row[0] is None else str(row[0])
