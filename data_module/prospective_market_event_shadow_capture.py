"""Forward 前瞻市場事件 Stage 1 影子擷取與完整視窗覆蓋判定。

依 `docs/06_qa/FORWARD_PROSPECTIVE_SOURCE_COVERAGE_DESIGN_20261221.md` 實作：
- 只寫入指定隔離／影子目錄（create-only + SHA-256 raw custody），絕不寫正式 SQLite。
- 涵蓋既有 `official_market_events` 缺少的三大來源族：
  TPEx 除權息／減資、雙市處置／注意。
- 嚴格完整視窗覆蓋判定：必須 `(event_price_date, outcome_price_date]` 內
  每個官方交易日皆具可重驗 raw custody，否則一律回傳 `source_coverage_incomplete`。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Callable, Mapping, Sequence

from data_module.p0_corporate_restriction_shadow_ingest import _validate_candidate_db_path


SHADOW_CAPTURE_SCHEMA_VERSION = "prospective-market-event-shadow-capture.v1"
SHADOW_CAPTURE_PARSER_VERSION = "prospective-market-event-shadow.v1"


@dataclass(frozen=True)
class ShadowSourceEndpoint:
    source_id: str
    market: str  # "twse" | "tpex"
    family: str  # "corporate_action" | "trading_restriction"
    url: str
    request_form: tuple[tuple[str, str], ...] = ()


TPEX_REDUCTION_SOURCE_ID = "tpex.capital_reduction.revivt"


STAGE1_ENDPOINTS: tuple[ShadowSourceEndpoint, ...] = (
    ShadowSourceEndpoint(
        source_id="tpex.ex_right_dividend.openapi",
        market="tpex",
        family="corporate_action",
        url="https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost",
    ),
    ShadowSourceEndpoint(
        source_id=TPEX_REDUCTION_SOURCE_ID,
        market="tpex",
        family="corporate_action",
        url="https://www.tpex.org.tw/www/zh-tw/bulletin/revivt",
    ),
    ShadowSourceEndpoint(
        source_id="twse.disposition.openapi",
        market="twse",
        family="trading_restriction",
        url="https://openapi.twse.com.tw/v1/announcement/punish",
    ),
    ShadowSourceEndpoint(
        source_id="twse.attention.openapi",
        market="twse",
        family="trading_restriction",
        url="https://openapi.twse.com.tw/v1/announcement/notice",
    ),
    ShadowSourceEndpoint(
        source_id="tpex.disposition.openapi",
        market="tpex",
        family="trading_restriction",
        url="https://www.tpex.org.tw/openapi/v1/tpex_disposal_information",
    ),
    ShadowSourceEndpoint(
        source_id="tpex.attention.openapi",
        market="tpex",
        family="trading_restriction",
        url="https://www.tpex.org.tw/openapi/v1/tpex_trading_warning_information",
    ),
)


@dataclass(frozen=True)
class FetchResponse:
    final_url: str
    http_status: int
    body: bytes
    request_started_at: str
    response_body_completed_at: str


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _write_create_only(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as fh:
        fh.write(data)


def _count_capture_rows(endpoint: ShadowSourceEndpoint, body: bytes, day: date) -> int:
    payload = json.loads(body.decode("utf-8-sig"))
    if endpoint.source_id == TPEX_REDUCTION_SOURCE_ID:
        expected_range = f"{day:%Y%m%d}~{day:%Y%m%d}"
        if not isinstance(payload, dict) or payload.get("stat") != "ok" or payload.get("date") != expected_range:
            raise ValueError("tpex_reduction_status_or_date_mismatch")
        tables = payload.get("tables")
        if not isinstance(tables, list) or len(tables) != 1 or not isinstance(tables[0], dict):
            raise ValueError("tpex_reduction_invalid_tables")
        table = tables[0]
        fields = table.get("fields")
        rows = table.get("data")
        required = {"恢復買賣日期", "股票代號", "減資恢復買賣開始日參考價格"}
        if (
            not isinstance(fields, list)
            or not all(isinstance(field, str) for field in fields)
            or len(set(fields)) != len(fields)
            or not required.issubset(fields)
            or not isinstance(rows, list)
            or type(table.get("totalCount")) is not int
            or table["totalCount"] != len(rows)
        ):
            raise ValueError("tpex_reduction_invalid_table")
        date_index = fields.index("恢復買賣日期")
        symbol_index = fields.index("股票代號")
        roc_day = f"{day.year - 1911}{day:%m%d}"
        if any(
            not isinstance(row, list)
            or len(row) != len(fields)
            or row[date_index] not in (roc_day, day.strftime("%Y%m%d"))
            or not isinstance(row[symbol_index], str)
            or not row[symbol_index].strip()
            for row in rows
        ):
            raise ValueError("tpex_reduction_invalid_row")
        return len(rows)
    if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
        raise ValueError("openapi_invalid_json_rows")
    if endpoint.source_id == "twse.attention.openapi" and len(payload) == 1:
        row = payload[0]
        if row.get("Number") == "0" and row.get("Code") == "" and row.get("Date") == "":
            return 0
    return len(payload)


def capture_stage1_shadow_batch(
    *,
    output_root: Path,
    capture_date: str,
    fetcher: Callable[[ShadowSourceEndpoint], FetchResponse],
    endpoints: Sequence[ShadowSourceEndpoint] = STAGE1_ENDPOINTS,
    observed_at: datetime | None = None,
) -> dict[str, object]:
    """執行單批 Stage 1 影子擷取，保存原件 bytes 與不可變 manifest。"""

    now = observed_at or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("observed_at must be timezone-aware")
    day = date.fromisoformat(capture_date)
    if day.isoformat() != capture_date:
        raise ValueError("capture_date must be YYYY-MM-DD")
    batch_id = f"shadow-{capture_date}-{now.strftime('%Y%m%dT%H%M%SZ')}"
    batch_dir = _validate_candidate_db_path(Path(output_root) / capture_date / batch_id)
    if batch_dir.exists():
        raise FileExistsError(f"shadow capture batch already exists: {batch_dir}")
    batch_dir.mkdir(parents=True, exist_ok=False)

    entries: list[dict[str, object]] = []
    failed_sources: list[str] = []
    for ep in endpoints:
        if ep.source_id == TPEX_REDUCTION_SOURCE_ID:
            day_param = day.strftime("%Y/%m/%d")
            ep = replace(ep, request_form=(
                ("startDate", day_param), ("endDate", day_param), ("response", "json"),
            ))
        entry: dict[str, object] = {
            "source_id": ep.source_id,
            "market": ep.market,
            "family": ep.family,
            "requested_url": ep.url,
            "request_method": "POST" if ep.request_form else "GET",
            "request_form": dict(ep.request_form),
            "observed_at": now.isoformat(),
        }
        try:
            resp = fetcher(ep)
            raw_rel = f"raw/{ep.source_id}.bin"
            _write_create_only(batch_dir / raw_rel, resp.body)
            entry.update(
                {
                    "final_url": resp.final_url,
                    "http_status": resp.http_status,
                    "request_started_at": resp.request_started_at,
                    "response_body_completed_at": resp.response_body_completed_at,
                    "raw_bytes_path": raw_rel,
                    "raw_bytes": len(resp.body),
                    "raw_sha256": _sha256_bytes(resp.body),
                    "parser_version": SHADOW_CAPTURE_PARSER_VERSION,
                }
            )
            if resp.http_status != 200 or not resp.body:
                raise RuntimeError(f"http_status={resp.http_status},bytes={len(resp.body)}")
            entry.update(row_count=_count_capture_rows(ep, resp.body, day), status="captured")
        except Exception as exc:
            failed_sources.append(ep.source_id)
            entry.update(status="failed", error_type=type(exc).__name__, error=str(exc)[:300])
        entries.append(entry)

    manifest: dict[str, object] = {
        "schema_version": SHADOW_CAPTURE_SCHEMA_VERSION,
        "batch_id": batch_id,
        "capture_date": capture_date,
        "observed_at": now.isoformat(),
        "status": "captured_complete" if not failed_sources else "partial_failed",
        "failed_sources": failed_sources,
        "writes_sqlite": False,
        "formal_credit": False,
        "historical_pit_eligible": False,
        "entries": entries,
    }
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_create_only(batch_dir / "manifest.json", manifest_bytes)
    return {
        **manifest,
        "manifest_path": str(batch_dir / "manifest.json"),
        "manifest_sha256": _sha256_bytes(manifest_bytes),
    }


def evaluate_full_window_coverage(
    *,
    market: str,
    family: str,
    window_trading_dates: Sequence[str],
    verified_custody_dates: Mapping[tuple[str, str], Sequence[str]],
    outcome_price_date: str,
    revision_ambiguity_count: int = 0,
) -> tuple[bool, tuple[str, ...]]:
    """判定 `(event_price_date, outcome_price_date]` 整段是否具完整可驗證覆蓋。

    只有回傳 `(True, ())` 時才可將 0 命中視為「完整覆蓋無事件」。
    """

    if not window_trading_dates:
        return False, ("source_coverage_incomplete:empty_window",)
    if revision_ambiguity_count > 0:
        return False, ("source_revision_ambiguity_present",)
    covered = {str(d) for d in verified_custody_dates.get((market, family), ())}
    missing = sorted(d for d in window_trading_dates if d not in covered)
    future_only = sorted(d for d in window_trading_dates if d > outcome_price_date)
    diagnostics: list[str] = []
    if missing:
        diagnostics.append(f"source_coverage_incomplete:missing_days:{len(missing)}")
    if future_only:
        diagnostics.append(f"source_coverage_future_date:{len(future_only)}")
    return (not diagnostics), tuple(diagnostics)
