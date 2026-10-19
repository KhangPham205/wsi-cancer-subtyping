"""Phase 10 (10-30, D-53, R-43): ``record_frame_time.py`` turns the Playwright spec output into the committed JSON.

Nothing here is a measurement: the input is a small hand-made document with the shape ``heatmap-perf.spec.ts`` writes. The
script must add the schema and a filtered hardware block, keep the role label only, and refuse to write when the payload
holds an internal id, a file name or a data path. Every output lands in a tmp dir; no identifier appears in a message.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from wsi_ai.privacy import scan_public_payload

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "benchmarks" / "record_frame_time.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("record_frame_time_under_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rft():
    return _load_module()


def _dist(p95: float) -> dict:
    return {"n": 400, "p50": 0.3, "p95": p95, "max": p95 * 2}


def _run(frame_p95: float) -> dict:
    return {
        "blocks": 2,
        "frames": _dist(frame_p95),
        "tile_only_frames": _dist(0.4),
        "overlay_ms": _dist(0.1),
        "raf_interval_ms": _dist(16.7),
        "long_animation_frames": {"supported": True, "count": 0, "total_ms": 0},
        "t0_source": "viewport.update",
        "overlay_painted_samples_before": 100,
        "overlay_painted_samples_after": 100,
    }


def _raw(**extra) -> dict:
    raw = {
        "schema_note": "raw spec output",
        "honesty_level": "SYNTHETIC-TESTED",
        "role": "dense",
        "cells": 31329,
        "t0_source": "viewport.update",
        "excludes": "style/paint/composite and asynchronous tile decode",
        "min_frames": 300,
        "chromium_version": "153.0.0.0",
        "launch_flags": [],
        "competing_load": {
            "before": {"load1": 0.1, "gpu_util_percent": 0},
            "after": {"load1": 0.3, "gpu_util_percent": 0},
        },
        "per_dpr": [
            {
                "dpr": 1,
                "heatmap_on": _run(0.4),
                "heatmap_off": _run(1.0),
                "delta_p95_on_minus_off_ms": -0.6,
                "gate_ms": 16,
                "status": "MET",
            },
            {
                "dpr": 2,
                "heatmap_on": _run(20.0),
                "heatmap_off": _run(18.0),
                "delta_p95_on_minus_off_ms": 2.0,
                "gate_ms": 16,
                "status": "NOT MET, environment-limited",
            },
        ],
    }
    raw.update(extra)
    return raw


HARDWARE = {"cpu_model": "Test CPU", "cpu_count": 8, "ram_gb": 16.0, "gpu_models": ["Test GPU"]}


def test_schema_constant(rft) -> None:
    assert rft.HEATMAP_FRAME_TIME_SCHEMA == "heatmap-frame-time/1.0"


def test_build_document_adds_schema_hardware_and_keeps_role_only(rft) -> None:
    document = rft.build_document(_raw(), HARDWARE)
    assert document["schema"] == "heatmap-frame-time/1.0"
    assert document["honesty_level"] == "SYNTHETIC-TESTED"
    assert document["role"] == "dense"
    assert document["hardware"] == HARDWARE
    assert "schema_note" not in document
    assert document["t0_source"] == "viewport.update"
    assert [entry["dpr"] for entry in document["per_dpr"]] == [1, 2]
    assert scan_public_payload(document, forbid_internal_ids=True) == []


def test_frame_half_status_names_every_dpr(rft) -> None:
    document = rft.build_document(_raw(), HARDWARE)
    assert document["frame_half_status"] == "DPR 1: MET; DPR 2: NOT MET, environment-limited"
    met = _raw()
    met["per_dpr"][1]["heatmap_on"] = _run(0.5)
    assert rft.build_document(met, HARDWARE)["frame_half_status"] == "MET at DPR 1 and DPR 2"


def test_status_is_recomputed_never_trusted(rft) -> None:
    """D-53: the status is derived from the two p95 values, so an edited status string cannot overclaim."""
    raw = _raw()
    raw["per_dpr"][1]["status"] = "MET"  # the p95 is 20 ms with the heatmap on
    document = rft.build_document(raw, HARDWARE)
    assert document["per_dpr"][1]["status"] == "NOT MET, environment-limited"
    only_overlay = _raw()
    only_overlay["per_dpr"][1]["heatmap_off"] = _run(1.0)
    assert rft.build_document(only_overlay, HARDWARE)["per_dpr"][1]["status"] == "NOT MET"


@pytest.mark.parametrize("mutation", ["missing_dpr", "few_frames", "no_t0", "bad_role"])
def test_invalid_measurement_is_rejected(rft, mutation: str) -> None:
    raw = _raw()
    if mutation == "missing_dpr":
        raw["per_dpr"] = raw["per_dpr"][:1]
    elif mutation == "few_frames":
        raw["per_dpr"][0]["heatmap_on"]["frames"]["n"] = 12
    elif mutation == "no_t0":
        raw["per_dpr"][0]["heatmap_on"]["t0_source"] = ""
    else:
        raw["role"] = "cmu1"
    with pytest.raises(rft.InvalidMeasurement):
        rft.build_document(raw, HARDWARE)


def test_main_writes_sorted_keys_with_default_resolution(rft, tmp_path: Path) -> None:
    source = tmp_path / "in.json"
    source.write_text(json.dumps(_raw()), encoding="utf-8")
    output = tmp_path / "out" / "heatmap_frame_time.json"
    assert rft.main(["--input", str(source), "--output", str(output)]) == 0
    text = output.read_text(encoding="utf-8")
    loaded = json.loads(text)
    assert loaded["schema"] == "heatmap-frame-time/1.0"
    assert list(loaded) == sorted(loaded)
    assert set(loaded["hardware"]) == {"cpu_model", "cpu_count", "ram_gb", "gpu_models"}
    assert rft.DEFAULT_INPUT == "src/frontend/test-results/heatmap-perf.json"
    assert rft.DEFAULT_OUTPUT == "experiments/benchmarks/heatmap_frame_time.json"


@pytest.mark.parametrize(
    "payload",
    [
        "slide_0123456789abcdef",
        "ext_0123456789abcdef",
        "inf_0123456789abcdef",
        "job_0123456789abcdef",
        "data/processed/slide_x",
        "/home/user/data/raw/x.svs",
    ],
)
def test_main_refuses_internal_ids_and_paths(rft, tmp_path: Path, payload: str, capsys) -> None:
    raw = copy.deepcopy(_raw())
    raw["per_dpr"][0]["note"] = payload
    source = tmp_path / "in.json"
    source.write_text(json.dumps(raw), encoding="utf-8")
    output = tmp_path / "out" / "heatmap_frame_time.json"
    code = rft.main(["--input", str(source), "--output", str(output)])
    assert code != 0
    assert not output.exists()
    assert not list(output.parent.glob("*")) if output.parent.exists() else True
    captured = capsys.readouterr()
    assert payload not in captured.out + captured.err  # pointers and kinds only
