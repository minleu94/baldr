"""回測表單的策略預設與標的清單來源。"""


def populate_preset_options(combo, preset_service, logger):
    combo.clear()
    combo.addItem("-- 選擇預設 --", None)
    try:
        presets = preset_service.list_presets()
        logger.info("[BacktestView] 找到 {len(presets)} 個預設")
        if not presets:
            combo.addItem("（尚無預設，請先儲存）", None)
        else:
            for preset in presets:
                name = preset.get("name", "")
                preset_id = preset.get("preset_id", "")
                if name and preset_id:
                    combo.addItem(name, preset_id)
                    logger.info("[BacktestView] 添加預設: {name} ({preset_id})")
    except Exception as e:
        import traceback
        logger.info("[BacktestView] 載入預設列表失敗: {e}")
        logger.error(traceback.format_exc())
        combo.addItem("（載入失敗）", None)


def selected_stock_codes(mode, stock_code_input, watchlist_id, watchlist_service, universe_service):
    if mode == "單一股票":
        code = stock_code_input().strip()
        return [code] if code else []
    selected_id = watchlist_id()
    if not selected_id:
        return []
    if selected_id == "watchlist_default" and watchlist_service():
        return watchlist_service().get_stock_codes()
    service = universe_service()
    if not service:
        return []
    watchlist = service.load_watchlist(selected_id)
    return watchlist.codes if watchlist else []
