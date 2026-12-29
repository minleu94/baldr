"""工作台操作節奏、資料品質與每日檢查面板。"""

from types import SimpleNamespace

from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.theme_widgets import CollapsibleSectionPanel, MetricCard


def build_diagnostics_sections(content_layout, panel_with_title, make_state_label,
                               make_table, get_evidence_model, show_diagnostic_row):
    parts = SimpleNamespace()
    operating_loop_panel = CollapsibleSectionPanel(
        "操作節奏 / Read-only Operating Loop",
        collapsed=True,
        subtitle="每日盤後依序檢視的步驟狀態",
    )
    parts.operating_loop_collapsible = operating_loop_panel
    parts.operating_loop_section_title = operating_loop_panel.title_label
    parts.operating_loop_state_label = make_state_label()
    parts.operating_loop_progress_host = QFrame()
    parts.operating_loop_progress_host.setObjectName("workbenchOperatingLoopProgress")
    parts.operating_loop_progress_host.setStyleSheet(
        f"#workbenchOperatingLoopProgress {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
    )
    parts.operating_loop_progress_layout = QVBoxLayout(parts.operating_loop_progress_host)
    parts.operating_loop_progress_layout.setContentsMargins(10, 6, 10, 6)
    parts.operating_loop_progress_layout.setSpacing(4)
    parts.operating_loop_progress_host.hide()
    parts.operating_loop_list = QWidget()
    parts.operating_loop_list_layout = QVBoxLayout(parts.operating_loop_list)
    parts.operating_loop_list_layout.setContentsMargins(0, 0, 0, 0)
    parts.operating_loop_list_layout.setSpacing(6)
    operating_loop_panel.content_layout.addWidget(parts.operating_loop_state_label)
    operating_loop_panel.content_layout.addWidget(parts.operating_loop_progress_host)
    operating_loop_panel.content_layout.addWidget(parts.operating_loop_list)
    content_layout.addWidget(operating_loop_panel)

    evidence_panel = CollapsibleSectionPanel(
        "證據與品質 / Evidence Mode",
        collapsed=True,
        subtitle="核對資料來源品質、PIT 邊界與成熟度追蹤",
    )
    parts.evidence_collapsible = evidence_panel
    parts.evidence_section_title = evidence_panel.title_label
    parts.evidence_quality_bar_host = QFrame()
    parts.evidence_quality_bar_host.setObjectName("workbenchEvidenceQualityBar")
    parts.evidence_quality_bar_host.setStyleSheet(
        f"#workbenchEvidenceQualityBar {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
    )
    parts.evidence_quality_bar_layout = QVBoxLayout(parts.evidence_quality_bar_host)
    parts.evidence_quality_bar_layout.setContentsMargins(10, 6, 10, 6)
    parts.evidence_quality_bar_layout.setSpacing(4)
    parts.evidence_quality_bar_host.hide()
    parts.evidence_maturity_host = QWidget()
    parts.evidence_maturity_layout = QVBoxLayout(parts.evidence_maturity_host)
    parts.evidence_maturity_layout.setContentsMargins(0, 0, 0, 0)
    parts.evidence_maturity_host.hide()

    parts.evidence_summary_row = QWidget()
    evidence_summary_layout = QHBoxLayout(parts.evidence_summary_row)
    evidence_summary_layout.setContentsMargins(0, 0, 0, 0)
    evidence_summary_layout.setSpacing(10)
    parts.evidence_summary_layout = evidence_summary_layout
    parts.evidence_boundary_card = MetricCard("邊界與 Gate 摘要", "")
    parts.evidence_coverage_card = MetricCard("覆蓋率與缺口", "")
    parts.evidence_boundary_card.value_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; "
        "font-weight: normal; line-height: 145%;"
    )
    parts.evidence_coverage_card.value_label.setStyleSheet(
        f"color: {MIDNIGHT_ANALYST.text_secondary}; font-size: 12px; "
        "font-weight: normal; line-height: 145%;"
    )
    parts.evidence_boundary_card.value_label.setWordWrap(True)
    parts.evidence_coverage_card.value_label.setWordWrap(True)
    evidence_summary_layout.addWidget(parts.evidence_boundary_card, 1)
    evidence_summary_layout.addWidget(parts.evidence_coverage_card, 1)

    parts.evidence_table = make_table(get_evidence_model(), compact=True)
    parts.evidence_table.clicked.connect(lambda index: show_diagnostic_row(get_evidence_model(), index.row()))
    parts.evidence_table.selectionModel().currentRowChanged.connect(
        lambda current, _previous: show_diagnostic_row(get_evidence_model(), current.row())
    )
    evidence_panel.content_layout.addWidget(parts.evidence_maturity_host)
    evidence_panel.content_layout.addWidget(parts.evidence_quality_bar_host)
    evidence_panel.content_layout.addWidget(parts.evidence_summary_row)
    evidence_panel.content_layout.addWidget(parts.evidence_table)
    content_layout.addWidget(evidence_panel)

    rehearsal_panel, parts.evidence_rehearsal_section_title = panel_with_title(
        "工程預演狀態 / Evidence Rehearsal"
    )
    parts.evidence_rehearsal_summary_label = make_state_label()
    parts.evidence_rehearsal_detail_label = make_state_label()
    rehearsal_panel.layout.addWidget(parts.evidence_rehearsal_summary_label)
    rehearsal_panel.layout.addWidget(parts.evidence_rehearsal_detail_label)
    content_layout.addWidget(rehearsal_panel)

    checklist_panel = CollapsibleSectionPanel(
        "每日檢查清單 / Daily Checklist",
        collapsed=True,
        subtitle="逐項確認今日前置條件是否齊備",
    )
    parts.checklist_collapsible = checklist_panel
    parts.checklist_section_title = checklist_panel.title_label
    parts.checklist_progress_host = QFrame()
    parts.checklist_progress_host.setObjectName("workbenchChecklistProgress")
    parts.checklist_progress_host.setStyleSheet(
        f"#workbenchChecklistProgress {{ background: {MIDNIGHT_ANALYST.surface_2}; "
        f"border: 1px solid {MIDNIGHT_ANALYST.border_subtle}; border-radius: 6px; }}"
    )
    parts.checklist_progress_layout = QVBoxLayout(parts.checklist_progress_host)
    parts.checklist_progress_layout.setContentsMargins(10, 6, 10, 6)
    parts.checklist_progress_layout.setSpacing(4)
    parts.checklist_progress_host.hide()
    parts.checklist_list = QWidget()
    parts.checklist_list_layout = QVBoxLayout(parts.checklist_list)
    parts.checklist_list_layout.setContentsMargins(0, 0, 0, 0)
    parts.checklist_list_layout.setSpacing(6)
    parts.checklist_passed_panel = CollapsibleSectionPanel(
        "已通過項目", collapsed=True, accent_color=MIDNIGHT_ANALYST.success,
    )
    checklist_panel.content_layout.addWidget(parts.checklist_progress_host)
    checklist_panel.content_layout.addWidget(parts.checklist_list)
    checklist_panel.content_layout.addWidget(parts.checklist_passed_panel)
    content_layout.addWidget(checklist_panel)

    return parts
