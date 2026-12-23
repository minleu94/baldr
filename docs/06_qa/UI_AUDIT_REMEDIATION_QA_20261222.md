# Baldr UI 體檢修復與效能優化 QA 收據（2026-12-22）

- **基準 HEAD**：`dev` @ `b7ffcd73c` ＋ 既有未提交工作樹（完整保留未覆寫）
- **本輪原始收據目錄**：`output/tasks/ui-audit-remediation-20261222/`（含 `baseline/`、`batch1_v3/`、`perf_before/`、`perf_after/`、`item7_v2/`、`screenshots/`、`final_qa/`）

## 2026-12-23 收尾複核

- 個股 Markdown 以通過身分核對的當前報告快照匯出，來源表使用各來源的實際資料日與品質。歷史來源缺決策日仍保留來源身分。
- Preset 無法解析或版本不支援時保留原檔。自選僅顯示最新市場交易日的漲跌，計算所需的前一交易日收盤價缺件時顯示未知。覆盤缺天期或報酬口徑欄位時顯示錯誤，不將舊資料算入 H20。
- 收尾驗證的原始輸出見本機 `output/tasks/ui-audit-closeout-20261223/evidence/`。原表中的效能成果與截圖採離屏受控環境，原生高 DPI、真實盤中負載與真人 UAT 仍待驗。
- 延遲建構縮短首開時間，也把部分工作移到手動展開。原始 `perf_before_tabs/tabs_before.log` 和 `perf_after/tabs_after.log` 分別記錄基本面原表展開 `0.18 → 13.13 ms`、籌碼明細展開 `8.11 → 220.69 ms`。兩組都是合成資料上的測量。

## 逐項完成狀態總覽

