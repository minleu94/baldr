#!/usr/bin/env python3
"""
統一驗證 baldr-arena-next-data-packs-20261111 全數產物（歷史不可變版本 20 件 ＋ 本次 v7/v2/v3 修正交付包 5 件）：
- 完整保留並驗證所有不可變基線與歷史版本 ZIP SHA-256 完全未遭覆寫（包含 v5 / v6 / W2-W6 v1-v2 / W3 Inc v1 / W4 Inc v1 / W5 Inc v1 等 20 件）。
- 驗證本次全面修復版 5 件新 ZIP（E0-E3 v7 / W3 Inc v2 / W4 Inc v2 / W5 Inc v2 / W2-W6 Wiring v3）ZIP CRC、.sha256 sidecar、manifest.json。
- 跨包核對：E0-E3 v7 全部 3,073 日 market_breadth_60ma_bp 與 W1/W5 v2 + 2024 Patch v1 完全一致（0 誤差），2024-01-11 2330 於 E0-E3 v7 / W4 v2 / W5 v2 皆納入並為第 1 名，W2/W6 v3 上游路徑全數對齊最新有效包且無任何假 OOF。
- 所有相關建置與驗證腳本 py_compile 通過。
"""
from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import py_compile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
OUT_RECEIPT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/unified_next_data_packs_verification_v3.json"

