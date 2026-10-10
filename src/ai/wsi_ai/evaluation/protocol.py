"""Pre-registration protocol loader and validator (EVL-03; D-36, D-37).

Torch-free. ``experiments/configs/eval_protocol.yaml`` is a committed template
(``status: template``); Phase 7 fills it and freezes it. The default
:func:`load_protocol` fails closed: it refuses anything that is not frozen, so a
real run can never claim hypotheses that were never pre-registered.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from pathlib import Path

import yaml
from wsi_ai.runtime.paths import eval_protocol_path

PROTOCOL_SCHEMA = "eval-protocol/1.0"

# D-36 always-required top-level keys.
REQUIRED_KEYS = (
    "schema",
    "protocol_version",
    "status",
    "primary_metric",
    "hypotheses",
    "alpha",
    "multiplicity",
    "ci",
    "bootstrap",
    "ece_bins",
    "calibration",
    "deployed_variant",
    "cv",
    "test",
    "amendments",
)

_STATUSES = ("template", "frozen")


class ProtocolError(ValueError):
    """The protocol file is missing, unreadable or violates the D-36 rules."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("invalid evaluation protocol: " + "; ".join(self.problems))


def validate_protocol(data: object, *, require_frozen: bool) -> list[str]:
    """Return the sorted list of problems (empty = valid)."""
    if not isinstance(data, Mapping):
        return ["protocol: must be a mapping"]
    problems: list[str] = []
    for key in REQUIRED_KEYS:
        if key not in data:
            problems.append(f"{key}: missing")
    if "schema" in data and data["schema"] != PROTOCOL_SCHEMA:
        problems.append(f"schema: must be {PROTOCOL_SCHEMA}")
    if "status" in data and data["status"] not in _STATUSES:
        problems.append("status: must be one of template, frozen")
    return sorted(problems)


def load_protocol(path: Path | str | None = None, *, require_frozen: bool = True) -> dict:
    """Load and validate the protocol. Fails closed on a non-frozen file by default."""
    target = Path(path) if path is not None else eval_protocol_path()
    try:
        raw = target.read_bytes()
    except OSError:
        raise ProtocolError([f"protocol file not readable: {target.name}"]) from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise ProtocolError([f"protocol file is not valid YAML: {target.name}"]) from None
    problems = validate_protocol(data, require_frozen=require_frozen)
    if problems:
        raise ProtocolError(problems)
    return data


def protocol_file_sha256(path: Path | str | None = None) -> str:
    """sha256 of the protocol file bytes (comments and whitespace count)."""
    target = Path(path) if path is not None else eval_protocol_path()
    return hashlib.sha256(target.read_bytes()).hexdigest()
