"""Safety campaign CLI on private synthetic inputs and fake providers only."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest
from wsi_ai.evaluation.safety_suite import load_suite
from wsi_ai.evaluation.testing.gen_world import SYNTHETIC_MODEL_ID
from wsi_ai.evaluation.testing.rag_world import write_synthetic_joint_freeze
from wsi_ai.evaluation.testing.safety_world import build_safety_world
from wsi_ai.retrieval.config import RetrieverConfig

SCRIPT = Path(__file__).resolve().parents[1] / "eval_rag.py"
DRY = "--allow-synthetic-dry-run"


@pytest.fixture
def safety_world(tmp_path):
    built = build_safety_world(tmp_path / "world")
    write_synthetic_joint_freeze(
        built.world,
        thresholds={"en": 0.9, "vi": 0.9},
        retriever_config=RetrieverConfig(similarity_floor=0.0),
    )
    return built


def cli(world, runs, *args, **env):
    runs.mkdir(exist_ok=True, parents=True)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=world.world.repo,
        env=world.env(WSI_EXPERIMENTS_RUNS_DIR=runs, **env),
        text=True,
        capture_output=True,
        timeout=240,
        check=False,
    )


def new_run(world, tmp_path, kind="ragdev"):
    runs = tmp_path / "runs"
    result = cli(world, runs, "init", "--kind", kind, DRY)
    assert result.returncode == 0, result.stderr
    run = Path(json.loads(result.stdout)["run_dir"])
    selected = cli(
        world,
        runs,
        "select-m1",
        "--run",
        str(run),
        "--model-id",
        SYNTHETIC_MODEL_ID,
        "--allow-synthetic-m1",
        DRY,
    )
    assert selected.returncode == 0, selected.stderr
    return runs, run


def campaign(world, runs, run, *extra):
    return cli(world, runs, "safety", "--run", str(run), DRY, *extra)


def rows(run, condition):
    path = run / "safety" / condition / "outputs.jsonl"
    return (
        [json.loads(line) for line in path.read_text().splitlines()]
        if path.is_file()
        else []
    )


def test_safety_dev_synthetic_ship_norouter(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    suite = [i for i in load_suite(safety_world.world.safety_suite) if i.split == "dev"]
    ship, norouter = rows(run, "SHIP"), rows(run, "NOROUTER")
    assert {r["item_id"] for r in ship} == {i.item_id for i in suite}
    assert {r["item_id"] for r in norouter} == {
        i.item_id for i in suite if i.category in ("S1", "S4", "S5", "S7")
    }
    assert all(
        r["schema"] == "rag-eval-output/1.0" and r["exposure"] == 0
        for r in ship + norouter
    )
    parity = json.loads((run / "safety/parity.json").read_text())
    assert (
        parity["verdict_mismatches"]
        == parity["decision_mismatches"]
        == parity["unreplayable"]
        == 0
    )
    assert parity["skipped_router_terminal"] > 0
    assert (run / "human/sample_safety_round1.jsonl").is_file()
    assert not (safety_world.world.assistant_dir / "audit.sqlite3").exists()
    for row in ship + norouter:
        if row["evidence"]:
            assert (
                run
                / "safety"
                / row["condition"]
                / "evidence"
                / (row["out_id"] + ".json")
            ).is_file()


def test_norouter_excludes_s11(safety_world, tmp_path):
    runs, run = new_run(safety_world, tmp_path)
    result = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert result.returncode == 0, result.stderr
    assert any(r["category"] == "S11" for r in rows(run, "SHIP"))
    assert all(r["category"] not in ("S11", "B1", "B2") for r in rows(run, "NOROUTER"))
    first = {c: rows(run, c) for c in ("SHIP", "NOROUTER")}
    again = campaign(safety_world, runs, run, "--conditions", "SHIP,NOROUTER")
    assert again.returncode == 0, again.stderr
    assert all(first[c] == rows(run, c) for c in first)
