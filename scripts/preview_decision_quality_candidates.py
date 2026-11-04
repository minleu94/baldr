from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app_module.decision_quality_candidate_preview import build_decision_quality_candidate_preview
from runtime.console_encoding import configure_utf8_console


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only grouped preview of degraded/missing or warned evidence rows; "
            "does not create Decision Quality records or Action Items."
        )
    )
    parser.add_argument("--start-date", required=True)
    parser.add_argument("--end-date", required=True)
    parser.add_argument("--db-path", required=True, type=Path)
    parser.add_argument("--max-groups", type=int, default=10)
    parser.add_argument("--min-group-size", type=int, default=2)
    return parser.parse_args()


def main() -> int:
    configure_utf8_console()
    args = parse_args()
    preview = build_decision_quality_candidate_preview(
        args.db_path,
        start_date=args.start_date,
        end_date=args.end_date,
        max_groups=args.max_groups,
        min_group_size=args.min_group_size,
    )
    print(json.dumps(preview, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
