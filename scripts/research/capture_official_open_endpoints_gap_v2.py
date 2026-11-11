"""官方市場開盤端點擷取與分類查核（Bucket 3 / Bucket 7 / Bucket 5-6 缺失開盤）。

查詢 TWSE STOCK_DAY / MI_INDEX 與 TPEx tradingStock / otc 官方端點，
並與 halt/resume、減資暫停交易、面額變更及分割資料交叉核對。
僅寫入獨立工作目錄 `output/arena_e0_e3_gap_audit_work_20261111_v1/open_endpoints_gap_v2/`，
絕不覆寫既有 v8/E0-E3 v4/spotcheck 等不可變基線包或寫入正式 DB。
"""

from __future__ import annotations

from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile


ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output"
PHASE1_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "phase1_inventory"
OUT_DIR = OUTPUT / "arena_e0_e3_gap_audit_work_20261111_v1" / "open_endpoints_gap_v2"
RAW_MONTH_DIR = OUT_DIR / "raw_monthly"
RAW_DAILY_DIR = OUT_DIR / "raw_daily"
JOURNAL_PATH = OUT_DIR / "capture_records.jsonl"

TWSE_STOCK_DAY_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/STOCK_DAY"
TWSE_MI_INDEX_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
TPEX_TRADING_STOCK_URL = "https://www.tpex.org.tw/www/zh-tw/afterTrading/tradingStock"
TPEX_OTC_URL = "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc"

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"

V8_ZIP = OUTPUT / "ml_arena_liquid150_open_recovered_20261109_v8" / "arena_liquid150_full_candidate_matrix_v8.zip"
V12_ZIP = OUTPUT / "ml_arena_observed_population_20261108_v12" / "arena_observed_population_v12_colab.zip"
SPOTCHECK_ZIP = OUTPUT / "arena_open_daily_endpoint_spotcheck_20261109_v1.zip"
TWSE_GAP_V2_ZIP = OUTPUT / "arena_twse_action_type_gap_sources_2014_20261108_v2" / "twse_action_type_reference_candidates_v2.zip"
TPEX_CAP_RED_DIR = OUTPUT / "tpex_capital_reduction_history_2014_20261108_v3" / "raw"
TPEX_HALT_DIR = OUTPUT / "ml_arena_tpex_halt_resume_history_20261109_v2"
FA_RAW_ROOT = Path(
    r"F:\Min\Python\Project\FA_Data\output\release_v4\official_market_events\runs"
    r"\official-market-events-7f720e66aa7a1001a2b8f014\raw"
)

ROC_RE = re.compile(r"^(\d{2,3})[年/](\d{2})[月/](\d{2})日?$")


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _to_iso_date(val: Any) -> str | None:
    s = str(val or "").strip().replace("-", "/")
    parts = s.split("/")
    if len(parts) != 3:
        return None
    try:
        y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
    except ValueError:
        return None
    if y < 1000:
        y += 1911
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


def _open_status(raw_open: str | None) -> tuple[str, str]:
    if raw_open is None:
        return "source_row_absent", ""
    s = str(raw_open).strip()
    if not s or s in ("--", "-", "N/A"):
        return "source_open_blank_or_non_numeric", s
    try:
        dec = Decimal(s.replace(",", ""))
        if dec > 0:
            return "source_open_positive", str(dec)
        return "source_open_nonpositive", s
    except InvalidOperation:
        return "source_open_blank_or_non_numeric", s


def _http_fetch(url: str, method: str = "GET", body: bytes | None = None, referer: str = "") -> tuple[int, bytes, str | None]:
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
    }
    if referer:
        headers["Referer"] = referer
    if body is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded; charset=UTF-8"
    for attempt in range(1, 4):
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                return getattr(resp, "status", 200), resp.read(), None
        except urllib.error.HTTPError as exc:
            b = exc.read()
            if exc.code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return exc.code, b, str(exc)
        except Exception as exc:
            if attempt < 3:
                time.sleep(1.5 * attempt)
                continue
            return 0, b"", str(exc)
    return 0, b"", "unreachable"


