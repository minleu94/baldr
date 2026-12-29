"""回測清單選項與讀取失敗提示。"""


def populate_watchlist_options(combo, watchlist_service, universe_service, status, logger):
    combo.clear()
    combo.addItem("-- 選擇清單 --", None)
    load_errors: list[str] = []

    # 先加入跨 Tab 共用的觀察清單（如果可用）
    if watchlist_service:
        try:
            default_watchlist = watchlist_service.get_default_watchlist()
            if default_watchlist and len(default_watchlist.items) > 0:
                display_name = f"{default_watchlist.name} ({len(default_watchlist.items)}檔)"
                combo.addItem(display_name, "watchlist_default")
        except Exception as exc:
            logger.warning("回測載入預設觀察清單失敗：%s", exc)
            load_errors.append("預設觀察清單讀取失敗")

    # 再加入 Backtest 專用的選股清單（UniverseService）
    if universe_service:
        try:
            watchlists = universe_service.list_watchlists()
            for watchlist in watchlists:
                name = watchlist.get('name', '')
                count = watchlist.get('count', 0)
                watchlist_id = watchlist.get('watchlist_id', '')
                display_name = f"{name} ({count}檔)"
                combo.addItem(display_name, watchlist_id)
        except Exception as exc:
            logger.warning("回測載入選股清單失敗：%s", exc)
            load_errors.append("回測選股清單讀取失敗")

    status_label = status
    if status_label is not None:
        if load_errors:
            status_label.setText(f"⚠ {'、'.join(load_errors)}（與空清單不同，請稍後重試或檢查資料來源）。")
            status_label.setToolTip("、".join(load_errors))
            status_label.show()
        else:
            status_label.clear()
            status_label.setToolTip("")
            status_label.hide()
