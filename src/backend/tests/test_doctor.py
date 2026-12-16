"""``scripts/doctor.py``: the read-only health check of the install, the runtime and the release (Phase 18, D-22).

The script is not a package; it is loaded by path (precedent ``test_seed_e2e_fixture.py``).  Every test runs under the
autouse ``_isolate_wsi_env`` fixture (Ollama on the closed port 9, jobs, models and processed data in tmp), so nothing
here reads a real model registry or reaches a real Ollama server.
"""

from __future__ import annotations

import builtins
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest
import yaml
from wsi_ai.committed_json import TEST_DOUBLE_SWITCHES
from wsi_ai.generation import llm_specs
from wsi_ai.runtime import paths as runtime_paths

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "doctor.py"
REPO = Path(__file__).resolve().parents[3]

INSTALL_IDS = (
    "python.version",
    "python.venv_config",
    "pkg.constraints",
    "pkg.extras.ml",
    "pkg.extras.rag",
    "pkg.extras.report",
    "sys.openslide",
    "sys.pango",
    "sys.poppler",
    "sys.node",
    "paths.consistent",
)
TOP_KEYS = {"schema_version", "generated_at", "commit", "dirty", "scope", "checks", "summary", "exit_code"}
CHECK_KEYS = {"id", "level", "status", "observed", "expected", "hint"}


