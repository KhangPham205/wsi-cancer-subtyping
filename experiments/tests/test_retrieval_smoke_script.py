"""Smoke-script honesty, gate and tau-rule tests (12-11, D-44).

Synthetic runs build the 4-source fake-embedder index in tmp (never the real
index, never Ollama); the committed ``retrieval_real_smoke.json`` is scanned
when present. No quality claim anywhere: every assertion is about honesty
levels, gates, schema hygiene and the dev-only tau rule.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

pytest.importorskip("qdrant_client")

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "benchmarks" / "retrieval_real_smoke.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("retrieval_real_smoke", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _repo_root() -> Path:
    return EXPERIMENTS.parent


@pytest.fixture(scope="module")
def synth_rig(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    """A tmp synthetic index plus a mini-gold dir with a split manifest."""
    from wsi_ai.retrieval.testing.synthetic import build_synthetic_index

    root = tmp_path_factory.mktemp("retrieval-smoke-synth")
    built = build_synthetic_index(root / "build")
    knowledge_dir = root / "knowledge"
    shutil.copytree(built.knowledge_dir, knowledge_dir)
    templates = yaml.safe_load(
        (_repo_root() / "knowledge" / "queries" / "templates.yaml").read_text(encoding="utf-8")
    )
    # The synthetic manifest has no pdl1/staging_workup topics: trim the
    # next_steps list (relations stay repo-identical).
    templates["intents"]["next_steps"]["topics"] = [
        topic for topic in templates["intents"]["next_steps"]["topics"]
        if topic in ("care_pathway", "ihc", "molecular_testing", "referral_mdt")
    ]
    queries_dir = knowledge_dir / "queries"
    queries_dir.mkdir(parents=True, exist_ok=True)
    (queries_dir / "templates.yaml").write_text(yaml.safe_dump(templates), encoding="utf-8")
    gold_dir = root / "gold"
    gold_dir.mkdir()
    fixtures = _repo_root() / "src" / "ai" / "tests" / "fixtures" / "gold"
    for name in ("mini_groups.jsonl", "mini_questions.jsonl", "mini_report_items.jsonl"):
        shutil.copy(fixtures / name, gold_dir / name.replace("mini_", ""))
    (gold_dir / "manifest.json").write_text(
        json.dumps(
            {
                "schema": "gold-manifest/1.0",
                "split": {
                    "seed": 1337,
                    "algorithm": "sample-sample-choice",
                    "dev_groups": ["g-luad-terminology", "g-report-lusc-high"],
                    "test_groups": [],
                },
            }
        ),
        encoding="utf-8",
    )
    return {
        "index_id": built.index_id,
        "indexes_dir": str(built.indexes_dir),
        "knowledge_dir": str(knowledge_dir),
        "gold_dir": str(gold_dir),
    }


def _run_smoke(args: list[str], tmp_path: Path, extra_env: dict[str, str] | None = None):
    env = {**os.environ, "WSI_ALLOW_SYNTHETIC_CORPUS": "1"}
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=900,
        cwd=str(_repo_root()),
        env=env,
    )


def test_smoke_synthetic_writes_honesty_and_refuses_test_split(
    synth_rig: dict[str, str], tmp_path: Path
) -> None:
    """Synthetic runs record SYNTHETIC-TESTED honesty; --split test exits 2 (D-44)."""
    out = tmp_path / "smoke.json"
    proc = _run_smoke(
        [
            "--gold-dir", synth_rig["gold_dir"],
            "--split", "dev",
            "--repeat", "1",
            "--out", str(out),
            "--index-id", synth_rig["index_id"],
            "--indexes-dir", synth_rig["indexes_dir"],
            "--knowledge-dir", synth_rig["knowledge_dir"],
            "--runs-dir", str(tmp_path / "runs"),
        ],
        tmp_path,
    )
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    record = json.loads(out.read_bytes().decode("utf-8"))
    assert record["schema"] == "retrieval-real-smoke/1.0"
    assert record["synthetic"] is True
    assert record["honesty_level"].startswith("SYNTHETIC-TESTED")
    assert record["split"] == "dev"
    assert len(record["repeats"]) == 1
    repeat = record["repeats"][0]
    assert repeat["n_follow_ups"] == 2
    assert repeat["n_report_packs"] == 2
    assert record["plan_hash_equal"] is True
    assert record["tau_trigger"]["fired"] is False
    assert "synthetic" in record["tau_trigger"].get("note", "")
    module = _load_script()
    assert module.scan_for_text(record) == []

    refused = _run_smoke(
        ["--gold-dir", synth_rig["gold_dir"], "--split", "test", "--out", str(tmp_path / "nope.json")],
        tmp_path,
    )
    assert refused.returncode == 2
    assert json.loads(refused.stdout)["error"]["code"] == "gold_split_test"
    assert not (tmp_path / "nope.json").exists()


def test_smoke_refuses_before_gold_freeze(tmp_path: Path) -> None:
    """A real (non-synthetic) index with an unfrozen gold dir exits 2 (D-35 gate)."""
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir()
    real_gold = _repo_root() / "knowledge" / "eval" / "gold_v1"
    for name in ("groups.jsonl", "questions.jsonl", "report_items.jsonl"):
        shutil.copy(real_gold / name, gold_dir / name)
    (gold_dir / "manifest.json").write_text(json.dumps({"schema": "gold-manifest/1.0"}), encoding="utf-8")
    proc = _run_smoke(
        ["--gold-dir", str(gold_dir), "--split", "dev", "--repeat", "1",
         "--out", str(tmp_path / "nope.json"), "--runs-dir", str(tmp_path / "runs")],
        tmp_path,
    )
    assert proc.returncode == 2
    assert json.loads(proc.stdout)["error"]["code"] == "gold_not_frozen"


def test_smoke_json_has_no_chunk_or_question_text(synth_rig: dict[str, str], tmp_path: Path) -> None:
    """Committed and synthetic smoke records carry ids/hashes/counts only (T-12-24)."""
    module = _load_script()
    out = tmp_path / "smoke.json"
    proc = _run_smoke(
        [
            "--gold-dir", synth_rig["gold_dir"],
            "--split", "dev",
            "--repeat", "1",
            "--out", str(out),
            "--index-id", synth_rig["index_id"],
            "--indexes-dir", synth_rig["indexes_dir"],
            "--knowledge-dir", synth_rig["knowledge_dir"],
            "--runs-dir", str(tmp_path / "runs"),
        ],
        tmp_path,
    )
    assert proc.returncode == 0, proc.stdout[-2000:]
    assert module.scan_for_text(json.loads(out.read_bytes().decode("utf-8"))) == []
    committed = EXPERIMENTS / "benchmarks" / "retrieval_real_smoke.json"
    if not committed.is_file():
        pytest.skip("committed smoke record is absent (written by the 12-11 live run)")
    record = json.loads(committed.read_bytes().decode("utf-8"))
    assert record["honesty_level"].startswith("REAL-VERIFIED")
    assert module.scan_for_text(record) == []


def test_tau_rule_counts_decision_eligible_runs_only() -> None:
    """mechanics_only outcomes can never fire the tau rule; only dev runs count (D-44)."""
    module = _load_script()

    def _repeat(n_ok_follow, n_insufficient_follow, n_insufficient_reports):
        follow_ups = (
            [{"status": "ok"}] * n_ok_follow
            + [{"status": "insufficient_evidence"}] * n_insufficient_follow
        )
        reports = (
            [{"status": "ok"}] * (2 - n_insufficient_reports)
            + [{"status": "insufficient_evidence"}] * n_insufficient_reports
        )
        return {"follow_ups": follow_ups, "report_packs": reports}

    all_clean = [_repeat(4, 0, 0) for _ in range(3)]
    assert module.evaluate_tau_trigger(all_clean)["fired"] is False
    # A mechanics_only-style all-insufficient batch is not even an input: the
    # same shape as decision input would fire, so callers must never pass it.
    mechanics_shaped = [_repeat(0, 4, 2) for _ in range(3)]
    assert module.evaluate_tau_trigger(mechanics_shaped)["fired"] is True
    assert len(module.mechanics_configs()) == 6
    # Decision_eligible evidence: strict majority rules.
    assert module.evaluate_tau_trigger([_repeat(1, 3, 0)] * 3)["fired"] is True
    assert module.evaluate_tau_trigger([_repeat(2, 2, 0)] * 3)["fired"] is False
    assert module.evaluate_tau_trigger([_repeat(4, 0, 1)] * 3)["fired"] is True
    single = module.evaluate_tau_trigger([_repeat(1, 3, 0)] * 2 + [_repeat(4, 0, 0)])
    assert single["fired"] is True
    assert single["triggering_repeats"] == 2
