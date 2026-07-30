from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from batch_economics.models import WorkloadInput

WorkloadFactory = Callable[..., WorkloadInput]


@pytest.fixture
def base_workload_kwargs() -> dict[str, Any]:
    """A realistic, fully-specified set of workload parameters."""
    return {
        "volume": 50_000,
        "avg_input_tokens": 800,
        "avg_output_tokens": 300,
        "model": "claude-opus-4-8",
        "batch_discount": 0.5,
        "sla_hours": 24.0,
        "batch_turnaround_hours": 24.0,
    }


@pytest.fixture
def workload_factory(base_workload_kwargs: dict[str, Any]) -> WorkloadFactory:
    """Factory fixture: build a `WorkloadInput` with overrides layered on sane
    defaults, so individual tests only specify what they care about."""

    def _make(**overrides: Any) -> WorkloadInput:
        kwargs = {**base_workload_kwargs, **overrides}
        return WorkloadInput(**kwargs)

    return _make
