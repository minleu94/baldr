"""以當時可驗日曆規劃盤後研究的下一交易日；不宣稱成交。"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping

from data_module.market_session_policy import TAIPEI, resolve_project_market_session_boundary
from data_module.official_trading_calendar import CalendarObservationClock
from data_module.research_post_close_2100_t1 import (
    BANK_WARNINGS,
    SOURCE_POLICY as RESEARCH_POST_CLOSE_POLICY,
    cutoff_at as research_cutoff_at,
    policy_fields as research_policy_fields,
    require_after_cutoff as require_research_after_cutoff,
)

_SHA = re.compile(r"^sha256:[0-9a-f]{64}$")


def build_after_close_research_entry_plan(
    *, decision_at: datetime, source_date: date, source_available_at: datetime,
    source_evidence_sha256: str, calendar: Any, horizon_days: int = 31,
    source_policy: str | None = None,
) -> dict[str, Any]:
    """規劃單一來源 pin 的 T+1 候選；呼叫方須另行重驗原件與證據。

    日期只是預計交易日，後續須重驗臨時休市、開盤價與成交能力；
    單次來源或這份計畫都不授予完整 cohort、歷史 PIT 或訓練資格。
    """
    for clock in (decision_at, source_available_at):
        if not isinstance(clock, datetime) or clock.tzinfo is None or clock.utcoffset() is None:
            raise ValueError("決策與來源取得時間須帶時區")
    if type(source_date) is not date:
        raise TypeError("來源日期須為 date")
    if type(source_evidence_sha256) is not str or _SHA.fullmatch(source_evidence_sha256) is None:
        raise ValueError("來源證據 SHA-256 格式不合法")
    if type(horizon_days) is not int or not 1 <= horizon_days <= 31:
        raise ValueError("搜尋上限須介於1與31日")
    decision = decision_at.astimezone(TAIPEI)
    mode_fields = research_policy_fields(
        source_policy,
        decision_date=decision.date() if source_policy is not None else None,
    )
    availability_cutoff = (
        research_cutoff_at(decision.date())
        if source_policy == RESEARCH_POST_CLOSE_POLICY
        else decision_at
    )
    boundary = resolve_project_market_session_boundary(decision_at)
    if decision_at.astimezone(timezone.utc) > datetime.now(timezone.utc):
        raise ValueError("決策時間不可晚於現在")
    base: dict[str, Any] = {
        "schema_version": "after-close-research-entry-plan.v1",
        "decision_at": decision.isoformat(), "source_date": source_date.isoformat(),
        "source_available_at": source_available_at.isoformat(),
        "source_evidence_sha256": source_evidence_sha256,
        "source_evidence_independently_verified": False,
        "research_only": True, "historical_pit_eligible": False,
        "formal_training_allowed": False, "order_created": False,
        "execution_status": "unknown", "entry_price": None,
        **(
            {
                "entry_basis": "next_official_session_open",
                "return_basis": "same_session_open_to_close_gross",
            }
            if source_policy == RESEARCH_POST_CLOSE_POLICY
            else {}
        ),
        **mode_fields,
        **(
            {
                "source_availability_cutoff_at": availability_cutoff.isoformat(),
                "gross_return_no_cost": True,
                "warnings": list(BANK_WARNINGS),
            }
            if source_policy == RESEARCH_POST_CLOSE_POLICY
            else {}
        ),
    }

    def pending(reason: str) -> dict[str, Any]:
        return {**base, "status": "pending", "reason": reason, "planned_entry_date": None}

    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        try:
            require_research_after_cutoff(decision_at, decision.date())
        except ValueError:
            return pending("research_post_close_2100_t1_cutoff_not_reached")
    if boundary.calendar_end_date != decision.date():
        return pending("before_taipei_2020_cutoff")
    if source_available_at.astimezone(timezone.utc) > availability_cutoff.astimezone(timezone.utc):
        return pending("source_not_available_at_decision")
    if source_available_at.astimezone(TAIPEI) < datetime.combine(source_date, time(13, 30), TAIPEI):
        return pending("daily_source_availability_precedes_session_close")
    if source_date > boundary.calendar_end_date:
        return pending("source_date_after_cutoff")

    try:
        with calendar.read_operation(
            observation_clock=CalendarObservationClock.historical_as_of(decision_at),
            allow_online_probe=False,
        ) as operation:
            latest = operation.get_recent_official_trading_days(
                boundary.calendar_end_date, 1, include_reference=True,
            )
            if len(latest) != 1 or latest[0].get("is_trading_day") is not True:
                return pending("latest_official_session_unproven")
            if str(latest[0].get("date_str") or "") != source_date.isoformat():
                return pending("source_not_latest_official_session")
            checked: list[dict[str, Any]] = []
            for offset in range(1, horizon_days + 1):
                candidate = decision.date() + timedelta(days=offset)
                is_open, reason = operation.is_official_trading_day(candidate)
                evidence = operation.evidence_for(candidate)
                checked.append({"date": candidate.isoformat(), "is_trading_day": is_open,
                                "reason_code": reason, "evidence": evidence})
                if is_open is None:
                    return {**pending("next_official_session_unproven"), "checked_sessions": checked}
                if is_open is True:
                    return {
                        **base, "status": "planned", "reason": "await_next_session_and_execution_evidence",
                        "planned_entry_date": candidate.isoformat(),
                        "planned_entry_open_at": datetime.combine(candidate, time(9, 0), TAIPEI).isoformat(),
                        "checked_sessions": checked,
                        "calendar_revalidation_required": True,
                        "fill_observation_required": True,
                    }
            return {**pending("next_official_session_not_found"), "checked_sessions": checked}
    except (OSError, RuntimeError, TypeError, ValueError) as exc:
        return {**pending("official_calendar_unavailable"), "diagnostic": type(exc).__name__}


def plan_from_observed_taiex_capture(
    *, decision_at: datetime, source_date: date, data_root: Path,
    manifest_path: Path, expected_manifest_sha256: str, calendar: Any,
    source_policy: str | None = None,
) -> dict[str, Any]:
    """重驗指定大盤原件後規劃；不代表推薦或其他來源曾消費該原件。"""
    from data_module.taiex_market_index_publication import read_observed_taiex_capture

    observed = read_observed_taiex_capture(
        data_root=data_root, manifest_path=manifest_path,
        manifest_sha256=expected_manifest_sha256,
        source_date=source_date.isoformat(), decision_at=decision_at,
    )
    result = build_after_close_research_entry_plan(
        decision_at=decision_at, source_date=source_date,
        source_available_at=datetime.fromisoformat(observed.first_observed_at),
        source_evidence_sha256="sha256:" + observed.manifest_sha256,
        calendar=calendar,
        source_policy=source_policy,
    )
    return {
        **result,
        "source_evidence_independently_verified": True,
        "source_evidence_type": "pinned_observed_taiex_manifest",
        "source_manifest_path": str(manifest_path.resolve()),
        "verified_scope": "one_taiex_observation_only",
        "recommendation_source_consumption_proven": False,
    }


def plan_from_latest_quick_bundle(
    *, decision_at: datetime, source_date: date, output_root: Path,
    data_root: Path, database_path: Path, calendar: Any,
    source_policy: str | None = None,
) -> dict[str, Any]:
    """只以決策前完成、同日期三來源齊備的 Quick bundle 建立 T+1 計畫。"""
    from data_module.daily_price_source_bundle import load_daily_price_source_bundle

    decision_date = decision_at.astimezone(TAIPEI).date()
    mode_fields = research_policy_fields(
        source_policy, decision_date=decision_date if source_policy else None
    )
    mode_receipt_fields = (
        {
            "source_availability_cutoff_at": research_cutoff_at(decision_date).isoformat(),
            "gross_return_no_cost": True,
            "warnings": list(BANK_WARNINGS),
        }
        if source_policy == RESEARCH_POST_CLOSE_POLICY
        else {}
    )

    def pending(reason: str) -> dict[str, Any]:
        return {
            "status": "pending", "reason": reason,
            "research_only": True, "historical_pit_eligible": False,
            "formal_training_allowed": False, "order_created": False,
            **mode_fields, **mode_receipt_fields,
        }

    loaded = load_daily_price_source_bundle(
        output_root=output_root, data_root=data_root, database_path=database_path,
    )
    if loaded.get("status") != "captured":
        return pending(str(loaded.get("reason_code") or "quick_bundle_unavailable"))
    bundle = loaded.get("bundle")
    descriptors = loaded.get("descriptors")
    reference = loaded.get("reference")
    if (not isinstance(bundle, Mapping) or not isinstance(descriptors, Mapping)
            or not isinstance(reference, Mapping)):
        return pending("quick_bundle_identity_missing")
    required = {"twse.mi_index.daily_price", "tpex.daily_close_quotes", "twse.taiex.market_index"}
    completed = datetime.fromisoformat(str(bundle.get("completed_at") or "").replace("Z", "+00:00"))
    latest_allowed_at = (
        research_cutoff_at(decision_at.astimezone(TAIPEI).date())
        if source_policy == RESEARCH_POST_CLOSE_POLICY
        else decision_at
    )
    if (
        set(descriptors) != required
        or loaded.get("latest_common_source_date") != source_date.strftime("%Y%m%d")
        or bundle.get("quick_execution_passed") is not True
        or completed.tzinfo is None or completed.utcoffset() is None
        or completed.astimezone(timezone.utc) > latest_allowed_at.astimezone(timezone.utc)
    ):
        return pending("quick_bundle_not_same_day_complete_before_decision")
    index_descriptor = descriptors.get("twse.taiex.market_index")
    if not isinstance(index_descriptor, Mapping):
        return pending("same_day_taiex_capture_not_attested")
    from data_module.taiex_market_index_publication import read_taiex_market_index_evidence

    index_evidence = read_taiex_market_index_evidence(
        output_root=output_root, data_root=data_root, database_path=database_path,
        descriptor=index_descriptor, source_date=source_date.isoformat(),
    )
    if index_evidence.status != "attested" or index_evidence.row is None:
        return pending("same_day_taiex_capture_not_attested")
    sidecar_relative = str(index_descriptor.get("relative_path") or "")
    try:
        from data_module.daily_price_source_bundle import _relative_file

        _safe_relative, raw = _relative_file(output_root.resolve(strict=True), sidecar_relative, 32 * 1024 * 1024)
        if hashlib.sha256(raw).hexdigest() != str(index_descriptor.get("sha256")):
            raise ValueError("TAIEX sidecar hash mismatch")
        sidecar_payload = json.loads(raw.decode("utf-8"))
        captures = sidecar_payload.get("captures") if isinstance(sidecar_payload, Mapping) else None
        matches = [item for item in captures if isinstance(item, Mapping)
                   and item.get("source_date") == source_date.strftime("%Y%m%d")] if isinstance(captures, list) else []
        if len(matches) != 1:
            raise ValueError("same-day TAIEX capture is missing or ambiguous")
        capture = matches[0]
        manifest_path = data_root / str(capture["manifest_path"])
        manifest_sha = str(capture["manifest_sha256"])
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return pending(f"same_day_taiex_manifest_unavailable:{type(exc).__name__}")
    result = plan_from_observed_taiex_capture(
        decision_at=decision_at, source_date=source_date, data_root=data_root,
        manifest_path=manifest_path, expected_manifest_sha256=manifest_sha, calendar=calendar,
        source_policy=source_policy,
    )
    return {
        **result,
        "quick_run_id": bundle.get("quick_run_id"),
        "quick_bundle_reference": dict(reference),
        "quick_bundle_completed_at": completed.isoformat(),
        "quick_bundle_source_families": sorted(required),
        "entry_basis": "next_official_session_open",
        "return_basis": "next_session_open_to_close_gross",
        **mode_fields,
        **mode_receipt_fields,
    }


def consume_after_close_entry_plan(
    *, plan: Mapping[str, Any], output_root: Path, data_root: Path,
    database_path: Path, evaluation_at: datetime,
    source_policy: str | None = None,
    bundle_descriptor: Mapping[str, object] | None = None,
) -> dict[str, Any]:
    """以 T+1 Quick 原件核驗開盤入場、當日收盤報酬；不計成本或成交。"""
    if evaluation_at.tzinfo is None or evaluation_at.utcoffset() is None:
        raise ValueError("evaluation_at must contain a timezone")
    if plan.get("status") != "planned" or plan.get("order_created") is not False:
        raise ValueError("after-close plan is not eligible for research consumption")
    decision = datetime.fromisoformat(str(plan.get("decision_at") or ""))
    if decision.tzinfo is None or decision.utcoffset() is None:
        raise ValueError("after-close plan decision_at must contain a timezone")
    decision_date = decision.astimezone(TAIPEI).date()
    mode_fields = research_policy_fields(
        source_policy, decision_date=decision_date if source_policy else None
    )
    if source_policy == RESEARCH_POST_CLOSE_POLICY:
        require_research_after_cutoff(decision, decision_date)
    mode_receipt_fields = (
        {"gross_return_no_cost": True, "warnings": list(BANK_WARNINGS)}
        if source_policy == RESEARCH_POST_CLOSE_POLICY
        else {}
    )
    if source_policy == RESEARCH_POST_CLOSE_POLICY and (
        plan.get("source_policy") != RESEARCH_POST_CLOSE_POLICY
        or plan.get("formal_pit") is not False
        or plan.get("promotion_eligible") is not False
        or plan.get("gross_return_no_cost") is not True
    ):
        raise ValueError("after-close plan does not match the isolated research policy")
    entry_date = date.fromisoformat(str(plan.get("planned_entry_date") or ""))
    if entry_date <= decision_date:
        raise ValueError("after-close plan dates are invalid")
    if source_policy == RESEARCH_POST_CLOSE_POLICY and (
        plan.get("entry_basis") != "next_official_session_open"
        or plan.get("planned_entry_open_at")
        != datetime.combine(entry_date, time(9, 0), TAIPEI).isoformat()
    ):
        raise ValueError("after-close plan does not bind the T+1 session open")
    symbols = plan.get("symbols")
    if not isinstance(symbols, list) or not symbols or symbols != sorted(set(str(item) for item in symbols)):
        raise ValueError("after-close plan symbol cohort is invalid")

    def pending(reason: str) -> dict[str, Any]:
        return {
            "status": "pending", "reason": reason,
            "research_only": True, "historical_pit_eligible": False,
            "formal_training_allowed": False, "order_created": False,
            **mode_fields, **mode_receipt_fields,
        }

    from data_module.daily_price_source_bundle import load_daily_price_source_bundle

    bundle_options: dict[str, Any] = {
        "output_root": output_root, "data_root": data_root, "database_path": database_path,
    }
    if bundle_descriptor is not None:
        bundle_options["descriptor"] = bundle_descriptor
    loaded = load_daily_price_source_bundle(**bundle_options)
    if loaded.get("status") != "captured" or loaded.get("latest_common_source_date") != entry_date.strftime("%Y%m%d"):
        return pending("next_session_quick_bundle_not_ready")
    bundle = loaded.get("bundle")
    reference = loaded.get("reference")
    if (not isinstance(bundle, Mapping) or bundle.get("quick_execution_passed") is not True
            or not isinstance(reference, Mapping)):
        return pending("next_session_quick_bundle_identity_missing")
    completed = datetime.fromisoformat(str(bundle.get("completed_at") or "").replace("Z", "+00:00"))
    if completed.tzinfo is None or completed.utcoffset() is None or completed > evaluation_at:
        return pending("next_session_bundle_not_yet_observed")
    descriptors = loaded.get("descriptors")
    rows_by_source = loaded.get("publication_rows_by_source")
    required_sources = {"twse.mi_index.daily_price", "tpex.daily_close_quotes", "twse.taiex.market_index"}
    if (not isinstance(descriptors, Mapping) or set(descriptors) != required_sources
            or not isinstance(rows_by_source, Mapping)):
        raise ValueError("next-session Quick bundle publication data is invalid")
    codes_by_source: dict[str, set[str]] = {}
    for source_id in ("twse.mi_index.daily_price", "tpex.daily_close_quotes"):
        rows = rows_by_source.get(source_id)
        if not isinstance(rows, list):
            raise ValueError("next-session two-market publication is missing")
        codes_by_source[source_id] = {
            str(row.get("stock_code")) for row in rows
            if isinstance(row, Mapping)
            and str(row.get("source_date", "")).replace("-", "").replace("/", "") == entry_date.strftime("%Y%m%d")
        }
    if (codes_by_source["twse.mi_index.daily_price"] & codes_by_source["tpex.daily_close_quotes"]
            or not set(symbols) <= set.union(*codes_by_source.values())):
        raise ValueError("next-session source publication does not cover the frozen cohort")
    compact = entry_date.strftime("%Y%m%d")
    iso = entry_date.isoformat()
    marks = ",".join("?" for _ in symbols)
    with sqlite3.connect(database_path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=10) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        fetched = [dict(row) for row in connection.execute(
            f'SELECT * FROM daily_prices WHERE "日期" IN (?, ?) '
            f'AND "證券代號" IN ({marks}) ORDER BY "證券代號"',
            (compact, iso, *symbols),
        ).fetchall()]
    by_symbol = {str(row.get("證券代號", "")).strip(): row for row in fetched}
    if len(by_symbol) != len(fetched) or set(by_symbol) != set(symbols):
        raise ValueError("next-session stock rows are missing or ambiguous")
    from data_module.twse_daily_price_publication import verify_fetched_daily_price_rows as verify_twse
    from data_module.tpex_daily_price_publication import verify_fetched_daily_price_rows as verify_tpex

    stock_proofs: dict[str, Mapping[str, Any]] = {}
    for source_id, verifier in (
        ("twse.mi_index.daily_price", verify_twse),
        ("tpex.daily_close_quotes", verify_tpex),
    ):
        selected = [by_symbol[symbol] for symbol in symbols if symbol in codes_by_source[source_id]]
        results = verifier(output_root=output_root, data_root=data_root, database_path=database_path,
                           descriptor=descriptors.get(source_id), fetched_rows=selected)
        for row, proof in zip(selected, results, strict=True):
            if proof.get("status") != "source_identity_bound":
                raise ValueError(f"next-session {source_id} row source binding failed")
            stock_proofs[str(row.get("證券代號"))] = proof
    index_descriptor = descriptors.get("twse.taiex.market_index")
    from data_module.taiex_market_index_publication import read_taiex_market_index_evidence

    index = read_taiex_market_index_evidence(output_root=output_root, data_root=data_root,
        database_path=database_path, descriptor=index_descriptor, source_date=iso)
    if index.status != "attested" or index.row is None or index.row.opening <= 0 or index.row.close <= 0:
        raise ValueError("next-session TAIEX open/close evidence is unavailable")
    returns: list[dict[str, Any]] = []
    for symbol in symbols:
        row = by_symbol[symbol]
        try:
            opening = Decimal(str(row.get("開盤價")))
            close = Decimal(str(row.get("收盤價")))
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise ValueError(f"next-session OHLC invalid for {symbol}") from exc
        if not opening.is_finite() or not close.is_finite() or opening <= 0 or close <= 0:
            raise ValueError(f"next-session OHLC unavailable for {symbol}")
        returns.append({
            "symbol": symbol, "entry_date": iso,
            "entry_open_twd": str(opening), "same_session_close_twd": str(close),
            "gross_return_bp": int(((close / opening - Decimal(1)) * Decimal(10_000)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)),
            "source_row_proof": dict(stock_proofs[symbol]),
        })
    benchmark_return = int(((index.row.close / index.row.opening - Decimal(1)) * Decimal(10_000)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
    return {
        "schema_version": "after-close-next-session-entry-outcome.v1",
        "status": "observed", "reason": "next_session_open_to_close_gross_return_verified",
        "plan_decision_at": decision.isoformat(), "plan_source_evidence_sha256": plan.get("source_evidence_sha256"),
        "entry_date": iso, "entry_basis": "official_daily_open",
        "return_basis": "same_session_open_to_close_gross", "symbols": returns,
        "benchmark": {"symbol": "TAIEX", "entry_open": str(index.row.opening),
                      "same_session_close": str(index.row.close),
                      "gross_return_bp": benchmark_return,
                      "source_observed_at": index.row.first_observed_at},
        "quick_run_id": bundle.get("quick_run_id"), "quick_bundle_reference": dict(reference),
        "source_observed_at": completed.isoformat(), "research_only": True,
        "historical_pit_eligible": False, "formal_training_allowed": False,
        "execution_status": "unknown", "order_created": False,
        **mode_fields,
        **mode_receipt_fields,
    }

