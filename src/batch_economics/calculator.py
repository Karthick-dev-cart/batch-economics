"""Pure cost/feasibility/blend/sensitivity math.

No CLI or I/O coupling here on purpose — every function takes a validated
`WorkloadInput` (plus, where relevant, a `PricingTable`) and returns a
result model, so this module is directly unit-testable without going
through Typer at all.

The central rule enforced throughout this module: **batch is only ever a
valid option if the caller's latency SLA can tolerate the batch turnaround
time.** `is_batch_feasible` is the single source of truth for that gate, and
`compare`, `blend`, and `sensitivity` all route through it rather than
assuming batch is always available. Cost savings that violate your SLA
aren't real savings.
"""

from __future__ import annotations

from decimal import Decimal

from batch_economics.models import BlendResult, ComparisonResult, SensitivityTable, WorkloadInput
from batch_economics.pricing import PricingTable

_MILLION = Decimal(1_000_000)
_ZERO = Decimal("0")
_ONE = Decimal("1")
_HUNDRED = Decimal("100")
_QUANT = Decimal("0.000001")

#: Fixed sweep used by `sensitivity()`, matching the CLI's documented output.
DEFAULT_SENSITIVITY_FRACTIONS: tuple[Decimal, ...] = (
    Decimal("0.00"),
    Decimal("0.25"),
    Decimal("0.50"),
    Decimal("0.75"),
    Decimal("1.00"),
)


def is_batch_feasible(sla_hours: float, batch_turnaround_hours: float) -> bool:
    """Whether a latency SLA can tolerate a given batch turnaround.

    Feasible iff `sla_hours >= batch_turnaround_hours`. The boundary case
    (SLA exactly equal to turnaround) counts as **feasible** by design: an
    SLA of exactly N hours can, by definition, tolerate a turnaround of up
    to N hours. This is a deliberate, documented choice, not an oversight —
    callers who want strict headroom below the turnaround should pass a
    tighter `sla_hours` (or a larger `batch_turnaround_hours` to represent
    the worst case rather than the typical case).
    """
    return sla_hours >= batch_turnaround_hours


def realtime_cost_per_day(workload: WorkloadInput, pricing: PricingTable) -> Decimal:
    """Total real-time (synchronous) cost per day for this workload."""
    rate = pricing.rate_for(workload.model)
    input_tokens_per_day = Decimal(workload.volume) * Decimal(workload.avg_input_tokens)
    output_tokens_per_day = Decimal(workload.volume) * Decimal(workload.avg_output_tokens)
    raw = (
        input_tokens_per_day * rate.input_per_million
        + output_tokens_per_day * rate.output_per_million
    ) / _MILLION
    return raw.quantize(_QUANT)


def batch_cost_per_day(workload: WorkloadInput, pricing: PricingTable) -> Decimal:
    """Total batch cost per day for this workload, ignoring feasibility.

    This is the raw discounted price — it does *not* check whether batch is
    actually usable under the workload's SLA. Use `compare()` or `blend()`
    for feasibility-gated results; this function exists so callers can see
    the pure price difference even for an infeasible scenario.
    """
    full_price = realtime_cost_per_day(workload, pricing)
    return (full_price * (_ONE - workload.batch_discount)).quantize(_QUANT)


def _savings_pct(realtime: Decimal, alternative: Decimal) -> Decimal:
    if realtime == _ZERO:
        return _ZERO
    return ((realtime - alternative) / realtime * _HUNDRED).quantize(Decimal("0.01"))


def _fmt_hours(hours: float) -> str:
    return f"{hours:g}"


