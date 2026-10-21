"""The held-out model-card updater (16-23; EVV-03, D-33, D-34, R-29).

The run is a trained-provenance tmp run of the synthetic Phase 16 world (``heldout_world.make_trained_provenance`` is a
FIXTURE relabel, every number is a fixture and none is evidence of performance): one module-scoped run (preflight, freeze,
the one unlock with ``--confirm-unlock``, attention). Each test works on its own copy of the tmp registry and of the run
directory, set as ``WSI_MODELS_DIR`` and ``WSI_EXPERIMENTS_RUNS_DIR``, so one test never changes what another reads.
Nothing here touches the real ``data/eval_locks/``, ``experiments/runs/`` or the registered model cards of ``data/``
(``real_dirs_unchanged`` and ``guard_real_state`` prove it).
"""

from __future__ import annotations

import copy
import dataclasses
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import heldout_world as hw
import pytest
import test_evaluate_test as tev
from test_heldout_report import point_world_env, quiet, stage

# The V0-shaped trained card is built from the Phase 7 card tests' synthetic run pieces (one shared copy, no duplicates).
from test_model_card import (
    BIAS,
    CALIBRATION,
    CV,
    CV_MANIFEST,
    CV_SUMMARY,
    REFIT,
    REFIT_MANIFEST,
    TEMPERATURE,
    trained_task,
)
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.test_lock import access_count_line
from wsi_ai.models.checkpoint import PROVENANCE_TRAINED, read_contract
from wsi_ai.models.model_card import (
    build_model_card,
    load_model_card,
    validate_model_card,
)

import update_model_card

EXPERIMENTS = Path(__file__).resolve().parents[1]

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


# ------------------------------------------------------------------------------------------------ 16-23 task 2
def run_copy(env, name: str) -> str:
    """A fresh copy of the module's run as another direct child of the private runs directory."""
    shutil.copytree(env.world.root / RUN_NAME, env.runs / name, ignore=shutil.ignore_patterns("*.h5", "predictions.jsonl", "aux"))
    return name


def edit_json(path: Path, edit) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    edit(document)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def refused(env, model: str, code: int, reason: str, *extra, run: str | None = None) -> dict:
    """The tabled refusal: the exit status, the one-line stderr JSON and nothing written (card, copies, temporary directories)."""
    run = run or env.run
    card_path = env.models / model / CARD_FILE
    before = card_path.read_bytes() if card_path.is_file() else None
    shas_before = shas(env, model)
    got, out, err = update(env, model, *extra, run=run)
    assert got == code, (got, out, err)
    payload = stderr_json(err)
    assert payload["error"] == payload["reason"] == reason and payload["exit_code"] == code, payload
    assert (card_path.read_bytes() if card_path.is_file() else None) == before, "the registered card is unchanged"
    assert shas(env, model) == shas_before
    assert not (env.runs / run / update_model_card.CARDS_DIR).exists(), "no before or after copy is written"
    assert [p.name for p in env.models.iterdir() if p.name.startswith(".")] == [], "no temporary directory is left"
    return payload


def test_update_model_card_requires_shortcut_note_when_triggered(env):
    """A deployed held-out ROC-AUC above 0.95 (here: cv_vs_test.json says so) needs --shortcut-review-note: exit 8 and nothing
    written without it; with it the block's shortcut_review carries the note (D-21, D-34, T-16-78)."""
    model = model_id(env, "V4")

    def trigger(document):
        document["shortcut_review_required"] = True
        document["variants"]["V4"]["shortcut_review_required"] = True

    edit_json(env.run_dir / "test" / "cv_vs_test.json", trigger)
    refused(env, model, 8, "shortcut_review_note_required")
    refused(env, model, 8, "shortcut_review_note_required", "--shortcut-review-note", "   ")

    note = "reviewed: scanner and site tables and the strata of the run were read, no shortcut found"
    code, _out, err = update(env, model, "--shortcut-review-note", note)
    assert code == 0, err
    assert card_of(env, model)["held_out_test"]["shortcut_review"] == {"note": note}


def test_update_model_card_shortcut_trigger_is_the_value_above_the_threshold(env):
    """The gate does not rely on the flag alone: a deployed member whose own held-out ROC-AUC is above 0.95 needs the note
    even when cv_vs_test.json says nothing (a stale or edited flag cannot hide it)."""
    model = model_id(env, "V4")

    def raise_auc(document):
        document["members"]["frozen:V4"]["roc_auc"]["value"] = 0.97

    edit_json(env.run_dir / "test" / "metrics.json", raise_auc)
    refused(env, model, 8, "shortcut_review_note_required")


