"""A0 前瞻紙上追蹤與美股警戒燈的嚴格唯讀讀取服務。

設計原則：
- 嚴格唯讀：不建立目錄、不寫入檔案、不修改任何鎖單或收據。
- 量化欄位維持字串／Decimal 口徑，不以裸 float 參與決策或部位計算。
- 缺檔或格式異常時回傳明確的空／降級狀態，不拋出未處理例外阻塞 UI。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

TAIPEI_TZ = ZoneInfo("Asia/Taipei")

DEFAULT_A0_PROSPECTIVE_REL = Path("output/tasks/ml-arena-a0-phase3-20261130/evidence/a0/prospective")
DEFAULT_A0_WITNESS_REL = Path("output/tasks/ml-arena-diagnostics-20261130/evidence/a0_witness")
DEFAULT_US_CLOCK_REL = Path("output/pit_snapshots/us_close_clock/daily")


@dataclass(frozen=True)
class A0WitnessStatusDTO:
    """GitHub 外部時間見證最新狀態。"""

    status: str = "UNOBSERVED"
    repo: str = ""
    commit_sha: str = ""
    github_server_readback_at: str = ""
    externally_witnessed_before_cutoff: bool | None = None
    note: str = "尚未讀到見證收據。"


@dataclass(frozen=True)
class A0CandidateRowDTO:
    """A0 每日排序候選列。"""

    rank: int
    symbol: str
    liquidity_rank: int
    mom20_bp: str
    beta120: str
    restriction_badge: str = ""


@dataclass(frozen=True)
class A0SlotNettingRowDTO:
    """21 槽位與跨槽軋差明細列。"""

    symbol: str
    net_shares: str
    net_amount_twd: str
    action: str
    slot_legs: str


@dataclass(frozen=True)
class A0RegimeLightDTO:
    """08:00 前美股波動警戒燈（僅供人工判讀，不自動控倉）。"""

    status: str = "UNOBSERVED"
    execution_date: str = ""
    bridge_state: str = "UNOBSERVED"
    advisory_regime: str = "Unknown"
    advisory_note: str = "僅供人工判讀參考，不自動縮放或調整 A0 倉位。"
    sox_summary: str = "—"
    ixic_summary: str = "—"
    gspc_summary: str = "—"


@dataclass(frozen=True)
class A0DashboardSnapshotDTO:
    """A0 前瞻看板完整唯讀快照 DTO。"""

    availability: str = "missing"  # "ready" | "missing" | "degraded"
    decision_date: str = ""
    execution_date: str = ""
    data_cutoff_ts: str = ""
    locked_before_0830: bool | None = None
    signal_role: str = ""
    momentum_latest_session: str = ""
    source_quote_session: str = ""
    entry_slot_id: int | None = None
    entry_slot_available: bool | None = None
    planned_exit: str = ""
    maturing_slots_count: int = 0
    needs_review_files: tuple[str, ...] = field(default_factory=tuple)
    witness: A0WitnessStatusDTO = field(default_factory=A0WitnessStatusDTO)
    candidates: tuple[A0CandidateRowDTO, ...] = field(default_factory=tuple)
    settlement_date: str = ""
    netting_rows: tuple[A0SlotNettingRowDTO, ...] = field(default_factory=tuple)
    regime_light: A0RegimeLightDTO = field(default_factory=A0RegimeLightDTO)
    error_message: str = ""


def _format_decimal_bp(raw: Any, decimals: int = 2) -> str:
    try:
        val = Decimal(str(raw))
        return f"{val:.{decimals}f}"
    except (InvalidOperation, TypeError, ValueError):
        return "—"


def _check_before_0830(cutoff_ts: str, execution_date: str) -> bool | None:
    if not cutoff_ts or not execution_date:
        return None
    try:
        dt = datetime.fromisoformat(cutoff_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TAIPEI_TZ)
        else:
            dt = dt.astimezone(TAIPEI_TZ)
        exec_day = datetime.fromisoformat(execution_date).date()
        deadline = datetime.combine(exec_day, time(8, 30, 0), tzinfo=TAIPEI_TZ)
        return dt < deadline
    except ValueError:
        return None


def _build_restriction_map(notices: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if not isinstance(notices, list):
        return result
    for entry in notices:
        if not isinstance(entry, dict):
            continue
        sym = str(entry.get("symbol") or "").strip()
        status_obj = entry.get("status_on_decision_date")
        if not sym or not isinstance(status_obj, dict):
            continue
        tags: list[str] = []
        if status_obj.get("is_disposition") is True:
            tags.append("處置")
        elif status_obj.get("is_disposition") is None:
            tags.append("處置待核")
        if status_obj.get("is_halted") is True:
            tags.append("停牌")
        if status_obj.get("is_terminated") is True:
            tags.append("終止")
        for n in status_obj.get("notices") or []:
            if isinstance(n, dict) and n.get("type") == "trading_restriction":
                tags.append("交易限制")
                break
        if tags:
            result[sym] = "／".join(dict.fromkeys(tags))
    return result


class A0ProspectiveReadService:
    """唯讀讀取 A0 鎖單、結算、GitHub 見證與美股時鐘快照。"""

    def __init__(
        self,
        project_root: Path,
        *,
        prospective_dir: Path | None = None,
        witness_dir: Path | None = None,
        us_clock_dir: Path | None = None,
    ) -> None:
        self._project_root = Path(project_root)
        self._prospective_dir = prospective_dir or (self._project_root / DEFAULT_A0_PROSPECTIVE_REL)
        self._witness_dir = witness_dir or (self._project_root / DEFAULT_A0_WITNESS_REL)
        self._us_clock_dir = us_clock_dir or (self._project_root / DEFAULT_US_CLOCK_REL)

    def load_snapshot(self, *, candidate_limit: int = 15) -> A0DashboardSnapshotDTO:
        regime_light = self._read_latest_regime_light()
        witness = self._read_latest_witness()
        needs_review = self._list_needs_review()

        if not self._prospective_dir.is_dir():
            return A0DashboardSnapshotDTO(
                availability="missing",
                needs_review_files=needs_review,
                witness=witness,
                regime_light=regime_light,
                error_message="找不到 A0 prospective 收據目錄。",
            )

        decision_files = sorted(self._prospective_dir.glob("decision_*.json"))
        if not decision_files:
            return A0DashboardSnapshotDTO(
                availability="missing",
                needs_review_files=needs_review,
                witness=witness,
                regime_light=regime_light,
                error_message="尚無已鎖定的 A0 決策收據。",
            )

        latest_decision_file = decision_files[-1]
        try:
            decision = json.loads(latest_decision_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            return A0DashboardSnapshotDTO(
                availability="degraded",
                needs_review_files=needs_review,
                witness=witness,
                regime_light=regime_light,
                error_message=f"無法解析 {latest_decision_file.name}: {exc}",
            )

        decision_date = str(decision.get("decision_date") or "")
        execution_date = str(decision.get("execution_date") or "")
        cutoff_ts = str(decision.get("data_cutoff_ts") or "")
        data_as_of = decision.get("data_as_of") if isinstance(decision.get("data_as_of"), dict) else {}
        restriction_map = _build_restriction_map(decision.get("per_symbol_restriction_notices"))

        candidates: list[A0CandidateRowDTO] = []
        raw_ranking = decision.get("signal_ranking") or []
        if isinstance(raw_ranking, list):
            for row in raw_ranking[:candidate_limit]:
                if not isinstance(row, dict):
                    continue
                sym = str(row.get("symbol") or "").strip()
                candidates.append(
                    A0CandidateRowDTO(
                        rank=int(row.get("rank") or 0),
                        symbol=sym,
                        liquidity_rank=int(row.get("liquidity_rank") or 0),
                        mom20_bp=_format_decimal_bp(row.get("mom20_bp"), 2),
                        beta120=_format_decimal_bp(row.get("beta120"), 3),
                        restriction_badge=restriction_map.get(sym, ""),
                    )
                )

        maturing = decision.get("maturing_slot") if isinstance(decision.get("maturing_slot"), dict) else {}
        maturing_slots = maturing.get("slots") if isinstance(maturing.get("slots"), list) else []

        settlement_date, netting_rows = self._read_latest_settlement()

        return A0DashboardSnapshotDTO(
            availability="ready",
            decision_date=decision_date,
            execution_date=execution_date,
            data_cutoff_ts=cutoff_ts,
            locked_before_0830=_check_before_0830(cutoff_ts, execution_date),
            signal_role=str(data_as_of.get("signal_role") or ""),
            momentum_latest_session=str(data_as_of.get("momentum_and_beta_latest_session") or ""),
            source_quote_session=str(data_as_of.get("source_quote_session") or ""),
            entry_slot_id=decision.get("entry_slot_id"),
            entry_slot_available=decision.get("entry_slot_available"),
            planned_exit=str(decision.get("planned_exit") or ""),
            maturing_slots_count=len(maturing_slots) if isinstance(maturing_slots, list) else 0,
            needs_review_files=needs_review,
            witness=witness,
            candidates=tuple(candidates),
            settlement_date=settlement_date,
            netting_rows=netting_rows,
            regime_light=regime_light,
        )

    def _list_needs_review(self) -> tuple[str, ...]:
        audit_dir = self._prospective_dir / "audit"
        if not audit_dir.is_dir():
            return ()
        files = sorted(p.name for p in audit_dir.iterdir() if p.is_file() and "NEEDS_REVIEW" in p.name)
        return tuple(files)

    def _read_latest_witness(self) -> A0WitnessStatusDTO:
        if not self._witness_dir.is_dir():
            return A0WitnessStatusDTO(status="UNOBSERVED", note="尚未建立見證收據目錄。")
        files = sorted(self._witness_dir.glob("witness_*.json"))
        if not files:
            return A0WitnessStatusDTO(status="UNOBSERVED", note="尚無 GitHub 見證收據。")
        latest_pushed: dict[str, Any] | None = None
        latest_any: dict[str, Any] = {}
        for f in reversed(files):
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not latest_any:
                latest_any = data
            if data.get("status") == "PUSHED_AND_READ_BACK":
                latest_pushed = data
                break
        target = latest_pushed or latest_any
        if not target:
            return A0WitnessStatusDTO(status="DEGRADED", note="見證收據解析失敗。")
        new_decisions = target.get("new_decisions") or []
        before_cutoff: bool | None = None
        if isinstance(new_decisions, list) and new_decisions:
            val = new_decisions[-1].get("externally_witnessed_before_cutoff")
            if isinstance(val, bool):
                before_cutoff = val
        return A0WitnessStatusDTO(
            status=str(target.get("status") or "UNKNOWN"),
            repo=str(target.get("repo") or ""),
            commit_sha=str(target.get("commit_sha") or ""),
            github_server_readback_at=str(target.get("github_server_readback_at") or ""),
            externally_witnessed_before_cutoff=before_cutoff,
            note=str(latest_any.get("status") or ""),
        )

    def _read_latest_settlement(self) -> tuple[str, tuple[A0SlotNettingRowDTO, ...]]:
        settlement_files = sorted(self._prospective_dir.glob("settlement_*.json"))
        if not settlement_files:
            return "", ()
        latest = settlement_files[-1]
        try:
            payload = json.loads(latest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return latest.stem.replace("settlement_", ""), ()
        s_date = str(payload.get("execution_date") or payload.get("settlement_date") or latest.stem.replace("settlement_", ""))
        raw_netting = payload.get("netting") or payload.get("cross_slot_netting") or []
        rows: list[A0SlotNettingRowDTO] = []
        if isinstance(raw_netting, list):
            for item in raw_netting:
                if not isinstance(item, dict):
                    continue
                legs = item.get("legs")
                legs_summary = item.get("legs_summary")
                slot_legs = str(legs_summary) if legs_summary is not None else str(len(legs) if isinstance(legs, list) else 0)
                rows.append(
                    A0SlotNettingRowDTO(
                        symbol=str(item.get("symbol") or ""),
                        net_shares=str(item.get("net_shares") or "0"),
                        net_amount_twd=_format_decimal_bp(item.get("net_amount_twd"), 0),
                        action=str(item.get("action") or item.get("side") or ""),
                        slot_legs=slot_legs,
                    )
                )
        return s_date, tuple(rows)

    def _read_latest_regime_light(self) -> A0RegimeLightDTO:
        if not self._us_clock_dir.is_dir():
            return A0RegimeLightDTO()
        files = sorted(self._us_clock_dir.glob("us_clock_*.json"))
        if not files:
            return A0RegimeLightDTO()
        latest = files[-1]
        try:
            payload = json.loads(latest.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return A0RegimeLightDTO(status="DEGRADED")
        indices = payload.get("indices") if isinstance(payload.get("indices"), dict) else {}

        def _fmt_idx(sym: str) -> str:
            info = indices.get(sym)
            if not isinstance(info, dict):
                return "—"
            if info.get("status") != "OK":
                return str(info.get("status") or "GAP")
            return f"20d {info.get('return_20d_bp', '—')} bp | 波動 {info.get('vol_20d_ann_pct', '—')}%"

        return A0RegimeLightDTO(
            status="READY",
            execution_date=str(payload.get("execution_date") or ""),
            bridge_state=str(payload.get("bridge_state") or "UNKNOWN"),
            advisory_regime=str(payload.get("advisory_regime") or "Unknown"),
            advisory_note=str(payload.get("advisory_note") or "僅供人工判讀參考，不自動縮放或調整 A0 倉位。"),
            sox_summary=_fmt_idx("^SOX"),
            ixic_summary=_fmt_idx("^IXIC"),
            gspc_summary=_fmt_idx("^GSPC"),
        )
