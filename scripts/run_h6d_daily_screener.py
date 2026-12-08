"""執行 H6d 每日選股器（動態流動性 Top 200＋多頭回檔＋品質動能＋因果月營收＋大盤季線降倉）。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.h6d_daily_screener_service import H6dDailyScreenerService, H6dScreenerConfig
from data_module.config import TWStockConfig


def _atomic_write_json(target: Path, payload: dict[str, object]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(f".{target.name}.{uuid4().hex[:8]}.tmp")
    body = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    try:
        with tmp_path.open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp_path, target)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="H6d 每日選股器（唯讀資料庫）")
    parser.add_argument("--data-root", default=None, help="覆蓋資料根目錄（預設依 TWStockConfig）")
    parser.add_argument("--output-root", default=None, help="覆蓋輸出根目錄（預設依 TWStockConfig）")
    parser.add_argument("--date", default=None, help="指定決策日期（YYYY-MM-DD 或 YYYYMMDD），預設最新交易日")
    parser.add_argument("--top-k", type=int, default=3, help="每日最多輸出候選檔數（預設 3）")
    parser.add_argument("--liquidity-top-n", type=int, default=200, help="動態流動性母體上限（預設 200）")
    parser.add_argument(
        "--save",
        action="store_true",
        help="保存不可變 JSON 快照與 latest_status.json 至 <output_root>/scheduled/h6d_daily_screener/",
    )
    parser.add_argument("--json", action="store_true", help="僅輸出 JSON（不印文字摘要）")
    args = parser.parse_args(argv)

    cfg = TWStockConfig(data_root=args.data_root) if args.data_root else TWStockConfig()
    output_root = Path(args.output_root) if args.output_root else cfg.output_root
    db_path = cfg.data_dir / "sqlite" / "twstock.db"
    service = H6dDailyScreenerService(
        db_path=db_path,
        config=H6dScreenerConfig(
            liquidity_top_n=args.liquidity_top_n,
            top_k=args.top_k,
        ),
    )
    report = service.screen(decision_date=args.date)

    saved_path: Path | None = None
    latest_status_path: Path | None = None
    if args.save:
        base_dir = output_root / "scheduled" / "h6d_daily_screener"
        snapshots_dir = base_dir / "snapshots"
        snapshots_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        saved_path = snapshots_dir / f"h6d_{report['decision_date']}_{stamp}_{uuid4().hex[:8]}.json"
        body = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with saved_path.open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        report["saved_snapshot_path"] = str(saved_path)
        latest_status_path = base_dir / "latest_status.json"
        latest_payload: dict[str, object] = {
            "schema_version": report["schema_version"],
            "status": "completed",
            "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "decision_date": report["decision_date"],
            "strategy_id": report["strategy_id"],
            "strategy_version": report["strategy_version"],
            "regime": report["regime"],
            "universe_evaluated_count": report["universe_evaluated_count"],
            "passed_before_top_k_count": report["passed_before_top_k_count"],
            "selected_count": report["selected_count"],
            "candidates": report["candidates"],
            "saved_snapshot_path": str(saved_path),
            "formal_pit_claimed": report["formal_pit_claimed"],
        }
        _atomic_write_json(latest_status_path, latest_payload)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    reg = report["regime"]
    print(f"=== H6d 每日選股結果（決策日：{report['decision_date']}）===")
    print(
        f"大盤狀態：{reg['regime']}（TAIEX={reg.get('taiex_close')} vs MA60={reg.get('taiex_ma60')}）"
        f"｜建議槽位上限：{reg['recommended_max_slots']} 檔（{reg['exposure_ratio_pct']}%）"
    )
    print(
        f"母體：{report['universe_evaluated_count']} 檔（動態流動性 Top {args.liquidity_top_n}，排除 ETF）"
        f"｜條件通過：{report['passed_before_top_k_count']} 檔｜入選 Top {args.top_k}：{report['selected_count']} 檔"
    )
    if not report["candidates"]:
        print("（當日無符合 H6d 全部條件之標的）")
    else:
        for item in report["candidates"]:
            print(
                f"  #{item['rank']} {item['stock_code']} {item['stock_name']} "
                f"| 收盤={item['close']} ({item['daily_pct_change_pct']}%) "
                f"| 60日動能={item['mom_60_pct']}% | ATR%={item['atr_pct']}% "
                f"| 品質動能={item['quality_momentum']} "
                f"| 營收YoY={item['revenue_yoy_pct']}% ({item['revenue_period']})"
            )
    if saved_path is not None:
        print(f"已保存快照：{saved_path}")
    if latest_status_path is not None:
        print(f"已更新狀態：{latest_status_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
