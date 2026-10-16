"""Protocol-v3 refit rule and chance-level guard (07-25; GAP-1, GAP-2; D-11, D-12; ADR-38).

Torch-free and numpy-free (stdlib only). One definition shared by ``refit_model.py``, ``register_model.py``,
the Phase 9 refits and the tests, so the rule that decides the refit and the rule that judges it cannot drift.

Why the rule exists. The v2 refit early-stopped on the initial loss plateau (patience 5 on an 18-slide inner
split), so the only real refit was essentially untrained. Protocol v3 pre-registers, before any further refit:

* **E** (:func:`refit_epochs`): the LOWER median of the CV units' best epochs, ``sorted(v)[(n - 1) // 2]``.
  Deterministic for an even count (never a mean, never rounded); independent of input order.
* **Training** (:func:`refit_training_overrides`): exactly E epochs, the constant shared learning rate, no
  early stopping, and the FINAL weights are kept (``restore_best: False``). The inner validation split is
  kept for monitoring and for the guard below; it does not choose the kept epoch.
* **Guard** (:func:`evaluate_refit_guard`): an uninformative checkpoint is refused. Four fail-closed checks,
  all on the kept (final-epoch) weights:

  ``train_nll_below_chance``
      train NLL <= ln K - 0.025 (the weights fit the training bags better than the prior does).
  ``train_balanced_accuracy``
      train balanced accuracy >= 0.60.
  ``inner_val_auroc_defined``
      the inner-validation macro ROC-AUC is finite (both classes present, scores usable).
  ``inner_val_not_at_chance``
      refused only when the inner-validation macro ROC-AUC <= 0.5 AND |inner-val NLL - ln K| <= 0.005,
      that is, when the model both ranks at chance and predicts the class prior. A ROC-AUC <= 0.5 alone is
      NOT a refusal: with 14-18 inner-validation slides the AUC is noisy, and a trained unit can sit below
      0.5 while its NLL is clearly off the prior.

An undefined metric (``None``, NaN, inf, a bool, a missing key) fails its check. Boundary values are decided:
train NLL exactly ln K - 0.025 passes, balanced accuracy exactly 0.60 passes, ROC-AUC exactly 0.5 counts as
chance, and |NLL - ln K| exactly 0.005 counts as at chance. Every inclusive comparison carries a 1e-12 float
guard in the inclusive direction (as ``protocol._LR_EPS`` does), so a value computed as exactly the
threshold is on the boundary. ``ln K`` uses the task's class count.

Guard back-test (planner, over the git-ignored run files; counts and metric values only; 07-31 repeats it
with this code): on the 15 real CV units (metrics of their kept weights) the four checks pass 14 and refuse
fold 0 / repeat 1 (train NLL 0.692, train balanced accuracy 0.500, inner-val ROC-AUC 0.367 with NLL 0.695).
The halted refit (07-22) is refused by ``train_nll_below_chance`` (0.688 > 0.668) and
``train_balanced_accuracy`` (0.559). The slowest passing unit has train NLL 0.650 and balanced accuracy
0.695; one passing unit has inner-val ROC-AUC 0.469 with NLL 0.683 (|NLL - ln 2| = 0.0105 > 0.005), which is
why ROC-AUC <= 0.5 alone is not a refusal. ln 2 = 0.693147.

The canonical block (:func:`canonical_refit_block`) is the pre-registered ``cv.refit`` content of protocol
v3. :func:`validate_refit_block` with ``canonical=True`` accepts only it; ``canonical=False`` accepts
structurally valid variants (a null threshold, or ``inner_val_auroc_required: false``, disables that check).
That escape is for synthetic fixtures only: real cohorts and TRAINED-ON-REAL registration require the
canonical block. Changing any value after a result is seen needs ``protocol_version`` 4 and a DECISIONS entry.
"""

from __future__ import annotations

import copy
import math
import numbers
from collections.abc import Iterable, Mapping

