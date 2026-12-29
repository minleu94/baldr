"""PortfolioView 新增交易與研究筆記對話框（保留 Gate 4 Decimal 精確計算契約）。"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, ROUND_HALF_UP
import logging
from typing import Any, Dict, Optional

from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
)

from app_module.recommendation_service import RecommendationService
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.utils.date_format import localize_button_box, taipei_qdate

logger = logging.getLogger("ui_qt.views.portfolio_view")

class AddTradeDialog(QDialog):
    """手動交易記錄對話框"""

    def __init__(self, recommendation_service: Optional[RecommendationService] = None, parent=None):
        super().__init__(parent)
        self.recommendation_service = recommendation_service
        self._code_to_names: dict[str, set[str]] = {}
        self._name_to_codes: dict[str, set[str]] = {}
        self._autofilled_code: str | None = None
        self._autofilled_name: str | None = None
        self._load_company_name_pairs()
        self.setWindowTitle("手動記錄交易")
        self.setMinimumWidth(420)
        self._setup_ui()

    def _load_company_name_pairs(self) -> None:
        """只使用已載入的本機公司名冊協助輸入；重名不猜代號。"""
        mapper = getattr(self.recommendation_service, "industry_mapper", None)
        frame = getattr(mapper, "companies_df", None)
        records = getattr(frame, "to_dict", None)
        if not callable(records):
            return
        try:
            rows = records("records")
        except Exception as exc:  # noqa: BLE001 - 名稱協助不能阻斷手動記錄
            logger.debug("Could not read company name pairs: %s", exc)
            return
        for row in rows:
            if not isinstance(row, Mapping):
                continue
            code = str(row.get("stock_id", "") or "").strip()
            name = str(row.get("stock_name", "") or "").strip()
            if not code or not name or code.lower() == "nan" or name.lower() == "nan":
                continue
            self._code_to_names.setdefault(code, set()).add(name)
            self._name_to_codes.setdefault(name, set()).add(code)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()
        form_layout.setSpacing(10)

        # 證券代號
        self.code_input = QLineEdit()
        self.code_input.setPlaceholderText("例如：2330")
        self.code_input.textChanged.connect(self._auto_query_stock_name)
        form_layout.addRow("證券代號 *:", self.code_input)

        self.code_error_label = QLabel("")
        self.code_error_label.setStyleSheet(f"color: {MIDNIGHT_ANALYST.danger};")
        self.code_error_label.setWordWrap(True)
        self.code_error_label.setVisible(False)
        form_layout.addRow("", self.code_error_label)

        # 證券名稱
        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("輸入完整名稱可從本機名冊帶入代號")
        self.name_input.textChanged.connect(self._auto_query_stock_code)
        form_layout.addRow("證券名稱 *:", self.name_input)

        # 交易別
        self.side_combo = QComboBox()
        self.side_combo.addItem("買入", "buy")
        self.side_combo.addItem("賣出", "sell")
        form_layout.addRow("交易類別 *:", self.side_combo)

        # 股數（台股為整數股）
        self.qty_input = QSpinBox()
        self.qty_input.setRange(1, 10000000)
        self.qty_input.setSingleStep(1000)
        self.qty_input.setValue(1000)
        form_layout.addRow("交易股數 *:", self.qty_input)

        # 單價
        self.price_input = QDoubleSpinBox()
        self.price_input.setRange(0.01, 100000.0)
        self.price_input.setDecimals(2)
        self.price_input.setValue(100.0)
        form_layout.addRow("成交單價 *:", self.price_input)

        # 日期（台北基準與 YYYY-MM-DD 格式）
        self.date_input = QDateEdit()
        self.date_input.setCalendarPopup(True)
        self.date_input.setDisplayFormat("yyyy-MM-dd")
        self.date_input.setDate(taipei_qdate())
        form_layout.addRow("交易日期 *:", self.date_input)

        # 手續費（整數）
        self.fees_input = QSpinBox()
        self.fees_input.setRange(0, 1000000)
        self.fees_input.setValue(0)
        form_layout.addRow("交易費用 (手續費):", self.fees_input)

        # 稅金（整數）
        self.taxes_input = QSpinBox()
        self.taxes_input.setRange(0, 1000000)
        self.taxes_input.setValue(0)
        form_layout.addRow("交易稅金 (賣出時):", self.taxes_input)

        self._fees_manually_edited = False
        self._taxes_manually_edited = False
        self.qty_input.valueChanged.connect(self._refresh_default_costs)
        self.price_input.valueChanged.connect(self._refresh_default_costs)
        self.side_combo.currentIndexChanged.connect(self._refresh_default_costs)
        self.fees_input.valueChanged.connect(lambda _value: setattr(self, "_fees_manually_edited", True))
        self.taxes_input.valueChanged.connect(lambda _value: setattr(self, "_taxes_manually_edited", True))
        self._refresh_default_costs()

        # 策略關聯
        self.strategy_combo = QComboBox()
        self.strategy_combo.addItem("無關聯 / 手動交易", "")
        self.strategy_combo.addItem("暴衝突破策略 (breakout)", "breakout")
        self.strategy_combo.addItem("穩健均值回歸策略 (mean_reversion)", "mean_reversion")
        form_layout.addRow("策略脈絡:", self.strategy_combo)

        # 備註
        self.notes_input = QTextEdit()
        self.notes_input.setMaximumHeight(60)
        form_layout.addRow("備註 / 交易細節:", self.notes_input)

        layout.addLayout(form_layout)

        # 按鈕
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        localize_button_box(buttons)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _auto_query_stock_name(self):
        """代號精確且名稱唯一時帶入；使用者手填的名稱不被覆蓋。"""
        code = self.code_input.text().strip()
        self.code_error_label.setText("")
        self.code_error_label.setVisible(False)
        if code != self._autofilled_code:
            self._autofilled_code = None
        names = self._code_to_names.get(code, set())
        name = next(iter(names)) if len(names) == 1 else ""
        mapper = getattr(self.recommendation_service, "industry_mapper", None)
        try:
            getter = getattr(mapper, "get_stock_name", None)
            if not names and not name and callable(getter):
                candidate = getter(code)
                if candidate and str(candidate).strip() != code:
                    name = str(candidate).strip()
        except Exception as exc:  # noqa: BLE001 - 名稱協助失敗仍可手填
            logger.debug("Auto query stock name failed: %s", exc)
        if not self.name_input.text().strip() or self.name_input.text() == self._autofilled_name:
            self.name_input.blockSignals(True)
            self.name_input.setText(name)
            self.name_input.blockSignals(False)
            self._autofilled_name = name or None
        if code and not name and len(code) >= 4:
            self.code_error_label.setText("本機名冊沒有唯一名稱，請核對代號並手動補入名稱。")
            self.code_error_label.setVisible(True)

    def _auto_query_stock_code(self):
        """名稱必須完整且只對應一個代號；不覆蓋使用者手填代號。"""
        name = self.name_input.text().strip()
        if name != self._autofilled_name:
            self._autofilled_name = None
        codes = self._name_to_codes.get(name, set())
        code = next(iter(codes)) if len(codes) == 1 else ""
        if not self.code_input.text().strip() or self.code_input.text() == self._autofilled_code:
            self.code_input.blockSignals(True)
            self.code_input.setText(code)
            self.code_input.blockSignals(False)
            self._autofilled_code = code or None
            self.code_error_label.setText("")
            self.code_error_label.setVisible(False)
        elif name and len(codes) > 1:
            self.code_error_label.setText("本機名冊有同名股票，請自行核對並輸入代號。")
            self.code_error_label.setVisible(True)

    def _money_to_spin_value(self, value: Decimal) -> int:
        rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return int(rounded)  # numeric-boundary: presentation

    def _refresh_default_costs(self):
        notional = Decimal(str(self.qty_input.value())) * Decimal(str(self.price_input.value()))
        fee = notional * Decimal("0.001425")
        tax = notional * Decimal("0.003") if self.side_combo.currentData() == "sell" else Decimal("0")
        if not self._fees_manually_edited:
            self.fees_input.blockSignals(True)
            self.fees_input.setValue(self._money_to_spin_value(fee))
            self.fees_input.blockSignals(False)
        if not self._taxes_manually_edited:
            self.taxes_input.blockSignals(True)
            self.taxes_input.setValue(self._money_to_spin_value(tax))
            self.taxes_input.blockSignals(False)

    def _validate_and_accept(self):
        if not self.code_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入證券代號")
            return
        code = self.code_input.text().strip()
        name = self.name_input.text().strip()
        known_names = self._code_to_names.get(code, set())
        known_codes = self._name_to_codes.get(name, set())
        if (known_names and name not in known_names) or (known_codes and code not in known_codes):
            QMessageBox.warning(self, "驗證失敗", "股票代號與名稱不符本機名冊，請核對後再記錄。")
            return
        if self.code_error_label.text() and not self.name_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", self.code_error_label.text())
            return
        if not self.name_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入證券名稱")
            return
        self.accept()

    def get_trade_data(self) -> Dict[str, Any]:
        return {
            "stock_code": self.code_input.text().strip(),
            "stock_name": self.name_input.text().strip(),
            "side": self.side_combo.currentData(),
            "quantity": float(self.qty_input.value()),
            "price": float(self.price_input.value()),
            "trade_date": self.date_input.date().toString("yyyy-MM-dd"),
            "fees": float(self.fees_input.value()),
            "taxes": float(self.taxes_input.value()),
            "source_type": "strategy" if self.strategy_combo.currentData() else "",
            "source_id": self.strategy_combo.currentData(),
            "notes": self.notes_input.toPlainText().strip()
        }


class AddJournalDialog(QDialog):
    """新增交易日誌對話框"""

    def __init__(self, default_stock_code: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增交易日誌")
        self.setMinimumWidth(400)
        self._setup_ui(default_stock_code)

    def _setup_ui(self, default_stock_code: str):
        layout = QVBoxLayout(self)
        form_layout = QFormLayout()

        # 標題
        self.title_input = QLineEdit()
        self.title_input.setPlaceholderText("例如：TSMC 買入理由")
        form_layout.addRow("日記標題 *:", self.title_input)

        # 關聯股票
        self.stock_input = QLineEdit(default_stock_code)
        self.stock_input.setPlaceholderText("選填，例如：2330")
        form_layout.addRow("關聯證券代號:", self.stock_input)

        # 內容
        self.body_input = QTextEdit()
        self.body_input.setPlaceholderText("在此輸入您的交易心得、覆盤筆記或持倉檢查理由...")
        self.body_input.setMinimumHeight(150)
        form_layout.addRow("日記內容 *:", self.body_input)

        layout.addLayout(form_layout)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        localize_button_box(buttons)
        buttons.accepted.connect(self._validate_and_accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _validate_and_accept(self):
        if not self.title_input.text().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入日記標題")
            return
        if not self.body_input.toPlainText().strip():
            QMessageBox.warning(self, "驗證失敗", "請輸入日記內容")
            return
        self.accept()

    def get_journal_data(self) -> Dict[str, Any]:
        return {
            "title": self.title_input.text().strip(),
            "stock_code": self.stock_input.text().strip(),
            "body": self.body_input.toPlainText().strip()
        }
