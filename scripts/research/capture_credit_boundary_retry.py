"""隔離重試 2026-08-26 公開信用報表，不覆寫前次收據。"""
from scripts.research.capture_official_credit_gap import ROOT, capture

OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_boundary_20260826_retry_v1'


if __name__ == '__main__':
    capture(OUT, ('20260826',))
