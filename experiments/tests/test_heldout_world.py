"""The synthetic Phase 16 held-out world (16-08): its shape, its isolation and the guard that protects the real state.

Everything is SYNTHETIC and lives under tmp; nothing here is a performance claim.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import yaml
from site_cohort_fixtures import ABLATION_VARIANTS

import heldout_world as hw
from wsi_ai.models.checkpoint import read_contract
from wsi_ai.models.model_card import load_model_card

SCHEMA_V0 = "model-card/1.0"
SCHEMA_DUAL_PATH = "model-card/1.1"


def inside(path: Path, root: Path) -> bool:
    return Path(path).resolve() == root.resolve() or root.resolve() in Path(path).resolve().parents


def test_heldout_world_is_phase9_shaped(heldout_world, tmp_path):
    """The world is the Phase 9 chain with V4 deployed, six registered members with cards, fold checkpoints, test caches."""
    world = heldout_world
    frozen = hw.read_json(world.frozen_set_path)
    assert frozen["schema"] == "refit-set/1.0" and frozen["frozen"] is True
    assert frozen["deployed_variant"] == "V4" and frozen["deployed_model_id"] == ABLATION_VARIANTS["V4"]["refit_model_id"]
    assert list(frozen["variants"]) == ["V0", "V1", "V2", "V3", "V4", "V5"]
    assert (world.frozen_set_path.parent / "frozen_set.json.sha256").is_file()

    # six registered members, each with a valid card: V0 at model-card/1.0, V1-V5 at model-card/1.1
    for variant, member in frozen["variants"].items():
        entry = world.models_dir / member["model_id"]
        card = load_model_card(entry)
        assert card is not None, variant
        assert card["schema"] == (SCHEMA_V0 if variant == "V0" else SCHEMA_DUAL_PATH), variant
        assert read_contract(entry).weights_sha256 == member["weights_sha256"]
    assert hw.read_json(world.models_dir / frozen["deployed_model_id"] / "model_card.json")["deployment"]["variant_id"] == "V4"

    # fold checkpoints: repeats x folds for V0 and V4, from the split config
    assert (world.n_folds, world.n_repeats) == (3, 2)
    for variant in ("V0", "V4"):
        units = sorted((world.ablation_run_dir / "variants" / variant / "cv").glob("fold_*_rep_*/checkpoint/*/checkpoint.json"))
        assert len(units) == world.n_repeats * world.n_folds, variant

    # Phase 9 statistics
    for name in ("comparisons.json", "table5.json"):
        assert (world.ablation_run_dir / "stats" / name).is_file(), name

    # test-partition caches for every encoder, one slide per patient
    test_samples = [s for s in world.dataset.samples if s.split == "test"]
    assert test_samples and sorted(s.slide_id for s in test_samples) == world.test_ids
    assert len({s.patient_id for s in test_samples}) == len(test_samples)  # n_patients == n_slides in the test partition
    for encoder, _ in world.encoders:
        features = world.features_by_encoder[encoder]
        for sample in test_samples:
            cache = world.processed_dir / sample.slide_id
            assert cache.is_dir() and any(cache.rglob("*")), (encoder, "cache dir missing")
            assert features[sample.slide_id], encoder

    # the QC CSV carries the four strata columns for every slide
    with world.qc_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert {"site_id", "scanner_id", "mag_class", "compression"} <= set(rows[0])
    assert sorted(r["slide_id"] for r in rows) == sorted(s.slide_id for s in world.dataset.samples)
    assert all(r[c] for r in rows for c in ("site_id", "scanner_id", "mag_class", "compression"))

    # R-40: every path of the copy is inside this test's tmp_path
    for name in hw._PATH_ATTRS:
        value = getattr(world, name, None)
        if isinstance(value, Path):
            assert inside(value, tmp_path), name
