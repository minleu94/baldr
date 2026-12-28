"""Tier-1 PIT 每日輕量快照收集器（MOPS 首版月營收 ＋ 08:00 前美股時鐘）。

安全邊界：
- 嚴格唯讀既有正式庫與 A0 軌道；僅以 create-only／append-only 寫入隔離快照目錄。
- 所有輸出標記 candidate_only=true、formal_pit=false、promotion_eligible=false。
- 美股時鐘僅供桌面端人工判讀參考，不自動控倉。
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
import time as time_module
from pathlib import Path
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4
from zoneinfo import ZoneInfo

TAIPEI_TZ = ZoneInfo("Asia/Taipei")
DEFAULT_TIMEOUT_SECONDS = 35

TWSE_MOPS_REVENUE_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap05_L"
TPEX_MOPS_REVENUE_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O"
TWSE_CREDIT_OPENAPI_URL = "https://openapi.twse.com.tw/v1/exchangeReport/MI_MARGN"
TPEX_CREDIT_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/tpex_mainboard_margin_balance"
TPEX_SBL_OPENAPI_URL = "https://www.tpex.org.tw/openapi/v1/tpex_margin_sbl"
YAHOO_CHART_URL_TEMPLATE = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=15mo&interval=1d"

US_CLOCK_SYMBOLS = ("^SOX", "^IXIC", "^GSPC")


def _canonical_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _taipei_now() -> datetime:
    return datetime.now(TAIPEI_TZ)


def _default_http_get(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> bytes:
    req = Request(
        url,
        headers={
            "User-Agent": "Baldr-Tier1-PIT-Snapshot/1.0",
            "Accept": "application/json",
            "Cache-Control": "no-cache",
        },
    )
    with urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read()


def _write_create_only_or_verify(path: Path, data: bytes) -> str:
    """Create-only 寫入；若已存在且 bytes 完全相同回傳 'idempotent'，否則拋錯拒絕覆寫。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = path.read_bytes()
        if existing == data:
            return "idempotent"
        raise ValueError(f"create_only_conflict:{path}")
    with path.open("xb") as stream:
        stream.write(data)
    return "created"


def _append_manifest(manifest_path: Path, entry: dict[str, Any]) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    prev_hash = ""
    if manifest_path.exists():
        lines = [line for line in manifest_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        if lines:
            prev_hash = _sha256_bytes(lines[-1].encode("utf-8"))
    record = {**entry, "prev_entry_sha256": prev_hash}
    line_bytes = _canonical_bytes(record) + b"\n"
    with manifest_path.open("ab") as stream:
        stream.write(line_bytes)


def _to_decimal_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().replace(",", "")
    if not text or text in {"-", "--", "N/A", "null", "None"}:
        return None
    try:
        return str(Decimal(text))
    except InvalidOperation:
        return None


def _normalize_roc_ym(raw_ym: Any) -> str | None:
    text = str(raw_ym or "").strip()
    if not text:
        return None
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) == 5:
        roc_year = int(digits[:3])
        month = int(digits[3:])
        return f"{roc_year + 1911:04d}-{month:02d}"
    if len(digits) == 6:
        return f"{digits[:4]}-{digits[4:]:0>2}"
    return None


def _extract_mops_rows(raw_json: Any, market: str) -> list[dict[str, Any]]:
    if not isinstance(raw_json, list):
        return []
    rows: list[dict[str, Any]] = []
    for item in raw_json:
        if not isinstance(item, dict):
            continue
        symbol = str(item.get("公司代號") or item.get("證券代號") or item.get("Code") or "").strip()
        ym = _normalize_roc_ym(item.get("資料年月") or item.get("年月"))
        if not symbol or not ym:
            continue
        rev_curr = _to_decimal_str(item.get("營業收入-當月營收") or item.get("當月營收"))
        rev_prev = _to_decimal_str(item.get("營業收入-去年當月營收") or item.get("去年當月營收"))
        yoy = _to_decimal_str(item.get("營業收入-去年同月增減(%)") or item.get("去年同月增減(%)"))
        rows.append(
            {
                "symbol": symbol,
                "market": market,
                "revenue_month": ym,
                "revenue_current": rev_curr,
                "revenue_prev_year": rev_prev,
                "yoy_pct": yoy,
                "company_name": str(item.get("公司名稱") or "").strip(),
            }
        )
    return rows


