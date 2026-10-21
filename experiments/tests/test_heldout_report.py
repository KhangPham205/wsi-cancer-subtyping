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
import yaml
from test_ablation import point_env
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
