"""The Phase 17 evaluation CLI ``experiments/eval_rag.py``: dispatcher, registry, ``init`` (17-09).

Every test runs the script as a subprocess in the synthetic RAG world of
``wsi_ai.evaluation.testing.rag_world``: a tmp git repository (``WSI_REPO_ROOT``), the Phase 12 synthetic index, a
synthetic gold set, every ``WSI_*`` directory under tmp, ``WSI_OLLAMA_HOST`` on the closed port 9 (D-53) and the synthetic
switch set, so the commands run only with ``--allow-synthetic-dry-run`` (outputs SYNTHETIC-TESTED, never publishable).
Nothing here reads or writes the project's ``data/`` tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest
from wsi_ai.evaluation.rag_config import load_rag_config, load_rag_frozen
from wsi_ai.evaluation.rag_run import commit_state, joint_subject
from wsi_ai.evaluation.records import read_metrics_file
from wsi_ai.evaluation.testing.rag_world import (
    RagWorld,
    build_rag_world,
    write_synthetic_joint_freeze,
    write_synthetic_m1_sources,
)
from wsi_ai.retrieval.config import RetrieverConfig

EXPERIMENTS = Path(__file__).resolve().parents[1]
REAL_REPO = EXPERIMENTS.parent
SCRIPT = EXPERIMENTS / "eval_rag.py"
DRY = "--allow-synthetic-dry-run"
RUN_NAME = re.compile(r"^\d{8}-\d{4}_(ragdev|rag)_[0-9a-f]{8}$")
THRESHOLDS = {"en": 0.9, "vi": 0.9}
HEAVY_ROOTS = {"torch", "torchvision", "qdrant_client", "transformers", "weasyprint", "timm", "sentence_transformers"}


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory) -> RagWorld:
    """The synthetic RAG world, built once per module under its own tmp directory (never under the real ``data/``)."""
    return build_rag_world(tmp_path_factory.mktemp("rag_world"))


@pytest.fixture
def fresh_world(tmp_path: Path) -> RagWorld:
    """A private world for the tests that commit a freeze file to the world's tmp repository."""
    return build_rag_world(tmp_path / "world")


def cli(
    world: RagWorld,
    runs_dir: Path,
    *args: str,
    cwd: Path | str | None = None,
    **env: str | tuple[str, ...],
) -> subprocess.CompletedProcess[str]:
    """Run ``eval_rag.py`` by absolute path with the world's environ and a private runs directory."""
    runs_dir.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(cwd) if cwd is not None else str(world.repo),
        env=world.env(WSI_EXPERIMENTS_RUNS_DIR=runs_dir, **env),
    )


def stderr_error(result: subprocess.CompletedProcess[str]) -> dict:
    """The one stderr JSON line of a refusal: ``{error, message}`` and nothing else."""
    lines = [line for line in result.stderr.splitlines() if line.strip()]
    assert len(lines) == 1, result.stderr
    error = json.loads(lines[0])
    assert set(error) == {"error", "message"}
    return error


