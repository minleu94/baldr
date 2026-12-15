# baldr 角色路由

> 本頁是唯一人類可讀的角色路由入口。六份角色卡是各角色行為權威；[ROLE_ROUTING.json](ROLE_ROUTING.json) 是供 [document_control](../../scripts/document_control.py) 的 `route` 使用的機器可讀投影，兩者由同一規則維護。若工具回報 `needs_classification`，由 root 根據任務與影響範圍分類，不猜選角色。

依 [AGENTS.md](../../AGENTS.md) 與[共同規範](shared_context.md)開工。

## 角色選擇

| 任務訊號 | 主要角色 | 權威卡 |
|---|---|---|
| 技術選型、架構邊界、風險、是否該做 | Tech Lead | [tech_lead.md](./tech_lead.md) |
| SQLite／CSV／原始資料完整性、來源比較、品質 | Data Audit | [data_audit_agent.md](./data_audit_agent.md) |
| 刪除、搬移、清理或依賴精簡的影響盤點 | Data Cleanup | [data_cleanup_agent.md](./data_cleanup_agent.md) |
| 已授權的功能實作、修錯、UI／測試修改 | Execution | [execution_agent.md](./execution_agent.md) |
| 文件覆蓋、索引、手冊及專題文件同步 | Documentation | [documentation_agent.md](./documentation_agent.md) |
| 測試路由、QA 計畫、健康檢查或結果判讀 | Testing / QA | [testing_qa_agent.md](./testing_qa_agent.md) |

任務可由同一位 Agent 依序戴上多個角色處理；這是預設方式。只有使用者或適用指令明確授權獨立 subagent 時才委派，並為其指定有限輸入、輸出與檔案範圍。Root 始終是任務負責者，負責整合與交付，不因委派而轉移責任。

`ROLE_ROUTING.json` 定義基本角色組合。使用 `scripts/document_control.py route --kind ... --request ...` 初判，依每項實際修改加上 `--changed-file`。可選 `query`、`documentation`、`implementation`、`ui`、`data_audit`、`data_write`、`architecture`、`cleanup`、`bootstrap`、`release`。未分類或條件衝突交 root 裁決。

## 風險分級與 QA 分流

以 `route.risk_level` 判斷 R0–R5，`risk_factors` 列出每個命中條件的下限，取最高級。舊 `risk` 保留原分類，兩者不可互換。角色、風險與測試建議都不提供授權。

| 等級 | 典型範圍 | 複核重點 |
|---|---|---|
| R0 | 無變更的查詢、唯讀稽核 | 來源、可得性及證據限制 |
| R1 | 一般文件 | 正文、連結與覆蓋 |
| R2 | 已定位的程式或單頁 UI | 局部回歸及既有必要檢查 |
| R3 | 共用元件、跨模組、架構評估或未定位的實作 | 依賴、整合、未知範圍 |
| R4 | 金融核心、列管架構契約、安裝 | 專項防線及相容性 |
| R5 | 資料寫入、清理、發布、移機或敏感意圖衝突 | 精確授權、影響與復原 |

分類以 [ROLE_ROUTING.json](ROLE_ROUTING.json)、實際申報路徑及量化清冊為依據。R0 仍遵守資料保護。R5 提示只要求確認適用範圍，例如詢問刪除影響仍維持唯讀。無唯一意圖時先由 root 明示 kind。

## 必要複核

- 模組、資料流或介面異動須先審設計，契約改後重核整合。品質與來源查核唯讀，清理先核引用與復原。正式變更另核精確授權。
- [路由工具](../../scripts/document_control.py)合併 JSON 路徑與[量化清冊](skills/quant_defense_guard.md)。實際金融或 UI 修改即使 kind 不符仍加 Gate，混合變更取聯集。檔名無法揭示全部依賴，root 須補核新檔、改名與間接影響。
- [Team](skills/team.md) 區分必要 Gate 與條件式覆蓋。高風險及發布由 root 核角色、授權、證據與 Git 範圍。
