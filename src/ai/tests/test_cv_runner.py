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


def _cv_ctx(task, dataset, processed, **kw) -> CVContext:
    kw.setdefault("training_config", quick_cfg())
    kw.setdefault("provenance", PROVENANCE_SYNTHETIC)
    kw.setdefault("model_overrides", dict(OVERRIDES))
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