def test_update_model_card_invalid_card_exit_7(env, monkeypatch):
    """An apply that yields an invalid card (a block without its label) exits 7 model_card_invalid; model_card.json is
    byte-identical and no copy is written (T-16-77)."""
    model = model_id(env, "V4")
    real = update_model_card.apply_held_out_results

    def without_label(card, block):
        updated = real(card, block)
        del updated["held_out_test"]["label"]
        return updated

    monkeypatch.setattr(update_model_card, "apply_held_out_results", without_label)
    payload = refused(env, model, 7, "model_card_invalid")
    assert "label" in payload["message"]


def test_update_model_card_card_that_does_not_load_exit_7(env, monkeypatch):
    """The sibling temporary directory is the last gate: a card that validates in memory but does not load next to its
    checkpoint is refused with exit 7 and the registered file stays as it was."""
    model = model_id(env, "V4")
    monkeypatch.setattr(update_model_card, "load_model_card", lambda _directory: None)
    refused(env, model, 7, "model_card_invalid")


def swap_weights(env, model: str, *, record: bool) -> None:
    """Change the registered weights file; ``record`` also rewrites the hash in checkpoint.json and the card."""
    directory = env.models / model
    contract = hw.read_json(directory / CHECKPOINT_FILE)
    weights = directory / contract["weights_file"]
    weights.write_bytes(weights.read_bytes() + b"\0")
    if record:
        new = hw.sha256_of(weights)
        edit_json(directory / CHECKPOINT_FILE, lambda d: d.update(weights_sha256=new))
        edit_json(
            directory / CARD_FILE,
            lambda d: d["model"].update(weights_sha256=new, weights_sha256_prefix=new[:12]),
        )


def test_update_model_card_weights_mismatch_exit_3(env):
    """R-29: held-out numbers never go into a card whose weights are not a frozen member of the evaluated access set, and a
    weights file that does not hash to its record is refused; nothing is written (T-16-76)."""
    first, second = model_id(env, "V4"), model_id(env, "V3")
    swap_weights(env, first, record=True)  # consistent registry entry, but its weights were never evaluated
    payload = refused(env, first, 3, "frozen_set_mismatch")
    assert "not a frozen member" in payload["message"]

    swap_weights(env, second, record=False)  # the weights file no longer hashes to checkpoint.json
    payload = refused(env, second, 3, "frozen_set_mismatch")
    assert "does not hash" in payload["message"]

    # a card bound to other weights than its checkpoint is refused too
    third = model_id(env, "V2")
    edit_json(
        env.models / third / CARD_FILE,
        lambda d: d["model"].update(weights_sha256="0" * 64, weights_sha256_prefix="0" * 12),
    )
    payload = refused(env, third, 3, "frozen_set_mismatch")
    assert "other weights" in payload["message"]


def test_update_model_card_tampered_access_set_exit_3(env):
    """The access set must still be the subject the freeze recorded: a member added or changed afterwards is refused."""
    model = model_id(env, "V4")
    edit_json(env.run_dir / "test" / "test_access_set.json", lambda d: d["members"][0].update(role="frozen", variant_id="V9"))
    refused(env, model, 3, "frozen_set_mismatch")


def test_update_model_card_refuses_synthetic_run_and_unaccessed_run(env):
    """A SYNTHETIC-TESTED run is never written into a card (exit 2), in the manifest or in a result file; a run without a
    recorded access (no test/test_access.json, or a manifest count of 0) exits 4."""
    model = model_id(env, "V4")
    synthetic = run_copy(env, "syn-manifest")
    edit_json(env.runs / synthetic / "run_manifest.json", lambda d: d.update(honesty_level="SYNTHETIC-TESTED"))
    refused(env, model, 2, "synthetic_run_refused", run=synthetic)

    mixed = run_copy(env, "syn-metrics")
    edit_json(env.runs / mixed / "test" / "metrics.json", lambda d: d.update(honesty_level="SYNTHETIC-TESTED"))
    refused(env, model, 2, "synthetic_run_refused", run=mixed)

    unaccessed = run_copy(env, "no-record")
    (env.runs / unaccessed / "test" / "test_access.json").unlink()
    refused(env, model, 4, "no_recorded_access", run=unaccessed)

    zero = run_copy(env, "zero-count")
    edit_json(env.runs / zero / "run_manifest.json", lambda d: d.update(test_access_count=0))
    refused(env, model, 4, "no_recorded_access", run=zero)

    bare = env.runs / "bare-run"
    bare.mkdir()
    refused(env, model, 4, "no_recorded_access", run="bare-run")


