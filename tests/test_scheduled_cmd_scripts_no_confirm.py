from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCHEDULED_DIR = ROOT / "scripts" / "scheduled"


FORBIDDEN_TRADING_LANGUAGE = (
    "buy recommendation",
    "sell recommendation",
    "target price",
    "fair price",
    "high confidence",
    "買進建議",
    "賣出建議",
    "目標價",
    "合理價",
    "高信心",
)


def test_daily_evidence_cmd_wrapper_does_not_confirm() -> None:
    text = (SCHEDULED_DIR / "run_evidence_pipeline_dry_run.cmd").read_text(encoding="utf-8").lower()

    assert "--dry-run" in text
    assert "--confirm" not in text
    assert "--allow-production-db-confirm" not in text


def test_daily_recommendation_snapshot_wrapper_does_not_confirm_or_trade() -> None:
    cmd_text = (SCHEDULED_DIR / "run_recommendation_snapshot.cmd").read_text(encoding="utf-8").lower()
    py_text = (SCHEDULED_DIR / "run_scheduled_recommendation_snapshot.py").read_text(encoding="utf-8").lower()
    text = cmd_text + "\n" + py_text

    assert "recommendation_snapshot" in text
    assert "--confirm" not in text
    assert "--allow-production-db-confirm" not in text
    assert "writes_evidence_db" in text
    assert "auto_trading" in text
    assert "lifecycle_action" in text
    assert 'if not defined export_paper_frozen_source set "export_paper_frozen_source=1"' in cmd_text
    assert 'if "%export_paper_frozen_source%"=="1"' in cmd_text
    assert 'set "export_paper_frozen_source=0"' not in cmd_text
    assert "--export-paper-frozen-source" in cmd_text
    shadow_text = (
        SCHEDULED_DIR / "run_daily_recommendation_learning_pipeline.py"
    ).read_text(encoding="utf-8").lower()
    assert "--export-paper-frozen-source" not in shadow_text


def test_daily_data_update_wrapper_does_not_confirm_or_trade() -> None:
    cmd_text = (SCHEDULED_DIR / "run_daily_data_update_quick.cmd").read_text(encoding="utf-8").lower()
    py_text = (SCHEDULED_DIR / "run_daily_data_update_quick.py").read_text(encoding="utf-8").lower()
    text = cmd_text + "\n" + py_text

    assert "data_update_quick" in text
    assert "--confirm" not in text
    assert "--allow-production-db-confirm" not in text
    assert "production evidence" not in text
    assert 'set "window_weekdays=10"' in cmd_text
    assert "--reverify-unknown-legacy-industry-dates" in cmd_text
    assert (
        'set "monthly_revenue_research_args=--capture-monthly-revenue-research-candidate"'
        in cmd_text
    )
    assert (
        'if /i "%baldr_capture_monthly_revenue_research_candidate%"=="0" '
        'set "monthly_revenue_research_args="'
    ) in cmd_text
    assert "--capture-monthly-revenue-research-candidate" in py_text


def test_official_market_event_wrapper_has_no_prompt_or_broker() -> None:
    cmd_text = (
        SCHEDULED_DIR / "run_official_market_event_backfill.cmd"
    ).read_text(encoding="utf-8").lower()
    py_text = (
        SCHEDULED_DIR / "run_official_market_event_backfill.py"
    ).read_text(encoding="utf-8").lower()
    text = cmd_text + "\n" + py_text

    assert "official_market_event_backfill" in text
    assert "--confirm" not in text
    assert "input(" not in text
    assert "broker_execution" in text
    assert "production_action_allowed" in text


def test_ml_raw_pit_refresh_wrapper_is_noninteractive_and_read_only() -> None:
    cmd_text = (SCHEDULED_DIR / "run_ml_raw_pit_refresh.cmd").read_text(encoding="utf-8").lower()
    py_text = (SCHEDULED_DIR / "run_ml_raw_pit_refresh.py").read_text(encoding="utf-8").lower()
    text = cmd_text + "\n" + py_text

    assert "run_ml_raw_pit_refresh.py" in cmd_text
    assert "--all-universe" in py_text
    assert "query_only" in py_text
    assert "writes_source_database" in py_text
    assert "--confirm" not in text
    assert "input(" not in text


def test_ml_raw_cmd_enables_prospective_candidate_capture_unless_explicitly_disabled() -> None:
    cmd_text = (SCHEDULED_DIR / "run_ml_raw_pit_refresh.cmd").read_text(encoding="utf-8").lower()
    py_text = (SCHEDULED_DIR / "run_ml_raw_pit_refresh.py").read_text(encoding="utf-8").lower()

    assert "prospective_capture_args=--capture-prospective-daily-price-candidate" in cmd_text
    assert 'if "%baldr_enable_ml_prospective_daily_capture%"=="0"' in cmd_text
    assert "--capture-prospective-daily-price-candidate" in py_text


