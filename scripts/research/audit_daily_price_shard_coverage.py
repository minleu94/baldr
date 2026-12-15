"""以固定日曆與日內截點核查研究行情分片；不讀取逐列資料。"""
from collections import Counter
from datetime import date, timedelta
import json
from pathlib import Path
import sys

from scripts.research.colab_shards import ROOT, select_shard, sessions


def audit(root: Path, decision: date, *, window: int = 60) -> dict:
    if type(window) is not int or window < 1:
        raise ValueError('invalid window')
    calendar = list(sessions(decision - timedelta(days=120), decision))
    if len(calendar) < window or calendar[-1] != decision.isoformat():
        raise ValueError('insufficient calendar')
    days = calendar[-window:]
    counts, by_day = Counter(), {}
    for day in days:
        folder = root / 'daily_source_rows' / day
        if not folder.is_dir():
            status = 'no_day_directory'
        else:
            try:
                source = select_shard(folder, day)
                status = 'selected_manifest_payload_not_checked' if source[0].is_file() else 'missing_payload_file'
            except (ValueError, OSError, KeyError, TypeError) as exc:
                status = 'no_eligible_same_day_run' if str(exc).startswith('no_eligible_run:') else 'invalid_or_unreadable_receipt'
        counts[status] += 1
        by_day[day] = status
    return {'decision': decision.isoformat(), 'first': days[0], 'window': window,
            'counts': dict(counts), 'by_day': by_day, 'candidate_only': True, 'formal_pit': False,
            'promotion_eligible': False,
            'limitations': ['僅核對收據與 manifest，未讀 payload 或核對資料欄位與雜湊',
                            '同日完成不等於行情版本、證券身分或完整母體已驗',
                            '僅搜尋設定的 daily_source_rows 目錄']}


if __name__ == '__main__':
    configured = json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())
    print(json.dumps(audit(Path(configured['active_root']), date.fromisoformat(sys.argv[1])), ensure_ascii=False))
