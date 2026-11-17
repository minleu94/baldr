"""擷取並與 v12 核對 2024 年 1 月 TWSE (2024-01-02..10，7日) 與 TPEx (2024-01-24，1日) 官方缺口日行情原件 v1。

包含兩日重疊錨點（TWSE 2024-01-11、TPEx 2024-01-23）逐列比對 v12 raw daily_prices_raw，確保欄位／單位／精度 100% 一致。
不覆寫任何既有包，結果寫入 output/arena_2024_jan_price_gap_sources_20261111_v1/。
"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import requests


ROOT = Path(__file__).resolve().parents[2]
V12_ZIP = ROOT / "output/ml_arena_observed_population_20261108_v12/arena_observed_population_v12_colab.zip"
EXPECTED_V12_SHA256 = "7d06b5d829f2f01dc6295de29165a634b842fcee6ebdf6df95a9a64f245c32fb"

OUTPUT_DIR = ROOT / "output/arena_2024_jan_price_gap_sources_20261111_v1"
OUTPUT_ZIP = OUTPUT_DIR / "arena_2024_jan_price_gap_sources_v1.zip"
CACHE_DIR = ROOT / "output/.cache_2024_jan_price_gap_v1"

HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Baldr-Arena-Research/1.0"}
TWSE_GAP_DATES = ["2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05", "2024-01-08", "2024-01-09", "2024-01-10"]
TWSE_ANCHOR_DATE = "2024-01-11"
TPEX_GAP_DATES = ["2024-01-24"]
TPEX_ANCHOR_DATE = "2024-01-23"

RAW_FIELDS = ("日期", "證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌價差", "market_source", "raw_member", "raw_sha256")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for blk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(blk)
    return h.hexdigest()


def _fetch_json_cached(session: requests.Session, rel_key: str, url: str) -> tuple[bytes, bool]:
    cache_path = CACHE_DIR / rel_key
    if cache_path.is_file() and cache_path.stat().st_size > 100:
        return cache_path.read_bytes(), True
    last_err: Exception | None = None
    for attempt in range(1, 5):
        try:
            resp = session.get(url, headers=HEADERS, timeout=(10, 30))
            if resp.status_code == 200 and len(resp.content) > 200:
                json.loads(resp.content.decode("utf-8"))
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(resp.content)
                time.sleep(0.4)
                return resp.content, False
        except Exception as exc:
            last_err = exc
        # Fallback to curl.exe if SSL reset
        try:
            res = subprocess.run(["curl.exe", "-sS", "--max-time", "30", "-A", HEADERS["User-Agent"], url], capture_output=True)
            if res.returncode == 0 and len(res.stdout) > 200:
                json.loads(res.stdout.decode("utf-8"))
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(res.stdout)
                time.sleep(0.4)
                return res.stdout, False
            last_err = RuntimeError(f"curl_rc={res.returncode}")
        except Exception as exc2:
            last_err = exc2
        time.sleep(1.5 * attempt)
    raise RuntimeError(f"fetch_failed:{url}:{last_err}")


def _clean_num(val: str) -> str:
    s = str(val or "").replace(",", "").strip()
    if s in {"", "-", "--", "---", "----", "除息", "除權", "X"}:
        return ""
    return s


def _parse_twse_mi_index(payload: dict[str, Any], day_iso: str, member: str, sha: str, obs_syms: set[str]) -> list[dict[str, str]]:
    assert payload.get("stat") == "OK", f"twse_bad_stat:{day_iso}:{payload.get('stat')}"
    tbls = [t for t in payload.get("tables", []) if "每日收盤行情" in str(t.get("title") or "") and t.get("data")]
    assert len(tbls) == 1, f"twse_table_count_unexpected:{day_iso}:{len(tbls)}"
    fields = tbls[0]["fields"]
    idx = {name: fields.index(name) for name in ("證券代號", "證券名稱", "成交股數", "成交筆數", "成交金額", "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)", "漲跌價差")}
    ymd = day_iso.replace("-", "")
    rows: list[dict[str, str]] = []
    for r in tbls[0]["data"]:
        sym = str(r[idx["證券代號"]]).strip()
        if sym not in obs_syms:
            continue
        sign_html = str(r[idx["漲跌(+/-)"]])
        diff_raw = _clean_num(r[idx["漲跌價差"]])
        if diff_raw and "-" in sign_html and ">" in sign_html and not diff_raw.startswith("-"):
            # TWSE sign HTML contains '>' + '-' + '<' when negative, or color:green>-<
            if ">-<" in sign_html.replace(" ", ""):
                diff_raw = "-" + diff_raw
        rows.append({
            "日期": ymd,
            "證券代號": sym,
            "證券名稱": str(r[idx["證券名稱"]]).strip(),
            "成交股數": _clean_num(r[idx["成交股數"]]),
            "成交筆數": _clean_num(r[idx["成交筆數"]]),
            "成交金額": _clean_num(r[idx["成交金額"]]),
            "開盤價": _clean_num(r[idx["開盤價"]]),
            "最高價": _clean_num(r[idx["最高價"]]),
            "最低價": _clean_num(r[idx["最低價"]]),
            "收盤價": _clean_num(r[idx["收盤價"]]),
            "漲跌價差": diff_raw,
            "market_source": "twse_mi_index",
            "raw_member": member,
            "raw_sha256": sha,
        })
    return rows


def _parse_tpex_quotes(payload: dict[str, Any], day_iso: str, member: str, sha: str, obs_syms: set[str]) -> list[dict[str, str]]:
    tbls = [t for t in payload.get("tables", []) if t.get("data") and "代號" in [str(x).strip() for x in (t.get("fields") or [])]]
    assert len(tbls) >= 1, f"tpex_table_missing:{day_iso}"
    tbl = tbls[0]
    fields = [str(x).strip() for x in tbl["fields"]]
    idx_sym = fields.index("代號")
    idx_name = fields.index("名稱")
    idx_cls = fields.index("收盤")
    idx_chg = fields.index("漲跌")
    idx_opn = fields.index("開盤")
    idx_hi = fields.index("最高")
    idx_lo = fields.index("最低")
    idx_vol = fields.index("成交股數")
    idx_amt = fields.index("成交金額(元)")
    idx_tr = fields.index("成交筆數")
    ymd = day_iso.replace("-", "")
    rows: list[dict[str, str]] = []
    for r in tbl["data"]:
        sym = str(r[idx_sym]).strip()
        if sym not in obs_syms:
            continue
        rows.append({
            "日期": ymd,
            "證券代號": sym,
            "證券名稱": str(r[idx_name]).strip(),
            "成交股數": _clean_num(r[idx_vol]),
            "成交筆數": _clean_num(r[idx_tr]),
            "成交金額": _clean_num(r[idx_amt]),
            "開盤價": _clean_num(r[idx_opn]),
            "最高價": _clean_num(r[idx_hi]),
            "最低價": _clean_num(r[idx_lo]),
            "收盤價": _clean_num(r[idx_cls]),
            "漲跌價差": _clean_num(r[idx_chg]),
            "market_source": "tpex_otc_quotes_no1430",
            "raw_member": member,
            "raw_sha256": sha,
        })
    return rows


def _dec_eq(a: str, b: str) -> bool:
    if not a and not b:
        return True
    try:
        return Decimal(a) == Decimal(b)
    except Exception:
        return a == b


def main() -> int:
    if OUTPUT_DIR.exists():
        raise FileExistsError(f"refusing_to_overwrite:{OUTPUT_DIR}")
    if _sha256_file(V12_ZIP) != EXPECTED_V12_SHA256:
        raise ValueError("v12_sha_mismatch")

    with ZipFile(V12_ZIP) as v12:
        rz = ZipFile(v12.open("raw/observed_population_inputs_v2.zip"))
        obs_syms = {r["symbol"].strip() for r in csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=rz.open("observed_symbol_population.csv.gz")), encoding="utf-8-sig", newline=""))}
        v12_0111: dict[str, dict[str, str]] = {}
        v12_0123: dict[str, dict[str, str]] = {}
        with gzip.GzipFile(fileobj=rz.open("daily_prices_raw.csv.gz"), mode="rb") as gz:
            for r in csv.DictReader(io.TextIOWrapper(gz, encoding="utf-8-sig", newline="")):
                if r["日期"] == "20240111":
                    v12_0111[r["證券代號"].strip()] = r
                elif r["日期"] == "20240123":
                    v12_0123[r["證券代號"].strip()] = r

    session = requests.Session()
    OUTPUT_DIR.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=f".{OUTPUT_DIR.name}.", dir=OUTPUT_DIR.parent))
    try:
        zip_path = staging / OUTPUT_ZIP.name
        gap_rows: list[dict[str, str]] = []
        anchor_twse_rows: list[dict[str, str]] = []
        anchor_tpex_rows: list[dict[str, str]] = []
        receipts: list[dict[str, Any]] = []

        with ZipFile(zip_path, "x", compression=ZIP_DEFLATED, compresslevel=9) as zf:
            def _write_member(arcname: str, payload: bytes) -> str:
                info = ZipInfo(arcname, date_time=(2026, 11, 11, 0, 0, 0))
                info.compress_type = ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                zf.writestr(info, payload, compress_type=ZIP_DEFLATED, compresslevel=9)
                return _sha256_bytes(payload)

            for day in [*TWSE_GAP_DATES, TWSE_ANCHOR_DATE]:
                ymd = day.replace("-", "")
                url = f"https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date={ymd}&type=ALLBUT0999&response=json"
                member = f"raw/twse_mi_index/{day}.json"
                raw_b, cached = _fetch_json_cached(session, member, url)
                sha = _write_member(member, raw_b)
                parsed = _parse_twse_mi_index(json.loads(raw_b.decode("utf-8")), day, member, sha, obs_syms)
                if day == TWSE_ANCHOR_DATE:
                    anchor_twse_rows.extend(parsed)
                else:
                    gap_rows.extend(parsed)
                receipts.append({"source": "twse_mi_index", "date": day, "from_cache": cached, "bytes": len(raw_b), "sha256": sha, "obs_rows": len(parsed), "role": "anchor" if day == TWSE_ANCHOR_DATE else "gap_recovery"})

            for day in [*TPEX_GAP_DATES, TPEX_ANCHOR_DATE]:
                y, m, d = day.split("-")
                roc_d = f"{int(y) - 1911}/{m}/{d}"
                url = f"https://www.tpex.org.tw/web/stock/aftertrading/otc_quotes_no1430/stk_wn1430_result.php?l=zh-tw&d={roc_d}&se=AL&s=0,asc,0&o=json"
                member = f"raw/tpex_no1430/{day}.json"
                raw_b, cached = _fetch_json_cached(session, member, url)
                sha = _write_member(member, raw_b)
                parsed = _parse_tpex_quotes(json.loads(raw_b.decode("utf-8")), day, member, sha, obs_syms)
                if day == TPEX_ANCHOR_DATE:
                    anchor_tpex_rows.extend(parsed)
                else:
                    gap_rows.extend(parsed)
                receipts.append({"source": "tpex_no1430", "date": day, "from_cache": cached, "bytes": len(raw_b), "sha256": sha, "obs_rows": len(parsed), "role": "anchor" if day == TPEX_ANCHOR_DATE else "gap_recovery"})

            # Anchor parity checks against v12 raw daily_prices_raw
            tw_map = {r["證券代號"]: r for r in anchor_twse_rows}
            tw_checked = 0
            tw_mismatches = []
            for sym, v12_r in v12_0111.items():
                if sym in tw_map:
                    tw_checked += 1
                    api_r = tw_map[sym]
                    for col in ("成交股數", "成交金額", "開盤價", "最高價", "最低價", "收盤價"):
                        if not _dec_eq(_clean_num(v12_r[col]), api_r[col]):
                            tw_mismatches.append((sym, col, v12_r[col], api_r[col]))
            tp_map = {r["證券代號"]: r for r in anchor_tpex_rows}
            tp_checked = 0
            tp_mismatches = []
            for sym, v12_r in v12_0123.items():
                if sym in tp_map:
                    tp_checked += 1
                    api_r = tp_map[sym]
                    for col in ("成交股數", "成交金額", "開盤價", "最高價", "最低價", "收盤價"):
                        if not _dec_eq(_clean_num(v12_r[col]), api_r[col]):
                            tp_mismatches.append((sym, col, v12_r[col], api_r[col]))

            assert tw_checked > 1000 and len(tw_mismatches) == 0, f"twse_anchor_mismatch:{tw_mismatches[:5]}"
            assert tp_checked > 790 and len(tp_mismatches) == 0, f"tpex_anchor_mismatch:{tp_mismatches[:5]}"

            gap_rows.sort(key=lambda x: (x["日期"], x["證券代號"]))
            buf = io.BytesIO()
            with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
                with io.TextIOWrapper(gz, encoding="utf-8", newline="", write_through=True) as tw:
                    w = csv.DictWriter(tw, fieldnames=RAW_FIELDS, lineterminator="\n")
                    w.writeheader()
                    w.writerows(gap_rows)
            csv_sha = _write_member("recovered_raw_daily_prices_8days.csv.gz", buf.getvalue())
            rec_sha = _write_member("request_receipts.json", (json.dumps(receipts, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))

            manifest = {
                "schema_version": "baldr.arena.2024_jan_price_gap_sources.v1",
                "created_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "status": "official_8days_recovered_and_anchor_verified",
                "v12_sha256": EXPECTED_V12_SHA256,
                "counts": {
                    "twse_gap_days": len(TWSE_GAP_DATES),
                    "tpex_gap_days": len(TPEX_GAP_DATES),
                    "recovered_rows_in_v12_obs": len(gap_rows),
                    "twse_anchor_20240111_checked": tw_checked,
                    "twse_anchor_mismatches": len(tw_mismatches),
                    "tpex_anchor_20240123_checked": tp_checked,
                    "tpex_anchor_mismatches": len(tp_mismatches),
                },
                "artifacts": {
                    "recovered_raw_daily_prices_8days.csv.gz": {"sha256": csv_sha, "rows": len(gap_rows)},
                    "request_receipts.json": {"sha256": rec_sha},
                },
            }
            m_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
            _write_member("manifest.json", m_bytes)

        with ZipFile(zip_path) as chk:
            bad = chk.testzip()
            if bad is not None:
                raise RuntimeError(f"zip_crc_error:{bad}")
        zsha = _sha256_file(zip_path)
        (staging / f"{OUTPUT_ZIP.name}.sha256").write_text(f"{zsha}  {OUTPUT_ZIP.name}\n", encoding="ascii", newline="\n")
        (staging / "manifest.json").write_bytes(m_bytes)
        out = {
            "status": "captured_and_verified_2024_jan_price_gap_sources_v1",
            "output_zip": str(OUTPUT_ZIP.relative_to(ROOT)).replace("\\", "/"),
            "output_zip_sha256": zsha,
            "recovered_rows": len(gap_rows),
            "twse_anchor_checked": tw_checked,
            "tpex_anchor_checked": tp_checked,
        }
        (staging / "capture_receipt.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(staging, OUTPUT_DIR)
        print(json.dumps(out, ensure_ascii=False), flush=True)
        return 0
    except BaseException:
        if staging.exists():
            shutil.rmtree(staging)
        raise


if __name__ == "__main__":
    raise SystemExit(main())
