"""唯讀區分正式與隔離候選資料的狀態與新鮮度。"""

from pathlib import Path
from typing import Any, Dict


def check_decision_data_status(*, config, candidate_path, status_from_sqlite) -> Dict[str, Any]:
    """分開列出正式入庫與隔離候選資料，不能把正式筆數固定顯示為零。"""
    candidate_db = candidate_path()
    formal_reference_date: str | None = None
    if getattr(config, "use_sqlite", False):
        try:
            formal_reference_date = status_from_sqlite("daily_prices").get(
                "latest_date"
            )
        except Exception:
            # Candidate status 仍可讀取；正式日價 reference 只是新鮮度提示。
            formal_reference_date = None
    tables = {
        "institutional_flow": ("institutional_flows", "institutional"),
        "credit_transaction": ("credit_transactions", "credit"),
        "tdcc_shareholding": ("tdcc_shareholding", "tdcc"),
    }

    def empty_info() -> Dict[str, Any]:
        return {
            "total_records": 0,
            "earliest_date": "無",
            "latest_date": "無",
            "coverage_pct": "無 checkpoint",
            "distinct_dates": 0,
        }

    def inspect_candidate(table_name: str, source: str) -> Dict[str, Any]:
        if candidate_db is None:
            return {**empty_info(), "candidate_read_status": "not_configured"}
        if not candidate_db.exists():
            return {**empty_info(), "candidate_read_status": "missing"}
        try:
            import sqlite3
            read_only_uri = (
                f"file:{candidate_db.resolve().as_posix()}?mode=ro"
            )
            with sqlite3.connect(read_only_uri, uri=True) as conn:
                conn.execute("PRAGMA query_only=ON")
                row = conn.execute(
                    f"SELECT COUNT(*), MIN(decision_date), MAX(decision_date), "
                    f"COUNT(DISTINCT decision_date) FROM {table_name}"
                ).fetchone()
                if row is None or int(row[0]) == 0:
                    return {**empty_info(), "candidate_read_status": "available"}
                try:
                    success_count, attempted_count = conn.execute(
                        """
                        SELECT
                            COUNT(DISTINCT CASE WHEN status = 'SUCCESS' THEN decision_date END),
                            COUNT(DISTINCT CASE WHEN status IN ('SUCCESS', 'FAILED_RETRYABLE') THEN decision_date END)
                        FROM phase3c_backfill_checkpoints WHERE source = ?
                        """,
                        (source,),
                    ).fetchone()
                except sqlite3.OperationalError:
                    success_count, attempted_count = 0, 0
                coverage = (
                    f"{(int(success_count) / int(attempted_count) * 100):.1f}%"
                    if attempted_count
                    else "無 checkpoint"
                )
                return {
                    "total_records": int(row[0]),
                    "earliest_date": row[1] or "無",
                    "latest_date": row[2] or "無",
                    "coverage_pct": coverage,
                    "distinct_dates": int(row[3]),
                    "candidate_read_status": "available",
                }
        except Exception as exc:
            return {
                **empty_info(),
                "candidate_read_status": "error",
                "candidate_read_error": f"{type(exc).__name__}: {exc}",
            }

    result: Dict[str, Any] = {}
    for key, (table_name, source) in tables.items():
        info = inspect_candidate(table_name, source)
        has_candidate = info["total_records"] > 0
        result[key] = {
            "candidate_db_exists": candidate_db is not None and candidate_db.exists(),
            "candidate_db_path": str(candidate_db) if candidate_db else "未設定 PHASE3C_CANDIDATE_DB_PATH",
            **info,
            "quality_pit_status": "PROVENANCE_TRACKED" if has_candidate else "UNAVAILABLE",
            "status": (
                "CANDIDATE_AVAILABLE"
                if has_candidate
                else "BLOCKED_NO_HISTORICAL_ENDPOINT"
                if source == "tdcc"
                else "MISSING"
            ),
            "disclaimer": "候選研究資料，不參與評分或投資決策",
            "formal_records": 0,
            "candidate_records": info["total_records"],
            "candidate_earliest_date": info["earliest_date"],
            "candidate_latest_date": info["latest_date"],
            "formal_latest_date": None,
            "formal_earliest_date": None,
            "candidate_status": (
                "CANDIDATE_AVAILABLE" if has_candidate else info["candidate_read_status"].upper()
            ),
            "formal_status": "MISSING",
        }
        if formal_reference_date:
            result[key]["freshness_reference_date"] = formal_reference_date
            if (
                source in {"institutional", "credit"}
                and info["latest_date"] not in {None, "無"}
                and str(info["latest_date"]) < str(formal_reference_date)
            ):
                result[key]["freshness_status"] = "lagging"
                result[key]["warnings"] = [
                    (
                        f"候選資料落後正式日價基準日：候選 {info['latest_date']}；"
                        f"日價 {formal_reference_date}"
                    )
                ]
    formal_db = getattr(config, "db_file", None)
    if formal_db and Path(formal_db).is_file():
        import sqlite3
        from contextlib import closing
        try:
            with closing(sqlite3.connect(Path(formal_db).resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                for key, (table_name, _) in tables.items():
                    exists = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table_name,)).fetchone()
                    if not exists:
                        continue
                    row = conn.execute(f"SELECT COUNT(*), MIN(decision_date), MAX(decision_date), COUNT(DISTINCT decision_date) FROM {table_name}").fetchone()
                    result[key]["formal_records"] = int(row[0])
                    result[key]["formal_latest_date"] = row[2]
                    result[key]["formal_earliest_date"] = row[1]
                    result[key]["formal_status"] = "FORMAL_AVAILABLE" if row[0] else "MISSING"
                    if row[0]:
                        result[key].update(
                            total_records=int(row[0]), earliest_date=row[1], latest_date=row[2],
                            distinct_dates=int(row[3]), status="FORMAL_AVAILABLE",
                            quality_pit_status="OBSERVED_SOURCE", formal_db_path=str(formal_db),
                            disclaimer="官方來源已入庫；歷史可得時間與研究資格須另行驗證",
                            coverage_pct="見來源日期與逐日覆蓋報告",
                        )
                        result[key]["freshness_status"] = (
                            "lagging" if formal_reference_date and str(row[2]) < str(formal_reference_date) else "unknown"
                        )
                        result[key]["warnings"] = ["已入庫不代表逐市場完整覆蓋，請查看來源驗收。"]
        except sqlite3.Error as exc:
            for info in result.values():
                info["formal_read_error"] = str(exc)
                info["formal_status"] = "READ_ERROR"
    return result
