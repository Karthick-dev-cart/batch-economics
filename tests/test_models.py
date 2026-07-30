from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from batch_economics.models import WorkloadInput


def test_valid_workload_constructs(base_workload_kwargs: dict[str, Any]) -> None:
    workload = WorkloadInput(**base_workload_kwargs)
    assert workload.volume == 50_000
    assert workload.batch_discount == Decimal("0.5")


def test_defaults_apply_when_omitted() -> None:
    workload = WorkloadInput(
        volume=100, avg_input_tokens=10, avg_output_tokens=10, model="claude-opus-4-8"
    )
    assert workload.batch_discount == Decimal("0.5")
    assert workload.sla_hours == 24.0
    assert workload.batch_turnaround_hours == 24.0


def test_negative_volume_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["volume"] = -1
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_zero_volume_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["volume"] = 0
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_negative_tokens_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["avg_input_tokens"] = -5
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_both_tokens_zero_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["avg_input_tokens"] = 0
    base_workload_kwargs["avg_output_tokens"] = 0
    with pytest.raises(ValidationError, match="cannot both be zero"):
        WorkloadInput(**base_workload_kwargs)


def test_one_token_field_zero_is_allowed(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["avg_input_tokens"] = 0
    workload = WorkloadInput(**base_workload_kwargs)
    assert workload.avg_input_tokens == 0


def test_zero_sla_hours_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["sla_hours"] = 0
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_negative_sla_hours_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["sla_hours"] = -1
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_zero_batch_turnaround_hours_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["batch_turnaround_hours"] = 0
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


@pytest.mark.parametrize("discount", [0, 1, -0.1, 1.5])
def test_batch_discount_out_of_open_interval_rejected(
    base_workload_kwargs: dict[str, Any], discount: float
) -> None:
    base_workload_kwargs["batch_discount"] = discount
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_batch_discount_coerced_from_float(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["batch_discount"] = 0.25
    workload = WorkloadInput(**base_workload_kwargs)
    assert workload.batch_discount == Decimal("0.25")


def test_empty_model_name_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["model"] = ""
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)


def test_unknown_field_rejected(base_workload_kwargs: dict[str, Any]) -> None:
    base_workload_kwargs["bogus_field"] = "x"
    with pytest.raises(ValidationError):
        WorkloadInput(**base_workload_kwargs)
