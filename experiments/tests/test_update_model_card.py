"""The held-out model-card updater (16-23; EVV-03, D-33, D-34, R-29).

The run is a trained-provenance tmp run of the synthetic Phase 16 world (``heldout_world.make_trained_provenance`` is a
FIXTURE relabel, every number is a fixture and none is evidence of performance): one module-scoped run (preflight, freeze,
the one unlock with ``--confirm-unlock``, attention). Each test works on its own copy of the tmp registry and of the run
directory, set as ``WSI_MODELS_DIR`` and ``WSI_EXPERIMENTS_RUNS_DIR``, so one test never changes what another reads.
Nothing here touches the real ``data/eval_locks/``, ``experiments/runs/`` or the registered model cards of ``data/``
(``real_dirs_unchanged`` and ``guard_real_state`` prove it).
"""

from __future__ import annotations

import json
import shutil
from types import SimpleNamespace

import heldout_world as hw
import pytest
import test_evaluate_test as tev
import update_model_card
from test_heldout_report import point_world_env, quiet, stage
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.test_lock import access_count_line
from wsi_ai.models.model_card import load_model_card

#: A run directory name of the real shape (the block's ``test_run_id`` must match ``YYYYMMDD-HHMM_heldout_<8 hex>``).
RUN_NAME = "20261021-1200_heldout_0a1b2c3d"
CARD_FILE = "model_card.json"
CHECKPOINT_FILE = "checkpoint.json"


# ------------------------------------------------------------------------------------------------ helpers
@pytest.fixture(scope="module")
def trained_run(heldout_world_template, tmp_path_factory):
    """A trained-provenance (fixture-labelled) tmp run: access 1 and the attention checks of V0 and V4, no rerun."""
    world = hw.copy_heldout_world(heldout_world_template, tmp_path_factory.mktemp("card_trn") / "world")
    with pytest.MonkeyPatch.context() as mp, hw.guard_real_state(hw.real_checkout_root()):
        point_world_env(mp, world, repo=False)
        world.monkeypatch = mp
        hw.make_trained_provenance(world)
        plan = tev.prepare(world, **tev.NO_SEEDS)
        for name, extra in (("preflight", ()), ("freeze", ()), ("run", ("--confirm-unlock",)), ("attention", ())):
            stage(plan, RUN_NAME, name, *extra, fixture=False)
        yield SimpleNamespace(world=world, plan=plan, run=RUN_NAME)


@pytest.fixture
def env(trained_run, tmp_path, monkeypatch, real_dirs_unchanged):
    """A private registry and a private runs directory (copies of the module's), set as the CLI's directories."""
    world = trained_run.world
    point_world_env(monkeypatch, world)
    models, runs = tmp_path / "models", tmp_path / "runs"
    shutil.copytree(world.models_dir, models)
    runs.mkdir()
    run_dir = runs / RUN_NAME
    shutil.copytree(world.root / RUN_NAME, run_dir, ignore=shutil.ignore_patterns("*.h5", "predictions.jsonl", "aux"))
    monkeypatch.setenv("WSI_MODELS_DIR", str(models))
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(runs))
    return SimpleNamespace(world=world, models=models, runs=runs, run_dir=run_dir, run=RUN_NAME)


def model_id(env, variant: str) -> str:
    """The registered model id of ``variant`` (the frozen set names it; the registry holds a directory of that name)."""
    found = tev.model_id_of(env.world, variant)
    assert (env.models / found / CHECKPOINT_FILE).is_file(), variant
    return found


def update(env, model: str, *extra, run: str | None = None) -> tuple[int, str, str]:
    return quiet(update_model_card.main, ["--run-dir", run or env.run, "--model-id", model, *extra])


def card_of(env, model: str) -> dict:
    return hw.read_json(env.models / model / CARD_FILE)


def weights_sha(env, model: str) -> str:
    return hw.read_json(env.models / model / CHECKPOINT_FILE)["weights_sha256"]


def shas(env, model: str) -> tuple[str, str]:
    """``(checkpoint.json sha256, weights sha256 of the weights file)`` read from disk."""
    directory = env.models / model
    contract = hw.read_json(directory / CHECKPOINT_FILE)
    return hw.sha256_of(directory / CHECKPOINT_FILE), hw.sha256_of(directory / contract["weights_file"])


def stderr_json(text: str) -> dict:
    return json.loads(text.strip().splitlines()[-1])


def summary_of(out: str) -> dict:
    lines = out.strip().splitlines()
    return json.loads("\n".join(lines[:-1]))


# ------------------------------------------------------------------------------------------------ the tracer
def test_update_model_card_atomic_with_before_copy_and_full_sha_match(env):
    """Tracer: the deployed V4 card (1.1) gains the evaluated held-out block in one atomic, validated, weights-bound write:
    schema 1.2, access count 1 and the D-01 label, the before and after copies in the run, and neither checkpoint.json nor
    the weights file changed (so inference_id is unaffected)."""
    model = model_id(env, "V4")
    directory = env.models / model
    before_bytes = (directory / CARD_FILE).read_bytes()
    before_card = json.loads(before_bytes)
    assert before_card["schema"] == "model-card/1.1" and before_card["held_out_test"]["status"] == "not_yet_evaluated"
    shas_before = shas(env, model)

    code, out, err = update(env, model)
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1)
    summary = summary_of(out)
    assert summary["model_id"] == model and summary["member_id"] == "frozen:V4" and summary["dry_run"] is False
    assert summary["weights_sha256_prefix"] == weights_sha(env, model)[:12] and summary["schema"] == "model-card/1.2"

    card = card_of(env, model)
    held_out = card["held_out_test"]
    assert card["schema"] == "model-card/1.2" and held_out["status"] == "evaluated" and held_out["test_access_count"] == 1
    n_patients, n_institutions = held_out["n_patients"], held_out["n_institutions"]
    assert held_out["label"] == wording.held_out_label(n_patients, n_institutions, 1)
    assert held_out["label"].startswith(wording.HELD_OUT_LABEL_PREFIX) and held_out["rerun_count"] == 0
    assert held_out["test_run_id"] == RUN_NAME and held_out["member_id"] == "frozen:V4"
    assert held_out["member_weights_sha256_prefix"] == weights_sha(env, model)[:12]
    assert held_out["attention_checks"] is not None, "attention ran on V4's exact weights, so its summary is attached"
    assert load_model_card(directory) == card, "the card loads next to its checkpoint"
    assert card["model"]["weights_sha256"] == before_card["model"]["weights_sha256"]
    assert card["deployment"] == before_card["deployment"] and card["license_notice"] == before_card["license_notice"]

    copies = env.run_dir / update_model_card.CARDS_DIR
    assert (copies / f"{model}.before.json").read_bytes() == before_bytes
    assert (copies / f"{model}.after.json").read_bytes() == (directory / CARD_FILE).read_bytes()
    assert shas(env, model) == shas_before, "checkpoint.json and the weights keep their sha256"
    assert sorted(p.name for p in env.models.iterdir() if p.name.startswith(".")) == [], "no temporary directory is left"
    assert sorted(p.name for p in directory.iterdir() if "tmp" in p.name) == []
