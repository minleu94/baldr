"""驗證唯讀大型單檔行數棘輪治理工具。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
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


def test_repo_ratchet_is_advisory_by_default() -> None:
    repo_root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        [sys.executable, str(repo_root / "scripts/check_file_size_ratchet.py")],
        env=dict(os.environ, PYTHONIOENCODING="cp1252"),
        capture_output=True, check=True,
    )
    assert "唯讀報表" in result.stdout.decode("utf-8")


def test_regrowth_new_and_renamed_files(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", *args], cwd=tmp_path, check=True)

    git("init", "-q")
    package = tmp_path / "ui_qt"
    package.mkdir()
    known = package / "known.py"
    known.write_text("x\n" * 500, encoding="utf-8")
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"tracked_files": {"ui_qt/known.py": 1000}}), encoding="utf-8")
    git("add", "ui_qt", "baseline.json")
    git("-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
        "commit", "-qm", "fixture")
    known.write_text("x\n" * 900, encoding="utf-8")
    (package / "new.py").write_text("y\n" * 1500, encoding="utf-8")
    report = evaluate_ratchet(tmp_path, baseline)
    assert report.entries[0].delta == 400
    assert report.new_large_files == (("ui_qt/new.py", 1500),)
    known.rename(package / "renamed.py")
    baseline.write_text('{"tracked_files": {}}', encoding="utf-8")
    assert evaluate_ratchet(tmp_path, baseline).missing_count == 1
    assert main(["--repo-root", str(tmp_path), "--baseline", str(baseline), "--strict"]) == 1
