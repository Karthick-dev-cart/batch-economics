"""Bundled per-model real-time pricing table.

Rates are USD per one million tokens, split into input / output, mirroring
how the major providers structure their published pricing. All figures are
illustrative, sourced from publicly published list prices at the time this
table was written, and are **not** pulled live from anywhere — this project
has no network access at all.

PRICING AS OF: 2026-06-01

Prices change frequently and vary by region, contract, and tier. Before
relying on this table for anything real, replace the numbers below with your
own negotiated or current list rates. `PricingTable` also accepts a custom
rates mapping at construction time for exactly this reason.

These figures describe **real-time** (synchronous Messages API) pricing
only. The batch discount applied on top of these rates is a separate,
user-configurable parameter (see `batch_economics.models.WorkloadInput`),
because batch discount programs are typically a flat percentage off the
real-time rate rather than a separately published per-model rate.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

PRICING_AS_OF = "2026-06-01"


@dataclass(frozen=True)
class ModelRate:
    """USD cost per one million tokens, real-time (non-batch) pricing."""

    input_per_million: Decimal
    output_per_million: Decimal


# USD per 1M tokens, real-time pricing. See module docstring for the "as of"
# date and caveats. Model names use this portfolio's convention.
DEFAULT_PRICING_TABLE: dict[str, ModelRate] = {
    "claude-opus-4-8": ModelRate(
        input_per_million=Decimal("15.00"),
        output_per_million=Decimal("75.00"),
    ),
    "claude-sonnet-4-8": ModelRate(
        input_per_million=Decimal("3.00"),
        output_per_million=Decimal("15.00"),
    ),
    "claude-haiku-4-8": ModelRate(
        input_per_million=Decimal("1.00"),
        output_per_million=Decimal("5.00"),
    ),
}

_MILLION = Decimal(1_000_000)


class UnknownModelError(ValueError):
    """Raised when a workload references a model absent from the pricing table."""


class PricingTable:
    """Looks up per-model real-time rates."""

    def __init__(
        self,
        rates: dict[str, ModelRate] | None = None,
        as_of: str = PRICING_AS_OF,
    ) -> None:
        self._rates: dict[str, ModelRate] = (
            dict(DEFAULT_PRICING_TABLE) if rates is None else dict(rates)
        )
        self.as_of = as_of

    def rate_for(self, model: str) -> ModelRate:
        try:
            return self._rates[model]
        except KeyError as exc:
            known = ", ".join(sorted(self._rates)) or "(none)"
            raise UnknownModelError(
                f"No pricing entry for model {model!r}. Known models: {known}. "
                "Pass a custom rates table to PricingTable(...) to add it."
            ) from exc
