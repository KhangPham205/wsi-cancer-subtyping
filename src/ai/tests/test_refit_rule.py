"""Protocol-v3 refit rule and chance-level guard (07-25; GAP-1, GAP-2; D-12).

Synthetic numbers only. The 15 best epochs are the counts recorded for the real V0 CV units (a count of
epochs, not a performance figure); every metric below is a made-up value chosen to sit on or around a
threshold. Nothing here is evidence of model performance.
"""

from __future__ import annotations

import copy
import math
import random
import subprocess
import sys

import pytest
from wsi_ai.evaluation.refit_rule import (
    EPOCHS_FROM_CV_MEDIAN,
    GUARD_CHECKS,
    INNER_VAL_ROLE,
    MEDIAN_LOWER,
    REFIT_RULE_FIXED_EPOCHS,
    WEIGHTS_FINAL_EPOCH,
    RefitRuleError,
    canonical_refit_block,
    evaluate_refit_guard,
    refit_epochs,
    refit_training_overrides,
    validate_refit_block,
)

LN2 = math.log(2)
REAL_V0_BEST_EPOCHS = [1, 17, 23, 29, 30, 38, 39, 39, 40, 42, 46, 52, 53, 58, 73]
GUARD = canonical_refit_block()["guard"]


def _guard(train_nll=0.45, train_ba=0.80, auroc=0.75, val_nll=0.55, *, k=2, guard=None):
    return evaluate_refit_guard(
        {"nll": train_nll, "balanced_accuracy": train_ba},
        {"macro_auroc": auroc, "nll": val_nll},
        GUARD if guard is None else guard,
        num_classes=k,
    )


def _check(result: dict, name: str) -> dict:
    return next(c for c in result["checks"] if c["name"] == name)


# --------------------------------------------------------------------------- #
# E = lower median of the CV units' best epochs (GAP-1)
# --------------------------------------------------------------------------- #
def test_refit_epochs_lower_median():
    assert refit_epochs(REAL_V0_BEST_EPOCHS) == 39
    rng = random.Random(7)
    for _ in range(20):
        shuffled = list(REAL_V0_BEST_EPOCHS)
        rng.shuffle(shuffled)
        assert refit_epochs(shuffled) == 39  # independent of input order
    assert refit_epochs([3, 5]) == 3  # even count -> the lower middle value, never the mean
    assert refit_epochs([7]) == 7
    assert refit_epochs([39, 39]) == 39
    assert refit_epochs([5, 3, 3, 9]) == 3  # ties are stable
    assert refit_epochs((4, 8, 6)) == 6 and isinstance(refit_epochs((4, 8, 6)), int)


@pytest.mark.parametrize("bad", [[], [0], [-1], [2.5], [True], ["3"], [3, None], [3.0], None, 5, "12"])
def test_refit_epochs_refuses_bad_input(bad):
    with pytest.raises(RefitRuleError):
        refit_epochs(bad)
    assert issubclass(RefitRuleError, ValueError)


# --------------------------------------------------------------------------- #
# refit training overrides: fixed E epochs, constant lr, no early stopping, final weights
# --------------------------------------------------------------------------- #
def test_training_overrides_are_fixed_epochs_final_weights():
    assert refit_training_overrides(canonical_refit_block(), 39) == {
        "epochs": 39, "early_stopping_patience": 39, "lr_scheduler": {"type": "none"}, "restore_best": False,
    }
    for bad in (0, -3, 1.5, True, None, "39"):
        with pytest.raises(RefitRuleError):
            refit_training_overrides(canonical_refit_block(), bad)
    broken = canonical_refit_block()
    broken["rule"] = "early_stopping"
    with pytest.raises(RefitRuleError):  # a structurally invalid block never yields overrides
        refit_training_overrides(broken, 39)


