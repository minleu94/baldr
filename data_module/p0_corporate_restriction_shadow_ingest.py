"""公司行動與交易限制 P0 候選事件隔離寫入器（research/shadow 專用）。

本模組僅將已通過契約 adapter 驗證的候選事件寫入明確隔離的 candidate SQLite store，
供既有 CorporateActionProvider／TradingRestrictionProvider 與 ForwardPerformanceService
讀取並標示 outcome 可信度（credibility）；嚴禁寫入正式 FA_Data 或接入正式決策分數。

設計重點：
1. 不建立空事件表：只有實際寫入至少一筆合法事件時才建立對應事件表，並同步記錄
   `p0_shadow_source_coverage` 覆蓋區間與標的清冊，避免缺來源或未覆蓋標的被誤判為「無事件」。
2. Append-only 版本保留：以 `(..., available_date, raw_payload_sha256)` 為主鍵並採
   `INSERT OR IGNORE`，不覆蓋既有修訂版本，重複執行維持冪等。
3. 稽核一致性：在所有寫入前先完成最終驗證，再把最終 `status` 與完整 `diagnostics`
   寫入 `p0_shadow_ingest_audit`，確保稽核紀錄能精確還原實際處置。
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from typing import Any, Iterable, Mapping

from data_module.p0_corporate_restriction_shadow_adapters import (
    CORPORATE_SOURCES,
    RESTRICTION_SOURCES,
    CorporateActionShadowAdapter,
    TradingRestrictionShadowAdapter,
)
from data_module.p0_shadow_observation import P0ShadowObservation


DEFAULT_FORMAL_DATA_ROOT = Path(r"F:\Min\Python\Project\FA_Data")
ALLOWED_CORPORATE_EVENT_TYPES = frozenset(
    {"ex_dividend", "ex_right", "capital_reduction"}
)


@dataclass(frozen=True)
class P0ShadowIngestSummary:
    """單次候選寫入摘要（全程 research_candidate、不授正式資格）。"""

    db_path: str
    corporate_events_written: int
    restriction_events_written: int
    blocked_observations_recorded: int
    total_observations_seen: int
    formal_eligible: bool = False
    research_only: bool = True


def _canonical_json_sha256(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        dict(payload),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _validate_candidate_db_path(
    db_path: str | Path,
    *,
    forbidden_roots: Iterable[str | Path] = (),
) -> Path:
    """拒絕將候選事件寫入正式資料根目錄（FA_Data 或 DATA_ROOT）。"""

    resolved = Path(db_path).expanduser().resolve(strict=False)
    roots: list[Path] = [DEFAULT_FORMAL_DATA_ROOT.resolve(strict=False)]
    env_root = os.environ.get("DATA_ROOT", "").strip()
    if env_root:
        roots.append(Path(env_root).expanduser().resolve(strict=False))
    for extra in forbidden_roots:
        roots.append(Path(extra).expanduser().resolve(strict=False))

    for root in roots:
        if resolved == root or _is_within(resolved, root):
            raise ValueError(
                f"candidate_store_formal_data_root_forbidden:{resolved}"
            )
    return resolved


def _ensure_audit_and_coverage_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS p0_shadow_ingest_audit (
            audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id TEXT NOT NULL,
            symbol TEXT NOT NULL,
            decision_date TEXT NOT NULL,
            available_date TEXT,
            source_version TEXT NOT NULL,
            status TEXT NOT NULL,
            diagnostics_json TEXT NOT NULL,
            raw_payload_sha256 TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS p0_shadow_source_coverage (
            family TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_version TEXT NOT NULL,
            decision_date TEXT NOT NULL,
            coverage_start_date TEXT,
            coverage_end_date TEXT,
            covered_symbols_json TEXT NOT NULL,
            full_market_claimed INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (family, source_id, source_version, decision_date)
        );
        """
    )


def _ensure_corporate_events_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS corporate_action_events (
            stock_code TEXT NOT NULL,
            event_type TEXT NOT NULL,
            event_date TEXT NOT NULL,
            source_id TEXT NOT NULL,
            source_version TEXT NOT NULL,
            announcement_date TEXT,
            available_date TEXT NOT NULL,
            decision_date TEXT NOT NULL,
            raw_payload_sha256 TEXT NOT NULL,
            status TEXT NOT NULL,
            diagnostics_json TEXT NOT NULL,
            PRIMARY KEY (
                stock_code,
                event_type,
                event_date,
                source_id,
                source_version,
                available_date,
                raw_payload_sha256
            )
        )
        """
    )


def _ensure_restriction_events_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS microstructure_restriction_events (
            stock_code TEXT NOT NULL,
            restriction_type TEXT NOT NULL,
            effective_date TEXT NOT NULL,
            effective_to TEXT,
            source_id TEXT NOT NULL,
            source_version TEXT NOT NULL,
            available_date TEXT NOT NULL,
            decision_date TEXT NOT NULL,
            raw_payload_sha256 TEXT NOT NULL,
            status TEXT NOT NULL,
            diagnostics_json TEXT NOT NULL,
            PRIMARY KEY (
                stock_code,
                restriction_type,
                effective_date,
                source_id,
                source_version,
                available_date,
                raw_payload_sha256
            )
        )
        """
    )


