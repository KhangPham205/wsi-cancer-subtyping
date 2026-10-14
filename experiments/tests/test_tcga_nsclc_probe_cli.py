"""``experiments/datasets/tcga_nsclc/probe_headers.py`` end to end against the fake GDC server (plan 06-14).

Every test runs the scripts as subprocesses from a foreign working directory with explicit absolute tmp paths
(``conftest._isolate_wsi_env`` does not set ``WSI_DATA_DIR``).  The cohort is synthetic and every served "slide" is a
SYNTHETIC Aperio-style TIFF; nothing touches the real GDC or the real ``data/raw`` tree.
"""

from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest
import wsi_ai
from aperio_fixtures import (
    APERIO_DESC_20X,
    APERIO_DESC_J2K_MIRAX,
    APERIO_DESC_JPEG_40X,
    make_aperio_tiff,
)
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_SMALL, SyntheticGdc, make_cohort
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io

EXPERIMENTS = Path(__file__).resolve().parents[1]
TCGA_DIR = EXPERIMENTS / "datasets" / "tcga_nsclc"
PROBE = TCGA_DIR / "probe_headers.py"
BUILD = TCGA_DIR / "build_selection.py"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]
ROOT_NAME = cohort_io.COHORT_DIR


@pytest.fixture(scope="module")
def cohort(tmp_path_factory: pytest.TempPathFactory) -> SyntheticGdc:
    """The small synthetic cohort with every served file replaced by a synthetic Aperio TIFF (three scan kinds)."""
    base = make_cohort(PRESET_SMALL)
    kinds = tmp_path_factory.mktemp("tiffs")
    variants = [
        make_aperio_tiff(kinds / f"v{i}.tif", description=desc, base=256, tile=256, levels=2, seed=i).read_bytes()
        for i, desc in enumerate((APERIO_DESC_JPEG_40X, APERIO_DESC_20X, APERIO_DESC_J2K_MIRAX))
    ]
    served = {file_id: variants[index % len(variants)] for index, file_id in enumerate(sorted(base.file_bytes))}
    return base.with_file_bytes(served)


def _env(**extra: str) -> dict[str, str]:
    """Subprocess env that resolves wsi_ai to the same tree as this process; no inherited repo or data overrides."""
    env = {k: v for k, v in os.environ.items() if k not in ("WSI_DATA_DIR", "WSI_REPO_ROOT", "WSI_GDC_API_URL")}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    env.update(extra)
    return env


@dataclass
class Workspace:
    """A tmp data directory and a foreign CWD for one test."""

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
    def qc(self) -> Path:
        return self.root / cohort_io.QC_DIR

    @property
    def log(self) -> Path:
        return self.qc / "headers.jsonl"

    @property
    def headers(self) -> Path:
        return self.qc / cohort_io.HEADERS_NAME

    @property
    def summary(self) -> Path:
        return self.qc / "header_summary_v1.json"

    def _run(self, script: Path, args: list[str], env: dict[str, str] | None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(script), *args],
            capture_output=True,
            text=True,
            timeout=300,
            cwd=self.cwd,
            env=env or _env(),
        )

    def build(self, command: str, *args: str) -> subprocess.CompletedProcess[str]:
        paths = ["--data-dir", str(self.data_dir), "--config-out", str(self.config_out), "--sums-out", str(self.sums_out)]
        return self._run(BUILD, [command, *paths, *args], None)

    def probe(self, command: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return self._run(PROBE, [command, "--data-dir", str(self.data_dir), *args], env)

    def prepare(self, gdc_url: str) -> None:
        """freeze + frame through build_selection, so ``manifest/frame_v1.csv`` exists."""
        for proc in (self.build("freeze", "--gdc-url", gdc_url, "--accept-release", "0.0"), self.build("frame")):
            assert proc.returncode == 0, proc.stderr

    def frame_ids(self) -> list[str]:
        with open(self.root / cohort_io.MANIFEST_DIR / cohort_io.FRAME_NAME, newline="", encoding="utf-8") as handle:
            return [row["gdc_file_id"] for row in csv.DictReader(handle)]

    def log_records(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]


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


# --------------------------------------------------------------------------- Task 1: the tracer
def test_probe_headers_resume_and_finalize_canonical(ws: Workspace, cohort: SyntheticGdc) -> None:
    with FakeGdc(cohort) as server:
        ws.prepare(server.url)
        ids = ws.frame_ids()
        assert len(ids) > 4

        first = _ok(ws.probe("run", "--gdc-url", server.url, "--limit", "2"))
        assert first["probed"] == 2 and first["ok"] == 2 and first["error"] == 0
        assert len(ws.log_records()) == 2
        assert all("probed_at" in record for record in ws.log_records())

        second = _ok(ws.probe("run", "--gdc-url", server.url))
        assert second["skipped"] == 2
        assert second["probed"] == len(ids) - 2
        assert len(ws.log_records()) == len(ids)
        assert {record["gdc_file_id"] for record in ws.log_records()} == set(ids)

        done = _ok(ws.probe("finalize"))
        assert done["status_counts"]["ok"] == len(ids)
        again = ws.headers.read_bytes()
        summary_bytes = ws.summary.read_bytes()
        _ok(ws.probe("finalize"))
        assert ws.headers.read_bytes() == again  # byte-identical across finalize runs
        assert ws.summary.read_bytes() == summary_bytes

    canonical = cohort_io.read_headers_v1(ws.headers)
    assert set(canonical) == set(ids)  # one record per frame row
    assert all(record["status"] == "ok" and "probed_at" not in record for record in canonical.values())
    assert {record["mag_class"] for record in canonical.values()} == {"40x", "20x"}
    assert all(Path(p).is_absolute() for p in first["paths"].values())
    assert not list(ws.cwd.iterdir())  # nothing was written relative to the foreign CWD
    summary = json.loads(ws.summary.read_text(encoding="utf-8"))
    assert summary["frame_rows"] == len(ids)
    assert sum(sum(row.values()) for row in summary["mag_class_by_class"].values()) == len(ids)
    assert privacy.GDC_UUID.search(ws.summary.read_text(encoding="utf-8")) is None