def _load_halt_and_event_context() -> dict[str, list[dict[str, str]]]:
    """載入 TWTAUU / TWTAWU / TWTB8U / TWTCAU / TPEx cap_red / halt_resume 供缺失日期脈絡判讀。"""
    ctx: dict[str, list[dict[str, str]]] = defaultdict(list)

    # 1. v12 twtauu_2026 & FA_Data TWTAUU
    def add_twtauu(data: list[list[Any]], fields: list[str], src: str) -> None:
        for rec in data:
            rm = dict(zip(fields, rec))
            sym = str(rm.get("股票代號", "")).strip()
            resume_dt = _to_iso_date(str(rm.get("恢復買賣日期", "")).replace("年", "/").replace("月", "/").replace("日", ""))
            halt_dt = _to_iso_date(str(rm.get("停止買賣日期", "")).replace("年", "/").replace("月", "/").replace("日", ""))
            if sym and resume_dt:
                ctx[sym].append({"kind": "TWSE_TWTAUU_cap_reduction", "halt_date": halt_dt or "", "resume_date": resume_dt, "source": src})

    with zipfile.ZipFile(V12_ZIP) as z12:
        if "raw/twse_action_refresh_2026/twtauu_2026.json" in [i.filename for i in z12.infolist()]:
            d = json.loads(z12.read("raw/twse_action_refresh_2026/twtauu_2026.json").decode("utf-8"))
            add_twtauu(d.get("data", []), d.get("fields", []), "v12/twtauu_2026")

    fa_tauu = FA_RAW_ROOT / "twse.TWTAUU.capital_reduction_result"
    if fa_tauu.exists():
        for rp in fa_tauu.glob("year=*/response.json"):
            d = json.loads(rp.read_text(encoding="utf-8"))
            add_twtauu(d.get("data", []), d.get("fields", []), f"FA_TWTAUU/{rp.parent.name}")

    # 2. TWSE gap sources v2 (TWTB8U / TWTCAU)
    if TWSE_GAP_V2_ZIP.exists():
        with zipfile.ZipFile(TWSE_GAP_V2_ZIP) as zt:
            with gzip.open(zt.open("twse_action_type_reference_candidates.csv.gz"), "rt", encoding="utf-8-sig") as f:
                for r in csv.DictReader(f):
                    raw = json.loads(r.get("raw_fields_json") or "{}")
                    halt_s = raw.get("停止買賣起日") or raw.get("停止買賣日期") or ""
                    halt_dt = _to_iso_date(str(halt_s).replace("年", "/").replace("月", "/").replace("日", "")) or ""
                    ctx[r["symbol"].strip()].append(
                        {"kind": r["event_type"], "halt_date": halt_dt, "resume_date": r["event_date"].strip(), "source": r["source_id"]}
                    )

    # 3. TPEx capital reduction raw
    if TPEX_CAP_RED_DIR.exists():
        for p in TPEX_CAP_RED_DIR.glob("*.json"):
            d = json.loads(p.read_text(encoding="utf-8"))
            for t in d.get("tables", []):
                fields = t.get("fields", [])
                for rec in t.get("data", []):
                    rm = dict(zip(fields, rec))
                    sym = str(rm.get("代號") or rm.get("股票代號") or "").strip()
                    res = _to_iso_date(rm.get("恢復買賣日期") or rm.get("恢復交易日") or "")
                    halt = _to_iso_date(rm.get("停止買賣日期") or rm.get("停止交易起日") or "")
                    if sym and res:
                        ctx[sym].append({"kind": "TPEx_cap_reduction", "halt_date": halt or "", "resume_date": res, "source": p.name})

    # 4. TPEx halt/resume normalized if present
    tpex_halt_zip = TPEX_HALT_DIR / "arena_tpex_halt_resume_history_v2.zip"
    if tpex_halt_zip.exists():
        with zipfile.ZipFile(tpex_halt_zip) as zh:
            for info in zh.infolist():
                if info.filename.endswith(".csv.gz"):
                    with gzip.open(zh.open(info.filename), "rt", encoding="utf-8-sig") as f:
                        for r in csv.DictReader(f):
                            sym = str(r.get("symbol") or "").strip()
                            if sym:
                                ctx[sym].append(
                                    {
                                        "kind": f"TPEx_halt:{r.get('reason','')}",
                                        "halt_date": str(r.get("halt_date") or r.get("effective_date") or ""),
                                        "resume_date": str(r.get("resume_date") or ""),
                                        "source": info.filename,
                                    }
                                )

    # 5. TWSE TWTAWU halt/resume from FA_Data
    fa_tawu = FA_RAW_ROOT / "twse.TWTAWU.halt_resume"
    if fa_tawu.exists():
        for rp in fa_tawu.glob("**/response.json"):
            d = json.loads(rp.read_text(encoding="utf-8"))
            fields = d.get("fields", [])
            for rec in d.get("data", []):
                rm = dict(zip(fields, rec))
                sym = str(rm.get("證券代號") or rm.get("股票代號") or "").strip()
                halt_dt = _to_iso_date(str(rm.get("暫停交易日期") or "").replace("年", "/").replace("月", "/").replace("日", ""))
                res_dt = _to_iso_date(str(rm.get("恢復交易日期") or "").replace("年", "/").replace("月", "/").replace("日", ""))
                if sym and (halt_dt or res_dt):
                    ctx[sym].append({"kind": "TWSE_TWTAWU_halt_resume", "halt_date": halt_dt or "", "resume_date": res_dt or "", "source": str(rp.parent.name)})

    # 6. Issuer termination events in v8
    with zipfile.ZipFile(V8_ZIP) as z8:
        with gzip.open(z8.open("issuer_identity/issuer_termination_events_2014_2026.csv.gz"), "rt", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                sym = str(r.get("code") or r.get("symbol") or "").strip()
                if sym:
                    ctx[sym].append(
                        {
                            "kind": f"termination:{r.get('market','')}:{r.get('source_id','')}",
                            "halt_date": str(r.get("termination_date") or ""),
                            "resume_date": "",
                            "source": "v8/issuer_termination_events",
                        }
                    )

    return ctx


def _extract_from_twse_stock_day(payload: Any, target_date: str) -> tuple[str, str, list[Any] | None]:
    if not isinstance(payload, dict):
        return "invalid_json", "", None
    fields = [str(x).strip() for x in payload.get("fields", [])]
    data = payload.get("data", [])
    if not isinstance(data, list):
        return "no_data_table", "", None
    di = next((i for i, x in enumerate(fields) if "日期" in x), None)
    oi = next((i for i, x in enumerate(fields) if "開盤" in x), None)
    if di is None or oi is None:
        return "no_data_table", "", None
    for row in data:
        if len(row) > max(di, oi) and _to_iso_date(row[di]) == target_date:
            st, val = _open_status(row[oi])
            return st, val, row
    return "source_row_absent", "", None


def _extract_from_tpex_trading_stock(payload: Any, target_date: str) -> tuple[str, str, list[Any] | None]:
    if not isinstance(payload, dict):
        return "invalid_json", "", None
    tables = payload.get("tables", [])
    t0 = tables[0] if tables else {}
    fields = [str(x).strip() for x in t0.get("fields", [])]
    data = t0.get("data", [])
    if not isinstance(data, list):
        return "no_data_table", "", None
    di = next((i for i, x in enumerate(fields) if "日" in x), None)
    oi = next((i for i, x in enumerate(fields) if "開盤" in x), None)
    if di is None or oi is None:
        return "no_data_table", "", None
    for row in data:
        if len(row) > max(di, oi) and _to_iso_date(row[di]) == target_date:
            st, val = _open_status(row[oi])
            return st, val, row
    return "source_row_absent", "", None


def _extract_from_twse_mi_index(payload: Any, symbol: str) -> tuple[str, str, list[Any] | None]:
    if not isinstance(payload, dict):
        return "invalid_json", "", None
    for tbl in payload.get("tables", []):
        fields = [str(x).strip() for x in tbl.get("fields", [])]
        if "證券代號" in fields and "開盤價" in fields:
            si = fields.index("證券代號")
            oi = fields.index("開盤價")
            for row in tbl.get("data", []):
                if len(row) > max(si, oi) and str(row[si]).strip() == symbol:
                    st, val = _open_status(row[oi])
                    return st, val, row
    return "source_row_absent", "", None


def _extract_from_tpex_otc(payload: Any, symbol: str) -> tuple[str, str, list[Any] | None]:
    if not isinstance(payload, dict):
        return "invalid_json", "", None
    for tbl in payload.get("tables", []):
        fields = [str(x).strip() for x in tbl.get("fields", [])]
        si = next((i for i, x in enumerate(fields) if "代號" in x), None)
        oi = next((i for i, x in enumerate(fields) if "開盤" in x), None)
        if si is not None and oi is not None:
            for row in tbl.get("data", []):
                if len(row) > max(si, oi) and str(row[si]).strip() == symbol:
                    st, val = _open_status(row[oi])
                    return st, val, row
    return "source_row_absent", "", None


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    RAW_MONTH_DIR.mkdir(parents=True, exist_ok=True)
    RAW_DAILY_DIR.mkdir(parents=True, exist_ok=True)

    # Assemble all target keys
    target_keys: dict[tuple[str, str], dict[str, Any]] = {}

    def register_key(sym: str, dt: str, bucket: str, note: str = "") -> None:
        k = (sym, dt)
        item = target_keys.setdefault(k, {"symbol": sym, "session_date": dt, "buckets": set(), "notes": []})
        item["buckets"].add(bucket)
        if note:
            item["notes"].append(note)

    b3 = json.loads((PHASE1_DIR / "bucket3_twse_2886_4.json").read_text(encoding="utf-8"))
    for r in b3:
        register_key(r["symbol"], r["exit_date"], "bucket3_2886", r["sample_id"])

    b7 = json.loads((PHASE1_DIR / "bucket7_missing_open_64_keys.json").read_text(encoding="utf-8"))
    for x in b7:
        register_key(x["symbol"], x["session_date"], "bucket7_64_keys", f"occ={x['row_occurrences']}")

    b5 = json.loads((PHASE1_DIR / "bucket5_twse_quanxi_250.json").read_text(encoding="utf-8"))
    for x in b5:
        for mk in x["missing_open_endpoint_keys"]:
            _, sym, dt = mk.split(":")
            register_key(sym, dt, "bucket5_twse_quanxi", x["event_key"])

    b6 = json.loads((PHASE1_DIR / "bucket6_tpex_remaining_104.json").read_text(encoding="utf-8"))
    for x in b6:
        if x["still_excluded_pairs"] == 0:
            continue
        for mk in x["missing_open_endpoint_keys"]:
            _, sym, dt = mk.split(":")
            register_key(sym, dt, f"bucket6_tpex_{x['action_label']}", x["event_key"])

    print(f"總計唯一待查開盤 (symbol, date) 鍵數: {len(target_keys)}")
    event_ctx = _load_halt_and_event_context()

    # Load spotcheck zip pre-captured daily responses so we preserve and reuse their hashes too
    spotcheck_files: dict[tuple[str, str], bytes] = {}
    if SPOTCHECK_ZIP.exists():
        with zipfile.ZipFile(SPOTCHECK_ZIP) as zs:
            for dt_s, fname, venue in [
                ("2017-07-27", "twse_20170727_mi_index.json", "twse"),
                ("2018-06-29", "twse_20180629_mi_index.json", "twse"),
                ("2024-07-19", "twse_20240719_mi_index.json", "twse"),
                ("2024-07-19", "tpex_20240719_afterTrading_otc.json", "tpex"),
            ]:
                spotcheck_files[(venue, dt_s)] = zs.read(fname)

    # Step 1: Query TWSE STOCK_DAY & TPEx tradingStock by unique (symbol, YYYY-MM)
    sym_months = sorted({(sym, dt[:7]) for sym, dt in target_keys.keys()})
    print(f"需查詢不重複 (symbol, YYYY-MM) 月度表組數: {len(sym_months)} (TWSE + TPEx)")

    monthly_cache: dict[tuple[str, str, str], dict[str, Any]] = {}
    for idx, (sym, ym) in enumerate(sym_months, 1):
        y, m = ym.split("-")
        # TWSE STOCK_DAY
        twse_rel = f"twse_stock_day_{sym}_{y}{m}.json"
        twse_path = RAW_MONTH_DIR / twse_rel
        twse_url = f"{TWSE_STOCK_DAY_URL}?{urllib.parse.urlencode({'date': f'{y}{m}01', 'stockNo': sym, 'response': 'json'})}"
        if twse_path.exists() and twse_path.stat().st_size > 20:
            tb = twse_path.read_bytes()
            t_code, t_err = 200, None
        else:
            t_code, tb, t_err = _http_fetch(twse_url, method="GET", referer="https://www.twse.com.tw/zh/trading/historical/stock-day.html")
            twse_path.write_bytes(tb)
            time.sleep(0.25)
        try:
            t_json = json.loads(tb.decode("utf-8"))
        except Exception:
            t_json = None
        monthly_cache[("TWSE", sym, ym)] = {"path": f"raw_monthly/{twse_rel}", "sha256": _sha256_bytes(tb), "http_status": t_code, "url": twse_url, "payload": t_json}

        # TPEx tradingStock
        tpex_rel = f"tpex_trading_stock_{sym}_{y}{m}.json"
        tpex_path = RAW_MONTH_DIR / tpex_rel
        tpex_params = {"code": sym, "date": f"{y}/{m}/01", "id": "", "response": "json"}
        tpex_body = urllib.parse.urlencode(tpex_params).encode("utf-8")
        if tpex_path.exists() and tpex_path.stat().st_size > 20:
            pb = tpex_path.read_bytes()
            p_code, p_err = 200, None
        else:
            p_code, pb, p_err = _http_fetch(
                TPEX_TRADING_STOCK_URL,
                method="POST",
                body=tpex_body,
                referer="https://www.tpex.org.tw/zh-tw/mainboard/trading/info/stock-pricing.html",
            )
            tpex_path.write_bytes(pb)
            time.sleep(0.25)
        try:
            p_json = json.loads(pb.decode("utf-8"))
        except Exception:
            p_json = None
        monthly_cache[("TPEx", sym, ym)] = {"path": f"raw_monthly/{tpex_rel}", "sha256": _sha256_bytes(pb), "http_status": p_code, "url": TPEX_TRADING_STOCK_URL, "payload": p_json}

        if idx % 15 == 0 or idx == len(sym_months):
            print(f"月度行情進度 {idx}/{len(sym_months)}...")

    # Check which dates do NOT have positive open in STOCK_DAY/tradingStock -> query venue-wide daily MI_INDEX + otc
    unresolved_dates: set[str] = set()
    first_pass: dict[tuple[str, str], dict[str, Any]] = {}
    for (sym, dt), info in sorted(target_keys.items()):
        ym = dt[:7]
        tm = monthly_cache[("TWSE", sym, ym)]
        pm = monthly_cache[("TPEx", sym, ym)]
        t_st, t_val, t_row = _extract_from_twse_stock_day(tm["payload"], dt)
        p_st, p_val, p_row = _extract_from_tpex_trading_stock(pm["payload"], dt)
        first_pass[(sym, dt)] = {
            "twse_stock_day": {"status": t_st, "val": t_val, "row": t_row, "sha256": tm["sha256"], "path": tm["path"]},
            "tpex_trading_stock": {"status": p_st, "val": p_val, "row": p_row, "sha256": pm["sha256"], "path": pm["path"]},
        }
        if t_st != "source_open_positive" and p_st != "source_open_positive":
            unresolved_dates.add(dt)

    print(f"月度表尚未取得正開盤之不重複日期數 (將查全市場每日 MI_INDEX + TPEx otc): {len(unresolved_dates)}")
    daily_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for idx, dt in enumerate(sorted(unresolved_dates), 1):
        y, m, d = dt.split("-")
        # TWSE MI_INDEX
        twse_d_rel = f"twse_mi_index_{y}{m}{d}.json"
        twse_d_path = RAW_DAILY_DIR / twse_d_rel
        twse_d_url = f"{TWSE_MI_INDEX_URL}?{urllib.parse.urlencode({'date': f'{y}{m}{d}', 'type': 'ALL', 'response': 'json'})}"
        if ("twse", dt) in spotcheck_files:
            tb = spotcheck_files[("twse", dt)]
            twse_d_path.write_bytes(tb)
            t_code = 200
        elif twse_d_path.exists() and twse_d_path.stat().st_size > 200 and "查詢全部資料功能暫停使用" not in twse_d_path.read_text(encoding="utf-8", errors="ignore"):
            tb = twse_d_path.read_bytes()
            t_code = 200
        else:
            t_code, tb, _ = _http_fetch(twse_d_url, method="GET", referer="https://www.twse.com.tw/zh/afterTrading/miIndex.html")
            twse_d_path.write_bytes(tb)
            time.sleep(0.50)
        try:
            t_json = json.loads(tb.decode("utf-8"))
        except Exception:
            t_json = None
        daily_cache[("TWSE", dt)] = {"path": f"raw_daily/{twse_d_rel}", "sha256": _sha256_bytes(tb), "http_status": t_code, "url": twse_d_url, "payload": t_json}

        # TPEx otc
        tpex_d_rel = f"tpex_otc_{y}{m}{d}.json"
        tpex_d_path = RAW_DAILY_DIR / tpex_d_rel
        tpex_d_url = f"{TPEX_OTC_URL}?{urllib.parse.urlencode({'date': f'{y}/{m}/{d}', 'type': 'EW', 'response': 'json'})}"
        if ("tpex", dt) in spotcheck_files:
            pb = spotcheck_files[("tpex", dt)]
            tpex_d_path.write_bytes(pb)
            p_code = 200
        elif tpex_d_path.exists() and tpex_d_path.stat().st_size > 20:
            pb = tpex_d_path.read_bytes()
            p_code = 200
        else:
            p_code, pb, _ = _http_fetch(tpex_d_url, method="GET", referer="https://www.tpex.org.tw/zh-tw/mainboard/trading/info/mi-pricing.html")
            tpex_d_path.write_bytes(pb)
            time.sleep(0.30)
        try:
            p_json = json.loads(pb.decode("utf-8"))
        except Exception:
            p_json = None
        daily_cache[("TPEx", dt)] = {"path": f"raw_daily/{tpex_d_rel}", "sha256": _sha256_bytes(pb), "http_status": p_code, "url": tpex_d_url, "payload": p_json}

        if idx % 10 == 0 or idx == len(unresolved_dates):
            print(f"每日全市場行情進度 {idx}/{len(unresolved_dates)}...")

    # Reconcile each key
    disposition_rows: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    for (sym, dt), info in sorted(target_keys.items()):
        fp = first_pass[(sym, dt)]
        t_st, t_val, t_row = fp["twse_stock_day"]["status"], fp["twse_stock_day"]["val"], fp["twse_stock_day"]["row"]
        p_st, p_val, p_row = fp["tpex_trading_stock"]["status"], fp["tpex_trading_stock"]["val"], fp["tpex_trading_stock"]["row"]

        mi_st, mi_val, mi_row, mi_sha, mi_path = "", "", None, "", ""
        otc_st, otc_val, otc_row, otc_sha, otc_path = "", "", None, "", ""
        if dt in unresolved_dates:
            dm = daily_cache[("TWSE", dt)]
            do = daily_cache[("TPEx", dt)]
            mi_st, mi_val, mi_row = _extract_from_twse_mi_index(dm["payload"], sym)
            otc_st, otc_val, otc_row = _extract_from_tpex_otc(do["payload"], sym)
            mi_sha, mi_path = dm["sha256"], dm["path"]
            otc_sha, otc_path = do["sha256"], do["path"]

        # Context matching
        sym_ctx = event_ctx.get(sym, [])
        nearby_ctx = [
            c
            for c in sym_ctx
            if (c["halt_date"] and c["resume_date"] and c["halt_date"] <= dt <= c["resume_date"])
            or (c["halt_date"] and abs((date.fromisoformat(dt) - date.fromisoformat(c["halt_date"])).days) <= 20)
            or (c["resume_date"] and abs((date.fromisoformat(dt) - date.fromisoformat(c["resume_date"])).days) <= 20)
        ]

        # Classify overall key outcome
        pos_candidates = []
        if t_st == "source_open_positive":
            pos_candidates.append(("TWSE_STOCK_DAY", t_val))
        if p_st == "source_open_positive":
            pos_candidates.append(("TPEx_tradingStock", p_val))
        if mi_st == "source_open_positive":
            pos_candidates.append(("TWSE_MI_INDEX", mi_val))
        if otc_st == "source_open_positive":
            pos_candidates.append(("TPEx_otc", otc_val))

        if pos_candidates:
            vals = {v for _, v in pos_candidates}
            if len(vals) == 1:
                final_status = "recovered_unique_positive_open"
                final_val = next(iter(vals))
            else:
                final_status = "conflicting_positive_opens_across_sources"
                final_val = ";".join(f"{src}={v}" for src, v in pos_candidates)
        elif "source_open_blank_or_non_numeric" in (t_st, p_st, mi_st, otc_st) or "source_open_nonpositive" in (t_st, p_st, mi_st, otc_st):
            final_status = "official_row_present_no_trade_or_nonpositive_open"
            final_val = ""
        elif nearby_ctx:
            kinds = ",".join(sorted({c["kind"] for c in nearby_ctx}))
            final_status = f"absent_from_quotes_with_corporate_halt_or_termination_context:{kinds}"
            final_val = ""
        else:
            final_status = "confirmed_absent_on_twse_and_tpex_daily_and_monthly"
            final_val = ""

        buckets_str = ";".join(sorted(info["buckets"]))
        status_counts[f"{buckets_str}|{final_status}"] += 1
        disposition_rows.append(
            {
                "symbol": sym,
                "session_date": dt,
                "key_str": f"{sym}:{dt}",
                "buckets": buckets_str,
                "notes": ";".join(info["notes"]),
                "final_status": final_status,
                "recovered_open_value": final_val,
                "twse_stock_day_status": t_st,
                "twse_stock_day_open": t_val,
                "twse_stock_day_path": fp["twse_stock_day"]["path"],
                "twse_stock_day_sha256": fp["twse_stock_day"]["sha256"],
                "tpex_trading_stock_status": p_st,
                "tpex_trading_stock_open": p_val,
                "tpex_trading_stock_path": fp["tpex_trading_stock"]["path"],
                "tpex_trading_stock_sha256": fp["tpex_trading_stock"]["sha256"],
                "twse_mi_index_status": mi_st,
                "twse_mi_index_path": mi_path,
                "twse_mi_index_sha256": mi_sha,
                "tpex_otc_status": otc_st,
                "tpex_otc_path": otc_path,
                "tpex_otc_sha256": otc_sha,
                "nearby_corporate_context": json.dumps(nearby_ctx, ensure_ascii=False) if nearby_ctx else "",
                "twse_raw_row": json.dumps(t_row or mi_row, ensure_ascii=False) if (t_row or mi_row) else "",
                "tpex_raw_row": json.dumps(p_row or otc_row, ensure_ascii=False) if (p_row or otc_row) else "",
            }
        )

    csv_path = OUT_DIR / "open_endpoints_gap_v2_audit.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(disposition_rows[0].keys()))
        w.writeheader()
        for r in disposition_rows:
            w.writerow(r)

    summary = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_unique_keys": len(disposition_rows),
        "status_by_bucket": dict(sorted(status_counts.items())),
        "overall_final_status_counts": dict(Counter(r["final_status"] for r in disposition_rows)),
        "bucket7_64_only_counts": dict(
            Counter(r["final_status"] for r in disposition_rows if "bucket7_64_keys" in r["buckets"])
        ),
        "bucket3_2886_counts": dict(
            Counter(r["final_status"] for r in disposition_rows if "bucket3_2886" in r["buckets"])
        ),
        "bucket5_6_event_open_counts": dict(
            Counter(
                r["final_status"]
                for r in disposition_rows
                if "bucket5_twse_quanxi" in r["buckets"] or "bucket6_tpex_" in r["buckets"]
            )
        ),
    }
    (OUT_DIR / "audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("完成缺失開盤端點官方查核! 摘要：")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
