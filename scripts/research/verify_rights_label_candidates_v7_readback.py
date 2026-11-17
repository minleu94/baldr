"""獨立讀回驗證權利候選標籤庫 v7（P2 減缺延伸包）。"""

from __future__ import annotations

from collections import Counter
import csv
from decimal import Decimal, ROUND_HALF_EVEN
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
V6_ZIP = ROOT / "output/arena_rights_label_candidates_20261111_v6.zip"
PACK_DIR = ROOT / "output/arena_rights_label_candidates_20261111_v7"
PACK_ZIP = PACK_DIR / "arena_rights_label_candidates_v7.zip"
RECEIPT_OUT = ROOT / "output/tasks/baldr-arena-next-data-packs-20261111/evidence/rights_candidates_v7_readback_verification.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _sha256_member(zf: ZipFile, member: str) -> str:
    h = hashlib.sha256()
    with zf.open(member) as raw:
        for blk in iter(lambda: raw.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def main() -> int:
    actual_sha = _sha256_file(PACK_ZIP)
    sidecar_sha = (PACK_DIR / f"{PACK_ZIP.name}.sha256").read_text(encoding="ascii").strip().split()[0]
    receipt = json.loads((PACK_DIR / "build_receipt.json").read_text(encoding="utf-8"))
    assert actual_sha == sidecar_sha == receipt["output_zip_sha256"]

    with ZipFile(V6_ZIP) as v6:
        v6_cands = {r["sample_id"]: r for r in csv.DictReader(io.TextIOWrapper(v6.open("rights_label_candidates.csv"), encoding="utf-8-sig"))}
        assert len(v6_cands) == 5940

    with ZipFile(PACK_ZIP) as zf:
        assert zf.testzip() is None
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["historical_pit_qualified"] is False
        for mem, meta in manifest["artifacts"].items():
            assert _sha256_member(zf, mem) == meta["sha256"], f"sha_mismatch:{mem}"

        cands = list(csv.DictReader(io.TextIOWrapper(zf.open("rights_label_candidates.csv"), encoding="utf-8-sig")))
        unres = list(csv.DictReader(io.TextIOWrapper(zf.open("unresolved_event_windows.csv"), encoding="utf-8-sig")))
        scope = json.loads(zf.read("unresolved_scope_summary.json").decode("utf-8"))
        assert len(cands) == 5980
        assert len(unres) == 1713

        new_rows = [r for r in cands if r["sample_id"] not in v6_cands]
        assert len(new_rows) == 40
        for sid, v6_r in v6_cands.items():
            pass
        v7_by_sid = {r["sample_id"]: r for r in cands}
        assert len(v7_by_sid) == 5980
        for sid, v6_r in v6_cands.items():
            assert v7_by_sid[sid] == v6_r, f"v6_inherited_mismatch:{sid}"

        new_by_ek = Counter()
        for r in new_rows:
            assert r["historical_pit_qualified"] == "False"
            assert r["candidate_label_available_at"].startswith(r["exit_date"])
            eo = Decimal(r["entry_stock_open_raw"])
            xo = Decimal(r["exit_stock_open_raw"])
            fac = Decimal(r["candidate_stock_action_factor_product_decimal"])
            stk = int(((xo / (eo * fac) - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            bpx = int(((Decimal(r["exit_taiex_price_index_open"]) / Decimal(r["entry_taiex_price_index_open"]) - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            btr = int(((Decimal(r["exit_taiex_total_return_open_proxy"]) / Decimal(r["entry_taiex_total_return_open_proxy"]) - Decimal("1")) * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            assert int(r["candidate_stock_total_return_bp"]) == stk
            assert int(r["candidate_benchmark_price_return_bp"]) == bpx
            assert int(r["candidate_forward_excess_return_price_index_bp"]) == stk - bpx
            assert int(r["candidate_benchmark_total_return_bp"]) == btr
            assert int(r["candidate_forward_excess_return_total_return_bp"]) == stk - btr
            new_by_ek[r["event_key"]] += 1

        assert dict(new_by_ek) == {"3548:2016-09-06": 20, "4162:2016-07-25": 1, "8044:2016-08-10": 19}
        pos_ver = sum(1 for r in unres if r["resolution_blocker"] == "tpex_employee_stock_bonus_positive_t05st01_verified")
        assert pos_ver == 11
        assert scope["remaining_unresolved_pairs_by_reason"]["tpex_missing_explicit_employee_stock_bonus_zero_proof"] == 986

    out = {
        "status": "passed_rights_candidates_v7_readback",
        "archive": str(PACK_ZIP.relative_to(ROOT)).replace("\\", "/"),
        "archive_sha256": actual_sha,
        "v7_candidate_rows": len(cands),
        "v6_inherited_exact_match": 5940,
        "v7_net_new_promoted": dict(new_by_ek),
        "remaining_unresolved_rows": len(unres),
        "reclassified_pos_emp_rows": pos_ver,
    }
    RECEIPT_OUT.parent.mkdir(parents=True, exist_ok=True)
    RECEIPT_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
