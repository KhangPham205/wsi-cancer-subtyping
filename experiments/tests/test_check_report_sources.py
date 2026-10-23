"""``experiments/check_report_sources.py`` end to end on the 18-11 fixture report (D-42, DOC-03).

Each test copies the fixture tree into a throw-away git repository (staged, so ``git ls-files`` sees it) and runs the
script as a subprocess from a foreign working directory with an explicit ``--repo-root``; nothing touches the real
repository or ``docs/v1-report.md``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import wsi_ai

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "check_report_sources.py"
FIXTURE = EXPERIMENTS.parent / "src" / "ai" / "tests" / "fixtures" / "report_sources"
FIXTURE_REL = "src/ai/tests/fixtures/report_sources"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    return env


def _run(*argv: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *argv], capture_output=True, text=True, timeout=120, cwd=cwd, env=_env(), check=False
    )


def _tmp_repo(tmp_path: Path) -> Path:
    """A throw-away git repository (files staged) holding the fixture tree at its repo-relative path."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE, root / FIXTURE_REL)
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "add", "--", "."], check=True, capture_output=True)
    return root


def test_cli_exit_codes_on_fixture_report(tmp_path: Path) -> None:
    root = _tmp_repo(tmp_path)
    report = root / FIXTURE_REL / "report.md"
    foreign = tmp_path / "elsewhere"
    foreign.mkdir()

    clean = _run("check", str(report), "--repo-root", str(root), cwd=foreign)
    assert clean.returncode == 0, clean.stderr
    payload = json.loads(clean.stdout)
    assert payload["ok"] is True and payload["command"] == "check" and payload["issues"] == []

    tampered = tmp_path / "tampered.md"
    tampered.write_text(report.read_text(encoding="utf-8").replace("| S01 | 0,8267 |", "| S01 | 0,9999 |"), encoding="utf-8")
    result = _run("check", str(tampered), "--repo-root", str(root), cwd=foreign)
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert [(issue["code"], issue["sid"]) for issue in payload["issues"]] == [("value_mismatch", "S01")]
    assert "0,9999" not in result.stdout  # issues never echo report text

    missing = _run("check", str(tmp_path / "absent.md"), "--repo-root", str(root), cwd=foreign)
    assert missing.returncode == 2
    assert json.loads(missing.stderr)["error"] == "UsageError"
    assert _run("check", cwd=foreign).returncode == 2  # no REPORT
    assert _run("bogus", str(report), cwd=foreign).returncode == 2
