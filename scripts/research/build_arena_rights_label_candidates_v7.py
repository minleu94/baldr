"""建置 P2 減缺延伸旁表：權利候選標籤庫 v7（於不可變基線 v6 上額外增補 3 件／40 組具 MOPS t05st01/t108sb22 明確全數現金證據之 TPEx 事件）。

嚴格遵守：
1. 絕不修改／覆寫 v6 或 E0-E3 v5；產出存於 output/arena_rights_label_candidates_20261111_v7/。
2. 逐字承繼 v6 既有 5,940 列候選標籤。
3. 僅晉升同時滿足 (a) cached MOPS t05st01/t108sb22 明確證實員工酬勞全現金發放或「無員工紅利增資」、
   (b) TPEx exDailyQ 官方參考價與 MOPS 理論式誤差 < 0.005 元、(c) 持有窗為單一事件且開盤端點齊全之 3 件／40 組配對：
   - 3548:2016-09-06 (20 pairs)
   - 4162:2016-07-25 (1 pair)
   - 8044:2016-08-10 (19 pairs)
4. 同步依 cached MOPS t05st01 明確文字將 4979:2014-08-25 (9 pairs) 與 5904:2022-07-20 (2 pairs)
   自 missing_zero_proof 重新標註為 tpex_employee_stock_bonus_positive_t05st01_verified（維持 blocked）。
5. 剩餘 71 件／986 組缺明確證據事件、其餘權證阻塞事件與 TWSE 653 組維持 blocked（絕不推定為 0）。
"""

from __future__ import annotations

from collections import Counter
import csv
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_EVEN
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[2]
V6_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v6.zip"
V8_ZIP = ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip"
FWD_PATH_ZIP = ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip"
MOPS_WORK = ROOT / "output/arena_e0_e3_gap_audit_work_20261111_v1/mops_capture_v1"

EXPECTED_SHAS = {
    V6_ZIP: "899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a",
    V8_ZIP: "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103",
    FWD_PATH_ZIP: "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd",
}

PROMOTE_CASH_CONFIRMED_EKS = {
    "3548:2016-09-06",
    "4162:2016-07-25",
    "8044:2016-08-10",
}
RECLASSIFY_POS_EMP_EKS = {
    "4979:2014-08-25": "tpex_employee_stock_bonus_positive_t05st01_verified",
    "5904:2022-07-20": "tpex_employee_stock_bonus_positive_t05st01_verified",
}

OUTPUT_DIR = ROOT / "output/arena_rights_label_candidates_20261111_v7"
OUTPUT_ZIP = OUTPUT_DIR / "arena_rights_label_candidates_v7.zip"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _bp(num: Decimal, den: Decimal) -> int:
    val = (num / den - Decimal("1")) * Decimal("10000")
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _csv_bytes(fieldnames: list[str], rows: list[dict[str, str]]) -> bytes:
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue().encode("utf-8")