# --------------------------------------------------------------------------- #
# guard verdicts (GAP-2)
# --------------------------------------------------------------------------- #
def test_guard_passes_a_trained_model_and_refuses_the_plateau():
    ok = _guard()
    assert ok["passed"] is True and ok["failed"] == []
    assert [c["name"] for c in ok["checks"]] == list(GUARD_CHECKS)
    assert all(c["passed"] is True and c["disabled"] is False for c in ok["checks"])
    assert ok["ln_k"] == pytest.approx(LN2) and ok["thresholds"] == GUARD

    # the halted 07-22 refit shape: train NLL 0.688, balanced accuracy 0.559, inner-val AUC 0.531 / NLL 0.694
    plateau = _guard(0.688, 0.559, 0.531, 0.694)
    assert plateau["passed"] is False
    assert plateau["failed"] == ["train_nll_below_chance", "train_balanced_accuracy"]

    # the real CV unit that stopped at epoch 1: refused by the train checks and by the chance check
    unit = _guard(0.692, 0.500, 0.367, 0.695)
    assert unit["failed"] == ["train_nll_below_chance", "train_balanced_accuracy", "inner_val_not_at_chance"]


def test_guard_boundaries():
    assert _check(_guard(train_nll=LN2 - 0.025), "train_nll_below_chance")["passed"] is True
    assert _check(_guard(train_nll=LN2 - 0.025 + 1e-6), "train_nll_below_chance")["passed"] is False
    assert _check(_guard(train_ba=0.6), "train_balanced_accuracy")["passed"] is True
    assert _check(_guard(train_ba=0.6 - 1e-6), "train_balanced_accuracy")["passed"] is False
    # ROC-AUC exactly 0.5 counts as chance, |NLL - ln K| exactly 0.005 counts as at chance
    assert _check(_guard(auroc=0.5, val_nll=LN2 + 0.005), "inner_val_not_at_chance")["passed"] is False
    assert _check(_guard(auroc=0.5, val_nll=LN2 - 0.005), "inner_val_not_at_chance")["passed"] is False
    assert _check(_guard(auroc=0.5, val_nll=LN2 + 0.005 + 1e-6), "inner_val_not_at_chance")["passed"] is True
    assert _check(_guard(auroc=0.5 + 1e-6, val_nll=LN2), "inner_val_not_at_chance")["passed"] is True
    # AUC <= 0.5 alone is not a refusal at 14-18 slides: a passing unit had AUC 0.469 with NLL 0.683
    assert _check(_guard(auroc=0.469, val_nll=0.6826), "inner_val_not_at_chance")["passed"] is True
    # over-confident, not untrained: AUC below 0.5 with a large NLL
    assert _check(_guard(auroc=0.45, val_nll=0.95), "inner_val_not_at_chance")["passed"] is True
    assert _guard(auroc=0.45, val_nll=0.95)["passed"] is True


@pytest.mark.parametrize("bad", [None, float("nan"), float("inf"), float("-inf")])
def test_guard_fails_closed_on_undefined(bad):
    r = _guard(train_nll=bad)
    assert r["failed"] == ["train_nll_below_chance"] and r["passed"] is False
    assert _check(r, "train_nll_below_chance")["value"] is None  # JSON-safe

    r = _guard(train_ba=bad)
    assert r["failed"] == ["train_balanced_accuracy"]

    r = _guard(auroc=bad)
    assert "inner_val_auroc_defined" in r["failed"] and r["passed"] is False
    assert _check(r, "inner_val_auroc_defined")["value"] is None

    # an undefined inner-val NLL with ROC-AUC <= 0.5 cannot be shown to be off chance level -> refused
    r = _guard(auroc=0.4, val_nll=bad)
    assert r["failed"] == ["inner_val_not_at_chance"]
    # ... but an undefined NLL next to a clearly above-chance ROC-AUC is not a refusal
    assert _guard(auroc=0.75, val_nll=bad)["passed"] is True


def test_guard_missing_keys_and_bool_metrics_are_undefined():
    r = evaluate_refit_guard({}, {}, GUARD, num_classes=2)
    assert set(r["failed"]) >= {"train_nll_below_chance", "train_balanced_accuracy", "inner_val_auroc_defined"}
    assert _guard(train_ba=True)["failed"] == ["train_balanced_accuracy"]
    with pytest.raises(RefitRuleError):
        evaluate_refit_guard(None, {}, GUARD, num_classes=2)


