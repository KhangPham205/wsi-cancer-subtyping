"""``experiments/datasets/tcga_nsclc/qc_slides.py`` end to end against the fake GDC server (plan 06-19).

Every test builds a SYNTHETIC cohort with the 06-13 ``build_selection.py`` chain (freeze -> headers -> frame -> draw
``--cohort-size 150 --min-tissue-patches 1``) from ``make_cohort(PRESET_DR46_LIKE)`` -- the smallest 06-04 preset that
the 150|100 draw accepts (``PRESET_SMALL`` raises ``E_FRAME_TOO_SMALL``) -- whose served bytes were swapped *before the
freeze* for two small textured Aperio slides (512 px per side, so each is about 1 MB), chosen by each file's header
``mag_class``.  The real 06-17 ``download.py fetch`` then downloads all 150 selected slides, so every selected slide
is verified on disk and passes QC with ``--min-tissue-patches 1``; no test-only target override exists.  The scripts
run as subprocesses from a foreign working directory with explicit absolute tmp paths (``conftest._isolate_wsi_env``
does not set ``WSI_DATA_DIR``); nothing touches the real GDC or the real ``data/raw`` tree.
"""

from __future__ import annotations

import csv
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest
import wsi_ai
from aperio_fixtures import APERIO_DESC_20X, APERIO_DESC_JPEG_40X, make_generic_tiff
from fake_gdc_server import FakeGdc
from gdc_fixtures import PRESET_DR46_LIKE, SyntheticGdc, make_cohort
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io
from wsi_ai.datasets.selection import FrozenMetadata, build_frame, draw_selection
from wsi_ai.datasets.tcga_nsclc import TASK_ID, SelectionConfig
from wsi_ai.tasks.labels import patient_key

EXPERIMENTS = Path(__file__).resolve().parents[1]
BUILD_SCRIPT = EXPERIMENTS / "datasets" / "tcga_nsclc" / "build_selection.py"
DOWNLOAD_SCRIPT = EXPERIMENTS / "datasets" / "tcga_nsclc" / "download.py"
QC_SCRIPT = EXPERIMENTS / "datasets" / "tcga_nsclc" / "qc_slides.py"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]
ROOT_NAME = cohort_io.COHORT_DIR
MIN_TISSUE = "1"


