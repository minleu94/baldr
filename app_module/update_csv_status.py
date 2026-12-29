"""更新頁的唯讀 CSV 日期與筆數摘要。"""

from pathlib import Path
from typing import Any, Dict


def _tail_csv_date_summary (path :Path ,date_column :str ,tail_rows :int =300 )->Dict [str ,Any ]:
    """只讀取 CSV 尾端少量日期欄位，供 overview 使用"""
    from collections import deque
    import csv
    import pandas as pd

    latest_date =None
    if not path .exists ():
        return {'latest_date':None }

    tail :deque [str ]=deque (maxlen =tail_rows )
    try :
        with open (path ,'r',encoding ='utf-8-sig',newline ='')as f :
            reader =csv .reader (f )
            header =next (reader ,None )
            if not header or date_column not in header :
                return {'latest_date':None }
            date_idx =header .index (date_column )
            for row in reader :
                if len (row )>date_idx and row [date_idx ]:
                    tail .append (row [date_idx ])
        dates =[date for date in tail if date and date !='nan']
        if dates :
            parsed =pd .to_datetime (dates ,errors ='coerce')
            parsed =parsed [pd .notna (parsed )]
            if len (parsed )>0 :
                latest_date =parsed .max ().strftime ('%Y-%m-%d')
            else :
                latest_date =max (dates )
        return {'latest_date':latest_date }
    except Exception :
        return {'latest_date':None }


def _summarize_csv_file (path :Path ,date_column :str ,tail_rows :int =5000 )->Dict [str ,Any ]:
    """以低記憶體方式取得 CSV 行數與尾端日期摘要"""
    from collections import deque
    import csv
    import pandas as pd

    summary ={
    'total_records':0 ,
    'start_date':None ,
    'latest_date':None ,
    }
    if not path .exists ():
        return summary

    tail :deque [str ]=deque (maxlen =tail_rows )
    total_records =0
    start_date =None
    latest_date =None
    try :
        with open (path ,'r',encoding ='utf-8-sig',newline ='')as f :
            reader =csv .reader (f )
            header =next (reader ,None )
            if not header or date_column not in header :
                return {
                'total_records':0 ,
                'start_date':None ,
                'latest_date':None ,
                }
            date_idx =header .index (date_column )
            for row in reader :
                total_records +=1
                if len (row )>date_idx and row [date_idx ]:
                    if start_date is None :
                        start_date =row [date_idx ]
                    tail .append (row [date_idx ])

        dates =[date for date in tail if date and date !='nan']
        if dates :
            parsed =pd .to_datetime (dates ,errors ='coerce')
            parsed =parsed [pd .notna (parsed )]
            if len (parsed )>0 :
                latest_date =parsed .max ().strftime ('%Y-%m-%d')
                if start_date :
                    start =pd .to_datetime (start_date ,errors ='coerce')
                    if pd .notna (start ):
                        start_date =start .strftime ('%Y-%m-%d')
            else :
                latest_date =max (dates )
        return {
        'total_records':total_records ,
        'start_date':start_date ,
        'latest_date':latest_date ,
        }
    except Exception :
        return summary
