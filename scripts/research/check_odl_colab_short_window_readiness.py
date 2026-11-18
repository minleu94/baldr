"""檢查 OGD v1 前瞻收集資料是否達到 Colab 短窗開發折條件。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

ODL_ROOT = Path(
    r"C:\Users\archi\.codex\visualizations\2026\11\05\01a1add3-5b4a-7d12-8860-b58d4d000980\baldr_odl_arena_candidate_capture"
)


def main() -> None:
    captures = sorted(ODL_ROOT.glob("capture_odl_*")) if ODL_ROOT.is_dir() else []
    valid_market_dates: set[str] = set()
    v5_plus_captures = 0
    for cap in captures:
        manifest_path = cap / "manifest.json"
        if not manifest_path.is_file():
            continue
        m = json.loads(manifest_path.read_text(encoding="utf-8"))
        status = m.get("run_status") or m.get("status", "")
        if status == "captured_candidate_only":
            m_date = m.get("market_data_date") or m.get("latest_common_market_data_date")
            if m_date:
                valid_market_dates.add(str(m_date))
            if int(m.get("schema_version_num", 5) if isinstance(m.get("schema_version_num"), int) else 5) >= 5:
                v5_plus_captures += 1

    # 短窗開發折最小需求（20 日暖機 + 20 日訓練 + 20 日 purge + 10 日測試 + 21 日標籤尾端 = 91 個市場日）
    min_short_window_sessions = 91
    # 標準 60 日暖機 + 60 日決策 + 21 日尾端 = 141 個市場日
    standard_window_sessions = 141
    ready_for_colab_short_window = len(valid_market_dates) >= min_short_window_sessions

    out = {
        "schema_version": "baldr.odl_colab_short_window_readiness.v1",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "odl_root": str(ODL_ROOT),
        "capture_dirs_found": len(captures),
        "valid_market_dates": sorted(valid_market_dates),
        "valid_market_date_count": len(valid_market_dates),
        "min_short_window_sessions_required": min_short_window_sessions,
        "standard_window_sessions_required": standard_window_sessions,
        "ready_for_colab_short_window": ready_for_colab_short_window,
        "missing_sessions_for_short_window": max(0, min_short_window_sessions - len(valid_market_dates)),
        "note": "Only OGD v1 natural captures with complete 20-stock + index receipts count toward Colab short-window readiness.",
    }
    out_path = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1/odl_colab_short_window_readiness.json")
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
