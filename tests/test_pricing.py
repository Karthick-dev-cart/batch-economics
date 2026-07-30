from __future__ import annotations

from decimal import Decimal

import pytest

from batch_economics.pricing import (
    DEFAULT_PRICING_TABLE,
    PRICING_AS_OF,
    ModelRate,
    PricingTable,
    UnknownModelError,
)


def test_rate_for_known_model_returns_default_rate() -> None:
    table = PricingTable()
    rate = table.rate_for("claude-opus-4-8")
    assert rate == DEFAULT_PRICING_TABLE["claude-opus-4-8"]


def test_rate_for_unknown_model_raises() -> None:
    table = PricingTable()
    with pytest.raises(UnknownModelError):
        table.rate_for("not-a-real-model")


def test_unknown_model_error_lists_known_models() -> None:
    table = PricingTable()
    with pytest.raises(UnknownModelError, match="claude-opus-4-8"):
        table.rate_for("not-a-real-model")


def test_as_of_date_is_documented() -> None:
    table = PricingTable()
    assert table.as_of == PRICING_AS_OF
    assert table.as_of == "2026-06-01"


def test_custom_rates_table_overrides_default() -> None:
    custom = {
        "my-custom-model": ModelRate(
            input_per_million=Decimal("1.00"),
            output_per_million=Decimal("2.00"),
        )
    }
    table = PricingTable(rates=custom)
    assert table.rate_for("my-custom-model") == custom["my-custom-model"]
    with pytest.raises(UnknownModelError):
        table.rate_for("claude-opus-4-8")


def test_custom_as_of_overrides_default() -> None:
    table = PricingTable(as_of="2020-01-01")
    assert table.as_of == "2020-01-01"


def test_every_default_model_has_positive_rates() -> None:
    for name, rate in DEFAULT_PRICING_TABLE.items():
        assert rate.input_per_million > 0, name
        assert rate.output_per_million > 0, name
