"""驗證共用受控 Python 驗證執行器 `scripts/run_bounded_qa.py` 的參數解析與執行收據。"""

from __future__ import annotations

import json
from pathlib import Path

from scripts import run_bounded_qa


def test_parse_case_spec_splits_name_timeout_and_args() -> None:
    name, args, timeout = run_bounded_qa._parse_case_spec(
        "compile::60::-m py_compile scripts/run_bounded_qa.py"
    )
    assert name == "compile"
    assert timeout == 60
    assert args == ["-m", "py_compile", "scripts/run_bounded_qa.py"]


def test_run_bounded_qa_main_writes_summary_and_drains_cleanly(tmp_path: Path) -> None:
    out_dir = tmp_path / "bounded_out"
    lock_file = tmp_path / "custom.lock"
    rc = run_bounded_qa.main(
        [
            "--output-dir",
            str(out_dir),
            "--lock-path",
            str(lock_file),
            "--compile",
            "scripts/run_bounded_qa.py",
        ]
    )
    assert rc == 0
    summary_path = out_dir / "summary.json"
    assert summary_path.exists()
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["schema_version"] == "baldr-owned-python-validation.v1"
    assert len(summary["results"]) == 1
    res = summary["results"][0]
    assert res["name"] == "compile"
    assert res["status"] == "pass"
    assert res["return_code"] == 0
    assert res["active_processes_before_close"] == 0
    assert res["process_tree_closed"] is True
