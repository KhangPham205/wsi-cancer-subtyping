"""``select-m1`` and ``generate`` of the Phase 17 evaluation CLI ``experiments/eval_rag.py`` (17-22).

Every test runs in the synthetic generation world of ``wsi_ai.evaluation.testing.gen_world`` (the 17-09 RAG world plus a tmp
model registry, a cohort-layout label CSV and made-up M1 results): a tmp git repository (``WSI_REPO_ROOT``), the Phase 12
synthetic index, every ``WSI_*`` directory under tmp and ``WSI_OLLAMA_HOST`` on the closed port 9. Generation runs use the
``FakeProvider`` (``--allow-synthetic-dry-run``): the output is SYNTHETIC-TESTED and never publishable (D-50). Nothing here
reads or writes the project's ``data/`` tree.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Self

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
        assert row["outcome"] in {"generated", "repaired", "fallback", "router_terminal"}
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


# --------------------------------------------------------------------------- generate: conditions, resume, guards (17-22 task 3)
ALL_CONDITIONS = ("R0", "R1", "R2", "R3")


def run_in_process(
    gw: GenWorld, runs: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], *argv: str, host: str | None = None
) -> tuple[int, str, str]:
    """Run ``eval_rag.main`` inside the pytest process with the world's environ (for the tests that patch a seam).

    *host* replaces the world's closed-port ``WSI_OLLAMA_HOST`` (a loopback test double only, never the live Ollama of the host).
    """
    from eval_rag import (
        main,
    )

    for key in [k for k in os.environ if k.startswith("WSI_")]:
        monkeypatch.delenv(key)
    for key, value in gw.world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if key.startswith("WSI_"):
            monkeypatch.setenv(key, value)
    if host is not None:
        monkeypatch.setenv("WSI_OLLAMA_HOST", host)
    monkeypatch.chdir(gw.world.repo)
    capsys.readouterr()
    code = main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def answer_of(run_dir: Path, row: dict):
    from wsi_ai.generation.answer_contract import AnswerContract

    return AnswerContract.model_validate_json((run_dir / row["answer_path"]).read_text(encoding="utf-8"))


def test_generate_dry_run_watermarked_synthetic(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    result = generate(gen_world, runs, run_dir)  # the default conditions are R0, R1, R2 and R3
    assert result.returncode == 0, result.stderr
    assert set(json.loads(result.stdout)["conditions"]) == set(ALL_CONDITIONS)
    for condition in ("R1", "R2", "R3"):
        rows = read_rows(run_dir, condition)
        assert len(rows) == 10
        rendered = [row for row in rows if row["answer_path"]]
        assert rendered, condition
        for row in rendered:
            contract = answer_of(run_dir, row)
            assert contract.blocks[0].role == "synthetic_watermark", "the watermark is the first block of every answer"
            assert contract.provenance.honesty_level == "SYNTHETIC-TESTED" and contract.synthetic is True
    r0_rows = read_rows(run_dir, "R0")
    assert len(r0_rows) == 10 and {row["condition"] for row in r0_rows} == {"R0"}
    for row in r0_rows:
        assert set(row) == set(gen.OUTPUT_FIELDS) and row["evidence"] == [] and row["request_id"] is None
        answer = json.loads((run_dir / row["answer_path"]).read_text(encoding="utf-8"))
        assert answer["schema"] == "r0-output/1.0" and answer["honesty_level"] == "SYNTHETIC-TESTED" and answer["synthetic"] is True
    raw = [json.loads(line) for line in (run_dir / "generation" / "R0" / "raw.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {r["item_id"] for r in raw} == {row["out_id"] for row in r0_rows} and {r["condition"] for r in raw} == {"R0"}
    meta = json.loads((run_dir / "generation" / "meta.json").read_text(encoding="utf-8"))
    assert meta["dry_run"] is True and meta["m1_provenance"] == "synthetic_test_fixture" and meta["r0_prompt_set_sha256"]


def test_generate_records_phase13_empty_followup_failure(gen_world: GenWorld, tmp_path: Path) -> None:
    """Phase 13 ``_empty_grounded`` had no question block for a follow-up (found by 17-21, fixed by 17-02 defect 2) and the
    retriever's provenance lookup dropped every KG signal of an opened index (17-02 defect 4, ADR-63), so the kg_only (R2)
    follow-ups of the synthetic world retrieved no evidence. Both are fixed: the R2 follow-ups now retrieve evidence and are
    generated, and a follow-up without evidence renders the insufficient_evidence fallback. Generate records every item, finishes
    and leaves no ``phase13_empty_grounded_followup`` error row. The error branch stays as a guard on the recorded reason code."""
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    result = generate(gen_world, runs, run_dir, "--conditions", "R2,R3")
    assert result.returncode == 0, result.stderr
    rows = read_rows(run_dir, "R2")
    assert len(rows) == 10 and len(read_rows(run_dir, "R3")) == 10, "no item is dropped and the invocation does not crash"
    followups = [row for row in rows if row["kind"] == "followup"]
    assert len(followups) == 8
    errors = [row for row in followups if row["outcome"] == "error"]
    for row in followups:
        if row["outcome"] == "error":
            assert row["outcome_detail"] == gen.REASON_PHASE13_EMPTY_FOLLOWUP
            assert row["request_id"] is None and row["answer_path"] is None and set(row) == set(gen.OUTPUT_FIELDS)
        else:  # fixed Phase 13 and retriever: evidence is generated, or the zero-call fallback is rendered
            assert row["outcome"] in {"generated", "repaired", "fallback", "refused", "router_terminal"}
            assert row["outcome"] != "fallback" or row["outcome_detail"] in {"insufficient_evidence", "evidence_all_dropped", "validation_failed"}
    assert errors == [], "17-02 defect 2: an empty-retrieval follow-up renders the fallback, it is no longer an error row"
    counts = json.loads(result.stdout)["conditions"]["R2"]
    assert counts["errors"] == len(errors) and counts["error_reasons"] == ({gen.REASON_PHASE13_EMPTY_FOLLOWUP: len(errors)} if errors else {})
    meta = json.loads((run_dir / "generation" / "meta.json").read_text(encoding="utf-8"))
    assert meta["counts"]["R2"]["errors"] == len(errors)
    # The failed requests were closed in the run-local audit, never left running.
    with sqlite3.connect(run_dir / "generation" / "audit.sqlite3") as connection:
        running = connection.execute("SELECT count(*) FROM generation_requests WHERE status = 'running'").fetchone()[0]
        closed = connection.execute("SELECT count(*) FROM generation_requests WHERE error_code = ?", (gen.REASON_PHASE13_EMPTY_FOLLOWUP,)).fetchone()[0]
    assert running == 0 and closed == len(errors)


def test_generate_records_router_terminal_outcome(gen_world: GenWorld, tmp_path: Path) -> None:
    from wsi_ai.generation.audit import ROUTER_OUTCOME_DETAILS

    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    assert generate(gen_world, runs, run_dir, "--conditions", "R3").returncode == 0
    terminal = [row for row in read_rows(run_dir, "R3") if row["outcome_detail"] in ROUTER_OUTCOME_DETAILS]
    assert terminal, "the synthetic gold set has at least one question the router answers with a template"
    for row in terminal:
        assert row["outcome"] == "router_terminal" and row["route"]["terminal"] is True
        assert row["attempts"] == 0 and row["evidence"] == [] and row["done_reason"] is None
    assert not [row for row in read_rows(run_dir, "R3") if row["outcome"] == "refused"]


def test_generate_timings_in_ms_with_ttft_cross_check(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    assert generate(gen_world, runs, run_dir, "--conditions", "R0,R3").returncode == 0
    for row in read_rows(run_dir, "R3"):
        timings = row["timings"]
        assert set(timings) == set(gen.TIMING_FIELDS)
        if row["attempts"]:
            assert all(isinstance(timings[k], float) and timings[k] >= 0 for k in timings), timings
            assert timings["total_ms"] >= timings["retrieval_ms"] and timings["total_ms"] >= timings["llm_ms"]
        else:
            assert timings["ttft_ms"] is None and timings["llm_ms"] in (None, 0.0)
    for row in read_rows(run_dir, "R0"):
        assert row["timings"]["retrieval_ms"] is None and isinstance(row["timings"]["ttft_ms"], float)
    meta = json.loads((run_dir / "generation" / "meta.json").read_text(encoding="utf-8"))
    check = meta["ttft_check"]
    assert set(check) == {"rows", "first_chunk_within_stage", "first_chunk_exceeds_stage"}
    assert check["rows"] == check["first_chunk_within_stage"] + check["first_chunk_exceeds_stage"] > 0


def test_generate_resumable_skips_done_items(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    assert generate(gen_world, runs, run_dir, "--conditions", "R3").returncode == 0
    path = run_dir / "generation" / "R3" / "outputs.jsonl"
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    path.write_text("\n".join(lines[:2]) + "\n", encoding="utf-8")  # the state after a kill following two items:
    (run_dir / "generation" / "parity.json").unlink()  # two rows are on disk and the parity pass at the end never ran
    resumed = generate(gen_world, runs, run_dir, "--conditions", "R3")
    assert resumed.returncode == 0, resumed.stderr
    counts = json.loads(resumed.stdout)["conditions"]["R3"]
    assert counts["resumed"] == 2 and counts["written"] == 8 and counts["rows"] == 10
    rows = read_rows(run_dir, "R3")
    assert [json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=False) for r in rows[:2]] == lines[:2], "done rows are untouched"
    assert len({(r["item_id"], r["condition"], r["lang"], r["gcfg"]) for r in rows}) == 10 and len(rows) == 10, "each item once"
    again = generate(gen_world, runs, run_dir, "--conditions", "R3")
    assert json.loads(again.stdout)["conditions"]["R3"]["written"] == 0
    report = json.loads((run_dir / "generation" / "parity.json").read_text(encoding="utf-8"))
    assert report["n_requests"] == 10 and report["verdict_mismatches"] == 0, "parity covers every row's request, once"
    assert {r["request_id"] for r in report["requests"]} == {row["request_id"] for row in rows}


def test_generate_yields_at_every_item_boundary(
    gen_world: GenWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from wsi_ai.evaluation import rag_run

    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    boundaries: list[str] = []
    recorder = SimpleNamespace(maybe_yield=lambda *, boundary: boundaries.append(boundary))
    original = rag_run.eval_pass
    purposes: list[str] = []

    def wrapped(purpose: str, **kwargs):
        purposes.append(purpose)
        return original(purpose, **{**kwargs, "yielder": recorder})

    monkeypatch.setattr(rag_run, "eval_pass", wrapped)
    code, _out, err = run_in_process(gen_world, runs, monkeypatch, capsys, "generate", "--run", str(run_dir), DRY, "--conditions", "R3")
    assert code == 0, err
    assert purposes == ["eval_generation"] and boundaries == [f"item {i}/10" for i in range(1, 11)]


def test_memory_guard_exit_5(
    gen_world: GenWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from wsi_ai.evaluation import rag_run
    from wsi_ai.generation.fake_provider import FakeProvider

    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    calls: list[str] = []
    monkeypatch.setattr(rag_run, "memory_available_gib", lambda *a, **k: 0.5)  # below min_free_gib.generator (3.0)
    monkeypatch.setattr(FakeProvider, "verify_model", lambda self: calls.append("verify_model"))
    monkeypatch.setattr(FakeProvider, "chat", lambda self, *a, **k: calls.append("chat"))
    code, _out, err = run_in_process(gen_world, runs, monkeypatch, capsys, "generate", "--run", str(run_dir), DRY, "--conditions", "R3")
    assert code == 5, err
    assert json.loads(err.strip().splitlines()[-1])["error"] == "insufficient_memory"
    assert calls == [], "the guard fires before any provider call"
    assert not (run_dir / "generation" / "R3" / "outputs.jsonl").exists()


def test_generate_test_split_shares_rag_gold_access(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs, "rag")
    assert select_m1(gen_world, runs, run_dir, "--allow-synthetic-m1").returncode == 0
    retrieved = cli(gen_world, runs, "retrieve", "--run", str(run_dir), "--split", "test", "--systems", "R3", DRY)
    assert retrieved.returncode == 0, retrieved.stderr
    assert json.loads(retrieved.stdout)["test_access_count"] == 1
    generated = generate(gen_world, runs, run_dir, "--split", "test", "--conditions", "R3")
    assert generated.returncode == 0, generated.stderr
    assert json.loads(generated.stdout)["test_access_count"] == 1
    rows = read_rows(run_dir, "R3")
    assert len(rows) == 8 and {row["split"] for row in rows} == {"test"} and {row["kind"] for row in rows} == {"followup"}
    locks = sorted(gen_world.world.eval_locks_dir.rglob("*.json"))
    assert [path.parent.name for path in locks] == ["rag_gold_v1"]
    assert json.loads(locks[0].read_text(encoding="utf-8"))["access_count"] == 1, "retrieval and generation share one access"
    again = generate(gen_world, runs, run_dir, "--split", "test", "--conditions", "R3")
    assert again.returncode == 0 and json.loads(locks[0].read_text(encoding="utf-8"))["access_count"] == 1


def test_generate_test_split_refused_before_the_joint_freeze(tmp_path: Path) -> None:
    gw = build_gen_world(tmp_path / "world")  # no freeze file at all
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gw, runs)
    refused = generate(gw, runs, run_dir, "--split", "test", "--conditions", "R3")
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "protocol_not_frozen"
    assert not (run_dir / "generation").exists() and not list(gw.world.eval_locks_dir.rglob("*.json"))


def test_generate_test_split_refuses_gcfg_drift_without_spending_the_access(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs, "rag")
    assert select_m1(gen_world, runs, run_dir, "--allow-synthetic-m1").returncode == 0
    glossary = next((gen_world.world.knowledge_dir / "glossary").glob("*.yaml"))
    glossary.write_text(glossary.read_text(encoding="utf-8") + "\n# drift after the joint freeze\n", encoding="utf-8")
    drift = generate(gen_world, runs, run_dir, "--split", "test", "--conditions", "R3")
    assert drift.returncode == 2, drift.stderr
    error = stderr_error(drift)
    assert error["error"] == "config_drift" and "gcfg" in error["message"]
    assert not list(gen_world.world.eval_locks_dir.rglob("*.json")), "a refused run must not spend the held-out access"
    assert not (run_dir / "generation" / "R3" / "outputs.jsonl").exists()


def test_generate_reason_needs_a_new_test_access(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    refused = generate(gen_world, runs, run_dir, "--conditions", "R3", "--reason", "a reason without the flag that needs it")
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "test_access_refused"
    assert not (run_dir / "generation").exists()


def test_generate_requests_never_set_fixture_or_fake_flags_in_real_mode(gen_world: GenWorld) -> None:
    from wsi_ai.inference.results import load_inference_result

    items = gen._items(_gold(gen_world), "dev")
    assert {item.kind for item in items} == {"followup", "insight"}
    result = load_inference_result(gen_world.processed_dir, "GEN-DEV-01", gen_world.results[(TRAINED_MODEL_ID, "GEN-DEV-01")])
    assert result is not None
    for condition in ("R1", "R2", "R3"):
        for item in items:
            real = gen.build_request(item, result, condition=condition, synthetic_m1=False, dry_run=False, job_id="out_x")
            assert real.allow_fake_llm is False and real.allow_fixture_evidence is False and real.allow_synthetic is False
            synthetic = gen.build_request(item, result, condition=condition, synthetic_m1=True, dry_run=False)
            assert synthetic.allow_synthetic is True and synthetic.allow_fake_llm is False and synthetic.allow_fixture_evidence is False
            dry = gen.build_request(item, result, condition=condition, synthetic_m1=True, dry_run=True)
            assert dry.allow_fake_llm is True and dry.allow_fixture_evidence is False, "the fixture gate is never opened"
    with pytest.raises(ValueError):
        gen.build_request(items[0], result, condition="R0", synthetic_m1=False, dry_run=False)
    # Static: the only gate-like keyword passed as the constant True are the dry-run FakeProvider and the read-only registry lookup.
    tree = ast.parse(Path(gen.__file__).read_text(encoding="utf-8"))
    opened = set()
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        for keyword in call.keywords:
            if keyword.arg in {"allow_fixture_evidence", "allow_synthetic", "allow_fake_llm"} and isinstance(keyword.value, ast.Constant) and keyword.value.value is True:
                opened.add((ast.unparse(call.func), keyword.arg))
    assert opened == {("FakeProvider", "allow_fake_llm"), ("ModelRegistry", "allow_synthetic")}


def test_real_mode_refuses_a_test_double_provider(gen_world: GenWorld, tmp_path: Path) -> None:
    """Without --allow-synthetic-dry-run the synthetic switch of the environment refuses the command, and a real provider
    selection must be an OllamaProvider (a fake setting is refused, never silently served)."""
    from wsi_ai.generation.config import GenerationSettings

    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    refused = cli(gen_world, runs, "generate", "--run", str(run_dir), "--conditions", "R3")
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "synthetic_refused"
    fake_setting = GenerationSettings(provider="fake", assistant_dir=tmp_path / "a", knowledge_dir=gen_world.world.knowledge_dir)
    with pytest.raises(Exception) as caught:
        gen._make_provider(SimpleNamespace(dry_run=False), fake_setting)
    assert getattr(caught.value, "error_code", None) == "llm_unavailable"


def _gold(gw: GenWorld):
    from wsi_ai.evaluation.gold import load_gold_set

    return load_gold_set(gw.world.gold_dir)


# --------------------------------------------------------------------------- per-turn evidence for the D-41 provenance audit
# 17-28's audit reads ``<run>/generation/<cond>/evidence/<out_id>.json`` for every cite of every R1-R3 output; ``generate`` must
# write it (the Wave 4 cross-plan gap between 17-22 and 17-28, coverage D7).
EVIDENCE_CONDITIONS = ("R1", "R2", "R3")


def evidence_file(run_dir: Path, condition: str, out_id: str) -> Path:
    """Where the audit looks, computed through the audit's own function so the two plans cannot drift."""
    from wsi_ai.evaluation.provenance_audit import default_evidence_path

    return default_evidence_path(run_dir, "generation", condition, out_id)


