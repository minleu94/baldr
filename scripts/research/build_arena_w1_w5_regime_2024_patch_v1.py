#!/usr/bin/env python3
"""
建置 W1／W5 市場狀態與三大法人側寫 2024 缺口增量補丁包 v1：
output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip

嚴格遵守：
1. 完整保留不可變基線 W1/W5 sidecar v2 檔案與其 72 欄結構完全不變。
2. 沿用 Step 1 已通過 Anchor Parity 的 2023-05-02..2024-08-30 修復全市場日行情與 v12 行動因子：
   - 先驗證 clean anchor（2023-10-16..2023-12-29、2024-05-02..2024-05-31）共 77 日截面動能與寬度跟 W1/W5 v2 0 誤差。
   - 修復 2024-01-02..2024-04-30（76 個受損日）之 60MA 寬度、`v12_observed_symbol_count`、`v12_candidate_price_valid_count`、
     `observed_ew_momentum20_*`（徹底補齊原先缺失的 11 日與其餘偏頗單市場日）及 `market_feature_status`。
   - 重算全體 3,073 決策日之嚴格因果 `breadth60_causal_pct_rank_252d_bp`，只輸出數值有實際變動之受影響日期列（含 2024-01-02..2025 年滾動窗清除點），
     維持 `W5 2x2 / 6 象限` 與 BFI82U 分制不拼接不變。
"""
from __future__ import annotations

from collections import Counter, defaultdict, deque
import csv
from datetime import datetime, timezone
from decimal import Decimal, localcontext
import gzip
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[2]
RESEARCH_DIR = ROOT / "scripts" / "research"
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

import build_historical_arena_research_dataset as v9


def _load_mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


v10 = _load_mod("arena_v10_for_w1", RESEARCH_DIR / "build_arena_observed_population_matrix_v10.py")
w1v2 = _load_mod("arena_w1v2_schema", RESEARCH_DIR / "build_arena_w1_w5_market_regime_sidecar_v2.py")

W1_W5_V2_ZIP = ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
RECOVERY_DIR = ROOT / "output/ml_arena_2024_50days_recovery_v1"
RECOVERED_BARS_GZ = RECOVERY_DIR / "recovered_broad_daily_bars_20230501_20240831.csv.gz"
RECOVERED_BREADTH_GZ = RECOVERY_DIR / "recovered_market_breadth_20231016_20240531.csv.gz"
RECOVERY_REPORT = RECOVERY_DIR / "anchor_parity_and_recovery_report.json"

EXPECTED_SHAS = {
    W1_W5_V2_ZIP: "fb63a9c1e12d96833bc5be7213be1569114fd4514da5aa1932d4e006de35d4b3",
    V12_ZIP: "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb",
}

OUT_DIR = ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1"
OUT_ZIP = OUT_DIR / "arena_w1_w5_regime_2024_patch_v1.zip"

