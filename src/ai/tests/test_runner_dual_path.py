"""The Phase 9 variants through the shared Phase 5 runner (09-11, D-25, XR-03) on SYNTHETIC feature caches.

Passing these tests shows a V0 unit and a V4 dual-path unit are trained by the very same ``run_training``
with only their overrides differing; it is NOT evidence of classification performance.
"""

from __future__ import annotations

import copy
import dataclasses
import json
from types import MappingProxyType

import pytest
from test_cv_runner import HELD_OUT_ID, PROVENANCE, SHA_A, SHA_B, _cv_ctx, _spec, _Spy
from test_training_runner import build_world, quick_cfg, selector

from wsi_ai.features.encoder_specs import ENCODER_SPECS
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.training import runner
from wsi_ai.training.bag_dataset import FeatureBagDataset
from wsi_ai.training.runner import (
    CVContext,
    MissingFeaturesError,
    run_cv_unit,
    selector_dims,
    variant_context,
)

CNN_V0 = "resnet50_trunc_imagenet"
CNN = "convnextv2_tiny_in22k_imagenet"
TRANSFORMER = "swin_tiny_in22k_imagenet"
ENCODERS = ((CNN_V0, 12), (CNN, 8), (TRANSFORMER, 8))
EXT_A = "ext_" + "a" * 16  # the extraction every synthetic cache of build_world belongs to

ABLATION = {
    "variant": "V4",
    "branches": ["cnn", "transformer"],
    "fusion": "concat_channel_attention",
    "note": "synthetic ablation block",
}
V0_OVERRIDES = {"hidden_dim": 8, "attention_dim": 4}


def _v4_overrides(dims) -> dict:
    return {
        "hidden_dim": 8, "attention_dim": 4, "dropout": 0.35, "gated": True, "input_norm": "layernorm",
        "align_dim": 4, "align_activation": "gelu", "align_dropout": 0.35, "ca_reduction": 2,
        "ca_gate": "sigmoid", "fusion": "concat_channel_attention", "fusion_scope": "instance",
        "branch_roles": ("cnn", "transformer"), "branch_dims": tuple(dims),
    }


def _world(tmp_path):
    task, ds, processed, ids = build_world(tmp_path, encoders=ENCODERS)
    pins = {sid: EXT_A for sid in ids}
    return task, ds, processed, ids, pins


def _v0_ctx(task, ds, processed, pins, **kw) -> CVContext:
    kw.setdefault("model_overrides", dict(V0_OVERRIDES))
    return CVContext(
        task=task, dataset=ds, processed_dir=processed, selectors=(selector(CNN_V0),),
        training_config=quick_cfg(), extraction_ids=pins,
        provenance=_cv_ctx(task, ds, processed).provenance,
        cfg={"cv_provenance": dict(PROVENANCE), "config_sha256": SHA_A, "variant": "V0"},
        test_ids=frozenset({HELD_OUT_ID}), test_policy="locked", **kw,
    )


def _v4_ctx(base, processed, sid, **kw):
    selectors = (selector(CNN), selector(TRANSFORMER))
    dims = selector_dims(processed, selectors, sid, EXT_A)
    return variant_context(
        base,
        architecture="dual_path_abmil",
        selectors=selectors,
        encoder_roles=("cnn", "transformer"),
        model_overrides=kw.pop("model_overrides", _v4_overrides(dims)),
        cfg_updates=kw.pop("cfg_updates", {"variant": "V4", "ablation": copy.deepcopy(ABLATION), "config_sha256": SHA_B}),
    )


