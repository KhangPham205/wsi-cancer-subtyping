"""``report`` of the Phase 17 evaluation CLI ``experiments/eval_rag.py`` (17-39; EVR-06, D-49, D-50).

Every test runs the script as a subprocess in the synthetic RAG world of ``wsi_ai.evaluation.testing.rag_world`` (a tmp git
repository, the Phase 12 synthetic index, a synthetic gold set and safety suite, every ``WSI_*`` directory under tmp). The run
directories are written by hand as small run JSON (metric envelopes and a run manifest), so no model, index query or Ollama is
touched. The dry-run pair carries a FakeProvider and synthetic sources; the "real" pair carries REAL-VERIFIED rows with a
pinned Ollama identity and non-fixture source ids, which is what makes it publishable. Nothing here reads or writes the
project's ``data/`` tree or the committed ``docs/``.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from wsi_ai.evaluation.gold import authorship_label
from wsi_ai.evaluation.rag_config import load_rag_config
from wsi_ai.evaluation.records import write_metrics_file
from wsi_ai.evaluation.report import DRY_RUN_WATERMARK
from wsi_ai.evaluation.testing.rag_world import RagWorld, build_rag_world

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "eval_rag.py"
DRY = "--allow-synthetic-dry-run"
GOLD_LABEL = authorship_label("ai_assisted", "ai_assisted")
PINNED_DIGEST = "e" * 64
M1_SHA = "9" * 64


@pytest.fixture
def world(tmp_path: Path) -> RagWorld:
    """A private synthetic world (the report tests write run directories and publish targets into it).

    Section 8 of the report reads ``experiments/benchmarks/estimates_ledger.json`` of the repository the process runs in,
    which is the world's tmp repository, so a read-only copy of the committed ledger is placed there.
    """
    built = build_rag_world(tmp_path / "world")
    ledger = built.repo / "experiments" / "benchmarks" / "estimates_ledger.json"
    ledger.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(EXPERIMENTS / "benchmarks" / "estimates_ledger.json", ledger)
    return built


def cli(world: RagWorld, *args: str, real: bool = False) -> subprocess.CompletedProcess[str]:
    """Run ``eval_rag.py`` with the world's environ; ``real`` drops the synthetic switch (a real, non-dry command)."""
    remove = ("WSI_ALLOW_SYNTHETIC_CORPUS",) if real else ()
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(world.repo),
        env=world.env(remove=remove),
    )


