"""Smoke tests of ``scripts/profile_api.py`` on synthetic inputs only (Phase 18, D-08 part a; R-32; Pitfall 8).

Every run points at a fixture root under ``tmp_path`` (``--synthetic``) and writes its output there; nothing reads or
writes the real ``data/``, models or indexes directories, and no output of these tests is committed (D-05).
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path
from types import ModuleType

import pytest

from tests.conftest import make_pyramidal_tiff
from wsi_ai.privacy import assert_committed_json_clean

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def profile_api() -> ModuleType:
    return _load("profile_api")


@pytest.fixture
def slide_root(tmp_path: Path) -> Path:
    """A fixture root with one synthetic pyramidal slide and no inference."""
    root = tmp_path / "fixture_root"
    (root / "raw").mkdir(parents=True)
    make_pyramidal_tiff(root / "raw" / "sample.tif", base=1024, num_levels=3)
    return root


def _run(profile_api: ModuleType, *argv: str) -> int:
    return profile_api.main(list(argv))


def test_profile_api_smoke_on_synthetic_app(profile_api: ModuleType, slide_root: Path, tmp_path: Path) -> None:
    out = tmp_path / "out" / "api_latency.json"
    assert _run(profile_api, "--synthetic", str(slide_root), "--repeats", "3", "--out", str(out)) == 0

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert_committed_json_clean(payload)  # the committed-JSON guard (route templates only, no ids or paths)
    assert payload["schema"] == payload["schema_version"] == "api-latency/1"
    assert payload["honesty_level"] == "SYNTHETIC-TESTED" and payload["mode"] == "synthetic"
    assert payload["repeats"] == 3

    rows = {(row["method"], row["route"]): row for row in payload["rows"]}
    assert len(rows) == len(profile_api.ROUTES)
    slides = rows[("GET", "/api/slides")]
    assert slides["budget_id"] == "B11" and slides["n"] == 3 and slides["status_codes"] == {"200": 3}
    assert 0 <= slides["p50_ms"] <= slides["p95_ms"] <= slides["max_ms"]
    for row in payload["rows"]:  # every row is either a timed row or an honest gap with a reason
        if row["n"]:
            assert row["status_codes"] and sum(row["status_codes"].values()) == row["n"]
        else:
            assert row["status_codes"] == {} and row["p95_ms"] is None and row["reason"]
    # no inference exists in this fixture: id-dependent routes are gaps, never requests with an invented id
    screening = rows[("GET", "/api/inference/{inference_id}/screening")]
    assert screening["n"] == 0 and "inference_id" in screening["reason"]

    summary = payload["summary"]
    assert summary["B11"] == {"complete": True, "p95_ms": slides["p95_ms"]}
    assert summary["B5"]["complete"] is False and summary["B5"]["n_routes"] == 6
    serialized = json.dumps(payload)
    assert "slide_" not in serialized and str(tmp_path) not in serialized


def test_profile_api_measures_screening_and_model_card_on_a_seeded_root(
    profile_api: ModuleType, tmp_path: Path
) -> None:
    seeder = _load("seed_e2e_fixture")
    root = tmp_path / "seeded"
    assert seeder.main(["--root", str(root)]) == 0
    out = tmp_path / "seeded_latency.json"
    assert _run(profile_api, "--synthetic", str(root), "--repeats", "3", "--out", str(out)) == 0

    payload = json.loads(out.read_text(encoding="utf-8"))
    assert_committed_json_clean(payload)
    rows = {(row["method"], row["route"]): row for row in payload["rows"]}
    for template in ("/api/inference/{inference_id}/screening", "/api/models/{model_id}/card"):
        row = rows[("GET", template)]
        assert row["n"] == 3 and row["status_codes"] == {"200": 3}, template
    assert payload["summary"]["B5"]["n_routes_measured"] >= 2
    assert payload["summary"]["B5"]["p95_ms_max"] >= 0


def test_profile_api_readonly_snapshot_fires_on_a_changed_file(profile_api: ModuleType, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    (tree / "sub").mkdir(parents=True)
    (tree / "sub" / "a.bin").write_bytes(b"1234")
    before = profile_api.snapshot_tree(tree)
    assert profile_api.diff_snapshots(before, profile_api.snapshot_tree(tree)) == []

    (tree / "sub" / "a.bin").write_bytes(b"12345")  # size changes
    assert "sub/a.bin" in profile_api.diff_snapshots(before, profile_api.snapshot_tree(tree))

    (tree / "sub" / "a.bin").write_bytes(b"1234")
    os.utime(tree / "sub" / "a.bin", ns=(1_000_000_000, 1_000_000_000))  # only the mtime changes
    changed = profile_api.diff_snapshots(before, profile_api.snapshot_tree(tree))
    assert "sub/a.bin" in changed

    fresh = profile_api.snapshot_tree(tree)
    (tree / "sub" / "new.bin").write_bytes(b"x")  # an added file
    assert "sub/new.bin" in profile_api.diff_snapshots(fresh, profile_api.snapshot_tree(tree))
    missing = tmp_path / "does_not_exist"
    assert profile_api.snapshot_tree(missing) == {".": None}  # a directory the app would create is a change
    missing.mkdir()
    assert profile_api.diff_snapshots({".": None}, profile_api.snapshot_tree(missing)) == ["."]


def test_profile_api_fails_when_a_run_changes_a_profiled_directory(
    profile_api: ModuleType,
    slide_root: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def writes_into_processed(client, ids, **kwargs):  # a route that wrote into the profiled processed directory
        (slide_root / "processed" / "leaked_cache.bin").write_bytes(b"x")
        return []

    monkeypatch.setattr(profile_api, "measure_routes", writes_into_processed)
    out = tmp_path / "never.json"
    assert _run(profile_api, "--synthetic", str(slide_root), "--repeats", "1", "--out", str(out)) == 1
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["error_code"] == "real_dirs_modified"
    assert "leaked_cache.bin" in error["changed"]["processed"]  # the changed relpath is named
    assert not out.exists()


def test_profile_api_refuses_real_mode_with_test_doubles(
    profile_api: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("WSI_LLM_PROVIDER", "fake")

    def must_not_resolve_real_dirs():
        raise AssertionError("the refusal must come before any real directory is resolved")

    monkeypatch.setattr(profile_api, "real_dirs", must_not_resolve_real_dirs)
    out = tmp_path / "refused.json"
    assert _run(profile_api, "--out", str(out)) == 1
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error["error_code"] == "test_doubles_active"
    assert error["switches"] == ["WSI_LLM_PROVIDER"]
    assert not out.exists()


def test_profile_api_synthetic_run_is_allowed_with_test_doubles_and_stays_synthetic(
    profile_api: ModuleType, slide_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WSI_ALLOW_FAKE_LLM", "1")
    out = tmp_path / "synthetic.json"
    assert _run(profile_api, "--synthetic", str(slide_root), "--repeats", "1", "--out", str(out)) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["honesty_level"] == "SYNTHETIC-TESTED"


def test_profile_api_ignores_env_files_in_the_working_directory(
    profile_api: ModuleType, slide_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``_env_file=None``: a ``.env`` cannot switch a double on or move a directory (R-32)."""
    work = tmp_path / "cwd"
    work.mkdir()
    (work / ".env").write_text("WSI_ALLOW_SYNTHETIC_MODELS=1\nWSI_DATA_DIR=/nonexistent\n", encoding="utf-8")
    monkeypatch.chdir(work)
    settings = profile_api.build_settings(profile_api.synthetic_dirs(slide_root, tmp_path / "scratch"), tmp_path / "scratch",
                                          synthetic=False)
    assert settings.allow_synthetic_models is False
    assert settings.data_dir == slide_root / "raw"
    assert settings.ai_worker_enabled is False
    assert settings.jobs_dir.is_relative_to(tmp_path / "scratch")


