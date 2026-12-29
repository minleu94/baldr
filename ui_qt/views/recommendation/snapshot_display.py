"""RecommendationView 基本面血緣、公司來源快照與推薦詳情渲染。"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timezone
import hashlib
from html import escape as html_escape
import json
import re
from typing import Any

from app_module.recommendation.contracts import RecommendationExecution
from ui_qt.theme import MIDNIGHT_ANALYST
from ui_qt.widgets.text_sanitizer import remove_symbol_icons

def update_current_fundamental_lineage_display(
    self,
    execution: RecommendationExecution | None,
) -> None:
    button = getattr(self, "current_fundamental_lineage_button", None)
    details_view = getattr(self, "current_fundamental_lineage_label", None)
    if button is None or details_view is None:
        return
    button.setChecked(False)
    details_view.hide()
    details_view.clear()
    if execution is None:
        button.hide()
        return
    matches = tuple(
        event for event in execution.events
        if event.event_type == "current_fundamental_lineage"
    )
    if len(matches) != 1:
        button.hide()
        return
    event_details = matches[0].details
    if (
        not isinstance(event_details, Mapping)
        or event_details.get("schema_version")
        != "recommendation-current-fundamental-lineage.v1"
        or event_details.get("result_id") != execution.result_id
        or event_details.get("scope") != "natural_current_observation"
    ):
        button.hide()
        return

    requests = event_details.get("requests", ())
    facts = event_details.get("facts", ())
    diagnostics = event_details.get("diagnostics", ())
    if (
        not isinstance(requests, (tuple, list))
        or not isinstance(facts, (tuple, list))
        or not isinstance(diagnostics, (tuple, list))
        or any(not isinstance(item, Mapping) for item in (*requests, *facts))
        or any(type(item) is not str for item in diagnostics)
    ):
        details_view.setPlainText("本次基本面診斷格式無法核對；不以目前資料補值。")
        button.show()
        return

    lines = [
        "範圍：本次推薦執行封存的即時基本面輸入。",
        f"請求 {len(requests)} 項；取得觀測 {len(facts)} 列。",
        "本診斷只說明當次來源與缺件，不改變推薦分數、策略門檻或候選資格。",
    ]
    if diagnostics:
        lines.append("來源診斷：")
        lines.extend(f"• {item[:500]}" for item in diagnostics[:80])
        if len(diagnostics) > 80:
            lines.append(f"另有 {len(diagnostics) - 80} 項診斷未展開。")
    if facts:
        lines.append("輸入觀測：")
        for fact in facts[:80]:
            fields = (
                ("stock_code", "股票"),
                ("metric", "指標"),
                ("period", "資料期"),
                ("quality", "品質"),
                ("source", "來源"),
                ("source_version", "版本"),
                ("availability_basis", "可得依據"),
                ("available_date", "可得日"),
                ("source_available_at", "來源可得時間"),
            )
            parts = [
                f"{label} {str(fact[key])[:180]}"
                for key, label in fields
                if fact.get(key) not in (None, "")
            ]
            lines.append("• " + ("；".join(parts) or "觀測欄位不足"))
        if len(facts) > 80:
            lines.append(f"另有 {len(facts) - 80} 列觀測未展開。")
    if not diagnostics and not facts:
        lines.append("本次沒有封存基本面觀測或來源診斷。")
    details_view.setPlainText("\n".join(lines))
    button.show()


def update_company_source_snapshot_display(
    self,
    execution: RecommendationExecution | None,
) -> None:
    """依 sealed event 版本呈現當時的分類來源與行情日期。"""

    self._update_current_fundamental_lineage_display(execution)

    label = getattr(self, "company_source_snapshot_label", None)
    if label is None:
        return

    def set_source_display(
        full_text: str,
        summary_text: str | None = None,
        *,
        technical_text: str = "",
        attention: bool = True,
    ) -> None:
        detail_colors = {
            "primary": MIDNIGHT_ANALYST.text_primary,
            "secondary": MIDNIGHT_ANALYST.text_secondary,
            "muted": MIDNIGHT_ANALYST.text_muted,
            "accent": MIDNIGHT_ANALYST.accent,
        }
        rendered_lines: list[str] = []
        headings = {
            "每日來源核對（請搭配上方摘要判讀；不代表來源資格已通過）": detail_colors["accent"],
        }
        for raw_line in full_text.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            escaped_line = html_escape(line)
            if line in headings:
                rendered_lines.append(
                    "<h3 style='margin:10px 0 3px 0; font-size:12pt; "
                    f"font-weight:700; color:{headings[line]};'>{escaped_line}</h3>"
                )
            elif line.startswith(("一、", "二、", "三、")):
                rendered_lines.append(
                    "<h4 style='margin:8px 0 2px 0; font-size:10pt; "
                    f"font-weight:700; color:{detail_colors['primary']};'>{escaped_line}</h4>"
                )
            elif line.startswith("本筆保存推薦結果："):
                rendered_lines.append(
                    "<p style='margin:0 0 6px 0; font-size:9pt; "
                    f"color:{detail_colors['muted']};'>{escaped_line}</p>"
                )
            elif line.startswith("• "):
                rendered_lines.append(
                    "<p style='margin:2px 0 2px 10px; "
                    f"color:{detail_colors['primary']};'>• {html_escape(line[2:])}</p>"
                )
            elif "：" in line:
                key, value = line.split("：", 1)
                rendered_lines.append(
                    "<p style='margin:2px 0; color:{value_color};'>"
                    "<span style='font-weight:600; color:{key_color};'>{key}：</span>{value}</p>".format(
                        value_color=detail_colors["secondary"],
                        key_color=detail_colors["primary"],
                        key=html_escape(key),
                        value=html_escape(value),
                    )
                )
            else:
                rendered_lines.append(
                    "<p style='margin:2px 0; "
                    f"color:{detail_colors['secondary']};'>{escaped_line}</p>"
                )
        label.setHtml(
            "<html><body style='margin:2px; font-family:Segoe UI, sans-serif; "
            f"font-size:10pt; color:{detail_colors['secondary']};'>"
            + "".join(rendered_lines)
            + "</body></html>"
        )
        technical_label = getattr(
            self, "company_source_technical_label", None
        )
        technical_button = getattr(
            self, "company_source_technical_details_button", None
        )
        if technical_label is not None and technical_button is not None:
            has_technical_text = bool(technical_text.strip())
            technical_lines = []
            for raw_line in technical_text.splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                escaped = html_escape(line)
                if line.startswith(("一、", "二、", "三、")) or line in {
                    "原始技術追溯欄位（僅供核對；不代表來源資格已通過）",
                    "來源提示碼",
                }:
                    technical_lines.append(
                        "<h4 style='margin:8px 0 2px 0; font-size:10pt; "
                        f"font-weight:700; color:{detail_colors['primary']};'>{escaped}</h4>"
                    )
                elif line.startswith("• ") and "：" in line:
                    key, value = line[2:].split("：", 1)
                    technical_lines.append(
                        "<p style='margin:2px 0 2px 10px; color:{value_color};'>"
                        "• <b style='color:{key_color};'>{key}：</b>{value}</p>".format(
                            value_color=detail_colors["secondary"],
                            key_color=detail_colors["primary"],
                            key=html_escape(key),
                            value=html_escape(value),
                        )
                    )
                else:
                    technical_lines.append(
                        "<p style='margin:2px 0; color:{color};'>{text}</p>".format(
                            color=detail_colors["secondary"], text=escaped
                        )
                    )
            technical_label.setHtml(
                "<html><body style='margin:2px; font-family:Segoe UI, sans-serif; "
                f"font-size:9pt; color:{detail_colors['secondary']};'>"
                + "".join(technical_lines)
                + "</body></html>"
            )
            technical_button.setChecked(False)
            technical_label.hide()
            technical_button.setText(
                "查看技術追溯欄位"
            )
            source_button = getattr(
                self, "company_source_snapshot_details_button", None
            )
            technical_button.setVisible(
                has_technical_text
                and bool(source_button and source_button.isChecked())
            )
        summary_label = getattr(self, "company_source_summary_label", None)
        if summary_label is not None:
            summary_lines = (
                summary_text or full_text.splitlines()[0]
            ).splitlines()
            status_color = (
                MIDNIGHT_ANALYST.status_warning
                if attention
                else MIDNIGHT_ANALYST.text_primary
            )
            border_color = (
                MIDNIGHT_ANALYST.warning
                if attention
                else MIDNIGHT_ANALYST.border
            )
            summary_html: list[str] = [
                "<html><body style='margin:0; font-family:Segoe UI, sans-serif; "
                "font-size:10pt; line-height:1.35;'>"
            ]
            label_colors = {
                "來源判讀": status_color,
                "時間判讀": MIDNIGHT_ANALYST.text_secondary,
                "建議下一步": status_color,
            }
            for summary_line in summary_lines:
                key, separator, value = summary_line.partition("：")
                key_color = label_colors.get(key, MIDNIGHT_ANALYST.text_primary)
                if separator:
                    summary_html.append(
                        "<p style='margin:2px 0;'><b style='color:{key_color};'>"
                        "{key}：</b><span style='color:{value_color};'>{value}</span></p>".format(
                            key_color=key_color,
                            value_color=(
                                status_color
                                if key == "建議下一步"
                                else MIDNIGHT_ANALYST.text_secondary
                            ),
                            key=html_escape(key),
                            value=html_escape(value),
                        )
                    )
                else:
                    summary_html.append(
                        "<p style='margin:2px 0; color:{color};'>{text}</p>".format(
                            color=MIDNIGHT_ANALYST.text_secondary,
                            text=html_escape(summary_line),
                        )
                    )
            summary_html.append("</body></html>")
            summary_label.setText("".join(summary_html))
            summary_label.setStyleSheet(
                f"color: {status_color}; "
                f"background-color: {MIDNIGHT_ANALYST.surface_1}; "
                f"border: 1px solid {border_color}; "
                "border-radius: 5px; padding: 6px 9px;"
            )

    if execution is None:
        set_source_display("分類來源：目前沒有推薦結果。", attention=False)
        return
    matching_events = [
        event
        for event in execution.events
        if event.event_type == "company_registry_source_snapshot"
    ]
    if len(matching_events) != 1:
        set_source_display(
            "分類來源：本次結果沒有唯一且封存的來源快照；"
            "不會以目前名冊或產業資料補填歷史結果。"
        )
        return
    event = matching_events[0]
    details = event.details
    if (
        not isinstance(details, Mapping)
        or details.get("schema_version")
        != "recommendation-company-registry-source-snapshot-event.v1"
        or details.get("result_id") != execution.result_id
    ):
        set_source_display(
            "分類來源：保存事件與本次結果身分不符，來源無法核對；"
            "不會改讀目前資料補值。"
        )
        return
    snapshot = details.get("snapshot")

    if not isinstance(snapshot, Mapping):
        set_source_display(
            "分類來源：封存快照格式或結果身分無法核對；"
            "不會以目前資料補填歷史結果。"
        )
        return

    def plain_json(value: Any) -> Any:
        if isinstance(value, Mapping):
            if any(type(key) is not str for key in value):
                raise TypeError("snapshot JSON keys must be strings")
            return {key: plain_json(item) for key, item in value.items()}
        if isinstance(value, (tuple, list)):
            return [plain_json(item) for item in value]
        if value is None or type(value) in (str, bool, int, float):
            return value
        raise TypeError("snapshot contains a non-JSON value")

    try:
        declared_snapshot_hash = snapshot.get("snapshot_sha256")
        unsigned_snapshot = {
            key: value
            for key, value in snapshot.items()
            if key != "snapshot_sha256"
        }
        canonical_snapshot = json.dumps(
            plain_json(unsigned_snapshot),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        snapshot_hash_matches = declared_snapshot_hash == (
            "sha256:" + hashlib.sha256(canonical_snapshot).hexdigest()
        )
    except (TypeError, ValueError, UnicodeEncodeError):
        snapshot_hash_matches = False

    snapshot_schema = snapshot.get("schema_version")
    if (
        snapshot.get("result_id") != execution.result_id
        or snapshot.get("scope") != "current_classification_only"
        or snapshot.get("pit_eligible") is not False
        or not snapshot_hash_matches
        or snapshot_schema
        not in (
            "recommendation-company-registry-source-snapshot.v1",
            "recommendation-company-registry-source-snapshot.v2",
        )
    ):
        set_source_display(
            "分類來源：封存快照格式、雜湊或結果身分無法核對；"
            "不會以目前資料補填歷史結果。"
        )
        return

    data_date_value = snapshot.get("data_as_of_date")
    if snapshot_schema == "recommendation-company-registry-source-snapshot.v1":
        # v1 stores the original Context date, not a verified market-data date.
        if data_date_value is not None and type(data_date_value) is not str:
            set_source_display(
                "分類來源：歷史快照日期格式無法核對；不會改讀目前資料補值。"
            )
            return
        date_line = (
            f"當時分析日期 {data_date_value or '未知'}（v1；不代表行情資料日）；"
        )
        v2_source_facts: tuple[str, ...] = ()
    else:
        context = getattr(execution, "context", None)
        context_date = getattr(context, "as_of_date", None)
        context_decision_at = getattr(context, "decision_at", None)

        def strict_iso_date(raw_value: Any) -> date | None:
            if type(raw_value) is not str:
                return None
            try:
                parsed = date.fromisoformat(raw_value)
            except ValueError:
                return None
            return parsed if parsed.isoformat() == raw_value else None

        def aware_datetime(raw_value: Any) -> datetime | None:
            parsed: datetime | None
            if isinstance(raw_value, datetime):
                parsed = raw_value
            elif type(raw_value) is str:
                try:
                    parsed = datetime.fromisoformat(
                        raw_value[:-1] + "+00:00"
                        if raw_value.endswith("Z")
                        else raw_value
                    )
                except ValueError:
                    return None
            else:
                return None
            if parsed.tzinfo is None or parsed.utcoffset() is None:
                return None
            return parsed.astimezone(timezone.utc)

        decision_date_value = snapshot.get("decision_date")
        decision_date = strict_iso_date(decision_date_value)
        data_date = (
            strict_iso_date(data_date_value)
            if data_date_value is not None
            else None
        )
        decision_at = aware_datetime(context_decision_at)
        event_decision_at = aware_datetime(details.get("decision_at"))
        snapshot_decision_at = aware_datetime(snapshot.get("decision_at"))
        occurrence_at = aware_datetime(getattr(event, "occurred_at", None))
        source_id = snapshot.get("source_id")
        market_fingerprint = snapshot.get("market_data_fingerprint")
        legacy_event = next(
            (
                candidate_event
                for candidate_event in execution.events
                if candidate_event.event_type == "legacy_invocation_context"
            ),
            None,
        )
        legacy_details = getattr(legacy_event, "details", None)
        context_refs = getattr(context, "data_snapshot_refs", ())
        reference_hashes = {
            str(getattr(reference, "reference_id", "")).removeprefix(
                "sha256:"
            )
            for reference in context_refs
        }
        legacy_fingerprint = (
            legacy_details.get("market_data_fingerprint")
            if isinstance(legacy_details, Mapping)
            else None
        )
        legacy_source_id = (
            legacy_details.get("source_id")
            if isinstance(legacy_details, Mapping)
            else None
        )
        valid_fingerprint = (
            type(market_fingerprint) is str
            and re.fullmatch(r"[0-9a-f]{64}", market_fingerprint) is not None
        )
        valid_dates = (
            type(context_date) is date
            and decision_date == context_date
            and (
                data_date_value is None
                or (
                    data_date is not None
                    and decision_date is not None
                    and data_date <= decision_date
                )
            )
        )
        valid_clock = (
            decision_at is not None
            and event_decision_at == decision_at
            and snapshot_decision_at == decision_at
            and occurrence_at == decision_at
        )
        valid_source_identity = (
            type(source_id) is str
            and bool(source_id.strip())
            and source_id == legacy_source_id
            and valid_fingerprint
            and market_fingerprint == legacy_fingerprint
            and market_fingerprint in reference_hashes
        )
        if not (valid_dates and valid_clock and valid_source_identity):
            set_source_display(
                "分類來源：個人即時來源快照與保存時的決策日、時鐘或行情來源身分不符；"
                "不會改讀目前資料補值。"
            )
            return
        date_line = (
            f"決策日 {decision_date.isoformat()}；"
            f"行情資料日 {data_date.isoformat() if data_date else '未知'}；"
        )
        v2_source_facts = (
            f"行情來源 ID：{source_id}",
            f"行情資料指紋：sha256:{market_fingerprint}",
        )

    company_status = snapshot.get("company_registry_source_status")
    index_status = snapshot.get("industry_index_source_status")
    source_contract_hash = snapshot.get(
        "company_registry_source_contract_sha256"
    )
    source_contract = snapshot.get("company_registry_source_contract")
    contract_generated_at = (
        source_contract.get("generated_at")
        if isinstance(source_contract, Mapping)
        else None
    )
    artifact = (
        source_contract.get("artifact")
        if isinstance(source_contract, Mapping)
        else None
    )
    artifact_hash = artifact.get("sha256") if isinstance(artifact, Mapping) else None
    source_rows = (
        source_contract.get("sources", ())
        if isinstance(source_contract, Mapping)
        else ()
    )
    if not isinstance(source_rows, (list, tuple)):
        source_rows = ()
    market_labels = {"twse": "上市", "tpex": "上櫃", "emerging": "興櫃"}
    market_facts = []
    for source in source_rows:
        if not isinstance(source, Mapping):
            continue
        market = str(source.get("market") or "未知市場")
        market_label = market_labels.get(market, market)
        source_state = str(source.get("status") or "狀態未知")
        available_at = source.get("available_at")
        market_facts.append(
            f"{market_label}來源 {source_state}／可得時間 "
            f"{available_at if available_at else '未知'}"
        )
    usage_values = snapshot.get("usage", ())
    usage_values = (
        tuple(item for item in usage_values if type(item) is str)
        if isinstance(usage_values, (list, tuple))
        else ()
    )
    source_status_label = (
        "已封存來源契約"
        if company_status == "captured"
        else "來源契約未知或未能核驗"
    )
    index_status_label = {
        "not_observed": "本次未觀察產業指數來源",
        "unknown": "產業指數來源未知",
    }.get(str(index_status), "產業指數來源狀態未知")
    usage_values = snapshot.get("usage", ())
    usage_values = (
        tuple(item for item in usage_values if type(item) is str)
        if isinstance(usage_values, (list, tuple))
        else ()
    )
    industry_observation_lines: tuple[str, ...] = ()
    industry_observation_next_step: str | None = None
    if "current_industry_index_performance_for_reason" in usage_values:
        raw_observation = snapshot.get("industry_index_source_observation")
        try:
            detached_observation = plain_json(raw_observation)
        except (TypeError, ValueError):
            detached_observation = None
        read_model = getattr(self, "current_read_model", None)
        canonical_readback = (
            read_model is not None
            and getattr(read_model, "result_id", None) == execution.result_id
            and getattr(read_model, "integrity_basis", None)
            == "canonical_payload_and_index_verified"
            and getattr(read_model, "execution", None) == execution
        )
        observation_valid = False
        if isinstance(detached_observation, dict):
            try:
                from data_module.industry_mapper_data_provider import (
                    industry_index_source_observation_hash_matches,
                )

                observation_warnings = snapshot.get("warnings")
                warning_contract_valid = (
                    isinstance(observation_warnings, (list, tuple))
                    and all(type(item) is str for item in observation_warnings)
                    and "industry_index_source_capture_time_unknown_for_current_use"
                    in observation_warnings
                )
                observation_valid = (
                    industry_index_source_observation_hash_matches(
                        detached_observation
                    )
                    and snapshot.get(
                        "industry_index_source_observation_sha256"
                    )
                    == detached_observation.get("observation_sha256")
                    and snapshot.get("industry_index_source_status") == "unknown"
                    and snapshot.get("industry_index_source_time_status")
                    == "unknown"
                    and snapshot.get("industry_index_source_available_at")
                    is None
                    and snapshot.get("industry_index_source_published_at")
                    is None
                    and warning_contract_valid
                )
            except (ImportError, TypeError, ValueError):
                observation_valid = False

        if observation_valid and isinstance(detached_observation, dict):
            observation = detached_observation
            date_range = observation.get("date_range")
            date_from = date_range.get("from") if isinstance(date_range, dict) else None
            date_through = (
                date_range.get("through") if isinstance(date_range, dict) else None
            )

            def valid_observation_date(raw_value: Any) -> bool:
                if raw_value is None:
                    return True
                if type(raw_value) is not str:
                    return False
                try:
                    return date.fromisoformat(raw_value).isoformat() == raw_value
                except ValueError:
                    return False

            observed_at = observation.get("observed_at")
            try:
                observed_clock = datetime.fromisoformat(
                    str(observed_at).replace("Z", "+00:00")
                )
            except ValueError:
                observed_clock = None
            date_range_valid = (
                valid_observation_date(date_from)
                and valid_observation_date(date_through)
                and (
                    date_from is None
                    or date_through is None
                    or date_from <= date_through
                )
            )
            observed_clock_valid = (
                observed_clock is not None
                and observed_clock.tzinfo is not None
                and observed_clock.utcoffset() == timezone.utc.utcoffset(
                    observed_clock
                )
            )
            columns = observation.get("columns")
            locator = observation.get("storage_locator")
            if (
                date_range_valid
                and observed_clock_valid
                and isinstance(columns, list)
                and all(type(column) is str for column in columns)
                and (locator is None or type(locator) is str)
            ):
                rowset_hash = str(observation.get("rowset_sha256") or "未知")
                storage_kind = str(observation.get("storage_kind") or "未知")
                source_id = str(observation.get("source_id") or "未知")
                date_text = (
                    f"{date_from or '未知'} 至 {date_through or '未知'}"
                )
                persistence_text = (
                    "已 canonical 保存並以同一結果 ID 讀回"
                    if canonical_readback
                    else "本輪尚未 canonical 保存；以下僅為本機觀測"
                )
                industry_observation_lines = (
                    f"• 保存狀態：{persistence_text}",
                    f"• 來源：{source_id}",
                    f"• 儲存方式：{storage_kind}",
                    f"• 定位：{locator or '未知'}",
                    f"• 列日期範圍：{date_text}",
                    f"• 列數：{observation.get('row_count')}",
                    f"• 欄位：{', '.join(columns) if columns else '未知'}",
                    f"• rowset SHA-256：{rowset_hash}",
                    f"• 本機觀察時間：{observed_at}（只代表本機讀取時間）",
                    "• 可得／發布時間：未知；PIT eligible=false",
                )
                if storage_kind == "csv":
                    industry_observation_lines += (
                        f"• CSV artifact 大小：{observation.get('stored_artifact_bytes')} bytes",
                        "• CSV artifact SHA-256："
                        f"{observation.get('stored_artifact_sha256') or '未知'}",
                    )
                elif storage_kind == "sqlite":
                    industry_observation_lines += (
                        f"• SQLite table：{observation.get('table_name') or '未知'}",
                    )
            else:
                industry_observation_next_step = (
                    "產業指數列觀察的日期或本機時鐘格式無法核對；"
                    "不要以目前資料補填此結果。"
                )
        else:
            industry_observation_next_step = (
                "本次用途有使用產業指數表現，但封存列觀察缺漏、雜湊不符或時間狀態矛盾；"
                "請檢查同次來源事件並重新產生推薦。"
            )
    next_steps = []
    if company_status != "captured":
        next_steps.append(
            "先核對本次公司名冊來源契約／擷取狀態，再重新產生推薦。"
        )
    if index_status == "unknown" or (
        "current_industry_index_performance_for_reason" in usage_values
        and index_status != "captured"
    ):
        next_steps.append(
            "產業指數來源尚未核實；依賴該理由前請先檢查來源並重新執行。"
        )
    if industry_observation_next_step is not None:
        next_steps.append(industry_observation_next_step)
    if not next_steps:
        next_steps.append(
            "如需歷史成分判讀，請使用具有歷史可得時間的成分資料；本快照不代表 PIT 成分。"
        )
    technical_lines = [
        "原始技術追溯欄位（僅供核對；不代表來源資格已通過）",
        "一、公司名冊契約欄位",
        f"• 公司來源契約 SHA-256：{source_contract_hash or '未知'}",
        f"• 名冊 artifact SHA-256：{artifact_hash or '未知'}",
        f"• 契約產生時間：{contract_generated_at or '未知'}",
    ]
    technical_lines.extend(f"• {fact}" for fact in v2_source_facts)
    technical_lines.extend(("", "二、產業指數列觀察欄位"))
    technical_lines.extend(industry_observation_lines)
    if market_facts:
        technical_lines.extend(("", "三、同次市場來源欄位"))
        technical_lines.extend(f"• {fact}" for fact in market_facts)
    warnings = snapshot.get("warnings", ())
    if isinstance(warnings, (list, tuple)) and warnings:
        technical_lines.extend(("", "來源提示碼"))
        technical_lines.extend(f"• {str(item)}" for item in warnings)

    lines = [
        f"本筆保存推薦結果：result_id={getattr(execution, 'result_id', None) or '未知'}。",
        "每日來源核對（請搭配上方摘要判讀；不代表來源資格已通過）",
        "一、公司名冊與分類資格",
        f"• 來源狀態：{source_status_label}",
        f"• 分類日期：{date_line.rstrip('；')}",
        "• 適用範圍：current_classification_only；PIT eligible=false",
    ]
    lines.extend(("", "二、產業指數來源與列觀察", f"{index_status_label}。"))
    source_summary = (
        f"來源判讀：公司名冊契約{'已封存' if company_status == 'captured' else '未能核驗'}；"
        f"{index_status_label}。\n"
        f"時間判讀：{date_line}僅代表目前分類，不能當作歷史 PIT 成分證據。\n"
        f"建議下一步：{' '.join(next_steps)}"
    )
    source_attention = (
        company_status != "captured"
        or index_status == "unknown"
        or industry_observation_next_step is not None
    )
    set_source_display(
        "\n".join(lines),
        source_summary,
        technical_text="\n".join(technical_lines),
        attention=source_attention,
    )


def update_detail_text(self):
    """更新推薦理由詳情顯示"""
    if not self.recommendations_model:
        self._update_research_context_banner()
        self.detail_text.clear()
        return

    selection = self.results_table.selectionModel()
    if not selection:
        self._update_research_context_banner()
        self.detail_text.clear()
        return

    selected_rows = selection.selectedRows()
    if not selected_rows:
        self._update_research_context_banner()
        self.detail_text.clear()
        return

    # 獲取選中的行
    row = selected_rows[0].row()
    df = self.recommendations_model.getDataFrame()

    if row < len(df):
        stock_code = df.iloc[row].get('證券代號', '')
        if self._verified_legacy_result_id():
            self._update_research_context_banner(stock_code=str(stock_code))
            self.detail_text.setPlainText(
                "舊格式原保存推薦（唯讀）\n"
                f"標的：{stock_code} {df.iloc[row].get('證券名稱', '')}\n"
                f"原保存理由：{df.iloc[row].get('推薦理由', '') or '未提供'}\n"
                "收盤價與分數只是原保存欄位；未核准歷史 PIT、來源用途或績效資格。"
            )
            return
        # 只用同一 sealed execution 的 item 產生 canonical 解釋。
        recommendation = self._find_unique_current_recommendation(str(stock_code))

        self._update_research_context_banner(
            stock_code=str(stock_code),
            recommendation=recommendation,
        )

        screening_record = df.iloc[row].get("紀錄類型", "")
        if screening_record == "篩選紀錄／未入選":
            from ui_qt.views.recommendation.presenter import screening_research_summary

            evidence_lines = [
                screening_research_summary(df.iloc[row].to_dict()),
                "",
                "原篩選證據：",
                "篩選紀錄／未入選（僅供研究，不代表推薦）。",
                f"標的：{df.iloc[row].get('證券代號', '')} "
                f"{df.iloc[row].get('證券名稱', '')}",
                f"決策日：{df.iloc[row].get('決策日', '')}",
                f"篩選階段：{df.iloc[row].get('階段', '')}",
                f"原篩選狀態：{df.iloc[row].get('原篩選狀態', '')}",
                f"原因代碼：{df.iloc[row].get('原因代碼', '')}",
                f"觀測值／要求值：{df.iloc[row].get('觀測值', '')}／"
                f"{df.iloc[row].get('要求值', '')}",
                f"證據品質：{df.iloc[row].get('證據品質', '')}",
            ]
            warning_text = str(df.iloc[row].get("備註", "") or "").strip()
            if warning_text:
                evidence_lines.append(f"來源警示：{warning_text}")
            self.detail_text.setPlainText("\n".join(evidence_lines))
            return

        html_content = ""

        # Explain 面板 v1：分數拆解（Phase 3.3）
        if recommendation:
            explain_panel = self._generate_explain_panel(recommendation)
            html_content += explain_panel
            html_content += "<hr style='margin: 10px 0;'/>"

        # 顯示推薦理由（Why）
        reason = df.iloc[row].get('推薦理由', '')
        if reason:
            # 格式化推薦理由（使用 HTML 格式）
            formatted_reason = self._format_recommendation_reason(reason)
            html_content += formatted_reason
        else:
            html_content += "<div style='line-height: 1.6;'><p>無推薦理由</p></div>"

        # 顯示 Why Not（反向解釋）
        if recommendation and self.current_config:
            why_not = self._generate_why_not(recommendation, self.current_config)
            html_content += "<hr style='margin: 10px 0;'/>"
            html_content += why_not

        if html_content:
            self.detail_text.setHtml(remove_symbol_icons(html_content))
        else:
            self.detail_text.setPlainText("無詳細信息")
    else:
        self.detail_text.clear()