def test_ml_direct_chain_maintenance_wrapper_is_noninteractive_and_fail_closed() -> None:
    cmd_text = (
        SCHEDULED_DIR / "run_ml_direct_chain_maintenance.cmd"
    ).read_text(encoding="utf-8").lower()
    py_text = (
        SCHEDULED_DIR / "run_ml_direct_chain_maintenance.py"
    ).read_text(encoding="utf-8").lower()
    text = cmd_text + "\n" + py_text

    assert "maintain_ml_direct_v3_refresh_chain.py" in text
    assert "--watch-formal-inputs" not in text
    assert '"--max-restarts",\n        "1",' in py_text
    assert "query_only" in text
    assert "writes_source_database" in text
    assert "formal_oos_allowed" in text
    assert "production_alpha_bp" in text
    assert "broker_order_allowed" in text
    assert "input(" not in text
    assert "--confirm" not in text


def test_ml_allocation_copilot_wrapper_is_fail_closed() -> None:
    text = (
        SCHEDULED_DIR / "run_ml_allocation_copilot.cmd"
    ).read_text(encoding="utf-8").lower()

    assert "run_daily_ml_allocation_orchestration.py" in text
    assert "--confirm" not in text
    assert "--allow-production-db-confirm" not in text
    assert "ml_allocation_promotion_evidence" not in text
    assert "--promotion-evidence" not in text
    assert "--promotion-authorization" not in text
    assert "--auto-catch-up" in text


def test_ml_promotion_authority_wrapper_is_independent_and_noninteractive() -> None:
    text = (
        SCHEDULED_DIR / "run_ml_promotion_authority.cmd"
    ).read_text(encoding="utf-8").lower()

    assert "run_ml_promotion_authority.py" in text
    assert "--confirm" not in text
    assert "--allow-production-db-confirm" not in text
    assert "promotion_authorization" not in text


def test_ml_promotion_evidence_wrapper_is_unsigned_and_noninteractive() -> None:
    text = (
        SCHEDULED_DIR / "run_ml_promotion_evidence.cmd"
    ).read_text(encoding="utf-8").lower()

    assert "run_ml_promotion_evidence_pipeline.py" in text
    assert "--confirm" not in text
    assert "--allow-production-db-confirm" not in text
    assert "promotion_authorization" not in text


def test_decision_evidence_wrapper_is_the_dedicated_confirm_boundary() -> None:
    cmd_text = (
        SCHEDULED_DIR / "run_decision_evidence_capture.cmd"
    ).read_text(encoding="utf-8").lower()
    py_text = (
        SCHEDULED_DIR / "run_scheduled_decision_evidence_capture.py"
    ).read_text(encoding="utf-8").lower()

    assert "run_scheduled_decision_evidence_capture.py" in cmd_text
    assert "capture_decision_desk_snapshot.py" in py_text
    assert "capture_evidence_events.py" in py_text
    assert '"--confirm"' in py_text
    assert "changes_portfolio_state" in py_text
    assert "broker_execution" in py_text


def test_forward_outcome_wrapper_stays_readonly_until_explicit_writer_authorization() -> None:
    cmd_text = (SCHEDULED_DIR / "run_forward_outcomes_daily.cmd").read_text(encoding="utf-8").lower()
    py_text = (SCHEDULED_DIR / "run_scheduled_forward_outcomes.py").read_text(encoding="utf-8").lower()
    service_text = (ROOT / "app_module" / "scheduled_forward_outcome_service.py").read_text(
        encoding="utf-8"
    ).lower()
    text = cmd_text + "\n" + py_text + "\n" + service_text

    assert "run_scheduled_forward_outcomes.py" in cmd_text
    assert "--confirm" not in cmd_text
    assert "--allow-production-db-confirm" not in cmd_text
    assert 'parser.add_argument("--confirm", action="store_true")' in py_text
    assert "--allow-production-db-confirm" in py_text
    assert "if confirm and resolved_db == production_db and not allow_production_db_confirm:" in service_text
    assert "--require-cohort-identity" in cmd_text
    assert "recommendation_included" in cmd_text
    assert "evidence_outcomes" in text
    assert "research_only" in text
    assert "auto_trading" in text
    assert "broker_order_allowed" in text
    assert "daily_prices" in text


def test_readme_limits_confirm_to_the_dedicated_capture_task() -> None:
    text = (SCHEDULED_DIR / "README.md").read_text(encoding="utf-8").lower()

    assert "decision/evidence 的 `--confirm` 僅限專用擷取入口" in text
    assert "evidence pipeline dry-run 不寫入正式 evidence db" in text
    assert "forward outcomes 的定時 wrapper 保持唯讀" in text
    assert "不會執行交易或改變券商狀態" in text


def test_scheduled_cmd_docs_have_no_trading_language() -> None:
    offenders: list[tuple[str, str]] = []
    for path in SCHEDULED_DIR.glob("*"):
        if path.suffix.lower() not in {".cmd", ".md"}:
            continue
        text = path.read_text(encoding="utf-8").lower()
        for phrase in FORBIDDEN_TRADING_LANGUAGE:
            if phrase.lower() in text:
                offenders.append((path.name, phrase))

    assert offenders == []


def test_no_cmd_wrapper_uses_set_execution_policy() -> None:
    offenders: list[str] = []
    for path in SCHEDULED_DIR.glob("*.cmd"):
        if "set-executionpolicy" in path.read_text(encoding="utf-8").lower():
            offenders.append(path.name)

    assert offenders == []
