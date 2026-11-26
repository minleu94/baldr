"""以唯讀方式整理版本、Gate 與 Roadmap 來源，供專案 Dashboard 顯示。"""

from __future__ import annotations

from datetime import datetime
import hashlib
from html.parser import HTMLParser
import re
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import quote


REPO_ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = REPO_ROOT / "docs/00_core/PROJECT_SNAPSHOT.md"
PRODUCT_ROADMAP = REPO_ROOT / "docs/00_core/PRODUCT_ROADMAP_POST_REFACTOR.md"
ENGINEERING_ROADMAP = REPO_ROOT / "docs/00_core/ROADMAP_6M_ENGINEERING.md"
MATURITY_ROADMAP = REPO_ROOT / "docs/00_core/VERSION_ROADMAP_V2_1_TO_V4_0.md"
V2_CLOSEOUT = REPO_ROOT / "docs/06_qa/BALDR_V2_RELEASE_CLOSEOUT_20261021.md"
V1_RELEASE_QA = REPO_ROOT / "docs/09_archive/V1_RELEASE_CHECKLIST_2026_06_30.md"
GATE0_CLOSEOUT = REPO_ROOT / "docs/09_archive/SAFE_REFACTORING_MASTER_REPORT_2026_07_12.md"


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except OSError:
        return ""


def _source(path: Path, label: str, anchor: str = "") -> dict[str, str]:
    try:
        modified = datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        modified, digest = "未知", ""
    relative = path.relative_to(REPO_ROOT).as_posix()
    href = "../" + quote(relative, safe="/#._-()") + ("#" + quote(anchor, safe="-._") if anchor else "")
    return {"label": label, "href": href, "modifiedAt": modified, "sha256": digest}


def _heading_slug(title: str) -> str:
    title = re.sub(r"[`*_]", "", title).strip().casefold()
    title = re.sub(r"[^\w\- ]", "", title, flags=re.UNICODE)
    return re.sub(r"\s+", "-", title).strip("-")


class _ExplicitAnchorParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self.ids.extend(value for name, value in attrs if name == "id" and value)


def markdown_line_anchors(text: str) -> list[tuple[str, list[str]]]:
    """找出可導覽的標題與明示錨點；程式碼區塊內的文字不是錨點。"""
    result: list[tuple[str, list[str]]] = []
    fence = ""
    for line in text.splitlines(keepends=True):
        match_fence = re.match(r"^\s*(`{3,}|~{3,})", line)
        if match_fence:
            marker = match_fence.group(1)
            if not fence:
                fence = marker
            elif marker[0] == fence[0] and len(marker) >= len(fence):
                fence = ""
            result.append((line, []))
            continue
        ids: list[str] = []
        if not fence:
            heading = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line.rstrip("\r\n"))
            if heading:
                ids.append(_heading_slug(heading.group(1)))
            parser = _ExplicitAnchorParser()
            parser.feed(line)
            ids.extend(parser.ids)
        result.append((line, ids))
    return result


def _heading_anchor(text: str, title_prefix: str) -> str:
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match and match.group(1).startswith(title_prefix):
            return _heading_slug(match.group(1))
    return ""


def _sections(text: str, heading_pattern: re.Pattern[str], level: int) -> list[tuple[str, str]]:
    lines = text.splitlines()
    headings: list[tuple[int, str, int]] = []
    for index, line in enumerate(lines):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match:
            headings.append((index, match.group(2), len(match.group(1))))
    result: list[tuple[str, str]] = []
    for pos, (start, title, depth) in enumerate(headings):
        if depth != level or not heading_pattern.search(title):
            continue
        end = len(lines)
        for next_start, _, next_depth in headings[pos + 1 :]:
            if next_depth <= depth:
                end = next_start
                break
        result.append((title, "\n".join(lines[start + 1 : end]).strip()))
    return result


def _subsection(text: str, label: str) -> str:
    lines = text.splitlines()
    start = None
    depth = 0
    for index, line in enumerate(lines):
        match = re.match(r"^(#{1,6})\s+(.+?)\s*$", line)
        if match and match.group(2).strip().casefold() == label.casefold():
            start, depth = index + 1, len(match.group(1))
            break
    if start is None:
        return ""
    end = len(lines)
    for index in range(start, len(lines)):
        match = re.match(r"^(#{1,6})\s+", lines[index])
        if match and len(match.group(1)) <= depth:
            end = index
            break
    return "\n".join(lines[start:end]).strip()


