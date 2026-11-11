"""盤點 Baldr 首輪 E0-E3 九大剩餘缺口與既有原始來源對照（唯讀）。

本工具不修改任何既有不可變 ZIP（v12/v8/v4/v5/4743 v2/audit144/reconciliation v1），
亦不重算或升級 formal label-eligible。僅將九大查核範圍的精確鍵值、配對與來源狀態
輸出至工作目錄，供後續官方來源查核與新版本打包使用。
"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
from typing import Any
import zipfile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
FA_DATA_TWT49U = Path(
    r"F:\Min\Python\Project\FA_Data\output\release_v4\official_market_events\runs"
    r"\official-market-events-7f720e66aa7a1001a2b8f014\raw\twse.TWT49U.ex_right_dividend_result"
)

V12_ZIP = OUTPUT / "ml_arena_observed_population_20261108_v12" / "arena_observed_population_v12_colab.zip"
V8_ZIP = OUTPUT / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
FWD_ZIP = OUTPUT / "ml_arena_liquid150_forward_price_path_20261109_v1" / "arena_liquid150_forward_price_path_v1.zip"
ACTION_PATH_ZIP = OUTPUT / "ml_arena_liquid150_action_path_coverage_20261109_v2" / "arena_liquid150_action_path_coverage_v2.zip"
E0E3_V4_ZIP = OUTPUT / "ml_arena_cross_market_e0_e3_input_bundle_20261109_v4" / "arena_cross_market_e0_e3_input_bundle_v4.zip"
V4_SIDECAR_ZIP = OUTPUT / "arena_rights_label_candidates_20261111_v4.zip"
V4743_ZIP = OUTPUT / "arena_tpex_rights_label_candidates_4743_20140825_v2.zip"
AUDIT144_ZIP = OUTPUT / "arena_twse_twt49u_quan_144_terms_audit_20261111_v1.zip"
V5_SIDECAR_ZIP = OUTPUT / "arena_rights_label_candidates_20261111_v5.zip"
RECON_ZIP = OUTPUT / "arena_rights_and_open_status_reconciliation_20261111_v1.zip"
SPOTCHECK_JSON = OUTPUT / "tasks" / "baldr-arena-data-completion-20261108-01" / "evidence" / "open_daily_endpoint_spotcheck_v1_readback.json"
TPEX_EXRIGHT_DIR = OUTPUT / "tpex_exright_history_2014_20261108_v1" / "raw"

WORK_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "phase1_inventory"

ROC_YMD_RE = re.compile(r"^(\d{2,3})年(\d{2})月(\d{2})日$")
ROC_SLASH_RE = re.compile(r"^(\d{2,3})/(\d{2})/(\d{2})$")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _parse_roc_date(text: str) -> str:
    s = str(text or "").strip()
    m1 = ROC_YMD_RE.match(s)
    if m1:
        y, m, d = int(m1.group(1)) + 1911, int(m1.group(2)), int(m1.group(3))
        return f"{y:04d}-{m:02d}-{d:02d}"
    m2 = ROC_SLASH_RE.match(s)
    if m2:
        y, m, d = int(m2.group(1)) + 1911, int(m2.group(2)), int(m2.group(3))
        return f"{y:04d}-{m:02d}-{d:02d}"
    return s


def _pos_dec_str(raw: str | None) -> str | None:
    if raw is None:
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


def _read_zip_csv(z: zipfile.ZipFile, member: str) -> list[dict[str, str]]:
    with z.open(member) as raw:
        if member.endswith(".gz"):
            with gzip.open(raw, "rt", encoding="utf-8-sig", newline="") as f:
                return list(csv.DictReader(f))
        with io.TextIOWrapper(raw, encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))


def _load_fa_twt49u() -> tuple[dict[tuple[str, str], dict[str, Any]], dict[int, int]]:
    rows_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    counts_by_year: dict[int, int] = {}
    if not FA_DATA_TWT49U.exists():
        return rows_by_key, counts_by_year
    for year_dir in sorted(FA_DATA_TWT49U.glob("year=*")):
        resp_path = year_dir / "response.json"
        if not resp_path.exists():
            continue
        year = int(year_dir.name.split("=")[1])
        payload = json.loads(resp_path.read_text(encoding="utf-8"))
        fields = payload.get("fields", [])
        data = payload.get("data", [])
        counts_by_year[year] = len(data)
        for rec in data:
            row_map = dict(zip(fields, rec))
            iso_dt = _parse_roc_date(row_map.get("資料日期", ""))
            sym = str(row_map.get("股票代號", "")).strip()
            key = (sym, iso_dt)
            rows_by_key[key] = {
                "year_file": year,
                "source": "FA_Data_twse_TWT49U",
                "iso_date": iso_dt,
                "symbol": sym,
                "fields": row_map,
            }
    return rows_by_key, counts_by_year


def _load_twt49u_2026_from_v12() -> tuple[dict[tuple[str, str], dict[str, Any]], int, str]:
    with zipfile.ZipFile(V12_ZIP) as z12:
        raw_bytes = z12.read("raw/twse_action_refresh_2026/twt49u_2026.json")
        sha = hashlib.sha256(raw_bytes).hexdigest()
        payload = json.loads(raw_bytes.decode("utf-8"))
    fields = payload.get("fields", [])
    data = payload.get("data", [])
    by_key: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in data:
        row_map = dict(zip(fields, rec))
        iso_dt = _parse_roc_date(row_map.get("資料日期", ""))
        sym = str(row_map.get("股票代號", "")).strip()
        by_key[(sym, iso_dt)] = {
            "source": "v12_twt49u_2026_json",
            "iso_date": iso_dt,
            "symbol": sym,
            "fields": row_map,
        }
    return by_key, len(data), sha


def _load_tpex_exright_raw() -> dict[tuple[str, str], list[dict[str, Any]]]:
    by_key: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for p in sorted(TPEX_EXRIGHT_DIR.glob("tpex_exright_result_*.json")):
        payload = json.loads(p.read_text(encoding="utf-8"))
        tables = payload.get("tables", [])
        if not tables:
            continue
        fields = tables[0].get("fields", [])
        for rec in tables[0].get("data", []):
            row_map = dict(zip(fields, rec))
            iso_dt = _parse_roc_date(row_map.get("除權息日期", ""))
            sym = str(row_map.get("代號", "")).strip()
            by_key[(sym, iso_dt)].append(
                {
                    "raw_file": p.name,
                    "iso_date": iso_dt,
                    "symbol": sym,
                    "fields": row_map,
                }
            )
    return dict(by_key)


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            w.writerow(r)


def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    print("[1/7] 載入基礎開盤與 benchmark 端點...")
    fwd_opens: dict[tuple[str, str], str] = {}
    with zipfile.ZipFile(FWD_ZIP) as zf:
        with gzip.open(zf.open("daily_prices_raw.csv.gz"), "rt", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                v = _pos_dec_str(r.get("open_raw_unadjusted"))
                if v is not None:
                    fwd_opens[(r["symbol"].strip(), r["date"].strip())] = v

    with zipfile.ZipFile(V8_ZIP) as z8:
        bench_dates: dict[str, dict[str, str]] = {}
        for r in _read_zip_csv(z8, "benchmark_daily_endpoints.csv.gz"):
            if _pos_dec_str(r.get("taiex_price_index_open")) and _pos_dec_str(r.get("total_return_index_open_proxy")):
                bench_dates[r["session_date"].strip()] = r

        rec_opens: dict[tuple[str, str], str] = {}
        for r in _read_zip_csv(z8, "target_audit/source_stock_open_endpoints_v1.csv.gz"):
            v = _pos_dec_str(r.get("stock_open"))
            if v is not None:
                rec_opens[(r["symbol"].strip(), r["session_date"].strip())] = v

        open_cap_rows: dict[tuple[str, str], dict[str, str]] = {}
        for r in _read_zip_csv(z8, "source_recovery/open_capture_endpoint_candidates.csv"):
            sym_d = (r["symbol"].strip(), r["session_date"].strip())
            open_cap_rows[sym_d] = r
            v = _pos_dec_str(r.get("candidate_stock_open"))
            if v is not None:
                rec_opens[sym_d] = v

        v8_rights = _read_zip_csv(z8, "rights_unknown_sample_events.csv.gz")
        v8_rights_sids = {r["sample_id"] for r in v8_rights}

        # Stream v8 matrix once for target subsets (including stale ledger sample_ids in v8_rights)
        with gzip.open(z8.open("arena_liquid150_full_candidate_matrix.csv.gz"), "rt", encoding="utf-8-sig", newline="") as f:
            matrix_reader = csv.DictReader(f)
            matrix_needed_by_sid: dict[str, dict[str, str]] = {}
            label_status_counts: Counter[str] = Counter()
            for r in matrix_reader:
                ls = r["label_status"]
                label_status_counts[ls] += 1
                sid = r["sample_id"]
                if sid in v8_rights_sids or ls in (
                    "excluded_rights_consideration_unknown_in_holding_window",
                    "missing_stock_open_endpoint",
                ):
                    matrix_needed_by_sid[sid] = {
                        "sample_id": sid,
                        "symbol": r["symbol"],
                        "decision_date": r["decision_date"],
                        "entry_date": r["entry_date"],
                        "exit_date": r["exit_date"],
                        "label_status": ls,
                        "label_available_at": r["label_available_at"],
                        "action_event_count_holding20": r["action_event_count_holding20"],
                        "issuer_identity_venue_at_decision_candidate": r.get("issuer_identity_venue_at_decision_candidate", ""),
                        "open_recovery_source": r.get("open_recovery_source", ""),
                        "adjustment_factor": r.get("adjustment_factor", ""),
                    }

    def open_lookup(sym: str, dt: str) -> tuple[str | None, str]:
        k = (sym, dt)
        if k in fwd_opens:
            return fwd_opens[k], "fwd_daily_prices_raw"
        if k in rec_opens:
            return rec_opens[k], "v8_recovered_opens"
        cap = open_cap_rows.get(k)
        if cap:
            return None, f"open_capture_candidate_status:{cap['candidate_open_status']}"
        return None, "missing_in_fwd_and_v8"

    print("[2/7] 載入 reconciliation v1, v5, audit144, action_path_coverage_v2 與原始 TWT49U/TPEx...")
    with zipfile.ZipFile(RECON_ZIP) as zr:
        recon_events = _read_zip_csv(zr, "rights_unknown_event_status_505.csv.gz")
        recon_rights_rows = _read_zip_csv(zr, "rights_unknown_row_status_7690.csv.gz")
        recon_missing_2683 = _read_zip_csv(zr, "missing_open_endpoint_row_status_2683.csv.gz")

    with zipfile.ZipFile(V5_SIDECAR_ZIP) as zv5:
        v5_candidates = _read_zip_csv(zv5, "rights_label_candidates.csv")
        v5_unresolved = _read_zip_csv(zv5, "unresolved_event_windows.csv")

    with zipfile.ZipFile(AUDIT144_ZIP) as za:
        audit144 = {r["event_key"]: r for r in _read_zip_csv(za, "twt49u_quan_144_event_audit.csv")}
        scope144 = json.loads(za.read("twt49u_quan_scope_index.json").decode("utf-8"))

    # Load action_path_coverage_v2 crosswalk for multi-action windows and 2008-zero-event windows
    with zipfile.ZipFile(ACTION_PATH_ZIP) as zap:
        ap_groups = {r["action_event_group_id"]: r for r in _read_zip_csv(zap, "action_event_groups_in_path_universe.csv.gz")}
        ap_sample_events_by_sid: dict[str, list[dict[str, Any]]] = defaultdict(list)
        with gzip.open(zap.open("sample_window_action_event_crosswalk.csv.gz"), "rt", encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                g = ap_groups.get(r["action_event_group_id"], {})
                ap_sample_events_by_sid[r["sample_id"]].append(
                    {
                        "action_event_group_id": r["action_event_group_id"],
                        "effective_date": r["effective_date"],
                        "mapped_taiex_session_date": r["mapped_taiex_session_date"],
                        "event_session_mapping_status": r["event_session_mapping_status"],
                        "venue": g.get("venue", ""),
                        "event_type_values_json": g.get("event_type_values_json", ""),
                        "action_label_values_json": g.get("action_label_values_json", ""),
                        "candidate_resolution_status": r["candidate_resolution_status"],
                        "candidate_factor_values_json": g.get("candidate_factor_values_json", ""),
                        "rights_consideration_unknown_any": r["rights_consideration_unknown_any"],
                        "source_names_json": g.get("source_names_json", ""),
                        "source_event_ids_json": r["source_event_ids_json"],
                    }
                )

    fa_twt49u, fa_counts_by_year = _load_fa_twt49u()
    twt49u_2026_v12, twt49u_2026_nrows, twt49u_2026_sha = _load_twt49u_2026_from_v12()
    tpex_raw_by_key = _load_tpex_exright_raw()

    # Load all corporate_action_factors_all_sources from v12 for window scanning (Bucket 2, 4, 8)
    print("[3/7] 載入 v12 corporate_action_factors_all_sources...")
    with zipfile.ZipFile(V12_ZIP) as z12:
        v12_factors = _read_zip_csv(z12, "corporate_action_factors_all_sources.csv.gz")
    v12_factors_by_sym: dict[str, list[dict[str, str]]] = defaultdict(list)
    for fr in v12_factors:
        v12_factors_by_sym[fr["symbol"].strip()].append(fr)

    spotcheck_data = json.loads(SPOTCHECK_JSON.read_text(encoding="utf-8"))
    spotcheck_keys = {(x["symbol"], x["session_date"]): x for x in spotcheck_data.get("keys", [])}

    # --- Bucket 1: TWSE 權 non-exact 16 events / 292 pairs ---
    print("[4/7] 整理 Bucket 1, 2, 3, 4...")
    non_exact_unres_by_ek: dict[str, list[dict[str, str]]] = defaultdict(list)
    multi_action_unres_by_ek: dict[str, list[dict[str, str]]] = defaultdict(list)
    missing_open_unres_by_ek: dict[str, list[dict[str, str]]] = defaultdict(list)
    for r in v5_unresolved:
        blk = r["resolution_blocker"]
        if blk.startswith("twt49u_detail_terms_not_exact_reconciled:"):
            non_exact_unres_by_ek[r["event_key"]].append(r)
        elif blk == "multi_action_window_requires_all_window_actions_verified":
            multi_action_unres_by_ek[r["event_key"]].append(r)
        elif blk == "required_stock_open_endpoint_missing_in_pinned_sources":
            missing_open_unres_by_ek[r["event_key"]].append(r)

    bucket1_events = []
    for ek, pairs in sorted(non_exact_unres_by_ek.items()):
        ar = audit144[ek]
        sym, eff = ek.split(":")
        ep_issues = []
        for pr in pairs:
            m = matrix_needed_by_sid[pr["sample_id"]]
            en_v, en_s = open_lookup(sym, m["entry_date"])
            ex_v, ex_s = open_lookup(sym, m["exit_date"])
            if not (en_v and ex_v):
                ep_issues.append({"sample_id": pr["sample_id"], "entry": en_s, "exit": ex_s})
        bucket1_events.append(
            {
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "pair_count": len(pairs),
                "formula_status": ar["formula_status"],
                "terms_kind": ar["terms_kind"],
                "detail_query_key": ar["detail_key"],
                "http_status": ar["http_status"],
                "raw_response_path": ar["raw_response_path"],
                "raw_response_sha256": ar["raw_response_sha256"],
                "pre_event_close": ar["pre_event_close"],
                "published_reference_price": ar["published_reference_price"],
                "published_right_value": ar["published_right_value"],
                "theoretical_reference_price_decimal": ar["theoretical_reference_price_decimal"],
                "theoretical_right_value_decimal": ar["theoretical_right_value_decimal"],
                "A_free_stock_per_1000": ar["A_free_stock_per_1000"],
                "B_employee_bonus": ar["B_employee_bonus"],
                "C_cash_increase_shares": ar["C_cash_increase_shares"],
                "subscription_price_per_share": ar["subscription_price_per_share"],
                "c_existing_holder_subscription_shares": ar["c_existing_holder_subscription_shares"],
                "s_existing_holder_sub_per_1000": ar["s_existing_holder_sub_per_1000"],
                "ref_price_abs_diff": ar["ref_price_abs_diff"],
                "right_value_abs_diff": ar["right_value_abs_diff"],
                "parent_factor_matches_twt49u_ratio": ar["parent_factor_matches_twt49u_ratio"],
                "endpoint_issues_count": len(ep_issues),
                "endpoint_issues": ep_issues,
                "multi_action_pairs_in_group": sum(
                    1 for pr in pairs if int(matrix_needed_by_sid[pr["sample_id"]]["action_event_count_holding20"]) > 1
                ),
                "sample_ids": [pr["sample_id"] for pr in pairs],
            }
        )

    # --- Bucket 2: TWSE 權 multi-action holding windows (7 events / 44 pairs) ---
    bucket2_events = []
    bucket2_pair_rows = []
    for ek, pairs in sorted(multi_action_unres_by_ek.items()):
        ar = audit144[ek]
        sym, eff = ek.split(":")
        ev_pairs = []
        for pr in pairs:
            sid = pr["sample_id"]
            m = matrix_needed_by_sid[sid]
            en_v, en_s = open_lookup(sym, m["entry_date"])
            ex_v, ex_s = open_lookup(sym, m["exit_date"])
            win_actions = ap_sample_events_by_sid.get(sid, [])
            co_events = [
                {
                    "effective_date": wa["effective_date"],
                    "mapped_taiex_session_date": wa["mapped_taiex_session_date"],
                    "venue": wa["venue"],
                    "event_type": wa["event_type_values_json"],
                    "action_label": wa["action_label_values_json"],
                    "factor_values": wa["candidate_factor_values_json"],
                    "rights_unknown": wa["rights_consideration_unknown_any"],
                    "resolution_status": wa["candidate_resolution_status"],
                    "source_names": wa["source_names_json"],
                    "source_event_ids": wa["source_event_ids_json"],
                }
                for wa in win_actions
            ]
            # Also check raw v8 rights pairs sharing same sample_id
            v8_sid_rights = [
                {
                    "effective_date": rr["effective_date"],
                    "action_label": rr["action_label"],
                    "venue": rr["venue"],
                    "source_event_id": rr["source_event_id"],
                }
                for rr in v8_rights
                if rr["sample_id"] == sid
            ]
            item = {
                "event_key": ek,
                "sample_id": sid,
                "symbol": sym,
                "decision_date": m["decision_date"],
                "entry_date": m["entry_date"],
                "exit_date": m["exit_date"],
                "action_event_count_holding20": int(m["action_event_count_holding20"]),
                "entry_open_source": en_s,
                "entry_open": en_v or "",
                "exit_open_source": ex_s,
                "exit_open": ex_v or "",
                "window_actions_from_action_path_v2": co_events,
                "v8_rights_events_for_sample": v8_sid_rights,
            }
            ev_pairs.append(item)
            bucket2_pair_rows.append(
                {
                    "event_key": ek,
                    "sample_id": sid,
                    "symbol": sym,
                    "entry_date": m["entry_date"],
                    "exit_date": m["exit_date"],
                    "action_event_count_holding20": m["action_event_count_holding20"],
                    "co_event_summary": "; ".join(
                        f"{w['mapped_taiex_session_date']}:{w['venue']}:{w['action_label']}:{w['factor_values']}(unk={w['rights_unknown']})"
                        for w in co_events
                    ),
                    "entry_open": en_v or "",
                    "exit_open": ex_v or "",
                }
            )
        bucket2_events.append(
            {
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "pair_count": len(pairs),
                "twt49u_formula_verified": ar["formula_verified"],
                "pairs": ev_pairs,
            }
        )

    # --- Bucket 3: TWSE 2886:2023-12-08 (4 missing exit opens) ---
    bucket3_rows = []
    for ek, pairs in sorted(missing_open_unres_by_ek.items()):
        sym, eff = ek.split(":")
        for pr in pairs:
            sid = pr["sample_id"]
            m = matrix_needed_by_sid[sid]
            en_v, en_s = open_lookup(sym, m["entry_date"])
            ex_v, ex_s = open_lookup(sym, m["exit_date"])
            bucket3_rows.append(
                {
                    "event_key": ek,
                    "sample_id": sid,
                    "symbol": sym,
                    "decision_date": m["decision_date"],
                    "entry_date": m["entry_date"],
                    "exit_date": m["exit_date"],
                    "action_event_count_holding20": m["action_event_count_holding20"],
                    "entry_open": en_v,
                    "entry_open_source": en_s,
                    "exit_open": ex_v,
                    "exit_open_source": ex_s,
                    "open_cap_row": open_cap_rows.get((sym, m["exit_date"])),
                    "benchmark_entry_present": m["entry_date"] in bench_dates,
                    "benchmark_exit_present": m["exit_date"] in bench_dates,
                }
            )

    # --- Bucket 4: 4 baseline keyless TWSE 權 events / 42 pairs ---
    keyless_events_rows = [
        r for r in recon_events if r["event_disposition"] == "excluded_4_baseline_keyless_events"
    ]
    bucket4_events = []
    for kr in keyless_events_rows:
        sym = kr["symbol"]
        eff = kr["effective_date"]
        ek = kr["event_key"]
        v8_pairs_ev = [
            r for r in v8_rights if r["venue"] == "TWSE" and r["symbol"] == sym and r["effective_date"] == eff
        ]
        fa_match = fa_twt49u.get((sym, eff))
        v12_match = twt49u_2026_v12.get((sym, eff))
        pair_details = []
        for rr in v8_pairs_ev:
            sid = rr["sample_id"]
            m = matrix_needed_by_sid[sid]
            en_v, en_s = open_lookup(sym, m["entry_date"])
            ex_v, ex_s = open_lookup(sym, m["exit_date"])
            pair_details.append(
                {
                    "sample_id": sid,
                    "decision_date": m["decision_date"],
                    "entry_date": m["entry_date"],
                    "exit_date": m["exit_date"],
                    "action_event_count_holding20": int(m["action_event_count_holding20"]),
                    "entry_open": en_v,
                    "entry_open_source": en_s,
                    "exit_open": ex_v,
                    "exit_open_source": ex_s,
                    "benchmark_entry_present": m["entry_date"] in bench_dates,
                    "benchmark_exit_present": m["exit_date"] in bench_dates,
                    "window_actions_count": len(ap_sample_events_by_sid.get(sid, [])),
                }
            )
        bucket4_events.append(
            {
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "source_event_id": kr["source_event_id"],
                "pair_count": len(v8_pairs_ev),
                "fa_data_twt49u_match": bool(fa_match),
                "v12_twt49u_2026_match": v12_match["fields"] if v12_match else None,
                "v8_raw_fields_sample": json.loads(v8_pairs_ev[0]["raw_fields_json"]) if v8_pairs_ev else None,
                "v8_adjustment_factor": v8_pairs_ev[0]["adjustment_factor"] if v8_pairs_ev else None,
                "pairs_endpoint_complete": sum(
                    1 for p in pair_details if p["entry_open"] and p["exit_open"] and p["benchmark_entry_present"] and p["benchmark_exit_present"]
                ),
                "pairs_single_action": sum(1 for p in pair_details if p["action_event_count_holding20"] == 1),
                "pairs": pair_details,
            }
        )

    # --- Bucket 5: TWSE 權息 (251 original / 250 remaining after 1101) ---
    print("[5/7] 整理 Bucket 5 (TWSE 權息) 與 Bucket 6 (TPEx)...")
    twse_quanxi_by_ek: dict[str, list[dict[str, str]]] = defaultdict(list)
    for rr in v8_rights:
        if rr["venue"] == "TWSE" and rr["action_label"] == "權息":
            twse_quanxi_by_ek[f"{rr['symbol']}:{rr['effective_date']}"].append(rr)

    bucket5_events = []
    bucket5_summary_counts: Counter[str] = Counter()
    for ek, rr_list in sorted(twse_quanxi_by_ek.items()):
        sym, eff = ek.split(":")
        is_1101 = ek == "1101:2018-07-26"
        fa_match = fa_twt49u.get((sym, eff))
        v12_match = twt49u_2026_v12.get((sym, eff))
        twt_fields = (v12_match or fa_match or {}).get("fields")
        detail_key = str((twt_fields or {}).get("詳細資料", "")).strip()
        single_cnt = 0
        multi_cnt = 0
        ep_ok_cnt = 0
        missing_ep_keys = []
        bench_miss_cnt = 0
        for rr in rr_list:
            sid = rr["sample_id"]
            m = matrix_needed_by_sid[sid]
            acnt = int(m["action_event_count_holding20"])
            if acnt == 1:
                single_cnt += 1
            else:
                multi_cnt += 1
            en_v, _ = open_lookup(sym, m["entry_date"])
            ex_v, _ = open_lookup(sym, m["exit_date"])
            if not en_v:
                missing_ep_keys.append(f"entry:{sym}:{m['entry_date']}")
            if not ex_v:
                missing_ep_keys.append(f"exit:{sym}:{m['exit_date']}")
            b_ok = (m["entry_date"] in bench_dates) and (m["exit_date"] in bench_dates)
            if not b_ok:
                bench_miss_cnt += 1
            if en_v and ex_v and b_ok:
                ep_ok_cnt += 1
        bucket5_summary_counts["total_events"] += 1
        bucket5_summary_counts["total_pairs"] += len(rr_list)
        if not is_1101:
            bucket5_summary_counts["remaining_events"] += 1
            bucket5_summary_counts["remaining_pairs"] += len(rr_list)
            if detail_key:
                bucket5_summary_counts["remaining_events_with_twt49u_detail_key"] += 1
            else:
                bucket5_summary_counts["remaining_events_missing_twt49u_detail_key"] += 1
        bucket5_events.append(
            {
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "handled_in_v4": is_1101,
                "source_event_id": rr_list[0]["source_event_id"],
                "pair_count": len(rr_list),
                "single_action_pairs": single_cnt,
                "multi_action_pairs": multi_cnt,
                "endpoint_and_bench_ok_pairs": ep_ok_cnt,
                "missing_open_endpoint_keys": sorted(set(missing_ep_keys)),
                "bench_missing_pairs": bench_miss_cnt,
                "twt49u_source": "v12_twt49u_2026_json" if v12_match else ("FA_Data_twse_TWT49U" if fa_match else "MISSING"),
                "detail_query_key": detail_key,
                "pre_close": (twt_fields or {}).get("除權息前收盤價", ""),
                "pub_ref_price": (twt_fields or {}).get("除權息參考價", ""),
                "pub_val": (twt_fields or {}).get("權值+息值", ""),
                "v8_adjustment_factor": rr_list[0]["adjustment_factor"],
            }
        )

    # --- Bucket 6: TPEx unresolved scope ---
    tpex_by_ek: dict[str, list[dict[str, str]]] = defaultdict(list)
    v8_rights_matrix_status_xref: Counter[str] = Counter()
    for rr in v8_rights:
        cur_ls = matrix_needed_by_sid[rr["sample_id"]]["label_status"]
        v8_rights_matrix_status_xref[f"{rr['venue']}|{rr['action_label']}|{cur_ls}"] += 1
        if rr["venue"] == "TPEx":
            tpex_by_ek[f"{rr['symbol']}:{rr['effective_date']}"].append(rr)

    bucket6_events = []
    bucket6_counts: Counter[str] = Counter()
    for ek, rr_list in sorted(tpex_by_ek.items()):
        sym, eff = ek.split(":")
        action_label = rr_list[0]["action_label"]
        handled_before = ek in ("4114:2014-08-15", "4743:2014-08-25")
        raw_matches = tpex_raw_by_key.get((sym, eff), [])
        emp_bonus_vals = [m["fields"].get("員工紅利轉增資", "") for m in raw_matches]
        cash_inc_vals = [m["fields"].get("現金增資股數", "") for m in raw_matches]
        free_vals = [m["fields"].get("每仟股無償配股", "") for m in raw_matches]
        cash_div_vals = [m["fields"].get("現金股利", "") for m in raw_matches]
        single_cnt = 0
        multi_cnt = 0
        ep_ok_cnt = 0
        still_excluded_cnt = 0
        cur_status_breakdown: Counter[str] = Counter()
        missing_ep_keys = []
        for rr in rr_list:
            sid = rr["sample_id"]
            m = matrix_needed_by_sid[sid]
            cur_status_breakdown[m["label_status"]] += 1
            if m["label_status"] == "excluded_rights_consideration_unknown_in_holding_window":
                still_excluded_cnt += 1
            if int(m["action_event_count_holding20"]) == 1:
                single_cnt += 1
            else:
                multi_cnt += 1
            en_v, _ = open_lookup(sym, m["entry_date"])
            ex_v, _ = open_lookup(sym, m["exit_date"])
            if not en_v:
                missing_ep_keys.append(f"entry:{sym}:{m['entry_date']}")
            if not ex_v:
                missing_ep_keys.append(f"exit:{sym}:{m['exit_date']}")
            if en_v and ex_v and (m["entry_date"] in bench_dates) and (m["exit_date"] in bench_dates):
                ep_ok_cnt += 1
        bucket6_counts[f"total_events:{action_label}"] += 1
        bucket6_counts[f"total_pairs:{action_label}"] += len(rr_list)
        if not handled_before:
            bucket6_counts[f"remaining_events:{action_label}"] += 1
            bucket6_counts[f"remaining_pairs:{action_label}"] += len(rr_list)
            bucket6_counts[f"remaining_still_excluded_pairs:{action_label}"] += still_excluded_cnt
        bucket6_events.append(
            {
                "event_key": ek,
                "symbol": sym,
                "effective_date": eff,
                "action_label": action_label,
                "handled_before": handled_before,
                "pair_count": len(rr_list),
                "still_excluded_pairs": still_excluded_cnt,
                "v8_matrix_label_status_breakdown": dict(cur_status_breakdown),
                "single_action_pairs": single_cnt,
                "multi_action_pairs": multi_cnt,
                "endpoint_and_bench_ok_pairs": ep_ok_cnt,
                "missing_open_endpoint_keys": sorted(set(missing_ep_keys)),
                "tpex_raw_match_count": len(raw_matches),
                "tpex_cash_div": ";".join(cash_div_vals),
                "tpex_free_per_1000": ";".join(free_vals),
                "tpex_emp_bonus": ";".join(emp_bonus_vals),
                "tpex_cash_inc_shares": ";".join(cash_inc_vals),
                "tpex_raw_fields": raw_matches[0]["fields"] if raw_matches else None,
            }
        )

    # --- Bucket 7: Missing stock open endpoints (65 rows / 64 unique keys) + dedup with 2886 ---
    print("[6/7] 整理 Bucket 7 (64 缺失開盤鍵與 2886 去重)、Bucket 8 (2008 無事件窗口) 與 Bucket 9 (607+3)...")
    b7_rows_raw = [
        r for r in recon_missing_2683 if r["disposition_bucket"] == "blocked_stock_open_endpoint_missing"
    ]
    b9_607_rows = [
        r for r in recon_missing_2683 if r["disposition_bucket"] == "not_recomputed_incomplete_stock_open_endpoints"
    ]
    b9_3_rows = [
        r for r in recon_missing_2683 if r["disposition_bucket"] == "blocked_by_action_factor_or_rights_status"
    ]
    b8_2008_rows = [
        r for r in recon_missing_2683 if r["disposition_bucket"] == "blocked_zero_event_count_does_not_prove_factor_one"
    ]

    b7_keys_map: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in b7_rows_raw:
        sid = r["sample_id"]
        sym = r["symbol"]
        en_v, en_s = open_lookup(sym, r["entry_date"])
        ex_v, ex_s = open_lookup(sym, r["exit_date"])
        if en_v is None:
            b7_keys_map[(sym, r["entry_date"])].append({"sample_id": sid, "side": "entry", "status": en_s})
        if ex_v is None:
            b7_keys_map[(sym, r["exit_date"])].append({"sample_id": sid, "side": "exit", "status": ex_s})

    key_2886_set = {(r["symbol"], r["exit_date"]) for r in bucket3_rows}
    b7_keys_list = []
    for k, refs in sorted(b7_keys_map.items()):
        sym, dt = k
        sp = spotcheck_keys.get(k)
        oc = open_cap_rows.get(k)
        b7_keys_list.append(
            {
                "symbol": sym,
                "session_date": dt,
                "key_str": f"{sym}:{dt}",
                "row_occurrences": len(refs),
                "sample_refs": refs,
                "in_spotcheck_3": k in spotcheck_keys,
                "spotcheck_detail": sp,
                "v8_open_capture_candidate": oc,
                "overlaps_2886_4_keys": k in key_2886_set,
            }
        )

    # Check 607 incomplete missing open keys
    b9_607_missing_keys: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    b9_607_side_summary: Counter[str] = Counter()
    b9_607_details = []
    for r in b9_607_rows:
        sid = r["sample_id"]
        sym = r["symbol"]
        m = matrix_needed_by_sid[sid]
        en_v, en_s = open_lookup(sym, r["entry_date"])
        ex_v, ex_s = open_lookup(sym, r["exit_date"])
        b9_607_side_summary[f"entry={r['entry_candidate_status']}|exit={r['exit_candidate_status']}"] += 1
        if en_v is None:
            b9_607_missing_keys[(sym, r["entry_date"])].append({"sample_id": sid, "side": "entry"})
        if ex_v is None:
            b9_607_missing_keys[(sym, r["exit_date"])].append({"sample_id": sid, "side": "exit"})
        b9_607_details.append(
            {
                "sample_id": sid,
                "symbol": sym,
                "decision_date": r["decision_date"],
                "entry_date": r["entry_date"],
                "exit_date": r["exit_date"],
                "action_event_count_holding20": r["action_event_count_holding20"],
                "entry_candidate_status": r["entry_candidate_status"],
                "exit_candidate_status": r["exit_candidate_status"],
                "twse_action_gap_target_status": r["twse_action_gap_target_status"],
                "open_recovery_source": m["open_recovery_source"],
                "entry_open_lookup": en_s,
                "exit_open_lookup": ex_s,
            }
        )

    b9_3_details = []
    for r in b9_3_rows:
        sid = r["sample_id"]
        m = matrix_needed_by_sid[sid]
        b9_3_details.append(
            {
                "recon_row": r,
                "v8_matrix": m,
                "action_path_events": ap_sample_events_by_sid.get(sid, []),
                "v8_rights_rows": [x for x in v8_rights if x["sample_id"] == sid],
            }
        )

    # Scan Bucket 8 (2,008 zero-event windows) against ALL available v12 sources & twt49u_2026 / FA_Data / TPEx raw
    print("[7/7] 掃描 Bucket 8 (2,008 零事件窗口) 是否有額外官方來源命中...")
    b8_hits_v12 = []
    b8_hits_ap = []
    b8_hits_twt49u26 = []
    b8_hits_tpex_raw = []
    # Index twt49u_2026 & tpex_raw by symbol for fast window check
    twt49u_2026_by_sym: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (s, dt), rec in twt49u_2026_v12.items():
        twt49u_2026_by_sym[s].append(rec)
    tpex_raw_by_sym: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for (s, dt), recs in tpex_raw_by_key.items():
        tpex_raw_by_sym[s].extend(recs)

    b8_rows_compact = []
    b8_status_breakdown: Counter[str] = Counter()
    for r in b8_2008_rows:
        sid = r["sample_id"]
        sym = r["symbol"]
        en = r["entry_date"]
        ex = r["exit_date"]
        m = matrix_needed_by_sid[sid]
        b8_status_breakdown[f"{r['entry_candidate_status']}|{r['exit_candidate_status']}|{m['open_recovery_source']}"] += 1
        # Check v12 factors strictly inside (en, ex]
        v12_win = [
            {"effective_date": fr["effective_date"], "event_type": fr["event_type"], "source_name": fr["source_name"], "action_label": fr["action_label"]}
            for fr in v12_factors_by_sym.get(sym, [])
            if en < fr["effective_date"] <= ex
        ]
        if v12_win:
            b8_hits_v12.append({"sample_id": sid, "hits": v12_win})
        ap_win = ap_sample_events_by_sid.get(sid, [])
        if ap_win:
            b8_hits_ap.append({"sample_id": sid, "hits": ap_win})
        t26_win = [rec["iso_date"] for rec in twt49u_2026_by_sym.get(sym, []) if en < rec["iso_date"] <= ex]
        if t26_win:
            b8_hits_twt49u26.append({"sample_id": sid, "dates": t26_win})
        tpex_win = [rec["iso_date"] for rec in tpex_raw_by_sym.get(sym, []) if en < rec["iso_date"] <= ex]
        if tpex_win:
            b8_hits_tpex_raw.append({"sample_id": sid, "dates": tpex_win})
        b8_rows_compact.append(
            {
                "sample_id": sid,
                "symbol": sym,
                "decision_date": r["decision_date"],
                "entry_date": en,
                "exit_date": ex,
                "entry_candidate_status": r["entry_candidate_status"],
                "exit_candidate_status": r["exit_candidate_status"],
                "twse_action_gap_target_status": r["twse_action_gap_target_status"],
                "open_recovery_source": m["open_recovery_source"],
                "benchmark_entry_present": en in bench_dates,
                "benchmark_exit_present": ex in bench_dates,
            }
        )

    # Also check how many of v8 rights_unknown events / 2008 / 607 have additional sources
    all_missing_open_dedup = sorted(set(b7_keys_map.keys()) | key_2886_set)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "v8_label_status_counts": dict(label_status_counts),
        "v8_rights_matrix_status_xref": dict(v8_rights_matrix_status_xref),
        "fa_data_twt49u_counts_by_year": fa_counts_by_year,
        "v12_twt49u_2026_nrows": twt49u_2026_nrows,
        "v12_twt49u_2026_sha256": twt49u_2026_sha,
        "bucket1_twse_quan_non_exact": {
            "event_count": len(bucket1_events),
            "pair_count": sum(x["pair_count"] for x in bucket1_events),
            "by_status": {
                st: {
                    "events": sum(1 for x in bucket1_events if x["formula_status"] == st),
                    "pairs": sum(x["pair_count"] for x in bucket1_events if x["formula_status"] == st),
                }
                for st in sorted({x["formula_status"] for x in bucket1_events})
            },
        },
        "bucket2_twse_quan_multi_action": {
            "event_count": len(bucket2_events),
            "pair_count": sum(x["pair_count"] for x in bucket2_events),
            "event_keys_and_pairs": {x["event_key"]: x["pair_count"] for x in bucket2_events},
        },
        "bucket3_twse_2886_missing_opens": {
            "event_count": 1,
            "pair_count": len(bucket3_rows),
            "missing_exit_dates": [r["exit_date"] for r in bucket3_rows],
        },
        "bucket4_twse_baseline_keyless": {
            "event_count": len(bucket4_events),
            "pair_count": sum(x["pair_count"] for x in bucket4_events),
            "v12_twt49u_2026_matched_events": sum(1 for x in bucket4_events if x["v12_twt49u_2026_match"]),
            "events_summary": [
                {
                    "event_key": x["event_key"],
                    "pair_count": x["pair_count"],
                    "single_action": x["pairs_single_action"],
                    "endpoints_ok": x["pairs_endpoint_complete"],
                    "v12_matched": bool(x["v12_twt49u_2026_match"]),
                }
                for x in bucket4_events
            ],
        },
        "bucket5_twse_quanxi": dict(bucket5_summary_counts),
        "bucket6_tpex_remaining": dict(bucket6_counts),
        "bucket7_missing_stock_open": {
            "rows": len(b7_rows_raw),
            "unique_keys": len(b7_keys_list),
            "spotcheck_keys_count": sum(1 for x in b7_keys_list if x["in_spotcheck_3"]),
            "remaining_non_spotcheck_keys": sum(1 for x in b7_keys_list if not x["in_spotcheck_3"]),
            "overlaps_with_2886_4_keys": sum(1 for x in b7_keys_list if x["overlaps_2886_4_keys"]),
            "dedup_union_with_2886": len(all_missing_open_dedup),
            "v8_open_capture_status_counts": dict(
                Counter(
                    (x["v8_open_capture_candidate"] or {}).get("candidate_open_status", "NO_CAPTURE_ROW")
                    for x in b7_keys_list
                )
            ),
        },
        "bucket8_2008_zero_event_windows": {
            "rows": len(b8_2008_rows),
            "hits_in_v12_factors": len(b8_hits_v12),
            "hits_in_action_path_v2": len(b8_hits_ap),
            "hits_in_twt49u_2026": len(b8_hits_twt49u26),
            "hits_in_tpex_exright_raw": len(b8_hits_tpex_raw),
            "status_breakdown": dict(b8_status_breakdown),
        },
        "bucket9_607_and_3": {
            "incomplete_rows": len(b9_607_rows),
            "incomplete_unique_missing_keys": len(b9_607_missing_keys),
            "incomplete_overlaps_b7_64": len(set(b9_607_missing_keys.keys()) & set(b7_keys_map.keys())),
            "incomplete_overlaps_2886_4": len(set(b9_607_missing_keys.keys()) & key_2886_set),
            "incomplete_side_summary": dict(b9_607_side_summary),
            "blocked_action_or_rights_rows": len(b9_3_rows),
        },
    }

    _write_json(WORK_DIR / "inventory_summary.json", summary)
    _write_json(WORK_DIR / "bucket1_twse_quan_non_exact_16.json", bucket1_events)
    _write_json(WORK_DIR / "bucket2_twse_quan_multi_action_44.json", bucket2_events)
    _write_csv(WORK_DIR / "bucket2_twse_quan_multi_action_44.csv", bucket2_pair_rows)
    _write_json(WORK_DIR / "bucket3_twse_2886_4.json", bucket3_rows)
    _write_json(WORK_DIR / "bucket4_twse_baseline_keyless_4.json", bucket4_events)
    _write_json(WORK_DIR / "bucket5_twse_quanxi_250.json", bucket5_events)
    _write_csv(
        WORK_DIR / "bucket5_twse_quanxi_events.csv",
        [
            {k: (";".join(v) if isinstance(v, list) else v) for k, v in r.items()}
            for r in bucket5_events
        ],
    )
    _write_json(WORK_DIR / "bucket6_tpex_remaining_104.json", bucket6_events)
    _write_csv(
        WORK_DIR / "bucket6_tpex_events.csv",
        [
            {
                k: (";".join(v) if isinstance(v, list) else v)
                for k, v in r.items()
                if k != "tpex_raw_fields"
            }
            for r in bucket6_events
        ],
    )
    _write_json(WORK_DIR / "bucket7_missing_open_64_keys.json", b7_keys_list)
    _write_csv(
        WORK_DIR / "bucket7_missing_open_64_keys.csv",
        [
            {
                "symbol": x["symbol"],
                "session_date": x["session_date"],
                "row_occurrences": x["row_occurrences"],
                "sides": ",".join(sorted({ref["side"] for ref in x["sample_refs"]})),
                "sample_ids": ";".join(ref["sample_id"] for ref in x["sample_refs"]),
                "in_spotcheck_3": x["in_spotcheck_3"],
                "overlaps_2886_4_keys": x["overlaps_2886_4_keys"],
                "v8_cap_status": (x["v8_open_capture_candidate"] or {}).get("candidate_open_status", ""),
                "twse_status": (x["v8_open_capture_candidate"] or {}).get("twse_status", ""),
                "twse_raw_open": (x["v8_open_capture_candidate"] or {}).get("twse_raw_open", ""),
                "tpex_status": (x["v8_open_capture_candidate"] or {}).get("tpex_status", ""),
                "tpex_raw_open": (x["v8_open_capture_candidate"] or {}).get("tpex_raw_open", ""),
            }
            for x in b7_keys_list
        ],
    )
    _write_json(
        WORK_DIR / "bucket8_2008_zero_event_windows_audit.json",
        {
            "summary": summary["bucket8_2008_zero_event_windows"],
            "hits_v12": b8_hits_v12,
            "hits_ap": b8_hits_ap,
            "hits_twt49u_2026": b8_hits_twt49u26,
            "hits_tpex_raw": b8_hits_tpex_raw,
            "rows": b8_rows_compact,
        },
    )
    _write_json(
        WORK_DIR / "bucket9_607_incomplete_and_3_blocked.json",
        {
            "summary": summary["bucket9_607_and_3"],
            "incomplete_missing_keys": [
                {
                    "symbol": k[0],
                    "session_date": k[1],
                    "count": len(v),
                    "in_b7_64": k in b7_keys_map,
                    "in_2886_4": k in key_2886_set,
                    "refs": v,
                }
                for k, v in sorted(b9_607_missing_keys.items())
            ],
            "incomplete_rows": b9_607_details,
            "blocked_3_rows": b9_3_details,
        },
    )

    print("完成 Phase 1 盤點! 摘要：")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
