"""``select-m1`` and ``generate`` of the Phase 17 evaluation CLI ``experiments/eval_rag.py`` (17-22).

Every test runs in the synthetic generation world of ``wsi_ai.evaluation.testing.gen_world`` (the 17-09 RAG world plus a tmp
model registry, a cohort-layout label CSV and made-up M1 results): a tmp git repository (``WSI_REPO_ROOT``), the Phase 12
synthetic index, every ``WSI_*`` directory under tmp and ``WSI_OLLAMA_HOST`` on the closed port 9. Generation runs use the
``FakeProvider`` (``--allow-synthetic-dry-run``): the output is SYNTHETIC-TESTED and never publishable (D-50). Nothing here
reads or writes the project's ``data/`` tree.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.evaluation.testing.gen_world import (
    SYNTHETIC_MODEL_ID,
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
