"""``run_cv_unit`` / ``CVContext`` (07-10, D-15, D-16, D-19) on SYNTHETIC feature caches.

Passing these tests shows a CV unit trains through the Phase 5 seam, carries pinned features and yields
D-19 OOF rows and a privacy-checked unit report; it is NOT evidence of classification performance.
"""

from __future__ import annotations

import dataclasses
import json
import re

import numpy as np
import pytest
from test_training_runner import (
    EXT_A,
    EXT_B,
    FP_B,
    T_NEW,
    TEST,
    TRAIN,
    VAL,
    build_world,
    make_ctx,
    quick_cfg,
    selector,
    write_cache,
)

from wsi_ai.features.feature_store import list_feature_caches
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC
from wsi_ai.privacy import assert_public_payload_clean
from wsi_ai.training import runner
from wsi_ai.training.bag_dataset import resolve_bags
from wsi_ai.training.runner import (
    CVContext,
    CVUnitResult,
    CVUnitSpec,
    TrainingContext,
    run_cv_unit,
    unit_seed,
)

PATIENT_KEY = re.compile(r"^pat_[0-9a-f]{16}$")
SHA_A, SHA_B, SHA_C = "a" * 64, "b" * 64, "c" * 64
PROVENANCE = {"cv_split_sha256": SHA_A, "test_set_sha256": SHA_B, "eval_protocol_sha256": SHA_C}
OVERRIDES = {"hidden_dim": 8, "attention_dim": 4}
HELD_OUT_ID = "synthetic_heldout_slide"  # a held-out id outside every unit role (the guard is default-closed)


def _cv_ctx(task, dataset, processed, **kw) -> CVContext:
    kw.setdefault("training_config", quick_cfg())
    kw.setdefault("provenance", PROVENANCE_SYNTHETIC)
    kw.setdefault("model_overrides", dict(OVERRIDES))
    kw.setdefault("test_ids", frozenset({HELD_OUT_ID}))
    kw.setdefault("cfg", {"cv_provenance": dict(PROVENANCE), "config_sha256": SHA_A, "variant": "V0"})
    return CVContext(
        task=task, dataset=dataset, processed_dir=processed, selectors=(selector("enc_a"),), **kw
    )


def _spec(ids, tmp_path, **kw) -> CVUnitSpec:
    base = dict(
        variant="V0", repeat=1, fold=2,
        train_ids=tuple(ids[TRAIN]), inner_val_ids=tuple(ids[VAL]), outer_val_ids=tuple(ids[TEST]),
        seed=unit_seed(1, 2), learning_rate=1e-3, model_id="v0__r1f2", unit_dir=tmp_path / "unit",
    )
    base.update(kw)
    return CVUnitSpec(**base)


