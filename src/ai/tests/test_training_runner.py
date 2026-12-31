"""The training seam (``wsi_ai.training.runner``) on SYNTHETIC feature caches.

Passing these tests shows the seam trains, evaluates only the requested sets and writes a valid,
path-free 1.1 contract; it is NOT evidence of classification performance.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from wsi_ai.features.feature_store import (
    FEATURE_MANIFEST,
    FeatureCacheIdentity,
    FeatureCacheWriter,
)
from wsi_ai.imaging.patch_manifest import PatchManifest
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC, read_contract
from wsi_ai.slide_identity import compute_slide_id
from wsi_ai.tasks.labels import load_labeled_dataset
from wsi_ai.tasks.task_config import TaskConfig
from wsi_ai.training.bag_dataset import FeatureSelector
from wsi_ai.training.runner import (
    TrainingContext,
    run_training,
)
from wsi_ai.training.trainer import TrainingConfig

PATCH_CFG = {
    "output_width": 256, "output_height": 256, "resolution_mode": "native_level",
    "target_mpp_x": None, "target_mpp_y": None, "native_level": 0,
}
EXT_A = "ext_" + "a" * 16
EXT_B = "ext_" + "b" * 16
FP_A = "a" * 64
FP_B = "b" * 64
T_OLD = "2026-01-01T00:00:00Z"
T_NEW = "2026-02-01T00:00:00Z"
N_SLIDES = 30
TRAIN = slice(0, 20)
VAL = slice(20, 26)
TEST = slice(26, 30)


def _manifest(slide_id: str, n: int, extraction_id: str, fingerprint: str) -> PatchManifest:
    xs = np.arange(n, dtype=np.int64) * 256
    return PatchManifest(
        directory=Path("/nonexistent"),
        metadata={
            "slide_id": slide_id, "slide_version": "1:1:1", "extraction_id": extraction_id,
            "extraction_config": PATCH_CFG, "native_level": 0, "native_level_downsample": 1.0,
            "footprint": {"width": 256, "height": 256}, "coordinate_system": "level0_wsi_pixels",
            "patch_count": n,
        },
        patch_ids=[f"p{i:06d}" for i in range(n)],
        x_level0=xs, y_level0=np.zeros(n, np.int64),
        width_level0=np.full(n, 256, np.int64), height_level0=np.full(n, 256, np.int64),
        output_width=256, output_height=256, tissue_fraction=np.ones(n, np.float32),
        _fingerprint=fingerprint,
    )


def write_cache(processed: Path, slide_id: str, label: int, rng, *, encoder_id: str, dim: int, n: int,
                extraction_id: str = EXT_A, fingerprint: str = FP_A, created_at: str = T_OLD) -> str:
    manifest = _manifest(slide_id, n, extraction_id, fingerprint)
    identity = FeatureCacheIdentity.build(
        manifest, encoder_id=encoder_id, encoder_version="0.0.1",
        encoder_weights_sha256=f"weights-{encoder_id}", preprocessing_fingerprint=f"fp-{encoder_id}",
    )
    emb = rng.normal(size=(n, dim)).astype(np.float32)
    emb[: max(1, n // 5), label] += 3.0  # learnable class signal
    with FeatureCacheWriter(processed, identity, manifest, dim, {"encoder_id": encoder_id}) as w:
        w.write_batch(np.arange(n), emb)
        entry = w.commit({"note": "synthetic"})
    path = entry.directory / FEATURE_MANIFEST
    data = json.loads(path.read_text())
    data["created_at"] = created_at
    path.write_text(json.dumps(data, indent=2))
    return entry.feature_id


def selector(encoder_id: str) -> FeatureSelector:
    return FeatureSelector(
        encoder_id=encoder_id,
        encoder_weights_sha256=f"weights-{encoder_id}",
        preprocessing_fingerprint=f"fp-{encoder_id}",
        patch_signature=PATCH_CFG,
    )


def build_world(tmp_path: Path, encoders=(("enc_a", 16),), task: TaskConfig | None = None):
    """30 patients/slides alternating labels; one cache per (slide, encoder) of extraction A."""
    rng = np.random.default_rng(0)
    task = task or TaskConfig(task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1})
    processed = tmp_path / "processed"
    rows = ["slide_id,slide_ref,patient_id,class_label"]
    ids: list[str] = []
    for i in range(N_SLIDES):
        ref = f"synthetic/s{i}.tif"
        sid = compute_slide_id(ref)
        ids.append(sid)
        rows.append(f"{sid},{ref},P{i},{task.class_names[i % 2]}")
        n = int(rng.integers(20, 40))
        for enc, dim in encoders:
            write_cache(processed, sid, i % 2, rng, encoder_id=enc, dim=dim, n=n)
    csv = tmp_path / "labels.csv"
    csv.write_text("\n".join(rows) + "\n")
    return task, load_labeled_dataset(csv, task), processed, ids


def quick_cfg(**kw) -> TrainingConfig:
    base = dict(seed=3, epochs=4, learning_rate=1e-3, early_stopping_patience=3, device="cpu",
                max_instances_train=32)
    base.update(kw)
    return TrainingConfig(**base)


def make_ctx(task, dataset, processed, selectors, **kw) -> TrainingContext:
    kw.setdefault("training_config", quick_cfg())
    kw.setdefault("provenance", PROVENANCE_SYNTHETIC)
    kw.setdefault("model_overrides", {"hidden_dim": 8, "attention_dim": 4})
    return TrainingContext(task=task, dataset=dataset, processed_dir=processed, selectors=tuple(selectors), **kw)


# --------------------------------------------------------------------------- #
# Tracer: one run through the seam end to end
# --------------------------------------------------------------------------- #
def test_run_training_single_part_contract_11(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    out = run_training(
        ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"train": ids[TRAIN], "val": ids[VAL]},
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None,
    )
    c = out.contract
    assert c.format_version == "1.1"
    assert c.encoders[0]["role"] == "primary" and len(c.encoders) == 1
    assert c.validate() == []
    assert (out.checkpoint_dir / "checkpoint.json").is_file() and (out.checkpoint_dir / "model_weights.pt").is_file()
    assert out.checkpoint_dir == tmp_path / "run" / "checkpoint" / "seam_model"
    assert read_contract(out.checkpoint_dir).model_id == "seam_model"
    # only the requested sets were evaluated; the held-out set was never touched
    assert set(out.predictions) == {"train", "val"} and set(out.metrics) == {"train", "val"}
    evaluated = {p["slide_id"] for preds in out.predictions.values() for p in preds}
    assert evaluated.isdisjoint(ids[TEST])
    assert "test_metrics" not in c.training
    assert not out.model.training
    assert next(out.model.parameters()).device.type == "cpu"
    times = sorted(r["epoch_seconds"] for r in out.history)
    mid = len(times) // 2
    expected = times[mid] if len(times) % 2 else (times[mid - 1] + times[mid]) / 2
    assert out.epoch_seconds == pytest.approx(expected)
    assert out.report["class_weights_note"] == "val loss uses the training-fold class weights"
    assert c.model_config == {"in_dim": 16, "num_classes": 2, "hidden_dim": 8, "attention_dim": 4}


def test_transmil_training_uses_grid_coords_and_saves_contract_12(tmp_path):
    """A synthetic train/validation run exercises the real T1 coordinate path."""
    task, ds, processed, ids = build_world(tmp_path)
    for sid in [*ids[:4], *ids[20:24]]:
        source = processed / sid / EXT_A / "patch_manifest.json"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(json.dumps({"stride": {"x": 256, "y": 256}}))
    ctx = make_ctx(
        task, ds, processed, [selector("enc_a")], architecture="context_mil",
        training_config=quick_cfg(epochs=1, max_instances_train=16),
        model_overrides={
            "hidden_dim": 8, "attention_dim": 4, "dropout": 0.25,
            "mixer": "transmil", "mixer_config": {"tile_size": 8},
        },
    )
    out = run_training(
        ctx, train_ids=ids[:4], val_ids=ids[20:24], eval_sets={"val": ids[20:24]},
        out_dir=tmp_path / "t1", model_id="synthetic_t1", log=lambda s: None,
    )
    contract = read_contract(out.checkpoint_dir)
    assert contract.validate() == []
    assert contract.format_version == "1.2"
    assert contract.model_config["mixer"] == "transmil"
    assert contract.model_config["max_full_bag"] == 32768
    assert contract.requires_coords and contract.coord_unit == "grid"
    assert contract.ordering == "row_major_grid"
    assert contract.supports_exact_contribution and contract.permutation_invariant
    assert len(out.predictions["val"]) == 4


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def test_public_task_block_no_paths(tmp_path):
    task = TaskConfig(
        task_id="synthetic_task", task_name="Synthetic", label_mapping={"neg": 0, "pos": 1},
        dataset_manifest=Path("/abs/dir/labels.csv"), extra={"label_csv": "/abs/x.csv"},
    )
    task, ds, processed, ids = build_world(tmp_path, task=task)
    out = run_training(
        make_ctx(task, ds, processed, [selector("enc_a")]),
        train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={"val": ids[VAL]},
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None,
    )
    assert out.contract.task["dataset_manifest"] == "labels.csv"
    assert out.contract.task["extra"]["label_csv"] == "x.csv"
    saved = json.loads((out.checkpoint_dir / "checkpoint.json").read_text())
    assert [s for s in _strings(saved) if s.startswith("/") or "\\" in s] == []


# --------------------------------------------------------------------------- #
# Task 2: two-part bags, pins, overrides, consumer shapes (XR-03)
# --------------------------------------------------------------------------- #
TWO_ENC = (("enc_a", 16), ("enc_b", 8))


def _run(ctx, ids, tmp_path, *, eval_sets=None, **kw):
    return run_training(
        ctx, train_ids=ids[TRAIN], val_ids=ids[VAL],
        eval_sets=eval_sets if eval_sets is not None else {"val": ids[VAL]},
        out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None, **kw,
    )


def test_two_part_bag_training_with_plateau_and_val_loss_stop(tmp_path):
    task, ds, processed, ids = build_world(tmp_path, encoders=TWO_ENC)
    cfg = quick_cfg(
        selection_metric="val_loss", epochs=12, early_stopping_patience=3,
        lr_scheduler={"type": "reduce_on_plateau", "factor": 0.5, "patience": 1, "min_lr": 1e-6},
    )
    ctx = make_ctx(task, ds, processed, [selector("enc_a"), selector("enc_b")], training_config=cfg)
    out = _run(ctx, ids, tmp_path)
    c = out.contract
    assert [e["role"] for e in c.encoders] == ["part0", "part1"]
    assert [e["encoder_id"] for e in c.encoders] == ["enc_a", "enc_b"]
    assert c.embedding_dim == 24 and c.model_config["in_dim"] == 24
    assert c.training["selection_metric"] == "val_loss" == out.report["selection_metric"]
    assert all("lr" in r for r in out.history)
    assert c.validate() == []


def test_seed_and_lr_override(tmp_path):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    out = _run(ctx, ids, tmp_path, seed=7, learning_rate=3e-4)
    assert out.contract.training["config"]["seed"] == 7
    assert out.contract.training["config"]["learning_rate"] == 3e-4
    assert out.history[0]["lr"] == 3e-4
    assert ctx.training_config.seed == 3  # the context is not mutated


def test_training_meta_cv_merged_and_validated(tmp_path):
    from wsi_ai.models.checkpoint import CheckpointError

    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    cv = {"cv_split_sha256": "a" * 64, "repeat": 0, "fold": 1}
    out = _run(ctx, ids, tmp_path, training_meta={"cv": cv})
    assert out.contract.training["cv"] == cv
    assert json.loads((out.checkpoint_dir / "checkpoint.json").read_text())["training"]["cv"] == cv

    bad = tmp_path / "bad"
    with pytest.raises(CheckpointError, match="cv_split_sha256"):
        run_training(
            ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={}, out_dir=bad, model_id="seam_model",
            training_meta={"cv": {"cv_split_sha256": "nothex"}}, log=lambda s: None,
        )
    assert not (bad / "checkpoint").exists()


@pytest.mark.parametrize(
    "layout",
    [
        "val_name_with_other_ids",    # CR-02: eval_sets["val"] replaced the selection set
        "train_name_with_other_ids",  # CR-02: eval_sets["train"] replaced the training set
        "train_val_overlap",
        "eval_overlaps_train",
    ],
)
def test_run_training_refuses_leaky_set_layouts(tmp_path, layout):
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    train, val, test = list(ids[TRAIN]), list(ids[VAL]), list(ids[TEST])
    kwargs = {
        "val_name_with_other_ids": {"train_ids": train, "val_ids": val, "eval_sets": {"val": test}},
        "train_name_with_other_ids": {"train_ids": train, "val_ids": val, "eval_sets": {"train": val}},
        "train_val_overlap": {"train_ids": train, "val_ids": val + train[:1], "eval_sets": {}},
        "eval_overlaps_train": {"train_ids": train, "val_ids": val, "eval_sets": {"outer": test + train[:2]}},
    }[layout]
    with pytest.raises(ValueError) as ei:
        run_training(ctx, out_dir=tmp_path / "run", model_id="seam_model", log=lambda s: None, **kwargs)
    assert not any(sid in str(ei.value) for sid in ids)
    assert not (tmp_path / "run").exists()


def test_run_training_accepts_named_copies_and_disjoint_eval_sets(tmp_path):
    # Phase 7 shape: inner_val is a copy of val_ids, outer_val is disjoint from both.
    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_a")])
    out = _run(ctx, ids, tmp_path, eval_sets={"train": ids[TRAIN], "inner_val": ids[VAL], "outer_val": ids[TEST]})
    assert set(out.report["metrics"]) >= {"train", "inner_val", "outer_val"}


def test_missing_features_message_kept(tmp_path):
    from wsi_ai.training.runner import MissingFeaturesError

    task, ds, processed, ids = build_world(tmp_path)
    ctx = make_ctx(task, ds, processed, [selector("enc_missing")])
    with pytest.raises(MissingFeaturesError) as ei:
        _run(ctx, ids, tmp_path)
    msg = str(ei.value)
    assert "no compatible feature cache" in msg
    assert msg.startswith(f"{ei.value.n_missing} slide(s)")
    assert ei.value.n_missing == len(ids[TRAIN]) + len(ids[VAL])
    assert not any(sid in msg for sid in ids)
    assert str(tmp_path) not in msg


def test_missing_features_skip_warns_and_continues(tmp_path):
    import shutil

    task, ds, processed, ids = build_world(tmp_path)
    victim = ids[0]
    shutil.rmtree(processed / victim)
    logs: list[str] = []
    ctx = make_ctx(task, ds, processed, [selector("enc_a")], missing_features="skip")
    out = run_training(
        ctx, train_ids=ids[TRAIN], val_ids=ids[VAL], eval_sets={}, out_dir=tmp_path / "run",
        model_id="seam_model", log=logs.append,
    )
    assert any("WARNING" in line and "1 slide(s)" in line for line in logs)
    assert victim not in out.report["feature_selection"]["feature_ids"]


def test_mixed_identities_raise_feature_identity_error(tmp_path):
    import shutil

    from wsi_ai.training.runner import FeatureIdentityError

    task, ds, processed, ids = build_world(tmp_path)
    rng = np.random.default_rng(1)
    shutil.rmtree(processed / ids[1])
    manifest = _manifest(ids[1], 25, EXT_A, FP_A)
    identity = FeatureCacheIdentity.build(
        manifest, encoder_id="enc_a", encoder_version="0.0.1",
        encoder_weights_sha256="OTHER-weights", preprocessing_fingerprint="fp-enc_a",
    )
    with FeatureCacheWriter(processed, identity, manifest, 16, {"encoder_id": "enc_a"}) as w:
        w.write_batch(np.arange(25), rng.normal(size=(25, 16)).astype(np.float32))
        w.commit({"note": "synthetic"})
    loose = FeatureSelector(encoder_id="enc_a", patch_signature=PATCH_CFG)  # no weights pin
    ctx = make_ctx(task, ds, processed, [loose])
    with pytest.raises(FeatureIdentityError, match="mix encoders"):
        _run(ctx, ids, tmp_path)


def test_consumer_context_subclass_runs_through_run_training(tmp_path):
    import dataclasses
    from collections.abc import Mapping
    from dataclasses import dataclass, field

    import torch
    from wsi_ai.features.feature_store import list_feature_caches
    from wsi_ai.training.bag_dataset import resolve_bags
    from wsi_ai.training.runner import MissingFeaturesError

    @dataclass(frozen=True)
    class _CVLike(TrainingContext):
        cfg: Mapping = field(default_factory=dict)
        test_ids: tuple = ()
        test_policy: str = "locked"
        lease: object = None

        @property
        def model_config(self):
            return self.model_overrides

    task, ds, processed, ids = build_world(tmp_path)
    rng = np.random.default_rng(5)
    # a NEWER cache of another extraction exists for every slide; the pin must ignore it
    for i, sid in enumerate(ids):
        write_cache(processed, sid, i % 2, rng, encoder_id="enc_a", dim=16, n=22,
                    extraction_id=EXT_B, fingerprint=FP_B, created_at=T_NEW)
    pins = {sid: EXT_A for sid in ids}
    ctx = _CVLike(
        task=task, dataset=ds, processed_dir=processed, selectors=(selector("enc_a"),),
        training_config=quick_cfg(), provenance=PROVENANCE_SYNTHETIC,
        model_overrides={"hidden_dim": 12, "attention_dim": 6}, extraction_ids=pins,
        cfg={"k": 1}, test_ids=tuple(ids[TEST]), test_policy="locked",
    )
    assert ctx.model_config is ctx.model_overrides
    out = _run(ctx, ids, tmp_path, eval_sets={"train": ids[TRAIN], "val": ids[VAL]})
    c = out.contract
    assert c.model_config == {"in_dim": 16, "num_classes": 2, "hidden_dim": 12, "attention_dim": 6}
    assert out.model.instance_encoder[0].out_features == 12
    for p in out.predictions["val"]:  # logits consistent with probabilities
        soft = torch.softmax(torch.tensor(p["logits"]), dim=0).tolist()
        assert [p["probabilities"][n] for n in task.class_names] == pytest.approx(soft, abs=1e-5)
    assert all({"lr", "epoch_seconds", "load_seconds"} <= set(r) for r in out.history)
    ext_of = {}
    for sid in ids:
        for m in list_feature_caches(processed, sid):
            ext_of[m["feature_id"]] = m["identity"]["extraction_id"]
    used = out.report["feature_selection"]["feature_ids"]
    assert used and all(ext_of[f] == EXT_A for f in used.values())
    unpinned, _, _ = resolve_bags(processed, ds, ids[:1], [selector("enc_a")])
    assert ext_of[unpinned[0].feature_id] == EXT_B  # control: without the pin the newer cache wins
    assert set(out.predictions) == {"train", "val"}  # test_ids were never evaluated
    bad = dataclasses.replace(ctx, extraction_ids={**pins, ids[0]: "ext_" + "c" * 16})
    with pytest.raises(MissingFeaturesError, match="no compatible feature cache"):
        _run(bad, ids, tmp_path)


def test_variant_overrides_only(tmp_path, monkeypatch):
    from wsi_ai.models import checkpoint as ckpt
    from wsi_ai.models import factory

    monkeypatch.setitem(factory.ARCHITECTURES, "abmil_variant_test", factory.ARCHITECTURES["abmil"])
    factory.register_architecture("abmil_variant_test", "wsi_ai.models.abmil:ABMIL", "wsi_ai.models.abmil:ABMILConfig")
    monkeypatch.setattr(ckpt, "SUPPORTED_ARCHITECTURES", (*ckpt.SUPPORTED_ARCHITECTURES, "abmil_variant_test"))

    task, ds, processed, ids = build_world(tmp_path, encoders=TWO_ENC)
    base = make_ctx(task, ds, processed, [selector("enc_a")])
    variant = make_ctx(
        task, ds, processed, [selector("enc_a"), selector("enc_b")],
        architecture="abmil_variant_test", model_overrides={"hidden_dim": 16}, encoder_roles=("cnx", "swin"),
    )
    a = _run(base, ids, tmp_path / "a")
    b = _run(variant, ids, tmp_path / "b")
    assert a.contract.architecture == "abmil" and b.contract.architecture == "abmil_variant_test"
    assert [e["role"] for e in a.contract.encoders] == ["primary"]
    assert [e["role"] for e in b.contract.encoders] == ["cnx", "swin"]
    assert b.contract.model_config == {"in_dim": 24, "num_classes": 2, "hidden_dim": 16}
    assert a.contract.model_config != b.contract.model_config
    wrong = make_ctx(task, ds, processed, [selector("enc_a"), selector("enc_b")], encoder_roles=("only_one",))
    with pytest.raises(ValueError, match="encoder_roles"):
        _run(wrong, ids, tmp_path / "c")


def test_training_context_defaults_use_factory():
    import dataclasses

    fields = {f.name: f for f in dataclasses.fields(TrainingContext)}
    assert fields["model_overrides"].default is dataclasses.MISSING
    assert fields["model_overrides"].default_factory is not dataclasses.MISSING
    required = [
        n for n, f in fields.items()
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    ]
    assert required == ["task", "dataset", "processed_dir", "selectors", "training_config"]
    assert TrainingContext.__dataclass_params__.frozen


# --------------------------------------------------------------------------- #
# Task 3: paper-default recipe (D-29, R-11) and the committed CV template (XR-02)
# --------------------------------------------------------------------------- #
def test_paper_defaults_yaml_encodes_R11_and_requires_lr():
    from wsi_ai.runtime.paths import eval_protocol_path
    from wsi_ai.training.runner import load_training_defaults, merge_training_config
    from wsi_ai.training.trainer import TrainingConfigError

    path = eval_protocol_path().parent / "train_paper_defaults.yaml"
    d = load_training_defaults(path)
    assert d["schema"] == "train-defaults/1.0"
    assert d["required_overrides"] == ["learning_rate"]
    assert d["training"] == {
        "seed": 1337, "epochs": 100, "weight_decay": 5e-4,
        "lr_scheduler": {"type": "reduce_on_plateau", "factor": 0.5, "patience": 2, "min_lr": 1e-6},
        "selection_metric": "val_loss", "early_stopping_patience": 5,
        "class_weighting": "inverse_frequency", "max_instances_train": 8192,
        "grad_accum_bags": 1, "deterministic": True,
    }
    assert d["model"] == {"hidden_dim": 256, "attention_dim": 128, "dropout": 0.35, "gated": True}
    assert "device" not in d["training"] and "learning_rate" not in d["training"]

    with pytest.raises(TrainingConfigError, match="learning_rate"):
        merge_training_config(d, {"training": {}})
    training, model = merge_training_config(d, {"training": {"learning_rate": 1e-4, "device": "cpu"}})
    cfg = TrainingConfig(**training)
    assert cfg.learning_rate == 1e-4 and cfg.lr_scheduler.type == "reduce_on_plateau" and cfg.epochs == 100
    assert model == d["model"]
    with pytest.raises(TrainingConfigError, match="lr"):
        merge_training_config(d, {"training": {"learning_rate": 1e-4, "lr": 1e-3}})


def test_template_cv_block_equals_r41_configs():
    import yaml
    from wsi_ai.runtime.paths import eval_protocol_path
    from wsi_ai.tasks.splits import PATIENT_SENSITIVITY_CV_5X3, SITE_CV_5X3, CVConfig

    cv = yaml.safe_load(eval_protocol_path().read_text())["cv"]
    assert CVConfig.from_protocol_cv(cv) == SITE_CV_5X3
    assert CVConfig.from_protocol_cv(cv, sensitivity=True) == PATIENT_SENSITIVITY_CV_5X3
