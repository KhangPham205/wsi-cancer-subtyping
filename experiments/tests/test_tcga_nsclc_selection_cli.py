"""``experiments/datasets/tcga_nsclc/build_selection.py`` end to end against the fake GDC server (plans 06-13, 06-15).

Every test runs the script as a subprocess from a foreign working directory with explicit absolute tmp paths
(``conftest._isolate_wsi_env`` does not set ``WSI_DATA_DIR``).  The cohort is synthetic; nothing touches the real
GDC, the real ``data/raw`` tree or the real task YAML.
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
from gdc_fixtures import PRESET_DR46_LIKE, PRESET_SMALL, SyntheticGdc, make_cohort
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io, replacement, selection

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

    def run_unpathed(
        self, command: str, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        """Run without the shared path flags (they come from the arguments, the environment or the repo defaults)."""
        return subprocess.run(
            [sys.executable, str(SCRIPT), command, *args],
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


# --------------------------------------------------------------------------- Task 3: paths, synthetic guard, ignore rules
def _skeleton(base: Path) -> Path:
    """A tmp repository skeleton that satisfies ``repo_root()``: ``src/ai/wsi_ai`` and ``experiments``."""
    (base / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (base / "experiments").mkdir()
    return base


def test_cli_paths_from_env_or_flag_never_cwd(ws: Workspace, cohort: SyntheticGdc) -> None:
    env = _env(WSI_DATA_DIR=str(ws.data_dir))
    out_flags = ["--config-out", str(ws.config_out), "--sums-out", str(ws.sums_out)]
    with FakeGdc(cohort) as server:
        frozen = _ok(
            ws.run_unpathed("freeze", "--gdc-url", server.url, "--accept-release", "0.0", *out_flags, env=env)
        )
    # no --data-dir: the absolute WSI_DATA_DIR decides, and the cohort root is always <data_dir>/tcga_nsclc
    assert (ws.root / cohort_io.METADATA_DIR / cohort_io.FREEZE_NAME).is_file()
    assert frozen["paths"]["data_dir"] == str(ws.data_dir.resolve())
    assert frozen["paths"]["cohort_root"] == str(ws.root.resolve())
    assert all(Path(p).is_absolute() for p in frozen["paths"].values())
    ws.write_headers(cohort)
    _ok(ws.run_unpathed("frame", *out_flags, env=env))
    _ok(ws.run_unpathed("draw", *out_flags, env=env))
    assert _ok(ws.run_unpathed("verify", *out_flags, env=env))["reproducible"] is True
    assert not list(ws.cwd.iterdir())

    relative_env = ws.run_unpathed("verify", *out_flags, env=_env(WSI_DATA_DIR="raw"))
    assert relative_env.returncode == 2
    payload = _error(relative_env)
    assert payload["error"] == "PathConfigError" and "WSI_DATA_DIR" in payload["message"]

    for flag in ("--data-dir", "--config-out", "--sums-out"):
        args = {"--data-dir": str(ws.data_dir), "--config-out": str(ws.config_out), "--sums-out": str(ws.sums_out)}
        args[flag] = "relative/path"
        proc = ws.run_unpathed("verify", *(item for pair in args.items() for item in pair), env=env)
        assert proc.returncode == 2, flag
        assert _error(proc)["error"] == "PathConfigError"
    assert not list(ws.cwd.iterdir())  # a relative value never creates anything below the CWD


def test_synthetic_freeze_refuses_canonical_data_dir_exit2(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    repo = _skeleton(tmp_path / "repo")
    env = _env(WSI_REPO_ROOT=str(repo))
    canonical_data = repo / "data" / "raw"
    with FakeGdc(cohort) as server:
        refused = ws.run_unpathed(
            "freeze",
            "--gdc-url",
            server.url,
            "--accept-release",
            "0.0",
            "--data-dir",
            str(canonical_data),
            env=env,
        )
        assert refused.returncode == 2
        assert _error(refused)["error"] == "E_SYNTHETIC_GUARD"
        assert not (repo / "data").exists()  # nothing written

        # synthetic metadata in a scratch data directory is fine; the default (canonical) config target is not
        assert ws.run_unpathed(
            "freeze", "--gdc-url", server.url, "--accept-release", "0.0", "--data-dir", str(ws.data_dir), env=env
        ).returncode == 0
    ws.write_headers(cohort)
    refused_draw = ws.run_unpathed("draw", "--data-dir", str(ws.data_dir), env=env)
    assert refused_draw.returncode == 2
    assert _error(refused_draw)["error"] == "E_SYNTHETIC_GUARD"
    assert not ws.manifest_dir.exists()
    assert not (repo / "experiments" / "configs").exists()
    assert not (repo / "experiments" / "datasets").exists()


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_cohort_paths_gitignore_rules() -> None:
    uuid = "0f1e2d3c-4b5a-4968-8778-695a4b3c2d1e"
    ignored = [
        "data/raw/tcga_nsclc/metadata/freeze_v1.json",
        f"data/raw/tcga_nsclc/quarantine/{uuid}/x.svs.quarantined",
        f"data/raw/tcga_nsclc/slides/{uuid}/x.svs.part",
        "data/splits/tcga_nsclc_luad_lusc/cohort_features_v1.json",
        "experiments/runs/phase8_benchmarks/phase8_bench_ids_cmu1.json",
    ]
    tracked = [
        "experiments/configs/tcga_nsclc_luad_lusc.yaml",
        "experiments/datasets/tcga_nsclc/SHA256SUMS.v1",
        "experiments/datasets/tcga_nsclc/build_selection.py",
        "experiments/benchmarks/phase8_multi_encoder_cmu1.json",
        "data/raw/README.txt",
    ]

    def check_ignore(path: str) -> int:
        return subprocess.run(
            ["git", "-C", str(REPO), "check-ignore", "-q", "--no-index", path], capture_output=True, timeout=60
        ).returncode

    assert {path: check_ignore(path) for path in ignored} == dict.fromkeys(ignored, 0)
    assert {path: check_ignore(path) for path in tracked} == dict.fromkeys(tracked, 1)


# --------------------------------------------------------------------------- 06-15: draw --qc-failures and verify
def _selection_rows(ws: Workspace) -> list[dict[str, str]]:
    with (ws.manifest_dir / cohort_io.SELECTION_NAME).open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _csv_table(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _write_failures(ws: Workspace, rows: list[replacement.FailureRow]) -> Path:
    path = ws.root / cohort_io.QC_DIR / cohort_io.QC_FAILURES_NAME
    cohort_io.atomic_write_bytes(path, replacement.qc_failures_csv_bytes(rows))
    return path


def _replaceable_row(rows: list[dict[str, str]]) -> dict[str, str]:
    """A development row of the site with the most selected patients (so its reserve is certainly non-empty)."""
    per_site = {site: sum(1 for r in rows if r["site_id"] == site) for site in {r["site_id"] for r in rows}}
    candidates = [r for r in rows if r["split"] != "test" and r["class_label"] == "LUSC"]
    return max(candidates, key=lambda r: (per_site[r["site_id"]], r["patient_id"]))


def test_draw_with_qc_failures_then_verify_exit0(ws: Workspace, cohort: SyntheticGdc) -> None:
    with FakeGdc(cohort) as server:
        _chain(ws, cohort, server.url)
    plain_label = (ws.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME).read_bytes()
    failed = _replaceable_row(_selection_rows(ws))
    failures_path = _write_failures(
        ws,
        [replacement.FailureRow(failed["gdc_file_id"], failed["patient_id"], "X_QC_OPEN", "auto", "slide_unreadable")],
    )

    drawn = _ok(ws.run("draw", "--qc-failures"))
    verified = _ok(ws.run("verify"))

    assert drawn["qc_failures"] is True and verified["qc_failures"] is True
    assert drawn["cohort_id"] == verified["cohort_id"]
    assert drawn["counts"]["replacements"]["replaced"] == 1
    (logged,) = _csv_table(ws.manifest_dir / cohort_io.REPLACEMENTS_NAME)
    assert logged["failed_patient_id"] == failed["patient_id"] and logged["replacement_patient_id"]
    selected = {r["patient_id"]: r for r in _selection_rows(ws)}
    assert failed["patient_id"] not in selected
    assert selected[logged["replacement_patient_id"]]["origin"] == "reserve_replacement"
    label_bytes = (ws.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME).read_bytes()
    assert label_bytes != plain_label and logged["replacement_patient_id"].encode() in label_bytes
    sums = ws.sums_out.read_text(encoding="utf-8")
    assert any(line.endswith("qc/qc_failures.csv") for line in sums.splitlines())
    summary = json.loads((ws.manifest_dir / cohort_io.SUMMARY_NAME).read_text(encoding="utf-8"))
    assert summary["parameters"]["input_sha256"]["qc/qc_failures.csv"] == cohort_io.sha256_file(failures_path)

    original = failures_path.read_bytes()
    failures_path.write_bytes(original + b"\n")  # any edit changes the recorded digest
    proc = ws.run("verify")
    assert proc.returncode == 3, proc.stderr
    payload = _error(proc)
    assert payload["error"] == "E_NOT_REPRODUCIBLE" and "qc_failures.csv" in payload["message"]
    failures_path.write_bytes(original)
    assert _ok(ws.run("verify"))["reproducible"] is True
    failures_path.unlink()
    assert _error(ws.run("verify"))["error"] == "E_NOT_REPRODUCIBLE"


def test_draw_qc_failures_accepts_only_the_canonical_file(ws: Workspace, cohort: SyntheticGdc, tmp_path: Path) -> None:
    with FakeGdc(cohort) as server:
        _chain(ws, cohort, server.url)
    for value in ("other.csv", "../qc/qc_failures.csv", str(tmp_path / "qc_failures.csv"), "elsewhere/qc/qc_failures.csv"):
        proc = ws.run("draw", f"--qc-failures={value}")
        assert proc.returncode == 2, value
        assert _error(proc)["error"] == "PathConfigError"
    missing = ws.run("draw", "--qc-failures")  # canonical value, but no file yet
    assert missing.returncode == 2
    assert _error(missing)["error"] == "PathConfigError"
    assert _ok(ws.run("verify"))["qc_failures"] is False  # nothing was rewritten by the refused draws

    failed = _replaceable_row(_selection_rows(ws))
    row = replacement.FailureRow(failed["gdc_file_id"], failed["patient_id"], "X_QC_MD5", "download")
    _write_failures(ws, [row])
    absolute = _ok(ws.run("draw", f"--qc-failures={ws.root / cohort_io.QC_DIR / cohort_io.QC_FAILURES_NAME}"))
    assert absolute["qc_failures"] is True

    cohort_io.atomic_write_bytes(ws.root / cohort_io.QC_DIR / cohort_io.QC_FAILURES_NAME, b"not,a,failures,file\n")
    malformed = ws.run("draw", "--qc-failures")
    assert malformed.returncode == 2 and _error(malformed)["error"] == "E_NOT_REPLACEABLE"