def _infer_restriction_type(observation: P0ShadowObservation) -> str:
    raw = observation.raw_payload
    explicit = str(raw.get("restriction_type") or raw.get("event_type") or "").strip()
    if explicit:
        return explicit
    return observation.source_id.split(".", 1)[-1]


def ingest_shadow_observations(
    db_path: str | Path,
    observations: Iterable[P0ShadowObservation],
    *,
    forbidden_roots: Iterable[str | Path] = (),
    coverage_start_date: str | None = None,
    coverage_end_date: str | None = None,
    covered_symbols: Iterable[str] | None = None,
    full_market_claimed: bool = False,
) -> P0ShadowIngestSummary:
    """將已驗證之公司行動／交易限制候選觀測以 append-only 方式寫入隔離 candidate SQLite。

    - 只有通過所有最終驗證的 `shadow_ready` 列才會寫入事件表；若該類別無合法列則不建立空表。
    - 任何被拒絕的觀測都會先更新最終 `status="blocked"` 與具體原因，再寫入 `p0_shadow_ingest_audit`。
    - 同步寫入 `p0_shadow_source_coverage`，明示覆蓋期間與標的，未覆蓋時 provider 會回傳
      `source_coverage_incomplete` 或 `source_not_ingested`。
    """

    target = _validate_candidate_db_path(db_path, forbidden_roots=forbidden_roots)
    target.parent.mkdir(parents=True, exist_ok=True)

    corporate_written = 0
    restriction_written = 0
    blocked_recorded = 0
    total_seen = 0
    explicit_symbols = (
        sorted({str(sym).strip() for sym in covered_symbols if str(sym).strip()})
        if covered_symbols is not None
        else None
    )
    coverage_records: dict[tuple[str, str, str, str], set[str]] = {}
    coverage_dates: dict[tuple[str, str, str, str], list[str]] = {}

    with contextlib.closing(sqlite3.connect(target)) as conn:
        _ensure_audit_and_coverage_schema(conn)
        for obs in observations:
            total_seen += 1
            if obs.source_id not in CORPORATE_SOURCES and obs.source_id not in RESTRICTION_SOURCES:
                raise ValueError(f"unsupported_p0_shadow_source_id:{obs.source_id}")

            payload_sha = _canonical_json_sha256(obs.raw_payload)
            final_diagnostics = list(obs.diagnostics)
            final_status = obs.status

            is_corporate = obs.source_id in CORPORATE_SOURCES
            event_type = ""
            event_date = ""
            restriction_type = ""
            effective_date = ""

            if final_status == "shadow_ready":
                if is_corporate:
                    event_type = str(obs.raw_payload.get("event_type") or "").strip()
                    event_date = str(
                        obs.effective_from or obs.raw_payload.get("event_date") or ""
                    ).strip()
                    if event_type not in ALLOWED_CORPORATE_EVENT_TYPES:
                        final_diagnostics.append(
                            f"unsupported_corporate_event_type:{event_type or 'empty'}"
                        )
                        final_status = "blocked"
                    if not event_date:
                        final_diagnostics.append("missing_event_date")
                        final_status = "blocked"
                else:
                    restriction_type = _infer_restriction_type(obs)
                    effective_date = str(obs.effective_from or "").strip()
                    if not restriction_type:
                        final_diagnostics.append("missing_restriction_type")
                        final_status = "blocked"
                    if not effective_date:
                        final_diagnostics.append("missing_effective_date")
                        final_status = "blocked"

            deduped_diagnostics = sorted(set(final_diagnostics))
            diagnostics_json = json.dumps(deduped_diagnostics, ensure_ascii=False)

            conn.execute(
                """
                INSERT INTO p0_shadow_ingest_audit (
                    source_id, symbol, decision_date, available_date,
                    source_version, status, diagnostics_json, raw_payload_sha256
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    obs.source_id,
                    obs.symbol,
                    obs.decision_date,
                    obs.available_date,
                    obs.source_version,
                    final_status,
                    diagnostics_json,
                    payload_sha,
                ),
            )

            if final_status != "shadow_ready":
                blocked_recorded += 1
                continue

            if is_corporate:
                _ensure_corporate_events_table(conn)
                announcement_date = obs.raw_payload.get("announcement_date")
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO corporate_action_events (
                        stock_code, event_type, event_date,
                        source_id, source_version, announcement_date,
                        available_date, decision_date, raw_payload_sha256,
                        status, diagnostics_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        obs.symbol,
                        event_type,
                        event_date,
                        obs.source_id,
                        obs.source_version,
                        None if announcement_date is None else str(announcement_date),
                        str(obs.available_date),
                        obs.decision_date,
                        payload_sha,
                        final_status,
                        diagnostics_json,
                    ),
                )
                if cursor.rowcount > 0:
                    corporate_written += 1
                cov_key = ("corporate_action", obs.source_id, obs.source_version, obs.decision_date)
                coverage_records.setdefault(cov_key, set()).add(obs.symbol)
                coverage_dates.setdefault(cov_key, []).append(event_date)
            else:
                _ensure_restriction_events_table(conn)
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO microstructure_restriction_events (
                        stock_code, restriction_type, effective_date, effective_to,
                        source_id, source_version, available_date, decision_date,
                        raw_payload_sha256, status, diagnostics_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        obs.symbol,
                        restriction_type,
                        effective_date,
                        obs.effective_to,
                        obs.source_id,
                        obs.source_version,
                        str(obs.available_date),
                        obs.decision_date,
                        payload_sha,
                        final_status,
                        diagnostics_json,
                    ),
                )
                if cursor.rowcount > 0:
                    restriction_written += 1
                cov_key = ("trading_restriction", obs.source_id, obs.source_version, obs.decision_date)
                coverage_records.setdefault(cov_key, set()).add(obs.symbol)
                coverage_dates.setdefault(cov_key, []).append(effective_date)
                if obs.effective_to:
                    coverage_dates[cov_key].append(obs.effective_to)

        for cov_key, observed_symbols in coverage_records.items():
            family, source_id, source_version, decision_date = cov_key
            dates_list = coverage_dates.get(cov_key, [])
            cov_start = coverage_start_date or (min(dates_list) if dates_list else None)
            cov_end = coverage_end_date or (max(dates_list) if dates_list else None)
            symbols_payload = (
                explicit_symbols
                if explicit_symbols is not None
                else sorted(observed_symbols)
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO p0_shadow_source_coverage (
                    family, source_id, source_version, decision_date,
                    coverage_start_date, coverage_end_date,
                    covered_symbols_json, full_market_claimed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    family,
                    source_id,
                    source_version,
                    decision_date,
                    cov_start,
                    cov_end,
                    json.dumps(symbols_payload, ensure_ascii=False),
                    1 if full_market_claimed else 0,
                ),
            )

        conn.commit()

    return P0ShadowIngestSummary(
        db_path=str(target),
        corporate_events_written=corporate_written,
        restriction_events_written=restriction_written,
        blocked_observations_recorded=blocked_recorded,
        total_observations_seen=total_seen,
    )


def ingest_raw_rows(
    db_path: str | Path,
    *,
    source_id: str,
    rows: Iterable[Mapping[str, Any]],
    decision_date: str,
    forbidden_roots: Iterable[str | Path] = (),
    coverage_start_date: str | None = None,
    coverage_end_date: str | None = None,
    covered_symbols: Iterable[str] | None = None,
    full_market_claimed: bool = False,
) -> P0ShadowIngestSummary:
    """經既有契約 adapter 驗證原始列後寫入隔離 candidate SQLite store。"""

    if source_id in CORPORATE_SOURCES:
        adapter: CorporateActionShadowAdapter | TradingRestrictionShadowAdapter = (
            CorporateActionShadowAdapter()
        )
    elif source_id in RESTRICTION_SOURCES:
        adapter = TradingRestrictionShadowAdapter()
    else:
        raise ValueError(f"unsupported_p0_shadow_source_id:{source_id}")

    observations = [
        adapter.adapt(source_id=source_id, row=row, decision_date=decision_date)
        for row in rows
    ]
    return ingest_shadow_observations(
        db_path,
        observations,
        forbidden_roots=forbidden_roots,
        coverage_start_date=coverage_start_date,
        coverage_end_date=coverage_end_date,
        covered_symbols=covered_symbols,
        full_market_claimed=full_market_claimed,
    )
