"""Tests of the Phase 18 setup and triage scripts under ``src/backend/scripts`` (loaded by path, not imported).

``_load_script`` is the one generic loader: later plans add their script tests to this module.  Every test works on a
temporary repository root or temporary files; nothing reads ``data/``.  The one exception is
``test_scripts_resolve_paths_independent_of_cwd``, which runs the scripts against the real repository (read-only, outputs
to a temporary directory) because the CWD independence of the default repository root is what it proves.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import re
import shutil
import socket
import subprocess
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
REPO = Path(__file__).resolve().parents[3]
BOOTSTRAP = REPO / "scripts" / "bootstrap.sh"
RUN_DEMO = REPO / "scripts" / "run_demo.sh"


def _load_script(name: str) -> ModuleType:
    """Load ``scripts/<name>.py`` by path under its own module name (scripts are not a package)."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- perf_triage
def _write_json(root: Path, relative: str, document: dict) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def _heatmap_overhead(p95: float, honesty: str = "REAL-VERIFIED") -> dict:
    return {"entries": {"cmu1": {"honesty_level": honesty, "tile_latency_idle": {"n": 2000, "p95_ms": p95}}}}


def _api_latency(b5_p95: float, b11_p95: float, *, complete: bool = True) -> dict:
    return {
        "schema": "api-latency/1",
        "honesty_level": "REAL-VERIFIED",
        "repeats": 30,
        "summary": {
            "B5": {"p95_ms_max": b5_p95, "complete": complete},
            "B11": {"p95_ms": b11_p95, "complete": True},
        },
    }


def _rows_by_id(rows: list[dict]) -> dict[str, dict]:
    return {str(row["id"]): row for row in rows}


