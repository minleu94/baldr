"""驗證 ui_qt/main_window_services.py 服務組裝、啟動順序與無 ui_qt.main 反向依賴。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from app_module.application_bootstrap import resolve_application_settings
from data_module.config import TWStockConfig


def test_main_window_services_has_no_reverse_import_of_main() -> None:
    code = (
        "import sys; "
        "import ui_qt.main_window_services as mod; "
        "assert 'ui_qt.main' not in sys.modules; "
        "assert hasattr(mod, 'assemble_main_window_services')"
    )
    completed = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def test_resolve_personal_policy_config_path_validation(tmp_path: Path) -> None:
    from ui_qt.main_window_services import resolve_personal_policy_config_path

    abs_path = tmp_path / "policy.json"
    assert resolve_personal_policy_config_path(abs_path) == abs_path.resolve()
    assert (
        resolve_personal_policy_config_path(None, configured_path=abs_path)
        == abs_path.resolve()
    )
    with pytest.raises(ValueError, match="絕對路徑"):
        resolve_personal_policy_config_path("relative/policy.json")


def test_assemble_main_window_services_startup_order_and_ml_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ui_qt.main_window_services import assemble_main_window_services

    data_root = tmp_path / "FA_Data"
    output_root = tmp_path / "output"
    data_root.mkdir()
    output_root.mkdir()
    monkeypatch.setenv("DATA_ROOT", str(data_root))
    monkeypatch.setenv("OUTPUT_ROOT", str(output_root))

    settings = resolve_application_settings(
        environ={
            "DATA_ROOT": str(data_root),
            "OUTPUT_ROOT": str(output_root),
            "LOCALAPPDATA": str(tmp_path / "local"),
        }
    )
    steps: list[str] = []
    bundle = assemble_main_window_services(
        application_settings=settings,
        on_startup_step=steps.append,
        config_factory=lambda: TWStockConfig(
            data_root=data_root, output_root=output_root, profile="test"
        ),
    )

    assert steps == ["正在讀取資料設定", "正在建立分析服務", "正在連接研究資料"]
    assert bundle.screening_service is not None
    assert bundle.recommendation_service is not None
    assert bundle.update_service is not None
    assert bundle.backtest_service is not None
    assert bundle.stock_research_report_service is not None
    assert bundle.decision_outcome_journey_service is not None
    assert bundle.personal_portfolio.portfolio_service is not None
