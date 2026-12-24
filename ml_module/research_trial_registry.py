"""Isolated, append-only research fit inventory; not a promotion registry."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
from typing import Iterator

_RESEARCH_ROOT = (Path(__file__).resolve().parents[1] / "output" / "tasks").resolve()


def canonical_hash(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def make_record(*, run_id: str, fit_key: str, spec: dict, evidence: dict, details: dict) -> dict:
    if not run_id or not fit_key or not spec or not evidence:
        raise ValueError("run, fit key, spec and evidence are required")
    return {"schema": "baldr-research-fit-v1", "run_id": run_id, "fit_key": fit_key,
            "canonical_spec_hash": canonical_hash(spec), "spec": spec,
            "evidence": evidence, "details": details,
            "promotion_eligible": False, "formal_pit": False}


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    lock_path = path.with_name(path.name + ".lock")
    with lock_path.open("a+b") as lock:
        lock.seek(0, os.SEEK_END)
        if lock.tell() == 0:
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            lock.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def append_records(path: Path, records: list[dict], *, required_existing: tuple[dict, ...] = ()) -> int:
    """Idempotently append a validated batch; reject inconsistent identities and damaged files."""
    resolved = path.resolve()
    if resolved.name != "master_trial_registry_v2.jsonl" or not resolved.is_relative_to(_RESEARCH_ROOT):
        raise ValueError("registry must be isolated in task output")
    identities: dict[tuple[str, str], dict] = {}
    for row in records:
        if row.get("schema") != "baldr-research-fit-v1" or row.get("canonical_spec_hash") != canonical_hash(row.get("spec")):
            raise ValueError("invalid record")
        if row.get("formal_pit") is not False or row.get("promotion_eligible") is not False:
            raise ValueError("research registry cannot grant promotion")
        if not all(isinstance(row.get(k), str) and row[k].strip() for k in ("run_id", "fit_key")) or not isinstance(row.get("evidence"), dict) or not row["evidence"]:
            raise ValueError("invalid fit identity or evidence")
        key = (row["run_id"], row["fit_key"])
        if key in identities:
            raise ValueError("duplicate batch identity")
        identities[key] = row
    required = {(row['run_id'], row['fit_key']): row for row in required_existing}
    if len(required) != len(required_existing):
        raise ValueError('duplicate required identity')
    with _locked(path):
        if path.exists():
            raw = path.read_bytes()
            if raw and not raw.endswith(b"\n"):
                raise ValueError("incomplete registry line")
            seen: set[tuple[str, str]] = set()
            for line in raw.splitlines():
                row = json.loads(line)
                key = (row["run_id"], row["fit_key"])
                if (key in seen or row.get("schema") != "baldr-research-fit-v1"
                        or row.get("formal_pit") is not False or row.get("promotion_eligible") is not False
                        or row.get("canonical_spec_hash") != canonical_hash(row.get("spec"))):
                    raise ValueError("corrupt existing spec")
                seen.add(key)
                if key in required:
                    if required[key] != row:
                        raise ValueError('required plan differs from existing record')
                    del required[key]
                if key in identities:
                    if identities[key] != row:
                        raise ValueError("existing fit identity differs")
                    del identities[key]
        if required:
            raise ValueError('required plan missing from registry')
        if identities:
            payload = b"".join((json.dumps(row, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8") for row in identities.values())
            with path.open("ab") as out:
                out.write(payload)
                out.flush()
                os.fsync(out.fileno())
        return len(identities)