| 項目 | 結論狀態 | 核心改動與驗證摘要 |
|---|---|---|
| 1. 全域 QSS 三處 `""` | **已完成並驗證** | 移除 `ui_qt/theme/qss.py` `midnightEmptyState[cardTone="info"|"warning"|"error"]` 三處字面 `""`；`test_ui_qt_theme.py` 驗證無殘留 `""` 且三態規則有效。 |
| 2. 推薦理由 RichText | **已完成並驗證** | `ui_qt/views/recommendation/presenter.py` 改採單次正則跳脫（`html.escape` 保護 `<`、`>`、`&`）、改用 `MIDNIGHT_ANALYST` 台股紅漲綠跌語意色與高對比深色底；同步 `ui_design_system_midnight_analyst.md`；`test_recommendation_view_presenter.py` 通過。 |
| 3. 覆盤統計分組與口徑 | **已完成並驗證** | `app_module/ui_visual_readonly_service.py` ＋ `ui_qt/widgets/outcomes_stats_panel.py` 依 `window_days`（H5/H10/H20/H60，預設 H20）與 `return_basis` 嚴格分組不混算；區分原始報酬與大盤／產業超額可用性（缺基準不補零）；明示「平均盈虧比（Payoff Ratio）」與「總獲利因子」。 |
| 4. 自選／持倉視覺條日期與 Decimal | **已完成並驗證** | `read_watchlist_visual_snapshot` 透過 `normalize_trade_date_iso` 處理 `YYYYMMDD`／`YYYY-MM-DD` 混用排序，收盤價與漲跌幅全採 `Decimal`（零價與缺值不補零），浮點僅留於 `paintEvent` 像素座標；同時加入各格式最新 5 交易日邊界查詢避免百萬列掃描。 |
| 5. 四元件讀取接回唯讀服務層 | **已完成並驗證** | `regime_breadth_strip.py`、`portfolio_visual_strip.py`、`outcomes_stats_panel.py`、`industry_rotation_chart.py`（及 `screener_custom_filter_panel.py`）移除直接 `sqlite3.connect` 與硬編碼 `F:\Min\Python\Project\FA_Data` fallback，統一走 `app_module/ui_visual_readonly_service.py` ＋ `connect_read_only_sqlite` ＋ `TWStockConfig`。 |
| 6. 個股大表欄寬與工作區延遲建構 | **已完成並驗證** | `stock_research_report_view.py` 改用表頭＋前 32 列字型採樣欄寬、基本面原表抽屜與籌碼明細延遲建構；`ui_qt/main.py` 對 `backtest`、`portfolio`、`strategy_library`、`storage` 導入 GUI thread 按需延遲建構（`@property` + 訊號單次接線 + 關閉不觸發建構）。同條件隔離前後對照：基本面首開 `49.15 → 15.15 ms`、籌碼首開 `240.21 → 5.83 ms`、主視窗冷啟動 `1744.94 → 1269.42 ms`。 |
| 7. 大自選清單與即時看盤 timer | **已完成並驗證** | `benchmark_ui_watchlist_integration.py --review-sqlite --iterations 15` 1,000／1,300 列暖切 p95 `15.41 / 15.37 ms`、最大停頓 `14.62 / 14.56 ms`（皆 `< 32 ms`）；`realtime_market_view.py` 新增盤中 125ms／盤後離線 1000ms 自動降頻與最小化暫停／恢復；17 路由正反向切頁無崩潰、反向暖切全數 `0.95～21.19 ms`。 |
| 8. 彈窗中文化、截圖與全模組 Mypy | **已完成並驗證** | 全站剩餘 8 檔 `QDialogButtonBox` 統一接上 `localize_button_box()`；補拍 `19_rt_realtime_market_default.png`（1440×900）與 `19_rt_realtime_market_narrow.png`（1024×710）並同步 `UI_AUDIT_MANIFEST.md`；修復 `data_module/gate7_shadow_adapter.py` 6 處最小型別窄化，全模組 `mypy` 由 6 錯降為 1,253 檔 0 錯誤。註：本機離屏受控環境為 96 DPI（1.0x），實體高 DPI（150% 1920×1080）受限於無外接 4K 螢幕未實機補拍。 |
| 9. 綜合選股單位、漏斗與版本化 Preset | **已完成並驗證** | 既有 `FilterCriterionRow` 單位尾碼與雙層母體／淘汰漏斗（含歸零瓶頸標示）已確認並強化 AND 交集說明；新增 `app_module/screener_preset_store.py`（`baldr-screener-preset.v1`）與面板儲存／載入／刪除列，驗證跨重開、舊扁平格式遷移、失效欄位警告與查詢一致。 |
| 10. 今日總覽收斂警告與個股最新身分 | **已完成並驗證** | `workbench_view.py` 空快照時提供單一「唯讀重新整理／檢查資料狀態」收斂引導列並保留各域未知／風險提示；`stock_research_workspace.py` 明示一般個股查詢為「一般個股研究（最新可用資料，非歷史快照）｜資料截至：…」，歷史快照保留決策日與來源。 |
| 11. 回測摘要淨值預覽與個股 Markdown 匯出 | **部分原本已具備且本次驗證／部分已完成並驗證** | 回測摘要輕量淨值預覽（`BacktestResultPanel.summary_equity_preview` / `update_summary_equity_preview`）為**原本已具備且本次透過 `test_ui_qt_backtest_charts_p2a.py` 驗證**；新增 `app_module/stock_research_markdown_export.py` 與 `StockResearchWorkspace`「匯出 Markdown」按鈕，保留來源、日期、快照身分與資料限制。 |

## 受控驗證摘要（最終收據）

- `py_compile`（全部 23 個變更 Python 檔）：PASS (`rc=0`)
- `tests/test_ui_qt_theme.py` + `tests/test_recommendation_view_presenter.py`：34 passed (`rc=0`)
- `tests/test_ui_visual_readonly_service.py` + `tests/test_batch3_screener_preset_and_markdown_export.py` + `tests/test_ui_qt_backtest_charts_p2a.py` + `tests/test_ui_qt_watchlist_pilot1.py`：26 passed (`rc=0`)
- `tests/test_ui_qt_update_view_workbench.py`（必要 UI 回歸）：118 passed (`rc=0`)
- `scripts/qa_validate_update_tab.py`（必要更新頁驗證）：24 passed / 0 failed / 4 skipped (`rc=0`)
- `mypy`（`ui_qt app_module data_module analysis_module backtest_module decision_module portfolio_module runtime`）：`Success: no issues found in 1253 source files` (`rc=0`)
- 限制：正式資料寫入、排程啟用、Gate 資格、真人 UAT 與 150% 4K 實體螢幕截圖均不在本輪範圍內，不外推為正式產品驗收。
