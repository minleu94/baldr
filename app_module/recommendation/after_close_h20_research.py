"""次一交易日開盤至第 20 個交易日收盤的唯讀研究計算。"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN
from pathlib import Path
import re
import sqlite3
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from app_module.recommendation.scheduled_snapshot_source_custody import verify_scheduled_snapshot_source_binding_artifacts
from data_module.after_close_research_entry_plan import consume_after_close_entry_plan
from data_module.daily_price_source_bundle import BUNDLE_SCHEMA, load_daily_price_source_bundle
from data_module.natural_maturity_session_resolver import NaturalMaturitySessionResolver
from data_module.recommendation_calibration_source_contract import _hash_payload
from data_module.recommendation_natural_maturity_proof import verify_natural_maturity_session_proof
from data_module.taiex_market_index_publication import read_taiex_market_index_evidence
from data_module.tpex_daily_price_publication import verify_fetched_daily_price_rows as verify_tpex
from data_module.twse_daily_price_publication import verify_fetched_daily_price_rows as verify_twse
from ml_module.recommendation_calibration_evidence import _verify_source_contract_binding

_TAIPEI = ZoneInfo("Asia/Taipei")
_SOURCES = {"twse.mi_index.daily_price", "tpex.daily_close_quotes", "twse.taiex.market_index"}


def _aware(value: Any, name: str) -> datetime:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} 時間格式不合法") from exc
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError(f"{name} 必須包含時區")
    return result.astimezone(timezone.utc)


def _price(value: Any) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("價格不可解析") from exc
    if not result.is_finite() or result <= 0:
        raise ValueError("價格必須為正且有限")
    return result


def _return_bp(opening: Decimal, closing: Decimal) -> int:
    return int(((closing / opening - Decimal(1)) * Decimal(10_000)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def _verified_feature_snapshot(
    *, source_binding: Mapping[str, Any], feature_snapshot: Mapping[str, Any], decision: datetime,
) -> Mapping[str, Any]:
    contract = _verify_source_contract_binding(
        source_binding, require_ready=True,
        expected_contract_file_sha256=str(source_binding.get("contract_file_sha256") or ""),
        capture_day=decision.astimezone(_TAIPEI).date(), capture_at=decision.isoformat(),
        source_binding_verifier=verify_scheduled_snapshot_source_binding_artifacts,
    )
    technical = contract.get("technical")
    verified = technical.get("current_observed_feature_snapshot") if isinstance(technical, Mapping) else None
    if not isinstance(verified, Mapping) or dict(verified) != dict(feature_snapshot):
        raise ValueError("特徵快照與已驗證來源契約不一致")
    return verified


def prepare_after_close_h20_plan(
    *, legacy_plan: Mapping[str, Any], feature_snapshot: Mapping[str, Any], source_binding: Mapping[str, Any],
) -> dict[str, Any]:
    """保留舊計畫，另建立綁定完整 v2 特徵來源的新研究計畫。"""
    if legacy_plan.get("schema_version") != "after-close-research-entry-plan.v1" or legacy_plan.get("status") != "planned":
        raise ValueError("原研究計畫格式或狀態不合法")
    if legacy_plan.get("research_only") is not True or legacy_plan.get("order_created") is not False:
        raise ValueError("原研究計畫資格不合法")
    if legacy_plan.get("content_sha256") != _hash_payload({k: v for k, v in legacy_plan.items() if k != "content_sha256"}):
        raise ValueError("原研究計畫內容雜湊不符")
    decision = _aware(legacy_plan.get("decision_at"), "決策")
    snapshot = _verified_feature_snapshot(source_binding=source_binding, feature_snapshot=feature_snapshot, decision=decision)
    observed = _aware(snapshot.get("observed_at"), "凍結特徵")
    if (
        observed > decision
        or snapshot.get("content_sha256") != legacy_plan.get("feature_snapshot_sha256")
        or snapshot.get("symbols") != legacy_plan.get("symbols")
        or snapshot.get("decision_date") != decision.astimezone(_TAIPEI).date().isoformat()
    ):
        raise ValueError("特徵快照與原研究計畫不一致")
    derived = {k: v for k, v in legacy_plan.items() if k != "content_sha256"}
    derived["feature_snapshot_observed_at"] = snapshot["observed_at"]
    derived["legacy_plan_content_sha256"] = legacy_plan["content_sha256"]
    derived["content_sha256"] = _hash_payload(derived)
    body: dict[str, Any] = {
        "schema_version": "after-close-next-open-h20-plan.v1",
        "plan": derived,
        "feature_snapshot": dict(snapshot),
        "source_binding": dict(source_binding),
        "research_only": True,
        "formal_training_allowed": False,
        "order_created": False,
    }
    return {**body, "content_sha256": _hash_payload(body)}


def build_after_close_h20_research_result(
    *,
    plan: Mapping[str, Any],
    feature_snapshot: Mapping[str, Any],
    source_binding: Mapping[str, Any],
    entry_bundle_descriptor: Mapping[str, object],
    endpoint_bundle_descriptor: Mapping[str, object] | None = None,
    output_root: Path,
    data_root: Path,
    database_path: Path,
    calendar_cache_path: Path,
    temporary_closure_path: Path | None,
    evaluation_at: datetime,
) -> dict[str, Any]:
    """重驗來源後計算毛報酬；不保存、不下單、不可供正式訓練。"""
    if evaluation_at.tzinfo is None or evaluation_at.utcoffset() is None:
        raise ValueError("評估時間必須包含時區")
    evaluation = evaluation_at.astimezone(timezone.utc)
    if evaluation > datetime.now(timezone.utc):
        raise ValueError("評估時間不可在未來")
    if plan.get("schema_version") != "after-close-research-entry-plan.v1" or plan.get("status") != "planned":
        raise ValueError("研究計畫格式或狀態不合法")
    if plan.get("content_sha256") != _hash_payload({k: v for k, v in plan.items() if k != "content_sha256"}):
        raise ValueError("研究計畫內容雜湊不符")
    if plan.get("research_only") is not True or plan.get("order_created") is not False:
        raise ValueError("研究計畫資格不合法")
    symbols = plan.get("symbols")
    if not isinstance(symbols, list) or not symbols or len(symbols) > 512 or any(not isinstance(symbol, str) or not symbol.strip() for symbol in symbols) or symbols != sorted(set(symbols)):
        raise ValueError("研究母體不合法")
    decision = _aware(plan.get("decision_at"), "決策")
    decision_day = decision.astimezone(_TAIPEI).date()
    entry_day = date.fromisoformat(str(plan.get("planned_entry_date") or ""))
    if entry_day <= decision_day or decision >= datetime.combine(entry_day, time(9), _TAIPEI).astimezone(timezone.utc):
        raise ValueError("決策必須先於次日開盤")
    if not isinstance(plan.get("feature_snapshot_sha256"), str) or re.fullmatch(r"sha256:[0-9a-f]{64}", str(plan["feature_snapshot_sha256"])) is None:
        raise ValueError("缺少凍結特徵來源身分")
    if plan.get("entry_basis") != "next_official_session_open":
        raise ValueError("研究計畫進場依據不合法")
    if _aware(plan.get("feature_snapshot_observed_at"), "凍結特徵") > decision:
        raise ValueError("凍結特徵晚於決策")
    if _aware(plan.get("quick_bundle_completed_at"), "決策行情來源") > decision:
        raise ValueError("決策行情來源晚於決策")
    verified_snapshot = _verified_feature_snapshot(source_binding=source_binding, feature_snapshot=feature_snapshot, decision=decision)
    if (
        verified_snapshot.get("content_sha256") != plan.get("feature_snapshot_sha256")
        or verified_snapshot.get("symbols") != symbols
        or verified_snapshot.get("decision_date") != decision_day.isoformat()
        or _aware(verified_snapshot.get("observed_at"), "特徵快照")
        != _aware(plan.get("feature_snapshot_observed_at"), "計畫特徵")
    ):
        raise ValueError("凍結特徵快照與計畫不一致")
    decision_reference = plan.get("quick_bundle_reference")
    if not isinstance(decision_reference, Mapping) or not isinstance(plan.get("quick_run_id"), str):
        raise ValueError("缺少決策行情來源身分")
    decision_bundle = load_daily_price_source_bundle(
        output_root=output_root, data_root=data_root, database_path=database_path,
        descriptor={"status": "captured", "schema_version": BUNDLE_SCHEMA,
                    "quick_run_id": plan["quick_run_id"], "reference": dict(decision_reference)},
    )
    saved_bundle = decision_bundle.get("bundle")
    if (
        decision_bundle.get("status") != "captured"
        or decision_bundle.get("latest_common_source_date") != decision_day.strftime("%Y%m%d")
        or not isinstance(saved_bundle, Mapping)
        or saved_bundle.get("quick_execution_passed") is not True
        or _aware(saved_bundle.get("completed_at"), "決策原始行情") != _aware(plan.get("quick_bundle_completed_at"), "計畫行情")
    ):
        raise ValueError("決策行情來源身分不符")

    resolver = NaturalMaturitySessionResolver(database_path, calendar_cache_path, temporary_closure_path)
    resolution = resolver.resolve(decision_day.isoformat(), evaluation, horizon_sessions=20)
    if resolution.status != "ready" or not isinstance(resolution.proof, Mapping):
        return {"status": "pending", "reason": str(resolution.reason), "research_only": True}
    endpoint = str(resolution.endpoint_date or "")
    proof = verify_natural_maturity_session_proof(
        resolution.proof, capture_date=decision_day.isoformat(), label_end_date=endpoint,
        evaluation_at=evaluation, expected_db_path=database_path,
    )
    sessions = tuple(str(item) for item in proof.get("session_dates", ()))
    if len(sessions) != 20 or sessions[0] != entry_day.isoformat() or sessions[-1] != endpoint:
        raise ValueError("進場日與 20 個官方交易日證據不一致")

    entry = consume_after_close_entry_plan(
        plan=plan, output_root=output_root, data_root=data_root, database_path=database_path,
        evaluation_at=evaluation, source_policy=plan.get("source_policy"),
        bundle_descriptor=entry_bundle_descriptor,
    )
    if entry.get("status") != "observed":
        return {"status": "pending", "reason": "entry_source_unavailable", "research_only": True}
    entry_rows = entry.get("symbols")
    if not isinstance(entry_rows, list) or len(entry_rows) != len(symbols) or any(not isinstance(row, Mapping) for row in entry_rows) or {row.get("symbol") for row in entry_rows} != set(symbols):
        raise ValueError("進場來源與凍結母體不一致")

    endpoint_bundle = load_daily_price_source_bundle(output_root=output_root, data_root=data_root, database_path=database_path, descriptor=endpoint_bundle_descriptor)
    if endpoint_bundle.get("status") != "captured" or endpoint_bundle.get("latest_common_source_date") != endpoint.replace("-", ""):
        return {"status": "pending", "reason": "endpoint_bundle_unavailable", "research_only": True}
    bundle = endpoint_bundle.get("bundle")
    descriptors = endpoint_bundle.get("descriptors")
    by_source = endpoint_bundle.get("publication_rows_by_source")
    if not isinstance(bundle, Mapping) or bundle.get("quick_execution_passed") is not True or not isinstance(descriptors, Mapping) or set(descriptors) != _SOURCES or not isinstance(by_source, Mapping):
        raise ValueError("終點行情來源證據不完整")
    completed = _aware(bundle.get("completed_at"), "終點來源")
    if completed > evaluation or completed < datetime.combine(date.fromisoformat(endpoint), time(13, 30), _TAIPEI).astimezone(timezone.utc):
        raise ValueError("終點行情來源時間不合法")
    codes: dict[str, set[str]] = {}
    for source_id in ("twse.mi_index.daily_price", "tpex.daily_close_quotes"):
        rows = by_source.get(source_id)
        if not isinstance(rows, list):
            raise ValueError("終點雙市場來源缺失")
        codes[source_id] = {str(row.get("stock_code")) for row in rows if isinstance(row, Mapping) and str(row.get("source_date", "")).replace("-", "").replace("/", "") == endpoint.replace("-", "")}
    if codes["twse.mi_index.daily_price"] & codes["tpex.daily_close_quotes"] or not set(symbols) <= set.union(*codes.values()):
        raise ValueError("終點雙市場來源與母體不一致")
    marks = ",".join("?" for _ in symbols)
    with sqlite3.connect(database_path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=10) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        fetched = [dict(row) for row in connection.execute(
            f'SELECT * FROM daily_prices WHERE "日期" IN (?, ?) AND "證券代號" IN ({marks}) ORDER BY "證券代號"',
            (endpoint.replace("-", ""), endpoint, *symbols),
        ).fetchall()]
    stock_rows = {str(row.get("證券代號", "")).strip(): row for row in fetched}
    if len(stock_rows) != len(fetched) or set(stock_rows) != set(symbols):
        raise ValueError("終點股票來源缺失或重複")
    proofs: dict[str, Mapping[str, Any]] = {}
    for source_id, verifier in (("twse.mi_index.daily_price", verify_twse), ("tpex.daily_close_quotes", verify_tpex)):
        selected = [stock_rows[symbol] for symbol in symbols if symbol in codes[source_id]]
        verified = verifier(output_root=output_root, data_root=data_root, database_path=database_path, descriptor=descriptors.get(source_id), fetched_rows=selected)
        for row, source_proof in zip(selected, verified, strict=True):
            if source_proof.get("status") != "source_identity_bound":
                raise ValueError("終點股票來源身分不符")
            proofs[str(row["證券代號"])] = source_proof
    index = read_taiex_market_index_evidence(output_root=output_root, data_root=data_root, database_path=database_path, descriptor=descriptors.get("twse.taiex.market_index"), source_date=endpoint)
    if index.status != "attested" or index.row is None:
        raise ValueError("終點大盤來源不可驗證")
    if _aware(index.row.first_observed_at, "終點大盤") > evaluation:
        raise ValueError("終點大盤觀測晚於評估時間")
    entries = {row["symbol"]: row for row in entry_rows}
    result_rows = []
    for symbol in symbols:
        opening = _price(entries[symbol].get("entry_open_twd"))
        closing = _price(stock_rows[symbol].get("收盤價"))
        result_rows.append({"symbol": symbol, "entry_open_twd": str(opening), "endpoint_close_twd": str(closing), "gross_return_bp": _return_bp(opening, closing), "entry_source_proof": entries[symbol].get("source_row_proof"), "endpoint_source_proof": dict(proofs[symbol])})
    benchmark = entry.get("benchmark")
    if not isinstance(benchmark, Mapping):
        raise ValueError("缺少進場大盤來源")
    benchmark_open = _price(benchmark.get("entry_open"))
    benchmark_close = _price(index.row.close)
    endpoint_reference = endpoint_bundle.get("reference")
    endpoint_run_id = bundle.get("quick_run_id")
    if not isinstance(endpoint_reference, Mapping) or not isinstance(endpoint_run_id, str):
        raise ValueError("缺少終點 bundle 精確身分")
    body: dict[str, Any] = {"schema_version": "after-close-next-open-h20-research.v1", "status": "candidate_unverified", "evaluation_at": evaluation.isoformat(), "plan_content_sha256": plan["content_sha256"], "feature_snapshot_sha256": plan["feature_snapshot_sha256"], "source_binding_sha256": _hash_payload(source_binding), "decision_date": decision_day.isoformat(), "entry_date": entry_day.isoformat(), "endpoint_date": endpoint, "horizon_sessions": 20, "session_proof": dict(proof), "symbols": result_rows, "benchmark_gross_return_bp": _return_bp(benchmark_open, benchmark_close), "entry_bundle_descriptor": dict(entry_bundle_descriptor), "endpoint_bundle_descriptor": {"status": "captured", "schema_version": BUNDLE_SCHEMA, "quick_run_id": endpoint_run_id, "reference": dict(endpoint_reference)}, "research_only": True, "historical_pit_eligible": False, "formal_training_allowed": False, "order_created": False, "execution_status": "unknown", "gross_return_no_cost": True, "feature_snapshot_identity_verified": True, "warnings": ["結果與計畫的完整收據尚未核驗", "交易成本未計", "實際成交未知", "公司行動與股利尚未核驗"]}
    return {**body, "content_sha256": _hash_payload(body)}


def verify_after_close_h20_research_result(
    *, result: Mapping[str, Any], plan: Mapping[str, Any], feature_snapshot: Mapping[str, Any], source_binding: Mapping[str, Any],
    output_root: Path, data_root: Path, database_path: Path, calendar_cache_path: Path,
    temporary_closure_path: Path | None,
) -> Mapping[str, Any]:
    """以保存的精確來源重新計算候選；不將模擬提升為成交或訓練資格。"""
    if result.get("schema_version") != "after-close-next-open-h20-research.v1" or result.get("status") != "candidate_unverified":
        raise ValueError("H20 候選格式或狀態不合法")
    if result.get("content_sha256") != _hash_payload({k: v for k, v in result.items() if k != "content_sha256"}):
        raise ValueError("H20 候選內容雜湊不符")
    entry_descriptor = result.get("entry_bundle_descriptor")
    endpoint_descriptor = result.get("endpoint_bundle_descriptor")
    if not isinstance(entry_descriptor, Mapping) or not isinstance(endpoint_descriptor, Mapping):
        raise ValueError("H20 候選來源身分不完整")
    rebuilt = build_after_close_h20_research_result(
        plan=plan, feature_snapshot=feature_snapshot, source_binding=source_binding, entry_bundle_descriptor=entry_descriptor,
        endpoint_bundle_descriptor=endpoint_descriptor, output_root=output_root, data_root=data_root,
        database_path=database_path, calendar_cache_path=calendar_cache_path,
        temporary_closure_path=temporary_closure_path, evaluation_at=_aware(result.get("evaluation_at"), "評估"),
    )
    if rebuilt != result:
        raise ValueError("H20 候選與重新核驗的來源或結果不一致")
    return {**result, "verification_status": "verified_research_candidate"}
