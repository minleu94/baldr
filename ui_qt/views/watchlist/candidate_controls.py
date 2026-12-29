"""候選池操作與目前清單的搜尋控制項。"""

from types import SimpleNamespace

from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy


def build_candidate_controls(candidate_panel, candidate_layout, load_watchlist, show_add_dialog,
                             remove_selected, clear_watchlist, apply_candidate_search):
    parts = SimpleNamespace()
    watchlist_ops_group = QGroupBox("候選池操作")
    watchlist_ops_group.setObjectName("watchlistOpsGroup")
    watchlist_ops_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    parts.watchlist_ops_group = watchlist_ops_group
    watchlist_ops_layout = QHBoxLayout(watchlist_ops_group)
    parts.watchlist_ops_layout = watchlist_ops_layout
    watchlist_ops_layout.setSpacing(8)
    watchlist_ops_layout.setContentsMargins(8, 8, 8, 8)

    parts.refresh_btn = QPushButton("刷新")
    parts.refresh_btn.setProperty("variant", "secondary")
    parts.refresh_btn.setMinimumHeight(30)
    parts.refresh_btn.clicked.connect(load_watchlist)
    watchlist_ops_layout.addWidget(parts.refresh_btn)

    parts.add_btn = QPushButton("新增股票")
    parts.add_btn.setProperty("variant", "secondary")
    parts.add_btn.setMinimumHeight(30)
    parts.add_btn.clicked.connect(show_add_dialog)
    watchlist_ops_layout.addWidget(parts.add_btn)

    parts.remove_btn = QPushButton("移除選中")
    parts.remove_btn.setProperty("variant", "secondary")
    parts.remove_btn.setMinimumHeight(30)
    parts.remove_btn.clicked.connect(remove_selected)
    watchlist_ops_layout.addWidget(parts.remove_btn)

    parts.clear_btn = QPushButton("清空整份觀察清單")
    parts.clear_btn.setProperty("variant", "danger")
    parts.clear_btn.setMinimumHeight(30)
    parts.clear_btn.clicked.connect(clear_watchlist)
    watchlist_ops_layout.addWidget(parts.clear_btn)
    watchlist_ops_layout.addStretch()
    candidate_layout.addWidget(watchlist_ops_group)

    candidate_search_layout = parts._candidate_search_layout = QHBoxLayout()
    candidate_search_label = parts._candidate_search_label = QLabel("搜尋候選池：")
    candidate_search_label.setProperty("role", "muted")
    candidate_search_layout.addWidget(candidate_search_label)
    parts.candidate_search_input = QLineEdit()
    parts.candidate_search_input.setObjectName("watchlistCandidateSearch")
    parts.candidate_search_input.setAccessibleName("候選池目前清單搜尋")
    parts.candidate_search_input.setAccessibleDescription(
        "只搜尋目前已載入候選列的股票代號與名稱；不重讀或擴大來源。"
    )
    parts.candidate_search_input.setPlaceholderText("股票代號或名稱")
    parts.candidate_search_input.setClearButtonEnabled(True)
    parts.candidate_search_input.textChanged.connect(
        apply_candidate_search
    )
    candidate_search_layout.addWidget(parts.candidate_search_input, stretch=1)
    candidate_layout.addLayout(candidate_search_layout)
    parts.candidate_search_summary = QLabel("尚未載入；符合筆數未知。")
    parts.candidate_search_summary.setObjectName("watchlistCandidateSearchSummary")
    parts.candidate_search_summary.setProperty("role", "caption")
    parts.candidate_search_summary.setAccessibleName("候選池搜尋結果")
    parts.candidate_search_summary.setWordWrap(True)
    parts.candidate_counts_label = QLabel("", candidate_panel)
    parts.candidate_counts_label.setObjectName("watchlistCandidateCounts")
    parts.candidate_counts_label.setProperty("role", "caption")
    parts.candidate_counts_label.setWordWrap(False)
    parts.candidate_counts_label.hide()
    parts._candidate_counts: tuple[int, int] | None = None
    candidate_meta_row = QHBoxLayout()
    candidate_meta_row.setContentsMargins(2, 0, 2, 0)
    candidate_meta_row.setSpacing(10)
    candidate_meta_row.addWidget(parts.candidate_search_summary, stretch=1)
    candidate_meta_row.addWidget(parts.candidate_counts_label, stretch=0)
    candidate_layout.addLayout(candidate_meta_row)

    return parts
