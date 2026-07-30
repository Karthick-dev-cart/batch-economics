"""Pydantic input/output schemas for batch-economics.

`WorkloadInput` is the single validated description of a request workload —
everything the calculator needs to compare real-time vs. batch cost and
feasibility. The result models (`ComparisonResult`, `BlendResult`,
`SensitivityTable`) are what `batch_economics.calculator` returns; keeping
them as models (rather than raw tuples/dicts) gives the CLI a stable,
typed contract to render.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _coerce_decimal(value: Any) -> Any:
    """Coerce int/float/str to Decimal via str() to avoid binary-float noise."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return Decimal(str(value))
    return value


class WorkloadInput(BaseModel):
    """Validated parameters describing one LLM request workload."""

    model_config = ConfigDict(extra="forbid")

    volume: int = Field(gt=0, description="Requests per day.")
    avg_input_tokens: int = Field(ge=0, description="Average input tokens per request.")
    avg_output_tokens: int = Field(ge=0, description="Average output tokens per request.")
    model: str = Field(min_length=1, description="Model name, looked up in the pricing table.")
    batch_discount: Decimal = Field(
        default=Decimal("0.5"),
        gt=0,
        lt=1,
        description=(
            "Fraction discounted off real-time price for batch requests (e.g. 0.5 = 50% off)."
        ),
    )
    sla_hours: float = Field(
        default=24.0, gt=0, description="Caller's max acceptable latency, in hours."
    )
    batch_turnaround_hours: float = Field(
        default=24.0, gt=0, description="Typical/worst-case batch turnaround, in hours."
    )

    @field_validator("batch_discount", mode="before")
    @classmethod
    def _coerce_batch_discount(cls, value: Any) -> Any:
        return _coerce_decimal(value)

    @model_validator(mode="after")
    def _require_some_tokens(self) -> WorkloadInput:
        if self.avg_input_tokens == 0 and self.avg_output_tokens == 0:
            raise ValueError("avg_input_tokens and avg_output_tokens cannot both be zero.")
        return self


class ComparisonResult(BaseModel):
    """Result of comparing 100% real-time vs. 100% batch for one workload."""

    model_config = ConfigDict(extra="forbid")

    model: str
    realtime_cost_per_day: Decimal
    batch_cost_per_day: Decimal
    savings_per_day: Decimal
    savings_pct: Decimal
    feasible: bool
    sla_hours: float
    batch_turnaround_hours: float
    verdict: str


class BlendResult(BaseModel):
    """Result of blending real-time and batch traffic at a given split."""

    model_config = ConfigDict(extra="forbid")

    requested_realtime_fraction: Decimal
    effective_realtime_fraction: Decimal
    blended_cost_per_day: Decimal
    savings_per_day: Decimal
    savings_pct: Decimal
    batch_used: bool
    feasible: bool
    note: str


class SensitivityTable(BaseModel):
    """A savings-vs-realtime-fraction sweep, one `BlendResult` per fraction."""

    model_config = ConfigDict(extra="forbid")

    rows: list[BlendResult]
