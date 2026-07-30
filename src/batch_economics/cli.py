from __future__ import annotations

from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table

from batch_economics.calculator import blend as blend_workload
from batch_economics.calculator import compare as compare_workload
from batch_economics.calculator import sensitivity as sensitivity_workload
from batch_economics.config import load_scenario_file
from batch_economics.models import WorkloadInput
from batch_economics.pricing import UnknownModelError

app = typer.Typer(
    add_completion=False,
    help=(
        "Offline planning calculator for the real-time-vs-batch LLM API cost/latency "
        "tradeoff. Not a live router — see README for the scope boundary."
    ),
)
console = Console()
error_console = Console(stderr=True)

_CONFIG_HELP = (
    "Path to a JSON scenario file providing any WorkloadInput field "
    "(see examples/). Explicit flags below override matching keys in the file."
)


def _merge(flag_value: Any, config: dict[str, Any], key: str) -> Any:
    return flag_value if flag_value is not None else config.get(key)


def _load_config(config_path: Path | None) -> dict[str, Any]:
    if config_path is None:
        return {}
    try:
        return load_scenario_file(config_path)
    except FileNotFoundError as exc:
        error_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    except ValueError as exc:
        error_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc


def _build_workload(
    config: dict[str, Any],
    *,
    volume: int | None,
    avg_input_tokens: int | None,
    avg_output_tokens: int | None,
    model: str | None,
    sla_hours: float | None,
    batch_turnaround_hours: float | None,
    batch_discount: float | None,
) -> WorkloadInput:
    fields: dict[str, Any] = {}
    for key, value in (
        ("volume", _merge(volume, config, "volume")),
        ("avg_input_tokens", _merge(avg_input_tokens, config, "avg_input_tokens")),
        ("avg_output_tokens", _merge(avg_output_tokens, config, "avg_output_tokens")),
        ("model", _merge(model, config, "model")),
        ("sla_hours", _merge(sla_hours, config, "sla_hours")),
        (
            "batch_turnaround_hours",
            _merge(batch_turnaround_hours, config, "batch_turnaround_hours"),
        ),
        ("batch_discount", _merge(batch_discount, config, "batch_discount")),
    ):
        if value is not None:
            fields[key] = value

    try:
        return WorkloadInput(**fields)
    except ValidationError as exc:
        error_console.print(f"[red]Error:[/red] Invalid workload parameters.\n{exc}")
        raise typer.Exit(code=1) from exc


@app.command()
def compare(
    volume: int | None = typer.Option(None, "--volume", help="Requests per day."),
    avg_input_tokens: int | None = typer.Option(
        None, "--avg-input-tokens", help="Average input tokens per request."
    ),
    avg_output_tokens: int | None = typer.Option(
        None, "--avg-output-tokens", help="Average output tokens per request."
    ),
    model: str | None = typer.Option(
        None, "--model", help="Model name, looked up in the bundled pricing table."
    ),
    sla_hours: float | None = typer.Option(
        None, "--sla-hours", help="Caller's max acceptable latency, in hours. Default 24."
    ),
    batch_turnaround_hours: float | None = typer.Option(
        None,
        "--batch-turnaround-hours",
        help="Typical/worst-case batch turnaround, in hours. Default 24.",
    ),
    batch_discount: float | None = typer.Option(
        None,
        "--batch-discount",
        help="Fraction discounted off real-time price for batch. Default 0.5.",
    ),
    config: Path | None = typer.Option(None, "--config", help=_CONFIG_HELP),
) -> None:
    """Compare 100% real-time vs. 100% batch cost, gated by SLA feasibility."""
    cfg = _load_config(config)
    workload = _build_workload(
        cfg,
        volume=volume,
        avg_input_tokens=avg_input_tokens,
        avg_output_tokens=avg_output_tokens,
        model=model,
        sla_hours=sla_hours,
        batch_turnaround_hours=batch_turnaround_hours,
        batch_discount=batch_discount,
    )

    try:
        result = compare_workload(workload)
    except UnknownModelError as exc:
        error_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"Real-time vs. batch — {workload.model}")
    table.add_column("Metric")
    table.add_column("Real-time", justify="right")
    table.add_column("Batch", justify="right")
    table.add_row(
        "Cost / day",
        f"${result.realtime_cost_per_day:,.2f}",
        f"${result.batch_cost_per_day:,.2f}",
    )
    console.print(table)
    console.print(
        f"Raw savings if switched to 100% batch: ${result.savings_per_day:,.2f}/day "
        f"({result.savings_pct}%)"
    )

    if result.feasible:
        console.print(f"[green]FEASIBLE[/green] — {result.verdict}")
    else:
        console.print(f"[red]NOT FEASIBLE[/red] — {result.verdict}")