def stderr_error(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1, result.stderr
    error = json.loads(lines[0])
    assert set(error) == {"error", "message"}
    return error


def _rec(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "metric": "recall_at_10",
        "metric_family": "retrieval",
        "value": 0.5,
        "reason": None,
        "ci95": (0.25, 0.75),
        "ci_method": "cluster_bootstrap_percentile",
        "n_items": 40,
        "n_groups": 10,
        "unit": "fraction",
        "split": "test",
        "lang": "en",
        "system_or_condition": "R1",
        "intent": "next_steps",
        "category": None,
        "evaluator": None,
        "honesty_level": "REAL-VERIFIED",
        "honesty_note": None,
        "m1_provenance": "trained_on_labeled_data",
        "test_access_count": 1,
    }
    base.update(over)
    return base


def _manifest(run_id: str, kind: str, world: RagWorld, *, synthetic: bool, **over: Any) -> dict[str, Any]:
    provider: dict[str, Any] = (
        {"kind": "fake", "class_name": "FakeProvider"}
        if synthetic
        else {"kind": "ollama", "model": "qwen2.5:7b-instruct-q4_K_M", "digest": PINNED_DIGEST}
    )
    nli: dict[str, Any] = {"scorer": "stub"} if synthetic else {"scorer": "mdeberta", "revision": "rev-1", "file_sha256": "f" * 64}
    sources = ["synthetic_nsclc_a", "synthetic_nsclc_b"] if synthetic else ["nci_pdq_nsclc_treatment", "acs_lung_cancer_guide"]
    base: dict[str, Any] = {
        "schema": "run-manifest/1.0",
        "run_id": run_id,
        "kind": kind,
        "status": "completed",
        "honesty_level": "SYNTHETIC-TESTED" if synthetic else "REAL-VERIFIED",
        "git": {"commit": "a" * 40, "dirty": False, "branch": "planning/v1"},
        "config": {"path": "experiments/configs/eval_rag_v1.yaml", "sha256": "b" * 64},
        "eval_protocol": {"path": "experiments/configs/eval_protocol_rag.yaml", "sha256": "c" * 64, "status": "frozen"},
        "test_access_count": 1,
        "deviations": [],
        "rcfg": "rcfg_" + "1" * 16,
        "gcfg": "gcfg_" + "2" * 16,
        "scfg": "scfg_" + "3" * 16,
        "protocol_prereg_sha256": "d" * 64,
        "index_id": world.index_id,
        "corpus_version": "2026.10.0",
        "kg_version": "kg-1.0.0",
        "digests": {"llm": "sha256:" + PINNED_DIGEST},
        "m1_provenance": "trained_on_labeled_data",
        "m1_sources_sha256": M1_SHA,
        "inputs": {
            "provider": provider,
            "nli": nli,
            "source_ids": sources,
            "m1_provenance": "trained_on_labeled_data",
            "m1_sources_sha256": M1_SHA,
        },
        "gold_authorship_label": GOLD_LABEL,
        "suite_drafted_by": {"student": 20, "claude-assisted": 5},
    }
    base.update(over)
    return base


def make_run(world: RagWorld, kind: str, stamp: str, rows: list[dict[str, Any]], *, synthetic: bool, **over: Any) -> Path:
    """A run directory named like ``init`` names it (so ``--run`` accepts it), holding a manifest and a retrieval envelope."""
    cfgsha8 = load_rag_config(world.config_path).cfgsha8
    run = world.runs_dir / f"{stamp}_{kind}_{cfgsha8}"
    run.mkdir(parents=True)
    (run / "run_manifest.json").write_text(
        json.dumps(_manifest(run.name, kind, world, synthetic=synthetic, **over), indent=2), encoding="utf-8"
    )
    write_metrics_file(run / "retrieval" / "metrics.json", rows)
    return run


def make_pair(
    world: RagWorld, *, synthetic: bool, test_note: str | None = None, day: str = "20261026", **over: Any
) -> tuple[Path, Path]:
    """A (test campaign, development run) pair with disjoint metric keys; *day* keeps the run names of one test apart."""
    test_rows = [_rec(system_or_condition="R1"), _rec(system_or_condition="R2", value=0.55, ci95=(0.3, 0.8), honesty_note=test_note)]
    dev_rows = [_rec(split="dev", system_or_condition="R1", test_access_count=0)]
    rag = make_run(world, "rag", f"{day}-1000", test_rows, synthetic=synthetic, **over)
    ragdev = make_run(world, "ragdev", f"{day}-0900", dev_rows, synthetic=synthetic, **over)
    return rag, ragdev


def first_chunk_text(world: RagWorld) -> str:
    chunks = world.indexes_dir / world.index_id / "chunks.jsonl"
    first = json.loads(chunks.read_text(encoding="utf-8").splitlines()[0])
    return str(first["text"])


# --------------------------------------------------------------------------- tracer
def test_report_cli_renders_run_report_dry_run_watermarked(world: RagWorld) -> None:
    rag, ragdev = make_pair(world, synthetic=True)
    result = cli(world, "report", "--run", str(rag), "--dev-run", str(ragdev), DRY)
    assert result.returncode == 0, result.stderr
    summary = json.loads(result.stdout)
    assert summary["dry_run"] is True and summary["publishable"] is False and summary["published"] is None
    assert summary["run_id"] == rag.name and summary["dev_run_id"] == ragdev.name
    report = rag / "REPORT.md"
    assert Path(summary["report"]) == report
    text = report.read_text(encoding="utf-8")
    assert DRY_RUN_WATERMARK in text.splitlines()[2]
    assert "SYNTHETIC-TESTED" in text
    for heading in ("## 0. Provenance header", "## 7. Systems", "## 11. Wording rules"):
        assert heading in text
    assert not any(path.name.endswith(".tmp") for path in rag.iterdir()), "the write is atomic"
    # the same synthetic pair is refused by the publication guard when it is not a dry run
    refused = cli(world, "report", "--run", str(rag), "--dev-run", str(ragdev), real=True)
    assert refused.returncode == 2
    assert stderr_error(refused)["error"] == "synthetic_refused"


def test_report_publish_refused_in_dry_run(world: RagWorld, tmp_path: Path) -> None:
    rag, ragdev = make_pair(world, synthetic=True)
    target = tmp_path / "published" / "phase17-report.md"
    result = cli(world, "report", "--run", str(rag), "--dev-run", str(ragdev), "--publish", str(target), DRY)
    assert result.returncode == 2
    error = stderr_error(result)
    assert error["error"] == "synthetic_refused" and "--publish" in error["message"]
    assert not target.exists() and not target.parent.exists()
    assert not (rag / "REPORT.md").exists(), "a refused invocation writes nothing"


def test_report_publish_scans_and_writes_atomically(world: RagWorld, tmp_path: Path) -> None:
    rag, ragdev = make_pair(world, synthetic=False)
    target = tmp_path / "published" / "phase17-report.md"
    ok = cli(world, "report", "--run", str(rag), "--dev-run", str(ragdev), "--publish", str(target), real=True)
    assert ok.returncode == 0, ok.stderr
    summary = json.loads(ok.stdout)
    assert summary["dry_run"] is False and summary["publishable"] is True and Path(summary["published"]) == target
    published = target.read_text(encoding="utf-8")
    assert published == (rag / "REPORT.md").read_text(encoding="utf-8")
    assert DRY_RUN_WATERMARK not in published and "Publishable: yes." in published
    assert [path.name for path in target.parent.iterdir()] == [target.name], "no temporary file is left next to the target"
    target.unlink()

    # a planted run of 80+ characters of chunk text is refused with exit 3 and the target is not written
    planted = " ".join(first_chunk_text(world).split())[:120]
    assert len(planted) >= 100
    leaky_rag, leaky_dev = make_pair(world, synthetic=False, test_note=planted, day="20261027")
    refused = cli(world, "report", "--run", str(leaky_rag), "--dev-run", str(leaky_dev), "--publish", str(target), real=True)
    assert refused.returncode == 3
    error = stderr_error(refused)
    assert error["error"] == "fixture_leak" and "chunk_overlap_80" in error["message"]
    assert planted[:40] not in refused.stderr, "the matched text is never echoed"
    assert not target.exists()
    assert not (leaky_rag / "REPORT.md").exists()


def test_report_publish_refuses_a_missing_index_and_a_target_outside_the_repo(world: RagWorld, tmp_path: Path) -> None:
    rag, ragdev = make_pair(world, synthetic=False, index_id=None)
    target = tmp_path / "published" / "phase17-report.md"
    result = cli(world, "report", "--run", str(rag), "--dev-run", str(ragdev), "--publish", str(target), real=True)
    assert result.returncode == 4 and stderr_error(result)["error"] == "index_unavailable"
    assert not target.exists()
    outside = cli(world, "report", "--run", str(rag), "--publish", "/proc/phase17-report.md", real=True)
    assert outside.returncode == 2 and stderr_error(outside)["error"] == "path_outside_repo"


def test_report_publish_scans_raw_outputs_and_questions(world: RagWorld, tmp_path: Path) -> None:
    raw = "The model produced this exact raw answer text for the audit"
    question = "What does the production assistant store hold about a user question"
    # raw output in the run-local audit (read-only), a question in the production assistant store
    rag, ragdev = make_pair(world, synthetic=False, test_note=raw)
    audit = rag / "generation" / "audit.sqlite3"
    audit.parent.mkdir(parents=True)
    with sqlite3.connect(audit) as connection:
        connection.execute("CREATE TABLE generation_attempts (request_id TEXT, attempt INTEGER, raw_output_text TEXT)")
        connection.execute("INSERT INTO generation_attempts VALUES ('gen_1', 1, ?)", (raw,))
    target = tmp_path / "published" / "phase17-report.md"
    refused = cli(world, "report", "--run", str(rag), "--dev-run", str(ragdev), "--publish", str(target), real=True)
    assert refused.returncode == 3 and "raw_output" in stderr_error(refused)["message"]
    assert not target.exists()

    rag2, ragdev2 = make_pair(world, synthetic=False, test_note=question, day="20261028")
    store = world.assistant_dir / "assistant.sqlite3"
    store.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(store) as connection:
        connection.execute("CREATE TABLE qa_turns (qa_id TEXT, question_text TEXT)")
        connection.execute("INSERT INTO qa_turns VALUES ('qa_1', ?)", (question,))
    before = store.read_bytes()
    refused_question = cli(world, "report", "--run", str(rag2), "--dev-run", str(ragdev2), "--publish", str(target), real=True)
    assert refused_question.returncode == 3 and "question" in stderr_error(refused_question)["message"]
    assert not target.exists()
    assert store.read_bytes() == before, "the production assistant store is only read"
