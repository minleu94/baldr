"""生成 Baldr 離線競技場合成示範資料包並輸出為 JSON。"""

from __future__ import annotations

import argparse
from pathlib import Path

from baldr_arena.arena_offline_skeleton import (
    generate_synthetic_arena_dataset,
    serialize_bundle_to_json,
    validate_synthetic_bundle,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic arena dataset bundle")
    parser.add_argument(
        "--output",
        "-o",
        type=str,
        default="data/synthetic_demo_bundle.json",
        help="Target output path for the synthetic bundle JSON",
    )
    parser.add_argument(
        "--symbols",
        nargs="+",
        default=["SYN001", "SYN002", "SYN003", "SYN004", "SYN005", "SYN006", "SYN007", "SYN008"],
        help="List of synthetic symbols matching SYN000..SYN999",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=120,
        help="Number of trading days (must be > 21)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random generator seed for reproducible hash seal",
    )
    args = parser.parse_args()

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Generating synthetic dataset: {len(args.symbols)} symbols, {args.days} trading days, seed={args.seed}...")
    bundle = generate_synthetic_arena_dataset(
        symbols=tuple(args.symbols),
        start_date="2024-01-02",
        trading_day_count=args.days,
        seed=args.seed,
    )
    validate_synthetic_bundle(bundle)
    print(f"Synthetic manifest hash: {bundle.synthetic_manifest_hash}")
    print(f"Decisions: {len(bundle.decisions)}, Features: {len(bundle.features)}, Labels: {len(bundle.labels)}")

    json_text = serialize_bundle_to_json(bundle)
    out_path.write_text(json_text, encoding="utf-8")
    print(f"Saved synthetic bundle to: {out_path.resolve()} ({len(json_text):,} bytes)")


if __name__ == "__main__":
    main()
