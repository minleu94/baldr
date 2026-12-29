"""候選池標題與來源說明。"""

from types import SimpleNamespace
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QLabel
from ui_qt.widgets.v5_research_summary import V5ResearchSummary


def build_candidate_intro(candidate_layout, drawer_layout):
    parts = SimpleNamespace()
    work_title = QLabel("觀察候選池")
    work_title_font = QFont()
    work_title_font.setPointSize(11)
    work_title_font.setBold(True)
    work_title.setFont(work_title_font)
    parts.work_title = work_title
    candidate_layout.addWidget(work_title)

    candidate_hint = QLabel("選取一檔股票查看摘要；雙擊或按鈕可開啟完整研究報告。")
    candidate_hint.setProperty("role", "muted")
    candidate_hint.setObjectName("watchlistCandidateHint")
    parts.candidate_hint = candidate_hint
    drawer_layout.addWidget(candidate_hint)

    parts.source_link_hint = QLabel(
        "「推薦來源」用來找回當時的推薦理由與後續結果，不是評分或買賣訊號。"
        "未連結時可選取股票後按「選擇原推薦來源」；來源不一致時請先核對原推薦。"
    )
    parts.source_link_hint.setWordWrap(True)
    parts.source_link_hint.setProperty("role", "muted")
    drawer_layout.addWidget(parts.source_link_hint)

    parts.watchlist_focus_summary = V5ResearchSummary("目前候選池重點")
    parts.watchlist_focus_summary.setAccessibleName("候選池日常摘要")
    parts.watchlist_focus_summary.setToolTip(
        "先看候選池狀態、來源可追溯性與下一步；完整研究內容由進階入口開啟。"
    )
    drawer_layout.addWidget(parts.watchlist_focus_summary)

    return parts, work_title_font
