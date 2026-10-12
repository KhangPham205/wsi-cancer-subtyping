"""The rendered cohort artifacts plug into the existing task loaders and Phase 5 CV unchanged (Phase 6, 06-11).

Everything is the SYNTHETIC GDC of ``gdc_fixtures`` written into a tmp directory tree: nothing here reads or
writes the real cohort, the committed task config or ``data/raw``, and nothing says anything about the real data.
``build_synthetic_cohort`` runs the whole chain (freeze write -> tamper-checked load -> frame -> draw -> render ->
write -> verify) and is reused by the artifact tests in ``test_datasets_selection.py``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from gdc_fixtures import PRESET_DR46_LIKE, CohortSpec, SyntheticGdc, make_cohort
from wsi_ai.datasets import cohort_io, gdc
from wsi_ai.datasets.selection import FrozenMetadata, SelectionResult, build_frame, draw_selection
from wsi_ai.datasets.tcga_nsclc import SelectionConfig
from wsi_ai.tasks.labels import LabeledDataset, load_labeled_dataset
from wsi_ai.tasks.splits import SITE_CV_5X3, make_cv_split
from wsi_ai.tasks.task_config import TaskConfig, load_task_config

RETRIEVED_AT = "2000-01-02T03:04:05Z"


@dataclass(frozen=True)
class SyntheticBuild:
    """One synthetic cohort taken through the whole chain, with every intermediate for the assertions."""

    gdc: SyntheticGdc
    repo: Path
    data_dir: Path
    root: Path
    config_out: Path
    sums_out: Path
    meta: FrozenMetadata
    headers_bytes: bytes
    cfg: SelectionConfig
    result: SelectionResult
    ctx: cohort_io.RenderContext
    outputs: cohort_io.RenderedOutputs

    @property
    def label_csv(self) -> Path:
        return self.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME


def make_repo_skeleton(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A tmp repository skeleton and ``WSI_REPO_ROOT`` pointing at it, so no guard ever sees the real repo."""
    repo = tmp_path / "repo"
    (repo / "src" / "ai" / "wsi_ai").mkdir(parents=True)
    (repo / "experiments").mkdir()
    monkeypatch.setenv("WSI_REPO_ROOT", str(repo))
    return repo


def manifest_bytes(gdc_cohort: SyntheticGdc) -> bytes:
    """The normal-form ``/manifest`` TSV (sorted, trailing newline) the freeze writes."""
    rows = [
        gdc.ManifestRow(r["id"], r["filename"], r["md5"], r["size"], r["state"]) for r in gdc_cohort.manifest_rows
    ]
    return gdc.manifest_tsv_bytes(rows)


def freeze_synthetic(root: Path, cohort: SyntheticGdc, *, force: bool = False) -> dict[str, Any]:
    return cohort_io.write_frozen_metadata(
        root,
        status=cohort.status,
        projects=cohort.projects,
        files=cohort.files,
        cases=cohort.cases,
        annotations=cohort.annotations,
        manifest_tsv=manifest_bytes(cohort),
        gdc_api_url="https://gdc.invalid",
        filters={"files": {"op": "and", "content": []}},
        fields={"files": ["file_id", "file_name"]},
        retrieved_at=RETRIEVED_AT,
        force=force,
    )


def build_synthetic_cohort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    spec: CohortSpec = PRESET_DR46_LIKE,
    *,
    cfg: SelectionConfig | None = None,
    write: bool = True,
    canonical_layout: bool = False,
    qc_failures_bytes: bytes | None = None,
) -> SyntheticBuild:
    """Freeze, load, frame, draw, render (and by default write) a synthetic cohort below *tmp_path*.

    The default layout keeps the data directory, the YAML and the sums in separate tmp directories.  With
    ``canonical_layout`` the logical locations mirror the repository (``<repo>/data/raw``, ``<repo>/experiments/...``)
    for the relative-path rule; such a build can only be rendered, never written (the synthetic guard refuses it).
    """
    repo = make_repo_skeleton(tmp_path, monkeypatch)
    cfg = cfg or SelectionConfig()
    cohort = make_cohort(spec)
    if canonical_layout:
        data_dir = repo / "data" / "raw"
        config_out = repo / cohort_io.CANONICAL_CONFIG_REL
        sums_out = repo / cohort_io.CANONICAL_SUMS_REL
        scratch = tmp_path / "scratch" / "raw"  # the real freeze lives outside the canonical tree
        root = scratch / cohort_io.COHORT_DIR
    else:
        data_dir = tmp_path / "raw"
        config_out = tmp_path / "cfg" / "task.yaml"
        sums_out = tmp_path / "sums" / "SHA256SUMS.v1"
        root = data_dir / cohort_io.COHORT_DIR
    freeze_synthetic(root, cohort)
    headers_bytes = cohort_io.headers_v1_bytes(cohort.headers.values())
    cohort_io.atomic_write_bytes(root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME, headers_bytes)
    meta = cohort_io.load_frozen_metadata(root)
    headers = cohort_io.read_headers_v1(root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME)
    result = draw_selection(build_frame(meta, cfg), headers, cfg)
    ctx = cohort_io.RenderContext(
        data_dir=data_dir,
        config_out=config_out,
        sums_out=sums_out,
        freeze=meta,
        headers_bytes=headers_bytes,
        qc_failures_bytes=qc_failures_bytes,
    )
    outputs = cohort_io.render_outputs(result, ctx)
    if write:
        cohort_io.write_outputs(outputs)
    return SyntheticBuild(
        gdc=cohort,
        repo=repo,
        data_dir=data_dir,
        root=root if not canonical_layout else data_dir / cohort_io.COHORT_DIR,
        config_out=config_out,
        sums_out=sums_out,
        meta=meta,
        headers_bytes=headers_bytes,
        cfg=cfg,
        result=result,
        ctx=ctx,
        outputs=outputs,
    )


def load_built_dataset(build: SyntheticBuild) -> tuple[TaskConfig, LabeledDataset]:
    """The loaders' view of a written build: the YAML through ``load_task_config``, the CSV through ``load_labeled_dataset``."""
    task = load_task_config(build.config_out)
    assert task.dataset_manifest is not None
    return task, load_labeled_dataset(task.dataset_manifest, task, data_dir=build.data_dir)


@pytest.fixture
def built(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SyntheticBuild:
    return build_synthetic_cohort(tmp_path, monkeypatch)


# ------------------------------------------------------------------ tracer
def test_label_csv_loads_with_load_task_config_and_load_labeled_dataset(built: SyntheticBuild) -> None:
    assert cohort_io.verify_outputs(built.outputs) == []
    task = load_task_config(built.config_out)
    assert task.task_name and task.task_id == "tcga_nsclc_luad_lusc"
    assert task.dataset_manifest == built.label_csv.resolve()
    dataset = load_labeled_dataset(task.dataset_manifest, task, data_dir=built.data_dir)
    assert len(dataset.samples) == 150
    assert dataset.class_counts() == {"LUAD": 75, "LUSC": 75}
    assert dataset.warnings == []


def test_label_csv_passes_site_cv_5x3_all_repeats(built: SyntheticBuild) -> None:
    _, dataset = load_built_dataset(built)
    cv = make_cv_split(dataset, SITE_CV_5X3)  # raises CVSplitError on a tolerance violation in any repeat
    assert {fold.repeat for fold in cv.folds} == {0, 1, 2}
    assert len(cv.folds) == 15
