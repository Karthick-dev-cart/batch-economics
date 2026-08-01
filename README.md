# batch-economics

An offline decision calculator for the real-time-vs-batch LLM API tradeoff.

Providers like Anthropic offer a Message Batches API at a significant
discount (modeled here as a configurable `--batch-discount`, e.g. ~50%) in
exchange for turnaround measured in hours rather than seconds. Batch pricing
looks unambiguously attractive on a spreadsheet — until you remember that
your product has a latency requirement. `batch-economics` exists to make
that constraint impossible to miss.

## The core insight

**Cost savings that violate your SLA aren't real savings.**

A pure cost comparison will always show batch as cheaper — that's the whole
point of the discount. But "cheaper" is not the same as "usable." If your
latency SLA is 1 hour and batch turnaround is "up to 24 hours," batch is not
a valid option for that workload, full stop, no matter how large the
percentage saved looks in a table. Most cost calculators don't say this out
loud; they just print "batch is cheaper" as if it were always actionable.
`batch-economics` runs every comparison through an explicit **feasibility
gate** first, and refuses to present infeasible batch savings as a real
option.

## Scope — what this is *not*

`batch-economics` is an **offline planning calculator** you run once (or
periodically) to decide your batching *strategy* before you build anything —
"should this workload be 100% real-time, 100% batch, or some blend, given
its SLA?" It does pure arithmetic over a bundled pricing table and
parameters you supply. It does not call any API, does not look at live
traffic, and does not make per-request routing decisions at runtime.

`pareto-router`, a sibling project in this portfolio, answers a related but
different offline question: given a historical log of *actual* cost/quality
outcomes across models, which choices were empirically worth it? Both tools
are offline analyzers, not live routers — `batch-economics` plans a
real-time-vs-batch split ahead of time from a pricing table, `pareto-router`
audits what already happened from a log.

## Install

```bash
pip install -e ".[dev]"
```

## CLI

Three commands, all pure functions of workload parameters (volume, tokens,
model, SLA, batch turnaround, batch discount) — either passed as flags or
loaded from a `--config <scenario.json>` file (flags override matching
config keys; see `examples/`).

### `compare` — 100% real-time vs. 100% batch, feasibility-gated

```bash
batch-economics compare --volume 50000 --avg-input-tokens 800 \
  --avg-output-tokens 300 --model claude-opus-4-8 \
  --sla-hours 1 --batch-turnaround-hours 24
```

### `blend` — blended cost for one real-time/batch split

```bash
batch-economics blend --volume 50000 --avg-input-tokens 800 \
  --avg-output-tokens 300 --model claude-opus-4-8 --realtime-fraction 0.3
```

### `sensitivity` — the savings curve across a fixed sweep of splits

```bash
batch-economics sensitivity --volume 50000 --avg-input-tokens 800 \
  --avg-output-tokens 300 --model claude-opus-4-8
```

## Two worked examples

`examples/customer_support_bot.json` — a support bot with a tight 1-hour
SLA. Batch would be far cheaper on paper, but a support reply can't wait 24
hours, so batch is infeasible regardless of the discount:

```bash
$ batch-economics compare --config examples/customer_support_bot.json
```

```
       Real-time vs. batch —
         claude-sonnet-4-8
┌────────────┬───────────┬────────┐
│ Metric     │ Real-time │  Batch │
├────────────┼───────────┼────────┤
│ Cost / day │    $75.00 │ $37.50 │
└────────────┴───────────┴────────┘
Raw savings if switched to 100% batch: $37.50/day (50.00%)
NOT FEASIBLE — Batch is NOT feasible: your SLA (1h) cannot tolerate the batch turnaround (24h),
regardless of the $37.50/day (50.00%) it would save. Cost savings that violate your SLA aren't real
savings — this workload must stay on real-time.
```

`examples/nightly_report_generation.json` — an overnight report-generation
job with a 48-hour SLA. Turnaround (24h) comfortably fits inside the SLA, so
full batch is the right call:

```bash
$ batch-economics compare --config examples/nightly_report_generation.json
```

```
       Real-time vs. batch —
          claude-opus-4-8
┌────────────┬───────────┬─────────┐
│ Metric     │ Real-time │   Batch │
├────────────┼───────────┼─────────┤
│ Cost / day │   $675.00 │ $337.50 │
└────────────┴───────────┴─────────┘
Raw savings if switched to 100% batch: $337.50/day (50.00%)
FEASIBLE — Batch is feasible: SLA (48h) can tolerate the batch turnaround (24h). Switching to 100%
batch saves $337.50/day (50.00%).
```

For the nightly workload, `sensitivity` shows the full savings curve as more
traffic shifts to batch:

```bash
$ batch-economics sensitivity --config examples/nightly_report_generation.json
```

```
                  Savings vs. real-time fraction — claude-opus-4-8
┌─────────────┬─────────┬──────────────────┬─────────────┬───────────┬─────────────┐
│ Real-time % │ Batch % │ Blended cost/day │ Savings/day │ Savings % │ Batch used? │
├─────────────┼─────────┼──────────────────┼─────────────┼───────────┼─────────────┤
│          0% │    100% │          $337.50 │     $337.50 │    50.00% │ yes         │
│         25% │     75% │          $421.88 │     $253.12 │    37.50% │ yes         │
│         50% │     50% │          $506.25 │     $168.75 │    25.00% │ yes         │
│         75% │     25% │          $590.62 │      $84.38 │    12.50% │ yes         │
│        100% │      0% │          $675.00 │       $0.00 │     0.00% │ no          │
└─────────────┴─────────┴──────────────────┴─────────────┴───────────┴─────────────┘
```

