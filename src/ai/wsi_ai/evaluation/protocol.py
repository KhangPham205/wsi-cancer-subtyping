"""Pre-registration protocol loader and validator (EVL-03; D-36, D-37).

Torch-free. ``experiments/configs/eval_protocol.yaml`` is a committed template
(``status: template``); Phase 7 fills it and freezes it. The default
:func:`load_protocol` fails closed: it refuses anything that is not frozen, so a
real run can never claim hypotheses that were never pre-registered.

Phase 7 adds the functions that move the file through its life (07-10; D-11, D-12, D-18):
:func:`write_frozen_v1` (template -> frozen v1), :func:`check_training_defaults`,
:func:`select_learning_rate` (the pre-registered pilot-G rule), :func:`record_pilot_g`
(v1 -> v2, the single permitted amendment, plus the derived shared-hparams file),
:func:`check_amendment` and :func:`check_shared_hparams`. They read and write
``yaml.safe_load`` / ``yaml.safe_dump`` text only; messages never echo file contents.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import yaml
from wsi_ai.runtime.paths import RUN_ID_PATTERN, eval_protocol_path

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


# --------------------------------------------------------------------------- #
# Phase 7: freeze v1, lr rule, amendment v2 (D-11, D-12, D-18)
# --------------------------------------------------------------------------- #
PILOT_G_SCHEMA = "pilot-g/1.0"
SHARED_HPARAMS_SCHEMA = "shared-hparams/1.0"
FROZEN_HEADER = (
    "# Pre-registered evaluation protocol (07 D-11, D-12). Frozen: the only permitted change is the "
    "pilot-G amendment (protocol_version 2); anything else needs protocol_version 3 and a DECISIONS entry."
)
_SHARED_HEADER = (
    "# Derived from the frozen evaluation protocol v2 (07 D-12). Never edit by hand: "
    "learning_rate must equal eval_protocol.yaml shared_hparams.learning_rate."
)
_AMENDABLE_KEYS = frozenset({"protocol_version", "shared_hparams", "amendments"})
_AMENDABLE_SHARED = frozenset({"learning_rate", "pilot_run_id", "pilot_summary_sha256"})
_AMENDMENT_REASON = "record pilot-G outcome under the pre-registered lr_selection rule"
_LR_RULE = "higher mean fold ROC-AUC; |delta| <= tie_tolerance_auc -> lower lr"
_MISSING = object()
_LR_EPS = 1e-12  # float guard so a delta of exactly the tolerance (0.905 - 0.900) is still a tie


def _sha256_hex(value: object) -> bool:
    return isinstance(value, str) and _SHA256_HEX.fullmatch(value) is not None


def _read_mapping(path: Path | str, what: str) -> tuple[bytes, dict]:
    target = Path(path)
    try:
        raw = target.read_bytes()
    except OSError:
        raise ProtocolError([f"{what} file not readable: {target.name}"]) from None
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError:
        raise ProtocolError([f"{what} file is not valid YAML: {target.name}"]) from None
    if not isinstance(data, dict):
        raise ProtocolError([f"{what}: must be a mapping"])
    return raw, data


def _dump_yaml(data: Mapping, header: str) -> bytes:
    return (header + "\n" + yaml.safe_dump(dict(data), sort_keys=False, allow_unicode=True)).encode("utf-8")


def _atomic_write_bytes(path: Path | str, payload: bytes) -> None:
    target = Path(path)
    tmp = target.with_name(target.name + f".tmp{os.getpid()}")
    try:
        tmp.write_bytes(payload)
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_frozen_v1(path: Path | str, *, task, training_defaults_path: Path | str) -> str:
    """Freeze the shipped template as protocol v1 and return the sha256 of the written file (D-11, C-01).

    Keeps ``schema: eval-protocol/1.0``; sets ``status: frozen`` plus ``task_id``, ``cohort_id`` and
    ``label_csv_sha256`` from the task's ``extra["dataset"]``; adds the top-level
    ``training_defaults_sha256`` and ``repeat_index_base: 0``. The ``cv`` block is never touched. For a real
    cohort the block must map onto ``SITE_CV_5X3`` (and ``sensitivity=True`` onto
    ``PATIENT_SENSITIVITY_CV_5X3``). Refuses a file that is not a ``template``; nothing is written on error.
    """
    from wsi_ai.datasets.cohort_batch import is_real_cohort
    from wsi_ai.tasks.splits import PATIENT_SENSITIVITY_CV_5X3, SITE_CV_5X3, CVConfig, CVSplitError

    _, template = _read_mapping(path, "protocol")
    if template.get("status") != "template":
        raise ProtocolError(["status: only a template can be frozen; a frozen protocol changes by amendment"])
    dataset = (getattr(task, "extra", None) or {}).get("dataset")
    problems: list[str] = []
    cohort_id = dataset.get("cohort_id") if isinstance(dataset, Mapping) else None
    label_sha = dataset.get("label_csv_sha256") if isinstance(dataset, Mapping) else None
    if not isinstance(cohort_id, str) or not cohort_id.strip():
        problems.append("task.extra.dataset.cohort_id: must be a non-empty string")
    if not _sha256_hex(label_sha):
        problems.append("task.extra.dataset.label_csv_sha256: must be a 64-hex sha256")
    defaults_name = template.get("training_defaults")
    if Path(training_defaults_path).name != defaults_name:
        problems.append("training_defaults: the given file is not the one the protocol names")
    if problems:
        raise ProtocolError(problems)
    try:
        defaults_sha = hashlib.sha256(Path(training_defaults_path).read_bytes()).hexdigest()
    except OSError:
        raise ProtocolError(["training_defaults: file not readable"]) from None

    v1: dict = {}
    for key, value in template.items():
        v1[key] = value
        if key == "training_defaults":
            v1["training_defaults_sha256"] = defaults_sha
        if key == "cv":
            v1["repeat_index_base"] = 0
    v1.setdefault("training_defaults_sha256", defaults_sha)
    v1.setdefault("repeat_index_base", 0)
    v1["status"] = "frozen"
    v1["task_id"] = task.task_id
    v1["cohort_id"] = cohort_id
    v1["label_csv_sha256"] = label_sha

    problems = validate_protocol(v1, require_frozen=True)
    try:
        site = CVConfig.from_protocol_cv(v1["cv"])
        patient = CVConfig.from_protocol_cv(v1["cv"], sensitivity=True)
    except (CVSplitError, TypeError, ValueError):
        problems.append("cv: does not map onto a CVConfig")
    else:
        if is_real_cohort(task):
            if site != SITE_CV_5X3:
                problems.append("cv: must equal SITE_CV_5X3 for a real cohort")
            if patient != PATIENT_SENSITIVITY_CV_5X3:
                problems.append("cv.sensitivity: must equal PATIENT_SENSITIVITY_CV_5X3 for a real cohort")
    if problems:
        raise ProtocolError(sorted(problems))
    payload = _dump_yaml(v1, FROZEN_HEADER)
    _atomic_write_bytes(path, payload)
    return hashlib.sha256(payload).hexdigest()


def check_training_defaults(protocol: Mapping, training_defaults_path: Path | str) -> list[str]:
    """Problems if the training defaults file no longer matches the pinned ``training_defaults_sha256``."""
    pinned = protocol.get("training_defaults_sha256")
    if not _sha256_hex(pinned):
        return ["training_defaults_sha256: missing or not a 64-hex sha256"]
    try:
        actual = hashlib.sha256(Path(training_defaults_path).read_bytes()).hexdigest()
    except OSError:
        return ["training_defaults: file not readable"]
    if actual != pinned:
        return ["training_defaults_sha256: does not match the training defaults file"]
    return []


def check_amendment(v1: Mapping, v2: Mapping) -> list[str]:
    """Problems if ``v2`` differs from ``v1`` in anything but the one permitted amendment (D-12).

    Only ``protocol_version``, ``shared_hparams`` and ``amendments`` may differ; ``v2`` must extend
    ``amendments`` by exactly one record (``from_version == v1.protocol_version``, ``changed_keys ==
    ["shared_hparams"]``), and ``shared_hparams`` may change only ``learning_rate``, ``pilot_run_id`` and
    ``pilot_summary_sha256``. An empty list means the amendment is valid.
    """
    problems = [
        f"{key}: changed"
        for key in sorted(set(v1) | set(v2))
        if key not in _AMENDABLE_KEYS and v1.get(key, _MISSING) != v2.get(key, _MISSING)
    ]
    version = v1.get("protocol_version")
    if not _is_int(version) or v2.get("protocol_version") != version + 1:
        problems.append("protocol_version: must be the previous version + 1")
    old, new = v1.get("amendments"), v2.get("amendments")
    if not isinstance(old, list) or not isinstance(new, list) or len(new) != len(old) + 1 or new[:-1] != old:
        problems.append("amendments: must extend the previous list by exactly one record")
    else:
        record = new[-1]
        if not isinstance(record, Mapping):
            problems.append("amendments[-1]: must be a mapping")
        else:
            if record.get("from_version") != version:
                problems.append("amendments[-1].from_version: must equal the previous protocol_version")
            if record.get("changed_keys") != ["shared_hparams"]:
                problems.append("amendments[-1].changed_keys: must be ['shared_hparams']")
    old_sh, new_sh = v1.get("shared_hparams"), v2.get("shared_hparams")
    if not isinstance(old_sh, Mapping) or not isinstance(new_sh, Mapping):
        problems.append("shared_hparams: must be a mapping in both versions")
    else:
        for key in sorted(set(old_sh) | set(new_sh)):
            if key not in _AMENDABLE_SHARED and old_sh.get(key, _MISSING) != new_sh.get(key, _MISSING):
                problems.append(f"shared_hparams.{key}: changed")
        if new_sh.get("learning_rate") is None:
            problems.append("shared_hparams.learning_rate: must be set in the amended protocol")
    return sorted(problems)



def select_learning_rate(lr_selection: Mapping, fold_aucs_by_lr: Mapping) -> dict:
    """Apply the pre-registered pilot-G rule (D-18) to per-fold ROC-AUCs keyed by learning rate.

    The lr with the higher mean fold ROC-AUC (over defined folds) wins; when the best two means differ by
    at most ``tie_tolerance_auc`` (inclusive) the lower lr is chosen (``tie_break: lower_lr``). Undefined
    folds (``None`` / non-finite) are excluded and counted; an lr with no defined fold is a
    :class:`ProtocolError` (the CLI exits 2).
    """
    if lr_selection.get("tie_break") != "lower_lr":
        raise ProtocolError(["lr_selection.tie_break: must be lower_lr"])
    tolerance = lr_selection.get("tie_tolerance_auc")
    grid = lr_selection.get("grid")
    if not _is_number(tolerance) or tolerance < 0 or not isinstance(grid, list) or not grid:
        raise ProtocolError(["lr_selection: tie_tolerance_auc and grid are required"])
    by_lr = {float(k): v for k, v in fold_aucs_by_lr.items()}
    if sorted(by_lr) != sorted(float(g) for g in grid):
        raise ProtocolError(["lr_selection.grid: results must cover exactly the grid's learning rates"])
    per_lr: dict[str, dict] = {}
    means: dict[float, float] = {}
    for lr in sorted(by_lr):
        aucs = list(by_lr[lr])
        defined = [float(a) for a in aucs if _is_number(a) and math.isfinite(a)]
        if not defined:
            raise ProtocolError([f"mean fold ROC-AUC is undefined for learning rate {lr}"])
        means[lr] = sum(defined) / len(defined)
        per_lr[str(lr)] = {
            "fold_auc": aucs,
            "mean": means[lr],
            "n_defined": len(defined),
            "n_undefined": len(aucs) - len(defined),
        }
    best = max(means.values())
    contenders = sorted(lr for lr, mean in means.items() if best - mean <= tolerance + _LR_EPS)
    ranked = sorted(means.values(), reverse=True)
    return {
        "per_lr": per_lr,
        "chosen_lr": contenders[0],
        "tie": len(contenders) > 1,
        "delta": ranked[0] - ranked[1] if len(ranked) > 1 else 0.0,
        "rule": _LR_RULE,
    }


def _pilot_summary(pilot_run_dir: Path, lr_selection: Mapping) -> tuple[bytes, dict]:
    try:
        raw = (pilot_run_dir / "pilot_g.json").read_bytes()
        summary = json.loads(raw)
    except (OSError, ValueError):
        raise ProtocolError(["pilot_g.json: not readable as JSON in the pilot run dir"]) from None
    if not isinstance(summary, dict) or summary.get("schema") != PILOT_G_SCHEMA:
        raise ProtocolError([f"pilot_g.json: schema must be {PILOT_G_SCHEMA}"])
    problems: list[str] = []
    grid = [float(g) for g in lr_selection.get("grid") or []]
    chosen = summary.get("chosen_lr")
    if not _is_number(chosen) or float(chosen) not in grid:
        problems.append("pilot_g.json: chosen_lr must be one of the lr_selection grid values")
    run_id = summary.get("run_id", pilot_run_dir.name)
    if not isinstance(run_id, str) or RUN_ID_PATTERN.fullmatch(run_id) is None:
        problems.append("pilot_g.json: run_id is not a valid run id")
    for key in ("cv_split_sha256", "test_set_sha256"):
        if not _sha256_hex(summary.get(key)):
            problems.append(f"pilot_g.json: {key} must be a 64-hex sha256")
    per_lr = summary.get("per_lr")
    if not problems and isinstance(per_lr, Mapping) and all(
        isinstance(v, Mapping) and isinstance(v.get("fold_auc"), list) for v in per_lr.values()
    ):
        redone = select_learning_rate(lr_selection, {k: v["fold_auc"] for k, v in per_lr.items()})
        if redone["chosen_lr"] != float(chosen):
            problems.append("pilot_g.json: chosen_lr does not follow the pre-registered rule")
    if problems:
        raise ProtocolError(problems)
    summary["run_id"] = run_id
    return raw, summary


def record_pilot_g(
    path: Path | str,
    pilot_run_dir: Path | str,
    *,
    shared_hparams_out: Path | str,
    recorded_at: str | None = None,
) -> dict:
    """Rewrite the frozen v1 as v2 with the pilot-G outcome and write the derived shared-hparams file (D-12).

    Requires an unamended v1 with ``shared_hparams.learning_rate: null`` and a pilot run whose byte copy of
    the protocol equals the current file (the pilot ran under exactly the committed v1). v2 = v1 +
    ``protocol_version: 2`` + the filled ``shared_hparams`` + ONE amendment record; ``check_amendment(v1,
    v2)`` must be empty. The shared-hparams file is written first, so a failure leaves v1 in place.
    """
    run_dir = Path(pilot_run_dir)
    raw_v1, v1 = _read_mapping(path, "protocol")
    problems = validate_protocol(v1, require_frozen=True)
    if problems:
        raise ProtocolError(problems)
    if v1["protocol_version"] != 1 or v1["amendments"]:
        raise ProtocolError(["protocol: already amended; a further change needs protocol_version 3 and a DECISIONS entry"])
    shared = v1.get("shared_hparams")
    if not isinstance(shared, Mapping) or shared.get("learning_rate") is not None:
        raise ProtocolError(["shared_hparams.learning_rate: must be null in v1"])
    try:
        pilot_copy = (run_dir / "eval_protocol.yaml").read_bytes()
    except OSError:
        raise ProtocolError(["pilot run: eval_protocol.yaml byte copy not readable"]) from None
    if pilot_copy != raw_v1:
        raise ProtocolError(["pilot run: its protocol copy differs from the current file (the pilot must run under v1)"])
    summary_bytes, summary = _pilot_summary(run_dir, v1.get("lr_selection") or {})

    v1_sha = hashlib.sha256(raw_v1).hexdigest()
    summary_sha = hashlib.sha256(summary_bytes).hexdigest()
    chosen = float(summary["chosen_lr"])
    record = {
        "from_version": 1,
        "from_sha256": v1_sha,
        "changed_keys": ["shared_hparams"],
        "reason": _AMENDMENT_REASON,
        "pilot_run_id": summary["run_id"],
        "cv_split_sha256": summary["cv_split_sha256"],
        "test_set_sha256": summary["test_set_sha256"],
        "recorded_at": recorded_at or datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    v2 = dict(v1)
    v2["protocol_version"] = 2
    v2["shared_hparams"] = {
        **dict(shared), "learning_rate": chosen, "pilot_run_id": summary["run_id"],
        "pilot_summary_sha256": summary_sha,
    }
    v2["amendments"] = [record]
    problems = validate_protocol(v2, require_frozen=True) + check_amendment(v1, v2)
    if problems:
        raise ProtocolError(sorted(problems))

    payload = _dump_yaml(v2, FROZEN_HEADER)
    v2_sha = hashlib.sha256(payload).hexdigest()
    derived = {
        "schema": SHARED_HPARAMS_SCHEMA,
        "learning_rate": chosen,
        "selected_by": "pilot_g",
        "pilot_run_id": summary["run_id"],
        "pilot_summary_sha256": summary_sha,
        "eval_protocol_sha256": v2_sha,
    }
    _atomic_write_bytes(shared_hparams_out, _dump_yaml(derived, _SHARED_HEADER))
    _atomic_write_bytes(path, payload)
    return {
        "protocol_version": 2,
        "learning_rate": chosen,
        "from_sha256": v1_sha,
        "eval_protocol_sha256": v2_sha,
        "pilot_run_id": summary["run_id"],
        "pilot_summary_sha256": summary_sha,
        "amendment": record,
    }


def check_shared_hparams(protocol: Mapping, shared_hparams_path: Path | str, *, protocol_sha256: str) -> list[str]:
    """Problems if the derived shared-hparams file disagrees with the (amended) protocol (D-12)."""
    try:
        _, shared = _read_mapping(shared_hparams_path, "shared hparams")
    except ProtocolError as exc:
        return list(exc.problems)
    problems: list[str] = []
    if shared.get("schema") != SHARED_HPARAMS_SCHEMA:
        problems.append(f"schema: must be {SHARED_HPARAMS_SCHEMA}")
    if shared.get("selected_by") != "pilot_g":
        problems.append("selected_by: must be pilot_g")
    expected = protocol.get("shared_hparams")
    expected = expected if isinstance(expected, Mapping) else {}
    for key in ("learning_rate", "pilot_run_id", "pilot_summary_sha256"):
        if expected.get(key) is None or shared.get(key) != expected.get(key):
            problems.append(f"{key}: does not match the protocol's shared_hparams")
    if shared.get("eval_protocol_sha256") != protocol_sha256:
        problems.append("eval_protocol_sha256: does not match the protocol file")
    return problems
