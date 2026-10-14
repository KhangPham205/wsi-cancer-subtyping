"""QC-failure intake and deterministic reserve replacement of the TCGA-NSCLC cohort (Phase 6, 06-15; D-46, D-47).

Every input is the SYNTHETIC GDC of ``gdc_fixtures`` (uuid5 ids, ``TCGA-Z*`` barcodes); nothing is read from the real
cohort and nothing here says anything about it.
"""

from __future__ import annotations

import csv
import dataclasses
import io
import json
import uuid
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from gdc_fixtures import CohortSpec, SiteSpec, make_cohort
from test_datasets_label_csv_loaders import SyntheticBuild, build_synthetic_cohort
from wsi_ai.datasets import cohort_io, replacement
from wsi_ai.datasets import slide_qc, tcga_nsclc
from wsi_ai.datasets.errors import SelectionError, SelectionInvariantError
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
from wsi_ai.tasks.labels import patient_key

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


# --------------------------------------------------------------------------- Task 2: replacement rules
def _balanced(result: SelectionResult) -> None:
    """LUAD == LUSC in every partition, fold, site and (site, magnification) unit."""
    for key in (
        lambda r: r.split,
        lambda r: r.fold,
        lambda r: r.site_id,
        lambda r: (r.site_id, r.unit_mag),
    ):
        groups: dict[Any, Counter[str]] = {}
        for row in result.selected:
            groups.setdefault(key(row), Counter())[row.class_label] += 1
        assert all(n["LUAD"] == n["LUSC"] for n in groups.values())


def test_replacement_inherits_split_and_fold(drawn: SelectionResult) -> None:
    for fold in range(1, 4):  # val is fold 0; train folds 1..: check a row of every dev fold present
        candidates = [r for r in drawn.selected if r.fold == fold and r.class_label == "LUAD"]
        if not candidates:
            continue
        failed = candidates[0]
        result = apply_qc_replacements(drawn, [_failure(failed)])
        taker = next(r for r in result.selected if r.replaces_patient_id == failed.patient_id)
        assert (taker.split, taker.fold) == (failed.split, failed.fold)
        assert taker.unit_mag == failed.unit_mag and taker.site_id == failed.site_id
        (logged,) = result.replacements
        assert (logged.split, logged.fold) == (failed.split, failed.fold)
        _balanced(result)
    val_row = next(r for r in drawn.selected if r.split == "val")
    result = apply_qc_replacements(drawn, [_failure(val_row)])
    taker = next(r for r in result.selected if r.replaces_patient_id == val_row.patient_id)
    assert (taker.split, taker.fold) == ("val", 0)


def test_failed_reserve_skips_to_next(drawn: SelectionResult) -> None:
    failed = _dev_row(drawn, "LUAD")
    first, second = _reserve_of(drawn, failed)[:2]

    result = apply_qc_replacements(drawn, [_failure(failed), _failure(first, "X_QC_MD5", "download")])

    taker = next(r for r in result.selected if r.replaces_patient_id == failed.patient_id)
    assert taker.patient_id == second.patient_id
    status = {r.patient_id: r.status for r in result.reserve}
    assert status[first.patient_id] == "failed" and status[second.patient_id] == "used"
    assert first.patient_id not in {r.patient_id for r in result.selected}
    assert [e.stage for e in result.exclusions if e.gdc_file_id == first.gdc_file_id] == []  # a reserve is not excluded
    assert result.counts["replacements"]["reserve_failed"] == 1
    assert_selection_invariants(result)


