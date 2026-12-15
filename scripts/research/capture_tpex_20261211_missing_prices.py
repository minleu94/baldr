"""針對固定 12/11 當期名錄之上櫃缺價，保存事後官方日報。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from urllib.request import Request, urlopen

from scripts.research.audit_price_amount_vintage_sample import DB, read_amounts
from scripts.research.audit_price_amount_vintage_universe import DENOMINATOR
from scripts.research.capture_tpex_20220504_prices import analyze
from scripts.research.colab_shards import ROOT, select_shard
from scripts.research.read_prospective_company_listings import read_listings

DAY = '2026-12-11'
URL = 'https://www.tpex.org.tw/web/stock/aftertrading/otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&d=115%2F12%2F11&se=AL&s=0%2Casc%2C0&o=json'
OUT = ROOT / 'output/tasks/p0-ml-research-20261215/official_tpex_missing_20261211_v1'


def missing_targets(companies: dict, observed: dict, db_symbols: set[str]) -> list[str]:
    return sorted(symbol for symbol, meta in companies.items()
                  if meta['market'] == 'tpex' and meta['listing_date'] <= DAY
                  and observed[symbol]['status'] == 'missing_symbol' and symbol not in db_symbols)


def main() -> None:
    cutoff = datetime.fromisoformat('2026-12-11T21:20:00+08:00')
    cohort = read_listings(DENOMINATOR, decision_at=cutoff)
    root = Path(json.loads((ROOT / 'output/ml_research_storage.json').read_bytes())['active_root'])
    shard = select_shard(root / 'daily_source_rows' / DAY, DAY)
    observed = read_amounts(shard, DAY, tuple(cohort['companies']))
    with sqlite3.connect(DB.resolve().as_uri() + '?mode=ro', uri=True) as db:
        db.execute('PRAGMA query_only=ON')
        present = {str(row[0]) for row in db.execute('SELECT "證券代號" FROM daily_prices WHERE "日期"=?', ('20261211',))}
    symbols = missing_targets(cohort['companies'], observed, present)
    if not symbols:
        raise ValueError('no fixed missing candidates')
    OUT.mkdir(parents=True, exist_ok=False)
    request = Request(URL, headers={'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    with urlopen(request, timeout=30) as response:
        raw = response.read(5000001)
        captured = datetime.now(timezone.utc).isoformat()
        if response.status != 200 or len(raw) > 5000000:
            raise ValueError('invalid HTTP response')
    (OUT / 'response.json').write_bytes(raw)
    result = {'requested_date': DAY, 'url': URL, 'observed_at_utc': captured,
              'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw),
              'denominator_sha256': cohort['denominator_sha256'], 'shard_sha256': shard[1],
              'summary': analyze(json.loads(raw.decode('utf-8-sig')), symbols, day=DAY),
              'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
              'limitations': ['事後取得不證歷史版本或可成交，缺報表列不能推定停牌',
                              '僅檢查上櫃指定缺價候選，不寫正式庫或訓練資料']}
    (OUT / 'capture_receipt.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
