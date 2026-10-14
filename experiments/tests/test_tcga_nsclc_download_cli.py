"""``experiments/datasets/tcga_nsclc/download.py`` end to end against the fake GDC server (plan 06-17).

Every test builds a SYNTHETIC cohort with the 06-13 ``build_selection.py`` chain (freeze -> headers -> frame -> draw
``--cohort-size 150``) from ``make_cohort(PRESET_DR46_LIKE)`` -- the smallest 06-04 preset that the 150|100 draw accepts
(``PRESET_SMALL`` raises ``E_FRAME_TOO_SMALL``) -- and keeps its default tiny deterministic ``file_bytes``, so fetching
all 150 selected slides moves only kilobytes.  The scripts run as subprocesses from a foreign working directory with
explicit absolute tmp paths (``conftest._isolate_wsi_env`` does not set ``WSI_DATA_DIR``); nothing touches the real GDC
or the real ``data/raw`` tree.
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import wsi_ai
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_DR46_LIKE, SyntheticGdc, make_cohort
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io

EXPERIMENTS = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = EXPERIMENTS / "datasets" / "tcga_nsclc" / "build_selection.py"
SCRIPT = EXPERIMENTS / "datasets" / "tcga_nsclc" / "download.py"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]
ROOT_NAME = cohort_io.COHORT_DIR
LOG_NAME = "_logs/download.jsonl"
FAILURES_NAME = "_logs/download_failures.csv"
STATUS_NAME = "_logs/download_status.json"


def _env(**extra: str) -> dict[str, str]:
    """Subprocess env that resolves wsi_ai to the same tree as this process; no inherited repo or data overrides."""
    env = {k: v for k, v in os.environ.items() if k not in ("WSI_DATA_DIR", "WSI_REPO_ROOT", "WSI_GDC_API_URL")}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    env.update(extra)
    return env


def _run(script: Path, *argv: str, cwd: Path, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(script), *argv],
        capture_output=True,
        text=True,
        timeout=300,
        cwd=cwd,
        env=env or _env(),
    )


@dataclass
class Selection:
    """A synthetic cohort drawn into ``<base>/raw/tcga_nsclc`` and the facts the tests need about it."""

    base: Path
    cohort: SyntheticGdc
    selected: list[dict[str, str]]  # rows of selection_v1.csv

    @property
    def data_dir(self) -> Path:
        return self.base / "raw"

    @property
    def root(self) -> Path:
        return self.data_dir / ROOT_NAME

    @property
    def cwd(self) -> Path:
        path = self.base / "elsewhere"
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def ids(self) -> list[str]:
        return [row["gdc_file_id"] for row in self.selected]

    def row(self, index: int = 0) -> dict[str, str]:
        return self.selected[index]

    def slide_dir(self, file_id: str) -> Path:
        return self.root / "slides" / file_id

    def part_of(self, index: int = 0) -> Path:
        row = self.row(index)
        return self.slide_dir(row["gdc_file_id"]) / (row["file_name"] + ".part")

    def final_of(self, index: int = 0) -> Path:
        row = self.row(index)
        return self.slide_dir(row["gdc_file_id"]) / row["file_name"]

    def run(self, command: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return _run(SCRIPT, command, "--data-dir", str(self.data_dir), *args, cwd=self.cwd, env=env)

    def fetch(self, server: FakeGdc, *args: str) -> subprocess.CompletedProcess[str]:
        return self.run("fetch", "--gdc-url", server.url, *args)

    def events(self) -> list[dict]:
        path = self.root / LOG_NAME
        return [json.loads(line) for line in path.read_text("utf-8").splitlines()] if path.exists() else []

    def failure_rows(self) -> list[dict[str, str]]:
        path = self.root / FAILURES_NAME
        if not path.exists():
            return []
        with path.open(newline="", encoding="utf-8") as handle:
            return list(csv.DictReader(handle))


def synthetic_selection(tmp_path: Path, cohort: SyntheticGdc | None = None) -> Selection:
    """Run the 06-13 chain on ``make_cohort(PRESET_DR46_LIKE)`` (never PRESET_SMALL) into *tmp_path*.

    Returns the paths and the selected rows (150 slides).  Every later test reuses this through a copy of the
    module-level template.
    """
    cohort = cohort if cohort is not None else make_cohort(PRESET_DR46_LIKE)
    base = Path(tmp_path)
    data_dir = base / "raw"
    cwd = base / "build"
    cwd.mkdir(parents=True, exist_ok=True)
    paths = [
        "--data-dir",
        str(data_dir),
        "--config-out",
        str(base / "cfg" / "task.yaml"),
        "--sums-out",
        str(base / "sums" / "SHA256SUMS.v1"),
    ]

    def build(command: str, *args: str) -> None:
        proc = _run(BUILD_SCRIPT, command, *paths, *args, cwd=cwd)
        assert proc.returncode == 0, (command, proc.stderr)

    with FakeGdc(cohort) as server:
        build("freeze", "--gdc-url", server.url, "--accept-release", "0.0")
    root = data_dir / ROOT_NAME
    cohort_io.atomic_write_bytes(
        root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME, cohort_io.headers_v1_bytes(cohort.headers.values())
    )
    build("frame")
    build("draw", "--cohort-size", "150")
    with (root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME).open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 150
    return Selection(base, cohort, rows)


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Selection:
    return synthetic_selection(tmp_path_factory.mktemp("template"))


@pytest.fixture
def sel(template: Selection, tmp_path: Path) -> Selection:
    """A private copy of the drawn cohort (manifest only, no slides yet) for one test."""
    shutil.copytree(template.data_dir, tmp_path / "raw")
    return Selection(tmp_path, template.cohort, template.selected)


def _ok(proc: subprocess.CompletedProcess[str]) -> dict:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _error(proc: subprocess.CompletedProcess[str]) -> dict:
    """The one JSON object on stderr of a failed command."""
    assert proc.returncode != 0
    payload = json.loads(proc.stderr)
    assert set(payload) == {"error", "message"}
    return payload


def _data_requests(server: FakeGdc) -> list:
    return [r for r in server.requests if r.method == "GET" and r.path.startswith("/data/")]


# --------------------------------------------------------------------------- Task 1: the tracer
def test_fetch_interrupt_resume_idempotent(sel: Selection) -> None:
    victim = sel.row(0)["gdc_file_id"]
    # run 1: a connection reset mid-stream with no retry budget fails that one slide and leaves its .part
    with FakeGdc(sel.cohort, faults={victim: ["reset:5"]}) as server:
        first = sel.fetch(server, "--max-retries", "0")
    assert first.returncode == 1, first.stderr
    summary = json.loads(first.stdout)
    assert summary["command"] == "fetch"
    assert summary["counts"] == {"failed": 1, "verified": 149}
    assert summary["failed"] == {"E_NETWORK": 1}
    assert _error(first)["error"] == "E_NETWORK"
    part = sel.part_of(0)
    assert part.is_file() and not sel.final_of(0).exists()
    # The engine writes whole 8 MiB chunks (httpx buffers a partial chunk until it is full), so a reset inside a
    # kilobyte-sized synthetic body leaves an empty .part.  Model the bytes an earlier chunk had already flushed with
    # a true 5-byte prefix, so the resume below has a real offset to continue from.
    part.write_bytes(sel.cohort.file_bytes[victim][:5])

    # run 2: the .part is resumed from its length and the run succeeds
    with FakeGdc(sel.cohort) as server:
        second = sel.fetch(server)
        ranges = [r.headers.get("range") for r in _data_requests(server) if r.extra["file_id"] == victim]
    assert second.returncode == 0, second.stderr
    assert json.loads(second.stdout)["counts"] == {"verified": 1, "verified_skip": 149}
    assert ranges == ["bytes=5-"]
    assert any(e["event"] == "resume" and e["gdc_file_id"] == victim and e["offset"] == 5 for e in sel.events())
    assert not part.exists() and sel.final_of(0).is_file()

    # run 3: nothing left to do, and no /data request is sent
    with FakeGdc(sel.cohort) as server:
        third = sel.fetch(server)
        assert _data_requests(server) == []
    assert _ok(third)["counts"] == {"verified_skip": 150}

    status = _ok(sel.run("status"))
    assert status["selected"] == 150 and status["verified"] == 150
    assert status["failed"] == 0 and status["partial"] == 0 and status["missing"] == 0
    assert status["bytes_remaining"] == 0
    assert json.loads((sel.root / STATUS_NAME).read_text("utf-8")) == status
    for row in sel.selected:
        assert (sel.slide_dir(row["gdc_file_id"]) / row["file_name"]).read_bytes() == sel.cohort.file_bytes[
            row["gdc_file_id"]
        ]
    assert privacy.TCGA_BARCODE.search(first.stdout + second.stdout + third.stdout) is None