def test_reserve_exhausted_X_BALANCE_DROP_keeps_balance(drawn: SelectionResult) -> None:
    failed = _dev_row(drawn, "LUSC")
    selected = _group(drawn, failed)
    spare = _reserve_of(drawn, failed)
    assert len(selected) == 2 and len(spare) == 2
    other = [r for r in _group(drawn, dataclasses.replace(failed, class_label="LUAD"))]
    assert len(other) == 2

    # two selected and the first reserve fail: one reserve is left for two slots
    result = apply_qc_replacements(drawn, [_failure(selected[0]), _failure(selected[1]), _failure(spare[0])])

    unit = [r for r in result.selected if (r.site_id, r.unit_mag) == (failed.site_id, failed.unit_mag)]
    assert Counter(r.class_label for r in unit) == {"LUSC": 1, "LUAD": 1}
    (drop,) = [e for e in result.exclusions if e.stage == "balance"]
    assert drop.reason_code == "X_BALANCE_DROP" and drop.gdc_file_id == other[1].gdc_file_id  # the lowest-ranked LUAD
    assert "short_class=LUSC" in drop.detail
    assert [r.replacement_patient_id for r in result.replacements] == [spare[1].patient_id, ""]
    assert any("X_BALANCE_DROP" in warning for warning in result.warnings)
    assert result.counts["selected"] == {"LUAD": 9, "LUSC": 9}
    assert result.counts["exclusions_by_stage_code"]["balance"] == {"X_BALANCE_DROP": 1}
    _balanced(result)
    assert_selection_invariants(result)


def test_both_classes_short_needs_no_balance_drop(drawn: SelectionResult) -> None:
    luad = _dev_row(drawn, "LUAD")
    lusc = next(r for r in drawn.selected if (r.site_id, r.unit_mag) == (luad.site_id, luad.unit_mag) and r.class_label == "LUSC")
    failures = []
    for row in (luad, lusc):
        failures += [_failure(r) for r in (*_group(drawn, row), _reserve_of(drawn, row)[0])]

    result = apply_qc_replacements(drawn, failures)

    unit = [r for r in result.selected if (r.site_id, r.unit_mag) == (luad.site_id, luad.unit_mag)]
    assert Counter(r.class_label for r in unit) == {"LUAD": 1, "LUSC": 1}
    assert not [e for e in result.exclusions if e.stage == "balance"]
    assert result.counts["selected"] == {"LUAD": 9, "LUSC": 9}
    assert_selection_invariants(result)  # totals below the target are explained by the unreplaced failures


def test_all_candidates_failed_leaves_unit_empty_but_valid(drawn: SelectionResult) -> None:
    luad = _dev_row(drawn, "LUAD")
    luad_pool = [*_group(drawn, luad), *_reserve_of(drawn, luad)]
    result = apply_qc_replacements(drawn, [_failure(r) for r in luad_pool])

    assert not [r for r in result.selected if (r.site_id, r.unit_mag) == (luad.site_id, luad.unit_mag)]
    assert len([e for e in result.exclusions if e.stage == "balance"]) == 2  # both LUSC selected patients dropped
    assert all(e.detail.endswith("short_class=LUAD") for e in result.exclusions if e.stage == "balance")
    assert luad.site_id not in result.per_site
    assert result.counts["sites"]["selected"] == len({r.site_id for r in result.selected})
    _balanced(result)
    assert_selection_invariants(result)


def _render(result: SelectionResult, build: SyntheticBuild, failures: list[FailureRow]) -> dict[Path, bytes]:
    ctx = dataclasses.replace(build.ctx, qc_failures_bytes=replacement.qc_failures_csv_bytes(failures))
    return dict(cohort_io.render_outputs(result, ctx))


def test_replacements_deterministic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, _spec(4, 4, 4, 4, 4), cfg=SelectionConfig(**_SMALL), write=False)
    dev = [r for r in build.result.selected if r.split != "test"]
    failures = [_failure(dev[0]), _failure(dev[7], "X_QC_TISSUE", "prepare"), _failure(dev[3], "X_QC_MANUAL", "manual")]

    forward = apply_qc_replacements(build.result, failures)
    backward = apply_qc_replacements(build.result, list(reversed(failures)) + failures[:1])  # order and duplicates
    again = apply_qc_replacements(build.result, failures)

    first = _render(forward, build, failures)
    assert first == _render(backward, build, list(reversed(failures)))
    assert first == _render(again, build, failures)
    assert forward.selected == backward.selected and forward.replacements == backward.replacements