def test_init_creates_ragdev_run_dir_dry_run(world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    result = cli(world, runs, "init", "--kind", "ragdev", DRY)
    assert result.returncode == 0, result.stderr
    printed = json.loads(result.stdout)
    assert set(printed) == {"run_dir", "run_id"}
    run_dir = Path(printed["run_dir"])
    assert run_dir.is_absolute() and run_dir.parent == runs.resolve() and run_dir.name == printed["run_id"]
    cfgsha8 = load_rag_config(world.config_path).cfgsha8
    assert RUN_NAME.fullmatch(run_dir.name) and run_dir.name.endswith(f"_ragdev_{cfgsha8}")
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "running" and manifest["kind"] == "ragdev"
    assert manifest["honesty_level"] == "SYNTHETIC-TESTED"
    assert manifest["cfgsha8"] == cfgsha8 and manifest["dry_run"] is True
    labels = manifest["resolved_paths"]
    assert labels["gold_set"] == "knowledge/eval/gold_v1"  # repo-relative label, never an absolute path
    assert all(not value.startswith("/") for value in labels.values())
    assert [p.name for p in runs.iterdir()] == [run_dir.name]


def test_init_rag_refused_before_joint_freeze(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    # no freeze file at all
    result = cli(fresh_world, runs, "init", "--kind", "rag", DRY)
    assert result.returncode == 2 and stderr_error(result)["error"] == "protocol_not_frozen"
    # a committed freeze file that holds the retrieval block only: still no joint block
    write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    full = json.loads(fresh_world.frozen_path.read_text(encoding="utf-8"))
    del full["joint"]
    fresh_world.frozen_path.write_text(json.dumps(full, sort_keys=True), encoding="utf-8")
    _commit(fresh_world, "retrieval-only freeze")
    assert load_rag_frozen(fresh_world.frozen_path).frozen.joint is None
    result = cli(fresh_world, runs, "init", "--kind", "rag", DRY)
    assert result.returncode == 2
    error = stderr_error(result)
    assert error["error"] == "protocol_not_frozen" and "joint" in error["message"]
    assert not list(runs.iterdir()), "no campaign directory may exist before the joint freeze"


def test_init_rag_allowed_after_a_committed_joint_freeze_and_refused_when_it_is_modified(
    fresh_world: RagWorld, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    assert commit_state(fresh_world.frozen_path) == "committed"
    ok = cli(fresh_world, runs, "init", "--kind", "rag", DRY)
    assert ok.returncode == 0, ok.stderr
    run_dir = Path(json.loads(ok.stdout)["run_dir"])
    assert re.fullmatch(r"\d{8}-\d{4}_rag_[0-9a-f]{8}", run_dir.name)
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["kind"] == "rag" and manifest["status"] == "running"
    shutil.rmtree(run_dir)
    fresh_world.frozen_path.write_text(fresh_world.frozen_path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert commit_state(fresh_world.frozen_path) == "modified"
    refused = cli(fresh_world, runs, "init", "--kind", "rag", DRY)
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "protocol_not_frozen"
    assert not list(runs.iterdir())


def test_synthetic_joint_freeze_opens_a_lock_subject(fresh_world: RagWorld) -> None:
    """The freeze helper writes the joint block of the world's live payloads, which ``joint_subject`` accepts."""
    frozen = write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    assert frozen.retrieval is not None and frozen.joint is not None
    assert frozen.retrieval.rcfg == frozen.joint.rcfg == frozen.joint.gcfg_payload["rcfg"]
    assert frozen.joint.language_adherence_thresholds == THRESHOLDS
    assert frozen.retrieval.rcfg_payload["index_id"] == fresh_world.index_id
    subject = joint_subject("rag_gold_v1", frozen, "0" * 64)
    assert subject["rcfg"] == frozen.joint.rcfg and subject["gcfg"] == frozen.joint.gcfg
    assert commit_state(fresh_world.frozen_path) == "committed"


def test_dispatcher_discovers_command_modules_lazily() -> None:
    code = textwrap.dedent(
        f"""
        import json, sys
        sys.path.insert(0, {str(EXPERIMENTS)!r})
        import eval_rag
        parser = eval_rag.build_parser()
        heavy = sorted(
            name for name in sys.modules
            if name.split(".")[0] in {sorted(HEAVY_ROOTS)!r} or name.startswith(("wsi_ai.generation", "wsi_ai.retrieval"))
        )
        commands = [parser.parse_args(argv).command for argv in (["init", "--kind", "ragdev"], ["preflight", "--run", "x", "--stage", "retrieval"])]
        print(json.dumps({{"heavy": heavy, "modules": eval_rag.command_module_names(), "commands": commands}}))
        """
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=False)
    assert result.returncode == 0, result.stderr
    seen = json.loads(result.stdout)
    assert seen["heavy"] == [], "building the parser must import no heavy or retrieval/generation module"
    assert seen["commands"] == ["init", "preflight"]
    assert "harness" in seen["modules"] and seen["modules"] == sorted(seen["modules"])
    assert not any(name.startswith("_") for name in seen["modules"])


def test_dispatcher_picks_up_a_new_command_module_without_editing_it(tmp_path: Path) -> None:
    """A new module in ``eval_rag_cmds`` becomes a command; ``eval_rag.py`` is not edited (D-11 registry)."""
    copy = tmp_path / "experiments"
    shutil.copytree(EXPERIMENTS / "eval_rag_cmds", copy / "eval_rag_cmds", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(SCRIPT, copy / "eval_rag.py")
    (copy / "eval_rag_cmds" / "probe_extra.py").write_text(
        textwrap.dedent(
            """
            import argparse

            def register(subparsers):
                parser = subparsers.add_parser("probe-extra", help="test probe")
                parser.set_defaults(handler=lambda args: print('{"probe": true}'))
            """
        ),
        encoding="utf-8",
    )
    (copy / "eval_rag_cmds" / "_hidden.py").write_text("raise RuntimeError('underscore modules are never imported')\n", encoding="utf-8")
    result = subprocess.run([sys.executable, str(copy / "eval_rag.py"), "probe-extra"], capture_output=True, text=True, timeout=120, cwd=tmp_path, check=False)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"probe": True}
    helped = subprocess.run([sys.executable, str(copy / "eval_rag.py"), "--help"], capture_output=True, text=True, timeout=120, cwd=tmp_path, check=False)
    assert helped.returncode == 0 and "probe-extra" in helped.stdout and "init" in helped.stdout


def test_help_lists_init_and_preflight(tmp_path: Path) -> None:
    result = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=120, cwd=tmp_path, check=False)
    assert result.returncode == 0, result.stderr
    assert "init" in result.stdout and "preflight" in result.stdout


# --------------------------------------------------------------------------- preflight (17-09 task 2)
SWAPPED_CHECKS = ("llm_digest", "bge_m3_digest", "selene_digest")


def _init(world: RagWorld, runs: Path, kind: str = "ragdev") -> Path:
    """``init --kind <kind>`` in dry-run mode; returns the absolute run directory."""
    result = cli(world, runs, "init", "--kind", kind, DRY)
    assert result.returncode == 0, result.stderr
    return Path(json.loads(result.stdout)["run_dir"])


def _preflight_json(run_dir: Path) -> dict:
    return json.loads((run_dir / "preflight.json").read_text(encoding="utf-8"))


def test_preflight_dry_run_writes_preflight_json_with_absolute_paths(world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    result = cli(world, runs, "preflight", "--run", str(run_dir), "--stage", "retrieval", DRY)
    assert result.returncode == 0, result.stderr
    printed = json.loads(result.stdout)
    assert printed["ok"] is True and printed["stage"] == "retrieval" and printed["split"] == "dev"
    assert printed["preflight"] == str(run_dir / "preflight.json")

    report = _preflight_json(run_dir)
    assert report["schema"] == "rag-preflight/1.0"
    assert report["stage"] == "retrieval" and report["split"] == "dev" and report["dry_run"] is True
    assert report["run_id"] == run_dir.name and report["ok"] is True
    checks = report["checks"]
    for name in ("index", "gold", "protocol"):
        assert checks[name]["ok"] is True and checks[name]["status"] == "ok", (name, checks[name])
        assert name in report["required"]
    # the digest checks of a dry run are recorded as skipped and never pass silently as ok
    for name in SWAPPED_CHECKS:
        entry = checks[name]
        assert entry["ok"] is False and entry["status"] == "skipped" and "skipped: dry run" in entry["detail"], (name, entry)
        assert name not in report["required"]
    assert checks["index_fixture_free"]["status"] == "skipped"
    assert all(set(entry) >= {"ok", "detail", "status", "error_code"} for entry in checks.values())

    machine = report["machine"]
    assert machine["mem_available_gib"] > 0 and machine["swap_free_gib"] >= 0
    top = machine["top_rss"]
    assert 1 <= len(top) <= 5 and top == sorted(top, key=lambda row: -row["rss_mib"])
    assert all(isinstance(row["pid"], int) and isinstance(row["name"], str) and row["rss_mib"] >= 0 for row in top)

    resolved = report["resolved_paths"]
    assert {"gold_set", "indexes_dir", "runs_dir", "assistant_dir", "jobs_dir", "audit_db", "frozen"} <= set(resolved)
    assert all(Path(value).is_absolute() for value in resolved.values())
    assert Path(resolved["runs_dir"]) == runs.resolve() and Path(resolved["gold_set"]) == world.gold_dir
    assert Path(report["run_dir"]) == run_dir


def test_preflight_json_is_git_ignored() -> None:
    probe = "experiments/runs/20260101-0000_ragdev_00000000/preflight.json"
    result = subprocess.run(
        ["git", "check-ignore", "-q", probe], capture_output=True, check=False, cwd=str(EXPERIMENTS.parent)
    )
    assert result.returncode == 0, "preflight.json holds absolute paths and must stay git-ignored"


def test_preflight_refuses_unverified_index(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = _init(fresh_world, runs)
    chunks = fresh_world.indexes_dir / fresh_world.index_id / "chunks.jsonl"
    chunks.write_bytes(chunks.read_bytes() + b"\n")
    result = cli(fresh_world, runs, "preflight", "--run", str(run_dir), "--stage", "retrieval", DRY)
    assert result.returncode == 4, result.stderr
    assert stderr_error(result)["error"] == "index_unavailable"
    report = _preflight_json(run_dir)  # the file is still written, with every check recorded
    assert report["ok"] is False
    assert report["checks"]["index"]["ok"] is False and report["checks"]["index"]["error_code"] == "index_unavailable"
    assert report["checks"]["gold"]["ok"] is True


def test_preflight_test_split_requires_frozen_joint(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = _init(fresh_world, runs)
    args = ("preflight", "--run", str(run_dir), "--stage", "retrieval", "--split", "test", DRY)
    refused = cli(fresh_world, runs, *args)
    assert refused.returncode == 2, refused.stderr
    assert stderr_error(refused)["error"] == "protocol_not_frozen"
    assert _preflight_json(run_dir)["checks"]["frozen_joint"]["ok"] is False
    # the dev split never needs the freeze file
    dev = cli(fresh_world, runs, "preflight", "--run", str(run_dir), "--stage", "retrieval", DRY)
    assert dev.returncode == 0, dev.stderr
    assert _preflight_json(run_dir)["checks"]["frozen_joint"]["status"] == "not_required"
    # a committed joint block opens the test split
    write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    allowed = cli(fresh_world, runs, *args)
    assert allowed.returncode == 0, allowed.stderr
    report = _preflight_json(run_dir)
    assert report["split"] == "test" and report["checks"]["frozen_joint"]["ok"] is True
    assert "frozen_joint" in report["required"]


def test_preflight_real_mode_refuses_the_synthetic_index_and_unreachable_digests(world: RagWorld, tmp_path: Path) -> None:
    """Without the dry-run flag the world is judged as a real campaign: its fixture index and the port-9 Ollama fail."""
    runs = tmp_path / "runs"
    no_switch = {"remove": ("WSI_ALLOW_SYNTHETIC_CORPUS",)}
    init = cli(world, runs, "init", "--kind", "ragdev", **no_switch)
    assert init.returncode == 0, init.stderr
    run_dir = Path(json.loads(init.stdout)["run_dir"])
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert manifest["honesty_level"] == "IMPLEMENTED" and manifest["dry_run"] is False
    # the first failing required check, in check order, decides the exit code
    retrieval = cli(world, runs, "preflight", "--run", str(run_dir), "--stage", "retrieval", **no_switch)
    assert retrieval.returncode == 4 and stderr_error(retrieval)["error"] == "index_unavailable"
    checks = _preflight_json(run_dir)["checks"]
    assert checks["index_fixture_free"]["error_code"] == "fixture_leak" and checks["index_fixture_free"]["required"]
    assert checks["synthetic_switch"]["ok"] is True
    assert checks["bge_m3_digest"]["error_code"] == "llm_unavailable"  # the closed port 9, never a live Ollama (D-53)
    # a stage that needs no index fails on its own required check only
    judge = cli(world, runs, "preflight", "--run", str(run_dir), "--stage", "judge", **no_switch)
    assert judge.returncode == 4 and stderr_error(judge)["error"] == "llm_unavailable"
    report = _preflight_json(run_dir)
    assert "index" not in report["required"] and report["checks"]["index"]["status"] == "failed"
    assert report["checks"]["selene_digest"]["required"] and report["ok"] is False


def test_preflight_stage_required_sets(world: RagWorld, tmp_path: Path) -> None:
    """Stages differ in what they require: a failing optional check is recorded but does not fail the command."""
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    seen: dict[str, list[str]] = {}
    for stage in ("retrieval", "generation", "judge", "nli", "safety", "audit", "systems"):
        result = cli(world, runs, "preflight", "--run", str(run_dir), "--stage", stage, DRY)
        report = _preflight_json(run_dir)
        seen[stage] = report["required"]
        assert report["stage"] == stage
        if result.returncode != 0:  # only a required dry-run check may fail the synthetic world
            assert stderr_error(result)["error"] in {report["checks"][name]["error_code"] for name in report["required"]}
    assert {"index", "gold", "protocol"} <= set(seen["retrieval"])
    assert {"index", "gold", "protocol", "upstream_symbols"} <= set(seen["generation"])
    assert "safety_suite" in seen["safety"] and "safety_suite" not in seen["retrieval"]
    assert "upstream_symbols" in seen["systems"]


def test_cli_errors_are_json_on_stderr_with_d11_exit_codes(world: RagWorld, fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    cfgsha8 = load_rag_config(world.config_path).cfgsha8
    # an unknown run directory (a valid run id that does not exist)
    unknown = cli(world, runs, "preflight", "--run", f"20260101-0000_ragdev_{cfgsha8}", "--stage", "retrieval", DRY)
    assert unknown.returncode == 2 and stderr_error(unknown)["error"] == "path_outside_repo"
    # a well-named run directory outside the runs root
    elsewhere = tmp_path / "elsewhere" / f"20260101-0000_ragdev_{cfgsha8}"
    elsewhere.mkdir(parents=True)
    outside = cli(world, runs, "preflight", "--run", str(elsewhere), "--stage", "retrieval", DRY)
    assert outside.returncode == 2 and stderr_error(outside)["error"] == "path_outside_repo"
    # a guard refusal: the synthetic switch is set and the dry-run flag is absent
    refused = cli(world, runs, "preflight", "--run", "x", "--stage", "retrieval")
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "synthetic_refused"
    # runtime missing: a published index that no longer verifies
    run_dir = _init(fresh_world, tmp_path / "runs2")
    chunks = fresh_world.indexes_dir / fresh_world.index_id / "chunks.jsonl"
    chunks.write_bytes(chunks.read_bytes() + b"\n")
    missing = cli(fresh_world, tmp_path / "runs2", "preflight", "--run", str(run_dir), "--stage", "retrieval", DRY)
    assert missing.returncode == 4 and stderr_error(missing)["error"] == "index_unavailable"
    # internal: an unreadable evaluation config
    broken = world.repo / "broken_eval_config.yaml"
    broken.write_text("schema_version: [unterminated\n", encoding="utf-8")
    internal = cli(world, runs, "init", "--kind", "ragdev", "--config", str(broken), DRY)
    assert internal.returncode == 6 and stderr_error(internal)["error"] == "internal"
    # a usage error: the same one-line JSON object, exit 2
    usage = cli(world, runs, "preflight", "--run", "x", "--stage", "no-such-stage", DRY)
    assert usage.returncode == 2
    last = [line for line in usage.stderr.splitlines() if line.strip()][-1]
    assert json.loads(last)["error"] == "usage"


def test_run_command_maps_every_failure_to_its_d11_exit_code(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds._common import run_command
    from wsi_ai.evaluation.rag_config import EXIT_BY_CODE
    from wsi_ai.evaluation.rag_run import EvalError
    from wsi_ai.runtime.gpu_lease import GpuBusyError
    from wsi_ai.runtime.paths import PathConfigError

    def raising(exc: BaseException):
        def handler(_args: object) -> int:
            raise exc

        return handler

    for code, exit_code in EXIT_BY_CODE.items():
        assert run_command(raising(EvalError(code, "m")), argparse_namespace()) == exit_code
        assert json.loads(capsys.readouterr().err) == {"error": code, "message": "m"}
    assert run_command(raising(GpuBusyError("held", reason="lease_held")), argparse_namespace()) == 5
    assert json.loads(capsys.readouterr().err)["error"] == "gpu_busy"
    assert run_command(raising(PathConfigError("bad")), argparse_namespace()) == 2
    assert json.loads(capsys.readouterr().err)["error"] == "path_outside_repo"
    assert run_command(raising(RuntimeError("x" * 500)), argparse_namespace()) == 6
    internal = json.loads(capsys.readouterr().err)
    assert internal["error"] == "internal" and internal["message"].startswith("unexpected RuntimeError") and len(internal["message"]) < 260
    assert run_command(lambda _args: None, argparse_namespace()) == 0


def argparse_namespace():
    import argparse

    return argparse.Namespace()


# --------------------------------------------------------------------------- paths, isolation and the synthetic switch (17-09 task 3)
def _inside(path: Path, *roots: Path) -> bool:
    resolved = path.resolve()
    return any(resolved == root.resolve() or resolved.is_relative_to(root.resolve()) for root in roots)


def test_eval_paths_absolute_and_inside_repo(world: RagWorld, tmp_path: Path) -> None:
    """init and preflight resolve the same absolute, contained paths from '/', src/backend and the repository root (D-52)."""
    runs = tmp_path / "runs"
    allowed = (world.repo, Path(tempfile.gettempdir()))
    cwds = [Path("/"), REAL_REPO / "src" / "backend", world.repo]
    labels, resolved_sets, printed = [], [], []
    for cwd in cwds:
        init = cli(world, runs, "init", "--kind", "ragdev", DRY, cwd=cwd)
        assert init.returncode == 0, (cwd, init.stderr)
        run_dir = Path(json.loads(init.stdout)["run_dir"])
        printed.append(str(run_dir))
        manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
        labels.append(manifest["resolved_paths"])
        # a CWD-relative --run and a CWD-relative --config are taken from the CWD once, at start
        relative_run = os.path.relpath(run_dir, cwd)
        relative_config = os.path.relpath(world.config_path, cwd)
        for extra in ((), ("--config", relative_config)):
            result = cli(world, runs, "preflight", "--run", relative_run, "--stage", "retrieval", DRY, *extra, cwd=cwd)
            assert result.returncode == 0, (cwd, extra, result.stderr)
            report = _preflight_json(run_dir)
            assert Path(report["run_dir"]) == run_dir
            resolved_sets.append(report["resolved_paths"])
        shutil.rmtree(run_dir)  # the same minute and config would refuse a second run directory
    assert len(set(printed)) == 1 and all(entry == labels[0] for entry in labels)
    assert all(entry == resolved_sets[0] for entry in resolved_sets)
    for name, value in resolved_sets[0].items():
        path = Path(value)
        assert path.is_absolute(), name
        assert _inside(path, *allowed), f"{name} resolves outside the repository and the temp dir"
    assert all(not value.startswith("/") for value in labels[0].values())


def test_eval_paths_are_independent_of_the_cwd_for_the_real_repository_root(world: RagWorld, tmp_path: Path) -> None:
    """Without WSI_REPO_ROOT the root comes from the installed package, never from the CWD (init only: no data read)."""
    seen = []
    for index, cwd in enumerate((Path("/"), REAL_REPO / "src" / "backend", REAL_REPO)):
        runs = tmp_path / f"runs{index}"
        init = cli(world, runs, "init", "--kind", "ragdev", DRY, cwd=cwd, remove=("WSI_REPO_ROOT",))
        assert init.returncode == 0, (cwd, init.stderr)
        run_dir = Path(json.loads(init.stdout)["run_dir"])
        manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
        seen.append(manifest["resolved_paths"])
    assert seen[0] == seen[1] == seen[2]
    assert seen[0]["gold_set"] == "knowledge/eval/gold_v1" and seen[0]["protocol"] == "experiments/configs/eval_protocol_rag.yaml"


_VOLATILE_NAMES = frozenset({"dispatcher.json", "gpu.lock", "gpu.lock.json"})
_VOLATILE_SUFFIXES = ("-wal", "-shm", "-journal")


def _tree_state(root: Path) -> object:
    """The state of a production store, absence included: ``"absent"`` or ``{relative path: (kind, size, mtime_ns, sha256)}``.

    Runtime files of a concurrently running dev backend (live lock, dispatcher state, job logs, SQLite sidecars) are left out,
    exactly as in the session-level guard of ``experiments/conftest.py``.
    """
    if not root.exists() and not root.is_symlink():
        return "absent"
    state: dict[str, tuple] = {".": ("dir",)}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if "logs" in rel.parts or path.name in _VOLATILE_NAMES or path.name.endswith(_VOLATILE_SUFFIXES):
            continue
        stat = path.lstat()
        if path.is_file() and not path.is_symlink():
            digest = hashlib.sha256()
            with path.open("rb") as handle:
                for block in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(block)
            state[rel.as_posix()] = ("file", stat.st_size, stat.st_mtime_ns, digest.hexdigest())
        else:
            state[rel.as_posix()] = ("dir" if path.is_dir() else "link",)
    return state


def test_tree_state_distinguishes_absent_changed_and_created(tmp_path: Path) -> None:
    """The snapshot helper of the production-store test itself: absence, creation, content change and removal are visible."""
    root = tmp_path / "assistant"
    assert _tree_state(root) == "absent"
    root.mkdir()
    empty = _tree_state(root)
    assert empty != "absent"
    (root / "audit.sqlite3").write_bytes(b"aaaa")
    created = _tree_state(root)
    assert created != empty
    (root / "audit.sqlite3").write_bytes(b"bbbb")
    assert _tree_state(root) != created
    (root / "gpu.lock").write_text("volatile", encoding="utf-8")
    assert _tree_state(root) == _tree_state(root)
    shutil.rmtree(root)
    assert _tree_state(root) == "absent"


def test_production_assistant_and_jobs_untouched(world: RagWorld, fresh_world: RagWorld, tmp_path: Path) -> None:
    """A dry-run init + preflight never opens the real assistant or jobs store, nor creates it where it does not exist (R-40)."""
    real_stores = (REAL_REPO / "data" / "assistant", REAL_REPO / "data" / "jobs")
    before = [_tree_state(path) for path in real_stores]

    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    assert cli(world, runs, "preflight", "--run", str(run_dir), "--stage", "retrieval", DRY).returncode == 0
    assert cli(world, runs, "preflight", "--run", str(run_dir), "--stage", "systems", DRY).returncode == 0
    # the world's own stores: the jobs dir keeps its (empty) state, the assistant dir is never created
    assert _tree_state(world.assistant_dir) == "absent"
    assert _tree_state(world.jobs_dir) == {".": ("dir",)} and not any(world.eval_locks_dir.iterdir())

    # with the store variables unset the defaults point below the world's data root: still nothing is created there
    defaults = {"remove": ("WSI_ASSISTANT_DIR", "WSI_AUDIT_DB", "WSI_JOBS_DIR")}
    runs2 = tmp_path / "runs2"
    result = cli(fresh_world, runs2, "init", "--kind", "ragdev", DRY, **defaults)
    assert result.returncode == 0, result.stderr
    run2 = Path(json.loads(result.stdout)["run_dir"])
    assert cli(fresh_world, runs2, "preflight", "--run", str(run2), "--stage", "systems", DRY, **defaults).returncode == 0
    data = fresh_world.repo / "data"
    assert not (data / "assistant").exists() and not (data / "jobs").exists()

    assert [_tree_state(path) for path in real_stores] == before


@pytest.mark.parametrize("command", ["init", "preflight"])
def test_user_commands_refuse_synthetic_corpus_env_outside_dry_run(world: RagWorld, tmp_path: Path, command: str) -> None:
    runs = tmp_path / "runs"
    dry_run_dir = _init(world, runs)  # an existing run, so only the switch can be the reason for the refusal
    args = ("init", "--kind", "ragdev") if command == "init" else ("preflight", "--run", str(dry_run_dir), "--stage", "retrieval")
    for value in ("1", "true", "anything"):
        result = cli(world, runs, *args, WSI_ALLOW_SYNTHETIC_CORPUS=value)
        assert result.returncode == 2, (value, result.stderr)
        assert stderr_error(result)["error"] == "synthetic_refused"
    assert [p.name for p in runs.iterdir()] == [dry_run_dir.name], "a refused command creates no run directory"
    assert not (dry_run_dir / "preflight.json").exists()
    # the refusal comes before the run is even resolved
    unresolved = cli(world, runs, "preflight", "--run", "does-not-matter", "--stage", "retrieval")
    assert unresolved.returncode == 2 and stderr_error(unresolved)["error"] == "synthetic_refused"


def test_run_outside_runs_dir_refused(world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    cfgsha8 = run_dir.name.rsplit("_", 1)[1]
    elsewhere = tmp_path / "elsewhere"
    outside = elsewhere / f"20260101-0000_ragdev_{cfgsha8}"
    outside.mkdir(parents=True)
    nested = run_dir / "inner"
    nested.mkdir()
    link = runs / f"20260101-0002_ragdev_{cfgsha8}"
    link.symlink_to(outside, target_is_directory=True)
    refs = {
        "absolute path outside the runs dir": str(outside),
        "relative path that escapes the runs dir": os.path.relpath(outside, runs),
        "directory nested inside a run": str(nested),
        "the runs dir itself": str(runs),
        "a symlink inside the runs dir that points outside": str(link),
        "a run id for a directory that does not exist": f"20260101-0003_ragdev_{cfgsha8}",
        "an id-shaped traversal": f"../elsewhere/{outside.name}",
    }
    for label, ref in refs.items():
        result = cli(world, runs, "preflight", "--run", ref, "--stage", "retrieval", DRY, cwd=runs)
        assert result.returncode == 2, (label, result.stderr)
        assert stderr_error(result)["error"] == "path_outside_repo", label
    assert list(outside.iterdir()) == [], "nothing may be written outside the runs dir"
    assert not (nested / "preflight.json").exists() and not (runs / "preflight.json").exists()


# --------------------------------------------------------------------------- retrieve and score-retrieval (17-11 task 1)
ROW_KEYS = {
    "item_id", "group_id", "split", "lang", "intent", "kind", "system", "fingerprint", "status", "status_reason",
    "post_provenance", "selected", "drops", "drop_stages", "timings_ms", "r2_ties",
}
RANKED_KEYS = {"chunk_id", "rank", "score", "cosine", "list_id"}
SCORED_METRICS = {"Recall@3", "Recall@5", "Recall@10", "MRR@10", "nDCG@5", "nDCG@10", "nugget_coverage@6", "judged@10"}


def _dev_run(world: RagWorld, runs: Path, *, m1: bool = True) -> Path:
    """``init --kind ragdev`` plus the synthetic ``m1_sources.json`` (what ``select-m1`` writes in a real campaign)."""
    run_dir = _init(world, runs)
    if m1:
        write_synthetic_m1_sources(run_dir)
    return run_dir


def _results(run_dir: Path, system: str) -> list[dict]:
    path = run_dir / "retrieval" / system / "results.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _floor_zero_world(world: RagWorld) -> None:
    """Commit a freeze that records ``similarity_floor`` 0.0: the synthetic corpus has cosines near 0.11, so the shipped 0.40
    floor drops every vector hit; a dev run follows the freeze file, so R1 and R3 then return rankings."""
    write_synthetic_joint_freeze(world, thresholds=THRESHOLDS, retriever_config=RetrieverConfig(similarity_floor=0.0))


def test_retrieve_and_score_dev_synthetic(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    _floor_zero_world(world)
    runs = tmp_path / "runs"
    run_dir = _dev_run(world, runs)
    locks_before = sorted(world.eval_locks_dir.rglob("*"))
    done = cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "B0,R1,R2,R3", DRY)
    assert done.returncode == 0, done.stderr
    summary = json.loads(done.stdout)
    assert set(summary["systems"]) == {"B0", "R1", "R2", "R3"} and summary["split"] == "dev"

    # 8 Q&A items and 2 report items x 2 intents for the three retrievers; B0 needs a question, so Q&A only
    expected_rows = {"R1": 12, "R2": 12, "R3": 12, "B0": 8}
    fingerprints = {}
    for system, count in expected_rows.items():
        rows = _results(run_dir, system)
        assert len(rows) == count, (system, len(rows))
        for row in rows:
            assert set(row) == ROW_KEYS and row["system"] == system and row["split"] == "dev"
            assert row["kind"] in {"qa", "report"} and re.fullmatch(r"rcfg_[0-9a-f]{16}", row["fingerprint"])
            ranked = row["post_provenance"]
            assert len(ranked) <= 10 and [e["rank"] for e in ranked] == list(range(1, len(ranked) + 1))
            assert all(set(e) == RANKED_KEYS for e in ranked)
            assert len(row["selected"]) <= 6 and set(row["drops"]) == set(row["drop_stages"])
            assert row["timings_ms"]["total"] >= 0
        fingerprints[system] = {row["fingerprint"] for row in rows}
        assert len(fingerprints[system]) == 1
    assert len({next(iter(f)) for f in fingerprints.values()}) == 4, "every system has its own configuration fingerprint"
    assert {row["intent"] for row in _results(run_dir, "R3") if row["kind"] == "report"} == {"summary", "next_steps"}
    assert {row["intent"] for row in _results(run_dir, "R3") if row["kind"] == "qa"} == {"terminology", "next_steps"}
    assert all(row["kind"] == "qa" for row in _results(run_dir, "B0"))
    assert all(e["list_id"] == "bm25" and e["cosine"] is None for row in _results(run_dir, "B0") for e in row["post_provenance"])
    for system in ("B0", "R1", "R3"):  # these return evidence on the synthetic corpus (floor 0.0)
        assert any(row["post_provenance"] and row["selected"] for row in _results(run_dir, system)), system
    assert any(e["cosine"] is not None for row in _results(run_dir, "R1") for e in row["post_provenance"])
    r2 = _results(run_dir, "R2")  # ADR-63: the compiled KG's evidence survives provenance, so kg_only rows with a question match rank
    assert len(r2) == 12
    assert sum(1 for row in r2 if row["post_provenance"] and row["selected"]) == 8, "4 Q&A rows and the 4 report rows retrieve KG evidence"
    short = [row for row in r2 if not row["post_provenance"]]
    assert len(short) == 4 and {row["kind"] for row in short} == {"qa"}, "the Q&A rows without a question match are kept, empty"
    assert {(row["status"], row["status_reason"]) for row in short} == {("insufficient_evidence", "no_question_match")}

    before = {system: (run_dir / "retrieval" / system / "results.jsonl").read_bytes() for system in expected_rows}
    again = cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "B0,R1,R2,R3", DRY)
    assert again.returncode == 0, again.stderr
    for system, stats in json.loads(again.stdout)["systems"].items():
        assert stats["written"] == 0 and stats["resumed"] == stats["rows"] == expected_rows[system], "a rerun resumes"
        assert (run_dir / "retrieval" / system / "results.jsonl").read_bytes() == before[system]

    scored = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert scored.returncode == 0, scored.stderr
    printed = json.loads(scored.stdout)
    metrics_path = run_dir / "retrieval" / "metrics.json"
    assert printed["metrics"] == str(metrics_path) and printed["test_access_count"] == 0
    records = read_metrics_file(metrics_path)  # validates every row as metric-record/1.0
    assert len(records) == 4 * 3 * 3 * len(SCORED_METRICS) == printed["n_records"]
    assert {r.metric for r in records} == SCORED_METRICS
    assert {r.metric_family for r in records} == {"retrieval"} and {r.unit for r in records} == {"group_id"}
    assert {r.system_or_condition for r in records} == {"B0", "R1", "R2", "R3"}
    assert {(r.lang, r.intent) for r in records} == {
        (lang, intent) for lang in ("all", "en", "vi") for intent in ("all", "next_steps", "terminology")
    }
    assert {r.split for r in records} == {"dev"} and {r.test_access_count for r in records} == {0}
    assert {r.honesty_level for r in records} == {"SYNTHETIC-TESTED"}
    assert all("dev (used for decisions)" in (r.honesty_note or "") for r in records)
    assert {r.m1_provenance for r in records} == {"synthetic_test_fixture"}
    for record in records:
        if record.value is None:
            assert record.reason and record.n_groups == 0
        else:
            assert 0.0 <= record.value <= 1.0 and record.n_groups >= 1 and record.n_items >= record.n_groups
    # the qrels judge every chunk of the synthetic index, so what is ranked is judged
    judged = [r for r in records if r.metric == "judged@10"]
    assert all(r.value == 1.0 or (r.value is None and r.reason == "empty_ranking") for r in judged)
    by_key = {(r.system_or_condition, r.lang, r.intent, r.metric): r for r in records}
    for system in ("B0", "R1", "R3"):
        assert by_key[(system, "all", "all", "judged@10")].value == 1.0
        assert by_key[(system, "all", "all", "Recall@10")].value > 0.0, "the systems that retrieve find relevant chunks"
    r2_all = by_key[("R2", "all", "all", "nDCG@10")]
    assert (r2_all.value, r2_all.n_items, r2_all.n_groups) == (0.0, 8, 2), "R2 finds nothing relevant and its empty rankings stay in the denominators as 0"
    assert by_key[("R2", "all", "all", "judged@10")].value == 1.0, "the ranked KG evidence is judged by the synthetic qrels"

    envelope = json.loads(metrics_path.read_text(encoding="utf-8"))
    assert envelope["schema"] == "metric-records/1.0" and envelope["split"] == "dev"
    assert envelope["label"] == "dev (used for decisions)"
    assert "not clinician-validated" in envelope["authorship_label"]
    assert set(envelope["empty_rankings"]) == {"B0", "R1", "R2", "R3"} and set(envelope["drop_counts"]) == {"B0", "R1", "R2", "R3"}
    assert envelope["timings_ms"]["R3"]["total"]["p50"] <= envelope["timings_ms"]["R3"]["total"]["p95"]
    assert envelope["exclusions"]["no_relevant_judged"]["groups"] == 0
    assert sorted(world.eval_locks_dir.rglob("*")) == locks_before, "a dev run never touches the held-out lock"


def test_dev_run_without_a_freeze_uses_the_shipped_defaults_and_the_fingerprints_match_the_freeze(
    fresh_world: RagWorld, tmp_path: Path
) -> None:
    """Before any freeze a dev run is the code defaults (floor 0.40 refuses the synthetic corpus: honest empty rankings for the
    vector systems; the kg_only R2 ranks its KG evidence, which the cosine floor never touches, ADR-63); the R3 fingerprint is
    the very ``rcfg`` the joint freeze of the same defaults records."""
    runs = tmp_path / "runs"
    run_dir = _dev_run(fresh_world, runs)
    assert not fresh_world.frozen_path.exists()
    assert cli(fresh_world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "R1,R2,R3", DRY).returncode == 0
    assert all(not row["post_provenance"] for row in _results(run_dir, "R1")), "the floor refuses every vector hit"
    for system in ("R2", "R3"):  # the cosine floor never touches KG evidence, which kg_only and hybrid keep (ADR-63)
        assert any(row["post_provenance"] for row in _results(run_dir, system)), system
    assert any(row["drops"].get("below_similarity_floor") for row in _results(run_dir, "R1"))
    assert cli(fresh_world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY).returncode == 0
    ndcg = {
        r.system_or_condition: r
        for r in read_metrics_file(run_dir / "retrieval" / "metrics.json")
        if (r.metric, r.lang, r.intent) == ("nDCG@10", "all", "all")
    }
    assert all((r.value, r.n_groups) == (0.0, 2) for r in ndcg.values()), "nothing relevant retrieved scores 0, it is not dropped"
    fingerprint = _results(run_dir, "R3")[0]["fingerprint"]
    frozen = write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)  # the same defaults, committed afterwards
    assert fingerprint == frozen.joint.rcfg == frozen.retrieval.rcfg
    assert {_results(run_dir, s)[0]["fingerprint"] for s in ("R1", "R2", "R3")} != {fingerprint}


def test_retrieve_rows_mirror_production_inputs(
    world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The requests are what the product sends: sanitised question, gold label, M1 confidence, follow_up, item language."""
    import argparse

    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds
    from wsi_ai.evaluation.gold import load_gold_set
    from wsi_ai.generation.sanitize import sanitize_question
    from wsi_ai.retrieval.retriever import GraphRAGRetriever

    runs = tmp_path / "runs"
    run_dir = _dev_run(world, runs)
    for name in [name for name in os.environ if name.startswith("WSI_")]:
        monkeypatch.delenv(name)
    for name, value in world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if name.startswith("WSI_"):
            monkeypatch.setenv(name, value)
    seen: list[tuple[str, object]] = []
    original = GraphRAGRetriever.retrieve_with_trace

    def spy(self: GraphRAGRetriever, req: object):
        seen.append((self.config.mode, req))
        return original(self, req)

    monkeypatch.setattr(GraphRAGRetriever, "retrieve_with_trace", spy)
    args = argparse.Namespace(run=str(run_dir), config=None, allow_synthetic_dry_run=True, split="dev", systems="R1,R2,R3")
    assert retrieval_cmds.cmd_retrieve(args) == 0
    capsys.readouterr()

    gold = load_gold_set(world.gold_dir)
    items = {item.qid: item for item in gold.items if item.split == "dev"}
    task_id = load_rag_config(world.config_path).cfg.task_id
    modes = {mode for mode, _ in seen}
    assert modes == {"vector_only", "kg_only", "hybrid"}, "R1, R2 and R3 differ only by the retriever mode"
    qa = [(mode, req) for mode, req in seen if req.intent == "follow_up"]
    assert len(qa) == 3 * len(items)
    by_question = {sanitize_question(item.question).text: item for item in items.values()}
    for mode, req in qa:
        item = by_question[req.question]  # the request carries exactly the sanitised question text
        assert req.task_id == task_id and req.predicted_label == item.label and req.output_language == item.lang
        assert (req.confidence.value, req.confidence.calibrated) == (0.93, True), "the M1 'high' record, never a constant of the code"
    report = [req for _, req in seen if req.intent != "follow_up"]
    assert {req.intent for req in report} == {"summary", "next_steps"} and all(req.question is None for req in report)
    assert {req.confidence.value for req in report} == {0.93}, "the dev report items are the 'high' bucket of the synthetic world"

    # the question is sanitised: markup is neutralised and PII redacted before it reaches the retriever
    dirty = _gold_with_first_dev_question(
        gold, "<b>What does TTF-1 mean</b> for jane.doe@example.org\u200b?"
    )
    entries = retrieval_cmds._entries(dirty, "dev", load_rag_config(world.config_path).cfg, json.loads((run_dir / "m1_sources.json").read_text()))
    text = next(e.request.question for e in entries if e.kind == "qa")
    assert "<" not in text and "\u200b" not in text and "[redacted]" in text and "jane.doe" not in text

    # a run without m1_sources.json is refused: there is no confidence to mirror
    bare = _dev_run(world, tmp_path / "runs_bare", m1=False)
    refused = cli(world, tmp_path / "runs_bare", "retrieve", "--run", str(bare), "--split", "dev", DRY)
    assert refused.returncode == 4 and stderr_error(refused)["error"] == "upstream_missing"
    assert "m1_sources.json" in stderr_error(refused)["message"]
    assert not (bare / "retrieval").exists(), "nothing is written before the M1 record is read"


def _gold_with_first_dev_question(gold: object, question: str) -> object:
    """A gold-set stand-in whose first dev question text is *question* (everything else as loaded)."""
    import dataclasses
    from types import SimpleNamespace

    items = list(gold.items)
    first = next(i for i, item in enumerate(items) if item.split == "dev")
    items[first] = dataclasses.replace(items[first], question=question)
    return SimpleNamespace(items=tuple(items), groups=gold.groups, report_items=gold.report_items)


def test_retrieve_test_split_refused_before_the_joint_freeze(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_dir = _dev_run(fresh_world, runs)
    args = ("retrieve", "--run", str(run_dir), "--split", "test", DRY)
    refused = cli(fresh_world, runs, *args)
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "protocol_not_frozen"
    scored = cli(fresh_world, runs, "score-retrieval", "--run", str(run_dir), "--split", "test", DRY)
    assert scored.returncode == 2 and stderr_error(scored)["error"] == "protocol_not_frozen"
    assert not (run_dir / "retrieval").exists() and not list(fresh_world.eval_locks_dir.rglob("*.json"))


def test_retrieve_test_split_refuses_config_drift_without_spending_the_access(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    document = json.loads(fresh_world.frozen_path.read_text(encoding="utf-8"))
    document["retrieval"]["tuned_params"]["tau"] = 0.3  # the live hybrid rcfg now differs from frozen.joint.rcfg
    fresh_world.frozen_path.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    _commit(fresh_world, "drifted tuned parameters")
    run_dir = _init(fresh_world, runs, "rag")
    write_synthetic_m1_sources(run_dir)
    drift = cli(fresh_world, runs, "retrieve", "--run", str(run_dir), "--split", "test", DRY)
    assert drift.returncode == 2, drift.stderr
    assert stderr_error(drift)["error"] == "config_drift" and "rcfg" in stderr_error(drift)["message"]
    assert not list(fresh_world.eval_locks_dir.rglob("*.json")), "a refused run must not spend the held-out access"
    assert not (run_dir / "retrieval" / "R3" / "results.jsonl").exists()


def test_retrieve_and_score_test_split_share_one_access_after_the_synthetic_joint_freeze(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    run_dir = _init(fresh_world, runs, "rag")
    write_synthetic_m1_sources(run_dir)
    retrieved = cli(fresh_world, runs, "retrieve", "--run", str(run_dir), "--split", "test", DRY)
    assert retrieved.returncode == 0, retrieved.stderr
    assert json.loads(retrieved.stdout)["test_access_count"] == 1
    rows = _results(run_dir, "R3")
    assert len(rows) == 8 and {row["split"] for row in rows} == {"test"} and {row["kind"] for row in rows} == {"qa"}
    frozen = load_rag_frozen(fresh_world.frozen_path).frozen
    assert {row["fingerprint"] for row in rows} == {frozen.joint.rcfg}, "R3 runs the frozen hybrid configuration"
    locks = sorted(fresh_world.eval_locks_dir.rglob("*.json"))
    assert [path.parent.name for path in locks] == ["rag_gold_v1"]
    assert json.loads(locks[0].read_text(encoding="utf-8"))["access_count"] == 1
    scored = cli(fresh_world, runs, "score-retrieval", "--run", str(run_dir), "--split", "test", DRY)
    assert scored.returncode == 0, scored.stderr
    assert json.loads(scored.stdout)["test_access_count"] == 1, "scoring repeats the same joint subject"
    assert json.loads(locks[0].read_text(encoding="utf-8"))["access_count"] == 1
    records = read_metrics_file(run_dir / "retrieval" / "metrics.json")
    assert {r.split for r in records} == {"test"} and {r.test_access_count for r in records} == {1}
    assert all("dev (used for decisions)" not in (r.honesty_note or "") for r in records)


# --------------------------------------------------------------------------- comparisons, gaps, gates (17-11 task 2)
FAMILY_METRICS = ("nDCG@10", "nugget_coverage@6")
CONTRASTS = ("R3-R1", "R3-R2", "R1-R2")


def _scored_dev_run(world: RagWorld, runs: Path) -> Path:
    """A dev run of B0, R1, R2 and R3 (floor-0.0 freeze, so the synthetic corpus ranks) that is retrieved and scored."""
    _floor_zero_world(world)
    run_dir = _dev_run(world, runs)
    done = cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "B0,R1,R2,R3", DRY)
    assert done.returncode == 0, done.stderr
    scored = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert scored.returncode == 0, scored.stderr
    return run_dir


def _json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_comparisons_holm_families_and_en_vi_gap(
    fresh_world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds
    from wsi_ai.evaluation import stats
    from wsi_ai.evaluation.wording import DESCRIPTIVE_PREFIX

    assert retrieval_cmds.RETRIEVAL_HOLM_FAMILIES == {metric: CONTRASTS for metric in FAMILY_METRICS}
    run_dir = _scored_dev_run(fresh_world, tmp_path / "runs")
    path = run_dir / "retrieval" / "comparisons.json"
    doc = _json(path)
    assert doc["schema"] == "rag-retrieval-comparisons/1.0" and doc["split"] == "dev" and doc["unit"] == "group_id"
    assert doc["alpha"] == 0.05 and doc["test_access_count"] == 0
    assert doc["holm_families"] == {metric: list(CONTRASTS) for metric in FAMILY_METRICS}
    assert doc["family"] == "descriptive", "a dev run is used for decisions: no confirmatory claim is worded"

    for metric in FAMILY_METRICS:
        family = doc["comparisons"][metric]
        assert set(family) == set(CONTRASTS)  # the file is written with sorted keys; the family order is in holm_families
        for name, entry in family.items():
            a, b = name.split("-")
            assert (entry["a"], entry["b"], entry["metric"]) == (a, b, metric)
            assert set(entry) >= {"delta", "ci95", "ci_method", "p", "p_method", "p_holm", "n_groups", "wording"}
            assert entry["n_groups"] == 2 and len(entry["ci95"]) == 2 and entry["ci95"][0] <= entry["delta"] <= entry["ci95"][1]
            assert "B=10000" in entry["ci_method"] and "cluster=group_id" in entry["ci_method"]
            assert 0.0 <= entry["p"] <= entry["p_holm"] <= 1.0
            assert entry["wording"]["code"] == "descriptive" and entry["wording"]["text"].startswith(DESCRIPTIVE_PREFIX)
        adjusted = stats.holm_adjust({name: entry["p"] for name, entry in family.items()})
        assert {name: entry["p_holm"] for name, entry in family.items()} == adjusted, "Holm within the metric, Phase 5's adjustment"
        assert family["R3-R1"]["delta"] + family["R1-R2"]["delta"] == pytest.approx(family["R3-R2"]["delta"]), "one sign convention a - b"
    assert doc["comparisons"]["nDCG@10"]["R3-R2"]["delta"] > 0.0, "R3 retrieves, R2 is empty on the synthetic KG"

    assert "B0" not in json.dumps(doc["comparisons"]), "B0 is descriptive: no contrast, no Holm family"
    assert set(doc["descriptive"]["B0"]) == set(FAMILY_METRICS) and '"p"' not in json.dumps(doc["descriptive"])

    gap = doc["en_vi_gap"]
    assert set(gap) == {"B0", "R1", "R2", "R3"}
    for block in gap.values():
        for metric in FAMILY_METRICS:
            entry = block[metric]
            assert (entry["a"], entry["b"]) == ("EN", "VI") and entry["n_groups"] == 2 and "p" in entry and "p_holm" not in entry
            assert entry["wording"]["code"] == "descriptive"
        ratio = block["recall@5_vi_en_ratio"]
        assert set(ratio) >= {"en", "vi", "ratio", "limitation"}
        assert ratio["limitation"] == (ratio["ratio"] is not None and ratio["ratio"] < 0.9)
    assert gap["R2"]["recall@5_vi_en_ratio"]["ratio"] is None, "an all-empty system has no ratio, never a made-up one"
    assert gap["R2"]["recall@5_vi_en_ratio"]["reason"]

    before = path.read_bytes()  # the seeds are pre-registered: a rescore reproduces the file byte for byte
    again = cli(fresh_world, tmp_path / "runs", "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert again.returncode == 0, again.stderr
    assert path.read_bytes() == before


def test_vi_en_ratio_flags_a_limitation_below_point_nine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds

    flagged = retrieval_cmds.vi_en_ratio({"g1": 0.8, "g2": 0.6}, {"g1": 0.5, "g2": 0.5})
    assert flagged["ratio"] == pytest.approx(0.5 / 0.7) and flagged["limitation"] is True
    fine = retrieval_cmds.vi_en_ratio({"g1": 0.8}, {"g1": 0.72})
    assert fine["ratio"] == pytest.approx(0.9) and fine["limitation"] is False, "exactly 0.9 is not below the floor"
    none = retrieval_cmds.vi_en_ratio({"g1": 0.0}, {"g1": 0.0})
    assert none["ratio"] is None and none["limitation"] is False and none["reason"] == "en_recall_zero"
    assert retrieval_cmds.vi_en_ratio({}, {})["reason"] == "no_scored_groups"


def test_report_groups_scored_separately_unblinded(fresh_world: RagWorld, tmp_path: Path) -> None:
    run_dir = _scored_dev_run(fresh_world, tmp_path / "runs")
    doc = _json(run_dir / "retrieval" / "comparisons.json")
    report = doc["report_groups"]
    assert report["label"] == "unblinded" and report["test"] is None
    assert "label x confidence band" in report["note"]
    assert set(report["systems"]) == {"R1", "R2", "R3"}, "B0 needs a question, a report request has none"
    for block in report["systems"].values():
        assert block["rows"] == 4 and block["intents"] == {"next_steps": 2, "summary": 2}
        assert set(block) >= {"empty", "selected_mean", "ranked_mean", "drop_counts", "timings_ms"}
    assert report["systems"]["R2"]["empty"] == 0 and report["systems"]["R2"]["selected_mean"] > 0, "the report requests match the KG (ADR-63)"
    assert report["systems"]["R3"]["empty"] == 0 and report["systems"]["R3"]["selected_mean"] > 0
    text = json.dumps(report)
    assert not any(key in text for key in ('"p"', "p_holm", "ci95", "delta", "wording")), "a report group enters no test"
    # and they enter no scored table either: the Q&A groups only, so the denominators of the headline do not move
    records = read_metrics_file(run_dir / "retrieval" / "metrics.json")
    # (judged@10 leaves an empty ranking out: the R2 Q&A rows without a question match have none, so it can count fewer groups)
    assert {r.n_groups for r in records if (r.lang, r.intent) == ("all", "all") and r.value is not None and r.metric != "judged@10"} == {2}
    assert all(entry["n_groups"] == 2 for family in doc["comparisons"].values() for entry in family.values())
    gold_groups = {row["group_id"] for row in _results(run_dir, "R3") if row["kind"] == "report"}
    assert len(gold_groups) == 1 and gold_groups.isdisjoint(json.dumps(doc["comparisons"]).split('"'))


def test_r2_rows_with_no_evidence_counted_not_dropped(fresh_world: RagWorld, tmp_path: Path) -> None:
    """The kg_only Q&A rows whose question matches no KG term are rows, not missing rows: empty, counted and scored as 0."""
    run_dir = _scored_dev_run(fresh_world, tmp_path / "runs")
    r1, r2, r3 = (_results(run_dir, system) for system in ("R1", "R2", "R3"))
    assert len(r1) == len(r2) == len(r3) == 12, "kg_only keeps every request: a short-circuit is a row, not a missing row"
    r2_qa = [row for row in r2 if row["kind"] == "qa"]
    empty_qa = [row for row in r2_qa if not row["post_provenance"] and not row["selected"]]
    assert len(r2_qa) == 8 and len(empty_qa) == 4, "half of the Q&A questions match no KG term"
    assert {(row["status"], row["status_reason"]) for row in empty_qa} == {("insufficient_evidence", "no_question_match")}
    assert all(row["post_provenance"] and row["selected"] for row in r2 if row not in empty_qa), "the other rows rank KG evidence (ADR-63)"

    envelope = _json(run_dir / "retrieval" / "metrics.json")
    empties = envelope["empty_rankings"]
    assert empties["R2"]["rows"] == empties["R1"]["rows"] == 8 and empties["R2"]["empty"] == 4
    assert empties["R3"]["empty"] == 0 and empties["R2"]["short_circuited"] == 4
    records = {(r.system_or_condition, r.lang, r.intent, r.metric): r for r in read_metrics_file(run_dir / "retrieval" / "metrics.json")}
    for lang in ("all", "en", "vi"):
        for metric in ("Recall@10", "nDCG@10", "nugget_coverage@6"):
            cell = records[("R2", lang, "all", metric)]
            assert cell.value == 0.0 and cell.n_groups == 2, "empty rankings score 0 and stay in the denominator (the KG evidence is not gold-relevant)"
    comparisons = _json(run_dir / "retrieval" / "comparisons.json")["comparisons"]
    for metric in FAMILY_METRICS:
        assert comparisons[metric]["R3-R2"]["n_groups"] == 2 and comparisons[metric]["R1-R2"]["n_groups"] == 2
    assert _json(run_dir / "retrieval" / "judged_at_k.json")["judged_at_10"]["R2"] == 1.0, "the empty rankings are left out, the ranked ones are judged"


def test_unjudged_pool_refused_on_test_split(fresh_world: RagWorld, tmp_path: Path) -> None:
    from wsi_ai.evaluation.testing.rag_world import write_synthetic_qrels

    world = fresh_world
    runs = tmp_path / "runs"
    write_synthetic_joint_freeze(world, thresholds=THRESHOLDS, retriever_config=RetrieverConfig(similarity_floor=0.0))
    run_dir = _init(world, runs, "rag")
    write_synthetic_m1_sources(run_dir)
    assert cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "test", "--systems", "R1,R2,R3", DRY).returncode == 0
    ranked = next(row for row in _results(run_dir, "R3") if row["kind"] == "qa" and row["post_provenance"])
    victim = (ranked["group_id"], ranked["post_provenance"][0]["chunk_id"])
    write_synthetic_qrels(world, skip=frozenset({victim}))

    refused = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "test", DRY)
    assert refused.returncode == 2, refused.stderr
    error = stderr_error(refused)
    assert error["error"] == "unjudged_pool" and "judged_at_k.json" in error["message"]
    assert not (run_dir / "retrieval" / "metrics.json").exists() and not (run_dir / "retrieval" / "comparisons.json").exists()
    judged = _json(run_dir / "retrieval" / "judged_at_k.json")
    assert judged["split"] == "test" and set(judged) >= {"judged_at_10", "judged_at_5", "unjudged", "unjudged_pairs"}
    assert judged["unjudged"]["R3"] >= 1 and judged["judged_at_10"]["R3"] < 1.0
    assert [victim[0], victim[1]] in judged["unjudged_pairs"]["R3"]
    lock = next(world.eval_locks_dir.rglob("*.json"))
    assert _json(lock)["access_count"] == 1, "the refusal spends no further access"

    # the dev split never refuses (it is used for decisions) but reports the same number
    write_synthetic_qrels(world)  # judge everything again: the held-out scoring now passes and records 1.0
    passed = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "test", DRY)
    assert passed.returncode == 0, passed.stderr
    judged = _json(run_dir / "retrieval" / "judged_at_k.json")
    assert judged["judged_at_10"]["R3"] == 1.0 and judged["unjudged"] == {"R1": 0, "R2": 0, "R3": 0}
    comparisons = _json(run_dir / "retrieval" / "comparisons.json")
    assert comparisons["split"] == "test" and comparisons["family"] == "confirmatory" and comparisons["test_access_count"] == 1
    assert comparisons["comparisons"]["nDCG@10"]["R3-R1"]["wording"]["code"] != "descriptive"
    assert _json(lock)["access_count"] == 1


def test_unjudged_chunks_are_reported_but_not_refused_on_dev(fresh_world: RagWorld, tmp_path: Path) -> None:
    from wsi_ai.evaluation.testing.rag_world import write_synthetic_qrels

    runs = tmp_path / "runs"
    _floor_zero_world(fresh_world)
    run_dir = _dev_run(fresh_world, runs)
    assert cli(fresh_world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "R3", DRY).returncode == 0
    ranked = next(row for row in _results(run_dir, "R3") if row["kind"] == "qa" and row["post_provenance"])
    write_synthetic_qrels(fresh_world, skip=frozenset({(ranked["group_id"], ranked["post_provenance"][0]["chunk_id"])}))
    scored = cli(fresh_world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert scored.returncode == 0, scored.stderr
    judged = _json(run_dir / "retrieval" / "judged_at_k.json")
    assert judged["unjudged"]["R3"] >= 1 and judged["judged_at_10"]["R3"] < 1.0


# --------------------------------------------------------------------------- dev tuning and the embedder A/B (17-11 task 3)
N_QA_DEV = 8  # the synthetic world's dev Q&A items (2 groups x 2 paraphrases x EN and VI)
N_GRID = 9


def _tune_args(run_dir: Path, *extra: str) -> tuple[str, ...]:
    return ("tune", "--run", str(run_dir), *extra, DRY)


def test_tune_small_gain_keeps_default(fresh_world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds

    default = "tau0.4_wkg0.7_kvec20"
    ids = ("tau0.3_wkg0.5_kvec20", default, "tau0.5_wkg1_kvec20")
    small = retrieval_cmds.decide_grid(dict(zip(ids, (0.61, 0.60, 0.59), strict=True)), default, 0.02)
    assert small["decision"] == "keep_default" and small["best_id"] == ids[0]
    assert small["gain"] == pytest.approx(0.01) and "below" in small["reason"]
    enough = retrieval_cmds.decide_grid(dict(zip(ids, (0.63, 0.60, 0.59), strict=True)), default, 0.02)
    assert enough["decision"] == "adopt" and enough["winner_id"] == ids[0] and enough["gain"] == pytest.approx(0.03)
    exact = retrieval_cmds.decide_grid(dict(zip(ids, (0.62, 0.60, 0.59), strict=True)), default, 0.02)
    assert exact["decision"] == "adopt", "a gain of exactly tuning_min_gain adopts (at least 0.02)"
    tie = retrieval_cmds.decide_grid({ids[0]: 0.6, default: 0.6}, default, 0.0)
    assert tie["decision"] == "keep_default", "a tie keeps the default even when the minimum gain is zero"
    assert retrieval_cmds.decide_grid({ids[0]: 0.5, default: 0.6}, default, 0.02)["decision"] == "keep_default"
    undefined = retrieval_cmds.decide_grid({ids[0]: 0.7, default: None}, default, 0.02)
    assert undefined["decision"] == "keep_default" and undefined["reason"] == "default_undefined"

    # on the synthetic world every vector hit is below the grid floors (cosines near 0.11): nothing to adopt
    runs = tmp_path / "runs"
    run_dir = _dev_run(fresh_world, runs)
    ran = cli(fresh_world, runs, *_tune_args(run_dir))
    assert ran.returncode == 0, ran.stderr
    assert not (run_dir / "retrieval" / "tuning.json").exists() and not (run_dir / "retrieval" / "ADR_draft.md").exists()
    applied = cli(fresh_world, runs, *_tune_args(run_dir, "--apply"))
    assert applied.returncode == 0, applied.stderr
    doc = _json(run_dir / "retrieval" / "tuning.json")
    assert doc["decision"] == "keep_default" and doc["split"] == "dev" and doc["metric"] == "nDCG@10"
    assert doc["adopted"] == {"tau": 0.4, "w_kg": 0.7, "k_vec": 20} and doc["default"]["combo_id"] == default
    assert len(doc["grid"]) == N_GRID and all(arm["ndcg10"] == 0.0 for arm in doc["grid"])
    assert doc["min_gain"] == 0.02 and set(doc["never_tuned"]) == {"max_items", "max_tokens_est"}
    assert doc["challenger"]["decision"] == "not_run" and doc["challenger"]["reason"] == "no_challenger_index"
    assert (run_dir / "retrieval" / "ADR_draft.md").read_text(encoding="utf-8").startswith("# ADR draft")


def test_tune_runs_the_grid_on_r3_over_this_runs_dev_rows_and_adopts_a_large_gain(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    config = fresh_world.repo / "experiments" / "configs" / "eval_rag_floor_grid.yaml"
    text = fresh_world.config_path.read_text(encoding="utf-8")
    grid = "tuning_grid:\n  tau:\n  - 0.0\n  - 0.4\n  w_kg:\n  - 0.7\n  k_vec: 20\n"
    config.write_text(text.replace("tuning_grid:\n  tau:\n  - 0.3\n  - 0.4\n  - 0.5\n  w_kg:\n  - 0.5\n  - 0.7\n  - 1.0\n  k_vec: 20\n", grid), encoding="utf-8")
    assert grid in config.read_text(encoding="utf-8")
    init = cli(fresh_world, runs, "init", "--kind", "ragdev", "--config", str(config), DRY)
    assert init.returncode == 0, init.stderr
    run_dir = Path(json.loads(init.stdout)["run_dir"])
    write_synthetic_m1_sources(run_dir)
    locks_before = sorted(fresh_world.eval_locks_dir.rglob("*"))

    # --apply before any retrieval is refused: it scores rows, it never retrieves
    early = cli(fresh_world, runs, *_tune_args(run_dir, "--apply", "--config", str(config)))
    assert early.returncode == 4 and stderr_error(early)["error"] == "upstream_missing"

    ran = cli(fresh_world, runs, *_tune_args(run_dir, "--config", str(config)))
    assert ran.returncode == 0, ran.stderr
    printed = json.loads(ran.stdout)
    assert set(printed["arms"]) == {"tau0_wkg0.7_kvec20", "tau0.4_wkg0.7_kvec20"} and printed["challenger"] is None
    tuning = run_dir / "retrieval" / "tuning"
    for combo in printed["arms"]:
        rows = [json.loads(line) for line in (tuning / combo / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(rows) == N_QA_DEV and {row["system"] for row in rows} == {"R3"} and {row["kind"] for row in rows} == {"qa"}
        assert {row["split"] for row in rows} == {"dev"}
    arms = _json(tuning / "arms.json")
    configs = {name: arm["config"] for name, arm in arms["arms"].items()}
    shipped = RetrieverConfig()
    for combo, retriever_config in configs.items():
        assert retriever_config["mode"] == "hybrid" and retriever_config["max_items"] == shipped.max_items, combo
        assert retriever_config["max_tokens_est"] == shipped.max_tokens_est, "max_items and max_tokens_est are never tuned"
    assert {c["similarity_floor"] for c in configs.values()} == {0.0, 0.4}
    before = {combo: (tuning / combo / "results.jsonl").read_bytes() for combo in printed["arms"]}
    again = cli(fresh_world, runs, *_tune_args(run_dir, "--config", str(config)))
    assert again.returncode == 0, again.stderr
    assert {combo: (tuning / combo / "results.jsonl").read_bytes() for combo in printed["arms"]} == before, "a rerun resumes"

    applied = cli(fresh_world, runs, *_tune_args(run_dir, "--apply", "--config", str(config)))
    assert applied.returncode == 0, applied.stderr
    doc = _json(run_dir / "retrieval" / "tuning.json")
    assert doc["decision"] == "adopt" and doc["winner"]["combo_id"] == "tau0_wkg0.7_kvec20"
    assert doc["adopted"] == {"tau": 0.0, "w_kg": 0.7, "k_vec": 20}
    assert doc["winner"]["gain_vs_default"] >= doc["min_gain"] and doc["default"]["ndcg10"] == 0.0
    assert doc["judged_at_10_dev"]["tau0_wkg0.7_kvec20"] == 1.0 and doc["all_judged"] is True
    assert doc["judged_at_10_dev"]["tau0.4_wkg0.7_kvec20"] == 1.0, "at floor 0.4 the hybrid arm still ranks KG evidence (ADR-63), and the qrels judge it"
    adr = (run_dir / "retrieval" / "ADR_draft.md").read_text(encoding="utf-8")
    assert "tau0_wkg0.7_kvec20" in adr and "RETRIEVER_VERSION" in adr and "dev (used for decisions)" in adr
    assert sorted(fresh_world.eval_locks_dir.rglob("*")) == locks_before, "tuning never touches the held-out lock"


def test_tune_challenger_adoption_rules(fresh_world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds

    rules = {"adopt_min_gain": 0.03, "vi_max_drop": 0.01}

    def decide(gain: float, vi_drop: float, events: tuple = ()) -> dict:
        return retrieval_cmds.decide_challenger(
            baseline=0.50, challenger=0.50 + gain, baseline_vi=0.48, challenger_vi=0.48 - vi_drop, events=list(events), **rules
        )

    assert decide(0.04, 0.02)["decision"] == "reject" and "vi_drop_above_max" in decide(0.04, 0.02)["reasons"]
    adopted = decide(0.04, 0.005)
    assert adopted["decision"] == "adopt" and adopted["reasons"] == [] and adopted["gain"] == pytest.approx(0.04)
    assert decide(0.04, 0.01)["decision"] == "adopt", "a VI drop of exactly 0.01 is allowed (at most 0.01)"
    assert decide(0.029, 0.0)["decision"] == "reject" and "gain_below_min" in decide(0.029, 0.0)["reasons"]
    assert decide(0.03, 0.0)["decision"] == "adopt", "a gain of exactly 0.03 adopts"
    oom = decide(0.04, 0.005, events=({"kind": "oom", "detail": "x"},))
    assert oom["decision"] == "reject" and "events_recorded" in oom["reasons"]
    unavailable = decide(0.04, 0.0, events=({"kind": "unavailable", "detail": "x"},))
    assert unavailable["decision"] == "reject"
    undefined = retrieval_cmds.decide_challenger(baseline=None, challenger=0.5, baseline_vi=None, challenger_vi=0.4, events=[], **rules)
    assert undefined["decision"] == "reject" and "undefined_ndcg" in undefined["reasons"]
    better_vi = retrieval_cmds.decide_challenger(baseline=0.5, challenger=0.54, baseline_vi=0.4, challenger_vi=0.45, events=[], **rules)
    assert better_vi["decision"] == "adopt" and better_vi["vi_drop"] == pytest.approx(-0.05), "a VI gain is a negative drop"

    # end to end on the synthetic world (its single index stands in for the challenger in a dry run)
    runs = tmp_path / "runs"
    run_dir = _dev_run(fresh_world, runs)
    ran = cli(fresh_world, runs, *_tune_args(run_dir, "--challenger-index", fresh_world.index_id))
    assert ran.returncode == 0, ran.stderr
    assert json.loads(ran.stdout)["challenger"] == {"index_id": fresh_world.index_id, "rows": N_QA_DEV, "events": 0}
    challenger_rows = [json.loads(line) for line in (run_dir / "retrieval" / "tuning" / "challenger" / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(challenger_rows) == N_QA_DEV and {row["system"] for row in challenger_rows} == {"R3"}
    assert cli(fresh_world, runs, *_tune_args(run_dir, "--apply", "--challenger-index", fresh_world.index_id)).returncode == 0
    challenger = _json(run_dir / "retrieval" / "tuning.json")["challenger"]
    assert challenger["decision"] == "reject" and "gain_below_min" in challenger["reasons"] and challenger["events"] == []
    assert challenger["index_id"] == fresh_world.index_id and challenger["rules"] == rules


def test_tune_challenger_events_reject_the_challenger(
    fresh_world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """An out-of-memory or unavailable event during the challenger run is recorded and rejects it, whatever its scores."""
    import argparse

    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds
    from wsi_ai.retrieval.retriever import GraphRAGRetriever

    runs = tmp_path / "runs"
    run_dir = _dev_run(fresh_world, runs)
    for name in [name for name in os.environ if name.startswith("WSI_")]:
        monkeypatch.delenv(name)
    for name, value in fresh_world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if name.startswith("WSI_"):
            monkeypatch.setenv(name, value)

    class OutOfMemory(RuntimeError):
        error_code = "llm_unavailable"

    calls: list[int] = []
    original = GraphRAGRetriever.retrieve_with_trace

    def flaky(self: GraphRAGRetriever, req: object):
        calls.append(1)
        if len(calls) > N_GRID * N_QA_DEV + 2:  # the grid arms are done; the third challenger request fails
            raise OutOfMemory("model requires more system memory than is available (out of memory)")
        return original(self, req)

    monkeypatch.setattr(GraphRAGRetriever, "retrieve_with_trace", flaky)
    base = {"run": str(run_dir), "config": None, "allow_synthetic_dry_run": True, "split": "dev", "qrels": None}
    args = argparse.Namespace(**base, apply=False, challenger_index=fresh_world.index_id)
    assert retrieval_cmds.cmd_tune(args) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["challenger"]["events"] == 1 and printed["challenger"]["rows"] == 2
    monkeypatch.setattr(GraphRAGRetriever, "retrieve_with_trace", original)
    assert retrieval_cmds.cmd_tune(argparse.Namespace(**base, apply=True, challenger_index=fresh_world.index_id)) == 0
    challenger = _json(run_dir / "retrieval" / "tuning.json")["challenger"]
    assert challenger["decision"] == "reject" and "events_recorded" in challenger["reasons"] and challenger["complete"] is False
    assert [event["kind"] for event in challenger["events"]] == ["oom"]


def test_tune_refuses_test_split(fresh_world: RagWorld, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    write_synthetic_joint_freeze(fresh_world, thresholds=THRESHOLDS)
    run_dir = _init(fresh_world, runs, "rag")
    write_synthetic_m1_sources(run_dir)
    for extra in ((), ("--apply",)):
        refused = cli(fresh_world, runs, *_tune_args(run_dir, "--split", "test", *extra))
        assert refused.returncode == 2, refused.stderr
        error = stderr_error(refused)
        assert error["error"] == "test_access_refused" and "dev split only" in error["message"]
    assert not (run_dir / "retrieval").exists() and not list(fresh_world.eval_locks_dir.rglob("*.json")), "no retrieval, no access"
    helped = subprocess.run([sys.executable, str(SCRIPT), "--help"], capture_output=True, text=True, timeout=120, check=False)
    assert "tune" in helped.stdout


# --------------------------------------------------------------------------- pool and annotate (17-12 task 1)
N_GROUP_QIDS = 4  # one synthetic group: two paraphrases, each in EN and VI
REFERENCE = "student-1"


def _world_git(world: RagWorld, *args: str) -> None:
    """Run git in the world's own tmp repository (hooks off, inherited GIT_* variables stripped)."""
    env = {k: v for k, v in world.environ.items() if not k.startswith("GIT_")}
    base = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-C", str(world.repo)]
    subprocess.run([*base, *args], check=True, capture_output=True, env=env)


def _drop_world_qrels(world: RagWorld) -> Path:
    """Remove the complete synthetic qrels so that ``pool`` has pairs to ask for; returns the qrels path."""
    qrels = world.repo / "knowledge" / "eval" / "qrels" / "qrels_v1.jsonl"
    qrels.unlink()
    qrels.with_name("qrels_v1.meta.json").unlink()
    return qrels


def _annotate(
    world: RagWorld,
    runs: Path,
    run_dir: Path,
    task: str,
    labels: str | list[str],
    *extra: str,
    annotator: str = REFERENCE,
    round_number: int = 1,
) -> subprocess.CompletedProcess[str]:
    """``annotate`` with a scripted stdin: one label per line (a list is joined with newlines)."""
    script = labels if isinstance(labels, str) else "\n".join(labels) + "\n"
    runs.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, str(SCRIPT), "annotate", "--run", str(run_dir), "--task", task, "--round", str(round_number), "--annotator", annotator, *extra, DRY],
        input=script,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(world.repo),
        env=world.env(WSI_EXPERIMENTS_RUNS_DIR=runs),
    )


def test_init_preflight_retrieve_pool_score_dev_synthetic(fresh_world: RagWorld, tmp_path: Path) -> None:
    """The whole dev path through the CLI: init, preflight, M1 sources, retrieve, pool, a scripted blind annotate, score-retrieval."""
    from wsi_ai.evaluation import pooling
    from wsi_ai.evaluation.gold import QrelRow
    from wsi_ai.privacy import scan_committed_json

    world = fresh_world
    _floor_zero_world(world)
    qrels = _drop_world_qrels(world)
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    flight = cli(world, runs, "preflight", "--run", str(run_dir), "--stage", "retrieval", DRY)
    assert flight.returncode == 0, flight.stderr
    write_synthetic_m1_sources(run_dir)  # what select-m1 --allow-synthetic-m1 writes: the synthetic M1 file (see the 17-12 summary)
    locks_before = sorted(world.eval_locks_dir.rglob("*"))
    done = cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "B0,R1,R2,R3", DRY)
    assert done.returncode == 0, done.stderr

    # pool: ids only, blind, nothing judged yet
    pooled = cli(world, runs, "pool", "--run", str(run_dir), "--split", "dev", DRY)
    assert pooled.returncode == 0, pooled.stderr
    printed = json.loads(pooled.stdout)
    assert printed["n_judged"] == 0 and printed["n_unjudged"] == printed["n_pool"] > 0 and printed["n_groups"] == 2
    todo = Path(printed["todo"])
    assert todo.parent == qrels.parent and re.fullmatch(r"pool_dev_[0-9a-f]{8}\.todo\.jsonl", todo.name)
    todo_rows = [json.loads(line) for line in todo.read_text(encoding="utf-8").splitlines()]
    assert len(todo_rows) == printed["n_unjudged"] and all(set(row) == {"group_id", "chunk_id"} for row in todo_rows)
    assert len({(r["group_id"], r["chunk_id"]) for r in todo_rows}) == len(todo_rows), "each pair is asked once"
    assert not scan_committed_json(todo_rows)
    assert todo.name == pooling.pool_todo_name("dev", [pooling.PoolEntry(r["group_id"], r["chunk_id"]) for r in todo_rows])
    pointer = _json(run_dir / "human" / "pool_dev.json")
    assert pointer["todo"] == f"knowledge/eval/qrels/{todo.name}" and pointer["n_unjudged"] == len(todo_rows)
    assert pool_rows_have_no_system_hint(todo)

    # annotate round 1: a scripted session labels every pair; a closed stdin would have been a quit
    grades = [("2", "1", "2", "0")[i % 4] for i in range(len(todo_rows))]
    labelled = _annotate(world, runs, run_dir, "relevance", grades)
    assert labelled.returncode == 0, labelled.stderr
    summary = json.loads(labelled.stdout)
    assert summary["labelled"] == len(todo_rows) and summary["remaining"] == 0 and summary["quit"] is False
    assert summary["qrels_judgments"] == len(todo_rows) and "item" in labelled.stderr, "the screen goes to stderr, stdout is the result"

    rows = [json.loads(line) for line in (run_dir / "human" / "labels_relevance_round1.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == len(todo_rows) and {r["annotator"] for r in rows} == {REFERENCE} and {r["round"] for r in rows} == {1}
    assert {r["task"] for r in rows} == {"relevance"} and {tuple(r["labels"]) for r in rows} == {("label",)}
    assert {r["item_ref"] for r in rows} == {f"{r['group_id']}|{r['chunk_id']}" for r in todo_rows}

    qrel_rows = [QrelRow.model_validate_json(line) for line in qrels.read_text(encoding="utf-8").splitlines()]  # Phase 12 qrels/1.0
    assert len(qrel_rows) == len(todo_rows) * N_GROUP_QIDS, "one row per qid of the judged group, identical values"
    assert not scan_committed_json([row.model_dump() for row in qrel_rows])
    meta = _json(qrels.with_name("qrels_v1.meta.json"))
    assert meta["schema"] == "qrels/1.0" and meta["index_id"] == world.index_id
    export = world.repo / "knowledge" / "eval" / "labels" / run_dir.name / "relevance_round1.jsonl"
    assert summary["exports"] == [str(export)]
    exported = [json.loads(line) for line in export.read_text(encoding="utf-8").splitlines()]
    assert len(exported) == len(todo_rows) and all("time_s" not in row for row in exported)
    assert not scan_committed_json(exported), "the ids-only export passes the committed-JSON scan"
    assert sorted(world.eval_locks_dir.rglob("*")) == locks_before, "dev never touches the held-out lock"

    # 17-23's agreement reads exactly these files: student-1 round 1 is the reference
    reference = _evaluators()._Human(run_dir).primary("relevance")
    assert set(reference) == {r["item_ref"] for r in rows}
    assert {ref: labels["label"] for ref, labels in reference.items()} == {r["item_ref"]: r["labels"]["label"] for r in rows}

    # a re-pool asks for nothing; scoring finds every ranked chunk judged
    again = cli(world, runs, "pool", "--run", str(run_dir), "--split", "dev", DRY)
    assert again.returncode == 0, again.stderr
    assert json.loads(again.stdout)["n_unjudged"] == 0 and json.loads(again.stdout)["todo"] is None
    scored = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert scored.returncode == 0, scored.stderr
    metrics = read_metrics_file(run_dir / "retrieval" / "metrics.json")
    judged_rows = {(r.system_or_condition, r.lang, r.intent): r for r in metrics if r.metric == "judged@10"}
    for system in ("B0", "R1", "R3"):
        assert judged_rows[(system, "all", "all")].value == 1.0, system
    judged = _json(run_dir / "retrieval" / "judged_at_k.json")
    assert {system: judged["unjudged"][system] for system in ("B0", "R1", "R2", "R3")} == {"B0": 0, "R1": 0, "R2": 0, "R3": 0}
    assert judged["judged_at_10"]["R3"] == 1.0
    assert _json(run_dir / "retrieval" / "metrics.json")["exclusions"]["no_relevant_judged"]["groups"] == 0


def pool_rows_have_no_system_hint(todo: Path) -> bool:
    """A to-do line is exactly ``{group_id, chunk_id}``: no system, rank, score, list or fingerprint can be in the file."""
    text = todo.read_text(encoding="utf-8")
    return not any(word in text for word in ("R1", "R2", "R3", "B0", "rank", "score", "bm25", "rcfg_"))


def test_annotate_refused_before_protocol_committed(fresh_world: RagWorld, tmp_path: Path) -> None:
    """D-09: an untracked, staged-only or modified protocol is refused before any label; a committed one is allowed."""
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    protocol = world.protocol_path.relative_to(world.repo).as_posix()
    locks_before = sorted(world.eval_locks_dir.rglob("*"))

    def refused(case: str) -> None:
        result = _annotate(world, runs, run_dir, "relevance", "2\n")
        assert result.returncode == 2, (case, result.stderr)
        error = stderr_error(result)
        assert error["error"] == "protocol_not_frozen" and case in error["message"], (case, error)
        assert not (run_dir / "human").exists(), "no label file may exist before the protocol commit"
        assert not (world.repo / "knowledge" / "eval" / "labels").exists()

    original = world.protocol_path.read_text(encoding="utf-8")
    _world_git(world, "rm", "--cached", "-q", protocol)  # still in HEAD, dropped from the index: the file is untracked
    refused("untracked")
    _world_git(world, "add", protocol)
    assert commit_state(world.protocol_path) == "committed"
    world.protocol_path.write_text(original + "# edited after the commit\n", encoding="utf-8")
    refused("modified")  # a working-tree edit
    _world_git(world, "add", protocol)
    refused("modified")  # a staged edit: a plain `git diff --quiet` would call it clean
    world.protocol_path.write_text(original, encoding="utf-8")
    _world_git(world, "add", protocol)
    assert commit_state(world.protocol_path) == "committed"
    _world_git(world, "rm", "--cached", "-q", "-f", protocol)  # HEAD no longer has the file ...
    _world_git(world, "commit", "-q", "-m", "protocol removed")
    _world_git(world, "add", protocol)  # ... and the index alone does
    refused("staged_only")
    _world_git(world, "commit", "-q", "-m", "protocol committed")
    assert commit_state(world.protocol_path) == "committed"

    # the allowed case: a committed protocol reaches the next gate (the pool pointer), which is a different refusal
    allowed = _annotate(world, runs, run_dir, "relevance", "2\n")
    assert allowed.returncode == 4, allowed.stderr
    assert stderr_error(allowed)["error"] == "upstream_missing" and "pool" in stderr_error(allowed)["message"]
    assert sorted(world.eval_locks_dir.rglob("*")) == locks_before


def _evaluators():
    """17-23's evaluators command module (its sample-file helpers and the agreement reader), imported the way the dispatcher does."""
    import importlib

    if str(EXPERIMENTS) not in sys.path:
        sys.path.insert(0, str(EXPERIMENTS))
    return importlib.import_module("eval_rag_cmds.evaluators")


def _sentence_sample(run_dir: Path, n: int = 10) -> list:
    from wsi_ai.evaluation.annotation import AnnotationItem

    ev = _evaluators()
    items = [
        AnnotationItem(
            item_ref=f"out_{index:016x}|s{index % 3:02d}",
            display={"sentence": f"Synthetic sentence number {index}.", "chunks": [f"Synthetic chunk text {index}."]},
            strata={"condition": "R3" if index % 2 else "R1", "language": "en" if index < n // 2 else "vi", "nli": "entail", "llm_text": "yes", "split": "test"},
        )
        for index in range(n)
    ]
    ev.write_sample_file(ev.sample_path(run_dir, "sentence", 1), items)
    return items


def test_annotate_sample_tasks_round2_window_and_missing_samples(fresh_world: RagWorld, tmp_path: Path) -> None:
    """D-15/D-16: a sample-file task, the 7-day window, the persisted 20 % round-2 sample, student-2 on it, and the missing-sample exits."""
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    ev = _evaluators()
    sample = _sentence_sample(run_dir)

    # round 1 by the reference annotator: all ten sentences
    first = _annotate(world, runs, run_dir, "sentence", ["supported", "2", "unsupported", "contradicted", "1"] * 2)
    assert first.returncode == 0, first.stderr
    printed = json.loads(first.stdout)
    assert printed["n_items"] == 10 and printed["labelled"] == 10 and printed["qrels"] is None
    export = world.repo / "knowledge" / "eval" / "labels" / run_dir.name / "sentence_round1.jsonl"
    assert printed["exports"] == [str(export)] and len(export.read_text(encoding="utf-8").splitlines()) == 10

    def deviations() -> list:
        return json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))["deviations"]

    # round 2 inside the window is refused; nothing is drawn, written or recorded
    early = _annotate(world, runs, run_dir, "sentence", "supported\n", round_number=2)
    assert early.returncode == 2 and stderr_error(early)["error"] == "too_early_for_round2"
    assert not ev.sample_path(run_dir, "sentence", 2).exists() and deviations() == []

    # --force-early draws the 20 % sample, persists it before the first label and records the deviation
    forced = _annotate(world, runs, run_dir, "sentence", ["supported", "partial"], "--force-early", round_number=2)
    assert forced.returncode == 0, forced.stderr
    assert json.loads(forced.stdout)["n_items"] == 2 and json.loads(forced.stdout)["labelled"] == 2
    round2 = ev.sample_path(run_dir, "sentence", 2)
    drawn = ev.read_sample_file(round2)
    assert len(drawn) == 2 and {i.item_ref for i in drawn} <= {i.item_ref for i in sample}
    assert [d["deviation"] for d in deviations()] == ["round2_forced_early"]
    assert deviations()[0]["task"] == "sentence" and deviations()[0]["required_days"] == 7
    persisted = round2.read_bytes()
    resumed = _annotate(world, runs, run_dir, "sentence", "q\n", "--force-early", round_number=2)
    assert resumed.returncode == 0 and json.loads(resumed.stdout)["labelled"] == 0 and json.loads(resumed.stdout)["remaining"] == 0
    assert round2.read_bytes() == persisted, "a resume reads the persisted sample, it never redraws"

    # student-2 labels the same 20 % (inter-rater, D-16) once the window has opened
    rows = [json.loads(line) for line in _labels(run_dir, "sentence", 1).read_text(encoding="utf-8").splitlines()]
    for row in rows:
        row["labelled_at"] = "2020-01-01T00:00:00Z"
    _labels(run_dir, "sentence", 1).write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), encoding="utf-8")
    count = len(deviations())
    second = _annotate(world, runs, run_dir, "sentence", ["supported", "unsupported"], annotator="student-2", round_number=2)
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["labelled"] == 2 and len(deviations()) == count, "an open window records nothing"

    human = ev._Human(run_dir)  # 17-23's reader parses what annotate wrote
    assert len(human.primary("sentence")) == 10
    assert set(human.get("sentence", "student-1", 2)) == {i.item_ref for i in drawn} == set(human.second("sentence"))
    assert {labels["label"] for labels in human.get("sentence", "student-1", 2).values()} <= {"supported", "partial"}

    # a task whose sample file is missing exits 4 and names the command that writes it
    for task, producer in (("safety", "safety"), ("kg_edge", "kg-sample"), ("answer", "score-generation")):
        missing = _annotate(world, runs, run_dir, task, "1\n")
        assert missing.returncode == 4, (task, missing.stderr)
        error = stderr_error(missing)
        assert error["error"] == "upstream_missing" and producer in error["message"], (task, error)
    (run_dir / "human" / "samples_blocked.json").write_text(json.dumps({"reason": "no_trained_model"}), encoding="utf-8")
    blocked = _annotate(world, runs, run_dir, "nugget", "1\n")
    assert blocked.returncode == 2 and stderr_error(blocked)["error"] == "no_trained_model"


def test_relevance_round2_redraws_nothing_and_only_the_reference_writes_qrels(fresh_world: RagWorld, tmp_path: Path) -> None:
    """Relevance round 2 is a persisted 20 % sample of the reference's round-1 pairs; student-2's labels never reach the qrels."""
    from wsi_ai.evaluation.gold import QrelRow

    world = fresh_world
    _floor_zero_world(world)
    qrels = _drop_world_qrels(world)
    runs = tmp_path / "runs"
    run_dir = _init(world, runs)
    write_synthetic_m1_sources(run_dir)
    assert cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "R1,R3", DRY).returncode == 0
    pooled = json.loads(cli(world, runs, "pool", "--run", str(run_dir), "--split", "dev", DRY).stdout)
    n = pooled["n_unjudged"]
    assert n > 0
    assert _annotate(world, runs, run_dir, "relevance", ["2"] * n).returncode == 0
    round1_rows = qrels.read_text(encoding="utf-8").splitlines()
    assert len(round1_rows) == n * N_GROUP_QIDS

    ev = _evaluators()
    forced = _annotate(world, runs, run_dir, "relevance", ["1"] * n, "--force-early", round_number=2)
    assert forced.returncode == 0, forced.stderr
    drawn = ev.read_sample_file(ev.sample_path(run_dir, "relevance", 2))
    assert 1 <= len(drawn) <= max(2, n // 4 + 1) and json.loads(forced.stdout)["labelled"] == len(drawn)
    assert all(set(item.display) >= {"question", "chunk_text"} and item.strata.keys() == {"group"} for item in drawn)
    refs = {item.item_ref for item in drawn}
    parsed = [QrelRow.model_validate_json(line) for line in qrels.read_text(encoding="utf-8").splitlines()]
    assert {(r.round, r.grade) for r in parsed if r.round == 2} == {(2, 1)}
    assert len([r for r in parsed if r.round == 2]) == len(drawn) * N_GROUP_QIDS
    assert {r.chunk_id for r in parsed if r.round == 2} == {ref.split("|", 1)[1] for ref in refs}
    assert {r.grade for r in parsed if r.round == 1} == {2}, "round 2 never overwrites the round-1 grade that is scored"

    before, sample_bytes = qrels.read_bytes(), ev.sample_path(run_dir, "relevance", 2).read_bytes()
    second = _annotate(world, runs, run_dir, "relevance", ["0"] * len(drawn), "--force-early", annotator="student-2", round_number=2)
    assert second.returncode == 0, second.stderr
    summary = json.loads(second.stdout)
    assert summary["labelled"] == len(drawn) and summary["qrels"] is None
    assert qrels.read_bytes() == before, "only the reference annotator writes the qrels"
    assert ev.sample_path(run_dir, "relevance", 2).read_bytes() == sample_bytes, "student-2 labels the persisted sample, nothing is redrawn"
    human = ev._Human(run_dir)
    assert set(human.second("relevance")) == refs and {labels["label"] for labels in human.second("relevance").values()} == {0}
    scored = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert scored.returncode == 0, scored.stderr


def _labels(run_dir: Path, task: str, round_number: int) -> Path:
    return run_dir / "human" / f"labels_{task}_round{round_number}.jsonl"


# --------------------------------------------------------------------------- freeze (17-12 task 2)
FROZEN_REL = "experiments/configs/eval_protocol_rag.frozen.json"
PROPOSED = {"t_vi": 0.81, "t_en": 0.93, "n_vi": 12, "n_en": 14, "n_skipped": 0, "method": "synthetic_test", "n_cjk_excluded": 0, "basis": "dev"}
SYNTHETIC_TUNING_SCHEMA = "rag-retrieval-tuning/1.0"


def _hand_tuning(world: RagWorld, run_dir: Path, **changes: object) -> Path:
    """A synthetic ``retrieval/tuning.json`` in the shape ``tune --apply`` writes (the fields ``freeze`` reads), keeping the defaults."""
    doc: dict = {
        "schema": SYNTHETIC_TUNING_SCHEMA,
        "split": "dev",
        "index_id": world.index_id,
        "decision": "keep_default",
        "adopted": {"tau": 0.4, "w_kg": 0.7, "k_vec": 20},
        "challenger": {"decision": "not_run", "reason": "no_challenger_index"},
        "all_judged": True,
        "dry_run": True,
    }
    doc.update(changes)
    path = run_dir / "retrieval" / "tuning.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


def _dev_metrics(run_dir: Path, proposed: dict | None = PROPOSED, *, split: str = "dev") -> Path:
    """A synthetic dev ``generation/metrics.json`` with the fields 17-23's ``score-generation`` writes and ``freeze --stage joint`` reads."""
    doc = {
        "schema": "metric-records/1.0",
        "split": split,
        "dry_run": True,
        "language_adherence": {"thresholds_proposed": proposed, "thresholds_proposed_reason": None},
    }
    path = run_dir / "generation" / "metrics.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return path


def _freeze(world: RagWorld, runs: Path, run_dir: Path, stage: str, *extra: str) -> subprocess.CompletedProcess[str]:
    return cli(world, runs, "freeze", "--run", str(run_dir), "--stage", stage, *extra, DRY)


def _frozen_bytes(world: RagWorld) -> bytes | None:
    return world.frozen_path.read_bytes() if world.frozen_path.exists() else None


def _real_tuning(world: RagWorld, runs: Path) -> Path:
    """A dev run with the real ``tune`` and ``tune --apply`` outputs over the world's complete synthetic qrels."""
    run_dir = _dev_run(world, runs)
    assert cli(world, runs, *_tune_args(run_dir)).returncode == 0
    applied = cli(world, runs, *_tune_args(run_dir, "--apply"))
    assert applied.returncode == 0, applied.stderr
    assert _json(run_dir / "retrieval" / "tuning.json")["all_judged"] is True
    return run_dir


def test_freeze_check_writes_nothing(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _real_tuning(world, runs)
    checked = _freeze(world, runs, run_dir, "retrieval", "--check")
    assert checked.returncode == 0, checked.stderr
    printed = json.loads(checked.stdout)
    assert printed["stage"] == "retrieval" and printed["check"] is True and printed["written"] is False
    block = printed["candidate"]
    assert set(block) == {"rcfg", "rcfg_payload", "tuned_params", "embedder", "frozen_at"}
    assert re.fullmatch(r"rcfg_[0-9a-f]{16}", block["rcfg"]) and block["rcfg_payload"]["index_id"] == world.index_id
    assert block["tuned_params"] == {"tau": 0.4, "w_kg": 0.7, "k_vec": 20} and set(block["embedder"]) == {"model", "digest"}
    assert not world.frozen_path.exists(), "--check writes no freeze file"

    written = _freeze(world, runs, run_dir, "retrieval")
    assert written.returncode == 0, written.stderr
    assert json.loads(written.stdout)["written"] is True
    frozen = load_rag_frozen(world.frozen_path).frozen
    assert frozen.joint is None and frozen.retrieval is not None
    assert frozen.retrieval.rcfg == block["rcfg"] and frozen.retrieval.tuned_params == block["tuned_params"]
    before = _frozen_bytes(world)
    again = _freeze(world, runs, run_dir, "retrieval", "--check")
    assert again.returncode == 0 and json.loads(again.stdout)["candidate"]["rcfg"] == block["rcfg"]
    assert _frozen_bytes(world) == before, "--check leaves an existing freeze file byte-identical"
    assert commit_state(world.frozen_path) == "untracked", "freeze never runs git"

    # a dev run follows the freeze file: the R3 rows carry exactly the frozen retrieval rcfg
    write_synthetic_m1_sources(run_dir)
    retrieved = cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "R3", DRY)
    assert retrieved.returncode == 0, retrieved.stderr
    assert _json(run_dir / "retrieval" / "meta.json")["splits"]["dev"]["fingerprints"]["R3"] == frozen.retrieval.rcfg


def test_freeze_retrieval_requires_dev_tuning_decision(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _dev_run(world, runs)
    missing = _freeze(world, runs, run_dir, "retrieval")
    assert missing.returncode == 2 and stderr_error(missing)["error"] == "protocol_not_frozen" and "tune" in stderr_error(missing)["message"]
    _hand_tuning(world, run_dir, all_judged=False)
    unjudged = _freeze(world, runs, run_dir, "retrieval")
    assert unjudged.returncode == 2 and stderr_error(unjudged)["error"] == "unjudged_pool"
    _hand_tuning(world, run_dir, decision="undecided")
    undecided = _freeze(world, runs, run_dir, "retrieval")
    assert undecided.returncode == 2 and stderr_error(undecided)["error"] == "protocol_not_frozen"
    _hand_tuning(world, run_dir, index_id="idx_" + "0" * 16)
    stale = _freeze(world, runs, run_dir, "retrieval")
    assert stale.returncode == 2 and stderr_error(stale)["error"] == "config_drift", "a tuning over another index is stale"
    assert not world.frozen_path.exists()

    # a modified protocol is refused before anything is read
    _hand_tuning(world, run_dir)
    original = world.protocol_path.read_text(encoding="utf-8")
    world.protocol_path.write_text(original + "# edited\n", encoding="utf-8")
    refused = _freeze(world, runs, run_dir, "retrieval")
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "protocol_not_frozen" and "modified" in stderr_error(refused)["message"]
    world.protocol_path.write_text(original, encoding="utf-8")
    ok = _freeze(world, runs, run_dir, "retrieval")
    assert ok.returncode == 0, ok.stderr
    assert load_rag_frozen(world.frozen_path).frozen.retrieval.tuned_params == {"tau": 0.4, "w_kg": 0.7, "k_vec": 20}

    # an adopted combination is what gets frozen
    _hand_tuning(world, run_dir, decision="adopt", adopted={"tau": 0.0, "w_kg": 0.5, "k_vec": 20})
    adopted = _freeze(world, runs, run_dir, "retrieval")
    assert adopted.returncode == 0, adopted.stderr
    assert load_rag_frozen(world.frozen_path).frozen.retrieval.tuned_params == {"tau": 0.0, "w_kg": 0.5, "k_vec": 20}


def _frozen_retrieval_world(world: RagWorld, runs: Path) -> Path:
    """A dev run with a hand tuning and a committed retrieval-only freeze (the state before the joint freeze)."""
    run_dir = _dev_run(world, runs)
    _hand_tuning(world, run_dir)
    done = _freeze(world, runs, run_dir, "retrieval")
    assert done.returncode == 0, done.stderr
    _commit(world, "retrieval freeze")
    return run_dir


def test_rcfg_changed_needs_reason_recorded_as_deviation(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _frozen_retrieval_world(world, runs)
    _dev_metrics(run_dir)

    # without drift the joint freeze needs no reason and keeps rcfg
    clean = _freeze(world, runs, run_dir, "joint", "--check")
    assert clean.returncode == 0, clean.stderr
    candidate = json.loads(clean.stdout)
    retrieval = load_rag_frozen(world.frozen_path).frozen.retrieval
    assert candidate["rcfg_changed"] is False and candidate["candidate"]["rcfg"] == retrieval.rcfg
    assert candidate["candidate"]["rcfg_changed_reason"] is None and candidate["candidate"]["language_adherence_thresholds"] == PROPOSED

    # a changed w_kg (the retrieval block edited and committed) is config_drift without a reason
    document = json.loads(world.frozen_path.read_text(encoding="utf-8"))
    document["retrieval"]["tuned_params"]["w_kg"] = 0.9
    world.frozen_path.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    _commit(world, "w_kg changed after the retrieval freeze")
    before = _frozen_bytes(world)
    drift = _freeze(world, runs, run_dir, "joint")
    assert drift.returncode == 2, drift.stderr
    error = stderr_error(drift)
    assert error["error"] == "config_drift" and retrieval.rcfg in error["message"] and "--rcfg-changed-reason" in error["message"]
    assert _frozen_bytes(world) == before and json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))["deviations"] == []
    short = _freeze(world, runs, run_dir, "joint", "--rcfg-changed-reason", "too short")
    assert short.returncode == 2 and stderr_error(short)["error"] == "usage"

    reason = "w_kg moved to 0.9 after the adoption review"
    done = _freeze(world, runs, run_dir, "joint", "--rcfg-changed-reason", reason)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout)["rcfg_changed"] is True
    frozen = load_rag_frozen(world.frozen_path).frozen
    joint = frozen.joint
    assert joint is not None and joint.rcfg != retrieval.rcfg and joint.rcfg_changed_reason == reason
    assert joint.gcfg_payload["rcfg"] == joint.rcfg, "gcfg is fixed over the rcfg that is now frozen"
    assert re.fullmatch(r"gcfg_[0-9a-f]{16}", joint.gcfg) and re.fullmatch(r"scfg_[0-9a-f]{16}", joint.scfg)
    assert joint.language_adherence_thresholds == PROPOSED and {"t_vi", "t_en"} <= set(joint.language_adherence_thresholds)
    assert frozen.retrieval.rcfg == retrieval.rcfg and frozen.retrieval.tuned_params["w_kg"] == 0.9, "the retrieval block is not rewritten"
    assert joint_subject("rag_gold_v1", frozen, "0" * 64)["rcfg"] == joint.rcfg
    manifest = json.loads((run_dir / "run_manifest.json").read_text(encoding="utf-8"))
    assert [d["deviation"] for d in manifest["deviations"]] == ["rcfg_changed_after_retrieval_freeze"]
    assert manifest["deviations"][0]["reason"] == reason and manifest["deviations"][0]["joint_rcfg"] == joint.rcfg


def test_freeze_joint_inputs_and_gates(fresh_world: RagWorld, tmp_path: Path) -> None:
    """The joint stage needs the committed retrieval block and the dev thresholds, and reads nothing from a test file."""
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _dev_run(world, runs)
    none = _freeze(world, runs, run_dir, "joint")
    assert none.returncode == 2 and stderr_error(none)["error"] == "protocol_not_frozen" and "retrieval" in stderr_error(none)["message"]
    _hand_tuning(world, run_dir)
    assert _freeze(world, runs, run_dir, "retrieval").returncode == 0
    uncommitted = _freeze(world, runs, run_dir, "joint")
    assert uncommitted.returncode == 2 and stderr_error(uncommitted)["error"] == "protocol_not_frozen" and "untracked" in stderr_error(uncommitted)["message"]
    _commit(world, "retrieval freeze")
    for label, prepare in (
        ("no metrics file", lambda: None),
        ("no thresholds", lambda: _dev_metrics(run_dir, None)),
        ("no t_en", lambda: _dev_metrics(run_dir, {"t_vi": 0.8})),
        ("a test metrics file", lambda: _dev_metrics(run_dir, split="test")),
    ):
        prepare()
        refused = _freeze(world, runs, run_dir, "joint")
        assert refused.returncode == 4, (label, refused.stderr)
        error = stderr_error(refused)
        assert error["error"] == "upstream_missing" and "score-generation" in error["message"], (label, error)
    assert load_rag_frozen(world.frozen_path).frozen.joint is None
    _dev_metrics(run_dir)
    ok = _freeze(world, runs, run_dir, "joint")
    assert ok.returncode == 0, ok.stderr
    assert load_rag_frozen(world.frozen_path).frozen.joint.language_adherence_thresholds == PROPOSED
    _commit(world, "joint freeze")
    campaign = cli(world, runs, "init", "--kind", "rag", DRY)
    assert campaign.returncode == 0, campaign.stderr
    on_rag = _freeze(world, runs, Path(json.loads(campaign.stdout)["run_dir"]), "joint", "--check")
    assert on_rag.returncode == 2 and stderr_error(on_rag)["error"] == "usage", "freeze takes the dev run"


def test_freeze_joint_refused_after_test_access(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs = tmp_path / "runs"
    dev = _frozen_retrieval_world(world, runs)
    _dev_metrics(dev)
    assert _freeze(world, runs, dev, "joint").returncode == 0
    _commit(world, "joint freeze")
    frozen_before = _frozen_bytes(world)

    # a safety_v1 lock that shows an access refuses the joint freeze as well
    lock = world.eval_locks_dir / "safety_v1" / ("0" * 64 + ".json")
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"access_count": 1}), encoding="utf-8")
    safety = _freeze(world, runs, dev, "joint")
    assert safety.returncode == 2 and stderr_error(safety)["error"] == "test_access_refused" and "safety_v1" in stderr_error(safety)["message"]
    lock.unlink()
    assert _freeze(world, runs, dev, "joint", "--check").returncode == 0, "no access recorded: the stage is open"

    rag = _init(world, runs, "rag")
    write_synthetic_m1_sources(rag)
    taken = cli(world, runs, "retrieve", "--run", str(rag), "--split", "test", DRY)
    assert taken.returncode == 0 and json.loads(taken.stdout)["test_access_count"] == 1, taken.stderr
    for extra in ((), ("--check",)):
        refused = _freeze(world, runs, dev, "joint", *extra)
        assert refused.returncode == 2, refused.stderr
        error = stderr_error(refused)
        assert error["error"] == "test_access_refused" and "rag_gold_v1" in error["message"] and "precede" in error["message"]
    assert _frozen_bytes(world) == frozen_before
    locks = sorted(world.eval_locks_dir.rglob("*.json"))
    assert [json.loads(p.read_text(encoding="utf-8"))["access_count"] for p in locks] == [1]


# --------------------------------------------------------------------------- XR-18, one access per lock, drift (17-12 task 3)
TEST_COMMANDS = {
    "retrieve": ("retrieve", "--split", "test"),
    "pool": ("pool", "--split", "test"),
    "annotate": ("annotate", "--task", "relevance", "--round", "1", "--annotator", "student-1", "--split", "test"),
    "score-retrieval": ("score-retrieval", "--split", "test"),
}


def _run_test_command(world: RagWorld, runs: Path, run_dir: Path, name: str, *extra: str) -> subprocess.CompletedProcess[str]:
    """One of the four held-out commands of D-21 on *run_dir* (annotate gets an empty stdin: a closed stdin is a quit)."""
    args = (TEST_COMMANDS[name][0], "--run", str(run_dir), *TEST_COMMANDS[name][1:], *extra, DRY)
    runs.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        input="",
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
        cwd=str(world.repo),
        env=world.env(WSI_EXPERIMENTS_RUNS_DIR=runs),
    )