REFIT_RULE_FIXED_EPOCHS = "fixed_epochs"
EPOCHS_FROM_CV_MEDIAN = "cv_median_best_epoch"
MEDIAN_LOWER = "lower"
WEIGHTS_FINAL_EPOCH = "final_epoch"
INNER_VAL_ROLE = "monitoring_and_guard"
GUARD_CHECKS = (
    "train_nll_below_chance",
    "train_balanced_accuracy",
    "inner_val_auroc_defined",
    "inner_val_not_at_chance",
)

# Pre-registered guard thresholds (GAP-2), fixed before any v3 refit runs.
_GUARD_KEYS = (
    "train_nll_margin_below_ln_k",
    "train_balanced_accuracy_min",
    "inner_val_auroc_required",
    "inner_val_chance_auroc_max",
    "inner_val_chance_nll_tolerance",
)
_BLOCK_KEYS = (
    "inner_val_fraction", "seed", "rule", "epochs_from", "median", "weights", "lr_scheduler",
    "early_stopping", "inner_val_role", "guard",
)
_FIXED_VALUES = {
    "rule": REFIT_RULE_FIXED_EPOCHS,
    "epochs_from": EPOCHS_FROM_CV_MEDIAN,
    "median": MEDIAN_LOWER,
    "weights": WEIGHTS_FINAL_EPOCH,
    "lr_scheduler": "none",
    "early_stopping": "none",
    "inner_val_role": INNER_VAL_ROLE,
}
_INNER_VAL_FRACTION = 0.15
_SEED = 1337
_EPS = 1e-12  # inclusive-direction float guard, as protocol._LR_EPS
_LN2 = math.log(2)


class RefitRuleError(ValueError):
    """The refit rule or guard input is invalid; there is never a default E and never a default pass."""


def canonical_refit_block() -> dict:
    """A fresh copy of the pre-registered protocol-v3 ``cv.refit`` block."""
    return {
        "inner_val_fraction": _INNER_VAL_FRACTION,
        "seed": _SEED,
        "rule": REFIT_RULE_FIXED_EPOCHS,
        "epochs_from": EPOCHS_FROM_CV_MEDIAN,
        "median": MEDIAN_LOWER,
        "weights": WEIGHTS_FINAL_EPOCH,
        "lr_scheduler": "none",
        "early_stopping": "none",
        "inner_val_role": INNER_VAL_ROLE,
        "guard": {
            "train_nll_margin_below_ln_k": 0.025,
            "train_balanced_accuracy_min": 0.6,
            "inner_val_auroc_required": True,
            "inner_val_chance_auroc_max": 0.5,
            "inner_val_chance_nll_tolerance": 0.005,
        },
    }


def _is_int(value: object) -> bool:
    return isinstance(value, numbers.Integral) and not isinstance(value, bool)


def _is_number(value: object) -> bool:
    return isinstance(value, numbers.Real) and not isinstance(value, bool)


def _finite(value: object) -> float | None:
    """The value as a plain float, or None when it is undefined (None, bool, non-numeric, NaN, inf)."""
    if not _is_number(value):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _same(a: object, b: object) -> bool:
    """Equality that does not let ``True == 1`` or ``1 == 1.0`` through for a different declared type."""
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return a == b


def _guard_problems(guard: object, *, prefix: str = "") -> list[str]:
    """Structural problems of a guard mapping (null thresholds allowed: they disable a check)."""
    if not isinstance(guard, Mapping):
        return [f"{prefix}guard: must be a mapping"]
    problems = [f"{prefix}guard.{k}: missing" for k in _GUARD_KEYS if k not in guard]
    problems += [f"{prefix}guard.{k}: unknown key" for k in guard if k not in _GUARD_KEYS]
    margin = guard.get("train_nll_margin_below_ln_k")
    if "train_nll_margin_below_ln_k" in guard and margin is not None and (
        _finite(margin) is None or not 0 <= margin < _LN2
    ):
        problems.append(f"{prefix}guard.train_nll_margin_below_ln_k: must be null or a number in [0, ln 2)")
    floor = guard.get("train_balanced_accuracy_min")
    if "train_balanced_accuracy_min" in guard and floor is not None and (
        _finite(floor) is None or not 0 <= floor <= 1
    ):
        problems.append(f"{prefix}guard.train_balanced_accuracy_min: must be null or a number in [0, 1]")
    if "inner_val_auroc_required" in guard and not isinstance(guard["inner_val_auroc_required"], bool):
        problems.append(f"{prefix}guard.inner_val_auroc_required: must be a boolean")
    auc_max = guard.get("inner_val_chance_auroc_max")
    if "inner_val_chance_auroc_max" in guard and auc_max is not None and (
        _finite(auc_max) is None or not 0 <= auc_max <= 1
    ):
        problems.append(f"{prefix}guard.inner_val_chance_auroc_max: must be null or a number in [0, 1]")
    tolerance = guard.get("inner_val_chance_nll_tolerance")
    if "inner_val_chance_nll_tolerance" in guard and tolerance is not None and (
        _finite(tolerance) is None or tolerance < 0
    ):
        problems.append(f"{prefix}guard.inner_val_chance_nll_tolerance: must be null or a number >= 0")
    return problems


