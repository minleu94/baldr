"""隔離擷取 2026-08-25／26 公開信用原件，用於事後邊界對照。"""
from scripts.research.capture_official_credit_gap import ROOT, capture

OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_boundary_20260825_26_v1'


if __name__ == '__main__':
    capture(OUT, ('20260825', '20260826'))