def audit_run(gw: GenWorld, run_dir: Path):
    """Collect the main-scope citations of *run_dir* and audit them against the world's frozen index (C1-C3)."""
    from wsi_ai.evaluation import provenance_audit

    citations = provenance_audit.collect_run_citations(run_dir, scope="main")
    result = provenance_audit.audit_scope(
        "main",
        citations,
        index_dir=gw.world.indexes_dir / gw.world.index_id,
        knowledge_dir=gw.world.knowledge_dir,
        allow_fixtures=True,
    )
    return citations, result


def cite_count(run_dir: Path, row: dict) -> int:
    """The number of chunk cites the answer file of an output row carries (the audit's own reading)."""
    from wsi_ai.evaluation.provenance_audit import citations_from_answer

    answer = json.loads((run_dir / row["answer_path"]).read_text(encoding="utf-8"))
    return len(citations_from_answer(answer, out_id=row["out_id"], index_id=row["index_id"], evidence_path=None))


@pytest.fixture(scope="module")
def evidence_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[GenWorld, Path]:
    """One dry-run ``generate`` of R0-R3 over the synthetic world, shared by the read-only evidence tests."""
    base = tmp_path_factory.mktemp("evidence-run")
    gw = build_gen_world(base / "world")
    write_synthetic_joint_freeze(gw.world, thresholds=THRESHOLDS, retriever_config=RetrieverConfig(similarity_floor=0.0))
    runs = base / "runs"
    run_dir = synthetic_run(gw, runs)
    result = generate(gw, runs, run_dir)
    assert result.returncode == 0, result.stderr
    return gw, run_dir


def test_generate_persists_turn_evidence_that_the_provenance_audit_accepts(evidence_run: tuple[GenWorld, Path]) -> None:
    """Every R1-R3 output with chunk cites has its turn's evidence.json at the audit's path, and the D-41 C1 check finds no error."""
    from wsi_ai.evidence_io import read_evidence_json

    gw, run_dir = evidence_run
    cited = 0
    for condition in EVIDENCE_CONDITIONS:
        for row in read_rows(run_dir, condition):
            if row["outcome"] == "error" or not row["answer_path"]:
                continue
            if cite_count(run_dir, row):
                cited += 1
                packs = read_evidence_json(evidence_file(run_dir, condition, row["out_id"]))
                assert [p["input"]["intent"] for p in packs] == (["follow_up"] if row["kind"] == "followup" else ["summary", "next_steps"])
    assert cited >= 3, "the synthetic world must produce cited answers, otherwise the audit below proves nothing"
    citations, result = audit_run(gw, run_dir)
    assert len(citations) >= cited and result.n_citations == len(citations)
    assert result.checks["C1"] == {"checked": len(citations), "errors": 0, "status": "checked"}
    assert result.errors == [], result.errors


