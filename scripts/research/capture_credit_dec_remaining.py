"""擷取 12 月缺口報表，另存來源且不改正式庫。"""
from scripts.research.capture_official_credit_gap import ROOT, capture


if __name__ == '__main__':
    capture(ROOT / 'output/tasks/p0-ml-research-20261215/official_credit_dec_remaining_v1',
            ('20261202', '20261207', '20261209', '20261210', '20261211', '20261214', '20261215'))