def test_perf_triage_marks_missing_artefacts_not_measured(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    rows = triage.triage(tmp_path)
    by_id = _rows_by_id(rows)
    budget_ids = [f"B{n}" for n in range(1, 12)]
    assert set(budget_ids) <= set(by_id)
    for budget_id in budget_ids:
        row = by_id[budget_id]
        assert row["status"] == "not_measured", budget_id
        assert row["value"] is None and row["n"] is None, budget_id
        assert row["verdict"] == "n/a", budget_id
        assert str(row["owner_phase"]).startswith("Phase"), budget_id
        assert row["honesty_level"] == "BLOCKED", budget_id
        assert row["reason"].startswith("not measured: artefact absent"), budget_id
    informational = [row for row in rows if row["budget"] is None]
    assert informational and all(row["status"] == "not_measured" for row in informational)

    out = tmp_path / "out" / "bottlenecks_v1.json"
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema"] == payload["schema_version"] == "bottlenecks/1"
    assert payload["commit"] is None and payload["dirty"] is None  # a temporary root is not a git work tree
    assert {row["id"] for row in payload["rows"]} >= set(budget_ids)


def test_perf_triage_applies_budgets(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    just_under = tmp_path / "under"
    just_over = tmp_path / "over"
    _write_json(just_under, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(14.3))
    _write_json(just_under, "experiments/benchmarks/api_latency_v1.json", _api_latency(20.0, 50.0))
    _write_json(just_over, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(14.31))
    _write_json(just_over, "experiments/benchmarks/api_latency_v1.json", _api_latency(20.01, 50.01))

    under = _rows_by_id(triage.triage(just_under))
    over = _rows_by_id(triage.triage(just_over))
    for budget_id in ("B1", "B5", "B11"):
        assert under[budget_id]["status"] == "within_budget", budget_id
        assert under[budget_id]["verdict"] == "accept", budget_id
        assert over[budget_id]["status"] == "over_budget", budget_id
        assert over[budget_id]["verdict"] == "defer", budget_id  # no D-11 candidate maps to B1, B5 or B11
        assert "no D-11 candidate" in over[budget_id]["reason"], budget_id
    assert under["B1"]["value"] == 14.3 and under["B1"]["n"] == 2000
    assert under["B1"]["source"] == "experiments/benchmarks/heatmap_overhead.json"
    assert under["B1"]["pointer"] == "#/entries/cmu1/tile_latency_idle/p95_ms"
    assert under["B1"]["honesty_level"] == "REAL-VERIFIED"
    assert under["B11"]["n"] == 30

    for root in (just_under, just_over):
        out = root / "bottlenecks_v1.json"
        assert triage.main(["--repo-root", str(root), "--out", str(out)]) == 0  # passes write_committed_json
        assert json.loads(out.read_text(encoding="utf-8"))["schema"] == "bottlenecks/1"


def test_perf_triage_over_budget_with_a_d11_candidate_is_a_fix_verdict(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    frame = {
        "honesty_level": "SYNTHETIC-TESTED",
        "per_dpr": [
            {"heatmap_on": {"frames": {"n": 400, "p95": 3.0}}},
            {"heatmap_on": {"frames": {"n": 410, "p95": 16.5}}},
        ],
    }
    _write_json(tmp_path, "experiments/benchmarks/heatmap_frame_time.json", frame)
    row = _rows_by_id(triage.triage(tmp_path))["B4"]
    assert row["status"] == "over_budget" and row["value"] == 16.5  # the worse DPR decides
    assert row["verdict"] == "fix" and "PF-5" in row["reason"]
    assert row["honesty_level"] == "SYNTHETIC-TESTED"


def test_perf_triage_partial_route_coverage_is_never_claimed_within_budget(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    _write_json(tmp_path, "experiments/benchmarks/api_latency_v1.json", _api_latency(5.0, 5.0, complete=False))
    row = _rows_by_id(triage.triage(tmp_path))["B5"]
    assert row["status"] == "not_measured" and row["value"] is None
    assert "coverage is partial" in row["reason"]
    over = _api_latency(25.0, 5.0, complete=False)
    _write_json(tmp_path, "experiments/benchmarks/api_latency_v1.json", over)
    assert _rows_by_id(triage.triage(tmp_path))["B5"]["status"] == "over_budget"  # a partial overrun is still an overrun


def test_perf_triage_records_a_mixed_honesty_label_as_the_lower_level(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    label = "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"
    _write_json(tmp_path, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(10.0, label))
    assert _rows_by_id(triage.triage(tmp_path))["B1"]["honesty_level"] == "SYNTHETIC-TESTED"
    assert triage.lowest_honesty("REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)") == "REAL-VERIFIED"
    assert triage.lowest_honesty("BLOCKED until REAL-VERIFIED") == "BLOCKED"
    # a label with no vocabulary token cannot back a number: the row is not_measured, never guessed
    _write_json(tmp_path, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(10.0, "looks fine"))
    row = _rows_by_id(triage.triage(tmp_path))["B1"]
    assert row["status"] == "not_measured" and "honesty label unresolvable" in row["reason"]


def test_perf_triage_unresolvable_pointer_is_not_measured(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    _write_json(tmp_path, "experiments/benchmarks/heatmap_overhead.json", {"entries": {"cmu1": {}}})
    row = _rows_by_id(triage.triage(tmp_path))["B1"]
    assert row["status"] == "not_measured" and row["value"] is None
    assert "pointer unresolvable" in row["reason"] and row["owner_phase"] == "Phase 10"


def test_perf_triage_malformed_input_exits_2_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    triage = _load_script("perf_triage")
    path = tmp_path / "experiments" / "benchmarks" / "heatmap_overhead.json"
    path.parent.mkdir(parents=True)
    out = tmp_path / "out.json"

    path.write_text("{not json", encoding="utf-8")
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 2
    assert not out.exists()
    assert json.loads(capsys.readouterr().err)["error_code"] == "malformed_input"

    path.write_text(json.dumps(_heatmap_overhead("fast")), encoding="utf-8")  # a string where a number belongs
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 2
    path.write_text("[1, 2]", encoding="utf-8")  # not an object
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 2
    assert not out.exists()
    capsys.readouterr()


def test_perf_triage_budget_table_matches_d07() -> None:
    triage = _load_script("perf_triage")
    by_id = {budget.id: budget for budget in triage.BUDGETS}
    assert [f"B{n}" for n in range(1, 12)] == [budget.id for budget in triage.BUDGETS if budget.id.startswith("B")]
    assert by_id["B1"].budget.startswith("<= 14.3 ms") and by_id["B2"].budget.startswith("<= 22.0 ms")
    assert "0 failures" in by_id["B2"].budget and "2 x measured idle p95" in by_id["B3"].budget
    assert by_id["B4"].budget == "< 16 ms" and by_id["B5"].budget == "p95 <= 20 ms"
    assert by_id["B6"].budget == "<= 5 s" and "0 OOM crashes, 0 hangs" in by_id["B7"].budget
    assert "excluding waiting_gpu" in by_id["B8"].budget and "excluding waiting_gpu" in by_id["B9"].budget
    assert "50%" in by_id["B10"].budget and by_id["B11"].budget == "p95 <= 50 ms"
    informational = [budget for budget in triage.BUDGETS if budget.rule is None]
    assert len(informational) == 6 and all(budget.budget is None for budget in informational)
    metrics = " ".join(budget.metric.lower() for budget in informational)
    for expected in ("decode", "first token", "embedder", "qdrant", "read-wait"):
        assert expected in metrics


def test_perf_triage_rows_describe_system_measurements_never_model_performance(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    rows = triage.triage(tmp_path)
    forbidden = ("auc", "accuracy", "f1", "sensitivity", "specificity")
    for row in rows:
        text = f"{row['metric']} {row['reason']} {row['area']}".lower()
        assert not any(word in text.split() for word in forbidden), row["id"]
    assert "none of these rows is model performance" in triage.SCOPE_STATEMENT


# --------------------------------------------------------------------------- shell-script helpers
def _clean_env(home: Path) -> dict[str, str]:
    """A scrubbed environment: no inherited ``WSI_*`` values, no developer ``.env`` influence."""
    return {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home), "LC_ALL": "C.UTF-8"}


def _bash(script: Path, *argv: str, cwd: Path, home: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), *argv], capture_output=True, text=True, timeout=120, cwd=cwd, env=_clean_env(home)
    )


def _python_shim(directory: Path, version: str) -> Path:
    """A fake interpreter: answers the version query with *version* and forwards everything else to this Python."""
    directory.mkdir(parents=True, exist_ok=True)
    shim = directory / "fake python"  # a space in the name keeps the shim honest about quoting
    shim.write_text(
        "#!/usr/bin/env bash\n"
        f'case "$*" in *version_info*) echo {shlex.quote(version)}; exit 0 ;; esac\n'
        f"exec {shlex.quote(sys.executable)} \"$@\"\n",
        encoding="utf-8",
    )
    shim.chmod(0o755)
    return shim


def _plan_commands(stdout: str) -> list[list[str]]:
    """The dry-run plan: every ``+ ...`` line split back into words (``&&`` stays a word)."""
    return [shlex.split(line[2:]) for line in stdout.splitlines() if line.startswith("+ ")]


def _declared_ai_extras() -> list[str]:
    document = tomllib.loads((REPO / "src" / "ai" / "pyproject.toml").read_text(encoding="utf-8"))
    return list(document["project"]["optional-dependencies"])


def _tmp_repo(root: Path, *, constraints: bool) -> Path:
    """A minimal copy of the repository layout bootstrap.sh needs, so a test controls the constraints file."""
    repo = root / "the repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "src" / "ai").mkdir(parents=True)
    shutil.copy2(BOOTSTRAP, repo / "scripts" / "bootstrap.sh")
    shutil.copy2(REPO / "src" / "ai" / "pyproject.toml", repo / "src" / "ai" / "pyproject.toml")
    if constraints:
        (repo / "requirements").mkdir()
        (repo / "requirements" / "constraints-linux-py312.txt").write_text("numpy==2.5.3\n", encoding="utf-8")
    return repo


# --------------------------------------------------------------------------- bootstrap.sh
def test_bootstrap_dry_run_quotes_paths_with_spaces(tmp_path: Path) -> None:
    cwd = tmp_path / "work dir"
    cwd.mkdir()
    shim = _python_shim(tmp_path / "bin", "3.12.14")
    venv = tmp_path / "my venv"
    repo = _tmp_repo(tmp_path, constraints=True)

    result = _bash(
        repo / "scripts" / "bootstrap.sh", "--dry-run", "--python", str(shim), "--venv", str(venv),
        "--with-frontend", cwd=cwd, home=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert not venv.exists()  # a dry run creates nothing
    assert list(cwd.iterdir()) == []
    assert "warning" not in result.stderr  # the constraints file exists in this tmp repo

    plan = _plan_commands(result.stdout)
    # every path with a space survives a shell round trip as ONE word, and the raw text shows it was quoted
    assert f"{str(repo).replace(' ', chr(92) + ' ')}" in result.stdout
    assert str(venv).replace(" ", "\\ ") in result.stdout
    create = next(words for words in plan if words[1:3] == ["-m", "venv"])
    assert create == [str(shim), "-m", "venv", str(venv)]
    pip = next(words for words in plan if "pip" in words)
    assert pip[:3] == ["cd", str(repo), "&&"]
    install = pip[3:]
    assert install[:4] == [str(venv / "bin" / "python"), "-m", "pip", "install"]
    assert install[install.index("-c") + 1] == "requirements/constraints-linux-py312.txt"
    editable = [install[i + 1] for i, word in enumerate(install) if word == "-e"]
    assert len(editable) == 2 and editable[1] == "src/backend[dev]"
    extras = editable[0].removeprefix("src/ai[").removesuffix("]").split(",")
    expected = [extra for extra in _declared_ai_extras() if extra != "dev"]  # dev is the backend's
    assert extras == expected and "rag-build" in extras
    assert ["cd", str(repo / "src" / "frontend"), "&&", "npm", "ci"] in plan
    doctor = plan[-1]
    assert doctor == ["cd", str(repo), "&&", str(venv / "bin" / "python"), "src/backend/scripts/doctor.py", "--scope", "install"]


def test_bootstrap_refuses_non_312_python(tmp_path: Path) -> None:
    shim = _python_shim(tmp_path / "bin", "3.14.6")
    venv = tmp_path / "my venv"
    refused = _bash(BOOTSTRAP, "--dry-run", "--python", str(shim), "--venv", str(venv), cwd=tmp_path, home=tmp_path)
    assert refused.returncode != 0
    assert "--allow-python-minor" in refused.stderr and "3.14.6" in refused.stderr
    assert "+ " not in refused.stdout  # nothing was planned, let alone run

    allowed = _bash(
        BOOTSTRAP, "--dry-run", "--python", str(shim), "--allow-python-minor", "--venv", str(venv),
        cwd=tmp_path, home=tmp_path,
    )
    assert allowed.returncode == 0, allowed.stderr
    assert _plan_commands(allowed.stdout) and not venv.exists()


def test_bootstrap_refuses_existing_venv_and_undeclared_extras(tmp_path: Path) -> None:
    shim = _python_shim(tmp_path / "bin", "3.12.14")
    venv = tmp_path / "old venv"
    venv.mkdir()
    refused = _bash(BOOTSTRAP, "--dry-run", "--python", str(shim), "--venv", str(venv), cwd=tmp_path, home=tmp_path)
    assert refused.returncode == 1 and "--recreate" in refused.stderr

    # --recreate deletes only a directory that is a venv; a bare directory is refused even with the flag
    bare = _bash(
        BOOTSTRAP, "--dry-run", "--python", str(shim), "--venv", str(venv), "--recreate", cwd=tmp_path, home=tmp_path
    )
    assert bare.returncode == 1 and "pyvenv.cfg" in bare.stderr
    (venv / "pyvenv.cfg").write_text("home = /nowhere\n", encoding="utf-8")
    replaced = _bash(
        BOOTSTRAP, "--dry-run", "--python", str(shim), "--venv", str(venv), "--recreate", cwd=tmp_path, home=tmp_path
    )
    assert replaced.returncode == 0, replaced.stderr
    assert ["rm", "-rf", "--", str(venv)] in _plan_commands(replaced.stdout)
    assert (venv / "pyvenv.cfg").is_file()  # the dry run deleted nothing

    fresh = tmp_path / "fresh venv"
    bad = _bash(
        BOOTSTRAP, "--dry-run", "--python", str(shim), "--venv", str(fresh), "--extras", "ml,nonsense",
        cwd=tmp_path, home=tmp_path,
    )
    assert bad.returncode == 1 and "nonsense" in bad.stderr and "rag-build" in bad.stderr  # names the declared list
    chosen = _bash(
        BOOTSTRAP, "--dry-run", "--python", str(shim), "--venv", str(fresh), "--extras", "ml,dev",
        cwd=tmp_path, home=tmp_path,
    )
    assert chosen.returncode == 0, chosen.stderr
    assert "src/ai[ml]" in [word for words in _plan_commands(chosen.stdout) for word in words]


def test_bootstrap_real_run_refuses_a_missing_constraints_file_before_any_side_effect(tmp_path: Path) -> None:
    shim = _python_shim(tmp_path / "bin", "3.12.14")
    repo = _tmp_repo(tmp_path, constraints=False)  # a tmp tree: a real run here can never reach pip
    venv = tmp_path / "my venv"
    refused = _bash(repo / "scripts" / "bootstrap.sh", "--python", str(shim), "--venv", str(venv), cwd=tmp_path, home=tmp_path)
    assert refused.returncode == 1
    assert "constraints-linux-py312.txt" in refused.stderr
    assert not venv.exists()  # validation happens before the venv is created

    dry = _bash(
        repo / "scripts" / "bootstrap.sh", "--dry-run", "--python", str(shim), "--venv", str(venv),
        cwd=tmp_path, home=tmp_path,
    )
    assert dry.returncode == 0 and "constraints-linux-py312.txt is missing" in dry.stderr  # a plan still prints


# --------------------------------------------------------------------------- freeze_constraints.py
def _freeze_shim(directory: Path, freeze_output: str, *, exit_code: int = 0) -> Path:
    """A fake interpreter whose ``-m pip freeze --exclude-editable`` prints *freeze_output* (any other freeze call fails)."""
    directory.mkdir(parents=True, exist_ok=True)
    shim = directory / "fake freeze python"
    shim.write_text(
        "#!/usr/bin/env bash\n"
        'if [ "$*" = "-m pip freeze --exclude-editable" ]; then\n'
        f"  printf '%s' {shlex.quote(freeze_output)}\n"
        f"  exit {exit_code}\n"
        "fi\n"
        'case "$*" in *"pip freeze"*) echo "unexpected freeze arguments: $*" >&2; exit 3 ;; esac\n'
        f"exec {shlex.quote(sys.executable)} \"$@\"\n",
        encoding="utf-8",
    )
    shim.chmod(0o755)
    return shim


def _run_freeze(shim: Path, *argv: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "freeze_constraints.py"), "--python", str(shim), *argv],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=cwd,
        env=_clean_env(cwd),
    )


def test_freeze_constraints_filters_editable_and_tools(tmp_path: Path) -> None:
    freeze = (
        "pip==25.1\nSetuptools==80.0.0\nWheel==0.45.0\n-e /somewhere/wsi-ai\n"
        "wsi-ai @ file:///somewhere/wsi-ai\nZeta_pkg==2.0\nalpha.pkg==1.0\n"
    )
    shim = _freeze_shim(tmp_path / "bin", freeze)
    out = tmp_path / "out dir" / "constraints-linux-py312.txt"

    result = _run_freeze(shim, "--out", str(out), cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    text = out.read_text(encoding="utf-8")
    pins = [line for line in text.splitlines() if line and not line.startswith("#")]
    assert pins == ["alpha.pkg==1.0", "Zeta_pkg==2.0"]  # tools dropped by normalised name, local lines refused, sorted
    assert "-e /somewhere" in result.stderr and "file:///somewhere" in result.stderr  # the refusals are reported
    assert "refused" in result.stderr

    header = [line for line in text.splitlines() if line.startswith("#")]
    joined = "\n".join(header)
    assert re.search(r"^# Generated: \d{4}-\d{2}-\d{2}$", joined, re.MULTILINE)
    assert re.search(r"^# Commit: \S+$", joined, re.MULTILINE)
    assert re.search(r"^# Python: \d+\.\d+\.\d+", joined, re.MULTILINE)
    assert "# Regenerate: python src/backend/scripts/freeze_constraints.py --out " in joined
    assert "pip install -c" in joined
    assert "No hashes in v1 (deferred)" in joined
    assert "torch==2.14.0" in joined and "+cu130" in joined and "PEP 440" in joined and "nvidia-*-cu13" in joined
    assert str(tmp_path) not in text  # no absolute path leaks into the committed file

    again = tmp_path / "dry" / out.name  # the same file name gives the same header label
    dry = _run_freeze(shim, "--out", str(again), "--dry-run", cwd=tmp_path)
    assert dry.returncode == 0 and not again.exists()  # a dry run writes nothing
    assert dry.stdout == text


def test_freeze_constraints_failures_write_nothing(tmp_path: Path) -> None:
    out = tmp_path / "constraints.txt"
    failing = _freeze_shim(tmp_path / "failing", "ignored\n", exit_code=1)
    result = _run_freeze(failing, "--out", str(out), cwd=tmp_path)
    assert result.returncode == 1 and not out.exists()

    only_tools = _freeze_shim(tmp_path / "tools", "pip==25.1\nwheel==0.45.0\n")
    empty = _run_freeze(only_tools, "--out", str(out), cwd=tmp_path)
    assert empty.returncode == 1 and not out.exists() and "no pins" in empty.stderr

    usage = subprocess.run(
        [sys.executable, str(SCRIPTS / "freeze_constraints.py")], capture_output=True, text=True, cwd=tmp_path, timeout=60
    )
    assert usage.returncode == 2 and "--out" in usage.stderr


# --------------------------------------------------------------------------- run_demo.sh
def _demo_repo(root: Path, *, doctor_exit: int) -> tuple[Path, Path, Path]:
    """A tmp repository for run_demo.sh with a stub venv python (doctor exits *doctor_exit*; uvicorn leaves a marker)."""
    repo = root / "demo repo"
    (repo / "scripts").mkdir(parents=True)
    shutil.copy2(RUN_DEMO, repo / "scripts" / "run_demo.sh")
    python = repo / "src" / "backend" / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    marker = root / "uvicorn-was-started"
    python.write_text(
        "#!/usr/bin/env bash\n"
        f'case "$*" in *doctor.py*) exit {doctor_exit} ;; *uvicorn*) touch {shlex.quote(str(marker))}; exit 0 ;; esac\n'
        "exit 0\n",
        encoding="utf-8",
    )
    python.chmod(0o755)
    (repo / "src" / "frontend" / "dist").mkdir(parents=True)
    (repo / "src" / "frontend" / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    bin_dir = root / "bin"
    bin_dir.mkdir()
    for tool in ("node", "npx"):
        (bin_dir / tool).write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
        (bin_dir / tool).chmod(0o755)
    return repo / "scripts" / "run_demo.sh", bin_dir, marker


def test_run_demo_binds_localhost_only(tmp_path: Path) -> None:
    cwd = tmp_path / "work dir"
    cwd.mkdir()
    result = _bash(RUN_DEMO, "--dry-run", "--no-build", "--port-ui", "4999", cwd=cwd, home=tmp_path)
    assert result.returncode == 0, result.stderr
    assert list(cwd.iterdir()) == []  # nothing is created in the CWD

    plan = [line for line in result.stdout.splitlines() if line.startswith("+ ")]
    uvicorn = next(shlex.split(line[2:]) for line in plan if "uvicorn" in line)
    assert uvicorn[uvicorn.index("--host") + 1] == "127.0.0.1" and uvicorn[uvicorn.index("--port") + 1] == "8000"
    assert "--reload" not in uvicorn and ["-m", "uvicorn", "app.main:app"] == uvicorn[uvicorn.index("-m") : uvicorn.index("-m") + 3]
    vite = next(shlex.split(line[2:]) for line in plan if "vite" in line)
    assert vite[vite.index("--host") + 1] == "127.0.0.1" and vite[vite.index("--port") + 1] == "4999"
    assert "--strictPort" in vite and "WSI_API_PROXY_TARGET=http://127.0.0.1:8000" in vite
    doctor = next(shlex.split(line[2:]) for line in plan if "doctor.py" in line)
    assert doctor[doctor.index("--scope") + 1] == "runtime"
    assert plan.index(next(line for line in plan if "doctor.py" in line)) < plan.index(next(line for line in plan if "uvicorn" in line))
    assert "http://localhost:4999" in result.stdout
    assert str(REPO).replace(" ", "\\ ") in result.stdout  # the repository path is printed quoted

    script = RUN_DEMO.read_text(encoding="utf-8")
    assert "0.0.0.0" not in script  # no all-interfaces bind address anywhere in the script text
    assert not re.search(r"--host[ =]+(::|\*|0\b)", script)
    assert 'HOST="127.0.0.1"' in script
    assert set(re.findall(r'--host\s+("?\$HOST"?|127\.0\.0\.1)', script))  # every --host is the loopback variable or literal
    assert not [token for token in re.findall(r"--host\s+(\S+)", script) if token.strip('"') not in ("$HOST", "127.0.0.1")]

    refused = _bash(RUN_DEMO, "--dry-run", "--port-ui", "8000", cwd=cwd, home=tmp_path)
    assert refused.returncode == 2 and "differ" in refused.stderr


def test_run_demo_refuses_when_doctor_fails_or_a_port_is_busy(tmp_path: Path) -> None:
    script, bin_dir, marker = _demo_repo(tmp_path / "failing", doctor_exit=1)
    env = _clean_env(tmp_path)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env['PATH']}"
    failed = subprocess.run(["bash", str(script), "--no-build"], capture_output=True, text=True, timeout=60, cwd=tmp_path, env=env)
    assert failed.returncode == 1 and "doctor --scope runtime did not pass" in failed.stderr
    assert not marker.exists()  # no server was started

    script, bin_dir, marker = _demo_repo(tmp_path / "busy", doctor_exit=0)
    env["PATH"] = f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        busy = subprocess.run(
            ["bash", str(script), "--no-build", "--port-ui", str(port)],
            capture_output=True, text=True, timeout=60, cwd=tmp_path, env=env,
        )
    assert busy.returncode == 1 and "already in use" in busy.stderr
    assert not marker.exists()


# --------------------------------------------------------------------------- CWD independence (D-05a, R-25, R-42)
def _run_script(script: str, argv: list[str], *, cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run ``scripts/<script>.py`` with this interpreter from *cwd*."""
    return subprocess.run(
        [sys.executable, str(SCRIPTS / f"{script}.py"), *argv], capture_output=True, text=True, timeout=300, cwd=cwd, env=env
    )


def _script_json(script: str, argv: list[str], *, cwd: Path, env: dict[str, str], out: Path | None = None) -> dict:
    """A succeeding run; the JSON comes from stdout or from the ``--out`` file, without ``generated_at``."""
    result = _run_script(script, argv, cwd=cwd, env=env)
    assert result.returncode == 0, f"{script} exited {result.returncode}: {result.stderr[-800:]}"
    document = json.loads(out.read_text(encoding="utf-8") if out is not None else result.stdout)
    document.pop("generated_at", None)
    return document


def test_scripts_resolve_paths_independent_of_cwd(tmp_path: Path) -> None:
    foreign = tmp_path / "foreign cwd"  # a CWD that is not the repository, with a space in its name
    foreign.mkdir()
    env = _clean_env(tmp_path)  # scrubbed: no WSI_* value, no developer override

    doctor_args = ["--scope", "install"]
    doctor_root = _script_json("doctor", doctor_args, cwd=REPO, env=env)
    doctor_foreign = _script_json("doctor", doctor_args, cwd=foreign, env=env)
    assert doctor_root == doctor_foreign
    assert doctor_root["scope"] == "install" and doctor_root["checks"]

    triage_root = _script_json(
        "perf_triage", ["--out", str(tmp_path / "root.json")], cwd=REPO, env=env, out=tmp_path / "root.json"
    )
    triage_foreign = _script_json(
        "perf_triage", ["--out", str(tmp_path / "foreign.json")], cwd=foreign, env=env, out=tmp_path / "foreign.json"
    )
    assert triage_root == triage_foreign
    assert triage_root["rows"]

    # R-42: a relative WSI_* directory is refused by the shared helpers instead of resolving against the CWD
    from wsi_ai.runtime import paths as runtime_paths

    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("WSI_JOBS_DIR", "relative/jobs")
        with pytest.raises(runtime_paths.PathConfigError):
            runtime_paths.jobs_dir()

    relative_env = {**env, "WSI_JOBS_DIR": "relative/jobs"}
    for cwd in (REPO, foreign):
        failed = _run_script("doctor", doctor_args, cwd=cwd, env=relative_env)
        assert failed.returncode == 1, cwd  # a required check failed; the relative value was not resolved against the CWD
        consistent = next(c for c in json.loads(failed.stdout)["checks"] if c["id"] == "paths.consistent")
        assert consistent["status"] == "fail" and consistent["level"] == "required", cwd

    never = tmp_path / "never.json"
    refused = _run_script("perf_triage", ["--out", str(never)], cwd=foreign, env={**env, "WSI_REPO_ROOT": "relative/repo"})
    assert refused.returncode != 0 and not never.exists()
    assert json.loads(refused.stderr)["error_code"] == "path_config"