# --------------------------------------------------------------------------- #
# Tracer: XR-03 acceptance
# --------------------------------------------------------------------------- #
def test_v0_unit_and_v4_variant_share_phase5_runner(tmp_path, monkeypatch):
    task, ds, processed, ids, pins = _world(tmp_path)
    base = _v0_ctx(task, ds, processed, pins)
    v4 = _v4_ctx(base, processed, ids[0])
    spy = _Spy(runner.run_training)
    monkeypatch.setattr(runner, "run_training", spy)

    r0 = run_cv_unit(_spec(ids, tmp_path / "v0", model_id="v0__r1f2", unit_dir=tmp_path / "v0" / "unit"), base)
    assert len(spy.calls) == 1
    r4 = run_cv_unit(_spec(ids, tmp_path / "v4", model_id="v4__r1f2", unit_dir=tmp_path / "v4" / "unit"), v4)
    assert len(spy.calls) == 2  # exactly one run_training call per unit, the same function for both

    contract0 = read_contract(r0.checkpoint_dir)
    contract4 = read_contract(r4.checkpoint_dir)
    assert contract0.architecture == "abmil" and contract4.architecture == "dual_path_abmil"
    assert contract0.model_config == {"in_dim": 12, "num_classes": 2, **V0_OVERRIDES}
    expected4 = {"in_dim": 16, "num_classes": 2, **{k: v for k, v in _v4_overrides((8, 8)).items()}}
    got4 = {k: (list(v) if isinstance(v, tuple) else v) for k, v in contract4.model_config.items()}
    assert got4 == {k: (list(v) if isinstance(v, tuple) else v) for k, v in expected4.items()}
    assert contract4.validate() == []

    # the V4 contract carries the ablation block and two encoders in role order
    assert contract4.training["ablation"] == ABLATION
    assert "ablation" not in contract0.training
    assert [e["role"] for e in contract4.encoders] == ["cnn", "transformer"]
    assert [e["encoder_id"] for e in contract4.encoders] == [CNN, TRANSFORMER]

    # both units saw the same recipe: seed, lr, provenance
    c0, c4 = (c.training["cv"] for c in (contract0, contract4))
    assert c0 == c4 and c0["unit_seed"] == _spec(ids, tmp_path).seed
    assert contract0.training["config"] == contract4.training["config"]

    # the pin reached the bag resolver of the V4 unit and OOF rows carry per-slide logits
    used = r4.report["feature_selection"]["feature_ids"]
    assert used and len(r4.report["feature_selection"]["selectors"]) == 2
    assert {r["slide_id"] for r in r4.oof_rows} == set(_spec(ids, tmp_path).outer_val_ids)
    assert all(len(r["logits"]) == task.num_classes for r in r4.oof_rows)
    assert r4.report["unit"]["variant"] == "V4" and r4.report["config_sha256"] == SHA_B
    assert all("lr" in row for row in r4.report["history"])
    assert json.loads((tmp_path / "v4" / "unit" / "report.json").read_text()) == r4.report


def test_variant_context_returns_replaced_frozen_context(tmp_path):
    task, ds, processed, ids, pins = _world(tmp_path)
    base = _v0_ctx(task, ds, processed, pins)
    v4 = _v4_ctx(base, processed, ids[0])
    assert isinstance(v4, CVContext) and v4 is not base
    assert isinstance(v4.model_overrides, MappingProxyType) and isinstance(v4.cfg, MappingProxyType)
    assert v4.cfg["variant"] == "V4" and v4.cfg["ablation"] == ABLATION
    assert base.cfg["variant"] == "V0" and "ablation" not in base.cfg  # the base is untouched
    with pytest.raises(TypeError):
        v4.model_overrides["hidden_dim"] = 1  # type: ignore[index]
    with pytest.raises(dataclasses.FrozenInstanceError):
        v4.architecture = "abmil"  # type: ignore[misc]


def _run_v4_unit(tmp_path, task, ds, processed, ids, pins, **kw):
    base = _v0_ctx(task, ds, processed, pins)
    v4 = _v4_ctx(base, processed, ids[0], **kw)
    return run_cv_unit(_spec(ids, tmp_path, model_id="v4__r1f2", unit_dir=tmp_path / "unit"), v4)


# --------------------------------------------------------------------------- #
# Task 3: dims from the caches, roles and licences, shared subsampling, only-overrides-differ
# --------------------------------------------------------------------------- #
def test_runner_dual_path_dims_from_caches(tmp_path, capsys):
    task, ds, processed, ids, pins = _world(tmp_path)
    v4_selectors = (selector(CNN), selector(TRANSFORMER))
    assert selector_dims(processed, v4_selectors, ids[0], EXT_A) == (8, 8)
    assert selector_dims(processed, (selector(CNN_V0),), ids[0], EXT_A) == (12,)
    assert selector_dims(processed, (selector(TRANSFORMER), selector(CNN_V0)), ids[3], EXT_A) == (8, 12)  # order kept
    # a part that is absent on the pinned extraction is refused, with a count only
    with pytest.raises(MissingFeaturesError) as missing:
        selector_dims(processed, v4_selectors, ids[0], "ext_" + "f" * 16)
    assert missing.value.n_missing == 2 and ids[0] not in str(missing.value)
    with pytest.raises(MissingFeaturesError):
        selector_dims(processed, (selector("enc_not_cached"),), ids[0], EXT_A)

    # branch_dims that disagree with the caches fail in the model config before any epoch runs
    capsys.readouterr()
    unit_dir = tmp_path / "unit"
    with pytest.raises(ValueError, match="in_dim"):
        _run_v4_unit(tmp_path, task, ds, processed, ids, pins, model_overrides=_v4_overrides((8, 9)))
    assert "epoch" not in capsys.readouterr().out and not unit_dir.exists()


