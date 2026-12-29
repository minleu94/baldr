"""券商分點與技術指標的唯讀 SQLite 狀態摘要。"""

from typing import Any, Dict


def broker_status_from_sqlite(*, database_exists, unavailable_status, status_manager, first_column, quote_identifier, annotate) -> Dict[str, Any]:
    """從 SQLite 資料庫極速獲取券商分點的狀態"""
    if not database_exists():
        return unavailable_status()
    try :
        db =status_manager ()

        columns =db .get_table_columns ("broker_flows")
        has_observed_cols ="lots_observed"in columns and "amount_observed"in columns
        date_column =first_column (columns ,['日期','日期','date','Date'])
        broker_column =first_column (
        columns ,
        ['分點名稱','分點名稱','branch_display_name','branch_name'],
        )
        date_sql =quote_identifier (date_column )if date_column else "NULL"
        broker_sql =quote_identifier (broker_column )if broker_column else "NULL"

        if has_observed_cols :
            query =f"""
                SELECT
                    COUNT(*) as count,
                    MAX({date_sql}) as max_date,
                    COUNT(DISTINCT {broker_sql}) as broker_count,
                    MIN({date_sql}) as min_date,
                    COUNT(DISTINCT {date_sql}) as date_count,
                    SUM(CASE WHEN lots_observed = 1 AND amount_observed = 1 THEN 1 ELSE 0 END) as dual_cnt,
                    SUM(CASE WHEN lots_observed = 1 AND (amount_observed = 0 OR amount_observed IS NULL) THEN 1 ELSE 0 END) as e_only_cnt,
                    SUM(CASE WHEN (lots_observed = 0 OR lots_observed IS NULL) AND amount_observed = 1 THEN 1 ELSE 0 END) as b_only_cnt
                FROM broker_flows;
            """
        else :
            query =f"""
                SELECT
                    COUNT(*) as count,
                    MAX({date_sql}) as max_date,
                    COUNT(DISTINCT {broker_sql}) as broker_count,
                    MIN({date_sql}) as min_date,
                    COUNT(DISTINCT {date_sql}) as date_count
                FROM broker_flows;
            """

        df =db .execute_query (query )
        if not df .empty :
            cnt =int (df .iloc [0 ]['count']or 0 )
            max_d =df .iloc [0 ]['max_date']
            min_d =df .iloc [0 ]['min_date']
            broker_cnt =int (df .iloc [0 ]['broker_count']or 0 )
            date_cnt =int (df .iloc [0 ]['date_count']or 0 )

            if has_observed_cols :
                dual_cnt =int (df .iloc [0 ]['dual_cnt']or 0 )
                e_only_cnt =int (df .iloc [0 ]['e_only_cnt']or 0 )
                b_only_cnt =int (df .iloc [0 ]['b_only_cnt']or 0 )
            else :
                dual_cnt =0
                e_only_cnt =0
                b_only_cnt =cnt

            def fmt_d (d ):
                if not d :return None
                d_str =str (d )
                return f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"if len (d_str )==8 else d_str

            return annotate({
            'latest_date':fmt_d (max_d ),
            'total_records':cnt ,
            'broker_count':broker_cnt ,
            'date_count':date_cnt ,
            'e_only_count':e_only_cnt ,
            'b_only_count':b_only_cnt ,
            'dual_count':dual_cnt ,
            'date_range':{'start_date':fmt_d (min_d ),'end_date':fmt_d (max_d )},
            'status':'ok'if cnt >0 else 'empty'
            }, db)
        return annotate(
            {'latest_date':None ,'total_records':0 ,'broker_count':0 ,'date_count':0 ,'status':'empty'},
            db,
        )
    except Exception as e :
        import logging
        logging .getLogger ("app_module.update_service" ).warning (f"[UpdateService] 從 SQLite 獲取券商分點狀態失敗: {e}")
        return {'latest_date':None ,'total_records':0 ,'broker_count':0 ,'date_count':0 ,'status':f'error: {e}'}


def technical_status_from_sqlite(*, database_exists, unavailable_status, status_manager, first_column, quote_identifier, annotate) -> Dict[str, Any]:
    """從 SQLite 資料庫極速獲取技術指標的狀態"""
    if not database_exists():
        return unavailable_status()
    try :
        db =status_manager ()
        columns =db .get_table_columns ("technical_indicators")
        date_column =first_column (columns ,['日期','日期','date','Date'])
        stock_column =first_column (
        columns ,
        ['證券代號','證券代號','股票代號','stock_id','stock_code'],
        )
        date_sql =quote_identifier (date_column )if date_column else "NULL"
        stock_sql =quote_identifier (stock_column )if stock_column else "NULL"
        if date_column :
            valid_date_filter =(
            f"{date_sql} IS NOT NULL "
            f"AND lower(CAST({date_sql} AS TEXT)) NOT IN ('', 'nan', 'nat', 'none') "
            f"AND (CAST({date_sql} AS TEXT) GLOB '[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]' "
            f"OR CAST({date_sql} AS TEXT) GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')"
            )
            df =db .execute_query (f"""
                SELECT
                    COUNT(*) as count,
                    (SELECT MAX({date_sql}) FROM technical_indicators WHERE {valid_date_filter}) as max_date,
                    COUNT(DISTINCT {stock_sql}) as stock_count,
                    (SELECT MIN({date_sql}) FROM technical_indicators WHERE {valid_date_filter}) as min_date
                FROM technical_indicators;
            """)
        else :
            df =db .execute_query (f"""
                SELECT
                    COUNT(*) as count,
                    NULL as max_date,
                    COUNT(DISTINCT {stock_sql}) as stock_count,
                    NULL as min_date
                FROM technical_indicators;
            """)
        if not df .empty :
            cnt =int (df .iloc [0 ]['count'])
            max_d =df .iloc [0 ]['max_date']
            min_d =df .iloc [0 ]['min_date']
            stock_cnt =int (df .iloc [0 ]['stock_count'])

            def fmt_d (d ):
                if not d :return None
                d_str =str (d )
                return f"{d_str[:4]}-{d_str[4:6]}-{d_str[6:]}"if len (d_str )==8 else d_str

            return annotate({
            'latest_date':fmt_d (max_d ),
            'total_records':cnt ,
            'file_count':stock_cnt ,
            'date_range':{'start_date':fmt_d (min_d ),'end_date':fmt_d (max_d )},
            'status':'ok'if cnt >0 else 'empty'
            }, db)
        return annotate(
            {'latest_date':None ,'total_records':0 ,'file_count':0 ,'status':'empty'}, db
        )
    except Exception as e :
        import logging
        logging .getLogger ("app_module.update_service" ).warning (f"[UpdateService] 從 SQLite 獲取技術指標狀態失敗: {e}")
        return {'latest_date':None ,'total_records':0 ,'file_count':0 ,'status':f'error: {e}'}
