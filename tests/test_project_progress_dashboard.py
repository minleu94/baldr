"""Baldr 專案控制中心的來源投影與刷新契約測試。"""

from __future__ import annotations

import json
import re
import sys
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread
from unittest.mock import MagicMock, patch
from urllib.parse import unquote, urlsplit

from project_progress_dashboard import serve_dashboard
from project_progress_dashboard import control_center
from project_progress_dashboard.control_center import (
    REPO_ROOT,
    _criterion_statuses,
    _roadmap_items,
    _snapshot_assessments,
    _snapshot_gate_states,
    _stable_item_id,
    build_project_control,
    markdown_line_anchors,
)


def test_release_candidate_and_formal_tag_are_separate() -> None:
    control = build_project_control()

    assert any(item["tag"] == "v1.0.0" for item in control["release"]["formal"])
    candidate = control["release"]["candidate"]
    assert candidate["buildId"] == "2026.10.21+06a4e1c15ed9"
    assert candidate["sourceCommit"] == "06a4e1c15ed9"
    assert candidate["status"] != "正式 Release"
    assert "V2_FINAL_RC_AUTOMATED_VERIFIED" in candidate["qa"]
    assert "OWNER_UAT_NOT_PERFORMED" in candidate["qa"]
    assert control["conflicts"]


def test_all_maturity_versions_are_loaded_and_unmapped_claims_stay_unknown() -> None:
    control = build_project_control()

    assert [item["version"] for item in control["versions"]] == [
        "V2.1", "V2.2", "V2.3", "V2.4", "V2.5", "V3.0", "V3.1", "V3.2", "V3.3", "V4.0"
    ]
    assert [item["id"] for item in control["gates"]] == [str(value) for value in range(8)]
    assert control["versions"][-1]["title"] == "Evidence-Validated Investment Decision System"
    assert all(item["state"] in {"proven", "unmet", "unknown"} for version in control["versions"] for item in [*version["capabilityStatuses"], *version["acceptanceStatuses"]])

    v21 = control["versions"][0]
    assert v21["maturityState"] == "unknown"
    assert all(item["state"] == "unknown" for item in v21["capabilityStatuses"])
    assert not v21["evidenceSources"]

    v22 = control["versions"][1]
    assert v22["maturityState"] == "unmet"
    assert any(item["state"] == "unmet" and "weekly periods" in item["criterion"] for item in v22["capabilityStatuses"])
    assert v22["acceptanceStatuses"][0]["state"] == "unknown"
    assert all(not item["gates"] for item in control["versions"])


