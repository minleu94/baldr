"""個股研究報告 Markdown 匯出格式化工具（純唯讀投影，保留來源、日期、快照身分與限制）。"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from app_module.research_session import ResearchStockContextDTO
from app_module.stock_research_report_dtos import StockResearchReportDTO

_TAIPEI = ZoneInfo("Asia/Taipei")


def _safe(val: object, fallback: str = "未知") -> str:
    text = str(val).strip() if val is not None else ""
    return text or fallback


def format_stock_research_report_markdown(
    report: StockResearchReportDTO,
    *,
    context: ResearchStockContextDTO | None = None,
    exported_at: datetime | None = None,
) -> str:
    """將已載入之個股研究報告格式化為結構化 Markdown，不補造缺值或改變資料語意。"""
    now_str = (exported_at or datetime.now(_TAIPEI)).astimezone(_TAIPEI).isoformat(timespec="seconds")
    code = _safe(getattr(report, "stock_code", ""))
    name = _safe(getattr(report, "stock_name", ""), "")
    title_stock = f"{code} {name}".strip()
    market = _safe(getattr(report, "market", ""))
    industry = _safe(getattr(report, "industry", ""))
    as_of = _safe(getattr(report, "as_of", ""))
    generated_at = _safe(getattr(report, "generated_at", ""))

    # 來源與快照身分
    source_kind = ""
    source_label = ""
    decision_date = ""
    snapshot_id = ""
    snapshot_hash = ""
    result_id = ""
    if context is not None:
        source_kind = _safe(context.source_kind, "")
        source_label = _safe(context.source_label, "")
        decision_date = _safe(context.decision_date, "")
        snapshot_id = _safe(context.source_snapshot_id, "")
        snapshot_hash = _safe(context.source_snapshot_hash, "")
        result_id = _safe(context.result_id, "")
    else:
        rc = report.research_context
        source_kind = _safe(rc.get("source_kind"), "")
        source_label = _safe(rc.get("source_label"), "")
        decision_date = _safe(rc.get("decision_date"), "")
        snapshot_id = _safe(rc.get("source_snapshot_id"), "")
        snapshot_hash = _safe(rc.get("source_snapshot_hash"), "")
        result_id = _safe(rc.get("result_id"), "")

    is_general_latest = source_kind in {"explicit_latest_stock_research", "watchlist_current_stock_research"}
    if is_general_latest:
        mode_desc = "一般個股研究（最新可用本機資料，非歷史推薦快照）"
    elif source_kind or decision_date or snapshot_id or snapshot_hash or result_id:
        mode_desc = f"來源下鑽（{source_label or source_kind or '未知'}｜決策日：{decision_date or '未知'}）"
    else:
        mode_desc = "報告來源身分未標示"

    lines: list[str] = [
        f"# 個股研究報告：{title_stock}",
        "",
        "## 1. 報告身分與資料口徑",
        "",
        f"- **標的**：`{code}` {name}".rstrip(),
        f"- **市場／產業**：{market} ／ {industry}",
        f"- **查詢模式**：{mode_desc}",
        f"- **報告資料截至日（as_of）**：{as_of}",
        f"- **報告生成時間**：{generated_at}",
        f"- **匯出時間（台北）**：{now_str}",
    ]
    if decision_date and not is_general_latest:
        lines.append(f"- **決策日**：{decision_date}")
    if result_id:
        lines.append(f"- **來源結果 ID**：`{result_id}`")
    if snapshot_id or snapshot_hash:
        lines.append(f"- **快照身分**：`{snapshot_id or '—'}`（hash: `{snapshot_hash or '—'}`）")

    # 2. 價格與區間摘要
    lines.extend(["", "## 2. 價格摘要", ""])
    price_points = getattr(report, "price_points", ()) or ()
    if price_points:
        first_p = price_points[0]
        last_p = price_points[-1]
        lines.append(
            f"- **區間**：{first_p.data_date} ～ {last_p.data_date}（共 {len(price_points)} 個交易日）"
        )
        lines.append(
            f"- **最新收盤**：{_safe(last_p.close_price)}｜成交量：{_safe(last_p.volume)}｜品質：{_safe(last_p.quality)}"
        )
    else:
        lines.append("- 目前無可用價格序列（缺資料不補零）。")

    # 3. 關注理由、風險與資料限制
    lines.extend(["", "## 3. 關注重點、風險與資料限制", ""])
    attention = getattr(report, "attention_reasons", ()) or ()
    risks = getattr(report, "key_risks", ()) or ()
    limitations = getattr(report, "limitations", ()) or ()
    lines.append("### 關注理由")
    if attention:
        lines.extend(f"- {item}" for item in attention)
    else:
        lines.append("- （無額外關注理由）")
    lines.append("")
    lines.append("### 關鍵風險")
    if risks:
        lines.extend(f"- {item}" for item in risks)
    else:
        lines.append("- （未列額外風險；空白不代表無風險）")
    lines.append("")
    lines.append("### 資料限制與邊界")
    if limitations:
        lines.extend(f"- {item}" for item in limitations)
    else:
        lines.append("- 請依下方各來源實際資料日與品質狀態判讀，不以研究摘要作為交易指令。")

    # 4. 基本面與籌碼涵蓋筆數摘要
    lines.extend(["", "## 4. 資料模組覆蓋摘要", ""])
    fundamentals = getattr(report, "fundamentals", ()) or ()
    institutional = getattr(report, "institutional", ()) or ()
    credit = getattr(report, "credit", ()) or ()
    shareholding = getattr(report, "shareholding", ()) or ()
    flows = getattr(report, "flows", ()) or ()
    lines.extend([
        f"- **基本面／營收觀測**：{len(fundamentals)} 筆",
        f"- **三大法人觀測**：{len(institutional)} 筆",
        f"- **信用交易觀測**：{len(credit)} 筆",
        f"- **集保股權分散**：{len(shareholding)} 筆",
        f"- **券商分點明細**：{len(flows)} 筆",
    ])

    # 5. 資料來源狀態表
    lines.extend(["", "## 5. 資料來源與新鮮度對照", ""])
    sources = getattr(report, "sources", ()) or ()
    if sources:
        lines.extend([
            "| 來源 | 狀態 | 資料日 | 限制備註 |",
            "|---|---|---|---|",
        ])
        for src in sources:
            values = (
                src.source_label,
                f"{src.status}／{src.quality}／{src.freshness}",
                _safe(src.data_as_of, "—"),
                "；".join(src.limitations) or "—",
            )
            cells = [value.replace("|", r"\|").replace("\r", "").replace("\n", " ") for value in values]
            lines.append("| " + " | ".join(cells) + " |")
    else:
        lines.append("- （無來源狀態清單）")

    lines.append("")
    return "\n".join(lines)


def write_stock_research_report_markdown(
    target_path: Path,
    report: StockResearchReportDTO,
    *,
    context: ResearchStockContextDTO | None = None,
    exported_at: datetime | None = None,
) -> Path:
    """將個股研究報告寫入使用者指定之本機 Markdown 路徑。"""
    content = format_stock_research_report_markdown(
        report, context=context, exported_at=exported_at
    )
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(content, encoding="utf-8")
    return target_path
