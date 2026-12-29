"""自選清單手動新增股票的輸入表單。"""

from PySide6.QtWidgets import QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QTextEdit, QVBoxLayout

from ui_qt.utils.date_format import localize_button_box


def build_add_stock_dialog(parent, dialog_class):
    dialog = dialog_class(parent)
    dialog.setWindowTitle("新增股票到候選池")
    dialog.setMinimumWidth(400)

    layout = QVBoxLayout(dialog)

    # 股票代號輸入
    code_layout = QHBoxLayout()
    code_layout.addWidget(QLabel("股票代號:"))
    code_input = QLineEdit()
    code_input.setPlaceholderText("例如：2330")
    code_layout.addWidget(code_input)
    layout.addLayout(code_layout)

    # 股票名稱輸入（可選）
    name_layout = QHBoxLayout()
    name_layout.addWidget(QLabel("股票名稱:"))
    name_input = QLineEdit()
    name_input.setPlaceholderText("可選，留空將自動查詢")
    name_layout.addWidget(name_input)
    layout.addLayout(name_layout)

    # 備註
    notes_layout = QVBoxLayout()
    notes_layout.addWidget(QLabel("備註:"))
    notes_input = QTextEdit()
    notes_input.setMaximumHeight(80)
    notes_layout.addWidget(notes_input)
    layout.addLayout(notes_layout)

    # 按鈕
    buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
    localize_button_box(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)

    return dialog, code_input, name_input, notes_input
