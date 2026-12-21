"""Forward 前瞻市場事件 Stage 2 影子入庫、15 日覆蓋追蹤與 Stage 3 隔離重算。

本模組實作 `docs/06_qa/FORWARD_PROSPECTIVE_SOURCE_COVERAGE_DESIGN_20261221.md`
之 Stage 2 與 Stage 3：
1. `ingest_shadow_stage1_manifest_to_sqlite`：重驗 Stage 1 manifest 與原件 SHA-256，
   解析六來源與 `limit_lock` 寫入獨立隔離的 Shadow SQLite（嚴禁寫入正式 FA_Data）。
2. `audit_daily_coverage_and_15d_streak`：每日覆蓋稽核，計算每個 `(market, family)`
   的連續合格交易日數與距離 15 個連續交易日門檻的進度。
3. `recompute_forward_outcomes_isolated`：Stage 3 隔離重算與前後差異報告；舊 258 筆
   整段視窗須具備可驗證的盤後覆蓋。日價鎖價型態供研究診斷，
   確認無交易限制仍需撮合覆蓋證據。
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from datetime import date, datetime, time
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Iterable, Mapping, Sequence
from zoneinfo import ZoneInfo

from app_module.corporate_action_policy import CorporateActionProvider
from app_module.trading_restriction_policy import TradingRestrictionProvider
from data_module.p0_corporate_restriction_shadow_ingest import (
    _ensure_audit_and_coverage_schema,
    _ensure_corporate_events_table,
    _ensure_restriction_events_table,
    _validate_candidate_db_path,
)
from data_module.prospective_market_event_parsers import (
    ParsedMarketEventRecord,
    parse_stage1_source_payload,
)
from data_module.prospective_market_event_shadow_capture import (
    SHADOW_CAPTURE_SCHEMA_VERSION,
    STAGE1_ENDPOINTS,
    TPEX_REDUCTION_SOURCE_ID,
    evaluate_full_window_coverage,
)

_TAIPEI = ZoneInfo("Asia/Taipei")


def _is_after_close(observed_at: str, capture_date: str) -> bool:
    try:
        observed = datetime.fromisoformat(observed_at)
        if observed.utcoffset() is None:
            return False
        local = observed.astimezone(_TAIPEI)
        return local.date().isoformat() == capture_date and local.time() >= time(13, 30)
    except ValueError:
        return False


DEFAULT_STAGE1_REQUIRED_SOURCES: dict[tuple[str, str], tuple[str, ...]] = {
    ("tpex", "corporate_action"): (
        "tpex.ex_right_dividend.openapi",
        TPEX_REDUCTION_SOURCE_ID,
    ),
    ("twse", "trading_restriction"): (
        "twse.disposition.openapi",
        "twse.attention.openapi",
    ),
    ("tpex", "trading_restriction"): (
        "tpex.disposition.openapi",
        "tpex.attention.openapi",
    ),
}

_RESOLVED_COVERAGE_WARNINGS = frozenset(
    {
        "source_not_ingested",
        "corporate_action_source_not_ingested",
        "trading_restriction_source_not_ingested",
        "source_coverage_incomplete",
        "corporate_action_source_coverage_incomplete",
        "trading_restriction_source_coverage_incomplete",
    }
)


@dataclass(frozen=True)
class Stage2ShadowIngestResult:
    """Stage 2 單批隔離影子入庫結果摘要。"""

    shadow_db_path: str
    manifest_path: str
    manifest_sha256: str
    capture_date: str
    sources_verified: int
    corporate_events_written: int
    restriction_events_written: int
    limit_lock_events_written: int
    revision_ambiguities_detected: int
    formal_eligible: bool = False
    research_only: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "shadow_db_path": self.shadow_db_path,
            "manifest_path": self.manifest_path,
            "manifest_sha256": self.manifest_sha256,
            "capture_date": self.capture_date,
            "sources_verified": self.sources_verified,
            "corporate_events_written": self.corporate_events_written,
            "restriction_events_written": self.restriction_events_written,
            "limit_lock_events_written": self.limit_lock_events_written,
            "revision_ambiguities_detected": self.revision_ambiguities_detected,
            "formal_eligible": self.formal_eligible,
            "research_only": self.research_only,
        }


@dataclass(frozen=True)
class PairCoverageStreak:
    """單一 `(market, family)` 之 15 日連續合格交易日覆蓋進度。"""

    market: str
    family: str
    required_sources: tuple[str, ...]
    required_streak_days: int
    total_official_trading_dates: int
    covered_dates: tuple[str, ...]
    missing_dates: tuple[str, ...]
    current_consecutive_streak: int
    max_consecutive_streak: int
    days_remaining_to_threshold: int
    meets_15d_threshold: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "market": self.market,
            "family": self.family,
            "required_sources": list(self.required_sources),
            "required_streak_days": self.required_streak_days,
            "total_official_trading_dates": self.total_official_trading_dates,
            "covered_dates": list(self.covered_dates),
            "missing_dates": list(self.missing_dates),
            "current_consecutive_streak": self.current_consecutive_streak,
            "max_consecutive_streak": self.max_consecutive_streak,
            "days_remaining_to_threshold": self.days_remaining_to_threshold,
            "meets_15d_threshold": self.meets_15d_threshold,
        }


@dataclass(frozen=True)
class DailyCoverageAuditReport:
    """Stage 2 每日覆蓋稽核與 15 日門檻總報表。"""

    shadow_db_path: str
    required_streak_days: int
    total_official_trading_dates: int
    pairs: tuple[PairCoverageStreak, ...]
    all_pairs_meet_threshold: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "shadow_db_path": self.shadow_db_path,
            "required_streak_days": self.required_streak_days,
            "total_official_trading_dates": self.total_official_trading_dates,
            "pairs": [p.to_dict() for p in self.pairs],
            "all_pairs_meet_threshold": self.all_pairs_meet_threshold,
        }


@dataclass(frozen=True)
class OutcomeRecomputeDiff:
    """單筆 Forward outcome 隔離重算前後差異。"""

    outcome_id: str
    event_id: str
    symbol: str
    market: str
    event_price_date: str
    outcome_price_date: str
    before_status: str
    after_status: str
    before_warnings: tuple[str, ...]
    after_warnings: tuple[str, ...]
    delta_warnings: Mapping[str, tuple[str, ...]]
    corporate_action_coverage_ok: bool
    trading_restriction_coverage_ok: bool
    coverage_diagnostics: tuple[str, ...]
    is_legacy_258: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome_id": self.outcome_id,
            "event_id": self.event_id,
            "symbol": self.symbol,
            "market": self.market,
            "event_price_date": self.event_price_date,
            "outcome_price_date": self.outcome_price_date,
            "before_status": self.before_status,
            "after_status": self.after_status,
            "before_warnings": list(self.before_warnings),
            "after_warnings": list(self.after_warnings),
            "delta_warnings": {
                "added": list(self.delta_warnings.get("added", ())),
                "removed": list(self.delta_warnings.get("removed", ())),
            },
            "corporate_action_coverage_ok": self.corporate_action_coverage_ok,
            "trading_restriction_coverage_ok": self.trading_restriction_coverage_ok,
            "coverage_diagnostics": list(self.coverage_diagnostics),
            "is_legacy_258": self.is_legacy_258,
        }


@dataclass(frozen=True)
class Stage3RecomputeReport:
    """Stage 3 Forward 隔離重算總差異報告。"""

    shadow_db_path: str
    total_outcomes: int
    upgraded_to_observed: int
    reclassified_to_gap_detected: int
    remained_degraded: int
    legacy_258_total: int
    legacy_258_preserved_degraded: int
    legacy_258_all_preserved: bool
    items: tuple[OutcomeRecomputeDiff, ...]
    isolated_only: bool = True
    formal_db_modified: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "shadow_db_path": self.shadow_db_path,
            "total_outcomes": self.total_outcomes,
            "upgraded_to_observed": self.upgraded_to_observed,
            "reclassified_to_gap_detected": self.reclassified_to_gap_detected,
            "remained_degraded": self.remained_degraded,
            "legacy_258_total": self.legacy_258_total,
            "legacy_258_preserved_degraded": self.legacy_258_preserved_degraded,
            "legacy_258_all_preserved": self.legacy_258_all_preserved,
            "items": [item.to_dict() for item in self.items],
            "isolated_only": self.isolated_only,
            "formal_db_modified": self.formal_db_modified,
        }


def _sha256_bytes(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _ensure_daily_custody_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS forward_shadow_daily_custody (
            market TEXT NOT NULL,
            family TEXT NOT NULL,
            source_id TEXT NOT NULL,
            capture_date TEXT NOT NULL,
            available_date TEXT NOT NULL,
            observed_at TEXT NOT NULL,
            raw_sha256 TEXT NOT NULL,
            manifest_sha256 TEXT NOT NULL,
            row_count INTEGER NOT NULL,
            status TEXT NOT NULL,
            revision_ambiguity_count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (market, family, source_id, capture_date)
        )
        """
    )


