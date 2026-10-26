"""Global guard over every committed ``experiments/benchmarks/*.json`` (D-04, R-43).

The tests are plain loops over the sorted file list: with no benchmark JSON yet
they pass, and every later phase's file (07, 08, 10, 13, 15, 17) is scanned
automatically. A failure names the file and the JSON pointer, never the matched
text.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import spikelib
from fixtures.committed_artifact_shapes import (
    PHASE7_PILOT,
    PHASE8_BENCH_CMU1,
    PHASE8_BENCH_TCGA40X,
)
from wsi_ai.committed_json import PHASE18_SCHEMAS, write_committed_json
from wsi_ai.privacy import PrivacyLeakError, assert_committed_json_clean

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"


def _benchmark_files() -> list[Path]:
    return sorted(BENCHMARKS.glob("*.json"))


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_benchmark_json_files_have_no_paths_barcodes_or_uuids():
    for path in _benchmark_files():
        try:
            spikelib.sanitize(_load(path))
        except spikelib.SanitizeError as err:
            raise AssertionError(f"{path.name}: {err}") from None


def test_benchmark_json_files_have_no_internal_ids():
    """R-43: committed JSON carries role labels and aggregates, not slide_/ext_/feat_/inf_/job_ IDs."""
    for path in _benchmark_files():
        try:
            spikelib.sanitize(_load(path), forbid_internal_ids=True)
        except spikelib.SanitizeError as err:
            raise AssertionError(f"{path.name}: {err}") from None


#: Committed measurement files of Phases 7-8, 10 and 12 carry their own documented schema instead of the spike envelope.
#: The Phase 8 names are listed now so Phase 8 needs no further edit of this guard (C-03, XR-09).
MEASUREMENT_SCHEMAS = {
    "bench-tcga-prepare/1.0",
    "phase8_multi_encoder_benchmark/1.0",
    "phase8-benchmark-ids/1.0",
    # Phase 10 (10-26, D-53, D-54): registered before 10-30 writes the two JSON files.
    "heatmap-overhead/1.0",
    # D-54 (a) amended 2026-10-20: out-of-process paced paired trials, interval verdict, method block (debug session).
    "heatmap-overhead/1.1",
    "heatmap-frame-time/1.0",
    # Phase 12 (12-11, D-44): the hashes-only live retrieval smoke record.
    "retrieval-real-smoke/1.0",
    # Phase 18 (18-03): registered before any Phase 18 writer runs (F-1).
    "bottlenecks/1",
    "api-latency/1",
    "inference-e2e/1",
    "phase18-perf/1",
    "repro-run/1",
    "demo-smoke/1",
    "report-sources/1",
    "test-counts/1",
    # Phase 15 (15-03, D-63): role-labelled report render aggregates (refuses
    # to write unless scan_public_payload with forbid_internal_ids is empty).
    "report-render/1.0",
    # Phase 14 (14-01 Task 4, live 2026-10-23): REAL-VERIFIED GPU-arbitration
    # unload shares (role labels and aggregates only, no chunk text/paths).
    "assistant-arbitration-live-unload/1",
    # Phase 17 (17-39, F-07, D-48): registered in the same commit as the first committed systems_v1.json.
    "systems-benchmark/1.0",
    "systems-summary/1.0",
}
#: Keys whose value is a free-form object in the shape fixture (``None`` there, a measured block in a real file).
_FREE_SUBTREES = frozenset({"num_workers_trial"})


def _key_tree(value, *, key: str | None = None):
    """The recursive key structure of a JSON object; lists and scalars are leaves."""
    if isinstance(value, dict) and key not in _FREE_SUBTREES:
        return {k: _key_tree(v, key=k) for k, v in value.items()}
    return None


def _deep_key_tree(value):
    """Like ``_key_tree`` but a non-empty list is compared through its first element (Phase 8 ``configs[]`` etc.)."""
    if isinstance(value, dict):
        return {k: _deep_key_tree(v) for k, v in value.items()}
    if isinstance(value, list) and value:
        return _deep_key_tree(value[0])
    return None


#: Committed Phase 8 benchmark files are pinned to the shape fixture of their ``slide_role`` (08 D-41, XR-09).
PHASE8_SHAPES = {
    "cmu1": ("PHASE8_BENCH_CMU1", PHASE8_BENCH_CMU1),
    "tcga_40x_bench_a": ("PHASE8_BENCH_TCGA40X", PHASE8_BENCH_TCGA40X),
}


def _check_benchmark(name: str, data) -> None:
    """The envelope rule of one committed benchmark file (spike envelope or a documented measurement schema).

    A measurement schema skips the spike envelope but must pass ``assert_committed_json_clean`` and, for
    ``bench-tcga-prepare/1.0``, must have exactly the key tree of the Phase 6 shape fixture ``PHASE7_PILOT``;
    for ``phase8_multi_encoder_benchmark/1.0`` the deep key tree must equal the fixture of its ``slide_role``.
    Any other unknown schema is an error. Failures name the file and the JSON pointer, never the matched text.
    """
    if not isinstance(data, dict) or "schema" not in data:
        return  # measurement files of other phases carry their own format
    schema = data["schema"]
    if schema == "estimates-ledger/1.0":
        return  # the estimates ledger (D-38) is a document, not a spike envelope
    if schema in MEASUREMENT_SCHEMAS:
        try:
            assert_committed_json_clean(data)
        except PrivacyLeakError as err:
            raise AssertionError(f"{name}: {err}") from None
        if schema == "bench-tcga-prepare/1.0" and _key_tree(data) != _key_tree(PHASE7_PILOT):
            raise AssertionError(f"{name}: key tree differs from the PHASE7_PILOT shape")
        if schema == "phase8_multi_encoder_benchmark/1.0":
            role = data.get("slide_role")
            if role not in PHASE8_SHAPES:
                raise AssertionError(f"{name}: unknown slide_role")
            fixture_name, fixture = PHASE8_SHAPES[role]
            if _deep_key_tree(data) != _deep_key_tree(fixture):
                raise AssertionError(f"{name}: key tree differs from the {fixture_name} shape")
        return
    if schema != spikelib.SPIKE_RESULT_SCHEMA:
        raise AssertionError(f"{name}: unknown schema")
    try:
        spikelib.validate_envelope(data)
    except ValueError as err:
        raise AssertionError(f"{name}: {err}") from None


def test_spike_results_have_valid_envelope():
    """Every spike result (``schema`` key present) must be a valid spike-result/1.0 envelope."""
    for path in _benchmark_files():
        _check_benchmark(path.name, _load(path))


def test_benchmark_envelope_accepts_measurement_schemas():
    """C-03: the documented measurement schemas pass; unknown schemas and leaking payloads still fail."""
    _check_benchmark("pilot.json", copy.deepcopy(PHASE7_PILOT))
    with_trial = copy.deepcopy(PHASE7_PILOT)
    with_trial["num_workers_trial"] = {"num_workers": 4, "roles": ["pilot_01"], "adopted": False}
    _check_benchmark("pilot_trial.json", with_trial)  # the trial block is a free subtree
    # the Phase 8 names are documented now; the ids sidecar itself is git-ignored (registry profile), never committed
    assert {"phase8_multi_encoder_benchmark/1.0", "phase8-benchmark-ids/1.0"} <= MEASUREMENT_SCHEMAS
    _check_benchmark("phase8.json", copy.deepcopy(PHASE8_BENCH_CMU1))
    _check_benchmark("phase8_tcga.json", copy.deepcopy(PHASE8_BENCH_TCGA40X))

    with pytest.raises(AssertionError, match="unknown schema"):
        _check_benchmark("mystery.json", {"schema": "bench-mystery/1.0", "rows": {}})

    leaking = copy.deepcopy(PHASE7_PILOT)
    leaking["rows"]["pilot_01"]["note"] = "slide_0123456789abcdef"
    with pytest.raises(AssertionError) as slide_err:
        _check_benchmark("leak.json", leaking)
    assert "slide_0123456789abcdef" not in str(slide_err.value)  # the pointer is named, never the text
    patient = copy.deepcopy(PHASE7_PILOT)
    patient["rows"]["pilot_02"]["patient_key"] = "pat_0123456789abcdef"
    with pytest.raises(AssertionError):
        _check_benchmark("leak.json", patient)

    drifted = copy.deepcopy(PHASE7_PILOT)
    drifted["rows"]["pilot_01"]["extra_measurement"] = 1
    with pytest.raises(AssertionError, match="PHASE7_PILOT"):
        _check_benchmark("drift.json", drifted)

    drifted8 = copy.deepcopy(PHASE8_BENCH_TCGA40X)
    drifted8["configs"][0]["memory"]["extra_measurement"] = 1
    with pytest.raises(AssertionError, match="PHASE8_BENCH_TCGA40X"):
        _check_benchmark("drift8.json", drifted8)
    drifted_cmu1 = copy.deepcopy(PHASE8_BENCH_CMU1)
    del drifted_cmu1["lease"]
    with pytest.raises(AssertionError, match="PHASE8_BENCH_CMU1"):
        _check_benchmark("drift_cmu1.json", drifted_cmu1)
    unknown_role = copy.deepcopy(PHASE8_BENCH_CMU1)
    unknown_role["slide_role"] = "cmu9"
    with pytest.raises(AssertionError, match="unknown slide_role"):
        _check_benchmark("role.json", unknown_role)
    # the TCGA shape is not the CMU-1 shape: a file cannot borrow the other role's tree
    wrong_role = copy.deepcopy(PHASE8_BENCH_TCGA40X)
    wrong_role["slide_role"] = "cmu1"
    with pytest.raises(AssertionError, match="PHASE8_BENCH_CMU1"):
        _check_benchmark("wrong_role.json", wrong_role)


def test_phase10_heatmap_schemas_are_registered_and_scanned():
    """10-26: the two Phase 10 measurement schemas pass the committed-JSON scan; an identifier in them still fails."""
    overhead = next(name for name in sorted(MEASUREMENT_SCHEMAS, reverse=True) if name.startswith("heatmap-overhead"))
    frame_time = next(name for name in MEASUREMENT_SCHEMAS if name.startswith("heatmap-frame-time"))
    clean = {"schema": overhead, "baseline_p95_ms": 11.4, "entries": {"cmu1": {"honesty_level": "REAL-VERIFIED"}}}
    _check_benchmark("heatmap_overhead.json", clean)
    _check_benchmark("heatmap_frame_time.json", {"schema": frame_time, "entries": {"dense": {"frame_main_p95_ms": 1.0}}})
    leaking = {"schema": overhead, "entries": {"cmu1": {"note": "inf_0123456789abcdef"}}}
    with pytest.raises(AssertionError) as err:
        _check_benchmark("heatmap_overhead.json", leaking)
    assert "inf_0123456789abcdef" not in str(err.value)


def test_systems_schema_registered_in_hygiene_guard():
    """17-39 (F-07, D-48): both Phase 17 systems schemas are registered, a valid summary passes, an internal id fails.

    ``systems_v1.json`` (written by ``benchmarks/systems_summary.py``) must not break the glob guard above the moment it is
    committed; the schema names are looked up by prefix so this file names each of them once, in the registration.
    """
    summary_schema = next(name for name in sorted(MEASUREMENT_SCHEMAS) if name.startswith("systems-summary/"))
    record_schema = next(name for name in sorted(MEASUREMENT_SCHEMAS) if name.startswith("systems-benchmark/"))
    summary = {
        "schema": summary_schema,
        "run_id": "20261026-1000_rag_0a1b2c3d",
        "commit": "abc123456789",
        "honesty_level": "REAL-VERIFIED",
        "scenarios": {
            "P1": {"status": "measured", "p50": 22000.0, "p95": 23000.0, "n": 3, "honesty_level": "REAL-VERIFIED"},
            "P9": {"status": "not run", "reason": "not run (optional)"},
        },
    }
    record = {"schema": record_schema, "scenario": "p1", "summary": {"n": 3, "p50": 1.0, "p95": 2.0, "max": 3.0}, "honesty_level": "REAL-VERIFIED"}
    _check_benchmark("systems_v1.json", summary)
    _check_benchmark("llm_latency.json", record)
    for sample in (summary, record):
        spikelib.sanitize(sample, forbid_internal_ids=True)
        leaking = {**copy.deepcopy(sample), "note": "inf_0123456789abcdef"}
        with pytest.raises(AssertionError) as err:
            _check_benchmark("systems_v1.json", leaking)
        assert "inf_0123456789abcdef" not in str(err.value)  # the pointer is named, never the matched text


def test_phase18_bottlenecks_written_by_helper_passes_guard(tmp_path):
    """18-03: a bottlenecks/1 file written by the Phase 18 helper passes the Phase 4 guard and the internal-id scan."""
    sample = {
        "schema": "bottlenecks/1",
        "schema_version": "bottlenecks/1",
        "commit": "21e64fa",
        "rows": [
            {
                "role": "cmu1",
                "stage": "tile",
                "p95_ms": 12.5,
                "honesty_level": "REAL-VERIFIED",
                "script": "$REPO/src/backend/scripts/perf_check.py",
                "data": "$DATA_ROOT/knowledge",
            }
        ],
    }
    target = write_committed_json(tmp_path / "bottlenecks_v1.json", sample)
    loaded = _load(target)
    assert loaded == sample
    _check_benchmark(target.name, loaded)
    spikelib.sanitize(loaded, forbid_internal_ids=True)


#: Leak samples of research Pitfall 1 (F-1): each must fail the committed-JSON scan without echoing its text.
_PHASE18_LEAKS = (
    "inf_0123456789abcdef",
    "<data-root>/knowledge/raw",
    "http://127.0.0.1:8000",
    "--python /usr/bin/python3.12",
)


def test_phase18_schemas_are_registered_and_scanned():
    """18-03 (F-1): every Phase 18 schema is registered; a clean $-placeholder sample passes, the four leak shapes fail."""
    assert PHASE18_SCHEMAS <= MEASUREMENT_SCHEMAS
    assert len(PHASE18_SCHEMAS) == 8
    for schema in sorted(PHASE18_SCHEMAS):
        clean = {
            "schema": schema,
            "rows": [{"role": "cmu1", "honesty_level": "REAL-VERIFIED", "p95_ms": 1.5}],
            "command": "$REPO/src/backend/scripts/doctor.py --data $DATA_ROOT/knowledge",
            "clone": "$CLONE/knowledge",
        }
        _check_benchmark(f"{schema.split('/')[0]}.json", copy.deepcopy(clean))
        spikelib.sanitize(clean, forbid_internal_ids=True)
        for leak in _PHASE18_LEAKS:
            leaking = {**copy.deepcopy(clean), "note": leak}
            with pytest.raises(AssertionError) as err:
                _check_benchmark("leak.json", leaking)
            assert leak not in str(err.value)  # the pointer is named, never the matched text
    with pytest.raises(AssertionError, match="unknown schema"):
        _check_benchmark("mystery.json", {"schema": "phase18-mystery/1", "rows": []})


def test_angle_bracket_placeholder_forms_are_rejected_by_committed_scan():
    """User decision 2: D-05a's <repo>/<clone>/<data-root> spelling fails the scan; the $ placeholders pass."""
    for old in ("<data-root>/knowledge/raw", "<repo>/src/ai", "<clone>/knowledge/raw"):
        with pytest.raises(PrivacyLeakError) as err:
            assert_committed_json_clean({"schema": "bottlenecks/1", "path": old})
        assert old not in str(err.value)
    for new in ("$DATA_ROOT/knowledge/raw", "$REPO/src/ai", "$CLONE/knowledge", "$TMP/x", "$RUNS/r1"):
        assert_committed_json_clean({"schema": "bottlenecks/1", "path": new})


def test_docs_test_counts_json_is_clean():
    """18-03 (F-1, D-47): docs/test-counts.json (outside the benchmarks glob) is scanned and carries test-counts/1."""
    path = Path(__file__).resolve().parents[2] / "docs" / "test-counts.json"
    if not path.exists():
        return  # written by a later Phase 18 plan; vacuous until then
    data = _load(path)
    assert isinstance(data, dict) and data.get("schema") == "test-counts/1"
    try:
        assert_committed_json_clean(data)
    except PrivacyLeakError as err:
        raise AssertionError(f"{path.name}: {err}") from None
    try:
        spikelib.sanitize(data, forbid_internal_ids=True)
    except spikelib.SanitizeError as err:
        raise AssertionError(f"{path.name}: {err}") from None
