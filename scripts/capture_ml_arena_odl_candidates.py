"""收集官方 TWSE ODL 的本機 ML 競技場候選收據。"""

from __future__ import annotations

import argparse
import datetime as dt
import json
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
        "--preflight",
        action="store_true",
        help="只檢查輸出位置與官方資料／行事曆端點連線；不保存來源資料。",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_arguments(argv)
    try:
        if args.preflight:
            report = run_preflight(args.output_root)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return 0 if report["passed"] and report["output_root_writable_candidate"] else 3

        source_date = dt.datetime.now(TAIPEI).date()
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
