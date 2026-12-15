"""唯讀盤點暖機模型封存名單的 H20 價格與已收錄事件；不計算績效。"""
from __future__ import annotations

import json

from scripts.research.audit_sleeve_replay_inputs import DATA, PINS, inspect, read_pinned
from scripts.research.audit_v27_warmup_result import WARM


def main():
    pins = json.loads((WARM / 'hashes.json').read_text(encoding='utf8'))
    if (pins['inputs']['data/top300_rich_ohlcv_2017_202611.json.gz'] != PINS['prices']
            or pins['inputs']['data/twse_tpex_corp_actions_2017_202611.json.gz'] != PINS['actions']):
        raise ValueError('warmup input pins differ')
    report = read_pinned(WARM / 'report.json.gz', pins['outputs']['report.json.gz'])
    prices = read_pinned(DATA / 'top300_rich_ohlcv_2017_202611.json.gz', PINS['prices'])
    actions = read_pinned(DATA / 'twse_tpex_corp_actions_2017_202611.json.gz', PINS['actions'])
    result = inspect(report, prices, actions)
    result['report_sha256'] = pins['outputs']['report.json.gz']
    result['limitations'].append('暖機候選可能與調整價基準不同；無證據證明事件及價格來源完整或當日可得')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
