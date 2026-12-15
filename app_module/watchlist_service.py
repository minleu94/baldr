"""
觀察清單服務 (Watchlist Service)
管理跨 Tab 共用的股票觀察清單
"""

import json
import csv
import logging
import hashlib
import os
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, List, Dict, Optional, Set, Literal, Mapping, Callable, TYPE_CHECKING, Union

if TYPE_CHECKING:
    from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
    )
    from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
        DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
    )
from datetime import date, datetime
from contextlib import closing
import sqlite3
from uuid import uuid4
import pandas as pd
from data_module.watchlist_repository import WatchlistRepository
from data_module.watchlist_migration import migrate_watchlist_copy
from app_module.watchlist_cow_activation import (
    cow_activation_marker_path,
    resolve_watchlist_sqlite_activation,
    watchlist_cow_activation_source_candidates,
    watchlist_service_writer_guard,
)
from app_module.dtos.decision_continuity_dtos import DecisionIdentity
from dataclasses import dataclass, asdict, field, replace
from app_module.daily_market_research_bookmark import (
    DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE,
    ORIGINAL_STOCK_RANKING_BOOKMARK_SOURCE,
    DailyMarketResearchBookmark,
    DailyMarketResearchBookmarkError,
    DailyMarketResearchBookmarkMutationResult,
    DailyMarketResearchBookmarkRestoreToken,
    OriginalStockRankingBookmark,
    decode_daily_market_research_bookmark as _decode_legacy_research_bookmark,
)
from app_module.daily_market_technical_universe_v4_bookmark import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA,
    DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE,
    DailyMarketTechnicalUniverseV4Bookmark,
    DailyMarketTechnicalUniverseV4BookmarkError,
)
from app_module.daily_market_technical_universe_price_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_UNIVERSE_PRICE_BOOKMARK_V1_SCHEMA,
    DailyMarketTechnicalUniversePriceBookmarkV1,
    DailyMarketTechnicalUniversePriceBookmarkV1Error,
)
from app_module.recommendation.personal_h20_research_bookmark import (
    PERSONAL_H20_RESEARCH_BOOKMARK_SCHEMA,
    PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE,
    PersonalH20ResearchBookmark,
    PersonalH20ResearchBookmarkError,
    PersonalH20ResearchBookmarkState,
    read_personal_h20_research_bookmark,
)
from app_module.research_session.session_dtos import ResearchStockContextDTO
from app_module.daily_market_technical_official_disposition_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE,
    DailyMarketTechnicalOfficialDispositionBookmarkV1,
    canonical_daily_market_technical_official_disposition_bookmark_json_v1,
)
from app_module.original_stock_ranking import OriginalStockRankingError
from app_module.daily_market_technical_official_disposition_revenue_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V1,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
    DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1,
    DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1Error,
)
from app_module.daily_market_technical_official_disposition_revenue_bookmark_v2 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V2,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
    DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2,
)
from app_module.daily_market_technical_official_disposition_revenue_archived_bookmark_v3 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SCHEMA_V3,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
    DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3,
)
from app_module.daily_market_technical_official_disposition_ma_bookmark_v1 import (
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_BOOKMARK_V1_SCHEMA,
    DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE,
    DailyMarketTechnicalOfficialDispositionMaBookmarkV1,
    DailyMarketTechnicalOfficialDispositionMaBookmarkV1Error,
)
from app_module.watchlist_review_state import (
    WatchlistReviewSnapshot, WatchlistReviewSnapshotRow,
    WatchlistReviewSourceIdentity, WatchlistReviewState, WatchlistReviewStateError,
    WatchlistSavedChange, ReviewState, REVIEW_EXTENSION, read_review_state,
    review_source_identity, review_status_from_extension, with_review_state,
    compare_saved_items,
)


TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE = "technical_universe_price_research_bookmark"
COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1 = (
    "daily-market-technical-official-disposition-composite-view-state.v1"
)
COMPOSITE_VIEW_BOOKMARK_SOURCE = (
    "technical_official_disposition_composite_research_bookmark"
)
COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2 = (
    "daily-market-technical-official-disposition-composite-view-state.v2"
)
COMPOSITE_VIEW_BOOKMARK_SOURCE_V2 = (
    "technical_official_disposition_composite_research_bookmark_v2"
)


_RESEARCH_BOOKMARK_SOURCES = frozenset(
    {DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE, ORIGINAL_STOCK_RANKING_BOOKMARK_SOURCE,
     DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE,
     DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE,
     DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE,
     DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE,
     DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2,
     DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3,
     PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE, TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE,
     COMPOSITE_VIEW_BOOKMARK_SOURCE, COMPOSITE_VIEW_BOOKMARK_SOURCE_V2}
)