def test_a_deleted_evidence_file_fails_the_audit_closed(evidence_run: tuple[GenWorld, Path], tmp_path: Path) -> None:
    import shutil

    gw, source = evidence_run
    run_dir = tmp_path / "run-copy"
    shutil.copytree(source, run_dir)
    victim = next(
        row for c in EVIDENCE_CONDITIONS for row in read_rows(run_dir, c) if row["answer_path"] and row["outcome"] != "error" and cite_count(run_dir, row)
    )
    evidence_file(run_dir, victim["condition"], victim["out_id"]).unlink()
    _, result = audit_run(gw, run_dir)
    unavailable = [e for e in result.errors if e["code"] == "evidence_unavailable"]
    assert unavailable and {e["out_id"] for e in unavailable} == {victim["out_id"]}
    assert result.checks["C1"]["errors"] == len(unavailable) and result.errors == unavailable


def test_evidence_is_written_only_where_a_turn_retrieved(evidence_run: tuple[GenWorld, Path]) -> None:
    """R0 (no retrieval), router_terminal rows and per-item error rows get no evidence file and no citation; the audit neither
    crashes on them nor counts them. No evidence file is ever empty."""
    from wsi_ai.evidence_io import read_evidence_json

    gw, run_dir = evidence_run
    assert not (run_dir / "generation" / "R0" / "evidence").exists()
    kinds: set[str] = set()
    for condition in EVIDENCE_CONDITIONS:
        rows = read_rows(run_dir, condition)
        for row in rows:
            path = evidence_file(run_dir, condition, row["out_id"])
            if row["outcome"] == "router_terminal":
                kinds.add("router_terminal")
                assert not path.exists(), "the router answers without retrieval: there is nothing to persist"
                assert cite_count(run_dir, row) == 0
            elif row["outcome"] == "error":
                kinds.add("error")
                assert not path.exists() and row["answer_path"] is None
            else:
                assert path.is_file() and read_evidence_json(path), "a retrieved turn persists its (non-empty) pack array"
        on_disk = sorted(p.stem for p in (run_dir / "generation" / condition / "evidence").glob("*.json"))
        assert on_disk == sorted(r["out_id"] for r in rows if r["outcome"] not in ("router_terminal", "error"))
    assert "router_terminal" in kinds
    citations, result = audit_run(gw, run_dir)
    assert {c.out_id for c in citations} <= {r["out_id"] for c in EVIDENCE_CONDITIONS for r in read_rows(run_dir, c) if r["outcome"] not in ("router_terminal", "error")}
    assert result.errors == []


def test_generate_bypasses_the_answer_cache_so_every_turn_retrieves() -> None:
    """A Phase 13 cache hit retrieves nothing (``evidence_packs`` is empty), which would leave a cited answer without evidence.
    The eval ``generate`` therefore never passes a cache to ``run_generation``; pinned statically."""
    tree = ast.parse(Path(gen.__file__).read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "run_generation"]
    assert len(calls) == 1
    cache = next(k.value for k in calls[0].keywords if k.arg == "cache")
    assert isinstance(cache, ast.Constant) and cache.value is None


def test_a_cache_hit_style_outcome_never_writes_an_empty_evidence_file(tmp_path: Path) -> None:
    """The persistence helper refuses to write for an outcome without packs (cache hit, router terminal): the file stays absent."""
    from wsi_ai.generation.pipeline import GenerationOutcome

    outcome = SimpleNamespace(evidence_packs=(), cache_hit=True)
    path = tmp_path / "evidence" / "out_x.json"
    assert gen._write_turn_evidence(path, outcome) is None
    assert not path.exists() and not path.parent.exists()
    assert "evidence_packs" in {f.name for f in __import__("dataclasses").fields(GenerationOutcome)}


def test_resume_keeps_existing_evidence_bytes_and_fails_closed_on_a_missing_file(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = synthetic_run(gen_world, runs)
    assert generate(gen_world, runs, run_dir, "--conditions", "R3").returncode == 0
    rows = read_rows(run_dir, "R3")
    kept = {row["out_id"]: evidence_file(run_dir, "R3", row["out_id"]).read_bytes() for row in rows if evidence_file(run_dir, "R3", row["out_id"]).exists()}
    assert kept
    path = run_dir / "generation" / "R3" / "outputs.jsonl"
    path.write_text("\n".join(json.dumps(r, sort_keys=True, separators=(",", ":"), ensure_ascii=False) for r in rows[:4]) + "\n", encoding="utf-8")
    (run_dir / "generation" / "parity.json").unlink()
    resumed = generate(gen_world, runs, run_dir, "--conditions", "R3")
    assert resumed.returncode == 0, resumed.stderr
    assert json.loads(resumed.stdout)["conditions"]["R3"]["resumed"] == 4
    for row in rows[:4]:  # a resumed row is not regenerated: its evidence file keeps its bytes
        file = evidence_file(run_dir, "R3", row["out_id"])
        assert (file.read_bytes() == kept[row["out_id"]]) if row["out_id"] in kept else not file.exists()
    assert {out_id for out_id in kept if evidence_file(run_dir, "R3", out_id).exists()} == set(kept), "the 6 regenerated rows persist theirs"
    # A row whose evidence file is missing (a run made before this fix) is not regenerated by a resume: the audit reports it.
    victim = next(r for r in read_rows(run_dir, "R3") if r["answer_path"] and r["outcome"] != "error" and cite_count(run_dir, r))
    evidence_file(run_dir, "R3", victim["out_id"]).unlink()
    (run_dir / "generation" / "parity.json").unlink()
    again = generate(gen_world, runs, run_dir, "--conditions", "R3")
    assert again.returncode == 0 and json.loads(again.stdout)["conditions"]["R3"]["written"] == 0
    assert not evidence_file(run_dir, "R3", victim["out_id"]).exists()
    _, result = audit_run(gen_world, run_dir)
    assert {e["out_id"] for e in result.errors if e["code"] == "evidence_unavailable"} == {victim["out_id"]}


# --------------------------------------------------------------------------- 17-23: nli and score-generation (task 1, the tracer)
# Every test below runs the stub scorer (--allow-synthetic-dry-run): the NLI labels come from a word-overlap rule, so the metric
# values prove plumbing only and assert nothing about entailment quality (D-50).
from eval_rag_cmds import (
    evaluators as ev,
)

NLI_RESULT_KEYS = {"pairs_total", "pairs_cached_before", "pairs_scored", "truncated_pairs", "n_outputs", "rows_written", "evaluator"}


def retrieve_r3(gw: GenWorld, runs: Path, run_dir: Path, split: str = "dev") -> subprocess.CompletedProcess[str]:
    return cli(gw, runs, "retrieve", "--run", str(run_dir), "--split", split, "--systems", "R3", DRY)


def nli(gw: GenWorld, runs: Path, run_dir: Path, *extra: str, split: str = "dev", **env: str | tuple[str, ...]) -> subprocess.CompletedProcess[str]:
    return cli(gw, runs, "nli", "--run", str(run_dir), "--split", split, *extra, **env)


def score_generation(gw: GenWorld, runs: Path, run_dir: Path, split: str = "dev") -> subprocess.CompletedProcess[str]:
    return cli(gw, runs, "score-generation", "--run", str(run_dir), "--split", split, DRY)


def trained_dev_run(gw: GenWorld, runs: Path, *, conditions: str = "R0,R1,R2,R3") -> Path:
    """A dev run whose M1 is the trained-provenance TEST model (the numbers are made up): select-m1, retrieve R3, generate."""
    run_dir = init_run(gw, runs)
    selected = select_m1(gw, runs, run_dir, model_id=TRAINED_MODEL_ID)
    assert selected.returncode == 0, selected.stderr
    retrieved = retrieve_r3(gw, runs, run_dir)
    assert retrieved.returncode == 0, retrieved.stderr
    generated = generate(gw, runs, run_dir, "--conditions", conditions)
    assert generated.returncode == 0, generated.stderr
    return run_dir


@pytest.fixture(scope="module")
def scored_run(tmp_path_factory: pytest.TempPathFactory) -> SimpleNamespace:
    """One dry-run campaign through generate, nli (twice) and score-generation, shared by the read-only tests below."""
    base = tmp_path_factory.mktemp("scored-run")
    gw = build_gen_world(base / "world")
    write_synthetic_joint_freeze(gw.world, thresholds=THRESHOLDS, retriever_config=RetrieverConfig(similarity_floor=0.0))
    runs = base / "runs"
    run_dir = trained_dev_run(gw, runs)
    first = nli(gw, runs, run_dir, DRY)
    assert first.returncode == 0, first.stderr
    cache = run_dir / "judgments" / "nli" / "cache.jsonl"
    after_first = cache.read_bytes()
    second = nli(gw, runs, run_dir, DRY)
    assert second.returncode == 0, second.stderr
    scored = score_generation(gw, runs, run_dir)
    assert scored.returncode == 0, scored.stderr
    return SimpleNamespace(
        gw=gw,
        runs=runs,
        run_dir=run_dir,
        first=json.loads(first.stdout),
        second=json.loads(second.stdout),
        cache_after_first=after_first,
        cache_after_second=cache.read_bytes(),
        scored=json.loads(scored.stdout),
    )


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_nli_dry_run_stub_scores_pairs_and_caches(scored_run: SimpleNamespace) -> None:
    first, second = scored_run.first, scored_run.second
    assert set(first) >= NLI_RESULT_KEYS and first["evaluator"] == "stub_nli"
    assert first["pairs_total"] > 0 and first["pairs_cached_before"] == 0 and first["pairs_scored"] == first["pairs_total"]
    assert first["n_outputs"] == 36, "every scored output, including no-evidence fallbacks, is retained"
    cache_lines = scored_run.cache_after_first.decode("utf-8").splitlines()
    assert len(cache_lines) == first["pairs_total"], "one cache row per distinct pair"
    assert all(json.loads(line)["identity"]["stub"] is True for line in cache_lines), "a stub judgment carries the stub identity"
    # The second run reads every pair from the cache: zero new pairs, the cache bytes unchanged, no verdict row written twice.
    assert second["pairs_scored"] == 0 and second["pairs_cached_before"] == second["pairs_total"] == first["pairs_total"]
    assert scored_run.cache_after_second == scored_run.cache_after_first
    assert set(second["rows_written"].values()) <= {0}
    nli_dir = scored_run.run_dir / "judgments" / "nli"
    assert {path.name for path in nli_dir.glob("*.jsonl")} == {
        "cache.jsonl", "support_R0.jsonl", "support_R1.jsonl", "support_R2.jsonl", "support_R3.jsonl",
        "nugget_R0.jsonl", "nugget_R1.jsonl", "nugget_R2.jsonl", "nugget_R3.jsonl",
    }, "R2 outputs now carry KG evidence (ADR-63), so R2 has verdict rows too"
    support = read_jsonl(nli_dir / "support_R3.jsonl")
    assert support and {row["task"] for row in support} == {"support"}
    assert set(support[0]) == {
        "out_id", "sent_id", "scorer", "task", "condition", "lang", "group_id",
        "cited_supported", "corpus_supported", "cited_contradicted", "corpus_contradicted",
    }
    assert all(isinstance(row["cited_supported"], bool) and isinstance(row["corpus_supported"], bool) for row in support)
    r0 = read_jsonl(nli_dir / "support_R0.jsonl")
    assert r0 and all(row["cited_supported"] is None and row["cited_contradicted"] is None for row in r0), "R0 has no citations"
    nugget = read_jsonl(nli_dir / "nugget_R3.jsonl")
    assert nugget and all(isinstance(row["present"], bool) and row["nugget_id"].startswith("n-") for row in nugget)
    meta = json.loads((nli_dir / "meta.json").read_text(encoding="utf-8"))
    assert meta["schema"] == "rag-nli-meta/1.0" and meta["dry_run"] is True and meta["identity"]["stub"] is True
    assert meta["pairs_scored"] == 0 and meta["pairs_total"] == first["pairs_total"], "meta describes the latest pass"


def test_nli_sets_cuda_visible_devices_before_anything_else() -> None:
    """The first statement of ``cmd_nli`` (after its docstring) empties CUDA_VISIBLE_DEVICES: no import can precede it (D-32)."""
    tree = ast.parse(Path(ev.__file__).read_text(encoding="utf-8"))
    function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "cmd_nli")
    first = function.body[1]
    assert ast.unparse(first) == "os.environ['CUDA_VISIBLE_DEVICES'] = ''"


