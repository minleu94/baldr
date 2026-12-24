"""驗證 PersonalH20Controller 的世代作廢、來源核驗、PIT 特徵日守衛與無 ui_qt.main 反向依賴。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

from app_module.research_session import ResearchStockContextDTO


def test_personal_h20_controller_has_no_reverse_import_of_main() -> None:
    code = (
        "import sys; "
        "import ui_qt.personal_h20_controller as mod; "
        "assert 'ui_qt.main' not in sys.modules; "
        "assert hasattr(mod, 'PersonalH20Controller')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_personal_h20_controller_clear_and_cancel_semantics() -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctrl = PersonalH20Controller()
    cancelled: list[tuple[bool, bool]] = []

    class _FakeWorker:
        def isRunning(self) -> bool:
            return True

        def cancel(self, *, cooperative: bool = True, wait: bool = False) -> None:
            cancelled.append((cooperative, wait))

    cleared = {"chart": 0, "summary": 0, "text": ""}
    workspace = SimpleNamespace(
        report_view=SimpleNamespace(
            clear_personal_h20_price_chart=lambda: cleared.__setitem__("chart", cleared["chart"] + 1),
            personal_h20_label=SimpleNamespace(setText=lambda text: cleared.__setitem__("text", text)),
        ),
        clear_personal_h20_saved_summary=lambda: cleared.__setitem__("summary", cleared["summary"] + 1),
    )

    ctrl.worker = _FakeWorker()
    ctrl.saved_evidence = object()
    g0 = ctrl.generation
    ctrl.clear_product(workspace)

    assert ctrl.generation == g0 + 1
    assert ctrl.worker is not None  # 保留參考直到 native_thread_finished 才釋放，避免 QThread 提早銷毀
    assert ctrl.saved_evidence is None
    assert cancelled == [(True, False)]
    assert cleared["chart"] == 1
    assert cleared["summary"] == 1
    assert "等待此股受驗預測" in cleared["text"]


def test_personal_h20_controller_saved_feature_date_pit_guard() -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctx = ResearchStockContextDTO(stock_code="2330", decision_date="2026-09-14", data_date="2026-09-11")
    sel = SimpleNamespace(
        symbol="2330",
        sample_id="s1",
        prediction_id="p1",
        capture_sha256="sha256:" + "a" * 64,
        manifest_sha256="m1",
        candidate_id="c1",
        contract_hash="h1",
        cycle_id="cy1",
    )
    ref = SimpleNamespace(
        manifest_sha256="m1",
        cycle_id="cy1",
        decision_date="2026-09-14",
    )
    valid_cohort = SimpleNamespace(
        manifest_sha256="m1",
        candidate_id="c1",
        contract_hash="h1",
        cycle_id="cy1",
        decision_date="2026-09-14",
        rows=(
            SimpleNamespace(
                symbol="2330",
                status="available",
                sample_id="s1",
                prediction_id="p1",
                capture_sha256="sha256:" + "a" * 64,
                decision_date="2026-09-14",
                source_date="2026-09-11",
                feature_as_of_date="2026-09-11",
            ),
        ),
    )
    assert PersonalH20Controller.saved_feature_date(ctx, sel, ref, cohort=valid_cohort) == "2026-09-11"

    # Look-ahead guard: feature_as_of_date >= decision_date rejected!
    future_cohort = SimpleNamespace(
        **{
            **valid_cohort.__dict__,
            "rows": (
                SimpleNamespace(
                    **{**valid_cohort.rows[0].__dict__, "feature_as_of_date": "2026-09-14"}
                ),
            ),
        }
    )
    assert PersonalH20Controller.saved_feature_date(ctx, sel, ref, cohort=future_cohort) == ""


def test_personal_h20_controller_rejects_mismatched_bookmark_origin(tmp_path: Path) -> None:
    from ui_qt.personal_h20_controller import PersonalH20Controller

    ctrl = PersonalH20Controller()
    ctx = ResearchStockContextDTO(stock_code="2382", source_kind="personal_h20_research_bookmark")
    assert (
        ctrl.bookmark_origin_for_context(
            ctx, get_configuration=lambda: (tmp_path, tmp_path / "cfg.json")
        )
        is None
    )
