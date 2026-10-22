"""``experiments/datasets/tcga_nsclc/probe_headers.py`` end to end against the fake GDC server (plan 06-14).

Every test runs the scripts as subprocesses from a foreign working directory with explicit absolute tmp paths
(``conftest._isolate_wsi_env`` does not set ``WSI_DATA_DIR``).  The cohort is synthetic and every served "slide" is a
SYNTHETIC Aperio-style TIFF; nothing touches the real GDC or the real ``data/raw`` tree.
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


# --------------------------------------------------------------------------- Task 3: exit codes, stdout, edges
def test_probe_cli_exit_codes(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    observed: list[subprocess.CompletedProcess[str]] = []

    def expect(proc: subprocess.CompletedProcess[str], code: int, error: str) -> None:
        assert proc.returncode == code, proc.stderr
        assert _error(proc)["error"] == error
        assert proc.stdout == ""  # a failed command prints nothing on stdout
        assert len(proc.stderr.strip().splitlines()) == 1  # exactly one JSON object
        observed.append(proc)

    with FakeGdc(cohort) as server:
        ws.prepare(server.url)
        ids = ws.frame_ids()
        expect(ws.probe("finalize"), 2, "E_HEADERS_MISSING")  # nothing probed yet
        _ok(ws.probe("run", "--gdc-url", server.url, "--limit", "2"))
        expect(ws.probe("finalize"), 2, "E_HEADERS_MISSING")  # some rows still unprobed
        assert not ws.headers.exists()  # a refused finalize writes nothing

        for flag in ("5", "0"):
            expect(ws.probe("run", "--gdc-url", server.url, "--concurrency", flag), 2, "UsageError")
        expect(ws.probe("run", "--gdc-url", server.url, "--limit", "-1"), 2, "UsageError")
        expect(ws.probe("run", "--gdc-url", server.url, "--retries", "-1"), 2, "UsageError")

        relative = subprocess.run(
            [sys.executable, str(PROBE), "run", "--data-dir", "raw"], capture_output=True, text=True, cwd=ws.cwd, env=_env()
        )
        expect(relative, 2, "PathConfigError")

    # some slides answer 404: the run completes but leaves error records -> exit 1; --retry-errors heals them
    victim = ids[3]
    with FakeGdc(cohort, faults={victim: ["404"]}) as server:
        partial = ws.probe("run", "--gdc-url", server.url, "--retries", "0")
        assert partial.returncode == 1, partial.stderr
        summary = json.loads(partial.stdout)
        assert (summary["error"], summary["errors_remaining"]) == (1, 1)
        assert ws.probe("finalize").returncode == 0  # a complete log finalizes even with error records
        canonical = cohort_io.read_headers_v1(ws.headers)
        assert (canonical[victim]["status"], canonical[victim]["error_code"]) == ("error", "E_HTTP_404")
        still = ws.probe("run", "--gdc-url", server.url, "--retries", "0")
        assert still.returncode == 1  # error records are not re-probed without --retry-errors
        assert json.loads(still.stdout)["probed"] == 0
        healed = _ok(ws.probe("run", "--gdc-url", server.url, "--retries", "0", "--retry-errors"))
        assert (healed["probed"], healed["ok"], healed["errors_remaining"]) == (1, 1, 0)
        _ok(ws.probe("finalize"))
        assert cohort_io.read_headers_v1(ws.headers)[victim]["status"] == "ok"

    # an unavailable GDC leaves every record an error: exit 1, never 4-8
    other = Workspace(tmp_path / "down")
    with FakeGdc(cohort) as server:
        other.prepare(server.url)
    with FakeGdc(cohort, unavailable=True) as server:
        down = other.probe("run", "--gdc-url", server.url, "--retries", "0", "--limit", "3")
    assert down.returncode == 1
    assert json.loads(down.stdout)["error"] == 3
    observed.append(down)

    for proc in observed:
        assert proc.returncode not in (4, 5, 6, 7, 8)


def test_probe_cli_refuses_missing_frame_and_synthetic_canonical_dir(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    with FakeGdc(cohort) as server:
        ws.prepare(server.url)
        frame = ws.root / cohort_io.MANIFEST_DIR / cohort_io.FRAME_NAME
        elsewhere = tmp_path / "no_such_frame.csv"
        missing = ws.probe("run", "--gdc-url", server.url, "--frame", str(elsewhere))
        assert missing.returncode == 2 and _error(missing)["error"] == "PathConfigError"

        # a repository skeleton whose data/raw is the canonical data directory, holding synthetic metadata
        skeleton = tmp_path / "skeleton"
        (skeleton / "src" / "ai" / "wsi_ai").mkdir(parents=True)
        (skeleton / "experiments").mkdir()
        canonical = skeleton / "data" / "raw" / ROOT_NAME
        canonical.parent.mkdir(parents=True)
        shutil.copytree(ws.root, canonical)
        assert frame.is_file() and (canonical / cohort_io.MANIFEST_DIR / cohort_io.FRAME_NAME).is_file()
        env = _env(WSI_REPO_ROOT=str(skeleton))
        for command in ("run", "finalize"):
            args = ["--gdc-url", server.url] if command == "run" else []
            guarded = ws._run(PROBE, [command, "--data-dir", str(skeleton / "data" / "raw"), *args], env)
            assert guarded.returncode == 2, guarded.stderr
            assert _error(guarded)["error"] == "E_SYNTHETIC_GUARD"
            assert not (canonical / cohort_io.QC_DIR).exists()  # nothing was written there
        assert not [r for r in server.requests if r.path.startswith("/data/")]  # and nothing was requested


def test_probe_cli_stdout_no_identifiers(ws: Workspace, cohort: SyntheticGdc) -> None:
    def clean(text: str) -> None:
        assert privacy.TCGA_BARCODE.search(text) is None
        assert privacy.GDC_UUID.search(text) is None
        assert ".svs" not in text.lower()

    with FakeGdc(cohort, faults={sorted(cohort.file_bytes)[0]: ["404"]}) as server:
        ws.prepare(server.url)
        for proc in (
            ws.probe("run", "--gdc-url", server.url, "--retries", "0"),
            ws.probe("finalize"),
            ws.probe("run", "--gdc-url", server.url, "--retries", "0"),
        ):
            assert proc.returncode in (0, 1), proc.stderr
            clean(proc.stdout)
            clean(proc.stderr)
        for proc in (ws.probe("run", "--gdc-url", server.url, "--concurrency", "9"), ws.probe("finalize", "--frame", "x")):
            clean(proc.stdout)
            clean(proc.stderr)
    assert privacy.GDC_UUID.search(ws.summary.read_text(encoding="utf-8")) is None


def test_probe_cli_empty_frame(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    with FakeGdc(cohort) as server:
        ws.prepare(server.url)
        frame = tmp_path / "empty_frame.csv"
        header = (ws.root / cohort_io.MANIFEST_DIR / cohort_io.FRAME_NAME).read_text(encoding="utf-8").splitlines()[0]
        frame.write_text(header + "\n", encoding="utf-8")
        ran = _ok(ws.probe("run", "--gdc-url", server.url, "--frame", str(frame)))
        assert (ran["frame_rows"], ran["probed"], ran["errors_remaining"]) == (0, 0, 0)
        assert not [r for r in server.requests if r.path.startswith("/data/")]
        done = _ok(ws.probe("finalize", "--frame", str(frame)))
    assert done["frame_rows"] == 0
    assert ws.headers.read_bytes() == b""
    summary = json.loads(ws.summary.read_text(encoding="utf-8"))
    assert summary["frame_rows"] == 0 and summary["mag_class_by_class"] == {} and summary["error_counts"] == {}