def test_no_failures_is_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build = build_synthetic_cohort(tmp_path, monkeypatch, _spec(4, 4, 4, 4, 4), cfg=SelectionConfig(**_SMALL), write=False)
    assert apply_qc_replacements(build.result, []) is build.result

    plain = dict(build.outputs)
    with_empty = _render(apply_qc_replacements(build.result, []), build, [])
    replacements_path = build.root / cohort_io.MANIFEST_DIR / cohort_io.REPLACEMENTS_NAME
    assert with_empty[replacements_path] == plain[replacements_path]
    assert plain[replacements_path].decode().splitlines() == [",".join(cohort_io.REPLACEMENT_COLUMNS)]  # header only
    for path in plain:  # an empty failure list differs from the plain draw only by the (hashed) qc input digest
        if path.name not in {cohort_io.SUMMARY_NAME, cohort_io.SELECTION_SHA_NAME, build.config_out.name, build.sums_out.name}:
            assert with_empty[path] == plain[path]


def test_test_site_failure_stays_in_test(drawn: SelectionResult) -> None:
    failed = next(r for r in drawn.selected if r.split == "test" and r.class_label == "LUAD")
    spare = _reserve_of(drawn, failed)

    result = apply_qc_replacements(drawn, [_failure(failed)])

    taker = next(r for r in result.selected if r.replaces_patient_id == failed.patient_id)
    assert taker.patient_id == spare[0].patient_id
    assert (taker.split, taker.fold) == ("test", None)
    assert taker.site_id == failed.site_id
    assert {r.site_id for r in result.selected if r.split == "test"} == {r.site_id for r in drawn.selected if r.split == "test"}
    (logged,) = result.replacements
    assert (logged.split, logged.fold) == ("test", None)
    _balanced(result)


def test_unknown_failure_files_are_ignored_with_a_warning(drawn: SelectionResult) -> None:
    unused = _reserve_of(drawn, _dev_row(drawn))[1]  # an unused reserve is "in play" but not selected
    stranger = FailureRow("00000000-0000-4000-8000-000000000001", "TCGA-Z9-A001", "X_QC_OPEN", "auto")

    result = apply_qc_replacements(drawn, [stranger])

    assert result.selected == drawn.selected and result.replacements == ()
    assert result.counts["replacements"]["failures_ignored"] == 1
    assert any("1 qc failures name no selected or reserve file" in w for w in result.warnings)
    assert unused.status == "unused"


def test_invariants_check_replacement_bookkeeping(drawn: SelectionResult) -> None:
    failed = _dev_row(drawn, "LUSC")
    result = apply_qc_replacements(drawn, [_failure(failed)])
    taker = next(r for r in result.selected if r.replaces_patient_id == failed.patient_id)

    forged = [dataclasses.replace(r, used_for_patient_id="TCGA-Z9-A002") if r.status == "used" else r for r in result.reserve]
    with pytest.raises(SelectionInvariantError, match="another failed patient"):
        assert_selection_invariants(dataclasses.replace(result, reserve=tuple(forged)))
    unused = [dataclasses.replace(r, status="unused", used_for_patient_id="") if r.status == "used" else r for r in result.reserve]
    with pytest.raises(SelectionInvariantError, match="overlap"):  # a taken reserve must say so
        assert_selection_invariants(dataclasses.replace(result, reserve=tuple(unused)))
    stale = dataclasses.replace(taker, origin="draw", replaces_patient_id="")
    mixed = tuple(stale if r.patient_id == taker.patient_id else r for r in result.selected)
    with pytest.raises(SelectionInvariantError, match="lack their used reserve row"):
        assert_selection_invariants(dataclasses.replace(result, selected=mixed))


# --------------------------------------------------------------------------- Task 3: failure intake
def _file_id(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"06-15/{name}"))


def _slide_id(name: str) -> str:
    return "slide_" + uuid.uuid5(uuid.NAMESPACE_URL, f"06-15/slide/{name}").hex[:16]


