"""自選頁原來源研究收藏控制群。"""

from types import SimpleNamespace

from PySide6.QtWidgets import QGroupBox, QLabel, QVBoxLayout

from ui_qt.widgets.daily_market_technical_price_bookmark_controls_v1 import DailyMarketTechnicalPriceBookmarkControlsV1
from ui_qt.widgets.technical_universe_bookmark_controls import DailyMarketTechnicalUniverseV4BookmarkControls


def build_bookmark_controls(watchlist_service, next_actions_layout, secondary_actions_layout,
                            emit_technical, emit_price, create_more_actions_button):
    parts = SimpleNamespace()
    technical_bookmark_group = QGroupBox("完整母體技術研究收藏")
    technical_bookmark_group.setObjectName("watchlistTechnicalUniverseBookmarks")
    technical_bookmark_layout = QVBoxLayout(technical_bookmark_group)
    technical_bookmark_layout.setContentsMargins(8, 6, 8, 8)
    parts.technical_bookmark_controls = DailyMarketTechnicalUniverseV4BookmarkControls(
        watchlist_service,
        parent=technical_bookmark_group,
    )
    parts.technical_bookmark_controls.stateReady.connect(
        emit_technical
    )
    technical_bookmark_layout.addWidget(parts.technical_bookmark_controls)
    next_actions_layout.addWidget(technical_bookmark_group)
    price_bookmark_group = QGroupBox("原價格條件研究收藏")
    price_bookmark_group.setObjectName("watchlistTechnicalPriceBookmarks")
    price_bookmark_layout = QVBoxLayout(price_bookmark_group)
    parts.price_bookmark_controls = DailyMarketTechnicalPriceBookmarkControlsV1(
        watchlist_service, parent=price_bookmark_group,
    )
    parts.price_bookmark_controls.stateReady.connect(emit_price)
    price_bookmark_layout.addWidget(parts.price_bookmark_controls)
    next_actions_layout.addWidget(price_bookmark_group)
    parts.personal_h20_bookmark_group = QGroupBox("個人 H20 原保存研究收藏")
    parts.personal_h20_bookmark_group.setObjectName("watchlistPersonalH20Bookmarks")
    parts._personal_h20_bookmark_layout = QVBoxLayout(parts.personal_h20_bookmark_group)
    parts._personal_h20_bookmark_hint = QLabel("尚未指定個人研究設定。")
    parts._personal_h20_bookmark_hint.setWordWrap(True)
    parts._personal_h20_bookmark_layout.addWidget(parts._personal_h20_bookmark_hint)
    next_actions_layout.addWidget(parts.personal_h20_bookmark_group)
    parts.bookmarks_more_button = create_more_actions_button(
        targets=[
            technical_bookmark_group,
            price_bookmark_group,
            parts.personal_h20_bookmark_group,
        ],
        expanded=False,
        tooltip_collapsed="展開技術、價格與個人 H20 研究收藏",
        tooltip_expanded="收合技術、價格與個人 H20 研究收藏",
        accessible_name="研究收藏更多區塊",
    )
    parts.bookmarks_more_button.setObjectName("watchlistBookmarksMore")
    secondary_actions_layout.insertWidget(
        secondary_actions_layout.count() - 1,
        parts.bookmarks_more_button,
    )
    return parts
