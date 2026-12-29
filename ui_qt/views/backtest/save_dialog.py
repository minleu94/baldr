"""回測結果保存時共用的名稱與備註表單。"""

from PySide6.QtWidgets import QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout

from ui_qt.utils.date_format import localize_button_box


def build_save_dialog(parent, dialog_class, text_edit_class, title, default_name, minimum_width):
    dialog = dialog_class(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(minimum_width)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("執行名稱:"))
    name_input = QLineEdit(default_name)
    layout.addWidget(name_input)
    layout.addWidget(QLabel("備註（可選）:"))
    notes_input = text_edit_class()
    notes_input.setMaximumHeight(100)
    layout.addWidget(notes_input)
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
    )
    localize_button_box(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    return dialog, name_input, notes_input