def _qc_record(name: str, patient: str, status: str = "pass", reason: str | None = None, detail: str | None = None) -> Any:
    values: dict[str, object] = {column: None for column in slide_qc.SLIDES_QC_COLUMNS}
    values.update(
        patient_id=patient,
        slide_id=_slide_id(name),
        gdc_file_id=_file_id(name),
        class_label="LUSC",
        site_id="synthetic_site_01",
        split="train",
        fold=1,
        md5_verified=True,
        qc_status=status,
        qc_reason=reason,
        qc_detail=detail,
    )
    return slide_qc.QcRecord(**values)  # type: ignore[arg-type]


def _download_row(name: str, patient: str, reason: str, error: str = "", detail: str = "") -> dict[str, str]:
    return {"gdc_file_id": _file_id(name), "patient_id": patient, "reason_code": reason, "error_code": error, "detail": detail}


def _merge(**sources: Any) -> list[FailureRow]:
    base: dict[str, Any] = {"qc_history": [], "manual_review": {}, "download_failures": [], "external": []}
    return replacement.merge_failures(**{**base, **sources})


def test_download_and_external_failures_merged() -> None:
    history = [_qc_record("a", "TCGA-Z1-A001", "fail", "X_QC_OPEN", "slide_unreadable"), _qc_record("b", "TCGA-Z1-A002")]
    downloads = [
        _download_row("c", "TCGA-Z1-A003", "X_QC_UNAVAILABLE", "E_NETWORK", "file gone"),
        _download_row("d", "TCGA-Z1-A004", "X_QC_MD5", "E_MD5_MISMATCH"),
    ]
    external = [
        FailureRow(_file_id("e"), "TCGA-Z1-A005", "X_QC_TISSUE", "prepare", "too_few_patches"),
        FailureRow(_file_id("f"), "TCGA-Z1-A006", "X_QC_MANUAL", "manual", "blurred"),
    ]

    rows = _merge(qc_history=history, download_failures=downloads, external=external)

    assert [(r.patient_id, r.reason_code, r.source) for r in rows] == [
        ("TCGA-Z1-A001", "X_QC_OPEN", "auto"),
        ("TCGA-Z1-A003", "X_QC_UNAVAILABLE", "download"),
        ("TCGA-Z1-A004", "X_QC_MD5", "download"),
        ("TCGA-Z1-A005", "X_QC_TISSUE", "prepare"),
        ("TCGA-Z1-A006", "X_QC_MANUAL", "manual"),
    ]
    assert rows == sorted(rows, key=FailureRow.sort_key)
    assert rows[0].detail == "slide_unreadable" and rows[1].detail == "file gone"
    # the canonical bytes round-trip through the reader
    assert replacement.parse_failures_csv(replacement.qc_failures_csv_bytes(rows)) == rows
    assert replacement.qc_failures_csv_bytes(reversed(rows)) == replacement.qc_failures_csv_bytes(rows)


def test_transient_download_failures_not_replacement_triggers() -> None:
    downloads = [
        _download_row("a", "TCGA-Z1-A001", "E_NETWORK", "E_NETWORK", "timeout"),
        _download_row("b", "TCGA-Z1-A002", "", "E_RANGE_UNSUPPORTED"),
        _download_row("c", "TCGA-Z1-A003", "X_QC_MD5", "E_MD5_MISMATCH"),
    ]
    rows = _merge(download_failures=downloads)
    assert [r.patient_id for r in rows] == ["TCGA-Z1-A003"]  # only the X_ reason is a replacement trigger
    assert _merge(download_failures=downloads[:2]) == []


