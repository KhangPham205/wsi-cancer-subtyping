"""``experiments/benchmarks/systems_summary.py``: the committed ``systems_v1.json`` builder and the ledger helper (17-39; D-48).

Synthetic ``systems/*.json`` only: every run directory is a tmp dir written from records built by the 17-35/17-36 record
builder, every output lands in ``tmp_path``. Nothing here writes ``experiments/benchmarks/systems_v1.json`` or edits the
committed ``estimates_ledger.json`` (17-47 produces the real file and the real ledger update).
"""

from __future__ import annotations

import importlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest
from wsi_ai.privacy import assert_committed_json_clean

BENCHMARKS = Path(__file__).resolve().parents[1] / "benchmarks"
RUN_ID = "20261026-1000_rag_0a1b2c3d"
COMMIT = "abc1234"


@pytest.fixture(scope="module", autouse=True)
def _benchmarks_on_path():
    sys.path.insert(0, str(BENCHMARKS))
    yield
    sys.path.remove(str(BENCHMARKS))


@pytest.fixture(scope="module")
def rs(_benchmarks_on_path):
    return importlib.import_module("resource_sampler")


@pytest.fixture(scope="module")
def ss(_benchmarks_on_path):
    return importlib.import_module("systems_summary")


def _record(rs, scenario: str, values: list[float], *, honesty: str = "REAL-VERIFIED", policy: str | None = None) -> dict[str, Any]:
    summary = rs.summarize(values)
    summary["metric"] = "total_ms"
    summary["by_metric"] = {"total_ms": rs.summarize(values), "ttft_ms": rs.summarize([v / 4 for v in values])}
    return rs.build_systems_record(
        scenario=scenario,
        run_id=RUN_ID,
        commit=COMMIT,
        measured_at="2026-10-26T10:00:00Z",
        host={"platform": "Linux"},
        background={"background_load": "low", "mem_available_mib": 9000.0},
        ollama={"version": "0.12.0", "models": []},
        options={"policy": policy} if policy else {},
        repeats=[{"repeat": i + 1, "total_ms": v} for i, v in enumerate(values)],
        summary=summary,
        honesty_level=honesty,
    )


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def _viewer_load(load: str, *, idle_p95: float, busy_p95: float, failed: int = 0) -> dict[str, Any]:
    return {
        "schema": "viewer-load/1.0",
        "load": load,
        "honesty_level": "REAL-VERIFIED",
        "commit": COMMIT,
        "measured_at": "2026-10-26T10:05:00Z",
        "tile_latency_idle": {"n": 120, "p50_ms": 4.0, "p95_ms": idle_p95, "max_ms": 20.0, "failed_tiles": {"count": 0, "status_codes": {}}},
        "tile_latency_busy": {
            "n": 800, "p50_ms": 5.0, "p95_ms": busy_p95, "max_ms": 40.0, "failed_tiles": {"count": failed, "status_codes": {}},
        },
        "failed_tiles": {"count": failed, "status_codes": {}},
        "status": "ok",
    }


def make_systems_run(rs, root: Path, *, honesty: str = "REAL-VERIFIED", p9_reason: str = "not run (optional)") -> Path:
    """A run directory whose ``systems/`` holds P1-P8 (P6 a measured, b and c not run) and a not-run P9."""
    run = root / RUN_ID
    run.mkdir(parents=True)
    _write(run / "run_manifest.json", {"run_id": RUN_ID, "kind": "rag", "git": {"commit": "a" * 40}, "m1_provenance": "trained_on_labeled_data"})
    systems = run / "systems"
    scenarios = {
        "p1": _record(rs, "p1", [21000.0, 22000.0, 23000.0], honesty=honesty),
        "p2": _record(rs, "p2", [40000.0, 41000.0, 42000.0, 43000.0], honesty=honesty),
        "p3": _record(rs, "p3", [30000.0, 31000.0], honesty=honesty),
        "p9": rs.not_run_record("p9", run_id=RUN_ID, commit=COMMIT, reason=p9_reason),
    }
    _write(systems / "llm_latency.json", {"schema": "llm-latency/1.0", "scenarios": scenarios})
    _write(systems / "report_e2e.json", {"schema": "report-e2e/1.0", "scenarios": {"p4": _record(rs, "p4", [90000.0, 95000.0], honesty=honesty)}})
    _write(systems / "retrieval_latency.json", {"schema": "retrieval-latency/1.0", "scenarios": {"p8": _record(rs, "p8", [120.0, 130.0, 140.0], honesty=honesty)}})
    _write(
        systems / "gpu_arbitration.json",
        {
            "schema": "gpu-arbitration/1.0",
            "scenarios": {
                "p6a": _record(rs, "p6a", [5000.0, 5200.0, 5100.0], honesty=honesty, policy="lease_unload"),
                "p6b": rs.not_run_record("p6b", run_id=RUN_ID, commit=COMMIT, reason="not run (risk)"),
                "p6c": rs.not_run_record("p6c", run_id=RUN_ID, commit=COMMIT, reason="not run (risk)"),
            },
        },
    )
    _write(systems / "evaluator_throughput.json", {"schema": "evaluator-throughput/1.0", "scenarios": {"p7": _record(rs, "p7", [800.0], honesty=honesty)}})
    _write(systems / "tile_latency_llm_report.json", _viewer_load("llm_report", idle_p95=11.0, busy_p95=16.5))
    _write(systems / "tile_latency_llm_qa.json", _viewer_load("llm_qa", idle_p95=11.0, busy_p95=15.0))
    return run


