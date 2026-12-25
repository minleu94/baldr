"""驗證唯讀大型單檔行數棘輪治理工具。"""

from __future__ import annotations

import json
from pathlib import Path

from scripts.check_file_size_ratchet import (
    count_file_lines,
    evaluate_ratchet,
    main,
)


def test_count_file_lines_includes_blank_lines(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text("a = 1\n\nb = 2\n\nc = 3\n", encoding="utf-8")
    assert count_file_lines(sample) == 5


def test_evaluate_ratchet_detects_reduced_unchanged_regressed_and_missing(
    tmp_path: Path,
) -> None:
    (tmp_path / "ui_qt").mkdir()
    (tmp_path / "ui_qt" / "reduced.py").write_text("x = 1\n" * 8, encoding="utf-8")
    (tmp_path / "ui_qt" / "unchanged.py").write_text("x = 1\n" * 10, encoding="utf-8")
    (tmp_path / "ui_qt" / "regressed.py").write_text("x = 1\n" * 13, encoding="utf-8")

    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "baseline_commit": "abc1234",
                "tracked_files": {
                    "ui_qt/reduced.py": {"max_lines": 10},
                    "ui_qt/unchanged.py": {"max_lines": 10},
                    "ui_qt/regressed.py": {"max_lines": 10},
                    "ui_qt/missing.py": {"max_lines": 10},
                },
            }
        ),
        encoding="utf-8",
    )
    baseline_before = baseline.read_text(encoding="utf-8")

    report = evaluate_ratchet(tmp_path, baseline, top_n=2)
    assert report.reduced_count == 1
    assert report.unchanged_count == 1
    assert report.regressed_count == 1
    assert report.missing_count == 1
    assert report.has_violations is True
    assert [path for path, _ in report.top_files] == [
        "ui_qt/regressed.py",
        "ui_qt/unchanged.py",
    ]
    # 確認純唯讀：基準檔不被改寫
    assert baseline.read_text(encoding="utf-8") == baseline_before


def test_cli_readonly_default_vs_strict_mode(tmp_path: Path, capsys) -> None:
    (tmp_path / "ui_qt").mkdir()
    (tmp_path / "ui_qt" / "big.py").write_text("x = 1\n" * 12, encoding="utf-8")
    baseline = tmp_path / "baseline.json"
    baseline.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "baseline_commit": "abc1234",
                "tracked_files": {"ui_qt/big.py": {"max_lines": 10}},
            }
        ),
        encoding="utf-8",
    )

    rc_readonly = main(
        ["--repo-root", str(tmp_path), "--baseline", str(baseline), "--json"]
    )
    assert rc_readonly == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["regressed_count"] == 1
    assert payload["has_violations"] is True

    rc_strict = main(
        ["--repo-root", str(tmp_path), "--baseline", str(baseline), "--strict"]
    )
    assert rc_strict == 1


def test_repo_ratchet_baseline_currently_passes_strict() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    rc = main(["--repo-root", str(repo_root), "--strict"])
    assert rc == 0
