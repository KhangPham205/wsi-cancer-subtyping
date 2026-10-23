"""``scripts/doctor.py``: the read-only health check of the install, the runtime and the release (Phase 18, D-22).

The script is not a package; it is loaded by path (precedent ``test_seed_e2e_fixture.py``).  Every test runs under the
autouse ``_isolate_wsi_env`` fixture (Ollama on the closed port 9, jobs, models and processed data in tmp), so nothing
here reads a real model registry or reaches a real Ollama server.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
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
