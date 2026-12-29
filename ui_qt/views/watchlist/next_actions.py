"""候選池下一步動作列；回呼由頁面提供。"""

from types import SimpleNamespace
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout


def build_next_actions(stock_analysis_btn, latest_research_btn, choose_source_btn,
                       restore_research_bookmark_btn, send_to_research_lab,
                       save_watchlist_to_universe, toggle_advanced_research):
    parts = SimpleNamespace()
    next_actions_group = QGroupBox("下一步")
    next_actions_group.setObjectName("watchlistNextActions")
    next_actions_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    parts.next_actions_group = next_actions_group
    next_actions_layout = QVBoxLayout(next_actions_group)
    next_actions_layout.setSpacing(4)
    next_actions_layout.setContentsMargins(8, 8, 8, 8)
    research_actions_layout = QHBoxLayout()
    parts.research_actions_layout = research_actions_layout
    research_actions_layout.setSpacing(8)
    research_actions_layout.addWidget(stock_analysis_btn)
    research_actions_layout.addWidget(latest_research_btn)
    research_actions_layout.addWidget(choose_source_btn)
    research_actions_layout.addWidget(restore_research_bookmark_btn)
    research_actions_layout.addStretch()
    batch_actions_layout = QHBoxLayout()
    parts.batch_actions_layout = batch_actions_layout
    batch_actions_layout.setSpacing(8)

    parts.send_to_research_lab_btn = QPushButton("整份觀察清單送批次回測")
    parts.send_to_research_lab_btn.setProperty("variant", "secondary")
    parts.send_to_research_lab_btn.setEnabled(False)
    parts.send_to_research_lab_btn.setToolTip("候選池目前沒有股票，加入股票後即可送 Research Lab 批次回測。")
    parts.send_to_research_lab_btn.clicked.connect(send_to_research_lab)
    batch_actions_layout.addWidget(parts.send_to_research_lab_btn)

    parts.save_to_universe_btn = QPushButton("整份觀察清單保存為選股清單")
    parts.save_to_universe_btn.setProperty("variant", "secondary")
    parts.save_to_universe_btn.setToolTip("保存整份觀察清單的股票代碼，包括其他分頁及篩選隱藏的列；不保存研究來源。")
    parts.save_to_universe_btn.clicked.connect(save_watchlist_to_universe)
    batch_actions_layout.addWidget(parts.save_to_universe_btn)
    batch_actions_layout.addStretch()
    parts.batch_scope_label = QLabel("處理範圍：尚未載入觀察清單。")
    parts.batch_scope_label.setObjectName("watchlistBatchScopeLabel")
    parts.batch_scope_label.setProperty("role", "muted")
    parts.batch_scope_label.setWordWrap(True)
    secondary_actions_layout = QHBoxLayout()
    parts.secondary_actions_layout = secondary_actions_layout
    secondary_actions_layout.setSpacing(8)
    parts.toggle_advanced_research_btn = QPushButton("顯示進階研究")
    parts.toggle_advanced_research_btn.setProperty("variant", "ghost")
    parts.toggle_advanced_research_btn.setAccessibleName("顯示候選池進階研究")
    parts.toggle_advanced_research_btn.setToolTip(
        "展開已保存分析、完整共用證據與原推薦來源選擇；不會重新評分。"
    )
    parts.toggle_advanced_research_btn.setCheckable(True)
    parts.toggle_advanced_research_btn.toggled.connect(
        toggle_advanced_research
    )
    secondary_actions_layout.addWidget(parts.toggle_advanced_research_btn)
    secondary_actions_layout.addStretch()
    next_actions_layout.addLayout(research_actions_layout)
    next_actions_layout.addLayout(batch_actions_layout)
    next_actions_layout.addWidget(parts.batch_scope_label)
    next_actions_layout.addLayout(secondary_actions_layout)

    return parts, next_actions_group, next_actions_layout, secondary_actions_layout
