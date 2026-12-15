"""補齊 H20 信用起點及次日官方報表，保留實際擷取時鐘。"""
from scripts.research.capture_official_credit_gap import ROOT, capture


if __name__ == '__main__':
    capture(ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_h20_start_v1',
            ('20261116', '20261117'))