# --------------------------------------------------------------------------- Task 2
def test_systems_v1_built_from_systems_json_and_privacy_gated(rs, ss, tmp_path: Path) -> None:
    run = make_systems_run(rs, tmp_path)
    summary = ss.build_systems_v1(run)
    assert summary["schema"] == ss.SUMMARY_SCHEMA == "systems-summary/1.0"
    assert summary["run_id"] == RUN_ID and summary["commit"] == "a" * 12
    assert list(summary["scenarios"]) == ["P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9"]
    scenarios = summary["scenarios"]
    for name in ("P1", "P2", "P3", "P4", "P7", "P8"):
        entry = scenarios[name]
        assert entry["status"] == "measured", name
        assert entry["honesty_level"] == "REAL-VERIFIED" and entry["run_id"] == RUN_ID and entry["commit"] == COMMIT
        assert entry["p50"] is not None and entry["p95"] is not None and entry["n"] >= 1
    assert scenarios["P1"]["p50"] == 22000.0 and scenarios["P1"]["metric"] == "total_ms"
    assert scenarios["P1"]["by_metric"]["ttft_ms"]["p50"] == 5500.0
    assert scenarios["P1"]["background_load"] == "low"
    # P5: one headline per load, the tile p95 under load next to the idle p95, and the failed-tile gate
    loads = scenarios["P5"]["parts"]
    assert set(loads) == {"llm_report", "llm_qa"} and scenarios["P5"]["status"] == "measured"
    assert loads["llm_report"]["idle_p95_ms"] == 11.0 and loads["llm_report"]["busy_p95_ms"] == 16.5
    assert loads["llm_report"]["failed_tiles"] == 0 and loads["llm_report"]["busy_over_idle_p95"] == 1.5
    # P6: (a) measured, (b) and (c) are explicit "not run" entries with their reason; P9 likewise
    parts = scenarios["P6"]["parts"]
    assert set(parts) == {"a", "b", "c"}
    assert parts["a"]["status"] == "measured" and parts["a"]["p50"] == 5100.0
    for part in ("b", "c"):
        assert parts[part]["status"] == "not run" and parts[part]["reason"] == "not run (risk)" and "p50" not in parts[part]
    assert scenarios["P9"]["status"] == "not run" and scenarios["P9"]["reason"] == "not run (optional)"
    assert summary["honesty_level"] == "REAL-VERIFIED"
    assert "systems/" not in json.dumps(summary), "no run-directory path reaches the summary"

    # the privacy-gated writer: a clean summary is written atomically and passes the committed-JSON scan
    output = tmp_path / "out" / "systems_v1.json"
    written = ss.write_systems_v1(summary, output)
    assert written == output
    on_disk = json.loads(output.read_text(encoding="utf-8"))
    assert on_disk == json.loads(json.dumps(summary))
    assert_committed_json_clean(on_disk)
    assert [p.name for p in output.parent.iterdir()] == ["systems_v1.json"], "no temporary file is left"


def test_systems_v1_write_refuses_an_internal_id_before_writing(rs, ss, tmp_path: Path) -> None:
    run = make_systems_run(rs, tmp_path, p9_reason="skipped for inf_0123456789abcdef")
    summary = ss.build_systems_v1(run)
    output = tmp_path / "out" / "systems_v1.json"
    with pytest.raises(rs.PrivacyRefusal) as err:
        ss.write_systems_v1(summary, output)
    assert "inf_0123456789abcdef" not in str(err.value), "the pointer is named, never the text"
    assert not output.exists()
    assert not output.parent.exists() or list(output.parent.iterdir()) == []


