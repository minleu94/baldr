"""盤點既有行情、指數、公司行動原件與收據，切出最小可上雲真實資料子集與過濾漏斗。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

ODL_ROOT = Path(
    r"C:\Users\archi\.codex\visualizations\2026\11\05\01a1add3-5b4a-7d12-8860-b58d4d000980\baldr_odl_arena_candidate_capture"
)


def main() -> None:
    captures = sorted(ODL_ROOT.glob("capture_odl_*")) if ODL_ROOT.is_dir() else []
    odl_details: list[dict] = []
    valid_dates: set[str] = set()
    valid_stock_rows = 0

    for cap in captures:
        mp = cap / "manifest.json"
        if not mp.is_file():
            continue
        m = json.loads(mp.read_text(encoding="utf-8"))
        run_status = m.get("run_status") or m.get("status", "")
        m_date = m.get("market_data_date")
        sym_rows = sum(int(s.get("daily_bar_count", 0)) for s in m.get("symbol_status", []))
        odl_details.append({
            "capture_dir": cap.name,
            "run_status": run_status,
            "market_data_date": m_date,
            "stock_bar_rows": sym_rows,
            "license": "Government Open Data License v1 (OGD v1)",
            "cloud_upload_allowed": True,
        })
        if run_status == "captured_candidate_only" and sym_rows > 0 and m_date:
            valid_dates.add(str(m_date))
            valid_stock_rows += sym_rows

    # 盤點受雲端權利阻擋之本機歷史來源與影響列數
    blocked_sources = [
        {
            "source": "arena_first_price_e0_candidate_v2.zip (E0 v2 全量)",
            "rows": 460950,
            "symbols": 1098,
            "dates": "2014-04-08..2026-11-06 (3,073 dates)",
            "cloud_upload_allowed": False,
            "reason": "缺逐列原始端點收據、歷史發布時鐘與雲端傳輸授權",
        },
        {
            "source": "e0_fixed20_dev_bundle_v1.zip (固定 20 檔本機開發包)",
            "rows": 44623,
            "symbols": 20,
            "dates": "2014-04-08..2026-11-06 (3,073 dates)",
            "cloud_upload_allowed": False,
            "reason": "繼承 E0 v2 行情基礎，缺歷史原件收據與雲端傳輸授權",
        },
        {
            "source": "arena_e0_e3_source_and_gap_evidence_20261111_v1.zip (TWSE/TPEx 網站歷史查詢)",
            "rows": 1247,
            "symbols": "gap_subset",
            "dates": "2014..2026",
            "cloud_upload_allowed": False,
            "reason": "TWSE/TPEx 網站使用條款禁止未授權自動下載與第三方轉傳",
        },
        {
            "source": "mops_events_v1 + mops_events_v2 (4,178 筆 MOPS 公告)",
            "rows": 4178,
            "symbols": 12,
            "dates": "2024-01-01..2026-11-17",
            "cloud_upload_allowed": False,
            "reason": "官方公告具 verified published_at_taipei，但網站條款未授雲端再傳輸，保留本機使用",
        },
    ]

    # 最小可上雲真實子集過濾漏斗
    funnel = [
        {
            "step": "1_all_local_plus_odl_price_rows",
            "surviving_rows": 460950 + valid_stock_rows,
            "surviving_symbols": 1098,
            "surviving_dates": 3073 + len(valid_dates),
            "excluded_by_this_step": 0,
            "note": "含 E0 v2 (460,950) 與 ODL OGD v1 (20)",
        },
        {
            "step": "2_cloud_rights_filter_ogd_v1_only",
            "surviving_rows": valid_stock_rows,
            "surviving_symbols": 20 if valid_stock_rows > 0 else 0,
            "surviving_dates": len(valid_dates),
            "excluded_by_this_step": 460950,
            "note": "排除全數無雲端授權之 E0 v2 歷史列，僅剩 ODL OGD v1 11549/11755/11871",
        },
        {
            "step": "3_short_window_warmup_20d_filter",
            "surviving_rows": 0,
            "surviving_symbols": 0,
            "surviving_dates": 0,
            "excluded_by_this_step": valid_stock_rows,
            "note": "僅 1 個有效市場日 (2026-11-16)，不足最短 20 日特徵暖機",
        },
        {
            "step": "4_chronological_split_train20_purge20_test10",
            "surviving_rows": 0,
            "surviving_symbols": 0,
            "surviving_dates": 0,
            "excluded_by_this_step": 0,
            "note": "尚無可形成訓練＋20日 purge＋測試之交易日",
        },
        {
            "step": "5_t_plus_21_mature_labels",
            "surviving_rows": 0,
            "surviving_symbols": 0,
            "surviving_dates": 0,
            "excluded_by_this_step": 0,
            "note": "2026-11-16 對應 T+21 出場日尚未到期，且 09:05 IR0001 benchmark 未取得",
        },
    ]

    report = {
        "schema_version": "baldr.colab_minimal_real_bundle_inventory.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "short_window_spec": {
            "warmup_sessions": 20,
            "min_train_sessions": 20,
            "purge_sessions": 20,
            "min_test_sessions": 10,
            "label_tail_sessions": 21,
            "total_sessions_required": 91,
            "entry_exit_contract": "T+1 open -> T+21 open, gross excess over TAIEX TRI open proxy",
        },
        "odl_ogd_v1_captures": odl_details,
        "actual_cloud_usable_subset": {
            "symbols": 20 if valid_stock_rows > 0 else 0,
            "valid_market_dates": sorted(valid_dates),
            "stock_rows": valid_stock_rows,
            "mature_labels": 0,
            "colab_real_fold_executable_now": False,
        },
        "blocked_sources": blocked_sources,
        "filter_funnel": funnel,
    }
    out_path = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1/colab_minimal_real_bundle_inventory_v1.json")
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["actual_cloud_usable_subset"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
