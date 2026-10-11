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
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


class ProtocolError(ValueError):
    """The protocol file is missing, unreadable or violates the D-36 rules."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = list(problems)
        super().__init__("invalid evaluation protocol: " + "; ".join(self.problems))


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _block(problems: list[str], data: Mapping, key: str, subkeys: tuple[str, ...]) -> Mapping | None:
    """Return ``data[key]`` as a mapping after reporting missing subkeys (None if absent/invalid)."""
    if key not in data:
        return None  # already reported as a missing top-level key
    block = data[key]
    if not isinstance(block, Mapping):
        problems.append(f"{key}: must be a mapping")
        return None
    for sub in subkeys:
        if sub not in block:
            problems.append(f"{key}.{sub}: missing")
    return block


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
    if "protocol_version" in data:
        version = data["protocol_version"]
        if not _is_int(version) or version < 1:
            problems.append("protocol_version: must be an integer >= 1")
    if "status" in data and data["status"] not in _STATUSES:
        problems.append("status: must be one of template, frozen")
    if "primary_metric" in data and data["primary_metric"] != "cv_roc_auc":
        problems.append("primary_metric: must be cv_roc_auc")

    hypotheses = _block(problems, data, "hypotheses", ("H1", "H2", "H3"))
    if hypotheses is not None:
        for name in ("H1", "H2", "H3"):
            if name not in hypotheses:
                continue
            hyp = hypotheses[name]
            if not isinstance(hyp, Mapping):
                problems.append(f"hypotheses.{name}: must be a mapping")
                continue
            for side in ("a", "b"):
                if side not in hyp:
                    problems.append(f"hypotheses.{name}.{side}: missing")

    if "alpha" in data:
        alpha = data["alpha"]
        if not _is_number(alpha) or not 0 < alpha < 1:
            problems.append("alpha: must be a number in (0, 1)")

    multiplicity = _block(problems, data, "multiplicity", ("method", "family"))
    if multiplicity is not None:
        if "method" in multiplicity and multiplicity["method"] != "holm":
            problems.append("multiplicity.method: must be holm")
        if "family" in multiplicity:
            family = multiplicity["family"]
            if not isinstance(family, (list, tuple)) or not family:
                problems.append("multiplicity.family: must be a non-empty list")
            else:
                known = set(hypotheses) if hypotheses is not None else set()
                unknown = sorted(
                    str(f) for f in family if not (isinstance(f, str) and f in known)
                )
                if unknown:
                    problems.append(
                        "multiplicity.family: not a subset of hypotheses: " + ", ".join(unknown)
                    )

    _block(problems, data, "ci", ("fold_level", "pooled_oof", "test"))

    bootstrap = _block(problems, data, "bootstrap", ("B", "seed", "method"))
    if bootstrap is not None:
        if "B" in bootstrap and (not _is_int(bootstrap["B"]) or bootstrap["B"] < 1000):
            problems.append("bootstrap.B: must be an integer >= 1000")
        if "seed" in bootstrap and not _is_int(bootstrap["seed"]):
            problems.append("bootstrap.seed: must be an integer")
        if "method" in bootstrap and bootstrap["method"] != "percentile":
            problems.append("bootstrap.method: must be percentile")

    _block(problems, data, "ece_bins", ("equal_mass", "equal_width"))

    calibration = _block(problems, data, "calibration", ("method", "fitted_on", "never_fit_on_test"))
    if calibration is not None:
        if "method" in calibration and calibration["method"] != "temperature":
            problems.append("calibration.method: must be temperature")
        if "fitted_on" in calibration and calibration["fitted_on"] != "pooled_oof_logits":
            problems.append("calibration.fitted_on: must be pooled_oof_logits")
        if "never_fit_on_test" in calibration and calibration["never_fit_on_test"] is not True:
            problems.append("calibration.never_fit_on_test: must be true")

    _block(problems, data, "cv", ("grouping", "n_folds", "n_repeats"))
    _block(problems, data, "test", ("policy",))

    if "amendments" in data and not isinstance(data["amendments"], list):
        problems.append("amendments: must be a list")

    if require_frozen:
        if data.get("status") != "frozen":
            problems.append("status: must be frozen")
        for key in ("task_id", "cohort_id"):
            if data.get(key) in (None, ""):
                problems.append(f"{key}: must be non-null in a frozen protocol")
        sha = data.get("label_csv_sha256")
        if not isinstance(sha, str) or _SHA256_HEX.fullmatch(sha) is None:
            problems.append("label_csv_sha256: must be a 64-hex sha256 in a frozen protocol")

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
