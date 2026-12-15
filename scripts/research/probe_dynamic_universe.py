"""唯讀試算單一決策日的歷史身分及流動性候選。"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path
import sqlite3
import sys

from ml_module.research_dynamic_universe import candidate_from_episodes, diagnose_universe
from scripts.research.colab_shards import sessions
from scripts.research.read_issuer_candidates import load_candidates


def probe(db_path: Path, issuer_dir: Path, decision: date, *, include_ranked: bool = False,
          allow_retrospective: bool = False) -> dict:
    # 已公告的臨時休市；依公告日限制可得性。
    notices = ((date(2026, 7, 9), date(2026, 7, 10)),
               (date(2026, 10, 22), date(2026, 10, 23)))
    typhoon_closures = {closed for announced, closed in notices if announced <= decision}
    calendar = tuple(value for day in sessions(decision - timedelta(days=120), decision)
                     if (value := date.fromisoformat(day)) not in typhoon_closures)
    if len(calendar) < 60 or calendar[-1] != decision:
        raise ValueError("insufficient verified calendar")
    required = calendar[-60:]
    episodes, counts = load_candidates(issuer_dir)
    grouped = defaultdict(list)
    with sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        db.execute("PRAGMA query_only=ON")
        rows = db.execute('SELECT "日期", "證券代號", "成交金額" FROM daily_prices WHERE "日期" BETWEEN ? AND ?',
                          (required[0].strftime("%Y%m%d"), decision.strftime("%Y%m%d")))
        for day, symbol, amount in rows:
            text = str(day)
            if len(text) != 8 or amount is None:
                continue
            parsed = date(int(text[:4]), int(text[4:6]), int(text[6:]))
            if parsed in required:
                grouped[str(symbol)].append((parsed, amount))
    candidates = []
    identity_excluded = 0
    for episode in episodes:
        candidate = candidate_from_episodes(episode.symbol, decision, [episode], tuple(grouped[episode.symbol]),
                                            allow_retrospective=allow_retrospective)
        if candidate is not None:
            candidates.append(candidate)
        else:
            identity_excluded += 1
    diagnostic = diagnose_universe(candidates, decision, trading_calendar=calendar,
                                   require_verified_tradability=False)
    selected = diagnostic['selected']
    example_dates = {day for day, _ in grouped.get("2330", [])}
    result = {**counts, "decision": decision.isoformat(), "eligible_candidates": len(candidates),
            "ranked_count": len(selected), "top10": selected[:10],
            "identity_episode_excluded": identity_excluded,
            "liquidity_exclusion_reasons": dict(Counter(diagnostic['excluded'].values())),
            "example_2330_missing_dates": [day.isoformat() for day in required if day not in example_dates],
            "retrospective_roster": allow_retrospective,
            "limitation": "現行名錄候選、無已下市母體，行情修訂與可成交時鐘未驗證"}
    if include_ranked:
        result["ranked"] = selected
    return result


if __name__ == "__main__":
    import json
    if len(sys.argv) not in (4, 5) or (len(sys.argv) == 5 and sys.argv[4] != '--retrospective'):
        raise ValueError('invalid arguments')
    print(json.dumps(probe(Path(sys.argv[1]), Path(sys.argv[2]), date.fromisoformat(sys.argv[3]),
                           allow_retrospective=len(sys.argv) == 5), ensure_ascii=False))
