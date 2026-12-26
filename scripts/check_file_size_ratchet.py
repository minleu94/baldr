"""唯讀大型單檔行數棘輪治理工具。

以 Python ``splitlines()`` 精確計算每個追蹤檔案的實際行數（包含空行，與 Git 一致），
比對 ``config/file_size_ratchet_baseline.json`` 所記錄的 ``max_lines`` 基準，
提供純唯讀報表與 JSON 摘要。

預設永遠為唯讀模式（不修改任何基準檔、不阻擋正常開發）；
只有指定 ``--strict`` 時，回漲、追蹤檔消失或新增超限檔才回傳退出碼 1。
預設以 HEAD 比對工作樹。分支審查請用 --base-ref 指定分叉點。
改名視為舊路徑消失及新路徑加入，未追蹤的新檔也納入掃描。
"""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Sequence


DEFAULT_BASELINE_REL = Path("config") / "file_size_ratchet_baseline.json"
DEFAULT_SCAN_PACKAGES = ("ui_qt",)


@dataclass(frozen=True)
class RatchetEntryResult:
    """單一追蹤檔案的棘輪量測結果。"""

    path: str
    baseline_max_lines: int
    current_lines: int | None
    delta: int | None
    status: str  # "reduced" | "unchanged" | "regressed" | "missing"
    note: str = ""


@dataclass(frozen=True)
class RatchetReport:
    """整體棘輪檢查的唯讀摘要。"""

    baseline_path: str
    baseline_commit: str
    tracked_count: int
    reduced_count: int
    unchanged_count: int
    regressed_count: int
    missing_count: int
    total_baseline_lines: int
    total_current_lines: int
    total_delta: int
    entries: tuple[RatchetEntryResult, ...]
    top_files: tuple[tuple[str, int], ...] = ()
    comparison_ref: str = ""
    new_large_files: tuple[tuple[str, int], ...] = ()

    @property
    def has_violations(self) -> bool:
        return bool(self.regressed_count or self.missing_count or self.new_large_files)


def count_file_lines(path: Path) -> int:
    """以 UTF-8 splitlines() 精確計算檔案行數（含空行，與 Git 行數一致）。"""

    return len(path.read_text(encoding="utf-8").splitlines())


def load_ratchet_baseline(baseline_path: Path) -> dict[str, Any]:
    """讀取並基本驗證基準 JSON。"""

    raw = json.loads(baseline_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("tracked_files"), dict):
        raise ValueError(f"無效的棘輪基準檔格式：{baseline_path}")
    return raw


def scan_top_python_files(
    repo_root: Path,
    *,
    packages: Sequence[str] = DEFAULT_SCAN_PACKAGES,
    limit: int = 10,
) -> tuple[tuple[str, int], ...]:
    """唯讀掃描指定套件內行數最多的前 N 個 Python 檔。"""

    if limit <= 0:
        return ()
    rows: list[tuple[int, str]] = []
    for pkg in packages:
        pkg_root = repo_root / pkg
        if not pkg_root.exists():
            continue
        for file_path in pkg_root.rglob("*.py"):
            if "__pycache__" in file_path.parts:
                continue
            rel = file_path.relative_to(repo_root).as_posix()
            rows.append((count_file_lines(file_path), rel))
    rows.sort(key=lambda item: (-item[0], item[1]))
    return tuple((rel, lines) for lines, rel in rows[:limit])


def _git(root: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(root), *args], encoding="utf-8"
    )


