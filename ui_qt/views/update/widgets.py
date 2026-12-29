"""UpdateView 狀態卡片與導覽分類 delegate 視覺元件。

由 ``ui_qt.views.update_view`` 拆出；維持所有狀態燈號語意與
QTextEdit 相容介面，避免假綠燈或吞掉異常狀態。
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QVBoxLayout,
)

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.text_sanitizer import strip_leading_symbol_icon


class StatusCard(QFrame):
    """自訂美化數據狀態卡片，與 QTextEdit 介面相容 (Sci-Fi 暗色風格)"""
    def __init__(self, title: str, icon_str: str = "", parent=None):
        super().__init__(parent)
        self.title = title
        self.icon_str = strip_leading_symbol_icon(icon_str).strip()
        self._raw_text = ""

        self.setObjectName("CardFrame")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(6)

        # 頂部：圖示 + 標題 + 狀態燈
        header_layout = QHBoxLayout()
        header_layout.setSpacing(6)

        title_prefix = f"{self.icon_str} " if self.icon_str else ""
        self.title_label = QLabel(
            f"<span style='font-size:12px; font-weight:bold; "
            f"color:{MIDNIGHT_ANALYST.text_primary};'>{title_prefix}{title}</span>"
        )
        self.indicator_label = QLabel(
            f"<span style='font-size:11px; color:{MIDNIGHT_ANALYST.text_muted};'>未檢查</span>"
        )

        header_layout.addWidget(self.title_label)
        header_layout.addStretch()
        header_layout.addWidget(self.indicator_label)
        layout.addLayout(header_layout)

        # 中間最新日期
        self.date_label = QLabel(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>最新日期：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>--</b>"
        )
        self.date_label.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.date_label)

        # 總筆數
        self.records_label = QLabel(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>總記錄數：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>--</b>"
        )
        self.records_label.setStyleSheet("font-size: 11px;")
        layout.addWidget(self.records_label)

        # 額外來源資訊需能在窄卡片換行，避免期別／覆蓋提示被壓成長橫列。
        self.extra_label = QLabel("")
        self.extra_label.setWordWrap(True)
        self.extra_label.setMinimumWidth(0)
        self.extra_label.setStyleSheet(
            f"color:{MIDNIGHT_ANALYST.text_secondary}; font-size: 11px;"
        )
        self.extra_label.setVisible(False)
        layout.addWidget(self.extra_label)

    def setPlainText(self, text: str):
        """相容 QTextEdit.setPlainText，用於解析並更新卡片 UI"""
        self._raw_text = text

        date_label = "最新日期"
        latest_date = "未知"
        total_records = "--"
        status_str = "unknown"
        extra_info_lines: list[str] = []

        lines = text.split('\n')
        for line in lines:
            if "最新可用日" in line:
                date_label = "最新可用日"
                latest_date = line.split("：")[-1].strip()
            elif "最新日期" in line:
                latest_date = line.split("：")[-1].strip()
            elif "總記錄數" in line:
                total_records = line.split("：")[-1].strip()
            else:
                # 只有真正的「狀態：…」欄位才可改變燈號；placeholder
                # （例如「點擊『檢查數據狀態』…」）不應被誤判成待更新。
                stripped_line = line.strip()
                if stripped_line.startswith("狀態："):
                    status_str = stripped_line.split("：", 1)[1].strip()
                elif stripped_line.startswith("狀態:"):
                    status_str = stripped_line.split(":", 1)[1].strip()
            if (
                "指標檔數" in line
                or "已匯入期別" in line
                or "目前可用期別" in line
                or "待生效" in line
                or "區間" in line
                or "覆蓋率" in line
                or "解析通過率" in line
            ):
                extra_info_lines.append(line.strip())
            elif "讀取模式" in line or "提醒" in line:
                extra_info_lines.append(line.strip())

        self.date_label.setText(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>{date_label}：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>{latest_date}</b>"
        )
        self.records_label.setText(
            f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>總記錄數：</span>"
            f"<b style='color:{MIDNIGHT_ANALYST.text_primary};'>{total_records}</b>"
        )

        if extra_info_lines:
            extra_info = "<br>".join(extra_info_lines)
            self.extra_label.setText(
                f"<span style='color:{MIDNIGHT_ANALYST.text_secondary};'>"
                f"{extra_info}</span>"
            )
            self.extra_label.setVisible(True)
        else:
            self.extra_label.setVisible(False)

        # 燈號只依明確 status token 判定，不再因為描述文字含「最新」就亮綠燈。
        self.indicator_label.setText(self._indicator_markup(status_str, text))

    @staticmethod
    def _indicator_markup(status: str, text: str = "") -> str:
        """把服務狀態轉為可理解且不會假綠的燈號。

        狀態卡是摘要層，不能把 ``partial``、``degraded``、
        ``action_required`` 與 ``running`` 全部壓成「待更新」；那些狀態
        對使用者代表不同的下一步。原始 machine token 仍保留在卡片內文，
        這裡只投影一個短的中文燈號。
        """
        raw_status = str(status or "").strip().lower()
        if not raw_status or raw_status in {"unknown", "未知", "未檢查"}:
            label, color = "未檢查", MIDNIGHT_ANALYST.text_muted
        elif (
            raw_status.startswith(("error", "failed", "failure", "exception"))
            or raw_status.startswith(("missing", "empty", "unavailable", "缺漏", "不可用"))
            or raw_status in {
                "異常",
                "schema_blocked",
                "schema_mismatch",
                "network_failed",
                "audit_unavailable",
                "blocked_provenance",
            }
            or any(marker in text for marker in ("錯誤", "失敗", "異常"))
        ):
            label, color = "異常", MIDNIGHT_ANALYST.status_error
        elif raw_status in {
            "ok",
            "success",
            "current",
            "normal",
            "正常",
            "最新",
            "完成",
        }:
            if "immutable" in text.lower() or "唯讀快照" in text:
                label, color = "待更新", MIDNIGHT_ANALYST.status_warning
            else:
                label, color = "最新", MIDNIGHT_ANALYST.status_success
        elif raw_status in {"running", "in_progress", "started", "執行中", "進行中"}:
            label, color = "進行中", MIDNIGHT_ANALYST.status_info
        elif raw_status in {"partial", "部分完成", "部分可用"}:
            label, color = "部分完成", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "degraded",
            "warning",
            "passed_with_warnings",
            "需注意",
            "freshness 異常",
        }:
            label, color = "需注意", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "action_required",
            "需處理",
            "attention",
            "blocked_insufficient_storage",
            "direct_chain_storage_preflight_blocked",
            "磁碟空間不足",
        }:
            color = (
                MIDNIGHT_ANALYST.status_error
                if raw_status in {
                    "blocked_insufficient_storage",
                    "direct_chain_storage_preflight_blocked",
                }
                else MIDNIGHT_ANALYST.status_warning
            )
            label = "需處理"
        elif raw_status in {
            "official_no_data",
            "no_data",
            "no_data_skipped_dates",
            "官方無資料",
        }:
            label, color = "官方無資料", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {"date_mismatch", "日期不符"}:
            label, color = "日期不符", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "waiting_for_external_input",
            "waiting_for_formal_inputs",
            "waiting_for_time",
            "等待外部輸入",
            "等待 formal 輸入",
            "等待真實時間",
        }:
            label, color = "等待輸入", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "pending_human_review",
            "manual_review_required",
            "governance_review",
            "待人工覆核",
            "待治理審核",
        }:
            label, color = "待人工覆核", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "not_computable",
            "not_computable_cost_ledger_missing",
        } or raw_status.startswith("尚不可計算"):
            label, color = "尚不可計算", MIDNIGHT_ANALYST.status_warning
        elif raw_status in {
            "candidate_available",
            "candidate_only",
            "contract_only",
            "research_shadow",
            "research_only",
            "research_only_degraded",
            "ready_for_merge",
            "already_merged",
            "preview",
            "staging",
            "候選可用",
            "可併入候選",
            "已併入",
            "預覽",
            "候選暫存",
            "僅限候選",
            "僅有契約",
            "研究影子",
            "研究受限",
        }:
            label, color = "候選／研究", f"{MIDNIGHT_ANALYST.status_error}"
        elif raw_status in {
            "not_configured",
            "not_supplied",
            "not_observed",
            "not_available",
            "未設定",
            "未提供",
            "未觀測",
            "尚未觀測",
            "尚未建立",
        }:
            label, color = "未設定", MIDNIGHT_ANALYST.text_muted
        elif raw_status in {
            "blocked",
            "merge_blocked",
            "blocked_provenance",
            "已阻擋",
            "合併受阻",
            "來源證據受阻",
            "invalid",
            "格式異常",
        }:
            label, color = "已阻擋", MIDNIGHT_ANALYST.status_error
        else:
            label, color = "待更新", MIDNIGHT_ANALYST.status_warning
        return f"<span style='font-size:11px; color:{color};'>{label}</span>"

    def toPlainText(self) -> str:
        """相容 QTextEdit.toPlainText"""
        return self._raw_text

    def setReadOnly(self, ro: bool):
        """相容 QTextEdit.setReadOnly"""
        pass

    def setMaximumHeight(self, h: int):
        """相容 QTextEdit.setMaximumHeight"""
        pass

    def clear(self):
        """清除卡片"""
        self._raw_text = ""
        self.date_label.setText("最新日期：--")
        self.records_label.setText("總記錄數：--")
        self.extra_label.setVisible(False)
        self.indicator_label.setText(f"<span style='font-size:11px; color:{MIDNIGHT_ANALYST.text_secondary};'>未檢查</span>")


class _UpdateNavCategoryDelegate(QStyledItemDelegate):
    """在 12 項導覽列維持 12 個索引的前提下，視覺分組為正式資料／候選與研究／唯讀檢視。"""

    _GROUP_HEADERS = {
        0: "正式資料",
        7: "候選與研究",
        10: "唯讀檢視",
    }
    _GROUP_ACCENTS = {
        0: MIDNIGHT_ANALYST.accent,
        7: MIDNIGHT_ANALYST.status_warning,
        10: MIDNIGHT_ANALYST.status_info,
    }

    def _header_height(self, option: QStyleOptionViewItem) -> int:
        return option.fontMetrics.height() + 10

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:  # noqa: N802
        base = super().sizeHint(option, index)
        if index.row() in self._GROUP_HEADERS:
            return QSize(base.width(), base.height() + self._header_height(option))
        return base

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:  # noqa: N802
        title = self._GROUP_HEADERS.get(index.row())
        if title is None:
            super().paint(painter, option, index)
            return
        header_h = self._header_height(option)
        header_rect = QRect(option.rect.left(), option.rect.top(), option.rect.width(), header_h)
        painter.save()
        painter.fillRect(header_rect, QColor(MIDNIGHT_ANALYST.surface_2))
        accent_color = QColor(self._GROUP_ACCENTS.get(index.row(), MIDNIGHT_ANALYST.accent))
        painter.fillRect(QRect(header_rect.left(), header_rect.top() + 3, 3, header_h - 6), accent_color)
        painter.setPen(QColor(MIDNIGHT_ANALYST.border))
        painter.drawLine(header_rect.left(), header_rect.bottom(), header_rect.right(), header_rect.bottom())
        header_font = QFont(option.font)
        header_font.setPointSize(max(8, header_font.pointSize() - 1))
        header_font.setBold(True)
        painter.setFont(header_font)
        painter.setPen(accent_color)
        painter.drawText(header_rect.adjusted(10, 0, -6, 0), Qt.AlignVCenter | Qt.AlignLeft, title)
        painter.restore()

        item_option = QStyleOptionViewItem(option)
        item_option.rect = option.rect.adjusted(0, header_h, 0, 0)
        super().paint(painter, item_option, index)
