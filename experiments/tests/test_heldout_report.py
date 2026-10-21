"""REPORT.md renderer and aggregates-only publisher of the held-out run (16-22; EVV-03, D-30..D-32, D-04, D-02).

The runs are the synthetic Phase 16 world of ``heldout_world.py`` (every number is a fixture, never performance): one
module-scoped SYNTHETIC-TESTED run (preflight, seed refits, freeze, the one run, attention) and one module-scoped
trained-provenance tmp run (a fixture relabel, see ``heldout_world.make_trained_provenance``) that also holds a rerun
and an attention rerun. Tests that change a file work on a copy of the run directory under the same tmp runs dir.
Nothing here touches the real ``data/eval_locks/``, ``experiments/runs/`` or ``docs/vision-heldout-report.md``; the
publish tests write under the tmp repository root only.
"""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace

import evaluate_test
import heldout_report
import heldout_world as hw
import pytest
import test_evaluate_test as tev
from test_ablation import point_env
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.test_lock import access_count_line

EXPERIMENTS = Path(__file__).resolve().parents[1]
REAL_PAPER_VALUES = EXPERIMENTS / "configs" / "paper_reference_values.yaml"
RERUN_REASON = "fix the report rendering of the rerun test"
SYN = "syn"
TRAINED_RUN = "trn"


