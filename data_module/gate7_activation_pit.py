"""從自然日正式 PIT 與已封存原始來源準備隔離啟動輸入。"""
from __future__ import annotations

from datetime import datetime, time
from hashlib import sha256
import json
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from data_module.formal_daily_input_producer import _readback_pit_candidate_archive
from data_module.formal_pit_sector_publisher import consume_formal_pit_sector_sidecar
from data_module.prospective_official_pit_source import OFFICIAL_COMPANY_SOURCE_DEFINITIONS

TAIPEI = ZoneInfo('Asia/Taipei')


def _object(path: Path) -> dict:
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError('PIT JSON 必須為物件')
    return value


def _aware(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError('PIT 時鐘缺失')
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError('PIT 時鐘缺少時區')
    return parsed.astimezone(TAIPEI)


def _digest(raw: bytes) -> str:
    return 'sha256:' + sha256(raw).hexdigest()


def _publish_staged_pit(root: Path, staging: Path, observed: datetime) -> Path:
    """以真實當下時鐘，在 staging 走既有盤後 cutoff 發布契約。"""
    actual = datetime.now(TAIPEI)
    if (observed.date() != actual.date() or observed > actual
            or not time(8, 30) <= observed.time() <= actual.time() < time(9)):
        raise ValueError('僅允許自然日 08:30 至 09:00 前建立隔離 PIT 發布')
    # 直接沿用既有 postcutoff producer 的離線日曆與分母驗證。
    from scripts.scheduled.run_formal_pit_sidecar_postcutoff import (
        _OfflinePITHistoryCalendar, _coverage_start_from_environment_or_denominator,
        _find_denominator,
    )
    from data_module.formal_pit_history_handoff import persist_pit_candidate_history_handoff
    from data_module.formal_pit_sector_publisher import publish_formal_pit_sector_sidecar
    from data_module.pit_prospective_denominator import validate_prospective_pit_denominator

    market = os.environ.get('FORMAL_DAILY_MARKET_DB')
    cache = os.environ.get('FORMAL_DAILY_CALENDAR_CACHE_ROOT')
    if not market or not cache or not Path(market).is_file() or not Path(cache).is_dir():
        raise ValueError('需要明確的唯讀市場資料庫及官方日曆快取')
    configured = os.environ.get('FORMAL_DAILY_PIT_DENOMINATOR_PATH')
    denominator = _find_denominator(root, target_date=actual.date(), decision_at=actual,
                                    configured=Path(configured) if configured else None)
    verified = validate_prospective_pit_denominator(denominator, now=actual)
    scope = verified.get('license_scope')
    if (not isinstance(scope, dict) or scope.get('status') != 'machine_scope_verified'
            or scope.get('formal_acceptance_granted') is not True or scope.get('license_code') != '1'):
        raise ValueError('盤前分母正式授權範圍未驗證')
    publication = staging / 'pit_verified_publication'
    calendar = _OfflinePITHistoryCalendar(db_path=Path(market), calendar_cache_path=Path(cache),
                                          temporary_closure_path=Path(cache))
    handoff = persist_pit_candidate_history_handoff(
        archive_root=root / 'pit_candidate_archive', publication_root=publication,
        decision_at=actual, expected_universe_path=denominator,
        coverage_start=_coverage_start_from_environment_or_denominator(verified), calendar=calendar,
    )
    result = publish_formal_pit_sector_sidecar(
        handoff_path=Path(str(handoff['handoff_path'])), denominator_path=denominator,
        publication_root=publication, decision_at=actual, now=actual,
    )
    if result.get('formal_ready') is not True:
        raise ValueError('隔離 PIT 正式發布契約未通過')
    if datetime.now(TAIPEI).date() != actual.date() or datetime.now(TAIPEI).time() >= time(9):
        raise ValueError('隔離 PIT 發布未能在 09:00 前完成')
    return publication


def prepare_pit_inputs(publication_root: Path, staging: Path, now: datetime) -> dict[str, Path]:
    """唯讀核對自然日原件，僅在 staging 建立新檔。"""
    if now.utcoffset() is None:
        raise ValueError('now 必須含時區')
    observed = now.astimezone(TAIPEI)
    day = observed.date().isoformat()
    cutoff = datetime.combine(observed.date(), time(8, 30), TAIPEI)
    root = publication_root.resolve()
    target = staging.resolve()
    if target == root or root in target.parents:
        raise ValueError('staging 不可位於正式 publication 根目錄')
    formal = root / 'pit_sector_membership_formal' / day
    if not (formal / 'receipt.json').exists():
        # 不覆寫正式收據；僅在真實盤前時鐘下建立隔離發布。
        staged_publication = _publish_staged_pit(root, target, observed)
        formal = staged_publication / 'pit_sector_membership_formal' / day
        # 讀回剛產生的 receipt 必須使用實際完成後的時鐘。
        observed = datetime.now(TAIPEI)
    receipt = consume_formal_pit_sector_sidecar(
        formal / 'sidecar.json', receipt_path=formal / 'receipt.json',
        decision_at=observed, now=observed,
    )
    if receipt.get('consumer_verified') is not True or receipt.get('covered_trading_dates') != [day]:
        raise ValueError('自然日 PIT 讀回或日期不符')
    ids = receipt.get('selected_archive_ids')
    if not isinstance(ids, list) or len(ids) != 1:
        raise ValueError('自然日 PIT 必須唯一綁定同日 archive')
    matches = []
    archive_day = root / 'pit_candidate_archive' / day
    for manifest_path in archive_day.glob('*/archive_manifest.json'):
        manifest = _object(manifest_path)
        if manifest.get('archive_id') == ids[0]:
            matches.append((manifest_path, manifest))
    if len(matches) != 1:
        raise ValueError('找不到唯一的同日 PIT archive')
    manifest_path, manifest = matches[0]
    readback = _readback_pit_candidate_archive(manifest_path, now=observed)
    if (readback.get('status') != 'durable_candidate_readback_verified'
            or readback.get('effective_from') != day or readback.get('archive_id') != ids[0]):
        raise ValueError('PIT archive 讀回失敗或日期不符')
    publication = _object(Path(str(readback['publication_path'])))
    registry = publication.get('source_registry')
    sidecar_bytes = (formal / 'sidecar.json').read_bytes()
    if _digest(sidecar_bytes) != receipt.get('sidecar_file_hash'):
        raise ValueError('正式 PIT sidecar 於讀回後變更')
    formal_registry = json.loads(sidecar_bytes).get('manifest', {}).get('source_registry')
    license_scope = receipt.get('license_scope')
    if (not isinstance(license_scope, dict) or license_scope.get('status') != 'machine_scope_verified'
            or license_scope.get('formal_acceptance_granted') is not True or license_scope.get('license_code') != '1'):
        raise ValueError('正式 PIT 授權範圍未驗證')
    if not isinstance(registry, list) or not isinstance(formal_registry, list):
        raise ValueError('PIT 來源 registry 缺失')
    if len(registry) != 2 or len(formal_registry) != 2:
        raise ValueError('PIT 來源必須恰有兩市')
    roles = {item.get('role'): item for item in manifest['files']}
    metadata = {}
    raw_files = {}
    seen = set()
    for item in registry:
        market = {'twse_listed': 'twse', 'tpex_otc': 'tpex'}.get(item.get('market'))
        if market not in ('twse', 'tpex') or market in seen:
            raise ValueError('PIT 市場身分無效')
        seen.add(market)
        definition = OFFICIAL_COMPANY_SOURCE_DEFINITIONS[market]
        formal_entries = [r for r in formal_registry if r.get('source_id') == definition.source_id]
        if len(formal_entries) != 1:
            raise ValueError('正式 PIT 來源身分不符')
        formal_entry = formal_entries[0]
        if (item.get('source_id') != definition.source_id or item.get('endpoint') != definition.endpoint
                or formal_entry.get('endpoint_url') != definition.endpoint
                or formal_entry.get('license_code') != '1' or not item.get('license_id')
                or not item.get('license_url')):
            raise ValueError('PIT 官方來源或授權不符')
        available = _aware(item.get('available_at'))
        publication_at = _aware(item.get('publication_at'))
        if (available.date().isoformat() != day or available >= cutoff or available > observed
                or publication_at > available or publication_at.date().isoformat() != item.get('publication_date')
                or formal_entry.get('publication_date') != item.get('publication_date')):
            raise ValueError('PIT 來源時間超界或日期不符')
        role = roles.get('raw:' + market)
        if not role:
            raise ValueError('PIT 原始檔缺失')
        raw_path = (manifest_path.parent / role['relative_path']).resolve()
        raw_path.relative_to(manifest_path.parent.resolve())
        raw = raw_path.read_bytes()
        digest = _digest(raw)
        if not (digest == role.get('archive_file_hash') == item.get('source_hash')
                == item.get('raw_hash') == formal_entry.get('json_content_sha256')):
            raise ValueError('PIT 原始 bytes 雜湊不符')
        metadata[market] = {'license_id': item['license_id'], 'license_url': item['license_url'],
                            'publication_at': item['publication_at'],
                            'publication_time_precision': item.get('publication_time_precision', 'unspecified')}
        raw_files[market + '_raw'] = raw
    if seen != {'twse', 'tpex'}:
        raise ValueError('PIT 缺少市場')
    target.mkdir(parents=True, exist_ok=True)
    outputs = {'source_metadata': (target / 'source_metadata.json', json.dumps(metadata, ensure_ascii=False).encode()),
               'pit_staging_package': (target / 'pit_staging_package.json', json.dumps({'source_registry': registry}, ensure_ascii=False).encode()),
               'twse_raw': (target / 'twse_raw.json', raw_files['twse_raw']),
               'tpex_raw': (target / 'tpex_raw.json', raw_files['tpex_raw'])}
    if any(path.exists() for path, _ in outputs.values()):
        raise FileExistsError('PIT staging 輸出已存在')
    for path, raw in outputs.values():
        with path.open('xb') as stream:
            stream.write(raw)
    return {key: path for key, (path, _) in outputs.items()}
