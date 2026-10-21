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
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import evaluate_test
import heldout_report
import heldout_world as hw
import pytest
import test_evaluate_test as tev
import update_model_card
import yaml
from test_ablation import point_env
from wsi_ai import privacy
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.cv_analysis import MODEL_SELECTION_LABEL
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


def point_world_env(mp, world, *, repo: bool = True) -> None:
    """The ``WSI_*`` directories of a module-scoped world (the autouse isolation of each test resets them to ``tmp_path``).

    ``repo=False`` leaves ``WSI_REPO_ROOT`` alone: the tmp root is a repository only after ``tev.prepare`` committed the plan
    (``commit_world_repo`` sets the variable itself), and ``make_trained_provenance`` runs before that.
    """
    point_env(mp, world.root)
    mp.setenv("WSI_DATA_DIR", str(world.raw_dir))
    if repo:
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
        point_world_env(mp, world, repo=False)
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
        point_world_env(mp, world, repo=False)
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


# ------------------------------------------------------------------------------------------------ 16-22 task 2
RNG_DEVIATION = (
    "Randomisation and deletion use the Phase 10 library RNG (cumulative cascade stages seeded seed + stage index; "
    "deletion baseline default_rng((seed, q)) shared across slides), not the per-draw scheme first written in "
    "16-CONTEXT D-23/D-24 (user decision 2026-10-19)"
)


def section(text: str, number: int) -> str:
    """The body of section ``number`` (up to the next ``## n.`` heading)."""
    match = re.search(rf"^## {number}\. .*?$(.*?)(?=^## \d+\. |\Z)", text, flags=re.DOTALL | re.MULTILINE)
    assert match, f"section {number} not found"
    return match.group(1)


def table_rows(body: str) -> list[str]:
    """The data rows of every markdown table in ``body`` (no header, no separator line)."""
    rows, header_seen = [], False
    for line in body.splitlines():
        if not line.startswith("|"):
            header_seen = False
            continue
        if re.fullmatch(r"\|(---\|)+", line):
            header_seen = True  # the next lines are data rows
            continue
        if header_seen:
            rows.append(line)
    return rows


def test_report_paper_values_not_comparable_with_row_configs(syn_env):
    """Section 8: every paper number is shown with its page and 'not comparable'; the Table 3 rows carry optimiser, lr and
    batch size; the config note, modality and protocol note appear; Table 4 maps ResNet50 to V0, ConvNeXt-Tiny to V1, Swin to
    V2 and AGDPF-Net to V4 and shows ResNet50 + MobileNetV2 as not reproduced; Table 5 adds the V5 control (D-31, D-32)."""
    text = rendered(syn_env)
    body = section(text, 8)
    paper = yaml.safe_load(REAL_PAPER_VALUES.read_text(encoding="utf-8"))
    first = paper["table3"][0]

    assert "not comparable" in body and "model-selection, not test" in body
    assert first["config_note"] in body and first["modality"] in body and first["protocol_note"] in body
    for entry in paper["table3"]:  # all 45 rows: optimiser, lr, batch, train and "test" accuracy, page, label
        expected = (
            f"| {entry['model']} | {entry['optimizer']} | {entry['learning_rate']:g} | {entry['batch_size']} | "
            f"{entry['train_accuracy']:.2f} | {entry['test_accuracy']:.2f} | p. {entry['page']}, not comparable |"
        )
        assert expected in body, expected
    assert len(paper["table3"]) == 45

    # every table row of the section names its source: a paper page with 'not comparable', or 'ours only'
    rows = table_rows(body)
    sources = ("not comparable |", "no paper row |")
    assert all(r.endswith(sources) for r in rows), [r for r in rows if not r.endswith(sources)]
    # Table 3 (45), Table 4 values (5), Table 4 statistics (4), Table 5 (4) and the per-class rows (4)
    assert sum(r.endswith("not comparable |") for r in rows) == 45 + 5 + 4 + 4 + 4

    mapping = {
        "ResNet50": "V0", "ConvNeXt-Tiny": "V1 (ours ConvNeXtV2-T)", "Swin Transformer": "V2", "AGDPF-Net (proposed)": "V4",
    }
    for row in paper["table4"]:
        values_row = next(r for r in rows if r.startswith(f"| {row['model']} |") and "±" in r)
        assert f"{row['cv_accuracy_mean']:.2f} ± {row['cv_accuracy_sd']:.2f}" in values_row
        assert values_row.endswith(f"p. {row['page']}, not comparable |")
        if row["model"] in mapping:
            assert f"| {mapping[row['model']]} |" in values_row, values_row
        else:
            assert row["model"] == "ResNet50 + MobileNetV2" and "not reproduced" in values_row
    proposed = next(r for r in rows if r.startswith("| AGDPF-Net (proposed) |"))
    assert "98.74 ± 0.19" in proposed and "| V4 |" in proposed
    statistics = next(r for r in rows if r.startswith("| AGDPF-Net vs ResNet50 |"))
    assert "4.73" in statistics and "9.544e-08" in statistics and "2.863e-07" in statistics and "17.17" in statistics

    for entry in paper["table5"]:
        assert any(f"{entry['accuracy']:.2f} / {entry['f1']:.2f}" in r for r in rows), entry["model"]
    control = next(r for r in rows if r.startswith("| V5 control"))
    assert control.endswith("no paper row |")
    for entry in paper["per_class_auc"]:
        assert any(r.startswith(f"| {entry['class']} |") and f"{entry['auc']:.4f}" in r for r in rows), entry["class"]
    for entry in paper["per_class_auprc"]:
        assert any(r.startswith(f"| {entry['class']} |") and f"{entry['auprc']:.4f}" in r for r in rows), entry["class"]
    assert MODEL_SELECTION_LABEL in body and wording.SYNTHETIC_FIXTURE_BANNER in body  # our two kinds of numbers keep labels