def _load_doctor() -> ModuleType:
    spec = importlib.util.spec_from_file_location("doctor", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["doctor"] = module
    spec.loader.exec_module(module)
    return module


doctor = _load_doctor()


def _run_install(tmp_path: Path) -> tuple[int, dict[str, Any], str]:
    out = tmp_path / "out" / "doctor.json"
    code = doctor.main(["--scope", "install", "--json", str(out)])
    text = out.read_text(encoding="utf-8")
    return code, json.loads(text), text


# --------------------------------------------------------------------------- tracer: schema and exit codes
def test_doctor_json_schema_and_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://127.0.0.1:9")

    code, payload, _ = _run_install(tmp_path)
    capsys.readouterr()
    assert set(payload) == TOP_KEYS
    assert payload["schema_version"] == "doctor/1"
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", payload["generated_at"])
    assert payload["scope"] == "install"
    assert payload["commit"] is None or re.fullmatch(r"[0-9a-f]{40}", payload["commit"])
    assert payload["dirty"] is None or isinstance(payload["dirty"], bool)
    assert [entry["id"] for entry in payload["checks"]] == list(INSTALL_IDS)
    for entry in payload["checks"]:
        assert set(entry) == CHECK_KEYS
        assert entry["level"] in doctor.LEVELS
        assert entry["status"] in doctor.STATUSES
        assert entry["status"] != "fail" or entry["level"] == "required", "a non-required check reports warn, never fail"
    counts = payload["summary"]
    assert set(counts) == {"ok", "warn", "fail", "skip"}
    assert sum(counts.values()) == len(payload["checks"])
    required_failed = any(e["level"] == "required" and e["status"] == "fail" for e in payload["checks"])
    assert payload["exit_code"] == code == (1 if required_failed else 0)

    required = doctor.Check("forced.required", "required", "install", lambda ctx: doctor.Outcome("fail", {"why": "forced"}, "ok", "forced"))
    recommended = doctor.Check("forced.recommended", "recommended", "install", lambda ctx: doctor.Outcome("fail", None, None, "forced"))
    passing = doctor.Check("forced.ok", "required", "install", lambda ctx: doctor.Outcome("ok"))
    out = tmp_path / "forced.json"

    monkeypatch.setattr(doctor, "CHECKS", (passing, required))
    assert doctor.main(["--scope", "install", "--json", str(out)]) == 1
    forced = json.loads(out.read_text(encoding="utf-8"))
    assert forced["exit_code"] == 1 and forced["summary"] == {"ok": 1, "warn": 0, "fail": 1, "skip": 0}

    monkeypatch.setattr(doctor, "CHECKS", (passing, recommended))
    assert doctor.main(["--scope", "install", "--json", str(out)]) == 0
    soft = json.loads(out.read_text(encoding="utf-8"))
    assert soft["exit_code"] == 0
    assert [e["status"] for e in soft["checks"]] == ["ok", "warn"], "a failing recommended check is a warning"

    capsys.readouterr()
    assert doctor.main(["--scope", "bogus"]) == 2
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["error_code"] == "usage"
    assert doctor.main(["--no-such-flag"]) == 2
    assert doctor.main(["--scope", "install", "--json", str(tmp_path)]) == 2, "an unwritable report path is a usage error"


def test_doctor_scopes_nest_and_a_raising_check_is_reported_as_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(ctx: Any) -> Any:
        raise RuntimeError(str(REPO))

    checks = (
        doctor.Check("a.install", "required", "install", lambda ctx: doctor.Outcome("ok")),
        doctor.Check("b.runtime", "required", "runtime", lambda ctx: doctor.Outcome("ok")),
        doctor.Check("c.full", "required", "full", boom),
    )
    monkeypatch.setattr(doctor, "CHECKS", checks)
    assert [e["id"] for e in doctor.run_checks("install").checks] == ["a.install"]
    assert [e["id"] for e in doctor.run_checks("runtime").checks] == ["a.install", "b.runtime"]
    full = doctor.run_checks("full")
    assert [e["id"] for e in full.checks] == ["a.install", "b.runtime", "c.full"]
    assert full.checks[-1]["status"] == "fail" and full.checks[-1]["observed"] == {"error": "RuntimeError"}
    assert full.exit_code == 1
    assert str(REPO) not in json.dumps(full.to_dict()), "an exception message is never copied into the report"
    with pytest.raises(ValueError):
        doctor.run_checks("everything")


# --------------------------------------------------------------------------- path-free output (T-18-09-04)
def test_doctor_output_has_no_absolute_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, payload, text = _run_install(tmp_path)
    runtime_paths.assert_no_absolute_paths(payload, where="doctor report")
    for forbidden in (str(REPO), str(tmp_path), str(Path.home())):
        assert forbidden not in text

    # A relative WSI_* directory fails paths.consistent instead of resolving against the CWD, and still leaks nothing.
    monkeypatch.setenv("WSI_JOBS_DIR", "rel/jobs")
    report = doctor.run_checks("install", only=["paths.consistent"]).to_dict()
    entry = report["checks"][0]
    assert entry["status"] == "fail" and entry["level"] == "required" and report["exit_code"] == 1
    runtime_paths.assert_no_absolute_paths(report, where="doctor report")
    assert str(REPO) not in json.dumps(report)

    assert doctor.scrub({"a": "/usr/bin/python3", "b": "see /home/x/y and src/z", "c": ["/tmp/q", 3]}) == {
        "a": "[path]",
        "b": "see [path] and src/z",
        "c": ["[path]", 3],
    }


# --------------------------------------------------------------------------- torch-free (AGENTS: one import guard)
def test_doctor_does_not_import_torch(tmp_path: Path) -> None:
    out = tmp_path / "torch-free.json"
    probe = (
        "import json, runpy, sys\n"
        f"module = runpy.run_path({str(SCRIPT)!r}, run_name='doctor_probe')\n"
        f"code = module['main'](['--scope', 'install', '--json', {str(out)!r}])\n"
        "heavy = [m for m in ('torch', 'torchvision', 'timm', 'safetensors', 'qdrant_client', 'weasyprint') if m in sys.modules]\n"
        "print(json.dumps({'code': code, 'heavy': heavy}))\n"
    )
    proc = subprocess.run([sys.executable, "-c", probe], cwd=tmp_path, capture_output=True, text=True, timeout=300, check=False)
    assert proc.returncode == 0, proc.stderr
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    assert result["heavy"] == [], f"the doctor process imported {result['heavy']}"
    assert result["code"] in (0, 1)
    assert json.loads(out.read_text(encoding="utf-8"))["schema_version"] == "doctor/1"


# =========================================================================== runtime and full scopes (Task 2)
LLM_TAG = "qwen2.5:7b-instruct-q4_K_M"
EMBEDDER_TAG = "bge-m3:567m"
EMBEDDER_DIGEST = "7907646426070047a77226ac3e684fbbe8410524f7b4a74d02837e43f2146bab"
READ_ONLY_PATHS = {"/api/version", "/api/tags", "/api/ps"}
SWITCH_VALUES = {
    "WSI_ALLOW_SYNTHETIC_CORPUS": "1",
    "WSI_ALLOW_SYNTHETIC_MODELS": "true",
    "WSI_ALLOW_FAKE_LLM": "yes",
    "WSI_LLM_PROVIDER": "fake",
    "WSI_RETRIEVER": "fixture",
    "WSI_ASSISTANT_QUERY_EMBEDDER": "fake",
}


def _release_mapping() -> dict[str, Any]:
    spec = llm_specs.LLM_SPECS[LLM_TAG]
    return {
        "schema_version": "release/1",
        "release": "v1.0.0",
        "deployed_model_id": "model_deployed",
        "baseline_model_id": "model_baseline",
        "model_weights_sha256": {"model_deployed": "a" * 64, "model_baseline": "b" * 64},
        "inference_pipeline_version": "1.1.0",
        "llm": {"tag": LLM_TAG, "digest": f"sha256:{spec.digest}"},
        "embedder": {"tag": EMBEDDER_TAG, "digest": EMBEDDER_DIGEST},
        "index_id": "idx_0123456789abcdef",
        "kg_version": "kg-1",
        "rcfg_id": "rcfg_0123456789abcdef",
        "gcfg_id": "gcfg_0123456789abcdef",
        "cohort": {"gdc_release": "dr46", "label_csv_sha256": "c" * 64, "selection_sha256": "d" * 64},
        "test_access_count": 1,
        "frozen_tree": {
            "algorithm": "sha256-tree/1",
            "sha256": "e" * 64,
            "patterns": ["src/ai/wsi_ai/*.py"],
            "files": [],
            "history": [],
        },
    }


def _write_release(tmp_path: Path, mapping: dict[str, Any] | None = None) -> Path:
    path = tmp_path / "release_test.yaml"
    path.write_text(yaml.safe_dump(mapping or _release_mapping(), sort_keys=False), encoding="utf-8")
    return path


def _clear_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in TEST_DOUBLE_SWITCHES:
        monkeypatch.delenv(name, raising=False)


class _Recorder:
    """An ``httpx.MockTransport`` handler that records every request and serves the three read-only paths."""

    def __init__(self, llm_digest: str | None = None) -> None:
        self.requests: list[tuple[str, str]] = []
        self.llm_digest = llm_digest or llm_specs.LLM_SPECS[LLM_TAG].digest

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        if request.method != "GET":
            return httpx.Response(405, json={"error": "method not allowed"})
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.32.4"})
        if request.url.path == "/api/tags":
            models = [
                {"name": LLM_TAG, "model": LLM_TAG, "digest": self.llm_digest},
                {"name": EMBEDDER_TAG, "model": EMBEDDER_TAG, "digest": EMBEDDER_DIGEST},
            ]
            return httpx.Response(200, json={"models": models})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(404, json={"error": "unknown"})

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self)