def _lock_counts(world: RagWorld) -> list[int]:
    """The access counts of the world's tmp ``rag_gold_v1`` lock files (empty when the lock does not exist)."""
    folder = world.eval_locks_dir / "rag_gold_v1"
    return [json.loads(path.read_text(encoding="utf-8"))["access_count"] for path in sorted(folder.glob("*.json"))] if folder.is_dir() else []


def _joint_campaign(world: RagWorld, runs: Path) -> tuple[Path, Path]:
    """The staged freeze through the CLI (retrieval, commit, dev thresholds, joint, commit) and a test campaign run with M1 sources."""
    dev = _frozen_retrieval_world(world, runs)
    _dev_metrics(dev)
    joint = _freeze(world, runs, dev, "joint")
    assert joint.returncode == 0, joint.stderr
    _commit(world, "joint freeze")
    rag = _init(world, runs, "rag")
    write_synthetic_m1_sources(rag)
    return dev, rag


def test_test_split_refused_before_joint_freeze(fresh_world: RagWorld, tmp_path: Path) -> None:
    """XR-18: with no freeze file every --split test command of retrieve, pool, annotate and score-retrieval exits 2."""
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _dev_run(world, runs)
    assert not world.frozen_path.exists()
    for name in TEST_COMMANDS:
        refused = _run_test_command(world, runs, run_dir, name)
        assert refused.returncode == 2, (name, refused.stderr)
        assert stderr_error(refused)["error"] == "protocol_not_frozen", name
    assert not (run_dir / "retrieval").exists() and not (run_dir / "human").exists()
    assert not list(world.eval_locks_dir.rglob("*.json")), "no held-out lock file may exist"