And `blend` for one specific split, e.g. keeping 25% of nightly-report
traffic real-time (say, for on-demand re-runs) and batching the rest:

```bash
$ batch-economics blend --config examples/nightly_report_generation.json --realtime-fraction 0.25
```

```
        Blended cost — claude-opus-4-8
┌──────────────────────────────────┬─────────┐
│ Metric                           │   Value │
├──────────────────────────────────┼─────────┤
│ Requested real-time fraction     │     25% │
│ Effective real-time fraction     │     25% │
│ Blended cost / day               │ $421.88 │
│ Savings vs. 100% real-time / day │ $253.12 │
│ Savings %                        │  37.50% │
│ Batch used?                      │     yes │
└──────────────────────────────────┴─────────┘
25% real-time / 75% batch.
```

If you try the same split against the support-bot scenario, the feasibility
gate forces everything back to real-time instead of silently batching 75% of
support traffic:

```bash
$ batch-economics blend --config examples/customer_support_bot.json --realtime-fraction 0.25
```

```
      Blended cost — claude-sonnet-4-8
┌──────────────────────────────────┬────────┐
│ Metric                           │  Value │
├──────────────────────────────────┼────────┤
│ Requested real-time fraction     │    25% │
│ Effective real-time fraction     │   100% │
│ Blended cost / day               │ $75.00 │
│ Savings vs. 100% real-time / day │  $0.00 │
│ Savings %                        │  0.00% │
│ Batch used?                      │     no │
└──────────────────────────────────┴────────┘
Requested 75% of traffic to batch, but batch is infeasible for this SLA (SLA 1h < turnaround 24h) —
all traffic forced to real-time.
```

## Architecture

- **`batch_economics.pricing`** — a small, bundled per-model real-time
  pricing table (`DEFAULT_PRICING_TABLE`), USD per one million input/output
  tokens, with a documented `PRICING_AS_OF` date. No network access, no live
  lookups. `PricingTable` also accepts a custom rates mapping at
  construction time.
- **`batch_economics.models`** — Pydantic schemas: `WorkloadInput` (the
  validated request describing volume, tokens, model, SLA, batch turnaround,
  batch discount) and the result models (`ComparisonResult`, `BlendResult`,
  `SensitivityTable`) returned by the calculator.
- **`batch_economics.calculator`** — pure functions, no CLI/IO coupling:
  `realtime_cost_per_day`, `batch_cost_per_day`, `is_batch_feasible`,
  `compare`, `blend`, `sensitivity`. Every function that can involve batch
  routes through `is_batch_feasible` rather than assuming batch is always
  on the table.
- **`batch_economics.config`** — loads a JSON scenario file into a raw dict;
  validation happens once, in `WorkloadInput`, not twice.
- **`batch_economics.cli`** — a thin Typer CLI over the above, rendering
  results as `rich` tables.

### The feasibility gate

```python
def is_batch_feasible(sla_hours: float, batch_turnaround_hours: float) -> bool:
    return sla_hours >= batch_turnaround_hours
```

The boundary case — an SLA exactly equal to the batch turnaround — is
treated as **feasible**: an SLA of exactly N hours can, by definition,
tolerate a turnaround of up to N hours. This is a deliberate, documented
choice. If you want headroom rather than a hard boundary, pass a tighter
`--sla-hours`, or set `--batch-turnaround-hours` to the provider's *worst
case* instead of the typical case.

`compare`, `blend`, and `sensitivity` all call this same gate. In
particular, `blend` and `sensitivity` do **not** let a `--realtime-fraction`
below 1.0 sneak batch traffic in when the SLA can't tolerate the turnaround
— the effective real-time fraction is forced to 1.0 and the output says so
explicitly.

## Pricing table caveat

The bundled `DEFAULT_PRICING_TABLE` in `batch_economics/pricing.py` is
illustrative, sourced from publicly published list prices as of
**2026-06-01**, and is **not** fetched live — this project has no network
access at all. Prices change frequently and vary by region, contract, and
tier. Before relying on this for anything real, replace the numbers with
your own negotiated or current list rates, or pass a custom rates mapping to
`PricingTable(rates=...)`.

## Known limitations

- The pricing table only models per-token input/output rates; it does not
  model prompt caching, tiered volume discounts, or per-request minimums.
- `batch_discount` is a single flat fraction applied uniformly to the whole
  workload — real batch programs may have different discount rates by
  model or token type.
- `sla_hours` and `batch_turnaround_hours` are both treated as single
  scalars (not distributions). A workload with high turnaround variance
  should pass the provider's worst case, not its median, as
  `--batch-turnaround-hours`.
- This tool does not track actual usage or verify that a "batch" workload
  stays within its declared SLA in production — it's a planning aid, not a
  monitor.

## Development

```bash
pip install -e ".[dev]"
ruff check .
mypy src
pytest --cov=batch_economics
```

## License

MIT
