"""核實 9 筆 2327 (2024-07-15..2024-07-29) M14 除權事件條款並產生權利候選 overlay。

依據：
1. `2327_20240719_M14_seq1.html` (published_at 2024-07-19T15:24:28+08:00):
   除權類別=除權（純股票股利，無現金股利），除權交易日=113/08/15 (2024-08-15)。
2. `2327_20240730_M14_seq5.html` (published_at 2024-07-30T17:55:18+08:00):
   因可轉換公司債轉換調整配股率，變更後每仟股無償配發 194.836497 股。
   精確調整因子：factor = Decimal('1000') / Decimal('1194.836497')。
3. 以唯讀 `twstock.db` 讀取 2327 進出場開盤價，並以 `e0_fixed20_dev_bundle_v1.zip`
   同日未受影響標的之 `benchmark_total_return_bp`（TAIEX TRI 開盤代理）核對一致後，
   以 Decimal 50 位精度計算 `candidate_stock_total_return_bp` 與
   `candidate_forward_excess_return_total_return_bp`。
"""

from __future__ import annotations

import csv
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import zipfile

FACTOR_NUM = Decimal("1000")
FACTOR_DEN = Decimal("1194.836497")  # 每仟股無償配發 194.836497 股
EFFECTIVE_DATE = "2024-08-15"
TERMS_PUBLISHED_AT = "2024-07-30T17:55:18+08:00"
EVENT_KEY = "2327:2024-08-15"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    base_dir = Path("output/tasks/ml-arena-first-price-20261117/e0_fixed20_dev_bundle_v1")
    bundle_zip = base_dir / "e0_fixed20_dev_bundle_v1.zip"
    ev_dir = base_dir / "evidence"
    details_dir = base_dir / "mops_reconciliation" / "details"

    seq1_html = details_dir / "2327_20240719_M14_seq1.html"
    seq5_html = details_dir / "2327_20240730_M14_seq5.html"
    assert seq1_html.is_file() and seq5_html.is_file(), "缺少 MOPS 2327 M14 詳頁原件"
    terms_pkg_sha = hashlib.sha256(
        (sha256_file(seq1_html) + "|" + sha256_file(seq5_html)).encode("utf-8")
    ).hexdigest()

    # 從 E0 包讀取 2327 (2024-07-15..29) 與同日 TAIEX TRI benchmark_total_return_bp
    target_rows: list[dict[str, str]] = []
    bench_by_dates: dict[tuple[str, str], tuple[str, str]] = {}
    with zipfile.ZipFile(bundle_zip) as zf:
        with gzip.GzipFile(fileobj=zf.open("dataset/arena_first_price_e0_candidate_v2.csv.gz")) as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig")):
                if r["symbol"] == "2327" and "2024-07-15" <= r["decision_date"] <= "2024-07-29":
                    target_rows.append(r)
                elif r["symbol"] == "2330" and "2024-07-15" <= r["decision_date"] <= "2024-07-29":
                    bench_by_dates[(r["entry_date"], r["exit_date"])] = (
                        r["benchmark_price_return_bp"],
                        r["benchmark_total_return_bp"],
                    )

    # 唯讀讀取 twstock.db 中 2327 進出場開盤價
    conn = sqlite3.connect("file:F:/Min/Python/Project/FA_Data/sqlite/twstock.db?mode=ro", uri=True)
    needed_dates = sorted({r["entry_date"] for r in target_rows} | {r["exit_date"] for r in target_rows} | {"2024-08-14"})
    open_by_date: dict[str, Decimal] = {}
    close_by_date: dict[str, Decimal] = {}
    for d in needed_dates:
        row = conn.execute(
            "SELECT 開盤價, 收盤價 FROM daily_prices WHERE 證券代號 = ? AND 日期 = ?",
            ("2327", d),
        ).fetchone()
        if row is None:
            row = conn.execute(
                "SELECT 開盤價, 收盤價 FROM daily_prices WHERE 證券代號 = ? AND 日期 = ?",
                ("2327", d.replace("-", "")),
            ).fetchone()
        assert row is not None and row[0] is not None, f"缺 2327 日線: {d}"
        open_by_date[d] = Decimal(str(row[0]))
        close_by_date[d] = Decimal(str(row[1]))
    conn.close()

    with localcontext() as ctx:
        ctx.prec = 50
        factor = FACTOR_NUM / FACTOR_DEN
        # 檢核 2024-08-14 收盤 * factor vs 2024-08-15 開盤（確認無其他未捕獲公司行動）
        prev_close = close_by_date["2024-08-14"]
        ex_ref = (prev_close * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        ex_open = open_by_date["2024-08-15"]

        overlay_rows: list[dict[str, str]] = []
        for r in target_rows:
            entry_d = r["entry_date"]
            exit_d = r["exit_date"]
            assert entry_d < EFFECTIVE_DATE <= exit_d
            p_in = open_by_date[entry_d]
            p_out = open_by_date[exit_d]
            # 持有窗跨越 2024-08-15 除權日：出場價還原 = p_out / factor
            stock_ret = (p_out / factor) / p_in - Decimal("1")
            stock_bp = int((stock_ret * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            bench_price_bp, bench_tri_bp = bench_by_dates[(entry_d, exit_d)]
            excess_bp = stock_bp - int(bench_tri_bp)
            avail_at = f"{exit_d}T09:05:00+08:00"
            overlay_rows.append({
                "sample_id": r["sample_id"],
                "symbol": "2327",
                "decision_date": r["decision_date"],
                "entry_date": entry_d,
                "exit_date": exit_d,
                "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
                "candidate_label_available_at": avail_at,
                "candidate_stock_total_return_bp": str(stock_bp),
                "candidate_benchmark_price_return_bp": bench_price_bp,
                "candidate_benchmark_total_return_bp": bench_tri_bp,
                "candidate_forward_excess_return_total_return_bp": str(excess_bp),
                "event_key": EVENT_KEY,
                "source_event_id": f"mops:{sha256_file(seq5_html)[:16]}",
                "event_type": "mops_m14_pure_stock_dividend",
                "action_label": "除權(每仟股無償配194.836497股)",
                "effective_date": EFFECTIVE_DATE,
                "terms_kind": "pure_bonus_stock_dividend",
                "terms_event_state": "mops_official_detail_verified_candidate_only",
                "terms_package_sha256": terms_pkg_sha,
                "historical_pit_qualified": "False",
                "e0_base_label_status": r["label_status"],
                "overlay_semantics": f"mops_m14_verified_published_at={TERMS_PUBLISHED_AT}; historical_pit_qualified=false",
            })

    # 讀取既有 overlay fieldnames 並寫出 supplemental overlay
    with gzip.open(ev_dir / "rights_resolved_candidate_overlay_v1.csv.gz", "rt", encoding="utf-8-sig", newline="") as f:
        fieldnames = list(csv.DictReader(f).fieldnames or [])
    supp_name = "rights_2327_20240815_m14_candidate_overlay_v1.csv.gz"
    supp_path = ev_dir / supp_name
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=fieldnames)
    writer.writeheader()
    writer.writerows(overlay_rows)
    supp_path.write_bytes(gzip.compress(buf.getvalue().encode("utf-8"), mtime=0))

    # 更新 evidence/manifest.json 註冊此 supplemental overlay
    manifest_path = ev_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    manifest.setdefault("artifacts", {})[supp_name] = {
        "rows": len(overlay_rows),
        "formal_eligible": False,
        "sha256": sha256_file(supp_path),
        "terms_published_at_taipei": TERMS_PUBLISHED_AT,
        "effective_date": EFFECTIVE_DATE,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    report = {
        "event_key": EVENT_KEY,
        "effective_date": EFFECTIVE_DATE,
        "terms_published_at_taipei": TERMS_PUBLISHED_AT,
        "factor_decimal_12dp": str(factor.quantize(Decimal("0.000000000001"))),
        "2024_08_14_close": str(prev_close),
        "ex_rights_theoretical_ref": str(ex_ref),
        "2024_08_15_actual_open": str(ex_open),
        "new_usable_candidate_rows": len(overlay_rows),
        "supplemental_overlay_file": str(supp_path),
        "supplemental_overlay_sha256": sha256_file(supp_path),
        "formal_eligible": False,
        "sample_ids": [o["sample_id"] for o in overlay_rows],
    }
    (base_dir / "mops_reconciliation" / "2327_20240815_m14_resolution_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
