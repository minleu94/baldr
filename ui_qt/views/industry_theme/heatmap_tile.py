"""產業題材熱圖色塊元件。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QSizePolicy

from ui_qt.theme import MIDNIGHT_ANALYST


def build_heatmap_tile(
    host, row, primary_str, secondary_line, ret_str, turn_str, inst_str,
    bg, border_col, on_select,
):
    cov = row.coverage
    tile_text = f"{row.theme_name}　{primary_str}\n{secondary_line}"
    btn = QPushButton(host)
    btn.setAccessibleName(tile_text)
    tile = QGridLayout(btn)
    tile.setContentsMargins(10, 6, 10, 6)
    tile.setSpacing(2)
    tile.setColumnStretch(0, 1)
    for line, col, value, size, color in (
        (0, 0, row.theme_name, 14, MIDNIGHT_ANALYST.text_primary),
        (0, 1, primary_str, 14, MIDNIGHT_ANALYST.text_primary),
        (1, 0, secondary_line, 11, MIDNIGHT_ANALYST.text_secondary),
    ):
        label = QLabel(value, btn)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        label.setStyleSheet(
            f"background: transparent; border: none; color: {color}; "
            f"font-size: {size}px; font-weight: {500 if line else 700};"
        )
        if col == 0:
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            label.setWordWrap(True)
        tile.addWidget(label, line, col, 1, 2 if line else 1)
    btn.setObjectName("industryThemeVisualHeatmapTile")
    btn.setMinimumWidth(0)
    btn.setMinimumHeight(88)
    btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Minimum)
    btn.setProperty("themeChainName", row.chain_name)
    btn.setProperty("themeName", row.theme_name)
    btn.setProperty("tileBgColor", bg)
    btn.setProperty("tileBorderColor", border_col)
    btn.setToolTip(
        f"{row.chain_name}／{row.theme_name}\n"
        f"平均日漲幅：{ret_str}（覆蓋 {cov.returns}/{cov.members}）\n"
        f"成交金額：{turn_str}（覆蓋 {cov.turnover}/{cov.members}）\n"
        f"法人淨流：{inst_str}（覆蓋 {cov.institutional_shares}/{cov.members}）"
    )
    btn.clicked.connect(
        lambda _checked=False, cname=row.chain_name, tn=row.theme_name: (
            on_select(cname, tn)
        )
    )
    return btn
