"""A0 前瞻追蹤看板唯讀 Qt 渲染元件。

僅負責將 A0DashboardSnapshotDTO 渲染為四個唯讀區塊：
1. 鎖單與 GitHub 外部見證狀態列（含 NEEDS_REVIEW 告警）
2. 今日 A0 候選與排序明細表（Top-15）
3. 21 槽位與跨槽軋差清單
4. 08:00 前美股波動警戒燈（僅供人工判讀，不自動控倉）
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app_module.a0_prospective_read_service import A0DashboardSnapshotDTO
from ui_qt.theme import MIDNIGHT_ANALYST


class A0ProspectiveDashboardWidget(QWidget):
    """純渲染 A0 前瞻看板元件（零商業邏輯、零檔案寫入）。"""

    refresh_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(8)

        # 1. 頂部狀態與見證列 + 重新整理鈕
        header_row = QHBoxLayout()
        header_row.setSpacing(8)
        self.status_banner = QLabel("A0 前瞻狀態：尚未讀取收據", self)
        self.status_banner.setObjectName("a0StatusBanner")
        self.status_banner.setWordWrap(True)
        self.status_banner.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status_banner.setStyleSheet(
            f"font-size: 12px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_primary};"
        )
        header_row.addWidget(self.status_banner, 1)

        self.refresh_button = QPushButton("重讀 A0 收據", self)
        self.refresh_button.setObjectName("a0RefreshButton")
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        header_row.addWidget(self.refresh_button)
        layout.addLayout(header_row)

        self.witness_label = QLabel("GitHub 外部見證：尚未讀取", self)
        self.witness_label.setObjectName("a0WitnessLabel")
        self.witness_label.setWordWrap(True)
        self.witness_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        layout.addWidget(self.witness_label)

        self.needs_review_banner = QLabel("", self)
        self.needs_review_banner.setObjectName("a0NeedsReviewBanner")
        self.needs_review_banner.setWordWrap(True)
        self.needs_review_banner.setVisible(False)
        self.needs_review_banner.setStyleSheet(
            "background-color: #4a1c1c; color: #ffd6d6; border: 1px solid #a83838;"
            " border-radius: 4px; padding: 6px; font-size: 11px; font-weight: bold;"
        )
        layout.addWidget(self.needs_review_banner)

        # 2. 美股波動警戒燈（僅供人工判讀，不自動控倉）
        regime_frame = QFrame(self)
        regime_frame.setObjectName("a0RegimeLightFrame")
        regime_frame.setStyleSheet(
            f"QFrame#a0RegimeLightFrame {{"
            f" background-color: {MIDNIGHT_ANALYST.surface_1};"
            f" border: 1px solid {MIDNIGHT_ANALYST.border};"
            f" border-radius: {MIDNIGHT_ANALYST.radius_panel}px;"
            "}"
        )
        regime_layout = QVBoxLayout(regime_frame)
        regime_layout.setContentsMargins(8, 6, 8, 6)
        regime_layout.setSpacing(3)

        self.regime_title = QLabel("美股波動警戒燈（僅供人工判讀參考，不自動縮放或調整 A0 倉位）", regime_frame)
        self.regime_title.setObjectName("a0RegimeTitle")
        self.regime_title.setWordWrap(True)
        self.regime_title.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        regime_layout.addWidget(self.regime_title)

        self.regime_detail = QLabel("尚未取得 08:00 前美股時鐘快照。", regime_frame)
        self.regime_detail.setObjectName("a0RegimeDetail")
        self.regime_detail.setWordWrap(True)
        self.regime_detail.setStyleSheet(f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_primary};")
        regime_layout.addWidget(self.regime_detail)
        layout.addWidget(regime_frame)

        # 3. 21 槽位與跨槽軋差摘要
        self.slot_summary_label = QLabel("21 槽位與跨槽軋差：尚無結算資料。", self)
        self.slot_summary_label.setObjectName("a0SlotSummaryLabel")
        self.slot_summary_label.setWordWrap(True)
        self.slot_summary_label.setStyleSheet(
            f"font-size: 11px; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        layout.addWidget(self.slot_summary_label)

        self.netting_table = QTableWidget(0, 5, self)
        self.netting_table.setObjectName("a0NettingTable")
        self.netting_table.setHorizontalHeaderLabels(["代號", "方向", "淨股數", "淨金額(TWD)", "槽位腿明細"])
        self.netting_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.netting_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.netting_table.setSelectionMode(QTableWidget.NoSelection)
        self.netting_table.setMaximumHeight(140)
        self.netting_table.setVisible(False)
        layout.addWidget(self.netting_table)

        # 4. 今日 A0 候選與排序表（Top-15）
        self.candidates_header = QLabel("今日 A0 候選排序（Top-15）：", self)
        self.candidates_header.setObjectName("a0CandidatesHeader")
        self.candidates_header.setWordWrap(True)
        self.candidates_header.setStyleSheet(
            f"font-size: 11px; font-weight: bold; color: {MIDNIGHT_ANALYST.text_secondary};"
        )
        layout.addWidget(self.candidates_header)

        self.candidates_table = QTableWidget(0, 6, self)
        self.candidates_table.setObjectName("a0CandidatesTable")
        self.candidates_table.setHorizontalHeaderLabels(
            ["排序", "代號", "流動性名次", "Mom20 (bp)", "Beta120", "交易限制提示"]
        )
        self.candidates_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.candidates_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.candidates_table.setSelectionMode(QTableWidget.NoSelection)
        self.candidates_table.setMinimumHeight(180)
        self.candidates_table.setMaximumHeight(280)
        layout.addWidget(self.candidates_table)

    def render_snapshot(self, dto: A0DashboardSnapshotDTO) -> None:
        """將唯讀 A0DashboardSnapshotDTO 渲染到畫面。"""
        if dto.availability == "missing":
            self.status_banner.setText(f"A0 前瞻狀態：尚無鎖單（{dto.error_message or '等待排程'}）")
        elif dto.availability == "degraded":
            self.status_banner.setText(f"A0 前瞻狀態：讀取異常（{dto.error_message}）")
        else:
            cutoff_flag = (
                "早於 08:30 截止"
                if dto.locked_before_0830 is True
                else ("逾時" if dto.locked_before_0830 is False else "未判定")
            )
            self.status_banner.setText(
                f"A0 已鎖單｜訊號日 {dto.decision_date} → 開盤執行日 {dto.execution_date}｜"
                f"鎖單 {dto.data_cutoff_ts}（{cutoff_flag}）"
            )

        w = dto.witness
        sha_short = w.commit_sha[:8] if w.commit_sha else "—"
        witness_cutoff = (
            "早於 08:30"
            if w.externally_witnessed_before_cutoff is True
            else ("逾時" if w.externally_witnessed_before_cutoff is False else "—")
        )
        self.witness_label.setText(
            f"GitHub 見證：{w.status}｜倉庫 {w.repo or '—'}｜Commit {sha_short}｜"
            f"讀回時間 {w.github_server_readback_at or '—'}（{witness_cutoff}）"
        )

        if dto.needs_review_files:
            self.needs_review_banner.setVisible(True)
            self.needs_review_banner.setText(
                "NEEDS_REVIEW 告警：" + "、".join(dto.needs_review_files)
            )
        else:
            self.needs_review_banner.setVisible(False)
            self.needs_review_banner.setText("")

        r = dto.regime_light
        self.regime_title.setText(f"美股波動警戒燈（{r.advisory_note}）")
        self.regime_detail.setText(
            f"燈號：{r.advisory_regime}｜狀態：{r.bridge_state}｜執行日：{r.execution_date or '—'}\n"
            f"^SOX：{r.sox_summary} ｜ ^IXIC：{r.ixic_summary} ｜ ^GSPC：{r.gspc_summary}"
        )

        slot_txt = (
            f"進場槽位：#{dto.entry_slot_id if dto.entry_slot_id is not None else '—'}"
            f"（可用={dto.entry_slot_available}）｜預計出場日：{dto.planned_exit or '—'}｜"
            f"本輪到期槽數：{dto.maturing_slots_count}"
        )
        if dto.settlement_date:
            slot_txt += f"｜最新結算日：{dto.settlement_date}（軋差 {len(dto.netting_rows)} 筆）"
        self.slot_summary_label.setText(slot_txt)

        self.netting_table.setRowCount(len(dto.netting_rows))
        self.netting_table.setVisible(bool(dto.netting_rows))
        for idx, n_row in enumerate(dto.netting_rows):
            vals = (n_row.symbol, n_row.action, n_row.net_shares, n_row.net_amount_twd, n_row.slot_legs)
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.netting_table.setItem(idx, col, item)

        self.candidates_header.setText(
            f"今日 A0 候選排序（顯示 {len(dto.candidates)} 檔｜"
            f"{dto.signal_role or 'T-1'} 計分日：{dto.momentum_latest_session or '—'}｜"
            f"母體 quote 日：{dto.source_quote_session or '—'}）"
        )
        self.candidates_table.setRowCount(len(dto.candidates))
        for idx, c_row in enumerate(dto.candidates):
            vals = (
                str(c_row.rank),
                c_row.symbol,
                str(c_row.liquidity_rank),
                c_row.mom20_bp,
                c_row.beta120,
                c_row.restriction_badge or "正常",
            )
            for col, text in enumerate(vals):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.candidates_table.setItem(idx, col, item)
