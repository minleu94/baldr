"""以 create-only 報告執行真實資料候選包的唯讀驗證。"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
from pathlib import Path
import sys
from typing import Sequence


def _load_validator_module():
    """直接載入標準函式庫 validator，避免匯入 arena 模型套件。"""
    module_path = Path(__file__).resolve().parent / "baldr_arena" / "real_bundle_validation.py"
    spec = importlib.util.spec_from_file_location("_baldr_real_bundle_validation", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load real-bundle validator")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(str(left.resolve(strict=False))) == os.path.normcase(
        str(right.resolve(strict=False))
    )


def _create_report(report_path: Path, report: dict) -> None:
    if not report_path.parent.is_dir():
        raise OSError("report parent directory must already exist")
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(report_path, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        # A failed, newly created partial report is not removed automatically;
        # this keeps the CLI from deleting a path it did not create itself.
        raise


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Read-only validation of an explicit Baldr real-data bundle and manifest."
    )
    parser.add_argument("--bundle", required=True, help="input bundle JSON")
    parser.add_argument("--manifest", required=True, help="companion manifest JSON")
    parser.add_argument("--report", required=True, help="new validation report JSON path")
    args = parser.parse_args(argv)

    bundle_path = Path(args.bundle)
    manifest_path = Path(args.manifest)
    report_path = Path(args.report)
    if _same_path(report_path, bundle_path) or _same_path(report_path, manifest_path):
        print("error: report path must be separate from both input files", file=sys.stderr)
        return 1
    if report_path.exists():
        print("error: report path already exists; create-only mode will not overwrite it", file=sys.stderr)
        return 1

    try:
        validator = _load_validator_module()
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    try:
        report = validator.validate_real_bundle(bundle_path, manifest_path)
        _create_report(report_path, report)
    except (OSError, RuntimeError, validator.BundleInputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    counts = report["sample_counts"]
    print(
        json.dumps(
            {
                "validation_status": report["validation_status"],
                "report": str(report_path),
                "sample_counts": counts,
                "blocker_counts": report["blocker_counts"],
            },
            ensure_ascii=False,
        )
    )
    return 0 if report["validation_status"] == "VALIDATE_ONLY_PASS" else 2
if __name__ == "__main__":
    raise SystemExit(main())
