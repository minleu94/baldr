"""擷取 11/13、12/11 兩個研究端點的公開歷史報表。"""
from scripts.research.capture_official_credit_gap import ROOT, capture


if __name__ == "__main__":
    capture(ROOT / "output/tasks/p0-ml-research-20261215/official_credit_endpoints_20261113_1211_v1",
            ("20261113", "20261211"))
