"""只在本任務隔離目錄進行 Gate 7 H20 受控取證演練。"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data_module.gate7_shadow_adapter import (
    REPO, TAIPEI_TIMEZONE, capture_batch, stop_activation, witness_preopen,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--batch", type=Path)
    mode.add_argument("--check-plan", type=Path)
    mode.add_argument("--stop-activation", help="停止指定隔離版本 sha256:<hex>")
    mode.add_argument("--preopen-publication-root", type=Path)
    parser.add_argument("--sha256", help="獨立核准的 sha256:<hex>")
    args = parser.parse_args()
    root = (REPO / "output/tasks").resolve(strict=True)
    sandbox = root / "gate7-closure-20261218"
    if sandbox.resolve(strict=True) != sandbox:
        raise ValueError("unexpected sandbox link")
    if args.check_plan:
        from scripts.gate7_route_b import inspect, cold_load
        report = inspect(args.check_plan, now=datetime.now(TAIPEI_TIMEZONE))
        cold_load()
        print(json.dumps(dict(report, frozen_model_loaded=True, observation_written=False)))
    elif args.stop_activation:
        print(stop_activation(sandbox, args.stop_activation))
    elif args.preopen_publication_root:
        print(witness_preopen(args.preopen_publication_root, sandbox))
    elif args.sha256:
        print(capture_batch(args.batch, args.sha256, sandbox, now=datetime.now(TAIPEI_TIMEZONE)))
    else:
        parser.error("--batch requires --sha256")


if __name__ == "__main__":
    main()
