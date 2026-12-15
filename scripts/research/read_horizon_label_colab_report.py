"""Reconcile the retained Colab diagnostic with the supplied 2026 calendar."""
from datetime import date
import json

from scripts.research.colab_shards import ROOT, sessions
from scripts.research.run_horizon_label_colab import validate_summary

LOG = ROOT / 'output/tasks/p0-ml-research-20261215/evidence/horizon-label-colab-real-v1/main.log'


def main():
    records = [json.loads(line) for line in LOG.read_text(encoding='utf8').splitlines() if line.startswith('{')]
    reports = [item for item in records if 'summary' in item]
    if len(reports) != 1:
        raise ValueError('missing or ambiguous report')
    report = reports[0]
    days = list(sessions(date(2026, 11, 20), date(2026, 12, 14)))
    validate_summary(report['summary'], days, require_action_counts=False)
    print(json.dumps({'days': len(days), 'summary': {h: {key: value for key, value in data.items()
                      if key != 'daily'} for h, data in report['summary'].items()},
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'scope': 'supplied projection only; no source, issuer, execution or action validation'}))


if __name__ == '__main__':
    main()
