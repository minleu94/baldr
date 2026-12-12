"""R1 各線路模組沿用入口既有的依賴注入點。"""

from inspect import Parameter, signature
from typing import Any

import pytest

from scripts.scheduled import run_daily_recommendation_learning as runner
from scripts.scheduled.recommendation_learning import (
    active_model_monitor,
    cost_scenario_custody,
    natural_research,
    source_binding,
)


@pytest.mark.parametrize(
    ("module", "entry_name", "dependency"),
    [
        (active_model_monitor, "_scan_active_model_evidence", "_build_natural_outcome_service"),
        (natural_research, "_current_observed_natural_research_fit", "_current_observed_outcome_samples"),
        (cost_scenario_custody, "_cost_scenario_root_conflict", "_stored_cost_scenario"),
        (source_binding, "_resolve_same_run_snapshot_input", "_read_snapshot_invocation_stdout"),
    ],
)
def test_later_slices_forward_current_entrypoint_dependencies(
    module: Any, entry_name: str, dependency: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = getattr(runner, entry_name)
    marker = object()

    def legacy_override(*_args: Any, **_kwargs: Any) -> object:
        return marker

    def receive(*_args: Any, **kwargs: Any) -> object:
        assert kwargs[dependency] is legacy_override
        return marker

    monkeypatch.setattr(runner, dependency, legacy_override)
    monkeypatch.setattr(module, entry_name, receive)
    required = {
        p.name: object()
        for p in signature(entry).parameters.values()
        if p.default is Parameter.empty
    }
    assert entry(**required) is marker
