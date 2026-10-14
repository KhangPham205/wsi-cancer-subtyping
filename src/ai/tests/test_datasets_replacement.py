"""QC-failure intake and deterministic reserve replacement of the TCGA-NSCLC cohort (Phase 6, 06-15; D-46, D-47).

Every input is the SYNTHETIC GDC of ``gdc_fixtures`` (uuid5 ids, ``TCGA-Z*`` barcodes); nothing is read from the real
cohort and nothing here says anything about it.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from gdc_fixtures import CohortSpec, SiteSpec, make_cohort
from test_datasets_label_csv_loaders import build_synthetic_cohort
from wsi_ai.datasets import cohort_io, replacement
from wsi_ai.datasets.replacement import FailureRow, apply_qc_replacements
from wsi_ai.datasets.selection import (
    FrozenMetadata,
    SelectionResult,
    SelectionRow,
    assert_selection_invariants,
    build_frame,
    draw_selection,
)
from wsi_ai.datasets.tcga_nsclc import SelectionConfig

_TSS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


# --------------------------------------------------------------------------- helpers
def _spec(*sites: int | tuple[int, ...]) -> CohortSpec:
    """Hand-checkable cohort: each entry is ``pairs`` or ``(luad, lusc[, luad_20x, lusc_20x])`` of one site."""
    out = []
    for number, site in enumerate(sites, start=1):
        luad, lusc, *extra = site if isinstance(site, tuple) else (site, site)
        luad20, lusc20 = extra if extra else (0, 0)
        code = "Z" + _TSS[number - 1]
        out.append(SiteSpec(f"Synthetic Site {number:02d}", code, code, luad, lusc, luad20, lusc20))
    return CohortSpec(tuple(out), include_traps=False)


def _meta(gdc: Any) -> FrozenMetadata:
    return FrozenMetadata(
        files=tuple(gdc.files),
        cases=tuple(gdc.cases),
        annotations=tuple(gdc.annotations),
        projects=tuple(gdc.projects),
        status=gdc.status,
        freeze={"data_release": gdc.status["data_release"]},
    )


def _draw(spec: CohortSpec, **cfg_kwargs: Any) -> SelectionResult:
    gdc = make_cohort(spec)
    cfg = SelectionConfig(**cfg_kwargs)
    return draw_selection(build_frame(_meta(gdc), cfg), gdc.headers, cfg)


#: Five sites of four patients per class: 2 selected + 2 reserve per (site, class), cap 2, one test site, 40x only.
_SMALL = {"target_per_class": 10, "per_site_cap": 2, "mag_policy": "40x_only"}


@pytest.fixture(scope="module")
def drawn() -> SelectionResult:
    return _draw(_spec(4, 4, 4, 4, 4), **_SMALL)


def _failure(row: SelectionRow, reason: str = "X_QC_OPEN", source: str = "auto", detail: str = "") -> FailureRow:
    return FailureRow(row.gdc_file_id, row.patient_id, reason, source, detail)


def _group(result: SelectionResult, row: SelectionRow) -> list[SelectionRow]:
    """The selected rows of *row*'s (site, unit magnification, class), best rank first."""
    rows = [r for r in result.selected if (r.site_id, r.unit_mag, r.class_label) == (row.site_id, row.unit_mag, row.class_label)]
    return sorted(rows, key=lambda r: r.draw_rank)


def _reserve_of(result: SelectionResult, row: SelectionRow) -> list[Any]:
    rows = [r for r in result.reserve if (r.site_id, r.unit_mag, r.class_label) == (row.site_id, row.unit_mag, row.class_label)]
    return sorted(rows, key=lambda r: r.reserve_rank)


def _dev_row(result: SelectionResult, cls: str = "LUSC") -> SelectionRow:
    """A selected development patient of class *cls* (the first by patient id)."""
    return next(r for r in result.selected if r.split != "test" and r.class_label == cls)


def _csv_rows(data: bytes) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))


