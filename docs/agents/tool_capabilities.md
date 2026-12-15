# 工具能力與使用範圍

由 [AGENTS.md](../../AGENTS.md) 與[角色路由](skills_registry.md)決定本次工作。工具可用、已安裝、已允許某個命令，都不授予正式資料寫入、外傳、清理或發布權限。

## 載入方式

| 工作 | 優先入口 | 限制及替代方式 |
|---|---|---|
| 開發、修復、文件同步 | [baldr-product-workflow](../../.agents/skills/baldr-product-workflow/SKILL.md) | 重用有效上下文。缺少工具時依權威正文與原始 QA 判讀 |
| Vault、Canvas、Properties | [baldr-obsidian-workflow](../../.agents/skills/baldr-obsidian-workflow/SKILL.md) | 只用指定 vault，CLI 不可用時查 repo 索引 |
| 跨模組圖譜、設計審查 | graphify、ui-ux-pro-max 按需使用 | 檢查圖譜版本與目標平台。建圖、安裝及外部處理各按授權 |
| 外部研究、分析、資安、交付檔案 | 選與任務直接相關的專項 Skill | 先核資料範圍與輸出位置。外部服務只接受已核准的輸入 |
| 個人設定、外掛及快取 | 本機管理工具 | 同名多版本不代表同時啟用。未核對 owner、引用、版本回復及明確授權前保留 |

## 專案 MCP

| 服務 | 能力 | 邊界與替代方式 |
|---|---|---|
| twstock-context | 設定、Snapshot、啟動摘要 | 路徑視為本機資訊，查閱 TWStockConfig 與 Scoped SSOT 補核 |
| twstock-sqlite-inspector | 唯讀查詢、schema 與查詢計畫 | 先核資料庫和資料範圍。不可用時依 [Data Audit](data_audit_agent.md) 查核 |
| twstock-git-assistant | status、diff、log | 不提供提交或推送。必要時以限定路徑的 Git 命令核對 |
| twstock-evidence-access | 證據事件、研究紀錄、組合複核、權限模型與報告模板 | 保留原始來源和時間限制，不據摘要升格產品 Gate |
| yahoo-finance | 外部行情，專案設定停用 | 不自動開啟或外傳查詢，資料來源變更依產品契約 |

[健康檢查](../00_core/PRODUCT_CHANGE_WORKFLOW.md#治理健康檢查) 以 Python 3.11 靜態核對 MCP 名稱、啟用欄位及本機工具宣告，不執行 server，不輸出 command、env 或憑證。Gemini 核對共用匯入，Antigravity 核對四個 trigger 及六張角色適配。搬機仍須另外驗證路徑、實際啟動、平台載入與權限。

## QA 與維護

- 保留影子分流及完整 UI 驗收。相同環境可重用 mypy 增量快取，不因快取命中省略檢查。平行工作應隔離快取，保留共用驗證鎖。比較冷暖時間須固定版本、範圍和參數。
- Windows 缺少 symlink 權限時，目錄案例以實際 junction 測試。證據檔案案例可改用指向外部目錄的父層 junction，並驗證解析後確實越界。此替代不宣稱已驗證檔案 symlink。
- 全域命令規則由個人管理。撤銷預先允許前備份、逐條核對並回讀保留集合；備份與原始命令不得提交。舊命令若再次需要，依當前任務重新判定。
