from pathlib import Path


def test_watchlist_view_distinguishes_pure_watchlist_from_candidates():
    source = Path("ui_qt/views/watchlist_view.py").read_text(encoding="utf-8")

    assert 'QLabel("觀察候選池")' in source
    assert 'QGroupBox("候選池操作")' in source
    assert 'list_name = "自選清單" if pure_list else "候選池"' in source


def test_watchlist_view_exposes_research_lab_batch_handoff_copy():
    source = Path("ui_qt/views/watchlist_view.py").read_text(encoding="utf-8")

    assert 'QPushButton("整份觀察清單送批次回測")' in source
    assert "送出整份觀察清單的股票代碼，包含其他分頁及篩選隱藏的列。" in source