def test_merge_failures_auto_rows_monotonic_from_history() -> None:
    p, q, s = ("TCGA-Z1-A001", "name-p"), ("TCGA-Z1-A002", "name-q"), ("TCGA-Z1-A003", "name-s")
    history = [
        _qc_record(p[1], p[0], "fail", "X_QC_NO_MPP", "no_mpp"),
        _qc_record(q[1], q[0]),
        _qc_record(s[1], s[0]),
        _qc_record(p[1], p[0]),  # a later rerun passed: the failure still stands
    ]
    review = {_slide_id(s[1]): ("fail", "tissue is folded")}

    rows = _merge(qc_history=history, manual_review=review)  # no selection is passed, P is long gone from it

    assert [(r.patient_id, r.reason_code, r.source, r.detail) for r in rows] == [
        (p[0], "X_QC_NO_MPP", "auto", "no_mpp"),
        (s[0], "X_QC_MANUAL", "manual", "tissue is folded"),
    ]
    assert rows[0].gdc_file_id == _file_id(p[1]) and rows[1].gdc_file_id == _file_id(s[1])

    later = [
        *history,
        _qc_record(p[1], p[0], "fail", "X_QC_TISSUE", "below_min_tissue_patches"),  # a second failing record: earliest wins
        _qc_record(q[1], q[0], "fail", "X_QC_OPEN", "slide_unreadable"),
    ]
    extended = _merge(qc_history=later, manual_review=review)
    assert set(rows) <= set(extended)
    assert FailureRow(_file_id(q[1]), q[0], "X_QC_OPEN", "auto", "slide_unreadable") in extended
    assert len(extended) == 3
    assert replacement.qc_failures_csv_bytes(_merge(qc_history=history, manual_review=review)) == replacement.qc_failures_csv_bytes(rows)

    # a manual decision for a slide the history has never seen is skipped, never guessed; pass and empty are no failures
    ghost = {_slide_id("never-seen"): ("fail", "x"), _slide_id(q[1]): ("pass", ""), _slide_id(p[1]): ("", "")}
    assert _merge(qc_history=history, manual_review=ghost) == rows[:1]


def test_prepare_code_mapping_and_not_replaceable_refused() -> None:
    for code, reason in tcga_nsclc.PREPARE_FAILURE_REASONS.items():
        assert replacement.map_prepare_code(code) is reason
    refused = (*sorted(tcga_nsclc.NOT_REPLACEABLE_PREPARE_CODES), "something_new", "")
    assert {"slide_missing", "manifest_error", "cuda_out_of_memory"} <= set(refused)
    for code in refused:
        with pytest.raises(SelectionError) as info:
            replacement.map_prepare_code(code)
        assert info.value.code == "E_NOT_REPLACEABLE"


def test_reason_flag_accepts_only_qc_codes() -> None:
    assert replacement.validate_reason("X_QC_TISSUE") is tcga_nsclc.Reason.X_QC_TISSUE
    for code in ("X_MORPH", "X_BALANCE_DROP", "X_ANNOT", "x_qc_tissue", "foo", ""):
        with pytest.raises(SelectionError) as info:
            replacement.validate_reason(code)
        assert info.value.code == "E_NOT_REPLACEABLE"


def test_add_failure_by_patient_key_resolves_unique_row(drawn: SelectionResult) -> None:
    row = _dev_row(drawn)
    key = patient_key(tcga_nsclc.TASK_ID, row.patient_id)

    assert replacement.resolve_failure_target(drawn.selected, patient_key=key) == row
    assert replacement.resolve_failure_target(drawn.selected, slide_id=row.slide_id) == row
    assert replacement.resolve_failure_target(drawn.selected, gdc_file_id=row.gdc_file_id) == row

    unknown = patient_key(tcga_nsclc.TASK_ID, "TCGA-Z9-Z999")
    with pytest.raises(SelectionError) as info:
        replacement.resolve_failure_target(drawn.selected, patient_key=unknown)
    assert info.value.code == "E_NOT_REPLACEABLE"
    for bad in ({"patient_key": "pat_xyz"}, {"slide_id": "slide_xyz"}, {"gdc_file_id": "../escape"}):
        with pytest.raises(SelectionError) as info:
            replacement.resolve_failure_target(drawn.selected, **bad)
        assert info.value.code == "E_UNSAFE_NAME"
    with pytest.raises(SelectionError) as info:  # a file that is only in the reserve is not a selected row
        replacement.resolve_failure_target(drawn.selected, gdc_file_id=_reserve_of(drawn, row)[0].gdc_file_id)
    assert info.value.code == "E_NOT_REPLACEABLE"
    for none_or_many in ({}, {"patient_key": key, "slide_id": row.slide_id}):
        with pytest.raises(ValueError, match="exactly one"):
            replacement.resolve_failure_target(drawn.selected, **none_or_many)


