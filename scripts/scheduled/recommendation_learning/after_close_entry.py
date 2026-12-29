"""收盤後研究計畫與下一交易日開盤結果的排程協作。"""

from __future__ import annotations
from dataclasses import dataclass
from datetime import date, datetime, time
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Mapping


@dataclass(frozen=True)
class AfterCloseEntryPorts:
    datetime: Any
    BANK_WARNINGS: Any
    OfficialTradingCalendar: Any
    RESEARCH_POST_CLOSE_POLICY: Any
    TAIPEI: Any
    _is_sha256_text: Any
    _natural_maturity_calendar_paths: Any
    _path_is_plain: Any
    _sha256_file: Any
    _source_contract_hash_payload: Any
    _write_json_once: Any
    require_research_after_cutoff: Any
    research_policy_fields: Any


def _run_after_close_research_entry_lane(
    *, learning_output_root: Path, market_output_root: Path, data_root: Path,
    database_path: Path, source_db: Path, calendar_cache_path: Path | None,
    temporary_closure_path: Path | None, decision_date: date,
    observed_at: datetime, feature_snapshot: Mapping[str, Any],
    source_policy: str | None = None,
    source_binding: Mapping[str, Any] | None = None,
    enable_h20: bool = False,
    ports: AfterCloseEntryPorts,
) -> dict[str, Any]:
    """保存盤後 T+1 計畫，並在次交易日 Quick 證據可用後計算開盤至收盤報酬。"""
    datetime = ports.datetime
    BANK_WARNINGS = ports.BANK_WARNINGS
    OfficialTradingCalendar = ports.OfficialTradingCalendar
    RESEARCH_POST_CLOSE_POLICY = ports.RESEARCH_POST_CLOSE_POLICY
    TAIPEI = ports.TAIPEI
    _is_sha256_text = ports._is_sha256_text
    _natural_maturity_calendar_paths = ports._natural_maturity_calendar_paths
    _path_is_plain = ports._path_is_plain
    _sha256_file = ports._sha256_file
    _source_contract_hash_payload = ports._source_contract_hash_payload
    _write_json_once = ports._write_json_once
    require_research_after_cutoff = ports.require_research_after_cutoff
    research_policy_fields = ports.research_policy_fields

    if type(enable_h20) is not bool:
        raise TypeError("H20 開關必須為布林值")
    if observed_at.tzinfo is None or observed_at.utcoffset() is None:
        return {"status": "pending", "reason": "after_close_observation_clock_invalid"}
    mode_fields = research_policy_fields(
        source_policy, decision_date=decision_date if source_policy else None
    )
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        try:
            require_research_after_cutoff(observed_at, decision_date)
        except ValueError:
            return {
                "status": "pending",
                "reason": "research_post_close_2100_t1_cutoff_not_reached",
                **mode_fields,
            }
    elif observed_at.astimezone(TAIPEI) < datetime.combine(decision_date, time(20, 20), TAIPEI):
        return {"status": "pending", "reason": "after_close_cutoff_not_reached"}
    lane_root = learning_output_root.resolve() / "recommendation_learning"
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        lane_root = lane_root / RESEARCH_POST_CLOSE_POLICY
    plan_root = lane_root / "after_close_research_entry_plans"
    result: dict[str, Any] = {"status": "pending", "reason": "no_after_close_plan_due",
                              "plans_written": [], "outcomes": [], **mode_fields}
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        result.update({"gross_return_no_cost": True, "warnings": list(BANK_WARNINGS)})
    if plan_root.exists():
        if not _path_is_plain(plan_root, directory=True):
            return {"status": "blocked", "reason": "after_close_plan_root_unsafe"}
        plan_files = sorted(plan_root.glob("*.json"), key=lambda item: item.name)
        if len(plan_files) > 512:
            return {"status": "blocked", "reason": "after_close_plan_scan_bound_exceeded"}
        from data_module.after_close_research_entry_plan import consume_after_close_entry_plan
        for plan_path in plan_files:
            if not _path_is_plain(plan_path, directory=False):
                return {"status": "blocked", "reason": "after_close_plan_file_unsafe"}
            try:
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
                if not isinstance(plan, Mapping) or plan.get("schema_version") != "after-close-research-entry-plan.v1":
                    continue
                plan_body = {key: value for key, value in plan.items() if key != "content_sha256"}
                if plan.get("content_sha256") != _source_contract_hash_payload(plan_body):
                    return {"status": "blocked", "reason": "after_close_plan_content_hash_mismatch"}
                if plan.get("planned_entry_date") != decision_date.isoformat():
                    continue
                outcome = consume_after_close_entry_plan(
                    plan=plan, output_root=market_output_root, data_root=data_root,
                    database_path=database_path, evaluation_at=observed_at,
                    source_policy=source_policy,
                )
                if outcome.get("status") == "observed":
                    outcome_body = {
                        **outcome,
                        "plan_path": str(plan_path.resolve()),
                        "plan_sha256": _sha256_file(plan_path),
                    }
                    outcome_body["content_sha256"] = _source_contract_hash_payload(outcome_body)
                    outcome_dir = lane_root / "after_close_research_outcomes"
                    bundle_ref = outcome.get("quick_bundle_reference")
                    bundle_sha = str(bundle_ref.get("sha256", "")) if isinstance(bundle_ref, Mapping) else ""
                    outcome_path = outcome_dir / f"{_sha256_file(plan_path)[7:39]}-{bundle_sha[-16:]}.json"
                    _write_json_once(outcome_path, outcome_body)
                    outcome = {
                        **outcome,
                        "outcome_path": str(outcome_path.resolve()),
                        "outcome_sha256": _sha256_file(outcome_path),
                    }
                result["outcomes"].append({"plan_path": str(plan_path), **outcome})
            except (OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
                result["outcomes"].append({
                    "plan_path": str(plan_path), "status": "blocked",
                    "reason": f"after_close_plan_consumer_failed:{type(exc).__name__}",
                })
    if enable_h20 and (lane_root / "after_close_h20_plans").exists():
        try:
            from scripts.scheduled.recommendation_learning.after_close_h20_lane import process_after_close_h20_lane

            h20_calendar, h20_closure = _natural_maturity_calendar_paths(
                calendar_cache_path=calendar_cache_path,
                temporary_closure_path=temporary_closure_path,
            )
            result["h20"] = process_after_close_h20_lane(
                lane_root=lane_root, market_output_root=market_output_root, data_root=data_root,
                database_path=database_path, calendar_cache_path=h20_calendar,
                temporary_closure_path=h20_closure, evaluation_at=observed_at, ports=ports,
            )
        except (OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
            result["h20"] = {"status": "blocked", "reason": f"h20_lane_failed:{type(exc).__name__}"}
    if (
        feature_snapshot.get("status") == "captured"
        and feature_snapshot.get("decision_date") == decision_date.isoformat()
        and _is_sha256_text(feature_snapshot.get("content_sha256"))
        and isinstance(feature_snapshot.get("symbols"), list)
        and feature_snapshot.get("symbols")
    ):
        calendar_path, closure_path = _natural_maturity_calendar_paths(
            calendar_cache_path=calendar_cache_path,
            temporary_closure_path=temporary_closure_path,
        )
        calendar = OfficialTradingCalendar(
            db_path=source_db, calendar_cache_path=calendar_path,
            temporary_closure_path=closure_path,
        )
        from data_module.after_close_research_entry_plan import plan_from_latest_quick_bundle
        source_session_date = date.fromisoformat(
            str(feature_snapshot.get("cycle_source_date") or decision_date.isoformat())
        )
        plan = plan_from_latest_quick_bundle(
            decision_at=observed_at, source_date=source_session_date,
            output_root=market_output_root, data_root=data_root,
            database_path=database_path, calendar=calendar,
            source_policy=source_policy,
        )
        if plan.get("status") == "planned":
            symbols = sorted({str(item).strip() for item in feature_snapshot["symbols"] if str(item).strip()})
            if not symbols or len(symbols) != len(feature_snapshot["symbols"]):
                return {**result, "status": "blocked", "reason": "after_close_feature_cohort_invalid"}
            plan_body = {
                **plan,
                "symbols": symbols,
                "feature_snapshot_sha256": feature_snapshot["content_sha256"],
                "feature_snapshot_cycle_id": feature_snapshot.get("cycle_id"),
                "decision_at": observed_at.isoformat(),
                "entry_basis": "next_official_session_open",
                "return_basis": "same_session_open_to_close_gross",
                "research_only": True, "historical_pit_eligible": False,
                "formal_training_allowed": False, "order_created": False,
                "g6_raw_run_id": feature_snapshot.get("raw_run_id"),
                "g6_cycle_id": feature_snapshot.get("cycle_id"),
                "g6_cycle_terminal_path": feature_snapshot.get("cycle_terminal_path"),
                "g6_cycle_terminal_sha256": feature_snapshot.get("cycle_terminal_sha256"),
                **mode_fields,
                **(
                    {"gross_return_no_cost": True, "warnings": list(BANK_WARNINGS)}
                    if source_policy == RESEARCH_POST_CLOSE_POLICY
                    else {}
                ),
            }
            plan_digest = _source_contract_hash_payload(plan_body)
            plan_payload = {**plan_body, "content_sha256": plan_digest}
            cycle_token = hashlib.sha256(
                str(feature_snapshot.get("cycle_id") or "").encode("utf-8")
            ).hexdigest()[:20]
            plan_path = plan_root / f"{decision_date.isoformat()}-{cycle_token}-{plan_digest[7:39]}.json"
            _write_json_once(plan_path, plan_payload)
            result["plans_written"].append({
                "path": str(plan_path.resolve()), "sha256": _sha256_file(plan_path),
                "planned_entry_date": plan_payload["planned_entry_date"],
            })
            if enable_h20 and isinstance(source_binding, Mapping):
                try:
                    from app_module.recommendation.after_close_h20_research import prepare_after_close_h20_plan

                    prepared = prepare_after_close_h20_plan(
                        legacy_plan=plan_payload,
                        feature_snapshot=feature_snapshot,
                        source_binding=source_binding,
                    )
                    h20_body = {
                        **{key: value for key, value in prepared.items() if key != "content_sha256"},
                        "legacy_plan_path": str(plan_path.resolve()),
                        "legacy_plan_sha256": _sha256_file(plan_path),
                    }
                    h20_digest = _source_contract_hash_payload(h20_body)
                    h20_payload = {**h20_body, "content_sha256": h20_digest}
                    h20_path = lane_root / "after_close_h20_plans" / f"{decision_date.isoformat()}-{h20_digest[7:]}.json"
                    from scripts.scheduled.recommendation_learning.after_close_h20_lane import write_h20_json_once
                    write_h20_json_once(h20_path, h20_payload, root=lane_root)
                    result["h20_plan"] = {
                        "status": "planned", "path": str(h20_path.resolve()),
                        "sha256": _sha256_file(h20_path),
                    }
                except (OSError, RuntimeError, TypeError, ValueError, sqlite3.Error) as exc:
                    result["h20_plan"] = {
                        "status": "blocked", "reason": f"h20_plan_verification_failed:{type(exc).__name__}",
                    }
    if result["plans_written"]:
        result.update({"status": "planned", "reason": "after_close_t1_plan_saved"})
    elif any(item.get("status") == "observed" for item in result["outcomes"]):
        result.update({"status": "observed", "reason": "after_close_t1_return_observed"})
    elif result["outcomes"]:
        result.update({"status": "pending", "reason": "after_close_t1_outcome_pending"})
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        result["source_policy"] = RESEARCH_POST_CLOSE_POLICY
        result["formal_pit"] = False
        result["promotion_eligible"] = False
        result["gross_return_no_cost"] = True
        result["warnings"] = list(BANK_WARNINGS)
    return result