def test_update_model_card_run_dir_and_model_id_are_confined(env, tmp_path):
    """--run-dir must be a direct child of the experiments runs dir (exit 2 run_dir_outside_runs) and --model-id a direct
    child of the registry (exit 2 config_invalid, T-16-80)."""
    model = model_id(env, "V4")
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    shutil.copytree(env.run_dir, outside / RUN_NAME)
    refused(env, model, 2, "run_dir_outside_runs", run=str(outside / RUN_NAME))
    refused(env, model, 2, "run_dir_outside_runs", run="no-such-run")
    for bad in ("../" + model, "does_not_exist_v1", ""):
        got, _out, err = update(env, bad)
        assert got == 2 and stderr_json(err)["reason"] == "config_invalid", (bad, err)


def install_v0_card(env) -> str:
    """Give the registered V0 of the tmp registry a trained ``model-card/1.0`` card in the real V0 shape (no run levels).

    The world's V0 is a synthetic fold checkpoint: its contract gets a refit and a calibration block (the weights file is not
    touched, so its sha256 is the one the access set froze) and the card comes from ``build_model_card`` with the Phase 7
    synthetic pieces. FIXTURE ONLY.
    """
    model = env.world.v0_model_id
    directory = env.models / model
    contract = read_contract(directory)
    trained = dataclasses.replace(
        contract, training={"cv": copy.deepcopy(CV), "refit": dict(REFIT)}, calibration=copy.deepcopy(CALIBRATION),
        provenance=PROVENANCE_TRAINED,
    )
    (directory / CHECKPOINT_FILE).write_text(json.dumps(trained.to_dict()), encoding="utf-8")
    card = build_model_card(
        trained, cv_summary=CV_SUMMARY, calibration=TEMPERATURE, bias=BIAS, cv_manifest=CV_MANIFEST,
        refit_manifest=REFIT_MANIFEST, task=trained_task(), contract_sha256=hw.sha256_of(directory / CHECKPOINT_FILE),
    )
    del card["provenance"]["run_honesty_levels"]  # the Phase 7 V0 card predates the run levels
    assert card["schema"] == "model-card/1.0" and validate_model_card(card, contract=trained) == []
    (directory / CARD_FILE).write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
    assert load_model_card(directory) == card
    return model


def test_update_model_card_v0_and_v4_reach_1_2_and_load(env):
    """A V0-shaped model-card/1.0 card and the V4-shaped 1.1 card both become 1.2, evaluated, load next to their checkpoints
    and read as evaluated through the backend projection (RESEARCH Q6, D-35)."""
    from app.services.analysis_service import _card_public_fields

    v0, v4 = install_v0_card(env), model_id(env, "V4")
    for model, schema, variant in ((v0, "model-card/1.0", "V0"), (v4, "model-card/1.1", "V4")):
        assert card_of(env, model)["schema"] == schema
        shas_before = shas(env, model)
        code, out, err = update(env, model)
        assert code == 0, err
        assert out.strip().splitlines()[-1] == access_count_line(1)
        card = card_of(env, model)
        held_out = card["held_out_test"]
        assert card["schema"] == "model-card/1.2" and held_out["status"] == "evaluated"
        assert held_out["member_id"] == f"frozen:{variant}" and held_out["attention_checks"] is not None
        assert load_model_card(env.models / model) == card
        assert shas(env, model) == shas_before
        assert wording.HELD_OUT_LABEL_PREFIX in held_out["label"] and held_out["label"] == _card_public_fields(card)["held_out_roc_auc"]["label"]
        fields = _card_public_fields(load_model_card(env.models / model))
        assert fields["held_out_test_status"] == "evaluated" and fields["held_out_test_access_count"] == 1
        assert fields["held_out_rerun_count"] == 0 and fields["held_out_roc_auc"]["n_patients"] == held_out["n_patients"]
    v0_card = card_of(env, v0)
    assert "fusion" not in v0_card["model"], "a 1.0-shaped V0 card keeps its shape and moves to 1.2 only by the block"
    assert card_of(env, v4)["deployment"]["status"] == "deployed"