# --------------------------------------------------------------------------- Task 1: the tracer
def test_next_reserve_same_unit_and_class(drawn: SelectionResult) -> None:
    failed = _dev_row(drawn, "LUSC")
    spare = _reserve_of(drawn, failed)

    result = apply_qc_replacements(drawn, [_failure(failed)])

    taker = next(r for r in result.selected if r.replaces_patient_id == failed.patient_id)
    assert taker.patient_id == spare[0].patient_id  # reserve_rank 1 of the same unit and class
    assert taker.origin == "reserve_replacement"
    assert (taker.site_id, taker.unit_mag, taker.class_label) == (failed.site_id, failed.unit_mag, failed.class_label)
    assert failed.patient_id not in {r.patient_id for r in result.selected}
    status = {r.patient_id: (r.status, r.used_for_patient_id) for r in result.reserve}
    assert status[spare[0].patient_id] == ("used", failed.patient_id)
    assert status[spare[1].patient_id] == ("unused", "")
    (logged,) = result.replacements
    assert (logged.failed_patient_id, logged.replacement_patient_id) == (failed.patient_id, taker.patient_id)
    assert (logged.reason_code, logged.source) == ("X_QC_OPEN", "auto")
    (excluded,) = [e for e in result.exclusions if e.stage == "qc"]
    assert (excluded.gdc_file_id, excluded.reason_code) == (failed.gdc_file_id, "X_QC_OPEN")
    assert_selection_invariants(result)


def test_replacement_renders_rows_reserve_status_and_label_csv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, _spec(4, 4, 4, 4, 4), cfg=SelectionConfig(**_SMALL), write=False)
    failed = _dev_row(build.result, "LUAD")
    failures = [_failure(failed, "X_QC_TISSUE")]
    qc_bytes = replacement.qc_failures_csv_bytes(failures)
    result = apply_qc_replacements(build.result, failures)
    ctx = dataclasses.replace(build.ctx, qc_failures_bytes=qc_bytes)

    outputs = cohort_io.render_outputs(result, ctx)
    manifest = build.root / cohort_io.MANIFEST_DIR

    (row,) = _csv_rows(outputs[manifest / cohort_io.REPLACEMENTS_NAME])
    assert tuple(row) == cohort_io.REPLACEMENT_COLUMNS
    assert row["failed_patient_id"] == failed.patient_id and row["failed_gdc_file_id"] == failed.gdc_file_id
    assert (row["reason_code"], row["source"]) == ("X_QC_TISSUE", "auto")
    assert (row["site_id"], row["unit_mag"], row["class_label"]) == (failed.site_id, failed.unit_mag, failed.class_label)
    assert (row["split"], row["fold"]) == (failed.split, str(failed.fold))
    selection_rows = {r["patient_id"]: r for r in _csv_rows(outputs[manifest / cohort_io.SELECTION_NAME])}
    assert failed.patient_id not in selection_rows
    taker = selection_rows[row["replacement_patient_id"]]
    assert (taker["origin"], taker["replaces_patient_id"]) == ("reserve_replacement", failed.patient_id)
    assert (taker["split"], taker["fold"]) == (failed.split, str(failed.fold))
    reserve_rows = {r["patient_id"]: r for r in _csv_rows(outputs[manifest / cohort_io.RESERVE_NAME])}
    assert (reserve_rows[taker["patient_id"]]["status"], reserve_rows[taker["patient_id"]]["used_for_patient_id"]) == (
        "used",
        failed.patient_id,
    )
    labels = {r["patient_id"] for r in _csv_rows(outputs[build.root / cohort_io.LABELS_DIR / cohort_io.LABEL_NAME])}
    assert labels == set(selection_rows)  # the label CSV is the final selection

    qc_sha = cohort_io.sha256_hex(qc_bytes)
    summary = json.loads(outputs[manifest / cohort_io.SUMMARY_NAME])
    assert summary["parameters"]["input_sha256"]["qc/qc_failures.csv"] == qc_sha
    assert Counter(summary["counts"]["selected"].values()) == {10: 2}
    yaml_text = outputs[build.config_out].decode("ascii")
    assert f"qc_failures_sha256: {qc_sha}" in yaml_text
    for sums in (manifest / cohort_io.SELECTION_SHA_NAME, build.sums_out):
        lines = [line for line in outputs[sums].decode("utf-8").splitlines() if line.startswith(qc_sha)]
        assert len(lines) == 1 and lines[0].endswith("qc/qc_failures.csv")
