from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.gate2_natural_operation_day_bundle import (
    build_natural_operation_day_bundle,
    write_natural_operation_day_bundle,
)
from runtime.console_encoding import configure_utf8_console


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only bind a completed scheduled decision-evidence receipt to its "
            "persisted event rows and create a Gate 2 natural-day bundle."
        )
    )
    parser.add_argument("--capture-receipt", required=True, type=Path)
    parser.add_argument("--source-db", required=True, type=Path)
    parser.add_argument("--authorized-root", required=True, action="append", type=Path)
    parser.add_argument(
        "--artifact-reference",
        action="append",
        default=[],
        metavar="ROLE=PATH",
        help="Attach another immutable receipt or artifact; repeat ROLE=PATH.",
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--json-output", action="store_true")
    return parser.parse_args()


def main() -> int:
    configure_utf8_console()
    args = parse_args()
    references: dict[str, Path] = {}
    for value in args.artifact_reference:
        role, separator, raw_path = value.partition("=")
        if not separator or not role.strip() or not raw_path.strip() or role in references:
            raise ValueError("--artifact-reference must contain unique ROLE=PATH values")
        references[role] = Path(raw_path)
    bundle = build_natural_operation_day_bundle(
        args.capture_receipt,
        args.source_db,
        authorized_roots=args.authorized_root,
        artifact_references=references,
    )
    output = write_natural_operation_day_bundle(bundle, args.output)
    if args.json_output:
        print(
            json.dumps(
                {
                    "output": str(output),
                    "decision_date": bundle["decision_date"],
                    "capture_run_id": bundle["natural_capture"]["capture_run_id"],
                    "event_count": bundle["natural_capture"]["evidence_event_count"],
                    "formal_evidence_credit_allowed": False,
                    "production_scheduler_allowed": False,
                },
                ensure_ascii=False,
                sort_keys=True,
            )
        )
    else:
        print(f"已建立唯讀自然操作日 bundle：{output}")
        print(
            f"決策日 {bundle['decision_date']}；事件 {bundle['natural_capture']['evidence_event_count']} 筆；"
            "formal evidence credit=false；scheduler=false"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
