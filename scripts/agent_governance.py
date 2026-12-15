"""Phase 4 唯讀健康檢查。只核本機證據，不啟動產品或排程。"""
from __future__ import annotations

import ast
import hashlib
import json
import tomllib
from datetime import datetime
from pathlib import Path
from typing import Any

from scripts import document_context as ctx
from scripts import document_control as dc


def imports_changed(root: Path, candidate: str, modules: set[str]) -> bool:
    """只解析候選測試的靜態 import，無法判定時仍保留在完整清單。"""
    path = Path(candidate)
    if not modules or path.suffix != ".py" or path.parts[0] != "tests" or ".." in path.parts:
        return False
    try:
        if ctx.linked_path(root, candidate):
            return False
        source = ctx.bounded_bytes(root / path).decode("utf-8-sig")
        if not any(module.split(".")[0] in source for module in modules):
            return False
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import) and any(alias.name in modules for alias in node.names):
                return True
            if isinstance(node, ast.ImportFrom) and not node.level:
                if node.module in modules or any(f"{node.module}.{alias.name}" in modules for alias in node.names):
                    return True
    except (SyntaxError, ValueError, OSError, RecursionError):
        return False
    return False


def fingerprint(root: Path, path: str, *, strict: bool = False) -> str:
    target = root / path
    if ctx.linked_path(root, path):
        if strict:
            raise ValueError(f"不接受連結：{path}")
        return "link"
    if not target.exists():
        return "absent"
    info = target.stat()
    if target.is_file() and info.st_size <= 2_000_000 and (
        strict or target.suffix.lower() in {".py", ".json", ".md", ".toml", ".ps1", ".cmd", ".yaml", ".txt"}
    ):
        return hashlib.sha256(target.read_bytes()).hexdigest()
    if strict:
        raise ValueError(f"需另核非普通檔或大型來源：{path}")
    return f"metadata:{info.st_size}:{info.st_mtime_ns}"


def snapshot(root: Path) -> dict[str, list[str]]:
    return {p: [state, fingerprint(root, p)] for p, state in ctx.changes(root).items()}


def scope_report(root: Path, task: dict[str, Any]) -> dict[str, Any]:
    before = task["git_baseline"]
    now = snapshot(root)
    delta = {p for p in before.keys() | now.keys() if before.get(p) != now.get(p)}
    scope = {Path(p.replace("\\", "/")).as_posix() for p in task["scope_files"]}
    return {
        "head_changed": task["baseline_commit"] != ctx.git(root, "rev-parse", "HEAD").strip(),
        "preexisting_count": len(before), "changed_in_scope": sorted(delta & scope),
        "preexisting_in_scope": sorted(before.keys() & scope),
        "outside_scope_review": sorted(delta - scope), "unchanged_scope": sorted(scope - delta),
        "metadata_only": sorted(p for p in now if now[p][1].startswith(("metadata:", "link"))),
    }


def binding(root: Path, task_id: str) -> dict[str, Any]:
    relative = f"output/tasks/{task_id}/task.json"
    task = dc.read_json(dc._task_storage_path(root, relative, task_id=task_id))
    if task["task_id"] != task_id or not task["scope_files"]:
        raise ValueError("任務 ID 不符或缺修改範圍")
    return {"task_id": task_id, "head": ctx.git(root, "rev-parse", "HEAD").strip(),
            "files": {p: fingerprint(root, p, strict=True) for p in task["scope_files"]}}


def verify_receipt(root: Path, task_id: str, entry: dict[str, Any]) -> dict[str, float]:
    """逐案核對指令、時間、原始 log、程序終態與執行前後版本。"""
    relative = entry["evidence"].replace("\\", "/")
    path = dc._task_storage_path(root, relative, task_id=task_id, evidence=True)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
        raise ValueError("QA 收據雜湊不符")
    data = json.loads(raw)
    expected = binding(root, task_id)
    if (data["schema_version"] != "baldr-owned-python-validation.v1"
            or data.get("source_before") != expected or data.get("source_after") != expected):
        raise ValueError("QA 任務、HEAD 或修改檔版本不符")
    times: dict[str, float] = {}
    for row in data["results"]:
        name = row["name"]
        if (not dc.TASK_ID_PATTERN.fullmatch(name) or name in times
                or not row["command"] or row["command"][1:] != entry["cases"].get(name)):
            raise ValueError(f"QA 案例或命令不符：{name}")
        if (row["status"] != "pass" or row["return_code"] != 0 or row["timed_out"] is not False
                or row["error"] or row["termination_action"] or row["process_close_error"]
                or row["active_processes_before_close"] != 0 or row["remaining_job_pids_before_close"]
                or row["root_running_after_close"] is not False or row["process_tree_closed"] is not True
                or row["job_limits"]["readback_ok"] is not True):
            raise ValueError(f"QA 未通過或程序未排空：{name}")
        log = dc._task_storage_path(root, relative.rsplit("/", 1)[0] + "/" + name + ".log",
                                    task_id=task_id, evidence=True)
        if hashlib.sha256(log.read_bytes()).hexdigest() != row["log_sha256"]:
            raise ValueError(f"QA log 已變更：{name}")
        elapsed = datetime.fromisoformat(row["ended_at"]) - datetime.fromisoformat(row["started_at"])
        if elapsed.total_seconds() < 0:
            raise ValueError(f"QA 時間倒置：{name}")
        times[name] = round(elapsed.total_seconds(), 3)
    if not times or set(times) != set(entry["cases"]):
        raise ValueError("QA 案例缺件")
    return times


