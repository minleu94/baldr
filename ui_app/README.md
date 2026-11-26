# Tkinter UI 模組（舊版，僅供參考）

⚠️ **注意**：此模組為舊版 Tkinter UI 實作，僅供參考使用。

載入策略配置時，程式會先驗證內容再套用；格式不符時會顯示原因。回測 CSV 的股票代號以文字讀取，保留前導零。更新失敗後可查看原因並重新執行。

**當前推薦**：
- 新專案請使用 `ui_qt/`（PySide6/Qt UI）
- 業務邏輯請使用 `app_module/` 中的服務層
- 決策邏輯請使用 `decision_module/` 中的模組

**模組狀態**：
- `main.py`：Tkinter UI 主程式（已更新為使用 `decision_module`）
- 應用服務位於 `app_module/`，決策邏輯位於 `decision_module/`
- 此模組保留僅為向後兼容與參考用途