def capture_mops_first_release_snapshot(
    *,
    snapshot_date: str,
    output_root: Path,
    fetcher: Callable[[str, int], bytes] = _default_http_get,
    now_fn: Callable[[], datetime] = _taipei_now,
) -> dict[str, Any]:
    """擷取 TWSE/TPEx 當日新公告或更正之月營收快照並區分 first_release / revision。"""
    track_dir = output_root / "mops_first_release"
    raw_dir = track_dir / "raw" / snapshot_date
    daily_path = track_dir / "daily" / f"mops_snapshot_{snapshot_date.replace('-', '')}.json"
    index_path = track_dir / "index.json"
    manifest_path = track_dir / "manifest.jsonl"

    prior_index: dict[str, dict[str, Any]] = {}
    if index_path.exists():
        prior_index = json.loads(index_path.read_text(encoding="utf-8"))

    sources = [
        ("twse", TWSE_MOPS_REVENUE_URL),
        ("tpex", TPEX_MOPS_REVENUE_URL),
    ]
    source_pins: list[dict[str, Any]] = []
    all_rows: list[dict[str, Any]] = []

    for market, url in sources:
        retry_errors = []
        for attempt in range(1, 4):
            try:
                raw_bytes = fetcher(url, DEFAULT_TIMEOUT_SECONDS)
                break
            except OSError as error:
                if attempt == 3 or not _credit_transient_transport_error(error):
                    raise
                retry_errors.append(type(error).__name__)
                time_module.sleep(2 * attempt)
        observed_at = now_fn().astimezone(TAIPEI_TZ).isoformat()
        raw_sha = _sha256_bytes(raw_bytes)
        raw_file = raw_dir / f"{market}_mops_{raw_sha[:16]}.json"
        _write_create_only_or_verify(raw_file, raw_bytes)
        parsed = json.loads(raw_bytes.decode("utf-8"))
        extracted = _extract_mops_rows(parsed, market)
        all_rows.extend(extracted)
        source_pins.append(
            {
                "market": market,
                "attempts": attempt,
                "retry_errors": retry_errors,
                "url": url,
                "observed_at": observed_at,
                "raw_file": str(raw_file.relative_to(track_dir)),
                "raw_sha256": raw_sha,
                "row_count": len(extracted),
            }
        )

    if daily_path.exists():
        existing_payload = json.loads(daily_path.read_text(encoding="utf-8"))
        existing_shas = [s.get("raw_sha256") for s in existing_payload.get("sources") or []]
        current_shas = [s.get("raw_sha256") for s in source_pins]
        if existing_shas == current_shas:
            return {
                "status": "IDEMPOTENT_SKIP",
                "snapshot_date": snapshot_date,
                "daily_path": str(daily_path),
                "counts": existing_payload.get("counts", {}),
            }
        raise ValueError(f"create_only_conflict:{daily_path}")

    new_releases: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []
    unchanged_count = 0

    updated_index = dict(prior_index)
    for row in all_rows:
        key = f"{row['market']}:{row['symbol']}:{row['revenue_month']}"
        fingerprint = _sha256_bytes(
            _canonical_bytes(
                {
                    "revenue_current": row["revenue_current"],
                    "revenue_prev_year": row["revenue_prev_year"],
                    "yoy_pct": row["yoy_pct"],
                }
            )
        )
        prev = prior_index.get(key)
        if prev is None:
            record = {
                **row,
                "release_kind": "first_release",
                "first_observed_date": snapshot_date,
                "value_sha256": fingerprint,
            }
            new_releases.append(record)
            updated_index[key] = record
        elif prev.get("value_sha256") != fingerprint:
            record = {
                **row,
                "release_kind": "revision",
                "first_observed_date": prev.get("first_observed_date"),
                "revised_observed_date": snapshot_date,
                "previous_value_sha256": prev.get("value_sha256"),
                "value_sha256": fingerprint,
            }
            revisions.append(record)
            updated_index[key] = record
        else:
            unchanged_count += 1

    snapshot_payload = {
        "schema_version": "baldr.tier1_pit.mops_snapshot.v1",
        "candidate_only": True,
        "formal_pit": False,
        "promotion_eligible": False,
        "snapshot_date": snapshot_date,
        "generated_at": now_fn().astimezone(TAIPEI_TZ).isoformat(),
        "sources": source_pins,
        "counts": {
            "total_fetched": len(all_rows),
            "first_release": len(new_releases),
            "revision": len(revisions),
            "unchanged": unchanged_count,
        },
        "first_releases": new_releases,
        "revisions": revisions,
    }
    daily_bytes = json.dumps(snapshot_payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    write_status = _write_create_only_or_verify(daily_path, daily_bytes)
    if write_status == "created":
        index_path.parent.mkdir(parents=True, exist_ok=True)
        index_path.write_text(
            json.dumps(updated_index, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        _append_manifest(
            manifest_path,
            {
                "track": "mops_first_release",
                "snapshot_date": snapshot_date,
                "daily_file": str(daily_path.relative_to(track_dir)),
                "daily_sha256": _sha256_bytes(daily_bytes),
                "first_release_count": len(new_releases),
                "revision_count": len(revisions),
            },
        )
    return {
        "status": "OK" if write_status == "created" else "IDEMPOTENT_SKIP",
        "snapshot_date": snapshot_date,
        "daily_path": str(daily_path),
        "counts": snapshot_payload["counts"],
    }


def _parse_yahoo_series(raw_bytes: bytes) -> list[tuple[str, Decimal]]:
    payload = json.loads(raw_bytes.decode("utf-8"))
    chart = payload.get("chart", {})
    results = chart.get("result") or []
    if not results:
        return []
    result = results[0]
    timestamps = result.get("timestamp") or []
    closes = ((result.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    tz_offset_sec = int(((result.get("meta") or {}).get("gmtoffset")) or -18000)
    exchange_tz = timezone(timedelta(seconds=tz_offset_sec))
    out: list[tuple[str, Decimal]] = []
    for ts, close_val in zip(timestamps, closes):
        if close_val is None:
            continue
        session_day = datetime.fromtimestamp(int(ts), tz=exchange_tz).date().isoformat()
        try:
            dec = Decimal(str(close_val))
        except InvalidOperation:
            continue
        if dec > 0:
            out.append((session_day, dec))
    return out


def _compute_us_metrics(series: list[tuple[str, Decimal]]) -> dict[str, Any]:
    if len(series) < 21:
        return {"status": "DATA_GAP", "sessions": len(series)}
    closes = [float(val) for _, val in series]
    latest_session, latest_close = series[-1]
    ret_20d = (closes[-1] / closes[-21]) - 1.0
    daily_rets = [(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes))]
    recent_20 = daily_rets[-20:]
    mean_20 = sum(recent_20) / len(recent_20)
    var_20 = sum((r - mean_20) ** 2 for r in recent_20) / max(1, len(recent_20) - 1)
    vol_20_ann = math.sqrt(var_20) * math.sqrt(252.0)

    # 計算 252 日滾動波動分位（供 R1 參考）
    rolling_vols: list[float] = []
    start_idx = max(20, len(daily_rets) - 252)
    for end_idx in range(start_idx, len(daily_rets) + 1):
        win = daily_rets[end_idx - 20 : end_idx]
        if len(win) == 20:
            m = sum(win) / 20.0
            v = sum((r - m) ** 2 for r in win) / 19.0
            rolling_vols.append(math.sqrt(v) * math.sqrt(252.0))
    pct_rank = (
        sum(1 for v in rolling_vols if v <= vol_20_ann) / len(rolling_vols)
        if rolling_vols
        else 0.0
    )
    return {
        "status": "OK",
        "latest_session": latest_session,
        "latest_close": str(latest_close),
        "return_20d_bp": str((Decimal(str(round(ret_20d * 10000, 2))))),
        "vol_20d_ann_pct": str(Decimal(str(round(vol_20_ann * 100, 2)))),
        "vol_252d_percentile": str(Decimal(str(round(pct_rank, 4)))),
    }


def capture_us_close_clock_snapshot(
    *,
    execution_date: str,
    output_root: Path,
    fetcher: Callable[[str, int], bytes] = _default_http_get,
    now_fn: Callable[[], datetime] = _taipei_now,
) -> dict[str, Any]:
    """擷取台北 08:00 截點前的美股收盤時鐘快照（^SOX / ^IXIC / ^GSPC）。"""
    track_dir = output_root / "us_close_clock"
    raw_dir = track_dir / "raw" / execution_date
    daily_path = track_dir / "daily" / f"us_clock_{execution_date.replace('-', '')}.json"
    manifest_path = track_dir / "manifest.jsonl"

    cutoff_dt = datetime.combine(datetime.fromisoformat(execution_date).date(), time(8, 0, 0), tzinfo=TAIPEI_TZ)
    metrics_by_symbol: dict[str, dict[str, Any]] = {}
    any_late = False
    any_gap = False

    for sym in US_CLOCK_SYMBOLS:
        url = YAHOO_CHART_URL_TEMPLATE.format(symbol=sym)
        observed_dt = now_fn().astimezone(TAIPEI_TZ)
        raw_bytes = fetcher(url, DEFAULT_TIMEOUT_SECONDS)
        raw_sha = _sha256_bytes(raw_bytes)
        safe_sym = sym.replace("^", "")
        raw_file = raw_dir / f"{safe_sym}_{raw_sha[:16]}.json"
        _write_create_only_or_verify(raw_file, raw_bytes)

        series = _parse_yahoo_series(raw_bytes)
        metric = _compute_us_metrics(series)
        if observed_dt >= cutoff_dt:
            any_late = True
        if metric.get("status") != "OK":
            any_gap = True
        metrics_by_symbol[sym] = {
            **metric,
            "observed_at": observed_dt.isoformat(),
            "before_0800_cutoff": observed_dt < cutoff_dt,
            "raw_file": str(raw_file.relative_to(track_dir)),
            "raw_sha256": raw_sha,
        }

    if any_late:
        bridge_state = "LATE_UNAVAILABLE"
    elif any_gap:
        bridge_state = "DATA_GAP"
    else:
        bridge_state = "SINGLE_SESSION"

    # R1 參考警示條件：^SOX 與 ^IXIC 近 20 日報酬均負且至少一者波動 >= 252 日第 2/3 分位
    sox = metrics_by_symbol.get("^SOX", {})
    ixic = metrics_by_symbol.get("^IXIC", {})
    advisory_alert = False
    if bridge_state == "SINGLE_SESSION":
        try:
            sox_neg = Decimal(sox["return_20d_bp"]) < 0
            ixic_neg = Decimal(ixic["return_20d_bp"]) < 0
            high_vol = (
                Decimal(sox["vol_252d_percentile"]) >= Decimal("0.6667")
                or Decimal(ixic["vol_252d_percentile"]) >= Decimal("0.6667")
            )
            advisory_alert = bool(sox_neg and ixic_neg and high_vol)
        except (KeyError, InvalidOperation):
            advisory_alert = False

    payload = {
        "schema_version": "baldr.tier1_pit.us_close_clock.v1",
        "candidate_only": True,
        "formal_pit": False,
        "promotion_eligible": False,
        "advisory_only": True,
        "auto_position_scaling": False,
        "execution_date": execution_date,
        "cutoff_taipei": cutoff_dt.isoformat(),
        "generated_at": now_fn().astimezone(TAIPEI_TZ).isoformat(),
        "bridge_state": bridge_state,
        "advisory_regime": "Caution" if advisory_alert else "Normal",
        "advisory_note": "僅供人工判讀參考，不自動縮放或調整 A0 倉位。",
        "indices": metrics_by_symbol,
    }
    daily_bytes = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    write_status = _write_create_only_or_verify(daily_path, daily_bytes)
    if write_status == "created":
        _append_manifest(
            manifest_path,
            {
                "track": "us_close_clock",
                "execution_date": execution_date,
                "daily_file": str(daily_path.relative_to(track_dir)),
                "daily_sha256": _sha256_bytes(daily_bytes),
                "bridge_state": bridge_state,
                "advisory_regime": payload["advisory_regime"],
            },
        )
    return {
        "status": "OK" if write_status == "created" else "IDEMPOTENT_SKIP",
        "execution_date": execution_date,
        "daily_path": str(daily_path),
        "bridge_state": bridge_state,
        "advisory_regime": payload["advisory_regime"],
    }


def _credit_source_date(rows: list[dict[str, Any]]) -> date | None:
    dates: set[date] = set()
    for row in rows:
        value = str(row.get("Date") or row.get("日期") or row.get("資料日期") or "").strip()
        try:
            if len(value) == 7 and value.isascii() and value.isdigit():
                dates.add(date(1911 + int(value[:3]), int(value[3:5]), int(value[5:])))
            else:
                dates.add(date.fromisoformat(value))
        except ValueError:
            return None
    return next(iter(dates)) if len(dates) == 1 else None


class CreditSnapshotFetchError(RuntimeError):
    """信用來源擷取失敗；保留來源與實際嘗試次數供排程收據使用。"""

    def __init__(self, source_key: str, attempts: int, cause: Exception, *, stage: str = "fetch") -> None:
        super().__init__(f"{source_key}: {type(cause).__name__}: {cause}")
        self.source_key = source_key
        self.attempts = attempts
        self.cause = cause
        self.stage = stage


def _credit_transient_transport_error(error: Exception) -> bool:
    if isinstance(error, HTTPError):
        return False
    reason = error.reason if isinstance(error, URLError) else error
    return isinstance(reason, (TimeoutError, ConnectionResetError, ConnectionAbortedError)) or (
        isinstance(reason, OSError) and getattr(reason, "winerror", None) in {10053, 10054, 10060}
    )


def capture_credit_sbl_snapshot(
    *,
    snapshot_date: str,
    output_root: Path,
    fetcher: Callable[[str, int], bytes] = _default_http_get,
    now_fn: Callable[[], datetime] = _taipei_now,
    sleep_fn: Callable[[float], None] = time_module.sleep,
) -> dict[str, Any]:
    """擷取政府開放資料免費 OpenAPI 之信用交易與借券賣出餘額現況快照（僅前瞻累積）。"""
    snapshot_day = date.fromisoformat(snapshot_date)
    if snapshot_day.isoformat() != snapshot_date:
        raise ValueError("snapshot_date 必須為 YYYY-MM-DD")
    track_dir = output_root / "credit_sbl"
    raw_dir = track_dir / "raw" / snapshot_date
    daily_path = track_dir / "daily" / f"credit_sbl_snapshot_{snapshot_date.replace('-', '')}.json"
    manifest_path = track_dir / "manifest.jsonl"

    sources = [
        {
            "source_key": "twse_11680_mi_margn",
            "dataset_id": "11680",
            "market": "twse",
            "kind": "credit_balance",
            "native_unit": "trading_units",
            "sbl_metric": None,
            "url": TWSE_CREDIT_OPENAPI_URL,
        },
        {
            "source_key": "tpex_11387_margin_balance",
            "dataset_id": "11387",
            "market": "tpex",
            "kind": "credit_balance",
            "native_unit": "lots",
            "sbl_metric": None,
            "url": TPEX_CREDIT_OPENAPI_URL,
        },
        {
            "source_key": "tpex_11632_margin_sbl",
            "dataset_id": "11632",
            "market": "tpex",
            "kind": "sbl_short_sale_balance",
            "native_unit": "lots",
            "sbl_metric": "securities_lending_short_sale_balance",
            "url": TPEX_SBL_OPENAPI_URL,
        },
    ]

    pins: list[dict[str, Any]] = []
    for spec in sources:
        retry_errors: list[dict[str, str]] = []
        delays = (2.0, 5.0, 10.0) if spec["market"] == "tpex" else (2.0, 4.0)
        for attempt in range(1, len(delays) + 2):
            try:
                raw_bytes = fetcher(spec["url"], DEFAULT_TIMEOUT_SECONDS)
                break
            except Exception as error:
                gateway = (
                    spec["market"] == "tpex" and isinstance(error, HTTPError)
                    and error.code in {502, 503, 504, 522, 524, 525}
                )
                if attempt > len(delays) or not (gateway or _credit_transient_transport_error(error)):
                    raise CreditSnapshotFetchError(spec["source_key"], attempt, error) from error
                retry_errors.append({"type": type(error).__name__, "message": str(error)[:512]})
                sleep_fn(delays[attempt - 1])
        completed = now_fn()
        if completed.tzinfo is None or completed.utcoffset() is None:
            raise ValueError("信用快照取得時間須帶時區")
        observed_at = completed.astimezone(TAIPEI_TZ).isoformat()
        raw_sha = _sha256_bytes(raw_bytes)
        raw_file = raw_dir / f"{spec['source_key']}_{raw_sha[:16]}.json"
        _write_create_only_or_verify(raw_file, raw_bytes)
        try:
            parsed = json.loads(raw_bytes.decode("utf-8"))
            if not isinstance(parsed, list) or not parsed or not all(isinstance(row, dict) for row in parsed):
                raise ValueError(f"信用快照來源無有效資料列：{spec['source_key']}")
        except (UnicodeError, ValueError) as error:
            raise CreditSnapshotFetchError(spec["source_key"], attempt, error, stage="validate") from error
        first = parsed[0]
        sample_date = first.get("Date") or first.get("日期") or first.get("資料日期")
        source_day = _credit_source_date(parsed)
        if source_day is None:
            period_status = "unverified"
        elif source_day < snapshot_day:
            period_status = "lagging"
        elif source_day > snapshot_day:
            period_status = "ahead"
        else:
            period_status = "matches_snapshot_date"
        pins.append(
            {
                **spec,
                "observed_at": observed_at,
                "fetch_attempts": attempt,
                "retry_errors": retry_errors,
                "raw_file": str(raw_file.relative_to(track_dir)),
                "raw_sha256": raw_sha,
                "row_count": len(parsed),
                "sample_source_date": sample_date,
                "verified_source_date": source_day.isoformat() if source_day else None,
                "source_period_status": period_status,
            }
        )

    if daily_path.exists():
        existing_payload = json.loads(daily_path.read_text(encoding="utf-8"))
        existing_shas = [s.get("raw_sha256") for s in existing_payload.get("sources") or []]
        current_shas = [s.get("raw_sha256") for s in pins]
        if existing_shas == current_shas:
            return {
                "status": "IDEMPOTENT_SKIP",
                "snapshot_date": snapshot_date,
                "daily_path": str(daily_path),
                "total_rows": sum(p["row_count"] for p in pins),
            }
        raise ValueError(f"create_only_conflict:{daily_path}")

    payload = {
        "schema_version": "baldr.tier1_pit.credit_sbl_snapshot.v1",
        "candidate_only": True,
        "formal_pit": False,
        "promotion_eligible": False,
        "sbl_contract": "securities_lending_short_sale_balance",
        "unit_policy": "preserve_native_units_no_cross_market_sum",
        "snapshot_date": snapshot_date,
        "generated_at": now_fn().astimezone(TAIPEI_TZ).isoformat(),
        "sources": pins,
        "total_rows": sum(p["row_count"] for p in pins),
    }
    daily_bytes = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    write_status = _write_create_only_or_verify(daily_path, daily_bytes)
    if write_status == "created":
        _append_manifest(
            manifest_path,
            {
                "track": "credit_sbl",
                "snapshot_date": snapshot_date,
                "daily_file": str(daily_path.relative_to(track_dir)),
                "daily_sha256": _sha256_bytes(daily_bytes),
                "total_rows": payload["total_rows"],
            },
        )
    return {
        "status": "OK" if write_status == "created" else "IDEMPOTENT_SKIP",
        "snapshot_date": snapshot_date,
        "daily_path": str(daily_path),
        "total_rows": payload["total_rows"],
        "source_period_statuses": {pin["source_key"]: pin["source_period_status"] for pin in pins},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tier-1 PIT 每日輕量快照收集器")
    parser.add_argument("--mode", choices=("mops", "us_clock", "credit_sbl", "all"), required=True)
    parser.add_argument("--date", default=None, help="目標日期 YYYY-MM-DD（預設為台北今日）")
    parser.add_argument(
        "--output-root",
        type=Path,
        default=Path("output/pit_snapshots"),
        help="隔離快照輸出根目錄",
    )
    args = parser.parse_args(argv)
    target_date = args.date or _taipei_now().date().isoformat()

    results: dict[str, Any] = {}
    if args.mode in ("mops", "all"):
        results["mops"] = capture_mops_first_release_snapshot(
            snapshot_date=target_date,
            output_root=args.output_root,
        )
    if args.mode in ("us_clock", "all"):
        results["us_clock"] = capture_us_close_clock_snapshot(
            execution_date=target_date,
            output_root=args.output_root,
        )
    if args.mode in ("credit_sbl", "all"):
        try:
            results["credit_sbl"] = capture_credit_sbl_snapshot(
                snapshot_date=target_date,
                output_root=args.output_root,
            )
        except CreditSnapshotFetchError as error:
            failed_at = _taipei_now()
            receipt = {
                "schema_version": "baldr.tier1_pit.credit_sbl_failure.v1",
                "snapshot_date": target_date,
                "failed_at": failed_at.isoformat(),
                "source_key": error.source_key,
                "attempts": error.attempts,
                "stage": error.stage,
                "error_type": type(error.cause).__name__,
                "error_message": str(error.cause)[:512],
                "candidate_only": True,
                "formal_pit": False,
                "promotion_eligible": False,
            }
            failure_path = args.output_root / "credit_sbl" / "failures" / (
                f"{failed_at:%Y%m%dT%H%M%S}_{uuid4().hex}.json"
            )
            _write_create_only_or_verify(
                failure_path,
                json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n",
            )
            return 1
    print(json.dumps(results, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