def test_gate_overview_is_snapshot_driven_and_exit_criteria_require_exact_claims() -> None:
    control = build_project_control()
    gates = {item["id"]: item for item in control["gates"]}

    assert gates["0"]["state"] == "accepted_limited"
    assert gates["1"]["state"] == "accepted_limited"
    assert all(item["state"] == "unknown" for item in gates["0"]["criterionStatuses"])
    assert all(item["state"] == "unknown" for item in gates["1"]["criterionStatuses"])

    gate2 = gates["2"]
    assert gate2["state"] == "in_progress"
    assert gate2["achievedEvidence"]
    assert [item["state"] for item in gate2["criterionStatuses"]] == ["unmet", "unknown", "unknown"]
    operating_loop = gate2["criterionStatuses"][0]
    assert operating_loop["evidenceNote"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", gate2["assessedAt"])
    gate2_action = next(item for item in control["nextActions"] if item["id"] == "gate2-runbook-evidence")
    assert gate2_action["phase"] == "now"
    assert gate2["nextWork"] == gate2_action["next"]

    gate3 = gates["3"]
    assert gate3["state"] == "in_progress"
    assert gate3["achievedEvidence"]
    assert any(item["state"] == "unmet" for item in gate3["criterionStatuses"])

    gate7 = gates["7"]
    assert "ML challenger" in gate7["goal"]
    assert any("Gate 5" in dependency for dependency in gate7["dependencies"])
    assert gate7["criterionStatuses"]
    assert all(item["state"] == "unknown" for item in gate7["criterionStatuses"])
    assert all("不等於" not in item["statusSummary"] for item in gates.values())


def test_gate_summaries_and_evidence_are_scoped_to_their_own_gate() -> None:
    control = build_project_control()
    gates = {item["id"]: item for item in control["gates"]}
    evidence_hrefs = {
        gate_id: {source["href"] for source in gate["evidence"]}
        for gate_id, gate in gates.items()
    }

    assert "Gate 1" not in gates["0"]["statusSummary"]
    assert "Gate 0" not in gates["1"]["statusSummary"]
    assert "Owner 原生 GUI UAT" in gates["1"]["statusSummary"]
    assert "Gate 3" not in gates["2"]["statusSummary"]
    assert "Gate 2" not in gates["3"]["statusSummary"]
    assert not any("BALDR_GATE1_DAILY_E2E" in href for href in evidence_hrefs["0"])
    assert any("BALDR_GATE1_DAILY_E2E" in href for href in evidence_hrefs["1"])
    assert any("SAFE_REFACTORING_MASTER_REPORT" in href for href in evidence_hrefs["0"])

    assert "2330" not in gates["3"]["nextWork"]
    assert "3712" not in gates["3"]["nextWork"]
    assert "自然交易日" in gates["3"]["nextWork"]


def _synthetic_snapshot(date: str, next_step: str) -> str:
    return f"""# 合成 Snapshot
狀態盤點截至 {date}
| ID | Gate | 階段 | 下一棒 | 狀態 | 工作項目 | 卡點 | 下一步 | 證據 |
|---|---|---|---|---|---|---|---|---|
| `fixture-paper` | 2 | `now` | `codex` | `blocked` | 合成研究 | 等待原件 | {next_step} | [原始證據](../06_qa/example.md#proof) |
| `fixture-source` | 3 | `waiting` | `external` | `waiting` | 合成來源 | 等待資料 | 重核來源 | [來源](../06_qa/example.md) |
| `fixture-unknown` | 3 | `later` | `unknown` | `open` | 未定責任 | 缺少分派 | 保留未知 | [來源](../06_qa/example.md) |
"""


def test_snapshot_next_actions_are_the_refreshed_owner_and_blocker_source() -> None:
    original_read = control_center._read
    snapshot = _synthetic_snapshot("2026-01-02", "核對甲版本")
    with patch.object(control_center, "_read", side_effect=lambda path: snapshot if path == control_center.SNAPSHOT else original_read(path)):
        control = build_project_control()
    actions = control["nextActions"]
    gate2 = next(item for item in actions if item["id"] == "fixture-paper")

    assert len(actions) == 3
    assert gate2["ownerType"] == "codex"
    assert gate2["phase"] == "now"
    assert gate2["stateCode"] == "blocked"
    assert gate2["state"] == "等待原件"
    assert gate2["next"] == "核對甲版本"
    assert gate2["evidence"][0]["href"] == "../docs/06_qa/example.md#proof"
    assert {item["ownerType"] for item in actions} == {"codex", "external", "unknown"}
    assert control["asOf"] == "2026-01-02"
    assert control["snapshotEntries"] == [
        {"id": item["id"], "date": control["asOf"], "text": f"{item['label']}：{item['state']}。下一步：{item['next']}", "ownerType": item["ownerType"], "gate": item["gate"], "evidence": item["evidence"]}
        for item in actions
    ]


def test_criterion_matching_is_exact_and_missing_criteria_fail_closed() -> None:
    claim = {
        "id": "c1", "type": "gate-criterion", "scopeId": "2",
        "criterionKey": "evidence loop can repeat", "state": "proven", "status": "已證實",
        "assessedAt": "2026-11-04", "scopeNote": "只涵蓋單一 dry-run。", "evidence": [],
    }
    exact, near_miss = _criterion_statuses("gate", "2", ["Evidence loop can repeat", "Evidence loop can repeat with review"], [claim])

    assert exact["state"] == "proven"
    assert near_miss["state"] == "unknown"
    assert "不從 Gate 狀態" in near_miss["evidenceNote"]


def test_snapshot_gate_with_limited_acceptance_and_engineering_progress_keeps_both_scopes() -> None:
    snapshot = """### 狀態分類與全域驗收總覽
| 狀態分類 | 涵義與判準 | 目前適用項目摘要 |
|---|---|---|
| **已驗收（限定範圍）** | 範圍 A | **Gate 2** — Owner UAT scope |
| **已實作／工程驗證通過（待 Gate 或真人 UAT）** | 範圍 B | **Gate 2** — engineering-verified scope |
"""
    states, warnings = _snapshot_gate_states(snapshot)

    assert states["2"]["state"] == "accepted_limited"
    assert "已驗收" in states["2"]["status"]
    assert "已實作" in states["2"]["status"]
    assert "Owner UAT scope" in states["2"]["summary"]
    assert "engineering-verified scope" in states["2"]["summary"]
    assert not warnings


def test_snapshot_gate_with_incompatible_classifications_becomes_unknown() -> None:
    snapshot = """### 狀態分類與全域驗收總覽
| 狀態分類 | 涵義與判準 | 目前適用項目摘要 |
|---|---|---|
| **已驗收（限定範圍）** | 範圍 A | **Gate 2** |
| **路線圖後續／條件式** | 範圍 B | **Gate 2** |
"""
    states, warnings = _snapshot_gate_states(snapshot)

    assert states["2"]["state"] == "unknown"
    assert "Gate 2 重複" in warnings[0]


def test_duplicate_assessment_ids_do_not_create_a_trusted_claim() -> None:
    snapshot = """| Claim ID | 類型 | 範圍 | 權威條件（原文） | 狀態 | 評估日期 | 範圍／判讀 | 證據 |
|---|---|---|---|---|---|---|---|
| `same` | `gate-criterion` | `2` | Exact condition | `proven` | `2026-11-04` | first | [QA](../06_qa/example.md) |
| `same` | `gate-criterion` | `2` | Exact condition | `unmet` | `2026-11-04` | conflicting | [QA](../06_qa/example.md) |
"""
    claims, warnings = _snapshot_assessments(snapshot)
    status = _criterion_statuses("gate", "2", ["Exact condition"], claims)[0]

    assert status["state"] == "unknown"
    assert any("重複" in warning for warning in warnings)


def test_roadmap_ids_do_not_depend_on_row_order_and_rename_is_orphan_safe() -> None:
    product_prefix = "## 13. 輔助工具 Roadmap\n\n| 工具 | 目的 | 最早 Gate | 邊界 |\n|---|---|---|---|\n"
    rows = [
        "| Alpha Tool | alpha purpose | Gate 2 | no write |",
        "| Beta Tool | beta purpose | Gate 3 | read only |",
    ]
    first = _roadmap_items([], "", product_prefix + "\n".join(rows))
    reordered = _roadmap_items([], "", product_prefix + "\n".join(reversed(rows)))
    renamed_id = _stable_item_id("product-tool", "docs/00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#13-輔助工具-roadmap", "Renamed Alpha")
    by_title = {item["title"]: item["id"] for item in first}

    assert by_title == {item["title"]: item["id"] for item in reordered}
    assert by_title["Alpha Tool"] != renamed_id
    assert all(item["sourceId"] == item["title"] for item in first)


def test_refresh_payload_uses_project_control_and_does_not_call_gemini() -> None:
    original_read = control_center._read
    snapshot = [_synthetic_snapshot("2026-01-02", "核對甲版本")]
    with (
        patch.object(control_center, "_read", side_effect=lambda path: snapshot[0] if path == control_center.SNAPSHOT else original_read(path)),
        patch.object(serve_dashboard, "snapshot_entries", return_value=("舊日期", [{"text": "舊內容"}])),
        patch.object(serve_dashboard, "read_ml_evidence", return_value={"h20": {}, "allocation": {}}),
        patch.object(serve_dashboard, "read_storage_status", return_value={"inventoryAvailable": False, "locations": [], "artifacts": []}),
        patch.object(serve_dashboard, "gemini_settings", return_value=(None, "test-model")),
        patch.object(serve_dashboard, "urlopen", side_effect=AssertionError("刷新資料不得呼叫 Gemini")),
    ):
        payload = serve_dashboard.build_refresh_payload()
        snapshot[0] = _synthetic_snapshot("2026-02-03", "核對乙版本")
        refreshed = serve_dashboard.build_refresh_payload()

    assert payload["schema"] == "baldr-dashboard-refresh.v1"
    assert payload["projectControl"]["asOf"] == "2026-01-02"
    assert refreshed["projectControl"]["asOf"] == "2026-02-03"
    assert refreshed["snapshot"]["latestDate"] == "2026-02-03"
    assert refreshed["projectControl"]["nextActions"][0]["next"] == "核對乙版本"
    assert refreshed["snapshot"]["entries"] == refreshed["projectControl"]["snapshotEntries"]
    assert len(payload["projectControl"]["gates"]) == 8
    assert len(payload["projectControl"]["versions"]) == 10
    assert payload["snapshot"]["entries"] == payload["projectControl"]["snapshotEntries"]


def test_owner_state_api_persists_across_ports_and_rejects_cross_origin(tmp_path: Path) -> None:
    state_file = tmp_path / "owner-state.json"
    payload = {
        "schema": serve_dashboard.PERSONAL_STATE_SCHEMA,
        "tracking": {"overview": {"status": "進行中", "note": "Owner local note"}},
        "roadmapDraft": {
            "schema": "baldr-roadmap-draft.v2",
            "sourceManifest": {},
            "items": {
                "maturity:V2.2": {
                    "status": "owner_approved", "priority": 1, "targetVersion": "V2.2", "note": "planning only",
                    "sourceId": "V2.2", "sourceTitle": "Evidence Operations", "sourceHref": "../docs/00_core/VERSION_ROADMAP_V2_1_TO_V4_0.md",
                }
            },
        },
    }

    def start_server() -> tuple[ThreadingHTTPServer, Thread]:
        server = ThreadingHTTPServer(("127.0.0.1", 0), serve_dashboard.DashboardHandler)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def stop_server(server: ThreadingHTTPServer, thread: Thread) -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    with patch.object(serve_dashboard, "PERSONAL_STATE_FILE", state_file):
        first, first_thread = start_server()
        first_port = int(first.server_address[1])
        try:
            connection = HTTPConnection("127.0.0.1", first_port, timeout=2)
            connection.request("GET", "/api/ping")
            ping = json.loads(connection.getresponse().read().decode("utf-8"))
            assert ping["projectSourcesReadOnly"] is True
            assert ping["personalStateSchema"] == serve_dashboard.PERSONAL_STATE_SCHEMA
            connection.request("GET", "/api/personal-state")
            initial = json.loads(connection.getresponse().read().decode("utf-8"))
            assert initial["exists"] is False

            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            connection.request(
                "PUT", "/api/personal-state", body,
                headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{first_port}"},
            )
            saved = json.loads(connection.getresponse().read().decode("utf-8"))
            assert saved["exists"] is True
            assert saved["tracking"] == payload["tracking"]
            assert saved["roadmapDraft"]["items"]["maturity:V2.2"]["status"] == "owner_approved"
            connection.close()

            rejected = HTTPConnection("127.0.0.1", first_port, timeout=2)
            rejected.request(
                "PUT", "/api/personal-state", body,
                headers={"Content-Type": "application/json", "Origin": "https://untrusted.example"},
            )
            assert rejected.getresponse().status == 403
            rejected.close()
        finally:
            stop_server(first, first_thread)

        second, second_thread = start_server()
        try:
            assert int(second.server_address[1]) != first_port
            connection = HTTPConnection("127.0.0.1", int(second.server_address[1]), timeout=2)
            connection.request("GET", "/api/personal-state")
            loaded = json.loads(connection.getresponse().read().decode("utf-8"))
            assert loaded["exists"] is True
            assert loaded["tracking"] == payload["tracking"]
            assert loaded["roadmapDraft"]["items"] == payload["roadmapDraft"]["items"]
            connection.close()
        finally:
            stop_server(second, second_thread)

    assert state_file.is_file()
    assert "project_progress_dashboard/.dashboard-state/" in (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")


def test_owner_state_rejects_unsupported_statuses_and_external_source_paths(tmp_path: Path) -> None:
    bad_states = [
        {"schema": serve_dashboard.PERSONAL_STATE_SCHEMA, "tracking": {"overview": {"status": "complete"}}, "roadmapDraft": {"schema": "baldr-roadmap-draft.v2", "items": {}}},
        {"schema": serve_dashboard.PERSONAL_STATE_SCHEMA, "tracking": {}, "roadmapDraft": {"schema": "baldr-roadmap-draft.v2", "items": {"candidate:x": {"status": "candidate", "priority": 1, "targetVersion": "", "note": "", "sourceId": "x", "sourceTitle": "X", "sourceHref": "../../secrets.txt"}}}},
    ]
    with patch.object(serve_dashboard, "PERSONAL_STATE_FILE", tmp_path / "owner-state.json"):
        for raw in bad_states:
            try:
                serve_dashboard.write_personal_state(raw)
            except ValueError:
                pass
            else:
                raise AssertionError("無效的個人狀態必須拒絕保存")
        assert not serve_dashboard.PERSONAL_STATE_FILE.exists()


def test_default_port_uses_stable_fallback_and_waits_for_ready_before_open(capsys: object) -> None:
    events: list[str] = []
    serve_started = Event()
    stop_server = Event()

    class FakeServer:
        def __init__(self, address: tuple[str, int], handler: object) -> None:
            self.server_address = address
            self.request_loop_ready = serve_started

        def serve_forever(self) -> None:
            events.append("serve")
            serve_started.set()
            stop_server.wait(timeout=2)

        def shutdown(self) -> None:
            events.append("shutdown")
            stop_server.set()

        def server_close(self) -> None:
            events.append("close")

    def server_factory(address: tuple[str, int], handler: object) -> FakeServer:
        events.append(f"bind:{address[1]}")
        if address[1] == 8767:
            raise OSError("reserved")
        return FakeServer(address, handler)

    def open_browser(url: str) -> None:
        assert serve_started.is_set(), "browser must open only after the HTTP request loop starts"
        events.append("browser")
        assert url == "http://127.0.0.1:8768/project_progress_dashboard/index.html"
        raise KeyboardInterrupt

    with patch.object(sys, "argv", ["serve_dashboard.py", "--open"]), patch.object(
        serve_dashboard, "local_dashboard_ping", return_value=None
    ), patch.object(serve_dashboard, "DashboardHTTPServer", side_effect=server_factory) as factory, patch.object(
        serve_dashboard.webbrowser, "open_new_tab", side_effect=open_browser
    ):
        serve_dashboard.main()

    assert [call.args[0] for call in factory.call_args_list] == [("127.0.0.1", 8767), ("127.0.0.1", 8768)]
    assert events.index("serve") < events.index("browser") < events.index("shutdown")
    assert events[-1] == "close"
    assert "已改用連接埠 8768" in capsys.readouterr().out


def test_default_port_falls_back_to_os_assigned_port_when_fixed_ports_are_unavailable(capsys: object) -> None:
    class FakeServer:
        def __init__(self, address: tuple[str, int], handler: object) -> None:
            self.server_address = (address[0], address[1] or 54321)

        def serve_forever(self) -> None:
            raise KeyboardInterrupt

        def server_close(self) -> None:
            pass

    def server_factory(address: tuple[str, int], handler: object) -> FakeServer:
        if address[1] in {8767, 8768}:
            raise OSError("reserved")
        return FakeServer(address, handler)

    with patch.object(sys, "argv", ["serve_dashboard.py"]), patch.object(
        serve_dashboard, "DashboardHTTPServer", side_effect=server_factory
    ) as factory:
        serve_dashboard.main()

    assert [call.args[0] for call in factory.call_args_list] == [
        ("127.0.0.1", 8767),
        ("127.0.0.1", 8768),
        ("127.0.0.1", 0),
    ]
    assert "已改用作業系統分配的連接埠 54321" in capsys.readouterr().out


def test_ai_context_sanitizer_keeps_dynamic_gate_and_owner_evidence_bounded() -> None:
    raw = {
        "refreshedAt": "2026-11-04T12:00:00-08:00", "asOf": "2026-11-04",
        "repository": {"branch": "dev", "commit": "abc", "dirtyCount": 3, "private": "drop"},
        "routeSchema": {"groups": [], "routes": []}, "snapshot": {"latestDate": "2026-11-04", "entries": []},
        "refreshDiff": {"baselineFound": True, "changedSources": ["blockerCards"], "unchangedSources": ["routes"]},
        "previousStatus": {"blockerCards": {"old": "summary"}},
        "ml": {"h20": {}, "allocation": {}},
        "storage": {"inventoryAvailable": True, "locations": [{"name": "root", "freeBytes": 123, "status": "ok"}]},
        "gates": [{"id": "2", "status": "進行中", "criterionStatuses": [{"state": "unmet", "criterion": "condition"}], "extra": "drop"}],
        "versions": [{"version": "V2.2", "maturityState": "unmet", "capabilityStatuses": [{"state": "unmet"}]}],
        "blockers": [{"id": "a1", "label": "current", "ownerType": "codex", "evidence": [{"label": "QA", "href": "../docs/06_qa/example.md"}]}],
        "routes": [{"id": "overview", "label": "Overview", "services": ["service"], "sources": ["source"], "gaps": ["gap"]}],
    }
    context = serve_dashboard.sanitize_insight_context(raw)

    assert context["gates"][0]["criterionStatuses"][0]["state"] == "unmet"
    assert context["versions"][0]["maturityState"] == "unmet"
    assert context["blockers"][0]["evidence"][0]["label"] == "QA"
    assert "freeBytes" not in json.dumps(context)
    assert "extra" not in context["gates"][0]


def _ai_context(changed_source: str) -> dict[str, object]:
    return {
        "refreshedAt": "2026-11-04T12:00:00-08:00", "asOf": "2026-11-04",
        "repository": {"branch": "dev", "commit": "abc", "dirtyCount": 1},
        "routeSchema": {"groups": [], "routes": []}, "snapshot": {"latestDate": "2026-11-04", "entries": []},
        "refreshDiff": {"baselineFound": True, "changedSources": [changed_source], "unchangedSources": []},
        "previousStatus": {changed_source: {"old": "status"}}, "ml": {"h20": {}, "allocation": {}},
        "storage": {"inventoryAvailable": False, "inventoryStatus": "not available", "locations": [], "artifacts": []},
        "gates": [], "versions": [], "blockers": [], "routes": [],
    }


def test_gemini_server_cache_keys_include_comparison_context_and_never_reach_network_in_test() -> None:
    class FakeResponse:
        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *_: object) -> None:
            return None

        def read(self, _limit: int) -> bytes:
            answer = {"summary": "目前狀態已核對。", "confidence": "中", "changes": [], "next_actions": [], "review_flags": []}
            return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(answer, ensure_ascii=False)}]}}]}).encode("utf-8")

    serve_dashboard._AI_INSIGHT_CACHE.clear()
    serve_dashboard._AI_FAILURE_COOLDOWNS.clear()
    network = MagicMock(return_value=FakeResponse())
    try:
        with patch.object(serve_dashboard, "gemini_settings", return_value=("test-key", "test-model")), patch.object(serve_dashboard, "urlopen", network):
            first = serve_dashboard.generate_ai_insight(_ai_context("blockerCards"))
            second = serve_dashboard.generate_ai_insight(_ai_context("blockerCards"))
            changed_comparison = serve_dashboard.generate_ai_insight(_ai_context("gateCards"))
            repeated_comparison = serve_dashboard.generate_ai_insight(_ai_context("gateCards"))
    finally:
        serve_dashboard._AI_INSIGHT_CACHE.clear()
        serve_dashboard._AI_FAILURE_COOLDOWNS.clear()

    assert first["status"] == "ready" and not first["cached"]
    assert second["cached"] is True
    assert changed_comparison["status"] == "ready" and not changed_comparison["cached"]
    assert repeated_comparison["cached"] is True
    assert network.call_count == 2


