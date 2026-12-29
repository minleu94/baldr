"""回測清單建立與編輯共用表單。"""

from PySide6.QtWidgets import (
    QDialogButtonBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QTextEdit, QVBoxLayout,
)

from ui_qt.utils.date_format import localize_button_box
from ui_qt.widgets.layout_helpers import ensure_visible_rows


def collect_watchlist_input(parent, dialog_class, message_box, *, name="", codes=(), editing=False):
    dialog = dialog_class(parent)
    dialog.setWindowTitle("編輯選股清單" if editing else "新增選股清單")
    dialog.setMinimumSize(520, 440)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("清單名稱:"))
    name_input = QLineEdit(name)
    layout.addWidget(name_input)
    layout.addWidget(QLabel("股票代號（每行一個或逗號分隔）:"))
    codes_input = QTextEdit("\n".join(codes))
    codes_input.setMinimumHeight(200)
    layout.addWidget(codes_input)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    localize_button_box(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec() != dialog_class.DialogCode.Accepted:
        return None
    result_name = name_input.text().strip()
    if not result_name:
        message_box.warning(parent, "錯誤", "請輸入清單名稱")
        return None
    result_codes = []
    for line in codes_input.toPlainText().strip().split("\n"):
        line = line.strip()
        if "," in line:
            result_codes.extend(code.strip() for code in line.split(",") if code.strip())
        elif line:
            result_codes.append(line)
    if not result_codes:
        message_box.warning(parent, "錯誤", "請輸入至少一個股票代號")
        return None
    return result_name, result_codes


def build_watchlist_manager(parent, dialog_class, register_list, create, edit, delete):
    dialog = dialog_class(parent)
    dialog.setWindowTitle("管理選股清單")
    dialog.setMinimumSize(520, 460)
    layout = QVBoxLayout(dialog)
    list_group = QGroupBox("選股清單")
    list_layout = QVBoxLayout()
    watchlist = QListWidget()
    ensure_visible_rows(watchlist, rows=5)
    register_list(watchlist)
    list_layout.addWidget(watchlist)
    buttons = QHBoxLayout()
    for text, callback in (("新增", create), ("編輯", edit), ("刪除", delete)):
        button = QPushButton(text)
        button.clicked.connect(lambda _checked=False, action=callback: action(dialog))
        buttons.addWidget(button)
    buttons.addStretch()
    list_layout.addLayout(buttons)
    list_group.setLayout(list_layout)
    layout.addWidget(list_group)
    close_button = QPushButton("關閉")
    close_button.clicked.connect(dialog.accept)
    layout.addWidget(close_button)
    return dialog
