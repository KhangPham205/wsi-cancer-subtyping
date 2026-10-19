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
from wsi_ai.datasets import cohort_io, tcga_nsclc
from wsi_ai.slide_identity import compute_slide_id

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


_FORBIDDEN_STDOUT_KINDS = {"GDC_UUID", "TCGA_BARCODE"}


def _assert_stdout_clean(proc: subprocess.CompletedProcess[str]) -> None:
    """Stdout is one JSON object: ``wsi_ai.privacy`` finds no GDC UUID and no barcode in it, and no ``.svs`` (WR-04)."""
    assert ".svs" not in proc.stdout.lower()
    if proc.stdout.strip():
        kinds = {finding.kind for finding in privacy.scan_public_payload(json.loads(proc.stdout))}
        assert not kinds & _FORBIDDEN_STDOUT_KINDS, kinds
    assert privacy.GDC_UUID.search(proc.stdout) is None
    assert privacy.GDC_UUID.search(proc.stderr) is None


def _slide_id_of(row: dict[str, str]) -> str:
    return compute_slide_id(tcga_nsclc.slide_ref_for(row["gdc_file_id"], row["file_name"]))


def _ok(proc: subprocess.CompletedProcess[str]) -> dict:
    assert proc.returncode == 0, proc.stderr
    _assert_stdout_clean(proc)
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
    _assert_stdout_clean(first)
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
    _assert_stdout_clean(second)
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


# --------------------------------------------------------------------------- Task 3: flags and the shared exit codes
def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _dirs(root: Path) -> set[str]:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_dir()}


def _assert_clean(text: str) -> None:
    """No TCGA barcode and no slide file name (``.svs``) anywhere in *text* (D-39, D-57)."""
    assert privacy.TCGA_BARCODE.search(text) is None
    assert ".svs" not in text.lower()


def test_fetch_dry_run_and_limit(sel: Selection) -> None:
    sel.cwd.mkdir(exist_ok=True)
    before_files, before_dirs = _tree(sel.base), _dirs(sel.base)
    with FakeGdc(sel.cohort) as server:
        dry = _ok(sel.fetch(server, "--dry-run", "--concurrency", "3"))
        assert server.requests == []  # a dry run sends nothing
    assert dry["dry_run"] is True and dry["selected"] == 150
    assert dry["planned"] == 150 and "planned_ids" not in dry
    assert dry["planned_slide_ids"] == sorted(_slide_id_of(row) for row in sel.selected)
    assert all(slide_id.startswith("slide_") for slide_id in dry["planned_slide_ids"])
    assert not any(file_id in json.dumps(dry) for file_id in sel.ids)  # no GDC file UUID anywhere in stdout
    assert dry["planned_bytes"] == sum(int(row["file_size"]) for row in sel.selected)
    assert dry["counts"] == {"dry_run": 150} and dry["bytes_downloaded"] == 0
    assert not (sel.root / "slides").exists() and not (sel.root / "_logs").exists()  # nothing was created
    assert _tree(sel.base) == before_files and _dirs(sel.base) == before_dirs

    with FakeGdc(sel.cohort) as server:
        limited = _ok(sel.fetch(server, "--limit", "2", "--concurrency", "1"))
        requested = {r.extra["file_id"] for r in _data_requests(server)}
    assert limited["counts"] == {"verified": 2}
    assert requested == set(sel.ids[:2])  # the first two unverified slides, in selection order
    assert sorted(p.name for p in (sel.root / "slides").iterdir()) == sorted(sel.ids[:2])
    assert all(sel.final_of(i).is_file() for i in (0, 1))

    # a dry run now plans only what is still missing; --only narrows the run to the named ids
    with FakeGdc(sel.cohort) as server:
        again = _ok(sel.fetch(server, "--dry-run", "--only", sel.ids[1], sel.ids[5]))
        assert server.requests == []
    assert again["selected"] == 2 and "planned_ids" not in again
    assert again["planned"] == 1 and again["planned_slide_ids"] == [_slide_id_of(sel.row(5))]


