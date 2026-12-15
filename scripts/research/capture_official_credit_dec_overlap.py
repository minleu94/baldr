"""取得現有 Tier-1 候選快照可對照的四個公開報表日。"""
from scripts.research.capture_official_credit_gap import ROOT, capture


if __name__ == "__main__":
    capture(ROOT / "output/tasks/p0-ml-research-20261215/official_credit_dec_overlap_v1",
            ("20261203", "20261204", "20261207", "20261208"))
