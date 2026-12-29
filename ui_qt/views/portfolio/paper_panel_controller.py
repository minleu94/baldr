"""PortfolioView Paper 模擬帳、壓力測試與策略／籌碼監控渲染協調器（保留 Gate 4 帳本契約）。"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from app_module.dtos.portfolio_dtos import PortfolioDTO
from ui_qt.models.pandas_table_model import PandasTableModel
from ui_qt.theme import MIDNIGHT_ANALYST
import ui_qt.views.portfolio_view as _port_mod
from ui_qt.views.portfolio_view import (
    _PaperOverviewRead,
    _STRESS_QUOTE_DETAIL_COLUMN,
    _StressPositionsTableModel,
    _paper_date_range,
    _paper_diagnostic_text,
    _paper_freshness_status_text,
    _paper_mark_data_freshness_text,
    _paper_mark_price_reconciliation_text,
    _paper_status_text,
    _quote_freshness_status_text,
    _stress_diagnostic_text,
    _stress_quote_metadata_text,
)
from ui_qt.widgets.table_style import clamp_table_column_widths

logger = logging.getLogger("ui_qt.views.portfolio_view")

def render_paper_readiness(self, overview: _PaperOverviewRead) -> None:
    result = overview.readiness
    account_namespace = getattr(self.paper_readiness_service, "portfolio_id", None) or "未知"
    status_text = _paper_status_text(result.status)
    cost_status_text = _paper_status_text(result.cost_ledger_status)
    weekly_status_text = _paper_status_text(result.weekly_report_status)
    total_text = (
        f"TWD {result.latest_total_value:,.2f}"
        if result.latest_total_value is not None
        else "未知"
    )
    cash_text = f"TWD {result.latest_cash:,.2f}" if result.latest_cash is not None else "未知"
    has_latest_snapshot = bool(result.latest_snapshot_id and result.latest_snapshot_date)
    holding_count = f"{result.latest_position_count} 檔" if has_latest_snapshot else "未知"
    benchmark_text = (
        f"{result.benchmark_observation_count} 筆（"
        f"{_paper_date_range(result.benchmark_first_date, result.benchmark_latest_date)}）"
        if result.benchmark_observation_count
        else "尚無"
    )
    snapshot_range_text = _paper_date_range(
        result.first_snapshot_date,
        result.latest_snapshot_date,
    )
    cost_range_text = (
        _paper_date_range(
            result.cost_ledger_first_date,
            result.cost_ledger_latest_date,
        )
        if result.cost_record_count
        else "無成交紀錄"
    )
    self.paper_readiness_summary_label.setText(
        f"Paper Portfolio｜資料核對：{status_text}｜snapshot 新鮮度："
        f"{_paper_freshness_status_text(result.freshness_status)}｜持倉行情："
        f"{_paper_mark_data_freshness_text(result.mark_data_freshness_status)}｜標記價核對："
        f"{_paper_mark_price_reconciliation_text(result.mark_price_reconciliation_status)}\n"
        f"snapshot 區間：{snapshot_range_text}｜"
        f"raw 累積 {result.snapshot_count} 筆｜持倉 {holding_count}｜"
        f"總值 {total_text}｜現金 {cash_text}\n"
        f"Equal Weight：{benchmark_text}｜"
        f"成本帳：{cost_status_text}（{result.cost_record_count} 筆；{cost_range_text}）｜"
        f"週報：{weekly_status_text}"
    )
    self.paper_identity_label.setText(
        f"帳戶命名空間：{account_namespace}｜最新 snapshot ID：{result.latest_snapshot_id or '未知'}"
    )
    self.paper_overview_metrics.setText(
        f"{account_namespace}｜快照日 {result.latest_snapshot_date or '未知'}"
        f"｜{_paper_freshness_status_text(result.freshness_status, raw=False)}\n"
        f"總值 {total_text}　　現金 {cash_text}　　持倉 {holding_count}"
    )
    if hasattr(self, "_paper_card_labels"):
        if result.status == "not_configured":
            state_summary = "尚未配置來源（不推定為持倉 0 檔）"
        elif result.snapshot_count == 0:
            state_summary = f"{status_text}｜尚無 snapshot（非 0 持倉）"
        else:
            state_summary = (
                f"{status_text}｜持倉 {holding_count}"
                f"｜總值 {total_text}"
            )
        missing_parts = []
        if result.snapshot_count == 0:
            missing_parts.append("Paper snapshot 尚未建立或路徑未設定")
        elif result.freshness_status != "current":
            missing_parts.append(f"snapshot 新鮮度：{_paper_freshness_status_text(result.freshness_status)}")
        if not result.benchmark_observation_count:
            missing_parts.append("尚無 Equal Weight 基準")
        if result.cost_record_count == 0:
            missing_parts.append("尚無 Paper 成交／成本紀錄")
        if result.weekly_report_status in {"missing", "not_computable", "not_configured", "unavailable"}:
            missing_parts.append(f"週報：{weekly_status_text}")
        next_parts = []
        if result.snapshot_count == 0:
            next_parts.append("先確認 Paper snapshot 設定或重讀狀態")
        if result.cost_record_count == 0:
            next_parts.append("需要登記模擬成交時，可先匯出範本再「匯入 Paper 成交 CSV」")
        if not result.benchmark_observation_count:
            next_parts.append("有 snapshot 後可用「預覽／更新 Equal Weight」建立基準")
        if not next_parts:
            next_parts.append("點「計算最近週報」或檢視下方明細表。")
        self._paper_card_labels["state"].setText(state_summary)
        self._paper_card_labels["missing"].setText("；".join(missing_parts) if missing_parts else "核心 snapshot 與成本帳已就緒。")
        self._paper_card_labels["next"].setText("；".join(next_parts))
    details = [
        f"帳戶命名空間：{account_namespace}｜最新 snapshot ID：{result.latest_snapshot_id or '未知'}",
        f"Paper snapshot 新鮮度：{_paper_freshness_status_text(result.freshness_status)}",
        f"預期最新 snapshot 日期：{result.freshness_expected_date or '未知'}",
        f"持倉標記行情新鮮度：{_paper_mark_data_freshness_text(result.mark_data_freshness_status)}",
        f"標記價格值核對：{_paper_mark_price_reconciliation_text(result.mark_price_reconciliation_status)}",
        f"status：{_paper_status_text(result.latest_status)}",
        f"snapshot 覆蓋：{snapshot_range_text}｜{result.snapshot_count} 筆",
        (
            f"Equal Weight 覆蓋：{_paper_date_range(result.benchmark_first_date, result.benchmark_latest_date)}｜"
            f"{result.benchmark_observation_count} 筆"
        ),
        f"成交成本覆蓋：{cost_range_text}｜{result.cost_record_count} 筆",
        f"snapshot DB：{result.state_db_path}",
        f"daily status：{result.status_path}",
        f"benchmark DB：{result.benchmark_db_path or '未設定 PAPER_EQUAL_WEIGHT_BENCHMARK_PATH'}",
        f"cost ledger DB：{result.cost_ledger_db_path or '未設定 PAPER_TRADE_LEDGER_PATH'}",
        (
            f"成本帳：{cost_status_text}｜"
            f"總成本 {result.cost_total_cost if result.cost_total_cost is not None else 'N/A'}｜"
            f"full fill {result.filled_event_count}／partial fill {result.partial_fill_event_count}／"
            f"reject {result.rejected_event_count}／override {result.override_event_count}"
        ),
        (
            f"欄位缺口：execution gap {result.missing_execution_gap_count} 筆、"
            f"turnover {result.missing_turnover_count} 筆、"
            f"future-dated fill {result.future_dated_event_count} 筆"
        ),
        "研究用途；read_only=true、writes_allowed=false、broker_execution=false、auto_rebalance_allowed=false。",
    ]
    details.extend(
        f"新鮮度診斷：{_paper_diagnostic_text(item)}"
        for item in result.freshness_diagnostics
    )
    details.extend(
        f"持倉行情診斷：{_paper_diagnostic_text(item)}"
        for item in result.mark_data_freshness_diagnostics
    )
    details.extend(
        f"標記價核對診斷：{_paper_diagnostic_text(item)}"
        for item in result.mark_price_reconciliation_diagnostics
    )
    details.extend(f"阻擋：{_paper_diagnostic_text(item)}" for item in result.blockers)
    details.extend(f"警告：{_paper_diagnostic_text(item)}" for item in result.warnings)
    self.paper_readiness_detail_label.setText("\n".join(details))

    paper_series = overview.paper_nav
    bench_series = overview.benchmark_nav
    empty_chart_reason = ""
    if result.status == "not_configured":
        empty_chart_reason = "Paper 來源尚未設定；缺件不推算淨值走勢，也不補零。"
    elif len(paper_series) < 2 or len(bench_series) < 2:
        empty_chart_reason = (
            f"淨值對照需要至少 2 個共同日期，目前快照 {len(paper_series)} 筆、等權基準 {len(bench_series)} 筆。"
        )
    self.paper_nav_comparison_widget.set_series(
        paper_series,
        bench_series,
        empty_reason=empty_chart_reason,
    )
    self.paper_nav_comparison_widget.setVisible(not self._v2_workspace_mounted or not empty_chart_reason)

    target_weights_bp = overview.target_weights_bp
    if target_weights_bp:
        self.paper_weight_comparison_label.setText(
            f"參考目標／實際權重：baseline 與快照的推薦來源一致（{len(target_weights_bp)} 檔）；"
            "尚未驗證此基準是否由該快照採用，僅供參考；未列標的顯示「未知」。"
        )
    else:
        self.paper_weight_comparison_label.setText(
            "目標／實際權重對照：目標權重未知（缺少基準、快照來源不一致或無法核對）；實際權重依最新 snapshot，不補零。"
        )
    self.paper_weight_chart.set_rows(
        [
            (item.stock_code, item.weight_bp, (target_weights_bp or {}).get(item.stock_code))
            for item in result.latest_positions
        ],
        empty="最新快照沒有持倉。" if has_latest_snapshot else "最新快照身分缺件，權重未知。",
    )
    self.paper_weight_chart.setVisible(
        not self._v2_workspace_mounted or bool(result.latest_positions)
    )
    if self._v2_workspace_mounted:
        self._render_product_paper_audit(result)
        self._sync_product_paper_charts()

    columns = ["日期", "證券代號", "股數", "標記價格", "市值", "實際權重(bp)", "參考目標(bp)", "相對參考差距(bp)"]
    rows = []
    for item in result.latest_positions:
        target_bp = target_weights_bp.get(item.stock_code) if target_weights_bp else None
        target_text = str(target_bp) if target_bp is not None else "未知"
        diff_text = f"{item.weight_bp - target_bp:+d}" if target_bp is not None else "未知"
        rows.append(
            {
                "日期": result.latest_snapshot_date or "N/A",
                "證券代號": item.stock_code,
                "股數": item.quantity,
                "標記價格": str(item.mark_price),
                "市值": str(item.market_value),
                "實際權重(bp)": item.weight_bp,
                "參考目標(bp)": target_text,
                "相對參考差距(bp)": diff_text,
            }
        )
    if not rows:
        if not has_latest_snapshot:
            snapshot_note = (
                "尚無 Paper snapshot" if result.snapshot_count == 0 else "最新 Paper snapshot 身分未能核對"
            )
            empty_text = (
                f"{snapshot_note}。帳戶命名空間：{account_namespace}｜"
                f"raw 累積 {result.snapshot_count} 筆｜持倉未知｜snapshot identity：未知。"
            )
        else:
            empty_text = (
                "已有 Paper snapshot，但最新 snapshot 沒有持倉。"
                f"帳戶命名空間：{account_namespace}｜snapshot ID：{result.latest_snapshot_id or '未知'}｜"
                f"日期：{result.latest_snapshot_date or '未知'}｜"
                f"raw 累積 {result.snapshot_count} 筆｜持倉 {result.latest_position_count} 檔。"
            )
        self.paper_snapshot_empty_label.setText(empty_text)
        self.paper_snapshot_empty_label.show()
        self.paper_snapshot_table.hide()
        self.paper_snapshot_empty_filler.setVisible(not self._v2_workspace_mounted)
        if self._v2_workspace_mounted:
            self._sync_product_paper_snapshot_layout(False)
        self._set_paper_snapshot_model(
            PandasTableModel(pd.DataFrame(columns=columns))
        )
        return
    self.paper_snapshot_empty_label.hide()
    self.paper_snapshot_empty_filler.hide()
    if self._v2_workspace_mounted:
        self._sync_product_paper_snapshot_layout(True)
    else:
        self.paper_snapshot_table.show()
    self._set_paper_snapshot_model(PandasTableModel(pd.DataFrame(rows, columns=columns)))
    self.paper_snapshot_table.resizeColumnsToContents()
    clamp_table_column_widths(self.paper_snapshot_table)


def build_paper_benchmark(self) -> None:
    """預覽 Equal Weight benchmark 的初次建立或缺日追加。"""
    config = self.portfolio_service.config
    configured_market_db = getattr(config, "db_file", None)
    if configured_market_db is None:
        configured_market_db = Path(getattr(config, "data_dir", config.output_root)) / "sqlite" / "twstock.db"
    market_db_path = Path(configured_market_db)
    try:
        preview = self.paper_benchmark_builder.preview_update(
            baseline_path=self.paper_readiness_service.baseline_path,
            state_db_path=self.paper_readiness_service.state_db_path,
            market_db_path=market_db_path,
            output_ledger_path=self.paper_readiness_service.benchmark_db_path,
        )
    except Exception as exc:
        logger.error("Paper Equal Weight benchmark preview failed: %s", exc)
        _port_mod.QMessageBox.warning(
            self,
            "Equal Weight benchmark 無法預覽",
            f"未建立任何檔案。\n診斷：{exc}",
        )
        return

    output_path = preview.build_preview.output_ledger_path
    if preview.append_count == 0:
        _port_mod.QMessageBox.information(
            self,
            "Equal Weight benchmark 已是最新",
            f"已核對 {preview.existing_count} 筆既有觀測與目前因果重算完全一致；"
            f"最新日：{preview.build_preview.latest_date}。\n沒有寫入資料：\n{output_path}",
        )
        return
    build = preview.build_preview
    append_range = f"{preview.append_first_date} → {preview.append_latest_date}"
    summary = (
        f"固定成分：{build.constituent_count} 檔（{', '.join(build.constituents)}）\n"
        f"完整重算觀測：{build.observation_count} 筆｜{build.first_date} → {build.latest_date}\n"
        f"既有且已核對：{preview.existing_count} 筆｜將追加：{preview.append_count} 筆（{append_range}）\n"
        f"最新值：TWD {build.latest_value}\n"
        f"baseline：{build.baseline_path}\n"
        f"snapshot DB：{build.state_db_path}\n"
        f"市場 DB（只讀 T-1）：{build.market_db_path}\n"
        f"目標 ledger：{output_path}\n\n"
        "按『是』才會建立或追加研究用 benchmark。只追加目前完整因果重算中缺少的連續尾段；"
        "既有列不同、缺行或重算不一致時拒絕更新。不修改市場 DB、Paper snapshot、手動 Portfolio，也不會下單。"
    )
    if _port_mod.QMessageBox.question(
        self,
        "確認更新 Equal Weight benchmark",
        summary,
        _port_mod.QMessageBox.Yes | _port_mod.QMessageBox.No,
        _port_mod.QMessageBox.No,
    ) != _port_mod.QMessageBox.Yes:
        return
    try:
        built_path = self.paper_benchmark_builder.commit_update(preview, confirm=True)
    except Exception as exc:
        logger.error("Paper Equal Weight benchmark build failed: %s", exc)
        _port_mod.QMessageBox.warning(self, "Equal Weight benchmark 未更新", str(exc))
        return
    self._refresh_paper_account()
    _port_mod.QMessageBox.information(
        self,
        "Equal Weight benchmark 已更新",
        f"已核對既有 {preview.existing_count} 筆並追加 {preview.append_count} 筆 benchmark observation：\n{built_path}\n\n"
        "這只補齊 benchmark 輸入；Paper Trade Ledger 仍需真實 execution fills 才能計算成本後週報。",
    )


def render_stress_lab(self, result) -> None:
    status_labels = {
        "ready": "可計算",
        "partial": "部分可計算",
        "not_computable": "不可計算",
    }
    status_text = status_labels.get(str(result.status), str(result.status))
    if result.base_market_value is None:
        value_text = "基準市值：N/A"
    else:
        value_text = (
            f"基準市值：TWD {result.base_market_value:,.2f}｜"
            f"壓力後：TWD {result.stressed_market_value:,.2f}｜"
            f"變動：TWD {result.value_delta:+,.2f}"
        )
    self.stress_summary_label.setText(
        f"{result.scenario.label}｜狀態：{status_text}｜"
        f"已標記 {result.priced_position_count}/{result.total_position_count} 檔\n"
        f"{value_text}"
    )
    diagnostics = [
        *(f"阻擋：{_stress_diagnostic_text(item)}" for item in result.blockers),
        *(f"警告：{_stress_diagnostic_text(item)}" for item in result.warnings),
    ]
    if result.missing_price_codes:
        diagnostics.append(
            f"缺最新價：{', '.join(result.missing_price_codes)}；只計算已標記持倉。"
        )
    incomplete_provenance_codes = []
    for item in result.positions:
        freshness_raw = getattr(item, "quote_freshness_status", None)
        freshness_code = getattr(freshness_raw, "value", freshness_raw)
        has_complete_provenance = all(
            str(value or "").strip()
            for value in (
                getattr(item, "quote_data_date", None),
                getattr(item, "quote_source_id", None),
                getattr(item, "quote_source_snapshot_hash", None),
            )
        ) and str(freshness_code or "").strip().lower() not in {
            "",
            "unverified",
            "unknown",
        }
        if not has_complete_provenance:
            incomplete_provenance_codes.append(str(item.stock_code))
    if incomplete_provenance_codes:
        diagnostics.append(
            "報價來源資訊不完整：以下已標價持倉的同次資料日、來源 ID、"
            "來源快照 hash 或 freshness 未提供或未核實；逐列未知照實顯示，"
            "不以其他持倉推定："
            f"{', '.join(incomplete_provenance_codes)}。"
        )
    future_quote_codes = [
        str(item.stock_code)
        for item in result.positions
        if getattr(item, "quote_freshness_status", None) == "future_rejected"
    ]
    if future_quote_codes:
        diagnostics.append(
            "報價資料日超前且來源判定為拒用："
            f"{', '.join(future_quote_codes)}；此情境數值不得作為有效行情判讀。"
        )
    diagnostics.append("研究用途；情境不是預測，不代表投資有效性或可交易性。")
    self.stress_detail_label.setText("\n".join(diagnostics))

    rows = []
    for item in result.positions:
        quote_data_date = _stress_quote_metadata_text(
            getattr(item, "quote_data_date", None)
        )
        quote_source_id = _stress_quote_metadata_text(
            getattr(item, "quote_source_id", None)
        )
        quote_freshness_raw = getattr(item, "quote_freshness_status", None)
        quote_freshness_code = getattr(
            quote_freshness_raw, "value", quote_freshness_raw
        )
        quote_freshness = (
            _quote_freshness_status_text(str(quote_freshness_code).strip())
            if quote_freshness_code
            and str(quote_freshness_code).strip().lower()
            != "unknown"
            else "未知"
        )
        quote_hash = _stress_quote_metadata_text(
            getattr(item, "quote_source_snapshot_hash", None)
        )
        quote_summary = (
            f"{quote_data_date}｜{quote_source_id}｜{quote_freshness}"
        )
        quote_detail = "\n".join(
            (
                f"持倉：{item.stock_code} {item.stock_name}",
                f"報價資料日：{quote_data_date}",
                f"來源 ID：{quote_source_id}",
                f"Freshness：{quote_freshness}",
                f"來源快照 SHA-256：{quote_hash}",
            )
        )
        rows.append({
            "證券代號": item.stock_code,
            "證券名稱": item.stock_name,
            "計算輸入": f"{item.quantity} 股 × TWD {item.mark_price}/股",
            "報價來源": quote_summary,
            "基準市值": str(item.base_value),
            "衝擊(bp)": item.shock_bp,
            "壓力後市值": str(item.stressed_value),
            "變動": str(item.value_delta),
            "狀態": item.status,
            _STRESS_QUOTE_DETAIL_COLUMN: quote_detail,
        })
    columns = [
        "證券代號",
        "證券名稱",
        "計算輸入",
        "報價來源",
        "基準市值",
        "衝擊(bp)",
        "壓力後市值",
        "變動",
        "狀態",
    ]
    model = _StressPositionsTableModel(
        pd.DataFrame(rows, columns=[*columns, _STRESS_QUOTE_DETAIL_COLUMN])
    )
    model.setVisibleColumns(columns)
    self.stress_positions_table.setModel(model)
    model_index = self.stress_positions_table.selectionModel()
    model_index.currentRowChanged.connect(self._show_stress_position_source_detail)
    model.layoutChanged.connect(self._sync_stress_position_source_detail)
    self.stress_position_source_detail_label.setText(
        "選取一列持倉，可核對該列同次報價來源與完整 SHA-256。"
    )
    self.stress_positions_table.resizeColumnsToContents()
    clamp_table_column_widths(self.stress_positions_table)
    source_column = columns.index("報價來源")
    self.stress_positions_table.setColumnWidth(source_column, 230)
    self._constrain_stress_positions_table_height()


def render_stress_history(self, result) -> None:
    self._clear_stress_history_card()
    status_labels = {
        "ready": "可用",
        "partial": "部分完成",
        "degraded": "降級",
        "not_configured": "尚未配置",
    }
    status_text = status_labels.get(str(result.status), str(result.status))
    self.stress_history_summary_label.setText(
        f"Stress 歷史｜狀態：{status_text}｜保存 {len(result.records)} 筆｜"
        f"資料庫：{result.db_path}\n"
        "研究用途；research_only=true、investment_effectiveness_claim=false、"
        "read_only=true、writes_allowed=false。"
        + ("\n" + "\n".join(f"阻擋：{item}" for item in result.blockers) if result.blockers else "")
        + ("\n" + "\n".join(f"警告：{item}" for item in result.warnings) if result.warnings else "")
    )
    self._stress_history_display_records = list(result.records)
    self._stress_history_records_by_id = {
        record.record_id: record for record in result.records
    }
    rows = [
        {
            "__record_id": item.record_id,
            "執行時間": item.run_at,
            "基準日": item.as_of_date or "N/A",
            "情境": item.scenario_label,
            "狀態": item.status,
            "已標記": f"{item.priced_position_count}/{item.total_position_count}",
            "基準市值": str(item.base_market_value) if item.base_market_value is not None else "N/A",
            "壓力後市值": (
                str(item.stressed_market_value)
                if item.stressed_market_value is not None
                else "N/A"
            ),
            "變動": str(item.value_delta) if item.value_delta is not None else "N/A",
            "payload hash": item.payload_hash[:12],
        }
        for item in result.records
    ]
    if not rows:
        rows = [{"__record_id": "", "執行時間": "N/A", "基準日": "N/A", "情境": "N/A", "狀態": result.status}]
        columns = ["__record_id", "執行時間", "基準日", "情境", "狀態"]
    else:
        columns = [
            "__record_id",
            "執行時間",
            "基準日",
            "情境",
            "狀態",
            "已標記",
            "基準市值",
            "壓力後市值",
            "變動",
            "payload hash",
        ]
    history_model = PandasTableModel(pd.DataFrame(rows, columns=columns))
    history_model.setVisibleColumns([column for column in columns if column != "__record_id"])
    self.stress_history_table.setModel(history_model)
    self.stress_history_table.resizeColumnsToContents()
    clamp_table_column_widths(self.stress_history_table)
    self._constrain_stress_history_table_height()
    self.stress_history_table.selectionModel().currentRowChanged.connect(
        self._show_stress_history_record
    )
    history_model.layoutChanged.connect(self._sync_stress_history_selection)


def render_stress_history_positions(self, record, projection) -> None:
    """只呈現選中紀錄自身的 payload projection，不回查目前持倉或行情。"""
    self._stress_history_projection = projection
    self._stress_history_projection_rows_by_index = {
        row.row_index: row for row in projection.rows
    }
    status = str(projection.status)
    if status == "not_recorded":
        summary = "此舊快照未提供可讀的逐列清單；報價欄位未知，未以其他資料補值。"
        rows = []
    elif status == "invalid":
        summary = "保存 payload 的逐列資料無法核對；未呈現推測列。"
        rows = []
    else:
        rows = list(projection.rows)
        if not rows:
            summary = (
                "此筆 payload 明示逐列清單為空；這只代表保存內容為空，不推定為空持倉。"
            )
        else:
            summary = f"保存逐列 {len(rows)} 筆；重複代號依原列分開保留。"
    if projection.missing_price_codes:
        summary += "\n缺價代號（另列，未製造逐列結果）：" + "、".join(
            str(code) for code in projection.missing_price_codes
        )
    elif projection.missing_price_codes is None:
        summary += "\n缺價代號：未知（保存 payload 未提供此欄）。"
    elif projection.status == "available":
        summary += "\n缺價代號：保存 payload 明示無缺價代號。"
    if "stress_history_duplicate_position_identity" in projection.diagnostics:
        summary += "\n保存快照含重複持倉 ID；各列仍按原序分開顯示。"
    self.stress_history_positions_summary.setText(summary)
    self.stress_history_positions_summary.setToolTip(
        "\n".join((*projection.blockers, *projection.diagnostics))
    )

    table_rows = []
    for row in rows:
        table_rows.append(
            {
                "__payload_row_index": row.row_index,
                "保存列序": str(row.row_index + 1),
                "持倉 ID": self._history_saved_text(row.position_id),
                "代號": self._history_saved_text(row.stock_code),
                "名稱": self._history_saved_text(row.stock_name),
                "數量": self._history_saved_text(row.quantity),
                "基準價": self._history_saved_text(row.mark_price),
                "衝擊 (bp)": self._history_saved_text(row.shock_bp),
                "基準市值": self._history_saved_text(row.base_value),
                "壓力後市值": self._history_saved_text(row.stressed_value),
                "變動": self._history_saved_text(row.value_delta),
                "狀態": self._history_saved_text(row.status),
                "報價日": self._history_saved_text(row.quote_data_date),
                "來源 ID": self._history_saved_text(row.quote_source_id),
                "Freshness": self._history_saved_text(row.quote_freshness_status),
            }
        )
    columns = [
        "__payload_row_index", "保存列序", "持倉 ID", "代號", "名稱", "數量", "基準價",
        "衝擊 (bp)", "基準市值", "壓力後市值", "變動", "狀態", "報價日",
        "來源 ID", "Freshness",
    ]
    model = PandasTableModel(pd.DataFrame(table_rows, columns=columns))
    model.setVisibleColumns([column for column in columns if column != "__payload_row_index"])
    self.stress_history_positions_table.setModel(model)
    self.stress_history_positions_table.setVisible(bool(rows))
    self.stress_history_positions_table.setSortingEnabled(False)
    self.stress_history_positions_table.resizeColumnsToContents()
    clamp_table_column_widths(self.stress_history_positions_table)
    self.stress_history_positions_table.selectionModel().currentRowChanged.connect(
        self._show_stress_history_position
    )
    model.layoutChanged.connect(self._sync_stress_history_position_selection)
    self.stress_history_position_detail.setText(
        f"紀錄 ID：{record.record_id}\npayload SHA-256：{record.payload_hash}\n"
        "選取一列可複製該列完整報價來源 SHA-256。"
    )


def update_monitoring_tab(self, portfolio: PortfolioDTO | None = None):
    """連動並更新「策略與價格監控」分頁"""
    if self.async_refresh:
        self._cancel_section_read("monitor")
        if self._applied_portfolio_generation != self._refresh_generation:
            self._clear_monitoring_details()
            self.lbl_mon_status.setText("等待本次持倉載入…")
            return
    position_dto = None
    if self.selected_stock_code:
        try:
            source_positions = (
                list(portfolio.positions)
                if portfolio is not None
                else list(self._last_portfolio_dto.positions)
                if self._last_portfolio_dto is not None
                else self.portfolio_service.list_positions()
            )
            for p in source_positions:
                if p.stock_code == self.selected_stock_code:
                    position_dto = p
                    break
        except Exception as e:
            logger.error("Error retrieving position for monitoring: %s", e)

    if position_dto is None:
        self._clear_monitoring_details()
        return

    snapshot = self._cached_current_snapshot_for_position(position_dto, position_dto.stock_code)
    health = self._health_for_position(position_dto)
    if self.async_refresh:
        self._clear_monitoring_details()
        tab = self._visible_secondary_tab
        if tab == "chip":
            self.lbl_chip_detail_empty.setText("正在背景讀取籌碼監控…")
            self._queue_section_read(
                "monitor", lambda: self.chip_service.get_stock_chip_summary(position_dto.stock_code, period_days=5),
                self._render_chip_monitoring, self._monitor_read_failed,
            )
        elif tab == "lifecycle":
            if health is not None:
                self._render_position_health_lifecycle(health)
            else:
                self.lbl_lifecycle_status.setText("正在背景讀取生命週期回顧…")
                self._queue_section_read(
                    "monitor", lambda: self.portfolio_feedback_service.build_position_feedback(
                        position_dto, condition_result=self.condition_monitor.evaluate(position_dto, snapshot),
                    ),
                    self._render_lifecycle_feedback, self._monitor_read_failed,
                )
        elif tab == "monitor":
            self.lbl_mon_status.setText("正在背景讀取持倉監控…")
            self._queue_section_read(
                "monitor", lambda: self._read_position_monitoring(position_dto, snapshot),
                lambda result: self._apply_position_monitoring(position_dto, snapshot, result),
                self._monitor_read_failed,
            )
        return

    try:
        result = self.condition_monitor.evaluate(position_dto, snapshot)
        self._update_lifecycle_review(position_dto, result, health=health)
        self._render_monitor_status(position_dto, snapshot, result)
        self._render_monitor_strategy(position_dto, *self._read_monitor_strategy(position_dto))
    except Exception as exc:
        logger.error("Failed to update monitoring tab UI: %s", exc)
        return
    try:
        self._render_chip_monitoring(self.chip_service.get_stock_chip_summary(position_dto.stock_code, period_days=5))
    except Exception as exc:
        logger.error("Failed to update chip monitoring UI values: %s", exc)


def render_monitor_status(self, position_dto, snapshot, monitor_result) -> None:
    details = monitor_result.details

    # 價格對照
    self.lbl_mon_entry_price.setText(f"TWD {position_dto.average_cost:,.2f}")
    display_price = (
        snapshot.current_price
        if snapshot is not None and snapshot.current_price is not None
        else position_dto.current_price
    )
    if display_price is not None:
        price_text = f"TWD {display_price:,.2f}"
        quote_date = snapshot.quote_data_date if snapshot is not None else None
        freshness = (
            str(snapshot.quote_freshness_status or "unverified")
            if snapshot is not None
            else "unverified"
        )
        if quote_date is not None:
            price_text += (
                f"（行情資料日：{quote_date.isoformat()}；"
                f"日期狀態：{_quote_freshness_status_text(freshness)}）"
            )
        else:
            price_text += "（行情資料日未知；僅供損益觀察）"
        quote_evidence_check = getattr(
            self.condition_monitor, "has_current_quote_evidence", None
        )
        if snapshot is not None and not (
            callable(quote_evidence_check) and quote_evidence_check(snapshot)
        ):
            price_text += "；僅供損益觀察"
        self.lbl_mon_current_price.setText(price_text)
    else:
        self.lbl_mon_current_price.setText("-")

    if position_dto.unrealized_pnl_pct is not None:
        pnl_pct = position_dto.unrealized_pnl_pct * 100
        self.lbl_mon_pnl_pct.setText(f"{pnl_pct:+.2f}%")
        if pnl_pct > 0:
            self.lbl_mon_pnl_pct.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: bold;"
            )
        elif pnl_pct < 0:
            self.lbl_mon_pnl_pct.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: bold;"
            )
        else:
            self.lbl_mon_pnl_pct.setStyleSheet(
                f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
            )
    else:
        self.lbl_mon_pnl_pct.setText("-")
        self.lbl_mon_pnl_pct.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )

    # 停損
    stop_loss_pct = details.get("stop_loss_pct")
    if stop_loss_pct is not None:
        sl_price = position_dto.average_cost * (1.0 - abs(stop_loss_pct))
        self.lbl_mon_stop_loss.setText(f"TWD {sl_price:,.2f} (-{stop_loss_pct * 100:.1f}%)")
        if details.get("stop_loss_triggered"):
            self.lbl_mon_stop_loss.setStyleSheet(f"color: {MIDNIGHT_ANALYST.danger}; font-weight: bold;")
        else:
            self.lbl_mon_stop_loss.setStyleSheet("color: white;")
    else:
        self.lbl_mon_stop_loss.setText("- (未設定)")
        self.lbl_mon_stop_loss.setStyleSheet("color: white;")

    # 停利
    take_profit_pct = details.get("take_profit_pct")
    if take_profit_pct is not None:
        tp_price = position_dto.average_cost * (1.0 + abs(take_profit_pct))
        self.lbl_mon_take_profit.setText(f"TWD {tp_price:,.2f} (+{take_profit_pct * 100:.1f}%)")
        if details.get("take_profit_triggered"):
            self.lbl_mon_take_profit.setStyleSheet(f"color: {MIDNIGHT_ANALYST.success}; font-weight: bold;")
        else:
            self.lbl_mon_take_profit.setStyleSheet("color: white;")
    else:
        self.lbl_mon_take_profit.setText("- (未設定)")
        self.lbl_mon_take_profit.setStyleSheet("color: white;")

    # 監控判定
    self.lbl_mon_status.setText(monitor_result.label)
    if monitor_result.status == "invalid":
        self.lbl_mon_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.danger}; border: 1px solid {MIDNIGHT_ANALYST.danger}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
    elif monitor_result.status == "warning":
        self.lbl_mon_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.warning}; border: 1px solid {MIDNIGHT_ANALYST.warning}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
    elif monitor_result.status == "valid":
        self.lbl_mon_status.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.success}; border: 1px solid {MIDNIGHT_ANALYST.success}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
    else:
        self.lbl_mon_status.setStyleSheet("color: white;")


def render_chip_monitoring(self, chip_summary) -> None:
    usable_event_count = chip_summary.get("usable_event_count")
    chip_events_unavailable = (
        chip_summary.get("lots_available") is False
        or (
            isinstance(usable_event_count, int)
            and not isinstance(usable_event_count, bool)
            and usable_event_count == 0
        )
    )
    concentration_status = chip_summary.get("concentration_status")
    concentration_denominator_missing = False
    accumulated_buy = chip_summary.get("accumulated_buy")
    accumulated_sell = chip_summary.get("accumulated_sell")
    if accumulated_buy is not None and accumulated_sell is not None:
        try:
            concentration_denominator_missing = (
                Decimal(str(accumulated_buy))
                + Decimal(str(accumulated_sell))
            ) == 0
        except (InvalidOperation, TypeError, ValueError):
            pass

    # 籌碼評級
    risk_level = chip_summary.get('risk_level', 'neutral')
    risk_text = (
        "資料不足"
        if chip_events_unavailable
        else self._chip_risk_label(risk_level)
    )
    self.lbl_chip_risk_level.setText(risk_text)
    self.lbl_chip_risk_level.setToolTip(
        f"raw risk_level: {risk_level}"
        f"\nlots_available: {chip_summary.get('lots_available', '未提供')}"
        f"\nusable_event_count: {usable_event_count if usable_event_count is not None else '未提供'}"
    )
    if not chip_events_unavailable and risk_level == 'bearish':
        self.lbl_chip_risk_level.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.danger}; border: 1px solid {MIDNIGHT_ANALYST.danger}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
    elif not chip_events_unavailable and risk_level == 'bullish':
        self.lbl_chip_risk_level.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.success}; border: 1px solid {MIDNIGHT_ANALYST.success}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")
    else:
        self.lbl_chip_risk_level.setStyleSheet(f"background-color: {MIDNIGHT_ANALYST.surface_2}; color: {MIDNIGHT_ANALYST.text_secondary}; border: 1px solid {MIDNIGHT_ANALYST.border}; padding: 2px 6px; border-radius: 4px; font-weight: bold;")

    # 連續買賣超
    consecutive = chip_summary.get('consecutive_days', 0)
    if chip_events_unavailable:
        self.lbl_chip_consecutive.setText("資料不足")
        self.lbl_chip_consecutive.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )
    elif consecutive > 0:
        self.lbl_chip_consecutive.setText(f"連續 {consecutive} 天淨買超")
        self.lbl_chip_consecutive.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: bold;"
        )
    elif consecutive < 0:
        self.lbl_chip_consecutive.setText(f"連續 {abs(consecutive)} 天淨賣超")
        self.lbl_chip_consecutive.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: bold;"
        )
    else:
        self.lbl_chip_consecutive.setText("0 天")
        self.lbl_chip_consecutive.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )

    # 近 5 日累計淨買賣超
    net_qty = chip_summary.get('accumulated_net', 0)
    if chip_events_unavailable:
        self.lbl_chip_net_5d.setText("資料不足")
        self.lbl_chip_net_5d.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )
    elif net_qty > 0:
        net_lots = net_qty / 1000.0
        self.lbl_chip_net_5d.setText(f"{net_lots:+.1f} 張")
        self.lbl_chip_net_5d.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.market_up}; font-weight: bold;"
        )
    elif net_qty < 0:
        net_lots = net_qty / 1000.0
        self.lbl_chip_net_5d.setText(f"{net_lots:+.1f} 張")
        self.lbl_chip_net_5d.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.market_down}; font-weight: bold;"
        )
    else:
        net_lots = net_qty / 1000.0
        self.lbl_chip_net_5d.setText(f"{net_lots:+.1f} 張")
        self.lbl_chip_net_5d.setStyleSheet(
            f"color: {MIDNIGHT_ANALYST.text_primary}; font-weight: bold;"
        )

    # 集中度
    concentration = chip_summary.get('concentration', 0.0)
    if (
        chip_events_unavailable
        or concentration_status == "unavailable"
        or concentration_denominator_missing
    ):
        self.lbl_chip_concentration.setText("資料不足")
    else:
        self.lbl_chip_concentration.setText(f"{concentration:.2%}")
    quality = chip_summary.get("quality_counts") or {}
    self.lbl_chip_concentration.setToolTip(
        "集中度以張數 / 股數等價 quantity 計算；不直接使用千元金額。"
        f"\nobserved: {quality.get('observed', 0)}"
        f"\nestimated: {quality.get('estimated', 0)}"
        f"\nunavailable: {quality.get('unavailable', 0)}"
    )

    # 警示原因
    reasons = chip_summary.get('risk_reasons', [])
    self.lbl_chip_reasons.setText(
        "；".join(reasons)
        if reasons
        else ("資料不足" if chip_events_unavailable else "正常")
    )

    # 分點明細
    details = chip_summary.get('branch_details', [])
    detail_data = []
    for d in details:
        detail_data.append({
            '分點名稱': d['display_name'],
            '買進張數': d['buy_qty'] / 1000.0,
            '賣出張數': d['sell_qty'] / 1000.0,
            '淨買賣超': d['net_qty'] / 1000.0
        })
    df_detail = pd.DataFrame(detail_data) if detail_data else pd.DataFrame(columns=['分點名稱', '買進張數', '賣出張數', '淨買賣超'])
    detail_model = PandasTableModel(df_detail)
    self.chip_detail_table.setModel(detail_model)
    if detail_data:
        self.lbl_chip_detail_empty.setVisible(False)
        self.chip_detail_table.setVisible(True)
        self.chip_detail_table.resizeColumnsToContents()
        clamp_table_column_widths(self.chip_detail_table)
        self.chip_detail_table.resizeRowsToContents()
        visible_rows = min(5, len(detail_data))
        table_height = (
            self.chip_detail_table.horizontalHeader().sizeHint().height()
            + self.chip_detail_table.verticalHeader().defaultSectionSize()
            * visible_rows
            + self.chip_detail_table.horizontalScrollBar().sizeHint().height()
            + self.chip_detail_table.frameWidth() * 2
            + 8
        )
        self.chip_detail_table.setMinimumHeight(0)
        self.chip_detail_table.setMaximumHeight(max(96, table_height))
    else:
        self.chip_detail_table.setVisible(False)
        self.lbl_chip_detail_empty.setVisible(True)
        self.lbl_chip_detail_empty.setText("目前沒有可顯示的分點明細")
