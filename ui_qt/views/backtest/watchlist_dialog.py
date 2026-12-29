"""回測清單建立與編輯共用表單。"""

from PySide6.QtWidgets import QDialogButtonBox, QLabel, QLineEdit, QTextEdit, QVBoxLayout

from ui_qt.utils.date_format import localize_button_box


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