def evaluate_ratchet(
    repo_root: Path,
    baseline_path: Path,
    *,
    top_n: int = 0,
    scan_packages: Sequence[str] = DEFAULT_SCAN_PACKAGES,
    base_ref: str | None = None,
    new_file_limit: int = 1000,
) -> RatchetReport:
    """純唯讀執行行數棘輪比對，絕不修改任何檔案。"""

    payload = load_ratchet_baseline(baseline_path)
    tracked_files: dict[str, Any] = payload["tracked_files"]
    baseline_commit = str(payload.get("baseline_commit", ""))
    # 以選定版本的實際行數收緊舊上限。無 Git 的匯出目錄只能比對靜態基準。
    revision = ""
    existing: set[str] = set()
    if base_ref or (repo_root / ".git").exists():
        revision = _git(repo_root, "rev-parse", "--verify", "--end-of-options",
                        (base_ref or "HEAD") + "^{commit}").strip()
        existing = set(_git(repo_root, "ls-tree", "-rz", "--name-only", revision).split("\0"))
        # 防止同一份變更移除基準項目後，再透過改名繞過檢查。
        if baseline_path.is_relative_to(repo_root):
            rel = baseline_path.relative_to(repo_root).as_posix()
            if rel in existing:
                old = json.loads(_git(repo_root, "show", f"{revision}:{rel}"))["tracked_files"]
                tracked_files = {**old, **tracked_files}
    if new_file_limit < 1:
        raise ValueError("新檔上限必須為正整數")
    new_large = []
    for package in scan_packages:
        for path in (repo_root / package).rglob("*.py"):
            rel = path.relative_to(repo_root).as_posix()
            if rel in existing or "__pycache__" in path.parts or not path.is_file():
                continue
            if not revision and rel in tracked_files:
                continue
            size = count_file_lines(path)
            if size > new_file_limit:
                new_large.append((rel, size))

    entries: list[RatchetEntryResult] = []
    reduced = unchanged = regressed = missing = 0
    total_baseline = 0
    total_current = 0

    for rel_path, meta in tracked_files.items():
        max_lines = int(meta["max_lines"]) if isinstance(meta, dict) else int(meta)
        if rel_path in existing:
            previous = _git(repo_root, "show", f"{revision}:{rel_path}")
            max_lines = min(max_lines, len(previous.splitlines()))
        note = str(meta.get("note", "")) if isinstance(meta, dict) else ""
        total_baseline += max_lines
        target = repo_root / rel_path
        if not target.is_file():
            missing += 1
            entries.append(
                RatchetEntryResult(
                    path=rel_path,
                    baseline_max_lines=max_lines,
                    current_lines=None,
                    delta=None,
                    status="missing",
                    note=note,
                )
            )
            continue
        current = count_file_lines(target)
        total_current += current
        delta = current - max_lines
        if delta < 0:
            status = "reduced"
            reduced += 1
        elif delta == 0:
            status = "unchanged"
            unchanged += 1
        else:
            status = "regressed"
            regressed += 1
        entries.append(
            RatchetEntryResult(
                path=rel_path,
                baseline_max_lines=max_lines,
                current_lines=current,
                delta=delta,
                status=status,
                note=note,
            )
        )

    entries.sort(
        key=lambda item: (
            0 if item.status == "regressed" else 1 if item.status == "missing" else 2,
            -(item.current_lines or 0),
            item.path,
        )
    )
    top_files = (
        scan_top_python_files(repo_root, packages=scan_packages, limit=top_n)
        if top_n > 0
        else ()
    )
    return RatchetReport(
        baseline_path=baseline_path.as_posix(),
        baseline_commit=baseline_commit,
        tracked_count=len(entries),
        reduced_count=reduced,
        unchanged_count=unchanged,
        regressed_count=regressed,
        missing_count=missing,
        total_baseline_lines=total_baseline,
        total_current_lines=total_current,
        total_delta=total_current - total_baseline,
        entries=tuple(entries),
        top_files=top_files,
        comparison_ref=revision,
        new_large_files=tuple(sorted(new_large)),
    )


def format_text_report(report: RatchetReport) -> str:
    """格式化人類可讀的繁體中文棘輪報表。"""

    lines: list[str] = [
        f"行數棘輪唯讀報表（基準 commit: {report.baseline_commit or 'unknown'}）",
        f"追蹤檔案: {report.tracked_count}｜縮減: {report.reduced_count}｜持平: {report.unchanged_count}｜超標: {report.regressed_count}｜遺失: {report.missing_count}",
        f"追蹤總行數: {report.total_baseline_lines:,} -> {report.total_current_lines:,}（淨變動 {report.total_delta:+,} 行）",
        "",
        f"{'狀態':<10} {'基準':>8} {'目前':>8} {'變動':>8}  檔案",
        "-" * 78,
    ]
    status_label = {
        "reduced": "REDUCED",
        "unchanged": "OK",
        "regressed": "EXCEEDED",
        "missing": "MISSING",
    }
    for entry in report.entries:
        cur_str = f"{entry.current_lines:,}" if entry.current_lines is not None else "N/A"
        delta_str = f"{entry.delta:+,}" if entry.delta is not None else "N/A"
        lines.append(
            f"{status_label[entry.status]:<10} {entry.baseline_max_lines:>8,} {cur_str:>8} {delta_str:>8}  {entry.path}"
        )
    lines.append(f"比對版本：{report.comparison_ref or '僅靜態基準'}")
    for path, size in report.new_large_files:
        lines.append(f"NEW LARGE {size:,}  {path}")
    if report.top_files:
        lines.append("")
        lines.append(f"掃描前 {len(report.top_files)} 大單檔：")
        for rel_path, count in report.top_files:
            lines.append(f"  {count:>7,}  {rel_path}")
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="唯讀檢查大型 Python 單檔行數棘輪（只量測，不修改檔案）。"
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="專案根目錄（預設為此腳本上層目錄）。",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        default=None,
        help="棘輪基準 JSON 路徑（預設為 <repo-root>/config/file_size_ratchet_baseline.json）。",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=0,
        help="額外列出指定套件內前 N 大 Python 檔（預設 0 不掃描）。",
    )
    parser.add_argument(
        "--packages",
        nargs="+",
        default=list(DEFAULT_SCAN_PACKAGES),
        help="掃描新檔與 --top 的套件目錄（預設 ui_qt）。",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="改以 JSON 格式輸出結果。",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="回漲、追蹤檔消失或新增超限檔時回傳退出碼 1，預設只警示。",
    )
    parser.add_argument("--base-ref", help="比對的 Git 版本，預設 HEAD。審查分支時指定分叉點。")
    parser.add_argument("--new-file-limit", type=int, default=1000,
                        help="新增或改名 Python 檔的行數上限，預設 1000")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    repo_root = args.repo_root.resolve()
    baseline_path = (
        args.baseline.resolve()
        if args.baseline is not None
        else (repo_root / DEFAULT_BASELINE_REL).resolve()
    )
    report = evaluate_ratchet(
        repo_root,
        baseline_path,
        top_n=args.top,
        scan_packages=args.packages,
        base_ref=args.base_ref,
        new_file_limit=args.new_file_limit,
    )
    if args.json:
        payload = asdict(report)
        payload["has_violations"] = report.has_violations
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(format_text_report(report))
    if args.strict and report.has_violations:
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
