"""Tests of the Phase 18 setup and triage scripts under ``src/backend/scripts`` (loaded by path, not imported).

``_load_script`` is the one generic loader: later plans add their script tests to this module.  Every test works on a
temporary repository root or temporary files; nothing reads the real ``experiments/benchmarks`` artefacts or ``data/``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load_script(name: str) -> ModuleType:
    """Load ``scripts/<name>.py`` by path under its own module name (scripts are not a package)."""
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- perf_triage
def _write_json(root: Path, relative: str, document: dict) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")


def _heatmap_overhead(p95: float, honesty: str = "REAL-VERIFIED") -> dict:
    return {"entries": {"cmu1": {"honesty_level": honesty, "tile_latency_idle": {"n": 2000, "p95_ms": p95}}}}


def _api_latency(b5_p95: float, b11_p95: float, *, complete: bool = True) -> dict:
    return {
        "schema": "api-latency/1",
        "honesty_level": "REAL-VERIFIED",
        "repeats": 30,
        "summary": {
            "B5": {"p95_ms_max": b5_p95, "complete": complete},
            "B11": {"p95_ms": b11_p95, "complete": True},
        },
    }


def _rows_by_id(rows: list[dict]) -> dict[str, dict]:
    return {str(row["id"]): row for row in rows}


def test_perf_triage_marks_missing_artefacts_not_measured(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    rows = triage.triage(tmp_path)
    by_id = _rows_by_id(rows)
    budget_ids = [f"B{n}" for n in range(1, 12)]
    assert set(budget_ids) <= set(by_id)
    for budget_id in budget_ids:
        row = by_id[budget_id]
        assert row["status"] == "not_measured", budget_id
        assert row["value"] is None and row["n"] is None, budget_id
        assert row["verdict"] == "n/a", budget_id
        assert str(row["owner_phase"]).startswith("Phase"), budget_id
        assert row["honesty_level"] == "BLOCKED", budget_id
        assert row["reason"].startswith("not measured: artefact absent"), budget_id
    informational = [row for row in rows if row["budget"] is None]
    assert informational and all(row["status"] == "not_measured" for row in informational)

    out = tmp_path / "out" / "bottlenecks_v1.json"
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema"] == payload["schema_version"] == "bottlenecks/1"
    assert payload["commit"] is None and payload["dirty"] is None  # a temporary root is not a git work tree
    assert {row["id"] for row in payload["rows"]} >= set(budget_ids)


def test_perf_triage_applies_budgets(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    just_under = tmp_path / "under"
    just_over = tmp_path / "over"
    _write_json(just_under, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(14.3))
    _write_json(just_under, "experiments/benchmarks/api_latency_v1.json", _api_latency(20.0, 50.0))
    _write_json(just_over, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(14.31))
    _write_json(just_over, "experiments/benchmarks/api_latency_v1.json", _api_latency(20.01, 50.01))

    under = _rows_by_id(triage.triage(just_under))
    over = _rows_by_id(triage.triage(just_over))
    for budget_id in ("B1", "B5", "B11"):
        assert under[budget_id]["status"] == "within_budget", budget_id
        assert under[budget_id]["verdict"] == "accept", budget_id
        assert over[budget_id]["status"] == "over_budget", budget_id
        assert over[budget_id]["verdict"] == "defer", budget_id  # no D-11 candidate maps to B1, B5 or B11
        assert "no D-11 candidate" in over[budget_id]["reason"], budget_id
    assert under["B1"]["value"] == 14.3 and under["B1"]["n"] == 2000
    assert under["B1"]["source"] == "experiments/benchmarks/heatmap_overhead.json"
    assert under["B1"]["pointer"] == "#/entries/cmu1/tile_latency_idle/p95_ms"
    assert under["B1"]["honesty_level"] == "REAL-VERIFIED"
    assert under["B11"]["n"] == 30

    for root in (just_under, just_over):
        out = root / "bottlenecks_v1.json"
        assert triage.main(["--repo-root", str(root), "--out", str(out)]) == 0  # passes write_committed_json
        assert json.loads(out.read_text(encoding="utf-8"))["schema"] == "bottlenecks/1"


def test_perf_triage_over_budget_with_a_d11_candidate_is_a_fix_verdict(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    frame = {
        "honesty_level": "SYNTHETIC-TESTED",
        "per_dpr": [
            {"heatmap_on": {"frames": {"n": 400, "p95": 3.0}}},
            {"heatmap_on": {"frames": {"n": 410, "p95": 16.5}}},
        ],
    }
    _write_json(tmp_path, "experiments/benchmarks/heatmap_frame_time.json", frame)
    row = _rows_by_id(triage.triage(tmp_path))["B4"]
    assert row["status"] == "over_budget" and row["value"] == 16.5  # the worse DPR decides
    assert row["verdict"] == "fix" and "PF-5" in row["reason"]
    assert row["honesty_level"] == "SYNTHETIC-TESTED"


def test_perf_triage_partial_route_coverage_is_never_claimed_within_budget(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    _write_json(tmp_path, "experiments/benchmarks/api_latency_v1.json", _api_latency(5.0, 5.0, complete=False))
    row = _rows_by_id(triage.triage(tmp_path))["B5"]
    assert row["status"] == "not_measured" and row["value"] is None
    assert "coverage is partial" in row["reason"]
    over = _api_latency(25.0, 5.0, complete=False)
    _write_json(tmp_path, "experiments/benchmarks/api_latency_v1.json", over)
    assert _rows_by_id(triage.triage(tmp_path))["B5"]["status"] == "over_budget"  # a partial overrun is still an overrun


def test_perf_triage_records_a_mixed_honesty_label_as_the_lower_level(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    label = "SYNTHETIC-TESTED content (watermarked synthetic model); REAL-VERIFIED runtime"
    _write_json(tmp_path, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(10.0, label))
    assert _rows_by_id(triage.triage(tmp_path))["B1"]["honesty_level"] == "SYNTHETIC-TESTED"
    assert triage.lowest_honesty("REAL-VERIFIED (retrieval mechanics on the real index; no quality claim)") == "REAL-VERIFIED"
    assert triage.lowest_honesty("BLOCKED until REAL-VERIFIED") == "BLOCKED"
    # a label with no vocabulary token cannot back a number: the row is not_measured, never guessed
    _write_json(tmp_path, "experiments/benchmarks/heatmap_overhead.json", _heatmap_overhead(10.0, "looks fine"))
    row = _rows_by_id(triage.triage(tmp_path))["B1"]
    assert row["status"] == "not_measured" and "honesty label unresolvable" in row["reason"]


def test_perf_triage_unresolvable_pointer_is_not_measured(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    _write_json(tmp_path, "experiments/benchmarks/heatmap_overhead.json", {"entries": {"cmu1": {}}})
    row = _rows_by_id(triage.triage(tmp_path))["B1"]
    assert row["status"] == "not_measured" and row["value"] is None
    assert "pointer unresolvable" in row["reason"] and row["owner_phase"] == "Phase 10"


def test_perf_triage_malformed_input_exits_2_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    triage = _load_script("perf_triage")
    path = tmp_path / "experiments" / "benchmarks" / "heatmap_overhead.json"
    path.parent.mkdir(parents=True)
    out = tmp_path / "out.json"

    path.write_text("{not json", encoding="utf-8")
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 2
    assert not out.exists()
    assert json.loads(capsys.readouterr().err)["error_code"] == "malformed_input"

    path.write_text(json.dumps(_heatmap_overhead("fast")), encoding="utf-8")  # a string where a number belongs
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 2
    path.write_text("[1, 2]", encoding="utf-8")  # not an object
    assert triage.main(["--repo-root", str(tmp_path), "--out", str(out)]) == 2
    assert not out.exists()
    capsys.readouterr()


def test_perf_triage_budget_table_matches_d07() -> None:
    triage = _load_script("perf_triage")
    by_id = {budget.id: budget for budget in triage.BUDGETS}
    assert [f"B{n}" for n in range(1, 12)] == [budget.id for budget in triage.BUDGETS if budget.id.startswith("B")]
    assert by_id["B1"].budget.startswith("<= 14.3 ms") and by_id["B2"].budget.startswith("<= 22.0 ms")
    assert "0 failures" in by_id["B2"].budget and "2 x measured idle p95" in by_id["B3"].budget
    assert by_id["B4"].budget == "< 16 ms" and by_id["B5"].budget == "p95 <= 20 ms"
    assert by_id["B6"].budget == "<= 5 s" and "0 OOM crashes, 0 hangs" in by_id["B7"].budget
    assert "excluding waiting_gpu" in by_id["B8"].budget and "excluding waiting_gpu" in by_id["B9"].budget
    assert "50%" in by_id["B10"].budget and by_id["B11"].budget == "p95 <= 50 ms"
    informational = [budget for budget in triage.BUDGETS if budget.rule is None]
    assert len(informational) == 6 and all(budget.budget is None for budget in informational)
    metrics = " ".join(budget.metric.lower() for budget in informational)
    for expected in ("decode", "first token", "embedder", "qdrant", "read-wait"):
        assert expected in metrics


def test_perf_triage_rows_describe_system_measurements_never_model_performance(tmp_path: Path) -> None:
    triage = _load_script("perf_triage")
    rows = triage.triage(tmp_path)
    forbidden = ("auc", "accuracy", "f1", "sensitivity", "specificity")
    for row in rows:
        text = f"{row['metric']} {row['reason']} {row['area']}".lower()
        assert not any(word in text.split() for word in forbidden), row["id"]
    assert "none of these rows is model performance" in triage.SCOPE_STATEMENT
