"""Loader for JSON scenario files.

A scenario file is a plain JSON object whose keys match `WorkloadInput`
field names (see `examples/`). It is intentionally *not* validated here —
`load_scenario_file` only guarantees "valid JSON, top-level object" and
returns a raw dict. The CLI merges that dict with any explicit flags
(flags win) and constructs a `WorkloadInput`, which does the real
validation. Keeping validation in one place (the Pydantic model) avoids
two slightly-different sets of rules for "flags" vs. "config file" input.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_scenario_file(path: Path) -> dict[str, Any]:
    """Read PATH as JSON and return it as a dict.

    Raises `FileNotFoundError` if PATH doesn't exist, and `ValueError` if
    the file isn't valid JSON or its top level isn't a JSON object.
    """
    text = path.read_text(encoding="utf-8")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Scenario file {path} is not valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(
            f"Scenario file {path} must contain a JSON object, got {type(data).__name__}."
        )
    return data