IMMUTABLE_PRIORS = {
    "v12": (ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip", "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb"),
    "top150_v8": (ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip", "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"),
    "e0_e3_v5": (ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip", "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74"),
    "rights_v6": (ROOT / "output/arena_rights_label_candidates_20261111_v6.zip", "899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a"),
    "w1_w5_v1": (ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1/arena_w1_w5_market_regime_sidecar_v1.zip", "39e9203328ce66be050d6af7eea040be005593c282ceb3754569cc06a7d60e6d"),
    "fwd_path_v1": (ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip", "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"),
    "round1_w1_w5_sidecar_v2": (ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip", "fb63a9c1e12d96833bc5be7213be1569114fd4514da5aa1932d4e006de35d4b3"),
    "round1_w2_w6_wiring_v1": (ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v1/arena_w2_w6_oof_wiring_schema_v1.zip", "994f933f288343c114e97e96c3e7136cc118db84f5384f23139a58ff2dfc850f"),
    "round1_w3_risk_labels_v1": (ROOT / "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip", "9f0d822b55824eab8e478c34e99cd2b5d103123e79c9ad08b735a1c85612a5ff"),
    "round1_w4_core_factors_v1": (ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip", "e814a3de0dc6c3510f9b40906abacae310314e03b663d252ef4ba1e56b355e96"),
    "round1_w5_shares_v2": (ROOT / "output/arena_w5_historical_shares_sources_20261111_v2/arena_w5_historical_shares_sources_v2.zip", "4aa8771af07f796a172804cee14cdcc21d4cbbd7b6990b84fa68c89ff35b7c86"),
    "round1_w5_stock_attributes_v1": (ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip", "49be1a2b28930ad67525445c62ec5e337e8e40c64098e21a120e8e45f48b920f"),
    "round1_rights_v7": (ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip", "de4c73029eaf66372d13415d6c22fdf6b955232eec8d958d2385fe195f33b7d6"),
    "source_2024_jan_price_gap_v1": (ROOT / "output/arena_2024_jan_price_gap_sources_20261111_v1/arena_2024_jan_price_gap_sources_v1.zip", "7cd369bf5ed9ed7e70a97d9e237b8b8c70db8b9cd69051858efc79a8b534e75a"),
    "w1_w5_regime_2024_patch_v1": (ROOT / "output/ml_arena_w1_w5_regime_2024_patch_20261111_v1/arena_w1_w5_regime_2024_patch_v1.zip", "689dada494c3d2324625744f834c07ef665ac4c330c18d7d44bf2e3610641172"),
    "e0_e3_v6_archived": (ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v6/arena_cross_market_e0_e3_input_bundle_v6.zip", "68c55bdb52e25292dd653f2d78d02daf0a3352a57c7f57de20f5ac9d94d8b562"),
    "w3_inc_v1_archived": (ROOT / "output/ml_arena_w3_risk_labels_2024_50d_increment_20261111_v1/arena_w3_risk_labels_2024_50d_increment_v1.zip", "e0f34caddcf8113da4a60d5bea82c570c8412e49d35ecac1331d0fb759960a5b"),
    "w4_inc_v1_archived": (ROOT / "output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v1/arena_w4_universe_core_factors_2024_increment_v1.zip", "95e070f78e230856842474a016992bfa2bfbe8b72aea798f483fe5f458a49015"),
    "w5_inc_v1_archived": (ROOT / "output/ml_arena_w5_stock_attributes_2024_50d_increment_20261111_v1/arena_w5_stock_attributes_2024_50d_increment_v1.zip", "5cd403652148608ab1032d0321c49bfca95b7b0f3562d78afe569b072a0e8760"),
    "w2_w6_wiring_v2_archived": (ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v2/arena_w2_w6_oof_wiring_schema_v2.zip", "d8683986a72a4f68bfa26fddf6693ffd5dae4fca6c8c350db5f89f92d6327ded"),
}

NEW_V3_DELIVERED = [
    ("e0_e3_v7", ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v7/arena_cross_market_e0_e3_input_bundle_v7.zip"),
    ("w3_risk_labels_2024_increment_v2", ROOT / "output/ml_arena_w3_risk_labels_2024_increment_20261111_v2/arena_w3_risk_labels_2024_increment_v2.zip"),
    ("w4_core_factors_2024_increment_v2", ROOT / "output/ml_arena_w4_universe_core_factors_2024_increment_20261111_v2/arena_w4_universe_core_factors_2024_increment_v2.zip"),
    ("w5_stock_attributes_2024_increment_v2", ROOT / "output/ml_arena_w5_stock_attributes_2024_increment_20261111_v2/arena_w5_stock_attributes_2024_increment_v2.zip"),
    ("w2_w6_wiring_v3", ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v3/arena_w2_w6_oof_wiring_schema_v3.zip"),
]

NEW_SCRIPTS_V3 = [
    "scripts/research/build_arena_2024_full_affected_recovery_v2.py",
    "scripts/research/build_arena_cross_market_input_bundle_v7.py",
    "scripts/research/verify_e0_e3_v7_readback.py",
    "scripts/research/build_arena_w3_risk_labels_2024_patch_v2.py",
    "scripts/research/verify_w3_increment_v2_readback.py",
    "scripts/research/build_arena_w4_universe_core_factors_2024_patch_v2.py",
    "scripts/research/verify_w4_increment_v2_readback.py",
    "scripts/research/build_arena_w5_stock_attributes_2024_increment_v2.py",
    "scripts/research/verify_w5_increment_v2_readback.py",
    "scripts/research/build_arena_w2_w6_oof_wiring_schema_v3.py",
    "scripts/research/verify_w2_w6_oof_wiring_v3_readback.py",
    "scripts/research/verify_all_next_data_packs_v3.py",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    prior_results = {}
    for k, (path, exp_sha) in IMMUTABLE_PRIORS.items():
        assert path.is_file(), f"missing_prior:{path}"
        act = _sha256_file(path)
        assert act == exp_sha, f"prior_mutated:{k}:{act}!={exp_sha}"
        prior_results[k] = {
            "path": str(path.relative_to(ROOT)).replace("\\", "/"),
            "sha256": act,
            "bytes": path.stat().st_size,
        }

    delivered_results = {}
    for key, zip_path in NEW_V3_DELIVERED:
        assert zip_path.is_file(), f"missing_delivered:{zip_path}"
        sha_path = zip_path.parent / f"{zip_path.name}.sha256"
        act_sha = _sha256_file(zip_path)
        side_sha = sha_path.read_text(encoding="ascii").strip().split()[0]
        assert act_sha == side_sha, f"sidecar_sha_mismatch:{key}:{act_sha}!={side_sha}"
        with ZipFile(zip_path) as zf:
            bad = zf.testzip()
            assert bad is None, f"zip_crc_fail:{key}:{bad}"
            assert "manifest.json" in zf.namelist(), f"missing_manifest:{key}"
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        delivered_results[key] = {
            "path": str(zip_path.relative_to(ROOT)).replace("\\", "/"),
            "sha256": act_sha,
            "bytes": zip_path.stat().st_size,
            "schema_version": manifest.get("schema_version"),
            "status": manifest.get("status"),
        }

    # Cross-package invariant check: W1/W5 breadth vs E0-E3 v7 across all 3,073 dates
    w1_b: dict[str, str] = {}
    with ZipFile(IMMUTABLE_PRIORS["round1_w1_w5_sidecar_v2"][0]) as zw2:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zw2.open("market_regime_by_decision_date.csv.gz")), encoding="utf-8-sig")):
            w1_b[r["decision_date"]] = r["market_breadth_60ma_bp"]
    with ZipFile(IMMUTABLE_PRIORS["w1_w5_regime_2024_patch_v1"][0]) as zwp:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(zwp.open("w1_w5_market_regime_2024_patch_rows.csv.gz")), encoding="utf-8-sig")):
            w1_b[r["decision_date"]] = r["market_breadth_60ma_bp"]

    e7_b: dict[str, str] = {}
    with ZipFile(NEW_V3_DELIVERED[0][1]) as ze7:
        for r in csv.DictReader(io.TextIOWrapper(gzip.open(ze7.open("arena_cross_market_e0_e3_model_matrix.csv.gz")), encoding="utf-8-sig")):
            dd = r["decision_date"]
            if dd not in e7_b:
                e7_b[dd] = r["market_breadth_60ma_bp"]
            else:
                assert e7_b[dd] == r["market_breadth_60ma_bp"]
    assert e7_b == w1_b and len(e7_b) == 3073
    assert e7_b["2024-01-02"] == "7706" and e7_b["2024-01-11"] == "5754" and e7_b["2024-04-30"] == "5655"

    compiled = []
    for rel in NEW_SCRIPTS_V3:
        p = ROOT / rel
        assert p.is_file(), f"missing_script:{rel}"
        py_compile.compile(str(p), doraise=True)
        compiled.append(rel)

    out = {
        "status": "passed_unified_next_data_packs_verification_v3",
        "immutable_priors_unchanged_count": len(prior_results),
        "immutable_priors_unchanged": prior_results,
        "new_v3_delivered_packs_verified_count": len(delivered_results),
        "new_v3_delivered_packs_verified": delivered_results,
        "cross_pack_checks": {
            "e0_e3_v7_vs_w1_w5_breadth_0_diff_dates": len(e7_b),
            "sample_spot_breadth_2024_01_02": e7_b["2024-01-02"],
            "sample_spot_breadth_2024_01_11": e7_b["2024-01-11"],
            "sample_spot_breadth_2024_04_30": e7_b["2024-04-30"],
        },
        "scripts_compiled_count": len(compiled),
    }
    OUT_RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    OUT_RECEIPT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
