"""The real ``SlideRegistry`` over the TCGA-NSCLC cohort layout (Phase 6, plan 06-17, D-34 / D-40, T-06-49).

Everything the downloader and the cohort tools leave below ``data/raw/tcga_nsclc/`` must be invisible to the app
except a finished slide: ``.part`` files, ``.quarantined`` slides, sidecars, CSV / JSON / JSONL / PNG files.  The
registry walks the data directory without following links and lists only ``.svs`` / ``.tif`` / ``.tiff``
(``slide_registry.SUPPORTED_EXTENSIONS``); these tests run it unmodified on a cohort-shaped tmp tree.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.services.slide_registry import SUPPORTED_EXTENSIONS, SlideRegistry
from wsi_ai.datasets import download

from tests.conftest import make_pyramidal_tiff

FILE_ID = "00000001-0000-4000-8000-000000000000"  # SYNTHETIC ids and names only
STRAY_ID = "00000002-0000-4000-8000-000000000000"
SLIDE_NAME = "TCGA-Z0-0001-01Z-00-DX1.00000001-0000-4000-8000-000000000000.svs"


def _cohort_root(data_dir: Path) -> Path:
    return data_dir / "tcga_nsclc"


def _real_slide(data_dir: Path, file_id: str = FILE_ID) -> Path:
    """A verified slide in the final layout: ``slides/<id>/<file_name>`` (a TIFF under an ``.svs`` name) + sidecar."""
    directory = _cohort_root(data_dir) / "slides" / file_id
    directory.mkdir(parents=True)
    path = make_pyramidal_tiff(directory / "slide.tif", base=256, num_levels=2)
    (directory / ".verified.json").write_text(json.dumps({"gdc_file_id": file_id}), encoding="utf-8")
    return path


def _discovered(data_dir: Path) -> list[Path]:
    return sorted(record.abs_path for record in SlideRegistry(data_dir).discover())


def test_part_and_quarantined_files_never_discovered(data_dir: Path) -> None:
    slide = _real_slide(data_dir)
    in_flight = _cohort_root(data_dir) / "slides" / STRAY_ID
    in_flight.mkdir(parents=True)
    (in_flight / (SLIDE_NAME + ".part")).write_bytes(b"half a slide")
    quarantined = _cohort_root(data_dir) / "quarantine" / STRAY_ID
    quarantined.mkdir(parents=True)
    (quarantined / (SLIDE_NAME + ".quarantined")).write_bytes(b"a pruned slide")
    (quarantined / ".verified.json").write_text("{}", encoding="utf-8")
    (quarantined / "quarantine.json").write_text("{}", encoding="utf-8")

    assert _discovered(data_dir) == [slide.resolve()]


def test_cohort_sidecars_csv_png_jsonl_never_discovered(data_dir: Path) -> None:
    slide = _real_slide(data_dir)
    root = _cohort_root(data_dir)
    for relative, content in {
        "manifest/selection_v1.csv": b"patient_id\n",
        "manifest/summary_v1.json": b"{}",
        "manifest/selection_v1.sha256": b"0" * 64,
        "labels/tcga_nsclc_luad_lusc_v1.csv": b"a,b\n",
        "metadata/freeze_v1.json": b"{}",
        "qc/headers_v1.jsonl": b"{}\n",
        "qc/qc_report.csv": b"a\n",
        "qc/contact_sheets/page_001.png": b"\x89PNG",
        "_logs/download.jsonl": b"{}\n",
        "_logs/download_failures.csv": b"gdc_file_id\n",
        "_logs/download_status.json": b"{}",
        "SHA256SUMS.v1": b"",
    }.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    assert _discovered(data_dir) == [slide.resolve()]
    assert SUPPORTED_EXTENSIONS == {".svs", ".tif", ".tiff"}


def test_pruned_slide_is_no_longer_discovered(data_dir: Path) -> None:
    """After ``apply_prune`` a stray slide leaves the registry (once it is rebuilt, as a backend restart does)."""
    kept = _real_slide(data_dir, FILE_ID)
    stray = _real_slide(data_dir, STRAY_ID)
    assert _discovered(data_dir) == sorted([kept.resolve(), stray.resolve()])

    root = _cohort_root(data_dir)
    plan = download.plan_prune(root / "slides", root / "quarantine", {FILE_ID})
    assert [move.gdc_file_id for move in plan.moves] == [STRAY_ID]
    assert download.apply_prune(plan, source_selection_sha256="0" * 64) == [STRAY_ID]

    assert _discovered(data_dir) == [kept.resolve()]
    assert (root / "quarantine" / STRAY_ID / "slide.tif.quarantined").is_file()  # moved and renamed, not deleted
