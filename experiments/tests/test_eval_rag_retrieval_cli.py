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
from wsi_ai.evaluation.testing.rag_world import (
    RagWorld,
    build_rag_world,
    write_synthetic_joint_freeze,
)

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


# --------------------------------------------------------------------------- helpers
def _commit(world: RagWorld, message: str) -> None:
    """Commit the freeze file in the world's own tmp repository."""
    relative = world.frozen_path.relative_to(world.repo).as_posix()
    env = {k: v for k, v in world.environ.items() if not k.startswith("GIT_")}
    base = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", "-C", str(world.repo)]
    subprocess.run([*base, "add", relative], check=True, capture_output=True, env=env)
    subprocess.run([*base, "commit", "-q", "-m", message], check=True, capture_output=True, env=env)
