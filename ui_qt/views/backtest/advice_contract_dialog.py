"""收集策略作者的 Advice 契約。"""

from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit, QMessageBox,
    QTextEdit as QTextEditDialog, QVBoxLayout, QWidget,
)
from app_module.strategy_advice_contract import StrategyAdviceContract


def collect_strategy_advice_contract(
    parent: QWidget, dialog_class: type[QDialog],
) -> tuple[bool, StrategyAdviceContract | None]:
    """收集策略作者明確輸入；略過時回傳 None，不從回測內容推論。"""
    dialog = dialog_class(parent)
    dialog.setWindowTitle("策略作者建議契約")
    dialog.setMinimumWidth(620)
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel(
        "請由策略作者填寫版本化建議依據；內容不會由回測績效或推薦理由自動產生。"
        "略過會建立沒有 Advice 契約的版本；策略版本的契約欄位只能建立時保存，不能事後補綁，該版本也不會輸出 Guided 新增候選。"
        "若要使用 Guided，請在新的合格回測升版時填妥契約。"
    ))

    form = QFormLayout()
    thesis_input = QTextEditDialog()
    thesis_input.setPlaceholderText("說明此策略在什麼條件下提出目前的建議，以及主要依據。")
    thesis_input.setMinimumHeight(90)
    form.addRow("進場論點（必填）", thesis_input)

    invalidation_input = QTextEditDialog()
    invalidation_input.setPlaceholderText("每行一項失效條件；例如策略假設不再成立的可觀測條件。")
    invalidation_input.setMinimumHeight(90)
    form.addRow("失效條件（每行一項）", invalidation_input)

    holding_horizon_input = QLineEdit()
    holding_horizon_input.setPlaceholderText("由策略作者聲明，例如 5–10 個交易日")
    form.addRow("策略作者持有期間", holding_horizon_input)

    review_cadence_input = QLineEdit()
    review_cadence_input.setPlaceholderText("由策略作者聲明，例如每個交易日收盤後")
    form.addRow("檢視頻率", review_cadence_input)
    layout.addLayout(form)

    button_box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
    )
    from ui_qt.utils.date_format import localize_button_box
    localize_button_box(button_box)
    skip_button = button_box.addButton(
        "略過（此版本無 Guided 新增候選）",
        QDialogButtonBox.ButtonRole.ActionRole,
    )
    layout.addWidget(button_box)

    contract_holder: list[StrategyAdviceContract] = []

    def save_contract() -> None:
        conditions = tuple(
            line.strip()
            for line in invalidation_input.toPlainText().splitlines()
            if line.strip()
        )
        try:
            contract = StrategyAdviceContract(
                thesis=thesis_input.toPlainText().strip(),
                invalidation_conditions=conditions,
                holding_horizon=holding_horizon_input.text().strip(),
                review_cadence=review_cadence_input.text().strip(),
            )
        except (TypeError, ValueError) as exc:
            QMessageBox.warning(dialog, "契約欄位未完成", str(exc))
            return
        contract_holder.append(contract)
        dialog.accept()

    button_box.accepted.connect(save_contract)
    button_box.rejected.connect(dialog.reject)
    skip_button.clicked.connect(lambda: dialog.done(2))

    result = dialog.exec()
    if result == dialog_class.DialogCode.Accepted:
        return True, contract_holder[0]
    if result == 2:
        return True, None
    return False, None
