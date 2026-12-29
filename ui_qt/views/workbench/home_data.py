"""首頁候選摘要與可比較產業資料投影。"""

from __future__ import annotations

from typing import Any, Mapping

from app_module.workbench_dtos import WorkbenchDashboardDTO


def _parse_daily_candidate_meta(stock_summary: str) -> dict[str, dict[str, str]]:
    """從 daily_evidence.stock_summary 安全解析個股產業、排名分數與主要訊號。"""

    result: dict[str, dict[str, str]] = {}
    text = str(stock_summary or "").strip()
    if not text:
        return result
    for chunk in text.split("；"):
        clean = chunk.strip()
        if clean.startswith("個股研究候選："):
            clean = clean[len("個股研究候選："):].strip()
        parts = [p.strip() for p in clean.split("｜") if p.strip()]
        if not parts:
            continue
        head_tokens = parts[0].split(None, 1)
        if not head_tokens:
            continue
        code = head_tokens[0].strip()
        name = head_tokens[1].strip() if len(head_tokens) > 1 else ""
        meta: dict[str, str] = {"name": name, "industry": "", "reason": "", "score": ""}
        for part in parts[1:]:
            if part.startswith("產業 "):
                val = part[3:].strip()
                if val and val != "未知":
                    meta["industry"] = val
            elif part.startswith("理由 "):
                meta["reason"] = part[3:].strip()
            elif part.startswith("排名分數 "):
                meta["score"] = part[5:].strip()
        if code:
            result[code] = meta
    return result


def _extract_comparable_industries(
    dashboard: WorkbenchDashboardDTO | None,
) -> tuple[list[Mapping[str, Any]], int | None, int | None, str]:
    """僅從已綁定 snapshot 的 market_context 擷取可比產業 20 日超額列。"""

    if dashboard is None or getattr(dashboard, "snapshot_date", None) is None:
        return ([], None, None, "")
    mc = dashboard.market_context if isinstance(dashboard.market_context, Mapping) else {}
    rot = mc.get("sector_rotation") if isinstance(mc.get("sector_rotation"), Mapping) else {}
    ist = rot.get("industry_strength") if isinstance(rot.get("industry_strength"), Mapping) else {}
    raw_rows = ist.get("rows")
    if not isinstance(raw_rows, (list, tuple)):
        return ([], None, None, "")
    rows = [
        r for r in raw_rows
        if isinstance(r, Mapping) and type(r.get("excess_20d_bp")) is int and str(r.get("industry_name") or "").strip()
    ]
    rows.sort(key=lambda r: int(r["excess_20d_bp"]), reverse=True)
    mkt_5d = raw_rows[0].get("market_return_5d_bp") if raw_rows and isinstance(raw_rows[0], Mapping) else None
    mkt_20d = raw_rows[0].get("market_return_20d_bp") if raw_rows and isinstance(raw_rows[0], Mapping) else None
    if type(mkt_5d) is not int:
        mkt_5d = None
    if type(mkt_20d) is not int:
        mkt_20d = None
    as_of = str(ist.get("as_of_date") or rot.get("as_of_date") or "")
    return (rows, mkt_5d, mkt_20d, as_of)