def test_update_model_card_attention_null_for_members_without_checks(env):
    """A member the attention checks did not cover (V1) gets attention_checks null with its reason; the rest of the block is
    complete and the card loads."""
    model = model_id(env, "V1")
    code, _out, err = update(env, model)
    assert code == 0, err
    held_out = card_of(env, model)["held_out_test"]
    assert held_out["attention_checks"] is None
    assert "V1" in held_out["attention_checks_reason"] and held_out["member_id"] == "frozen:V1"
    assert held_out["metrics"]["roc_auc"]["value"] is not None and load_model_card(env.models / model) is not None


def test_update_model_card_names_the_randomisation_level_and_adds_attention_uv(env):
    """The V4 and V0 cards name the randomisation stage and level of randomisation_median_rho and carry the attention_uv rho
    (D-23 levels; gap truth 8 a and b). Every value is copied from attention_checks.json; nothing is rounded or recomputed."""
    attention = hw.read_json(env.run_dir / "test" / "attention_checks.json")
    v0, v4 = install_v0_card(env), model_id(env, "V4")
    for model, variant in ((v0, "V0"), (v4, "V4")):
        code, _out, err = update(env, model)
        assert code == 0, err
        checks = card_of(env, model)["held_out_test"]["attention_checks"]
        assert load_model_card(env.models / model) is not None
        assert checks["randomisation_stage"] == "instance_encoder" and checks["randomisation_level"] == "encoder_and_head"
        assert checks["attention_uv_level"] == "attention_head"
        by_variant = attention["randomisation"]["by_variant"][variant]
        stages = {s["stage"]: s for s in by_variant["stages"]}
        uv, flagged = stages["attention_uv"], stages[by_variant["flag"]["stage"]]
        assert checks["attention_uv_median_rho"] == {"value": uv["median"], "ci95": uv["ci95"], "reason": uv.get("reason")}
        assert checks["randomisation_median_rho"]["value"] == flagged["median"]
        assert checks["randomisation_median_rho"]["ci95"] == flagged["ci95"]
        assert "attention_head" in checks["caveat"] and "encoder_and_head" in checks["caveat"]

    v1 = model_id(env, "V1")
    code, _out, err = update(env, v1)
    assert code == 0, err
    held_out = card_of(env, v1)["held_out_test"]
    assert held_out["attention_checks"] is None and "V1" in held_out["attention_checks_reason"]

    # No attention_uv stage entry: the leaf is null with a reason, never 0.
    missing = run_copy(env, "missing_uv")

    def drop_uv(document):
        stages = document["randomisation"]["by_variant"]["V4"]["stages"]
        document["randomisation"]["by_variant"]["V4"]["stages"] = [s for s in stages if s["stage"] != "attention_uv"]

    edit_json(env.runs / missing / "test" / "attention_checks.json", drop_uv)
    code, _out, err = update(env, v4, run=missing)
    assert code == 0, err
    leaf = card_of(env, v4)["held_out_test"]["attention_checks"]["attention_uv_median_rho"]
    assert leaf["value"] is None and leaf["ci95"] is None and leaf["reason"]


def test_update_model_card_refuses_levels_outside_the_preregistration(env):
    """A run whose randomisation levels or flag stage differ from the pre-registered ones exits 7 and writes nothing."""
    model = model_id(env, "V4")
    bad_levels = run_copy(env, "bad_levels")
    edit_json(env.runs / bad_levels / "test" / "attention_checks.json",
              lambda d: d["randomisation"]["levels"].update(attention_head="instance_encoder"))
    refused(env, model, 7, "model_card_invalid", run=bad_levels)
    bad_flag = run_copy(env, "bad_flag")
    edit_json(env.runs / bad_flag / "test" / "attention_checks.json",
              lambda d: d["randomisation"]["by_variant"]["V4"]["flag"].update(stage="attention_uv"))
    refused(env, model, 7, "model_card_invalid", run=bad_flag)


def test_update_model_card_attention_of_other_weights_is_not_attached(env):
    """The attention summary is attached only when the checks ran on this member's exact weights: if the file says they ran
    on another member, the card carries null and the reason (R-29)."""
    model = model_id(env, "V4")

    def other_member(document):
        document["randomisation"]["by_variant"]["V4"]["member_id"] = "frozen:V0"

    edit_json(env.run_dir / "test" / "attention_checks.json", other_member)
    code, _out, err = update(env, model)
    assert code == 0, err
    held_out = card_of(env, model)["held_out_test"]
    assert held_out["attention_checks"] is None and held_out["attention_checks_reason"] == "attention checks ran on another weights file"


