"""自選候選列的個人查看狀態分布與篩選控制。"""

from types import SimpleNamespace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QGroupBox, QHBoxLayout, QLabel, QProgressBar, QPushButton, QToolButton, QVBoxLayout

from ui_qt.theme import MIDNIGHT_ANALYST


def build_review_distribution(set_candidate_review_filter):
    parts = SimpleNamespace()
    review_distribution_group = QGroupBox("個人查看狀態分布（非研究評分）")
    review_distribution_group.setObjectName("watchlistReviewDistribution")
    parts.review_distribution_group = review_distribution_group
    review_distribution_group.setToolTip(
        "依候選列統計私人查看狀態；不代表研究評分或買賣訊號。"
    )
    review_distribution_layout = QVBoxLayout(review_distribution_group)
    review_distribution_layout.setContentsMargins(8, 6, 8, 6)
    review_distribution_layout.setSpacing(3)
    parts.review_distribution_status = QLabel("尚未載入查看狀態。")
    parts.review_distribution_status.setObjectName("watchlistReviewDistributionStatus")
    parts.review_distribution_status.setProperty("role", "status")
    parts.review_distribution_status.setWordWrap(True)
    review_distribution_layout.addWidget(parts.review_distribution_status)
    review_filter_hint_row = QHBoxLayout()
    review_filter_hint_row.setContentsMargins(0, 0, 0, 0)
    review_filter_hint_row.setSpacing(6)
    parts.review_distribution_filter_hint = QLabel("點選狀態篩選：目前顯示全部")
    parts.review_distribution_filter_hint.setObjectName("watchlistReviewFilterHint")
    parts.review_distribution_filter_hint.setProperty("role", "muted")
    parts.review_distribution_filter_hint.setWordWrap(True)
    review_filter_hint_row.addWidget(parts.review_distribution_filter_hint, 1)
    parts.clear_review_filter_btn = QPushButton("清除篩選")
    parts.clear_review_filter_btn.setObjectName("watchlistClearReviewFilterBtn")
    parts.clear_review_filter_btn.setProperty("variant", "ghost")
    parts.clear_review_filter_btn.setAccessibleName("清除查看狀態篩選")
    parts.clear_review_filter_btn.setEnabled(False)
    parts.clear_review_filter_btn.setVisible(False)
    parts.clear_review_filter_btn.clicked.connect(
        lambda: set_candidate_review_filter("all")
    )
    review_filter_hint_row.addWidget(parts.clear_review_filter_btn)
    review_distribution_layout.addLayout(review_filter_hint_row)
    parts.review_distribution_rows_layout = QGridLayout()
    parts.review_distribution_rows_layout.setSpacing(2)
    parts.review_distribution_counts: dict[str, QLabel] = {}
    parts.review_distribution_bars: dict[str, QProgressBar] = {}
    parts.review_filter_buttons: dict[str, QToolButton] = {}
    review_states = (
        ("pending", "待查看"),
        ("confirmed", "已確認查看"),
        ("deferred", "稍後查看"),
        ("unknown", "未知／不可核對"),
    )
    for index, (state, label_text) in enumerate(review_states):
        row_layout = QHBoxLayout()
        label = QToolButton()
        label.setText(label_text)
        label.setObjectName(f"watchlistReviewDistributionLabel_{state}")
        label.setCheckable(True)
        label.setEnabled(False)
        label.setCursor(Qt.PointingHandCursor)
        label.setToolTip(f"點選以篩選「{label_text}」的候選列；再點一次恢復全部。")
        state_color = {
            "pending": MIDNIGHT_ANALYST.accent,
            "confirmed": MIDNIGHT_ANALYST.status_success,
            "deferred": MIDNIGHT_ANALYST.status_info,
            "unknown": MIDNIGHT_ANALYST.status_warning,
        }.get(state, MIDNIGHT_ANALYST.accent)
        label.setStyleSheet(
            f"QToolButton {{ border-radius: 4px; padding: 2px 6px; "
            f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; }} "
            f"QToolButton:hover {{ border-color: {state_color}; }} "
            f"QToolButton:checked {{ background: {MIDNIGHT_ANALYST.surface_3}; "
            f"color: {state_color}; border: 1px solid {state_color}; font-weight: 700; }}"
        )
        label.clicked.connect(
            lambda checked, key=state: set_candidate_review_filter(key if checked else "all")
        )
        parts.review_filter_buttons[state] = label
        row_layout.addWidget(label)
        count_label = QLabel("—")
        count_label.setObjectName(f"watchlistReviewDistributionCount_{state}")
        count_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        row_layout.addWidget(count_label)
        bar = QProgressBar()
        bar.setObjectName(f"watchlistReviewDistributionBar_{state}")
        bar.setAccessibleName(f"{label_text}候選列數")
        bar.setTextVisible(False)
        bar.setRange(0, 1)
        bar.setValue(0)
        bar.setMaximumHeight(12)
        bar.setVisible(False)
        bar.setStyleSheet(
            f"QProgressBar {{ border: 1px solid {MIDNIGHT_ANALYST.border}; "
            f"border-radius: 3px; background: {MIDNIGHT_ANALYST.surface_2}; }} "
            f"QProgressBar::chunk {{ background: {state_color}; border-radius: 2px; }}"
        )
        row_layout.addWidget(bar, 1)
        parts.review_distribution_rows_layout.addLayout(
            row_layout, index // 2, index % 2
        )
        parts.review_distribution_counts[state] = count_label
        parts.review_distribution_bars[state] = bar
    review_distribution_layout.addLayout(parts.review_distribution_rows_layout)
    return parts