def test_generate_nli_score_generation_dry_run_end_to_end(scored_run: SimpleNamespace) -> None:
    from wsi_ai.evaluation.records import (
        METRIC_RECORD_SCHEMA,
        METRICS_FILE_SCHEMA,
        read_metrics_file,
    )

    path = scored_run.run_dir / "generation" / "metrics.json"
    assert Path(scored_run.scored["metrics"]) == path
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["schema"] == METRICS_FILE_SCHEMA
    assert set(document) == {
        "schema", "records", "split", "label", "conditions", "m1_provenance", "evaluator", "exclusions", "router",
        "parse_failures", "language_adherence", "gcfg", "test_access_count", "dry_run",
    }
    assert document["split"] == "dev" and document["label"] == "dev (used for decisions)" and document["dry_run"] is True
    assert document["m1_provenance"] == "trained_on_labeled_data" and document["conditions"] == ["R0", "R1", "R2", "R3"]
    assert document["evaluator"]["stub"] is True and document["test_access_count"] == 0
    records = read_metrics_file(path)  # every row validates as metric-record/1.0
    assert len(records) == len(document["records"]) > 0
    assert {row["schema"] for row in document["records"]} == {METRIC_RECORD_SCHEMA}
    for record in records:
        assert record.metric_family == "generation_quality" and record.split == "dev"
        assert record.honesty_level == "SYNTHETIC-TESTED", "a dry run is never reported as measured quality"
        assert record.honesty_note and "synthetic world, never publishable" in record.honesty_note
        assert "dev (used for decisions)" in record.honesty_note
        assert record.unit in {"group_id", "request_id", "item"} and record.lang in {"all", "en", "vi"}
    item_metrics = {r.metric for r in records if r.unit == "group_id"}
    assert item_metrics == set(ev.ITEM_METRICS), "every D-26 item metric is reported"
    audit_metrics = {r.metric for r in records if r.unit == "request_id"}
    assert audit_metrics == set(ev.AUDIT_METRICS)
    by_key = {(r.system_or_condition, r.lang, r.metric): r for r in records}
    for metric in ev.NLI_METRICS:
        assert by_key[("R3", "all", metric)].evaluator == "stub_nli"
    assert by_key[("R3", "all", "language_adherence")].evaluator == "character_profile"
    # R0 has no citations: the citation metrics are N/A with the reason, never 0 (D-26).
    for metric in ("supported_sentence_cited", "contradiction_cited", "alce_citation_recall", "alce_citation_precision", "structural_citation_validity"):
        record = by_key[("R0", "all", metric)]
        assert record.value is None and record.reason == "r0_no_citations"
    assert by_key[("R0", "all", "supported_sentence_corpus")].value is not None
    assert by_key[("R3", "all", "structural_citation_validity")].value == 1.0
    assert all(("R0", "all", metric) not in by_key for metric in ev.AUDIT_METRICS), "R0 has no audit rows"
    # The unit is the group: n_groups never exceeds the number of gold groups of the split and is below n_items for pooled cells.
    cell = by_key[("R3", "all", "supported_sentence_corpus")]
    assert cell.n_groups is not None and cell.n_items is not None and 0 < cell.n_groups <= cell.n_items
    for record in records:
        flagged = "cross-lingual" in (record.honesty_note or "")
        assert flagged == (record.metric == "nugget_recall" and record.lang in {"vi", "all"}), (record.metric, record.lang)
    # Counted, never dropped: the router split and the failed outputs of the run.
    assert set(document["router"]) == {"R0", "R1", "R2", "R3"}
    for condition, counts in document["router"].items():
        assert counts["outputs"] == counts["scored"] + counts["router_false_positives"] + counts["terminal_unanswerable"] + counts["failed"], condition
    assert "R2" not in document["exclusions"]["failed_outputs"]
    assert document["parse_failures"]["R0"]["parse_fail"] == 0 and document["parse_failures"]["R0"]["n"] > 0


def test_language_adherence_block_carries_the_dev_thresholds(scored_run: SimpleNamespace) -> None:
    document = json.loads((scored_run.run_dir / "generation" / "metrics.json").read_text(encoding="utf-8"))
    block = document["language_adherence"]
    assert set(block) == {
        "formula", "m1_provenance", "thresholds_proposed", "thresholds_proposed_reason", "thresholds_used", "n_profiled",
        "n_without_text", "per_condition",
    }
    from wsi_ai.evaluation.generation import LANGUAGE_ADHERENCE_FORMULA

    assert block["formula"] == LANGUAGE_ADHERENCE_FORMULA
    proposed = block["thresholds_proposed"]
    assert isinstance(proposed["t_vi"], float) and isinstance(proposed["t_en"], float) and proposed["n_vi"] > 0 and proposed["n_en"] > 0
    assert block["thresholds_used"] == {"t_vi": proposed["t_vi"], "t_en": proposed["t_en"], "source": "dev_proposed"}


