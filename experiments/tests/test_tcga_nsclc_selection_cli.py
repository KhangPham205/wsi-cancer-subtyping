"""``experiments/datasets/tcga_nsclc/build_selection.py`` end to end against the fake GDC server (plan 06-13).

Every test runs the script as a subprocess from a foreign working directory with explicit absolute tmp paths
(``conftest._isolate_wsi_env`` does not set ``WSI_DATA_DIR``).  The cohort is synthetic; nothing touches the real
GDC, the real ``data/raw`` tree or the real task YAML.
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
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_DR46_LIKE, PRESET_SMALL, SyntheticGdc, make_cohort
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io, selection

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


# --------------------------------------------------------------------------- Task 2: integrity, exit codes, stdout
def _flip_hex_digit(text: str) -> str:
    """*text* with the first hex digit of its first line changed (a doctored checksum line)."""
    return ("1" if text[0] != "1" else "2") + text[1:]


def test_draw_then_verify_exit0_and_tamper_exit3(ws: Workspace, cohort: SyntheticGdc) -> None:
    with FakeGdc(cohort) as server:
        _chain(ws, cohort, server.url)

    tampers = {
        "manifest/exclusions_v1.csv": (ws.manifest_dir / cohort_io.EXCLUSIONS_NAME, lambda t: t + "doctored\n"),
        "manifest/frame_v1.csv": (ws.manifest_dir / cohort_io.FRAME_NAME, lambda t: t.replace("LUAD", "LUSC", 1)),
        "SHA256SUMS.v1": (ws.sums_out, _flip_hex_digit),
    }
    for expected_name, (path, edit) in tampers.items():
        original = path.read_bytes()
        path.write_bytes(edit(original.decode("utf-8")).encode("utf-8"))
        proc = ws.run("verify")
        assert proc.returncode == 3, (expected_name, proc.stdout, proc.stderr)
        payload = _error(proc)
        assert payload["error"] == "E_NOT_REPRODUCIBLE"
        assert expected_name in payload["message"]
        path.write_bytes(original)
        assert ws.run("verify").returncode == 0  # restored: reproducible again


def test_cli_exit_codes_follow_shared_table(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    observed: list[tuple[int, subprocess.CompletedProcess[str]]] = []

    def expect(proc: subprocess.CompletedProcess[str], code: int, error: str) -> None:
        assert proc.returncode == code, proc.stderr
        assert _error(proc)["error"] == error
        observed.append((proc.returncode, proc))

    with FakeGdc(cohort, unavailable=True) as server:
        expect(ws.freeze(server.url, "--retries", "0"), 1, "E_GDC_UNAVAILABLE")
    assert not ws.root.exists()
    with FakeGdc(cohort, short_pagination={"files"}) as server:
        expect(ws.freeze(server.url, "--retries", "0"), 3, "E_GDC_PAGINATION")
    assert not ws.root.exists()

    with FakeGdc(cohort) as server:
        _ok(ws.freeze(server.url))
    expect(ws.run("draw"), 2, "E_HEADERS_MISSING")  # frozen, but no qc/headers_v1.jsonl yet
    files_part = next((ws.root / cohort_io.METADATA_DIR).glob("gdc_files_dr*.json"))
    files_part.write_bytes(files_part.read_bytes() + b" ")
    expect(ws.run("frame"), 3, "E_METADATA_TAMPERED")

    for code, proc in observed:
        assert code not in (4, 5, 6, 7, 8)
        assert proc.stdout == ""  # a failed command prints nothing on stdout
        assert len(proc.stderr.strip().splitlines()) == 1  # exactly one JSON object


def _assert_no_identifiers(text: str) -> None:
    assert privacy.TCGA_BARCODE.search(text) is None
    assert privacy.GDC_UUID.search(text) is None
    assert ".svs" not in text.lower()


def test_cli_stdout_has_no_barcodes_uuids_filenames(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    with FakeGdc(cohort) as server:
        out = _chain(ws, cohort, server.url)
    for summary in out.values():
        _assert_no_identifiers(json.dumps(summary))
    # the trap-bearing cohort has annotations, long names and file names with barcodes: the frame tables stay clean
    small = Workspace(tmp_path / "small")
    small_cohort = make_cohort(PRESET_SMALL)
    with FakeGdc(small_cohort) as server:
        for proc in (small.freeze(server.url), small.run("frame")):
            assert proc.returncode == 0, proc.stderr
            _assert_no_identifiers(proc.stdout)
            _assert_no_identifiers(proc.stderr)


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_draw_dry_run_writes_nothing_and_prints_both_policies(ws: Workspace, cohort: SyntheticGdc) -> None:
    with FakeGdc(cohort) as server:
        _ok(ws.freeze(server.url))
    ws.write_headers(cohort)
    _ok(ws.run("frame"))
    before = _tree(ws.base)

    dry = _ok(ws.run("draw", "--dry-run"))

    assert _tree(ws.base) == before  # nothing written anywhere, config and sums included
    assert not ws.config_out.exists() and not ws.sums_out.exists()
    assert dry["command"] == "draw" and dry["dry_run"] is True
    assert set(dry["balance"]) == {"pairs", "pairs_20x", "per_site_pairs", "test_reachable"}
    assert set(dry["40x_only"]) == {"pairs", "pairs_20x", "per_site_pairs", "test_reachable"}
    assert dry["auto"]["applied"] == "balance"
    assert dry["auto"]["pairs"] == dry["balance"]["pairs"]
    _assert_no_identifiers(json.dumps(dry))


def test_frame_prints_tables_and_writes_frame_csv(ws: Workspace) -> None:
    small = make_cohort(PRESET_SMALL)
    with FakeGdc(small) as server:
        _ok(ws.freeze(server.url))
    out = _ok(ws.run("frame"))

    assert out["institutions"] and out["annotation_categories"]
    assert out["rows"] == sum(out["counts"]["frame_rows"].values())
    with (ws.manifest_dir / cohort_io.FRAME_NAME).open(newline="", encoding="utf-8") as handle:
        rows = list(csv.reader(handle))
    assert tuple(rows[0]) == selection.FRAME_COLUMNS
    assert len(rows) - 1 == out["rows"]