def compare(workload: WorkloadInput, pricing: PricingTable | None = None) -> ComparisonResult:
    """Full real-time vs. full-batch comparison, gated by SLA feasibility."""
    pricing = pricing or PricingTable()
    rt_cost = realtime_cost_per_day(workload, pricing)
    b_cost = batch_cost_per_day(workload, pricing)
    feasible = is_batch_feasible(workload.sla_hours, workload.batch_turnaround_hours)
    savings = (rt_cost - b_cost).quantize(_QUANT)
    pct = _savings_pct(rt_cost, b_cost)

    sla_str = _fmt_hours(workload.sla_hours)
    turnaround_str = _fmt_hours(workload.batch_turnaround_hours)

    if feasible:
        verdict = (
            f"Batch is feasible: SLA ({sla_str}h) can tolerate the batch turnaround "
            f"({turnaround_str}h). Switching to 100% batch saves ${savings:,.2f}/day "
            f"({pct}%)."
        )
    else:
        verdict = (
            f"Batch is NOT feasible: your SLA ({sla_str}h) cannot tolerate the batch "
            f"turnaround ({turnaround_str}h), regardless of the ${savings:,.2f}/day "
            f"({pct}%) it would save. Cost savings that violate your SLA aren't real "
            "savings — this workload must stay on real-time."
        )

    return ComparisonResult(
        model=workload.model,
        realtime_cost_per_day=rt_cost,
        batch_cost_per_day=b_cost,
        savings_per_day=savings,
        savings_pct=pct,
        feasible=feasible,
        sla_hours=workload.sla_hours,
        batch_turnaround_hours=workload.batch_turnaround_hours,
        verdict=verdict,
    )


def blend(
    workload: WorkloadInput,
    realtime_fraction: Decimal,
    pricing: PricingTable | None = None,
) -> BlendResult:
    """Blended daily cost of keeping `realtime_fraction` of traffic real-time
    and routing the rest (`1 - realtime_fraction`) to batch.

    Respects the same feasibility gate as `compare()`: if the workload's SLA
    cannot tolerate the batch turnaround at all, no traffic can be routed to
    batch regardless of the requested split — the effective real-time
    fraction is forced to 1.0 and the result says so explicitly, rather than
    silently pretending batch is available.
    """
    if not (_ZERO <= realtime_fraction <= _ONE):
        raise ValueError(f"realtime_fraction must be between 0 and 1, got {realtime_fraction}.")

    pricing = pricing or PricingTable()
    rt_cost = realtime_cost_per_day(workload, pricing)
    b_cost = batch_cost_per_day(workload, pricing)
    feasible = is_batch_feasible(workload.sla_hours, workload.batch_turnaround_hours)

    effective_fraction = realtime_fraction if feasible else _ONE

    blended_cost = (
        effective_fraction * rt_cost + (_ONE - effective_fraction) * b_cost
    ).quantize(_QUANT)
    savings = (rt_cost - blended_cost).quantize(_QUANT)
    pct = _savings_pct(rt_cost, blended_cost)
    batch_used = effective_fraction < _ONE

    if not feasible and realtime_fraction < _ONE:
        note = (
            f"Requested {(_ONE - realtime_fraction) * _HUNDRED:.0f}% of traffic to batch, but "
            f"batch is infeasible for this SLA (SLA {_fmt_hours(workload.sla_hours)}h < "
            f"turnaround {_fmt_hours(workload.batch_turnaround_hours)}h) — all traffic forced "
            "to real-time."
        )
    elif not batch_used:
        note = "100% real-time; no batch savings applied."
    else:
        note = (
            f"{effective_fraction * _HUNDRED:.0f}% real-time / "
            f"{(_ONE - effective_fraction) * _HUNDRED:.0f}% batch."
        )

    return BlendResult(
        requested_realtime_fraction=realtime_fraction,
        effective_realtime_fraction=effective_fraction,
        blended_cost_per_day=blended_cost,
        savings_per_day=savings,
        savings_pct=pct,
        batch_used=batch_used,
        feasible=feasible,
        note=note,
    )


def sensitivity(
    workload: WorkloadInput,
    fractions: tuple[Decimal, ...] = DEFAULT_SENSITIVITY_FRACTIONS,
    pricing: PricingTable | None = None,
) -> SensitivityTable:
    """Blended cost/savings across a fixed sweep of real-time fractions."""
    pricing = pricing or PricingTable()
    rows = [blend(workload, fraction, pricing) for fraction in fractions]
    return SensitivityTable(rows=rows)
