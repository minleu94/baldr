"""將固定 hash 的隔離來源清單與每日零股候選收據相互核對。

此讀回僅產出候選 SourceCapture，不註冊排程、不修改行情，也不授予
歷史 PIT 或產品使用資格。呼叫者須從可信任的外部來源取得清單 hash。
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Mapping

from data_module.ml_research_output_boundary import _read_bounded_regular_file_no_follow
from data_module.odd_lot_structural_evidence import SourceCapture


_SOURCE_IDS = {'daily': 'twse.MI_INDEX.candidate', 'intraday': 'twse.TWTC7U.candidate', 'afterhours': 'twse.TWT53U.candidate'}
_MAX_SOURCE = 8 * 1024 * 1024


def load_candidate_custody(
    *, root: Path, manifest_sha256: str, decision_at: datetime,
) -> dict[date, dict[str, SourceCapture]]:
    """以外部 pin 重驗 manifest、收據、原件與所有完成時間。"""
    if not isinstance(decision_at, datetime) or decision_at.tzinfo is None or decision_at.utcoffset() is None:
        raise ValueError('decision_time_invalid')
    decision = decision_at.astimezone(timezone.utc)
    root = Path(root).expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError('candidate_root_invalid')
    manifest_bytes = _read_pinned(root, root / 'candidate.json', manifest_sha256, 512 * 1024)
    manifest = _object(manifest_bytes)
    if (manifest.get('schema_version') != 'oddlot-research-custody-candidate.v1'
        or manifest.get('historical_pit_eligible') is not False
        or manifest.get('formal_source_contract_eligible') is not False):
        raise ValueError('candidate_manifest_invalid')
    finished = _timestamp(manifest.get('finished_at'))
    if finished > decision:
        raise ValueError('candidate_not_available_at_decision')
    outcomes = manifest.get('outcomes')
    if not isinstance(outcomes, list) or not 0 < len(outcomes) <= 600:
        raise ValueError('candidate_outcomes_invalid')
    result: dict[date, dict[str, SourceCapture]] = {}
    for item in outcomes:
        if not isinstance(item, dict) or item.get('status') != 'captured':
            raise ValueError('candidate_source_incomplete')
        kind, day, custody = item.get('kind'), item.get('day'), item.get('custody')
        if kind not in _SOURCE_IDS or not isinstance(day, str) or len(day) != 8 or not day.isascii() or not day.isdigit() or not isinstance(custody, dict):
            raise ValueError('candidate_source_identity_invalid')
        session = datetime.strptime(day, '%Y%m%d').date()
        if kind in result.setdefault(session, {}):
            raise ValueError('candidate_source_duplicate')
        if (custody.get('status') != 'captured'
            or custody.get('source_id') != _SOURCE_IDS[kind]
            or custody.get('source_date') != session.isoformat()
            or custody.get('formal_source_contract_eligible') is not False):
            raise ValueError('candidate_custody_identity_invalid')
        raw = _read_pinned(root, Path(str(custody.get('raw_response_path') or '')), custody.get('raw_response_sha256'), _MAX_SOURCE)
        receipts = []
        for prefix in ('receipt', 'observation_receipt'):
            receipt = _object(_read_pinned(root, Path(str(custody.get(prefix + '_path') or '')), custody.get(prefix + '_sha256'), 256 * 1024))
            logical = {key: value for key, value in receipt.items() if key != 'content_sha256'}
            digest = 'sha256:' + hashlib.sha256(json.dumps(logical, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
            if (receipt.get('content_sha256') != digest
                or receipt.get('schema_version') != 'official-daily-price-response-capture.v1'
                or receipt.get('source_authority') != 'twse'
                or receipt.get('source_id') != _SOURCE_IDS[kind]
                or receipt.get('source_date') != session.isoformat()
                or receipt.get('parser_id') != 'odd-lot-evidence-candidate.v1'
                or receipt.get('raw_response_sha256') != custody.get('raw_response_sha256')
                or receipt.get('raw_response_bytes') != len(raw)
                or receipt.get('formal_source_contract_eligible') is not False
                or receipt.get('historical_backfill_claimed') is not False
                or receipt.get('availability_basis') != 'response_body_read_completed_at'):
                raise ValueError('candidate_receipt_invalid')
            received = _timestamp(receipt.get('captured_at'))
            if _timestamp(receipt.get('available_at')) != received or received > finished:
                raise ValueError('candidate_receipt_time_invalid')
            receipts.append((receipt, received))
        first, observed = receipts
        if (first[1] != _timestamp(custody.get('first_captured_at'))
            or observed[1] != _timestamp(custody.get('captured_at'))
            or first[1] > observed[1]):
            raise ValueError('candidate_observation_binding_invalid')
        response = observed[0].get('response')
        if not isinstance(response, dict):
            raise ValueError('candidate_response_invalid')
        http_status = response.get('http_status')
        if type(http_status) is not int or http_status != 200:
            raise ValueError('candidate_response_invalid')
        result[session][kind] = SourceCapture(
            url=str(observed[0].get('final_url') or ''), status=http_status,
            received_at=observed[1], body=raw, sha256=hashlib.sha256(raw).hexdigest(),
        )
    if any(set(group) != set(_SOURCE_IDS) for group in result.values()):
        raise ValueError('candidate_source_set_incomplete')
    return result


def _read_pinned(root: Path, path: Path, expected: object, maximum: int) -> bytes:
    if not isinstance(expected, str) or not expected.startswith('sha256:') or len(expected) != 71:
        raise ValueError('candidate_hash_invalid')
    if not path.is_absolute():
        path = root / path
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(root) or path.is_symlink():
        raise ValueError('candidate_path_invalid')
    data = _read_bounded_regular_file_no_follow(path, maximum_bytes=maximum)
    if 'sha256:' + hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('candidate_hash_mismatch')
    return data


def _object(raw: bytes) -> Mapping[str, object]:
    def unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
        result: dict[str, object] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError('candidate_duplicate_json_key')
            result[key] = value
        return result

    def invalid_constant(_value: str) -> None:
        raise ValueError('candidate_nonfinite_json')

    value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique_pairs, parse_constant=invalid_constant)
    if not isinstance(value, dict):
        raise ValueError('candidate_json_invalid')
    return value


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError('candidate_timestamp_invalid')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError('candidate_timestamp_invalid')
    return parsed.astimezone(timezone.utc)
