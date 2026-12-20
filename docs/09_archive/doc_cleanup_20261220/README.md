# 2026-12-20 核心文件瘦身與 UI 地圖整合封存包

本目錄保存 2026-12-20 整理三份高膨脹權威文件前之**逐位元組完整原件（exact-byte originals）**。這些原件僅供歷史追溯與必要時的精確恢復，**不作為現行權威正文**。

## 原件清冊與 SHA-256

| 原路徑 | 封存路徑 | 原件 bytes | 原行數 | SHA-256 | 處置 |
|---|---|---:|---:|---|---|
| `docs/00_core/PROJECT_SNAPSHOT.md` | [`originals/PROJECT_SNAPSHOT.md`](originals/PROJECT_SNAPSHOT.md) | 157,533 | 419 | `1734D562875060F216B73BDF5B55F389E71C49AE6BC72923B9C59BECE8358BC9` | 瘦身至 33,183 bytes（128 行）；保留未提交之 2026-12-16 Evidence／Paper 交接段落、所有表格、`#current-gate-worklist`、`#gate-evidence-assessment` 與硬限制；將 L3–L321 之舊日期化長段收斂為摘要表並連回原件與 QA。 |
| `docs/02_features/UI_FEATURES_DOCUMENTATION.md` | [`originals/UI_FEATURES_DOCUMENTATION.md`](originals/UI_FEATURES_DOCUMENTATION.md) | 229,054 | 1,207 | `936512556DBDE0B73108C8753AE01220DE23620E95682D32175D4A65F2AD6904` | 瘦身至 112,723 bytes（665 行）；移除頂部 207 行無標題更新摘要與底部 350 行舊日期段落（2026-09-06～2026-10-15），完整保留 9 個 `#workspace-*` anchor、`#ui-contract`、`#date-history` 與 UI 契約正文；新增指向 `UI_AUDIT_MANIFEST.md` 的快速分流。 |
| `docs/01_architecture/current/application_and_workspaces.md` | [`originals/application_and_workspaces.md`](originals/application_and_workspaces.md) | 46,905 | 223 | `5A672B881A45786367C0D6E006C560BECE0705CE72A5EA605B24BEA70CC4ABEC` | 保留全部現行契約與 anchor，僅於頂部加入章節目錄與反膨脹維護原則。 |

> 備註：`originals/PROJECT_SNAPSHOT.md` 包含整理當下工作樹尚未提交的 `2026-12-16 Evidence／Paper 查核交接` 段落（該段落亦完整保留於現行 `docs/00_core/PROJECT_SNAPSHOT.md`）。

## 恢復方式

若需對照或恢復單一文件，先核對上方 SHA-256 與目前 `git diff`，再針對精確範圍還原，切勿整包覆寫他人未提交變更。