def _record_daily_custody(
    conn: sqlite3.Connection,
    *,
    market: str,
    family: str,
    source_id: str,
    capture_date: str,
    available_date: str,
    observed_at: str,
    raw_sha256: str,
    manifest_sha256: str,
    row_count: int,
) -> int:
    """寫入每日 raw custody 紀錄；同日同來源若出現不同 SHA-256 則標記 revision_ambiguity。"""

    existing = conn.execute(
        """
        SELECT raw_sha256, revision_ambiguity_count, observed_at
        FROM forward_shadow_daily_custody
        WHERE market = ? AND family = ? AND source_id = ? AND capture_date = ?
        """,
        (market, family, source_id, capture_date),
    ).fetchone()

    if existing is None:
        conn.execute(
            """
            INSERT INTO forward_shadow_daily_custody (
                market, family, source_id, capture_date, available_date,
                observed_at, raw_sha256, manifest_sha256, row_count,
                status, revision_ambiguity_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'verified', 0)
            """,
            (
                market,
                family,
                source_id,
                capture_date,
                available_date,
                observed_at,
                raw_sha256,
                manifest_sha256,
                row_count,
            ),
        )
        return 0

    existing_sha, existing_amb = str(existing[0]), int(existing[1] or 0)
    if existing_sha == raw_sha256:
        # 同內容的盤後原件可補足盤後覆蓋，既有事件仍保留首次可得時間。
        if existing_amb == 0 and _is_after_close(observed_at, capture_date) and not _is_after_close(
            str(existing[2]), capture_date
        ):
            conn.execute(
                """
                UPDATE forward_shadow_daily_custody SET observed_at = ?, manifest_sha256 = ?
                WHERE market = ? AND family = ? AND source_id = ? AND capture_date = ?
                """,
                (observed_at, manifest_sha256, market, family, source_id, capture_date),
            )
        return 0

    new_amb = existing_amb + 1
    conn.execute(
        """
        UPDATE forward_shadow_daily_custody
        SET status = 'revision_ambiguity',
            revision_ambiguity_count = ?,
            observed_at = ?,
            manifest_sha256 = ?
        WHERE market = ? AND family = ? AND source_id = ? AND capture_date = ?
        """,
        (
            new_amb,
            observed_at,
            manifest_sha256,
            market,
            family,
            source_id,
            capture_date,
        ),
    )
    return 1