def test_guard_uses_class_count():
    ln3 = math.log(3)
    assert _guard(train_nll=1.05, k=3)["ln_k"] == pytest.approx(ln3)
    assert _check(_guard(train_nll=1.05, k=3), "train_nll_below_chance")["passed"] is True
    assert _check(_guard(train_nll=1.08, k=3), "train_nll_below_chance")["passed"] is False
    assert _check(_guard(auroc=0.5, val_nll=ln3 + 0.004, k=3), "inner_val_not_at_chance")["passed"] is False
    for bad_k in (1, 0, -2, 2.0, True, None):
        with pytest.raises(RefitRuleError):
            _guard(k=bad_k)


# --------------------------------------------------------------------------- #
# the canonical block and its validation
# --------------------------------------------------------------------------- #
def test_canonical_block_shape():
    block = canonical_refit_block()
    assert list(block) == [
        "inner_val_fraction", "seed", "rule", "epochs_from", "median", "weights", "lr_scheduler",
        "early_stopping", "inner_val_role", "guard",
    ]
    assert block["inner_val_fraction"] == 0.15 and block["seed"] == 1337
    assert block["rule"] == REFIT_RULE_FIXED_EPOCHS == "fixed_epochs"
    assert block["epochs_from"] == EPOCHS_FROM_CV_MEDIAN == "cv_median_best_epoch"
    assert block["median"] == MEDIAN_LOWER == "lower"
    assert block["weights"] == WEIGHTS_FINAL_EPOCH == "final_epoch"
    assert block["lr_scheduler"] == "none" and block["early_stopping"] == "none"
    assert block["inner_val_role"] == INNER_VAL_ROLE == "monitoring_and_guard"
    assert list(block["guard"]) == [
        "train_nll_margin_below_ln_k", "train_balanced_accuracy_min", "inner_val_auroc_required",
        "inner_val_chance_auroc_max", "inner_val_chance_nll_tolerance",
    ]
    assert block["guard"] == {
        "train_nll_margin_below_ln_k": 0.025, "train_balanced_accuracy_min": 0.6,
        "inner_val_auroc_required": True, "inner_val_chance_auroc_max": 0.5,
        "inner_val_chance_nll_tolerance": 0.005,
    }
    assert GUARD_CHECKS == (
        "train_nll_below_chance", "train_balanced_accuracy", "inner_val_auroc_defined", "inner_val_not_at_chance",
    )
    block["guard"]["train_balanced_accuracy_min"] = 0.0  # a fresh copy every call
    assert canonical_refit_block()["guard"]["train_balanced_accuracy_min"] == 0.6


