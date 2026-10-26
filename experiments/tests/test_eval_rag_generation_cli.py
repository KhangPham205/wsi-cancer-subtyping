"""``select-m1`` and ``generate`` of the Phase 17 evaluation CLI ``experiments/eval_rag.py`` (17-22).

Every test runs in the synthetic generation world of ``wsi_ai.evaluation.testing.gen_world`` (the 17-09 RAG world plus a tmp
model registry, a cohort-layout label CSV and made-up M1 results): a tmp git repository (``WSI_REPO_ROOT``), the Phase 12
synthetic index, every ``WSI_*`` directory under tmp and ``WSI_OLLAMA_HOST`` on the closed port 9. Generation runs use the
``FakeProvider`` (``--allow-synthetic-dry-run``): the output is SYNTHETIC-TESTED and never publishable (D-50). Nothing here
reads or writes the project's ``data/`` tree.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.evaluation.testing.gen_world import (
    SYNTHETIC_MODEL_ID,
    TRAINED_MODEL_ID,
    GenWorld,
    build_gen_world,
)
from wsi_ai.evaluation.testing.rag_world import write_synthetic_joint_freeze
from wsi_ai.retrieval.config import RetrieverConfig

EXPERIMENTS = Path(__file__).resolve().parents[1]
if str(EXPERIMENTS) not in sys.path:  # the command modules import as ``eval_rag_cmds`` (the CLI puts its own directory first)
    sys.path.insert(0, str(EXPERIMENTS))

from eval_rag_cmds import (
    generation as gen,
)

SCRIPT = EXPERIMENTS / "eval_rag.py"
DRY = "--allow-synthetic-dry-run"
THRESHOLDS = {"en": 0.9, "vi": 0.9}


@pytest.fixture
def gen_world(tmp_path: Path) -> GenWorld:
    """A private generation world; its tmp repository holds a committed freeze with ``similarity_floor`` 0.0.

    The synthetic corpus has cosines near 0.11, so the shipped 0.40 floor drops every vector hit; a dev run follows the freeze
    file, so R1 and R3 then retrieve evidence.
    """
    built = build_gen_world(tmp_path / "world")
    write_synthetic_joint_freeze(built.world, thresholds=THRESHOLDS, retriever_config=RetrieverConfig(similarity_floor=0.0))
    return built


def cli(
    gw: GenWorld, runs_dir: Path, *args: str, **env: str | tuple[str, ...]
) -> subprocess.CompletedProcess[str]:
    """Run ``eval_rag.py`` by absolute path with the world's environ and a private runs directory."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=600,
        check=False,
        cwd=str(gw.world.repo),
        env=gw.world.env(WSI_EXPERIMENTS_RUNS_DIR=runs_dir, **env),
    )


def stderr_error(result: subprocess.CompletedProcess[str]) -> dict:
    """The one stderr JSON line of a refusal: ``{error, message}`` and nothing else."""
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1, result.stderr
    error = json.loads(lines[0])
    assert set(error) == {"error", "message"}
    return error


def init_run(gw: GenWorld, runs: Path, kind: str = "ragdev") -> Path:
    result = cli(gw, runs, "init", "--kind", kind, DRY)
    assert result.returncode == 0, result.stderr
    return Path(json.loads(result.stdout)["run_dir"])


def select_m1(gw: GenWorld, runs: Path, run_dir: Path, *extra: str, model_id: str = SYNTHETIC_MODEL_ID) -> subprocess.CompletedProcess[str]:
    return cli(gw, runs, "select-m1", "--run", str(run_dir), "--model-id", model_id, DRY, *extra)