def test_update_model_card_dry_run_writes_nothing(env):
    """--dry-run prints the card that would be written and creates nothing: the card, the copies and the temporary
    directories are as before, and a real run then writes exactly the printed card."""
    model = model_id(env, "V4")
    directory = env.models / model
    before = (directory / CARD_FILE).read_bytes()
    listing = sorted(p.name for p in env.models.iterdir())
    code, out, err = update(env, model, "--dry-run")
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1)
    printed = summary_of(out)
    assert printed["dry_run"] is True and printed["card"]["schema"] == "model-card/1.2"
    assert printed["card"]["held_out_test"]["status"] == "evaluated"
    assert validate_model_card(printed["card"], contract=read_contract(directory)) == []
    assert (directory / CARD_FILE).read_bytes() == before
    assert not (env.run_dir / update_model_card.CARDS_DIR).exists()
    assert sorted(p.name for p in env.models.iterdir()) == listing

    code, _out, err = update(env, model)
    assert code == 0, err
    assert card_of(env, model) == printed["card"]


def test_update_model_card_rerun_update_keeps_the_first_before_copy(env):
    """A second update in the same run (a rerun lands later) keeps the before copy of the card as it was before the first
    update, and the card says what the access count and rerun count of the latest files are."""
    model = model_id(env, "V4")
    original = (env.models / model / CARD_FILE).read_bytes()
    assert update(env, model)[0] == 0
    assert update(env, model)[0] == 0, "applying the same block again is allowed"
    copies = env.run_dir / update_model_card.CARDS_DIR
    assert (copies / f"{model}.before.json").read_bytes() == original
    assert (copies / f"{model}.after.json").read_bytes() == (env.models / model / CARD_FILE).read_bytes()


def plant_second_access(env, tmp_path, monkeypatch) -> None:
    """A counted second access of the same test (another frozen subject, with a reason) in a PRIVATE copy of the world's lock
    directory, so the module's lock keeps its one access for the other tests."""
    from wsi_ai.evaluation.test_lock import TestLock

    private = tmp_path / "locks"
    shutil.copytree(env.world.locks_dir, private)
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(private))
    lock = TestLock.from_cv_split_dict(tev.split_doc(env.world))
    lock.acquire(
        {"checkpoint_sha256s": ["2" * 64]}, subject_kind="heldout_access_set", run_id="other-run",
        honesty_level="TRAINED-ON-REAL", new_access=True, reason="a different frozen model set",
    )
    assert lock.access_count() == 2


def test_update_model_card_takes_the_access_count_from_the_lock(env, tmp_path, monkeypatch):
    """WR-01: the manifest of this run still says 1 after a counted second access in another run directory; the card says
    what the LOCK says (the larger of the two), never fewer accesses than the lock holds."""
    model = model_id(env, "V4")
    assert hw.read_json(env.run_dir / "run_manifest.json")["test_access_count"] == 1
    plant_second_access(env, tmp_path, monkeypatch)
    code, out, err = update(env, model)
    assert code == 0, err
    held_out = card_of(env, model)["held_out_test"]
    assert held_out["test_access_count"] == 2 and "test accessed 2 time(s)" in held_out["label"]
    assert out.strip().splitlines()[-1] == access_count_line(2)


def test_update_model_card_never_replaces_a_later_evaluation(env):
    """WR-01: a card that already records a higher access count, or a later ``evaluated_at``, is refused (exit 7) and left as
    it was; the same evaluation applied again is still allowed."""
    model = model_id(env, "V4")
    assert update(env, model)[0] == 0
    assert update(env, model)[0] == 0
    card_path = env.models / model / CARD_FILE
    for key, value in (("test_access_count", 2), ("evaluated_at", "2999-01-01T00:00:00Z")):
        pristine = card_path.read_bytes()
        edit_json(card_path, lambda d: d["held_out_test"].update({key: value}))
        edited = card_path.read_bytes()
        code, _out, err = update(env, model)
        payload = stderr_json(err)
        assert code == 7 and payload["reason"] == "model_card_invalid" and "later evaluation" in payload["message"], err
        assert card_path.read_bytes() == edited
        card_path.write_bytes(pristine)
    assert update(env, model)[0] == 0


def test_update_model_card_is_torch_free():
    """Importing update_model_card leaves torch out of sys.modules (the CLI must not import cv_common or analyze_cv)."""
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(EXPERIMENTS)!r})\n"
        "import update_model_card\n"
        "assert update_model_card.REASON_EXIT['model_card_invalid'] == 7\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in ('torch', 'cv_common', 'analyze_cv', 'h5py', 'timm'))\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
