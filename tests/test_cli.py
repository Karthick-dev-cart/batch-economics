from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from batch_economics.cli import app

runner = CliRunner()


def _examples_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "examples"


def _support_bot_args() -> list[str]:
    return ["--config", str(_examples_dir() / "customer_support_bot.json")]


def _nightly_report_args() -> list[str]:
    return ["--config", str(_examples_dir() / "nightly_report_generation.json")]


# --- compare -------------------------------------------------------------


def test_compare_via_flags_exits_zero() -> None:
    result = runner.invoke(
        app,
        [
            "compare",
            "--volume",
            "50000",
            "--avg-input-tokens",
            "800",
            "--avg-output-tokens",
            "300",
            "--model",
            "claude-opus-4-8",
            "--sla-hours",
            "1",
            "--batch-turnaround-hours",
            "24",
        ],
    )
    assert result.exit_code == 0
    assert "NOT FEASIBLE" in result.stdout


def test_compare_infeasible_scenario_says_not_feasible() -> None:
    result = runner.invoke(app, ["compare", *_support_bot_args()])
    assert result.exit_code == 0
    assert "NOT FEASIBLE" in result.stdout
    assert "SLA" in result.stdout


def test_compare_feasible_scenario_says_feasible() -> None:
    result = runner.invoke(app, ["compare", *_nightly_report_args()])
    assert result.exit_code == 0
    assert "FEASIBLE" in result.stdout
    assert "NOT FEASIBLE" not in result.stdout


def test_compare_flag_overrides_config_value() -> None:
    # The support-bot config has sla_hours=1 (infeasible); overriding it with
    # a generous SLA flag should flip the verdict to feasible.
    result = runner.invoke(
        app, ["compare", *_support_bot_args(), "--sla-hours", "48"]
    )
    assert result.exit_code == 0
    assert "FEASIBLE" in result.stdout
    assert "NOT FEASIBLE" not in result.stdout


def test_compare_missing_required_field_exits_nonzero() -> None:
    result = runner.invoke(app, ["compare", "--volume", "100"])
    assert result.exit_code == 1
    assert "Error" in result.output


def test_compare_unknown_model_exits_nonzero() -> None:
    result = runner.invoke(
        app,
        [
            "compare",
            "--volume",
            "100",
            "--avg-input-tokens",
            "10",
            "--avg-output-tokens",
            "10",
            "--model",
            "not-a-real-model",
        ],
    )
    assert result.exit_code == 1
    assert "No pricing entry" in result.output


def test_compare_negative_volume_exits_nonzero() -> None:
    result = runner.invoke(
        app,
        [
            "compare",
            "--volume",
            "-5",
            "--avg-input-tokens",
            "10",
            "--avg-output-tokens",
            "10",
            "--model",
            "claude-opus-4-8",
        ],
    )
    assert result.exit_code == 1


def test_compare_missing_config_file_exits_nonzero(tmp_path: Path) -> None:
    result = runner.invoke(app, ["compare", "--config", str(tmp_path / "missing.json")])
    assert result.exit_code == 1
    assert "Error" in result.output


def test_compare_malformed_config_file_exits_nonzero(tmp_path: Path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{not json", encoding="utf-8")
    result = runner.invoke(app, ["compare", "--config", str(path)])
    assert result.exit_code == 1
    assert "Error" in result.output


# --- blend -----------------------------------------------------------------


def test_blend_via_flags_exits_zero() -> None:
    result = runner.invoke(
        app,
        [
            "blend",
            "--volume",
            "50000",
            "--avg-input-tokens",
            "800",
            "--avg-output-tokens",
            "300",
            "--model",
            "claude-opus-4-8",
            "--realtime-fraction",
            "0.3",
        ],
    )
    assert result.exit_code == 0
    assert "Blended cost" in result.stdout


def test_blend_requires_realtime_fraction() -> None:
    result = runner.invoke(app, ["blend", *_nightly_report_args()])
    assert result.exit_code == 1
    assert "realtime-fraction is required" in result.output


def test_blend_rejects_out_of_range_fraction() -> None:
    result = runner.invoke(
        app, ["blend", *_nightly_report_args(), "--realtime-fraction", "1.5"]
    )
    assert result.exit_code == 1
    assert "Error" in result.output


def test_blend_respects_feasibility_gate_even_with_low_realtime_fraction() -> None:
    """Central regression: blend must not pretend batch is available for an
    infeasible SLA, even when the caller asks for mostly-batch routing."""
    result = runner.invoke(
        app, ["blend", *_support_bot_args(), "--realtime-fraction", "0.05"]
    )
    assert result.exit_code == 0
    assert "Effective real-time fraction" in result.stdout
    assert "100%" in result.stdout
    assert "infeasible" in result.output.lower()


def test_blend_feasible_scenario_actually_uses_batch() -> None:
    result = runner.invoke(
        app, ["blend", *_nightly_report_args(), "--realtime-fraction", "0.25"]
    )
    assert result.exit_code == 0
    assert "yes" in result.stdout.lower()


def test_blend_unknown_model_exits_nonzero() -> None:
    result = runner.invoke(
        app,
        [
            "blend",
            "--volume",
            "100",
            "--avg-input-tokens",
            "10",
            "--avg-output-tokens",
            "10",
            "--model",
            "not-a-real-model",
            "--realtime-fraction",
            "0.5",
        ],
    )
    assert result.exit_code == 1


# --- sensitivity -------------------------------------------------------------


def test_sensitivity_via_config_exits_zero() -> None:
    result = runner.invoke(app, ["sensitivity", *_nightly_report_args()])
    assert result.exit_code == 0
    assert "Savings vs. real-time fraction" in result.stdout


def test_sensitivity_infeasible_scenario_notes_collapse() -> None:
    result = runner.invoke(app, ["sensitivity", *_support_bot_args()])
    assert result.exit_code == 0
    assert "infeasible" in result.output.lower()


def test_sensitivity_feasible_scenario_shows_savings_curve() -> None:
    result = runner.invoke(app, ["sensitivity", *_nightly_report_args()])
    assert result.exit_code == 0
    assert "0%" in result.stdout
    assert "100%" in result.stdout


def test_sensitivity_missing_required_field_exits_nonzero() -> None:
    result = runner.invoke(app, ["sensitivity", "--volume", "100"])
    assert result.exit_code == 1
