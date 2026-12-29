"""候選表欄寬採樣；避免對整張大型表執行自動測寬。"""

import math


def fit_watchlist_columns(table, model, visible_schema, clamp_columns):
    tbl_header = table.horizontalHeader()
    if tbl_header is not None:
        cell_fm = table.fontMetrics()
        hdr_fm = tbl_header.fontMetrics()
        sample_limit = min(50, model.rowCount())
        for col_idx, col_name in enumerate(visible_schema):
            max_w = hdr_fm.horizontalAdvance(str(col_name)) + 28
            col_vals = model.column_values(col_name)
            for sample_val in col_vals[:sample_limit]:
                if sample_val is None or (isinstance(sample_val, float) and math.isnan(sample_val)):
                    continue
                text = str(sample_val)
                if len(text) > 40:
                    text = text[:40]
                w = cell_fm.horizontalAdvance(text) + 24
                if w > max_w:
                    max_w = w
            tbl_header.resizeSection(col_idx, max_w)
    clamp_columns(table)
    if tbl_header is not None:
        min_widths = {
            "證券代號": 80,
            "證券名稱": 108,
            "加入時間": 138,
            "來源": 132,
            "推薦來源": 140,
            "每日研究收藏": 116,
        }
        for col_idx, col_name in enumerate(visible_schema):
            min_w = min_widths.get(str(col_name))
            if min_w is not None and tbl_header.sectionSize(col_idx) < min_w:
                tbl_header.resizeSection(col_idx, min_w)