def test_canonical_block_validation():
    assert validate_refit_block(canonical_refit_block(), canonical=True) == []
    assert validate_refit_block(canonical_refit_block(), canonical=False) == []

    changed = canonical_refit_block()
    changed["guard"]["train_balanced_accuracy_min"] = 0.55
    assert validate_refit_block(changed, canonical=True)  # pre-registered value changed
    assert validate_refit_block(changed, canonical=False) == []  # structurally fine synthetic variant

    loosened = canonical_refit_block()
    loosened["guard"]["inner_val_chance_nll_tolerance"] = 0.0
    assert validate_refit_block(loosened, canonical=True) and validate_refit_block(loosened, canonical=False) == []

    both_modes = []
    for key, value in (("seed", 7), ("inner_val_fraction", 0.2), ("rule", "early_stopping"),
                       ("epochs_from", "cv_mean"), ("median", "upper"), ("weights", "best_epoch"),
                       ("lr_scheduler", "cosine"), ("early_stopping", "patience_5"),
                       ("inner_val_role", "selection"), ("seed", True), ("inner_val_fraction", "0.15")):
        block = canonical_refit_block()
        block[key] = value
        both_modes.append(block)
    unknown = canonical_refit_block()
    unknown["extra_key"] = 1
    both_modes.append(unknown)
    missing = canonical_refit_block()
    del missing["guard"]
    both_modes.append(missing)
    unknown_guard = canonical_refit_block()
    unknown_guard["guard"]["bonus"] = 1
    both_modes.append(unknown_guard)
    for key, value in (
        ("train_nll_margin_below_ln_k", LN2), ("train_nll_margin_below_ln_k", -0.01),
        ("train_nll_margin_below_ln_k", float("nan")), ("train_nll_margin_below_ln_k", True),
        ("train_balanced_accuracy_min", 1.01), ("train_balanced_accuracy_min", -0.1),
        ("inner_val_auroc_required", "yes"), ("inner_val_chance_auroc_max", 1.5),
        ("inner_val_chance_nll_tolerance", -0.001),
    ):
        block = canonical_refit_block()
        block["guard"][key] = value
        both_modes.append(block)
    for block in both_modes:
        for canonical in (True, False):
            assert validate_refit_block(block, canonical=canonical), (block, canonical)
    for not_a_block in (None, [], "x", 3):
        assert validate_refit_block(not_a_block, canonical=False)

    problems = validate_refit_block(both_modes[0], canonical=False)
    assert problems == sorted(problems) and all(isinstance(p, str) for p in problems)
    assert all("1337" not in p or "seed" in p for p in problems)  # messages name keys, not file contents


def test_null_thresholds_only_for_synthetic_fixtures():
    for key in ("train_nll_margin_below_ln_k", "train_balanced_accuracy_min", "inner_val_chance_auroc_max",
                "inner_val_chance_nll_tolerance"):
        block = canonical_refit_block()
        block["guard"][key] = None
        assert validate_refit_block(block, canonical=True), key
        assert validate_refit_block(block, canonical=False) == [], key
    off = canonical_refit_block()
    off["guard"]["inner_val_auroc_required"] = False
    assert validate_refit_block(off, canonical=True)
    assert validate_refit_block(off, canonical=False) == []


def test_disabled_checks_pass_and_are_marked():
    guard = copy.deepcopy(GUARD)
    for key in ("train_nll_margin_below_ln_k", "train_balanced_accuracy_min", "inner_val_chance_auroc_max",
                "inner_val_chance_nll_tolerance"):
        guard[key] = None
    guard["inner_val_auroc_required"] = False
    result = evaluate_refit_guard({"nll": None, "balanced_accuracy": None}, {"macro_auroc": None, "nll": None},
                                  guard, num_classes=2)
    assert result["passed"] is True and result["failed"] == []
    assert [c["name"] for c in result["checks"]] == list(GUARD_CHECKS)
    for check in result["checks"]:
        assert check["passed"] is True and check["disabled"] is True

    # one threshold of the two-part chance check being null disables that whole check
    half = copy.deepcopy(GUARD)
    half["inner_val_chance_nll_tolerance"] = None
    r = _guard(auroc=0.4, val_nll=LN2, guard=half)
    assert _check(r, "inner_val_not_at_chance") == {
        "name": "inner_val_not_at_chance", "value": 0.4, "threshold": 0.5, "passed": True, "disabled": True,
    }
    # a structurally invalid guard is refused rather than silently passed
    broken = copy.deepcopy(GUARD)
    broken["train_balanced_accuracy_min"] = 7
    with pytest.raises(RefitRuleError):
        _guard(guard=broken)


def test_guard_output_is_json_safe():
    import json

    result = _guard(train_nll=float("nan"), auroc=float("inf"))
    text = json.dumps(result, allow_nan=False)  # raises on NaN / inf
    assert json.loads(text)["passed"] is False


# --------------------------------------------------------------------------- #
# torch-free
# --------------------------------------------------------------------------- #
def test_refit_rule_is_torch_free():
    code = (
        "import sys, wsi_ai.evaluation.refit_rule as m;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'numpy' not in sys.modules, 'numpy imported'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr
