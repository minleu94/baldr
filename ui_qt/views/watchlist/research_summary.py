"""已保存研究摘要及相關動作控制項。"""

from types import SimpleNamespace
from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QTextEdit, QVBoxLayout


def build_research_summary(candidate_layout, open_stock_analysis, open_latest_source_research,
                           choose_recommendation_source, restore_last_research_bookmark):
    parts = SimpleNamespace()
    analysis_group = QGroupBox("個股研究摘要")
    analysis_group.setObjectName("watchlistResearchSummary")
    analysis_group.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    parts.analysis_group = analysis_group
    parts.analysis_group.setVisible(False)
    analysis_layout = QVBoxLayout(analysis_group)
    analysis_layout.setSpacing(6)
    analysis_layout.setContentsMargins(8, 10, 8, 8)
    analysis_header_layout = QHBoxLayout()
    analysis_hint = QLabel("只讀取已保存的推薦證據，不重新計算。")
    analysis_hint.setProperty("role", "muted")
    parts.analysis_hint = analysis_hint
    analysis_header_layout.addWidget(analysis_hint)
    analysis_header_layout.addStretch()

    parts.stock_analysis_btn = QPushButton("查看選中個股研究報告")
    parts.stock_analysis_btn.setProperty("variant", "primary")
    parts.stock_analysis_btn.setAccessibleName("查看選中個股研究報告")
    parts.stock_analysis_btn.setToolTip(
        "選取一檔股票後開啟同一份個股研究報告；也可雙擊或從右鍵選單開啟。"
    )
    # 舊的 stockAnalysisRequested signal 保留給獨立嵌入頁與既有測試；
    # MainWindow 以 stockResearchRequested 作為唯一正式報告入口。
    parts.stock_research_btn = parts.stock_analysis_btn
    parts.stock_analysis_btn.setEnabled(False)
    parts.stock_analysis_btn.clicked.connect(open_stock_analysis)
    parts.latest_research_btn = QPushButton("以最新來源另開研究")
    parts.latest_research_btn.setProperty("variant", "secondary")
    parts.latest_research_btn.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    parts.latest_research_btn.setAccessibleName("以最新來源另開唯讀研究")
    parts.latest_research_btn.setToolTip(
        "明確要求以目前最新來源另開唯讀研究；不更改已保存書籤的來源。"
    )
    parts.latest_research_btn.setEnabled(False)
    parts.latest_research_btn.clicked.connect(open_latest_source_research)
    parts.choose_source_btn = QPushButton("選擇原推薦來源")
    parts.choose_source_btn.setProperty("variant", "secondary")
    parts.choose_source_btn.setAccessibleName("選擇原推薦來源")
    parts.choose_source_btn.setToolTip(
        "legacy 候選沒有 exact result_id 時，明確選取保存結果；不會自動套用最新結果。"
    )
    parts.choose_source_btn.setVisible(False)
    parts.choose_source_btn.clicked.connect(choose_recommendation_source)
    parts.restore_research_bookmark_btn = QPushButton("還原剛移除的研究書籤")
    parts.restore_research_bookmark_btn.setProperty("variant", "ghost")
    parts.restore_research_bookmark_btn.setEnabled(False)
    parts.restore_research_bookmark_btn.setVisible(False)
    parts.restore_research_bookmark_btn.clicked.connect(
        restore_last_research_bookmark
    )
    analysis_layout.addLayout(analysis_header_layout)

    parts.analysis_context_label = QLabel(
        "狀態：尚未選取｜決策日：未知｜資料日：未知｜來源：未知"
    )
    parts.analysis_context_label.setProperty("role", "status")
    parts.analysis_context_label.setWordWrap(True)
    parts.analysis_context_label.setAccessibleName("觀察清單研究狀態")
    analysis_layout.addWidget(parts.analysis_context_label)

    parts.analysis_text = QTextEdit()
    parts.analysis_text.setObjectName("watchlistAnalysisText")
    parts.analysis_text.setReadOnly(True)
    parts.analysis_text.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    parts.analysis_text.setMinimumHeight(96)
    parts.analysis_text.setPlaceholderText("選取一檔股票，查看共用呈現契約與已保存的推薦理由。")
    analysis_layout.addWidget(parts.analysis_text)
    candidate_layout.addWidget(analysis_group)

    return parts