def _two_site_world(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    # a site column for the OOF rows (the grouping stays patient)
    ds.samples = [dataclasses.replace(s, site_id=f"S{i % 2}") for i, s in enumerate(ds.samples)]
    return task, ds, processed, ids


class _Spy:
    """Wraps the real ``run_training`` and records the keyword arguments of every call."""

    def __init__(self, real):
        self.real, self.calls = real, []

    def __call__(self, ctx, **kw):
        self.calls.append(kw)
        return self.real(ctx, **kw)


# --------------------------------------------------------------------------- #
# Task 1: CVContext + one unit end to end (tracer)
# --------------------------------------------------------------------------- #
def test_cv_context_is_training_context_and_model_config_aliases_overrides(tmp_path):
    task, ds, processed, _ = build_world(tmp_path)
    assert issubclass(CVContext, TrainingContext)
    assert dataclasses.is_dataclass(CVContext) and CVContext.__dataclass_params__.frozen
    ctx = _cv_ctx(task, ds, processed)
    assert ctx.model_config is ctx.model_overrides
    with pytest.raises(TypeError):
        CVContext(
            task=task, dataset=ds, processed_dir=processed, selectors=(selector("enc_a"),),
            training_config=quick_cfg(), model_config={},
        )
    added = {f.name for f in dataclasses.fields(CVContext)} - {f.name for f in dataclasses.fields(TrainingContext)}
    assert added == {"cfg", "test_ids", "test_policy", "lease"}
    defaults = CVContext(task=task, dataset=ds, processed_dir=processed, selectors=(), training_config=quick_cfg())
    assert (dict(defaults.cfg), defaults.test_ids, defaults.test_policy, defaults.lease) == ({}, frozenset(), "locked", None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.test_policy = "evaluate"  # type: ignore[misc]


def test_run_cv_unit_goes_through_phase5_run_training(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    rng = np.random.default_rng(5)
    for i, sid in enumerate(ids):  # a NEWER cache of another extraction exists for every slide
        write_cache(processed, sid, i % 2, rng, encoder_id="enc_a", dim=16, n=22,
                    extraction_id=EXT_B, fingerprint=FP_B, created_at=T_NEW)
    pins = {sid: EXT_A for sid in ids}
    ctx = _cv_ctx(task, ds, processed, extraction_ids=pins)
    spy = _Spy(runner.run_training)
    monkeypatch.setattr(runner, "run_training", spy)
    spec = _spec(ids, tmp_path)

    result = run_cv_unit(spec, ctx)

    assert isinstance(result, CVUnitResult)
    assert len(spy.calls) == 1
    call = spy.calls[0]
    assert list(call["val_ids"]) == list(spec.inner_val_ids)
    assert list(call["train_ids"]) == list(spec.train_ids)
    assert set(call["eval_sets"]) == {"train", "inner_val", "outer_val"}
    assert call["out_dir"] == spec.unit_dir and call["model_id"] == "v0__r1f2"
    assert call["seed"] == spec.seed == 1337 + 100 * 1 + 2 and call["learning_rate"] == 1e-3
    assert call["training_meta"] == {
        "cv": {"repeat": 1, "fold": 2, "unit_seed": spec.seed, **PROVENANCE}
    }
    # the effective contract: in_dim and num_classes from the bags, overrides on top
    contract = json.loads((result.checkpoint_dir / "checkpoint.json").read_text())
    assert contract["model_config"] == {"in_dim": 16, "num_classes": 2, **OVERRIDES}
    assert contract["training"]["cv"] == call["training_meta"]["cv"]
    # OOF logits are the outer_val prediction logits of the seam
    assert len(result.oof_rows) == len(spec.outer_val_ids)
    assert {r["slide_id"] for r in result.oof_rows} == set(spec.outer_val_ids)
    report = json.loads((spec.unit_dir / "report.json").read_text())
    assert report == result.report
    assert report["schema"] == "cv-unit-report/1.0"
    assert all("lr" in row for row in report["history"])
    assert report["unit"] == {"variant": "V0", "repeat": 1, "fold": 2, "seed": spec.seed, "lr": 1e-3}
    assert report["test"] == {"status": "locked"}
    assert set(report["metrics"]) == {"train", "inner_val", "outer_val"}
    assert report["config_sha256"] == SHA_A
    assert report["checkpoint"]["model_id"] == "v0__r1f2" and len(report["checkpoint"]["weights_sha256"]) == 64
    # extraction pins reached resolve_bags: every used feature cache belongs to the pinned extraction
    ext_of = {}
    for sid in ids:
        for m in list_feature_caches(processed, sid):
            ext_of[m["feature_id"]] = m["identity"]["extraction_id"]
    used = report["feature_selection"]["feature_ids"]
    assert used and all(ext_of[f] == EXT_A for f in used.values())
    unpinned, _, _ = resolve_bags(processed, ds, ids[:1], [selector("enc_a")])
    assert ext_of[unpinned[0].feature_id] == EXT_B  # control: without the pin the newer cache wins
    assert not list(spec.unit_dir.glob("*.tmp*"))


def test_run_cv_unit_oof_logits_equal_seam_predictions(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    ctx = _cv_ctx(task, ds, processed)
    captured = {}
    real = runner.run_training

    def spy(c, **kw):
        out = real(c, **kw)
        captured["out"] = out
        return out

    monkeypatch.setattr(runner, "run_training", spy)
    spec = _spec(ids, tmp_path)
    result = run_cv_unit(spec, ctx)
    seam = {p["slide_id"]: p for p in captured["out"].predictions["outer_val"]}
    assert len(seam) == len(result.oof_rows) > 0
    for row in result.oof_rows:
        assert row["logits"] == seam[row["slide_id"]]["logits"]
        assert row["true_index"] == seam[row["slide_id"]]["true_index"]
        assert (row["repeat"], row["fold"], row["unit_model_id"], row["seed"], row["lr"]) == (
            1, 2, "v0__r1f2", spec.seed, 1e-3
        )
    assert result.best_epoch == captured["out"].best_epoch
    assert result.unit_seconds > 0


def test_prediction_rows_carry_patient_key_not_patient_id(tmp_path):
    task, ds, processed, ids = _two_site_world(tmp_path)
    result = run_cv_unit(_spec(ids, tmp_path), _cv_ctx(task, ds, processed))
    by_slide = ds.by_slide_id()
    expected_keys = {
        "repeat", "fold", "slide_id", "patient_key", "site_id", "true_index", "true_label",
        "logits", "probabilities", "unit_model_id", "seed", "lr",
    }
    assert result.oof_rows
    for row in result.oof_rows:
        assert set(row) == expected_keys
        assert "patient_id" not in row
        assert PATIENT_KEY.fullmatch(row["patient_key"])
        assert row["patient_key"] == ds.patient_key(by_slide[row["slide_id"]])
        assert row["site_id"] == by_slide[row["slide_id"]].site_id
        assert set(row["probabilities"]) == set(task.class_names)
        assert len(row["logits"]) == task.num_classes
        assert row["true_label"] == task.class_names[row["true_index"]]
    raw_ids = {s.patient_id for s in ds.samples}
    assert not any(str(v) in raw_ids for row in result.oof_rows for v in row.values() if isinstance(v, str))
    assert_public_payload_clean(json.loads(json.dumps(result.oof_rows)))


# --------------------------------------------------------------------------- #
# Task 2: guards (D-03(c), D-16)
# --------------------------------------------------------------------------- #
class _SpyLease:
    """A held lease that records any acquire/release (a unit must never call them)."""

    def __init__(self, held: bool = True):
        self.held = held
        self.calls: list[str] = []

    def acquire(self, *a, **kw):
        self.calls.append("acquire")

    def release(self, *a, **kw):
        self.calls.append("release")

    def update_holder(self, *a, **kw):
        self.calls.append("update_holder")


def _no_training(monkeypatch):
    calls: list[dict] = []

    def boom(ctx, **kw):
        calls.append(kw)
        raise AssertionError("run_training must not be called")

    monkeypatch.setattr(runner, "run_training", boom)
    return calls


@pytest.mark.parametrize("where", ["outer_val", "train", "inner_val"])
def test_run_cv_unit_refuses_test_ids_when_locked(tmp_path, monkeypatch, where):
    from wsi_ai.evaluation.test_lock import TestAccessRefused

    task, ds, processed, ids = _two_site_world(tmp_path)
    test_id = ids[0] if where == "train" else (ids[22] if where == "inner_val" else ids[27])
    ctx = _cv_ctx(task, ds, processed, test_ids=frozenset({test_id}), test_policy="locked")
    calls = _no_training(monkeypatch)
    spec = _spec(ids, tmp_path)
    with pytest.raises(TestAccessRefused) as exc:
        run_cv_unit(spec, ctx)
    assert exc.value.reason_code == "test_id_in_training_sets"
    assert exc.value.access_count == 0
    assert calls == []  # run_training was never reached
    assert not spec.unit_dir.exists()  # no unit dir content is written
    assert test_id not in str(exc.value)  # the refusal never echoes a slide id


def test_run_cv_unit_test_policy_evaluate_skips_the_guard(tmp_path):
    task, ds, processed, ids = _two_site_world(tmp_path)
    ctx = _cv_ctx(task, ds, processed, test_ids=frozenset({ids[27]}), test_policy="evaluate")
    assert run_cv_unit(_spec(ids, tmp_path), ctx).oof_rows


def test_run_cv_unit_refuses_empty_outer_val(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    calls = _no_training(monkeypatch)
    with pytest.raises(ValueError, match="outer_val"):
        run_cv_unit(_spec(ids, tmp_path, outer_val_ids=()), _cv_ctx(task, ds, processed))
    assert calls == []


def test_run_cv_unit_refusal_reports_existing_lock_count(tmp_path, monkeypatch):
    from wsi_ai.evaluation.test_lock import TestAccessRefused, TestLock
    from wsi_ai.tasks.splits import test_set_sha256

    task, ds, processed, ids = _two_site_world(tmp_path)
    test_ids = frozenset({ids[27], ids[28]})
    monkeypatch.setattr(TestLock, "access_count", lambda self: 2)
    seen = {}
    real_init = TestLock.__init__

    def init(self, task_id, sha, **kw):
        seen["args"] = (task_id, sha)
        real_init(self, task_id, sha, **kw)

    monkeypatch.setattr(TestLock, "__init__", init)
    ctx = _cv_ctx(task, ds, processed, test_ids=test_ids)
    with pytest.raises(TestAccessRefused) as exc:
        run_cv_unit(_spec(ids, tmp_path), ctx)
    assert exc.value.access_count == 2
    assert seen["args"] == (task.task_id, test_set_sha256(sorted(test_ids)))


def test_run_cv_unit_uses_caller_lease_never_acquires(tmp_path, monkeypatch):
    from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError

    task, ds, processed, ids = _two_site_world(tmp_path)
    # cpu run with a held lease: the lease object is never touched
    lease = _SpyLease(held=True)
    run_cv_unit(_spec(ids, tmp_path), _cv_ctx(task, ds, processed, lease=lease))
    assert lease.calls == []
    # a device that needs the GPU lease: refused before training without a held caller lease
    monkeypatch.setattr(runner, "lease_required", lambda device, mode="auto", *, cuda_available: True)
    calls = _no_training(monkeypatch)
    cuda_cfg = quick_cfg(device="cuda")
    for bad in (None, _SpyLease(held=False)):
        ctx = _cv_ctx(task, ds, processed, training_config=cuda_cfg, lease=bad)
        with pytest.raises(GpuLeaseConfigError):
            run_cv_unit(_spec(ids, tmp_path / "x"), ctx)
        assert bad is None or bad.calls == []
    assert calls == []


def test_run_cv_unit_with_held_lease_reaches_training_on_a_leased_device(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    monkeypatch.setattr(runner, "lease_required", lambda device, mode="auto", *, cuda_available: True)
    lease = _SpyLease(held=True)
    seen: list[str] = []
    real = runner.run_training

    def spy(ctx, **kw):
        seen.append("trained")
        return real(ctx, **kw)

    monkeypatch.setattr(runner, "run_training", spy)
    ctx = _cv_ctx(task, ds, processed, lease=lease)  # config device stays cpu so training itself runs
    run_cv_unit(_spec(ids, tmp_path), ctx)
    assert seen == ["trained"] and lease.calls == []


def test_unit_seed_rule(tmp_path):
    from wsi_ai.tasks.splits import SITE_CV_5X3, make_cv_split

    assert (unit_seed(0, 0), unit_seed(1, 2), unit_seed(2, 4)) == (1337, 1439, 1541)
    task, ds, _, _ = _site_dataset(tmp_path)
    split = make_cv_split(
        ds,
        dataclasses.replace(SITE_CV_5X3, test_strategy="none", fold_columns=None, n_folds=3, n_repeats=2),
    )
    assert split.folds
    for fold in split.folds:
        assert unit_seed(fold.repeat, fold.fold) == fold.unit_seed


def _site_dataset(tmp_path):
    """A small 6-site dataset (5 slides per site, labels alternate inside every site)."""
    from wsi_ai.slide_identity import compute_slide_id
    from wsi_ai.tasks.labels import load_labeled_dataset
    from wsi_ai.tasks.task_config import GroupingStrategy, TaskConfig

    task = TaskConfig(
        task_id="site_task", task_name="Site", label_mapping={"neg": 0, "pos": 1},
        grouping=GroupingStrategy.SITE,
    )
    rows = ["slide_id,slide_ref,patient_id,class_label,site_id"]
    ids = []
    for i in range(30):
        ref = f"synthetic/site{i}.tif"
        sid = compute_slide_id(ref)
        ids.append(sid)
        rows.append(f"{sid},{ref},P{i},{task.class_names[i % 2]},S{i // 5}")
    csv = tmp_path / "site_labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    return task, load_labeled_dataset(csv, task), None, ids


def test_run_cv_unit_propagates_divergence(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)

    def diverge(ctx, **kw):
        raise runner.TrainingDivergedError("training")

    monkeypatch.setattr(runner, "run_training", diverge)
    spec = _spec(ids, tmp_path)
    with pytest.raises(runner.TrainingDivergedError) as exc:
        run_cv_unit(spec, _cv_ctx(task, ds, processed))
    assert exc.value.stage == "training"
    assert not (spec.unit_dir / "report.json").exists()


# --------------------------------------------------------------------------- #
# 07-18: run_refit (D-28, D-29) - one seam call on the frozen refit split
# --------------------------------------------------------------------------- #
REFIT_CALIBRATION = {
    "method": "temperature",
    "temperature": 1.25,
    "fitted_on": "pooled_oof_logits",
    "n_predictions": 90,
    "repeats": 3,
    "log_t_bounds": [-3.0, 3.0],
    "source_run_id": "20260101-0000_cv_v0_abcd1234",
    "after_crossfit": {"brier": 0.2, "ece_em5": 0.05, "nll": 0.5},
    "note": "T from CV fold models applied to the refit model (approximation)",
}
REFIT_TRAINING_CV = {
    "cv_run_id": "20260101-0000_cv_v0_abcd1234",
    "cv_split_sha256": SHA_A,
    "test_set_sha256": SHA_B,
    "eval_protocol_sha256": SHA_C,
    "grouping": "site",
    "n_folds": 5,
    "n_repeats": 3,
    "label": "model-selection estimate",
    "summary": {"roc_auc": {"mean": 0.8, "sd": 0.05, "ci95": [0.7, 0.9], "ci_method": "corrected_t"}},
    "lr_selection": {"pilot_run_id": "20260101-0000_pilot_g_v0_abcd1234", "learning_rate": 1e-3},
}


def _refit_split(ids):
    from types import SimpleNamespace

    from wsi_ai.tasks.splits import RefitSplit

    return SimpleNamespace(refit=RefitSplit(seed=1337, train=tuple(ids[TRAIN]), inner_val=tuple(ids[VAL])))


EPOCHS_SOURCE = {"cv_run_id": "20260101-0000_cv_v0_deadbeef", "n_units": 4, "statistic": "lower_median"}


def _refit_rule_kwargs(epochs: int = 3) -> dict:
    """The protocol-v3 arguments of ``run_refit`` (07-28): the canonical rule, E and where E came from."""
    from wsi_ai.evaluation.refit_rule import canonical_refit_block

    return {"refit_rule": canonical_refit_block(), "refit_epochs": epochs, "epochs_source": dict(EPOCHS_SOURCE)}


def test_run_refit_uses_refit_split_and_records_refit_block(tmp_path, monkeypatch):
    from wsi_ai.models.checkpoint import read_contract
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    split = _refit_split(ids)
    ctx = _cv_ctx(task, ds, processed)
    spy = _Spy(runner.run_training)
    monkeypatch.setattr(runner, "run_training", spy)
    out_dir = tmp_path / "refit_run"

    output = run_refit(
        ctx, split, model_id="refit_v0", learning_rate=2e-3, seed=1337, calibration=REFIT_CALIBRATION,
        out_dir=out_dir, training_cv=REFIT_TRAINING_CV, log=lambda s: None, **_refit_rule_kwargs(),
    )

    assert len(spy.calls) == 1  # exactly one seam call
    call = spy.calls[0]
    assert list(call["train_ids"]) == list(split.refit.train)
    assert list(call["val_ids"]) == list(split.refit.inner_val)
    assert set(call["eval_sets"]) == {"train", "inner_val"}  # no held-out set is ever evaluated
    assert list(call["eval_sets"]["inner_val"]) == list(split.refit.inner_val)
    assert call["out_dir"] == out_dir and call["model_id"] == "refit_v0"
    assert call["seed"] == 1337 and call["learning_rate"] == 2e-3
    assert call["calibration"] == REFIT_CALIBRATION  # the 07-16 kwarg carries the block

    contract = read_contract(output.checkpoint_dir)
    assert contract.format_version == "1.1" and contract.validate() == []
    assert contract.calibration == REFIT_CALIBRATION
    assert contract.training["cv"] == REFIT_TRAINING_CV
    assert "fold" not in contract.training["cv"]
    assert contract.training["refit"] == {
        "train_n": len(split.refit.train),
        "inner_val_n": len(split.refit.inner_val),
        "seed": 1337,
        "rule": "fixed_epochs",
        "epochs": 3,
        "epochs_from": "cv_median_best_epoch",
        "median": "lower",
        "weights": "final_epoch",
        "lr_scheduler": "none",
        "early_stopping": "none",
        "inner_val_role": "monitoring_and_guard",
        "epochs_source": EPOCHS_SOURCE,
        "best_epoch": 3,
        "stopped_early": False,
    }
    assert "guard" not in contract.training["refit"]  # the thresholds are not copied into the contract
    assert set(output.metrics) == {"train", "inner_val"}
    # the caller's blocks are never mutated
    assert "refit" not in REFIT_TRAINING_CV and "refit" not in call["training_meta"]["cv"]


def test_run_refit_refuses_test_ids_before_training(tmp_path, monkeypatch):
    from wsi_ai.evaluation.test_lock import TestAccessRefused
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    split = _refit_split(ids)
    leaked = split.refit.inner_val[0]
    ctx = _cv_ctx(task, ds, processed, test_ids=frozenset({leaked}), test_policy="locked")
    calls = _no_training(monkeypatch)
    out_dir = tmp_path / "refit_run"
    with pytest.raises(TestAccessRefused) as exc:
        run_refit(
            ctx, split, model_id="refit_v0", learning_rate=1e-3, calibration=REFIT_CALIBRATION,
            out_dir=out_dir, training_cv=REFIT_TRAINING_CV, **_refit_rule_kwargs(),
        )
    assert exc.value.reason_code == "test_id_in_training_sets" and exc.value.access_count == 0
    assert leaked not in str(exc.value)
    assert calls == [] and not out_dir.exists()


def test_run_refit_needs_the_callers_lease_on_the_gpu(tmp_path, monkeypatch):
    from wsi_ai.runtime.gpu_lease import GpuLeaseConfigError
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    monkeypatch.setattr(runner, "lease_required", lambda device, mode="auto", *, cuda_available: True)
    calls = _no_training(monkeypatch)
    for bad in (None, _SpyLease(held=False)):
        ctx = _cv_ctx(task, ds, processed, training_config=quick_cfg(device="cuda"), lease=bad)
        with pytest.raises(GpuLeaseConfigError):
            run_refit(
                ctx, _refit_split(ids), model_id="refit_v0", learning_rate=1e-3,
                calibration=REFIT_CALIBRATION, out_dir=tmp_path / "x", training_cv=REFIT_TRAINING_CV,
                **_refit_rule_kwargs(),
            )
    assert calls == []


def test_run_refit_propagates_divergence_and_saves_nothing(tmp_path, monkeypatch):
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)

    def diverge(ctx, **kw):
        raise runner.TrainingDivergedError("training")

    monkeypatch.setattr(runner, "run_training", diverge)
    with pytest.raises(runner.TrainingDivergedError):
        run_refit(
            _cv_ctx(task, ds, processed), _refit_split(ids), model_id="refit_v0", learning_rate=1e-3,
            calibration=REFIT_CALIBRATION, out_dir=tmp_path / "x", training_cv=REFIT_TRAINING_CV,
            **_refit_rule_kwargs(),
        )
    assert not (tmp_path / "x").exists()


# --------------------------------------------------------------------------- #
# 07-28: run_refit applies the protocol-v3 rule (GAP-1): fixed E epochs, constant lr, final weights
# --------------------------------------------------------------------------- #
def test_run_refit_trains_fixed_epochs_with_final_weights(tmp_path):
    from wsi_ai.models.checkpoint import read_contract
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    # a CV-style config (reduce_on_plateau, patience 2, best-epoch restore) that the rule must override
    ctx = _cv_ctx(
        task, ds, processed,
        training_config=quick_cfg(epochs=10, early_stopping_patience=2, lr_scheduler={"type": "reduce_on_plateau"}),
    )
    output = run_refit(
        ctx, _refit_split(ids), model_id="refit_v0", learning_rate=2e-3, seed=1337, calibration=REFIT_CALIBRATION,
        out_dir=tmp_path / "refit_run", training_cv=REFIT_TRAINING_CV, log=lambda s: None, **_refit_rule_kwargs(3),
    )
    assert len(output.history) == 3 and output.stopped_early is False
    assert all(row["lr"] == 2e-3 for row in output.history)  # the constant shared learning rate
    assert output.best_epoch == 3  # the final weights are the kept ones
    contract = read_contract(output.checkpoint_dir)
    config = contract.training["config"]
    assert config["epochs"] == 3 and config["early_stopping_patience"] == 3
    assert config["lr_scheduler"]["type"] == "none" and config["restore_best"] is False
    refit = contract.training["refit"]
    assert refit["rule"] == "fixed_epochs" and refit["epochs"] == 3 and refit["weights"] == "final_epoch"
    assert refit["epochs_from"] == "cv_median_best_epoch" and refit["median"] == "lower"
    assert refit["lr_scheduler"] == "none" and refit["early_stopping"] == "none"
    assert refit["inner_val_role"] == "monitoring_and_guard"
    assert refit["epochs_source"] == EPOCHS_SOURCE
    assert refit["best_epoch"] == 3 and refit["stopped_early"] is False
    assert set(output.metrics) == {"train", "inner_val"}


@pytest.mark.parametrize(
    ("rule_kind", "epochs"),
    [("early_stopping", 3), ("canonical", 0), ("canonical", -2), ("canonical", True)],
)
def test_run_refit_refuses_invalid_rule_before_training(tmp_path, monkeypatch, rule_kind, epochs):
    from wsi_ai.evaluation.refit_rule import RefitRuleError, canonical_refit_block
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    calls = _no_training(monkeypatch)
    out_dir = tmp_path / "refit_run"
    rule = "early_stopping" if rule_kind == "early_stopping" else canonical_refit_block()
    with pytest.raises(RefitRuleError):
        run_refit(
            _cv_ctx(task, ds, processed), _refit_split(ids), model_id="refit_v0", learning_rate=1e-3,
            calibration=REFIT_CALIBRATION, out_dir=out_dir, training_cv=REFIT_TRAINING_CV,
            refit_rule=rule, refit_epochs=epochs, epochs_source=dict(EPOCHS_SOURCE),
        )
    assert calls == [] and not out_dir.exists()


@pytest.mark.parametrize("breakage", ["short_history", "stopped_early"])
def test_run_refit_rule_postcondition(tmp_path, monkeypatch, breakage):
    from wsi_ai.evaluation.refit_rule import RefitRuleError
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    real = runner.run_training

    def broken(ctx, **kw):
        output = real(ctx, **kw)
        if breakage == "short_history":
            return dataclasses.replace(output, history=output.history[:2])
        return dataclasses.replace(output, stopped_early=True)

    monkeypatch.setattr(runner, "run_training", broken)
    with pytest.raises(RefitRuleError):
        run_refit(
            _cv_ctx(task, ds, processed), _refit_split(ids), model_id="refit_v0", learning_rate=1e-3,
            calibration=REFIT_CALIBRATION, out_dir=tmp_path / "refit_run", training_cv=REFIT_TRAINING_CV,
            log=lambda s: None, **_refit_rule_kwargs(3),
        )


def test_run_cv_unit_training_config_unchanged(tmp_path):
    """The CV path keeps its recipe: best-epoch restore, the configured scheduler and patience (D-16)."""
    task, ds, processed, ids = _two_site_world(tmp_path)
    ctx = _cv_ctx(
        task, ds, processed,
        training_config=quick_cfg(early_stopping_patience=3, lr_scheduler={"type": "reduce_on_plateau"}),
    )
    result = run_cv_unit(_spec(ids, tmp_path), ctx)
    config = json.loads((result.checkpoint_dir / "checkpoint.json").read_text())["training"]["config"]
    assert config["restore_best"] is True
    assert config["lr_scheduler"]["type"] == "reduce_on_plateau"
    assert config["early_stopping_patience"] == 3


# --------------------------------------------------------------------------- #
# 09-11: default-closed test-id guard (07-REVIEW WR-02) and training.ablation in refit contracts (DR-06)
# --------------------------------------------------------------------------- #
ABLATION_BLOCK = {"variant": "V4", "fusion": "concat_channel_attention", "branches": ["cnn", "transformer"]}


def test_locked_guard_refuses_empty_test_ids(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    ctx = _cv_ctx(task, ds, processed, test_ids=frozenset(), test_policy="locked")
    calls = _no_training(monkeypatch)
    spec = _spec(ids, tmp_path)
    with pytest.raises(ValueError, match="test_ids"):
        run_cv_unit(spec, ctx)
    assert calls == [] and not spec.unit_dir.exists()  # refused before any training or write


def test_unknown_test_policy_refused(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    ctx = _cv_ctx(task, ds, processed, test_policy="lock")
    calls = _no_training(monkeypatch)
    with pytest.raises(ValueError, match="test_policy"):
        run_cv_unit(_spec(ids, tmp_path), ctx)
    assert calls == []


@pytest.mark.parametrize("failure", [OSError("unreadable"), ValueError("corrupt lock")])
def test_guard_unreadable_lock_reports_minus_one(tmp_path, monkeypatch, failure):
    from wsi_ai.evaluation.test_lock import TestAccessRefused, TestLock

    task, ds, processed, ids = _two_site_world(tmp_path)

    def unreadable(self):
        raise failure

    monkeypatch.setattr(TestLock, "access_count", unreadable)
    ctx = _cv_ctx(task, ds, processed, test_ids=frozenset({ids[0]}), test_policy="locked")
    calls = _no_training(monkeypatch)
    with pytest.raises(TestAccessRefused) as exc:
        run_cv_unit(_spec(ids, tmp_path), ctx)  # ids[0] is a training id
    assert exc.value.access_count == -1 and exc.value.reason_code == "test_id_in_training_sets"
    assert calls == []


def test_refit_refuses_an_unguarded_locked_context(tmp_path, monkeypatch):
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    ctx = _cv_ctx(task, ds, processed, test_ids=frozenset())
    calls = _no_training(monkeypatch)
    with pytest.raises(ValueError, match="test_ids"):
        run_refit(
            ctx, _refit_split(ids), model_id="refit_v0", learning_rate=1e-3, calibration=REFIT_CALIBRATION,
            out_dir=tmp_path / "x", training_cv=REFIT_TRAINING_CV, **_refit_rule_kwargs(),
        )
    assert calls == [] and not (tmp_path / "x").exists()


def _refit(tmp_path, monkeypatch, cfg_extra):
    from wsi_ai.training.runner import run_refit

    task, ds, processed, ids = _two_site_world(tmp_path)
    cfg = {"cv_provenance": dict(PROVENANCE), "config_sha256": SHA_A, "variant": "V0", **cfg_extra}
    ctx = _cv_ctx(task, ds, processed, cfg=cfg)
    spy = _Spy(runner.run_training)
    monkeypatch.setattr(runner, "run_training", spy)
    output = run_refit(
        ctx, _refit_split(ids), model_id="refit_v0", learning_rate=2e-3, seed=1337, calibration=REFIT_CALIBRATION,
        out_dir=tmp_path / "refit_run", training_cv=REFIT_TRAINING_CV, log=lambda s: None, **_refit_rule_kwargs(),
    )
    return ctx, spy.calls[0], output


def test_refit_contract_carries_training_ablation(tmp_path, monkeypatch):
    from wsi_ai.models.checkpoint import read_contract

    block = json.loads(json.dumps(ABLATION_BLOCK))
    ctx, call, output = _refit(tmp_path, monkeypatch, {"ablation": block})
    contract = read_contract(output.checkpoint_dir)
    assert contract.training["ablation"] == ABLATION_BLOCK
    assert call["training_meta"]["ablation"] == ABLATION_BLOCK
    assert call["training_meta"]["ablation"] is not ctx.cfg["ablation"]  # a deep copy, not the context's object
    assert set(call["training_meta"]) == {"cv", "refit", "ablation"}


def test_refit_without_ablation_unchanged(tmp_path, monkeypatch):
    from wsi_ai.models.checkpoint import read_contract

    _, call, output = _refit(tmp_path, monkeypatch, {})
    contract = read_contract(output.checkpoint_dir)
    assert "ablation" not in contract.training and set(call["training_meta"]) == {"cv", "refit"}
    assert {"dataset", "selection_metric", "best_epoch", "best_value", "stopped_early", "config",
            "class_weights", "val_metrics", "cv", "refit"} <= set(contract.training)
    assert contract.training["cv"] == REFIT_TRAINING_CV


def test_cv_unit_ablation_is_a_copy(tmp_path, monkeypatch):
    task, ds, processed, ids = _two_site_world(tmp_path)
    cfg = {"cv_provenance": dict(PROVENANCE), "config_sha256": SHA_A, "variant": "V0", "ablation": dict(ABLATION_BLOCK)}
    ctx = _cv_ctx(task, ds, processed, cfg=cfg)
    spy = _Spy(runner.run_training)
    monkeypatch.setattr(runner, "run_training", spy)
    run_cv_unit(_spec(ids, tmp_path), ctx)
    meta = spy.calls[0]["training_meta"]
    assert meta["ablation"] == ABLATION_BLOCK and meta["ablation"] is not ctx.cfg["ablation"]
