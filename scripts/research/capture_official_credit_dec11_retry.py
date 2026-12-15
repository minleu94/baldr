"""重試 12/11 公開報表，以獨立收據保存結果。"""
from scripts.research.capture_official_credit_gap import ROOT, capture


if __name__ == "__main__":
    capture(ROOT / "output/tasks/p0-ml-research-20261215/official_credit_dec11_retry_v1", ("20261211",))
