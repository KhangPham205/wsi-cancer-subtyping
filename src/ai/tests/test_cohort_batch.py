"""Tests of the torch-free batch-prepare decisions (Phase 7 plan 07-04, BAS-01, D-05..D-09).

All identifiers are synthetic (``SYNPAT-001``, ``slide_<hex>`` built from a counter); nothing here is a
real TCGA identity and no value is a performance claim.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from fixtures.committed_artifact_shapes import PHASE7_PILOT
from wsi_ai import privacy
from wsi_ai.datasets import cohort_batch as cb

TASK_ID = "tcga_nsclc_luad_lusc"
SHA = "ab" * 32


def _slide_id(n: int) -> str:
    return f"slide_{n:016x}"


def _qc_rows() -> list[dict[str, str]]:
    """2 classes x 12 dev sites x 2 rows, plus test rows and QC failures that must never be picked."""
    rows: list[dict[str, str]] = []
    counter = 0
    for cls in ("LUAD", "LUSC"):
        for site in range(12):
            for rep in range(2):
                counter += 1
                rows.append(
                    {
                        "patient_id": f"SYNPAT-{counter:03d}",
                        "slide_id": _slide_id(counter),
                        "class_label": cls,
                        "site_id": f"S{site:02d}",
                        "split": "train" if rep == 0 else "val",
                        "qc_status": "pass",
                        "mag_class": "40x",
                        "compression": "JPEG",
                        "mpp_x": "0.2525",
                        "est_tissue_patches": "1000",
                    }
                )
        for extra in range(3):
            counter += 1
            rows.append(
                {
                    "patient_id": f"SYNPAT-{counter:03d}",
                    "slide_id": _slide_id(counter),
                    "class_label": cls,
                    "site_id": "S00",
                    "split": "test",
                    "qc_status": "pass",
                    "mag_class": "20x",
                    "compression": "J2K",
                    "mpp_x": "0.5",
                    "est_tissue_patches": "500",
                }
            )
        counter += 1
        rows.append(
            {
                "patient_id": f"SYNPAT-{counter:03d}",
                "slide_id": _slide_id(counter),
                "class_label": cls,
                "site_id": "S01",
                "split": "train",
                "qc_status": "fail",
                "mag_class": "20x",
                "compression": "J2K",
                "mpp_x": "0.5",
                "est_tissue_patches": "10",
            }
        )
    return rows


def _by_id(rows: list[dict[str, str]]) -> dict[str, dict[str, str]]:
    return {r["slide_id"]: r for r in rows}


# --------------------------------------------------------------------------- select_pilot
def test_select_pilot_deterministic_class_balanced_dev_only():
    rows = _qc_rows()
    first = cb.select_pilot(rows, task_id=TASK_ID, n=10, seed=1337)
    again = cb.select_pilot(list(reversed(rows)), task_id=TASK_ID, n=10, seed=1337)
    assert first == again
    assert len(first) == len(set(first)) == 10
    by_id = _by_id(rows)
    picked = [by_id[s] for s in first]
    assert [r["class_label"] for r in picked].count("LUAD") == 5
    assert [r["class_label"] for r in picked].count("LUSC") == 5
    assert all(r["split"] in {"train", "val"} and r["qc_status"] == "pass" for r in picked)
    for cls in ("LUAD", "LUSC"):
        sites = [r["site_id"] for r in picked if r["class_label"] == cls]
        assert len(sites) == len(set(sites)), "at most one slide per site while sites remain"
    assert cb.select_pilot(rows, task_id=TASK_ID, n=10, seed=7) != first


def test_select_pilot_includes_rare_acquisition_kinds():
    rows = _qc_rows()
    for cls, (twenty, j2k) in {"LUAD": (3, 7), "LUSC": (5, 9)}.items():
        dev = [r for r in rows if r["class_label"] == cls and r["split"] in {"train", "val"} and r["qc_status"] == "pass"]
        dev[twenty]["mag_class"] = "20x"
        dev[j2k]["compression"] = "J2K"
    picked = [_by_id(rows)[s] for s in cb.select_pilot(rows, task_id=TASK_ID)]
    for cls in ("LUAD", "LUSC"):
        mine = [r for r in picked if r["class_label"] == cls]
        assert sum(r["mag_class"] == "20x" for r in mine) == 1
        assert sum(r["compression"] == "J2K" for r in mine) == 1
        assert len(mine) == 5


# --------------------------------------------------------------------------- pilot benchmark (tracer)
def _key_tree(obj):
    if isinstance(obj, dict):
        return {k: _key_tree(v) for k, v in obj.items()}
    return None


def _pilot_report(rows: list[dict[str, str]], picked: list[str]) -> dict:
    roles = cb.pilot_roles(picked)
    report_rows = []
    for index, (role, slide_id) in enumerate(roles.items()):
        fixture_row = PHASE7_PILOT["rows"][role]
        report_rows.append(
            {
                "slide_id": slide_id,
                "pilot_role": role,
                "patient_key": "pat_" + f"{index:016x}",
                "status": "ok",
                "extraction_id": "ext_" + f"{index:016x}",
                "feature_id": "feat_" + f"{index:016x}",
                **{k: fixture_row[k] for k in fixture_row if k not in {"role", "mpp", "mag_class", "compression"}},
            }
        )
    return {"schema": cb.PREPARE_REPORT_SCHEMA, "rows": report_rows, "patch_config": dict(PHASE7_PILOT["patch_config"])}


def _benchmark(**overrides):
    rows = _qc_rows()
    picked = cb.select_pilot(rows, task_id=TASK_ID)
    kwargs = {
        "report_sha256": SHA,
        "qc_rows": rows,
        "host": PHASE7_PILOT["host"],
        "gpu_idle_snapshot": PHASE7_PILOT["gpu_idle_snapshot"],
        "software": PHASE7_PILOT["software"],
        "measured_at": "2026-10-11T15:47:55Z",
        "honesty_level": "SYNTHETIC-TESTED",
        "adopted_num_workers": 2,
    }
    kwargs.update(overrides)
    return cb.build_pilot_benchmark(_pilot_report(rows, picked), **kwargs), picked


def test_build_pilot_benchmark_matches_phase7_pilot_shape():
    payload, picked = _benchmark()
    assert _key_tree(payload) == _key_tree(PHASE7_PILOT)
    assert list(payload["rows"]) == [f"pilot_{n:02d}" for n in range(1, 11)]
    for role, row in payload["rows"].items():
        assert set(row) == set(PHASE7_PILOT["rows"][role])
        assert row["role"] == role
    assert payload["sources"] == [privacy.artifact_ref("tcga_nsclc_prepare_resnet_pilot_v1_prepare_report", SHA)]
    assert payload["schema"] == cb.PILOT_BENCHMARK_SCHEMA
    text = repr(payload)
    assert not any(slide_id in text for slide_id in picked)
    assert "pat_" not in text and "ext_" not in text and "feat_" not in text
    # the aggregate is filled from the rows and the projection from the qc estimates
    assert payload["aggregate"]["patches_per_second"]["min"] == min(r["patches_per_second"] for r in payload["rows"].values())
    assert payload["aggregate"]["projected_cohort_hours"] > 0
    assert payload["replaces_estimates"] == list(cb.REPLACED_ESTIMATES)
    cb.assert_public_json(payload)


def test_build_pilot_benchmark_requires_explicit_honesty_level():
    with pytest.raises(ValueError):
        _benchmark(honesty_level="MEASURED")
    with pytest.raises(TypeError):
        rows = _qc_rows()
        cb.build_pilot_benchmark(
            _pilot_report(rows, cb.select_pilot(rows, task_id=TASK_ID)),
            report_sha256=SHA, qc_rows=rows, host={}, gpu_idle_snapshot={}, software={},
            measured_at="2026-10-11T15:47:55Z", adopted_num_workers=2,
        )


def test_assert_public_json_is_assert_committed_json_clean(monkeypatch):
    calls: list[tuple[tuple, dict]] = []
    real = privacy.assert_committed_json_clean

    def spy(*args, **kwargs):
        calls.append((args, kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(privacy, "assert_committed_json_clean", spy)
    cb.assert_public_json({"a": [1, 2, {"b": "LUAD/LUSC"}]})
    assert len(calls) == 1
    args, kwargs = calls[0]
    assert len(args) == 1 and kwargs == {}
    monkeypatch.undo()
    for leak in (
        "TCGA-AB-1234",
        "123e4567-e89b-12d3-a456-426614174000",
        "/home/someone/data/x",
        _slide_id(1),
        "pat_" + "0" * 16,
    ):
        with pytest.raises(privacy.PrivacyLeakError):
            cb.assert_public_json({"rows": {"pilot_01": {"note": leak}}})
    with pytest.raises(privacy.PrivacyLeakError):  # tuples are scanned as the lists they become
        cb.assert_public_json({"rows": (_slide_id(2),)})


def test_pilot_roles_and_registry_order():
    rows = _qc_rows()
    by_id = _by_id(rows)
    picked = cb.select_pilot(rows, task_id=TASK_ID, class_order=["LUSC", "LUAD"])
    roles = cb.pilot_roles(picked)
    assert list(roles) == [f"pilot_{n:02d}" for n in range(1, 11)]
    assert [by_id[roles[f"pilot_{n:02d}"]]["class_label"] for n in range(1, 6)] == ["LUSC"] * 5
    assert [by_id[roles[f"pilot_{n:02d}"]]["class_label"] for n in range(6, 11)] == ["LUAD"] * 5
    default = cb.select_pilot(rows, task_id=TASK_ID)
    assert [by_id[s]["class_label"] for s in default[:5]] == ["LUAD"] * 5


def test_select_pilot_short_class_raises_naming_class_and_count():
    rows = _qc_rows()
    thin = [r for r in rows if r["class_label"] == "LUAD"] + [
        r for r in rows if r["class_label"] == "LUSC" and r["split"] == "train" and r["qc_status"] == "pass"
    ][:3]
    with pytest.raises(ValueError, match=r"class LUSC has 3 eligible dev rows, needs 5"):
        cb.select_pilot(thin, task_id=TASK_ID)


def test_cohort_batch_imports_without_torch():
    code = (
        "import sys, wsi_ai.datasets.cohort_batch;"
        "assert 'torch' not in sys.modules, 'torch imported';"
        "assert 'openslide' not in sys.modules, 'openslide imported'"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
