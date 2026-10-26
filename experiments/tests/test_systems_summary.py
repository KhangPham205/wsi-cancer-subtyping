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