def platform_inventory(root: Path) -> dict[str, Any]:
    """只檢查平台宣告與本機來源，禁止輸出環境值或啟動服務。"""
    def read(path: str) -> str:
        if ctx.linked_path(root, path):
            raise ValueError(f"平台設定不接受連結：{path}")
        return ctx.bounded_bytes(root / path).decode("utf-8-sig")

    if "@./AGENTS.md" not in read("GEMINI.md").splitlines():
        raise ValueError("Gemini 缺共用入口")
    rules = ("00_project_entry", "10_development_execution", "20_documentation_sync", "30_git_safety")
    for rule in rules:
        header = read(f".agent/rules/{rule}.md").split("---", 2)
        if (len(header) != 3 or "trigger: model_decision" not in header[1].splitlines()
                or not any(line.startswith("description:") and line[12:].strip() for line in header[1].splitlines())):
            raise ValueError(f"平台適配缺觸發條件：{rule}")
    config = tomllib.loads(read(".codex/config.toml"))["mcp_servers"]
    plugin = json.loads(read(".agents/plugins/technical-analysis-tools/mcp_config.json"))["mcpServers"]
    if set(config) != set(plugin):
        raise ValueError("MCP 服務清冊不一致")
    inventory = {}
    for name, settings in config.items():
        enabled = settings.get("enabled")
        if not isinstance(enabled, bool):
            raise ValueError(f"MCP 未明示啟用狀態：{name}")
        args = plugin[name]["args"]
        methods = []
        if name.startswith("twstock-"):
            filename = Path(args[0].replace("\\", "/")).name
            tree = ast.parse(read(f"mcp_servers/{filename}"))
            methods = sorted(node.name for node in ast.walk(tree)
                             if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                             and any(isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute)
                                     and d.func.attr == "tool" for d in node.decorator_list))
            if not methods:
                raise ValueError(f"MCP 找不到工具宣告：{name}")
        inventory[name] = {"enabled": enabled, "declared_tools": methods}
    return {"mcp": inventory, "antigravity_rules": list(rules), "runtime_verified": False}


def health(root: Path, task_path: str | None = None) -> dict[str, Any]:
    catalog = dc.read_config(root, dc.ROLE_CATALOG)
    registry = "docs/agents/skills_registry.md"
    sources = [registry, "AGENTS.md", "GEMINI.md", "docs/agents/tool_capabilities.md",
               "docs/agents/antigravity/README.md", *catalog["roles"].values()]
    errors = []
    for name in ("baldr-product-workflow", "baldr-obsidian-workflow"):
        path = f".agents/skills/{name}/SKILL.md"
        sources.append(path)
        if ctx.linked_path(root, path):
            raise ValueError(f"Skill 不接受連結：{path}")
        header = (root / path).read_text(encoding="utf-8-sig").split("---", 2)
        if len(header) != 3 or f"name: {name}" not in header[1].splitlines() or "description:" not in header[1]:
            errors.append(f"Skill metadata 不符：{name}")
    text = (root / registry).read_text(encoding="utf-8-sig")
    for guide in catalog["roles"].values():
        if f"(./{Path(guide).name})" not in text:
            errors.append(f"角色入口缺件：{guide}")
        adapter = "tech_lead_agent.md" if Path(guide).name == "tech_lead.md" else Path(guide).name
        path = f"docs/agents/antigravity/{adapter}"
        sources.append(path)
        if ctx.linked_path(root, path) or f"(../{Path(guide).name})" not in (root / path).read_text(encoding="utf-8-sig"):
            errors.append(f"跨平台角色未引用共用卡：{adapter}")
    for path in sorted(dc.QUANT_PATHS):
        result = dc.route(root, kind="implementation", changed=[path])
        if not (root / path).is_file() or not {"lookahead", "decimal_or_integer", "source_qualification"} <= set(result["gates"]):
            errors.append(f"金融防線缺件：{path}")
    report = dc.check(root, paths=sources, task_path=task_path)
    errors.extend(report["errors"])
    errors.extend(ctx.check_metadata(root))
    report.update(schema_version="baldr-governance-health.v1", errors=errors, platforms=platform_inventory(root),
                  quant_targets=len(dc.QUANT_PATHS), profiles=len(catalog["qa_profiles"]))
    if task_path:
        task_id = dc._task_path_parts(task_path)[2]
        task = dc.read_json(dc._task_storage_path(root, task_path, task_id=task_id))
        if "git_baseline" in task:
            scope = scope_report(root, task)
            report["scope"] = scope
            if scope["head_changed"]:
                errors.append("HEAD 已變更，需重新核對基準")
            delta = scope["changed_in_scope"] + scope["outside_scope_review"]
            candidates = [p for p in delta if p.endswith(".py") and not p.startswith("tests/") and
                          (dc.match_paths([p], catalog["financial_paths"]) or p in dc.QUANT_PATHS
                           or any(term in p.lower() for term in ("backtest", "strategy", "portfolio", "vcp", "factor")))]
            report["financial_review"] = sorted(set(candidates) - dc.QUANT_PATHS)
        else:
            report["scope"] = {"unknown": "舊任務缺 Git 基準"}
        report["timings_seconds"] = {
            item["name"]: verify_receipt(root, task_id, item)
            for item in task["verification"] if item.get("format") == "bounded"
        }
    report["review_required"] = bool(task_path and (
        report["scope"].get("unknown") or report["scope"].get("outside_scope_review")
        or report.get("financial_review")))
    report["passed"] = not errors
    return report
