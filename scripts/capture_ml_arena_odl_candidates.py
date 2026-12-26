"""收集官方 TWSE ODL 的本機 ML 競技場候選收據。"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from data_module.ml_arena_odl_capture import (  # noqa: E402
    DEFAULT_OUTPUT_ROOT,
    TAIPEI,
    CaptureError,
    SessionClosedError,
    capture_candidate,
    run_preflight,
)


def parse_arguments(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="收集固定 20 檔官方 TWSE ODL 候選資料；永遠不產生合格訓練標籤。",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--output-root", type=Path, default=DEFAULT_OUTPUT_ROOT)
    parser.add_argument(
        "--retry-tri-json-once",
        action="store_true",
        help="僅在總報酬來源 HTTP 200 但 JSON 無法解析時，保留原收據並另開一次完整收集。",
    )
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="只檢查輸出位置與官方資料／行事曆端點連線；不保存來源資料。",
    )
    return parser.parse_args(argv)


def _retryable_tri_decode(run_dir: Path, manifest: dict[str, object], source_date: dt.date) -> bool:
    """只對可確認的單一 TRI 解析失敗重試，不合併兩次資料。"""

    if (
        manifest.get("source_date") != source_date.isoformat()
        or manifest.get("candidate_only") is not True
        or manifest.get("run_status") != "captured_degraded_candidate_only"
    ):
        return False
    path = run_dir / "source_receipts.json"
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 512 * 1024:
            return False
        receipts = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    if not isinstance(receipts, list) or len(receipts) != 6:
        return False
    if any(not isinstance(item, dict) or not isinstance(item.get("dataset_id"), str) for item in receipts):
        return False
    by_id = {item.get("dataset_id"): item for item in receipts}
    if len(by_id) != 6 or set(by_id) != {"11761", "11549", "11755", "11871", "89748", "11677"}:
        return False
    tri = by_id["11871"]
    response_hash = tri.get("response_sha256")
    if (
        tri.get("status") != "failed"
        or tri.get("http_status") != 200
        or tri.get("error_class") != "JSONDecodeError"
        or type(tri.get("response_bytes")) is not int
        or tri["response_bytes"] <= 0
        or not isinstance(response_hash, str)
        or re.fullmatch(r"[0-9a-f]{64}", response_hash) is None
    ):
        return False
    return all(
        item.get("status") == "received"
        and item.get("schema_status") in (
            {"valid"} if dataset_id in {"11761", "11549", "11755"} else {"valid", "no_sample_rows"}
        )
        for dataset_id, item in by_id.items()
        if dataset_id != "11871"
    )


def main(argv: list[str] | None = None) -> int:
    # 無視窗排程會把輸出導向檔案，Windows 預設 cp1252 無法記錄中文。
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    args = parse_arguments(argv)
    try:
        if args.preflight:
            report = run_preflight(args.output_root)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["passed"] and report["output_root_writable_candidate"] else 3

        source_date = dt.datetime.now(TAIPEI).date()
        run_dir, manifest = capture_candidate(source_date, args.output_root)
        if (
            args.retry_tri_json_once
            and _retryable_tri_decode(run_dir, manifest, source_date)
            and dt.datetime.now(TAIPEI).date() == source_date
        ):
            manifest_path = run_dir / "manifest.json"
            receipt_path = run_dir / "source_receipts.json"
            print(json.dumps({
                "event": "retry_after_tri_json_decode",
                "first_run_dir": str(run_dir),
                "first_manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
                "first_source_receipts_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
                "retry_policy": "one_new_complete_capture_same_taipei_date",
            }, ensure_ascii=False), flush=True)
            run_dir, manifest = capture_candidate(source_date, args.output_root)
        print(json.dumps({
            "run_dir": str(run_dir),
            "source_date": source_date.isoformat(),
            "run_status": manifest["run_status"],
            "candidate_only": manifest["candidate_only"],
            "feature_eligible": manifest["feature_eligible"],
            "label_eligible": manifest["label_eligible"],
            "training_eligible": manifest["training_eligible"],
            "source_errors": manifest["source_errors"],
        }, ensure_ascii=False, indent=2))
        return 0 if manifest["run_status"] == "captured_candidate_only" else 3
    except SessionClosedError as exc:
        print(f"skip: {exc}")
        return 0
    except CaptureError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # noqa: BLE001 - CLI 只輸出錯誤類別，避免洩漏回應內容。
        print(f"error: capture failed ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
