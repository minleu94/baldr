"""隔離組裝前向決策與後到結算證據，供正式 producer 接線驗證。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TypedDict, Unpack, cast

from data_module.prospective_formal_clock import TAIPEI_TIMEZONE, payload_hash
from data_module.prospective_formal_clock_activation import (
    ProspectiveClockActivation,
    validate_daily_capture_activation_record,
)
from data_module.prospective_shadow_maturity import (
    SHADOW_MATURITY_HORIZONS,
    ProspectiveShadowMaturityError,
    build_prospective_shadow_observation,
    validate_prospective_shadow_observation,
)


class _SettlementInputs(TypedDict):
    trading_days: Sequence[date]
    horizon: int
    outcome_day: date
    matured_at: datetime
    now: datetime
    realized_return_bp: int
    rebalance_worthwhile: bool
    outcome_source: bytes


class IsolatedShadowObservationStore:
    """每個 activation／日期保存一次決策，各 horizon 保存一次結算。"""

    def __init__(self, sandbox_root: Path) -> None:
        self.root = sandbox_root.resolve(strict=True) / "isolated_shadow_observations"

    def capture_decision(
        self,
        *,
        activation: ProspectiveClockActivation,
        decision: datetime,
        now: datetime,
        trading_days: Sequence[date],
        input_state_date: date,
        artifacts: Mapping[str, bytes],
    ) -> Path:
        record = stage_shadow_decision(
            activation=activation,
            decision=decision,
            now=now,
            trading_days=trading_days,
            input_state_date=input_state_date,
            artifacts=artifacts,
        )
        day = decision.astimezone(TAIPEI_TIMEZONE).date()
        return self._publish(self._day_directory(activation, day) / "decision.json", record)

    def capture_bound_decision(
        self,
        *,
        activation: ProspectiveClockActivation,
        daily_start: Mapping[str, object],
        expected_artifact_hashes: Mapping[str, str],
        source_input_available_at: Mapping[str, datetime],
        derived_evidence: Mapping[str, object] | None = None,
        artifacts: Mapping[str, bytes],
        now: datetime,
        trading_days: Sequence[date],
        input_state_date: date,
    ) -> Path:
        """隔離保存，依上游已核實的雜湊及各產物所用最晚輸入時鐘檢查。"""
        validate_daily_capture_activation_record(daily_start, activation=activation, now=now)
        if set(artifacts) != set(_DECISION_ARTIFACTS) or (
            {key: _file_hash(value) for key, value in artifacts.items()} != expected_artifact_hashes
        ):
            raise ProspectiveShadowMaturityError("artifact bytes do not match verified source hashes")
        decision = datetime.fromisoformat(str(daily_start["decision_timestamp"]))
        if set(source_input_available_at) != set(_DECISION_ARTIFACTS) or any(
            not isinstance(stamp, datetime) or stamp.utcoffset() is None or stamp > decision
            for stamp in source_input_available_at.values()
        ):
            raise ProspectiveShadowMaturityError("source inputs must be available at decision time")
        record = stage_shadow_decision(
            activation=activation,
            decision=decision,
            now=now,
            trading_days=trading_days,
            input_state_date=input_state_date,
            artifacts=artifacts,
        )
        binding = {
            "daily_start_record_hash": daily_start["record_hash"],
            "observation_hash": cast(Mapping[str, object], record["staged_observation"])["observation_hash"],
            "source_input_available_at": {
                key: stamp.astimezone(TAIPEI_TIMEZONE).isoformat()
                for key, stamp in source_input_available_at.items()
            },
        }
        record["source_binding"] = {**binding, "binding_hash": payload_hash(binding)}
        if derived_evidence is not None:
            if set(derived_evidence) != {"inference_artifact_hash", "source_lineage_hash"} or any(
                payload_hash(value) != expected_artifact_hashes[key]
                for key, value in derived_evidence.items()
            ):
                raise ProspectiveShadowMaturityError("derived evidence differs from decision")
            record["derived_evidence"] = dict(derived_evidence)
        return self._publish(
            self._day_directory(activation, decision.astimezone(TAIPEI_TIMEZONE).date()) / "decision.json",
            record,
        )

    def capture_settlement(
        self,
        *,
        activation: ProspectiveClockActivation,
        capture_day: date,
        decision_hash: str,
        **inputs: Unpack[_SettlementInputs],
    ) -> Path:
        record = self._settlement_record(
            activation, capture_day, decision_hash, inputs
        )
        directory = self._day_directory(activation, capture_day)
        return self._publish(directory / f"settlement-h{inputs['horizon']}.json", record)

    def verify_settlement(
        self,
        *,
        activation: ProspectiveClockActivation,
        capture_day: date,
        decision_hash: str,
        **inputs: Unpack[_SettlementInputs],
    ) -> Path:
        """以獨立提供的結算來源與欄位重建收據，再比對已保存的原件。"""
        expected = self._settlement_record(
            activation, capture_day, decision_hash, inputs
        )
        directory = self._day_directory(activation, capture_day)
        path = directory / f"settlement-h{inputs['horizon']}.json"
        self._check_path(path)
        if path.read_bytes() != self._encode(expected):
            raise ProspectiveShadowMaturityError("stored settlement differs from verified inputs")
        return path

    def _settlement_record(
        self,
        activation: ProspectiveClockActivation,
        capture_day: date,
        decision_hash: str,
        inputs: _SettlementInputs,
    ) -> dict[str, object]:
        decision_path = self._day_directory(activation, capture_day) / "decision.json"
        self._check_path(decision_path)
        decision = json.loads(decision_path.read_bytes())
        observation = decision.get("staged_observation") if isinstance(decision, dict) else None
        if (
            not isinstance(observation, dict)
            or observation.get("capture_date") != capture_day.isoformat()
        ):
            raise ProspectiveShadowMaturityError("stored staged decision is invalid")
        return stage_shadow_settlement(
            activation=activation, staged_decision=decision, decision_hash=decision_hash, **inputs
        )

    def _day_directory(self, activation: ProspectiveClockActivation, day: date) -> Path:
        # 檔名不直接使用外部 clock ID，避免不合法字元及路徑跳脫。
        namespace = sha256(activation.activation_manifest_hash.encode("ascii")).hexdigest()
        return self.root / namespace / day.isoformat()

    def _check_path(self, path: Path) -> None:
        if path.resolve() != path or not path.is_relative_to(self.root):
            raise ProspectiveShadowMaturityError("isolated store path is invalid")

    def _publish(self, path: Path, record: Mapping[str, object]) -> Path:
        self._check_path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = self._encode(record)
        temporary_path: Path | None = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary_path = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            # 完整寫入之後才原子發布。已有相同檔名時，link 不會覆寫。
            os.link(temporary_path, path)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        return path

    @staticmethod
    def _encode(record: Mapping[str, object]) -> bytes:
        return json.dumps(record, sort_keys=True, ensure_ascii=False).encode("utf-8") + b"\n"


_DECISION_ARTIFACTS = (
    "pit_publication_hash",
    "rule_snapshot_hash",
    "portfolio_transition_hash",
    "inference_artifact_hash",
    "source_lineage_hash",
)


def _file_hash(content: bytes) -> str:
    if not isinstance(content, bytes) or not content:
        raise ProspectiveShadowMaturityError("artifact bytes are required")
    return f"sha256:{sha256(content).hexdigest()}"


def stage_shadow_decision(
    *,
    activation: ProspectiveClockActivation,
    decision: datetime,
    now: datetime,
    trading_days: Sequence[date],
    input_state_date: date,
    artifacts: Mapping[str, bytes],
) -> dict[str, object]:
    """只在決策當日組裝待保存證據，拒絕用歷史輸入補捉決策。"""
    if decision.utcoffset() is None or now.utcoffset() is None:
        raise ProspectiveShadowMaturityError("timezone-aware timestamps required")
    day = decision.astimezone(TAIPEI_TIMEZONE).date()
    if day != now.astimezone(TAIPEI_TIMEZONE).date():
        raise ProspectiveShadowMaturityError("decision must be captured on the same day")
    days = list(trading_days)
    if days != sorted(set(days)) or day not in days or days.index(day) == 0:
        raise ProspectiveShadowMaturityError("ordered calendar and previous session required")
    if set(artifacts) != set(_DECISION_ARTIFACTS):
        raise ProspectiveShadowMaturityError("decision artifact set is invalid")
    hashes = {key: _file_hash(artifacts[key]) for key in _DECISION_ARTIFACTS}
    observation = build_prospective_shadow_observation(
        activation=activation,
        capture_date=day.isoformat(),
        decision_timestamp=decision.isoformat(),
        previous_trading_day=days[days.index(day) - 1].isoformat(),
        input_state_date=input_state_date.isoformat(),
        pit_publication_hash=hashes["pit_publication_hash"],
        rule_snapshot_hash=hashes["rule_snapshot_hash"],
        portfolio_transition_hash=hashes["portfolio_transition_hash"],
        inference_artifact_hash=hashes["inference_artifact_hash"],
        source_lineage_hash=hashes["source_lineage_hash"],
        outcome_rows=[],
        now=now,
    )
    return {"phase": "decision", "formal_credit": False, "staged_observation": observation}


def stage_shadow_settlement(
    *,
    activation: ProspectiveClockActivation,
    staged_decision: Mapping[str, object],
    decision_hash: str,
    trading_days: Sequence[date],
    horizon: int,
    outcome_day: date,
    matured_at: datetime,
    now: datetime,
    realized_return_bp: int,
    rebalance_worthwhile: bool,
    outcome_source: bytes,
) -> dict[str, object]:
    """依 T+1 進場再持有 H 個交易日核對結算，保留原始決策證據。"""
    observation = staged_decision.get("staged_observation")
    earliest_settlement = datetime.combine(outcome_day, time(9), TAIPEI_TIMEZONE)
    if (
        staged_decision.get("phase") != "decision"
        or staged_decision.get("formal_credit") is not False
        or not isinstance(observation, Mapping)
        or observation.get("observation_hash") != decision_hash
        or observation.get("outcome_rows") != []
    ):
        raise ProspectiveShadowMaturityError("matching original staged decision is required")
    capture_day, _ = validate_prospective_shadow_observation(
        observation, activation=activation, now=now
    )
    if "source_binding" in staged_decision:
        if "derived_evidence" in staged_decision:
            evidence = staged_decision["derived_evidence"]
            if not isinstance(evidence, Mapping) or set(evidence) != {
                "inference_artifact_hash", "source_lineage_hash"
            } or any(payload_hash(value) != observation[key] for key, value in evidence.items()):
                raise ProspectiveShadowMaturityError("stored derived evidence mismatch")
        binding = staged_decision["source_binding"]
        if not isinstance(binding, Mapping) or binding.get("observation_hash") != decision_hash:
            raise ProspectiveShadowMaturityError("stored source binding differs from decision")
        body = {key: value for key, value in binding.items() if key != "binding_hash"}
        if binding.get("binding_hash") != payload_hash(body):
            raise ProspectiveShadowMaturityError("stored source binding hash mismatch")
    days = list(trading_days)
    if (
        days != sorted(set(days))
        or capture_day not in days
        or outcome_day not in days
        or days.index(capture_day) == 0
        or observation["previous_trading_day"] != days[days.index(capture_day) - 1].isoformat()
    ):
        raise ProspectiveShadowMaturityError("ordered calendar must cover decision and outcome")
    if (
        type(horizon) is not int
        or horizon not in SHADOW_MATURITY_HORIZONS
        or days.index(outcome_day) - days.index(capture_day) < horizon + 1
        or matured_at.utcoffset() is None
        or matured_at < earliest_settlement
        or matured_at > now
    ):
        raise ProspectiveShadowMaturityError("outcome must satisfy the trading-day maturity boundary")
    if type(realized_return_bp) is not int or type(rebalance_worthwhile) is not bool:
        raise ProspectiveShadowMaturityError("outcome value types are invalid")
    return {
        "phase": "settlement",
        "formal_credit": False,
        "decision_hash": decision_hash,
        "settlement_id": f"{decision_hash}:h{horizon}",
        "outcome_rows": [{
            "horizon_trading_days": horizon,
            "outcome_date": outcome_day.isoformat(),
            "matured_at": matured_at.astimezone(TAIPEI_TIMEZONE).isoformat(),
            "realized_return_bp": realized_return_bp,
            "rebalance_worthwhile": rebalance_worthwhile,
            "outcome_source_hash": _file_hash(outcome_source),
        }],
    }