def test_add_failure_several_matches_is_not_replaceable(drawn: SelectionResult) -> None:
    row = _dev_row(drawn)
    twin = dataclasses.replace(drawn.selected[0], patient_id=row.patient_id, gdc_file_id=_file_id("twin"))
    with pytest.raises(SelectionError) as info:
        replacement.resolve_failure_target((*drawn.selected, twin), patient_key=patient_key(tcga_nsclc.TASK_ID, row.patient_id))
    assert info.value.code == "E_NOT_REPLACEABLE" and "2" in info.value.message


def test_messages_carry_no_identifiers(drawn: SelectionResult) -> None:
    row = _dev_row(drawn)
    failures: list[str] = []
    for call in (
        lambda: replacement.resolve_failure_target(drawn.selected, patient_key=patient_key(tcga_nsclc.TASK_ID, "TCGA-Z9-Z999")),
        lambda: replacement.resolve_failure_target(drawn.selected, gdc_file_id=_file_id("nobody")),
        lambda: replacement.map_prepare_code("cuda_out_of_memory"),
        lambda: replacement.parse_failures_csv(b"gdc_file_id,patient_id,reason_code,source,detail\nnot-a-uuid,TCGA-Z1-A001,X_QC_OPEN,auto,\n"),
    ):
        with pytest.raises((SelectionError, ValueError)) as info:
            call()
        failures.append(str(info.value))
    text = " ".join(failures)
    assert row.patient_id not in text and "TCGA-" not in text and _file_id("nobody") not in text and "not-a-uuid" not in text


def test_append_external_failure_is_append_only(tmp_path: Path) -> None:
    external = tmp_path / "qc" / "external_failures.csv"
    manual = tmp_path / "qc" / "manual_review.csv"
    manual.parent.mkdir(parents=True)
    manual.write_bytes(b"slide_id,page,tile,decision,detail\n")
    first = FailureRow(_file_id("a"), "TCGA-Z1-A001", "X_QC_TISSUE", "prepare", "too_few_patches")
    second = FailureRow(_file_id("b"), "TCGA-Z1-A002", "X_QC_MANUAL", "manual", "pen marks, again")

    replacement.append_external_failure(external, first)
    after_first = external.read_bytes()
    replacement.append_external_failure(external, second)

    text = external.read_text(encoding="utf-8")
    lines = list(csv.reader(io.StringIO(text)))
    assert lines[0] == list(replacement.QC_FAILURES_COLUMNS) and len(lines) == 3  # header once, two rows
    assert text.startswith(after_first.decode())  # earlier bytes are never rewritten
    assert replacement.read_failures_csv(external) == [first, second]
    assert manual.read_bytes() == b"slide_id,page,tile,decision,detail\n"  # human-owned file untouched
    for line in lines[1:]:
        assert not any(cell[:4].isdigit() and "T" in cell and cell.endswith("Z") for cell in line)  # no timestamps

    with pytest.raises(ValueError, match="source"):  # only manual and prepare may be external
        replacement.append_external_failure(external, FailureRow(_file_id("c"), "TCGA-Z1-A003", "X_QC_OPEN", "auto"))
    assert external.read_text(encoding="utf-8") == text


def test_failure_rows_validate_their_fields() -> None:
    good = {"gdc_file_id": _file_id("a"), "patient_id": "TCGA-Z1-A001", "reason_code": "X_QC_OPEN", "source": "auto"}
    FailureRow(**good)
    for field, bad in (
        ("gdc_file_id", "../../etc/passwd"),
        ("patient_id", "pat_0123456789abcdef"),
        ("reason_code", "foo"),
        ("reason_code", "E_NETWORK"),
        ("source", "robot"),
    ):
        with pytest.raises(ValueError):
            FailureRow(**{**good, field: bad})
    assert replacement.read_failures_csv(Path("/nonexistent/qc_failures.csv")) == []
    with pytest.raises(ValueError, match="line 1"):
        replacement.parse_failures_csv(b"a,b\n")