def test_runner_contract_roles_and_licences(tmp_path):
    task, ds, processed, ids, pins = _world(tmp_path)
    result = _run_v4_unit(tmp_path, task, ds, processed, ids, pins)
    contract = read_contract(result.checkpoint_dir)
    assert [e["role"] for e in contract.encoders] == ["cnn", "transformer"]
    assert [e["encoder_id"] for e in contract.encoders] == [CNN, TRANSFORMER]
    assert [e["embedding_dim"] for e in contract.encoders] == [8, 8]
    # licences come from the encoder specs (the non-commercial restriction propagates), never hard-coded
    assert [e["license"] for e in contract.encoders] == [ENCODER_SPECS[CNN].license, ENCODER_SPECS[TRANSFORMER].license]
    licenses = [e["license"].lower() for e in contract.encoders]  # the descriptive string of the spec
    assert "cc-by-nc-4.0" in licenses[0] and "non-commercial" in licenses[0]
    assert licenses[1].startswith("mit")
    assert contract.encoder["encoder_id"] == CNN  # the legacy mirror is encoders[0]
    assert contract.embedding_dim == 16 and contract.validate() == []


def test_variants_share_instance_subsample(tmp_path, monkeypatch):
    task, ds, processed, ids, pins = _world(tmp_path)
    seen: dict[str, dict[tuple[int, str], bytes]] = {}
    current = {"variant": None}
    real_getitem = FeatureBagDataset.__getitem__

    def recording(self, i):
        emb, coords, label, slide_id = real_getitem(self, i)
        if self.training:
            seen.setdefault(current["variant"], {})[(self.epoch, slide_id)] = emb.numpy().tobytes()
        return emb, coords, label, slide_id

    monkeypatch.setattr(FeatureBagDataset, "__getitem__", recording)
    base = _v0_ctx(task, ds, processed, pins)
    assert base.training_config.max_instances_train == 32  # smaller than some bags below
    dims = selector_dims(processed, (selector(CNN), selector(TRANSFORMER)), ids[0], EXT_A)
    v3_overrides = {**_v4_overrides(dims), "fusion": "concat"}
    for name, overrides in (("V3", v3_overrides), ("V4", _v4_overrides(dims))):
        current["variant"] = name
        ctx = _v4_ctx(base, processed, ids[0], model_overrides=overrides,
                      cfg_updates={"variant": name, "ablation": {"variant": name}})
        run_cv_unit(_spec(ids, tmp_path / name, model_id=f"{name}__r1f2", unit_dir=tmp_path / name / "unit"), ctx)

    common = set(seen["V3"]) & set(seen["V4"])
    assert {epoch for epoch, _ in common} >= {1}  # at least the first epoch of every training bag
    assert all(seen["V3"][key] == seen["V4"][key] for key in common)  # identical kept rows per (seed, epoch, bag)
    sizes = {len(seen["V4"][key]) // (4 * 16) for key in seen["V4"]}
    assert 32 in sizes and len(sizes) > 1  # the cap really subsampled some bags and spared the smaller ones


def test_variant_contexts_differ_only_in_overrides(tmp_path):
    task, ds, processed, ids, pins = _world(tmp_path)
    base = _v0_ctx(task, ds, processed, pins)
    v4 = _v4_ctx(base, processed, ids[0])
    changed = {
        f.name for f in dataclasses.fields(CVContext) if getattr(base, f.name) != getattr(v4, f.name)
    }
    assert changed == {"architecture", "selectors", "encoder_roles", "model_overrides", "cfg"}
    cfg_changed = {k for k in {*base.cfg, *v4.cfg} if base.cfg.get(k) != v4.cfg.get(k)}
    assert cfg_changed == {"variant", "ablation", "config_sha256"}
    assert v4.cfg["cv_provenance"] == base.cfg["cv_provenance"]  # the pre-registered provenance is inherited
    assert (v4.training_config, v4.task, v4.dataset, v4.test_ids, v4.extraction_ids) == (
        base.training_config, base.task, base.dataset, base.test_ids, base.extraction_ids
    )

    kwargs = {
        "architecture": "dual_path_abmil",
        "selectors": (selector(CNN), selector(TRANSFORMER)),
        "encoder_roles": ("cnn", "transformer"),
        "model_overrides": _v4_overrides((8, 8)),
        "cfg_updates": {"variant": "V4"},
    }
    for bad in (
        {"model_overrides": {**_v4_overrides((8, 8)), "in_dim": 16}},
        {"model_overrides": {**_v4_overrides((8, 8)), "num_classes": 2}},
        {"architecture": "mystery_net"},
        {"cfg_updates": {"variant": "V4", "cv_provenance": {}}},
        {"cfg_updates": {"test_ids": []}},
        {"encoder_roles": ("cnn",)},
        {"selectors": ()},
    ):
        with pytest.raises(ValueError):
            variant_context(base, **{**kwargs, **bad})
    unguarded = (
        dataclasses.replace(base, test_ids=frozenset()),
        dataclasses.replace(base, test_policy="evaluate"),
        dataclasses.replace(base, test_policy="lock"),
    )
    for ctx in unguarded:
        with pytest.raises(ValueError, match="locked"):
            variant_context(ctx, **kwargs)
