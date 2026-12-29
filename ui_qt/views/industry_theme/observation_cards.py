"""產業題材跨市場觀察卡片組裝。"""

from types import SimpleNamespace

from PySide6.QtWidgets import QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST


def build_observation_cards():
    panel = SimpleNamespace()
    panel.observations_group = QGroupBox("步驟 3A｜全市場完整覆蓋觀察重點（跨題材對照）")
    observations_layout = QVBoxLayout(panel.observations_group)
    panel.observations_guide_label = QLabel(
        "全市場橫向比較（不限上方選定題材）：匯總五個維度的單日領先／落後代表，可對照下方排行挑選感興趣的題材。"
    )
    panel.observations_guide_label.setWordWrap(True)
    panel.observations_guide_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
    )
    observations_layout.addWidget(panel.observations_guide_label)
    panel.observation_cards_layout = QGridLayout()
    observations_layout.addLayout(panel.observation_cards_layout)
    panel.observation_missing_label = QLabel("尚未載入題材觀察值。")
    panel.observation_missing_label.setWordWrap(True)
    observations_layout.addWidget(panel.observation_missing_label)
    panel.observation_cards: dict[str, QGroupBox] = {}
    observations_layout.setSpacing(8)
    panel.leader_card_topics: dict[str, QLabel] = {}
    panel.leader_card_values: dict[str, QLabel] = {}
    panel.leader_card_coverages: dict[str, QLabel] = {}
    panel.leader_card_breadth_labels: dict[str, QLabel] = {}
    panel.leader_card_breadth_bars: dict[str, QWidget] = {}
    panel.leader_card_breadth_segments: dict[str, tuple[QFrame, QFrame, QFrame]] = {}
    panel.leader_card_institutional_labels: dict[str, QLabel] = {}
    panel.leader_card_institutional_bars: dict[str, QWidget] = {}
    panel.leader_card_institutional_segments: dict[str, tuple[QFrame, QFrame, QFrame]] = {}
    card_titles = (
        ("return", "領先題材｜平均日漲幅"),
        ("return_laggard", "落後題材｜平均日漲幅"),
        ("turnover", "較高成交金額"),
        ("institutional", "法人淨流向"),
        ("volume", "五日量能"),
    )
    for key, title in card_titles:
        card = QGroupBox(title)
        card_layout = QVBoxLayout(card)
        topic_label = QLabel("尚未載入")
        topic_label.setAccessibleName(f"{title}觀察題材")
        topic_label.setWordWrap(True)
        value_label = QLabel("資料不足")
        value_label.setAccessibleName(f"{title}觀察值")
        value_label.setWordWrap(True)
        value_label.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-size: 15px; font-weight: 600;"
        )
        coverage_label = QLabel("尚未載入")
        coverage_label.setAccessibleName(f"{title}欄位覆蓋")
        coverage_label.setWordWrap(True)
        card_layout.addWidget(topic_label)
        card_layout.addWidget(value_label)
        if key in {"return", "return_laggard"}:
            breadth_label = QLabel("題材成員漲跌：尚未載入")
            breadth_label.setAccessibleName(f"{title}題材成員漲跌分布")
            breadth_label.setWordWrap(True)
            bar = QWidget(card)
            bar.setAccessibleName(f"{title}題材成員漲跌比例圖")
            bar_layout = QHBoxLayout(bar)
            bar_layout.setContentsMargins(0, 0, 0, 0)
            bar_layout.setSpacing(2)
            segments = []
            for name, color in (
                ("上漲成員", MIDNIGHT_ANALYST.market_up),
                ("下跌成員", MIDNIGHT_ANALYST.market_down),
                ("平盤成員", MIDNIGHT_ANALYST.market_flat),
            ):
                segment = QFrame(bar)
                segment.setAccessibleName(name)
                segment.setMinimumHeight(8)
                segment.setMaximumHeight(8)
                segment.setStyleSheet(
                    f"background-color: {color}; border-radius: 4px;"
                )
                segment.hide()
                bar_layout.addWidget(segment, 0)
                segments.append(segment)
            card_layout.addWidget(breadth_label)
            card_layout.addWidget(bar)
            panel.leader_card_breadth_labels[key] = breadth_label
            panel.leader_card_breadth_bars[key] = bar
            panel.leader_card_breadth_segments[key] = tuple(segments)
            institutional_label = QLabel("題材成員法人淨額：尚未載入")
            institutional_label.setAccessibleName(f"{title}題材成員法人淨額分布")
            institutional_label.setWordWrap(True)
            institutional_bar = QWidget(card)
            institutional_bar.setAccessibleName(f"{title}題材成員法人淨額比例圖")
            institutional_bar_layout = QHBoxLayout(institutional_bar)
            institutional_bar_layout.setContentsMargins(0, 0, 0, 0)
            institutional_bar_layout.setSpacing(2)
            institutional_segments = []
            for name, color in (
                ("法人淨買超成員", MIDNIGHT_ANALYST.market_up),
                ("法人淨賣超成員", MIDNIGHT_ANALYST.market_down),
                ("法人淨額持平成員", MIDNIGHT_ANALYST.market_flat),
            ):
                segment = QFrame(institutional_bar)
                segment.setAccessibleName(name)
                segment.setMinimumHeight(8)
                segment.setMaximumHeight(8)
                segment.setStyleSheet(
                    f"background-color: {color}; border-radius: 4px;"
                )
                segment.hide()
                institutional_bar_layout.addWidget(segment, 0)
                institutional_segments.append(segment)
            card_layout.addWidget(institutional_label)
            card_layout.addWidget(institutional_bar)
            panel.leader_card_institutional_labels[key] = institutional_label
            panel.leader_card_institutional_bars[key] = institutional_bar
            panel.leader_card_institutional_segments[key] = tuple(
                institutional_segments
            )
        card_layout.addWidget(coverage_label)
        panel.observation_cards[key] = card
        panel.observation_cards_layout.addWidget(card, 0, len(panel.observation_cards) - 1)
        card.hide()
        panel.leader_card_topics[key] = topic_label
        panel.leader_card_values[key] = value_label
        panel.leader_card_coverages[key] = coverage_label
    return panel