def test_profile_api_cprofile_writes_pstats_only_under_the_runs_dir(
    profile_api: ModuleType, slide_root: Path, tmp_path: Path
) -> None:
    out = tmp_path / "cprof.json"
    assert _run(profile_api, "--synthetic", str(slide_root), "--repeats", "2", "--cprofile", "--out", str(out)) == 0
    stats = sorted(tmp_path.rglob("*.pstats"))  # WSI_EXPERIMENTS_RUNS_DIR is tmp_path in the test environment
    # One file per measured route: no inference in this fixture, so only the id-free routes (assistant status since the
    # Phase 14 merge, and the slide list) are timed.
    assert [path.name for path in stats] == ["get_api_assistant_status.pstats", "get_api_slides.pstats"]
    assert all(path.parent.name.endswith("_profile_api") and path.parent.parent == tmp_path for path in stats)
    assert not list(slide_root.rglob("*.pstats"))


def test_profile_api_synthetic_root_must_be_absolute(
    profile_api: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "x.json"
    assert _run(profile_api, "--synthetic", "relative/root", "--out", str(out)) == 1
    assert json.loads(capsys.readouterr().err.strip().splitlines()[-1])["error_code"] == "synthetic_root_not_absolute"
    assert not out.exists()


def test_profile_api_summary_matches_the_pointers_perf_triage_reads(profile_api: ModuleType, tmp_path: Path) -> None:
    """The ``api-latency/1`` summary block is the contract between this script and ``perf_triage`` (B5 and B11)."""
    triage = _load("perf_triage")
    rows = [
        {"route": "/api/slides", "method": "GET", "budget_id": "B11", "n": 5, "p50_ms": 1.0, "p95_ms": 2.5,
         "max_ms": 3.0, "status_codes": {"200": 5}},
        {"route": "/api/a", "method": "GET", "budget_id": "B5", "n": 5, "p50_ms": 1.0, "p95_ms": 4.0,
         "max_ms": 5.0, "status_codes": {"200": 5}},
        {"route": "/api/b", "method": "GET", "budget_id": "B5", "n": 5, "p50_ms": 1.0, "p95_ms": 9.0,
         "max_ms": 9.5, "status_codes": {"200": 5}},
    ]
    payload = {"honesty_level": "SYNTHETIC-TESTED", "repeats": 5, "summary": profile_api.summarize(rows)}
    root = tmp_path / "repo"
    (root / "experiments" / "benchmarks").mkdir(parents=True)
    (root / "experiments" / "benchmarks" / "api_latency_v1.json").write_text(json.dumps(payload), encoding="utf-8")
    by_id = {row["id"]: row for row in triage.triage(root)}
    assert by_id["B11"]["value"] == 2.5 and by_id["B11"]["status"] == "within_budget"
    assert by_id["B5"]["status"] == "not_measured"  # 2 of 6 B5 routes measured: coverage is partial
    assert by_id["B5"]["honesty_level"] == "BLOCKED"
