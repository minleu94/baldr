# ML 競技場實驗清冊與 V27 前瞻驗證（2026-12-14）

> **2026-12-15 風險更新：** V27 與多持有期研究使用的歷史法人候選包，原產生器以交易日加一推算可得日而未核實回補列的觀測時鐘；定向樣本的來源版本時間不符合歷史決策時點。既有比較保留研究歷史，不作主要 PIT、正式推薦或績效晉升證據。[追查與進度](ML_P0_WORKING_EVIDENCE_20261215.md)

**重驗更新**　下表記錄原始狀態。[12/14 多持有期診斷](COLAB_HORIZONS_20261214.md)已修正名單與全池等權，另完成 108 次擬合。H6d 已累積六個決策日，尚無成熟 H20 標籤。新補的[非 PIT 資料](STOCK_RESEARCH_DATA_WIRING_AND_BACKFILL_20261214.md)未進歷史重訓。

**同日追加**　[V27 五組特徵重訓](COLAB_V27_TREES_20261214.md)完成 40 次擬合。24 欄 LightGBM 列為排序研究候選，原有每日 HGB 不變。此次屬另列的配對診斷，不併入下方舊清冊的 311 個名稱。

**決策**　保留 A0 規則 Paper、V2、V27 HGB 固定對照及隔離法人觀測臂。LightGBM 留作可重現的備選。停止沿用舊 H5 大量搜尋，優先補齊來源、驗證新資料的增益。正式 ML 影響仍為零。[產品用途](../00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#124-ml-輔助選股與持倉判讀2026-12-14-納入) · [工程交付](../00_core/ROADMAP_6M_ENGINEERING.md#ml-research-delivery)

## 盤點口徑

以本機 output/tasks/ 下的 ml-arena-sweep-20261129/evidence/master_trial_registry.json 為索引，補早期報告、後續診斷及前瞻線。逐檔核對登錄的 35 份歷史結果 SHA-256 均符合，另 12 次嘗試未登錄結果檔，保留缺件。第一輪 265、第二輪 27、附加研究 19，共 311 個名稱，含重用和對照。登錄表的 N_clean 23、敏感度上界估計 536 都不能替代全域去重次數。缺完整選參紀錄與同口徑日淨報酬，DSR 未定。未重跑歷史訓練，未盤查未同步的遠端工作階段。歷史 2022–24 OOF 與 2025–26 DEV 已查看，不能再充當未見測試集。

## 研究去留

| 範圍 | 已知結果與下一步 |
|---|---|
| 11/07–14 合成、E0–E3、P1 routing、年／季 cadence | 合成只驗流程。真實歷史探索缺正式 PIT、標籤與保留集，保留作資料管線參考。[早期報告核對](ML_ARENA_RUN_EVIDENCE_RECONCILIATION_20261115.md) |
| C0、V1–V8 | 從乾淨前綴、逐日盯市及公司行動，到多種子、混合與消融。保留重現和成本檢查，早期版本的比較口徑不同。 |
| V9–V15 | 擴充 Top-300、跨池、曝險及壓力比較。V15 的 Cross_50W6_50MomEMA3 在 30bp 三窗相對 TRI 皆正，僅保留為歷史對照。 |
| V16–V20 | V16 低波動減半改善 OOF 回撤但 DEV 落後基線 6.45 個百分點。V17–19 在 30bp 的 OOF 超額皆負。V20 重現，無跨期合格的動態曝險升級。 |
| V21–V23 | 法人 16 組僅外資 20 日比率 Top-150 通過當輪 OOF。F22 嚴格 PIT 無可用鍵，8 組回退。季報營業利益成長有 2/8 通過，但 DEV 超額皆負。 |
| V24–V26 | 規則與 Top-150 營業利益成長各半，V25 重現 V24。30bp 下 OOF 超額 +38.24%，DEV +16.39% 低於基線 +81.15%。V26 放寬至公告日的月營收探索仍為負。保留季報混線對照。 |
| V27 | HGB、LightGBM 當輪 OOF 超額分別 +39.58%、+22.14%，各 512 筆 parity。只有 HGB 每日跟蹤。12/03 缺值對照中 121,188 筆開發期候選有 110,088 筆分數變動逾 1e-6，原輸入與全缺值均落後 TRI。12/04 修正市場四欄轉換，前後收據分段。 |
| V28–V31 | 七種排序／融合、因果門控、十二種調倉與容量配置未過各輪門檻。V31 無合格權重，未啟用 V3。 |
| Top-100 窗口與 residual meta | 前者只保留完整交易日配對重算，原毛報酬代理不作配置依據。A2 對 A1 的 2022–24 年化淨增量證據不足。 |
| E01–E03 | 延遲退出診斷完成，除權息／開盤缺標仍受阻，跨槽淨額固定名單重播通過。保留結算工具，無新合格 trial。 |
| E04–E08 | 買賣緩衝、持有期、動能、權重與處置濾網共 13 個歷史變體，未取代 A0。 |
| E09–E13 | E10 beta 目標與 E11 樣本間隔／獨特性共 8 變體、99 次擬合觸發停止條件。E09、E12、E13 依事前規則未跑。 |
| E14–E17 | E14 等歷史產業 PIT。E15 月營收無穩定增量，首版與 36 個月歷史不足。E16 分點榜單截尾，待授權全量。E17 中型池直接切片有 1,088/1,110 日重疊，先重建全市場成交值、可交易母體與公司行動。[探路規格](ML_ARENA_H5_RETIREMENT_AND_E17_SCOUT_PLAN_20261130.md) |
| 台美 regime、A0、V2 | 大盤風險實驗 Gate 1 被拒，沒有自動減碼。A0 累積規則 Paper，V2 保留動能、低波與季報對照。[研究線界線](../02_features/ML_ARENA_SUMMARY_AND_A0_DASHBOARD_SPEC.md) |
| H5、H6d、H10–H360 | 舊 H5 重訓退役建議維持。12/07 H6d 僅一日三筆，未訓練。多天期結果因未來標籤篩選及等權基準錯置待重驗。[更正與重驗條件](ML_ARENA_MULTI_HORIZON_H180_H360_STUDY_20261207.md#horizon-evidence-correction) |

判讀另核對 ml-arena-routing-100-20261118 的 V16_V20_FINAL_SUMMARY.md、V21_V25_FINAL_SUMMARY.md、V26_F22_REVENUE_AUDIT_SUMMARY.md，ml-arena-stage2-20261123/STAGE2_FINAL_SUMMARY.md、arena-experiments-20261203/evidence/RESULTS.md、arena-v27-consistency-20261204/RESULTS.md 及 output/colab_models/shadow/weekly_2026-12-07/weekly_summary.md。

## V27 觀測對照

原 runner 僅合併價量、市場及季報，八欄籌碼均未接入。原規格要求缺合格 available_date 就保留缺值。新的 observed_flow_shadow 使用同一凍結 HGB 及候選池，以 V2 同日 materialized_at_utc 為截止，唯讀檢查 Phase 3C 過去 20 個交易日的來源版本、payload 雜湊、對帳與觀測時鐘。六欄為外資及投信的 5／20 日金額占比與最長 20 日連買。觀測時鐘只證明本機已取得資料。此臂不具正式 PIT、晉級或持倉權限。缺件保留 NaN，缺整日則該臂 blocked。既有兩條 candidate_lines 仍按原模型缺值政策執行。

| 回放日 | 六欄各自覆蓋 | 結果 |
|---|---|---|
| 12/03 | 299/300 | 修正轉換後的兩臂 Top-5 分別吻合 12/03 r04 的 B、C。當天封存的是修正前 A，不能用回放替換。 |
| 12/14 | 299/300 | 7717 缺合格列。兩條原線持倉與當日封存一致，法人臂與 HGB 對照成員相同，第四、五名互換。 |

信用另以 [Tier-1 OpenAPI](../03_data/TIER1_PIT_MOPS_US_CLOCK_SNAPSHOT_SPEC.md) manifest、每日檔及原件雜湊核對。只在 TPEx 兩端報表日、觀測截止、張數與股票資格均符合時另產生 credit_top5 診斷，沿用訓練的張轉 1,000 股。12/14 需要 11/13 與 12/11。12/01 才開始收集，僅後端點可驗，合格 0。TWSE 原件缺報表日，維持缺值。禁止以舊信用候選或抓取日替代。

QA 位於 output/tasks/v27-chip-roadmap-20261214/final/。模型環境 sklearn 1.6.1 與本機 1.8.0 有版本警告，512 筆 parity 最大誤差 0 只涵蓋該測試集。以專案根目錄執行 `.venv\Scripts\python.exe scripts/run_bounded_qa.py --output-dir <新目錄> --name replay -- output/tasks/arena-shadow-forward-20261122/run_v27_hgb_shadow.py --decision-date 2026-12-14 --preview`，核對 replay.log 的 status、sources、non_null、excluded、credit_status 與 top5。預覽不寫日決策。若需復原，先比對 runner 與任務目錄原版備份雜湊，停止採用新觀測臂，保留歷史收據。專案內 scripts/research/v27_shadow_runner.patch 記錄本機 runner 接線差異。

## 歷史收據明細

相對路徑從 output/tasks/ 起算。「符合」僅代表原件雜湊一致。缺收據列的 0 表示無已登錄名稱。

| 原件或嘗試目錄 | SHA-256 | 名稱數 | 登錄名稱 |
|---|---|---:|---|
| ml-arena-routing-100-20261118/colab/arena_robustness_v7_summary.json | 符合 | 20 | C1_Global、Causal_Shrinkage_Router_tau150、Causal_Shrinkage_Router_tau50、Causal_Shrinkage_Router_tau500、Fixed_4Model_Blend、Fixed_4Model_HalfCash_DownHighVol、Fixed_Equal_Expert_Rank_Mix、Gate_MiddleLowVol_Only_W6_50_50、MOPS_CrossSectionalRank_HGB、MOPS_EventFlags_HGB、MOPS_Rank_EMA3、MOPS_Rank_EMA5、MOPS_Rank_HalfCash_DownHighVol、MOPS_Rank_InvVol10、MOPS_Rank_VolTarget15、Momentum20、Regime_MOPS_W6_HalfCash_DownHighVol、W6_Causal_IC_3Expert、W6_EMA3、W6_InvVol10 |
| ml-arena-routing-100-20261118/colab/c0_clean_prefix_summary_v1.json | 符合 | 0 | — |
| ml-arena-routing-100-20261118/colab/daily_mtm_ledger_v3_summary.json | 符合 | 6 | C1_Global、MOPS_CrossSectionalRank_HGB、MOPS_EventFlags_HGB、MOPS_Raw_HGB、PriceOnly_HGB、W6_Causal_IC_3Expert |
| ml-arena-routing-100-20261118/colab/daily_mtm_ledger_v4_summary.json | 符合 | 12 | C0_CleanPrefix_v2、C0_Strict、C1_Global、Fixed_Equal_Expert_Rank_Mix、Gate_MiddleLowVol_Only_W6_50_50、MOPS_CrossSectionalRank_HGB、MOPS_EventFlags_HGB、MOPS_Raw_HGB、Momentum20、PriceOnly_HGB、W5_Liquidity_Residual_Router、W6_Causal_IC_3Expert |
| ml-arena-routing-100-20261118/colab/daily_mtm_ledger_v5_summary.json | 符合 | 16 | Blend_MOPSEvent_W6_50_50、Blend_MOPSRank_MOPSEvent_W6_Eq、Blend_MOPSRank_W6_50_50、C0_CleanPrefix_v2、C0_Strict、C1_Global、Fixed_Equal_Expert_Rank_Mix、Gate_MiddleLowVol_Only_W6_50_50、MOPS_CrossSectionalRank_HGB、MOPS_EventFlags_HGB、MOPS_Raw_HGB、Momentum20、PriceOnly_HGB、Regime_MOPS_W6_Complement_v1、W5_Liquidity_Residual_Router、W6_Causal_IC_3Expert |
| ml-arena-routing-100-20261118/colab/daily_mtm_ledger_v6_summary.json | 符合 | 12 | C1_Global、Causal_Expanding_Regime_Router_v1、Fixed_Equal_Expert_Rank_Mix、Gate_MiddleLowVol_Only_W6_50_50、MOPS_CrossSectionalRank_HGB、MOPS_EventFlags_HGB、Momentum20、Regime_MOPS_W6_Complement_v1、Regime_MOPS_W6_HalfCash_DownHighVol、Regime_MOPS_W6_Top10_In_HighVol、W6_Causal_IC_3Expert、W6_HalfCash_DownHighVol |
| ml-arena-routing-100-20261118/colab/lowvol_complementarity_summary_v1.json | 符合 | 9 | C0_CleanPrefix_v2、C0_Strict、C1_Global、Fixed_Equal_Expert_Rank_Mix、Gate_LowVol_W5_C0_50_50、Gate_LowVol_W6_50_50、Momentum20、W5_Liquidity_Residual_Router、W6_Causal_IC_3Expert |
| ml-arena-routing-100-20261118/colab/mops_rev_7fold_summary_v1.json | 符合 | 4 | C1_Global、PriceOnly_HGB、PricePlusMOPSRev_HGB、W6_Causal_IC_3Expert |
| ml-arena-routing-100-20261118/colab/mops_variants_ledger_summary_v2.json | 符合 | 6 | C1_Global、MOPS_CrossSectionalRank_HGB、MOPS_EventFlags_HGB、MOPS_Raw_HGB、PriceOnly_HGB、W6_Causal_IC_3Expert |
| ml-arena-routing-100-20261118/colab/v10_ablation_summary.json | 符合 | 21 | Blend_W6EMA3_RidgeEns3_w25、Blend_W6EMA3_RidgeEns3_w50、Blend_W6EMA3_RidgeEns3_w50_HalfCash、Blend_W6EMA3_RidgeEns3_w50_InvVol10、Blend_W6EMA3_RidgeEns3_w75、Blend_W6EMA3_Ridge_CleanNoRev、C1_Global、Fixed_Equal_Expert_Rank_Mix、MOPS_Event_Ens15、MOPS_Event_Single42、MOPS_Rank_Ens15、MOPS_Rank_Ens15_CleanNoRev、MOPS_Rank_Ridge_Ens3、MOPS_Rank_Ridge_a10、MOPS_Rank_Ridge_a100、MOPS_Rank_Ridge_a1000、MOPS_Rank_Ridge_a100_CleanNoRev、MOPS_Rank_Single42、Momentum20、W6_Causal_IC_3Expert、W6_EMA3 |
| ml-arena-routing-100-20261118/colab/v11_top300_summary.json | 符合 | 14 | Blend_W6EMA3_RichPrice、Blend_W6EMA3_RichPrice_InvVol10、LowVol20_Rank、Momentum20、RichPrice_CrossFamily_Blend、RichPrice_CrossFamily_InvVol10、RichPrice_CrossFamily_T150、RichPrice_HGB_Ens10、RichPrice_HGB_T150、RichPrice_Huber、RichPrice_Ridge、RichPrice_Ridge_EMA3、RichPrice_Ridge_T150、W6_EMA3 |
| ml-arena-routing-100-20261118/colab/v12_cross_universe_summary.json | 符合 | 16 | Blend_MomEMA3_RichCF_InvVol10、Blend_MomRich_InvVol10_HalfCash、Cross_50W6_25M_25R_HalfCash、Cross_50W6_25Mom_25Rich、Cross_50W6_50Mom、Cross_CausalInvVolBudget、Cross_CausalInvVol_HalfCash、MomEMA3_InvVol10_HalfCash、Momentum20、Momentum20_EMA3、Momentum20_EMA3_InvVol10、Momentum20_InvVol10、RichPrice_CF_InvVol10、T150_W6_EMA3、T300_MomEMA3_InvVol10、T300_RichPrice_CF_InvVol10 |
| ml-arena-routing-100-20261118/colab/v13_undiluted_summary.json | 符合 | 14 | Cross_40W6_40M_20R_HalfCash、Cross_40W6_40Mom_20Rich、Cross_50W6_50MomEMA3、Cross_50W6_50Mom_HalfCash、Cross_CausalInvVol_3Sleeve、MomEMA3_HalfCash、MomEMA3_RichCF_50_50_EW、MomEMA3_RichCF_50_50_HalfCash、MomEMA3_Top8_EW、MomEMA3_Top8_HalfCash、Momentum20_EMA3、RichPrice_CF_InvVol10、T150_W6_EMA3、T300_MomEMA3 |
| ml-arena-routing-100-20261118/colab/v14_dynamic_exposure_summary.json | 符合 | 5 | Base_100、MA60Half、VT15、VT18、VT18_MA60 |
| ml-arena-routing-100-20261118/colab/v15_stress_audit_summary.json | 符合 | 5 | Cross_404020_MA60Half、Cross_50W6_50MomEMA3、Cross_50W6_50Mom_MA60Half、T150_W6_EMA3、T300_MomEMA3 |
| ml-arena-routing-100-20261118/colab/v8_multiseed_summary.json | 符合 | 14 | Blend_Ens15_W6_EMA3_HalfCash、Blend_MOPS_Ens15_EMA5_W6_EMA3、Blend_MOPS_Ens15_W6_EMA3、C1_Global、Fixed_Equal_Expert_Rank_Mix、MOPS_Event_Ens15、MOPS_Rank_Ens15、MOPS_Rank_Ens15_EMA5、MOPS_Rank_Ens15_InvVol10、Momentum20、PriceOnly_Ens15、W6_Causal_IC_3Expert、W6_EMA3、W6_InvVol10 |
| ml-arena-routing-100-20261118/colab/v9_multiseed_summary.json | 符合 | 18 | Blend_W6EMA3_MOPSRankEns15、Blend_W6EMA3_MOPSRankRidge、C1_Global、Fixed_Equal_Expert_Rank_Mix、MOPS_Event_Ens15、MOPS_Event_Ridge、MOPS_Rank_Ens15、MOPS_Rank_Ens15_EMA5、MOPS_Rank_Ens15_HalfCash、MOPS_Rank_Ens15_InvVol10、MOPS_Rank_Ens15_VolTarget15、MOPS_Rank_Ridge、Momentum20、PriceOnly_Ens15、RiskParity_W6_MOPSRank_InvVol10、W6_Causal_IC_3Expert、W6_EMA3、W6_InvVol10 |
| ml-arena-routing-100-20261118/colab/v16/attempt_01 | 缺收據 | 0 | — |
| ml-arena-routing-100-20261118/colab/v16/attempt_02/summary.json | 符合 | 3 | base_full、ma60_half_control、v16_quiet_lowvol_half |
| ml-arena-routing-100-20261118/colab/v17/attempt_01/summary.json | 符合 | 4 | base_full、ma60_half_control、v16_quiet_lowvol_half、v17_quiet_lowvol_or_below_ma60_half |
| ml-arena-routing-100-20261118/colab/v18/attempt_01/summary.json | 符合 | 5 | base_full、ma60_half_control、v16_quiet_lowvol_half、v17_union_half_reference、v18_union_quarter_primary |
| ml-arena-routing-100-20261118/colab/v19/attempt_01 | 缺收據 | 0 | — |
| ml-arena-routing-100-20261118/colab/v19/attempt_02/summary.json | 符合 | 5 | base_full、ma60_half_control、v17_union_half_reference、v18_union_quarter_reference、v19_drawdown60_guard_half_primary |
| ml-arena-routing-100-20261118/colab/v20/attempt_01 | 缺收據 | 0 | — |
| ml-arena-routing-100-20261118/colab/v20/attempt_02/summary.json | 符合 | 3 | base_full、v16_quiet_lowvol_half、v19_drawdown60_guard_half |
| ml-arena-routing-100-20261118/colab/v21/attempt_01/summary.json | 符合 | 17 | base_full、chip_foreign_net_turnover_ratio_20_top150、chip_foreign_net_turnover_ratio_20_top300、chip_foreign_net_turnover_ratio_5_top150、chip_foreign_net_turnover_ratio_5_top300、chip_foreign_positive_buy_streak_top150、chip_foreign_positive_buy_streak_top300、chip_institutional_buy_margin_reduction_sedimentation_20_top150、chip_institutional_buy_margin_reduction_sedimentation_20_top300、chip_margin_balance_20d_reduction_rate_top150、chip_margin_balance_20d_reduction_rate_top300、chip_trust_net_turnover_ratio_20_top150、chip_trust_net_turnover_ratio_20_top300、chip_trust_net_turnover_ratio_5_top150、chip_trust_net_turnover_ratio_5_top300、chip_trust_positive_buy_streak_top150、chip_trust_positive_buy_streak_top300 |
| ml-arena-routing-100-20261118/colab/v22/attempt_01/summary.json | 符合 | 9 | base_full、revenue_revenue_avg3_vs_avg12_top150、revenue_revenue_avg3_vs_avg12_top300、revenue_revenue_mom_top150、revenue_revenue_mom_top300、revenue_revenue_yoy_acceleration_top150、revenue_revenue_yoy_acceleration_top300、revenue_revenue_yoy_top150、revenue_revenue_yoy_top300 |
| ml-arena-routing-100-20261118/colab/v23/attempt_01/summary.json | 符合 | 9 | base_full、quarterly_gross_margin_yoy_change_top150、quarterly_gross_margin_yoy_change_top300、quarterly_net_income_yoy_growth_top150、quarterly_net_income_yoy_growth_top300、quarterly_operating_income_yoy_growth_top150、quarterly_operating_income_yoy_growth_top300、quarterly_operating_margin_yoy_change_top150、quarterly_operating_margin_yoy_change_top300 |
| ml-arena-routing-100-20261118/colab/v24/attempt_01 | 缺收據 | 0 | — |
| ml-arena-routing-100-20261118/colab/v24/attempt_02/summary.json | 符合 | 5 | base_full、v24_all_passed、v24_base_plus_chip_foreign_net_turnover_ratio_20_top150、v24_base_plus_quarterly_operating_income_yoy_growth_top150、v24_base_plus_quarterly_operating_income_yoy_growth_top300 |
| ml-arena-routing-100-20261118/colab/v25/attempt_01/summary.json | 符合 | 4 | base_full、base_full_v16_quiet_lowvol_half、v24_best、v24_best_v16_quiet_lowvol_half |
| ml-arena-routing-100-20261118/colab/v26/attempt_01/summary.json | 符合 | 9 | base_full、revenue_revenue_avg3_vs_avg12_top150、revenue_revenue_avg3_vs_avg12_top300、revenue_revenue_mom_top150、revenue_revenue_mom_top300、revenue_revenue_yoy_acceleration_top150、revenue_revenue_yoy_acceleration_top300、revenue_revenue_yoy_top150、revenue_revenue_yoy_top300 |
| ml-arena-stage2-20261123/results/V27/attempt_01 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_02 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_03 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_04 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_05 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_06 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_07 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V27/attempt_08/V27_receipt.json | 符合 | 4 | hgb、lightgbm、multi_expert、ridge |
| ml-arena-stage2-20261123/results/V28/attempt_01 | 缺收據 | 0 | — |
| ml-arena-stage2-20261123/results/V28/attempt_02/V28_receipt.json | 符合 | 7 | fusion_all_v27、fusion_lambdarank_v27、fusion_ranknet_v27、fusion_yetirank_v27、lambdarank、ranknet、yetirank |
| ml-arena-stage2-20261123/results/V29/attempt_01/V29_receipt.json | 符合 | 4 | causal_ic_vol_gate、causal_ic_vol_gate_quiet、fixed_50_50、fixed_50_50_quiet |
| ml-arena-stage2-20261123/results/V30/attempt_01/V30_receipt.json | 符合 | 12 | r1_top10_cap0、r1_top10_cap1、r1_top5_cap0、r1_top5_cap1、r1_top8_cap0、r1_top8_cap1、r5_top10_cap0、r5_top10_cap1、r5_top5_cap0、r5_top5_cap1、r5_top8_cap0、r5_top8_cap1 |
| ml-arena-stage2-20261123/results/V31/attempt_01/V31_receipt.json | 符合 | 0 | — |
| ml-arena-window-top100-20261128/results/scorecard.json | 符合 | 16 | HistGradientBoosting__exp2014__train100__eval100、HistGradientBoosting__exp2014__train150__eval100、HistGradientBoosting__exp2014__train150__eval150、HistGradientBoosting__exp2014_hl504__train150__eval100、HistGradientBoosting__exp2014_hl504__train150__eval150、HistGradientBoosting__exp2018__train150__eval100、HistGradientBoosting__exp2018__train150__eval150、HistGradientBoosting__roll4__train150__eval100、HistGradientBoosting__roll4__train150__eval150、Ridge__exp2014__train100__eval100、Ridge__exp2014__train150__eval100、Ridge__exp2014__train150__eval150、Ridge__exp2018__train150__eval100、Ridge__exp2018__train150__eval150、Ridge__roll4__train150__eval100、Ridge__roll4__train150__eval150 |
| ml-arena-residual-meta-20261129/evidence/results/scorecard.json | 符合 | 3 | A0、A1、A2 |