PATCH_WIN_START = "2024-01-02"
PATCH_WIN_END = "2024-04-30"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _csv_gz_bytes(fieldnames: tuple[str, ...] | list[str], rows: list[dict[str, str]]) -> bytes:
    raw = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
        with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as text:
            w = csv.DictWriter(text, fieldnames=fieldnames, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
    return raw.getvalue()


def main() -> int:
    if OUT_ZIP.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUT_ZIP}")

    for path, exp in EXPECTED_SHAS.items():
        if sha256_file(path) != exp:
            raise RuntimeError(f"input_sha_mismatch:{path.name}")
    rec_rep = json.loads(RECOVERY_REPORT.read_text(encoding="utf-8"))
    if rec_rep["artifacts"]["recovered_broad_daily_bars_20230501_20240831.csv.gz"]["sha256"] != sha256_file(RECOVERED_BARS_GZ):
        raise RuntimeError("recovered_bars_sha_mismatch")

    print("Step 3A.1: Reading W1/W5 v2 baseline (3,073 dates) & Step 1 repaired breadth...")
    with ZipFile(W1_W5_V2_ZIP) as zv2:
        with zv2.open("market_regime_by_decision_date.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            r = csv.DictReader(f)
            cols = list(r.fieldnames or [])
            assert tuple(cols) == w1v2.OUTPUT_COLUMNS
            v2_rows = list(r)
    assert len(v2_rows) == 3073

    repaired_breadth: dict[str, dict[str, str]] = {}
    with gzip.open(RECOVERED_BREADTH_GZ, "rt", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            repaired_breadth[row["decision_date"]] = row

    print("Step 3A.2: Streaming Step 1 repaired window OHLCV (2023-05-02..2024-08-30) to compute exact cross-sectional momentum20...")
    # Load v12 sessions in sim window & v12 actions
    with ZipFile(V12_ZIP) as zv12:
        v2_bytes = io.BytesIO(zv12.read("raw/observed_population_inputs_v2.zip"))
        with ZipFile(v2_bytes) as z2:
            all_sessions, _, _, _ = v10._load_taiex_from_bundle(z2)
        sim_sessions = [d for d in all_sessions if "20230501" <= d <= "20240831"]
        sim_lookup = {d: i for i, d in enumerate(sim_sessions)}
        sim_iso = [v9._iso_day(d) for d in sim_sessions]

        records_by_key: dict[tuple[str, str], list[Any]] = defaultdict(list)
        with zv12.open("corporate_action_factors_all_sources.csv.gz") as gz, gzip.open(gz, "rt", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                eff = str(row["effective_date"] or "").strip()
                if eff < "2023-01-01" or eff > "2024-12-31":
                    continue
                raw_fac = str(row["adjustment_factor"] or "").strip()
                fac = Decimal(raw_fac) if raw_fac else None
                rec = v10.ActionRecord(
                    symbol=str(row["symbol"]).strip(),
                    event_date=eff,
                    event_type=str(row["event_type"]).strip(),
                    factor=fac,
                    factor_status=str(row["factor_status"]).strip(),
                    rights_unknown=(str(row["rights_consideration_unknown"]).strip().lower() == "true"),
                    venue=str(row["venue"]).strip(),
                    source_name=str(row["source_name"]).strip(),
                    source_event_id=str(row["source_event_id"]).strip(),
                    source_version=str(row["source_version"]).strip(),
                    available_at=str(row["available_at"]).strip(),
                    pre_price=str(row["pre_event_price"]).strip(),
                    reference_price=str(row["official_reference_price"]).strip(),
                    action_label=str(row["action_label"]).strip(),
                    raw_fields_json=str(row["raw_fields_json"] or "{}"),
                )
                records_by_key[(rec.symbol, rec.event_date)].append(rec)
        actions_by_sym, _ = v10._resolve_actions_for_sessions(records_by_key, sim_sessions)

    # Stream broad bars grouped by symbol (sorted by symbol already in recovered_broad_daily_bars!)
    obs_total_counts: Counter[str] = Counter()
    obs_mom20_vals: dict[str, list[int]] = defaultdict(list)
    parse_counts: Counter[str] = Counter()
    zero_actions: dict[int, Any] = {}

    def _process_sym(sym: str, bars_list: list[tuple[Decimal | None] | None]) -> None:
        actions = actions_by_sym.get(sym, zero_actions)
        _, rights_prefix, conflict_prefix, unavailable_prefix = v10._prefix_counts(actions, len(sim_sessions))
        close21: deque[Decimal | None] = deque(maxlen=21)
        return_window: deque[int | None] = deque(maxlen=20)
        return_sum = 0
        return_squares = 0
        return_valid = 0
        with localcontext() as ctx:
            ctx.prec = 50
            for idx, _dkey in enumerate(sim_sessions):
                close_val = bars_list[idx]
                act = actions.get(idx)
                if act and act.factor is not None and not act.conflict:
                    close21 = v10._apply_window_factor(close21, act.factor)
                prior_close = close21[-1] if close21 else None

                d_ret: int | None = None
                if (
                    close_val is not None and close_val > 0
                    and prior_close is not None and prior_close > 0
                    and not (act and (act.conflict or act.factor_unavailable))
                ):
                    d_ret = v10._daily_return_units(close_val, prior_close)
                if len(return_window) == 20:
                    old_r = return_window.popleft()
                    if old_r is not None:
                        return_sum -= old_r
                        return_squares -= old_r * old_r
                        return_valid -= 1
                return_window.append(d_ret)
                if d_ret is not None:
                    return_sum += d_ret
                    return_squares += d_ret * d_ret
                    return_valid += 1

                if len(close21) == 21:
                    close21.popleft()
                close21.append(close_val)

                d_iso = sim_iso[idx]
                if idx < 60 or close_val is None or d_iso < "2023-10-16" or d_iso > "2024-05-31":
                    # Wait: only check raw bar presence (bar is not None, notice v10 checks `if bar is not None`, in Taiwan daily bar exists iff row exists even if close is valid)
                    pass
                if d_iso >= "2023-10-16" and d_iso <= "2024-05-31":
                    # obs_total_counts incremented for present rows in caller
                    if (
                        idx >= 20 and len(close21) == 21
                        and not any(v is None or v <= 0 for v in close21)
                        and conflict_prefix[idx + 1] - conflict_prefix[idx - 20 + 1] == 0
                        and unavailable_prefix[idx + 1] - unavailable_prefix[idx - 20 + 1] == 0
                        and rights_prefix[idx + 1] - rights_prefix[idx - 20 + 1] == 0
                        and len(return_window) == 20 and return_valid == 20
                    ):
                        sc, ec = close21[0], close21[-1]
                        if sc is not None and ec is not None:
                            mom = v9._integer_bp((ec / sc - Decimal("1")) * Decimal("10000"))
                            obs_mom20_vals[d_iso].append(mom)

    with gzip.open(RECOVERED_BARS_GZ, "rt", encoding="utf-8-sig") as bf:
        cur_sym: str | None = None
        cur_closes: list[Decimal | None] = [None] * len(sim_sessions)
        for row in csv.DictReader(bf):
            sym = row["symbol"].strip()
            d_iso = row["decision_date"].strip()
            if cur_sym is None:
                cur_sym = sym
            elif sym != cur_sym:
                _process_sym(cur_sym, cur_closes)
                cur_sym = sym
                cur_closes = [None] * len(sim_sessions)
            d_key = d_iso.replace("-", "")
            idx = sim_lookup[d_key]
            cur_closes[idx] = v10._decimal(row.get("close"), "daily_prices.close", parse_counts)
            if "2023-10-16" <= d_iso <= "2024-05-31":
                obs_total_counts[d_iso] += 1
        if cur_sym is not None:
            _process_sym(cur_sym, cur_closes)

    # Check exact W1/W5 v2 parity on clean anchors (2023-10-16..2023-12-29 & 2024-05-02..2024-05-31)
    print("Step 3A.3: Asserting clean anchor parity against W1/W5 v2...")
    v2_by_date = {r["decision_date"]: r for r in v2_rows}
    checked_clean = 0
    for d_iso in sorted(repaired_breadth):
        if ("2023-10-16" <= d_iso <= "2023-12-29") or ("2024-05-02" <= d_iso <= "2024-05-31"):
            moms = sorted(obs_mom20_vals.get(d_iso, []))
            with localcontext() as ctx:
                ctx.prec = 50
                ew_mean = str(w1v2._int_bp(Decimal(sum(moms)) / Decimal(len(moms))))
                ew_med = str(w1v2._int_bp(w1v2._linear_quantile_decimal(moms, 1, 2)))
                q75 = w1v2._linear_quantile_decimal(moms, 3, 4)
                q25 = w1v2._linear_quantile_decimal(moms, 1, 4)
                iqr = str(w1v2._int_bp(q75 - q25))
                pos_br = str(w1v2._int_bp(Decimal(sum(1 for x in moms if x > 0)) * Decimal("10000") / Decimal(len(moms))))
            v2r = v2_by_date[d_iso]
            rb = repaired_breadth[d_iso]
            for k, val in (
                ("v12_observed_symbol_count", str(obs_total_counts[d_iso])),
                ("v12_candidate_price_valid_count", str(len(moms))),
                ("observed_ew_momentum20_mean_bp", ew_mean),
                ("observed_ew_momentum20_median_bp", ew_med),
                ("observed_positive_mom20_breadth_bp", pos_br),
                ("observed_momentum20_iqr_bp", iqr),
                ("market_breadth_60ma_bp", rb["repaired_breadth_bp"]),
                ("market_breadth_60ma_above_count", rb["repaired_above_count"]),
                ("market_breadth_60ma_eligible_count", rb["repaired_eligible_count"]),
            ):
                if v2r[k] != val:
                    raise AssertionError(f"W1_ANCHOR_MISMATCH:{d_iso}:{k}:rebuilt={val}:v2={v2r[k]}")
            checked_clean += 1
    print(f"   Clean anchor parity vs W1/W5 v2 PASSED ({checked_clean} days, 0 mismatches).")

    # Step 3A.4: Rebuild full 3,073-date series replacing 2024-01-02..2024-04-30 and recomputing causal 252d rolling breadth rank
    print("Step 3A.4: Applying 2024-01-02..2024-04-30 fix & recomputing causal breadth60_pct_rank_252d...")
    updated_rows: list[dict[str, str]] = []
    breadth_hist: list[int] = []
    patch_rows: list[dict[str, str]] = []
    diff_audit_rows: list[dict[str, str]] = []
    changed_cols_counter: Counter[str] = Counter()

    for orig in v2_rows:
        row = dict(orig)
        d = row["decision_date"]
        if PATCH_WIN_START <= d <= PATCH_WIN_END:
            rb = repaired_breadth[d]
            moms = sorted(obs_mom20_vals[d])
            assert moms, f"expected_valid_moms_on_{d}"
            with localcontext() as ctx:
                ctx.prec = 50
                ew_mean = str(w1v2._int_bp(Decimal(sum(moms)) / Decimal(len(moms))))
                ew_med = str(w1v2._int_bp(w1v2._linear_quantile_decimal(moms, 1, 2)))
                q75 = w1v2._linear_quantile_decimal(moms, 3, 4)
                q25 = w1v2._linear_quantile_decimal(moms, 1, 4)
                iqr = str(w1v2._int_bp(q75 - q25))
                pos_br = str(w1v2._int_bp(Decimal(sum(1 for x in moms if x > 0)) * Decimal("10000") / Decimal(len(moms))))
            row["market_feature_status"] = "observed_all_market_sources"
            row["market_breadth_60ma_bp"] = rb["repaired_breadth_bp"]
            row["market_breadth_60ma_above_count"] = rb["repaired_above_count"]
            row["market_breadth_60ma_eligible_count"] = rb["repaired_eligible_count"]
            row["v12_observed_symbol_count"] = str(obs_total_counts[d])
            row["v12_candidate_price_valid_count"] = str(len(moms))
            row["observed_ew_momentum20_mean_bp"] = ew_mean
            row["observed_ew_momentum20_median_bp"] = ew_med
            row["observed_positive_mom20_breadth_bp"] = pos_br
            row["observed_momentum20_iqr_bp"] = iqr

        br_val = int(row["market_breadth_60ma_bp"]) if row["market_breadth_60ma_bp"] else None
        if br_val is not None:
            breadth_hist.append(br_val)
            w_br = breadth_hist[-252:]
            if len(w_br) >= 60:
                with localcontext() as ctx:
                    ctx.prec = 50
                    le_cnt = sum(1 for x in w_br if x <= br_val)
                    row["breadth60_causal_pct_rank_252d_bp"] = str(w1v2._int_bp(Decimal(le_cnt) * Decimal("10000") / Decimal(len(w_br))))

        changed = [c for c in cols if row[c] != orig[c]]
        if changed:
            for c in changed:
                changed_cols_counter[c] += 1
            patch_rows.append(row)
            diff_audit_rows.append({
                "decision_date": d,
                "patch_scope": "direct_2024_8day_recovery_and_60ma_repair" if PATCH_WIN_START <= d <= PATCH_WIN_END else "downstream_rolling_252d_breadth_pct_rank",
                "changed_column_count": str(len(changed)),
                "changed_columns_json": json.dumps(changed, ensure_ascii=False),
                "old_breadth_60ma_bp": orig["market_breadth_60ma_bp"],
                "new_breadth_60ma_bp": row["market_breadth_60ma_bp"],
                "old_breadth_pct_rank_252d_bp": orig["breadth60_causal_pct_rank_252d_bp"],
                "new_breadth_pct_rank_252d_bp": row["breadth60_causal_pct_rank_252d_bp"],
                "old_ew_momentum20_mean_bp": orig["observed_ew_momentum20_mean_bp"],
                "new_ew_momentum20_mean_bp": row["observed_ew_momentum20_mean_bp"],
            })
        updated_rows.append(row)

    patch_bytes = _csv_gz_bytes(cols, patch_rows)
    diff_cols = list(diff_audit_rows[0].keys()) if diff_audit_rows else []
    diff_bytes = _csv_gz_bytes(diff_cols, diff_audit_rows)

    direct_76 = sum(1 for r in diff_audit_rows if r["patch_scope"] == "direct_2024_8day_recovery_and_60ma_repair")
    downstream_n = sum(1 for r in diff_audit_rows if r["patch_scope"] == "downstream_rolling_252d_breadth_pct_rank")
    assert direct_76 == 76, f"expected_76_direct_dates_got_{direct_76}"
    assert sum(1 for r in updated_rows if r["market_breadth_60ma_bp"] == "") == 0
    assert sum(1 for r in updated_rows if "2014-07-04" <= r["decision_date"] and r["observed_ew_momentum20_mean_bp"] == "") <= 0

    manifest = {
        "schema_version": "baldr.arena.w1_w5_market_regime_2024_patch.v1",
        "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "incremental_patch_for_w1_w5_sidecar_v2_keeping_v2_immutable",
        "parent_w1_w5_v2_sha256": EXPECTED_SHAS[W1_W5_V2_ZIP],
        "patch_counts": {
            "total_patched_decision_dates": len(patch_rows),
            "direct_2024_01_02_to_2024_04_30_dates": direct_76,
            "downstream_252d_rolling_breadth_pct_rank_dates": downstream_n,
            "patched_date_range": [patch_rows[0]["decision_date"], patch_rows[-1]["decision_date"]],
            "changed_columns_counts": dict(changed_cols_counter),
            "anchor_parity_checked_days": checked_clean,
            "anchor_parity_mismatches": 0,
        },
        "columns": cols,
        "how_to_apply": "Load W1/W5 sidecar v2 (`market_regime_by_decision_date.csv.gz`), then upsert rows by `decision_date` from `w1_w5_market_regime_2024_patch_rows.csv.gz`. Only `market_feature_status`, breadth 60MA, cross-sectional momentum20 and downstream rolling `breadth60_causal_pct_rank_252d_bp` change; `w5_regime_2x2_causal` / `w5_regime_6quad_causal` and BFI82U columns are unchanged.",
        "artifacts": {
            "w1_w5_market_regime_2024_patch_rows.csv.gz": {"sha256": sha256_bytes(patch_bytes), "rows": len(patch_rows)},
            "w1_w5_patch_diff_audit.csv.gz": {"sha256": sha256_bytes(diff_bytes), "rows": len(diff_audit_rows)},
        },
    }
    quality_md = "\n".join([
        "# W1／W5 市場狀態 2024 缺口增量補丁包 v1 品質報告",
        "",
        f"- 沿用不可變基線 `W1/W5 sidecar v2`（`{EXPECTED_SHAS[W1_W5_V2_ZIP][:12]}...`），以 77 日 Clean Anchor 驗證截面動能與寬度 0 誤差後產出本補丁。",
        f"- 總更新決策日：**`{len(patch_rows)}`** 日（`{patch_rows[0]['decision_date']}..{patch_rows[-1]['decision_date']}`）：其中 `{direct_76}` 日為 `2024-01-02..2024-04-30` 寬度（含補回之 50 日全空白）及截面動能（含補回之 11 日全空白＋單市場偏誤日）直接修復，`{downstream_n}` 日為下游 252 日滾動 `breadth60_causal_pct_rank_252d_bp` 連帶更新。",
        "- `w5_regime_2x2_causal`、`w5_regime_6quad_causal` 與 `BFI82U` 所有欄位完全未變動（BFI 仍保留 `bfi_pit_qualified=false` 制度分開原則）。",
    ]) + "\n"
    readme_md = "\n".join([
        "# W1/W5 Market Regime 2024 Incremental Patch v1",
        "",
        "先載入 `arena_w1_w5_market_regime_sidecar_v2.zip` 內主表，再依 `decision_date` 覆蓋合併本包 `w1_w5_market_regime_2024_patch_rows.csv.gz`（72 欄結構與 v2 完全相同），即可補足 2024 年 50 日寬度、11 日截面動能與全部受損日期。",
    ]) + "\n"

    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUT_DIR.name}.", dir=OUT_DIR.parent))
    try:
        z_tmp = staging / OUT_ZIP.name
        members = {
            "w1_w5_market_regime_2024_patch_rows.csv.gz": patch_bytes,
            "w1_w5_patch_diff_audit.csv.gz": diff_bytes,
            "manifest.json": (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
            "quality_report.md": quality_md.encode("utf-8"),
            "README.md": readme_md.encode("utf-8"),
        }
        with ZipFile(z_tmp, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            for name, payload in members.items():
                info = ZipInfo(name, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(z_tmp) as chk:
            assert chk.testzip() is None
        out_sha = sha256_file(z_tmp)
        (staging / f"{OUT_ZIP.name}.sha256").write_text(f"{out_sha}  {OUT_ZIP.name}\n", encoding="ascii")
        if OUT_DIR.exists():
            raise FileExistsError(OUT_DIR)
        os.replace(staging, OUT_DIR)
        print(f"Step 3A COMPLETE: {OUT_ZIP} ({OUT_ZIP.stat().st_size:,} bytes, sha256={out_sha}, patched={len(patch_rows)} dates)")
        return 0
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