def validate_refit_block(block: object, *, canonical: bool) -> list[str]:
    """Sorted problems of a ``cv.refit`` block (empty = valid).

    Structural rules hold in both modes: exactly the canonical keys, ``seed`` 1337 and ``inner_val_fraction``
    0.15 unchanged, the fixed-epochs rule values, and guard thresholds in range. With ``canonical`` True the
    block must also equal :func:`canonical_refit_block` exactly (a null threshold or a changed value is
    reported). With ``canonical`` False a null guard threshold, or ``inner_val_auroc_required: false``,
    disables that check: allowed for synthetic fixtures only.
    """
    if not isinstance(block, Mapping):
        return ["refit: must be a mapping"]
    problems = [f"{k}: missing" for k in _BLOCK_KEYS if k not in block]
    problems += [f"{k}: unknown key" for k in block if k not in _BLOCK_KEYS]
    if "inner_val_fraction" in block and not (
        _is_number(block["inner_val_fraction"]) and block["inner_val_fraction"] == _INNER_VAL_FRACTION
    ):
        problems.append(f"inner_val_fraction: must be {_INNER_VAL_FRACTION}")
    if "seed" in block and not (_is_int(block["seed"]) and block["seed"] == _SEED):
        problems.append(f"seed: must be {_SEED}")
    for key, expected in _FIXED_VALUES.items():
        if key in block and block[key] != expected:
            problems.append(f"{key}: must be {expected}")
    if "guard" in block:
        problems += _guard_problems(block["guard"])
    if canonical:
        reference = canonical_refit_block()
        for key in _BLOCK_KEYS:
            if key not in block or key == "guard":
                continue
            if not _same(block[key], reference[key]):
                problems.append(f"{key}: must equal the pre-registered value")
        guard = block.get("guard")
        if isinstance(guard, Mapping):
            for key in _GUARD_KEYS:
                if key in guard and not _same(guard[key], reference["guard"][key]):
                    problems.append(f"guard.{key}: must equal the pre-registered value")
    return sorted(set(problems))