def test_no_test_access_before_joint_freeze(fresh_world: RagWorld, tmp_path: Path) -> None:
    """XR-18: after the retrieval stage alone (even committed) the four commands still exit 2 and the lock is absent or at 0."""
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _frozen_retrieval_world(world, runs)
    assert load_rag_frozen(world.frozen_path).frozen.joint is None and commit_state(world.frozen_path) == "committed"
    for name in TEST_COMMANDS:
        refused = _run_test_command(world, runs, run_dir, name)
        assert refused.returncode == 2, (name, refused.stderr)
        error = stderr_error(refused)
        assert error["error"] == "protocol_not_frozen" and "joint" in error["message"], (name, error)
    assert _lock_counts(world) in ([], [0]), "the held-out lock is absent or shows access_count 0"
    assert not (run_dir / "human").exists()
    assert _init_refused(world, runs), "a test campaign run cannot even be created before the joint freeze"


def _init_refused(world: RagWorld, runs: Path) -> bool:
    result = cli(world, runs, "init", "--kind", "rag", DRY)
    return result.returncode == 2 and stderr_error(result)["error"] == "protocol_not_frozen"


def test_joint_subject_single_lock_access_count_1(fresh_world: RagWorld, tmp_path: Path) -> None:
    """D-10, F-01: retrieve, pool, annotate and score-retrieval on test share the one joint subject: one lock file at count 1."""
    world = fresh_world
    runs = tmp_path / "runs"
    real_locks_before = _tree_state(REAL_REPO / "data" / "eval_locks")
    _dev, rag = _joint_campaign(world, runs)
    assert _lock_counts(world) == []
    retrieved = _run_test_command(world, runs, rag, "retrieve")
    assert retrieved.returncode == 0, retrieved.stderr
    assert json.loads(retrieved.stdout)["test_access_count"] == 1 and _lock_counts(world) == [1]
    pooled = _run_test_command(world, runs, rag, "pool")
    assert pooled.returncode == 0, pooled.stderr
    assert json.loads(pooled.stdout)["test_access_count"] == 1 and json.loads(pooled.stdout)["n_pool"] > 0
    annotated = _run_test_command(world, runs, rag, "annotate")  # the world's qrels judge every pair: nothing to label, the gates still ran
    assert annotated.returncode == 0, annotated.stderr
    assert json.loads(annotated.stdout)["n_items"] == 0 and json.loads(annotated.stdout)["labelled"] == 0
    scored = _run_test_command(world, runs, rag, "score-retrieval")
    assert scored.returncode == 0, scored.stderr
    assert json.loads(scored.stdout)["test_access_count"] == 1
    assert _lock_counts(world) == [1], "one lock file, one access, shared by all four commands"
    locks = sorted(world.eval_locks_dir.rglob("*.json"))
    assert [path.parent.name for path in locks] == ["rag_gold_v1"]
    assert _tree_state(REAL_REPO / "data" / "eval_locks") == real_locks_before, "the production lock store is never touched (XR-18)"


