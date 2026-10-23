"""``experiments/check_report_sources.py`` end to end on the 18-11 fixture report (D-42, DOC-03).

Each test copies the fixture tree into a throw-away git repository (staged, so ``git ls-files`` sees it) and runs the
script as a subprocess from a foreign working directory with an explicit ``--repo-root``; nothing touches the real
repository or ``docs/v1-report.md``.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import wsi_ai

EXPERIMENTS = Path(__file__).resolve().parents[1]
SCRIPT = EXPERIMENTS / "check_report_sources.py"
FIXTURE = EXPERIMENTS.parent / "src" / "ai" / "tests" / "fixtures" / "report_sources"
FIXTURE_REL = "src/ai/tests/fixtures/report_sources"
WSI_AI_SRC = Path(wsi_ai.__file__).resolve().parents[1]


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(WSI_AI_SRC), env.get("PYTHONPATH", "")]))
    return env


def _run(*argv: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *argv], capture_output=True, text=True, timeout=120, cwd=cwd, env=_env(), check=False
    )


_PARTS = (
    "--only",
    "sources",
    "--only",
    "requirements",
    "--only",
    "acknowledgement",
    "--requirements",
    str(FIXTURE / "requirements.md"),
)


def _tmp_repo(tmp_path: Path) -> Path:
    """A throw-away git repository (files staged) holding the fixture tree at its repo-relative path."""
    root = tmp_path / "repo"
    shutil.copytree(FIXTURE, root / FIXTURE_REL)
    subprocess.run(["git", "-C", str(root), "init", "-q"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(root), "add", "--", "."], check=True, capture_output=True)
    return root


def test_cli_exit_codes_on_fixture_report(tmp_path: Path) -> None:
    root = _tmp_repo(tmp_path)
    report = root / FIXTURE_REL / "report.md"
    foreign = tmp_path / "elsewhere"
    foreign.mkdir()

    # scan_published (Phase 17, 17-38) may not exist yet, so the clean run names the parts that must hold
    clean = _run("check", str(report), "--repo-root", str(root), *_PARTS, cwd=foreign)
    assert clean.returncode == 0, clean.stderr
    payload = json.loads(clean.stdout)
    assert payload["ok"] is True and payload["command"] == "check" and payload["issues"] == []
    assert payload["checks"] == ["sources", "requirements", "acknowledgement"]

    tampered = tmp_path / "tampered.md"
    tampered.write_text(report.read_text(encoding="utf-8").replace("| S01 | 0,8267 |", "| S01 | 0,9999 |"), encoding="utf-8")
    result = _run("check", str(tampered), "--repo-root", str(root), *_PARTS, cwd=foreign)
    assert result.returncode == 1, result.stderr
    payload = json.loads(result.stdout)
    assert payload["ok"] is False
    assert [(issue["code"], issue["sid"]) for issue in payload["issues"]] == [("value_mismatch", "S01")]
    assert "0,9999" not in result.stdout  # issues never echo report text

    missing = _run("check", str(tmp_path / "absent.md"), "--repo-root", str(root), cwd=foreign)
    assert missing.returncode == 2
    assert json.loads(missing.stderr)["error"] == "UsageError"
    assert _run("check", cwd=foreign).returncode == 2  # no REPORT
    assert _run("bogus", str(report), cwd=foreign).returncode == 2


def test_cli_forbidden_requirements_and_acknowledgement_parts(tmp_path: Path) -> None:
    root = _tmp_repo(tmp_path)
    text = (root / FIXTURE_REL / "report.md").read_text(encoding="utf-8")
    foreign = tmp_path / "elsewhere"
    foreign.mkdir()
    requirements = str(FIXTURE / "requirements.md")

    def run(variant: str, *parts: str) -> tuple[int, list[dict[str, object]], str]:
        path = tmp_path / "variant.md"
        path.write_text(variant, encoding="utf-8")
        proc = _run("check", str(path), "--repo-root", str(root), "--requirements", requirements, *parts, cwd=foreign)
        assert proc.returncode in (0, 1), proc.stderr
        return proc.returncode, json.loads(proc.stdout)["issues"], proc.stdout

    code, issues, _ = run(text.replace("| FIX-02 | R | — |\n", ""), "--only", "requirements")
    assert code == 1 and issues == [{"code": "requirement_missing", "req": "FIX-02"}]

    code, issues, _ = run(text.replace("TCGA Research Network", "TCGA Network"), "--only", "acknowledgement")
    assert code == 1 and [issue["code"] for issue in issues] == ["tcga_acknowledgement_missing"]

    barcode = "TCGA-" + "AB-1234"
    code, issues, out = run(text.replace("Không có nội dung trong fixture này.", f"Mẫu {barcode}."), "--only", "forbidden")
    assert code == 1 and any(issue.get("kind") == "TCGA_BARCODE" for issue in issues)
    assert barcode not in out  # issues never echo report text

    # the full default run includes the Phase 17 guard: an issue while scan_published is missing, clean once it exists
    sys.path.insert(0, str(WSI_AI_SRC))
    try:
        from wsi_ai.evaluation import report_sources as rs

        available = rs._load_scan_published() is not None
    finally:
        sys.path.remove(str(WSI_AI_SRC))
    code, issues, _ = run(text)
    if available:
        assert code == 0 and issues == []
    else:
        assert code == 1 and [issue["code"] for issue in issues] == ["scan_published_unavailable"]

    # a missing explicit REQUIREMENTS path is a usage error; a missing default one is an issue
    explicit = _run("check", str(root / FIXTURE_REL / "report.md"), "--repo-root", str(root), "--requirements", str(tmp_path / "none.md"), cwd=foreign)
    assert explicit.returncode == 2
    default = _run("check", str(root / FIXTURE_REL / "report.md"), "--repo-root", str(root), "--only", "requirements", cwd=foreign)
    assert default.returncode == 1 and json.loads(default.stdout)["issues"] == [{"code": "requirements_file_missing"}]


_MAIN = (
    "import sys\n"
    "from wsi_ai.evaluation import report_sources as rs\n"
    "rs.ORIGIN_ARTIFACTS['vision_test_metrics'] = ('experiments_runs_dir', '*/test_metrics.json')\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "import check_report_sources\n"
    "sys.exit(check_report_sources.main(sys.argv[2:]))\n"
)


def _run_main(*argv: str, cwd: Path, runs: Path) -> subprocess.CompletedProcess[str]:
    env = _env()
    env["WSI_EXPERIMENTS_RUNS_DIR"] = str(runs)
    return subprocess.run(
        [sys.executable, "-c", _MAIN, str(EXPERIMENTS), *argv], capture_output=True, text=True, timeout=120, cwd=cwd, env=env, check=False
    )


def test_cli_snapshot_and_verify_origins(tmp_path: Path) -> None:
    root = _tmp_repo(tmp_path)
    foreign = tmp_path / "elsewhere"
    foreign.mkdir()
    runs = tmp_path / "runs"
    (runs / "run_a").mkdir(parents=True)
    origin = runs / "run_a" / "test_metrics.json"
    origin.write_text(json.dumps({"honesty_level": "TRAINED-ON-REAL", "metrics": {"roc_auc": 0.8267}}), encoding="utf-8")
    report = tmp_path / "report.md"
    report.write_text(
        "## 5. Mô hình\n\nROC-AUC 0,8267 [S01].\n\n## Phụ lục A — Nguồn số liệu\n\n"
        "| S-ID | v | u | a | p | h | n |\n|---|---|---|---|---|---|---|\n"
        "| S01 | 0,8267 | ratio | experiments/benchmarks/v1_report_sources.json | /rows/0/value | TRAINED-ON-REAL "
        "| performance; origin=vision_test_metrics#/metrics/roc_auc |\n",
        encoding="utf-8",
    )
    out = tmp_path / "snapshot" / "v1_report_sources.json"

    result = _run_main("snapshot", str(report), "--repo-root", str(root), "--snapshot-out", str(out), "--verify-origins", cwd=foreign, runs=runs)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"ok": True, "command": "snapshot", "rows": 1, "issues": []}
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["rows"][0]["origin"]["artifact"] == "vision_test_metrics" and document["rows"][0]["pointer"] == ["metrics", "roc_auc"]
    assert str(tmp_path) not in out.read_text(encoding="utf-8")  # no path in the committed file

    # install the snapshot in the repository (staged): `check` now works on the clean clone and re-verifies on request
    target = root / "experiments" / "benchmarks" / "v1_report_sources.json"
    target.parent.mkdir(parents=True)
    shutil.copy(out, target)
    subprocess.run(["git", "-C", str(root), "add", "--", "experiments"], check=True, capture_output=True)
    plain = _run_main("check", str(report), "--repo-root", str(root), "--only", "sources", cwd=foreign, runs=tmp_path / "no_runs")
    assert plain.returncode == 0, plain.stdout
    verified = _run_main("check", str(report), "--repo-root", str(root), "--only", "sources", "--verify-origins", cwd=foreign, runs=runs)
    assert verified.returncode == 0 and json.loads(verified.stdout)["checks"] == ["sources", "verify_origins"]
    origin.write_text(json.dumps({"honesty_level": "TRAINED-ON-REAL", "metrics": {"roc_auc": 0.1}}), encoding="utf-8")
    drifted = _run_main("check", str(report), "--repo-root", str(root), "--only", "sources", "--verify-origins", cwd=foreign, runs=runs)
    assert drifted.returncode == 1
    assert json.loads(drifted.stdout)["issues"] == [{"code": "origin_not_found", "sid": "S01"}]

    # refusals: an unresolvable origin writes nothing; a relative --snapshot-out is a usage error
    refused = _run_main("snapshot", str(report), "--repo-root", str(root), "--snapshot-out", str(tmp_path / "refused.json"), cwd=foreign, runs=runs)
    assert refused.returncode == 1 and json.loads(refused.stdout)["issues"] == [{"code": "origin_value_mismatch", "sid": "S01"}]
    assert not (tmp_path / "refused.json").exists()
    assert _run_main("snapshot", str(report), "--repo-root", str(root), "--snapshot-out", "relative.json", cwd=foreign, runs=runs).returncode == 2


@pytest.mark.parametrize("flag", ["--repo-root", "--requirements"])
def test_cli_rejects_bad_paths(tmp_path: Path, flag: str) -> None:
    root = _tmp_repo(tmp_path)
    report = root / FIXTURE_REL / "report.md"
    bad = "relative/dir" if flag == "--repo-root" else str(tmp_path / "absent.md")
    proc = _run("check", str(report), "--repo-root", str(root), flag, bad, cwd=tmp_path)
    assert proc.returncode == 2 and json.loads(proc.stderr)["error"] == "UsageError"