def decode_daily_market_research_bookmark(
    value: Any,
) -> "DailyMarketResearchBookmark | OriginalStockRankingBookmark | DailyMarketTechnicalUniverseV4Bookmark | DailyMarketTechnicalOfficialDispositionBookmarkV1 | DailyMarketTechnicalOfficialDispositionMaBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2 | DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3 | PersonalH20ResearchBookmark | DailyMarketTechnicalUniversePriceBookmarkV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2":
    """依固定 schema 分派；複合收藏保留專用 typed reopen 路由。"""
    if isinstance(value, Mapping) and value.get("schema_version") == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SCHEMA_V3:
        try:
            return DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3.from_dict(value)
        except (TypeError, ValueError) as exc:
            code = str(getattr(exc, "code", "revenue_archived_bookmark_v3_invalid") or "revenue_archived_bookmark_v3_invalid")
            raise DailyMarketResearchBookmarkError(code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V2:
        try:
            return DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2.from_dict(value)
        except (TypeError, ValueError) as exc:
            raise DailyMarketResearchBookmarkError(str(getattr(exc, "code", "revenue_bookmark_v2_invalid")), str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
        )
        try:
            return DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2.from_dict(
                dict(value)
            )
        except (TypeError, ValueError) as exc:
            code = str(getattr(exc, "code", "composite_bookmark_v2_invalid") or "composite_bookmark_v2_invalid")
            raise DailyMarketResearchBookmarkError(code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
        )
        try:
            return DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1.from_dict(
                dict(value)
            )
        except (TypeError, ValueError) as exc:
            code = str(getattr(exc, "code", "composite_bookmark_invalid") or "composite_bookmark_invalid")
            raise DailyMarketResearchBookmarkError(code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V1:
        try:
            return DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1.from_dict(value)
        except DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1Error as exc:
            raise DailyMarketResearchBookmarkError(exc.code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_BOOKMARK_V1_SCHEMA:
        try:
            return DailyMarketTechnicalOfficialDispositionMaBookmarkV1.from_dict(dict(value))
        except DailyMarketTechnicalOfficialDispositionMaBookmarkV1Error as exc:
            raise DailyMarketResearchBookmarkError(exc.code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == DAILY_MARKET_TECHNICAL_UNIVERSE_PRICE_BOOKMARK_V1_SCHEMA:
        try:
            return DailyMarketTechnicalUniversePriceBookmarkV1.from_dict(value)
        except DailyMarketTechnicalUniversePriceBookmarkV1Error as exc:
            raise DailyMarketResearchBookmarkError(exc.code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == "daily-market-technical-official-disposition-bookmark.v1":
        try:
            return DailyMarketTechnicalOfficialDispositionBookmarkV1.from_json(
                canonical_daily_market_technical_official_disposition_bookmark_json_v1(dict(value))
            )
        except (TypeError, ValueError) as exc:
            raise DailyMarketResearchBookmarkError("technical_official_bookmark_invalid", str(exc)) from exc
    if isinstance(value, dict) and value.get("schema_version") == DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SCHEMA:
        try:
            return DailyMarketTechnicalUniverseV4Bookmark.from_dict(value)
        except DailyMarketTechnicalUniverseV4BookmarkError as exc:
            raise DailyMarketResearchBookmarkError(exc.code, str(exc)) from exc
    if isinstance(value, Mapping) and value.get("schema_version") == PERSONAL_H20_RESEARCH_BOOKMARK_SCHEMA:
        try:
            return PersonalH20ResearchBookmark.from_dict(value)
        except PersonalH20ResearchBookmarkError as exc:
            raise DailyMarketResearchBookmarkError(exc.code, str(exc)) from exc
    return _decode_legacy_research_bookmark(value)


def _bookmark_payload_id(value: Any) -> Any:
    if not isinstance(value, dict):
        return None
    if value.get("schema_version") == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
        return value.get("view_bookmark_identity_sha256")
    if value.get("schema_version") == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
        return value.get("envelope_identity_sha256")
    if "bookmark_identity_sha256" in value:
        return value.get("bookmark_identity_sha256")
    return value.get("bookmark_id")


def _bookmark_source(bookmark: Any) -> str:
    if getattr(bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
        return COMPOSITE_VIEW_BOOKMARK_SOURCE_V2 if getattr(bookmark, "source", None) == COMPOSITE_VIEW_BOOKMARK_SOURCE_V2 else ""
    if getattr(bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
        return COMPOSITE_VIEW_BOOKMARK_SOURCE if getattr(bookmark, "source", None) == COMPOSITE_VIEW_BOOKMARK_SOURCE else ""
    if type(bookmark) is DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2:
        return DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2
    if type(bookmark) is DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3:
        return DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_ARCHIVED_BOOKMARK_SOURCE_V3
    if isinstance(bookmark, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1):
        return DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE
    if isinstance(bookmark, DailyMarketTechnicalOfficialDispositionMaBookmarkV1):
        return DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE
    if isinstance(bookmark, DailyMarketTechnicalUniversePriceBookmarkV1):
        return TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE
    if isinstance(bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1):
        return DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_RESEARCH_BOOKMARK_SOURCE
    if isinstance(bookmark, PersonalH20ResearchBookmark):
        return PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE
    if isinstance(bookmark, DailyMarketTechnicalUniverseV4Bookmark):
        return DAILY_MARKET_TECHNICAL_UNIVERSE_V4_BOOKMARK_SOURCE
    if isinstance(bookmark, OriginalStockRankingBookmark):
        return ORIGINAL_STOCK_RANKING_BOOKMARK_SOURCE
    return DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE


def _bookmark_item_name(bookmark: Any) -> str:
    """沒有獨立名稱的 typed 收藏以股票代碼作清單標籤。"""
    if getattr(bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
        stock_code = getattr(bookmark, "stock_code", None)
        if type(stock_code) is str and stock_code:
            return stock_code
        raise ValueError("V2 複合收藏缺少精確股票代碼")
    if getattr(bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
        stock_code = getattr(bookmark, "stock_code", None)
        if type(stock_code) is str and stock_code:
            return stock_code
        raise ValueError("複合收藏缺少精確股票代碼")
    if isinstance(bookmark, (DailyMarketTechnicalUniverseV4Bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1, DailyMarketTechnicalOfficialDispositionMaBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3, PersonalH20ResearchBookmark, DailyMarketTechnicalUniversePriceBookmarkV1)):
        return bookmark.stock_code
    return str(bookmark.stock_name)


def _rank_bookmark_error_status(code: str) -> Literal[
    "missing", "unsupported_version", "wrong_hash", "date_mismatch",
    "stock_mismatch", "source_refused",
]:
    normalized = str(code or "").lower()
    if "schema_mismatch" in normalized or "unsupported_version" in normalized:
        return "unsupported_version"
    if "hash" in normalized or "identity_mismatch" in normalized or "query_hash" in normalized:
        return "wrong_hash"
    if "date" in normalized or "parent_mismatch" in normalized:
        return "date_mismatch"
    if "stock" in normalized or "selected_row" in normalized:
        return "stock_mismatch"
    if "missing" in normalized or "not_found" in normalized:
        return "missing"
    return "source_refused"


@dataclass
class WatchlistItem:
    """觀察清單項目"""
    stock_code: str
    stock_name: str
    added_at: str
    source: str  # 'market_watch', 'recommendation', 'manual'
    notes: str = ""
    tags: Optional[List[str]] = None
    source_id: str = ""
    decision_identity: DecisionIdentity = field(default_factory=DecisionIdentity)
    research_bookmark: Any = None
    _storage_extensions: Dict[str, Any] = field(default_factory=dict, repr=False)
    _decision_identity_original: Dict[str, Any] | None = field(default=None, repr=False)
    _decision_identity_initial: Dict[str, Any] = field(default_factory=dict, repr=False)
    _review_source_identity: WatchlistReviewSourceIdentity | None = field(default=None, repr=False)
    
    def __post_init__(self):
        """初始化後處理"""
        if self.tags is None:
            self.tags = []
        self.decision_identity = DecisionIdentity.from_mapping(
            self.decision_identity,
            default_stock_code=str(self.stock_code or ""),
        )
        if not self.added_at:
            self.added_at = datetime.now().isoformat()

    @classmethod
    def from_mapping(cls, data: Dict[str, Any]) -> "WatchlistItem":
        """讀取 legacy／typed item，未知欄位不會破壞舊副本。"""

        stock_code = str(data.get("stock_code", data.get("證券代號", "")) or "").strip()
        source = str(data.get("source", "manual") or "manual")
        if "research_bookmark" in data and source == "manual":
            # 收藏 payload 即使損毀也留在自己的來源命名空間，不會重新解讀為 manual/Advice。
            raw_bookmark = data.get("research_bookmark")
            bookmark_schema = (
                raw_bookmark.get("schema_version")
                if isinstance(raw_bookmark, dict)
                else None
            )
            bookmark_source = (
                raw_bookmark.get("source")
                if isinstance(raw_bookmark, dict)
                else None
            )
            source = (
                COMPOSITE_VIEW_BOOKMARK_SOURCE_V2
                if bookmark_schema == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2
                or bookmark_source == COMPOSITE_VIEW_BOOKMARK_SOURCE_V2
                else COMPOSITE_VIEW_BOOKMARK_SOURCE
                if bookmark_schema == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1
                or bookmark_source == COMPOSITE_VIEW_BOOKMARK_SOURCE
                else ORIGINAL_STOCK_RANKING_BOOKMARK_SOURCE
                if bookmark_schema == "daily-market-research-bookmark.v2"
                else DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2
                if bookmark_schema == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SCHEMA_V2
                or bookmark_source == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE_V2
                else DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE
                if isinstance(bookmark_schema, str)
                and bookmark_schema.startswith("daily-market-technical-official-disposition-revenue-bookmark.")
                or bookmark_source == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_REVENUE_BOOKMARK_SOURCE
                else DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE
                if isinstance(bookmark_schema, str)
                and bookmark_schema.startswith("daily-market-technical-official-disposition-ma-bookmark.")
                or bookmark_source == DAILY_MARKET_TECHNICAL_OFFICIAL_DISPOSITION_MA_RESEARCH_BOOKMARK_SOURCE
                else TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE
                if isinstance(bookmark_schema, str)
                and bookmark_schema.startswith("daily-market-technical-universe-price-bookmark.")
                or bookmark_source == TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE
                else PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE
                if bookmark_schema == PERSONAL_H20_RESEARCH_BOOKMARK_SCHEMA
                or bookmark_source == PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE
                else DAILY_MARKET_RESEARCH_BOOKMARK_SOURCE
            )
        known_fields = {
            "stock_code", "stock_name", "added_at", "source", "notes", "tags",
            "source_id", "decision_identity", "research_bookmark",
        }
        identity_payload = data.get("decision_identity")
        decision_identity = DecisionIdentity.from_mapping(
            data,
            default_stock_code=stock_code,
        )
        try:
            review_identity = review_source_identity(data)
        except (TypeError, ValueError):
            review_identity = None
        return cls(
            stock_code=stock_code,
            stock_name=str(data.get("stock_name", data.get("證券名稱", stock_code)) or stock_code),
            added_at=str(data.get("added_at", "") or ""),
            source=source,
            notes=str(data.get("notes", "") or ""),
            tags=list(data.get("tags", []) or []),
            source_id=str(data.get("source_id", "") or ""),
            decision_identity=decision_identity,
            research_bookmark=data.get("research_bookmark"),
            _storage_extensions={
                key: deepcopy(value) for key, value in data.items() if key not in known_fields
            },
            _decision_identity_original=(
                deepcopy(identity_payload) if isinstance(identity_payload, dict) else None
            ),
            _decision_identity_initial=asdict(decision_identity),
            _review_source_identity=review_identity,
        )

    def to_storage_mapping(self) -> Dict[str, Any]:
        """Serialize known fields while keeping legacy items free of null extensions."""

        payload = deepcopy(self._storage_extensions)
        known_payload = asdict(self)
        known_payload.pop("_storage_extensions", None)
        known_payload.pop("_decision_identity_original", None)
        known_payload.pop("_decision_identity_initial", None)
        known_payload.pop("_review_source_identity", None)
        if self._decision_identity_original is not None:
            identity_payload = deepcopy(self._decision_identity_original)
            typed_identity = known_payload.get("decision_identity", {})
            for key, value in typed_identity.items():
                if key in identity_payload or value != self._decision_identity_initial.get(key):
                    identity_payload[key] = value
            known_payload["decision_identity"] = identity_payload
        if self.research_bookmark is None:
            known_payload.pop("research_bookmark", None)
        payload.update(known_payload)
        return payload


@dataclass
class Watchlist:
    """觀察清單"""
    name: str
    items: List[WatchlistItem]
    created_at: str
    updated_at: str
    description: str = ""
    revision: int | None = None
    _storage_extensions: Dict[str, Any] = field(default_factory=dict, repr=False)
    
    def __post_init__(self):
        """初始化後處理"""
        if not self.created_at:
            self.created_at = datetime.now().isoformat()
        if not self.updated_at:
            self.updated_at = datetime.now().isoformat()


@dataclass(frozen=True)
class WatchlistStorageStatus:
    """觀察清單儲存模式與一次性升級結果。"""

    mode: str
    repository_path: Path
    legacy_path: Path
    upgrade_available: bool
    message: str
    activation_marker_sha256: str | None = None
    activation_source_path: Path | None = None

    @property
    def is_repository(self) -> bool:
        return self.mode == "repository"


@dataclass(frozen=True)
class WatchlistItemRemovalResult:
    """單一觀察清單列的精確移除結果。"""

    status: Literal["removed", "not_found", "ambiguous", "conflict"]
    code: str
    message: str
    stock_code: str
    source_id: str
    expected_source: str
    watchlist_id: str
    revision: int | None = None


@dataclass(frozen=True)
class RankResearchBookmarkReadResult:
    """rank bookmark pinned readback result for UI/report consumers."""

    status: Literal[
        "loaded",
        "missing",
        "unsupported_version",
        "wrong_hash",
        "date_mismatch",
        "stock_mismatch",
        "source_refused",
    ]
    code: str
    message: str
    bookmark_id: str
    source_id: str
    payload_sha256: str = ""
    bookmark: OriginalStockRankingBookmark | None = None
    context: ResearchStockContextDTO | None = None
    row: Mapping[str, Any] | None = None
    watchlist_revision: int | None = None

    @property
    def succeeded(self) -> bool:
        return self.status == "loaded" and self.bookmark is not None and self.context is not None


class WatchlistService:
    """觀察清單服務"""
    
    def __init__(
        self,
        config,
        *,
        repository: WatchlistRepository | None = None,
        storage_status: WatchlistStorageStatus | None = None,
    ):
        """
        初始化觀察清單服務
        
        Args:
            config: TWStockConfig 實例
        """
        self.config = config
        # 儲存在 output_root/watchlist/
        self.watchlist_dir = config.resolve_output_path('watchlist')
        self.watchlist_dir.mkdir(parents=True, exist_ok=True)
        
        # 預設觀察清單檔案
        self.default_watchlist_file = self.watchlist_dir / "default.json"
        self.canonical_repository_path = self.repository_path(config)
        # 顯式 COW marker 即使無效，也不可退回 JSON writer。一般未遷移
        # 的 JSON 啟動流程維持原樣；只有 marker 已存在時才做此額外 discovery。
        if self._has_cow_marker(self.canonical_repository_path):
            repository, storage_status = self.discover_repository(config)
        self.repository = repository
        self._storage_status = storage_status or self._legacy_storage_status()
        
        # 載入預設觀察清單
        if self._storage_status.mode != "blocked":
            self._ensure_default_watchlist()
        if storage_status is None and self.repository is None:
            self._storage_status = self._legacy_storage_status()
        elif (
            self.repository is None
            and self._storage_status.mode != "blocked"
            and not self._storage_status.upgrade_available
        ):
            # discover_repository 可能在預設 JSON 尚不存在時先回報 legacy；
            # _ensure_default_watchlist 完成後只更新提示，不觸發 migration。
            self._storage_status = self._legacy_storage_status(
                message=self._storage_status.message
            )

    @staticmethod
    def repository_path(config) -> Path:
        """回傳既有 OUTPUT_ROOT/watchlist 下的 canonical SQLite 路徑。"""

        output_root = getattr(config, "output_root", None)
        if output_root is None:
            raise ValueError("觀察清單需要 config.output_root")
        return Path(output_root).resolve() / "watchlist" / "watchlists.db"

    @staticmethod
    def activation_marker_path(repository_path: Path) -> Path:
        """回傳 migration 完成後的 durable activation marker 路徑。"""

        path = Path(repository_path)
        return path.with_name(f"{path.name}.active")

    @staticmethod
    def _has_cow_marker(repository_path: Path) -> bool:
        return any(
            marker.exists()
            for _, marker in watchlist_cow_activation_source_candidates(repository_path)
        )

    @classmethod
    def _legacy_source_paths(cls, repository_path: Path) -> tuple[Path, ...]:
        """列出 bounded upgrade 會處理的原始 JSON；只讀，不建立檔案。"""

        ignored_suffixes = (".cow-conversion.v1.json", ".cow-active.json")
        return tuple(sorted(
            path
            for path in Path(repository_path).parent.glob("*.json")
            if not path.name.endswith(ignored_suffixes)
            and ".cow-rollback." not in path.name
        ))

    @classmethod
    def _read_activation_marker(cls, repository_path: Path) -> dict[str, Any] | None:
        marker_path = cls.activation_marker_path(repository_path)
        if not marker_path.is_file():
            return None
        try:
            payload = json.loads(marker_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(payload, dict):
            return None
        if payload.get("schema_version") != "watchlist-activation.v1":
            return None
        if payload.get("status") != "complete":
            return None
        source_hashes = payload.get("source_hashes")
        if not isinstance(source_hashes, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in source_hashes.items()
        ):
            return None
        return payload

    @classmethod
    def _canonical_is_active(
        cls, repository_path: Path, legacy_sources: tuple[Path, ...]
    ) -> bool:
        """只接受完整啟用；無 JSON 的既有 V2 DB 保留明確相容讀取。"""

        if not cls._repository_is_ready(repository_path):
            return False
        marker_path = cls.activation_marker_path(repository_path)
        if marker_path.exists():
            return cls._read_activation_marker(repository_path) is not None
        # Increment A 已存在且沒有 legacy 副本的 DB 沒有 marker，仍可作為
        # 明確的既有 schema 相容來源；只要原 JSON 還在，就必須等完整啟用。
        return not legacy_sources

    @classmethod
    def _repository_storage_status(
        cls, repository_path: Path, legacy_path: Path
    ) -> WatchlistStorageStatus:
        return WatchlistStorageStatus(
            mode="repository",
            repository_path=repository_path,
            legacy_path=legacy_path,
            upgrade_available=False,
            message="已使用 SQLite 觀察清單；後續日常操作只寫 canonical repository。",
        )

    @classmethod
    def _repository_is_ready(cls, path: Path) -> bool:
        """只把可寫 v2 或嚴格 v3 視為 canonical repository。"""
        if not path.is_file():
            return False
        try:
            detected = WatchlistRepository(path).detect_storage_format()
        except (OSError, sqlite3.Error, ValueError):
            return False
        return detected.get("schema_version") in {2, 3} and detected.get("ready") is True

    @classmethod
    def _discover_explicit_cow_markers(
        cls, repository_path: Path, legacy_path: Path
    ) -> tuple[WatchlistRepository | None, WatchlistStorageStatus]:
        candidates = [
            (source, marker)
            for source, marker in watchlist_cow_activation_source_candidates(repository_path)
            if marker.exists()
        ]
        if len(candidates) != 1:
            return None, WatchlistStorageStatus(
                mode="blocked",
                repository_path=repository_path,
                legacy_path=legacy_path,
                upgrade_available=False,
                message="發現多個 COW activation marker，來源不唯一；已停止 Watchlist writer。",
            )
        source, marker_path = candidates[0]
        explicit = resolve_watchlist_sqlite_activation(source)
        source_format = explicit.get("source_format")
        is_json_source = source_format == "legacy_json_v1"
        if explicit.get("status") == "blocked":
            return None, WatchlistStorageStatus(
                mode="blocked",
                repository_path=repository_path,
                legacy_path=source if is_json_source else legacy_path,
                upgrade_available=False,
                message=(
                    "COW activation 驗證失敗；已停止 Watchlist writer。"
                    f" ({explicit.get('code', 'invalid_explicit_marker')})"
                ),
                activation_source_path=source,
            )
        marker_sha = str(explicit.get("marker_sha256", "")) or None
        if explicit.get("status") == "active":
            selected_path = Path(str(explicit["repository_path"]))
            return WatchlistRepository(selected_path), WatchlistStorageStatus(
                mode="repository",
                repository_path=selected_path,
                legacy_path=source if is_json_source else legacy_path,
                upgrade_available=False,
                message=(
                    "已依明示 COW marker 使用獨立 SQLite v3；原始 JSON 保留為唯讀來源。"
                    if is_json_source
                    else "已依明示 COW marker 使用獨立 SQLite v3；來源與資料庫稽核均保留。"
                ),
                activation_marker_sha256=marker_sha,
                activation_source_path=source,
            )
        mode = str(explicit.get("mode", ""))
        if is_json_source and mode == "legacy_json_v1":
            sources = cls._legacy_source_paths(repository_path)
            return None, WatchlistStorageStatus(
                mode="upgrade_available" if sources else "legacy_json",
                repository_path=repository_path,
                legacy_path=source,
                upgrade_available=bool(sources),
                message="已回復 JSON watchlist writer；原始 JSON 與 v3 COW 資料庫及稽核均保留。",
                activation_marker_sha256=marker_sha,
                activation_source_path=source,
            )
        if not is_json_source and mode == "sqlite_v1_readonly":
            return WatchlistRepository(repository_path), WatchlistStorageStatus(
                mode="repository_readonly",
                repository_path=repository_path,
                legacy_path=legacy_path,
                upgrade_available=False,
                message="已回復 SQLite v1 唯讀來源；writer 維持停用。",
                activation_marker_sha256=marker_sha,
                activation_source_path=source,
            )
        if not is_json_source and mode == "sqlite_v2":
            return WatchlistRepository(repository_path), WatchlistStorageStatus(
                mode="repository",
                repository_path=repository_path,
                legacy_path=legacy_path,
                upgrade_available=False,
                message="已回復 SQLite v2 來源；來源 bytes 與 COW v3 資料庫均保留。",
                activation_marker_sha256=marker_sha,
                activation_source_path=source,
            )
        if not is_json_source and mode == "legacy_json":
            sources = cls._legacy_source_paths(repository_path)
            return None, WatchlistStorageStatus(
                mode="upgrade_available" if sources else "legacy_json",
                repository_path=repository_path,
                legacy_path=legacy_path,
                upgrade_available=bool(sources),
                message="已回復 JSON watchlist writer；來源與 COW v3 資料庫及稽核均保留。",
                activation_marker_sha256=marker_sha,
                activation_source_path=source,
            )
        return None, WatchlistStorageStatus(
            mode="blocked",
            repository_path=repository_path,
            legacy_path=source if is_json_source else legacy_path,
            upgrade_available=False,
            message="COW rollback mode 無法判定；已停止 Watchlist writer。",
            activation_marker_sha256=marker_sha,
            activation_source_path=source,
        )

    @classmethod
    def discover_repository(
        cls, config
    ) -> tuple[WatchlistRepository | None, WatchlistStorageStatus]:
        """發現既有 canonical DB；只讀檢查，不在啟動時觸發 migration。"""

        repository_path = cls.repository_path(config)
        legacy_path = repository_path.with_name("default.json")
        if cls._has_cow_marker(repository_path):
            return cls._discover_explicit_cow_markers(repository_path, legacy_path)
        explicit = resolve_watchlist_sqlite_activation(repository_path)
        if explicit.get("status") == "blocked":
            return (
                None,
                WatchlistStorageStatus(
                    mode="blocked",
                    repository_path=repository_path,
                    legacy_path=legacy_path,
                    upgrade_available=False,
                    message=(
                        "COW activation 狀態無效；已封鎖觀察清單 writer。"
                        f" ({explicit.get('code', 'invalid_explicit_marker')})"
                    ),
                ),
            )
        if explicit.get("status") == "active":
            selected_path = Path(str(explicit["repository_path"]))
            return (
                WatchlistRepository(selected_path),
                WatchlistStorageStatus(
                    mode="repository",
                    repository_path=selected_path,
                    legacy_path=legacy_path,
                    upgrade_available=False,
                    message="已由明示 COW activation 指向 SQLite v3；原來源與目標庫均保留。",
                    activation_marker_sha256=str(explicit.get("marker_sha256", "")) or None,
                ),
            )
        if explicit.get("status") == "rolled_back":
            mode = str(explicit.get("mode", ""))
            if mode == "sqlite_v1_readonly":
                return (
                    WatchlistRepository(repository_path),
                    WatchlistStorageStatus(
                        mode="repository_readonly",
                        repository_path=repository_path,
                        legacy_path=legacy_path,
                        upgrade_available=False,
                        message="COW 已回復原 v1 SQLite；來源僅供唯讀，writer 已封鎖。",
                        activation_marker_sha256=str(explicit.get("marker_sha256", "")) or None,
                    ),
                )
            if mode == "sqlite_v2":
                return (
                    WatchlistRepository(repository_path),
                    WatchlistStorageStatus(
                        mode="repository",
                        repository_path=repository_path,
                        legacy_path=legacy_path,
                        upgrade_available=False,
                        message="COW 已回復原 v2 SQLite 指向；來源 bytes 保留。",
                        activation_marker_sha256=str(explicit.get("marker_sha256", "")) or None,
                    ),
                )
            if mode == "legacy_json":
                legacy_sources = cls._legacy_source_paths(repository_path)
                return (
                    None,
                    WatchlistStorageStatus(
                        mode="upgrade_available" if legacy_sources else "legacy_json",
                        repository_path=repository_path,
                        legacy_path=legacy_path,
                        upgrade_available=bool(legacy_sources),
                        message="COW 已回復原 JSON 指向；SQLite 來源與 v3 目標均保留。",
                        activation_marker_sha256=str(explicit.get("marker_sha256", "")) or None,
                    ),
                )
            return (
                None,
                WatchlistStorageStatus(
                    mode="blocked",
                    repository_path=repository_path,
                    legacy_path=legacy_path,
                    upgrade_available=False,
                    message="COW rollback mode 不受支援；已封鎖 writer。",
                ),
            )
        legacy_sources = cls._legacy_source_paths(repository_path)
        if cls._canonical_is_active(repository_path, legacy_sources):
            return (
                WatchlistRepository(repository_path),
                cls._repository_storage_status(repository_path, legacy_path),
            )
        if cls._repository_is_ready(repository_path):
            if cls.activation_marker_path(repository_path).exists():
                message = (
                    "SQLite schema 可讀但 activation marker 無效；目前保留原 JSON，"
                    "未切換 writer。"
                )
            else:
                message = (
                    "SQLite schema 可讀但尚未完成 activation；目前保留原 JSON，"
                    "未切換 writer。"
                )
        elif repository_path.exists():
            message = "SQLite 觀察清單尚未通過 schema 檢查；目前保留原 JSON，未切換。"
        else:
            message = "目前沿用原 JSON 觀察清單；可由頁面按一次「升級觀察清單儲存」。"
        return (
            None,
            WatchlistStorageStatus(
                mode="upgrade_available" if legacy_sources else "legacy_json",
                repository_path=repository_path,
                legacy_path=legacy_path,
                upgrade_available=bool(legacy_sources),
                message=message,
            ),
        )

    def _legacy_storage_status(self, *, message: str | None = None) -> WatchlistStorageStatus:
        available = bool(self._legacy_source_paths(self.canonical_repository_path))
        return WatchlistStorageStatus(
            mode="upgrade_available" if available else "legacy_json",
            repository_path=self.canonical_repository_path,
            legacy_path=self.default_watchlist_file,
            upgrade_available=available,
            message=message
            or (
                "目前沿用原 JSON 觀察清單；可由頁面按一次「升級觀察清單儲存」。"
                if available
                else "目前使用 JSON 觀察清單；尚未有可升級的既有檔案。"
            ),
        )

    def get_storage_status(self) -> WatchlistStorageStatus:
        """回傳 UI 可核對的目前儲存模式。"""

        return self._storage_status

    def _require_active_writer(self) -> None:
        """封鎖損毀 explicit state 與回復後的 v1 唯讀來源。"""

        if self._storage_status.mode == "blocked":
            raise RuntimeError("watchlist_activation_blocked: explicit activation state 無效")
        if self._storage_status.mode == "repository_readonly":
            raise RuntimeError("watchlist_storage_readonly: 原 v1 repository 僅供讀取")

    @staticmethod
    def _validate_legacy_payload(payload: Any) -> frozenset[str]:
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            raise ValueError("候選池 JSON 缺有效 items")
        non_bookmark_codes: set[str] = set()
        bookmark_ids: set[str] = set()
        required = ("stock_code", "stock_name", "added_at", "source")
        for item in payload["items"]:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) and item[key].strip()
                for key in required
            ):
                raise ValueError("候選池存在不可遷移的項目")
            code = item["stock_code"].strip()
            is_bookmark = item.get("source") in _RESEARCH_BOOKMARK_SOURCES
            if is_bookmark or "research_bookmark" in item:
                if not is_bookmark:
                    raise ValueError("研究收藏 source 欄位不符；拒絕 fallback 或升級")
                try:
                    bookmark = decode_daily_market_research_bookmark(
                        item.get("research_bookmark")
                    )
                except DailyMarketResearchBookmarkError as exc:
                    raise ValueError("研究收藏 payload 無法驗證；未升級 JSON") from exc
                bookmark_storage_identity = (
                    getattr(bookmark, "view_bookmark_identity_sha256", None)
                    if getattr(bookmark, "schema_version", None)
                    == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2
                    else getattr(bookmark, "bookmark_id", None)
                )
                if (
                    item.get("source") != _bookmark_source(bookmark)
                    or bookmark_storage_identity != item.get("source_id")
                    or bookmark.stock_code != code
                    or _bookmark_item_name(bookmark) != item.get("stock_name")
                    or bookmark_storage_identity in bookmark_ids
                ):
                    raise ValueError("研究收藏身份重複或與項目不符；未升級 JSON")
                if not isinstance(bookmark_storage_identity, str):
                    raise ValueError("研究收藏 storage identity 缺失；未升級 JSON")
                bookmark_ids.add(bookmark_storage_identity)
                continue
            if code in non_bookmark_codes:
                raise ValueError("候選池存在重複股票身份")
            non_bookmark_codes.add(code)
        return frozenset(bookmark_ids)

    @staticmethod
    def _validate_price_bookmarks_before_cow(payload: Any) -> None:
        """快速轉換先核價格收藏；其他舊格式仍由既有轉換器判讀。"""
        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            return
        price_items = []
        for item in payload["items"]:
            if not isinstance(item, dict):
                continue
            raw = item.get("research_bookmark")
            schema = raw.get("schema_version") if isinstance(raw, dict) else None
            if (item.get("source") == TECHNICAL_UNIVERSE_PRICE_BOOKMARK_SOURCE
                    or isinstance(schema, str)
                    and schema.startswith("daily-market-technical-universe-price-bookmark.")):
                price_items.append(item)
        if price_items:
            WatchlistService._validate_legacy_payload({"items": price_items})

    @staticmethod
    def _validate_personal_h20_bookmarks(payload: Any) -> None:
        """在 JSON→COW 快速路徑前核 H20 schema 與外層列身份。"""

        if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
            return
        bookmark_ids: set[str] = set()
        for item in payload["items"]:
            if not isinstance(item, dict):
                continue
            raw = item.get("research_bookmark")
            schema = raw.get("schema_version") if isinstance(raw, dict) else None
            bookmark_source = raw.get("source") if isinstance(raw, dict) else None
            if (
                item.get("source") != PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE
                and schema != PERSONAL_H20_RESEARCH_BOOKMARK_SCHEMA
                and bookmark_source != PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE
            ):
                continue
            try:
                bookmark = decode_daily_market_research_bookmark(raw)
            except DailyMarketResearchBookmarkError as exc:
                raise ValueError("H20 研究收藏 payload 無法驗證；未升級 JSON") from exc
            if not isinstance(bookmark, PersonalH20ResearchBookmark):
                raise ValueError("H20 研究收藏 schema 不符；未升級 JSON")
            if (
                item.get("source") != PERSONAL_H20_RESEARCH_BOOKMARK_SOURCE
                or item.get("source_id") != bookmark.bookmark_id
                or item.get("stock_code") != bookmark.stock_code
                or item.get("stock_name") != _bookmark_item_name(bookmark)
                or bookmark.bookmark_id in bookmark_ids
            ):
                raise ValueError("H20 研究收藏身份與項目不符；未升級 JSON")
            bookmark_ids.add(bookmark.bookmark_id)

    @classmethod
    def _verify_repository_payloads(
        cls,
        repository: WatchlistRepository,
        snapshots: dict[Path, tuple[bytes, dict[str, Any], str]],
    ) -> None:
        """核對所有來源 bytes、payload 與 repository source hash。"""

        for source, (raw, payload, source_hash) in snapshots.items():
            if source.read_bytes() != raw:
                raise RuntimeError("來源 JSON 在升級期間改變；未切換 writer")
            loaded = repository.load(source.stem)
            if loaded is None or loaded[0] != payload:
                raise RuntimeError(
                    f"候選池 {source.stem} 遷移後內容／source hash 比對失敗"
                )
            current = repository.get_current(source.stem)
            if current is None or str(current.get("source_hash", "")) != source_hash:
                raise RuntimeError(f"候選池 {source.stem} source hash 比對失敗")

    @classmethod
    def _activation_payload(
        cls, snapshots: dict[Path, tuple[bytes, dict[str, Any], str]]
    ) -> dict[str, Any]:
        source_hashes = {
            source.stem: source_hash
            for source, (_, _, source_hash) in snapshots.items()
        }
        return {
            "schema_version": "watchlist-activation.v1",
            "status": "complete",
            "repository_schema_version": WatchlistRepository.SCHEMA_VERSION,
            "source_hashes": dict(sorted(source_hashes.items())),
            "watchlist_ids": sorted(source_hashes),
        }

    @classmethod
    def _write_activation_marker(
        cls,
        repository_path: Path,
        payload: dict[str, Any],
    ) -> None:
        """以不覆寫方式發布 marker；失敗時 canonical 仍維持 inactive。"""

        marker_path = cls.activation_marker_path(repository_path)
        if marker_path.exists():
            try:
                existing = json.loads(marker_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                raise RuntimeError("activation marker 已存在但無法驗證；未覆寫") from exc
            if existing == payload:
                return
            raise RuntimeError("activation marker 已存在不同內容；禁止覆寫")

        temp_path = marker_path.with_name(f"{marker_path.name}.{uuid4().hex}.tmp")
        try:
            temp_path.write_text(
                json.dumps(payload, ensure_ascii=False, sort_keys=True),
                encoding="utf-8",
            )
            try:
                os.link(temp_path, marker_path)
            except FileExistsError as exc:
                raise RuntimeError("activation marker 同時被建立；未覆寫") from exc
            except OSError as exc:
                raise RuntimeError("無法以不覆寫方式建立 activation marker") from exc
        finally:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass

    @staticmethod
    def _publish_staged_repository(staged_path: Path, repository_path: Path) -> None:
        """以 atomic hard-link 發布新 DB，任何既有目標都不覆寫。"""

        if repository_path.exists():
            raise RuntimeError("canonical repository 已存在；禁止覆寫")
        try:
            os.link(staged_path, repository_path)
        except FileExistsError as exc:
            raise RuntimeError("canonical repository 同時被建立；禁止覆寫") from exc
        except OSError as exc:
            raise RuntimeError("無法以不覆寫方式啟用 staged repository") from exc
        try:
            staged_path.unlink()
        except OSError as exc:
            # canonical hard-link 已發布；保留它，讓下次可透過 marker recovery
            # 重試，並把本次結果明確標成未完成，而不是宣稱升級成功。
            raise RuntimeError("staged repository 暫存檔清理失敗；尚未完成啟用") from exc

    def upgrade_to_repository(self) -> WatchlistStorageStatus:
        """單一 JSON 來源採獨立 v3 副本並明確啟用 COW；既存 canonical repository 僅修復既有資料。"""

        self._require_active_writer()
        legacy_sources = self._legacy_source_paths(self.canonical_repository_path)
        if self.repository is not None:
            return self._storage_status

        # 啟動或上一輪成功後的 re-open 只採用已完成 marker；不再重跑 JSON。
        if self._canonical_is_active(self.canonical_repository_path, legacy_sources):
            self.repository = WatchlistRepository(self.canonical_repository_path)
            self._storage_status = self._repository_storage_status(
                self.canonical_repository_path, self.default_watchlist_file
            )
            return self._storage_status

        sources = legacy_sources
        if not sources:
            self._storage_status = self._legacy_storage_status(
                message="沒有可升級的 JSON 觀察清單；尚未切換儲存模式。"
            )
            return self._storage_status

        if len(sources) > 1 and not self.canonical_repository_path.exists():
            self._storage_status = WatchlistStorageStatus(
                mode="upgrade_available",
                repository_path=self.canonical_repository_path,
                legacy_path=self.default_watchlist_file,
                upgrade_available=True,
                message="source_scope_ambiguous：此批 JSON COW 僅支援單一來源；已保留原 JSON，仍使用原 JSON。",
            )
            return self._storage_status

        if not self.canonical_repository_path.exists():
            source = sources[0]
            target = self.canonical_repository_path.with_name(
                f"watchlists.v3-cow-{source.stem}-{uuid4().hex}.sqlite"
            )
            try:
                from data_module.watchlist_json_cow import convert_watchlist_json
                from app_module.watchlist_cow_activation import activate_watchlist_sqlite

                source_bytes = source.read_bytes()
                source_payload = json.loads(source_bytes.decode("utf-8-sig"))
                self._validate_personal_h20_bookmarks(source_payload)
                self._validate_price_bookmarks_before_cow(source_payload)
                if source.read_bytes() != source_bytes:
                    raise RuntimeError("watchlist_h20_source_changed_during_preflight")

                converted = convert_watchlist_json(source, target)
                if converted.get("status") != "ready":
                    raise RuntimeError(
                        f"converter_validate_stage:{converted.get('error_code', 'blocked')}"
                    )
                if converted.get("source_sha256") != hashlib.sha256(source_bytes).hexdigest():
                    raise RuntimeError("watchlist_h20_source_changed_before_conversion")
                activation_result = activate_watchlist_sqlite(source, target)
                if activation_result.get("status") not in {"activated", "already_active"}:
                    raise RuntimeError(
                        "activation_stage:"
                        f"{activation_result.get('code', activation_result.get('status', 'blocked'))}"
                    )
                repository, status = self.discover_repository(self.config)
                if repository is None or status.mode != "repository":
                    raise RuntimeError(
                        f"fresh_discovery_stage:{status.mode}:{status.message}"
                    )
                self.repository = repository
                self._storage_status = replace(
                    status,
                    message="觀察清單已升級、啟用並核對成功；後續保存使用獨立 SQLite v3，原 JSON 保留。",
                )
                return self._storage_status
            except Exception as exc:
                self._storage_status = WatchlistStorageStatus(
                    mode="upgrade_available",
                    repository_path=self.canonical_repository_path,
                    legacy_path=source,
                    upgrade_available=True,
                    message=f"json_cow_upgrade_blocked:{exc}",
                )
                return self._storage_status

        snapshots: dict[Path, tuple[bytes, dict[str, Any], str]] = {}
        bookmark_ids_by_source: dict[Path, frozenset[str]] = {}
        staged_path: Path | None = None
        activated = False
        try:
            for source in sources:
                raw = source.read_bytes()
                payload = json.loads(raw.decode("utf-8-sig"))
                bookmark_ids_by_source[source] = self._validate_legacy_payload(payload)
                snapshots[source] = (raw, payload, hashlib.sha256(raw).hexdigest())

            if self.canonical_repository_path.exists():
                if not self._repository_is_ready(self.canonical_repository_path):
                    raise RuntimeError("已有 canonical DB 未通過 schema；禁止覆寫")
                # 允許在 marker 尚未落盤的中斷點做安全 recovery，但必須完整
                # 核對所有來源與 source hash，不能把 partial DB 當成成功。
                repository = WatchlistRepository(self.canonical_repository_path)
                self._verify_repository_payloads(repository, snapshots)
                self._write_activation_marker(
                    self.canonical_repository_path,
                    self._activation_payload(snapshots),
                )
                activated = True
            else:
                staged_path = self.canonical_repository_path.with_name(
                    f"{self.canonical_repository_path.name}.migration-{uuid4().hex}.tmp"
                )
                for source in sources:
                    migration_kwargs: dict[str, Any] = {
                        "sandbox_root": self.watchlist_dir.parent,
                        "watchlist_id": source.stem,
                    }
                    if bookmark_ids_by_source[source]:
                        migration_kwargs["validated_bookmark_ids"] = (
                            bookmark_ids_by_source[source]
                        )
                    migrate_watchlist_copy(source, staged_path, **migration_kwargs)

                staged_repository = WatchlistRepository(staged_path)
                self._verify_repository_payloads(staged_repository, snapshots)
                if not self._repository_is_ready(staged_path):
                    raise RuntimeError("staged repository schema 驗證失敗")
                self._publish_staged_repository(
                    staged_path, self.canonical_repository_path
                )
                activated = True
                repository = WatchlistRepository(self.canonical_repository_path)
                self._verify_repository_payloads(repository, snapshots)
                self._write_activation_marker(
                    self.canonical_repository_path,
                    self._activation_payload(snapshots),
                )
        except Exception as exc:
            self._storage_status = self._legacy_storage_status(
                message=(
                    f"觀察清單升級失敗，仍使用原 JSON，未切換 writer：{exc}；"
                    "可核對原檔後再次重試。"
                )
            )
            return self._storage_status
        finally:
            if staged_path is not None and staged_path.exists() and not activated:
                try:
                    staged_path.unlink()
                except OSError:
                    pass

        self.repository = repository
        self._storage_status = self._repository_storage_status(
            self.canonical_repository_path, self.default_watchlist_file
        )
        self._storage_status = WatchlistStorageStatus(
            mode=self._storage_status.mode,
            repository_path=self._storage_status.repository_path,
            legacy_path=self._storage_status.legacy_path,
            upgrade_available=False,
            message="觀察清單已升級、啟用並核對成功；後續日常操作只寫 canonical SQLite repository。",
        )
        return self._storage_status

    # 提供語意清楚的相容別名，所有入口仍走同一 bounded upgrade。
    migrate_to_repository = upgrade_to_repository
    
    def _watchlist_file(self, watchlist_id: str) -> Path:
        if not watchlist_id or Path(watchlist_id).name != watchlist_id or any(char in watchlist_id for char in ("/", "\\", ":")):
            raise ValueError("無效候選池 ID")
        source = self._json_cow_source()
        if source is not None and self.repository is None and watchlist_id in {"default", source.stem}:
            return source
        return self.watchlist_dir / f"{watchlist_id}.json"

    def _json_cow_source(self) -> Path | None:
        source = self._storage_status.activation_source_path
        if source is None or source.suffix.lower() != ".json":
            return None
        return source

    def _repository_watchlist_id(self, watchlist_id: str) -> str:
        source = self._json_cow_source()
        if self.repository is not None and source is not None and watchlist_id == "default":
            return source.stem
        return watchlist_id

    def _writer_guard(self):
        return watchlist_service_writer_guard(
            self.canonical_repository_path,
            expected_marker_sha256=self._storage_status.activation_marker_sha256,
            activation_source_path=self._storage_status.activation_source_path,
            expected_target_path=(
                self.repository.db_path if self.repository is not None else None
            ),
        )

    def _service_watchlist_ids(self) -> list[str]:
        source = self._json_cow_source()
        if self.repository is not None:
            ids = self.repository.list_ids()
            if source is not None:
                if source.stem != "default" and source.stem in ids and "default" in ids:
                    raise ValueError("候選池預設組別身份衝突，拒絕合併不同清單")
                return ["default" if watchlist_id == source.stem else watchlist_id for watchlist_id in ids]
            return ids
        if source is not None:
            return ["default"]
        return [path.stem for path in self._legacy_source_paths(self.canonical_repository_path)]

    def _ensure_default_watchlist(self):
        # 讀取損毀資料時保留原檔並回報；不可自動備份改名或覆寫空清單。
        if self.repository is not None:
            return
        if self._json_cow_source() is not None:
            return
        if not self.default_watchlist_file.exists():
            self._save_watchlist("default", Watchlist("預設觀察清單", [], datetime.now().isoformat(), datetime.now().isoformat(), "系統預設觀察清單"))

    def _read_review_json(self, watchlist_id: str) -> bytes | None:
        """Only the plain JSON backend supports exact byte comparison."""
        if self.repository is not None:
            return None
        path = self._watchlist_file(watchlist_id)
        return path.read_bytes() if path.exists() else None

    def _read_repository_review(
        self, watchlist_id: str, previous: tuple[str, bytes, WatchlistReviewSnapshot] | None,
    ) -> tuple[WatchlistReviewSnapshot, bytes | None]:
        repository = self.repository
        assert repository is not None
        token = previous[1] if previous and previous[0] == watchlist_id else None
        unchanged, current, loaded = repository.load_for_view(
            self._repository_watchlist_id(watchlist_id), token
        )
        if unchanged and previous is not None:
            return previous[2], current
        if loaded is None:
            return WatchlistReviewSnapshot(status="missing", revision=None), None
        watchlist = self._watchlist_from_payload(*loaded, cooperative=True)
        return self._review_from_watchlist(watchlist), current

    def read_review_for_view(
        self, watchlist_id: str, previous: tuple[str, bytes, WatchlistReviewSnapshot] | None
    ) -> tuple[WatchlistReviewSnapshot, bytes | None]:
        """Reuse only this view's previous read. Revalidate paths on every refresh."""
        if getattr(self.get_review_snapshot, "__func__", None) is not WatchlistService.get_review_snapshot:
            return self.get_review_snapshot(watchlist_id), None
        try:
            if self.repository is not None:
                if type(self.repository) is not WatchlistRepository or "load" in vars(self.repository):
                    return self.get_review_snapshot(watchlist_id), None
                return self._read_repository_review(watchlist_id, previous)
            raw = self._read_review_json(watchlist_id)
            if raw is None:
                return self.get_review_snapshot(watchlist_id), None
            if previous is not None and previous[0] == watchlist_id and previous[1] == raw:
                return previous[2], previous[1]
            watchlist = self._watchlist_from_payload(
                json.loads(raw.decode("utf-8-sig")), None, cooperative=True
            )
            return self._review_from_watchlist(watchlist), raw
        except Exception as exc:
            return WatchlistReviewSnapshot(
                status="unavailable", revision=None, error_code=type(exc).__name__,
            ), None

    def _load_watchlist(self, watchlist_id: str) -> Optional[Watchlist]:
        watchlist_file = self._watchlist_file(watchlist_id)
        revision = None
        if self.repository is not None:
            stored = self.repository.load(self._repository_watchlist_id(watchlist_id))
            if stored is None:
                return None
            data, revision = stored
        else:
            if not watchlist_file.exists():
                return None
            data = json.loads(watchlist_file.read_text(encoding="utf-8-sig"))
        return self._watchlist_from_payload(data, revision)

    @staticmethod
    def _watchlist_from_payload(
        data: Any, revision: int | None, *, cooperative: bool = False
    ) -> Watchlist:
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise ValueError("候選池資料損毀：必須包含 items 陣列")
        if not all(isinstance(item, dict) for item in data["items"]):
            raise ValueError("候選池資料損毀：items 必須是 object")
        items: list[WatchlistItem] = []
        for index, item in enumerate(data["items"]):
            if cooperative and index and index % 192 == 0:
                # Release the GIL between batches of identity validation on view reads.
                time.sleep(0.001)
            items.append(WatchlistItem.from_mapping(item))
        known_fields = {"version", "name", "description", "created_at", "updated_at", "items"}
        return Watchlist(name=data.get("name", "未命名清單"), items=items,
                         created_at=data.get("created_at", ""), updated_at=data.get("updated_at", ""),
                         description=data.get("description", ""), revision=revision,
                         _storage_extensions={
                             key: deepcopy(value)
                             for key, value in data.items()
                             if key not in known_fields
                         })

    def _save_watchlist(
        self,
        watchlist_id: str,
        watchlist: Watchlist,
        *,
        operation: str = "updated",
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
        create_only: bool = False,
    ):
        self._require_active_writer()
        watchlist_file = self._watchlist_file(watchlist_id)
        watchlist.updated_at = datetime.now().isoformat()
        data = deepcopy(watchlist._storage_extensions)
        data.update({"version": 1, "name": watchlist.name, "description": watchlist.description,
                     "created_at": watchlist.created_at, "updated_at": watchlist.updated_at,
                     "items": [item.to_storage_mapping() for item in watchlist.items]})
        with self._writer_guard():
            if create_only:
                exists = (
                    self.repository.load(self._repository_watchlist_id(watchlist_id)) is not None
                    if self.repository is not None else watchlist_file.exists()
                )
                if exists:
                    raise FileExistsError("自選組別身份已存在；未覆寫原清單")
            if self.repository is not None:
                watchlist.revision = self.repository.save(
                    self._repository_watchlist_id(watchlist_id),
                    data,
                    expected_revision=watchlist.revision,
                    operation=operation,
                    revision_id=revision_id,
                    continuity_event_id=continuity_event_id,
                )
                return
            raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)
            temp_file = watchlist_file.with_suffix(".json.tmp")
            temp_file.write_text(raw, encoding="utf-8")
            temp_file.replace(watchlist_file)

    def query_stock_names(self, stock_codes: List[str]) -> Dict[str, str]:
        """只讀目前行情／名冊的顯示名稱，不變更收藏身份或資料用途。"""
        codes = list(dict.fromkeys(
            str(code).strip() for code in stock_codes if str(code).strip()
        ))
        if not codes:
            return {}
        names: Dict[str, str] = {}
        db_path = getattr(self.config, "db_file", None)
        if getattr(self.config, "use_sqlite", False) and db_path is not None and Path(db_path).is_file():
            try:
                with closing(sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True)) as conn:
                    conn.execute("PRAGMA query_only=ON")
                    if self._has_daily_prices_stock_date_index(conn):
                        requested_codes = ",".join("(?)" for _ in codes)
                        python_strip_chars = (
                            "char(9,10,11,12,13,28,29,30,31,32,133,160,5760,"
                            "8192,8193,8194,8195,8196,8197,8198,8199,8200,8201,"
                            "8202,8232,8233,8239,8287,12288)"
                        )
                        rows = conn.execute(
                            f"""
                            WITH requested_codes(證券代號) AS (
                                VALUES {requested_codes}
                            ), latest_names AS (
                                SELECT requested_codes.證券代號,
                                       (
                                           SELECT daily_prices.證券名稱
                                           FROM daily_prices
                                           WHERE daily_prices.證券代號 = requested_codes.證券代號
                                             AND daily_prices.證券名稱 IS NOT NULL
                                             AND TRIM(
                                                 CAST(daily_prices.證券名稱 AS TEXT),
                                                 {python_strip_chars}
                                             ) <> ''
                                           ORDER BY daily_prices.日期 DESC
                                           LIMIT 1
                                       ) AS 證券名稱
                                FROM requested_codes
                            )
                            SELECT 證券代號, 證券名稱
                            FROM latest_names
                            WHERE 證券名稱 IS NOT NULL
                            """,
                            tuple(codes),
                        ).fetchall()
                    else:
                        placeholders = ",".join("?" for _ in codes)
                        rows = conn.execute(
                            f"SELECT 證券代號, 證券名稱 FROM daily_prices "
                            f"WHERE 證券代號 IN ({placeholders}) ORDER BY 日期",
                            tuple(codes),
                        ).fetchall()
                    names.update({str(code): str(name) for code, name in rows if name and str(name).strip()})
            except sqlite3.Error:
                pass
        path = getattr(self.config, "stock_data_file", None)
        if not names and path is not None and Path(path).is_file():
            frame = pd.read_csv(path, dtype={"證券代號": str}, usecols=["證券代號", "證券名稱"])
            names.update({str(row["證券代號"]): str(row["證券名稱"]) for _, row in frame.iterrows()
                          if str(row["證券代號"]) in codes and pd.notna(row["證券名稱"])})
        metadata = getattr(self.config, "meta_data_dir", None)
        registry = Path(metadata) / "companies.csv" if metadata is not None else None
        if registry is not None and registry.is_file() and any(code not in names for code in codes):
            candidates: Dict[str, Set[str]] = {}
            try:
                with registry.open("r", encoding="utf-8-sig", newline="") as stream:
                    for row in csv.DictReader(stream):
                        code = str(row.get("stock_id", "")).strip()
                        name = str(row.get("stock_name", "")).strip()
                        if code in codes and name and name != code and name.casefold() not in {"none", "nan"}:
                            candidates.setdefault(code, set()).add(name)
                for code, values in candidates.items():
                    if len(values) == 1:
                        names.setdefault(code, next(iter(values)))
            except (OSError, UnicodeError, csv.Error):
                logging.getLogger(__name__).warning("顯示名稱名冊無法讀取；保留已知名稱，不補造。")
        return names

    @staticmethod
    def _has_daily_prices_stock_date_index(connection: sqlite3.Connection) -> bool:
        """只在代號、日期可供索引查詢時縮減名稱讀取列數。"""

        expected_columns = ("證券代號", "日期")
        table_columns = connection.execute(
            'PRAGMA table_info("daily_prices")'
        ).fetchall()
        column_types = {
            str(row[1]): str(row[2]).upper() for row in table_columns
        }
        name_type = column_types.get("證券名稱", "")
        if not any(affinity in name_type for affinity in ("CHAR", "CLOB", "TEXT")):
            return False
        primary_key = tuple(
            str(row[1])
            for row in sorted(
                (row for row in table_columns if int(row[5]) > 0),
                key=lambda row: int(row[5]),
            )
        )
        if primary_key == expected_columns:
            return True

        for index in connection.execute('PRAGMA index_list("daily_prices")').fetchall():
            # 部分索引不涵蓋所有歷史名稱列。
            if len(index) > 4 and bool(index[4]):
                continue
            # 兩欄必須共同唯一，才能確保每個代號／日期只有一筆名稱資料。
            if not bool(index[2]):
                continue
            index_name = str(index[1]).replace('"', '""')
            index_columns = connection.execute(
                f'PRAGMA index_info("{index_name}")'
            ).fetchall()
            leading_columns = tuple(
                str(row[2]) for row in index_columns[:2] if row[2] is not None
            )
            if leading_columns == expected_columns and len(index_columns) == 2:
                return True
        return False

    def get_default_watchlist(self) -> Optional[Watchlist]:
        """取得預設觀察清單"""
        return self._load_watchlist("default")
    
    def get_watchlist(self, watchlist_id: str = "default") -> Optional[Watchlist]:
        """
        取得觀察清單（包含完整 Metadata）
        
        Args:
            watchlist_id: 觀察清單ID（預設為 "default"）
        
        Returns:
            Watchlist 對象，如果不存在則返回 None
        """
        return self._load_watchlist(watchlist_id)
    
    def add_stocks(
        self,
        stocks: List[Dict[str, Any]],
        source: str = "manual",
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> int:
        """
        新增股票到觀察清單
        
        Args:
            stocks: 股票列表，每個項目包含 stock_code 和 stock_name
            source: 來源（'market_watch', 'recommendation', 'manual'）
            watchlist_id: 觀察清單ID（預設為 "default"）
        
        Returns:
            新增的股票數量（排除重複）
        """
        import logging
        logger = logging.getLogger(__name__)
        
        try:
            watchlist = self._load_watchlist(watchlist_id)
            if watchlist is None:
                watchlist = Watchlist(
                    name="預設觀察清單" if watchlist_id == "default" else watchlist_id,
                    items=[],
                    created_at=datetime.now().isoformat(),
                    updated_at=datetime.now().isoformat()
                )
            
            # 取得現有股票代號集合（避免重複）
            existing_codes = {item.stock_code for item in watchlist.items}
            
            # 新增股票
            added_count = 0
            for stock in stocks:
                try:
                    stock_code = stock.get('stock_code') or stock.get('證券代號')
                    stock_name = stock.get('stock_name') or stock.get('證券名稱', stock_code)
                    
                    # 驗證和清理數據
                    if not stock_code:
                        logger.warning(f"跳過無效的股票（缺少 stock_code）: {stock}")
                        continue
                    
                    # 確保是字符串且不為空
                    stock_code = str(stock_code).strip()
                    if not stock_code or stock_code.lower() in ['none', 'nan', '-', '']:
                        logger.warning(f"跳過無效的股票代號: {stock_code}")
                        continue
                    
                    if not stock_name:
                        stock_name = stock_code
                    else:
                        stock_name = str(stock_name).strip()
                        if not stock_name or stock_name.lower() in ['none', 'nan', '-', '']:
                            stock_name = stock_code
                    
                    identity = DecisionIdentity.from_mapping(
                        stock,
                        default_stock_code=stock_code,
                    )
                    has_explicit_candidate_identity = identity.is_linked
                    # Legacy 未帶 typed identity 時仍依股票代號去重；明確的
                    # result_id+stock_code 則依 candidate key 去重，避免同股
                    # 不同研究結果互相覆蓋。
                    duplicate = (
                        any(
                            existing.decision_identity.is_linked
                            and existing.decision_identity.candidate_key
                            == identity.candidate_key
                            for existing in watchlist.items
                        )
                        if has_explicit_candidate_identity
                        else stock_code in existing_codes
                    )
                    if duplicate:
                        logger.debug(f"股票 {stock_code} 已在觀察清單中，跳過")
                        continue
                    
                    # 新增項目
                    raw_tags = stock.get('tags', [])
                    tags = raw_tags if isinstance(raw_tags, list) else []
                    item = WatchlistItem(
                        stock_code=stock_code,
                        stock_name=stock_name,
                        added_at=datetime.now().isoformat(),
                        source=source,
                        notes=str(stock.get('notes', '')).strip(),
                        tags=[str(tag) for tag in tags],
                        source_id=str(stock.get("source_id") or stock.get("result_id") or ""),
                        decision_identity=identity,
                    )
                    watchlist.items.append(item)
                    existing_codes.add(stock_code)
                    added_count += 1
                    logger.debug(f"成功添加股票到觀察清單: {stock_code} ({stock_name})")
                except Exception as e:
                    logger.error(f"處理股票數據時出錯: {stock}, 錯誤: {e}")
                    continue
            
            # 儲存
            if added_count > 0:
                self._save_watchlist(
                    watchlist_id,
                    watchlist,
                    operation="added",
                    revision_id=revision_id,
                    continuity_event_id=continuity_event_id,
                )
                logger.info(f"成功添加 {added_count} 檔股票到觀察清單")
            
            return added_count
        except Exception as e:
            logger.error(f"添加股票到觀察清單失敗: {e}")
            import traceback
            logger.error(traceback.format_exc())
            raise
    
    def remove_stocks(
        self,
        stock_codes: List[str],
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> int:
        """
        從觀察清單移除股票
        
        Args:
            stock_codes: 要移除的股票代號列表
            watchlist_id: 觀察清單ID
        
        Returns:
            移除的股票數量
        """
        watchlist = self._load_watchlist(watchlist_id)
        if watchlist is None:
            return 0
        
        # 記錄原始數量
        original_count = len(watchlist.items)
        
        # 移除股票
        stock_codes_set = set(stock_codes)
        watchlist.items = [
            item for item in watchlist.items
            if item.stock_code not in stock_codes_set
        ]
        
        # 計算移除數量
        removed_count = original_count - len(watchlist.items)
        
        # 沒有變更時不產生空 revision，讓 retry 保持 idempotent。
        if removed_count:
            self._save_watchlist(
                watchlist_id,
                watchlist,
                operation="removed",
                revision_id=revision_id,
                continuity_event_id=continuity_event_id,
            )
        
        return removed_count
    
    def remove_watchlist_item(
        self,
        stock_code: str,
        source_id: str,
        expected_source: str,
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> WatchlistItemRemovalResult:
        """精確移除一列，避免同股的不同來源或研究收藏一起消失。"""

        code = str(stock_code or "").strip()
        identity = str(source_id or "").strip()
        source = str(expected_source or "").strip()
        if source in _RESEARCH_BOOKMARK_SOURCES:
            return WatchlistItemRemovalResult(
                status="conflict",
                code="use_bookmark_removal",
                message="研究收藏請使用 remove_research_bookmark(bookmark_id)。",
                stock_code=code,
                source_id=identity,
                expected_source=source,
                watchlist_id=watchlist_id,
            )
        current = self._load_watchlist(watchlist_id)
        if current is None:
            return WatchlistItemRemovalResult(
                status="not_found",
                code="watchlist_not_found",
                message="找不到觀察清單。",
                stock_code=code,
                source_id=identity,
                expected_source=source,
                watchlist_id=watchlist_id,
            )
        matches = [
            index
            for index, item in enumerate(current.items)
            if item.stock_code == code
            and item.source_id == identity
            and item.source == source
            and item.research_bookmark is None
        ]
        if len(matches) != 1:
            status: Literal["not_found", "ambiguous"] = (
                "not_found" if not matches else "ambiguous"
            )
            return WatchlistItemRemovalResult(
                status=status,
                code=f"watchlist_item_{status}",
                message=(
                    "找不到完全符合股票、來源與來源 ID 的項目。"
                    if status == "not_found"
                    else "完全符合條件的項目不只一列；未移除任何項目。"
                ),
                stock_code=code,
                source_id=identity,
                expected_source=source,
                watchlist_id=watchlist_id,
                revision=current.revision,
            )
        current.items.pop(matches[0])
        self._save_watchlist(
            watchlist_id,
            current,
            operation="item_removed",
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
        return WatchlistItemRemovalResult(
            status="removed",
            code="watchlist_item_removed",
            message="已移除指定觀察清單項目。",
            stock_code=code,
            source_id=identity,
            expected_source=source,
            watchlist_id=watchlist_id,
            revision=current.revision,
        )

    def remove_stock(
        self,
        watchlist_id: str = "default",
        stock_code: str = None,
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> int:
        """
        從觀察清單移除單一股票（便捷方法）
        
        Args:
            watchlist_id: 觀察清單ID
            stock_code: 要移除的股票代號
        
        Returns:
            移除的股票數量（0 或 1）
        """
        if stock_code is None:
            return 0
        return self.remove_stocks(
            [stock_code],
            watchlist_id,
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
    
    def clear_watchlist(
        self,
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> bool:
        """
        清空觀察清單
        
        Args:
            watchlist_id: 觀察清單ID
        
        Returns:
            是否成功清空
        """
        watchlist = self._load_watchlist(watchlist_id)
        if watchlist is None:
            return False
        
        if not watchlist.items:
            return True
        watchlist.items = []
        watchlist.updated_at = datetime.now().isoformat()
        self._save_watchlist(
            watchlist_id,
            watchlist,
            operation="cleared",
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
        return True
    
    def get_stock_codes(self, watchlist_id: str = "default") -> List[str]:
        """
        取得觀察清單中的股票代號列表
        
        Args:
            watchlist_id: 觀察清單ID
        
        Returns:
            股票代號列表
        """
        watchlist = self._load_watchlist(watchlist_id)
        if watchlist is None:
            return []
        
        return [item.stock_code for item in watchlist.items]
    
    def get_stocks(self, watchlist_id: str = "default") -> List[Dict[str, Any]]:
        """
        取得觀察清單中的股票列表（包含詳細資訊）
        
        Args:
            watchlist_id: 觀察清單ID
        
        Returns:
            股票列表，每個項目包含 stock_code, stock_name, added_at, source 等
        """
        watchlist = self._load_watchlist(watchlist_id)
        if watchlist is None:
            return []
        
        return [
            {
                'stock_code': item.stock_code,
                'stock_name': item.stock_name,
                'added_at': item.added_at,
                'source': item.source,
                'notes': item.notes,
                'tags': item.tags,
                'source_id': item.source_id,
                'decision_identity': item.decision_identity.to_dict(),
                'research_bookmark': item.research_bookmark,
                'review_source_identity': item._review_source_identity,
            }
            for item in watchlist.items
        ]

    def get_review_snapshot(
        self, watchlist_id: str = "default"
    ) -> WatchlistReviewSnapshot:
        """讀取候選列及私人查看狀態一次，回傳同一 revision 的既有欄位投影。"""

        try:
            watchlist = self._load_watchlist(watchlist_id)
        except Exception as exc:
            return WatchlistReviewSnapshot(
                status="unavailable",
                revision=None,
                error_code=type(exc).__name__,
            )
        if watchlist is None:
            return WatchlistReviewSnapshot(status="missing", revision=None)
        return self._review_from_watchlist(watchlist)

    @staticmethod
    def _review_from_watchlist(watchlist: Watchlist) -> WatchlistReviewSnapshot:
        revision = watchlist.revision
        if revision is not None and (type(revision) is not int or revision < 0):
            return WatchlistReviewSnapshot(
                status="unavailable",
                revision=None,
                error_code="invalid_revision",
            )

        identities = [item._review_source_identity for item in watchlist.items]
        identity_keys: list[tuple[str, str] | None] = []
        counts: dict[tuple[str, str], int] = {}
        for identity in identities:
            key = None
            if (
                type(identity) is WatchlistReviewSourceIdentity
                and type(identity.stock_code) is str
                and type(identity.item_sha256) is str
                and len(identity.item_sha256) == 64
                and all(character in "0123456789abcdef" for character in identity.item_sha256)
            ):
                key = (identity.stock_code, identity.item_sha256)
                counts[key] = counts.get(key, 0) + 1
            identity_keys.append(key)

        rows = []
        for position, item in enumerate(watchlist.items):
            identity = identities[position]
            identity_key = identity_keys[position]
            status = review_status_from_extension(
                item._storage_extensions.get(REVIEW_EXTENSION), identity
            )
            if (
                type(identity) is WatchlistReviewSourceIdentity
                and (
                    identity_key is None
                    or identity.stock_code != item.stock_code
                    or counts.get(identity_key, 0) != 1
                )
            ):
                status = "unknown"
            rows.append(
                WatchlistReviewSnapshotRow(
                    position=position,
                    stock_code=item.stock_code,
                    stock_name=item.stock_name,
                    added_at=item.added_at,
                    source=item.source,
                    notes=item.notes,
                    tags=tuple(deepcopy(item.tags or [])),
                    source_id=item.source_id,
                    decision_identity=item.decision_identity,
                    research_bookmark=deepcopy(item.research_bookmark),
                    source_identity=(identity if identity_key is not None else None),
                    review_status=status,
                )
            )
        return WatchlistReviewSnapshot(
            status="loaded",
            revision=revision,
            rows=tuple(rows),
        )

    def _review_writer_allowed(self) -> bool:
        """基礎／legacy service 不授私人查看狀態 writer。"""
        return False

    def _require_review_writer(self) -> None:
        raise WatchlistReviewStateError("review_personal_writer_not_active")

    @staticmethod
    def _review_item_index(items, code: str, identity: WatchlistReviewSourceIdentity) -> int:
        if type(identity) is not WatchlistReviewSourceIdentity or identity.stock_code != code:
            raise WatchlistReviewStateError("review_source_identity_mismatch")
        matches = [index for index, item in enumerate(items)
                   if isinstance(item, dict) and item.get("stock_code", item.get("證券代號")) == code
                   and review_source_identity(item) == identity]
        if len(matches) != 1:
            raise WatchlistReviewStateError("review_item_missing_ambiguous_or_changed")
        return matches[0]

    def get_review_state(self, stock_code: str, expected_source_identity: WatchlistReviewSourceIdentity,
                         *, watchlist_id: str = "default") -> WatchlistReviewState:
        """沿原讀取守衛取得理由／狀態與 CAS revision，不初始化 writer。"""
        watchlist = self._load_watchlist(watchlist_id)
        if watchlist is None:
            raise WatchlistReviewStateError("review_watchlist_missing")
        matches = [item for item in watchlist.items if item.stock_code == stock_code
                   and item._review_source_identity == expected_source_identity]
        if type(expected_source_identity) is not WatchlistReviewSourceIdentity or len(matches) != 1:
            raise WatchlistReviewStateError("review_item_missing_ambiguous_or_changed")
        item = matches[0]
        # 只讀 extension 與 notes；身份沿原 raw payload 捕獲，不把 typed defaults 回寫。
        extension = item._storage_extensions.get(REVIEW_EXTENSION)
        state: ReviewState = "pending"
        if extension is not None:
            if (not isinstance(extension, dict) or extension.get("schema_version") != "baldr.watchlist-review.v1"
                    or extension.get("state") not in {"pending", "confirmed", "deferred"}
                    or extension.get("source_identity_sha256") != expected_source_identity.item_sha256):
                raise WatchlistReviewStateError("review_extension_identity_or_schema_mismatch")
            state = extension["state"]
        return WatchlistReviewState(expected_source_identity, item.notes, state, watchlist.revision,
                                   self._review_writer_allowed())

    def save_review_state(self, stock_code: str, *, reason: str, state: ReviewState,
                          expected_revision: int, sourcepins: WatchlistReviewSourceIdentity,
                          watchlist_id: str = "default",
                          cancel_callback: Callable[[], bool] | None = None) -> WatchlistReviewState:
        """同步 CAS 更新單列私人 annotation；交易進入後不交回 UI event loop。"""
        if type(expected_revision) is not int or expected_revision < 1:
            raise WatchlistReviewStateError("review_expected_revision_required")
        if cancel_callback is not None and cancel_callback():
            raise WatchlistReviewStateError("review_cancelled")
        self._require_review_writer()
        assert self.repository is not None
        with self._writer_guard():
            repository_id = self._repository_watchlist_id(watchlist_id)
            current = self.repository.get_current(repository_id)
            if current is None or current["is_deleted"]:
                raise WatchlistReviewStateError("review_watchlist_missing")
            if current["revision"] != expected_revision:
                raise WatchlistReviewStateError("review_revision_conflict")
            payload = deepcopy(current["payload"])
            index = self._review_item_index(payload["items"], stock_code, sourcepins)
            payload["items"][index] = with_review_state(payload["items"][index], reason, state)
            if cancel_callback is not None and cancel_callback():
                raise WatchlistReviewStateError("review_cancelled")
            revision = self.repository.save(
                repository_id, payload, expected_revision=expected_revision,
                source_hash=current["source_hash"], operation="private_review_updated",
            )
        return read_review_state(payload["items"][index], revision=revision, writable=True)

    def get_same_source_change(self, stock_code: str, expected_source_identity: WatchlistReviewSourceIdentity,
                               *, before_revision: int, after_revision: int,
                               watchlist_id: str = "default") -> WatchlistSavedChange:
        """只查兩個明示保存 revision；缺來源／帳戶保持未知。"""
        # 重用 adapter 的來源／activation 讀取核驗。
        self.get_review_state(stock_code, expected_source_identity, watchlist_id=watchlist_id)
        if self.repository is None or type(before_revision) is not int or type(after_revision) is not int:
            return WatchlistSavedChange("unknown", before_revision, after_revision)
        snapshots = {entry["revision"]: entry for entry in self.repository.iter_revisions(
            self._repository_watchlist_id(watchlist_id), include_payload=True)
            if entry["revision"] in {before_revision, after_revision} and not entry["is_deleted"]}
        if set(snapshots) != {before_revision, after_revision}:
            return WatchlistSavedChange("unknown", before_revision, after_revision)
        after_items = snapshots[after_revision]["payload"]["items"]
        after_index = self._review_item_index(after_items, stock_code, expected_source_identity)
        after = after_items[after_index]
        before_items = [item for item in snapshots[before_revision]["payload"]["items"]
                        if item.get("stock_code") == stock_code and all(item.get(key) == after.get(key)
                        for key in ("source", "source_id", "account_id"))]
        if len(before_items) != 1:
            return WatchlistSavedChange("unknown", before_revision, after_revision)
        return compare_saved_items(before_items[0], after, before_revision=before_revision,
                                   after_revision=after_revision)

    def add_research_bookmark(
        self,
        bookmark: "DailyMarketResearchBookmark | OriginalStockRankingBookmark | DailyMarketTechnicalUniverseV4Bookmark | DailyMarketTechnicalOfficialDispositionBookmarkV1 | DailyMarketTechnicalOfficialDispositionMaBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2 | DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3 | PersonalH20ResearchBookmark | DailyMarketTechnicalUniversePriceBookmarkV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2 | Dict[str, Any]",
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> DailyMarketResearchBookmarkMutationResult:
        """保存一筆不可變研究收藏，不按股票代號去重。"""

        composite_schema = getattr(bookmark, "schema_version", None)
        if composite_schema == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
            from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
                DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
            )
            if type(bookmark) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
                raise DailyMarketResearchBookmarkError(
                    "composite_bookmark_v2_type_invalid", "V2 複合收藏必須使用正式 typed envelope。"
                )
            bookmark_payload: Any = bookmark.to_dict()
        elif composite_schema == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
            from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
                DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
            )
            if type(bookmark) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
                raise DailyMarketResearchBookmarkError(
                    "composite_bookmark_type_invalid", "複合收藏必須使用正式 typed envelope。"
                )
            bookmark_payload = bookmark.to_dict()
        elif isinstance(bookmark, (DailyMarketResearchBookmark, OriginalStockRankingBookmark, DailyMarketTechnicalUniverseV4Bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1, DailyMarketTechnicalOfficialDispositionMaBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3, PersonalH20ResearchBookmark, DailyMarketTechnicalUniversePriceBookmarkV1)):
            bookmark_payload = bookmark.to_dict()
        else:
            bookmark_payload = bookmark
        verified_bookmark = decode_daily_market_research_bookmark(bookmark_payload)
        if getattr(verified_bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
            from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
                DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
            )
            if type(verified_bookmark) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
                raise DailyMarketResearchBookmarkError(
                    "composite_bookmark_v2_type_invalid", "V2 複合收藏解碼結果型別不符。"
                )
            storage_identity = verified_bookmark.view_bookmark_identity_sha256
        elif getattr(verified_bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
            from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
                DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
            )
            if not isinstance(verified_bookmark, DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1):
                raise DailyMarketResearchBookmarkError(
                    "composite_bookmark_type_invalid", "複合收藏解碼結果型別不符。"
                )
            storage_identity = verified_bookmark.envelope_identity_sha256
        elif isinstance(verified_bookmark, (DailyMarketResearchBookmark, OriginalStockRankingBookmark, DailyMarketTechnicalUniverseV4Bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1, DailyMarketTechnicalOfficialDispositionMaBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3, PersonalH20ResearchBookmark, DailyMarketTechnicalUniversePriceBookmarkV1)):
            storage_identity = verified_bookmark.bookmark_id
        else:
            raise DailyMarketResearchBookmarkError(
                "research_bookmark_type_unsupported", "不支援的研究收藏型別。"
            )
        expected_source = _bookmark_source(verified_bookmark)
        current = self._load_watchlist(watchlist_id)
        if current is None:
            current = Watchlist(
                name="預設觀察清單" if watchlist_id == "default" else watchlist_id,
                items=[],
                created_at=datetime.now().isoformat(),
                updated_at=datetime.now().isoformat(),
            )

        expected_payload = verified_bookmark.to_dict()
        for item in current.items:
            raw = item.research_bookmark
            raw_id = _bookmark_payload_id(raw)
            if raw_id == storage_identity:
                try:
                    existing = decode_daily_market_research_bookmark(raw)
                except DailyMarketResearchBookmarkError as exc:
                    return DailyMarketResearchBookmarkMutationResult(
                        status="conflict",
                        code=exc.code,
                        message="同一 bookmark_id 已有無法驗證的收藏；未覆寫。",
                        bookmark_id=storage_identity,
                        watchlist_id=watchlist_id,
                        revision=current.revision,
                    )
                if (
                    existing.to_dict() == expected_payload
                    and item.stock_code == verified_bookmark.stock_code
                    and item.stock_name == _bookmark_item_name(verified_bookmark)
                    and item.source == expected_source
                    and item.source_id == storage_identity
                ):
                    return DailyMarketResearchBookmarkMutationResult(
                        status="already_present",
                        code="bookmark_already_present",
                        message="相同研究收藏已存在，沒有新增 revision。",
                        bookmark_id=storage_identity,
                        watchlist_id=watchlist_id,
                        revision=current.revision,
                    )
                return DailyMarketResearchBookmarkMutationResult(
                    status="conflict",
                    code="bookmark_identity_conflict",
                    message="相同收藏身份對應不同內容；未覆寫既有收藏。",
                    bookmark_id=storage_identity,
                    watchlist_id=watchlist_id,
                    revision=current.revision,
                )
            if item.source_id == storage_identity:
                return DailyMarketResearchBookmarkMutationResult(
                    status="conflict",
                    code="bookmark_source_id_conflict",
                    message="bookmark_id 已被另一種觀察清單項目使用；未覆寫。",
                    bookmark_id=storage_identity,
                    watchlist_id=watchlist_id,
                    revision=current.revision,
                )

        current.items.append(
            WatchlistItem(
                stock_code=verified_bookmark.stock_code,
                stock_name=_bookmark_item_name(verified_bookmark),
                added_at=datetime.now().isoformat(),
                source=expected_source,
                source_id=storage_identity,
                research_bookmark=expected_payload,
            )
        )
        self._save_watchlist(
            watchlist_id,
            current,
            operation="research_bookmark_added",
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
        return DailyMarketResearchBookmarkMutationResult(
            status="added",
            code="bookmark_added",
            message=(
                "已保存個人 H20 研究收藏。"
                if isinstance(verified_bookmark, PersonalH20ResearchBookmark)
                else "已保存封存月營收研究收藏。"
                if type(verified_bookmark) is DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3
                else "已保存每日市場研究收藏。"
            ),
            bookmark_id=storage_identity,
            watchlist_id=watchlist_id,
            revision=current.revision,
        )

    def add_composite_research_bookmark(
        self,
        envelope: "DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1",
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> DailyMarketResearchBookmarkMutationResult:
        """沿既有 JSON 與明示 COW writer 保存精確複合收藏。"""
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
        )
        if type(envelope) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
            raise DailyMarketResearchBookmarkError(
                "composite_bookmark_type_invalid", "複合收藏必須使用 typed envelope。"
            )
        checked = DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1.from_json(
            envelope.to_json()
        )
        return self.add_research_bookmark(
            checked, watchlist_id, revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )

    def add_composite_research_bookmark_v2(
        self,
        envelope: "DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2",
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> DailyMarketResearchBookmarkMutationResult:
        """沿既有 watchlist writer 保存已驗證的 V2 複合 UI 狀態。"""
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
        )
        if type(envelope) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
            raise DailyMarketResearchBookmarkError(
                "composite_bookmark_v2_type_invalid", "V2 複合收藏必須使用 typed envelope。"
            )
        checked = DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2.from_json(
            envelope.to_json()
        )
        return self.add_research_bookmark(
            checked, watchlist_id, revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )

    def add_rank_research_bookmark(
        self,
        bookmark: OriginalStockRankingBookmark | Dict[str, Any],
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> DailyMarketResearchBookmarkMutationResult:
        """將已驗證的原始排名收藏寫入既有 Watchlist ledger。"""

        verified = decode_daily_market_research_bookmark(
            bookmark.to_dict() if isinstance(bookmark, OriginalStockRankingBookmark) else bookmark
        )
        if not isinstance(verified, OriginalStockRankingBookmark):
            raise DailyMarketResearchBookmarkError(
                "bookmark_schema_mismatch", "rank bookmark API 僅接受原始排名 v2 收藏"
            )
        return self.add_research_bookmark(
            verified,
            watchlist_id,
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )

    def get_research_bookmark(
        self,
        bookmark_id: str,
        watchlist_id: str = "default",
    ) -> "DailyMarketResearchBookmark | OriginalStockRankingBookmark | DailyMarketTechnicalUniverseV4Bookmark | DailyMarketTechnicalOfficialDispositionBookmarkV1 | DailyMarketTechnicalOfficialDispositionMaBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1 | DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2 | DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3 | PersonalH20ResearchBookmark | DailyMarketTechnicalUniversePriceBookmarkV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1 | DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2 | None":
        """讀取指定收藏身份；符合 ID 但格式錯誤的 payload 會拒絕讀取。"""

        identity = str(bookmark_id or "").strip()
        if not identity:
            return None
        current = self._load_watchlist(watchlist_id)
        if current is None:
            return None
        matches = [
            item
            for item in current.items
            if isinstance(item.research_bookmark, dict)
            and _bookmark_payload_id(item.research_bookmark) == identity
        ]
        if not matches:
            return None
        if len(matches) != 1:
            raise DailyMarketResearchBookmarkError(
                "bookmark_identity_ambiguous", "bookmark_id 在觀察清單內重複，拒絕猜選項目。"
            )
        item = matches[0]
        if (
            item.source not in _RESEARCH_BOOKMARK_SOURCES
            or item.source_id != identity
        ):
            raise DailyMarketResearchBookmarkError(
                "bookmark_item_identity_mismatch", "收藏項目的 source/source_id 與 bookmark_id 不一致。"
            )
        bookmark = decode_daily_market_research_bookmark(item.research_bookmark)
        if item.source != _bookmark_source(bookmark):
            raise DailyMarketResearchBookmarkError(
                "bookmark_item_identity_mismatch", "bookmark source 與 schema/source 不符"
            )
        if bookmark.stock_code != item.stock_code or _bookmark_item_name(bookmark) != item.stock_name:
            raise DailyMarketResearchBookmarkError(
                "bookmark_item_stock_mismatch", "收藏 payload 與 watchlist item 的股票身份不一致。"
            )
        return bookmark

    def read_composite_research_bookmark(
        self, envelope_identity_sha256: str, watchlist_id: str = "default"
    ) -> "DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1 | None":
        """只讀回 typed envelope；不在 Watchlist 解讀為一般個股 context。"""
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
        )
        bookmark = self.get_research_bookmark(envelope_identity_sha256, watchlist_id)
        if bookmark is None:
            return None
        if type(bookmark) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1:
            raise DailyMarketResearchBookmarkError(
                "composite_bookmark_required", "指定身份不是官方市場條件研究收藏。"
            )
        return bookmark

    def read_composite_research_bookmark_v2(
        self, view_bookmark_identity_sha256: str, watchlist_id: str = "default"
    ) -> "DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2 | None":
        """依精確 V2 envelope identity 讀回 typed 複合收藏。"""
        from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
            DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
        )
        bookmark = self.get_research_bookmark(view_bookmark_identity_sha256, watchlist_id)
        if bookmark is None:
            return None
        if type(bookmark) is not DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
            raise DailyMarketResearchBookmarkError(
                "composite_bookmark_v2_required", "指定身份不是 V2 官方市場條件複合研究收藏。"
            )
        return bookmark

    def get_rank_research_bookmark_context(
        self,
        bookmark_id: str,
        *,
        db_path: str | Path,
        watchlist_id: str = "default",
    ) -> RankResearchBookmarkReadResult:
        """驗證收藏 payload 後，依 pins 唯讀取回原始排名列。"""

        identity = str(bookmark_id or "").strip()
        current = self._load_watchlist(watchlist_id)
        revision = current.revision if current is not None else None
        if not identity or current is None:
            return RankResearchBookmarkReadResult(
                status="missing", code="bookmark_not_found", message="找不到排名收藏。",
                bookmark_id=identity, source_id=identity, watchlist_revision=revision,
            )
        matches = [
            item for item in current.items
            if isinstance(item.research_bookmark, dict)
            and _bookmark_payload_id(item.research_bookmark) == identity
        ]
        if not matches:
            return RankResearchBookmarkReadResult(
                status="missing", code="bookmark_not_found", message="找不到排名收藏。",
                bookmark_id=identity, source_id=identity, watchlist_revision=revision,
            )
        if len(matches) != 1:
            return RankResearchBookmarkReadResult(
                status="source_refused", code="bookmark_identity_ambiguous",
                message="排名收藏身份不唯一，拒絕讀回。", bookmark_id=identity,
                source_id=identity, watchlist_revision=revision,
            )
        raw = matches[0].research_bookmark
        assert isinstance(raw, dict)
        if raw.get("schema_version") != "daily-market-research-bookmark.v2":
            return RankResearchBookmarkReadResult(
                status="unsupported_version", code="bookmark_schema_mismatch",
                message="此收藏不是支援的原始排名版本。", bookmark_id=identity,
                source_id=identity, watchlist_revision=revision,
            )
        try:
            bookmark = self.get_research_bookmark(identity, watchlist_id)
            if not isinstance(bookmark, OriginalStockRankingBookmark):
                raise DailyMarketResearchBookmarkError(
                    "bookmark_schema_mismatch", "payload 不是原始排名收藏"
                )
            rank_context = bookmark.context.rank_context
            if rank_context is None:
                raise DailyMarketResearchBookmarkError(
                    "bookmark_rank_context_missing", "排名收藏缺少 pinned context"
                )
            from app_module.original_stock_ranking import (
                read_original_stock_ranking_row_from_context,
            )

            row = read_original_stock_ranking_row_from_context(rank_context, db_path=db_path)
        except DailyMarketResearchBookmarkError as exc:
            status = _rank_bookmark_error_status(exc.code)
            return RankResearchBookmarkReadResult(
                status=status, code=exc.code, message=str(exc),
                bookmark_id=identity, source_id=identity,
                payload_sha256=str(raw.get("payload_sha256") or ""),
                watchlist_revision=revision,
            )
        except OriginalStockRankingError as exc:
            status = _rank_bookmark_error_status(exc.code)
            return RankResearchBookmarkReadResult(
                status=status, code=exc.code, message=str(exc),
                bookmark_id=identity, source_id=identity,
                payload_sha256=str(raw.get("payload_sha256") or ""),
                watchlist_revision=revision,
            )
        return RankResearchBookmarkReadResult(
            status="loaded", code="rank_bookmark_loaded",
            message="已從 pinned manifest 讀回排名來源。",
            bookmark_id=identity, source_id=identity,
            payload_sha256=bookmark.payload_sha256, bookmark=bookmark,
            context=bookmark.context, row=row, watchlist_revision=revision,
        )

    def get_research_bookmark_context(
        self,
        bookmark_id: str,
        watchlist_id: str = "default",
        *,
        db_path: str | Path | None = None,
    ):
        """以 watchlist 來源重建 pinned context，不建立 Advice 身份。"""

        bookmark = self.get_research_bookmark(bookmark_id, watchlist_id)
        if getattr(bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2:
            from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v2 import (
                DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2,
            )
            if type(bookmark) is DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2:
                raise DailyMarketResearchBookmarkError(
                    "composite_bookmark_v2_typed_reopen_required",
                    "V2 官方市場條件複合收藏須沿專用 view/session 路徑重開，不轉成一般 context。",
                )
            raise DailyMarketResearchBookmarkError(
                "composite_bookmark_v2_type_invalid", "V2 複合收藏解碼結果型別不符。"
            )
        if getattr(bookmark, "schema_version", None) == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V1:
            from app_module.daily_market_technical_official_disposition_composite_bookmark_storage_v1 import (
                DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1,
            )
            if isinstance(bookmark, DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1):
                raise DailyMarketResearchBookmarkError(
                    "composite_bookmark_typed_reopen_required",
                    "官方市場條件研究收藏須沿原查詢、頁面及保存來源精確重開，不轉成一般個股研究。",
                )
            raise DailyMarketResearchBookmarkError(
                "composite_bookmark_type_invalid", "複合收藏解碼結果型別不符。"
            )
        if isinstance(bookmark, (DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3)):
            raise DailyMarketResearchBookmarkError(
                "technical_official_revenue_bookmark_typed_reopen_required",
                "月營收收藏須沿原查詢與固定來源核驗重開，不能轉成一般研究 context。",
            )
        if isinstance(bookmark, DailyMarketTechnicalOfficialDispositionMaBookmarkV1):
            raise DailyMarketResearchBookmarkError(
                "technical_official_ma_bookmark_typed_reopen_required",
                "MA 複合收藏須從原查詢與固定來源重新核驗，不能轉成一般研究 context。",
            )
        if isinstance(bookmark, DailyMarketTechnicalUniversePriceBookmarkV1):
            raise DailyMarketResearchBookmarkError(
                "technical_price_bookmark_typed_reopen_required",
                "價格研究收藏必須以原價格查詢重新核驗，不能轉一般研究報告。",
            )
        if isinstance(bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1):
            raise DailyMarketResearchBookmarkError(
                "technical_official_bookmark_typed_reopen_required",
                "官方對照收藏須從原保存來源重新核驗，不轉成一般研究 context。",
            )
        if isinstance(bookmark, PersonalH20ResearchBookmark):
            raise DailyMarketResearchBookmarkError(
                "personal_h20_bookmark_typed_reopen_required",
                "H20 收藏需明示個人模型設定與市場資料根，沿原 manifest 唯讀重開。",
            )
        if isinstance(bookmark, DailyMarketTechnicalUniverseV4Bookmark):
            raise DailyMarketResearchBookmarkError(
                "technical_universe_bookmark_typed_reopen_required",
                "完整母體收藏需沿原五規則查詢重開，不能轉成舊每日個股 context。",
            )
        if isinstance(bookmark, OriginalStockRankingBookmark):
            if db_path is None:
                raise DailyMarketResearchBookmarkError(
                    "bookmark_source_db_required", "排名收藏讀回需要明確的唯讀 DB 路徑以執行來源防護"
                )
            result = self.get_rank_research_bookmark_context(
                bookmark_id, db_path=db_path, watchlist_id=watchlist_id
            )
            if not result.succeeded or result.context is None:
                raise DailyMarketResearchBookmarkError(result.code, result.message)
            return result.context
        if bookmark is None:
            return None
        if not isinstance(bookmark, DailyMarketResearchBookmark):
            raise DailyMarketResearchBookmarkError(
                "research_bookmark_type_unsupported", "不支援的一般研究收藏型別。"
            )
        return bookmark.context

    def get_technical_universe_research_bookmark_state(
        self, bookmark_id: str, watchlist_id: str = "default", *, cancel_callback=None,
    ):
        """沿固定 full-N 收藏來源核驗重開；不轉成舊每日 context 或重新產製。"""
        from app_module.daily_market_technical_universe_v4_bookmark import (
            read_daily_market_technical_universe_v4_bookmark,
        )
        bookmark = self.get_research_bookmark(bookmark_id, watchlist_id)
        if not isinstance(bookmark, DailyMarketTechnicalUniverseV4Bookmark):
            raise DailyMarketResearchBookmarkError(
                "technical_universe_bookmark_required", "找不到指定的五規則完整母體收藏。",
            )
        return read_daily_market_technical_universe_v4_bookmark(bookmark, cancel_callback=cancel_callback)

    def get_personal_h20_research_bookmark_state(
        self,
        bookmark_id: str,
        watchlist_id: str = "default",
        *,
        config_path: str | Path,
        market_root: str | Path,
        prediction_reader: Callable[..., Mapping[str, Any]],
        cancel_callback: Callable[[], bool] | None = None,
    ) -> PersonalH20ResearchBookmarkState:
        """以明示設定與 root 沿收藏原 manifest 重開 H20；不查 current pointer。"""

        bookmark = self.get_research_bookmark(bookmark_id, watchlist_id)
        if not isinstance(bookmark, PersonalH20ResearchBookmark):
            raise DailyMarketResearchBookmarkError(
                "personal_h20_bookmark_required", "找不到指定的 H20 研究收藏。"
            )
        return read_personal_h20_research_bookmark(
            bookmark,
            config_path=Path(config_path),
            market_root=Path(market_root),
            prediction_reader=prediction_reader,
            cancel_callback=cancel_callback,
        )

    def remove_research_bookmark(
        self,
        bookmark_id: str,
        watchlist_id: str = "default",
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> DailyMarketResearchBookmarkMutationResult:
        """只移除一筆身份完全相符的收藏，並回傳可用的復原 token。"""

        identity = str(bookmark_id or "").strip()
        if not identity:
            return DailyMarketResearchBookmarkMutationResult(
                status="not_found",
                code="bookmark_id_missing",
                message="缺少研究收藏 bookmark_id。",
                bookmark_id="",
                watchlist_id=watchlist_id,
            )
        current = self._load_watchlist(watchlist_id)
        if current is None:
            return DailyMarketResearchBookmarkMutationResult(
                status="not_found",
                code="bookmark_not_found",
                message="找不到指定研究收藏。",
                bookmark_id=identity,
                watchlist_id=watchlist_id,
            )
        matches: list[tuple[int, WatchlistItem, Union[DailyMarketResearchBookmark, OriginalStockRankingBookmark, DailyMarketTechnicalUniverseV4Bookmark, DailyMarketTechnicalOfficialDispositionBookmarkV1, DailyMarketTechnicalOfficialDispositionMaBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV1, DailyMarketTechnicalOfficialDispositionRevenueBookmarkV2, DailyMarketTechnicalOfficialDispositionRevenueArchivedBookmarkV3, PersonalH20ResearchBookmark, DailyMarketTechnicalUniversePriceBookmarkV1, "DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV1", "DailyMarketTechnicalOfficialDispositionCompositeViewBookmarkEnvelopeV2"]]] = []
        for index, item in enumerate(current.items):
            raw = item.research_bookmark
            if not isinstance(raw, dict) or _bookmark_payload_id(raw) != identity:
                continue
            bookmark = decode_daily_market_research_bookmark(raw)
            if (
                item.source != _bookmark_source(bookmark)
                or item.source_id != identity
                or bookmark.stock_code != item.stock_code
                or _bookmark_item_name(bookmark) != item.stock_name
            ):
                return DailyMarketResearchBookmarkMutationResult(
                    status="conflict",
                    code="bookmark_item_identity_mismatch",
                    message="收藏列身份不一致；未移除任何項目。",
                    bookmark_id=identity,
                    watchlist_id=watchlist_id,
                    revision=current.revision,
                )
            matches.append((index, item, bookmark))
        if not matches:
            return DailyMarketResearchBookmarkMutationResult(
                status="not_found",
                code="bookmark_not_found",
                message="找不到指定研究收藏。",
                bookmark_id=identity,
                watchlist_id=watchlist_id,
                revision=current.revision,
            )
        if len(matches) != 1:
            return DailyMarketResearchBookmarkMutationResult(
                status="conflict",
                code="bookmark_identity_ambiguous",
                message="bookmark_id 重複；未移除任何項目。",
                bookmark_id=identity,
                watchlist_id=watchlist_id,
                revision=current.revision,
            )
        index, item, _bookmark = matches[0]
        token = DailyMarketResearchBookmarkRestoreToken(
            watchlist_id=watchlist_id,
            bookmark_id=identity,
            item_payload_json=json.dumps(
                item.to_storage_mapping(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ),
            item_index=index,
        )
        current.items.pop(index)
        self._save_watchlist(
            watchlist_id,
            current,
            operation="research_bookmark_removed",
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
        return DailyMarketResearchBookmarkMutationResult(
            status="removed",
            code="bookmark_removed",
            message="已移除指定研究收藏；可用 restore_token 復原。",
            bookmark_id=identity,
            watchlist_id=watchlist_id,
            revision=current.revision,
            restore_token=token,
        )

    def restore_research_bookmark(
        self,
        token: DailyMarketResearchBookmarkRestoreToken,
        watchlist_id: str | None = None,
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> DailyMarketResearchBookmarkMutationResult:
        """依 token 回復原收藏項目，不覆寫其他項目。"""

        if not isinstance(token, DailyMarketResearchBookmarkRestoreToken):
            raise TypeError("restore_research_bookmark 需要原始 remove result 的 restore_token")
        destination = str(watchlist_id or token.watchlist_id)
        if destination != token.watchlist_id:
            return DailyMarketResearchBookmarkMutationResult(
                status="conflict",
                code="bookmark_restore_watchlist_mismatch",
                message="restore_token 只能回復到原觀察清單。",
                bookmark_id=token.bookmark_id,
                watchlist_id=destination,
            )
        try:
            payload = json.loads(token.item_payload_json)
        except (TypeError, json.JSONDecodeError) as exc:
            raise DailyMarketResearchBookmarkError(
                "bookmark_restore_token_invalid", "restore_token item payload 無法解析。"
            ) from exc
        if not isinstance(payload, dict):
            raise DailyMarketResearchBookmarkError(
                "bookmark_restore_token_invalid", "restore_token item payload 必須是 object。"
            )
        bookmark_payload = payload.get("research_bookmark")
        bookmark = decode_daily_market_research_bookmark(bookmark_payload)
        restored_identity = (
            getattr(bookmark, "view_bookmark_identity_sha256", None)
            if getattr(bookmark, "schema_version", None)
            == COMPOSITE_VIEW_BOOKMARK_ENVELOPE_SCHEMA_V2
            else getattr(bookmark, "bookmark_id", None)
        )
        if (
            restored_identity != token.bookmark_id
            or payload.get("source") != _bookmark_source(bookmark)
            or payload.get("source_id") != token.bookmark_id
            or payload.get("stock_code") != bookmark.stock_code
            or payload.get("stock_name") != _bookmark_item_name(bookmark)
        ):
            raise DailyMarketResearchBookmarkError(
                "bookmark_restore_identity_mismatch", "restore_token 與 bookmark item identity 不一致。"
            )
        current = self._load_watchlist(destination)
        if current is None:
            return DailyMarketResearchBookmarkMutationResult(
                status="not_found",
                code="watchlist_not_found",
                message="原觀察清單已不存在，無法回復收藏。",
                bookmark_id=token.bookmark_id,
                watchlist_id=destination,
            )
        for item in current.items:
            raw = item.research_bookmark
            raw_id = _bookmark_payload_id(raw)
            if raw_id == token.bookmark_id:
                try:
                    existing = decode_daily_market_research_bookmark(raw)
                except DailyMarketResearchBookmarkError as exc:
                    return DailyMarketResearchBookmarkMutationResult(
                        status="conflict",
                        code=exc.code,
                        message="目前已有同 identity 的無效收藏；未覆寫。",
                        bookmark_id=token.bookmark_id,
                        watchlist_id=destination,
                        revision=current.revision,
                    )
                if (
                    item.source != _bookmark_source(existing)
                    or item.source_id != token.bookmark_id
                    or item.stock_code != existing.stock_code
                    or item.stock_name != _bookmark_item_name(existing)
                ):
                    return DailyMarketResearchBookmarkMutationResult(
                        status="conflict",
                        code="bookmark_item_identity_mismatch",
                        message="目前同 identity 收藏列的外層欄位不一致；未覆寫。",
                        bookmark_id=token.bookmark_id,
                        watchlist_id=destination,
                        revision=current.revision,
                    )
                if existing.to_dict() == bookmark.to_dict():
                    return DailyMarketResearchBookmarkMutationResult(
                        status="already_present",
                        code="bookmark_already_present",
                        message="相同研究收藏已存在，沒有新增 revision。",
                        bookmark_id=token.bookmark_id,
                        watchlist_id=destination,
                        revision=current.revision,
                    )
                return DailyMarketResearchBookmarkMutationResult(
                    status="conflict",
                    code="bookmark_identity_conflict",
                    message="同 bookmark_id 已有不同內容；未覆寫。",
                    bookmark_id=token.bookmark_id,
                    watchlist_id=destination,
                    revision=current.revision,
                )
        restored_item = WatchlistItem.from_mapping(payload)
        if (
            restored_item.source != _bookmark_source(bookmark)
            or restored_item.source_id != token.bookmark_id
            or restored_item.stock_code != bookmark.stock_code
        ):
            raise DailyMarketResearchBookmarkError(
                "bookmark_restore_identity_mismatch", "restore_token item 欄位與 bookmark payload 不一致。"
            )
        index = max(0, min(token.item_index, len(current.items)))
        current.items.insert(index, restored_item)
        self._save_watchlist(
            destination,
            current,
            operation="research_bookmark_restored",
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
        return DailyMarketResearchBookmarkMutationResult(
            status="restored",
            code="bookmark_restored",
            message="已回復指定研究收藏。",
            bookmark_id=token.bookmark_id,
            watchlist_id=destination,
            revision=current.revision,
        )

    def bind_stock_decision_identity(
        self,
        stock_code: str,
        decision_identity: DecisionIdentity | Dict[str, Any],
        *,
        expected_source_id: str = "",
        watchlist_id: str = "default",
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> bool:
        """把使用者明確選定的推薦來源寫回既有候選池項目。

        這是 legacy／unknown item 的 explicit repair path；若同股有多列且
        無法用既有 source_id 唯一定位，直接拒絕，不以最新結果或第一列猜測。
        """

        code = str(stock_code or "").strip()
        if not code:
            return False
        identity = DecisionIdentity.from_mapping(
            decision_identity,
            default_stock_code=code,
        )
        if not identity.is_linked:
            raise ValueError("需要完整的 result_id + stock_code 才能綁定推薦來源")

        watchlist = self._load_watchlist(watchlist_id)
        if watchlist is None:
            return False
        candidates = [item for item in watchlist.items if item.stock_code == code]
        expected_source = str(expected_source_id or "").strip()
        if expected_source:
            candidates = [item for item in candidates if item.source_id == expected_source]
        if len(candidates) != 1:
            return False
        item = candidates[0]
        if item.decision_identity.is_linked and item.decision_identity != identity:
            raise ValueError("候選池既有推薦來源與選定來源衝突")
        if item.decision_identity == identity:
            return True
        item.decision_identity = identity
        # 保留既有 lineage；legacy 空值則填入已驗證的 result_id，讓舊顯示與
        # 新 typed identity 都能在重啟後讀回同一來源。
        if not item.source_id:
            item.source_id = identity.result_id
        self._save_watchlist(
            watchlist_id,
            watchlist,
            operation="identity_bound",
            revision_id=revision_id,
            continuity_event_id=continuity_event_id,
        )
        return True

    def list_watchlist_revisions(self, watchlist_id: str = "default") -> List[Dict[str, Any]]:
        """讀取 repository 歷史；JSON legacy writer 沒有虛構 history。"""

        if self.repository is None:
            return []
        return self.repository.list_revisions(self._repository_watchlist_id(watchlist_id))
    
    def list_watchlists(self) -> List[Dict[str, Any]]:
        """
        列出所有觀察清單
        
        Returns:
            觀察清單列表，每個項目包含 watchlist_id, name, item_count 等
        """
        watchlists = []
        ids = self._service_watchlist_ids()
        for watchlist_id in ids:
            try:
                watchlist = self._load_watchlist(watchlist_id)
                if watchlist:
                    watchlists.append({
                        'watchlist_id': watchlist_id,
                        'name': watchlist.name,
                        'item_count': len(watchlist.items),
                        'created_at': watchlist.created_at,
                        'updated_at': watchlist.updated_at,
                        'description': watchlist.description
                    })
            except:
                continue
        
        return watchlists
    
    def create_watchlist(
        self,
        name: str,
        description: str = ""
    ) -> str:
        """
        建立新的觀察清單
        
        Args:
            name: 清單名稱
            description: 描述
        
        Returns:
            觀察清單ID
        """
        # 高熵 ID 避免同一秒連續新建時互相覆寫；寫入仍在鎖內核對不存在。
        watchlist_id = f"watchlist_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uuid4().hex}"
        
        watchlist = Watchlist(
            name=name,
            items=[],
            created_at=datetime.now().isoformat(),
            updated_at=datetime.now().isoformat(),
            description=description
        )
        
        self._save_watchlist(watchlist_id, watchlist, operation="created", create_only=True)
        
        return watchlist_id
    
    def delete_watchlist(
        self,
        watchlist_id: str,
        *,
        revision_id: str | None = None,
        continuity_event_id: str | None = None,
    ) -> bool:
        self._require_active_writer()
        if watchlist_id == "default":
            return False
        watchlist_file = self._watchlist_file(watchlist_id)
        with self._writer_guard():
            if self.repository is not None:
                repository_watchlist_id = self._repository_watchlist_id(watchlist_id)
                loaded = self.repository.load(repository_watchlist_id)
                return (
                    self.repository.delete(
                        repository_watchlist_id,
                        expected_revision=loaded[1],
                        revision_id=revision_id,
                        continuity_event_id=continuity_event_id,
                    )
                    if loaded
                    else False
                )
            if watchlist_file.exists():
                watchlist_file.unlink()
                return True
            return False