def _entry(report: Any, check_id: str) -> dict[str, Any]:
    return next(entry for entry in report.to_dict()["checks"] if entry["id"] == check_id)


def _manifest(provider: str = "ollama", synthetic: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        embedder={"provider": provider, "model": EMBEDDER_TAG, "digest": EMBEDDER_DIGEST}, synthetic=synthetic
    )


# --------------------------------------------------------------------------- unknown WSI_* keys
def test_doctor_flags_unknown_wsi_env_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_switches(monkeypatch)
    monkeypatch.setenv("WSI_DATA_DIRR", "somewhere")  # a typo: Settings (extra='ignore') would drop it silently
    monkeypatch.setenv("WSI_LLM_TYPO", "1")
    monkeypatch.setenv("WSI_DATA_DIR", str(tmp_path / "raw"))  # a real key, absolute
    monkeypatch.setenv("WSI_KB_EMBED_TIMEOUT_S", "30")
    monkeypatch.setenv("WSI_RAG_INDEX_ID", "idx_0123456789abcdef")
    monkeypatch.setenv("WSI_ALLOW_FAKE_LLM", "0")

    opened: list[str] = []
    real_open = builtins.open

    def spy(file: Any, *args: Any, **kwargs: Any) -> Any:
        opened.append(Path(str(file)).name)
        return real_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", spy)
    report = doctor.run_checks("runtime", only=["env.unknown_wsi_keys", "env.test_doubles_off", "paths.consistent"])
    monkeypatch.setattr(builtins, "open", real_open)
    assert not [name for name in opened if name.startswith(".env")], "the doctor never opens an .env file"

    entry = _entry(report, "env.unknown_wsi_keys")
    assert entry["status"] == "warn" and entry["level"] == "recommended"
    assert entry["observed"]["unknown"] == ["WSI_DATA_DIRR", "WSI_LLM_TYPO"]
    assert isinstance(entry["observed"]["backend_dotenv_present"], bool)
    assert report.exit_code == 0, "an unknown key is a warning, not a required failure"

    allowed = doctor.allowed_wsi_keys()
    assert {"WSI_DATA_DIR", "WSI_JOBS_DIR", "WSI_OLLAMA_HOST", "WSI_KB_EMBED_TIMEOUT_S", "WSI_RAG_INDEX_ID", "WSI_LLM_MODEL"} <= set(allowed)
    assert set(TEST_DOUBLE_SWITCHES) <= set(allowed)
    assert all(isinstance(reason, str) and reason.strip() for reason in allowed.values()), "every entry carries a reason"
    assert "WSI_DATA_DIRR" not in allowed

    monkeypatch.delenv("WSI_DATA_DIRR")
    monkeypatch.delenv("WSI_LLM_TYPO")
    clean = _entry(doctor.run_checks("runtime", only=["env.unknown_wsi_keys"]), "env.unknown_wsi_keys")
    assert clean["status"] == "ok" and clean["observed"]["unknown"] == []


