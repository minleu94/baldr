#!/usr/bin/env python3
"""建置整合版權利事件候選標籤旁表 v5 (`output/arena_rights_label_candidates_20261111_v5(.zip)`)。

嚴格保持 `v8`、`E0–E3 v4`、`v4` 候選旁表與 `4743 v1/v2` 原檔不可變；
僅對「官方事件、詳細條款、單一 holding 視窗、股票雙端正開盤與 TAIEX 基準端點」五項皆精確核對通過者建立候選列：
- 自 v4 繼承 80 列 (1101/2018-07-26、3016/2017-12-08、3016/2022-04-21、4114/2014-08-15 各 20 列)
- 自 4743 v2 併入 20 列 (4743/2014-08-25，含補齊開盤 63.80 之 observed-4743-2014-07-31)
- 自 TWSE TWT49U「權」類 144 事件條款稽核包併入 126 個淨新增精確核對事件之 1,888 個單一視窗樣本
總計 1,988 列唯一 sample_id 候選（涵蓋 131 個事件），未核對通過與排除範圍 (382 組 TWSE「權」配對及 251/3,957 權息等)
嚴格保留在 `unresolved_event_windows.csv` 與 `unresolved_scope_summary.json`，formal label-eligible 維持 0。
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import zipfile
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
V8_ZIP = ROOT / "output" / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
FWD_ZIP = ROOT / "output" / "ml_arena_liquid150_forward_price_path_20261109_v1" / "arena_liquid150_forward_price_path_v1.zip"
V4_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v4.zip"
V4743_ZIP = ROOT / "output" / "arena_tpex_rights_label_candidates_4743_20140825_v2.zip"
AUDIT144_ZIP = ROOT / "output" / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip"

OUT_DIR = ROOT / "output" / "arena_rights_label_candidates_20261111_v5"
OUT_ZIP = ROOT / "output" / "arena_rights_label_candidates_20261111_v5.zip"

EXPECTED_HASHES = {
    V8_ZIP: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    FWD_ZIP: "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
    V4_ZIP: "9338ba57fb635aa207cc310ca64ef3eba56e16be6d856f4121f942c70c32a1b0",
    V4743_ZIP: "9780d2725ce556b4d116bcf7cae9ff43f5787502c0c9c3d48a47e7461cf34cec",
}

PAIR_FIELDS = [
    "sample_id",
    "decision_date",
    "decision_at",
    "symbol",
    "entry_date",
    "exit_date",
    "event_key",
    "source_event_id",
    "event_type",
    "action_label",
    "effective_date",
    "sample_event_count",
    "entry_stock_open_raw",
    "exit_stock_open_raw",
    "entry_taiex_price_index_open",
    "exit_taiex_price_index_open",
    "entry_taiex_total_return_open_proxy",
    "exit_taiex_total_return_open_proxy",
    "benchmark_total_return_open_proxy_basis",
    "parent_adjustment_factor",
    "candidate_stock_action_factor_product_decimal",
    "parent_label_status",
    "parent_forward_excess_return_total_return_bp",
    "candidate_label_status",
    "candidate_label_available_at",
    "candidate_stock_total_return_bp",
    "candidate_benchmark_price_return_bp",
    "candidate_forward_excess_return_price_index_bp",
    "candidate_benchmark_total_return_bp",
    "candidate_forward_excess_return_total_return_bp",
    "terms_package_sha256",
    "terms_event_state",
    "historical_pit_qualified",
]

UNRESOLVED_FIELDS = [
    "sample_id",
    "event_key",
    "symbol",
    "decision_date",
    "decision_at",
    "entry_date",
    "exit_date",
    "source_event_id",
    "action_label",
    "sample_event_count",
    "action_event_count_holding20",
    "parent_label_status",
    "resolution_blocker",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _round_bp(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _compute_targets(
    stock_entry: Decimal,
    stock_exit: Decimal,
    price_entry: Decimal,
    price_exit: Decimal,
    tri_entry: Decimal,
    tri_exit: Decimal,
    factor: Decimal,
) -> dict[str, int]:
    """使用 Decimal(prec=50) 與先減後四捨五入 (ROUND_HALF_EVEN) 計算五項候選報酬指標 (bp)。"""
    with localcontext() as ctx:
        ctx.prec = 50
        stock_ratio = stock_exit / (stock_entry * factor)
        price_ratio = price_exit / price_entry
        tri_ratio = tri_exit / tri_entry
        return {
            "candidate_stock_total_return_bp": _round_bp((stock_ratio - Decimal("1")) * Decimal("10000")),
            "candidate_benchmark_price_return_bp": _round_bp((price_ratio - Decimal("1")) * Decimal("10000")),
            "candidate_forward_excess_return_price_index_bp": _round_bp((stock_ratio - price_ratio) * Decimal("10000")),
            "candidate_benchmark_total_return_bp": _round_bp((tri_ratio - Decimal("1")) * Decimal("10000")),
            "candidate_forward_excess_return_total_return_bp": _round_bp((stock_ratio - tri_ratio) * Decimal("10000")),
        }


def _positive_decimal_str(raw: str | None) -> str | None:
    if not raw:
        return None
    s = str(raw).replace(",", "").strip()
    if not s:
        return None
    try:
        if Decimal(s) > 0:
            return s
    except Exception:
        return None
    return None


def main() -> None:
    if OUT_DIR.exists() or OUT_ZIP.exists():
        raise FileExistsError(f"拒絕覆寫已存在產物: {OUT_DIR} / {OUT_ZIP}")
    for path, exp in EXPECTED_HASHES.items():
        actual = _sha256_file(path)
        if actual != exp:
            raise ValueError(f"輸入檔 SHA-256 不符 {path}: {actual} != {exp}")
    audit144_sha = _sha256_file(AUDIT144_ZIP)

    # 讀取 v4 (80 列) 與 4743 v2 (20 列)
    with zipfile.ZipFile(V4_ZIP) as z4:
        v4_manifest = z4.read("manifest.json")
        v4_rows = list(csv.DictReader(io.TextIOWrapper(z4.open("rights_label_candidates.csv"), encoding="utf-8-sig")))
    assert len(v4_rows) == 80

    with zipfile.ZipFile(V4743_ZIP) as z47:
        v4743_manifest = z47.read("manifest.json")
        v4743_rows = list(csv.DictReader(io.TextIOWrapper(z47.open("rights_label_candidates.csv"), encoding="utf-8-sig")))
    assert len(v4743_rows) == 20

    # 讀取 144 條款稽核包
    with zipfile.ZipFile(AUDIT144_ZIP) as za:
        audit_manifest_bytes = za.read("audit_manifest.json")
        audit_csv_bytes = za.read("twt49u_quan_144_event_audit.csv")
        audit_manifest = json.loads(audit_manifest_bytes.decode("utf-8"))
        audit_rows = {
            r["event_key"]: r
            for r in csv.DictReader(io.TextIOWrapper(io.BytesIO(audit_csv_bytes), encoding="utf-8-sig"))
        }
        scope_index = json.loads(za.read("twt49u_quan_scope_index.json").decode("utf-8"))
    assert len(audit_rows) == 144

    # 讀取 v8 與 forward_price_path_v1 的開盤端點與母體資訊
    fwd_opens: dict[tuple[str, str], str] = {}
    with zipfile.ZipFile(FWD_ZIP) as zf:
        with gzip.open(zf.open("daily_prices_raw.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                val = _positive_decimal_str(r["open_raw_unadjusted"])
                if val is not None:
                    fwd_opens[(r["symbol"], r["date"])] = val

    with zipfile.ZipFile(V8_ZIP) as z8:
        bench = {}
        with gzip.open(z8.open("benchmark_daily_endpoints.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r.get("taiex_price_index_open") and r.get("total_return_index_open_proxy"):
                    bench[r["session_date"]] = r
        rec_opens: dict[tuple[str, str], str] = {}
        with gzip.open(z8.open("target_audit/source_stock_open_endpoints_v1.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                val = _positive_decimal_str(r.get("stock_open"))
                if val is not None:
                    rec_opens[(r["symbol"], r["session_date"])] = val
        with io.TextIOWrapper(z8.open("source_recovery/open_capture_endpoint_candidates.csv"), encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                val = _positive_decimal_str(r.get("candidate_stock_open"))
                if val is not None:
                    rec_opens[(r["symbol"], r["session_date"])] = val

        with gzip.open(z8.open("rights_unknown_sample_events.csv.gz"), "rt", encoding="utf-8-sig") as f:
            rights_rows = list(csv.DictReader(f))
        rights_by_pair = {(r["symbol"], r["effective_date"], r["sample_id"]): r for r in rights_rows}

        twse_quan_sids = {r["sample_id"] for r in rights_rows if r["venue"] == "TWSE" and r["action_label"] == "權"}
        matrix_rows = {}
        with gzip.open(z8.open("arena_liquid150_full_candidate_matrix.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["sample_id"] in twse_quan_sids:
                    matrix_rows[r["sample_id"]] = r

    # 彙整候選列
    carried_rows = v4_rows + v4743_rows
    carried_by_sid = {r["sample_id"]: r for r in carried_rows}
    assert len(carried_by_sid) == 100

    new_twse_rows = []
    unresolved_rows = []
    blocker_counts = Counter()
    endpoint_source_counts = Counter()
    net_new_event_counts = Counter()

    for ev in scope_index["active_144_events"]:
        ek = ev["event_key"]
        ar = audit_rows[ek]
        formula_ok = ar["formula_verified"] == "True"
        parent_match = ar["parent_factor_matches_twt49u_ratio"] == "True"
        f_status = ar["formula_status"]

        for s in ev["samples"]:
            sid = s["sample_id"]
            mr = matrix_rows[sid]
            rr = rights_by_pair[(ev["symbol"], ev["effective_date"], sid)]

            # 若已被 v4 收錄 (3016/2017-12-08 與 3016/2022-04-21 共 40 列)，不重算覆蓋，保留 v4 既有證明
            if sid in carried_by_sid:
                assert formula_ok and parent_match
                continue

            # 檢查四項嚴格門檻：條款公式核對、單一視窗、正開盤端點、benchmark 端點
            entry_key = (ev["symbol"], s["entry_date"])
            exit_key = (ev["symbol"], s["exit_date"])
            entry_open = fwd_opens.get(entry_key) or rec_opens.get(entry_key)
            exit_open = fwd_opens.get(exit_key) or rec_opens.get(exit_key)
            b_in = bench.get(s["entry_date"])
            b_out = bench.get(s["exit_date"])

            blocker = None
            if not (formula_ok and parent_match):
                blocker = f"twt49u_detail_terms_not_exact_reconciled:{f_status}"
            elif s["sample_event_count"] != 1 or s["action_event_count_holding20"] != 1:
                blocker = "multi_action_window_requires_all_window_actions_verified"
            elif entry_open is None or exit_open is None:
                blocker = "required_stock_open_endpoint_missing_in_pinned_sources"
            elif b_in is None or b_out is None:
                blocker = "required_benchmark_open_missing_in_v8"

            if blocker is not None:
                blocker_counts[blocker] += 1
                unresolved_rows.append(
                    {
                        "sample_id": sid,
                        "event_key": ek,
                        "symbol": ev["symbol"],
                        "decision_date": s["decision_date"],
                        "decision_at": s["decision_at"],
                        "entry_date": s["entry_date"],
                        "exit_date": s["exit_date"],
                        "source_event_id": ev["source_event_id"],
                        "action_label": "權",
                        "sample_event_count": str(s["sample_event_count"]),
                        "action_event_count_holding20": str(s["action_event_count_holding20"]),
                        "parent_label_status": mr["label_status"],
                        "resolution_blocker": blocker,
                    }
                )
                continue

            # 驗證時序與母體因子一致性
            assert mr["label_status"] == "excluded_rights_consideration_unknown_in_holding_window"
            assert s["decision_at"] < f"{s['entry_date']}T09:05:00+08:00"
            assert s["entry_date"] < s["effective_date"] <= s["exit_date"]
            factor_dec = Decimal(rr["adjustment_factor"])

            src_in = "fwd" if entry_key in fwd_opens else "v8_rec"
            src_out = "fwd" if exit_key in fwd_opens else "v8_rec"
            endpoint_source_counts[(src_in, src_out)] += 1

            targets = _compute_targets(
                Decimal(entry_open),
                Decimal(exit_open),
                Decimal(b_in["taiex_price_index_open"]),
                Decimal(b_out["taiex_price_index_open"]),
                Decimal(b_in["total_return_index_open_proxy"]),
                Decimal(b_out["total_return_index_open_proxy"]),
                factor_dec,
            )

            new_twse_rows.append(
                {
                    "sample_id": sid,
                    "decision_date": s["decision_date"],
                    "decision_at": mr["decision_at"],
                    "symbol": ev["symbol"],
                    "entry_date": s["entry_date"],
                    "exit_date": s["exit_date"],
                    "event_key": ek,
                    "source_event_id": ev["source_event_id"],
                    "event_type": rr["event_type"],
                    "action_label": rr["action_label"],
                    "effective_date": s["effective_date"],
                    "sample_event_count": str(s["sample_event_count"]),
                    "entry_stock_open_raw": entry_open,
                    "exit_stock_open_raw": exit_open,
                    "entry_taiex_price_index_open": b_in["taiex_price_index_open"],
                    "exit_taiex_price_index_open": b_out["taiex_price_index_open"],
                    "entry_taiex_total_return_open_proxy": b_in["total_return_index_open_proxy"],
                    "exit_taiex_total_return_open_proxy": b_out["total_return_index_open_proxy"],
                    "benchmark_total_return_open_proxy_basis": b_in["total_return_index_open_proxy_basis"],
                    "parent_adjustment_factor": rr["adjustment_factor"],
                    "candidate_stock_action_factor_product_decimal": rr["adjustment_factor"],
                    "parent_label_status": mr["label_status"],
                    "parent_forward_excess_return_total_return_bp": mr["forward_excess_return_total_return_bp"],
                    "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
                    "candidate_label_available_at": f"{s['exit_date']}T09:05:00+08:00",
                    "candidate_stock_total_return_bp": str(targets["candidate_stock_total_return_bp"]),
                    "candidate_benchmark_price_return_bp": str(targets["candidate_benchmark_price_return_bp"]),
                    "candidate_forward_excess_return_price_index_bp": str(targets["candidate_forward_excess_return_price_index_bp"]),
                    "candidate_benchmark_total_return_bp": str(targets["candidate_benchmark_total_return_bp"]),
                    "candidate_forward_excess_return_total_return_bp": str(targets["candidate_forward_excess_return_total_return_bp"]),
                    "terms_package_sha256": audit144_sha,
                    "terms_event_state": "official_twse_twt49u_detail_exact_reconciled",
                    "historical_pit_qualified": "False",
                }
            )
            net_new_event_counts[ek] += 1

    # 加入 4 個排除範圍事件 (42 組配對) 到 unresolved_event_windows.csv
    for ev4 in scope_index["excluded_4_events"]:
        ek = ev4["event_key"]
        for sid in sorted(ev4["samples"]):
            mr = matrix_rows[sid]
            rr = rights_by_pair[(ev4["symbol"], ev4["effective_date"], sid)]
            blocker = "excluded_baseline_keyless_scope_twse_twt49u_not_processed_this_round"
            blocker_counts[blocker] += 1
            unresolved_rows.append(
                {
                    "sample_id": sid,
                    "event_key": ek,
                    "symbol": ev4["symbol"],
                    "decision_date": mr["decision_date"],
                    "decision_at": mr["decision_at"],
                    "entry_date": mr["entry_date"],
                    "exit_date": mr["exit_date"],
                    "source_event_id": ev4["source_event_id"],
                    "action_label": "權",
                    "sample_event_count": rr["sample_event_count"],
                    "action_event_count_holding20": mr["action_event_count_holding20"],
                    "parent_label_status": mr["label_status"],
                    "resolution_blocker": blocker,
                }
            )

    all_candidates = sorted(carried_rows + new_twse_rows, key=lambda x: (x["event_key"], x["sample_id"]))
    unresolved_rows = sorted(unresolved_rows, key=lambda x: (x["event_key"], x["sample_id"]))

    unique_sids = {r["sample_id"] for r in all_candidates}
    assert len(carried_rows) == 100
    assert len(new_twse_rows) == 1888
    assert len(all_candidates) == 1988
    assert len(unique_sids) == 1988
    assert len(unresolved_rows) == 382  # 340 in-144 unresolved + 42 in-4 excluded

    # 建置事件覆蓋摘要表
    by_event = Counter(r["event_key"] for r in all_candidates)
    event_summary_rows = []
    for ek in sorted(by_event):
        sample_row = next(r for r in all_candidates if r["event_key"] == ek)
        ar = audit_rows.get(ek)
        event_summary_rows.append(
            {
                "event_key": ek,
                "symbol": sample_row["symbol"],
                "effective_date": sample_row["effective_date"],
                "action_label": sample_row["action_label"],
                "candidate_rows": str(by_event[ek]),
                "terms_kind": ar["terms_kind"] if ar else ("tpex_free_and_cash" if sample_row["symbol"] == "4743" else "v4_carried"),
                "terms_event_state": sample_row["terms_event_state"],
                "terms_package_sha256": sample_row["terms_package_sha256"],
            }
        )
    assert len(event_summary_rows) == 131  # 4 (v4) + 1 (4743 v2) + 126 (net new TWSE 權)

    # 計算全域 7,690 權利列剩餘未解統計
    unresolved_scope_summary = {
        "schema_version": "baldr.arena.rights_unresolved_scope_summary.v5",
        "v8_total_rights_unknown_rows": 7690,
        "v8_total_rights_unknown_pairs": 7697,
        "v8_total_rights_unknown_events": 505,
        "v5_scoped_candidate_rows": len(all_candidates),
        "v5_scoped_candidate_events": len(event_summary_rows),
        "v5_remaining_parent_rights_unknown_rows_without_candidate": 7690 - len(all_candidates),
        "twse_quan_144_keyed_scope": {
            "total_events": 144,
            "total_pairs": 2268,
            "promoted_to_v5_rows_total": 1928,
            "promoted_via_v4_3016": 40,
            "promoted_via_v5_net_new": 1888,
            "unresolved_in_144_pairs": 340,
            "unresolved_blockers": {k: v for k, v in sorted(blocker_counts.items()) if k != "excluded_baseline_keyless_scope_twse_twt49u_not_processed_this_round"},
        },
        "explicit_excluded_unresolved_scope": {
            "twse_quan_baseline_keyless_events": 4,
            "twse_quan_baseline_keyless_pairs": 42,
            "twse_quan_baseline_keyless_note": "twt49u_2026.json 已有該 4 鍵，但依本輪授權嚴格維持在未解範圍",
            "twse_quanxi_total_events": 251,
            "twse_quanxi_total_pairs": 3957,
            "twse_quanxi_unresolved_after_1101_v4_events": 250,
            "twse_quanxi_unresolved_after_1101_v4_pairs": 3937,
            "tpex_rights_unknown_total_events": 106,
            "tpex_rights_unknown_total_pairs": 1430,
            "tpex_rights_unknown_unresolved_after_4114_4743_events": 104,
            "tpex_rights_unknown_unresolved_after_4114_4743_pairs": 1390,
        },
        "formal_label_eligible_rows_added": 0,
        "historical_pit_qualified": False,
    }

    # 寫入檔案
    (OUT_DIR / "sources").mkdir(parents=True, exist_ok=False)
    (OUT_DIR / "sources" / "rights_label_candidates_v4_manifest.json").write_bytes(v4_manifest)
    (OUT_DIR / "sources" / "tpex_4743_20140825_v2_manifest.json").write_bytes(v4743_manifest)
    (OUT_DIR / "sources" / "twse_twt49u_quan_144_audit_manifest.json").write_bytes(audit_manifest_bytes)
    (OUT_DIR / "sources" / "twse_twt49u_quan_144_event_audit.csv").write_bytes(audit_csv_bytes)

    with (OUT_DIR / "rights_label_candidates.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=PAIR_FIELDS)
        w.writeheader()
        w.writerows(all_candidates)

    with (OUT_DIR / "unresolved_event_windows.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=UNRESOLVED_FIELDS)
        w.writeheader()
        w.writerows(unresolved_rows)

    with (OUT_DIR / "event_coverage_summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(event_summary_rows[0].keys()))
        w.writeheader()
        w.writerows(event_summary_rows)

    (OUT_DIR / "unresolved_scope_summary.json").write_text(
        json.dumps(unresolved_scope_summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    readme_text = (
        "# Baldr 研究權利事件候選標籤旁表 v5\n\n"
        "- 本檔為獨立版本化候選旁表，不覆寫 `v8`、`E0–E3 v4`、`v4` 或 `4743 v1/v2`。\n"
        "- 候選總列數：**1,988 列唯一 `sample_id`**（涵蓋 **131 個事件**）：\n"
        "  - 繼承 `v4`：**80 列**（4 事件：`1101:2018-07-26`、`3016:2017-12-08`、`3016:2022-04-21`、`4114:2014-08-15`）。\n"
        "  - 併入 `4743 v2`：**20 列**（1 事件：`4743:2014-08-25`，包含補齊官方開盤 63.80 之 `observed-4743-2014-07-31`）。\n"
        "  - 淨新增 TWSE `TWT49U`「權」：`1,888 列`（**126 個淨新增事件**；連同 `v4` 既有之 2 個 `3016` 事件，144 稽核事件中共 128 個精確核對事件 / 1,928 個單一視窗樣本納入）。\n"
        "- 未解視窗 (`unresolved_event_windows.csv`)：**382 組**（144 範圍內未納編 340 組：16 個非精確條款事件 292 組 + 7 個跨多事件視窗 44 組 + `2886:2023-12-08` 缺出口端點 4 組；加上 4 個基線無鍵排除事件 42 組）。\n"
        "- 權息類 251 事件 (3,957 組，扣 `1101` 餘 250/3,937) 及 TPEx 未涵蓋事件明確留在未解範圍。\n"
        "- **界線聲明**：`historical_pit_qualified = False`、`formal_label_eligible_rows_added = 0`、僅限本機探索研究。\n"
    )
    (OUT_DIR / "README.md").write_text(readme_text, encoding="utf-8")

    member_files = sorted(p for p in OUT_DIR.rglob("*") if p.is_file())
    members_meta = {
        mf.relative_to(OUT_DIR).as_posix(): {"bytes": mf.stat().st_size, "sha256": _sha256_file(mf)}
        for mf in member_files
    }

    manifest = {
        "schema_version": "baldr.arena.rights_label_candidates.v5",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "input_archives": {
            "v8": {"path": V8_ZIP.relative_to(ROOT).as_posix(), "sha256": EXPECTED_HASHES[V8_ZIP]},
            "forward_price_path_v1": {"path": FWD_ZIP.relative_to(ROOT).as_posix(), "sha256": EXPECTED_HASHES[FWD_ZIP]},
            "candidates_v4": {"path": V4_ZIP.relative_to(ROOT).as_posix(), "sha256": EXPECTED_HASHES[V4_ZIP]},
            "candidates_4743_v2": {"path": V4743_ZIP.relative_to(ROOT).as_posix(), "sha256": EXPECTED_HASHES[V4743_ZIP]},
            "twse_twt49u_quan_144_audit_v1": {"path": AUDIT144_ZIP.relative_to(ROOT).as_posix(), "sha256": audit144_sha},
        },
        "counts": {
            "candidate_rows": len(all_candidates),
            "unique_sample_ids": len(unique_sids),
            "candidate_events": len(event_summary_rows),
            "carried_v4_rows": len(v4_rows),
            "carried_4743_v2_rows": len(v4743_rows),
            "net_new_twse_quan_rows": len(new_twse_rows),
            "net_new_twse_quan_events": len(net_new_event_counts),
            "unresolved_twse_quan_windows": len(unresolved_rows),
            "formal_label_eligible_rows_added": 0,
        },
        "endpoint_source_breakdown_for_net_new": {f"{k[0]}+{k[1]}": v for k, v in endpoint_source_counts.items()},
        "unresolved_blocker_counts": dict(blocker_counts),
        "qualification": {
            "parent_archive_modified": False,
            "parent_statuses_changed": False,
            "formal_database_written": False,
            "historical_pit_qualified": False,
            "global_source_action_coverage_complete": False,
            "global_label_comparability_gate_passed": False,
            "training_or_cloud_upload_performed": False,
        },
        "members": members_meta,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 打包並獨立讀回全量驗證（含逐列 Decimal prec=50 數學重算驗證）
    all_to_zip = sorted(p for p in OUT_DIR.rglob("*") if p.is_file())
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zout:
        for mf in all_to_zip:
            zout.write(mf, arcname=mf.relative_to(OUT_DIR).as_posix())

    zip_sha = _sha256_file(OUT_ZIP)
    with zipfile.ZipFile(OUT_ZIP, "r") as zin:
        bad = zin.testzip()
        if bad is not None:
            raise ValueError(f"ZIP CRC 損壞: {bad}")
        read_manifest = json.loads(zin.read("manifest.json").decode("utf-8"))
        for rel, meta in read_manifest["members"].items():
            raw = zin.read(rel)
            assert len(raw) == meta["bytes"] and _sha256_bytes(raw) == meta["sha256"]
        read_cand = list(
            csv.DictReader(io.TextIOWrapper(io.BytesIO(zin.read("rights_label_candidates.csv")), encoding="utf-8-sig"))
        )
        read_unres = list(
            csv.DictReader(io.TextIOWrapper(io.BytesIO(zin.read("unresolved_event_windows.csv")), encoding="utf-8-sig"))
        )
        assert len(read_cand) == 1988
        assert len({r["sample_id"] for r in read_cand}) == 1988
        assert len(read_unres) == 382
        for r in read_cand:
            assert r["historical_pit_qualified"] == "False"
            assert r["candidate_label_status"] == "research_candidate_scoped_action_total_return_excess"
            recheck = _compute_targets(
                Decimal(r["entry_stock_open_raw"]),
                Decimal(r["exit_stock_open_raw"]),
                Decimal(r["entry_taiex_price_index_open"]),
                Decimal(r["exit_taiex_price_index_open"]),
                Decimal(r["entry_taiex_total_return_open_proxy"]),
                Decimal(r["exit_taiex_total_return_open_proxy"]),
                Decimal(r["candidate_stock_action_factor_product_decimal"]),
            )
            for k, v in recheck.items():
                assert str(v) == r[k], f"獨立讀回公式重算不符 {r['sample_id']} {k}"

    readback = {
        "schema_version": "baldr.arena.rights_label_candidates_readback.v5",
        "verified_at_utc": datetime.now(timezone.utc).isoformat(),
        "zip_path": OUT_ZIP.relative_to(ROOT).as_posix(),
        "zip_bytes": OUT_ZIP.stat().st_size,
        "zip_sha256": zip_sha,
        "crc_check_passed": True,
        "verified_candidate_rows": len(read_cand),
        "verified_unique_sample_ids": len({r["sample_id"] for r in read_cand}),
        "verified_unresolved_rows": len(read_unres),
        "decimal_prec50_full_row_reverification_passed": True,
        "formal_label_eligible_rows_added": 0,
        "historical_pit_qualified": False,
        "endpoint_source_breakdown_for_net_new": manifest["endpoint_source_breakdown_for_net_new"],
        "unresolved_blocker_counts": manifest["unresolved_blocker_counts"],
    }
    (OUT_DIR / "package_readback.json").write_text(json.dumps(readback, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Built", OUT_ZIP, "bytes=", OUT_ZIP.stat().st_size, "sha256=", zip_sha)
    print("Readback counts:", readback["verified_candidate_rows"], "candidates,", readback["verified_unresolved_rows"], "unresolved")


if __name__ == "__main__":
    main()
