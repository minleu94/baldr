"""唯讀查核既有交易所面額變更原件，不回填歷史可得時鐘。"""
from html.parser import HTMLParser
import hashlib
import io
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
TWSE_DIR = ROOT / 'output/arena_twse_action_type_gap_sources_2014_20261108_v2'
TPEX_DIR = ROOT / 'output/tpex_action_reference_candidates_20261109_v1'
TWSE_SHA = 'fd2272ae599ab8a072fc0920939a703a8151e64562fd5922f80d350323bd1a74'
TPEX_SHA = '2de7ac63af259c2332dd042e1142eb8ffdd17ac437a4bf243f648db37ba76d23'


class TextCells(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = []
        self.value = None

    def handle_starttag(self, tag, attrs):
        if tag in ('td', 'th'):
            self.value = ''

    def handle_data(self, data):
        if self.value is not None:
            self.value += data

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self.value is not None:
            self.cells.append(self.value.strip().rstrip(':：'))
            self.value = None


def tpex_details(raw):
    parser = TextCells()
    parser.feed(raw)
    if len(parser.cells) % 2:
        raise ValueError('invalid details')
    pairs = list(zip(parser.cells[::2], parser.cells[1::2], strict=True))
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate details')
    return dict(pairs)


def archive(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('archive hash mismatch')
    return ZipFile(io.BytesIO(data))


def main():
    receipt = json.loads((TWSE_DIR / 'capture_receipt.json').read_text(encoding='utf8'))
    source = next(x for x in receipt['source_receipts'] if x['source_id'] == 'twse.TWTB8U.par_value_change_resumption_reference')
    with archive(TWSE_DIR / 'twse_action_type_reference_candidates_v2.zip', TWSE_SHA) as z:
        raw = z.read('raw/TWTB8U_20140101_20261108.json')
    if hashlib.sha256(raw).hexdigest() != source['response_sha256']:
        raise ValueError('TWSE response hash mismatch')
    doc = json.loads(raw)
    twse = []
    for symbol, day in (('6415', '111/07/13'), ('6919', '114/07/21'), ('6949', '115/09/07')):
        rows = [dict(zip(doc['fields'], row, strict=True)) for row in doc['data']
                if row[doc['fields'].index('股票代號')] == symbol and row[doc['fields'].index('恢復買賣日期')] == day]
        if len(rows) != 1:
            raise ValueError('TWSE row missing or ambiguous')
        twse.append(rows[0])
    with archive(TPEX_DIR / 'tpex_action_reference_candidates_v1.zip', TPEX_SHA) as z:
        manifest = json.loads(z.read('manifest.json'))
        pin = next(item for item in manifest['annual_response_receipts']
                   if item['response_path'] == 'raw/par_value_resume_reference_2025_attempt1.bin')
        raw_tpex = z.read(pin['response_path'])
    if hashlib.sha256(raw_tpex).hexdigest() != pin['response_sha256'] or pin['status'] != 'success':
        raise ValueError('TPEx response hash mismatch')
    table = json.loads(raw_tpex)['tables'][0]
    rows = [dict(zip(table['fields'], row, strict=True)) for row in table['data']
            if row[table['fields'].index('證券代號')].strip() == '5314'
            and row[table['fields'].index('恢復買賣日期')] == '1140331']
    if len(rows) != 1:
        raise ValueError('TPEx row missing or ambiguous')
    details = tpex_details(rows[0]['詳細資料'])
    if (details.get('變更股票面額換股率') != '20.00000000'
            or details.get('停止買賣日期') != '114/03/20'
            or details.get('恢復買賣日期') != '114/03/31'):
        raise ValueError('TPEx terms mismatch')
    print(json.dumps({'twse': twse, 'twse_sha256': source['response_sha256'],
                      'twse_captured_at_utc': source['captured_at_utc'],
                      'tpex_symbol': '5314', 'tpex_details': details, 'tpex_sha256': pin['response_sha256'],
                      'tpex_request_started_at_utc': pin['request_started_at_utc'],
                      'candidate_only': True, 'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['事後原件未證明歷史首發時鐘或完整事件；TWSE 表未明載換股率',
                                      'TPEx 請求開始時間非證明最早取得時間；未處理零股或實際成交']},
                     ensure_ascii=False))


if __name__ == '__main__':
    main()
