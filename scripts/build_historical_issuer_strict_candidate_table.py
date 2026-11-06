"""將既有名錄試算轉成保守狀態標記的隔離候選表。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Sequence


_REQUIRED_COLUMNS = {
    "cutoff_date",
    "market",
    "code",
    "candidate_status",
    "membership_reason",
    "listing_date_from_current_roster",
    "termination_on_or_before_cutoff",
    "earliest_termination_after_cutoff",
    "formal_database_eligible",
    "pit_eligible",
    "ml_eligible",
    "actual_tradability_verified",
}
_ADDED_COLUMNS = ("strict_candidate_status", "strict_membership_reason")
_ALLOWED_ORIGINAL_STATUSES = {"candidate", "excluded", "unknown"}
_APPROVED_INPUT_RELATIVE = Path(
    "output/historical_issuer_denominator_research/2024-Q2-pilot/"
    "20261106T064007121Z-6e018d97/candidate_listing_status_rows_2024-06-30.csv"
)
_APPROVED_INPUT_SHA256 = "1c35e14ecedac7d783a1db8031a244ce0656576915e55dcd926bab7116837b33"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_boolean(value: str, column: str) -> bool:
    normalized = value.strip().casefold()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError(f"{column} 必須明確為 True 或 False，收到 {value!r}")


def _resolve_input_path(raw: Path, repo_root: Path) -> Path:
    """只接受本次核准原件的實體路徑。"""
    expected = (repo_root / _APPROVED_INPUT_RELATIVE).resolve(strict=True)
    supplied = raw.resolve(strict=True)
    if os.path.normcase(str(supplied)) != os.path.normcase(str(expected)):
        raise ValueError("輸入必須是核准的 2024-Q2 原候選 CSV")
    return supplied


def _resolve_output_path(raw: str, repo_root: Path) -> Path:
    """只允許在已核准的隔離試點子目錄建立新產物。"""
    candidate = Path(os.path.abspath(Path(raw) if Path(raw).is_absolute() else repo_root / raw))
    allowed_root = Path(
        os.path.abspath(
            repo_root
            / "output/historical_issuer_denominator_research/2024-Q2-pilot/strict-runs"
        )
    )
    try:
        relative = candidate.relative_to(allowed_root)
    except ValueError as exc:
        raise ValueError("輸出目錄必須位於核准的 2024-Q2-pilot/strict-runs 子目錄") from exc
    if len(relative.parts) != 1 or relative.parts[0] in {".", ".."}:
        raise ValueError("輸出目錄必須是 strict-runs 底下的新 run 子目錄")

    pilot_lexical = repo_root / "output/historical_issuer_denominator_research/2024-Q2-pilot"
    try:
        expected_physical_root = pilot_lexical.resolve(strict=True) / "strict-runs"
        allowed_physical_root = allowed_root.resolve(strict=False)
        output_parent_physical = candidate.parent.resolve(strict=False)
    except OSError as exc:
        raise ValueError("無法解析核准 pilot 的實際輸出位置") from exc
    expected_normalized = os.path.normcase(str(expected_physical_root))
    if os.path.normcase(str(allowed_physical_root)) != expected_normalized:
        raise ValueError("strict-runs 目錄連結已離開核准 pilot")
    if os.path.normcase(str(output_parent_physical)) != expected_normalized:
        raise ValueError("輸出父目錄連結已離開核准 strict-runs")
    return candidate


def _classify_row(row: dict[str, str], cutoff: date) -> tuple[str, str]:
    termination_before_cutoff = _parse_boolean(
        row["termination_on_or_before_cutoff"], "termination_on_or_before_cutoff"
    )
    original_status = row["candidate_status"].strip().casefold()
    if original_status not in _ALLOWED_ORIGINAL_STATUSES:
        raise ValueError(f"不支援的原始狀態：{original_status!r}")

    if original_status == "excluded":
        return "excluded", "沿用原候選表的排除標記；本輸出不重新評定資格"

    if original_status == "unknown":
        return "unknown", "沿用原候選表的未知標記；本輸出不重新評定身份"

    listing_date_text = row["listing_date_from_current_roster"].strip()
    if not listing_date_text:
        reason = row["membership_reason"].strip().casefold()
        has_later_termination = bool(row["earliest_termination_after_cutoff"].strip())
        if "continuity_assumption" in reason and has_later_termination:
            return (
                "unknown_continuity",
                "缺初次掛牌日期；cutoff 後終止事件不能單獨證明 cutoff 時的身份連續性",
            )
        return "unknown_missing_listing_date", "原始狀態為候選但缺初次掛牌日期，成員身份無法確認"

    try:
        listing_date = date.fromisoformat(listing_date_text)
    except ValueError as exc:
        raise ValueError(f"上市／上櫃日期不是 ISO 日期：{listing_date_text!r}") from exc
    if listing_date > cutoff:
        raise ValueError(
            f"原始狀態與日期矛盾：候選 {row['market']}/{row['code']} 的掛牌日晚於 cutoff"
        )
    if termination_before_cutoff:
        raise ValueError(
            f"原始狀態與終止日期矛盾：候選 {row['market']}/{row['code']} 在 cutoff 前已終止"
        )
    return "candidate_date_backed", "現況名錄掛牌日期不晚於 cutoff，且原表未記錄 cutoff 前終止事件；仍僅為候選"


def build(input_csv: Path, output_dir: Path, cutoff: date) -> dict[str, object]:
    if not input_csv.is_file():
        raise FileNotFoundError(f"找不到候選 CSV：{input_csv}")
    if os.path.lexists(output_dir):
        raise FileExistsError(f"輸出 run 已存在，為保留原件拒絕覆寫：{output_dir}")

    raw = input_csv.read_bytes()
    input_hash = _sha256(raw)
    if input_hash != _APPROVED_INPUT_SHA256:
        raise ValueError("輸入候選 CSV SHA-256 與本次核准原件不符")
    try:
        decoded_input = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("輸入候選 CSV 不是有效 UTF-8") from exc
    with io.StringIO(decoded_input, newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("輸入 CSV 缺少標題列")
        missing = sorted(_REQUIRED_COLUMNS.difference(reader.fieldnames))
        if missing:
            raise ValueError(f"輸入 CSV 缺少必要欄位：{', '.join(missing)}")
        if any(column in reader.fieldnames for column in _ADDED_COLUMNS):
            raise ValueError("輸入 CSV 已含嚴格狀態欄位；拒絕重複轉換")
        fieldnames = [*reader.fieldnames, *_ADDED_COLUMNS]
        rows = list(reader)

    if not rows:
        raise ValueError("輸入 CSV 沒有資料列")

    counts: Counter[str] = Counter()
    by_market: dict[str, Counter[str]] = defaultdict(Counter)
    seen_keys: set[tuple[str, str]] = set()
    for row_number, row in enumerate(rows, start=2):
        try:
            row_cutoff = date.fromisoformat(row["cutoff_date"].strip())
        except (KeyError, ValueError) as exc:
            raise ValueError(f"第 {row_number} 列 cutoff_date 無效") from exc
        if row_cutoff != cutoff:
            raise ValueError(
                f"第 {row_number} 列 cutoff_date={row_cutoff}，與指定日期 {cutoff} 不同"
            )
        market = row["market"].strip().upper()
        code = row["code"].strip()
        if not market or not code:
            raise ValueError(f"第 {row_number} 列缺市場或代碼")
        key = (market, code)
        if key in seen_keys:
            raise ValueError(f"市場－代碼重複：{market}/{code}")
        seen_keys.add(key)
        row["strict_candidate_status"], row["strict_membership_reason"] = _classify_row(row, cutoff)
        status = row["strict_candidate_status"]
        counts[status] += 1
        by_market[market][status] += 1

    # 正式資料庫與資格欄位一律保持否，避免來源候選表中的任何值帶入授權。
    eligibility_columns = (
        "formal_database_eligible",
        "pit_eligible",
        "ml_eligible",
        "actual_tradability_verified",
    )
    for row in rows:
        for column in eligibility_columns:
            if _parse_boolean(row[column], column):
                raise ValueError(f"輸入 CSV 的 {column} 不是 false；拒絕提升資格")

    output_dir.mkdir(parents=True, exist_ok=False)
    output_csv = output_dir / f"strict_candidate_listing_status_rows_{cutoff.isoformat()}.csv"
    output_summary = output_dir / "strict_candidate_summary.json"
    output_readme = output_dir / "README.md"
    with output_csv.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)

    output_csv_hash = _sha256(output_csv.read_bytes())
    summary: dict[str, object] = {
        "schema_version": "historical-issuer-strict-candidate.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "cutoff_date": cutoff.isoformat(),
        "input_file": input_csv.name,
        "input_bytes": len(raw),
        "input_sha256": input_hash,
        "approved_input_sha256": _APPROVED_INPUT_SHA256,
        "output_file": output_csv.name,
        "output_bytes": output_csv.stat().st_size,
        "output_sha256": output_csv_hash,
        "row_count": len(rows),
        "counts_by_strict_status": dict(sorted(counts.items())),
        "counts_by_market": {
            market: dict(sorted(market_counts.items()))
            for market, market_counts in sorted(by_market.items())
        },
        "eligibility": {
            "formal_database_write": False,
            "legal_filing_denominator_claimed": False,
            "pit_eligible": False,
            "ml_eligible": False,
            "actual_tradability_verified": False,
        },
        "limitations": [
            "輸出只對既有 2024-Q2 試算加上保守狀態標記，不補歷史身份沿革。",
            "candidate_date_backed 只表示現況名錄掛牌日期與試算條件相符，不代表完整分母或實際可交易。",
            "unknown_continuity 不排除也不確認；缺初次掛牌日的 cutoff 後終止事件不足以證明當時身份連續。",
            "來源時鐘、轉市場、代碼重用、合併前後身及交易限制仍未核實。",
        ],
    }
    output_summary.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    output_readme.write_text(
        "# 2024-Q2 嚴格狀態候選名錄\n\n"
        f"- Cutoff：`{cutoff.isoformat()}`\n"
        f"- 列數：{len(rows)}\n"
        f"- 嚴格狀態計數：`{json.dumps(dict(sorted(counts.items())), ensure_ascii=False)}`\n"
        f"- CSV SHA-256：`{output_csv_hash}`\n\n"
        "這是從既有試算 CSV 產生的隔離候選產物。`candidate_date_backed` 不代表完整歷史 universe；"
        "`unknown_continuity` 保留身份不確定列。未寫入正式 DB，亦不具 PIT、ML 或實際可交易資格。\n",
        encoding="utf-8",
    )
    return summary


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="為既有 2024-Q2 名錄候選 CSV 產生不覆寫原件的嚴格狀態版本。"
    )
    parser.add_argument("--input-csv", required=True, type=Path, help="既有候選 CSV")
    parser.add_argument("--output-dir", required=True, help="新 run 目錄，限核准的 strict-runs 子目錄")
    parser.add_argument("--cutoff-date", default="2024-06-30", help="ISO 日期，預設 2024-06-30")
    args = parser.parse_args(argv)

    try:
        cutoff = date.fromisoformat(args.cutoff_date)
        repo_root = Path(__file__).resolve().parents[1]
        output_dir = _resolve_output_path(args.output_dir, repo_root)
        input_path = _resolve_input_path(args.input_csv, repo_root)
        summary = build(input_path, output_dir, cutoff)
    except (FileExistsError, FileNotFoundError, OSError, ValueError) as exc:
        # 確保舊版 Windows PowerShell 的 cp1252 stderr 也能回報中文錯誤。
        parser.error(str(exc).encode("ascii", "backslashreplace").decode("ascii"))
    # Windows PowerShell 主控台常以 cp1252 接收子程序輸出；JSON 純 ASCII 可避免
    # 產物已完整寫入後，僅因摘要無法編碼而回報非零結束碼。
    print(json.dumps(summary, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