def test_report_states_rng_deviation_limitations_and_small_n(syn_env):
    """The deviations section lists P1-P6 and R-24 and the D-23/D-24 RNG amendment; the limitations state no gallery review
    and no localisation accuracy; the small-n section says the test cannot rank variants (D-23, D-24, D-26, D-30)."""
    text = rendered(syn_env)
    deviations = section(text, 10)
    for ident in ("P1", "P2", "P3", "P4", "P5", "P6", "R-24"):
        assert re.search(rf"^- {re.escape(ident)}: ", deviations, flags=re.MULTILINE), ident
    assert RNG_DEVIATION in deviations
    attention = section(text, 7)
    assert "D-23 as amended 2026-10-19" in attention and "D-24 as amended 2026-10-19" in attention  # both amendments, from the JSON
    limitations = section(text, 11)
    assert "no gallery review" in limitations and "no localisation accuracy" in limitations
    assert "not clinically validated" in limitations
    assert "The test cannot rank variants." in section(text, 9)
    for caveat in evaluate_test.ATTENTION_CAVEATS:  # the four D-26 caveats, verbatim
        assert caveat in attention
    assert heldout_report.ATTENTION_CAVEATS == evaluate_test.ATTENTION_CAVEATS


def test_report_renders_latest_rerun_next_to_access1(trn_env):
    """After a run rerun and an attention rerun the header says recomputed 2 time(s), every rerun is listed with its reason,
    code commit and files changed, and the access-1 deployed ROC-AUC is shown next to the latest one (D-02)."""
    env = trn_env
    edited = copy_run(env, "trn-edit")
    latest = edited / "test" / "rerun_1" / "metrics.json"
    changed = {}

    def edit(document):
        entry = document["members"][document["deployed_member_id"]]["roc_auc"]
        changed.update(value=0.123, ci95=[0.101, 0.145])
        entry.update(changed)

    edit_json(latest, edit)
    text = rendered(env, "trn-edit")
    access1 = json.loads((edited / "test" / "metrics.json").read_text(encoding="utf-8"))
    first = access1["members"][access1["deployed_member_id"]]["roc_auc"]

    assert "test accessed 1 time(s); recomputed 2 time(s)" in text
    assert wording.SYNTHETIC_FIXTURE_BANNER not in text and not text.startswith(wording.SYNTHETIC_FIXTURE_BANNER)
    assert "held-out estimate (site-disjoint test; 12 patients, 2 institutions; test accessed 1 time(s))" in text
    results = section(text, 2)
    assert "0.123 [0.101, 0.145]" in results  # the table shows the LATEST rerun
    expected = (
        f"Deployed variant ROC-AUC: access 1 {heldout_report._leaf(first)}; latest recompute (rerun 1) "
        f"{heldout_report._leaf(changed)}"
    )
    assert expected in results
    deviations = section(text, 10)
    manifest = json.loads((edited / "run_manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["reruns"]) == 2
    for entry in manifest["reruns"]:
        row = next(r for r in table_rows(deviations) if r.startswith(f"| {entry['n']} | {entry['stage']} |"))
        assert RERUN_REASON in row and entry["code_commit"][:12] in row and "experiments/code_fix_16_22.py" in row
    assert [e["stage"] for e in manifest["reruns"]] == ["run", "attention"]
    assert "attention checks recomputed (rerun 2)" in section(text, 7)


def test_report_takes_the_access_count_from_the_lock(trn_env, tmp_path, monkeypatch):
    """WR-01: the manifest of this run says 1; after a counted second access in another run directory the lock says 2, and the
    report states the lock's count (the larger of the two) without calling this run access 2."""
    from wsi_ai.evaluation.test_lock import TestLock

    env = trn_env
    private = tmp_path / "locks"
    shutil.copytree(env.world.locks_dir, private)  # the module's lock keeps its one access for the other tests
    monkeypatch.setenv("WSI_EVAL_LOCKS_DIR", str(private))
    TestLock.from_cv_split_dict(tev.split_doc(env.world)).acquire(
        {"checkpoint_sha256s": ["2" * 64]}, subject_kind="heldout_access_set", run_id="other-run",
        honesty_level="TRAINED-ON-REAL", new_access=True, reason="a different frozen model set",
    )
    copy_run(env, "trn-second")
    code, out, err = render("trn-second")
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(2)
    text = report_text(env, "trn-second")
    assert "test accessed 2 time(s); recomputed 2 time(s)" in text and "test accessed 1 time(s)" not in text
    assert "This run is test access" not in text  # its own access is still the first


def test_report_and_card_readers_ignore_an_unfinished_rerun_publish(trn_env):
    """WR-02: ``metrics.json`` is moved last, so a rerun directory without it is an unfinished publish; the report and the
    card never combine its files with the metrics of another evaluation (one rerun number for all result files), while the
    attention file of an attention rerun (a single atomic file) is still taken from its own rerun."""
    env = trn_env
    partial = copy_run(env, "trn-partial")
    unfinished = partial / "test" / "rerun_3"
    unfinished.mkdir()
    for name in ("calibration.json", "strata.json", "cv_vs_test.json"):
        document = json.loads((partial / "test" / "rerun_1" / name).read_text(encoding="utf-8"))
        document["test_access_count"] = 99  # the marker of the unfinished evaluation
        (unfinished / name).write_text(json.dumps(document), encoding="utf-8")

    outputs = heldout_report.load_run_outputs(partial)
    for name in ("metrics.json", "calibration.json", "strata.json", "cv_vs_test.json"):
        assert outputs.latest_n[name] == 1 and outputs.latest[name]["test_access_count"] == 1, name
    assert outputs.latest_n[heldout_report.ATTENTION_FILE] == 2  # the attention rerun is complete on its own

    manifest = update_model_card._load_manifest(partial)
    files = update_model_card.load_run_files(partial, manifest)
    assert files.latest_n == {"metrics.json": 1, "calibration.json": 1, "cv_vs_test.json": 1, "attention_checks.json": 2}
    assert all(payload["test_access_count"] == 1 for payload in files.latest.values())


def test_report_banned_phrases_absent_negations_allowed(syn_env, trn_env, monkeypatch):
    """No D-30 phrase is in a rendered body; a negated 'not clinically validated' passes the gate; a section that adds
    'outperforms' makes the CLI exit 3 sanitisation_failed naming the phrase and writes no REPORT.md (D-30, D-01)."""
    for env in (syn_env, trn_env):
        point_world_env(monkeypatch, env.world)
        text = rendered(env)
        assert wording.check_heldout_text(text) == text
        assert "not clinically validated" in text
    point_world_env(monkeypatch, syn_env.world)
    assert wording.check_heldout_text("The model is not clinically validated.")
    for bad in ("The model outperforms V0.", "There is no difference.", "The model is validated."):
        with pytest.raises(ValueError):
            wording.check_heldout_text(bad)

    copy = copy_run(syn_env, "syn-banned")
    monkeypatch.setattr(heldout_report, "_section_small_n", lambda ctx: ["V4 outperforms V3 on every metric.", ""])
    code, _out, err = render("syn-banned")
    payload = json.loads(err.strip().splitlines()[-1])
    assert code == 3 and payload["reason"] == "sanitisation_failed" and payload["exit_code"] == 3
    assert "outperform" in payload["message"]
    assert not (copy / "REPORT.md").exists()


def test_report_shortcut_section_only_when_triggered(syn_env):
    """The shortcut review text appears only when cv_vs_test.json says it is required (the section heading stays, so the
    14 sections keep their numbers); the threshold comes from the JSON (D-21, D-30)."""
    default = section(rendered(syn_env), 12)
    assert default.strip().startswith("Not triggered") and "Shortcut review required" not in default

    copy = copy_run(syn_env, "syn-shortcut")

    def trigger(document):
        document["shortcut_review_required"] = True
        document["variants"]["V4"]["shortcut_review_required"] = True

    edit_json(copy / "test" / "cv_vs_test.json", trigger)
    triggered = rendered(syn_env, "syn-shortcut")
    body = section(triggered, 12)
    threshold = json.loads((copy / "test" / "cv_vs_test.json").read_text(encoding="utf-8"))["variants"]["V4"][
        "shortcut_roc_auc_threshold"
    ]
    assert "Shortcut review required" in body and f"above {threshold:g}" in body and "V4" in body
    assert "Not triggered" not in body
    assert len(headings(triggered)) == 14


# ------------------------------------------------------------------------------------------------ 16-22 task 2 (rules)
def test_report_numbers_round_at_render_and_undefined_is_never_zero(syn_env):
    """Numbers are rounded only at render time with Python's format spec (round-half-even on the binary value); an
    undefined value reads 'undefined' with its reason in the report and never 0 (EVV-01 precision edge)."""
    assert heldout_report._num(0.0625) == "0.062" and heldout_report._num(0.1875) == "0.188"
    assert heldout_report._num(0) == "0.000" and heldout_report._num(None) == "undefined"
    assert heldout_report._num(float("nan")) == "undefined" and heldout_report._num(True) == "undefined"
    assert heldout_report._leaf({"value": None, "reason": "class never predicted"}) == "undefined (class never predicted)"

    copy = copy_run(syn_env, "syn-undefined")
    path = copy / "test" / "metrics.json"
    before = path.read_text(encoding="utf-8")

    def undefine(document):
        member = document["members"][document["deployed_member_id"]]
        member["macro_f1"].update(value=None, ci95=None, reason="no class was predicted")

    edit_json(path, undefine)
    results = section(rendered(syn_env, "syn-undefined"), 2)
    row = next(r for r in table_rows(results) if r.startswith("| V4 (deployed) |"))
    assert "undefined (no class was predicted)" in row
    assert before != path.read_text(encoding="utf-8")


def test_report_refusals_run_dir_no_access_and_comparable_paper_values(syn_env, tmp_path):
    """A run dir outside the runs dir exits 2 run_dir_outside_runs; a run with no recorded access exits 4
    no_recorded_access; paper values that claim to be comparable exit 2 (T-16-74, T-16-75)."""
    code, _out, err = render(str(tmp_path))
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["reason"] == "run_dir_outside_runs"
    code, _out, err = render("../escape")
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["reason"] == "run_dir_outside_runs"

    copy = copy_run(syn_env, "syn-noaccess")
    edit_json(copy / "run_manifest.json", lambda document: document.update(test_access_count=0))
    code, out, err = render("syn-noaccess")
    assert code == 4 and json.loads(err.strip().splitlines()[-1])["reason"] == "no_recorded_access"
    assert not (copy / "REPORT.md").exists() and out == ""

    comparable = tmp_path / "comparable.yaml"
    document = yaml.safe_load(REAL_PAPER_VALUES.read_text(encoding="utf-8"))
    document["table5"][0]["comparable"] = True
    comparable.write_text(yaml.safe_dump(document), encoding="utf-8")
    code, _out, err = render(syn_env.run, "--paper-values", str(comparable))
    assert code == 2 and json.loads(err.strip().splitlines()[-1])["reason"] == "config_invalid"


# ------------------------------------------------------------------------------------------------ 16-22 task 3
INTERNAL_ID = re.compile(r"(?:slide|inf|job|ext|feat)_[0-9a-f]{16}|pat_[0-9a-f]{16}")
BARCODE = re.compile(r"TCGA-[A-Z0-9]{2}-[A-Z0-9]{4}", re.IGNORECASE)


def published_path(env) -> Path:
    return env.world.root / heldout_report.PUBLISHED_REPORT_REL


def error_of(err: str) -> dict:
    return json.loads(err.strip().splitlines()[-1])


def test_publish_refuses_synthetic_run_and_passes_privacy_scan(syn_env, trn_env, monkeypatch):
    """--publish on a SYNTHETIC-TESTED run exits 2 synthetic_run_refused and writes nothing; on a trained-provenance tmp run
    (WSI_REPO_ROOT = the tmp repository) it writes docs/vision-heldout-report.md under the tmp root: aggregates only, no
    identifier, path or URL, and it passes the full privacy scan; the real docs file is untouched (D-30, RESEARCH C7)."""
    real_report = hw.real_checkout_root() / "docs" / "vision-heldout-report.md"
    report_before = tev.real_path_state(real_report)  # absent before the real publish, committed after it: it must not move

    point_world_env(monkeypatch, syn_env.world)
    copy = copy_run(syn_env, "syn-pub")
    code, out, err = render("syn-pub", "--publish")
    assert code == 2 and error_of(err)["reason"] == "synthetic_run_refused" and out == ""
    assert not published_path(syn_env).exists() and not (copy / "REPORT.md").exists()

    point_world_env(monkeypatch, trn_env.world)
    target = published_path(trn_env)
    assert not target.exists()
    code, out, err = render(trn_env.run, "--publish")
    assert code == 0, err
    assert out.strip().splitlines()[-1] == access_count_line(1)
    text = target.read_text(encoding="utf-8")
    assert sorted(p.relative_to(trn_env.world.root).as_posix() for p in trn_env.world.root.rglob("vision-heldout-report.md")) == [
        heldout_report.PUBLISHED_REPORT_REL
    ]
    assert (trn_env.world.root / trn_env.run / "REPORT.md").is_file()  # the full report stays with the run

    assert privacy.scan_public_payload({"body": text}, forbid_internal_ids=True) == []
    assert not INTERNAL_ID.search(text) and not BARCODE.search(text)
    for forbidden in ("attention.h5", "model_weights.pt", "data/", "experiments/runs/", "http", str(trn_env.world.root), ".jsonl"):
        assert forbidden not in text, forbidden
    full = (trn_env.world.root / trn_env.run / "REPORT.md").read_text(encoding="utf-8")
    assert "test/attention.h5" in full and "test/attention.h5" not in text  # the provenance file list is not published
    assert text != full and text.count("\n## ") == 14 and headings(text) == headings(full)
    assert "test accessed 1 time(s); recomputed 2 time(s)" in text and "not comparable" in text
    assert wording.check_heldout_text(text) == text
    assert tev.real_path_state(real_report) == report_before  # the real docs file is never created, changed or deleted


def test_publish_scan_failure_writes_nothing(trn_env, monkeypatch):
    """A path in an aggregate exits 3 sanitisation_failed naming only the finding kind, and an identifier in the REPORT does
    the same: no REPORT.md and no published file is written (T-16-72)."""
    target = published_path(trn_env)
    target.unlink(missing_ok=True)
    copy = copy_run(trn_env, "trn-leak")
    monkeypatch.setattr(
        heldout_report, "_section_small_n", lambda ctx: ["The files are kept under data/eval_locks/leak.json.", ""]
    )
    code, _out, err = render("trn-leak", "--publish")
    payload = error_of(err)
    assert code == 3 and payload["reason"] == "sanitisation_failed" and "PATH_LIKE" in payload["message"]
    assert "leak.json" not in err and not target.exists() and not (copy / "REPORT.md").exists()

    monkeypatch.setattr(heldout_report, "_section_small_n", lambda ctx: ["The patient TCGA-AB-1234 is listed.", ""])
    code, _out, err = render("trn-leak")
    payload = error_of(err)
    assert code == 3 and payload["reason"] == "sanitisation_failed" and "TCGA_BARCODE" in payload["message"]
    assert "AB-1234" not in err and not (copy / "REPORT.md").exists()


def test_published_copy_counts_prior_peeks_per_model_and_suppresses_small_strata(trn_env, monkeypatch):
    """The disclosure of the published copy holds counts per model, never inference ids (D-04); strata levels with fewer
    than 5 slides show neither their size nor their class counts; the full report keeps both the ids and the numbers."""
    copy = copy_run(trn_env, "trn-peeks")
    peeks = [
        {"inference_id": f"inf_{i:016x}", "model_id": model, "created_at": "2026-10-01T00:00:00Z"}
        for i, model in enumerate(("model_a", "model_a", "model_b"), start=1)
    ]
    edit_json(copy / "run_manifest.json", lambda document: document.update(prior_test_inferences=peeks))
    code, _out, err = render("trn-peeks", "--publish")
    assert code == 0, err
    text = published_path(trn_env).read_text(encoding="utf-8")
    full = (copy / "REPORT.md").read_text(encoding="utf-8")
    disclosure = section(text, 13)
    assert "| model_a | 2 |" in disclosure and "| model_b | 1 |" in disclosure and "inf_" not in text
    assert all(peek["inference_id"] in section(full, 13) for peek in peeks)
    assert "suppressed (n < 5)" in section(text, 6) and "suppressed" not in section(full, 6)
    published_strata = section(text, 6)
    assert "J2K | < 5 | suppressed |" in published_strata and "J2K | 4 |" not in published_strata  # WR-03: no size, no counts
    assert "J2K | 4 |" in section(full, 6) and "0.500 [0.150, 0.850]" in section(full, 6)
    assert "0.500 [0.150, 0.850]" not in section(text, 6)
    assert "file(s)" in section(text, 10) and "experiments/code_fix_16_22.py" in section(full, 10)
    assert "experiments/code_fix_16_22.py" not in text


def test_report_is_torch_free():
    """Importing heldout_report leaves torch out of sys.modules (the CLI must not import cv_common or analyze_cv)."""
    code = (
        "import sys\n"
        f"sys.path.insert(0, {str(EXPERIMENTS)!r})\n"
        "import heldout_report\n"
        "assert heldout_report.PUBLISHED_REPORT_REL == 'docs/vision-heldout-report.md'\n"
        "loaded = sorted(m for m in sys.modules if m.split('.')[0] in ('torch', 'cv_common', 'analyze_cv', 'h5py', 'timm'))\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


# ------------------------------------------------------------------------------------------------ 16-24 task 2
def test_report_and_card_cli_refuse_run_dir_outside_experiments_runs(tmp_path, monkeypatch, real_dirs_unchanged):
    """heldout_report.py and update_model_card.py share the run-dir rule of ``paths.resolve_run_dir`` (D-27, T-16-75, T-16-80):
    a sibling of the runs directory, a path nested under it, a ``..`` escape and a symlink inside it that resolves outside
    all exit 2 ``run_dir_outside_runs`` and create no file; a direct child passes the check (the refusals are not blanket)."""
    runs, models, name = tmp_path / "runs", tmp_path / "models", "20261021-1400_heldout_beef0001"
    runs.mkdir()
    models.mkdir()
    monkeypatch.setenv("WSI_EXPERIMENTS_RUNS_DIR", str(runs))
    monkeypatch.setenv("WSI_MODELS_DIR", str(models))

    sibling = tmp_path / "runs_sibling" / name
    nested = runs / "nest" / name
    outside = tmp_path / "outside" / name
    for directory in (sibling, nested, outside):
        directory.mkdir(parents=True)
    (outside / "run_manifest.json").write_text("{}", encoding="utf-8")
    link = runs / "linked"
    os.symlink(outside, link, target_is_directory=True)  # a direct child by name, a foreign directory by resolution
    cases = {
        "sibling": str(sibling), "nested": str(nested), "dotdot": str(runs / ".." / "runs_sibling" / name),
        "symlink": str(link), "symlink_by_id_path": str(runs / "linked" / ".."),
    }

    def tree(root: Path) -> list[str]:
        return sorted(p.relative_to(tmp_path).as_posix() for p in root.rglob("*"))

    before = tree(tmp_path)
    for label, ref in cases.items():
        for tool, argv in (
            ("heldout_report", ["--run-dir", ref]),
            ("update_model_card", ["--run-dir", ref, "--model-id", "any_model"]),
        ):
            main = heldout_report.main if tool == "heldout_report" else update_model_card.main
            code, out, err = quiet(main, argv)
            payload = json.loads(err.strip().splitlines()[-1])
            assert code == 2, (tool, label, code, err)
            assert payload["error"] == payload["reason"] == "run_dir_outside_runs" and payload["exit_code"] == 2, (tool, label, payload)
            assert out == "", (tool, label)
            assert str(tmp_path) not in payload["message"], "the message names no path"
    assert tree(tmp_path) == before, "a refusal writes nothing, anywhere"

    # control: a real direct child passes the run-dir check and is refused later for another reason
    (runs / name).mkdir()
    for main, argv in (
        (heldout_report.main, ["--run-dir", name]),
        (update_model_card.main, ["--run-dir", name, "--model-id", "any_model"]),
    ):
        code, _out, err = quiet(main, argv)
        assert code != 0 and json.loads(err.strip().splitlines()[-1])["reason"] != "run_dir_outside_runs", err
