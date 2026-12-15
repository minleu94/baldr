# 量化防線與時間契約

金融決策、策略、回測、推薦、篩選、績效、風控、資金與其依賴的變更或審查適用。遵守[共同硬規則](../shared_context.md#量化精度與時間安全)。先核對[決策與組合架構](../../01_architecture/current/decision_research_portfolio.md)及個別策略契約。

## 時間可得性

- 分開事件時間、首次可得時間、修訂版本可得時間、決策與成交時間。按同一時區比較，該版本須滿足 `available_time <= decision_time`。不得用觀測日、最新修訂值或交易日直接推定可得性。
- T 日開盤前不可使用當日收盤資料。收盤後僅在契約允許且可證明已可得時使用當日資料，成交另依交易契約。既有 T-1 限制（如 quantile 門檻）繼續適用。只有日期時依來源契約保守取值，無法證明時停止該部分並記錄缺口。
- 先固定當日 eligible universe，再依當日可得分數橫斷排名。禁用跨日分位排名、全期標準化與事後篩選。核對暖機、benchmark、持倉更新及成交先後。

## 檢查與範圍

金融變更前及交付前、相關 PR Review 時執行 `.\.venv\Scripts\python.exe scripts/quant_guard_linter.py`，遵守[受控執行規範](../shared_context.md#python-驗證程序與資源)。影響不明先查依賴，涉及金融核心時補列變更與測試。

- [精度](../../../scripts/check_financial_float_boundaries.py) 的 `FINANCIAL_FLOAT_BOUNDARY_FILES` 管理 float 轉型。允許的隔離邊界行尾須標 `# numeric-boundary: <category>`，類別限 dto、analytics、visualization。不得回流決策。
- [未來函數](../../../scripts/check_look_ahead_bias.py) 的 `STRATEGY_FILES_TO_SCAN` 檢查迴圈索引向前取值，排除合法 exclusive 上界。兩份清冊由路由直接引用。缺檔、無法讀取或解析須回傳非零。
- AST 僅覆蓋列管檔及已知模式。每次策略、回測、推薦或 factor 改動須新增符合資料流的 no-look-ahead 測試，涵蓋適用的同日臨界、未來資料擾動、跨函式或歷史修訂情境。人工核對可得性與精度證據。