def test_systems_v1_refuses_a_synthetic_run_unless_allowed(rs, ss, tmp_path: Path) -> None:
    run = make_systems_run(rs, tmp_path, honesty="SYNTHETIC-TESTED")
    summary = ss.build_systems_v1(run)
    assert summary["honesty_level"] == "SYNTHETIC-TESTED"
    output = tmp_path / "out" / "systems_v1.json"
    with pytest.raises(ss.SummaryError, match="SYNTHETIC-TESTED"):
        ss.write_systems_v1(summary, output)
    assert not output.exists()
    ss.write_systems_v1(summary, output, allow_synthetic=True)
    assert output.is_file()


def test_systems_v1_missing_files_are_not_run_never_invented(rs, ss, tmp_path: Path) -> None:
    run = tmp_path / RUN_ID
    (run / "systems").mkdir(parents=True)
    _write(run / "systems" / "retrieval_latency.json", {"schema": "retrieval-latency/1.0", "scenarios": {"p8": _record(rs, "p8", [120.0])}})
    summary = ss.build_systems_v1(run)
    scenarios = summary["scenarios"]
    assert scenarios["P8"]["status"] == "measured"
    for name in ("P1", "P2", "P3", "P4", "P5", "P7", "P9"):
        assert scenarios[name]["status"] == "not run" and scenarios[name]["reason"], name
    assert {part["status"] for part in scenarios["P6"]["parts"].values()} == {"not run"}
    assert summary["run_id"] == RUN_ID and summary["commit"] == COMMIT, "without a manifest the commit comes from a record"


