"""隔離重驗歷史分母；結果不改變現行正式驗證器的接受範圍。"""
from datetime import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo


def main() -> None:
    revision = '568dca576f4bc4203a1bec34fd419441e4d34721'
    expected = '0031b2fdaf71b19b00c1835b212d6d15c79092e5e64ad2f706f648e6fe3d97f8'
    source = subprocess.check_output(
        ['git', 'show', f'{revision}:data_module/pit_prospective_denominator.py']
    )
    if hashlib.sha256(source).hexdigest() != expected:
        raise ValueError('historical producer source hash mismatch')
    path = Path('output/formal_daily_publications/pit_denominator/2026-09-08-run9/denominator.json').resolve()
    with tempfile.TemporaryDirectory(prefix='baldr_pit_audit_') as tmp:
        module_path = Path(tmp) / 'pit_prospective_denominator.py'
        module_path.write_bytes(source)
        spec = importlib.util.spec_from_file_location('data_module._isolated_legacy_pit_audit', module_path)
        if spec is None or spec.loader is None:
            raise RuntimeError('could not load historical validator')
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        cutoff = datetime(2026, 9, 8, 21, 20, tzinfo=ZoneInfo('Asia/Taipei'))
        try:
            module.validate_prospective_pit_denominator(path, now=cutoff)
            result = 'legacy_validator_passed'
            reason = None
        except ValueError as exc:
            result = 'legacy_validator_rejected'
            reason = str(exc)
    print(json.dumps({'result': result, 'reason': reason, 'revision': revision,
                      'producer_sha256': expected, 'decision_at': cutoff.isoformat(),
                      'current_validator_status': 'rejected_producer_hash',
                      'formal_pit': False, 'promotion_eligible': False,
                      'limitations': ['isolated historical validator uses present dependency code',
                                      'legacy result does not override current policy']}, ensure_ascii=False))


if __name__ == '__main__':
    main()