def test_dashboard_ui_refresh_and_owner_draft_contracts_are_explicit() -> None:
    html = (REPO_ROOT / "project_progress_dashboard" / "index.html").read_text(encoding="utf-8")
    expected = {"overview", "map", "gaps", "ml", "storage", "keys", "control"}

    assert {view for view in expected if f'data-view="{view}"' in html} == expected
    assert all(f'id="view-{view}"' in html for view in expected)
    assert 'id="refreshStatus"' in html
    assert 'id="gateAsOf"' in html
    assert 'id="gateMainlineTitle"' in html
    assert 'id="gate1FlowStatus"' in html
    assert "狀態盤點截至 2026-11-02" not in html
    assert "Owner 於 2026-11-02 接受 Gate 1" not in html
    assert "最近有證據的進展" not in html
    assert "未連本機服務時，此區使用 HTML 內嵌" not in html
    assert ".source-links a { min-width: 0; overflow-wrap: anywhere; }" in html
    assert ".gate-card h3, .gate-card p, .gate-next, .gate-state { min-width: 0; overflow-wrap: anywhere; }" in html
    assert 'id="importRoadmapFile"' in html
    assert 'id="exportRoadmap"' in html
    assert 'requestAiInsight(refreshSequence)' in html
    assert "context.refreshDiff.baselineFound && !categories.length" in html
    assert "baldr-roadmap-draft.v2" in html
    assert 'value="owner_approved"' in html
    assert 'if (status === "owner_approved"' in html
    assert "不會改寫正式 Roadmap、承諾發布日期或啟動任何 Agent" in html
    assert 'fetch("/api/personal-state", {method:"PUT"' in html
    assert 'fetch("/api/personal-state", {cache:"no-store"})' in html
    assert 'data.blockers.filter' not in html
    assert 'item.id === "0" || item.id === "1"' not in html


