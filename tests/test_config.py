from __future__ import annotations

import json
from pathlib import Path

import pytest

from batch_economics.config import load_scenario_file


def test_load_valid_scenario_file(tmp_path: Path) -> None:
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps({"volume": 100, "model": "claude-opus-4-8"}), encoding="utf-8")

    data = load_scenario_file(path)
    assert data == {"volume": 100, "model": "claude-opus-4-8"}


def test_load_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_scenario_file(tmp_path / "missing.json")


def test_load_non_object_json_raises_value_error(tmp_path: Path) -> None:
    path = tmp_path / "scenario.json"
    path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")

    with pytest.raises(ValueError, match="JSON object"):
        load_scenario_file(path)


def test_load_malformed_json_raises_value_error(tmp_path: Path) -> None:
    path = tmp_path / "scenario.json"
    path.write_text("{not valid json", encoding="utf-8")

    with pytest.raises(ValueError, match="not valid JSON"):
        load_scenario_file(path)


def test_bundled_example_scenarios_load_successfully() -> None:
    examples_dir = Path(__file__).resolve().parents[1] / "examples"
    support = load_scenario_file(examples_dir / "customer_support_bot.json")
    nightly = load_scenario_file(examples_dir / "nightly_report_generation.json")

    assert support["sla_hours"] == 1
    assert nightly["sla_hours"] == 48
