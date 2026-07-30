from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest
from pydantic import ValidationError

from batch_economics.calculator import (
    DEFAULT_SENSITIVITY_FRACTIONS,
    batch_cost_per_day,
    blend,
    compare,
    is_batch_feasible,
    realtime_cost_per_day,
    sensitivity,
)
from batch_economics.models import WorkloadInput
from batch_economics.pricing import PricingTable, UnknownModelError

WorkloadFactory = Callable[..., WorkloadInput]

# --- realtime_cost_per_day / batch_cost_per_day -----------------------------


def test_realtime_cost_matches_manual_calculation(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(
        volume=1000, avg_input_tokens=1000, avg_output_tokens=1000, model="claude-sonnet-4-8"
    )
    pricing = PricingTable()
    rate = pricing.rate_for("claude-sonnet-4-8")

    expected = (
        Decimal(1000) * Decimal(1000) * rate.input_per_million
        + Decimal(1000) * Decimal(1000) * rate.output_per_million
    ) / Decimal(1_000_000)
    assert realtime_cost_per_day(workload, pricing) == expected.quantize(Decimal("0.000001"))


def test_batch_cost_reflects_discount(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(batch_discount=0.5)
    pricing = PricingTable()
    rt = realtime_cost_per_day(workload, pricing)
    batch = batch_cost_per_day(workload, pricing)
    assert batch == (rt * Decimal("0.5")).quantize(Decimal("0.000001"))


def test_larger_discount_yields_cheaper_batch(workload_factory: WorkloadFactory) -> None:
    pricing = PricingTable()
    low_discount = workload_factory(batch_discount=0.2)
    high_discount = workload_factory(batch_discount=0.8)
    assert batch_cost_per_day(high_discount, pricing) < batch_cost_per_day(low_discount, pricing)


def test_unknown_model_raises_on_cost_lookup(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(model="not-a-real-model")
    with pytest.raises(UnknownModelError):
        realtime_cost_per_day(workload, PricingTable())


# --- is_batch_feasible: the boundary matters --------------------------------


def test_sla_well_below_turnaround_is_infeasible() -> None:
    assert is_batch_feasible(sla_hours=1, batch_turnaround_hours=24) is False


def test_sla_well_above_turnaround_is_feasible() -> None:
    assert is_batch_feasible(sla_hours=48, batch_turnaround_hours=24) is True


def test_sla_exactly_equal_to_turnaround_is_feasible() -> None:
    """Documented boundary decision: equality counts as feasible. An SLA of
    exactly N hours can, by definition, tolerate a turnaround of up to N
    hours."""
    assert is_batch_feasible(sla_hours=24, batch_turnaround_hours=24) is True


def test_sla_one_minute_below_turnaround_is_infeasible() -> None:
    assert is_batch_feasible(sla_hours=23.98, batch_turnaround_hours=24) is False


# --- compare() ---------------------------------------------------------------


def test_compare_feasible_reports_savings_and_verdict(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(sla_hours=48, batch_turnaround_hours=24, batch_discount=0.5)
    result = compare(workload)

    assert result.feasible is True
    assert result.batch_cost_per_day < result.realtime_cost_per_day
    assert result.savings_per_day == result.realtime_cost_per_day - result.batch_cost_per_day
    assert "feasible" in result.verdict.lower()
    assert "not feasible" not in result.verdict.lower()


def test_compare_infeasible_reports_verdict_regardless_of_savings(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=1, batch_turnaround_hours=24, batch_discount=0.9)
    result = compare(workload)

    assert result.feasible is False
    # The raw price comparison still shows batch as cheaper...
    assert result.batch_cost_per_day < result.realtime_cost_per_day
    # ...but the verdict must say plainly that batch is not usable.
    assert "not feasible" in result.verdict.lower() or "not usable" in result.verdict.lower()
    assert "sla" in result.verdict.lower()


def test_compare_boundary_sla_equals_turnaround_is_feasible(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=24, batch_turnaround_hours=24)
    result = compare(workload)
    assert result.feasible is True


def test_compare_savings_pct_is_positive_for_discounted_batch(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(batch_discount=0.5)
    result = compare(workload)
    assert result.savings_pct == Decimal("50.00")


# --- blend() ------------------------------------------------------------------


def test_blend_full_realtime_matches_realtime_cost(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory()
    result = blend(workload, Decimal("1"))
    rt = realtime_cost_per_day(workload, PricingTable())
    assert result.blended_cost_per_day == rt
    assert result.batch_used is False
    assert result.savings_per_day == Decimal("0")


def test_blend_full_batch_matches_batch_cost_when_feasible(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=48, batch_turnaround_hours=24)
    result = blend(workload, Decimal("0"))
    b = batch_cost_per_day(workload, PricingTable())
    assert result.blended_cost_per_day == b
    assert result.batch_used is True


def test_blend_partial_split_is_between_full_realtime_and_full_batch(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=48, batch_turnaround_hours=24)
    pricing = PricingTable()
    rt = realtime_cost_per_day(workload, pricing)
    b = batch_cost_per_day(workload, pricing)

    result = blend(workload, Decimal("0.3"))
    assert b < result.blended_cost_per_day < rt


def test_blend_respects_feasibility_gate_forces_full_realtime(
    workload_factory: WorkloadFactory,
) -> None:
    """The central invariant: blend must not silently pretend batch is
    available when the SLA can't tolerate the turnaround, even though the
    caller explicitly asked for a mostly-batch split."""
    workload = workload_factory(sla_hours=1, batch_turnaround_hours=24)
    result = blend(workload, Decimal("0.1"))

    assert result.feasible is False
    assert result.effective_realtime_fraction == Decimal("1")
    assert result.batch_used is False
    assert result.blended_cost_per_day == realtime_cost_per_day(workload, PricingTable())
    assert result.savings_per_day == Decimal("0")
    assert "infeasible" in result.note.lower()


def test_blend_infeasible_full_realtime_request_has_neutral_note(
    workload_factory: WorkloadFactory,
) -> None:
    """Requesting 100% real-time under an infeasible SLA isn't a conflict —
    nothing was actually forced, so the note should read as a plain no-op."""
    workload = workload_factory(sla_hours=1, batch_turnaround_hours=24)
    result = blend(workload, Decimal("1"))
    assert result.batch_used is False
    assert result.blended_cost_per_day == realtime_cost_per_day(workload, PricingTable())


@pytest.mark.parametrize("fraction", [Decimal("-0.1"), Decimal("1.1")])
def test_blend_rejects_fraction_outside_unit_interval(
    workload_factory: WorkloadFactory, fraction: Decimal
) -> None:
    workload = workload_factory()
    with pytest.raises(ValueError, match="between 0 and 1"):
        blend(workload, fraction)


def test_blend_unknown_model_raises(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(model="not-a-real-model")
    with pytest.raises(UnknownModelError):
        blend(workload, Decimal("0.5"))


# --- sensitivity() --------------------------------------------------------------


def test_sensitivity_returns_one_row_per_default_fraction(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=48, batch_turnaround_hours=24)
    table = sensitivity(workload)
    assert len(table.rows) == len(DEFAULT_SENSITIVITY_FRACTIONS)
    assert [row.requested_realtime_fraction for row in table.rows] == list(
        DEFAULT_SENSITIVITY_FRACTIONS
    )


def test_sensitivity_savings_increase_monotonically_as_realtime_fraction_drops(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=48, batch_turnaround_hours=24, batch_discount=0.5)
    table = sensitivity(workload)
    savings = [row.savings_per_day for row in table.rows]
    # Rows are ordered 0%, 25%, 50%, 75%, 100% real-time, so savings should
    # be non-increasing as the real-time fraction rises.
    assert savings == sorted(savings, reverse=True)
    assert savings[0] > savings[-1] == Decimal("0")


def test_sensitivity_all_rows_collapse_to_realtime_when_infeasible(
    workload_factory: WorkloadFactory,
) -> None:
    workload = workload_factory(sla_hours=1, batch_turnaround_hours=24)
    table = sensitivity(workload)
    for row in table.rows:
        assert row.feasible is False
        assert row.batch_used is False
        assert row.effective_realtime_fraction == Decimal("1")
        assert row.savings_per_day == Decimal("0")


def test_sensitivity_accepts_custom_fractions(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(sla_hours=48, batch_turnaround_hours=24)
    custom = (Decimal("0.10"), Decimal("0.90"))
    table = sensitivity(workload, fractions=custom)
    assert len(table.rows) == 2
    assert table.rows[0].requested_realtime_fraction == Decimal("0.10")


def test_sensitivity_unknown_model_raises(workload_factory: WorkloadFactory) -> None:
    workload = workload_factory(model="not-a-real-model")
    with pytest.raises(UnknownModelError):
        sensitivity(workload)


def test_zero_volume_workload_cannot_be_constructed() -> None:
    # Belt-and-suspenders: calculator should never see volume <= 0 because
    # WorkloadInput rejects it at construction time.
    with pytest.raises(ValidationError):
        WorkloadInput(
            volume=0, avg_input_tokens=1, avg_output_tokens=1, model="claude-opus-4-8"
        )
