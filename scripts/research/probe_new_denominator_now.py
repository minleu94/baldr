"""以執行時實際時鐘讀回隔離當期公司名錄，不作交易資格判定。"""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path

from scripts.research.read_prospective_company_listings import read_listings


def main() -> None:
    path = Path('output/tasks/p0-ml-research-20261215/prospective_denominator_20261216_v3/denominator.json')
    now = datetime.now(timezone.utc)
    source = read_listings(path, decision_at=now)
    counts = Counter(item['market'] for item in source['companies'].values())
    print(json.dumps({'decision_at': now.isoformat(), 'company_candidates': len(source['companies']),
                      'markets': dict(counts), 'denominator_sha256': source['denominator_sha256'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['僅當日公司名錄；不證普通股、歷史身分或可交易性',
                                      '與月營收同日不代表日級來源資格或模型可訓練']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
