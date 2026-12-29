"""唯讀月營收狀態：分別呈現 PIT、現況與候選可得性。"""

from pathlib import Path
from typing import Any, Dict


def monthly_revenue_status_from_sqlite(*, config, snapshot_candidate_path,
        availability_candidate_path, database_exists, unavailable_status, status_manager,
        annotate, today_for_status, expected_period_for_date, select_snapshot,
        inspect_snapshot, inspect_availability) -> Dict[str, Any]:
    """Read monthly revenue status from the fundamental SQLite table."""
    if not database_exists():
        return unavailable_status()
    try :
        db =status_manager ()
        today =today_for_status ()
        df =db .execute_query (
        """
            WITH period_availability AS (
                SELECT
                    period,
                    MAX(available_date) AS fully_available_date
                FROM fundamental_monthly_revenues
                GROUP BY period
            )
            SELECT
                COUNT(*) AS count,
                MIN(period) AS min_period,
                MAX(period) AS max_period,
                MAX(as_of_date) AS max_as_of_date,
                COUNT(DISTINCT stock_code) AS stock_count,
                COUNT(DISTINCT period) AS period_count,
                (SELECT MAX(period) FROM period_availability WHERE fully_available_date <= ?) AS latest_available_period,
                (SELECT MAX(fully_available_date) FROM period_availability WHERE fully_available_date <= ?) AS latest_available_date,
                (SELECT MIN(fully_available_date) FROM period_availability WHERE fully_available_date > ?) AS next_available_date,
                (SELECT COUNT(*) FROM period_availability WHERE fully_available_date > ?) AS pending_period_count
            FROM fundamental_monthly_revenues;
            """,
            (today ,today ,today ,today ),
        )
        if df .empty :
            return {'latest_date':None ,'total_records':0 ,'status':'empty'}

        row =df .iloc [0 ]
        count =int (row ['count']or 0 )
        payload = {
        'latest_date':row ['max_as_of_date']if count else None ,
        'latest_period':row ['max_period']if count else None ,
        'earliest_date':row ['min_period']if count else None ,
        'total_records':count ,
        'stock_count':int (row ['stock_count']or 0 ),
        'period_count':int (row ['period_count']or 0 ),
        'latest_available_period':row ['latest_available_period']if count else None ,
        'latest_available_date':row ['latest_available_date']if count else None ,
        'next_available_date':row ['next_available_date']if count else None ,
        'pending_period_count':int (row ['pending_period_count']or 0 ),
        'status':'ok'if count >0 else 'empty',
        }
        expected_period = expected_period_for_date(today)
        if expected_period:
            payload['expected_latest_period'] = expected_period
        # Snapshot 是數值候選，不是正式 availability 證據；只在唯讀狀態
        # 中揭露較新的候選期別，避免使用者把「已抓到」誤認成「已套用」。
        candidate_path = (
            snapshot_candidate_path
            if snapshot_candidate_path is not None
            else select_snapshot(
                config.output_root / 'monthly_revenue_mops_snapshots'
            )
        )
        if candidate_path is not None:
            payload['candidate_snapshot_file'] = str(candidate_path)
            try:
                candidate_exists = candidate_path.is_file() and not candidate_path.is_symlink()
            except OSError:
                candidate_exists = False
            if not candidate_exists:
                if snapshot_candidate_path is not None:
                    payload['candidate_snapshot_status'] = 'missing'
                    payload['candidate_snapshot_diagnostic'] = (
                        f'明確月營收 snapshot 候選不存在：{candidate_path}'
                    )
                    payload['warnings'] = [
                        '明確月營收 snapshot 候選不存在；未改用其他 snapshot'
                    ]
            else:
                candidate = inspect_snapshot(candidate_path)
                payload['candidate_snapshot_status'] = (
                    'ready' if candidate.is_named_snapshot else 'invalid'
                )
                if candidate.latest_period:
                    payload['candidate_latest_period'] = candidate.latest_period
                    payload['candidate_fetch_date'] = candidate.fetch_date
                    imported_period = str(payload.get('latest_period') or '')
                    if not imported_period or candidate.latest_period > imported_period:
                        payload['status'] = 'candidate_available'
                        payload['warnings'] = [
                            '已有較新的 MOPS 月營收數值候選；尚未完成 availability dry-run／正式套用'
                        ]
                elif snapshot_candidate_path is not None:
                    payload['candidate_snapshot_diagnostic'] = (
                        '明確月營收 snapshot 候選檔名不符合受控命名規則'
                    )
                    payload['warnings'] = [
                        '明確月營收 snapshot 候選無法解析；未改用其他 snapshot'
                    ]
        availability_candidate_path = availability_candidate_path
        if availability_candidate_path is not None:
            availability_candidate = inspect_availability(
                availability_candidate_path,
                target_file=config.monthly_revenue_availability_file,
            )
            payload.update(
                {
                    'availability_candidate_file': str(availability_candidate.path),
                    'availability_candidate_status': availability_candidate.status,
                    'availability_candidate_row_count': availability_candidate.row_count,
                    'availability_candidate_latest_period': availability_candidate.latest_period,
                    'availability_candidate_latest_available_date': (
                        availability_candidate.latest_available_date
                    ),
                    'availability_candidate_source_versions': list(
                        availability_candidate.source_versions
                    ),
                    'availability_candidate_diagnostic_count': (
                        availability_candidate.diagnostic_count
                    ),
                    'availability_candidate_added_count': availability_candidate.added_count,
                    'availability_candidate_unchanged_count': (
                        availability_candidate.unchanged_count
                    ),
                    'availability_candidate_conflict_count': (
                        availability_candidate.conflict_count
                    ),
                }
            )
            if availability_candidate.diagnostics:
                payload['availability_candidate_diagnostics'] = list(
                    availability_candidate.diagnostics
                )
            candidate_period = availability_candidate.latest_period
            imported_period = str(payload.get('latest_period') or '')
            if candidate_period and (
                not imported_period or candidate_period > imported_period
            ):
                payload['status'] = 'candidate_available'
                raw_warnings = payload.get('warnings')
                warnings = list(raw_warnings) if isinstance(raw_warnings, list) else []
                if availability_candidate.status == 'ready_for_merge':
                    warnings.append(
                        '已有較新的公告日／可得日 mapping 候選；尚未合併到正式 mapping'
                    )
                elif availability_candidate.status == 'conflict':
                    warnings.append(
                        '公告日／可得日 mapping 候選與正式 mapping 有衝突；未自動覆蓋'
                    )
                elif availability_candidate.status == 'merge_blocked':
                    warnings.append(
                        '公告日／可得日 mapping 候選的 merge preview 受阻；未自動套用'
                    )
                elif availability_candidate.status in {'invalid', 'error'}:
                    warnings.append(
                        '公告日／可得日 mapping 候選驗證未完成；未自動套用'
                    )
                payload['warnings'] = list(
                    dict.fromkeys(str(item) for item in warnings if str(item).strip())
                )
        imported_period = str(payload.get('latest_period') or '').strip()
        expected_period = str(payload.get('expected_latest_period') or '').strip()
        if (
            expected_period
            and imported_period
            and imported_period < expected_period
            and payload.get('status') != 'candidate_available'
        ):
            payload['freshness_status'] = 'lagging'
            raw_warnings = payload.get('warnings')
            warnings = list(raw_warnings) if isinstance(raw_warnings, list) else []
            warnings.append(
                f'正式月營收落後通常公告節奏：目前 {imported_period}，預期至少 {expected_period}'
            )
            payload['warnings'] = list(
                dict.fromkeys(str(item) for item in warnings if str(item).strip())
            )
        from contextlib import closing
        import sqlite3
        formal_path = getattr(config, "db_file", None)
        if formal_path and Path(formal_path).is_file():
            with closing(sqlite3.connect(Path(formal_path).resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                exists = conn.execute("SELECT 1 FROM sqlite_master WHERE name='fundamental_current_observations'").fetchone()
                if exists:
                    current = conn.execute("SELECT MAX(period), MAX(as_of_date), COUNT(*), MAX(observed_at) FROM fundamental_current_observations WHERE kind='monthly_revenue' AND julianday(observed_at)<=julianday('now')").fetchone()
                    if current and current[0]:
                        payload.update(
                            pit_latest_period=payload.get('latest_period'),
                            current_observed_period=current[0], latest_period=current[0], latest_date=current[1],
                            current_observed_records=int(current[2]), current_observed_at=current[3],
                            status='partial',
                        )
                        payload['warnings'] = [
                            f"目前可查月營收已到 {current[0]}；此期公告中／覆蓋待核對，沒有公告的公司不補零。",
                            f"歷史 PIT 證據仍到 {payload['pit_latest_period']}；現況快照不冒充歷史公告。",
                        ]
        return annotate(payload, db)
    except Exception as e :
        import logging
        logging .getLogger ("app_module.update_service" ).warning (f"[UpdateService] 從 SQLite 取得月營收狀態失敗: {e}")
        return {'latest_date':None ,'total_records':0 ,'status':f'error: {e}'}