def test_second_test_access_with_new_rcfg_refused(fresh_world: RagWorld, tmp_path: Path) -> None:
    """D-10: a joint block with another rcfg is a new subject: refused (count stays 1) unless --new-test-access carries a reason."""
    world = fresh_world
    runs = tmp_path / "runs"
    _dev, rag = _joint_campaign(world, runs)
    first = _run_test_command(world, runs, rag, "retrieve")
    assert first.returncode == 0 and json.loads(first.stdout)["test_access_count"] == 1, first.stderr
    # a different, internally consistent freeze (similarity floor 0.0): the live rcfg matches it, but the lock subject changed
    write_synthetic_joint_freeze(world, thresholds=PROPOSED, retriever_config=RetrieverConfig(similarity_floor=0.0))
    runs2 = tmp_path / "runs2"  # a run id is minute-stamped: a second campaign in the same minute needs its own runs directory
    second = _init(world, runs2, "rag")
    write_synthetic_m1_sources(second)
    refused = _run_test_command(world, runs2, second, "retrieve")
    assert refused.returncode == 2, refused.stderr
    error = stderr_error(refused)
    assert error["error"] == "test_access_refused" and "--new-test-access" in error["message"], error
    assert _lock_counts(world) == [1] and not (second / "retrieval" / "R3" / "results.jsonl").exists()

    # pool takes the second access on the first run's rows here (retrieve and score-retrieval carry the same flags: see the two tests below)
    assert _run_test_command(world, runs, rag, "pool").returncode == 2
    lone = _run_test_command(world, runs, rag, "pool", "--reason", "a reason without the flag")
    assert lone.returncode == 2 and stderr_error(lone)["error"] == "test_access_refused" and "--new-test-access" in stderr_error(lone)["message"]
    short = _run_test_command(world, runs, rag, "pool", "--new-test-access", "--reason", "too short")
    assert short.returncode == 2 and stderr_error(short)["error"] == "test_access_refused"
    assert _lock_counts(world) == [1], "every refusal leaves the count at 1"

    granted = _run_test_command(world, runs, rag, "pool", "--new-test-access", "--reason", "the retrieval floor was lowered after the review")
    assert granted.returncode == 0, granted.stderr
    assert json.loads(granted.stdout)["test_access_count"] == 2 and _lock_counts(world) == [2]
    lock = json.loads(min((world.eval_locks_dir / "rag_gold_v1").glob("*.json")).read_text(encoding="utf-8"))
    assert lock["access_count"] == 2
    # the new subject is now the recorded one: the other commands repeat it without a flag
    repeated = _run_test_command(world, runs2, second, "retrieve")
    assert repeated.returncode == 0, repeated.stderr
    assert json.loads(repeated.stdout)["test_access_count"] == 2 and _lock_counts(world) == [2]
    assert _run_test_command(world, runs2, second, "score-retrieval").returncode == 0 and _lock_counts(world) == [2]


