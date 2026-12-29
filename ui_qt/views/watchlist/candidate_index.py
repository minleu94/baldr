"""以原模型列建立自選清單搜尋與來源辨識索引。"""

import math

from app_module.daily_market_research_bookmark import DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE
from app_module.daily_market_technical_universe_v4_bookmark import DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE
from app_module.daily_market_technical_official_disposition_bookmark_v1 import DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE
from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE
from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE
from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2
from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3
from app_module.watchlist_review_state import WatchlistReviewSourceIdentity


def build_candidate_row_index(model, verify_fn, has_bookmark):
    row_count = model.rowCount()
    if row_count <= 0:
        return []

    col_reader = getattr(model, "column_values", None)
    if callable(col_reader):
        codes = col_reader("證券代號")
        names = col_reader("證券名稱")
        sources = col_reader("source")
        source_labels = col_reader("來源")
        identities = col_reader("review_source_identity")
        source_ids = col_reader("source_id")
        bookmarks = col_reader("research_bookmark")
    else:
        df = model.getDataFrame()
        codes = df["證券代號"].tolist() if "證券代號" in df.columns else []
        names = df["證券名稱"].tolist() if "證券名稱" in df.columns else []
        sources = df["source"].tolist() if "source" in df.columns else []
        source_labels = df["來源"].tolist() if "來源" in df.columns else []
        identities = df["review_source_identity"].tolist() if "review_source_identity" in df.columns else []
        source_ids = df["source_id"].tolist() if "source_id" in df.columns else []
        bookmarks = df["research_bookmark"].tolist() if "research_bookmark" in df.columns else []

    declared_sources = {
        DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE,
        DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE,
        DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE,
        DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE,
        DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
        DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
        DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
        "technical_official_disposition_composite_research_bookmark",
        "technical_official_disposition_composite_research_bookmark_v2",
    }
    has_bookmarks_col = len(bookmarks) == row_count
    has_source_ids_col = len(source_ids) == row_count
    has_identities_col = len(identities) == row_count
    has_sources_col = len(sources) == row_count
    has_source_labels_col = len(source_labels) == row_count
    has_names_col = len(names) == row_count
    has_codes_col = len(codes) == row_count

    entries: list[tuple[str, str, str, str, str, object, bool, bool]] = []
    for idx in range(row_count):
        raw_code = codes[idx] if has_codes_col else ""
        code = "" if raw_code is None or (isinstance(raw_code, float) and math.isnan(raw_code)) else str(raw_code).strip()
        code_cf = code.casefold()
        raw_name = names[idx] if has_names_col else ""
        name_cf = "" if raw_name is None or (isinstance(raw_name, float) and math.isnan(raw_name)) else str(raw_name).strip().casefold()
        raw_source = sources[idx] if has_sources_col else ""
        source_str = "" if raw_source is None or (isinstance(raw_source, float) and math.isnan(raw_source)) else str(raw_source).strip()
        raw_source_label = source_labels[idx] if has_source_labels_col else ""
        source_label = "" if raw_source_label is None or (isinstance(raw_source_label, float) and math.isnan(raw_source_label)) else str(raw_source_label).strip()
        raw_identity = identities[idx] if has_identities_col else None
        identity = raw_identity if isinstance(raw_identity, WatchlistReviewSourceIdentity) else None
        raw_sid = source_ids[idx] if has_source_ids_col else ""
        source_id = "" if raw_sid is None or (isinstance(raw_sid, float) and math.isnan(raw_sid)) else str(raw_sid).strip()
        payload = bookmarks[idx] if has_bookmarks_col else None
        bm_verified = verify_fn(code, source_str, source_id, payload) if payload is not None else False
        bm_declared = bool(
            (payload is not None and has_bookmark(payload))
            or (source_str or source_label) in declared_sources
        )
        entries.append(
            (code, code_cf, name_cf, source_str, source_label, identity, bm_verified, bm_declared)
        )
    return entries
