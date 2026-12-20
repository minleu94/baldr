# UI/UX 與視覺化審查專區

本目錄保存 Baldr Qt 介面的 **UI 頁面地圖（長相與區塊）**、資料視覺化工作流盤點與基準截圖說明。本機產出的 PNG 截圖（`screenshots*/`）依 [Git 排除規則](../agents/git_exclusions.md) 不納入版本控制，可隨時由 `scripts/capture_*.py` 重產。

## 文件清單

- [UI/UX 與視覺化審查規格書（UI Audit Manifest）](UI_AUDIT_MANIFEST.md)：**現行 UI 頁面地圖**（19 頁、區塊、對應檔案、痛點與截圖對照；2026-12-20 已補「即時看盤」並更新靜態掃描債務）。
- [資料視覺化與工作流盤點（Data Viz Workflow Inventory）](DATA_VIZ_WORKFLOW_INVENTORY.md)：各頁面資料庫持有量 × 實際呈現方式 × 操作摩擦點盤點。

## 本機截圖資料夾定位（不進 Git）

| 資料夾 | 狀態 | 說明 |
|---|---|---|
| `screenshots/` | 基準（2026-12-03） | 26 張基礎頁面截圖（`1920x1080`、`QT_SCALE_FACTOR=1`、`MIDNIGHT_ANALYST`），對應 Manifest 第 01–18 頁 |
| `screenshots_v2/` | 基準（2026-12-03） | 21 張滿載資料與互動展開態截圖，對應 `DATA_VIZ_WORKFLOW_INVENTORY.md` §4 |
| `screenshots_campaign_a/`、`screenshots_campaign_b/`、`screenshots_campaign_c/`、`screenshots_final/`、`screenshots_rescue/` | 過渡迭代紀錄（2026-12-04） | 當日多輪 UI 修正的對照截圖；不再作為新頁面基準，重拍時可收斂至單一基準資料夾 |

> **缺口**：`19 即時看盤`（`realtime_market_view.py`）為 2026-12-03 後新增，尚待補拍基準截圖。

## 相關入口

- [UI 工作區地圖](../../AGENT_CONTEXT.md#ui-工作區地圖)
- [Midnight Analyst 設計系統與視覺債務](../01_architecture/ui_design_system_midnight_analyst.md)
- [UI 功能契約（Qt）](../02_features/UI_FEATURES_DOCUMENTATION.md)
- [操作手冊](../07_guides/APPLICATION_MANUAL.md)
- [產品與個股研究 QA 索引](../06_qa/PRODUCT_UX_QA_INDEX.md)
- [文件總索引](../00_core/DOCUMENTATION_INDEX.md)