@app.command()
def blend(
    volume: int | None = typer.Option(None, "--volume", help="Requests per day."),
    avg_input_tokens: int | None = typer.Option(
        None, "--avg-input-tokens", help="Average input tokens per request."
    ),
    avg_output_tokens: int | None = typer.Option(
        None, "--avg-output-tokens", help="Average output tokens per request."
    ),
    model: str | None = typer.Option(
        None, "--model", help="Model name, looked up in the bundled pricing table."
    ),
    realtime_fraction: float | None = typer.Option(
        None,
        "--realtime-fraction",
        help="Fraction (0-1) of traffic that is genuinely latency-sensitive and must "
        "stay real-time; the rest is routed to batch.",
    ),
    sla_hours: float | None = typer.Option(
        None, "--sla-hours", help="Caller's max acceptable latency, in hours. Default 24."
    ),
    batch_turnaround_hours: float | None = typer.Option(
        None,
        "--batch-turnaround-hours",
        help="Typical/worst-case batch turnaround, in hours. Default 24.",
    ),
    batch_discount: float | None = typer.Option(
        None,
        "--batch-discount",
        help="Fraction discounted off real-time price for batch. Default 0.5.",
    ),
    config: Path | None = typer.Option(None, "--config", help=_CONFIG_HELP),
) -> None:
    """Blended cost of routing (1 - realtime-fraction) of traffic to batch."""
    cfg = _load_config(config)
    workload = _build_workload(
        cfg,
        volume=volume,
        avg_input_tokens=avg_input_tokens,
        avg_output_tokens=avg_output_tokens,
        model=model,
        sla_hours=sla_hours,
        batch_turnaround_hours=batch_turnaround_hours,
        batch_discount=batch_discount,
    )

    fraction_value = _merge(realtime_fraction, cfg, "realtime_fraction")
    if fraction_value is None:
        error_console.print(
            "[red]Error:[/red] --realtime-fraction is required "
            "(pass it directly or set 'realtime_fraction' in --config)."
        )
        raise typer.Exit(code=1)

    try:
        fraction = Decimal(str(fraction_value))
    except InvalidOperation as exc:
        error_console.print(f"[red]Error:[/red] Invalid --realtime-fraction {fraction_value!r}.")
        raise typer.Exit(code=1) from exc

    try:
        result = blend_workload(workload, fraction)
    except (ValueError, UnknownModelError) as exc:
        error_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"Blended cost — {workload.model}")
    table.add_column("Metric")
    table.add_column("Value", justify="right")
    table.add_row(
        "Requested real-time fraction", f"{result.requested_realtime_fraction * 100:.0f}%"
    )
    table.add_row(
        "Effective real-time fraction", f"{result.effective_realtime_fraction * 100:.0f}%"
    )
    table.add_row("Blended cost / day", f"${result.blended_cost_per_day:,.2f}")
    table.add_row("Savings vs. 100% real-time / day", f"${result.savings_per_day:,.2f}")
    table.add_row("Savings %", f"{result.savings_pct}%")
    table.add_row("Batch used?", "yes" if result.batch_used else "no")
    console.print(table)
    console.print(result.note)


@app.command()
def sensitivity(
    volume: int | None = typer.Option(None, "--volume", help="Requests per day."),
    avg_input_tokens: int | None = typer.Option(
        None, "--avg-input-tokens", help="Average input tokens per request."
    ),
    avg_output_tokens: int | None = typer.Option(
        None, "--avg-output-tokens", help="Average output tokens per request."
    ),
    model: str | None = typer.Option(
        None, "--model", help="Model name, looked up in the bundled pricing table."
    ),
    sla_hours: float | None = typer.Option(
        None, "--sla-hours", help="Caller's max acceptable latency, in hours. Default 24."
    ),
    batch_turnaround_hours: float | None = typer.Option(
        None,
        "--batch-turnaround-hours",
        help="Typical/worst-case batch turnaround, in hours. Default 24.",
    ),
    batch_discount: float | None = typer.Option(
        None,
        "--batch-discount",
        help="Fraction discounted off real-time price for batch. Default 0.5.",
    ),
    config: Path | None = typer.Option(None, "--config", help=_CONFIG_HELP),
) -> None:
    """Print blended cost/savings across a fixed sweep of real-time fractions."""
    cfg = _load_config(config)
    workload = _build_workload(
        cfg,
        volume=volume,
        avg_input_tokens=avg_input_tokens,
        avg_output_tokens=avg_output_tokens,
        model=model,
        sla_hours=sla_hours,
        batch_turnaround_hours=batch_turnaround_hours,
        batch_discount=batch_discount,
    )

    try:
        table_result = sensitivity_workload(workload)
    except UnknownModelError as exc:
        error_console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"Savings vs. real-time fraction — {workload.model}")
    table.add_column("Real-time %", justify="right")
    table.add_column("Batch %", justify="right")
    table.add_column("Blended cost/day", justify="right")
    table.add_column("Savings/day", justify="right")
    table.add_column("Savings %", justify="right")
    table.add_column("Batch used?")
    for row in table_result.rows:
        table.add_row(
            f"{row.effective_realtime_fraction * 100:.0f}%",
            f"{(1 - row.effective_realtime_fraction) * 100:.0f}%",
            f"${row.blended_cost_per_day:,.2f}",
            f"${row.savings_per_day:,.2f}",
            f"{row.savings_pct}%",
            "yes" if row.batch_used else "no",
        )
    console.print(table)

    if table_result.rows and not table_result.rows[0].feasible:
        console.print(
            "[red]Note:[/red] batch is infeasible for this SLA — every row above collapses "
            "to 100% real-time regardless of the requested fraction."
        )


if __name__ == "__main__":
    app()
