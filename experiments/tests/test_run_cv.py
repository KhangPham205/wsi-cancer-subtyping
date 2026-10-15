"""The Phase 7 cross-validation CLIs on SYNTHETIC site cohorts (07-08 starts this file; 07-13 and 07-17 append).

The synthetic cohort has 8 sites x 6 patients (3 LUAD + 3 LUSC, one slide each): 2 whole sites are the held-out
test and 6 sites are development, two per fold of a reduced 3-fold CV. Nothing here is a performance claim.
"""

from __future__ import annotations

import json

from site_cohort_fixtures import run_cv_world, run_freeze_cli
from wsi_ai.tasks.labels import patient_key
from wsi_ai.tasks.splits import assert_partitions_disjoint, load_cv_split


def test_freeze_split_disjoint_pins_extractions_refuses_overwrite(tmp_path):
    world = run_cv_world(tmp_path)
    out = world.out
    assert out.parent == tmp_path / "splits" / "synthetic_site_task"

    done = run_freeze_cli(world)
    assert done.returncode == 0, done.stderr
    summary = json.loads(done.stdout)
    assert summary["honesty_level"] == "SYNTHETIC-TESTED"
    assert summary["n_outer_folds"] == 6 and summary["n_repeats"] == 2  # reduced D-13 shape, SYNTHETIC-TESTED only

    # the file and its Phase 5 sidecar sit under the (test-isolated) splits dir
    sidecar = out.with_name("cv_split_v1.json.sha256")
    assert out.is_file() and sidecar.is_file()
    raw = out.read_bytes()
    assert b"created_at" not in raw and b"SYNPAT-" not in raw  # no timestamp, no raw patient id

    # train / inner_val / val / test are disjoint at patient AND site level in every outer fold
    dataset = world.dataset
    split = load_cv_split(out, dataset)
    assert len(split.folds) == 6
    by_id = dataset.by_slide_id()
    for fold in split.folds:
        assert_partitions_disjoint(
            {"train": fold.train, "inner_val": fold.inner_val, "val": fold.val, "test": split.test},
            dataset, check_sites=False,
        )
        assert_partitions_disjoint(
            {"train+inner_val": (*fold.train, *fold.inner_val), "val": fold.val, "test": split.test},
            dataset, check_sites=True,
        )
    assert {by_id[s].site_id for s in split.test} == {"T00", "T01"}
    assert list(split.test) == world.test_ids
    document = json.loads(raw)
    assert set(document["test"]["patient_keys"]) == {patient_key(world.task_id, by_id[s].patient_id) for s in world.test_ids}

    # every slide has the extraction pin of the registry (and the newer decoy caches are not what is pinned)
    pins = document["extra"]["extraction_ids"]
    registry_pins = {s["slide_id"]: s["extraction_id"] for s in world.registry["slides"]}
    assert set(pins) == set(world.ids) and pins == registry_pins == world.pins
    assert world.decoys and all(pins[sid] != decoy["extraction_id"] for sid, decoy in world.decoys.items())
    assert document["extra"]["cohort_extractions_sha256"] == world.registry_sha

    # the run manifest lies under the (test-isolated) runs dir; created_at lives there, not in the split file
    manifest_path = tmp_path / "tcga_nsclc_cv_split_v1" / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text())
    assert manifest["kind"] == "freeze_split" and manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["created_at"] and manifest["split"]["sha256"] == summary["split_sha256"]
    assert manifest["split"]["test_set_sha256"] == split.test_set_sha256
    assert manifest["provenance"]["cohort_extractions_sha256"] == world.registry_sha

    # a second write is refused (exit 3) and leaves the frozen file untouched
    again = run_freeze_cli(world)
    assert again.returncode == 3, again.stderr
    assert json.loads(again.stderr)["error"] == "split_exists"
    assert out.read_bytes() == raw
    assert run_freeze_cli(world, "--verify").returncode == 0