def _upsert_shadow_coverage_row(
    conn: sqlite3.Connection,
    *,
    family: str,
    source_id: str,
    source_version: str,
    capture_date: str,
) -> None:
    conn.execute(
        """
        INSERT OR REPLACE INTO p0_shadow_source_coverage (
            family, source_id, source_version, decision_date,
            coverage_start_date, coverage_end_date,
            covered_symbols_json, full_market_claimed
        ) VALUES (?, ?, ?, ?, ?, ?, '[]', 1)
        """,
        (family, source_id, source_version, capture_date, capture_date, capture_date),
    )


def ingest_shadow_stage1_manifest_to_sqlite(
    manifest_path: str | Path,
    shadow_db_path: str | Path,
    *,
    limit_lock_events: Sequence[ParsedMarketEventRecord] = (),
    forbidden_roots: Iterable[str | Path] = (),
) -> Stage2ShadowIngestResult:
    """將已驗證之 Stage 1 manifest 與 `limit_lock` 寫入獨立隔離 Shadow SQLite。

    - 嚴禁寫入正式資料庫（`FA_Data` / `DATA_ROOT`）。
    - 寫入前先完成所有原件檔案存在性、SHA-256 重驗與六來源嚴格解析；任一缺件或損毀
      即 fail-closed 拋錯，不寫入半套資料。
    """

    target_db = _validate_candidate_db_path(shadow_db_path, forbidden_roots=forbidden_roots)
    m_path = Path(manifest_path)
    if not m_path.is_file():
        raise FileNotFoundError(f"stage1_manifest_not_found:{m_path}")

    manifest_bytes = m_path.read_bytes()
    manifest_sha = _sha256_bytes(manifest_bytes)
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"stage1_manifest_invalid_json:{exc}") from exc

    if not isinstance(manifest, dict):
        raise ValueError("stage1_manifest_must_be_object")
    if manifest.get("schema_version") != SHADOW_CAPTURE_SCHEMA_VERSION:
        raise ValueError(f"stage1_manifest_unsupported_schema:{manifest.get('schema_version')}")
    if manifest.get("status") != "captured_complete" or manifest.get("failed_sources"):
        raise ValueError(f"stage1_manifest_not_complete:{manifest.get('status')}")

    capture_date = str(manifest.get("capture_date") or "").strip()
    date.fromisoformat(capture_date)
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise ValueError("stage1_manifest_empty_entries")

    # 階段 1：記憶體內完整重驗所有原件 SHA-256 並解析（fail-closed）
    verified_batches: list[tuple[dict[str, Any], tuple[ParsedMarketEventRecord, ...], str]] = []
    expected_sources = {ep.source_id: (ep.market, ep.family) for ep in STAGE1_ENDPOINTS}
    seen_sources: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("stage1_manifest_invalid_entry")
        if entry.get("status") != "captured":
            raise ValueError(f"stage1_entry_not_captured:{entry.get('source_id')}")
        source_id = str(entry.get("source_id") or "").strip()
        if (source_id in seen_sources or source_id not in expected_sources
                or expected_sources[source_id] != (entry.get("market"), entry.get("family"))):
            raise ValueError(f"stage1_invalid_source_identity:{source_id}")
        seen_sources.add(source_id)
        raw_rel = str(entry.get("raw_bytes_path") or "").strip()
        expected_sha = str(entry.get("raw_sha256") or "").strip()
        observed_at = str(entry.get("observed_at") or manifest.get("observed_at") or "").strip()
        if not source_id or not raw_rel or not expected_sha or not observed_at:
            raise ValueError(f"stage1_entry_missing_custody_fields:{source_id}")

        raw_file = (m_path.parent / raw_rel).resolve()
        if not raw_file.is_relative_to(m_path.parent.resolve()):
            raise ValueError(f"stage1_raw_path_outside_batch:{source_id}")
        if not raw_file.is_file():
            raise FileNotFoundError(f"stage1_raw_custody_missing:{raw_file}")
        raw_bytes = raw_file.read_bytes()
        actual_sha = _sha256_bytes(raw_bytes)
        if actual_sha != expected_sha:
            raise ValueError(
                f"stage1_raw_sha256_mismatch:{source_id}:{actual_sha}!={expected_sha}"
            )
        if entry.get("raw_bytes") is not None and len(raw_bytes) != int(entry["raw_bytes"]):
            raise ValueError(f"stage1_raw_bytes_length_mismatch:{source_id}")

        parsed_rows = parse_stage1_source_payload(
            source_id=source_id,
            body=raw_bytes,
            raw_sha256=actual_sha,
            observed_at=observed_at,
            capture_date=capture_date,
        )
        verified_batches.append((entry, parsed_rows, actual_sha))
    if seen_sources != expected_sources.keys():
        raise ValueError("stage1_manifest_missing_sources")

    # 驗證傳入的 limit_lock 事件
    for ev in limit_lock_events:
        if ev.family != "trading_restriction" or ev.event_type not in {
            "limit_up_locked",
            "limit_down_locked",
        }:
            raise ValueError(f"invalid_limit_lock_event:{ev.source_id}:{ev.event_type}")

    # 階段 2：單一 transaction 寫入隔離 Shadow SQLite
    target_db.parent.mkdir(parents=True, exist_ok=True)
    corp_written = 0
    rest_written = 0
    lock_written = 0
    ambiguities = 0

    with contextlib.closing(sqlite3.connect(target_db)) as conn:
        _ensure_audit_and_coverage_schema(conn)
        _ensure_corporate_events_table(conn)
        _ensure_restriction_events_table(conn)
        _ensure_daily_custody_table(conn)

        for entry, parsed_rows, actual_sha in verified_batches:
            source_id = str(entry["source_id"])
            market = str(entry["market"])
            family = str(entry["family"])
            observed_at = str(entry.get("observed_at") or manifest["observed_at"])
            source_version = str(entry.get("parser_version") or "prospective-market-event-parsers.v1")
            avail_date = parsed_rows[0].available_date if parsed_rows else capture_date

            ambiguities += _record_daily_custody(
                conn,
                market=market,
                family=family,
                source_id=source_id,
                capture_date=capture_date,
                available_date=avail_date,
                observed_at=observed_at,
                raw_sha256=actual_sha,
                manifest_sha256=manifest_sha,
                row_count=len(parsed_rows),
            )
            _upsert_shadow_coverage_row(
                conn,
                family=family,
                source_id=source_id,
                source_version=source_version,
                capture_date=capture_date,
            )

            for rec in parsed_rows:
                diag_payload = json.dumps(
                    {
                        "revision_vintage": rec.revision_vintage,
                        "restriction_direction": rec.restriction_direction,
                        "matching_session": rec.matching_session,
                        "tradability_evidence": dict(rec.tradability_evidence),
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                )
                if rec.family == "corporate_action":
                    cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO corporate_action_events (
                            stock_code, event_type, event_date,
                            source_id, source_version, announcement_date,
                            available_date, decision_date, raw_payload_sha256,
                            status, diagnostics_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'shadow_ready', ?)
                        """,
                        (
                            rec.symbol,
                            rec.event_type,
                            rec.effective_from,
                            rec.source_id,
                            rec.parser_version,
                            rec.announcement_date,
                            rec.available_date,
                            capture_date,
                            rec.raw_sha256,
                            diag_payload,
                        ),
                    )
                    if cur.rowcount > 0:
                        corp_written += 1
                else:
                    cur = conn.execute(
                        """
                        INSERT OR IGNORE INTO microstructure_restriction_events (
                            stock_code, restriction_type, effective_date, effective_to,
                            source_id, source_version, available_date, decision_date,
                            raw_payload_sha256, status, diagnostics_json
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'shadow_ready', ?)
                        """,
                        (
                            rec.symbol,
                            rec.event_type,
                            rec.effective_from,
                            rec.effective_to,
                            rec.source_id,
                            rec.parser_version,
                            rec.available_date,
                            capture_date,
                            rec.raw_sha256,
                            diag_payload,
                        ),
                    )
                    if cur.rowcount > 0:
                        rest_written += 1

        # 寫入 limit_lock 事件與其對應覆蓋
        for ev in limit_lock_events:
            diag_payload = json.dumps(
                {
                    "revision_vintage": ev.revision_vintage,
                    "restriction_direction": ev.restriction_direction,
                    "matching_session": ev.matching_session,
                    "tradability_evidence": dict(ev.tradability_evidence),
                },
                ensure_ascii=False,
                sort_keys=True,
            )
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO microstructure_restriction_events (
                    stock_code, restriction_type, effective_date, effective_to,
                    source_id, source_version, available_date, decision_date,
                    raw_payload_sha256, status, diagnostics_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'shadow_ready', ?)
                """,
                (
                    ev.symbol,
                    ev.event_type,
                    ev.effective_from,
                    ev.effective_to,
                    ev.source_id,
                    ev.parser_version,
                    ev.available_date,
                    capture_date,
                    ev.raw_sha256,
                    diag_payload,
                ),
            )
            if cur.rowcount > 0:
                lock_written += 1
            _upsert_shadow_coverage_row(
                conn,
                family="trading_restriction",
                source_id=ev.source_id,
                source_version=ev.parser_version,
                capture_date=ev.effective_from,
            )

        conn.commit()

    return Stage2ShadowIngestResult(
        shadow_db_path=str(target_db),
        manifest_path=str(m_path),
        manifest_sha256=manifest_sha,
        capture_date=capture_date,
        sources_verified=len(verified_batches),
        corporate_events_written=corp_written,
        restriction_events_written=rest_written,
        limit_lock_events_written=lock_written,
        revision_ambiguities_detected=ambiguities,
    )