# ------------------------------------------------------------------------------------------------ helpers
def quiet(main, argv) -> tuple[int, str, str]:
    """``main(argv)`` in-process with captured stdout and stderr (usable from module-scoped fixtures)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


def stage(plan, name: str, stage_name: str, *extra, fixture: bool = True) -> None:
    code, _out, err = quiet(evaluate_test.main, tev.stage_args(plan, stage_name, name, *extra, fixture=fixture))
    assert code == 0, f"{stage_name}: {err[-2000:]}"


def point_world_env(mp, world) -> None:
    """The ``WSI_*`` directories of a module-scoped world (the autouse isolation of each test resets them to ``tmp_path``)."""
    point_env(mp, world.root)
    mp.setenv("WSI_DATA_DIR", str(world.raw_dir))
    mp.setenv("WSI_REPO_ROOT", str(world.root))


def install_paper_values(world) -> None:
    """The real paper values file at the default path of the tmp repository (the CLI resolves it against ``repo_root()``)."""
    target = world.root / heldout_report.DEFAULT_PAPER_VALUES
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REAL_PAPER_VALUES, target)


@pytest.fixture(scope="module")
def synthetic_run(heldout_world_template, tmp_path_factory):
    """A completed SYNTHETIC-TESTED run: preflight, seed refits, freeze, run (access 1) and attention, no rerun."""
    world = hw.copy_heldout_world(heldout_world_template, tmp_path_factory.mktemp("report_syn") / "world")
    with pytest.MonkeyPatch.context() as mp, hw.guard_real_state(hw.real_checkout_root()):
        point_world_env(mp, world)
        world.monkeypatch = mp
        plan = tev.prepare(world)
        install_paper_values(world)
        for name in ("preflight", "seed-refits", "freeze", "run", "attention"):
            stage(plan, SYN, name)
        yield SimpleNamespace(world=world, plan=plan, run=SYN)


@pytest.fixture(scope="module")
def trained_run(heldout_world_template, tmp_path_factory):
    """A trained-provenance (fixture-labelled) tmp run: access 1, attention, a code-only rerun and an attention rerun."""
    world = hw.copy_heldout_world(heldout_world_template, tmp_path_factory.mktemp("report_trn") / "world")
    with pytest.MonkeyPatch.context() as mp, hw.guard_real_state(hw.real_checkout_root()):
        point_world_env(mp, world)
        world.monkeypatch = mp
        hw.make_trained_provenance(world)
        plan = tev.prepare(world, **tev.NO_SEEDS)
        install_paper_values(world)
        stage(plan, TRAINED_RUN, "preflight", fixture=False)
        stage(plan, TRAINED_RUN, "freeze", fixture=False)
        stage(plan, TRAINED_RUN, "run", "--confirm-unlock", fixture=False)
        stage(plan, TRAINED_RUN, "attention", fixture=False)
        tev.commit_code_fix(world, "experiments/code_fix_16_22.py", "# a code-only fix\n")
        stage(plan, TRAINED_RUN, "run", "--rerun", "--reason", RERUN_REASON, fixture=False)
        stage(plan, TRAINED_RUN, "attention", "--rerun", "--reason", RERUN_REASON, fixture=False)
        yield SimpleNamespace(world=world, plan=plan, run=TRAINED_RUN)


@pytest.fixture
def syn_env(synthetic_run, monkeypatch, real_dirs_unchanged):
    point_world_env(monkeypatch, synthetic_run.world)
    return synthetic_run


@pytest.fixture
def trn_env(trained_run, monkeypatch, real_dirs_unchanged):
    point_world_env(monkeypatch, trained_run.world)
    return trained_run


def render(run: str, *extra) -> tuple[int, str, str]:
    return quiet(heldout_report.main, ["--run-dir", run, *extra])


def report_text(env, run: str | None = None) -> str:
    return (env.world.root / (run or env.run) / "REPORT.md").read_text(encoding="utf-8")


def rendered(env, run: str | None = None, *extra) -> str:
    code, _out, err = render(run or env.run, *extra)
    assert code == 0, err
    return report_text(env, run)


def copy_run(env, name: str, source: str | None = None) -> Path:
    """A copy of a run directory (without the bulky arrays) as another direct child of the tmp runs dir."""
    destination = env.world.root / name
    shutil.rmtree(destination, ignore_errors=True)
    shutil.copytree(
        env.world.root / (source or env.run), destination,
        ignore=shutil.ignore_patterns("*.h5", "predictions.jsonl", "aux", "REPORT.md"),
    )
    return destination


def edit_json(path: Path, edit) -> None:
    document = json.loads(path.read_text(encoding="utf-8"))
    edit(document)
    path.write_text(json.dumps(document, indent=2), encoding="utf-8")


def headings(text: str) -> list[str]:
    return re.findall(r"^## (\d+)\. (.+)$", text, flags=re.MULTILINE)


# ------------------------------------------------------------------------------------------------ the tracer
def test_report_rendered_from_json_prints_access_and_rerun_counts(syn_env):
    """Tracer: a completed synthetic run renders into REPORT.md from its JSON alone: the synthetic banner first, the 14
    D-30 headings in order and the access line with the counts (D-02, D-30)."""
    code, out, err = render(syn_env.run)
    assert code == 0, err
    lines = out.strip().splitlines()
    assert lines[-1] == access_count_line(1)
    summary = json.loads("\n".join(lines[:-1]))
    assert summary["test_access_count"] == 1 and summary["rerun_count"] == 0 and summary["sections"] == 14

    text = report_text(syn_env)
    assert text.startswith(wording.SYNTHETIC_FIXTURE_BANNER + "\n")
    assert "held-out estimate" not in text  # a synthetic run never carries the held-out label (D-01)
    assert headings(text) == [(str(n), title) for n, title in enumerate(heldout_report.SECTION_TITLES, start=1)]
    assert len(headings(text)) == 14
    assert wording.held_out_access_line(1, 0) == "test accessed 1 time(s); recomputed 0 time(s)"
    assert "test accessed 1 time(s); recomputed 0 time(s)" in text
    for variant in ("V0", "V1", "V2", "V3", "V4", "V5"):
        assert re.search(rf"^\| {variant}( \(deployed\))? \|", text, flags=re.MULTILINE), variant
    assert re.search(r"^\| V4 \(deployed\) \|", text, flags=re.MULTILINE)
    # the report is rendered from files only: the JSON of the run is unchanged and no per-slide row leaks into it
    assert "pat_" not in text and "slide_" not in text