def test_status_and_prune_dry_run(sel: Selection) -> None:
    with FakeGdc(sel.cohort) as server:
        _ok(sel.fetch(server, "--limit", "3"))
    stray = "00000099-0000-4000-8000-000000000000"
    stray_dir = sel.slide_dir(stray)
    stray_dir.mkdir(parents=True)
    (stray_dir / "SYNTH-stray.svs").write_bytes(b"not selected")
    (stray_dir / ".verified.json").write_text("{}", encoding="utf-8")
    (sel.root / "slides" / "notes").mkdir()

    status = _ok(sel.run("status"))
    assert status["selected"] == 150 and status["verified"] == 3 and status["missing"] == 147
    assert status["partial"] == 0 and status["failed"] == 0
    assert status["bytes_verified"] == sum(int(sel.row(i)["file_size"]) for i in range(3))
    assert status["bytes_remaining"] == sum(int(row["file_size"]) for row in sel.selected[3:])
    assert set(status) == {
        "selected",
        "verified",
        "partial",
        "missing",
        "failed",
        "bytes_verified",
        "bytes_remaining",
        "mean_mb_s",
        "aggregate_mb_s",
        "eta_h",
    }
    assert json.loads((sel.root / STATUS_NAME).read_text("utf-8")) == status

    before = _tree(sel.base)
    dry = _ok(sel.run("prune"))
    assert dry["dry_run"] is True and dry["planned"] == 1 and dry["moved"] == 0
    assert stray not in json.dumps(dry)  # counts only: a GDC file UUID never reaches stdout (WR-04)
    assert dry["skipped"] == {"not_a_uuid": 1}
    assert _tree(sel.base) == before and not (sel.root / "quarantine").exists()  # a dry run moves nothing

    applied = _ok(sel.run("prune", "--apply"))
    assert applied["dry_run"] is False and applied["planned"] == 1 and applied["moved"] == 1
    assert stray not in json.dumps(applied)
    assert "restart the backend" in applied["note"]
    assert not stray_dir.exists()
    quarantined = sel.root / "quarantine" / stray
    assert (quarantined / "SYNTH-stray.svs.quarantined").read_bytes() == b"not selected"
    assert (quarantined / ".verified.json").is_file()
    record = json.loads((quarantined / "quarantine.json").read_text("utf-8"))
    assert record == {
        "gdc_file_id": stray,
        "reason": "not_in_selection",
        "source_selection_sha256": cohort_io.sha256_file(sel.root / "manifest" / "selection_v1.csv"),
    }
    assert all(sel.final_of(i).is_file() for i in range(3))  # the selected slides stay
    assert (sel.root / "slides" / "notes").is_dir()
    _assert_clean(applied["note"])
    nothing = _ok(sel.run("prune", "--apply"))
    assert nothing["moved"] == 0 and nothing["planned"] == 0  # nothing left to prune


def _seed_part(sel: Selection, index: int, size: int) -> Path:
    part = sel.part_of(index)
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(sel.cohort.file_bytes[sel.row(index)["gdc_file_id"]][:size])
    return part


