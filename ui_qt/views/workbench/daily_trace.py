"""每日研究來源及成熟度追蹤文字。"""

from app_module.workbench_dtos import WorkbenchDailyEvidence
from ui_qt.models.workbench_table_models import display_workbench_value
from ui_qt.views.workbench.formatters import _daily_quality_text


def _format_daily_trace(daily: WorkbenchDailyEvidence) -> str:
    horizon_lines = [
        f"• {item.window_days} 日：總數 {item.total}｜已就緒 {item.ready}｜"
        f"待成熟 {item.pending}｜缺漏 {item.missing}"
        for item in daily.evidence_windows
    ] or ["目前未提供證據成熟度觀察。"]
    lines = [
        "本次每日來源（唯讀）",
        "本次結果",
        f"候選：{daily.stock_summary or '未提供'}｜"
        f"狀態：{display_workbench_value(daily.candidate_status or 'unknown')}",
        f"決策日：{daily.decision_date or '未知'}｜行情資料日：{daily.data_as_of_date or '未知'}",
        f"結果 ID：{daily.candidate_result_id or '未知'}",
        "候選來源與範圍",
        f"來源 ID：{daily.candidate_source_id or '未提供'}｜"
        f"候選資料日：{daily.candidate_data_date or '未提供'}｜"
        f"品質：{_daily_quality_text(daily.candidate_quality)}",
        f"要求檔數：{daily.candidate_requested_count if daily.candidate_requested_count is not None else '未提供'}｜"
        f"降級檔數：{daily.candidate_degraded_count if daily.candidate_degraded_count is not None else '未提供'}｜"
        f"缺漏檔數：{daily.candidate_missing_count if daily.candidate_missing_count is not None else '未提供'}",
        "全市場分母：未提供；這些筆數只代表候選來源範圍，不代表全市場覆蓋率。",
        "篩選與排除",
    ]
    if daily.candidate_exclusion_summaries:
        lines.extend(
            f"• {summary}" for summary in daily.candidate_exclusion_summaries
        )
    else:
        lines.append("來源未提供可顯示的排除摘要；不能據此判定沒有排除。")
    lines.extend(
        (
            "證據成熟度觀察",
            *horizon_lines,
        )
    )
    return "\n".join(lines)


