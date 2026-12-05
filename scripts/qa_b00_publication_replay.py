"""在全庫隔離快照重放同次日價證據發布。"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--fixture-root", type=Path, required=True)
    args = parser.parse_args()
    source = args.source_root.resolve(strict=True)
    fixture = args.fixture_root.resolve(strict=True)
    output = fixture / "output"
    output.mkdir(parents=True, exist_ok=True)
    receipt_path = source / "output/scheduled/data_update_quick/latest_status.json"
    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    if receipt.get("run_id") != "20261204-13964":
        raise ValueError("Quick 收據已更新，需固定原始收據後再執行")
    steps = {step["name"]: step["result"] for step in receipt["steps"]}
    twse = steps["update_twse_daily_prices"]["source_diagnostics"]
    tpex = steps["update_tpex_daily_prices"]["source_custody"]
    copied = []

    def copy_relative(source_root: Path, destination_root: Path, relative: str) -> None:
        path = Path(relative)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("來源路徑必須是根目錄內的相對路徑")
        target = destination_root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_root / path, target)
        copied.append(str(path))

    for diagnostics in (twse, tpex):
        for diagnostic in diagnostics:
            descriptor = diagnostic.get("row_projection_manifest")
            if not isinstance(descriptor, dict):
                continue
            relative = descriptor["relative_path"]
            copy_relative(source / "output", output, relative)
            manifest = json.loads((source / "output" / relative).read_text(encoding="utf-8"))
            for field in ("raw_response_relative_path", "custody_receipt_relative_path",
                          "observation_receipt_relative_path"):
                copy_relative(source / "output", output, manifest[field])
    for directory in ("daily_price", "daily_price_tpex"):
        for path in sorted((source / directory).glob("*.csv")):
            if "20261123" <= path.stem <= "20261204":
                copy_relative(source, fixture, f"{directory}/{path.name}")

    os.environ["DATA_ROOT"] = str(fixture)
    os.environ["OUTPUT_ROOT"] = str(output)
    from data_module.config import TWStockConfig
    from app_module.update_service import UpdateService
    from data_module import twse_daily_price_publication as twse_pub
    from data_module import tpex_daily_price_publication as tpex_pub

    config = TWStockConfig(data_root=fixture, output_root=output)
    service = UpdateService(config)
    started = time.perf_counter()
    frame = service._load_daily_price_files_for_sqlite("2026-11-23", "2026-12-04")
    print(json.dumps({"phase": "input", "frame_rows": len(frame),
                      "seconds": time.perf_counter() - started, "copied": copied}, ensure_ascii=False), flush=True)
    if len(frame) != 19728:
        raise ValueError("重建的合併列數與原 run 不一致")
    for name, publisher, diagnostics in (("twse", twse_pub, twse), ("tpex", tpex_pub, tpex)):
        started = time.perf_counter()
        result = publisher.publish_sqlite_row_evidence(
            output_root=output, data_root=fixture, database_path=config.db_file,
            source_diagnostics=diagnostics, merged_frame=frame,
            written_at=datetime(2026, 12, 4, 13, 0, tzinfo=timezone.utc),
        )
        print(json.dumps({"phase": name, "seconds": time.perf_counter() - started,
                          "result": result}, ensure_ascii=False), flush=True)
        if result.get("status") != "captured":
            raise ValueError(f"{name} 未能發布隔離證據")


if __name__ == "__main__":
    main()
