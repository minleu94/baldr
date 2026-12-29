"""自選清單在寬窄視窗的面板和動作列配置。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QBoxLayout


def apply_watchlist_layout(*, main_is_narrow, product, width, height, pane_sizes,
                           main_splitter, work_title, candidate_hint, universe_hint,
                           analysis_hint, watchlist_ops_layout, research_actions_layout,
                           batch_actions_layout, secondary_actions_layout, management_splitter):
    if main_is_narrow:
        main_splitter.setOrientation(Qt.Vertical)
        main_splitter.setSizes(
            pane_sizes(height, vertical=True)
        )
        work_title.setVisible(False)
        candidate_hint.setVisible(False)
        universe_hint.setVisible(False)
        analysis_hint.setVisible(False)
    else:
        main_splitter.setOrientation(Qt.Horizontal)
        main_splitter.setSizes(
            pane_sizes(width, vertical=False)
        )
        # 外層 QGroupBox 已提供唯一主標題，避免桌面版重複顯示「觀察候選池」。
        work_title.setVisible(False)
        candidate_hint.setVisible(not product)
        universe_hint.setVisible(True)
        analysis_hint.setVisible(True)

    action_direction = (
        QBoxLayout.Direction.TopToBottom
        if main_is_narrow
        else QBoxLayout.Direction.LeftToRight
    )
    watchlist_ops_layout.setDirection(
        QBoxLayout.Direction.LeftToRight
        if product and width >= 570
        else action_direction
    )
    detail_actions_direction = QBoxLayout.TopToBottom if product and width < 1150 else action_direction
    research_actions_layout.setDirection(detail_actions_direction)
    batch_actions_layout.setDirection(detail_actions_direction)
    if secondary_actions_layout is not None:
        secondary_actions_layout.setDirection(action_direction)

    # 子元件的窄版尺寸先完成，再重設主分割比例，避免 Qt 依舊的 sizeHint
    # 把面板強制擠壓而造成內部內容重疊。
    if main_is_narrow:
        main_splitter.setSizes(
            pane_sizes(main_splitter.height(), vertical=True)
        )
    else:
        main_splitter.setSizes(
            pane_sizes(main_splitter.width(), vertical=False)
        )

    if management_splitter is not None:
        # 右側固定採上下分割：上方選清單，下方看股票預覽。
        management_splitter.setOrientation(Qt.Vertical)
        height = max(height, 520)
        management_splitter.setSizes(
            [max(160, int(height * 0.38)), max(180, int(height * 0.62))]
        )