def test_all_generated_control_evidence_links_resolve_to_source_headings() -> None:
    def collect_hrefs(value: object) -> list[str]:
        if isinstance(value, dict):
            result = [item for key, item in value.items() if key == "href" and isinstance(item, str)]
            return result + [href for item in value.values() for href in collect_hrefs(item)]
        if isinstance(value, list):
            return [href for item in value for href in collect_hrefs(item)]
        return []

    hrefs = set(collect_hrefs(build_project_control()))
    local_links = [urlsplit(href) for href in hrefs if urlsplit(href).scheme not in {"http", "https", "mailto"}]
    assert len(local_links) >= 20
    for link in local_links:
        target = (REPO_ROOT / "project_progress_dashboard" / unquote(link.path)).resolve()
        assert target.is_file(), link.geturl()
        if link.fragment:
            anchors = {anchor for _, ids in markdown_line_anchors(target.read_text(encoding="utf-8-sig")) for anchor in ids}
            assert unquote(link.fragment) in anchors, link.geturl()


def test_markdown_anchors_include_explicit_ids_but_exclude_missing_and_code():
    text = '# 標題\n<a id="explicit-id"></a>\n```html\n<a id="code-only"></a>\n```\n'
    anchors = {anchor for _, ids in markdown_line_anchors(text) for anchor in ids}
    assert {"標題", "explicit-id"} <= anchors
    assert "missing" not in anchors
    assert "code-only" not in anchors


def test_markdown_http_response_contains_safe_navigable_anchors(tmp_path, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "evidence.md").write_text(
        '# 標題\n<a id="proof"></a>\n證據段落\n<script>alert(1)</script>\n', encoding="utf-8"
    )
    monkeypatch.setattr(serve_dashboard, "REPO_ROOT", tmp_path)
    server = ThreadingHTTPServer(("127.0.0.1", 0), serve_dashboard.DashboardHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = HTTPConnection("127.0.0.1", server.server_address[1], timeout=2)
        connection.request("GET", "/docs/evidence.md")
        response = connection.getresponse()
        html = response.read().decode("utf-8")
        assert response.status == 200
        assert response.getheader("Content-Type").startswith("text/html")
        assert 'id="標題"' in html and 'id="proof"' in html
        assert html.index('id="proof"') < html.index("證據段落")
        assert "<script>" not in html and "&lt;script&gt;" in html
        assert "default-src 'none'" in response.getheader("Content-Security-Policy")
        connection.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