def audit_daily_coverage_and_15d_streak(
    shadow_db_path: str | Path,
    official_trading_dates: Sequence[str],
    *,
    required_streak_days: int = 15,
    required_sources_by_pair: Mapping[tuple[str, str], Sequence[str]] | None = None,
) -> DailyCoverageAuditReport:
    """每日覆蓋稽核，計算每個 `(market, family)` 的連續合格交易日數與 15 日門檻進度。"""

    if required_streak_days <= 0:
        raise ValueError("required_streak_days must be positive")
    sorted_dates = tuple(sorted({date.fromisoformat(str(d)).isoformat() for d in official_trading_dates}))
    db_path = Path(shadow_db_path)

    pair_requirements: dict[tuple[str, str], tuple[str, ...]] = (
        {
            (str(k[0]), str(k[1])): tuple(v)
            for k, v in required_sources_by_pair.items()
        }
        if required_sources_by_pair is not None
        else dict(DEFAULT_STAGE1_REQUIRED_SOURCES)
    )

    verified_by_pair_date: dict[tuple[str, str, str], set[str]] = {}
    if db_path.is_file():
        with contextlib.closing(sqlite3.connect(db_path)) as conn:
            has_table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='forward_shadow_daily_custody'"
            ).fetchone()
            if has_table is not None:
                rows = conn.execute(
                    """
                    SELECT market, family, capture_date, source_id, observed_at
                    FROM forward_shadow_daily_custody
                    WHERE status = 'verified' AND revision_ambiguity_count = 0
                    """
                ).fetchall()
                for market, family, cap_date, src_id, observed_at in rows:
                    if not _is_after_close(str(observed_at), str(cap_date)):
                        continue
                    key = (str(market), str(family), str(cap_date))
                    verified_by_pair_date.setdefault(key, set()).add(str(src_id))

    pair_results: list[PairCoverageStreak] = []
    for (market, family), req_sources in sorted(pair_requirements.items()):
        req_set = set(req_sources)
        covered: list[str] = []
        missing: list[str] = []
        max_streak = 0
        running = 0
        for d in sorted_dates:
            present = verified_by_pair_date.get((market, family, d), set())
            if req_set and req_set.issubset(present):
                covered.append(d)
                running += 1
                if running > max_streak:
                    max_streak = running
            else:
                missing.append(d)
                running = 0

        current_streak = running
        remaining = max(0, required_streak_days - current_streak)
        pair_results.append(
            PairCoverageStreak(
                market=market,
                family=family,
                required_sources=req_sources,
                required_streak_days=required_streak_days,
                total_official_trading_dates=len(sorted_dates),
                covered_dates=tuple(covered),
                missing_dates=tuple(missing),
                current_consecutive_streak=current_streak,
                max_consecutive_streak=max_streak,
                days_remaining_to_threshold=remaining,
                meets_15d_threshold=(current_streak >= required_streak_days),
            )
        )

    return DailyCoverageAuditReport(
        shadow_db_path=str(db_path),
        required_streak_days=required_streak_days,
        total_official_trading_dates=len(sorted_dates),
        pairs=tuple(pair_results),
        all_pairs_meet_threshold=(bool(pair_results) and all(p.meets_15d_threshold for p in pair_results)),
    )


