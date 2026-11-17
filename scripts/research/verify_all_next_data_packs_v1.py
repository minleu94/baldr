"""統一驗證 baldr-arena-next-data-packs-20261111 全數產物 ZIP CRC、SHA-256、不可變基線未更動與腳本編譯檢查。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import py_compile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
OUT_RECEIPT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/unified_next_data_packs_verification.json"

IMMUTABLE_BASELINES = {
    "v12": (ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip", "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb"),
    "top150_v8": (ROOT / "output/ml_arena_liquid150_open_recovered_20261109_v8/arena_liquid150_full_candidate_matrix_v8.zip", "f2c7c8dd0163dddd9200c3645e5eeae2ff30812215838fc734f265477ed4b103"),
    "e0_e3_v5": (ROOT / "output/ml_arena_cross_market_e0_e3_input_bundle_20261111_v5/arena_cross_market_e0_e3_input_bundle_v5.zip", "69255f81af7db5f4b0bf038bb9cfbb2f2e0740260d919271aad0af0d4ba5da74"),
    "rights_v6": (ROOT / "output/arena_rights_label_candidates_20261111_v6.zip", "899762d79ce7850ec979b70cb157584dcd8132ca41f69e07746fec4a2024b01a"),
    "w1_w5_v1": (ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261109_v1/arena_w1_w5_market_regime_sidecar_v1.zip", "39e9203328ce66be050d6af7eea040be005593c282ceb3754569cc06a7d60e6d"),
    "fwd_path_v1": (ROOT / "output/ml_arena_liquid150_forward_price_path_20261109_v1/arena_liquid150_forward_price_path_v1.zip", "1c9f32db463e7b39930ccdcf161f115190f7ff73519a7b3966bcc851d53798cd"),
}

EXTRA_EXISTING = [
    ROOT / "output/ml_arena_historical_research_20261107_v9/package/arena_dataset_colab_research.zip",
    ROOT / "output/arena_e0_e3_source_and_gap_evidence_20261111_v1.zip",
    ROOT / "output/ml_arena_tpex_par_value_event_windows_20261109_v1/tpex_par_value_exact_event_candidates.csv",
]

DELIVERED_PACKS = [
    ("w1_w5_sidecar_v2", ROOT / "output/ml_arena_w1_w5_market_regime_sidecar_20261111_v2/arena_w1_w5_market_regime_sidecar_v2.zip"),
    ("w2_w6_wiring_v1", ROOT / "output/ml_arena_w2_w6_oof_wiring_schema_20261111_v1/arena_w2_w6_oof_wiring_schema_v1.zip"),
    ("w3_risk_labels_v1", ROOT / "output/ml_arena_w3_risk_labels_20261111_v1/arena_w3_risk_labels_v1.zip"),
    ("w4_core_factors_v1", ROOT / "output/ml_arena_w4_universe_core_factors_20261111_v1/arena_w4_universe_core_factors_v1.zip"),
    ("w5_shares_sources_v1", ROOT / "output/arena_w5_historical_shares_sources_20261111_v1/arena_w5_historical_shares_sources_v1.zip"),
    ("w5_shares_sources_v2", ROOT / "output/arena_w5_historical_shares_sources_20261111_v2/arena_w5_historical_shares_sources_v2.zip"),
    ("w5_stock_attributes_v1", ROOT / "output/ml_arena_w5_stock_attributes_20261111_v1/arena_w5_stock_attributes_v1.zip"),
    ("rights_candidates_v7", ROOT / "output/arena_rights_label_candidates_20261111_v7/arena_rights_label_candidates_v7.zip"),
]

NEW_SCRIPTS = [
    "scripts/research/run_controlled_next_data_builder.py",
    "scripts/research/build_arena_w1_w5_market_regime_sidecar_v2.py",
    "scripts/research/verify_w1_w5_sidecar_v2_readback.py",
    "scripts/research/build_arena_w2_w6_oof_wiring_schema_v1.py",
    "scripts/research/verify_w2_w6_oof_wiring_v1_readback.py",
    "scripts/research/build_arena_w3_risk_labels_v1.py",
    "scripts/research/verify_w3_risk_labels_v1_readback.py",
    "scripts/research/build_arena_w4_universe_core_factors_v1.py",
    "scripts/research/verify_w4_universe_core_factors_v1_readback.py",
    "scripts/research/capture_w5_historical_shares_sources_v1.py",
    "scripts/research/capture_w5_historical_shares_sources_v2.py",
    "scripts/research/audit_w5_shares_empirical_v1.py",
    "scripts/research/build_arena_w5_stock_attributes_v1.py",
    "scripts/research/verify_w5_stock_attributes_v1_readback.py",
    "scripts/research/audit_p2_tpex_and_twse_gaps_v1.py",
    "scripts/research/build_arena_rights_label_candidates_v7.py",
    "scripts/research/verify_rights_label_candidates_v7_readback.py",
    "scripts/research/verify_all_next_data_packs_v1.py",
]


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    # 1. Verify immutable baselines untouched
    baseline_results = {}
    for k, (path, exp_sha) in IMMUTABLE_BASELINES.items():
        assert path.is_file(), f"missing_baseline:{path}"
        act = _sha256_file(path)
        assert act == exp_sha, f"baseline_mutated:{k}:{act}!={exp_sha}"
        baseline_results[k] = {"path": str(path.relative_to(ROOT)).replace("\\", "/"), "sha256": act, "bytes": path.stat().st_size}

    for p in EXTRA_EXISTING:
        assert p.is_file(), f"missing_existing:{p}"

    # 2. Verify all 8 delivered packs (CRC, sidecar .sha256, manifest.json)
    delivered_results = {}
    for key, zip_path in DELIVERED_PACKS:
        assert zip_path.is_file(), f"missing_delivered:{zip_path}"
        sha_path = zip_path.parent / f"{zip_path.name}.sha256"
        assert sha_path.is_file(), f"missing_sha256_sidecar:{sha_path}"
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

    # 3. Compile check all scripts
    compiled = []
    for rel in NEW_SCRIPTS:
        p = ROOT / rel
        assert p.is_file(), f"missing_script:{rel}"
        py_compile.compile(str(p), doraise=True)
        compiled.append(rel)

    out = {
        "status": "passed_unified_next_data_packs_verification",
        "immutable_baselines_unchanged": baseline_results,
        "delivered_packs_verified": delivered_results,
        "scripts_compiled_count": len(compiled),
    }
    OUT_RECEIPT.parent.mkdir(parents=True, exist_ok=True)
    OUT_RECEIPT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
