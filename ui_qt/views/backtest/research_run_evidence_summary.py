"""把既有 Research Run metadata 摘要成不授資格的證據提示。"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import Any


def _nested_values(value: Any, key: str) -> list[Any]:
    found: list[Any] = []
    if isinstance(value, dict):
        for current_key, child in value.items():
            if current_key == key:
                found.append(child)
            found.extend(_nested_values(child, key))
    elif isinstance(value, list):
        for child in value:
            found.extend(_nested_values(child, key))
    return found


def _cost_value(metadata: dict[str, Any], *, scaled_key: str, legacy_key: str) -> str:
    value = metadata.get(scaled_key)
    scale = Decimal("100")
    if type(value) is int:
        amount = Decimal(value) / scale
    else:
        value = metadata.get(legacy_key)
        if type(value) not in (int, float, str, Decimal):
            return "未知"
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            return "未知"
    return format(amount.normalize(), "f")


def _tri_state(values: list[Any]) -> str:
    booleans = {value for value in values if type(value) is bool}
    if len(booleans) > 1:
        return "衝突，未知"
    if not booleans:
        return "未提供／未知"
    return "保存值為 true" if True in booleans else "保存值為 false"


def summarize_research_run_evidence(metadata_json: str) -> str:
    """只讀呈現保存欄位；缺件與資格永遠不從相鄰欄位推導。"""

    try:
        metadata = json.loads(metadata_json)
    except (TypeError, ValueError):
        return "原保存 metadata 無法解析；期間、母體、成本、source／PIT 與 baseline 均未知。"
    if not isinstance(metadata, dict):
        return "原保存 metadata 不是 object；期間、母體、成本、source／PIT 與 baseline 均未知。"

    start = str(metadata.get("start_date") or "未知")
    end = str(metadata.get("end_date") or "未知")
    period = f"{start}～{end}" if start != "未知" or end != "未知" else "未知"
    universe = metadata.get("universe")
    if isinstance(universe, list) and universe:
        universe_text = f"{len(universe)} 檔（成員完整性未核）"
    elif metadata.get("stock_code"):
        universe_text = "1 檔（legacy 單股欄位；母體完整性未核）"
    elif isinstance(universe, list):
        universe_text = "未提供／未知"
    else:
        universe_text = "未提供／未知"

    fee = _cost_value(metadata, scaled_key="fee_bp_x100", legacy_key="fee_bps")
    slippage = _cost_value(
        metadata, scaled_key="slippage_bp_x100", legacy_key="slippage_bps"
    )
    cost_text = (
        f"保存欄位費率 {fee} bp／滑價 {slippage} bp；實際扣款未由此核驗"
        if fee != "未知" or slippage != "未知"
        else "未知"
    )

    manifest = metadata.get("data_manifest")
    manifest = manifest if isinstance(manifest, dict) else {}
    cutoff = str(metadata.get("data_cutoff_date") or "未提供")
    fingerprint = str(metadata.get("data_fingerprint") or "未提供")
    source_text = (
        f"cutoff {cutoff}／fingerprint {fingerprint}；來源權威與歷史可得時間未由此核驗"
        if cutoff != "未提供" or fingerprint != "未提供"
        else "來源身份／cutoff 未提供"
    )
    pit_text = _tri_state(
        _nested_values(manifest, "historical_pit_eligible")
        + _nested_values(metadata, "historical_pit_eligible")
    )

    baseline = metadata.get("benchmark_results")
    has_baseline = isinstance(baseline, dict) and bool(baseline)
    if not has_baseline:
        has_baseline = any(bool(value) for value in _nested_values(metadata, "baseline_comparison"))
    baseline_text = (
        "原 metadata 有 baseline 欄位；同期／同母體相容性未核"
        if has_baseline
        else "未找到已保存 baseline 欄位／未知"
    )
    maturity_text = "樣本／outcome 成熟度未由本 run metadata 核驗"
    return (
        f"期間 {period}｜母體 {universe_text}｜成本 {cost_text}\n"
        f"source {source_text}｜歷史 PIT 宣告 {pit_text}\n"
        f"baseline {baseline_text}｜{maturity_text}\n"
        "此摘要只描述原保存欄位，不授予比較資格、有效績效或正式接受。"
    )


__all__ = ["summarize_research_run_evidence"]
