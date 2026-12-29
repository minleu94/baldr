"""有界重讀 H20 研究候選；不建立訂單或變更正式來源。"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from app_module.recommendation.after_close_h20_research import (
    build_after_close_h20_research_result,
    verify_after_close_h20_research_result,
)
from data_module.daily_price_source_bundle import (
    BUNDLE_SCHEMA,
    MAX_BUNDLE_BYTES,
    _ensure_plain_directory_tree,
    _read_bounded_regular_file_no_follow,
    load_daily_price_source_bundle,
)
from data_module.natural_maturity_session_resolver import NaturalMaturitySessionResolver

_TAIPEI = ZoneInfo("Asia/Taipei")
_MAX_PLANS = 512
_MAX_PER_RUN = 4
_MAX_BUNDLES = 1024
_MAX_JSON_BYTES = 8 * 1024 * 1024


def _read_object(path: Path, *, ports: Any, maximum: int = _MAX_JSON_BYTES) -> dict[str, Any]:
    if not ports._path_is_plain(path, directory=False) or path.stat().st_size > maximum:
        raise ValueError("研究來源檔案不安全或過大")
    value = json.loads(_read_bounded_regular_file_no_follow(path, maximum_bytes=maximum).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("研究來源必須是物件")
    return value


def write_h20_json_once(path: Path, payload: Mapping[str, Any], *, root: Path) -> None:
    """在指定根下獨占建立不可變收據；不覆寫已存在檔案。"""
    root = root.resolve()
    _ensure_plain_directory_tree(path.parent, root)
    encoded = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if len(encoded) > _MAX_JSON_BYTES:
        raise ValueError("H20 收據超過大小上限")
    try:
        with path.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        if _read_bounded_regular_file_no_follow(path, maximum_bytes=_MAX_JSON_BYTES) != encoded:
            raise ValueError("不可變 H20 收據衝突")


def _check_content(value: Mapping[str, Any], *, ports: Any) -> None:
    if value.get("content_sha256") != ports._source_contract_hash_payload(
        {key: item for key, item in value.items() if key != "content_sha256"}
    ):
        raise ValueError("研究來源內容雜湊不符")


def _endpoint_descriptor(
    *, market_output_root: Path, data_root: Path, database_path: Path,
    endpoint: str, evaluation_at: datetime, ports: Any,
) -> dict[str, Any] | None:
    """只篩選封存候選；計算時仍由 bundle loader 完整重驗。"""
    root = market_output_root.resolve() / "scheduled" / "daily_price_source_bundles" / "runs"
    if not root.exists():
        return None
    if not ports._path_is_plain(root, directory=True):
        raise ValueError("行情 bundle 根目錄不安全")
    directories = sorted(root.iterdir())
    if len(directories) > _MAX_BUNDLES:
        raise ValueError("行情 bundle 掃描超過上限")
    candidates: list[tuple[datetime, str, dict[str, Any]]] = []
    examined = 0
    compact = endpoint.replace("-", "")
    close = datetime.combine(date.fromisoformat(endpoint), time(13, 30), _TAIPEI).astimezone(timezone.utc)
    for directory in directories:
        if not ports._path_is_plain(directory, directory=True):
            raise ValueError("行情 bundle 目錄不安全")
        files = sorted(directory.glob("*.json"))
        if len(files) > 8:
            raise ValueError("單一行情 run 的 bundle 超過上限")
        for path in files:
            examined += 1
            if examined > _MAX_BUNDLES:
                raise ValueError("行情 bundle 檔案數量超過上限")
            payload = _read_object(path, ports=ports, maximum=MAX_BUNDLE_BYTES)
            taiex = payload.get("taiex_observation")
            dates = taiex.get("source_dates") if isinstance(taiex, Mapping) else None
            if not isinstance(dates, list) or compact not in dates:
                continue
            try:
                completed = datetime.fromisoformat(str(payload.get("completed_at") or "").replace("Z", "+00:00"))
            except ValueError:
                continue
            if completed.tzinfo is None or completed.utcoffset() is None:
                continue
            completed = completed.astimezone(timezone.utc)
            if completed < close or completed > evaluation_at or payload.get("quick_execution_passed") is not True:
                continue
            digest = ports._sha256_file(path)
            if path.name != f"{digest.removeprefix('sha256:')}.json" or payload.get("quick_run_id") != directory.name:
                raise ValueError("行情 bundle 路徑身分不符")
            relative = path.relative_to(market_output_root.resolve()).as_posix()
            descriptor = {"status": "captured", "schema_version": BUNDLE_SCHEMA,
                          "quick_run_id": directory.name,
                          "reference": {"relative_path": relative, "sha256": digest}}
            candidates.append((completed, digest, descriptor))
    for _clock, _digest, descriptor in sorted(candidates, key=lambda item: (item[0], item[1])):
        verified = load_daily_price_source_bundle(
            output_root=market_output_root, data_root=data_root, database_path=database_path,
            descriptor=descriptor,
        )
        if verified.get("status") == "captured" and verified.get("latest_common_source_date") == compact:
            return descriptor
    return None


def process_after_close_h20_lane(
    *, lane_root: Path, market_output_root: Path, data_root: Path, database_path: Path,
    calendar_cache_path: Path | None, temporary_closure_path: Path | None,
    evaluation_at: datetime, ports: Any,
) -> dict[str, Any]:
    """每次最多核驗四份計畫；只保存 research-only 候選。"""
    if evaluation_at.tzinfo is None or evaluation_at.utcoffset() is None:
        raise ValueError("H20 評估時間必須包含時區")
    evaluation = evaluation_at.astimezone(timezone.utc)
    root = lane_root.resolve()
    plan_root = root / "after_close_h20_plans"
    legacy_root = root / "after_close_research_entry_plans"
    entry_root = root / "after_close_research_outcomes"
    result_root = root / "after_close_h20_candidates"
    if not plan_root.exists():
        return {"status": "pending", "reason": "h20_plans_unavailable", "items": []}
    if not ports._path_is_plain(plan_root, directory=True):
        raise ValueError("H20 計畫根目錄不安全")
    if os.path.lexists(result_root) and not ports._path_is_plain(result_root, directory=True):
        raise ValueError("H20 候選根目錄不安全")
    plan_files = sorted(plan_root.glob("*.json"))
    if len(plan_files) > _MAX_PLANS:
        raise ValueError("H20 計畫數量超過上限")
    due: list[Path] = []
    for path in plan_files:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}-[0-9a-f]{64}\.json", path.name) is None:
            raise ValueError("H20 計畫檔名不合法")
        decision_day = date.fromisoformat(path.name[:10])
        if (evaluation.astimezone(_TAIPEI).date() - decision_day).days < 20:
            continue
        result_path = result_root / path.name
        if result_path.exists():
            saved = _read_object(result_path, ports=ports)
            _check_content(saved, ports=ports)
            continue
        due.append(path)
    if not due:
        return {"status": "pending", "reason": "h20_no_due_plan", "items": []}
    offset = (evaluation.astimezone(_TAIPEI).date().toordinal() * _MAX_PER_RUN) % len(due)
    selected = (due[offset:] + due[:offset])[:_MAX_PER_RUN]
    items: list[dict[str, Any]] = []
    bundle_cache: dict[str, dict[str, Any] | None] = {}

    def bundle_for(day: str) -> dict[str, Any] | None:
        if day not in bundle_cache:
            bundle_cache[day] = _endpoint_descriptor(
                market_output_root=market_output_root, data_root=data_root, database_path=database_path, endpoint=day,
                evaluation_at=evaluation, ports=ports,
            )
        return bundle_cache[day]

    for path in selected:
        try:
            envelope = _read_object(path, ports=ports)
            _check_content(envelope, ports=ports)
            plan = envelope.get("plan")
            snapshot = envelope.get("feature_snapshot")
            binding = envelope.get("source_binding")
            if envelope.get("schema_version") != "after-close-next-open-h20-plan.v1" or not isinstance(plan, Mapping) or not isinstance(snapshot, Mapping) or not isinstance(binding, Mapping):
                raise ValueError("H20 計畫格式不合法")
            plan_clock = datetime.fromisoformat(str(plan.get("decision_at") or "").replace("Z", "+00:00"))
            if plan_clock.tzinfo is None or plan_clock.utcoffset() is None:
                raise ValueError("H20 計畫決策時間缺少時區")
            if plan_clock.astimezone(_TAIPEI).date().isoformat() != path.name[:10] or envelope.get("content_sha256") != "sha256:" + path.stem[11:]:
                raise ValueError("H20 計畫檔名身分不符")
            legacy_path = Path(str(envelope.get("legacy_plan_path") or ""))
            if not ports._path_is_plain(legacy_root, directory=True) or legacy_path.parent.resolve() != legacy_root.resolve() or not ports._path_is_plain(legacy_path, directory=False):
                raise ValueError("原計畫路徑不合法")
            legacy_sha = ports._sha256_file(legacy_path)
            if legacy_sha != envelope.get("legacy_plan_sha256"):
                raise ValueError("原計畫檔案雜湊不符")
            legacy = _read_object(legacy_path, ports=ports)
            _check_content(legacy, ports=ports)
            if plan.get("legacy_plan_content_sha256") != legacy.get("content_sha256"):
                raise ValueError("H20 計畫與原計畫不一致")
            derived_body = {key: value for key, value in plan.items() if key not in {"content_sha256", "feature_snapshot_observed_at", "legacy_plan_content_sha256"}}
            if derived_body != {key: value for key, value in legacy.items() if key != "content_sha256"}:
                raise ValueError("H20 計畫變更原凍結內容")
            if os.path.lexists(entry_root) and not ports._path_is_plain(entry_root, directory=True):
                raise ValueError("進場收據目錄不安全")
            entries = sorted(entry_root.glob(f"{legacy_sha.removeprefix('sha256:')[:32]}-*.json")) if entry_root.exists() else []
            if len(entries) > 1:
                items.append({"plan": path.name, "status": "pending", "reason": "entry_receipt_ambiguous"})
                continue
            entry_descriptor: dict[str, Any] | None
            if entries:
                entry = _read_object(entries[0], ports=ports)
                _check_content(entry, ports=ports)
                reference = entry.get("quick_bundle_reference")
                if entry.get("status") != "observed" or entry.get("plan_sha256") != legacy_sha or not isinstance(reference, Mapping) or not isinstance(entry.get("quick_run_id"), str):
                    raise ValueError("次日進場來源身分不符")
                entry_descriptor = {"status": "captured", "schema_version": BUNDLE_SCHEMA,
                                    "quick_run_id": entry["quick_run_id"], "reference": dict(reference)}
            else:
                entry_descriptor = bundle_for(str(plan.get("planned_entry_date") or ""))
                if entry_descriptor is None:
                    items.append({"plan": path.name, "status": "pending", "reason": "entry_bundle_unavailable"})
                    continue
            assert entry_descriptor is not None
            if calendar_cache_path is None:
                items.append({"plan": path.name, "status": "pending", "reason": "official_calendar_unavailable"})
                continue
            decision_day = datetime.fromisoformat(str(plan.get("decision_at") or "")).astimezone(_TAIPEI).date()
            resolution = NaturalMaturitySessionResolver(database_path, calendar_cache_path, temporary_closure_path).resolve(decision_day.isoformat(), evaluation, horizon_sessions=20)
            if resolution.status != "ready" or not resolution.endpoint_date:
                items.append({"plan": path.name, "status": "pending", "reason": str(resolution.reason)})
                continue
            endpoint = bundle_for(resolution.endpoint_date)
            if endpoint is None:
                items.append({"plan": path.name, "status": "pending", "reason": "endpoint_bundle_unavailable"})
                continue
            arguments: dict[str, Any] = {"plan": plan, "feature_snapshot": snapshot, "source_binding": binding,
                                        "output_root": market_output_root, "data_root": data_root,
                                        "database_path": database_path, "calendar_cache_path": calendar_cache_path,
                                        "temporary_closure_path": temporary_closure_path}
            candidate = build_after_close_h20_research_result(
                **arguments, entry_bundle_descriptor=entry_descriptor,
                endpoint_bundle_descriptor=endpoint, evaluation_at=evaluation,
            )
            if candidate.get("status") != "candidate_unverified":
                items.append({"plan": path.name, "status": "pending", "reason": str(candidate.get("reason"))})
                continue
            verified = verify_after_close_h20_research_result(result=candidate, **arguments)
            body = {"schema_version": "after-close-h20-candidate-receipt.v1", "plan_sha256": ports._sha256_file(path),
                    "candidate": candidate, "verification_status": verified["verification_status"],
                    "research_only": True, "formal_training_allowed": False, "order_created": False}
            payload = {**body, "content_sha256": ports._source_contract_hash_payload(body)}
            result_path = result_root / path.name
            write_h20_json_once(result_path, payload, root=root)
            items.append({"plan": path.name, "status": "verified_research_candidate", "path": str(result_path.resolve()), "sha256": ports._sha256_file(result_path)})
        except (OSError, RuntimeError, TypeError, ValueError, json.JSONDecodeError) as exc:
            items.append({"plan": path.name, "status": "blocked", "reason": type(exc).__name__})
    return {"status": "processed", "selected": len(selected), "remaining": max(0, len(due) - len(selected)), "items": items}
