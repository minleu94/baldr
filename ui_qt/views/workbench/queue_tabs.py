"""工作台唯讀待判讀、證據流與處理佇列元件。"""

from types import SimpleNamespace

from ui_qt.widgets.theme_widgets import EmptyStatePanel
from ui_qt.widgets.workbench_visuals import _WorkbenchTabs


def build_queue_tabs(*, panel_with_title, make_state_label, make_table,
                     get_review_model, get_evidence_feed_model, get_action_item_model,
                     show_detail, navigate_row, on_current_row, sync_inspector):
    parts = SimpleNamespace()
    parts.advanced_queue_tabs = _WorkbenchTabs()
    parts.advanced_queue_tabs.setObjectName("workbenchAdvancedQueueTabs")
    parts.advanced_queue_tabs.tabBar().setAccessibleName(
        "待辦與檢視器佇列頁籤"
    )

    review_panel, parts.review_section_title = panel_with_title("今日待判讀 / Today Review Queue")
    parts.review_panel = review_panel
    parts.review_state_label = make_state_label()
    parts.review_empty_state = EmptyStatePanel(
        "目前沒有明確人工判讀項目",
        "今日待判讀佇列目前為空；請查看背景證據流與每日檢查清單。空佇列不代表風險已確認。",
    )
    parts.review_table = make_table(get_review_model(), compact=True)
    parts.review_table.setAccessibleName("今日待判讀")
    parts.review_section_title.hide()
    parts.review_table.clicked.connect(lambda index: show_detail(get_review_model(), index.row()))
    parts.review_table.doubleClicked.connect(
        lambda index: navigate_row(get_review_model(), index.row())
    )
    review_panel.layout.addWidget(parts.review_state_label)
    review_panel.layout.addWidget(parts.review_empty_state)
    review_panel.layout.addWidget(parts.review_table)
    parts.advanced_queue_tabs.addTab(review_panel, "今日待判讀")

    evidence_feed_panel, parts.evidence_feed_section_title = panel_with_title(
        "背景證據流 / Background Evidence Feed"
    )
    parts.evidence_feed_panel = evidence_feed_panel
    parts.evidence_feed_state_label = make_state_label()
    parts.evidence_feed_table = make_table(get_evidence_feed_model(), compact=True)
    parts.evidence_feed_table.setAccessibleName("背景證據流")
    parts.evidence_feed_section_title.hide()
    parts.evidence_feed_table.clicked.connect(
        lambda index: show_detail(get_evidence_feed_model(), index.row())
    )
    parts.evidence_feed_table.doubleClicked.connect(
        lambda index: navigate_row(get_evidence_feed_model(), index.row())
    )
    evidence_feed_panel.layout.addWidget(parts.evidence_feed_state_label)
    evidence_feed_panel.layout.addWidget(parts.evidence_feed_table)
    parts.advanced_queue_tabs.addTab(evidence_feed_panel, "背景證據流")

    action_item_panel, parts.action_item_section_title = panel_with_title(
        "只讀 Action Items / Machine + Manual Queue"
    )
    parts.action_item_panel = action_item_panel
    parts.action_item_state_label = make_state_label()
    parts.action_item_table = make_table(get_action_item_model(), compact=True)
    parts.action_item_table.setAccessibleName("處理佇列")
    parts.action_item_section_title.hide()
    parts.action_item_table.clicked.connect(
        lambda index: show_detail(get_action_item_model(), index.row())
    )
    parts.action_item_table.doubleClicked.connect(
        lambda index: navigate_row(get_action_item_model(), index.row())
    )
    action_item_panel.layout.addWidget(parts.action_item_state_label)
    action_item_panel.layout.addWidget(parts.action_item_table)
    parts.advanced_queue_tabs.addTab(action_item_panel, "處理佇列")
    parts._queue_tables = (parts.review_table, parts.evidence_feed_table, parts.action_item_table)
    for table in parts._queue_tables:
        table.selectionModel().currentRowChanged.connect(
            lambda current, _previous, source=table: on_current_row(source, current)
        )
    parts.advanced_queue_tabs.tabBar().currentChanged.connect(sync_inspector)

    return parts
