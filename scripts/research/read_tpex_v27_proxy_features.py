"""按建檔完成時鐘讀取隔離的上櫃事後代理，未驗身分與單位均不放行。"""
from datetime import datetime
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re

from scripts.research.historical_issuer_crosswalk import ROOT

BASE = ROOT / 'output/tasks/p0-ml-research-20261215'
DATA = BASE / 'tpex_v27_proxy_features_20261214_v1.json'
RECEIPT = BASE / 'evidence/tpex-v27-proxy-feature-v1/build.process.json'
DATA_SHA = '719bbce933e20a5b40550525a32818033cce0897411bb48255ba628b94681d53'
RECEIPT_SHA = 'f22146a2beb24f8b4eee94a630fdd26795b00cd493a551e97dc6ae27b2d0f65e'
DATA_V2 = BASE / 'tpex_v27_proxy_features_20261214_v2.json'
RECEIPT_V2 = BASE / 'evidence/tpex-v27-proxy-feature-v2/build.process.json'
DATA_V2_SHA = '7a13c1300ed6caf536b69944572edd86f0d26bb4fff70330c59b729a3ae07e99'
RECEIPT_V2_SHA = 'ef99ffde12b298cff273fd225e93cef8ff91b5ab94876c787faeb188a44058af'
NAMES = ('foreign_net_turnover_ratio_5', 'foreign_net_turnover_ratio_20',
         'foreign_positive_buy_streak', 'trust_net_turnover_ratio_5',
         'trust_net_turnover_ratio_20', 'trust_positive_buy_streak',
         'margin_balance_20d_reduction_rate', 'institutional_buy_margin_reduction_sedimentation_20')


def read(*, asof: datetime, data_path: Path | None = None, receipt_path: Path | None = None,
         version: str = 'v1'):
    if asof.utcoffset() is None:
        raise ValueError('asof requires timezone')
    if version == 'v1':
        data_path, receipt_path = data_path or DATA, receipt_path or RECEIPT
        data_sha, receipt_sha = DATA_SHA, RECEIPT_SHA
    elif version == 'v2':
        data_path, receipt_path = data_path or DATA_V2, receipt_path or RECEIPT_V2
        data_sha, receipt_sha = DATA_V2_SHA, RECEIPT_V2_SHA
    else:
        raise ValueError('unsupported version')
    meta = receipt_path.read_bytes()
    if hashlib.sha256(meta).hexdigest() != receipt_sha:
        raise ValueError('build receipt hash mismatch')
    receipt = json.loads(meta)
    if (receipt.get('name') != 'build' or receipt.get('status') != 'pass'
            or receipt.get('return_code') != 0 or receipt.get('process_tree_closed') is not True):
        raise ValueError('build did not complete cleanly')
    end = datetime.fromisoformat(receipt['ended_at'])
    if end.utcoffset() is None or asof < end:
        raise ValueError('feature artifact not yet available')
    raw = data_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != data_sha:
        raise ValueError('feature artifact hash mismatch')
    doc = json.loads(raw)
    if (doc.get('schema') != 'baldr.p0.tpex-v27-proxy-features.' + version
            or doc.get('formal_pit') is not False or doc.get('promotion_eligible') is not False):
        raise ValueError('invalid artifact scope')
    rows, seen = [], set()
    for row in doc['rows']:
        symbol = row['symbol']
        cutoff = datetime.fromisoformat(row['observed_cutoff'])
        if (not re.fullmatch(r'[0-9A-Za-z]+', symbol) or symbol in seen
                or cutoff.utcoffset() is None or cutoff > end
                or row['report_date'] != '2026-12-14'
                or row['source_qualification'] != 'retrospective_unverified_identity_and_unit'
                or row['formal_pit'] is not False or row['promotion_eligible'] is not False
                or set(row['features']) - set(NAMES)
                or not re.fullmatch(r'[0-9a-f]{64}', row['input_series_sha256'])):
            raise ValueError('invalid feature row')
        seen.add(symbol)
        values = {}
        for key, value in row['features'].items():
            try:
                number = Decimal(value)
            except (InvalidOperation, ValueError, TypeError) as exc:
                raise ValueError('invalid numeric feature') from exc
            if not number.is_finite():
                raise ValueError('non-finite feature')
            values[key] = number
        rows.append({'symbol': symbol, 'values': values, 'missing_reasons': row['missing_reasons'],
                     'input_series_sha256': row['input_series_sha256']})
    if len(rows) != 816:
        raise ValueError('unexpected row count')
    return {'rows': rows, 'report_date': '2026-12-14', 'artifact_available_at': end,
            'data_sha256': data_sha, 'receipt_sha256': receipt_sha,
            'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False}
