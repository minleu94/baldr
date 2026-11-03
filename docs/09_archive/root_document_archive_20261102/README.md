# 根目錄文件整理封存包

> 整理日期：2026-11-02。此資料夾保存原先散落在 repository 根目錄的日期化研究報告與舊 runbook；內容供追溯，不能代表目前產品狀態、資料來源核准、PIT/OOS Gate 或執行授權。

## 研究報告

四份外部來源／MOPS 文件記錄 2026-09 至 10 月的候選來源研究、獨立 review 與 bounded feasibility 工作。它們互有交叉引用；閱讀時應一併看原始日期及文件內的限制。現行狀態以 [Project Snapshot](../../00_core/PROJECT_SNAPSHOT.md)、[資料文件導覽](../../03_data/README.md)、[來源資格契約](../../03_data/BALDR_TRACK_B_DATA_READINESS_CONTRACT.md) 與具名 QA 為準。

## 舊 runbook

五份 JSON 是 2026-07 的 checkpoint／設定快照，非目前推薦命令或授權。revision 5／6 的歷史 retention 說明見 [ML Release V4 retention cleanup](../ML_RELEASE_V4_STORAGE_RETENTION_CLEANUP_2026_08_29.md)；舊 production closeout 見 [V4 operational closeout](../V4_0_OPERATIONAL_PRODUCTION_CLOSEOUT_2026_07_30.md)。目前狀態以 Project Snapshot、近期 QA 與 [Application Manual](../../07_guides/APPLICATION_MANUAL.md) 為準。

## 檔案、日期與校驗

「移動前 SHA-256」是在根目錄原件被搬移前計算；「封存後 SHA-256」是本封存包目前 bytes。為保持搬移後可點選，研究報告中指向 repository 內其他位置的 Markdown 連結已更新，因此個別封存後 hash 可能不同。JSON runbook 沒有修改。

| 檔案 | 文件日期 | 用途與限制 | 移動前 SHA-256 | 封存後 SHA-256 |
|---|---|---|---|---|
| [EXTERNAL_DATA_SOURCE_GAP_AUDIT.md](EXTERNAL_DATA_SOURCE_GAP_AUDIT.md) | 2026-10-10 | 外部資料來源缺口與候選研究；不是來源接受或正式 PIT/OOS 證明。 | `146500E0ECCA46451B6600FEB7011006B96D62E57B8D4B27C909106F6231E753` | `146500E0ECCA46451B6600FEB7011006B96D62E57B8D4B27C909106F6231E753` |
| [GEMINI_EXTERNAL_DATA_AUDIT_REVIEW.md](GEMINI_EXTERNAL_DATA_AUDIT_REVIEW.md) | 2026-09-28 | 外部來源主張的獨立審查；保留當時驗證狀態與限制。 | `913A08C3459DCC8646A4B45025DACC3276D48FFC10C0456197FF0B0B1696778E` | `A2A796DFE87B9698FB1647AE49B41619B3D96B025E20793C0BF235DBAAD91AA0` |
| [MOPS_PIT_FEASIBILITY_CODEX_REVIEW_PACKET.md](MOPS_PIT_FEASIBILITY_CODEX_REVIEW_PACKET.md) | 2026-09-29 | MOPS PIT 可行性唯讀 review packet；本機 scratch 證據不在 repository。 | `F9C90F61F873A662BB9E6A6EA374805F68642A82A89E94903ADF90A9D8EDD1DA` | `F9C90F61F873A662BB9E6A6EA374805F68642A82A89E94903ADF90A9D8EDD1DA` |
| [MOPS_PIT_FEASIBILITY_PROTOTYPE_REPORT.md](MOPS_PIT_FEASIBILITY_PROTOTYPE_REPORT.md) | 2026-09-29 | MOPS PIT bounded prototype 報告；不構成目前實作授權。 | `B3CF8D2628C14C500C840B5060358269228EDD2209985653A788E95C337D7309` | `B3CF8D2628C14C500C840B5060358269228EDD2209985653A788E95C337D7309` |
| [runbook_ml_revalidation_revision3.json](runbook_ml_revalidation_revision3.json) | 2026-07 | ML revalidation 舊版 checkpoint/config。 | `4841A4D4E376C28A7C9F89A0DD27EB6467565C2C7896D369F9C61057A2D2A785` | `4841A4D4E376C28A7C9F89A0DD27EB6467565C2C7896D369F9C61057A2D2A785` |
| [runbook_ml_revalidation_revision4.json](runbook_ml_revalidation_revision4.json) | 2026-07 | ML revalidation 舊版 checkpoint/config。 | `5E68893358CE81D773A0DFF7C2007B4D64C5B04DB45804B2045345EDDB953743` | `5E68893358CE81D773A0DFF7C2007B4D64C5B04DB45804B2045345EDDB953743` |
| [runbook_ml_revalidation_revision5.json](runbook_ml_revalidation_revision5.json) | 2026-07 | ML revalidation 歷史 checkpoint；現況回到 Snapshot 與近期 QA。 | `72B4F326FA0E6AD054822B7DB427243C0F65548F51DC7B0C7B683B9FBA782B10` | `72B4F326FA0E6AD054822B7DB427243C0F65548F51DC7B0C7B683B9FBA782B10` |
| [runbook_ml_revalidation_revision6.json](runbook_ml_revalidation_revision6.json) | 2026-07 | ML revalidation 歷史 checkpoint；現況回到 Snapshot 與近期 QA。 | `DFC06D1984EF14A18A46655BD9369B3A86BE45DFA1C72AA743DB0B05F98DA3A2` | `DFC06D1984EF14A18A46655BD9369B3A86BE45DFA1C72AA743DB0B05F98DA3A2` |
| [runbook_prod.json](runbook_prod.json) | 2026-07-30 | V4 production promotion 舊 runbook；不能視為目前執行計畫或授權。 | `65D7BB7457CEB1599BB0EDEC3ED4D86A6605C7C660B688E01AE8E09516CE1288` | `65D7BB7457CEB1599BB0EDEC3ED4D86A6605C7C660B688E01AE8E09516CE1288` |

## 導覽

- [資料文件導覽](../../03_data/README.md)
- [Archive README](../README.md)
- [Coverage History Entry 343](../DOC_COVERAGE_HISTORY_2026.md#coverage-entry-343)
