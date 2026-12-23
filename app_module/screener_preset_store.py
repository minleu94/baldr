"""綜合選股自訂條件具名、版本化本機 Preset 儲存服務。

支援：
- 明確 schema_version（baldr-screener-preset.v1）與原子寫入
- 舊格式（無 schema_version 的扁平 dict）安全相容載入與提示
- 失效／未知條件欄位過濾與明確警告（不中斷或靜默崩潰）
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
from math import isfinite
from pathlib import Path
from typing import Any, Collection, Mapping
from zoneinfo import ZoneInfo

from data_module.config import TWStockConfig

SCREENER_PRESET_SCHEMA_VERSION = "baldr-screener-preset.v1"
_TAIPEI = ZoneInfo("Asia/Taipei")


@dataclass(frozen=True)
class ScreenerPresetRecord:
    name: str
    horizon_mode: str
    criteria: dict[str, dict[str, Any]]
    updated_at: str
    schema_version: str = SCREENER_PRESET_SCHEMA_VERSION


@dataclass(frozen=True)
class ScreenerPresetLoadResult:
    presets: tuple[ScreenerPresetRecord, ...]
    migrated_legacy_count: int = 0
    warnings: tuple[str, ...] = ()
    status: str = "ok"  # ok | empty | error


def default_screener_preset_path(config: TWStockConfig | None = None) -> Path:
    cfg = config or TWStockConfig()
    return Path(cfg.output_root) / "user_presets" / "screener_custom_presets.json"


def _normalize_criterion_entry(raw: object) -> dict[str, Any] | None:
    if not isinstance(raw, Mapping):
        return None
    out: dict[str, Any] = {
        "checked": bool(raw.get("checked", True)),
        "op": str(raw.get("op") or ">="),
    }
    for key in ("val", "max_val"):
        value = raw.get(key)
        if value is not None:
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError):
                return None
            if not isfinite(number):
                return None
            out[key] = number
    if raw.get("choice") is not None:
        out["choice"] = str(raw["choice"])
    return out


def validate_preset_criteria(
    criteria: Mapping[str, Mapping[str, Any]],
    valid_keys: Collection[str],
) -> tuple[dict[str, dict[str, Any]], tuple[str, ...]]:
    """分離有效條件欄位與已失效／未知欄位，回傳 (valid_criteria, stale_keys)。"""
    valid_set = set(valid_keys)
    kept: dict[str, dict[str, Any]] = {}
    stale: list[str] = []
    for key, val in criteria.items():
        if key not in valid_set:
            stale.append(str(key))
            continue
        norm = _normalize_criterion_entry(val)
        if norm is not None:
            kept[str(key)] = norm
        else:
            stale.append(str(key))
    return kept, tuple(sorted(stale))


def load_screener_presets(path: Path) -> ScreenerPresetLoadResult:
    """讀取本機 Preset 檔；自動相容舊版扁平格式並回報警告。"""
    if not path.is_file():
        return ScreenerPresetLoadResult((), status="empty")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return ScreenerPresetLoadResult(
            (),
            warnings=(f"Preset 檔無法解析，已忽略：{exc}",),
            status="error",
        )

    records: list[ScreenerPresetRecord] = []
    warnings: list[str] = []
    migrated = 0

    if isinstance(raw, Mapping) and "presets" in raw and isinstance(raw["presets"], list):
        schema_ver = str(raw.get("schema_version") or "legacy")
        if schema_ver not in {SCREENER_PRESET_SCHEMA_VERSION, "legacy"}:
            return ScreenerPresetLoadResult(
                (), warnings=(f"此版本無法讀取 Preset 格式（{schema_ver}）。",), status="error",
            )
        for entry in raw["presets"]:
            if not isinstance(entry, Mapping):
                continue
            name = str(entry.get("name") or "").strip()
            if not name:
                continue
            horizon = str(entry.get("horizon_mode") or "all").strip()
            if horizon not in {"all", "short", "long"}:
                horizon = "all"
            raw_crit = entry.get("criteria")
            crit_map: dict[str, dict[str, Any]] = {}
            if isinstance(raw_crit, Mapping):
                for ck, cv in raw_crit.items():
                    norm = _normalize_criterion_entry(cv)
                    if norm is not None:
                        crit_map[str(ck)] = norm
            records.append(
                ScreenerPresetRecord(
                    name=name,
                    horizon_mode=horizon,
                    criteria=crit_map,
                    updated_at=str(entry.get("updated_at") or ""),
                    schema_version=schema_ver,
                )
            )
    elif isinstance(raw, Mapping) and not {"schema_version", "presets"}.intersection(raw):
        # 舊版扁平 dict 格式相容：{ "預設名稱": { "criterion_key": { ... } } }
        for name, body in raw.items():
            clean_name = str(name or "").strip()
            if not clean_name or not isinstance(body, Mapping):
                continue
            crit_map = {}
            for ck, cv in body.items():
                if ck in {"horizon_mode", "updated_at", "schema_version"}:
                    continue
                norm = _normalize_criterion_entry(cv)
                if norm is not None:
                    crit_map[str(ck)] = norm
            migrated += 1
            records.append(
                ScreenerPresetRecord(
                    name=clean_name,
                    horizon_mode=str(body.get("horizon_mode") or "all"),
                    criteria=crit_map,
                    updated_at=str(body.get("updated_at") or ""),
                    schema_version="legacy-flat.v0",
                )
            )
        if migrated:
            warnings.append(f"已相容載入 {migrated} 筆舊格式 Preset。")
    else:
        return ScreenerPresetLoadResult(
            (),
            warnings=("Preset 檔格式不符預期（非物件）。",),
            status="error",
        )

    records.sort(key=lambda r: r.name)
    return ScreenerPresetLoadResult(
        presets=tuple(records),
        migrated_legacy_count=migrated,
        warnings=tuple(warnings),
        status="ok",
    )


def save_screener_preset(
    path: Path,
    name: str,
    *,
    horizon_mode: str,
    criteria: Mapping[str, Mapping[str, Any]],
) -> ScreenerPresetRecord:
    """以版本化 JSON 格式原子儲存或覆寫具名 Preset。"""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("Preset 名稱不可為空")
    horizon = horizon_mode if horizon_mode in {"all", "short", "long"} else "all"
    norm_criteria: dict[str, dict[str, Any]] = {}
    for ck, cv in criteria.items():
        norm = _normalize_criterion_entry(cv)
        if norm is not None and norm.get("checked", True):
            norm_criteria[str(ck)] = norm

    existing = load_screener_presets(path)
    if existing.status == "error":
        raise ValueError("；".join(existing.warnings))
    by_name: dict[str, ScreenerPresetRecord] = {
        rec.name: rec for rec in existing.presets
    }
    now_iso = datetime.now(_TAIPEI).isoformat(timespec="seconds")
    record = ScreenerPresetRecord(
        name=clean_name,
        horizon_mode=horizon,
        criteria=norm_criteria,
        updated_at=now_iso,
        schema_version=SCREENER_PRESET_SCHEMA_VERSION,
    )
    by_name[clean_name] = record
    _write_presets_atomic(path, tuple(by_name[k] for k in sorted(by_name)))
    return record


def delete_screener_preset(path: Path, name: str) -> bool:
    clean_name = str(name or "").strip()
    if not clean_name or not path.is_file():
        return False
    existing = load_screener_presets(path)
    if existing.status == "error":
        raise ValueError("；".join(existing.warnings))
    remaining = tuple(rec for rec in existing.presets if rec.name != clean_name)
    if len(remaining) == len(existing.presets):
        return False
    _write_presets_atomic(path, remaining)
    return True


def _write_presets_atomic(path: Path, records: tuple[ScreenerPresetRecord, ...]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": SCREENER_PRESET_SCHEMA_VERSION,
        "presets": [
            {
                "name": rec.name,
                "horizon_mode": rec.horizon_mode,
                "criteria": rec.criteria,
                "updated_at": rec.updated_at,
            }
            for rec in records
        ],
    }
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(path)