def main() -> int:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")

    input_shas: dict[str, str] = {}
    for p, expected in EXPECTED_SHAS.items():
        actual = _sha256_file(p)
        if actual != expected:
            raise ValueError(f"input_sha_mismatch:{p.name}:{actual}!={expected}")
        input_shas[p.name] = actual

    # 1. Load cached MOPS t05st01 proof metadata & t108sb22 metadata
    t05_details = json.loads((MOPS_WORK / "t05st01_employee_comp_details.json").read_text(encoding="utf-8"))
    t05_raw_by_ek: dict[str, dict[str, str]] = {}
    for n in t05_details["notices"]:
        ek = n["event_key"]
        if ek in PROMOTE_CASH_CONFIRMED_EKS or ek in RECLASSIFY_POS_EMP_EKS:
            raw_bytes = (MOPS_WORK / n["raw_path"]).read_bytes()
            t05_raw_by_ek[ek] = {
                "raw_path": n["raw_path"],
                "raw_sha256": _sha256_bytes(raw_bytes),
                "plain_text": n["plain_text"],
            }
    for ek in PROMOTE_CASH_CONFIRMED_EKS:
        assert ek in t05_raw_by_ek, f"missing_t05_proof:{ek}"
    # Verify exact cash proof wording inside cached MOPS notices
    assert "員工酬勞現金新台幣" in t05_raw_by_ek["3548:2016-09-06"]["plain_text"]
    assert "以現金方式" in t05_raw_by_ek["4162:2016-07-25"]["plain_text"] and "員工酬勞" in t05_raw_by_ek["4162:2016-07-25"]["plain_text"]
    assert "將以現金方式發放" in t05_raw_by_ek["8044:2016-08-10"]["plain_text"]
    assert "員工股票紅利" in t05_raw_by_ek["4979:2014-08-25"]["plain_text"]
    assert "員工酬勞122,300,000以股票配發" in t05_raw_by_ek["5904:2022-07-20"]["plain_text"]

    mops_res = {
        r["event_key"]: r
        for r in json.loads((MOPS_WORK / "mops_exact_terms_results.json").read_text(encoding="utf-8"))
        if r.get("event_key") in PROMOTE_CASH_CONFIRMED_EKS
    }
    terms_pkg_by_ek: dict[str, str] = {}
    for ek in PROMOTE_CASH_CONFIRMED_EKS:
        t108_sha = mops_res[ek]["matched_detail"]["sha256"]
        comb = _sha256_bytes(f"{t108_sha}:{t05_raw_by_ek[ek]['raw_sha256']}".encode("utf-8"))
        terms_pkg_by_ek[ek] = comb

    # 2. Load v8 factors & benchmark endpoints + fwd_path stock opens
    bench_map: dict[str, dict[str, str]] = {}
    v8_factor_map: dict[str, dict[str, str]] = {}
    with ZipFile(V8_ZIP) as v8:
        with gzip.GzipFile(fileobj=v8.open("benchmark_daily_endpoints.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                bench_map[row["session_date"].strip()] = row
        with gzip.GzipFile(fileobj=v8.open("rights_unknown_sample_events.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                ek = f"{row['symbol'].strip()}:{row['effective_date'].strip()}"
                if ek in PROMOTE_CASH_CONFIRMED_EKS:
                    v8_factor_map[ek] = row

    with ZipFile(V6_ZIP) as v6:
        cand_reader = csv.DictReader(io.TextIOWrapper(v6.open("rights_label_candidates.csv"), encoding="utf-8-sig", newline=""))
        cand_fields = list(cand_reader.fieldnames or [])
        cand_rows = list(cand_reader)

        unres_reader = csv.DictReader(io.TextIOWrapper(v6.open("unresolved_event_windows.csv"), encoding="utf-8-sig", newline=""))
        unres_fields = list(unres_reader.fieldnames or [])
        unres_rows = list(unres_reader)

        cov_reader = csv.DictReader(io.TextIOWrapper(v6.open("event_coverage_summary.csv"), encoding="utf-8-sig", newline=""))
        cov_fields = list(cov_reader.fieldnames or [])
        cov_rows = list(cov_reader)

    need_opens: set[tuple[str, str]] = set()
    to_promote: list[dict[str, str]] = []
    remaining_unres: list[dict[str, str]] = []
    for r in unres_rows:
        ek = r["event_key"].strip()
        if ek in PROMOTE_CASH_CONFIRMED_EKS:
            assert int(r["sample_event_count"]) == 1 and int(r["action_event_count_holding20"]) == 1
            to_promote.append(r)
            need_opens.add((r["symbol"].strip(), r["entry_date"].strip()))
            need_opens.add((r["symbol"].strip(), r["exit_date"].strip()))
        else:
            nr = dict(r)
            if ek in RECLASSIFY_POS_EMP_EKS:
                nr["resolution_blocker"] = RECLASSIFY_POS_EMP_EKS[ek]
            remaining_unres.append(nr)

    assert len(to_promote) == 40 and len(remaining_unres) == 1713

    stock_opens: dict[tuple[str, str], str] = {}
    with ZipFile(FWD_PATH_ZIP) as fp:
        with gzip.GzipFile(fileobj=fp.open("daily_prices_raw.csv.gz"), mode="rb") as gz:
            for row in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                key = (row["symbol"].strip(), row["date"].strip())
                if key in need_opens and row["open_raw_unadjusted"].strip():
                    stock_opens[key] = row["open_raw_unadjusted"].strip()
    assert len(stock_opens) == len(need_opens)

    # 3. Compute the 40 new promoted candidate rows matching exact v6 schema
    promoted_counts_by_ek: Counter[str] = Counter()
    for r in to_promote:
        sym = r["symbol"].strip()
        ek = r["event_key"].strip()
        ed = r["entry_date"].strip()
        xd = r["exit_date"].strip()
        eff = v8_factor_map[ek]["effective_date"].strip()
        fac_str = v8_factor_map[ek]["adjustment_factor"].strip()
        fac_dec = Decimal(fac_str)
        e_open = Decimal(stock_opens[(sym, ed)])
        x_open = Decimal(stock_opens[(sym, xd)])
        be = bench_map[ed]
        bx = bench_map[xd]

        stk_bp = _bp(x_open, e_open * fac_dec)
        b_px_bp = _bp(Decimal(bx["taiex_price_index_open"]), Decimal(be["taiex_price_index_open"]))
        b_tr_bp = _bp(Decimal(bx["total_return_index_open_proxy"]), Decimal(be["total_return_index_open_proxy"]))
        ex_px_bp = stk_bp - b_px_bp
        ex_tr_bp = stk_bp - b_tr_bp

        cand_rows.append({
            "sample_id": r["sample_id"],
            "decision_date": r["decision_date"],
            "decision_at": r["decision_at"],
            "symbol": sym,
            "entry_date": ed,
            "exit_date": xd,
            "event_key": ek,
            "source_event_id": r["source_event_id"],
            "event_type": v8_factor_map[ek]["event_type"],
            "action_label": r["action_label"],
            "effective_date": eff,
            "sample_event_count": r["sample_event_count"],
            "entry_stock_open_raw": stock_opens[(sym, ed)],
            "exit_stock_open_raw": stock_opens[(sym, xd)],
            "entry_taiex_price_index_open": be["taiex_price_index_open"],
            "exit_taiex_price_index_open": bx["taiex_price_index_open"],
            "entry_taiex_total_return_open_proxy": be["total_return_index_open_proxy"],
            "exit_taiex_total_return_open_proxy": bx["total_return_index_open_proxy"],
            "benchmark_total_return_open_proxy_basis": "tri_close_x_taiex_open_div_taiex_close",
            "parent_adjustment_factor": fac_str,
            "candidate_stock_action_factor_product_decimal": fac_str,
            "parent_label_status": r["parent_label_status"],
            "parent_forward_excess_return_total_return_bp": "",
            "candidate_label_status": "research_candidate_scoped_action_total_return_excess",
            "candidate_label_available_at": f"{xd}T09:05:00+08:00",
            "candidate_stock_total_return_bp": str(stk_bp),
            "candidate_benchmark_price_return_bp": str(b_px_bp),
            "candidate_forward_excess_return_price_index_bp": str(ex_px_bp),
            "candidate_benchmark_total_return_bp": str(b_tr_bp),
            "candidate_forward_excess_return_total_return_bp": str(ex_tr_bp),
            "terms_package_sha256": terms_pkg_by_ek[ek],
            "terms_event_state": "official_tpex_event_exact_mops_t05st01_or_t108sb22_cash_comp_verified",
            "historical_pit_qualified": "False",
        })
        promoted_counts_by_ek[ek] += 1

    cand_rows.sort(key=lambda x: (x["decision_date"], x["symbol"], x["sample_id"]))
    assert len(cand_rows) == 5980

    # Update event_coverage_summary for the 3 promoted & 2 reclassified events
    updated_cov_rows: list[dict[str, str]] = []
    for r in cov_rows:
        ek = r["event_key"].strip()
        nr = dict(r)
        if ek in PROMOTE_CASH_CONFIRMED_EKS:
            n_prom = promoted_counts_by_ek[ek]
            nr["v6_net_new_pairs"] = str(int(nr["v6_net_new_pairs"]) + n_prom)
            nr["remaining_blocked_pairs"] = "0"
            nr["terms_kind"] = "p2_v7_mops_t05st01_t108sb22_cash_comp_verified"
            nr["terms_event_state"] = "official_tpex_event_exact_mops_t05st01_or_t108sb22_cash_comp_verified"
            nr["terms_package_sha256"] = terms_pkg_by_ek[ek]
            nr["source_desc"] = f"{mops_res[ek]['matched_detail']['path']}+{t05_raw_by_ek[ek]['raw_path']}"
        elif ek in RECLASSIFY_POS_EMP_EKS:
            nr["terms_event_state"] = RECLASSIFY_POS_EMP_EKS[ek]
            nr["terms_package_sha256"] = t05_raw_by_ek[ek]["raw_sha256"]
            nr["source_desc"] = t05_raw_by_ek[ek]["raw_path"]
        updated_cov_rows.append(nr)

    # 4. Build unresolved_scope_summary.json & reconciliation metadata
    unres_by_reason: Counter[str] = Counter(r["resolution_blocker"].strip() for r in remaining_unres)
    unres_events_by_reason: dict[str, set[str]] = {}
    for r in remaining_unres:
        unres_events_by_reason.setdefault(r["resolution_blocker"].strip(), set()).add(r["event_key"].strip())

    scope_summary = {
        "schema_version": "baldr.arena.rights_unresolved_scope_summary.v7",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "parent_v6_sha256": input_shas[V6_ZIP.name],
        "row_grain_counts": {
            "v6_inherited_candidate_rows": 5940,
            "v7_net_new_cash_comp_verified_rows": 40,
            "v7_total_scoped_candidate_rows": 5980,
            "remaining_unresolved_rows": 1713,
        },
        "reconcile_v6_check": "5940 + 40 = 5980; 1753 - 40 = 1713",
        "remaining_unresolved_pairs_by_reason": dict(sorted(unres_by_reason.items())),
        "remaining_unresolved_events_by_reason": {k: len(v) for k, v in sorted(unres_events_by_reason.items())},
        "v6_71_73_76_81_reconciliation": {
            "v6_unresolved_tpex_missing_emp_events": 76,
            "v6_unresolved_tpex_missing_emp_pairs": 1037,
            "v6_unresolved_tpex_all_blockers_events": 81,
            "v6_unresolved_tpex_all_blockers_pairs": 1100,
            "v6_coverage_summary_missing_emp_tag_rows": 81,
            "extra_5_already_in_v4_zero_remaining_pairs": {"4123:2015-09-07": 2, "6469:2022-08-02": 15, "6472:2022-08-30": 20, "6472:2023-08-10": 20, "6547:2022-08-03": 18},
            "last_4_v4_pairs_sum": 73,
            "erroneous_71_origin": "76 - 5 double subtraction instead of 81 - 5 = 76",
            "v7_post_promotion_tpex_unproven_zero_events": len(unres_events_by_reason.get("tpex_missing_explicit_employee_stock_bonus_zero_proof", set())),
            "v7_post_promotion_tpex_unproven_zero_pairs": unres_by_reason.get("tpex_missing_explicit_employee_stock_bonus_zero_proof", 0),
        },
        "qualification_flags": {
            "formal_label_eligible_rows_added": 0,
            "historical_pit_qualified": False,
        },
    }

    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            def _write_member(arcname: str, payload: bytes) -> str:
                info = ZipInfo(arcname, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
                return _sha256_bytes(payload)

            cand_bytes = _csv_bytes(cand_fields, cand_rows)
            unres_bytes = _csv_bytes(unres_fields, remaining_unres)
            cov_bytes = _csv_bytes(cov_fields, updated_cov_rows)
            scope_bytes = (json.dumps(scope_summary, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

            c_sha = _write_member("rights_label_candidates.csv", cand_bytes)
            u_sha = _write_member("unresolved_event_windows.csv", unres_bytes)
            cv_sha = _write_member("event_coverage_summary.csv", cov_bytes)
            s_sha = _write_member("unresolved_scope_summary.json", scope_bytes)

            manifest = {
                "schema_version": "baldr.arena.rights_label_candidates.v7",
                "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": "research_candidate_scoped_action_total_return_only",
                "historical_pit_qualified": False,
                "inputs": input_shas,
                "counts": {
                    "rights_label_candidates_rows": len(cand_rows),
                    "v6_inherited_rows": 5940,
                    "v7_net_new_rows": 40,
                    "unresolved_event_windows_rows": len(remaining_unres),
                },
                "artifacts": {
                    "rights_label_candidates.csv": {"sha256": c_sha, "rows": len(cand_rows)},
                    "unresolved_event_windows.csv": {"sha256": u_sha, "rows": len(remaining_unres)},
                    "event_coverage_summary.csv": {"sha256": cv_sha, "rows": len(updated_cov_rows)},
                    "unresolved_scope_summary.json": {"sha256": s_sha},
                },
            }
            m_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            _write_member("manifest.json", m_bytes)

            readme_md = "\n".join([
                "# Arena Rights Label Candidates v7 (P2 Gap Reduction Supplement)",
                "",
                "- 不可變繼承 `v6` 全數 `5,940` 列候選（原 `v6` ZIP 保持不變），於本版安全增補 `3` 件 / `40` 組具 MOPS `t05st01` 與 `t108sb22` 明確全數現金員工酬勞證據與 TPEx 官方公式一致之 TPEx 配對（`3548:2016-09-06`、`4162:2016-07-25`、`8044:2016-08-10`），總候選升至 `5,980` 列，未解降為 `1,713` 列。",
                "- 另依 MOPS `t05st01` 確認 `4979:2014-08-25`（9 組）與 `5904:2022-07-20`（2 組）確有正數員工股票紅利，維持 blocked 並更正原因分類；剩餘未解中屬 TPEx 未證實員工分紅為 0 者為 `71` 件 / `986` 組。",
            ]) + "\n"
            _write_member("README.md", readme_md.encode("utf-8"))

        with ZipFile(zip_path) as check_zf:
            bad = check_zf.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")
        zip_sha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zip_sha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(m_bytes)
        (staging / "unresolved_scope_summary.json").write_bytes(scope_bytes)
        receipt = {
            "status": "built_rights_label_candidates_v7",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zip_sha,
            "output_zip_bytes": zip_path.stat().st_size,
            "rights_label_candidates_rows": len(cand_rows),
            "unresolved_event_windows_rows": len(remaining_unres),
            "v7_promoted_events": dict(sorted(promoted_counts_by_ek.items())),
        }
        (staging / "build_receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        if OUTPUT_DIR.exists():
            raise FileExistsError(OUTPUT_DIR)
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(receipt, ensure_ascii=False), flush=True)
        return 0
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