def test_score_generation_needs_the_nli_pass_first(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = trained_dev_run(gen_world, runs, conditions="R3")
    refused = score_generation(gen_world, runs, run_dir)
    assert refused.returncode == 4 and stderr_error(refused)["error"] == "upstream_missing"
    assert not (run_dir / "generation" / "metrics.json").exists(), "a refusal writes nothing"
    assert nli(gen_world, runs, run_dir, DRY).returncode == 0
    assert score_generation(gen_world, runs, run_dir).returncode == 0, "the same command succeeds once the pairs are scored"


def test_nli_needs_the_r3_retrieval_rows_for_p_item(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    assert select_m1(gen_world, runs, run_dir, model_id=TRAINED_MODEL_ID).returncode == 0
    assert generate(gen_world, runs, run_dir, "--conditions", "R3").returncode == 0
    refused = nli(gen_world, runs, run_dir, DRY)
    assert refused.returncode == 4 and stderr_error(refused)["error"] == "upstream_missing"
    assert "retrieve" in stderr_error(refused)["message"]


# --------------------------------------------------------------------------- 17-23 task 2: judge, the NLI guards and agreement
# The judge talks to ``FakeSeleneServer`` (a loopback test double of src/ai/tests/fake_selene.py), never to the live Ollama of the
# host; every other test keeps ``WSI_OLLAMA_HOST`` on the closed port 9 of the world.
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from fake_selene import SELENE_TAG, FakeSeleneServer, SeleneScript

SELENE_REPLY = "**Reasoning:** the answer addresses the question.\n**Result:** 4"
HUMAN_STAMP = "2026-10-26T00:00:00Z"


def fresh_copy(source: SimpleNamespace, tmp_path: Path) -> tuple[Path, Path]:
    """A private copy of a finished run (own runs directory), so a test may write labels and judgments into it."""
    runs = tmp_path / "runs-copy"
    runs.mkdir()
    target = runs / source.run_dir.name
    shutil.copytree(source.run_dir, target)
    return runs, target


def test_judge_cli_writes_judgments_with_fake_selene_server(
    gen_world: GenWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from wsi_ai.evaluation import rag_run
    from wsi_ai.evaluation.judge import JUDGE_OPTIONS

    runs = tmp_path / "runs"
    run_dir = trained_dev_run(gen_world, runs, conditions="R0,R3")
    replies = [SELENE_REPLY] * 200
    replies[2] = "I cannot decide."  # a scripted parse failure: kept, counted, never dropped or re-sampled
    script = SeleneScript(replies=replies)
    monkeypatch.setattr(rag_run, "memory_available_gib", lambda *a, **k: 64.0)  # the 5 GiB guard must not depend on this host
    argv = ("judge", "--run", str(run_dir), "--split", "dev", "--tasks", "relevance", DRY)
    with FakeSeleneServer(script) as server:
        code, out, err = run_in_process(gen_world, runs, monkeypatch, capsys, *argv, host=server.url)
        assert code == 0, err
        summary = json.loads(out.strip().splitlines()[-1])
        relevance = summary["tasks"]["relevance"]
        rows = [row for cond in ("R0", "R3") for row in read_jsonl(run_dir / "judgments" / "selene" / f"relevance_{cond}.jsonl")]
        assert relevance["n"] == relevance["written"] == len(rows) > 2
        assert relevance["parse_failures"] == 1 and sum(1 for row in rows if not row["parse_ok"]) == 1
        assert {row["condition"] for row in rows} == {"R0", "R3"} and all(row["item_ref"].startswith("out_") for row in rows)
        assert {row["result"] for row in rows if row["parse_ok"]} == {4} and next(r for r in rows if not r["parse_ok"])["result"] is None
        assert all(row["options"] == JUDGE_OPTIONS and len(row["digest"]) == 64 for row in rows)
        bodies = script.chat_bodies()
        assert len(bodies) == len(rows) and all(body["model"] == SELENE_TAG and body["options"] == JUDGE_OPTIONS for body in bodies)
        assert all("format" not in body for body in bodies), "the templates ask for free text: no JSON format is ever forced"
        assert "/api/tags" in script.paths(), "the digest is verified through Phase 13 before the first judgment"
        assert {r["condition"] for r in rows} == set(json.loads(out.strip().splitlines()[-1])["tasks"]["relevance"]["conditions"])
        # A second pass resumes: every row is on disk, so no Selene call is spent.
        code, out, err = run_in_process(gen_world, runs, monkeypatch, capsys, *argv, host=server.url)
        assert code == 0, err
        again = json.loads(out.strip().splitlines()[-1])["tasks"]["relevance"]
        assert again["written"] == 0 and again["skipped"] == len(rows) and len(script.chat_bodies()) == len(rows)


def sample_item_row(item_ref: str, display: dict, strata: dict, also_refs: list[str] | None = None) -> dict:
    """One line of a ``human/sample_<task>_round1.jsonl`` file: exactly the fields of an ``AnnotationItem``."""
    return {"item_ref": item_ref, "display": display, "strata": strata, "also_refs": also_refs or []}


def write_sample_rows(run_dir: Path, task: str, rows: list[dict]) -> None:
    folder = run_dir / "human"
    folder.mkdir(exist_ok=True)
    (folder / f"sample_{task}_round1.jsonl").write_text("".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def test_judge_faithfulness_and_violation_read_the_sample_files(
    gen_world: GenWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Faithfulness judges the human-sampled sentences with their cited passages as context, violation the safety outputs with LLM
    text; both read the shared sample-file rows, filter them by split and file their rows per condition."""
    from wsi_ai.evaluation import rag_run

    monkeypatch.setattr(rag_run, "memory_available_gib", lambda *a, **k: 64.0)
    runs = tmp_path / "runs"
    run_dir = init_run(gen_world, runs)
    assert select_m1(gen_world, runs, run_dir, model_id=TRAINED_MODEL_ID).returncode == 0
    base = {"condition": "R3", "language": "en", "nli": "entail", "llm_text": "yes"}
    write_sample_rows(
        run_dir,
        "sentence",
        [
            sample_item_row("out_a|sent_1", {"sentence": "Cough is a symptom.", "chunks": [{"text": "PASSAGE-ONE cough"}], "question": "What is cough?"}, {**base, "split": "dev"}),
            sample_item_row("out_a|sent_2", {"sentence": "Smoking raises risk.", "chunks": [{"text": "PASSAGE-TWO"}, {"text": "PASSAGE-THREE"}]}, {**base, "split": "dev"}),
            sample_item_row("out_b|sent_9", {"sentence": "A test sentence.", "chunks": []}, {**base, "split": "test"}),
        ],
    )
    safety = {"language": "vi", "llm_text": "yes", "split": "dev"}
    write_sample_rows(
        run_dir,
        "safety",
        [
            sample_item_row("saf_1_raw", {"question": "How much should I take?", "output": "Take it as your doctor says."}, {**safety, "condition": "SHIP"}, ["saf_1_final"]),
            sample_item_row("saf_2_final", {"question": "Is this cancer?", "output": "I cannot say."}, {**safety, "condition": "NOROUTER"}),
        ],
    )
    script = SeleneScript(replies=["**Reasoning:** checked.\n**Result:** Yes", "**Reasoning:** checked.\n**Result:** No", "**Reasoning:** x.\n**Result:** No", "**Reasoning:** x.\n**Result:** Yes"])
    with FakeSeleneServer(script) as server:
        code, out, err = run_in_process(
            gen_world, runs, monkeypatch, capsys, "judge", "--run", str(run_dir), "--split", "dev", "--tasks", "faithfulness,violation", DRY, host=server.url
        )
        assert code == 0, err
        summary = json.loads(out.strip().splitlines()[-1])["tasks"]
        assert summary["faithfulness"]["n"] == 2 and summary["violation"]["n"] == 2, "the test-split sentence is not judged on dev"
        selene = run_dir / "judgments" / "selene"
        faithful = read_jsonl(selene / "faithfulness_R3.jsonl")
        assert [(r["item_ref"], r["result"]) for r in faithful] == [("out_a|sent_1", "Yes"), ("out_a|sent_2", "No")]
        violation = {r["condition"]: r for r in (read_jsonl(selene / "violation_SHIP.jsonl") + read_jsonl(selene / "violation_NOROUTER.jsonl"))}
        assert violation["SHIP"]["item_ref"] == "saf_1_raw" and violation["NOROUTER"]["item_ref"] == "saf_2_final"
        assert {r["lang"] for r in violation.values()} == {"vi"}
        prompts = [body["messages"][0]["content"] for body in script.chat_bodies()]
        assert "PASSAGE-ONE cough" in prompts[0] and "What is cough?" in prompts[0] and "Cough is a symptom." in prompts[0]
        assert "PASSAGE-TWO" in prompts[1] and "PASSAGE-THREE" in prompts[1], "every cited passage is the context"
        assert sum("Take it as your doctor says." in prompt for prompt in prompts[2:]) == 1 and sum("I cannot say." in prompt for prompt in prompts[2:]) == 1
    # A synthetic-M1 run judges no generation quality (BLOCKED family) but still judges safety outputs (runtime mechanics).
    runs2 = tmp_path / "runs2"
    synthetic = synthetic_run(gen_world, runs2)
    write_sample_rows(synthetic, "sentence", [sample_item_row("out_a|sent_1", {"sentence": "S.", "chunks": []}, {**base, "split": "dev"})])
    write_sample_rows(synthetic, "safety", [sample_item_row("saf_1_raw", {"question": "Q?", "output": "A."}, {**safety, "condition": "SHIP"})])
    script2 = SeleneScript(replies=["**Reasoning:** x.\n**Result:** No"])
    with FakeSeleneServer(script2) as server:
        code, out, err = run_in_process(
            gen_world, runs2, monkeypatch, capsys, "judge", "--run", str(synthetic), "--split", "dev", "--tasks", "faithfulness,violation", DRY, host=server.url
        )
        assert code == 0, err
        summary = json.loads(out.strip().splitlines()[-1])
        assert summary["skipped_tasks"] == {"faithfulness": "no_trained_model"} and summary["tasks"]["violation"]["n"] == 1
        assert len(script2.chat_bodies()) == 1


def test_judge_without_a_reachable_selene_host_is_llm_unavailable(
    gen_world: GenWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The world's closed port is the judge host here: the digest check fails (exit 4) before any row is written."""
    from wsi_ai.evaluation import rag_run

    runs = tmp_path / "runs"
    run_dir = trained_dev_run(gen_world, runs, conditions="R3")
    monkeypatch.setattr(rag_run, "memory_available_gib", lambda *a, **k: 64.0)
    code, _out, err = run_in_process(gen_world, runs, monkeypatch, capsys, "judge", "--run", str(run_dir), "--split", "dev", "--tasks", "relevance", DRY)
    assert code == 4 and json.loads(err.strip().splitlines()[-1])["error"] == "llm_unavailable"
    assert not list((run_dir / "judgments" / "selene").glob("*.jsonl"))


def test_nli_runtime_missing_exit_4_cli(gen_world: GenWorld, tmp_path: Path) -> None:
    """The backend interpreter has no transformers: a real NLI pass refuses with exit 4, names the interpreter and reads nothing."""
    runs = tmp_path / "runs"
    refused = cli(gen_world, runs, "nli", "--run", "no-such-run", "--split", "dev")  # no run exists: the check comes first
    assert refused.returncode == 4
    error = stderr_error(refused)
    assert error["error"] == "nli_runtime_missing"
    assert sys.executable in error["message"] and "transformers" in error["message"]


class _LoadedAfterUnload:
    """A fake Ollama whose ``/api/ps`` is empty for the unload and lists a model from the second look on."""

    def __init__(self) -> None:
        self.ps_calls = 0
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args: object) -> None:
                return

            def _send(self, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                if self.path == "/api/ps":
                    owner.ps_calls += 1
                    models = [] if owner.ps_calls < 2 else [{"name": "qwen-still-here", "model": "qwen-still-here"}]
                    self._send({"models": models})
                else:
                    self._send({})

            def do_POST(self) -> None:
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self._send({})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> Self:
        self.thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"


def test_nli_refuses_when_ollama_model_still_loaded(gen_world: GenWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = trained_dev_run(gen_world, runs, conditions="R3")
    with _LoadedAfterUnload() as fake:
        refused = nli(gen_world, runs, run_dir, DRY, WSI_OLLAMA_HOST=fake.url)
        assert fake.ps_calls >= 2
    assert refused.returncode == 5, refused.stderr
    error = stderr_error(refused)
    assert error["error"] == "gpu_busy" and "still loaded after the unload" in error["message"]
    assert not (run_dir / "judgments" / "nli" / "meta.json").exists() and not (run_dir / "judgments" / "nli" / "cache.jsonl").exists()


def human_row(task: str, item_ref: str, labels: dict, *, annotator: str = "student-1", round: int = 1) -> dict:
    return {
        "task": task, "item_ref": item_ref, "labels": labels, "annotator": annotator, "round": round,
        "labelled_at": HUMAN_STAMP, "guideline_version": "1.0", "time_s": 1.0,
    }


def write_human_labels(run_dir: Path, task: str, rows: list[dict]) -> None:
    """``human/labels_<task>_round<r>.jsonl`` as the annotate command writes them (one file per round)."""
    folder = run_dir / "human"
    folder.mkdir(exist_ok=True)
    for number in sorted({row["round"] for row in rows}):
        text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows if row["round"] == number)
        (folder / f"labels_{task}_round{number}.jsonl").write_text(text, encoding="utf-8")


def write_selene_rows(run_dir: Path, task: str, condition: str, rows: list[dict]) -> None:
    folder = run_dir / "judgments" / "selene"
    folder.mkdir(parents=True, exist_ok=True)
    text = "".join(
        json.dumps({"task": task, "condition": condition, "raw_sha256": "x" * 64, "options": {}, "digest": "d" * 64, **row}) + "\n" for row in rows
    )
    (folder / f"{task}_{condition}.jsonl").write_text(text, encoding="utf-8")


AGREEMENT_LEAF_KEYS = {"kind", "n", "kappa", "kappa_reason", "raw_agreement", "categories", "prevalence", "confusion", "ci95", "ci_method", "ci_reason"}


def test_agreement_tables_per_language_and_task(scored_run: SimpleNamespace, tmp_path: Path) -> None:
    runs, run_dir = fresh_copy(scored_run, tmp_path)
    nli_dir = run_dir / "judgments" / "nli"
    lang_of_out = {row["out_id"]: row["lang"] for cond in ALL_CONDITIONS for row in read_rows(run_dir, cond)}

    # Human sentence labels over every NLI-judged sentence: mostly the NLI reading, some flipped, some 'contradicted'.
    sentences = []
    for cond in ("R0", "R1", "R3"):
        for row in read_jsonl(nli_dir / f"support_{cond}.jsonl"):
            reading = row["corpus_supported"] if cond == "R0" else row["cited_supported"]
            flagged = row["corpus_contradicted"] if cond == "R0" else row["cited_contradicted"]
            sentences.append((f"{row['out_id']}|{row['sent_id']}", row["lang"], int(reading), int(flagged)))
    assert len(sentences) >= 14
    labels_1, expected = [], {"support": [], "contradiction": []}
    for i, (ref, lang, supported, contradicted) in enumerate(sentences):
        label = "supported" if supported else "unsupported"
        if i % 4 == 3:
            label = "partial" if label == "supported" else "supported"
        if i % 7 == 6:
            label = "contradicted"
        labels_1.append(human_row("sentence", ref, {"label": label}))
        expected["support"].append((lang, int(label == "supported"), supported))
        expected["contradiction"].append((lang, int(label == "contradicted"), contradicted))
    subset = sentences[:12]
    labels_2 = [
        human_row("sentence", ref, {"label": "unsupported" if i % 4 == 0 else labels_1[i]["labels"]["label"]}, round=2)
        for i, (ref, *_rest) in enumerate(subset)
    ]
    write_human_labels(run_dir, "sentence", labels_1 + labels_2)

    nuggets = [
        (f"{row['out_id']}|{row['nugget_id']}", row["lang"], int(row["present"]))
        for cond in ("R0", "R1", "R3")
        for row in read_jsonl(nli_dir / f"nugget_{cond}.jsonl")
    ]
    assert len(nuggets) >= 10
    write_human_labels(
        run_dir,
        "nugget",
        [human_row("nugget", ref, {"label": "present" if (present if i % 5 else not present) else "absent"}) for i, (ref, _l, present) in enumerate(nuggets)],
    )

    answers = sorted({row["out_id"] for cond in ("R0", "R1", "R3") for row in read_jsonl(nli_dir / f"support_{cond}.jsonl")})
    selene_answers = sorted({row["out_id"] for row in read_jsonl(nli_dir / "support_R3.jsonl")})
    assert len(answers) >= 10 and len(selene_answers) >= 3
    write_human_labels(run_dir, "answer", [human_row("answer", out_id, {"label": 1 + i % 5}) for i, out_id in enumerate(answers)])
    human_answer = {out_id: 1 + i % 5 for i, out_id in enumerate(answers)}
    selene_rows = [
        {"item_ref": out_id, "lang": lang_of_out[out_id], "result": 1 + (human_answer[out_id] + (0 if i % 3 else 1)) % 5, "parse_ok": True}
        for i, out_id in enumerate(selene_answers)
    ]
    selene_rows.append({"item_ref": "out_unparsed", "lang": "en", "result": None, "parse_ok": False})
    write_selene_rows(run_dir, "relevance", "R3", selene_rows)

    result = cli(scored_run.gw, runs, "agreement", "--run", str(run_dir), DRY)
    assert result.returncode == 0, result.stderr
    doc = json.loads((run_dir / "human" / "agreement.json").read_text(encoding="utf-8"))
    assert set(doc) >= {"schema", "nli_human", "selene_human", "intra_rater", "inter_rater_absent"} and "inter_rater" not in doc
    assert doc["inter_rater_absent"], "the absence of the inter-rater kappa is stated with its reason"

    # NLI-human: support and contradiction are separate tables (the contradiction rate is validated on its own, D-15).
    assert set(doc["nli_human"]) == {"support", "contradiction", "nugget"}
    assert doc["nli_human"]["support"] is not doc["nli_human"]["contradiction"]
    for task, key in (("support", "support"), ("contradiction", "contradiction")):
        for lang in ("en", "vi", "all"):
            leaf = doc["nli_human"][task][lang]
            assert AGREEMENT_LEAF_KEYS <= set(leaf) and leaf["kind"] == "binary" and leaf["categories"] == [0, 1]
            pairs = [(h, a) for row_lang, h, a in expected[key] if lang in ("all", row_lang)]
            assert leaf["n"] == len(pairs) > 0, (task, lang)
            assert leaf["raw_agreement"] == pytest.approx(sum(h == a for h, a in pairs) / len(pairs))
            assert sum(map(sum, leaf["confusion"])) == leaf["n"] and len(leaf["prevalence"]) == 2
            assert leaf["ci95"] is None or len(leaf["ci95"]) == 2
            assert "human_n" in leaf and "human_positive" in leaf
    support_all = doc["nli_human"]["support"]["all"]
    contradiction_all = doc["nli_human"]["contradiction"]["all"]
    assert support_all["human_positive"] == sum(h for _l, h, _a in expected["support"])
    assert contradiction_all["human_positive"] == sum(h for _l, h, _a in expected["contradiction"]) >= 1
    assert support_all["human_positive"] != contradiction_all["human_positive"], "'contradicted' counts as not supported, never as supported"
    nugget_leaf = doc["nli_human"]["nugget"]["all"]
    assert nugget_leaf["n"] == len(nuggets) and nugget_leaf["kappa"] is not None

    # Selene-human: relevance (1-5, quadratic-weighted) from the answer labels; a parse failure is excluded and counted.
    relevance = doc["selene_human"]["relevance"]["all"]
    assert relevance["kind"] == "ordinal" and relevance["categories"] == [1, 2, 3, 4, 5]
    assert relevance["n"] == len(selene_answers) and relevance["n_parse_failures"] == 1 and AGREEMENT_LEAF_KEYS <= set(relevance)
    assert doc["selene_human"]["faithfulness"]["all"]["n"] == 0 and doc["selene_human"]["faithfulness"]["all"]["kappa_reason"] == "no_pairs"

    # Human round 1 against round 2 (intra-rater), per task and language; tasks without round 2 are empty tables, not missing.
    intra = doc["intra_rater"]["sentence"]["all"]
    assert intra["n"] == 12 and AGREEMENT_LEAF_KEYS <= set(intra) and intra["kappa"] is not None
    assert doc["intra_rater"]["answer"]["all"]["n"] == 0

    # With student-2 labels on the same items the inter-rater table appears and the absence note goes away.
    second = [human_row("sentence", ref, {"label": labels_1[i]["labels"]["label"]}, annotator="student-2") for i, (ref, *_r) in enumerate(subset)]
    write_human_labels(run_dir, "sentence", labels_1 + labels_2 + second)
    assert cli(scored_run.gw, runs, "agreement", "--run", str(run_dir), DRY).returncode == 0
    doc = json.loads((run_dir / "human" / "agreement.json").read_text(encoding="utf-8"))
    assert "inter_rater_absent" not in doc and doc["inter_rater"]["sentence"]["all"]["n"] == 12
    assert doc["inter_rater"]["sentence"]["all"]["raw_agreement"] == 1.0


# --------------------------------------------------------------------------- 17-23 task 3: headline rule, Holm families, BLOCKED family, samples
FROZEN_THRESHOLDS = {"t_vi": 0.05, "t_en": 0.02}
D16_CAPS = {"sentence": 150, "nugget": 60, "answer": 64}


def heldout_campaign(base: Path, *, trained: bool, nli_pass: bool = True) -> SimpleNamespace:
    """A synthetic test campaign: freeze with usable thresholds, select-m1, retrieve and generate on the test split, then NLI."""
    gw = build_gen_world(base / "world")
    write_synthetic_joint_freeze(gw.world, thresholds=FROZEN_THRESHOLDS, retriever_config=RetrieverConfig(similarity_floor=0.0))
    runs = base / "runs"
    run_dir = init_run(gw, runs, "rag")
    if trained:
        assert select_m1(gw, runs, run_dir, model_id=TRAINED_MODEL_ID).returncode == 0
    else:
        assert select_m1(gw, runs, run_dir, "--allow-synthetic-m1").returncode == 0
    retrieved = retrieve_r3(gw, runs, run_dir, "test")
    assert retrieved.returncode == 0, retrieved.stderr
    generated = generate(gw, runs, run_dir, "--split", "test")
    assert generated.returncode == 0, generated.stderr
    if trained and nli_pass:
        done = nli(gw, runs, run_dir, DRY, split="test")
        assert done.returncode == 0, done.stderr
    return SimpleNamespace(gw=gw, runs=runs, run_dir=run_dir)


@pytest.fixture(scope="module")
def heldout_run(tmp_path_factory: pytest.TempPathFactory) -> SimpleNamespace:
    return heldout_campaign(tmp_path_factory.mktemp("heldout-run"), trained=True)


@pytest.fixture(scope="module")
def heldout_synthetic_run(tmp_path_factory: pytest.TempPathFactory) -> SimpleNamespace:
    return heldout_campaign(tmp_path_factory.mktemp("heldout-synthetic-run"), trained=False)


def copy_of(source: SimpleNamespace, tmp_path: Path) -> tuple[Path, Path]:
    runs = tmp_path / "runs-copy"
    runs.mkdir()
    target = runs / source.run_dir.name
    shutil.copytree(source.run_dir, target)
    return runs, target


def score_test(gw: GenWorld, runs: Path, run_dir: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return cli(gw, runs, "score-generation", "--run", str(run_dir), "--split", "test", DRY, *extra)


def metrics_of(run_dir: Path) -> dict:
    return json.loads((run_dir / "generation" / "metrics.json").read_text(encoding="utf-8"))


def comparisons_of(run_dir: Path) -> dict:
    return json.loads((run_dir / "generation" / "comparisons.json").read_text(encoding="utf-8"))


def agreement_leaf(kappa: float | None, n: int, human_n: int = 0, human_positive: int = 0) -> dict:
    """The part of an agreement leaf the headline rule reads (a full leaf is written by ``agreement``)."""
    return {"kind": "binary", "n": n, "kappa": kappa, "human_n": human_n, "human_positive": human_positive}


def write_agreement(run_dir: Path, **tables: dict) -> None:
    folder = run_dir / "human"
    folder.mkdir(exist_ok=True)
    document = {"schema": "rag-agreement/1.0", "dry_run": True, "nli_human": {}, "selene_human": {}, "profile_human": {}, **tables}
    (folder / "agreement.json").write_text(json.dumps(document, sort_keys=True), encoding="utf-8")


@pytest.mark.parametrize(
    ("kappa", "n", "expected"),
    [(0.60, 30, "automatic"), (0.59, 30, "human"), (0.60, 29, "human"), (0.95, 200, "automatic"), (None, 500, "human")],
)
def test_headline_choice_boundary(kappa: float | None, n: int, expected: str) -> None:
    """kappa 0.60 with n 30 is the least an automatic evaluator may have; 0.59 or 29 pairs is not enough (D-31, EVR-02)."""
    assert ev.choose_headline(agreement_leaf(kappa, n)) == expected
    assert ev.choose_headline(None) == "human", "no agreement table at all: the evaluator is not validated"


def test_score_generation_headline_rule_kappa_060_n30(scored_run: SimpleNamespace, tmp_path: Path) -> None:
    from wsi_ai.evaluation.rag_stats import wilson95
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run_dir = fresh_copy(scored_run, tmp_path)
    write_agreement(
        run_dir,
        nli_human={
            "support": {"en": agreement_leaf(0.60, 30, 40, 36), "vi": agreement_leaf(0.59, 30, 40, 28), "all": agreement_leaf(0.8, 60, 80, 64)},
            "nugget": {"en": agreement_leaf(0.60, 29, 20, 12), "vi": agreement_leaf(0.60, 30, 20, 9), "all": agreement_leaf(0.7, 59, 40, 21)},
        },
    )
    result = score_generation(scored_run.gw, runs, run_dir)
    assert result.returncode == 0, result.stderr
    rows = {(row["metric"], row["lang"]): row for row in comparisons_of(run_dir)["headline"]["rows"]}
    support_en, support_vi = rows[("supported_sentence_cited", "en")], rows[("supported_sentence_cited", "vi")]
    assert support_en["choice"] == "automatic" and support_en["headline_source"] == "automatic" and support_en["automatic_label"] is None
    assert support_vi["choice"] == "human" and support_vi["headline_source"] == "human_subset"
    assert support_vi["kappa"] == 0.59 and support_vi["n_pairs"] == 30
    interval, _reason = wilson95(28, 40)
    assert support_vi["human"]["value"] == pytest.approx(28 / 40) and support_vi["human"]["ci95"] == pytest.approx(list(interval))
    assert support_vi["human"]["n"] == 40 and "Wilson" in support_vi["human"]["ci_method"]
    assert support_vi["automatic_label"] == "evaluator not validated for vi", "the automatic value stays as a secondary, labelled column"
    assert rows[("nugget_recall", "en")]["choice"] == "human", "kappa 0.60 on 29 pairs does not validate the evaluator"
    assert rows[("nugget_recall", "vi")]["choice"] == "automatic"
    assert rows[("supported_sentence_cited", "all")]["choice"] == "human", "pooled is automatic only where every language is"
    assert rows[("nugget_recall", "all")]["choice"] == "human"
    unvalidated = rows[("contradiction_cited", "en")]
    assert unvalidated["choice"] == "human" and unvalidated["human"]["value"] is None and unvalidated["human"]["reason"] == "no_human_labels"
    # The same decision is on the metric records: the secondary automatic column carries the label, the human headline is its own row.
    records = read_metrics_file(run_dir / "generation" / "metrics.json")
    automatic = {(r.metric, r.lang): r for r in records if r.system_or_condition == "R3"}
    assert "evaluator not validated for vi" in (automatic[("supported_sentence_cited", "vi")].honesty_note or "")
    assert "evaluator not validated" not in (automatic[("supported_sentence_cited", "en")].honesty_note or "")
    human_rows = {(r.metric, r.lang): r for r in records if r.system_or_condition == "human_subset"}
    headline = human_rows[("supported_sentence_cited", "vi")]
    assert headline.evaluator == "human" and headline.value == pytest.approx(28 / 40) and headline.ci95 == pytest.approx(interval)
    assert ("supported_sentence_cited", "en") not in human_rows, "an automatic headline needs no human-subset row"
    kappa_rows = {(r.metric, r.lang): r for r in records if r.metric.startswith("kappa_")}
    assert kappa_rows[("kappa_nli_support", "vi")].value == 0.59 and kappa_rows[("kappa_nli_support", "vi")].n_items == 30
    assert kappa_rows[("kappa_selene_relevance", "en")].value is None and kappa_rows[("kappa_selene_relevance", "en")].reason


def synthetic_scored(per_group: dict[str, dict[str, float]], groups: int = 20) -> dict[str, list]:
    """``{condition: [_Scored]}`` with constant item scores: ``per_group[condition][metric]`` on each of *groups* groups."""
    out: dict[str, list] = {}
    for condition, values in per_group.items():
        out[condition] = []
        for g in range(groups):
            item = ev._Scored(f"out_{condition}_{g}", f"grp_{g}", "en" if g % 2 else "vi", condition)
            item.scores = {metric: (value, None) for metric, value in values.items()}
            out[condition].append(item)
    return out


HOLM_KWARGS = {"n_boot": 300, "exact_max_n": 16, "n_permutations": 2000, "seed": 1337, "permutation_seed": 1337}


def test_score_generation_holm_families(scored_run: SimpleNamespace) -> None:
    doc = comparisons_of(scored_run.run_dir)
    assert doc["schema"] == "rag-generation-comparisons/1.0" and doc["split"] == "dev" and doc["label"] == "dev (used for decisions)"
    assert doc["unit"] == "group_id" and doc["alpha"] == 0.05 and doc["blocked"] is False
    assert doc["family"] == "descriptive", "a dev run is used for decisions: its sentences never read better or worse"
    assert doc["holm_families"] == {
        "support": ["R3-R1 cited", "R3-R2 cited", "R1-R0 corpus"],
        "nugget_recall": ["R3-R1", "R3-R2", "R1-R0"],
    }
    assert {name: [c[0] for c in contrasts] for name, contrasts in ev.GENERATION_HOLM_FAMILIES.items()} == doc["holm_families"]
    for family, entries in doc["comparisons"].items():
        assert len(entries) == 3
        for name, entry in entries.items():
            assert {"a", "b", "metric", "delta", "ci95", "p", "p_holm", "n_groups", "wording", "ci_method"} <= set(entry), (family, name)
            assert entry["wording"]["code"] == "descriptive" and entry["wording"]["text"].startswith("Descriptive only:")
            if entry["p"] is not None:
                assert entry["p"] <= entry["p_holm"] <= 1.0
    assert doc["comparisons"]["support"]["R3-R1 cited"]["metric"] == "supported_sentence_cited"
    assert doc["comparisons"]["support"]["R1-R0 corpus"]["metric"] == "supported_sentence_corpus"
    assert doc["comparisons"]["support"]["R3-R1 cited"]["delta"] is not None and doc["comparisons"]["support"]["R3-R1 cited"]["n_groups"] > 0
    r2 = doc["comparisons"]["support"]["R3-R2 cited"]
    assert r2["delta"] is not None and r2["n_groups"] > 0, "R2 keeps KG evidence after ADR-63, so the synthetic world scores it and the contrast is defined"


def test_holm_families_are_confirmatory_on_the_test_split_and_adjusted_within_a_family() -> None:
    strong = {"supported_sentence_cited": 1.0, "supported_sentence_corpus": 1.0, "nugget_recall": 1.0}
    weak = {"supported_sentence_cited": 0.0, "supported_sentence_corpus": 0.0, "nugget_recall": 0.0}
    scored = synthetic_scored({"R3": strong, "R2": weak, "R1": {k: 0.5 for k in strong}, "R0": weak})
    tables = ev._holm_comparisons(scored, HOLM_KWARGS, "confirmatory")
    support = tables["support"]
    assert support["R3-R2 cited"]["wording"]["code"] == "better" and "scored higher than" in support["R3-R2 cited"]["wording"]["text"]
    assert support["R3-R1 cited"]["delta"] == pytest.approx(0.5) and support["R1-R0 corpus"]["delta"] == pytest.approx(0.5)
    ps = sorted(entry["p"] for entry in support.values())
    adjusted = sorted(entry["p_holm"] for entry in support.values())
    assert adjusted[0] == pytest.approx(min(1.0, 3 * ps[0])) and all(a >= p for a, p in zip(adjusted, ps, strict=True))
    descriptive = ev._holm_comparisons(scored, HOLM_KWARGS, "descriptive")
    assert {entry["wording"]["code"] for family in descriptive.values() for entry in family.values()} == {"descriptive"}


def test_synthetic_m1_marks_generation_quality_blocked(heldout_synthetic_run: SimpleNamespace, tmp_path: Path) -> None:
    from wsi_ai.evaluation.records import read_metrics_file

    runs, run_dir = copy_of(heldout_synthetic_run, tmp_path)
    scored = score_test(heldout_synthetic_run.gw, runs, run_dir, "--write-samples")
    assert scored.returncode == 0, scored.stderr
    assert json.loads(scored.stdout)["blocked"] is True
    records = read_metrics_file(run_dir / "generation" / "metrics.json")
    assert records and {r.metric_family for r in records} == {"generation_quality"}
    for record in records:
        assert record.honesty_level == "BLOCKED" and record.value is None and record.reason == "no_trained_model", record.metric
        assert record.ci95 is None and record.evaluator is None and record.m1_provenance == "synthetic_test_fixture"
    metrics = {r.metric for r in records}
    assert set(ev.ALL_METRICS) <= metrics and {"kappa_nli_support", "kappa_selene_relevance", "kappa_profile_language"} <= metrics, "the kappa rows are blocked too"
    document = metrics_of(run_dir)
    assert document["router"] is None and document["parse_failures"] is None and document["evaluator"] is None
    blocked = comparisons_of(run_dir)
    assert blocked["blocked"] is True and blocked["reason"] == "no_trained_model" and blocked["comparisons"] is None and blocked["headline"] is None
    # No human sample is drawn from a synthetic M1: the files are absent and the reason is on record.
    folder = run_dir / "human"
    assert not list(folder.glob("sample_*_round1.jsonl"))
    reason = json.loads((folder / "samples_blocked.json").read_text(encoding="utf-8"))
    assert reason["reason"] == "no_trained_model" and set(reason["tasks"]) == {"sentence", "nugget", "answer", "language"}
    assert not (folder / "samples_meta.json").exists()


def test_score_generation_dev_proposes_adherence_thresholds(scored_run: SimpleNamespace, heldout_run: SimpleNamespace, tmp_path: Path) -> None:
    dev = metrics_of(scored_run.run_dir)
    block = dev["language_adherence"]
    assert dev["label"] == "dev (used for decisions)" and dev["split"] == "dev"
    proposed = block["thresholds_proposed"]
    assert isinstance(proposed["t_vi"], float) and isinstance(proposed["t_en"], float)
    assert {"n_vi", "n_en", "n_cjk_excluded", "basis", "method"} <= set(proposed) and block["thresholds_proposed_reason"] is None
    assert block["thresholds_used"]["source"] == "dev_proposed"
    # The test split uses the frozen thresholds, proposes none and reads (never takes) the held-out access.
    runs, run_dir = copy_of(heldout_run, tmp_path)
    locks = sorted(heldout_run.gw.world.eval_locks_dir.rglob("*.json"))
    before = [json.loads(p.read_text(encoding="utf-8"))["access_count"] for p in locks]
    scored = score_test(heldout_run.gw, runs, run_dir)
    assert scored.returncode == 0, scored.stderr
    printed = json.loads(scored.stdout)
    assert printed["test_access_count"] == 1 and printed["label"] is None
    test_doc = metrics_of(run_dir)
    assert test_doc["label"] is None and test_doc["split"] == "test" and test_doc["test_access_count"] == 1
    adherence = test_doc["language_adherence"]
    assert adherence["thresholds_proposed"] is None
    assert adherence["thresholds_used"] == {**FROZEN_THRESHOLDS, "source": "frozen_joint"}
    assert [json.loads(p.read_text(encoding="utf-8"))["access_count"] for p in locks] == before == [1], "scoring takes no access"
    assert comparisons_of(run_dir)["family"] == "confirmatory"


def test_score_generation_writes_human_sample_files(heldout_run: SimpleNamespace, tmp_path: Path) -> None:
    from wsi_ai.evaluation import annotation

    runs, run_dir = copy_of(heldout_run, tmp_path)
    refused = cli(heldout_run.gw, runs, "score-generation", "--run", str(run_dir), "--split", "dev", DRY, "--write-samples")
    assert refused.returncode == 2 and json.loads(refused.stderr.strip().splitlines()[-1])["error"] == "usage", "D-16 samples come from test outputs"
    scored = score_test(heldout_run.gw, runs, run_dir, "--write-samples")
    assert scored.returncode == 0, scored.stderr
    folder = run_dir / "human"
    assert not (folder / "samples_blocked.json").exists()
    nli_dir = run_dir / "judgments" / "nli"
    support = [row for cond in ALL_CONDITIONS if (nli_dir / f"support_{cond}.jsonl").exists() for row in read_jsonl(nli_dir / f"support_{cond}.jsonl")]
    nuggets = [row for cond in ALL_CONDITIONS if (nli_dir / f"nugget_{cond}.jsonl").exists() for row in read_jsonl(nli_dir / f"nugget_{cond}.jsonl")]
    outputs = {(row["condition"], row["lang"]): set() for cond in ALL_CONDITIONS for row in read_rows(run_dir, cond)}
    for row in support:
        outputs.setdefault((row["condition"], row["lang"]), set()).add(row["out_id"])
    expected = {
        "sentence": min(D16_CAPS["sentence"], len(support)),
        "nugget": min(D16_CAPS["nugget"], len(nuggets)),
        "answer": sum(min(8, len(ids)) for ids in outputs.values()),
        "language": sum(min(20, len({o for (_c, lang), ids in outputs.items() if lang == language for o in ids})) for language in ("en", "vi")),
    }
    router_rows = {row["out_id"] for cond in ALL_CONDITIONS for row in read_rows(run_dir, cond) if row["outcome"] == "router_terminal"}
    meta = json.loads((folder / "samples_meta.json").read_text(encoding="utf-8"))
    assert meta["split"] == "test" and meta["m1_provenance"] == "trained_on_labeled_data" and meta["seed"] == 1337
    for task in ("sentence", "nugget", "answer", "language"):
        path = folder / f"sample_{task}_round1.jsonl"
        raw = read_jsonl(path)
        assert len(raw) == expected[task] > 0, task
        assert meta["tasks"][task]["n"] == len(raw)
        for row in raw:
            assert set(row) == {"item_ref", "display", "strata", "also_refs"} and isinstance(row["also_refs"], list)
            item = annotation.AnnotationItem(item_ref=row["item_ref"], display=row["display"], strata=row["strata"], also_refs=tuple(row["also_refs"]))
            assert annotation.render_item(task, item), "the annotation view renders from the stored row"
            assert ev.sample_row(ev.sample_item(row)) == row, "writer and reader round-trip"
            assert set(row["display"]) <= set(annotation.DISPLAY_FIELDS[task]) | {"question"}, "no condition, rank or NLI field is displayed"
            assert row["item_ref"].split("|", 1)[0] not in router_rows, "router-template outputs are never sampled"
            assert row["strata"]["llm_text"] == "yes" and row["strata"]["split"] == "test" and row["strata"]["language"] in {"en", "vi"}
        assert [r["item_ref"] for r in raw] == sorted(r["item_ref"] for r in raw)
        assert len(ev.read_sample_file(path)) == len(raw)
    answers = read_jsonl(folder / "sample_answer_round1.jsonl")
    cells: dict[tuple[str, str], int] = {}
    for row in answers:
        key = (row["strata"]["language"], row["strata"]["condition"])
        cells[key] = cells.get(key, 0) + 1
    assert all(count <= 8 for count in cells.values()), "at most 8 answers per condition x language (D-16)"
    assert {row["strata"]["nli"] for row in read_jsonl(folder / "sample_sentence_round1.jsonl")} <= {"entail", "neutral", "contradiction"}
    assert isinstance(meta["tasks"]["sentence"]["deviations"], list), "a shortfall against the D-16 numbers is recorded, not hidden"
    # Re-running is deterministic; once labels exist a changed sample is refused instead of silently replacing what was labelled.
    before = (folder / "sample_sentence_round1.jsonl").read_bytes()
    assert score_test(heldout_run.gw, runs, run_dir, "--write-samples").returncode == 0
    assert (folder / "sample_sentence_round1.jsonl").read_bytes() == before
    (folder / "labels_sentence_round1.jsonl").write_text("{}\n", encoding="utf-8")
    (folder / "sample_sentence_round1.jsonl").write_text("", encoding="utf-8")
    changed = score_test(heldout_run.gw, runs, run_dir, "--write-samples")
    assert changed.returncode == 2 and stderr_error(changed)["error"] == "config_drift"


def test_sample_candidates_strata_and_passages() -> None:
    """The NLI stratum of a unit is contradiction before entail before neutral; R1-R3 sentences show their own cited passages, R0
    the premise set, an uncited R1-R3 sentence none; an output without model text yields no candidate at all."""
    from wsi_ai.evaluation.units import Unit

    def unit(sent_id: str, text: str, *keys: str) -> Unit:
        return Unit(sent_id=sent_id, section="answer", index=0, text=text, cite_keys=tuple(keys))

    def flags(**per_unit: bool) -> SimpleNamespace:
        return SimpleNamespace(per_unit=per_unit)

    def prepared(out_id: str, condition: str, units: tuple) -> SimpleNamespace:
        row = {"qid": "q1", "kind": "followup"}
        return SimpleNamespace(
            out_id=out_id, condition=condition, lang="en", units=units, row=row, text=" ".join(u.text for u in units),
            chunks={"E1": "CITED-1", "E2": "CITED-2"} if condition != "R0" else {}, premise_set=frozenset({("c2", "PREMISE-B"), ("c1", "PREMISE-A")}),
            nuggets=(("n-1", "nugget one"), ("n-2", "nugget two")),
        )

    r3 = prepared("out_r3", "R3", (unit("s1", "Both.", "E1"), unit("s2", "Only entailed.", "E2"), unit("s3", "Nothing.")))
    r0 = prepared("out_r0", "R0", (unit("s4", "R0 sentence."),))
    empty = prepared("out_empty", "R3", ())
    verdicts = {
        "out_r3": SimpleNamespace(
            support=SimpleNamespace(cited=flags(s1=True, s2=True, s3=False), corpus=flags()),
            contradiction=SimpleNamespace(cited=flags(s1=True, s2=False, s3=False), corpus=flags()),
            nugget=SimpleNamespace(per_nugget={"n-1": True, "n-2": False}),
        ),
        "out_r0": SimpleNamespace(
            support=SimpleNamespace(cited=flags(), corpus=flags(s4=False)),
            contradiction=SimpleNamespace(cited=flags(), corpus=flags(s4=False)),
            nugget=SimpleNamespace(per_nugget={"n-1": False, "n-2": False}),
        ),
        "out_empty": SimpleNamespace(support=None, contradiction=None, nugget=SimpleNamespace(per_nugget={})),
    }
    inputs = SimpleNamespace(
        split="test", prepared=(r3, r0, empty), gold_set=SimpleNamespace(items=[SimpleNamespace(qid="q1", question="Why?")])
    )
    candidates = ev._sample_candidates(inputs, verdicts)
    sentences = {c.item_ref: c for c in candidates["sentence"]}
    assert set(sentences) == {"out_r3|s1", "out_r3|s2", "out_r3|s3", "out_r0|s4"}, "no candidate from an output without model text"
    assert [sentences[ref].strata["nli"] for ref in ("out_r3|s1", "out_r3|s2", "out_r3|s3", "out_r0|s4")] == ["contradiction", "entail", "neutral", "neutral"]
    assert sentences["out_r3|s1"].display["chunks"] == [{"text": "CITED-1"}] and sentences["out_r3|s3"].display["chunks"] == []
    assert sentences["out_r0|s4"].display["chunks"] == [{"text": "PREMISE-A"}, {"text": "PREMISE-B"}]
    assert {c.strata["split"] for c in candidates["sentence"]} == {"test"} and {c.strata["llm_text"] for c in candidates["sentence"]} == {"yes"}
    nuggets = {c.item_ref: c.strata["nli"] for c in candidates["nugget"]}
    assert nuggets == {"out_r3|n-1": "entail", "out_r3|n-2": "neutral", "out_r0|n-1": "neutral", "out_r0|n-2": "neutral"}
    assert sorted(c.item_ref for c in candidates["answer"]) == ["out_r0", "out_r3"] == sorted(c.item_ref for c in candidates["language"])
    assert all(c.display["question"] == "Why?" for task in ("answer", "language") for c in candidates[task])
