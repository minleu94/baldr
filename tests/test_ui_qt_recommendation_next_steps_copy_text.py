from pathlib import Path


def test_recommendation_view_names_next_steps_as_research_workflow():
    # 文案在結果面板與原 View 的右鍵選單中，重構後仍須逐一驗證。
    text = "\n".join(
        Path(path).read_text(encoding="utf-8")
        for path in (
            "ui_qt/views/recommendation_view.py",
            "ui_qt/views/recommendation/result_panel.py",
        )
    )

    assert "加入觀察清單" in text
    assert "送 Research Lab 批次回測" in text
    assert "送 Research Lab 推薦回放" in text
    assert "記錄到持倉管理" in text
    assert "重播整套 Profile/Config" in text
    assert "不是只回測今日名單" in text
    assert "升降級判讀需保存 Research Run / Evidence 後人工審核" in text
