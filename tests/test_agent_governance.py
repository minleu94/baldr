"""治理分流、工作樹差異與受控收據的隔離回歸。"""
import hashlib
import json
from pathlib import Path

import pytest

from scripts import agent_governance as gov
from scripts import document_control as dc

ROOT = Path(__file__).resolve().parents[1]


def test_platform_inventory_only_exports_declared_capabilities():
    inventory = gov.platform_inventory(ROOT)
    assert inventory["runtime_verified"] is False
    assert len(inventory["antigravity_rules"]) == 4
    assert "git_status" in inventory["mcp"]["twstock-git-assistant"]["declared_tools"]
    assert "query_sqlite" in inventory["mcp"]["twstock-sqlite-inspector"]["declared_tools"]
    assert all(set(row) == {"enabled", "declared_tools"} for row in inventory["mcp"].values())


def test_priority_reads_imports_without_executing_tests(tmp_path):
    source = tmp_path / "tests/test_example.py"
    source.parent.mkdir()
    source.write_text("from data_module import config\nraise RuntimeError()\n")
    assert gov.imports_changed(tmp_path, "tests/test_example.py", {"data_module.config"})
    assert not gov.imports_changed(tmp_path, "tests/test_example.py", {"app_module.other"})
    assert not gov.imports_changed(tmp_path, "../tests/test_example.py", {"data_module.config"})
    source.write_text("def broken(")
    assert not gov.imports_changed(tmp_path, "tests/test_example.py", {"data_module.config"})


def test_new_financial_file_is_reported_without_claiming_ownership(monkeypatch):
    task = {"git_baseline": {}, "scope_files": [], "baseline_commit": "head", "verification": []}
    read = dc.read_json
    monkeypatch.setattr(dc, "read_json", lambda path: task if path.name == "task.json" else read(path))
    monkeypatch.setattr(dc, "check", lambda *args, **kwargs: {"errors": []})
    monkeypatch.setattr(gov.ctx, "check_metadata", lambda root: [])
    monkeypatch.setattr(gov.ctx, "git", lambda *args: "head")
    monkeypatch.setattr(gov, "snapshot", lambda root: {"decision_module/new.py": ["??", "hash"]})
    report = gov.health(ROOT, "output/tasks/example/task.json")
    assert report["review_required"]
    assert report["financial_review"] == report["scope"]["outside_scope_review"] == ["decision_module/new.py"]
    assert not report["scope"]["changed_in_scope"]


def test_full_candidate_set_preserved_and_direct_checks_first():
    plan = dc.route(ROOT, kind="implementation", changed=[
        "ui_qt/views/workbench_view.py", "app_module/portfolio_service.py"
    ])["qa_plan"]
    assert "tests/test_ui_qt_workbench_view.py" in plan["first_batch"]
    assert "tests/test_financial_float_boundary_checker.py" in plan["first_batch"]
    assert plan["follow_up"]
    assert sorted(plan["first_batch"] + plan["follow_up"]) == sorted(set(plan["recommended_tests"]))
    assert "mandatory_ui_regression" in plan["required"]


def test_scope_compares_contents_and_preserves_other_work(tmp_path, monkeypatch):
    status = {"old.py": " M", "other.py": "??"}
    monkeypatch.setattr(gov.ctx, "changes", lambda root: status)
    monkeypatch.setattr(gov.ctx, "git", lambda *args: "head")
    for file in status:
        (tmp_path / file).write_text("before")
    task = {"scope_files": ["old.py", "absent.py"], "baseline_commit": "head",
            "git_baseline": gov.snapshot(tmp_path)}
    (tmp_path / "old.py").write_text("after")
    status.update({"extra.py": "??", "old_name.py": "rename_source", "new_name.py": "R "})
    report = gov.scope_report(tmp_path, task)
    assert report["changed_in_scope"] == ["old.py"]
    assert report["unchanged_scope"] == ["absent.py"]
    assert report["outside_scope_review"] == ["extra.py", "new_name.py", "old_name.py"]
    assert not report["head_changed"]
    task["baseline_commit"] = "older"
    assert gov.scope_report(tmp_path, task)["head_changed"]


@pytest.fixture
def receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(gov.ctx, "git", lambda *args: "head")
    base = tmp_path / "output/tasks/example"
    run = base / "evidence/qa"
    run.mkdir(parents=True)
    (tmp_path / "sample.py").write_text("original")
    (base / "task.json").write_text(json.dumps({"task_id": "example", "scope_files": ["sample.py"]}))
    version = gov.binding(tmp_path, "example")
    log = run / "tests.log"
    log.write_bytes(b"1 passed")
    row = dict(name="tests", command=["python", "-m", "pytest"], status="pass", return_code=0,
               timed_out=False, error=None, termination_action=None, process_close_error=None,
               active_processes_before_close=0, remaining_job_pids_before_close=[],
               root_running_after_close=False, process_tree_closed=True, job_limits={"readback_ok": True},
               started_at="2026-12-14T00:00:00+00:00", ended_at="2026-12-14T00:00:02+00:00",
               log_sha256=hashlib.sha256(log.read_bytes()).hexdigest())
    summary = run / "summary.json"

    def save(**override):
        raw = json.dumps(dict(schema_version="baldr-owned-python-validation.v1",
                              source_before=version, source_after=version, results=[{**row, **override}])).encode()
        summary.write_bytes(raw)
        return {"evidence": summary.relative_to(tmp_path).as_posix(), "sha256": hashlib.sha256(raw).hexdigest(),
                "cases": {"tests": ["-m", "pytest"]}}

    return save, log


@pytest.mark.parametrize("bad", [
    {"status": "fail"}, {"timed_out": True}, {"return_code": 1},
    {"active_processes_before_close": 1}, {"termination_action": "kill"},
    {"process_tree_closed": False}, {"command": ["python", "-V"]}, {"name": "other"},
    {"ended_at": "2026-12-13T00:00:00+00:00"},
])
def test_rejects_false_positive_receipts(tmp_path, receipt, bad):
    save, _ = receipt
    with pytest.raises(ValueError):
        gov.verify_receipt(tmp_path, "example", save(**bad))


def test_receipt_is_bound_to_content_scope_and_task(tmp_path, receipt):
    save, log = receipt
    entry = save()
    assert gov.verify_receipt(tmp_path, "example", entry) == {"tests": 2.0}
    with pytest.raises(ValueError):
        gov.verify_receipt(tmp_path, "other", entry)
    with pytest.raises(ValueError, match="雜湊"):
        gov.verify_receipt(tmp_path, "example", {**entry, "sha256": "bad"})
    log.write_bytes(b"changed")
    with pytest.raises(ValueError, match="log"):
        gov.verify_receipt(tmp_path, "example", entry)
    (tmp_path / "sample.py").write_text("edited")
    with pytest.raises(ValueError, match="版本"):
        gov.verify_receipt(tmp_path, "example", entry)
