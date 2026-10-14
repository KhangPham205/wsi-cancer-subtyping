"""``experiments/datasets/tcga_nsclc/build_selection.py`` end to end against the fake GDC server (plan 06-13).

Every test runs the script as a subprocess from a foreign working directory with explicit absolute tmp paths
(``conftest._isolate_wsi_env`` does not set ``WSI_DATA_DIR``).  The cohort is synthetic; nothing touches the real
GDC, the real ``data/raw`` tree or the real task YAML.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import wsi_ai
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_DR46_LIKE, SyntheticGdc, make_cohort
from wsi_ai.datasets import cohort_io

EXPERIMENTS = Path(__file__).resolve().parents[1]
REPO = EXPERIMENTS.parent
SCRIPT = EXPERIMENTS / "datasets" / "tcga_nsclc" / "build_selection.py"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]
ROOT_NAME = cohort_io.COHORT_DIR


@pytest.fixture(scope="module")
def cohort() -> SyntheticGdc:
    return make_cohort(PRESET_DR46_LIKE)


def _env(**extra: str) -> dict[str, str]:
    """Subprocess env that resolves wsi_ai to the same tree as this process; no inherited repo or data overrides."""
    env = {k: v for k, v in os.environ.items() if k not in ("WSI_DATA_DIR", "WSI_REPO_ROOT", "WSI_GDC_API_URL")}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    env.update(extra)
    return env


@dataclass
class Workspace:
    """A tmp data directory, output files and a foreign CWD for one test."""

    base: Path

    def __post_init__(self) -> None:
        self.data_dir = self.base / "raw"
        self.cwd = self.base / "elsewhere"
        self.config_out = self.base / "cfg" / "task.yaml"
        self.sums_out = self.base / "sums" / "SHA256SUMS.v1"
        self.cwd.mkdir(parents=True, exist_ok=True)

    @property
    def root(self) -> Path:
        return self.data_dir / ROOT_NAME

    @property
    def manifest_dir(self) -> Path:
        return self.root / cohort_io.MANIFEST_DIR

    def paths(self) -> list[str]:
        return [
            "--data-dir",
            str(self.data_dir),
            "--config-out",
            str(self.config_out),
            "--sums-out",
            str(self.sums_out),
        ]

    def run(self, command: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(SCRIPT), command, *self.paths(), *args],
            capture_output=True,
            text=True,
            timeout=300,
            cwd=self.cwd,
            env=env or _env(),
        )

    def freeze(self, gdc_url: str, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run("freeze", "--gdc-url", gdc_url, "--accept-release", "0.0", *args)

    def write_headers(self, cohort: SyntheticGdc) -> None:
        target = self.root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME
        cohort_io.atomic_write_bytes(target, cohort_io.headers_v1_bytes(cohort.headers.values()))


@pytest.fixture
def ws(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


def _ok(proc: subprocess.CompletedProcess[str]) -> dict:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _error(proc: subprocess.CompletedProcess[str]) -> dict:
    """The one JSON object on stderr of a failed command."""
    assert proc.returncode != 0
    payload = json.loads(proc.stderr)
    assert set(payload) == {"error", "message"}
    return payload


def _chain(ws: Workspace, cohort: SyntheticGdc, gdc_url: str) -> dict[str, dict]:
    """freeze -> headers -> frame -> draw -> verify, all exiting 0; the stdout summary of each command."""
    out = {"freeze": _ok(ws.freeze(gdc_url))}
    ws.write_headers(cohort)
    out["frame"] = _ok(ws.run("frame"))
    out["draw"] = _ok(ws.run("draw"))
    out["verify"] = _ok(ws.run("verify"))
    return out


# --------------------------------------------------------------------------- Task 1: the tracer
def test_cli_full_chain_against_fake_server(ws: Workspace, cohort: SyntheticGdc) -> None:
    with FakeGdc(cohort) as server:
        out = _chain(ws, cohort, server.url)

    for name in ("freeze", "frame", "draw", "verify"):
        assert out[name]["command"] == name
    assert (ws.root / cohort_io.METADATA_DIR / cohort_io.FREEZE_NAME).is_file()
    assert (ws.manifest_dir / cohort_io.FRAME_NAME).is_file()
    assert (ws.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME).is_file()
    assert ws.config_out.is_file()
    assert ws.sums_out.is_file()
    assert out["draw"]["cohort_id"] == out["verify"]["cohort_id"]
    assert out["draw"]["cohort_id"].startswith("coh_")
    assert out["freeze"]["synthetic"] is True
    for summary in out.values():
        assert all(Path(p).is_absolute() for p in summary["paths"].values())
    assert not list(ws.cwd.iterdir())  # nothing was written relative to the foreign CWD


def test_freeze_against_fake_gdc_and_release_guard(ws: Workspace, cohort: SyntheticGdc) -> None:
    with FakeGdc(cohort) as server:
        mismatch = ws.run("freeze", "--gdc-url", server.url)  # default --expect-release 46.0
        assert mismatch.returncode == 2
        assert _error(mismatch)["error"] == "E_RELEASE_MISMATCH"
        assert not ws.root.exists()  # nothing written

        first = ws.freeze(server.url)
        assert first.returncode == 0, first.stderr
        again = ws.freeze(server.url)  # metadata/ now exists
        assert again.returncode == 2
        assert _error(again)["error"] == "FileExistsError"
        forced = ws.freeze(server.url, "--force")
        assert forced.returncode == 0, forced.stderr