def test_systems_v1_main_builds_and_writes(rs, ss, tmp_path: Path, capsys) -> None:
    run = make_systems_run(rs, tmp_path)
    output = tmp_path / "out" / "systems_v1.json"
    assert ss.main(["--run", str(run), "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["schema"] == "systems-summary/1.0"
    capsys.readouterr()
    assert ss.main(["--run", str(tmp_path / "missing_run"), "--output", str(output)]) == 2


# --------------------------------------------------------------------------- Task 3: the ledger update
LEDGER_REL = Path("experiments") / "benchmarks" / "estimates_ledger.json"
SYSTEMS_REL = "experiments/benchmarks/systems_v1.json"


def _ledger_repo(rs, ss, tmp_path: Path) -> tuple[Path, Path]:
    """A tmp repository layout with copies of every committed benchmark JSON and a systems_v1.json built from a synthetic run."""
    repo = tmp_path / "repo"
    benchmarks = repo / "experiments" / "benchmarks"
    benchmarks.mkdir(parents=True)
    for source in BENCHMARKS.glob("*.json"):
        (benchmarks / source.name).write_bytes(source.read_bytes())
    run = make_systems_run(rs, tmp_path / "runs")
    ss.write_systems_v1(ss.build_systems_v1(run), benchmarks / "systems_v1.json")
    return repo, repo / LEDGER_REL


def _check_like_test_estimates_ledger(ledger: dict[str, Any], repo: Path) -> None:
    """The checks ``test_estimates_ledger.test_ledger_entries_resolve_or_are_deferred`` applies, against *repo*."""
    import build_estimates_ledger as builder
    import spikelib

    statuses = {"measured", "derived", "deferred", "analytic"}
    assert ledger["schema"] == "estimates-ledger/1.0" and ledger["entries"]
    for entry in ledger["entries"]:
        name = entry["id"]
        assert entry["status"] in statuses, name
        assert isinstance(entry["planning_value"], str) and entry["planning_value"], name
        assert entry["source_ref"] in ("SUMMARY key numbers", "04-CONTEXT specifics"), name
        assert entry["honesty_level"] in ("REAL-VERIFIED", "BLOCKED", "UNVERIFIED"), name
        if entry["status"] == "measured":
            assert entry["honesty_level"] == "REAL-VERIFIED", name
            evidence, value = entry["evidence"], entry["measured_value"]
            pairs = [(evidence, value)] if isinstance(evidence, str) else [(evidence[k], value[k]) for k in sorted(evidence)]
            for pointer, expected in pairs:
                assert spikelib.resolve_evidence_pointer(pointer, repo=repo) == expected, name
                assert builder.item_honesty(pointer, repo=repo)[0] == "REAL-VERIFIED", name
        elif entry["status"] == "derived":
            assert entry["formula"] and entry["evidence_inputs"] and "derived_value" in entry, name
        elif entry["status"] == "deferred":
            assert isinstance(entry["deferred_to"], str) and entry["deferred_to"].strip(), name
        else:
            assert entry["formula"] and "computed_value" in entry and entry["assumptions"], name
    counts: dict[str, int] = {}
    for entry in ledger["entries"]:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    assert ledger["counts"] == dict(sorted(counts.items()))


def test_ledger_update_keeps_ledger_valid(rs, ss, tmp_path: Path) -> None:
    repo, ledger_path = _ledger_repo(rs, ss, tmp_path)
    before_bytes = ledger_path.read_bytes()
    before = json.loads(before_bytes)
    by_id = {entry["id"]: entry for entry in before["entries"]}
    assert by_id["report_latency_s"]["status"] == "derived" and by_id["followup_latency_s"]["status"] == "derived"
    systems = json.loads((repo / SYSTEMS_REL).read_text(encoding="utf-8"))
    measured = {
        "report_latency_s": {"value": systems["scenarios"]["P4"]["p50"], "unit": "ms", "artefact": f"{SYSTEMS_REL}#/scenarios/P4/p50"},
        "followup_latency_s": {"value": systems["scenarios"]["P3"]["p50"], "unit": "ms", "artefact": f"{SYSTEMS_REL}#/scenarios/P3/p50"},
    }
    ss.update_ledger_entries(ledger_path, {})
    assert ledger_path.read_bytes() == before_bytes, "an empty update rewrites the file byte for byte"

    ss.update_ledger_entries(ledger_path, measured)
    after = json.loads(ledger_path.read_text(encoding="utf-8"))
    after_by_id = {entry["id"]: entry for entry in after["entries"]}
    assert [entry["id"] for entry in after["entries"]] == [entry["id"] for entry in before["entries"]]
    for name, spec in measured.items():
        entry = after_by_id[name]
        assert entry["status"] == "measured" and entry["honesty_level"] == "REAL-VERIFIED"
        assert entry["evidence"] == spec["artefact"] and entry["measured_value"] == spec["value"] and entry["unit"] == "ms"
        assert entry["superseded_estimate"]["status"] == "derived" and "derived_value" in entry["superseded_estimate"]
        for stale in ("formula", "evidence_inputs", "derived_value", "assumptions", "deferred_to"):
            assert stale not in entry, stale
    others = set(by_id) - set(measured)
    for name in others:
        assert json.dumps(after_by_id[name], sort_keys=True) == json.dumps(by_id[name], sort_keys=True), name
    assert after["definitions"] == before["definitions"]
    assert after["counts"]["measured"] == before["counts"]["measured"] + 2 and after["counts"]["derived"] == before["counts"]["derived"] - 2
    _check_like_test_estimates_ledger(after, repo)
    assert [p.name for p in ledger_path.parent.iterdir() if p.name.endswith(".tmp")] == [], "no temporary file is left"


def test_ledger_update_refuses_bad_input_and_leaves_the_ledger_alone(rs, ss, tmp_path: Path) -> None:
    repo, ledger_path = _ledger_repo(rs, ss, tmp_path)
    original = ledger_path.read_bytes()
    pointer = f"{SYSTEMS_REL}#/scenarios/P4/p50"
    good = {"value": json.loads((repo / SYSTEMS_REL).read_text(encoding="utf-8"))["scenarios"]["P4"]["p50"], "unit": "ms", "artefact": pointer}
    bad_inputs = {
        "unknown id": {"no_such_entry": good},
        "analytic entry": {"detectable_delta_auroc": good},
        "foreign artefact": {"report_latency_s": {**good, "artefact": "experiments/benchmarks/llm_runtime.json#/results/derived/est_report_s/value"}},
        "value differs from the pointer": {"report_latency_s": {**good, "value": good["value"] + 1.0}},
        "pointer does not resolve": {"report_latency_s": {**good, "artefact": f"{SYSTEMS_REL}#/scenarios/P4/p42"}},
        "not a number": {"report_latency_s": {**good, "value": "fast"}},
        "no unit": {"report_latency_s": {"value": good["value"], "artefact": pointer}},
    }
    for label, measured in bad_inputs.items():
        with pytest.raises(ss.SummaryError):
            ss.update_ledger_entries(ledger_path, measured)
        assert ledger_path.read_bytes() == original, label


def test_real_ledger_is_not_touched_by_the_tests() -> None:
    """17-47 owns the real update: the committed ledger still lists the two Phase 17 entries as derived."""
    ledger = json.loads((BENCHMARKS / "estimates_ledger.json").read_text(encoding="utf-8"))
    status = {entry["id"]: entry["status"] for entry in ledger["entries"]}
    assert status["report_latency_s"] == "derived" and status["followup_latency_s"] == "derived"
    assert not (BENCHMARKS / "systems_v1.json").exists(), "the real systems_v1.json is produced by 17-47"
