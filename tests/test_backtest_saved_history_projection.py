from ui_qt.views.backtest.saved_result_summary import project_legacy_history_page


def test_history_projection_preserves_run_identity_and_missing_time():
    entries, scope = project_legacy_history_page(
        [{"run_id": "r1", "run_name": "甲", "stock_code": "2330", "strategy_id": "s", "created_at": ""},
         {"run_id": "r2", "run_name": "乙", "created_at": "2026-12-28T09:05:00Z"}],
        0, True,
    )
    assert entries[0] == ("甲 | 2330 | s | 保存時間未提供", "r1")
    assert entries[1][1] == "r2" and "2026-12-28 09:05" in entries[1][0]
    assert scope == "第 1 頁｜本頁 2 筆｜尚有較舊結果"
    assert project_legacy_history_page([], 1, False)[1] == "此頁沒有結果；請返回前一頁"
