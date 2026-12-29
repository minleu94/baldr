"""券商分點重複紀錄的互補資料合併及衝突檢查。"""

from typing import Any


def deduplicate_and_merge_broker_flows (df :Any )->Any :
    import pandas as pd # type: ignore[import-untyped]

    if df .empty :
        return df

    key_cols =['分點名稱','證券代號','日期']
    if 'trade_type'in df .columns :
        key_cols .append ('trade_type')
    dup_mask =df .duplicated (subset =key_cols ,keep =False )
    if not dup_mask .any ():
        return df

        # 如果 df 中缺少 lots_observed/amount_observed 欄位，自動為其動態推導
    df =df .copy ()
    if 'lots_observed'not in df .columns :
        if 'buy_lots'in df .columns :
            df ['lots_observed']=df ['buy_lots'].notna ()
        elif '買進張數'in df .columns :
            has_amt ='買進金額千元'in df .columns
            amt_zero_or_nan =(df ['買進金額千元'].isna ()|(df ['買進金額千元']==0 ))if has_amt else True
            df ['lots_observed']=df ['買進張數'].notna ()&((df ['買進張數']!=0 )|(df .get ('賣出張數',0 )!=0 )|amt_zero_or_nan )
        elif '買進股數'in df .columns :
            has_amt ='買進金額千元'in df .columns
            amt_zero_or_nan =(df ['買進金額千元'].isna ()|(df ['買進金額千元']==0 ))if has_amt else True
            df ['lots_observed']=df ['買進股數'].notna ()&((df ['買進股數']!=0 )|(df .get ('賣出股數',0 )!=0 )|amt_zero_or_nan )
        else :
            df ['lots_observed']=False

    if 'amount_observed'not in df .columns :
        if 'buy_amount_k_twd'in df .columns :
            df ['amount_observed']=df ['buy_amount_k_twd'].notna ()
        elif '買進金額千元'in df .columns :
            has_lots ='買進張數'in df .columns
            lots_zero_or_nan =(df ['買進張數'].isna ()|(df ['買進張數']==0 ))if has_lots else True
            has_vol ='買進股數'in df .columns
            vol_zero_or_nan =(df ['買進股數'].isna ()|(df ['買進股數']==0 ))if has_vol else True
            df ['amount_observed']=df ['買進金額千元'].notna ()&((df ['買進金額千元']!=0 )|(df .get ('賣出金額千元',0 )!=0 )|(lots_zero_or_nan &vol_zero_or_nan ))
        else :
            df ['amount_observed']=False

    df_clean =df [~dup_mask ]
    df_dup =df [dup_mask ]

    resolved_rows =[]
    numeric_cols =[
    '買進股數','賣出股數','買賣超股數',
    '買進金額千元','賣出金額千元','買賣超金額千元'
    ]

    grouped =df_dup .groupby (key_cols ,as_index =False, dropna=False )
    for key_vals ,group in grouped :
        name_series =group ['證券名稱'].dropna ()
        name_series =name_series [name_series .astype (str ).str .strip ()!='']
        stock_name =name_series .iloc [0 ]if not name_series .empty else ''

        resolved_row ={
        '分點名稱':key_vals [0 ],
        '證券代號':key_vals [1 ],
        '日期':key_vals [2 ],
        '證券名稱':stock_name
        }
        if 'trade_type'in key_cols :
            resolved_row ['trade_type']=key_vals [3 ]

            # 1. 識別與合併 metadata 欄位
        metadata_cols =['lots_observed','amount_observed','lots_rank','amount_rank']
        if 'trade_type'not in key_cols :
            metadata_cols .insert (0 ,'trade_type')
        for m_col in metadata_cols :
            if m_col in group .columns :
                vals =group [m_col ].dropna ()
                if not vals .empty :
                    if m_col in ['lots_observed','amount_observed']:
                        resolved_row [m_col ]=bool (vals .any ())
                    elif m_col =='trade_type':
                        unique_values =vals .astype (str ).unique ()
                        if len (unique_values )>1 :
                            raise ValueError (
                            f"唯一鍵衝突於 {key_cols}={key_vals}, trade_type 存在衝突: {unique_values.tolist()}"
                            )
                        resolved_row [m_col ]=unique_values [0 ]
                    else :
                        resolved_row [m_col ]=vals .iloc [0 ]
                else :
                    resolved_row [m_col ]=False if m_col in ['lots_observed','amount_observed']else None
            else :
                resolved_row [m_col ]=False if m_col in ['lots_observed','amount_observed']else None

                # 2. 根據 observed 狀態合併數值
        for col in numeric_cols :
            if col in group .columns :
                is_lots_col =col in ['買進股數','賣出股數','買賣超股數']
                is_observed =resolved_row ['lots_observed']if is_lots_col else resolved_row ['amount_observed']

                if not is_observed :
                    resolved_row [col ]=None
                else :
                    vals =group [col ].dropna ()
                    non_zeros =vals [vals !=0 ].unique ()
                    if len (non_zeros )>1 :
                        raise ValueError (
                        f"唯一鍵衝突於 {key_cols}={key_vals}, 欄位 '{col}' 存在衝突的非零數值: {non_zeros.tolist()}"
                        )
                    elif len (non_zeros )==1 :
                        resolved_row [col ]=int (non_zeros [0 ])
                    else :
                        resolved_row [col ]=0
            else :
                resolved_row [col ]=None

        resolved_rows .append (resolved_row )

    df_resolved =pd .DataFrame (resolved_rows )
    # 確保 df_resolved 擁有正確的 columns 及 Nullable Int64 型態
    for col in numeric_cols :
        if col in df .columns :
            df_resolved [col ]=pd .to_numeric (df_resolved [col ],errors ='coerce').astype ('Int64')
    for col in metadata_cols :
        if col in df .columns :
            if col in ['lots_observed','amount_observed']:
                df_resolved [col ]=df_resolved [col ].astype (bool )
            elif col =='trade_type':
                df_resolved [col ]=df_resolved [col ].astype ('string')
            else :
                df_resolved [col ]=pd .to_numeric (df_resolved [col ],errors ='coerce').astype ('Int64')

    df_resolved =df_resolved .reindex (columns =df .columns )
    return pd .concat ([df_clean ,df_resolved ],ignore_index =True )
