"""PortfolioView Position Health 焦點導覽、摘要、分布與篩選控制。

由 ``ui_qt.views.portfolio_view`` 拆出；維持研究安全旗標、
來源核實文字、Decimal 金額顯示與無猜測原則。
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QAbstractItemView

from app_module.decision_presentation import (
    POSITION_HEALTH_PRESENTATION_SCHEMA_VERSION,
    POSITION_HEALTH_STATES,
    PositionHealthPresentationDTO,
    PositionHealthReadModel,
    format_position_health_presentation,
    position_health_blocker_label,
)
from app_module.dtos.portfolio_dtos import PortfolioDTO
from app_module.paper_portfolio_time import taiwan_market_today
from ui_qt.status_vocabulary import status_detail
from ui_qt.views.portfolio.status_formatters import (
    _POSITION_HEALTH_DISTRIBUTION_STATE_ORDER,
    _PendingPositionHealthFocus,
    _format_recorded_trade_costs,
    _position_health_focus_candidate,
    _system_status_label,
)

logger = logging.getLogger(__name__)


def request_position_health_focus(
    view,
    source: PositionHealthReadModel,
    position_id: str,
) -> bool:
    """排入下一輪只讀 Paper health 精確定位，不啟動讀取或刷新。"""

    view._pending_position_health_focus = None
    if view._closing:
        view._set_position_health_focus_message("持倉頁正在關閉；未執行定位。")
        return False
    row, reason = _position_health_focus_candidate(source, position_id)
    if row is None:
        view._set_position_health_focus_message(
            f"未定位 Paper 持倉健康列：{reason}；既有選取保留。"
        )
        return False
    view._pending_position_health_focus = _PendingPositionHealthFocus(
        source=source,
        row=row,
        position_id=position_id,
        refresh_generation=view._refresh_generation + 1,
    )
    view._set_position_health_focus_message(
        "已排入下一輪 Paper 持倉健康讀取；將以同一 receipt 與 position_id 核對。"
    )
    return True


def _set_position_health_focus_message(view, message: str) -> None:
    view.position_health_detail_label.setText(message)


def _discard_pending_position_health_focus(
    view,
    reason: str,
    *,
    generation: int | None = None,
) -> None:
    pending = view._pending_position_health_focus
    if pending is None:
        return
    if generation is not None and pending.refresh_generation != generation:
        return
    view._pending_position_health_focus = None
    view._set_position_health_focus_message(
        f"未定位 Paper 持倉健康列：{reason}；既有選取保留。"
    )


def _apply_pending_position_health_focus(view, generation: int) -> None:
    from ui_qt.views.portfolio.positions_panel_controller import apply_pending_position_health_focus

    return apply_pending_position_health_focus(view, generation)


def _reveal_position_health_focus(
    view,
    generation: int,
    source: PositionHealthReadModel,
    row: PositionHealthPresentationDTO,
    previous_geometry: tuple[int, ...] | None = None,
    attempt: int = 0,
) -> None:
    """只捲到仍有效的明選列；較晚刷新或使用者換帳後不搶回位置。"""

    index = view.position_health_table.currentIndex()
    if (
        view._closing
        or generation != view._refresh_generation
        or source != view._position_health_read_model
        or view.portfolio_account_selector.currentData() != "paper"
        or not view._advanced_details_visible
        or not view.isVisible()
        or not index.isValid()
        or view.position_health_model.row_at(index.row()) != row
    ):
        return
    view.position_health_table.scrollTo(index, QAbstractItemView.PositionAtCenter)
    center = view.position_health_table.visualRect(index).center()
    point = view.position_health_table.viewport().mapTo(
        view.portfolio_advanced_scroll.widget(), center,
    )
    scroll = view.portfolio_advanced_scroll
    geometry = (
        scroll.widget().height(), scroll.verticalScrollBar().maximum(),
        scroll.viewport().height(), view.position_health_table.height(),
        point.x(), point.y(),
    )
    # 主工作區剛顯示時，最小列高與外層 scrollbar range 仍會排入後續事件。
    # 只等本次明選的有界版面穩定；每次重核來源／輪次，不保留跨動作狀態。
    if geometry != previous_geometry and attempt < 8:
        QTimer.singleShot(
            16, view,
            lambda: view._reveal_position_health_focus(
                generation, source, row, geometry, attempt + 1,
            ),
        )
        return
    scroll.ensureVisible(point.x(), point.y(), 8, max(8, scroll.viewport().height() // 2))


def _render_portfolio_focus_summary(view, portfolio: PortfolioDTO) -> None:
    """將同一份 PortfolioDTO 整理成首屏可懂的結論與下一步。"""

    positions = tuple(getattr(portfolio, "positions", ()) or ())
    active_count = getattr(portfolio, "active_positions", None)
    count_text = str(active_count) if active_count is not None else str(len(positions))
    if positions:
        reasons = [view._portfolio_health_focus_reason()]
        conclusion = "持倉資料已讀取；估值與損益請依下方狀態卡及同次報價資料日判讀。"
        next_step = "選取一檔後按「個股研究」核對同股原來源；缺原結果身份時保留未連結，不借同股最新結果。"
        sufficiency = "持倉資料可讀；健康與退出條件依獨立資料來源顯示。"
    else:
        reasons = [
            "待核對：沒有持倉資料時，不呈現健康與退出判讀。",
        ]
        conclusion = "目前沒有可用的持倉；尚不能形成持倉判讀。"
        next_step = "先確認是否有已記錄持倉；歷史、日誌與模擬持倉可由進階工作區查看。"
        sufficiency = "持倉資料不足；摘要只呈現已知狀態。"

    updated_at = getattr(portfolio, "updated_at", "") or "未提供"
    recorded_costs = _format_recorded_trade_costs(
        getattr(portfolio, "recorded_trade_costs", None)
    )
    view.portfolio_focus_summary.set_summary(
        conclusion=conclusion,
        reasons=reasons,
        next_step=next_step,
        evidence=(
            f"手動登錄帳；持倉資料最後更新：{updated_at}（不是估值日）。"
            f"{recorded_costs}。"
        ),
        change=view._portfolio_valuation_context(positions),
        risk="滑價／換手率／部位集中度影響：本帳未提供，未知；不從市值推算。沒有精確健康來源不判安全，手動／聲明／模擬持倉不混總值。",
        sufficiency=sufficiency,
        reasons_title="重點",
    )
    view._render_portfolio_compact_context(portfolio)


def _portfolio_valuation_context(view, positions: Sequence[Any]) -> str:
    """只列原報價日期與缺件，不把交易日期或更新時鐘冒充估值日。"""

    dates: set[str] = set()
    missing: list[str] = []
    for position in positions:
        raw_date = view._valuation_date_for_position(position)
        if not raw_date:
            missing.append(str(getattr(position, "stock_code", "未知")))
        else:
            dates.add(raw_date)
    date_text = "、".join(sorted(dates)) or "未知"
    missing_text = "、".join(missing) or "無已識別缺件"
    return f"估值日期（原報價）：{date_text}；缺價格或日期：{missing_text}；異日價格不能視為同日估值，未有同口徑前值不能比較變化。"


def _valuation_date_for_position(view, position: Any) -> str:
    """使用同列已快取報價；若 DTO 本身已有已核實 current 行情日，亦予採用。"""

    code = str(getattr(position, "stock_code", "") or "")
    snapshot = view._cached_current_snapshot_for_position(position, code)
    if snapshot is not None and snapshot.current_price is not None:
        try:
            dto_price = Decimal(str(getattr(position, "current_price", None)))
            quote_price = Decimal(str(snapshot.current_price))
        except Exception:
            dto_price = Decimal("NaN")
            quote_price = Decimal("NaN")
        if dto_price.is_finite() and quote_price.is_finite() and dto_price == quote_price:
            cached_date = view._cached_position_quote_date(position, code)
            if cached_date:
                return cached_date
    if str(getattr(position, "quote_freshness_status", "") or "").strip() == "current":
        raw_qd = getattr(position, "quote_data_date", None)
        q_date: date | None = None
        if isinstance(raw_qd, date) and not isinstance(raw_qd, datetime):
            q_date = raw_qd
        elif isinstance(raw_qd, str) and raw_qd.strip():
            try:
                q_date = date.fromisoformat(raw_qd.strip())
            except ValueError:
                q_date = None
        if q_date is not None:
            try:
                today = taiwan_market_today()
            except Exception:  # noqa: BLE001
                today = None
            if isinstance(today, date) and not isinstance(today, datetime) and q_date <= today:
                return q_date.isoformat()
    return ""


def _portfolio_health_focus_reason(view) -> str:
    """摘要只描述 Paper read model 狀態，不把它套成人工持倉結論。"""

    model = view._position_health_read_model
    if model is None:
        return "模擬持倉健康：尚未取得 read model；人工持倉不套用 Paper 結果。"
    if not model.positions:
        return "模擬持倉健康：目前沒有可安全呈現列；人工持倉不以缺件推測。"
    blocked_count = view._position_health_blocked_row_count(model)
    status_text = {
        "passed": "已驗證",
        "degraded": "降級",
        "blocked": "封鎖",
        "stale": "過期",
    }.get(str(model.status), "未知")
    if blocked_count:
        return (
            f"模擬持倉健康：狀態{status_text}，有 {len(model.positions)} 筆評估紀錄，"
            f"其中 {blocked_count} 筆因來源問題暫不可判讀；不套用為人工持倉結論。"
        )
    return (
        f"模擬持倉健康：狀態{status_text}，有 {len(model.positions)} 筆 Paper 評估紀錄；"
        "只按 Paper identity 顯示，不代表人工持倉。"
    )


def _format_portfolio_timestamp(value: object) -> str:
    """將來源 timestamp 轉成分鐘級顯示；原始值留在詳情內容。"""

    raw = str(value or "").strip()
    if not raw:
        return "未提供"
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return raw
    formatted = parsed.strftime("%Y-%m-%d %H:%M")
    offset = parsed.strftime("%z")
    if offset:
        formatted += f" UTC{offset[:3]}:{offset[3:]}"
    return formatted


def _render_portfolio_compact_context(view, portfolio: PortfolioDTO | None) -> None:
    """在進階正文頂端保留選取、來源日期與 Paper blocker 脈絡。"""

    if not hasattr(view, "portfolio_compact_context_label"):
        return
    if portfolio is None:
        view.portfolio_compact_context_label.setText(
            "持倉資料尚未完成讀取；完整狀態與缺口會在進階正文中保留。"
        )
        return

    positions = tuple(getattr(portfolio, "positions", ()) or ())
    active_count = getattr(portfolio, "active_positions", None)
    count_text = str(active_count) if active_count is not None else str(len(positions))
    raw_updated_at = str(getattr(portfolio, "updated_at", "") or "").strip()
    updated_at = view._format_portfolio_timestamp(raw_updated_at)
    selected_text = view.selected_stock_code or "尚未選取"
    health = view._position_health_read_model
    if health is None:
        health_text = "模擬持倉評估資料：尚未取得"
    elif health.positions:
        blocked_count = view._position_health_blocked_row_count(health)
        health_text = f"模擬持倉評估資料：{len(health.positions)} 筆"
        if blocked_count:
            health_text += f"，其中 {blocked_count} 筆因來源問題暫不可判讀"
        else:
            health_text += "；完整原因與來源追溯見下方評估表"
    else:
        health_text = "模擬持倉評估資料：目前沒有可安全呈現紀錄；缺口／阻擋見下方"
    view.portfolio_compact_context_label.setText(
        f"目前持倉（手動登錄）：{count_text} 檔｜資料更新：{updated_at}｜"
        f"目前選取：{selected_text}\n{health_text}。手動登錄持倉與模擬持倉分開顯示。"
    )
    tooltip_lines = [
        "這裡的目前持倉來自手動 Portfolio 資料；模擬持倉評估另列。",
    ]
    if raw_updated_at:
        tooltip_lines.append(f"來源原始 timestamp：{raw_updated_at}")
    view.portfolio_compact_context_label.setToolTip("\n".join(tooltip_lines))


def _position_health_blocked_row_count(model: PositionHealthReadModel) -> int:
    """以 typed row 狀態計算暫不可判讀列數，不把 Paper row 當人工持倉。"""

    if model.status in {"blocked", "stale"}:
        return len(model.positions)
    return sum(
        1
        for item in model.positions
        if str(getattr(item, "source_status", "")).strip().lower()
        in {"blocked", "stale", "missing", "unverified"}
    )


def _format_portfolio_position_health_summary(
    view, model: PositionHealthReadModel
) -> str:
    """Portfolio 專屬健康摘要，保留 blocked receipt 的實際 rows 計數。"""

    status_text = _system_status_label(
        model.status,
        dimension="data",
        fallback={"passed": "已驗證"},
    )
    source_text = _system_status_label(
        model.source_status,
        dimension="data",
        fallback={"verified": "已驗證", "unverified": "未驗證"},
    )
    quality_text = _system_status_label(
        model.quality,
        dimension="data",
        fallback={"verified": "已驗證", "unverified": "未驗證"},
    )
    if not model.positions:
        blockers = "；".join(
            position_health_blocker_label(item) for item in model.blockers[:3]
        )
        receipt_missing = any(
            str(item).startswith("position_health_receipt_unavailable")
            for item in model.blockers
        )
        next_step = (
            "下一步：尚無已完成的模擬持倉評估；每日評估完成後，按「重新整理」查看。"
            if receipt_missing
            else "下一步：目前沒有可用的模擬持倉評估；修復來源後按「重新整理」查看，期間維持觀察／未知。"
        )
        return (
            "尚無持倉健康評估資料\n"
            f"狀態：{status_text}（來源：{source_text}／品質：{quality_text}）\n"
            f"{next_step}\n"
            f"缺口／阻擋：{blockers or '尚無可用 evaluator receipt'}"
        )
    blocked_count = view._position_health_blocked_row_count(model)
    records_text = f"有 {len(model.positions)} 筆評估紀錄"
    if blocked_count:
        records_text += f"，其中 {blocked_count} 筆因來源問題暫不可判讀"
    else:
        records_text += "，目前沒有列級來源阻擋"
    blockers = "；".join(str(item) for item in model.blockers[:3]) or "無"
    raw_available_at = str(model.available_at or "").strip()
    available_at = view._format_portfolio_timestamp(raw_available_at)
    timestamp_text = f"可取得時間：{available_at}"
    return (
        f"Paper Position Health：{status_text}（來源：{source_text}／品質：{quality_text}）\n"
        f"決策日：{model.decision_date or '未知'}｜{timestamp_text}｜{records_text}\n"
        f"需要確認：{sum(1 for item in model.positions if item.review_required)}／"
        f"{len(model.positions)} 筆；僅供研究，不自動下單／平倉。\n"
        f"缺口／阻擋：{blockers}"
    )


def _set_portfolio_focus_state(view, state: str, message: object = "") -> None:
    from ui_qt.views.portfolio.positions_panel_controller import set_portfolio_focus_state

    return set_portfolio_focus_state(view, state, message)


def _refresh_position_health(view, portfolio: PortfolioDTO) -> None:
    """刷新同一份 persisted Paper health projection；此處只讀，不執行 evaluator。"""

    try:
        model = view.position_health_read_service.read_latest(max_age_days=1)
    except Exception as exc:  # noqa: BLE001 - reader boundary must keep UI alive
        logger.error("Failed to read persisted Position Health projection: %s", exc)
        model = None
    view._apply_position_health_read(model)


def _apply_position_health_read(view, model: PositionHealthReadModel | None) -> None:
    view._position_health_read_model = model
    view._position_health_by_id = {
        item.position_id: item for item in model.positions if item.position_id
    } if model is not None else {}
    view._render_position_health()


def _load_position_health(view) -> None:
    generation = view._refresh_generation
    if view._applying_position_health_focus or "paper_health" in view._section_reads:
        return
    if view._applied_portfolio_generation != generation and view._pending_position_health_focus is not None:
        return
    view._apply_position_health_read(None)
    view.position_health_detail_label.setText("正在背景讀取 Paper 持倉健康評估…")

    def apply(model: PositionHealthReadModel | None) -> None:
        view._position_health_generation = generation
        view._apply_position_health_read(model)
        view._applying_position_health_focus = True
        try:
            view._apply_pending_position_health_focus(generation)
        finally:
            view._applying_position_health_focus = False

    def failed(message: str) -> None:
        logger.error("Failed to read persisted Position Health projection: %s", message)
        apply(None)
        if view.position_health_detail_label.text().startswith("未定位"):
            return
        view.position_health_detail_label.setText(f"Paper 持倉健康讀取失敗：{message}")

    reader = view.position_health_read_service
    view._queue_section_read("paper_health", lambda: reader.read_latest(max_age_days=1), apply, failed)


def _clear_position_health_state_distribution(view, message: str) -> None:
    view.position_health_distribution_status.setText(message)
    for count_label in view.position_health_distribution_counts.values():
        count_label.setText("—")
    for bar in view.position_health_distribution_bars.values():
        bar.setRange(0, 1)
        bar.setValue(0)
        bar.setVisible(False)


def _render_position_health_state_distribution(
    view, model: PositionHealthReadModel | None
) -> None:
    """只分布同一份 verified read model 中的 evaluator proposed_state。"""

    if (
        type(model) is not PositionHealthReadModel
        or type(model.schema_version) is not str
        or model.schema_version != POSITION_HEALTH_PRESENTATION_SCHEMA_VERSION
        or type(model.status) is not str
        or model.status not in {"passed", "degraded"}
        or type(model.source_status) is not str
        or model.source_status != "verified"
        or type(model.quality) is not str
        or model.quality not in {"verified", "observed"}
        or type(model.blockers) is not tuple
        or model.blockers
        or type(model.positions) is not tuple
        or not model.positions
        or set(_POSITION_HEALTH_DISTRIBUTION_STATE_ORDER)
        != set(POSITION_HEALTH_STATES)
    ):
        message = (
            "狀態分布未知；目前沒有可核對的持倉評估列。"
            if (
                type(model) is PositionHealthReadModel
                and type(model.positions) is tuple
                and not model.positions
            )
            else "狀態分布未知；資料來源、狀態或列格式不完整。"
        )
        view._clear_position_health_state_distribution(message)
        return

    counts = {state: 0 for state in _POSITION_HEALTH_DISTRIBUTION_STATE_ORDER}
    seen_position_ids: set[str] = set()
    for row in model.positions:
        if (
            type(row) is not PositionHealthPresentationDTO
            or type(row.stock_code) is not str
            or not row.stock_code.strip()
            or type(row.proposed_state) is not str
            or row.proposed_state not in POSITION_HEALTH_STATES
            or type(row.source_status) is not str
            or row.source_status != "verified"
            or type(row.quality) is not str
            or row.quality not in {"verified", "observed"}
            or (
                row.position_id is not None
                and (
                    type(row.position_id) is not str
                    or not row.position_id.strip()
                    or row.position_id in seen_position_ids
                )
            )
        ):
            view._clear_position_health_state_distribution(
                "狀態分布未知；評估列來源、身份或 proposed_state 無法核對。"
            )
            return
        if row.position_id:
            seen_position_ids.add(row.position_id)
        counts[row.proposed_state] += 1

    total = len(model.positions)
    for state, count in counts.items():
        view.position_health_distribution_counts[state].setText(
            f"{count}／{total} 列"
        )
        bar = view.position_health_distribution_bars[state]
        bar.setRange(0, total)
        bar.setValue(count)
        bar.setVisible(True)
    view.position_health_distribution_status.setText(
        f"本次同一份已核對資料共 {total} 筆持倉評估列；按列計數，不按股票數或權重。"
        "僅供研究判讀，不代表交易動作。"
    )


def _render_position_health(view) -> None:
    """獨立呈現 Paper rows；不把 Paper identity 猜配到人工持倉。"""

    model = view._position_health_read_model
    view.position_health_review_filter.hide()
    if model is not None and (
        type(model) is not PositionHealthReadModel
        or type(model.positions) is not tuple
        or any(
            type(row) is not PositionHealthPresentationDTO
            for row in model.positions
        )
    ):
        view._position_health_by_id = {}
        view.position_health_model.set_rows(())
        view.position_health_table.setVisible(False)
        view.position_health_summary_label.setText(
            "Paper Position Health：未知；評估列格式不完整。"
        )
        view.position_health_summary_label.setToolTip("")
        view.position_health_detail_label.setText(
            "評估列格式無法核對；未以股票代號推測持倉身份或提案狀態。"
        )
        view._render_position_health_state_distribution(None)
        view._refresh_portfolio_health_geometry()
        return
    if model is None:
        view.position_health_model.set_rows(())
        view.position_health_table.setVisible(False)
        view.position_health_summary_label.setText(
            "Paper Position Health：未知；read model 無法取得。"
        )
        view.position_health_detail_label.setText(
            "沒有可安全呈現的 Paper health；未以股票代號推測人工持倉 identity。"
        )
        view.position_health_summary_label.setToolTip("")
        view._render_position_health_state_distribution(None)
        view._refresh_portfolio_health_geometry()
        return

    view._render_position_health_state_distribution(model)
    view.position_health_detail_label.setVisible(view._advanced_details_visible)
    view.position_health_summary_label.setText(
        view._format_portfolio_position_health_summary(model)
    )
    raw_timestamp = str(model.available_at or model.observed_at or "").strip()
    status_details = [
        f"系統狀態：{status_detail(model.status, dimension='data')}",
        f"來源狀態：{status_detail(model.source_status, dimension='data')}",
        f"資料品質：{status_detail(model.quality, dimension='data')}",
        f"決策日：{model.decision_date or '未知'}",
    ]
    if raw_timestamp:
        status_details.append(f"來源原始 timestamp：{raw_timestamp}")
    summary_tooltip = "\n".join(status_details)
    view.position_health_summary_label.setToolTip(summary_tooltip)
    view.position_health_summary_label.setAccessibleDescription(summary_tooltip)
    detail_lines = [
        "Paper health 投影為唯讀研究建議；選取列查看評估原因／為何不直接執行。"
        if model.positions
        else "目前沒有可安全呈現的 Paper health 列；缺資料維持觀察／未知。"
    ]
    if raw_timestamp:
        detail_lines.append(
            "評估時間："
            + view._format_portfolio_timestamp(raw_timestamp)
            + f"（原始 timestamp：{raw_timestamp}）"
        )
    if model.blockers:
        detail_lines.append("目前阻擋：" + "；".join(str(item) for item in model.blockers))
    view._position_health_selection_hint = "\n".join(detail_lines)
    view.position_health_review_filter.setVisible(
        view._v2_workspace_mounted and bool(model.positions)
    )
    view._filter_position_health_rows()


def _filter_position_health_rows(view) -> None:
    model = view._position_health_read_model
    if not isinstance(model, PositionHealthReadModel):
        return
    selected = view.position_health_table.selectionModel().selectedRows()
    previous_row = (
        view.position_health_model.row_at(selected[0].row())
        if selected else None
    )
    all_rows = model.positions
    review_count = sum(1 for row in all_rows if row.review_required)
    view.position_health_review_filter.setText(f"只看待確認（{review_count}）")
    filtered = view.position_health_review_filter.isChecked()
    view.position_health_review_filter.setEnabled(review_count > 0 or filtered)
    rows = all_rows
    if view._v2_workspace_mounted:
        rows = tuple(sorted(rows, key=lambda row: not row.review_required))
        if filtered:
            rows = tuple(row for row in rows if row.review_required)
    view.position_health_model.set_rows(rows)
    view.position_health_table.setVisible(bool(rows) and view._advanced_details_visible)
    if previous_row is not None and previous_row in rows:
        target_idx = rows.index(previous_row)
        view.position_health_table.selectRow(target_idx)
        view.position_health_table.setCurrentIndex(view.position_health_model.index(target_idx, 0))
    elif view._v2_workspace_mounted and rows:
        view.position_health_table.selectRow(0)
        view.position_health_table.setCurrentIndex(view.position_health_model.index(0, 0))
    view._sync_position_health_selection()
    view._refresh_portfolio_health_geometry()


def _refresh_portfolio_health_geometry(view) -> None:
    """資料列變動後重算健康區，避免 empty state 保留上次高度。"""

    if not hasattr(view, "paper_health_group"):
        return
    view.paper_health_group.updateGeometry()
    view.paper_health_group.adjustSize()
    if hasattr(view, "portfolio_advanced_scroll"):
        content = view.portfolio_advanced_scroll.widget()
        if content is not None:
            content.updateGeometry()
            content.adjustSize()
        view.portfolio_advanced_scroll.updateGeometry()


def _sync_position_health_selection(view) -> None:
    selected = view.position_health_table.selectionModel().selectedRows()
    if selected:
        view._show_position_health_row(selected[0])
    elif view.position_health_review_filter.isChecked() and not view.position_health_model.rowCount():
        view.position_health_detail_label.setText("本次評估沒有標示待確認的部位。")
    else:
        view.position_health_detail_label.setText(view._position_health_selection_hint)


def _show_position_health_row(view, index) -> None:
    """顯示獨立 Paper row 詳情，不改變人工 Portfolio 選取狀態。"""

    item = view.position_health_model.row_at(index.row())
    if item is None:
        return
    view.position_health_detail_label.setText(
        format_position_health_presentation(item)
        + "\n\n來源 hash："
        + ("；".join(f"{key}={value}" for key, value in item.source_hashes) or "未提供")
        + "\n來源追溯："
        + ("；".join(item.source_trace) or "未提供")
    )


def _health_for_position(view, position: Any) -> PositionHealthPresentationDTO | None:
    """以 Portfolio position_id 精確查詢；不以 stock code 綁定不同 cohort。"""

    position_id = str(getattr(position, "position_id", "") or "").strip()
    if not position_id:
        return None
    return view._position_health_by_id.get(position_id)