def test_download_exit_codes_follow_shared_table(sel: Selection, template: Selection, tmp_path: Path) -> None:
    observed: list[subprocess.CompletedProcess[str]] = []

    def expect(proc: subprocess.CompletedProcess[str], code: int, error: str) -> None:
        assert proc.returncode == code, (proc.stdout, proc.stderr)
        assert _error(proc)["error"] == error
        observed.append(proc)

    with FakeGdc(sel.cohort) as server:
        expect(sel.fetch(server, "--free-margin", "1000000000000"), 2, "E_DISK_SPACE")  # nothing fits
        expect(sel.fetch(server, "--concurrency", "5"), 2, "UsageError")
        expect(sel.fetch(server, "--concurrency", "0"), 2, "UsageError")
        expect(sel.fetch(server, "--only", "../../etc"), 2, "E_UNSAFE_NAME")
        expect(sel.fetch(server, "--only", sel.ids[0].upper()), 2, "E_UNSAFE_NAME")
        expect(sel.fetch(server, "--only", "00000099-0000-4000-8000-000000000000"), 2, "PathConfigError")
        assert server.requests == [] and not (sel.root / "slides").exists()  # refused before any request or write

    # metadata drift (a Range answer whose Content-Range total differs) is an integrity failure: exit 3
    _seed_part(sel, 0, 5)
    with FakeGdc(sel.cohort, faults={sel.ids[0]: ["drift_total"]}) as server:
        drift = sel.fetch(server, "--only", sel.ids[0])
    expect(drift, 3, "E_METADATA_DRIFT")
    assert json.loads(drift.stdout)["failed"] == {"E_METADATA_DRIFT": 1}
    assert {row["error_code"] for row in sel.failure_rows()} == {"E_METADATA_DRIFT"}

    # a 404 takes the slide out of the cohort (X_QC_UNAVAILABLE in download_failures.csv): exit 1
    with FakeGdc(sel.cohort, faults={sel.ids[1]: ["404"]}) as server:
        missing = sel.fetch(server, "--only", sel.ids[1], sel.ids[2])
    expect(missing, 1, "X_QC_UNAVAILABLE")
    rows = [row for row in sel.failure_rows() if row["reason_code"] == "X_QC_UNAVAILABLE"]
    assert [row["gdc_file_id"] for row in rows] == [sel.ids[1]]
    assert json.loads(missing.stdout)["counts"] == {"failed": 1, "verified": 1}

    # a canonical data directory refuses synthetic metadata (E_SYNTHETIC_GUARD), for every subcommand
    repo = tmp_path / "repo"
    (repo / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (repo / "experiments").mkdir()
    canonical = repo / "data" / "raw"
    shutil.copytree(template.data_dir, canonical)
    env = _env(WSI_REPO_ROOT=str(repo))
    with FakeGdc(sel.cohort) as server:
        for argv in (("fetch", "--gdc-url", server.url), ("status",), ("prune", "--apply")):
            guarded = _run(SCRIPT, argv[0], "--data-dir", str(canonical), *argv[1:], cwd=sel.cwd, env=env)
            expect(guarded, 2, "E_SYNTHETIC_GUARD")
        assert server.requests == []
    assert not (canonical / ROOT_NAME / "slides").exists() and not (canonical / ROOT_NAME / "_logs").exists()

    for proc in observed:
        assert proc.returncode not in (4, 5, 6, 7, 8)
        assert len(proc.stderr.strip().splitlines()) == 1  # exactly one JSON object on stderr
        _assert_clean(proc.stdout + proc.stderr)


def test_cli_relative_paths_are_refused_and_nothing_is_written(sel: Selection) -> None:
    for argv in (
        ("status", "--data-dir", "raw"),
        ("fetch", "--data-dir", "raw"),
        ("prune", "--data-dir", str(sel.data_dir), "--selection", "manifest/selection_v1.csv"),
    ):
        proc = _run(SCRIPT, *argv, cwd=sel.cwd)
        assert proc.returncode == 2
        assert _error(proc)["error"] == "PathConfigError"
    assert not list(sel.cwd.iterdir())  # a relative value never creates anything below the working directory
    missing = _run(SCRIPT, "status", "--data-dir", str(sel.base / "nowhere"), cwd=sel.cwd)
    assert missing.returncode == 2 and _error(missing)["error"] == "PathConfigError"


def test_download_cli_stdout_and_log_have_no_filenames(sel: Selection) -> None:
    outputs: list[str] = []
    with FakeGdc(sel.cohort, faults={sel.ids[2]: ["404"]}) as server:
        for argv in (("--dry-run",), ("--limit", "5")):
            proc = sel.fetch(server, *argv)
            outputs += [proc.stdout, proc.stderr]
    (sel.slide_dir("00000099-0000-4000-8000-000000000000")).mkdir(parents=True)
    for argv in (("status",), ("prune",), ("prune", "--apply")):
        proc = sel.run(*argv)
        assert proc.returncode == 0, proc.stderr
        outputs += [proc.stdout, proc.stderr]
    for text in outputs:
        _assert_clean(text)
        assert privacy.GDC_UUID.search(text) is None  # CLI output never carries a GDC file UUID (D-57)
    log = (sel.root / LOG_NAME).read_text("utf-8")
    assert log and json.loads(log.splitlines()[0])["event"] == "run_start"
    _assert_clean(log)
    _assert_clean((sel.root / STATUS_NAME).read_text("utf-8"))
    # download_failures.csv deliberately carries patient_id (06-15 reads it); it is a git-ignored data-directory file
    assert "TCGA-" in (sel.root / FAILURES_NAME).read_text("utf-8")
    assert not any(name in (sel.root / FAILURES_NAME).read_text("utf-8") for name in [r["file_name"] for r in sel.selected])
    names = [row["file_name"] for row in sel.selected]
    assert not any(name in log for name in names)
    assert not any(name in "".join(outputs) for name in names)


def test_reverify_flag_rehashes_verified_slides(sel: Selection) -> None:
    target = sel.ids[0]
    with FakeGdc(sel.cohort) as server:
        _ok(sel.fetch(server, "--only", target))
    original = sel.final_of(0).read_bytes()
    tampered = bytes([original[0] ^ 0xFF]) + original[1:]  # same size, so the sidecar still vouches for it
    sel.final_of(0).write_bytes(tampered)

    with FakeGdc(sel.cohort) as server:
        trusted = _ok(sel.fetch(server, "--only", target))
        assert _data_requests(server) == []
    assert trusted["counts"] == {"verified_skip": 1}
    assert sel.final_of(0).read_bytes() == tampered  # a sidecar match is trusted without --reverify

    with FakeGdc(sel.cohort) as server:
        checked = _ok(sel.fetch(server, "--only", target, "--reverify"))
        requests = _data_requests(server)
    assert checked["counts"] == {"verified": 1}
    assert len(requests) == 1 and requests[0].extra["file_id"] == target
    assert sel.final_of(0).read_bytes() == original
    assert any(e["event"] == "md5_mismatch" and e["gdc_file_id"] == target for e in sel.events())

    with FakeGdc(sel.cohort) as server:
        clean = _ok(sel.fetch(server, "--only", target, "--reverify"))
        assert _data_requests(server) == []  # intact bytes are hashed, not downloaded again
    assert clean["counts"] == {"verified_skip": 1}


def test_status_empty_selection(sel: Selection) -> None:
    """DATA-04 empty edge at the CLI: an empty selection reports zeros and fetch has nothing to do."""
    empty = sel.base / "empty_selection.csv"
    header = next(iter(csv.reader((sel.root / "manifest" / "selection_v1.csv").open(newline="", encoding="utf-8"))))
    empty.write_text(",".join(header) + "\n", encoding="utf-8")

    status = _ok(sel.run("status", "--selection", str(empty)))
    assert status == {
        "selected": 0,
        "verified": 0,
        "partial": 0,
        "missing": 0,
        "failed": 0,
        "bytes_verified": 0,
        "bytes_remaining": 0,
        "mean_mb_s": None,
        "aggregate_mb_s": None,
        "eta_h": None,
    }
    with FakeGdc(sel.cohort) as server:
        nothing = _ok(sel.fetch(server, "--selection", str(empty)))
        assert server.requests == []
    assert nothing["selected"] == 0 and nothing["counts"] == {} and nothing["failed"] == {}
