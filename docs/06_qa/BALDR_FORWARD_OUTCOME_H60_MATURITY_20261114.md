# Forward outcome H60 到期候選重核（2026-11-14）

## 範圍與結果

依 Round 5 留存的 215 個尚無 H60 outcome 之推薦事件，使用正式 `daily_prices` 的實際交易日序列重核至最新價格日 **2026-11-13**。其中 **72** 個事件已達 60 個交易日且有個股收盤端點；另外 **143** 個尚未達到成熟日。此處只產生受控 dry-run 候選，沒有寫入 `evidence_outcomes`。

72 個成熟候選分三批、每批 24 個事件，透過既有 `run_scheduled_forward_outcomes` 執行 H60 dry-run。三批都回報 24 個可計算 outcome、0 個缺進場價、0 個缺到期價、0 個未成熟；其中共 **5** 筆缺產業基準。所有 72 筆都保留 `corporate_action_source_not_ingested` 與 `trading_restriction_source_not_ingested` 警告；輸入缺完整 cohort identity，健康收據列出 `events_missing_complete_cohort_identity`。來源觀察收據標示 `source_availability=unknown`、`pit_qualified=false`、`training_eligible=false`、`cross_read_snapshot_consistency=not_guaranteed`。

因此 72 筆仍是研究候選，沒有升格為正式資料列，也不能作 ML 樣本或績效宣稱。這批候選不屬競技場固定包；固定包未重建、模型未訓練。全 215 筆的大批 dry-run 曾碰到既有 128 MiB observation 上限而中止；改成 24 筆分批後完成，沒有放寬上限。讀回驗證器確認三批 source-observation manifest／chunks 完整且雜湊一致。

## 正式資料未變

- 三批收據皆為 `confirm=false`、`writes_evidence_db=false`、`source_db_changed=false`。
- 三批前後正式庫查詢仍有 **0** 筆該 cohort 的 H60 row；正式 `daily_prices` 最新日為 `20261113`。
- 原始受控產物及精簡讀回摘要位於 `F:/Min/Python/Project/BaldrStorage/repo-output/tasks/nonml-data-completion-20261114/outcomes_h60_round8_dryrun/`；完整 input observation raw chunks 保留在各批次目錄。

## 後續界線

不能對既有事件補造策略／universe cohort identity，也不能因價格端點已成熟而清除公司行動、可交易狀態、來源可得時間或 benchmark 警告。若要把 H60 寫入正式 outcome 表，需先解決事件身份契約與 source snapshot／用途界線，再經正式 producer 的健康 gate；此輪沒有繞過 gate。