# --------------------------------------------------------------------------- synthetic slides and cohort
def _textured_tiff(path: Path, description: str, base: int = 512, seed: int = 0) -> None:
    """A two-level textured RGB TIFF with an Aperio first-IFD description (saturated blocks read as tissue)."""
    import tifffile

    rng = np.random.default_rng(seed)
    blocks = rng.integers(0, 256, size=(base // 32, base // 32, 3), dtype=np.uint8)
    arr = np.kron(blocks, np.ones((32, 32, 1), dtype=np.uint8))
    noise = rng.integers(0, 24, size=arr.shape, dtype=np.uint8)
    arr = np.clip(arr.astype(np.int16) + noise, 0, 255).astype(np.uint8)
    with tifffile.TiffWriter(str(path)) as tif:
        tif.write(arr, photometric="rgb", tile=(256, 256), description=description, metadata=None)
        tif.write(
            arr[::2, ::2, :],
            photometric="rgb",
            tile=(256, 256),
            subfiletype=1,
            description="Aperio Image Library v12.0.11 \r\nSYNTHETIC level",
            metadata=None,
        )


@functools.cache
def _slide_bytes() -> dict[str, bytes]:
    """The three served payloads, rendered once per module: 40x and 20x textured slides and a description-less TIFF."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        _textured_tiff(folder / "40x.tif", APERIO_DESC_JPEG_40X)
        _textured_tiff(folder / "20x.tif", APERIO_DESC_20X)
        make_generic_tiff(folder / "generic.tif", base=512)
        return {name: (folder / f"{name}.tif").read_bytes() for name in ("40x", "20x", "generic")}


@functools.cache
def _base_cohort() -> SyntheticGdc:
    return make_cohort(PRESET_DR46_LIKE)


@functools.cache
def served_cohort(generic_ids: tuple[str, ...] = ()) -> SyntheticGdc:
    """``make_cohort(PRESET_DR46_LIKE)`` with every file's served bytes swapped, before any freeze.

    A file whose header ``mag_class`` is ``20x`` serves the 20x slide, every other file the 40x slide, and the files in
    *generic_ids* serve a TIFF without an MPP (QC gives them ``X_QC_NO_MPP``).  ``with_file_bytes`` keeps the md5 and
    size of the frozen metadata in step with the served bytes.
    """
    base = _base_cohort()
    payloads = _slide_bytes()
    mapping = {
        file_id: payloads["20x"] if base.headers[file_id].get("mag_class") == "20x" else payloads["40x"]
        for file_id in base.file_bytes
    }
    for file_id in generic_ids:
        mapping[file_id] = payloads["generic"]
    return base.with_file_bytes(mapping)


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


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@dataclass
class Cohort:
    """A synthetic cohort drawn and downloaded into ``<base>/raw/tcga_nsclc`` and the commands that act on it."""

    base: Path
    cohort: SyntheticGdc
    generic_ids: tuple[str, ...] = ()

    @property
    def data_dir(self) -> Path:
        return self.base / "raw"

    @property
    def root(self) -> Path:
        return self.data_dir / ROOT_NAME

    @property
    def qc_dir(self) -> Path:
        return self.root / cohort_io.QC_DIR

    @property
    def cwd(self) -> Path:
        path = self.base / "elsewhere"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def selection_rows(self) -> list[dict[str, str]]:
        return read_csv(self.root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME)

    def label_rows(self) -> list[dict[str, str]]:
        return read_csv(self.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME)

    def build(self, command: str, *args: str) -> subprocess.CompletedProcess[str]:
        return _run(
            BUILD_SCRIPT,
            command,
            "--data-dir",
            str(self.data_dir),
            "--config-out",
            str(self.base / "cfg" / "task.yaml"),
            "--sums-out",
            str(self.base / "sums" / "SHA256SUMS.v1"),
            *args,
            cwd=self.cwd,
        )

    def draw(self, *args: str) -> subprocess.CompletedProcess[str]:
        return self.build("draw", "--cohort-size", "150", "--min-tissue-patches", MIN_TISSUE, *args)

    def fetch(self, *args: str) -> subprocess.CompletedProcess[str]:
        with FakeGdc(self.cohort) as server:
            return _run(
                DOWNLOAD_SCRIPT,
                "fetch",
                "--data-dir",
                str(self.data_dir),
                "--gdc-url",
                server.url,
                *args,
                cwd=self.cwd,
            )

    def qc(self, command: str, *args: str) -> subprocess.CompletedProcess[str]:
        return _run(QC_SCRIPT, command, "--data-dir", str(self.data_dir), *args, cwd=self.cwd)


def downloaded_cohort(tmp_path: Path, *, generic_ids: tuple[str, ...] = ()) -> Cohort:
    """The only fixture route: the 06-13 chain with ``--cohort-size 150`` and the 06-17 fetch of all 150 slides.

    Every file in *generic_ids* is served as a description-less TIFF.  Returns the cohort handle; nothing has been QC'd.
    """
    cohort = Cohort(Path(tmp_path), served_cohort(tuple(generic_ids)), tuple(generic_ids))
    cwd = cohort.cwd
    with FakeGdc(cohort.cohort) as server:
        proc = cohort.build("freeze", "--gdc-url", server.url, "--accept-release", "0.0")
    assert proc.returncode == 0, proc.stderr
    cohort_io.atomic_write_bytes(
        cohort.qc_dir / cohort_io.HEADERS_NAME, cohort_io.headers_v1_bytes(cohort.cohort.headers.values())
    )
    for step in (cohort.build("frame"), cohort.draw()):
        assert step.returncode == 0, step.stderr
    assert len(cohort.selection_rows()) == 150
    fetched = cohort.fetch()
    assert fetched.returncode == 0, fetched.stderr
    assert cwd.is_dir()
    return cohort


def _link_slides_copy(source: str, destination: str) -> None:
    """``copytree`` copy function: slides are immutable in every test, so they are hard-linked; everything else is copied."""
    if f"{os.sep}slides{os.sep}" in source:
        try:
            os.link(source, destination)
            return
        except OSError:
            pass
    shutil.copy2(source, destination)


def clone(template: Cohort, tmp_path: Path) -> Cohort:
    """A private copy of a downloaded cohort for one test (hard-linked slides, copied manifests and logs)."""
    base = Path(tmp_path) / "cohort"
    shutil.copytree(template.base, base, copy_function=_link_slides_copy)
    return Cohort(base, template.cohort, template.generic_ids)


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Cohort:
    """The all-pass downloaded cohort, built once per module."""
    return downloaded_cohort(tmp_path_factory.mktemp("template"))


@pytest.fixture
def cohort(template: Cohort, tmp_path: Path) -> Cohort:
    return clone(template, tmp_path)


def _ok(proc: subprocess.CompletedProcess[str]) -> dict:
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def _out(proc: subprocess.CompletedProcess[str]) -> dict:
    """The stdout JSON of a command whatever its exit code."""
    return json.loads(proc.stdout)


def fill_decisions(path: Path, decision: str = "pass") -> None:
    """Act as the human reviewer: set every empty decision of ``manual_review.csv``."""
    rows = read_csv(path)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slide_id", "page", "tile", "decision", "detail"], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            row["decision"] = row["decision"] or decision
            writer.writerow(row)


# --------------------------------------------------------------------------- Task 1: the tracer
def test_qc_cli_all_pass_finalize_complete(cohort: Cohort) -> None:
    qc = cohort.qc_dir
    run = _ok(cohort.qc("run", "--contact-sheet"))
    assert run["command"] == "run"
    assert (run["selected"], run["pending"], run["qc_new"]) == (150, 0, 150)
    assert run["qc_status"] == {"pass": 150}

    rows = read_csv(qc / "slides_qc.csv")
    assert len(rows) == 150 and {row["qc_status"] for row in rows} == {"pass"}
    assert sorted(row["slide_id"] for row in rows) == sorted(row["slide_id"] for row in cohort.label_rows())
    assert [row["patient_id"] for row in rows] == sorted(row["patient_id"] for row in rows)
    for page in range(1, 6):
        assert (qc / f"contact_sheet_p{page:02d}.png").is_file()
    assert not (qc / "contact_sheet_p06.png").exists()
    index = read_csv(qc / "contact_sheet_index.csv")
    assert len(index) == 150
    assert (qc / "manual_review.csv").is_file()
    for name in ("qc_records.jsonl", "qc_run_v1.json", "confounders_v1.json", "confounders_v1.md"):
        assert (qc / name).is_file(), name
    assert len((qc / "qc_records.jsonl").read_text("utf-8").splitlines()) == 150

    # decisions still empty: nothing is reviewed
    blank = cohort.qc("finalize")
    assert blank.returncode == 1, blank.stderr
    final = _out(blank)
    assert (final["status"], final["unreviewed"], final["qc_pass"], final["selected"]) == ("incomplete", 150, 150, 150)

    fill_decisions(qc / "manual_review.csv")
    done = _ok(cohort.qc("finalize"))
    assert done["status"] == "complete" and done["unreviewed"] == 0 and done["pending_replacements"] == 0
    written = json.loads((qc / "qc_final_v1.json").read_text("utf-8"))
    assert written["status"] == "complete" and written["selected"] == 150 and written["qc_pass"] == 150

    # a missing index makes every selected slide unreviewed; the count never comes from the index alone
    moved = qc / "contact_sheet_index.csv.aside"
    (qc / "contact_sheet_index.csv").rename(moved)
    no_index = cohort.qc("finalize")
    assert no_index.returncode == 1, no_index.stderr
    assert _out(no_index)["unreviewed"] == 150 and _out(no_index)["status"] == "incomplete"
    moved.rename(qc / "contact_sheet_index.csv")
    assert _ok(cohort.qc("finalize"))["status"] == "complete"


def test_draw_min_tissue_patches_enters_the_recorded_configuration(cohort: Cohort) -> None:
    summary_path = cohort.root / cohort_io.MANIFEST_DIR / cohort_io.SUMMARY_NAME
    recorded = json.loads(summary_path.read_text("utf-8"))["parameters"]["config"]
    assert recorded["min_tissue_patches"] == 1

    refused = cohort.build("draw", "--cohort-size", "150", "--min-tissue-patches", "0")
    assert refused.returncode == 2
    assert json.loads(summary_path.read_text("utf-8"))["parameters"]["config"]["min_tissue_patches"] == 1

    # real runs keep the default; the value is part of the configuration (and so of its fingerprint)
    default = cohort.build("draw", "--cohort-size", "150")
    assert default.returncode == 0, default.stderr
    config = json.loads(summary_path.read_text("utf-8"))["parameters"]["config"]
    assert config["min_tissue_patches"] == 50
    assert _ok(cohort.build("verify"))["reproducible"] is True


# --------------------------------------------------------------------------- Task 2: the D-48 loop
def failure_rows(cohort: Cohort) -> list[dict[str, str]]:
    path = cohort.qc_dir / "qc_failures.csv"
    return read_csv(path) if path.exists() else []


def row_set(rows: list[dict[str, str]]) -> set[tuple[str, ...]]:
    return {tuple(sorted(row.items())) for row in rows}


def recorded_failures_digest(cohort: Cohort) -> str | None:
    summary = json.loads((cohort.root / cohort_io.MANIFEST_DIR / cohort_io.SUMMARY_NAME).read_text("utf-8"))
    return summary["parameters"]["input_sha256"].get("qc/qc_failures.csv")


def first_selected_file_id() -> str:
    """The first selected patient's file of an in-process draw over the same cohort and configuration, before any freeze."""
    base = _base_cohort()
    meta = FrozenMetadata(
        files=tuple(base.files),
        cases=tuple(base.cases),
        annotations=tuple(base.annotations),
        projects=tuple(base.projects),
        status=base.status,
        freeze={"data_release": base.status["data_release"]},
    )
    cfg = SelectionConfig.for_cohort_size(
        150, mag_policy="auto", exclude_metastasis_mimic=True, min_tissue_patches=int(MIN_TISSUE)
    )
    result = draw_selection(build_frame(meta, cfg), base.headers, cfg)
    return min(result.selected, key=lambda row: row.patient_id).gdc_file_id


def test_qc_replacement_loop_end_to_end(tmp_path: Path) -> None:
    victim_file = first_selected_file_id()
    cohort = downloaded_cohort(tmp_path, generic_ids=(victim_file,))
    selected = cohort.selection_rows()
    assert selected[0]["gdc_file_id"] == victim_file  # the CLI draw selected the same first patient P
    victim = selected[0]["patient_id"]
    qc = cohort.qc_dir
    log = qc / "qc_records.jsonl"

    # P has no MPP: one automatic failure, and the 149 other slides pass
    first = _ok(cohort.qc("run", "--contact-sheet"))
    assert first["qc_status"] == {"fail": 1, "pass": 149}
    assert first["failures_by_reason"] == {"X_QC_NO_MPP": 1}
    failures = failure_rows(cohort)
    assert [(r["gdc_file_id"], r["patient_id"], r["reason_code"], r["source"]) for r in failures] == [
        (victim_file, victim, "X_QC_NO_MPP", "auto")
    ]
    fill_decisions(qc / "manual_review.csv")
    blocked = cohort.qc("finalize")
    assert blocked.returncode == 1, blocked.stderr
    assert _out(blocked)["status"] == "incomplete" and _out(blocked)["qc_pass"] == 149

    # draw --qc-failures replaces P from the reserve
    consumed = (qc / "qc_failures.csv").read_bytes()
    redraw = cohort.draw("--qc-failures")
    assert redraw.returncode == 0, redraw.stderr
    replacements = read_csv(cohort.root / cohort_io.MANIFEST_DIR / cohort_io.REPLACEMENTS_NAME)
    assert len(replacements) == 1 and replacements[0]["failed_patient_id"] == victim
    replacement_file = replacements[0]["replacement_gdc_file_id"]
    assert replacement_file and replacement_file != victim_file
    after_draw = cohort.selection_rows()
    assert victim not in {row["patient_id"] for row in after_draw}
    assert {row["gdc_file_id"] for row in after_draw} - set(selected_ids := {r["gdc_file_id"] for r in selected}) == {
        replacement_file
    }
    assert len(after_draw) == 150 and len(selected_ids) == 150
    assert recorded_failures_digest(cohort) == cohort_io.sha256_hex(consumed)

    # fetch downloads only the replacement
    fetched = _ok(cohort.fetch())
    assert fetched["counts"].get("verified") == 1 and sum(fetched["counts"].values()) == 150
    assert fetched["bytes_downloaded"] > 0

    # run --only-new QCs only the replacement; the failures file keeps P's row and its bytes
    before_rows = row_set(failure_rows(cohort))
    log_lines = len(log.read_text("utf-8").splitlines())
    second = _ok(cohort.qc("run", "--only-new"))
    assert (second["qc_new"], second["qc_reused"], second["pending"]) == (1, 149, 0)
    assert len(log.read_text("utf-8").splitlines()) == log_lines + 1
    assert before_rows <= row_set(failure_rows(cohort))
    assert (qc / "qc_failures.csv").read_bytes() == consumed
    assert cohort_io.sha256_hex((qc / "qc_failures.csv").read_bytes()) == recorded_failures_digest(cohort)
    stale = cohort.qc("finalize")
    assert stale.returncode == 1, stale.stderr
    assert _out(stale)["unreviewed"] == 1 and _out(stale)["status"] == "incomplete"  # R is not on the stale sheets

    # run --only-new --contact-sheet adds no QC record, shows R and lists it as missing from the review file
    third = _ok(cohort.qc("run", "--only-new", "--contact-sheet"))
    assert third["qc_new"] == 0 and len(log.read_text("utf-8").splitlines()) == log_lines + 1
    assert third["contact_sheet"]["review_missing"] == 1
    new_slide = next(row["slide_id"] for row in cohort.label_rows() if row["gdc_file_id"] == replacement_file)
    missing = read_csv(qc / "manual_review_missing.csv")
    assert [row["slide_id"] for row in missing] == [new_slide]
    assert missing[0]["decision"] == ""
    assert {row["slide_id"] for row in read_csv(qc / "contact_sheet_index.csv")} == {
        row["slide_id"] for row in cohort.label_rows()
    }
    with (qc / "manual_review.csv").open("a", newline="", encoding="utf-8") as handle:
        csv.writer(handle, lineterminator="\n").writerow([new_slide, missing[0]["page"], missing[0]["tile"], "pass", ""])
    assert before_rows <= row_set(failure_rows(cohort))
    done = _ok(cohort.qc("finalize"))
    assert done["status"] == "complete" and done["unreviewed"] == 0 and done["pending_replacements"] == 0
    assert done["qc_pass"] == 150

    # the cohort verifies, and a second draw --qc-failures does not reinstate P
    assert _ok(cohort.build("verify"))["reproducible"] is True
    selection_path = cohort.root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME
    label_path = cohort.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME
    frozen = (selection_path.read_bytes(), label_path.read_bytes())
    again = cohort.draw("--qc-failures")
    assert again.returncode == 0, again.stderr
    assert (selection_path.read_bytes(), label_path.read_bytes()) == frozen
    assert victim not in {row["patient_id"] for row in cohort.selection_rows()}
    assert _ok(cohort.build("verify"))["reproducible"] is True


def test_manual_fail_flows_into_qc_failures(cohort: Cohort) -> None:
    qc = cohort.qc_dir
    _ok(cohort.qc("run", "--contact-sheet"))
    review = read_csv(qc / "manual_review.csv")
    flagged = review[0]["slide_id"]
    fill_decisions(qc / "manual_review.csv")
    rows = read_csv(qc / "manual_review.csv")
    with (qc / "manual_review.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["slide_id", "page", "tile", "decision", "detail"], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            if row["slide_id"] == flagged:
                row["decision"], row["detail"] = "fail", "out of focus"
            writer.writerow(row)
    label = next(row for row in cohort.label_rows() if row["slide_id"] == flagged)

    run = _ok(cohort.qc("run", "--only-new"))
    assert run["qc_status"] == {"fail": 1, "pass": 149} and run["failures_by_reason"] == {"X_QC_MANUAL": 1}
    qc_rows = {row["slide_id"]: row for row in read_csv(qc / "slides_qc.csv")}
    assert qc_rows[flagged]["qc_status"] == "fail" and qc_rows[flagged]["qc_reason"] == "X_QC_MANUAL"
    failures = failure_rows(cohort)
    assert [(r["gdc_file_id"], r["patient_id"], r["reason_code"], r["source"], r["detail"]) for r in failures] == [
        (label["gdc_file_id"], label["patient_id"], "X_QC_MANUAL", "manual", "out of focus")
    ]
    assert _out(cohort.qc("finalize"))["status"] == "incomplete"

    consumed = (qc / "qc_failures.csv").read_bytes()
    assert cohort.draw("--qc-failures").returncode == 0
    replaced = read_csv(cohort.root / cohort_io.MANIFEST_DIR / cohort_io.REPLACEMENTS_NAME)
    assert [(r["failed_patient_id"], r["reason_code"], r["source"]) for r in replaced] == [
        (label["patient_id"], "X_QC_MANUAL", "manual")
    ]
    assert label["patient_id"] not in {row["patient_id"] for row in cohort.selection_rows()}
    _ok(cohort.fetch())

    again = _ok(cohort.qc("run", "--only-new"))
    assert again["qc_new"] == 1
    assert (qc / "qc_failures.csv").read_bytes() == consumed  # the manual row survives its patient leaving the selection
    assert [r["source"] for r in failure_rows(cohort)] == ["manual"]


# --------------------------------------------------------------------------- Task 3: add-failure, resume, exit codes
def _error(proc: subprocess.CompletedProcess[str]) -> dict:
    """The one JSON object on stderr of a failed command."""
    assert proc.returncode != 0
    payload = json.loads(proc.stderr)
    assert set(payload) == {"error", "message"}
    return payload


def external_rows(cohort: Cohort) -> list[dict[str, str]]:
    path = cohort.qc_dir / "external_failures.csv"
    return read_csv(path) if path.exists() else []


def test_add_failure_cli_paths(cohort: Cohort) -> None:
    qc = cohort.qc_dir
    _ok(cohort.qc("run", "--contact-sheet"))
    review_bytes = (qc / "manual_review.csv").read_bytes()
    target = cohort.selection_rows()[3]
    key = patient_key(TASK_ID, target["patient_id"])
    slide_id = next(row["slide_id"] for row in cohort.label_rows() if row["gdc_file_id"] == target["gdc_file_id"])
    unknown_slide = "slide_" + "0" * 16
    assert unknown_slide not in {row["slide_id"] for row in cohort.label_rows()}

    # a Phase 7 report by patient key: one X_QC_TISSUE row, nothing else touched
    ok = cohort.qc(
        "add-failure", "--patient-key", key, "--prepare-code", "too_few_patches", "--source", "prepare", "--detail", "0 patches"
    )
    summary = _ok(ok)
    assert (summary["command"], summary["patient_key"], summary["slide_id"]) == ("add-failure", key, slide_id)
    assert summary["reason_code"] == "X_QC_TISSUE" and summary["source"] == "prepare"
    assert [(r["gdc_file_id"], r["patient_id"], r["reason_code"], r["source"], r["detail"]) for r in external_rows(cohort)] == [
        (target["gdc_file_id"], target["patient_id"], "X_QC_TISSUE", "prepare", "0 patches")
    ]

    refusals = [
        ("--slide-id", unknown_slide, "--reason", "X_QC_OPEN", "E_NOT_REPLACEABLE"),
        ("--patient-key", "pat_" + "0" * 16, "--reason", "X_QC_OPEN", "E_NOT_REPLACEABLE"),
        ("--gdc-file-id", "../../etc", "--reason", "X_QC_OPEN", "E_UNSAFE_NAME"),
        ("--slide-id", "slide_xyz", "--reason", "X_QC_OPEN", "E_UNSAFE_NAME"),
        ("--patient-key", "TCGA-AB-1234", "--reason", "X_QC_OPEN", "E_UNSAFE_NAME"),
        ("--slide-id", slide_id, "--prepare-code", "cuda_out_of_memory", "E_NOT_REPLACEABLE"),
        ("--slide-id", slide_id, "--prepare-code", "slide_missing", "E_NOT_REPLACEABLE"),
        ("--slide-id", slide_id, "--prepare-code", "no_such_code", "E_NOT_REPLACEABLE"),
        ("--slide-id", slide_id, "--reason", "X_ANNOT", "E_NOT_REPLACEABLE"),
        ("--slide-id", slide_id, "--reason", "not_a_reason", "E_NOT_REPLACEABLE"),
    ]
    for flag, value, reason_flag, reason, code in refusals:
        refused = cohort.qc("add-failure", flag, value, reason_flag, reason, "--source", "manual")
        assert refused.returncode == 2, (value, reason, refused.stderr)
        assert _error(refused)["error"] == code, (value, reason)
        assert refused.stdout == ""
    # one identifier and one reason only (argparse usage errors are exit 2 as well)
    both = cohort.qc("add-failure", "--slide-id", slide_id, "--patient-key", key, "--reason", "X_QC_OPEN", "--source", "manual")
    assert both.returncode == 2 and _error(both)["error"] == "UsageError"
    neither = cohort.qc("add-failure", "--slide-id", slide_id, "--source", "manual")
    assert neither.returncode == 2

    assert len(external_rows(cohort)) == 1  # every refusal wrote nothing
    assert (qc / "manual_review.csv").read_bytes() == review_bytes

    # a manual report by slide id and by file id; the next run merges all of them into qc_failures.csv
    by_slide = cohort.selection_rows()[4]
    _ok(cohort.qc("add-failure", "--gdc-file-id", by_slide["gdc_file_id"], "--reason", "X_QC_OPEN", "--source", "manual"))
    assert [r["source"] for r in external_rows(cohort)] == ["prepare", "manual"]
    merged = _ok(cohort.qc("run", "--only-new"))
    assert merged["failures_reported"]["by_source"] == {"manual": 1, "prepare": 1}
    assert {(r["reason_code"], r["source"]) for r in failure_rows(cohort)} == {("X_QC_TISSUE", "prepare"), ("X_QC_OPEN", "manual")}
    blocked = cohort.qc("finalize")
    assert blocked.returncode == 1 and _out(blocked)["qc_pass"] == 148  # reported failures are not QC-passed
    assert (qc / "manual_review.csv").read_bytes() == review_bytes


def test_qc_cli_exit_codes_and_stdout(cohort: Cohort) -> None:
    qc = cohort.qc_dir
    victim = cohort.selection_rows()[0]
    slide_file = cohort.root / "slides" / victim["gdc_file_id"] / victim["file_name"]
    slide_file.unlink()  # one selected slide is not on disk

    results = [
        cohort.qc("run", "--contact-sheet"),
        cohort.qc("finalize"),
    ]
    run, finalize = results
    assert run.returncode == 1 and _out(run)["pending"] == 1 and _out(run)["qc_status"] == {"pass": 149}
    assert finalize.returncode == 1 and _out(finalize)["verified"] == 149 and _out(finalize)["status"] == "incomplete"
    assert len(read_csv(qc / "slides_qc.csv")) == 149

    key = patient_key(TASK_ID, cohort.selection_rows()[1]["patient_id"])
    noisy = "line one\nline two\r\nline three" + "x" * 700
    added = cohort.qc("add-failure", "--patient-key", key, "--reason", "X_QC_OPEN", "--source", "manual", "--detail", noisy)
    results.append(added)
    _ok(added)
    (row,) = external_rows(cohort)
    assert "\n" not in row["detail"] and "\r" not in row["detail"] and len(row["detail"]) == 500
    assert row["detail"].startswith("line one line two line three")

    # the slide comes back and the missing one is downloaded again: the cohort QCs completely
    refetch = cohort.fetch()
    assert refetch.returncode == 0, refetch.stderr
    results.append(cohort.qc("run", "--only-new"))
    assert results[-1].returncode == 0 and _out(results[-1])["pending"] == 0

    results += [
        cohort.qc("add-failure", "--slide-id", "slide_" + "0" * 16, "--reason", "X_QC_OPEN", "--source", "manual"),
        cohort.qc("run", "--workers", "0"),
        cohort.qc("bogus"),
        cohort.qc("run", "--data-dir", "relative/dir"),
    ]
    assert [proc.returncode for proc in results[-3:]] == [2, 2, 2]
    for proc in results:
        assert proc.returncode not in (4, 5, 6, 7, 8)
        assert privacy.TCGA_BARCODE.search(proc.stdout) is None, proc.stdout
        assert privacy.TCGA_BARCODE.search(proc.stderr) is None, proc.stderr
        assert ".svs" not in proc.stdout and ".svs" not in proc.stderr
        assert privacy.GDC_UUID.search(proc.stdout) is None
    # slide ids and patient keys are the only per-slide identifiers a command may print
    assert _out(added)["patient_key"] == key