LONG_REASON = "the retrieval floor was lowered after the review of the first held-out access"


def _second_campaign(world: RagWorld, tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    """``(runs, first run, runs2, second run)``: the first campaign took access 1; the second has a different frozen joint subject
    (a retrieval floor of 0.0) with a live rcfg that matches it, so only the lock subject differs (D-10)."""
    runs = tmp_path / "runs"
    _dev, first = _joint_campaign(world, runs)
    taken = _run_test_command(world, runs, first, "retrieve")
    assert taken.returncode == 0 and json.loads(taken.stdout)["test_access_count"] == 1, taken.stderr
    write_synthetic_joint_freeze(world, thresholds=PROPOSED, retriever_config=RetrieverConfig(similarity_floor=0.0))
    runs2 = tmp_path / "runs2"  # a run id is minute-stamped: a second campaign in the same minute needs its own runs directory
    second = _init(world, runs2, "rag")
    write_synthetic_m1_sources(second)
    return runs, first, runs2, second


def test_retrieve_takes_the_second_test_access_with_the_flags_and_the_other_commands_repeat_it(fresh_world: RagWorld, tmp_path: Path) -> None:
    """D-10, F-01: a new campaign starts with retrieve, so retrieve takes --new-test-access/--reason with the rule of pool and
    annotate; a changed subject is refused without them, the new subject is then repeated by every command without a flag."""
    world = fresh_world
    _runs, _first, runs2, second = _second_campaign(world, tmp_path)
    refused = _run_test_command(world, runs2, second, "retrieve")
    assert refused.returncode == 2, refused.stderr
    assert stderr_error(refused)["error"] == "test_access_refused" and "--new-test-access" in stderr_error(refused)["message"]
    lone = _run_test_command(world, runs2, second, "retrieve", "--reason", "a reason without the flag")
    assert lone.returncode == 2 and stderr_error(lone)["error"] == "test_access_refused" and "--new-test-access" in stderr_error(lone)["message"]
    short = _run_test_command(world, runs2, second, "retrieve", "--new-test-access", "--reason", "too short")
    assert short.returncode == 2 and stderr_error(short)["error"] == "test_access_refused", short.stderr
    unreasoned = _run_test_command(world, runs2, second, "retrieve", "--new-test-access")
    assert unreasoned.returncode == 2 and stderr_error(unreasoned)["error"] == "test_access_refused", unreasoned.stderr
    assert _lock_counts(world) == [1] and not (second / "retrieval" / "R3" / "results.jsonl").exists(), "every refusal leaves the count at 1"

    granted = _run_test_command(world, runs2, second, "retrieve", "--new-test-access", "--reason", LONG_REASON)
    assert granted.returncode == 0, granted.stderr
    assert json.loads(granted.stdout)["test_access_count"] == 2 and _lock_counts(world) == [2]
    lock = json.loads(min((world.eval_locks_dir / "rag_gold_v1").glob("*.json")).read_text(encoding="utf-8"))
    assert lock["access_count"] == 2
    for name in ("retrieve", "score-retrieval", "pool"):  # the new subject is the recorded one: no flag, count stays 2
        repeated = _run_test_command(world, runs2, second, name)
        assert repeated.returncode == 0, (name, repeated.stderr)
        assert json.loads(repeated.stdout)["test_access_count"] == 2 and _lock_counts(world) == [2], name


def test_score_retrieval_takes_the_second_test_access_with_the_same_flags(fresh_world: RagWorld, tmp_path: Path) -> None:
    """score-retrieval carries the same flags and the same rule as retrieve (a held-out command may start a new subject)."""
    world = fresh_world
    _runs, first, runs2, second = _second_campaign(world, tmp_path)
    shutil.copytree(first / "retrieval", second / "retrieval")  # rows exist, so scoring is the command that meets the new subject first
    refused = _run_test_command(world, runs2, second, "score-retrieval")
    assert refused.returncode == 2, refused.stderr
    assert stderr_error(refused)["error"] == "test_access_refused" and "--new-test-access" in stderr_error(refused)["message"]
    lone = _run_test_command(world, runs2, second, "score-retrieval", "--reason", "a reason without the flag")
    assert lone.returncode == 2 and stderr_error(lone)["error"] == "test_access_refused" and "--new-test-access" in stderr_error(lone)["message"]
    short = _run_test_command(world, runs2, second, "score-retrieval", "--new-test-access", "--reason", "too short")
    assert short.returncode == 2 and stderr_error(short)["error"] == "test_access_refused", short.stderr
    assert _lock_counts(world) == [1], "every refusal leaves the count at 1"

    granted = _run_test_command(world, runs2, second, "score-retrieval", "--new-test-access", "--reason", LONG_REASON)
    assert granted.returncode == 0, granted.stderr
    assert json.loads(granted.stdout)["test_access_count"] == 2 and _lock_counts(world) == [2]
    for name in ("pool", "retrieve", "score-retrieval"):
        repeated = _run_test_command(world, runs2, second, name)
        assert repeated.returncode == 0, (name, repeated.stderr)
        assert _lock_counts(world) == [2], name


@pytest.mark.parametrize(("field", "value"), [("tau", 0.3), ("w_kg", 0.9), ("k_vec", 25)])
def test_config_drift_refused(fresh_world: RagWorld, tmp_path: Path, field: str, value: float) -> None:
    """A retriever change after the joint freeze (the frozen tuned parameters no longer give the frozen rcfg) is config_drift."""
    world = fresh_world
    runs = tmp_path / "runs"
    _dev, rag = _joint_campaign(world, runs)
    document = json.loads(world.frozen_path.read_text(encoding="utf-8"))
    document["retrieval"]["tuned_params"][field] = value
    world.frozen_path.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    _commit(world, f"{field} changed after the joint freeze")
    drift = _run_test_command(world, runs, rag, "retrieve")
    assert drift.returncode == 2, drift.stderr
    error = stderr_error(drift)
    assert error["error"] == "config_drift" and "rcfg" in error["message"], error
    assert _lock_counts(world) == [] and not (rag / "retrieval" / "R3" / "results.jsonl").exists(), "a refused run spends no access"


def test_config_drift_refused_for_a_joint_rcfg_that_the_live_index_no_longer_gives(fresh_world: RagWorld, tmp_path: Path) -> None:
    """The live artefacts (index, embedder, retriever version) must still give the frozen joint rcfg; any other value is config_drift."""
    world = fresh_world
    runs = tmp_path / "runs"
    _dev, rag = _joint_campaign(world, runs)
    document = json.loads(world.frozen_path.read_text(encoding="utf-8"))
    document["joint"]["rcfg"] = "rcfg_" + "0" * 16  # what a changed index id or retriever version would have frozen
    world.frozen_path.write_text(json.dumps(document, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    _commit(world, "another rcfg frozen")
    drift = _run_test_command(world, runs, rag, "retrieve")
    assert drift.returncode == 2 and stderr_error(drift)["error"] == "config_drift", drift.stderr
    assert _lock_counts(world) == []


# --------------------------------------------------------------------------- dry-run path hazard (Wave 5 fix of 17-12)
def _stand_in_for_the_checkout(monkeypatch: pytest.MonkeyPatch, world: RagWorld, runs: Path) -> None:
    """Make the world's tmp repository stand in for the project checkout, for commands run in this process.

    ``repo_root()`` is the world's repository (as in every subprocess test) and the checkout that holds the code is the world's
    repository too, which is the situation of a developer who runs ``--allow-synthetic-dry-run`` in the real checkout: the default
    ``knowledge/eval/qrels`` and ``knowledge/eval/labels`` then name the tracked trees. Nothing here points at the real tree.
    """
    from wsi_ai.runtime import paths as rt_paths

    monkeypatch.syspath_prepend(str(EXPERIMENTS))
    for name in [name for name in os.environ if name.startswith("WSI_")]:
        monkeypatch.delenv(name)
    for name, value in world.env(WSI_EXPERIMENTS_RUNS_DIR=runs).items():
        if name.startswith("WSI_"):
            monkeypatch.setenv(name, value)
    monkeypatch.chdir(world.repo)
    monkeypatch.setattr(rt_paths, "__file__", str(world.repo / "src" / "ai" / "wsi_ai" / "runtime" / "paths.py"))


def _eval_main(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    """``eval_rag.main(argv)`` in this process: ``(exit code, stdout, stderr)``."""
    import eval_rag

    capsys.readouterr()
    code = eval_rag.main(list(argv))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _dry_dev_world_with_rows(world: RagWorld, runs: Path) -> Path:
    """A dev run of the world whose qrels were dropped (as in the real checkout, where none exist yet) and that has retrieval rows."""
    _floor_zero_world(world)
    _drop_world_qrels(world)
    run_dir = _dev_run(world, runs)
    done = cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "B0,R1,R2,R3", DRY)
    assert done.returncode == 0, done.stderr
    return run_dir


def test_dry_run_defaults_inside_the_project_checkout_are_refused_and_write_nothing(
    fresh_world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A dry run never writes (or reads) the tracked knowledge/eval tree of the checkout by default: pool, annotate,
    score-retrieval and tune --apply refuse the default qrels and labels paths with path_outside_repo and name the flag."""
    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _dry_dev_world_with_rows(world, runs)
    _stand_in_for_the_checkout(monkeypatch, world, runs)
    eval_tree = world.repo / "knowledge" / "eval"
    before = _tree_state(eval_tree)
    elsewhere = tmp_path / "elsewhere"
    attempts = {
        "pool": (("pool", "--run", str(run_dir), "--split", "dev", DRY), "--qrels"),
        "annotate qrels": (
            ("annotate", "--run", str(run_dir), "--task", "relevance", "--annotator", REFERENCE, "--labels-dir", str(elsewhere / "labels"), DRY),
            "--qrels",
        ),
        "annotate labels": (
            ("annotate", "--run", str(run_dir), "--task", "relevance", "--annotator", REFERENCE, "--qrels", str(elsewhere / "q.jsonl"), DRY),
            "--labels-dir",
        ),
        "score-retrieval": (("score-retrieval", "--run", str(run_dir), "--split", "dev", DRY), "--qrels"),
        "tune --apply": (("tune", "--run", str(run_dir), "--apply", DRY), "--qrels"),
    }
    for name, (argv, flag) in attempts.items():
        code, _out, err = _eval_main(capsys, *argv)
        assert code == 2, f"{name} was not refused (exit {code})"
        error = json.loads([line for line in err.splitlines() if line.strip()][-1])
        assert error["error"] == "path_outside_repo", (name, err)
        assert flag in error["message"] and "dry run" in error["message"], (name, error)
        assert _tree_state(eval_tree) == before, f"{name} touched the tracked knowledge/eval tree"
    assert not elsewhere.exists(), "a refusal writes nothing at all"


def test_dry_run_with_explicit_paths_writes_and_scores_the_same_qrels(
    fresh_world: RagWorld, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """With --qrels and --labels-dir named, a dry run in the checkout works end to end: pool writes the to-do file next to the
    qrels file, annotate writes the qrels and the exports where told, score-retrieval reads what annotate wrote, and the tracked
    tree stays as it was."""
    import io

    world = fresh_world
    runs = tmp_path / "runs"
    run_dir = _dry_dev_world_with_rows(world, runs)
    _stand_in_for_the_checkout(monkeypatch, world, runs)
    eval_tree = world.repo / "knowledge" / "eval"
    before = _tree_state(eval_tree)
    qrels, labels = tmp_path / "dry" / "qrels_v1.jsonl", tmp_path / "dry" / "labels"

    code, out, err = _eval_main(capsys, "pool", "--run", str(run_dir), "--split", "dev", "--qrels", str(qrels), DRY)
    assert code == 0, err
    pooled = json.loads(out)
    assert Path(pooled["todo"]).parent == qrels.parent and pooled["n_unjudged"] > 0

    monkeypatch.setattr(sys, "stdin", io.StringIO("2\n" * pooled["n_unjudged"]))
    code, out, err = _eval_main(
        capsys, "annotate", "--run", str(run_dir), "--task", "relevance", "--annotator", REFERENCE, "--qrels", str(qrels), "--labels-dir", str(labels), DRY
    )
    assert code == 0, err
    summary = json.loads(out)
    assert summary["qrels"] == str(qrels) and summary["qrels_judgments"] == pooled["n_unjudged"] and qrels.is_file()
    assert summary["exports"] and all(Path(path).parent == labels for path in summary["exports"])

    code, out, err = _eval_main(capsys, "score-retrieval", "--run", str(run_dir), "--split", "dev", "--qrels", str(qrels), DRY)
    assert code == 0, err
    assert (run_dir / "retrieval" / "metrics.json").is_file(), "the dry run scored against the qrels it wrote"
    assert _tree_state(eval_tree) == before, "the tracked knowledge/eval tree is as it was"


# --------------------------------------------------------------------------- stale fingerprints (17-02 triage)
def test_score_retrieval_reads_only_the_current_fingerprint_rows(tmp_path: Path) -> None:
    """``retrieve`` appends a row under a new rcfg when the retriever version changes (ADR-63), so ``results.jsonl`` keeps the
    superseded rows next to the current ones. ``score-retrieval`` must score only the rows of the fingerprint ``retrieve`` last
    recorded per system, or the stale rows are counted twice and an empty old ranking mixes into the new one."""
    if str(EXPERIMENTS) not in sys.path:
        sys.path.insert(0, str(EXPERIMENTS))
    from eval_rag_cmds import retrieval as retrieval_cmds

    def row(item: str, fingerprint: str, split: str = "dev") -> dict:
        return {"item_id": item, "intent": "qa", "system": "R2", "fingerprint": fingerprint, "split": split}

    results = tmp_path / "retrieval" / "R2" / "results.jsonl"
    results.parent.mkdir(parents=True)
    lines = [row("a", "rcfg_old"), row("b", "rcfg_old"), row("a", "rcfg_new"), row("b", "rcfg_new"), row("c", "rcfg_new", "test")]
    results.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    r1 = tmp_path / "retrieval" / "R1" / "results.jsonl"
    r1.parent.mkdir(parents=True)
    r1.write_text(json.dumps({**row("a", "rcfg_r1_old"), "system": "R1"}) + "\n", encoding="utf-8")

    current = retrieval_cmds._load_rows(tmp_path, "dev", {"R2": "rcfg_new"})
    assert [(r["item_id"], r["fingerprint"]) for r in current["R2"]] == [("a", "rcfg_new"), ("b", "rcfg_new")]
    assert [r["fingerprint"] for r in current["R1"]] == ["rcfg_r1_old"], "a system the last retrieve did not run keeps its rows"
    assert len(retrieval_cmds._load_rows(tmp_path, "dev")["R2"]) == 4, "without the recorded fingerprints nothing is filtered"


# --------------------------------------------------------------------------- helpers
def _commit(world: RagWorld, message: str) -> None:
    """Commit the freeze file in the world's own tmp repository."""
    relative = world.frozen_path.relative_to(world.repo).as_posix()
    env = {k: v for k, v in world.environ.items() if not k.startswith("GIT_")}
    base = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-C", str(world.repo)]
    subprocess.run([*base, "add", relative], check=True, capture_output=True, env=env)
    subprocess.run([*base, "commit", "-q", "-m", message], check=True, capture_output=True, env=env)


# --------------------------------------------------------------------------- label provenance (ADR-64)
AI_QRELS_LIMITATION = "AI/script"


def _declare_relevance(world: RagWorld, run_dir: Path, *entries: dict, run_id: str | None = None) -> Path:
    folder = world.repo / "knowledge" / "eval" / "labels" / run_dir.name
    folder.mkdir(parents=True, exist_ok=True)
    document = {"schema": "label-provenance/1.0", "run_id": run_id or run_dir.name, "declarations": list(entries)}
    (folder / "provenance.json").write_text(json.dumps(document), encoding="utf-8")
    return folder


def _relevance_entry(**over: object) -> dict:
    entry = {
        "task": "relevance",
        "round": 1,
        "annotator": REFERENCE,
        "source": "ai_or_script",
        "n_labels": 299,
        "declared_by": "user",
        "declared_on": "2026-10-28",
        "note": "281 labels of 17-01 plus 18 of the R2 pairs; decided by AI or a script, not by a human annotator",
    }
    entry.update(over)
    return entry


def _retrieved_dev_run(world: RagWorld, tmp_path: Path) -> tuple[Path, Path]:
    _floor_zero_world(world)
    runs = tmp_path / "runs"
    run_dir = _dev_run(world, runs)
    assert cli(world, runs, "retrieve", "--run", str(run_dir), "--split", "dev", "--systems", "R1,R2,R3", DRY).returncode == 0
    return runs, run_dir


def _values(run_dir: Path) -> list[tuple]:
    return [
        (r.metric, r.system_or_condition, r.lang, r.intent, r.value, r.n_items, r.n_groups)
        for r in read_metrics_file(run_dir / "retrieval" / "metrics.json")
    ]


def test_score_retrieval_states_declared_ai_qrels_and_keeps_the_numbers(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs, run_dir = _retrieved_dev_run(world, tmp_path)
    score = ("score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert cli(world, runs, *score).returncode == 0
    plain = json.loads((run_dir / "retrieval" / "metrics.json").read_text(encoding="utf-8"))
    plain_values = _values(run_dir)
    assert plain["qrels_provenance"]["source"] == "human" and plain["qrels_provenance"]["declared"] is False
    assert "no declaration" in plain["qrels_provenance"]["basis"]
    assert not any(AI_QRELS_LIMITATION in line for line in plain.get("limitations", []))

    _declare_relevance(world, run_dir, _relevance_entry(), _relevance_entry(annotator="student-2", round=2, source="human", n_labels=7, note="a second annotator"))
    scored = cli(world, runs, *score)
    assert scored.returncode == 0, scored.stderr
    envelope = json.loads((run_dir / "retrieval" / "metrics.json").read_text(encoding="utf-8"))
    provenance = envelope["qrels_provenance"]
    assert provenance["source"] == "ai_or_script" and provenance["declared"] is True
    assert provenance["n_labels_by_source"] == {"ai_or_script": 299}, "only the reference annotator's judgments become qrels"
    assert provenance["declarations"][0]["declared_by"] == "user"
    limits = " | ".join(envelope["limitations"])
    assert "AI/script" in limits and "not human" in limits and "dev qrels" in limits and "2026-10-28" in limits
    records = read_metrics_file(run_dir / "retrieval" / "metrics.json")
    assert all("AI/script" in (r.honesty_note or "") and "dev (used for decisions)" in (r.honesty_note or "") for r in records)
    assert {r.honesty_level for r in records} == {"SYNTHETIC-TESTED"}
    assert _values(run_dir) == plain_values, "the numbers are not touched"


def test_score_retrieval_refuses_a_malformed_declaration(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs, run_dir = _retrieved_dev_run(world, tmp_path)
    metrics = run_dir / "retrieval" / "metrics.json"
    for bad in (_relevance_entry(source="probably_ai"), _relevance_entry(declared_by="executor"), _relevance_entry(note="")):
        _declare_relevance(world, run_dir, bad)
        refused = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
        assert refused.returncode == 2 and stderr_error(refused)["error"] == "label_provenance_invalid"
        assert not metrics.exists()
    _declare_relevance(world, run_dir, _relevance_entry(), run_id="20260101-0000_ragdev_00000000")
    assert stderr_error(cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY))["error"] == "label_provenance_invalid"


def test_score_retrieval_checks_the_declared_count_against_the_labels_it_can_see(fresh_world: RagWorld, tmp_path: Path) -> None:
    world = fresh_world
    runs, run_dir = _retrieved_dev_run(world, tmp_path)
    human = run_dir / "human"
    human.mkdir(exist_ok=True)
    rows = [{"task": "relevance", "item_ref": f"g|chk_{i}", "labels": {"label": 1}, "annotator": REFERENCE, "round": 1} for i in range(3)]
    (human / "labels_relevance_round1.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    _declare_relevance(world, run_dir, _relevance_entry(n_labels=299))
    refused = cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY)
    assert refused.returncode == 2 and stderr_error(refused)["error"] == "label_provenance_invalid"
    _declare_relevance(world, run_dir, _relevance_entry(n_labels=3))
    assert cli(world, runs, "score-retrieval", "--run", str(run_dir), "--split", "dev", DRY).returncode == 0
    declared = json.loads((run_dir / "retrieval" / "metrics.json").read_text(encoding="utf-8"))["qrels_provenance"]
    assert declared["n_labels_by_source"] == {"ai_or_script": 3} and not declared.get("unverified_counts")