def _format_daily_advanced_trace(daily: WorkbenchDailyEvidence) -> str:
    lines = [
        "來源與事件追蹤（技術欄位）",
        f"證據事件：總數 {daily.evidence_event_count}；每日 {daily.evidence_daily_event_count}；"
        f"身份不完整略過 {daily.evidence_skipped_incomplete_identity}",
        "來源識別",
        f"候選來源 ID：{daily.candidate_source_id or '未知'}；"
        f"來源 snapshot ID：{daily.candidate_source_snapshot_id or '未知'}",
        f"候選身份：{'；'.join(daily.candidate_identity) or '未知'}",
        f"證據範圍：{daily.evidence_scope_start or '未知'} 至 {daily.evidence_scope_end or '未知'}；"
        f"事件類型：{daily.evidence_event_type}；要求 cohort 身份：{daily.evidence_require_cohort_identity}",
        f"事件 ID（最多顯示 20 筆）：{', '.join(daily.evidence_event_ids[:20]) or '無'}",
    ]
    if daily.decision_snapshot_id:
        lines.extend((
            "首頁／每日決策共用快照身份",
            f"保存快照 ID：{daily.decision_snapshot_id}",
            f"保存快照雜湊：{daily.decision_snapshot_hash or '未知'}",
            f"保存時間：{daily.decision_snapshot_created_at or '未知'}",
        ))
    if daily.learning is not None:
        learning = daily.learning
        lines.extend(
            (
                "學習來源診斷",
                f"狀態：{learning.decision}；說明：{learning.decision_reason or '未提供'}",
                f"候選版本：{learning.candidate_id or '無'}；候選狀態：{learning.candidate_status}；"
                f"啟用指標：{learning.active_pointer_status}；啟用版本：{learning.active_candidate_id or '無'}",
                f"自然成熟樣本：回執 {learning.natural_matured_sample_count}；"
                f"候選 {learning.candidate_natural_matured_sample_count}；"
                f"啟用版本 {learning.active_natural_matured_sample_count}；"
                f"最近檢查：{learning.checked_at or '未知'}",
            )
        )
    if daily.learning_projection is not None:
        projection = daily.learning_projection
        lines.extend(
            (
                f"學習預估：成本口徑={projection.cost_lane}；狀態={projection.status}；"
                f"資料記錄={projection.data_recorded_status}；候選版本={projection.candidate_id or '無'}",
                f"下一項缺口：{projection.next_gap}；最近評估：{projection.latest_evaluation_label}",
            )
        )
        lane = projection.verified_lane
        if lane is not None:
            horizon_details = [
                f"• {item.horizon_days} 日：成熟 {item.matured_sample_count} 筆／"
                f"{item.matured_decision_date_count} 個決策日；"
                f"有效預測 {item.valid_prediction_row_count} 筆；"
                f"待成熟 {item.pending_prediction_row_count} 筆／"
                f"{item.pending_prediction_decision_date_count} 個決策日；"
                f"狀態={item.status}；原因={item.reason or '未提供'}"
                for item in projection.horizons
            ] or ["未提供各 horizon 詳細數字。"]
            reliability_details = [
                f"• {item.target}｜預測 {item.lower_probability_bp}–"
                f"{item.upper_probability_bp} bp；實際成熟上漲率="
                f"{item.matured_actual_up_ratio_bp} bp；樣本={item.sample_count}；"
                f"決策日={item.decision_date_count}；狀態={item.status}"
                for item in lane.reliability_bins
            ] or ["未提供已核驗 reliability bins；可靠度未知。"]
            lines.extend(
                (
                    "已核驗 lane 細節（僅自然成熟驗證資料）",
                    f"範圍：{lane.label}｜scope={projection.horizon_scope_label or '未知'}｜"
                    f"樣本={lane.matured_sample_count}｜決策日={lane.matured_decision_date_count}｜"
                    f"Brier={lane.brier_bp if lane.brier_bp is not None else '未知'} bp｜"
                    f"校準差距={lane.calibration_gap_bp if lane.calibration_gap_bp is not None else '未知'} bp｜"
                    f"期間={lane.period_start or '未知'} 至 {lane.period_end or '未知'}",
                    "各 horizon：",
                    *horizon_details,
                    "Reliability bins：",
                    *reliability_details,
                    "80% 機率可靠度僅能依已核驗、自然成熟的實際結果判讀；"
                    "不可用歷史 replay 或尚未成熟預測替代。",
                )
            )
    if daily.research_fallback is not None:
        packet = daily.research_fallback
        lines.extend(
            (
                "研究備援資料（唯讀）",
                f"狀態：{packet.status}；資料範圍：{packet.scope_key}；"
                f"決策日：{packet.decision_date or '未知'}；成本口徑：{packet.cost_lane}",
                f"來源 ID：{packet.source_id or '未知'}；snapshot ID：{packet.source_snapshot_id or '未知'}；"
                f"來源負責方：{packet.source_owner}；負責方已確認：{packet.source_owner_known}",
                f"缺資料原因：{packet.missing_reason or '無'}；研究問題：{packet.research_question or '未提供'}",
                f"建議下一步：{packet.next_step or '未提供'}",
                f"下次檢視：{packet.revisit_date or '未設定'}；狀態：{packet.revisit_status}；"
                f"依據：{packet.revisit_basis or '無'}；原因：{packet.revisit_reason or '未提供'}",
                f"自然證據狀態：{packet.natural_evidence_status}；"
                f"允許歷史研究：{packet.historical_research_allowed}",
                "限制：" + ("；".join(packet.limitations) or "無"),
                "禁止動作：" + ("；".join(packet.prohibited_actions) or "無"),
            )
        )
    lines.extend(
        (
            "來源追蹤：" + ("\n".join(daily.source_trace) or "無"),
            "診斷訊息：" + ("；".join(daily.diagnostics) or "無"),
        )
    )
    return "\n".join(lines)
