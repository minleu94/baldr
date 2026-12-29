"""候選池數量和載入狀態列。"""

from PySide6.QtWidgets import QHBoxLayout, QLabel


def build_candidate_status_row():
    layout = QHBoxLayout()
    stats = QLabel("候選列／不同代號數尚未讀取")
    stats.setObjectName("watchlistStats")
    stats.setProperty("role", "summary")
    layout.addWidget(stats)
    status = QLabel("尚未載入")
    status.setObjectName("watchlistStatus")
    status.setProperty("role", "status")
    status.setWordWrap(True)
    layout.addWidget(status, stretch=1)
    return layout, stats, status
