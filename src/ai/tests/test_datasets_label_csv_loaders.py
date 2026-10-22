"""The rendered cohort artifacts plug into the existing task loaders and Phase 5 CV unchanged (Phase 6, 06-11).

Everything is the SYNTHETIC GDC of ``gdc_fixtures`` written into a tmp directory tree: nothing here reads or
writes the real cohort, the committed task config or ``data/raw``, and nothing says anything about the real data.
``build_synthetic_cohort`` runs the whole chain (freeze write -> tamper-checked load -> frame -> draw -> render ->
write -> verify) and is reused by the artifact tests in ``test_datasets_selection.py``.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from gdc_fixtures import PRESET_DR46_LIKE, CohortSpec, SyntheticGdc, make_cohort
from wsi_ai import privacy
from wsi_ai.datasets import cohort_io, gdc
from wsi_ai.datasets.selection import FrozenMetadata, SelectionResult, build_frame, draw_selection
from wsi_ai.datasets.tcga_nsclc import (
    GDC_CITATION,
    PUBLIC_SUMMARY_KEYS,
    PUBLIC_TEXT_FIELDS,
    TCGA_ACKNOWLEDGEMENT,
    SelectionConfig,
    attribution_text,
    public_dataset_summary,
)
from wsi_ai.tasks.labels import LabeledDataset, load_labeled_dataset
from wsi_ai.tasks.splits import (
    SITE_CV_5X3,
    SplitConfig,
    make_cv_split,
    make_split,
    site_preserved_kfold,
)
from wsi_ai.tasks.task_config import TaskConfig, load_task_config

RETRIEVED_AT = "2000-01-02T03:04:05Z"


@dataclass(frozen=True)
class SyntheticBuild:
    """One synthetic cohort taken through the whole chain, with every intermediate for the assertions."""

    gdc: SyntheticGdc
    repo: Path
    data_dir: Path
    root: Path  # the logical cohort root, <data_dir>/tcga_nsclc
    freeze_root: Path  # where the frozen metadata and headers really live (differs only for canonical_layout)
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


def freeze_synthetic(
    root: Path, cohort: SyntheticGdc, *, force: bool = False, status: dict[str, Any] | None = None
) -> dict[str, Any]:
    return cohort_io.write_frozen_metadata(
        root,
        status=cohort.status if status is None else status,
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
    status: dict[str, Any] | None = None,
) -> SyntheticBuild:
    """Freeze, load, frame, draw, render (and by default write) a synthetic cohort below *tmp_path*.

    The default layout keeps the data directory, the YAML and the sums in separate tmp directories.  With
    ``canonical_layout`` the logical locations mirror the repository (``<repo>/data/raw``, ``<repo>/experiments/...``)
    for the relative-path rule; such a build can only be rendered, never written (the synthetic guard refuses it).
    *status* replaces the synthetic ``/status`` payload (for example to freeze a ``46.0`` release).
    """
    repo = make_repo_skeleton(tmp_path, monkeypatch)
    cfg = cfg or SelectionConfig()
    cohort = make_cohort(spec)
    if canonical_layout:
        data_dir = repo / "data" / "raw"
        config_out = repo / cohort_io.CANONICAL_CONFIG_REL
        sums_out = repo / cohort_io.CANONICAL_SUMS_REL
        freeze_root = tmp_path / "scratch" / "raw" / cohort_io.COHORT_DIR  # never inside the canonical tree
    else:
        data_dir = tmp_path / "raw"
        config_out = tmp_path / "cfg" / "task.yaml"
        sums_out = tmp_path / "sums" / "SHA256SUMS.v1"
        freeze_root = data_dir / cohort_io.COHORT_DIR
    freeze_synthetic(freeze_root, cohort, status=status)
    headers_bytes = cohort_io.headers_v1_bytes(cohort.headers.values())
    cohort_io.atomic_write_bytes(freeze_root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME, headers_bytes)
    meta = cohort_io.load_frozen_metadata(freeze_root)
    headers = cohort_io.read_headers_v1(freeze_root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME)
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
        root=data_dir / cohort_io.COHORT_DIR,
        freeze_root=freeze_root,
        config_out=config_out,
        sums_out=sums_out,
        meta=meta,
        headers_bytes=headers_bytes,
        cfg=cfg,
        result=result,
        ctx=ctx,
        outputs=outputs,
    )


def rerender(build: SyntheticBuild) -> cohort_io.RenderedOutputs:
    """Re-run load -> frame -> draw -> render from the files on disk, as ``draw`` and ``verify`` do (D-22, D-33)."""
    meta = cohort_io.load_frozen_metadata(build.freeze_root)
    headers_path = build.freeze_root / cohort_io.QC_DIR / cohort_io.HEADERS_NAME
    headers = cohort_io.read_headers_v1(headers_path)
    result = draw_selection(build_frame(meta, build.cfg), headers, build.cfg)
    ctx = dataclasses.replace(build.ctx, freeze=meta, headers_bytes=headers_path.read_bytes())
    return cohort_io.render_outputs(result, ctx)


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


def test_predefined_make_split_accepts_builder_output(built: SyntheticBuild) -> None:
    _, dataset = load_built_dataset(built)
    split = make_split(dataset, SplitConfig(strategy="predefined"))
    assert (len(split.train), len(split.val), len(split.test)) == (96, 24, 30)
    sites = {s.slide_id: s.site_id for s in dataset.samples}
    test_sites = {sites[i] for i in split.test}
    assert test_sites and test_sites.isdisjoint({sites[i] for i in (*split.train, *split.val)})  # whole institutions are test


def test_site_preserved_kfold_accepts_fold_column(built: SyntheticBuild) -> None:
    _, dataset = load_built_dataset(built)
    folds = site_preserved_kfold(dataset)
    assert [len(fold.val) for fold in folds] == [24, 24, 24, 24, 24]
    assert {s.fold for s in dataset.samples if s.split == "test"} == {None}


def test_task_yaml_extra_has_provenance_ack_display_names(built: SyntheticBuild) -> None:
    task, _ = load_built_dataset(built)
    assert task.grouping.value == "patient" and task.prediction_unit.value == "slide" and task.label_mapping == {"LUAD": 0, "LUSC": 1}
    extra = task.extra
    assert {"dataset", "label_provenance", "acknowledgement", "attribution", "gdc_citation", "class_display_names"} <= set(extra)
    assert extra["dataset"]["fold_column"] == "fold" and extra["dataset"]["site_column"] == "site_id"
    assert "cv_fold_columns" not in extra["dataset"] and "cv_fold_columns" not in extra
    assert extra["acknowledgement"] == TCGA_ACKNOWLEDGEMENT and extra["gdc_citation"] == GDC_CITATION
    assert extra["class_display_names"]["vi_review"] == "UNVERIFIED"
    assert extra["label_provenance"]["headers_sha256"] == hashlib.sha256(built.headers_bytes).hexdigest()
    task.to_dict()  # every extra value is JSON-safe with string keys, as checkpoints and reports need


def test_public_dataset_summary_passes_privacy_scan(built: SyntheticBuild) -> None:
    task, _ = load_built_dataset(built)
    summary = public_dataset_summary(task)
    assert list(summary) == list(PUBLIC_SUMMARY_KEYS)
    assert privacy.scan_public_payload(summary, url_fields=PUBLIC_TEXT_FIELDS) == []
    assert summary["label_csv_sha256"] == hashlib.sha256(built.label_csv.read_bytes()).hexdigest()
    selection_csv = built.root / cohort_io.MANIFEST_DIR / cohort_io.SELECTION_NAME
    assert summary["selection_manifest_sha256"] == hashlib.sha256(selection_csv.read_bytes()).hexdigest()
    assert summary["acknowledgement"] == TCGA_ACKNOWLEDGEMENT and summary["gdc_citation"] == GDC_CITATION
    assert summary["attribution"] == attribution_text("0.0", "phs000000")
    assert summary["synthetic"] is True and summary["counts"]["patients"] == 150
    assert summary["cohort_id"].startswith("coh_") and summary["label_source"].startswith("SYNTHETIC")


def test_label_csv_extras_land_in_sample_extra(built: SyntheticBuild) -> None:
    _, dataset = load_built_dataset(built)
    sample = dataset.samples[0]
    assert {"mag_class", "compression", "annotation_flags", "gdc_data_release", "selection_version", "tss_code"} <= set(sample.extra)
    assert sample.extra["gdc_data_release"] == "0.0" and sample.site_id and sample.patient_id
    assert len({s.patient_id for s in dataset.samples}) == len(dataset.samples) == 150  # one slide per patient