# --------------------------------------------------------------------------- Ollama is read-only (T-18-09-01)
def test_doctor_never_calls_mutating_ollama_endpoints(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_switches(monkeypatch)
    monkeypatch.setattr(doctor, "_active_index", lambda ctx: (_manifest(), "idx_0123456789abcdef", None))
    recorder = _Recorder()
    ctx = doctor.Context(release_path=_write_release(tmp_path), transport=recorder.transport())
    ollama_ids = ["ollama.server", "ollama.llm_digest", "ollama.embedder_digest"]
    report = doctor.run_checks("runtime", ctx, only=ollama_ids)

    assert [e["status"] for e in report.to_dict()["checks"]] == ["ok", "ok", "ok"], report.to_dict()["checks"]
    assert recorder.requests, "the probes reached the transport"
    assert {method for method, _ in recorder.requests} == {"GET"}
    assert {path for _, path in recorder.requests} == READ_ONLY_PATHS, "all three read-only paths, nothing else"

    # A wrong digest still produces only GETs (the doctor reports, it never repairs or pulls).
    tampered = _Recorder(llm_digest="f" * 64)
    bad = doctor.run_checks("runtime", doctor.Context(release_path=ctx.release_path, transport=tampered.transport()), only=ollama_ids)
    assert _entry(bad, "ollama.llm_digest")["status"] == "fail"
    assert {method for method, _ in tampered.requests} == {"GET"}
    assert {path for _, path in tampered.requests} <= READ_ONLY_PATHS

    # An unreachable server is a failure of ollama.server, again without any other request.
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    down = doctor.run_checks("runtime", doctor.Context(release_path=ctx.release_path, transport=httpx.MockTransport(refuse)), only=ollama_ids)
    assert _entry(down, "ollama.server")["status"] == "fail" and down.exit_code == 1

    # The probe helper itself refuses any other endpoint, and the source names no other /api/ path.
    with httpx.Client(transport=recorder.transport()) as client, pytest.raises(ValueError):
        doctor._get_json(client, "http://127.0.0.1:11434", "/api/pull")
    assert doctor.OLLAMA_READ_ONLY_PATHS == ("/api/version", "/api/tags", "/api/ps")
    assert set(re.findall(r"/api/[a-z]+", SCRIPT.read_text(encoding="utf-8"))) == READ_ONLY_PATHS


def test_doctor_refuses_a_non_loopback_ollama_host(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WSI_OLLAMA_HOST", "http://example.com:11434")
    recorder = _Recorder()
    report = doctor.run_checks("runtime", doctor.Context(transport=recorder.transport()), only=["ollama.server"])
    assert _entry(report, "ollama.server")["status"] == "fail"
    assert recorder.requests == []


# --------------------------------------------------------------------------- test doubles block the runtime verdict (R-32)
@pytest.mark.parametrize("switch", sorted(SWITCH_VALUES))
def test_doctor_fails_when_test_doubles_enabled(switch: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    only_check = tuple(check for check in doctor.CHECKS if check.id == "env.test_doubles_off")
    monkeypatch.setattr(doctor, "CHECKS", only_check)
    out = tmp_path / "doctor.json"

    _clear_switches(monkeypatch)
    assert doctor.main(["--scope", "runtime", "--json", str(out)]) == 0, "no switch: the control passes"
    assert json.loads(out.read_text(encoding="utf-8"))["checks"][0]["status"] == "ok"

    monkeypatch.setenv(switch, SWITCH_VALUES[switch])
    assert doctor.main(["--scope", "runtime", "--json", str(out)]) == 1
    text = out.read_text(encoding="utf-8")
    payload = json.loads(text)
    entry = payload["checks"][0]
    assert entry["id"] == "env.test_doubles_off" and entry["level"] == "required" and entry["status"] == "fail"
    assert entry["observed"]["active_switches"] == [switch], "the report lists the switch name only"
    assert f'"{SWITCH_VALUES[switch]}"' not in json.dumps(entry), "the switch value is never echoed"
    assert payload["exit_code"] == 1


def test_doctor_fails_when_the_backend_settings_allow_synthetic_models(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_switches(monkeypatch)
    monkeypatch.setenv("WSI_ALLOW_SYNTHETIC_MODELS", "y")  # pydantic accepts this spelling; the shared definition does not
    report = doctor.run_checks("runtime", only=["env.test_doubles_off", "models.synthetic_hidden"])
    assert _entry(report, "env.test_doubles_off")["status"] == "fail"
    assert _entry(report, "env.test_doubles_off")["observed"]["active_switches"] == ["WSI_ALLOW_SYNTHETIC_MODELS"]
    assert report.exit_code == 1


# --------------------------------------------------------------------------- release-dependent checks
def test_doctor_release_dependent_checks_skip_when_the_manifest_is_absent(tmp_path: Path) -> None:
    ctx = doctor.Context(release_path=tmp_path / "absent.yaml")
    ids = ["models.deployed", "models.baseline", "ollama.llm_digest", "cohort.labels", "release.frozen_tree"]
    report = doctor.run_checks("full", ctx, only=ids)
    for entry in report.to_dict()["checks"]:
        assert entry["status"] == "skip", entry
        assert entry["hint"] == "release_v1.yaml absent (created by 18-21)"
    assert report.exit_code == 0


def test_doctor_reports_an_invalid_release_manifest_as_a_failure(tmp_path: Path) -> None:
    broken = tmp_path / "broken.yaml"
    broken.write_text("schema_version: release/2\n", encoding="utf-8")
    report = doctor.run_checks("runtime", doctor.Context(release_path=broken), only=["models.deployed", "index.active"])
    assert [e["status"] for e in report.to_dict()["checks"]] == ["fail", "fail"]
    assert report.exit_code == 1
    runtime_paths.assert_no_absolute_paths(report.to_dict(), where="doctor report")


def test_doctor_model_checks_fail_for_an_unregistered_release_model(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WSI_MODELS_DIR", str(tmp_path / "models"))  # empty registry
    ctx = doctor.Context(release_path=_write_release(tmp_path))
    report = doctor.run_checks("runtime", ctx, only=["models.deployed", "models.baseline", "models.synthetic_hidden"])
    deployed, baseline, hidden = report.to_dict()["checks"]
    assert deployed["status"] == "fail" and deployed["observed"] == {"model_id": "model_deployed", "registered": False}
    assert baseline["status"] == "fail"
    assert hidden["status"] == "ok" and hidden["observed"]["synthetic_checkpoints"] == 0


def test_doctor_index_active_reads_publication_state_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    indexes = tmp_path / "indexes"
    indexes.mkdir()
    monkeypatch.setenv("WSI_INDEXES_DIR", str(indexes))
    ctx = doctor.Context(release_path=tmp_path / "absent.yaml")
    assert _entry(doctor.run_checks("runtime", ctx, only=["index.active"]), "index.active")["status"] == "fail"
    pointer = {"schema_version": "rag-active/1.0", "index_id": "idx_0123456789abcdef", "activated_at": "2026-10-01T00:00:00Z"}
    (indexes / "active.json").write_text(json.dumps(pointer), encoding="utf-8")
    entry = _entry(doctor.run_checks("runtime", doctor.Context(release_path=tmp_path / "absent.yaml"), only=["index.active"]), "index.active")
    assert entry["status"] == "fail" and "index_missing" in entry["hint"], "the pointer resolves, the published directory does not"

    monkeypatch.setattr(doctor, "_active_index", lambda ctx: (_manifest(), "idx_0123456789abcdef", None))
    assert _entry(doctor.run_checks("runtime", ctx, only=["index.active"]), "index.active")["status"] == "ok"
    synthetic = lambda ctx: (_manifest(synthetic=True), "idx_0123456789abcdef", None)  # noqa: E731
    monkeypatch.setattr(doctor, "_active_index", synthetic)
    assert _entry(doctor.run_checks("runtime", ctx, only=["index.active"]), "index.active")["status"] == "fail"
    other = _write_release(tmp_path, {**_release_mapping(), "index_id": "idx_fedcba9876543210"})
    monkeypatch.setattr(doctor, "_active_index", lambda ctx: (_manifest(), "idx_0123456789abcdef", None))
    differs = doctor.run_checks("runtime", doctor.Context(release_path=other), only=["index.active"])
    assert _entry(differs, "index.active")["status"] == "fail", "the active index must be the release index"


# --------------------------------------------------------------------------- read-only probes of the machine
def test_doctor_probes_gpu_git_and_disk_without_changing_anything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def runner(argv: Any, timeout: float, cwd: Any = None) -> Any:
        calls.append(list(argv))
        if argv[0] == "nvidia-smi":
            return subprocess.CompletedProcess(argv, 0, stdout="Test GPU, 580.1, 512, 8192, 3\n", stderr="")
        if argv[0] == "git":
            return subprocess.CompletedProcess(argv, 0, stdout="data/raw/README.txt\0data/raw/secret-slide.svs\0", stderr="")
        return None

    ctx = doctor.Context(runner=runner)
    report = doctor.run_checks("full", ctx, only=["gpu.nvidia_smi", "git.data_ignored", "disk.free"])
    gpu, disk, git = report.to_dict()["checks"]  # registry order: gpu, disk (runtime), git (full)
    assert [gpu["id"], disk["id"], git["id"]] == ["gpu.nvidia_smi", "disk.free", "git.data_ignored"]
    assert gpu["status"] == "ok" and gpu["observed"]["gpus"][0]["memory_total_mib"] == 8192
    assert git["status"] == "fail" and git["observed"] == {"tracked_under_data": 2, "unexpected": 1}
    assert "secret-slide" not in json.dumps(report.to_dict()), "tracked file names under data/ are never listed"
    assert disk["status"] in ("ok", "warn")
    assert calls[0][0] == "nvidia-smi" and "--query-gpu=name,driver_version,memory.used,memory.total,utilization.gpu" in calls[0]
    assert calls[1] == ["git", "ls-files", "-z", "--", "data"]

    no_gpu = doctor.run_checks("runtime", doctor.Context(runner=lambda *a, **k: None), only=["gpu.nvidia_smi"])
    assert _entry(no_gpu, "gpu.nvidia_smi")["status"] == "warn" and no_gpu.exit_code == 0, "no GPU is a warning"

    monkeypatch.setattr(doctor.shutil, "disk_usage", lambda path: SimpleNamespace(free=5 * 2**30))
    assert _entry(doctor.run_checks("runtime", only=["disk.free"]), "disk.free")["status"] == "warn"


def test_doctor_frontend_checks_look_but_never_build(tmp_path: Path) -> None:
    frontend = tmp_path / "src" / "frontend"
    (frontend / "src").mkdir(parents=True)
    (frontend / "package.json").write_text(json.dumps({"dependencies": {"react": "1"}, "devDependencies": {"vite": "1"}}), encoding="utf-8")
    (frontend / "src" / "main.tsx").write_text("export {};\n", encoding="utf-8")

    def runner(argv: Any, timeout: float, cwd: Any = None) -> Any:
        raise AssertionError("the frontend checks must not run any program")

    ctx = doctor.Context(repo=tmp_path, runner=runner)
    ids = ["frontend.deps", "frontend.build"]
    deps, build = doctor.run_checks("runtime", ctx, only=ids).to_dict()["checks"]
    assert deps["status"] == "fail" and deps["observed"]["node_modules"] is False
    assert build["status"] == "warn", "a missing dist/ is a warning: run_demo.sh builds it"

    (frontend / "node_modules" / "react").mkdir(parents=True)
    (frontend / "node_modules" / "react" / "package.json").write_text("{}", encoding="utf-8")
    partial = doctor.run_checks("runtime", ctx, only=["frontend.deps"]).to_dict()["checks"][0]
    assert partial["status"] == "fail" and partial["observed"]["first_missing"] == ["vite"]
    (frontend / "node_modules" / "vite").mkdir()
    (frontend / "node_modules" / "vite" / "package.json").write_text("{}", encoding="utf-8")
    (frontend / "dist").mkdir()
    (frontend / "dist" / "index.html").write_text("<html></html>", encoding="utf-8")
    done = doctor.run_checks("runtime", ctx, only=ids).to_dict()["checks"]
    assert done[0]["status"] == "ok" and done[1]["status"] in ("ok", "warn")
    assert not (frontend / "dist" / "assets").exists(), "nothing was built"


def test_doctor_registers_every_d22_check_id() -> None:
    ids = [check.id for check in doctor.CHECKS]
    assert len(ids) == len(set(ids))
    expected_runtime = [
        "gpu.nvidia_smi",
        "weights.resnet50_trunc_imagenet",
        "weights.convnextv2_tiny_in22k_imagenet",
        "weights.swin_tiny_in22k_imagenet",
        "weights.phikon_v2",  # Phase 19: one weights check per catalogued encoder spec
        "models.deployed",
        "models.baseline",
        "models.synthetic_hidden",
        "ollama.server",
        "ollama.llm_digest",
        "ollama.embedder_digest",
        "index.active",
        "knowledge.registry",
        "disk.free",
        "frontend.deps",
        "frontend.build",
        "env.unknown_wsi_keys",
        "env.test_doubles_off",
    ]
    assert [c.id for c in doctor.CHECKS if c.scope == "install"] == list(INSTALL_IDS)
    assert [c.id for c in doctor.CHECKS if c.scope == "runtime"] == expected_runtime
    assert [c.id for c in doctor.CHECKS if c.scope == "full"] == ["cohort.labels", "cohort.slides", "git.data_ignored", "release.frozen_tree"]
    levels = {check.id: check.level for check in doctor.CHECKS}
    assert levels["env.test_doubles_off"] == "required" and levels["ollama.llm_digest"] == "required"