def _field(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _load_shadow_custody_index(
    shadow_db_path: Path,
    required_sources_by_pair: Mapping[tuple[str, str], Sequence[str]] | None,
) -> tuple[dict[tuple[str, str], tuple[str, ...]], dict[tuple[str, str, str], int]]:
    """從 Shadow DB 載入各 `(market, family)` 已驗證日期與修訂歧義計數。"""

    if not shadow_db_path.is_file():
        return {}, {}

    verified_sources_by_key: dict[tuple[str, str, str], set[str]] = {}
    ambiguity_by_key: dict[tuple[str, str, str], int] = {}

    with contextlib.closing(sqlite3.connect(shadow_db_path)) as conn:
        has_table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='forward_shadow_daily_custody'"
        ).fetchone()
        if has_table is None:
            return {}, {}

        rows = conn.execute(
            """
            SELECT market, family, capture_date, source_id, status, revision_ambiguity_count, observed_at
            FROM forward_shadow_daily_custody
            """
        ).fetchall()
        for market, family, cap_date, src_id, status, amb_count, observed_at in rows:
            key = (str(market), str(family), str(cap_date))
            amb = int(amb_count or 0)
            if amb > 0 or str(status) != "verified":
                ambiguity_by_key[key] = ambiguity_by_key.get(key, 0) + max(amb, 1)
            elif _is_after_close(str(observed_at), str(cap_date)):
                verified_sources_by_key.setdefault(key, set()).add(str(src_id))

    req_map: Mapping[tuple[str, str], Sequence[str]] = (
        required_sources_by_pair
        if required_sources_by_pair is not None
        else DEFAULT_STAGE1_REQUIRED_SOURCES
    )

    verified_dates_by_pair: dict[tuple[str, str], list[str]] = {}
    for (market, family, cap_date), present_sources in verified_sources_by_key.items():
        pair = (market, family)
        req_sources = req_map.get(pair)
        if req_sources is not None:
            if not set(req_sources).issubset(present_sources):
                continue
        else:
            if not present_sources:
                continue
        if ambiguity_by_key.get((market, family, cap_date), 0) > 0:
            continue
        verified_dates_by_pair.setdefault(pair, []).append(cap_date)

    return (
        {pair: tuple(sorted(set(dates))) for pair, dates in verified_dates_by_pair.items()},
        ambiguity_by_key,
    )