def _label_block(text: str, label: str) -> str:
    lines = text.splitlines()
    start = None
    for index, line in enumerate(lines):
        plain = re.sub(r"[*`_]", "", line).strip()
        if re.match(rf"^{re.escape(label)}[：:]", plain):
            start = index
            break
    if start is None:
        return ""
    collected = [lines[start].split("：", 1)[-1].split(":", 1)[-1].strip()]
    for line in lines[start + 1 :]:
        plain = re.sub(r"[*`_]", "", line).strip()
        if re.match(r"^(?:Closeout Gate|最低能力|最低證據|最低成立條件|必要治理|方法次序|目的)[：:]", plain):
            break
        if line.startswith("### "):
            break
        collected.append(line)
    return "\n".join(collected).strip()


def _bullets(text: str) -> list[str]:
    return [re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line).strip() for line in text.splitlines() if re.match(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", line) and line.strip()]


def _markdown_links(text: str, base_file: Path) -> list[dict[str, str]]:
    links: list[dict[str, str]] = []
    for label, target in re.findall(r"\[([^\]]+)\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "mailto:")):
            href = target
        else:
            path_part, _, anchor = target.partition("#")
            resolved = (base_file.parent / path_part).resolve() if path_part else base_file.resolve()
            try:
                relative = resolved.relative_to(REPO_ROOT).as_posix()
            except ValueError:
                continue
            href = "../" + quote(relative, safe="/#._-()") + ("#" + quote(anchor, safe="-._") if anchor else "")
        links.append({"label": label.strip(), "href": href})
        if len(links) >= 12:
            break
    return links


def _plain_markdown(text: str) -> str:
    """Remove inline Markdown syntax while keeping readable source text."""
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*`]+", "", text)
    text = re.sub(r"(?<!\w)_|_(?!\w)", "", text)
    text = re.sub(r"(?m)^\s*[-+]\s+", "", text)
    return re.sub(r"\s+", " ", text).strip()


_ASSESSMENT_STATES = {"proven", "unmet", "unknown"}
_ASSESSMENT_LABELS = {"proven": "已證實", "unmet": "尚未滿足", "unknown": "未知"}
_ASSESSMENT_TYPES = {"gate-evidence", "gate-criterion", "maturity-criterion", "maturity-closeout"}


def _table_cells(line: str) -> list[str] | None:
    stripped = line.strip()
    if not stripped.startswith("|") or not stripped.endswith("|"):
        return None
    return [cell.strip() for cell in stripped[1:-1].split("|")]


def _table_rows(text: str, headers: tuple[str, ...]) -> tuple[list[list[str]], list[str]]:
    expected = tuple(header.casefold() for header in headers)
    lines = text.splitlines()
    header_index = next(
        (index for index, line in enumerate(lines) if tuple(cell.casefold() for cell in (_table_cells(line) or [])) == expected),
        None,
    )
    if header_index is None:
        return [], ["找不到欄位契約：" + " / ".join(headers)]
    separator = _table_cells(lines[header_index + 1]) if header_index + 1 < len(lines) else None
    if separator is None or len(separator) != len(headers) or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in separator):
        return [], ["表格分隔列不符合欄位契約：" + " / ".join(headers)]
    rows: list[list[str]] = []
    errors: list[str] = []
    for line_number, line in enumerate(lines[header_index + 2 :], start=header_index + 3):
        cells = _table_cells(line)
        if cells is None:
            break
        if len(cells) != len(headers):
            errors.append(f"第 {line_number} 列欄位數不符")
            continue
        rows.append(cells)
    return rows, errors


def _criterion_key(value: str) -> str:
    return re.sub(r"[。；;.!！?？]+$", "", re.sub(r"\s+", " ", _plain_markdown(value))).strip().casefold()


_GATE_SUMMARY_MARKER = re.compile(r"\*\*Gate\s+(\d+)[^*]*\*\*")


def _gate_summary_excerpt(summary: str, gate_id: str) -> str:
    markers = list(_GATE_SUMMARY_MARKER.finditer(summary))
    for index, marker in enumerate(markers):
        if marker.group(1) != gate_id:
            continue
        end = markers[index + 1].start() if index + 1 < len(markers) else len(summary)
        excerpt = summary[marker.start():end]
        pairs = {"(": ")", "（": "）", "[": "]", "【": "】"}
        closing = {value: key for key, value in pairs.items()}
        stack: list[str] = []
        cut = len(excerpt)
        for position, char in enumerate(excerpt[marker.end() - marker.start():], start=marker.end() - marker.start()):
            if char in pairs:
                stack.append(pairs[char])
            elif char in closing and stack and char == stack[-1]:
                stack.pop()
            elif not stack and char in "、，,；;":
                cut = position
                break
        excerpt = excerpt[:cut].strip(" 、，,；;")
        return _plain_markdown(excerpt) or f"Gate {gate_id}"
    return ""


def _snapshot_gate_states(snapshot: str) -> tuple[dict[str, dict[str, str]], list[str]]:
    section = snapshot.split("### 狀態分類與全域驗收總覽", 1)
    if len(section) < 2:
        return {}, ["Snapshot 缺少狀態分類與全域驗收總覽"]
    table = section[1].split("\n---", 1)[0]
    rows, errors = _table_rows(table, ("狀態分類", "涵義與判準", "目前適用項目摘要"))
    records: dict[str, list[dict[str, str]]] = {}
    duplicate_ids: set[str] = set()
    for cells in rows:
        label = _plain_markdown(cells[0])
        raw_summary = cells[2]
        if "已驗收" in label:
            state, tone = "accepted_limited", "complete"
        elif "正在開發" in label or "證據收集中" in label or "已實作" in label or "工程驗證通過" in label:
            state, tone = "in_progress", "conditional"
        elif "後續" in label or "Deferred" in label or "延後" in label:
            state, tone = "conditional", "deferred"
        elif "未知" in label or "待確認" in label:
            state, tone = "unknown", "unknown"
        else:
            state, tone = "unknown", "unknown"
        gate_ids = [marker.group(1) for marker in _GATE_SUMMARY_MARKER.finditer(cells[2])]
        for gate_id in gate_ids:
            if gate_ids.count(gate_id) > 1:
                duplicate_ids.add(gate_id)
            summary = _gate_summary_excerpt(raw_summary, gate_id)
            records.setdefault(gate_id, []).append(
                {"state": state, "status": label, "summary": summary, "tone": tone}
            )
    result: dict[str, dict[str, str]] = {}
    for gate_id, gate_records in records.items():
        unique_records = {
            (record["state"], record["status"], record["summary"], record["tone"]): record
            for record in gate_records
        }
        classifications = list(unique_records.values())
        states = {record["state"] for record in classifications}
        # Snapshot can truthfully classify different scopes of one Gate separately:
        # a limited Owner acceptance and a distinct engineering-verified capability.
        valid_scoped_overlap = states == {"accepted_limited", "in_progress"}
        if len(classifications) == 1:
            result[gate_id] = classifications[0]
        elif valid_scoped_overlap:
            result[gate_id] = {
                "state": "accepted_limited",
                "status": "；".join(record["status"] for record in classifications),
                "summary": "；".join(record["summary"] for record in classifications),
                "tone": "complete",
            }
        else:
            duplicate_ids.add(gate_id)
    for gate_id in duplicate_ids:
        result[gate_id] = {"state": "unknown", "status": "Snapshot 分類衝突", "summary": "同一 Gate 重複分類且無法判定為不同範圍；請核對 Snapshot。", "tone": "unknown"}
        errors.append(f"Gate {gate_id} 重複出現在狀態分類列")
    return result, errors


def _snapshot_actions(snapshot: str) -> tuple[list[dict[str, Any]], list[str]]:
    rows, errors = _table_rows(
        snapshot,
        ("ID", "Gate", "階段", "下一棒", "狀態", "工作項目", "卡點", "下一步", "證據"),
    )
    actions: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicate_ids: set[str] = set()
    for cells in rows:
        item_id, gate_id, phase, owner, state, label, blocker, next_step = map(_plain_markdown, cells[:-1])
        evidence_text = cells[-1]
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,80}", item_id):
            errors.append("工作項目 ID 格式無效")
            continue
        if item_id in seen_ids:
            errors.append(f"工作項目 ID 重複：{item_id}")
            duplicate_ids.add(item_id)
            continue
        seen_ids.add(item_id)
        if gate_id and not re.fullmatch(r"\d+", gate_id):
            errors.append(f"工作項目 Gate 格式無效：{item_id}")
            continue
        if phase not in {"now", "handoff", "waiting", "later", "optional", "deferred"}:
            errors.append(f"工作項目階段未知：{item_id}")
            owner = "unknown"
        if owner not in {"codex", "owner", "external", "unknown"}:
            errors.append(f"工作項目下一棒未知：{item_id}")
            owner = "unknown"
        if state not in {"blocked", "waiting", "open", "in_progress", "complete"}:
            errors.append(f"工作項目狀態未知：{item_id}")
            state = "unknown"
        actions.append({
            "id": item_id,
            "gate": gate_id,
            "phase": phase if phase in {"now", "handoff", "waiting", "later", "optional", "deferred"} else "later",
            "ownerType": {"codex": "codex", "owner": "user", "external": "external", "unknown": "unknown"}[owner],
            "state": blocker or state,
            "stateCode": state,
            "label": label,
            "text": blocker,
            "next": next_step,
            "evidence": _markdown_links(evidence_text, SNAPSHOT),
            "assignmentStatus": "建議下一棒，非正式派工" if owner == "codex" else "來源未表示正式派工",
        })
    return [action for action in actions if action["id"] not in duplicate_ids], errors


def _snapshot_assessments(snapshot: str) -> tuple[list[dict[str, Any]], list[str]]:
    rows, errors = _table_rows(
        snapshot,
        ("Claim ID", "類型", "範圍", "權威條件（原文）", "狀態", "評估日期", "範圍／判讀", "證據"),
    )
    claims: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    duplicate_ids: set[str] = set()
    for cells in rows:
        claim_id, claim_type, scope_id, criterion, state, assessed_at, scope_note, evidence_text = cells
        claim_id, claim_type, scope_id = (_plain_markdown(value) for value in (claim_id, claim_type, scope_id))
        criterion = criterion.strip()
        state = _plain_markdown(state).casefold()
        assessed_at = _plain_markdown(assessed_at)
        if claim_id in seen_ids:
            errors.append(f"Evidence claim ID 重複：{claim_id}")
            duplicate_ids.add(claim_id)
            continue
        seen_ids.add(claim_id)
        try:
            datetime.strptime(assessed_at, "%Y-%m-%d")
            date_is_valid = bool(re.fullmatch(r"20\d{2}-\d{2}-\d{2}", assessed_at))
        except ValueError:
            date_is_valid = False
        if claim_type not in _ASSESSMENT_TYPES or state not in _ASSESSMENT_STATES or not date_is_valid:
            errors.append(f"Evidence claim 欄位無效：{claim_id or '未命名'}")
            continue
        evidence = _markdown_links(evidence_text, SNAPSHOT)
        if state in {"proven", "unmet"} and not evidence:
            errors.append(f"Evidence claim 缺少可開啟證據連結：{claim_id}")
            continue
        claims.append({
            "id": claim_id,
            "type": claim_type,
            "scopeId": scope_id,
            "criterion": criterion,
            "criterionKey": _criterion_key(criterion),
            "state": state,
            "status": _ASSESSMENT_LABELS[state],
            "assessedAt": assessed_at,
            "scopeNote": _plain_markdown(scope_note),
            "evidence": evidence,
        })
    return [claim for claim in claims if claim["id"] not in duplicate_ids], errors


def _assessment_for(claims: list[dict[str, Any]], claim_type: str, scope_id: str, criterion: str = "") -> dict[str, Any] | None:
    key = _criterion_key(criterion)
    matches = [
        claim for claim in claims
        if claim["type"] == claim_type and claim["scopeId"] == scope_id and claim["criterionKey"] == key
    ]
    return matches[0] if len(matches) == 1 else None


def _criterion_statuses(scope_type: str, scope_id: str, criteria: list[str], claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    assessment_type = "gate-criterion" if scope_type == "gate" else "maturity-criterion"
    result: list[dict[str, Any]] = []
    for criterion in criteria:
        claim = _assessment_for(claims, assessment_type, scope_id, criterion)
        if claim is None:
            result.append({
                "criterion": criterion,
                "state": "unknown",
                "status": _ASSESSMENT_LABELS["unknown"],
                "assessedAt": "未評估",
                "evidenceNote": "Snapshot 沒有與此條件精確相符的評估與證據；不從 Gate 狀態、相關測試或關鍵字推定。",
                "evidence": [],
            })
        else:
            result.append({
                "criterion": criterion,
                "state": claim["state"],
                "status": claim["status"],
                "assessedAt": claim["assessedAt"],
                "evidenceNote": claim["scopeNote"],
                "evidence": claim["evidence"],
            })
    return result


def _snapshot_gate_note(snapshot: str, gate_id: str, gate_states: dict[str, dict[str, str]]) -> str:
    status = gate_states.get(gate_id)
    block = _snapshot_gate_block(snapshot, gate_id)
    if gate_id == "1" and block:
        lines = block.splitlines()
        start = next((index for index, line in enumerate(lines) if re.match(r"^\s*- \*\*20\d{2}-\d{2}-\d{2} Owner 原生 GUI UAT", line)), None)
        if start is not None:
            excerpt: list[str] = []
            for line in lines[start:]:
                if excerpt and re.match(r"^\s*- \*\*", line):
                    break
                excerpt.append(line)
            return _plain_markdown(" ".join(line.strip() for line in excerpt if line.strip()))[:1400]
    if gate_id == "0" and status:
        return (
            f"Snapshot 狀態分類：{status['status']}；範圍：{status['summary']}。"
            "Gate 0 closeout QA 另列為證據來源。"
        )[:1400]
    if block:
        return _plain_markdown(" ".join(line.strip() for line in block.splitlines() if line.strip()))[:1400]
    return ""


def _snapshot_product_gate_section(snapshot: str) -> str:
    lines = snapshot.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("#### 1. 產品 Gate")), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("#### 2.")), len(lines))
    return "\n".join(lines[start:end])


def _snapshot_gate_block(snapshot: str, gate_id: str) -> str:
    section = _snapshot_product_gate_section(snapshot)
    if not section:
        return ""
    lines = section.splitlines()
    if gate_id in {"0", "1"}:
        start = next((i for i, line in enumerate(lines) if re.match(r"^- \*\*Gate 0\s*&\s*Gate 1", line)), None)
    else:
        start = next((i for i, line in enumerate(lines) if re.match(rf"^- \*\*Gate {re.escape(gate_id)}(?:\s|[（(])", line)), None)
    if start is None:
        return ""
    end = next((i for i in range(start + 1, len(lines)) if re.match(r"^- \*\*Gate\s+\d+", lines[i])), len(lines))
    return "\n".join(lines[start:end])


def _snapshot_release_note(snapshot: str) -> str:
    section = snapshot.split("### 狀態分類", 1)[-1].split("\n---", 1)[0]
    row = next((line for line in section.splitlines() if "V2 Release Closeout" in line), "")
    if not row:
        return "Snapshot 未明確記錄 V2 closeout 接受狀態。"
    cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
    return "Snapshot 限定範圍接受記錄：" + (cells[-1] if len(cells) >= 3 else row)[:900]


def _git(*args: str) -> str:
    try:
        result = subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, encoding="utf-8", timeout=5, check=True)
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def _release_data(snapshot: str, closeout: str) -> dict[str, Any]:
    tags = [tag for tag in _git("tag", "--list", "v[0-9]*").splitlines() if re.fullmatch(r"v\d+\.\d+\.\d+", tag)]
    formal = []
    for tag in tags:
        formal.append({"tag": tag, "commit": _git("rev-list", "-n", "1", tag)[:12] or "未知", "status": "Git tag 存在；發布接受範圍需沿 QA／Owner 證據核對", "evidence": [_source(V1_RELEASE_QA, "v1.0.0 歷史 Release Checklist"), _source(SNAPSHOT, "目前版本狀態")]})
    build = re.search(r"\|\s*版本\s*\|\s*`([^`]+)`", closeout)
    source = re.search(r"\|\s*Source\s*\|\s*`([^`]+)`", closeout)
    candidate_statuses = []
    first_lines = "\n".join(closeout.splitlines()[:25])
    for token in ["V2_SOURCE_ENGINEERING_COMPLETE", "V2_FINAL_RC_AUTOMATED_VERIFIED", "NATIVE_SMOKE_NOT_EXECUTED", "OWNER_UAT_NOT_PERFORMED", "FINANCIAL_QUALIFICATION_PARTIAL"]:
        if token in first_lines:
            candidate_statuses.append(token)
    candidate = {
        "buildId": build.group(1) if build else "未解析",
        "sourceCommit": source.group(1)[:12] if source else "未解析",
        "status": "文件記錄的 V2 候選／Closeout；不等同正式 Git Release",
        "qa": candidate_statuses or ["QA 結果待核"],
        "snapshotNote": _snapshot_release_note(snapshot),
        "evidence": [_source(V2_CLOSEOUT, "V2 Release Closeout QA", "候選與版本")],
    }
    return {"formal": formal, "candidate": candidate, "tagListAvailable": bool(_git("tag", "--list") or not tags)}


def _maturity_data(maturity: str, claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    heading_pattern = re.compile(r"^(?:\d+\.\s*)?V\d+\.\d+\s*[:：]")
    sections = _sections(maturity, heading_pattern, 3) + _sections(maturity, heading_pattern, 2)
    result = []
    for title, body in sections:
        version_match = re.search(r"V(\d+\.\d+)", title)
        if not version_match:
            continue
        version = "V" + version_match.group(1)
        purpose = re.search(r"目的[：:]\s*(.+)", body)
        if not purpose and version == "V4.0":
            purpose = re.search(r"V4\.0\s+是([^\n]+)", body)
        minimum = next((_label_block(body, label) for label in ("最低能力", "最低證據", "最低成立條件", "必要治理") if _label_block(body, label)), "")
        if version == "V4.0" and not minimum:
            numbered = re.search(r"只有以下條件[^\n]*\n([\s\S]*?)(?=\nV4\.0 仍不代表)", body)
            minimum = numbered.group(1).strip() if numbered else ""
        closeout = _label_block(body, "Closeout Gate")
        capabilities = _bullets(minimum)[:12] or ([minimum] if minimum else [])
        acceptance = _bullets(closeout)[:8] or ([closeout] if closeout else ([*(_bullets(minimum)[:8])] if version == "V4.0" else ["原始文件未列出可解析的 Closeout Gate，待核。"]))
        capability_statuses = _criterion_statuses("maturity", version, capabilities, claims)
        acceptance_statuses = _criterion_statuses("maturity", version, acceptance, claims)
        all_statuses = [*capability_statuses, *acceptance_statuses]
        closeout_claim = _assessment_for(claims, "maturity-closeout", version)
        contradictory_closeout = bool(
            closeout_claim
            and closeout_claim["state"] == "proven"
            and any(item["state"] == "unmet" for item in all_statuses)
        )
        if contradictory_closeout:
            maturity_status = "來源衝突：版本 Closeout 標為已證實，但逐項條件仍有尚未滿足；整體維持未知"
            maturity_state = "unknown"
        elif closeout_claim:
            maturity_status = f"版本 closeout：{closeout_claim['status']} · {closeout_claim['scopeNote']}"
            maturity_state = closeout_claim["state"]
        elif any(item["state"] == "unmet" for item in all_statuses):
            maturity_status = "有條件明確尚未滿足；版本成熟度尚無獨立 closeout"
            maturity_state = "unmet"
        elif any(item["state"] == "proven" for item in all_statuses):
            maturity_status = "部分條件有範圍內證據；其餘未知，版本成熟度尚無獨立 closeout"
            maturity_state = "unknown"
        else:
            maturity_status = "未知：尚無逐項評估或獨立版本 closeout"
            maturity_state = "unknown"
        version_claims = [claim for claim in claims if claim["scopeId"] == version and claim["type"].startswith("maturity-")]
        evidence_sources = [source for claim in version_claims for source in claim["evidence"]]
        unique_sources: list[dict[str, str]] = []
        seen_hrefs: set[str] = set()
        for source in evidence_sources:
            source_key = source.get("href", "").split("#", 1)[0]
            if source_key and source_key not in seen_hrefs:
                unique_sources.append(source)
                seen_hrefs.add(source_key)
        result.append({
            "version": version,
            "title": re.sub(r"^(?:\d+\.\s*)?V\d+\.\d+\s*[:：]\s*", "", title),
            "purpose": purpose.group(1).strip() if purpose else "原始文件未能安全解析目的欄位",
            "capabilities": capabilities,
            "capabilityStatuses": capability_statuses,
            "acceptance": acceptance,
            "acceptanceStatuses": acceptance_statuses,
            "gates": [],
            "maturityState": maturity_state,
            "maturityStatus": maturity_status,
            "evidence": [{"label": claim["id"], "text": claim["scopeNote"]} for claim in version_claims],
            "evidenceSources": unique_sources[:6],
            "source": _source(MATURITY_ROADMAP, "產品成熟度 Roadmap", _heading_slug(title)),
        })
    return result


def _gate_data(
    engineering: str,
    snapshot: str,
    gate_states: dict[str, dict[str, str]],
    actions: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    sections = _sections(engineering, re.compile(r"^\d+\.\s*Gate\s+\d+\s*[:：]", re.IGNORECASE), 2)
    result = []
    snapshot_source = _source(SNAPSHOT, "PROJECT_SNAPSHOT", "核心工作線最新有效狀態")
    for title, body in sections:
        match = re.search(r"Gate\s+(\d+)", title, re.IGNORECASE)
        if not match:
            continue
        gate_id = match.group(1)
        goal = _subsection(body, "Investment Question")
        if not goal and gate_id == "7":
            goal = next((
                line.strip()
                for line in body.splitlines()
                if line.strip().startswith("Gate 7 只有在 Gate 5")
            ), "")
        dependencies = _bullets(_subsection(body, "Dependencies"))
        criteria = _bullets(_subsection(body, "Exit Criteria"))
        state_record = gate_states.get(gate_id, {
            "state": "unknown",
            "status": "未知",
            "summary": "Snapshot 未提供此 Gate 的明確狀態。",
            "tone": "unknown",
        })
        evidence_text = _snapshot_gate_note(snapshot, gate_id, gate_states) or "Snapshot 沒有此 Gate 的具體現況摘錄；逐項狀態維持未知。"
        gate_claims = [
            claim for claim in claims
            if claim["scopeId"] == gate_id and claim["type"] in {"gate-evidence", "gate-criterion"}
        ]
        achieved = [
            claim["scopeNote"] for claim in gate_claims
            if claim["type"] == "gate-evidence" and claim["state"] == "proven"
        ]
        blockers = [
            claim["scopeNote"] for claim in gate_claims
            if claim["type"] == "gate-criterion" and claim["state"] == "unmet"
        ]
        next_actions = [action for action in actions if action["gate"] == gate_id]
        active_actions = [action for action in next_actions if action["phase"] in {"now", "waiting", "handoff"}]
        selected_phase = next((phase for phase in ("now", "waiting", "handoff") if any(action["phase"] == phase for action in active_actions)), None)
        prioritized_actions = [action for action in active_actions if action["phase"] == selected_phase]
        next_work = "；".join(action["next"] for action in prioritized_actions[:3] if action["next"])
        if not next_work:
            next_work = "Snapshot 未列明此 Gate 的下一步；依工程 Roadmap 與具名證據核對。"
        criterion_statuses = _criterion_statuses("gate", gate_id, criteria, claims)
        evidence = [_source(ENGINEERING_ROADMAP, f"Gate {gate_id} 工程定義"), snapshot_source]
        if gate_id != "0":
            evidence.extend(_markdown_links(_snapshot_gate_block(snapshot, gate_id), SNAPSHOT))
        evidence.extend(source for claim in gate_claims for source in claim["evidence"])
        evidence.extend(source for action in active_actions for source in action["evidence"])
        if gate_id == "0":
            evidence.append(_source(GATE0_CLOSEOUT, "Gate 0 歷史 closeout evidence"))
        unique_evidence: list[dict[str, str]] = []
        seen_evidence: set[str] = set()
        for source in evidence:
            href = source.get("href", "")
            if href and href not in seen_evidence:
                seen_evidence.add(href)
                unique_evidence.append(source)
        assessed_dates = [claim["assessedAt"] for claim in gate_claims]
        result.append({
            "id": gate_id,
            "name": re.sub(r"^\d+\.\s*Gate\s+\d+\s*[:：]\s*", "", title),
            "goal": " ".join(goal.split())[:700] or "工程 Roadmap 未列出可解析的目標問題。",
            "state": state_record["state"],
            "tone": state_record["tone"],
            "status": state_record["status"],
            "statusSummary": state_record["summary"],
            "criteria": criteria,
            "criterionStatuses": criterion_statuses,
            "dependencies": dependencies,
            "progressEvidence": evidence_text,
            "achievedEvidence": achieved,
            "openBlockers": blockers,
            "assessedAt": max(assessed_dates) if assessed_dates else "未逐項評估",
            "evidence": unique_evidence,
            "nextWork": next_work,
        })
    return result


def _stable_item_id(kind: str, source_path: str, title: str) -> str:
    identity = "\n".join((kind, source_path.replace("\\", "/").casefold(), _criterion_key(title)))
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return f"{kind}:{digest}"


def _roadmap_items(maturity: list[dict[str, Any]], snapshot: str, product: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for item in maturity:
        items.append({
            "id": f"maturity:{item['version']}", "sourceId": item["version"], "title": f"{item['version']} · {item['title']}",
            "category": "正式成熟度規劃", "kind": "maturity", "sourceText": item["purpose"],
            "dependencies": item["gates"], "targetVersions": [item["version"]], "source": item["source"],
        })
    tool_roadmap = _subsection(product, "13. 輔助工具 Roadmap")
    tool_source = _source(PRODUCT_ROADMAP, "PRODUCT_ROADMAP_POST_REFACTOR · 輔助工具 Roadmap", "13-輔助工具-roadmap")
    for line in tool_roadmap.splitlines():
        if not line.startswith("|") or re.match(r"^\|\s*[-:| ]+\|\s*$", line):
            continue
        columns = [cell.strip().strip("`*") for cell in line.strip().strip("|").split("|")]
        if len(columns) < 4 or columns[0] == "工具" or not columns[0]:
            continue
        tool, purpose, earliest_gate, boundary = columns[:4]
        items.append({
            "id": _stable_item_id("product-tool", "docs/00_core/PRODUCT_ROADMAP_POST_REFACTOR.md#13-輔助工具-roadmap", tool),
            "sourceId": tool, "title": tool,
            "category": "正式功能規劃", "kind": "planned",
            "sourceText": f"產品目的：{purpose}。原始規劃邊界：{boundary}",
            "dependencies": [earliest_gate] if earliest_gate else [], "targetVersions": [],
            "source": tool_source,
        })
    table = snapshot.split("### 狀態分類", 1)[-1].split("\n---", 1)[0]
    row_patterns = [("Owner Deferred", "已延後／外部依賴"), ("Research-only", "研究候選")]
    for marker, category in row_patterns:
        row = next((line for line in table.splitlines() if marker in line), "")
        if not row:
            continue
        descriptions = re.findall(r"\*\*([^*]+)\*\*", row.split("|", 3)[-1])
        for description in descriptions:
            clean = re.sub(r"\s*\([^)]*見\s*\[[^]]+\][^)]*\)", "", description).strip()
            if not clean:
                continue
            items.append({
                "id": _stable_item_id("snapshot", "docs/00_core/PROJECT_SNAPSHOT.md#狀態分類與全域驗收總覽", marker + ":" + clean),
                "sourceId": marker + ":" + clean, "title": clean,
                "category": category, "kind": "research" if marker == "Research-only" else "deferred",
                "sourceText": "由目前 Snapshot 分類摘要擷取；項目定義與範圍仍須開啟來源核對。",
                "dependencies": [], "targetVersions": [],
                "source": _source(SNAPSHOT, "PROJECT_SNAPSHOT", _heading_anchor(snapshot, "狀態分類與全域驗收總覽")),
            })
    return items


def build_project_control() -> dict[str, Any]:
    snapshot, product, engineering, maturity, closeout = map(_read, (SNAPSHOT, PRODUCT_ROADMAP, ENGINEERING_ROADMAP, MATURITY_ROADMAP, V2_CLOSEOUT))
    snapshot_date = re.search(r"截至\s*(20\d{2}-\d{2}-\d{2})", snapshot)
    gate_states, gate_state_errors = _snapshot_gate_states(snapshot)
    actions, action_errors = _snapshot_actions(snapshot)
    claims, claim_errors = _snapshot_assessments(snapshot)
    gates = _gate_data(engineering, snapshot, gate_states, actions, claims)
    versions = _maturity_data(maturity, claims)
    release = _release_data(snapshot, closeout)
    items = _roadmap_items(versions, snapshot, product)
    sources = [
        _source(SNAPSHOT, "PROJECT_SNAPSHOT"), _source(PRODUCT_ROADMAP, "PRODUCT_ROADMAP_POST_REFACTOR"),
        _source(ENGINEERING_ROADMAP, "ROADMAP_6M_ENGINEERING"), _source(MATURITY_ROADMAP, "VERSION_ROADMAP_V2_1_TO_V4_0"),
        _source(V2_CLOSEOUT, "BALDR_V2_RELEASE_CLOSEOUT"), _source(V1_RELEASE_QA, "V1_RELEASE_CHECKLIST（歷史）"),
    ]
    conflict = []
    if "OWNER_UAT_NOT_PERFORMED" in closeout[:1500] and "V2 Release Closeout" in snapshot and "已驗收" in snapshot.split("### 狀態分類", 1)[-1][:1200]:
        conflict.append({"level": "需拆分判讀", "text": "Snapshot 記錄 V2 Release Closeout 限定候選範圍接受；Release QA 同時記錄該候選 Owner UAT 未執行。兩者接受對象與範圍不同，Dashboard 不合併為正式發布接受。", "sources": [_source(SNAPSHOT, "PROJECT_SNAPSHOT"), _source(V2_CLOSEOUT, "V2 Release Closeout QA")]})
    projection_warnings = [*gate_state_errors, *action_errors, *claim_errors]
    for version in versions:
        if version["maturityStatus"].startswith("來源衝突："):
            projection_warnings.append(f"{version['version']} 成熟度 Closeout 與逐項條件狀態衝突")
    snapshot_entries = [
        {
            "id": action["id"], "date": snapshot_date.group(1) if snapshot_date else "日期未知",
            "text": f"{action['label']}：{action['state']}。下一步：{action['next']}",
            "ownerType": action["ownerType"], "gate": action["gate"], "evidence": action["evidence"],
        }
        for action in actions
    ]
    return {
        "schema": "baldr-project-control.v1", "asOf": snapshot_date.group(1) if snapshot_date else "未知",
        "sources": sources, "release": release, "versions": versions, "gates": gates,
        "roadmapItems": items, "nextActions": actions, "snapshotEntries": snapshot_entries,
        "projectionWarnings": projection_warnings, "conflicts": conflict,
        "interpretation": "此頁是權威文件的唯讀投影；匹配到相關 Gate 或工程證據不等於版本成熟度接受。Owner 規劃草稿只存在目前瀏覽器，並非正式承諾。",
    }
