"""單股回測升級條件與版本名稱對話框。"""

from PySide6.QtWidgets import QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout

from ui_qt.utils.date_format import localize_button_box


def collect_promotion_details(parent, dialog_class, text_edit_class, criteria):
    # 顯示檢查結果對話框
    dialog = dialog_class(parent)
    dialog.setWindowTitle("升級條件檢查")
    dialog.setMinimumSize(620, 460)
    dialog_layout = QVBoxLayout(dialog)

    dialog_layout.addWidget(QLabel("升級條件檢查結果:"))
    result_text = text_edit_class()
    result_text.setReadOnly(True)
    result_text.setMinimumHeight(200)
    result_text.setMaximumHeight(320)

    if criteria.passed:
        result_text.setPlainText("✓ 通過升級條件\n\n" + "\n".join(criteria.reasons))
    else:
        result_text.setPlainText("✗ 未通過升級條件\n\n" + "\n".join(criteria.reasons))

    dialog_layout.addWidget(result_text)

    if not criteria.passed:
        # 如果未通過，只顯示確定按鈕
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        localize_button_box(buttons)
        buttons.accepted.connect(dialog.accept)
        dialog_layout.addWidget(buttons)
        dialog.exec()
        return

    # 2. 如果通過，顯示升級對話框
    dialog_layout.addWidget(QLabel("\n版本名稱（可選）:"))
    name_input = QLineEdit()
    name_input.setPlaceholderText("留空則自動生成")
    dialog_layout.addWidget(name_input)

    dialog_layout.addWidget(QLabel("備註（可選）:"))
    notes_input = text_edit_class()
    notes_input.setMaximumHeight(100)
    dialog_layout.addWidget(notes_input)

    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    localize_button_box(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    dialog_layout.addWidget(buttons)

    if dialog.exec() != dialog_class.DialogCode.Accepted:
        return None
    return name_input.text().strip() or None, notes_input.toPlainText().strip() or None