def recompute_forward_outcomes_isolated(
    events: Mapping[str, Any] | Sequence[Any],
    outcomes: Sequence[Any],
    shadow_db_path: str | Path,
    window_trading_dates_by_outcome: Mapping[str, Sequence[str]],
    *,
    required_sources_by_pair: Mapping[tuple[str, str], Sequence[str]] | None = None,
) -> Stage3RecomputeReport:
    """Stage 3 Forward 隔離重算與差異報告（純唯讀，不修改任何正式資料庫）。

    嚴格規則：
    - 舊 258 筆若缺完整覆蓋一律維持 `DEGRADED`。
    - 只有整段 `(event_price_date, outcome_price_date]` 雙族（`corporate_action` +
      `trading_restriction`）皆具完整可驗證覆蓋且無 `revision_ambiguity` 的個別樣本，
      才允許重評為 `OBSERVED` 或 `gap_detected`。
    """

    db_path = Path(shadow_db_path)
    event_index: dict[str, Any]
    if isinstance(events, Mapping):
        event_index = {str(k): v for k, v in events.items()}
    else:
        event_index = {str(_field(ev, "event_id", "")): ev for ev in events}

    verified_custody_dates, ambiguity_by_key = _load_shadow_custody_index(
        db_path, required_sources_by_pair
    )
    ca_provider = CorporateActionProvider(db_path)
    tr_provider = TradingRestrictionProvider(db_path)

    diff_items: list[OutcomeRecomputeDiff] = []
    upgraded = 0
    gap_detected_count = 0
    remained_degraded = 0
    legacy_total = 0
    legacy_preserved = 0

    for outcome in outcomes:
        outcome_id = str(_field(outcome, "outcome_id", ""))
        event_id = str(_field(outcome, "event_id", ""))
        event = event_index.get(event_id)

        symbol = str(_field(outcome, "symbol") or _field(event, "symbol", "")).strip()
        market = str(_field(outcome, "market") or _field(event, "market", "")).strip().lower()
        event_price_date = str(
            _field(outcome, "event_price_date") or _field(event, "event_price_date", "")
        ).strip()
        outcome_price_date = str(_field(outcome, "outcome_price_date", "")).strip()
        before_status = str(_field(outcome, "status", "DEGRADED"))
        before_warnings_raw = _field(outcome, "warnings", ()) or ()
        before_warnings = tuple(sorted({str(w) for w in before_warnings_raw if str(w)}))
        is_legacy = bool(
            _field(outcome, "is_legacy_258", False)
            or (_field(event, "is_legacy_258", False) if event is not None else False)
        )
        if is_legacy:
            legacy_total += 1

        window_dates = tuple(str(d) for d in window_trading_dates_by_outcome.get(outcome_id, ()))

        ca_amb = sum(
            ambiguity_by_key.get((market, "corporate_action", d), 0) for d in window_dates
        )
        tr_amb = sum(
            ambiguity_by_key.get((market, "trading_restriction", d), 0) for d in window_dates
        )

        ca_ok, ca_diags = evaluate_full_window_coverage(
            market=market,
            family="corporate_action",
            window_trading_dates=window_dates,
            verified_custody_dates=verified_custody_dates,
            outcome_price_date=outcome_price_date,
            revision_ambiguity_count=ca_amb,
        )
        tr_ok, tr_diags = evaluate_full_window_coverage(
            market=market,
            family="trading_restriction",
            window_trading_dates=window_dates,
            verified_custody_dates=verified_custody_dates,
            outcome_price_date=outcome_price_date,
            revision_ambiguity_count=tr_amb,
        )
        combined_cov_diags = tuple(
            sorted(
                {f"corporate_action:{d}" for d in ca_diags}
                | {f"trading_restriction:{d}" for d in tr_diags}
            )
        )

        if not (ca_ok and tr_ok):
            # 缺任一族完整覆蓋或有修訂歧義：一律維持 DEGRADED
            after_status = "DEGRADED"
            after_warnings = tuple(sorted(set(before_warnings) | set(combined_cov_diags)))
            remained_degraded += 1
            if is_legacy:
                legacy_preserved += 1
        else:
            ca_dates, _ = ca_provider.get_ex_dividend_dates(
                symbol,
                event_price_date,
                outcome_price_date,
                as_of_date=outcome_price_date,
            )
            tr_types, _ = tr_provider.get_restrictions(
                symbol,
                event_price_date,
                outcome_price_date,
                as_of_date=outcome_price_date,
            )

            next_warnings = {
                w for w in before_warnings if w not in _RESOLVED_COVERAGE_WARNINGS
            }
            if ca_dates:
                next_warnings.add("corporate_action_gap_detected")
            limit_lock_types = {"limit_up_locked", "limit_down_locked"}
            confirmed_restrictions = set(tr_types) - limit_lock_types
            if confirmed_restrictions:
                next_warnings.add("trading_restriction_gap_detected")
            if limit_lock_types.intersection(tr_types):
                next_warnings.add("limit_lock_candidate_detected")
            # 日價候選與零命中均需獨立的撮合覆蓋證據。
            next_warnings.add("limit_lock_coverage_unverified")

            after_warnings = tuple(sorted(next_warnings))
            if (
                "corporate_action_gap_detected" in next_warnings
                or "trading_restriction_gap_detected" in next_warnings
            ):
                after_status = "gap_detected"
                gap_detected_count += 1
            elif next_warnings:
                after_status = "DEGRADED"
                remained_degraded += 1
                if is_legacy:
                    legacy_preserved += 1
            else:
                after_status = "OBSERVED"
                upgraded += 1

        before_set = set(before_warnings)
        after_set = set(after_warnings)
        delta_warnings = {
            "added": tuple(sorted(after_set - before_set)),
            "removed": tuple(sorted(before_set - after_set)),
        }
        diff_items.append(
            OutcomeRecomputeDiff(
                outcome_id=outcome_id,
                event_id=event_id,
                symbol=symbol,
                market=market,
                event_price_date=event_price_date,
                outcome_price_date=outcome_price_date,
                before_status=before_status,
                after_status=after_status,
                before_warnings=before_warnings,
                after_warnings=after_warnings,
                delta_warnings=delta_warnings,
                corporate_action_coverage_ok=ca_ok,
                trading_restriction_coverage_ok=tr_ok,
                coverage_diagnostics=combined_cov_diags,
                is_legacy_258=is_legacy,
            )
        )

    return Stage3RecomputeReport(
        shadow_db_path=str(db_path),
        total_outcomes=len(diff_items),
        upgraded_to_observed=upgraded,
        reclassified_to_gap_detected=gap_detected_count,
        remained_degraded=remained_degraded,
        legacy_258_total=legacy_total,
        legacy_258_preserved_degraded=legacy_preserved,
        legacy_258_all_preserved=(legacy_preserved == legacy_total),
        items=tuple(diff_items),
    )
