from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.gate2_operation_day_package import (
    build_operation_day_runbook_package,
    write_operation_day_runbook_package,
)
from runtime.console_encoding import configure_utf8_console


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Verify one natural Gate 2 operation-day bundle and emit a read-only "
            "Runbook evidence inventory with explicit gaps."
        )
    )
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--authorized-bundle-root", required=True, type=Path)
    parser.add_argument(
        "--authorized-reference-root",
        required=True,
        action="append",
        type=Path,
        help="Allowed root for files referenced by the bundle; repeat for each root.",
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument(
        "--cross-cutting-artifact",
        action="append",
        default=[],
        metavar="ROLE=PATH",
        help="Attach verified shared smoke/recovery or paired Action Item lifecycle receipts without calling them day-specific.",
    )
    parser.add_argument("--json-output", action="store_true")
    return parser.parse_args()


def main() -> int:
    configure_utf8_console()
    args = parse_args()
    cross_cutting: dict[str, str] = {}
    for value in args.cross_cutting_artifact:
        role, separator, path = value.partition("=")
        if not separator or not role or not path or role in cross_cutting:
            raise ValueError("--cross-cutting-artifact must be unique ROLE=PATH values")
        cross_cutting[role] = path
    package = build_operation_day_runbook_package(
        args.bundle,
        authorized_bundle_root=args.authorized_bundle_root,
        authorized_reference_roots=args.authorized_reference_root,
        cross_cutting_artifacts=cross_cutting,
    )
    output = write_operation_day_runbook_package(package, args.output)
    if args.json_output:
        print(json.dumps({"output": str(output), "package_status": package["package_status"]}, ensure_ascii=False))
    else:
        print(f"已建立唯讀操作日包：{output}")
        print(f"狀態：{package['package_status']}；Gate credit=false；scheduler=false")
        for item in package["runbook_evidence_inventory"]:
            print(f"- {item['item_id']}: {item['status']} — {item['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