def refit_epochs(best_epochs: Iterable[int]) -> int:
    """E = the lower median of the CV units' best epochs: ``sorted(v)[(n - 1) // 2]`` (GAP-1).

    Every value must be an integer (not a bool) >= 1; an empty input raises. There is never a default E.
    """
    if isinstance(best_epochs, (str, bytes, Mapping)) or not isinstance(best_epochs, Iterable):
        raise RefitRuleError("best epochs: must be an iterable of integers >= 1")
    values = list(best_epochs)
    if not values:
        raise RefitRuleError("best epochs: empty; there is no default refit epoch count")
    if not all(_is_int(v) and v >= 1 for v in values):
        raise RefitRuleError("best epochs: every value must be an integer >= 1")
    ordered = sorted(int(v) for v in values)
    return ordered[(len(ordered) - 1) // 2]


def refit_training_overrides(block: Mapping, epochs: int) -> dict:
    """Training overrides of the v3 refit: fixed E epochs, constant lr, no early stopping, final weights."""
    problems = validate_refit_block(block, canonical=False)
    if problems:
        raise RefitRuleError("refit block: " + "; ".join(problems))
    if not _is_int(epochs) or epochs < 1:
        raise RefitRuleError("epochs: must be an integer >= 1")
    epochs = int(epochs)
    return {
        "epochs": epochs,
        "early_stopping_patience": epochs,  # patience == epochs can never trigger inside the E epochs
        "lr_scheduler": {"type": "none"},
        "restore_best": False,
    }


def _metric(metrics: Mapping, key: str) -> float | None:
    return _finite(metrics.get(key))


def evaluate_refit_guard(
    train_metrics: Mapping,
    inner_val_metrics: Mapping,
    guard: Mapping,
    *,
    num_classes: int,
) -> dict:
    """Judge the KEPT weights with the four pre-registered checks (GAP-2); fail closed on undefined metrics.

    ``train_metrics`` carries ``nll`` and ``balanced_accuracy``; ``inner_val_metrics`` carries ``macro_auroc``
    and ``nll`` (the ``classification_metrics`` keys; undefined values are None). Returns ``passed``,
    ``failed`` (check names in :data:`GUARD_CHECKS` order), ``checks`` (name, value, threshold, passed,
    disabled; JSON-safe floats or None), ``ln_k`` and ``thresholds``. A disabled check (null threshold, or
    ``inner_val_auroc_required: false``) passes and is marked ``disabled``.
    """
    if not _is_int(num_classes) or num_classes < 2:
        raise RefitRuleError("num_classes: must be an integer >= 2")
    if not isinstance(train_metrics, Mapping) or not isinstance(inner_val_metrics, Mapping):
        raise RefitRuleError("metrics: train and inner-validation metrics must be mappings")
    problems = _guard_problems(guard)
    if problems:
        raise RefitRuleError("guard: " + "; ".join(problems))

    ln_k = math.log(num_classes)
    train_nll = _metric(train_metrics, "nll")
    train_ba = _metric(train_metrics, "balanced_accuracy")
    auroc = _metric(inner_val_metrics, "macro_auroc")
    val_nll = _metric(inner_val_metrics, "nll")

    margin = guard["train_nll_margin_below_ln_k"]
    ba_min = guard["train_balanced_accuracy_min"]
    auc_max = guard["inner_val_chance_auroc_max"]
    tolerance = guard["inner_val_chance_nll_tolerance"]

    checks: list[dict] = []

    def add(name: str, value: float | None, threshold: float | None, passed: bool, disabled: bool) -> None:
        checks.append({
            "name": name,
            "value": value,
            "threshold": threshold,
            "passed": True if disabled else bool(passed),
            "disabled": disabled,
        })

    cut = None if margin is None else ln_k - float(margin)
    add("train_nll_below_chance", train_nll, cut,
        cut is not None and train_nll is not None and train_nll <= cut + _EPS, cut is None)
    add("train_balanced_accuracy", train_ba, None if ba_min is None else float(ba_min),
        ba_min is not None and train_ba is not None and train_ba >= float(ba_min) - _EPS, ba_min is None)
    add("inner_val_auroc_defined", auroc, None, auroc is not None, not guard["inner_val_auroc_required"])

    # Refused iff (AUC <= max) AND (|NLL - ln K| <= tolerance). Fail closed: it passes only when the
    # refusal is definitely false, i.e. a defined AUC above the maximum or a defined NLL off the prior.
    chance_disabled = auc_max is None or tolerance is None
    not_at_chance = False
    if not chance_disabled:
        auc_clear = auroc is not None and auroc > float(auc_max) + _EPS
        nll_clear = val_nll is not None and abs(val_nll - ln_k) > float(tolerance) + _EPS
        not_at_chance = auc_clear or nll_clear
    add("inner_val_not_at_chance", auroc, None if auc_max is None else float(auc_max), not_at_chance,
        chance_disabled)

    failed = [c["name"] for c in checks if not c["passed"]]
    return {
        "passed": not failed,
        "failed": failed,
        "checks": checks,
        "ln_k": ln_k,
        "thresholds": copy.deepcopy(dict(guard)),
    }