def generate(gw: GenWorld, runs: Path, run_dir: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return cli(gw, runs, "generate", "--run", str(run_dir), DRY, *extra)


def synthetic_run(gw: GenWorld, runs: Path) -> Path:
    """A dev run with the synthetic-model M1 records already selected."""
    run_dir = init_run(gw, runs)
    selected = select_m1(gw, runs, run_dir, "--allow-synthetic-m1")
    assert selected.returncode == 0, selected.stderr
    return run_dir


def read_rows(run_dir: Path, condition: str) -> list[dict]:
    path = run_dir / "generation" / condition / "outputs.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


# --------------------------------------------------------------------------- tracer: select-m1, then generate R3, then parity
def test_generate_writes_rag_eval_output_records_and_answers(gen_world: GenWorld, tmp_path: Path) -> None:
    from wsi_ai.generation.answer_contract import AnswerContract

    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    result = generate(gen_world, runs, run_dir, "--split", "dev", "--conditions", "R3")
    assert result.returncode == 0, result.stderr
    rows = read_rows(run_dir, "R3")
    assert len(rows) == 10, "8 dev questions (2 groups x 2 paraphrases x EN/VI) and 2 report items"
    assert {row["kind"] for row in rows} == {"followup", "insight"}
    for row in rows:
        assert set(row) == set(gen.OUTPUT_FIELDS)
        assert row["schema"] == "rag-eval-output/1.0" == gen.OUTPUT_SCHEMA
        assert row["condition"] == "R3" and row["split"] == "dev"
        assert row["out_id"].startswith("out_") and len(row["out_id"]) == 4 + 16
        assert set(row["m1"]) == set(gen.M1_FIELDS) and row["m1"]["provenance"] == "synthetic_test_fixture"
        assert set(row["timings"]) == set(gen.TIMING_FIELDS)
        assert row["request_id"].startswith("gen_") and row["answer_id"][:4] in {"ins_", "ans_"}
        assert row["outcome"] in {"generated", "repaired", "fallback", "refused"}
        answer_path = run_dir / row["answer_path"]
        assert answer_path.name == f"{row['out_id']}.json" and answer_path.parent.name == "answers"
        contract = AnswerContract.model_validate_json(answer_path.read_text(encoding="utf-8"))
        assert contract.answer_id == row["answer_id"] and contract.synthetic is True
        assert [e["chunk_id"] for e in row["evidence"]] == [e.chunk_id for e in contract.evidence]
    assert {row["qid"] is None for row in rows if row["kind"] == "insight"} == {True}
    # The audit database is run-local and the production stores were not created (R-40).
    assert (run_dir / "generation" / "audit.sqlite3").is_file()
    assert not (gen_world.world.assistant_dir / "audit.sqlite3").exists()


def test_generate_runs_parity_at_end(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    result = generate(gen_world, runs, run_dir, "--conditions", "R3")
    assert result.returncode == 0, result.stderr
    printed = json.loads(result.stdout)
    assert printed["parity"]["verdict_mismatches"] == 0 and printed["parity"]["decision_mismatches"] == 0
    report = json.loads((run_dir / "generation" / "parity.json").read_text(encoding="utf-8"))
    assert report["schema"] == "eval-parity/1.0"
    assert report["verdict_mismatches"] == 0 and report["decision_mismatches"] == 0 and report["unreplayable"] == 0
    request_ids = {row["request_id"] for row in read_rows(run_dir, "R3")}
    assert {r["request_id"] for r in report["requests"]} == request_ids and report["n_requests"] == 10
    assert report["replayed"] + sum(report[k] for k in ("skipped_router_terminal", "skipped_refused_probe", "skipped_no_llm_call")) == 10


# --------------------------------------------------------------------------- select-m1 rules (17-22 task 2)
def chosen(run_dir: Path) -> dict:
    """The parsed ``m1_sources.json`` of a run."""
    return json.loads((run_dir / "m1_sources.json").read_text(encoding="utf-8"))


def test_select_m1_refuses_test_partition_slide(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    refused = select_m1(gen_world, runs, run_dir, "--slide-id", "GEN-TEST-01", model_id=TRAINED_MODEL_ID)
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "test_slide_refused"
    assert not (run_dir / "m1_sources.json").exists(), "a refusal writes nothing"
    # A slide that is not in the cohort CSV is refused too, unless a synthetic model takes the CMU-1 benchmark slide.
    unknown = select_m1(gen_world, runs, run_dir, "--slide-id", "CMU-1", model_id=TRAINED_MODEL_ID)
    assert unknown.returncode == 2 and stderr_error(unknown)["error"] == "test_slide_refused"
    gen_world.add_result("CMU-1", model_id=SYNTHETIC_MODEL_ID, predicted="LUAD", confidence=0.66)
    cmu = select_m1(gen_world, runs, run_dir, "--slide-id", "CMU-1", "--allow-synthetic-m1")
    assert cmu.returncode == 0, cmu.stderr
    assert chosen(run_dir)["buckets"]["LUAD"]["high"]["slide_id"] == "CMU-1"
    # Without --slide-id the test-slide results (the most confident of the world) are never candidates.
    runs2 = tmp_path / "runs2"  # a run id has minute resolution: a second run of the same config needs its own runs directory
    run2 = init_run(gen_world, runs2)
    ok = select_m1(gen_world, runs2, run2, model_id=TRAINED_MODEL_ID)
    assert ok.returncode == 0, ok.stderr
    slides = {entry["slide_id"] for label in chosen(run2)["buckets"].values() for key, entry in label.items() if key != "reasons" and entry}
    assert slides and not (slides & set(gen_world.test_slides))


def test_select_m1_blocked_without_trained_model(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    synthetic_only = select_m1(gen_world, runs, run_dir)  # the registered model is a synthetic_test_fixture, no flag
    assert synthetic_only.returncode == 2 and stderr_error(synthetic_only)["error"] == "no_trained_model"
    unregistered = select_m1(gen_world, runs, run_dir, model_id="no_such_model")
    assert unregistered.returncode == 2 and stderr_error(unregistered)["error"] == "no_trained_model"
    assert not (run_dir / "m1_sources.json").exists()
    flagged = select_m1(gen_world, runs, run_dir, "--allow-synthetic-m1")
    assert flagged.returncode == 0, flagged.stderr
    assert chosen(run_dir)["m1_provenance"] == "synthetic_test_fixture"
    runs2 = tmp_path / "runs2"
    trained = init_run(gen_world, runs2)
    assert select_m1(gen_world, runs2, trained, model_id=TRAINED_MODEL_ID).returncode == 0
    assert chosen(trained)["m1_provenance"] == "trained_on_labeled_data"


def test_select_m1_buckets_high_low_mispredicted_and_na(gen_world: GenWorld, tmp_path: Path) -> None:
    from wsi_ai.inference.results import load_inference_result, model_confidence

    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    selected = select_m1(gen_world, runs, run_dir, model_id=TRAINED_MODEL_ID)
    assert selected.returncode == 0, selected.stderr
    buckets = chosen(run_dir)["buckets"]
    expected = {
        ("LUAD", "high"): "GEN-DEV-01",  # not the stale 0.97 result and not the 0.99 test slide
        ("LUAD", "low"): "GEN-DEV-02",
        ("LUAD", "mispredicted"): "GEN-DEV-05",  # true LUAD, predicted LUSC
        ("LUSC", "high"): "GEN-DEV-03",
        ("LUSC", "low"): "GEN-DEV-04",
    }
    for (label, bucket), slide in expected.items():
        entry = buckets[label][bucket]
        assert entry["slide_id"] == slide, (label, bucket)
        result = load_inference_result(gen_world.processed_dir, slide, entry["inference_id"])
        assert result is not None
        assert (entry["value"], entry["calibrated"]) == model_confidence(result), "the confidence is read through model_confidence only"
    assert buckets["LUAD"]["high"]["predicted_class"] == "LUAD" and buckets["LUAD"]["mispredicted"]["predicted_class"] == "LUSC"
    # No LUSC slide was predicted LUAD: nothing is fabricated, the bucket is null with a reason.
    assert buckets["LUSC"]["mispredicted"] is None and buckets["LUSC"]["reasons"] == {"mispredicted": "not_available"}
    assert buckets["LUAD"]["reasons"] == {}


def test_select_m1_requires_current_pipeline_version(gen_world: GenWorld, tmp_path: Path) -> None:
    from wsi_ai.inference.results import INFERENCE_PIPELINE_VERSION

    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    selected = select_m1(gen_world, runs, run_dir, model_id=TRAINED_MODEL_ID)
    assert selected.returncode == 0, selected.stderr
    printed = json.loads(selected.stdout)
    assert printed["skipped"] == {"stale_pipeline_version": 1}, "the 1.0.0 result of GEN-DEV-06 is skipped, not chosen"
    entries = [e for label in chosen(run_dir)["buckets"].values() for k, e in label.items() if k != "reasons" and e]
    assert all(e["pipeline_version"] == INFERENCE_PIPELINE_VERSION for e in entries)
    assert "GEN-DEV-06" not in {e["slide_id"] for e in entries}


def test_m1_sources_written_to_run_dir_not_config(gen_world: GenWorld, tmp_path: Path) -> None:
    config_before = gen_world.world.config_path.read_bytes()
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    selected = select_m1(gen_world, runs, run_dir, model_id=TRAINED_MODEL_ID)
    assert selected.returncode == 0, selected.stderr
    sources = run_dir / "m1_sources.json"
    assert chosen(run_dir)["schema"] == "m1-sources/1.0" and "inf_" in sources.read_text(encoding="utf-8")
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["m1_sources_sha256"] == hashlib.sha256(sources.read_bytes()).hexdigest()
    assert manifest["m1_provenance"] == "trained_on_labeled_data"
    assert manifest["status"] == "running" and manifest["kind"] == "ragdev", "the manifest is updated, not replaced"
    assert "inf_" not in json.dumps(manifest) and "GEN-DEV" not in json.dumps(manifest), "only the sha256 and the provenance reach the manifest"
    assert gen_world.world.config_path.read_bytes() == config_before and b"inf_" not in config_before
    assert json.loads(selected.stdout)["m1_sources_sha256"] == manifest["m1_sources_sha256"]


def test_m1_sources_accepted_by_retrieve(gen_world: GenWorld, tmp_path: Path) -> None:
    """The shape select-m1 writes is the one ``retrieve`` reads, and the synthetic writer of 17-11 keeps the same required keys."""
    from wsi_ai.evaluation.testing.rag_world import write_synthetic_m1_sources

    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    retrieved = cli(gen_world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "R3", DRY)
    assert retrieved.returncode == 0, retrieved.stderr
    ours = chosen(run_dir)
    theirs = json.loads(write_synthetic_m1_sources(init_run(gen_world, tmp_path / "runs2")).read_text(encoding="utf-8"))
    assert ours["schema"] == theirs["schema"] and set(theirs) <= set(ours)
    for label in ("LUAD", "LUSC"):
        for bucket in ("high", "low"):
            assert {"value", "calibrated", "inference_id", "slide_id", "model_id"} <= set(ours["buckets"][label][bucket])
            assert {"value", "calibrated", "inference_id", "slide_id", "model_id"} <= set(theirs["buckets"][label][bucket])
        assert ours["buckets"][label]["mispredicted"] is None or isinstance(ours["buckets"][label]["mispredicted"], dict)


def test_select_m1_refuses_to_change_records_after_rows_exist(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    assert generate(gen_world, runs, run_dir, "--conditions", "R3").returncode == 0
    same = select_m1(gen_world, runs, run_dir, "--allow-synthetic-m1")
    assert same.returncode == 0, "the identical selection is idempotent"
    gen_world.add_result("GEN-DEV-01", model_id=SYNTHETIC_MODEL_ID, predicted="LUAD", confidence=0.995)
    changed = select_m1(gen_world, runs, run_dir, "--allow-synthetic-m1")
    assert changed.returncode == 2 and stderr_error(changed)["error"] == "config_drift"
