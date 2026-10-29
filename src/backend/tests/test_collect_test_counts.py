"""The test-count collector ``scripts/collect_test_counts.py`` (Phase 18, D-47; DOC-04).

Every test injects canned reporter output through the ``runner`` seam; no suite is run.  The reporter fixtures under
``tests/fixtures/test_counts/`` are small and carry no absolute path, user name, slide id or TCGA barcode.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "collect_test_counts.py"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "test_counts"


def _load_collector() -> ModuleType:
    spec = importlib.util.spec_from_file_location("collect_test_counts", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["collect_test_counts"] = module
    spec.loader.exec_module(module)
    return module


collector = _load_collector()

CANNED_MACHINE = {"cpu": "Test CPU 3000", "ram_gib": 16.0, "gpu": "none", "driver": None, "os": "Test OS (kernel 1.0)"}


def canned_runner(outputs: Mapping[str, object]):
    """A runner that answers each suite id with a prepared :class:`RunOutput` and records the requests it saw."""
    seen: list[object] = []

    def runner(request):
        seen.append(request)
        return outputs[request.suite_id]

    runner.seen = seen  # type: ignore[attr-defined]
    return runner


def junit_output(returncode: int = 1) -> object:
    return collector.RunOutput(returncode=returncode, report=(FIXTURES / "junit.xml").read_bytes())


def suite_by_id(suite_id: str):
    return next(suite for suite in collector.SUITES if suite.id == suite_id)


# --------------------------------------------------------------------------- tracer: junit to record
def test_parse_junit_counts() -> None:
    counts = collector.parse_junit((FIXTURES / "junit.xml").read_bytes())

    assert counts.collected == 7
    assert counts.passed == 3
    assert counts.failed == 1
    assert counts.errors == 1
    assert counts.skipped == 2
    assert counts.collected == counts.passed + counts.failed + counts.errors + counts.skipped
    assert counts.skip_messages == ("the real model is not registered", "the real model is not registered")


def test_parse_junit_accepts_a_bare_testsuite_root_and_rejects_garbage() -> None:
    bare = b'<testsuite tests="2" failures="0" errors="0" skipped="0"><testcase name="a"/><testcase name="b"/></testsuite>'
    counts = collector.parse_junit(bare)
    assert (counts.collected, counts.passed) == (2, 2)

    for broken in (b"", b"   \n", b"<testsuites><oops", b"<testsuites/>", b'<testsuite tests="1" failures="3"/>'):
        with pytest.raises(collector.ReportError):
            collector.parse_junit(broken)


def test_counts_json_schema(tmp_path: Path) -> None:
    runner = canned_runner({"backend": junit_output()})
    result = collector.run_suite(suite_by_id("backend"), runner, repo_root=tmp_path, environ={})
    record = collector.build_record(
        [result], machine=CANNED_MACHINE, commit=None, dirty=None, generated_at="2026-01-01T00:00:00Z"
    )

    out = collector.write_committed_json(tmp_path / "test-counts.json", record)
    written = json.loads(out.read_text(encoding="utf-8"))

    assert written["schema"] == "test-counts/1"
    assert list(written) == ["schema", "generated_at", "commit", "dirty", "machine", "suites"]
    assert list(written["machine"]) == ["cpu", "ram_gib", "gpu", "driver", "os"]
    (suite,) = written["suites"]
    assert list(suite) == [
        "id",
        "command",
        "cwd",
        "collected",
        "passed",
        "failed",
        "skipped",
        "errors",
        "skip_reasons",
        "duration_s",
        "conditions",
        "gating",
        "honesty_level",
    ]
    assert suite["id"] == "backend"
    assert suite["cwd"] == "src/backend"
    assert suite["command"] == "python -m pytest --junitxml=$TMP/backend.xml"
    assert (suite["collected"], suite["passed"], suite["failed"], suite["skipped"], suite["errors"]) == (7, 3, 1, 2, 1)
    assert suite["skip_reasons"] == {"the real model is not registered": 2}
    assert suite["gating"] is True
    assert suite["honesty_level"] == "SYNTHETIC-TESTED"
    request = runner.seen[0]
    assert request.argv[0] == sys.executable
    assert request.cwd == tmp_path / "src" / "backend"
    assert request.report_path is not None and request.report_path.name == "backend.xml"


# --------------------------------------------------------------------------- helpers for the full suite list
REPO_ROOT = Path(__file__).resolve().parents[3]

GREEN_JUNIT = (
    b'<testsuites><testsuite name="pytest" errors="0" failures="0" skipped="0" tests="3">'
    b'<testcase name="a"/><testcase name="b"/><testcase name="c"/></testsuite></testsuites>'
)
GREEN_VITEST = json.dumps(
    {"numTotalTests": 4, "numPassedTests": 4, "numFailedTests": 0, "numPendingTests": 0, "numFailedTestSuites": 0, "success": True}
).encode()
GREEN_PLAYWRIGHT = json.dumps({"stats": {"expected": 5, "unexpected": 0, "flaky": 0, "skipped": 0}, "errors": []}).encode()
RULESET_FINDINGS = json.dumps([{"code": "E402"}, {"code": "I001"}, {"code": "UP006"}]).encode()


def green_outputs(junit: bytes = GREEN_JUNIT) -> dict[str, object]:
    """A canned, all-green answer for every suite of ``SUITES`` (the non-gating ruleset count has findings)."""
    outputs: dict[str, object] = {}
    for suite in collector.SUITES:
        if suite.reporter == "junit":
            outputs[suite.id] = collector.RunOutput(returncode=0, report=junit)
        elif suite.reporter == "vitest":
            outputs[suite.id] = collector.RunOutput(returncode=0, report=GREEN_VITEST)
        elif suite.reporter == "playwright":
            outputs[suite.id] = collector.RunOutput(returncode=0, report=GREEN_PLAYWRIGHT)
        elif suite.id == "ruff_backend_ruleset":
            outputs[suite.id] = collector.RunOutput(returncode=1, stdout=RULESET_FINDINGS)
        elif suite.reporter == "ruff":
            outputs[suite.id] = collector.RunOutput(returncode=0, stdout=b"[]")
        else:
            outputs[suite.id] = collector.RunOutput(returncode=0)
    return outputs


def no_busy_port(_port: int) -> bool:
    return False


def run_main(tmp_path: Path, *extra: str, outputs: Mapping[str, object] | None = None) -> tuple[int, Path]:
    out = tmp_path / "record.json"
    code = collector.main(
        ["--repo-root", str(tmp_path), "--out", str(out), *extra],
        runner=canned_runner(outputs if outputs is not None else green_outputs()),
        environ={},
        port_probe=no_busy_port,
        git_probe=lambda _root: collector.GitState(None, None),
        machine=CANNED_MACHINE,
    )
    return code, out


# --------------------------------------------------------------------------- vitest and playwright parsers
def test_parse_vitest_json() -> None:
    counts = collector.parse_vitest_json((FIXTURES / "vitest.json").read_bytes())

    assert counts.collected == 12
    assert counts.passed == 8
    assert counts.failed == 1
    assert counts.skipped == 3  # numPendingTests 2 + numTodoTests 1
    assert counts.errors == 0
    assert counts.info == ""


def test_parse_vitest_json_reports_unreadable_and_file_level_failures() -> None:
    for broken in (None, b"", b"not json", b"[]", b"{}", b'{"numTotalTests": 3}'):
        with pytest.raises(collector.ReportError):
            collector.parse_vitest_json(broken)

    import_error = {"numTotalTests": 2, "numPassedTests": 2, "numFailedTests": 0, "numPendingTests": 0, "numFailedTestSuites": 1}
    assert collector.parse_vitest_json(json.dumps(import_error).encode()).errors == 1
    unexplained = {"numTotalTests": 2, "numPassedTests": 2, "numFailedTests": 0, "numPendingTests": 0, "success": False}
    assert collector.parse_vitest_json(json.dumps(unexplained).encode()).errors == 1


def test_parse_playwright_json_tolerates_missing_fields() -> None:
    counts = collector.parse_playwright_json((FIXTURES / "playwright.json").read_bytes())
    assert (counts.collected, counts.passed, counts.failed, counts.skipped, counts.errors) == (20, 17, 1, 2, 0)
    assert counts.skip_messages == ("the seeded model is not registered",)

    # flaky and skipped may be absent (they count as 0); expected and unexpected are required
    partial = collector.parse_playwright_json(json.dumps({"stats": {"expected": 4, "unexpected": 1}}).encode())
    assert (partial.collected, partial.passed, partial.failed, partial.errors) == (5, 4, 1, 0)

    # a missing stats object or required field is an error with nothing counted, never zeros-as-green
    for document in ({}, {"stats": []}, {"stats": {"expected": 4}}, {"stats": {"unexpected": 0}}, {"stats": {"expected": "4", "unexpected": 0}}):
        counts = collector.parse_playwright_json(json.dumps(document).encode())
        assert counts.errors >= 1 and counts.collected == 0 and counts.note, document

    # a failed global setup shows up in the top-level errors list
    setup_failed = collector.parse_playwright_json(
        json.dumps({"stats": {"expected": 0, "unexpected": 0}, "errors": [{"message": "setup"}]}).encode()
    )
    assert setup_failed.errors == 1

    for broken in (None, b"", b"<html>"):
        with pytest.raises(collector.ReportError):
            collector.parse_playwright_json(broken)


# --------------------------------------------------------------------------- status and ruff suites
def test_status_and_ruff_suites_are_read_from_exit_status_and_findings(tmp_path: Path) -> None:
    def run(suite_id: str, output) -> dict[str, object]:
        return collector.run_suite(suite_by_id(suite_id), canned_runner({suite_id: output}), repo_root=tmp_path, environ={})

    ok = run("tsc", collector.RunOutput(returncode=0))
    assert (ok["collected"], ok["passed"], ok["failed"], ok["errors"]) == (1, 1, 0, 0)
    assert ok["honesty_level"] == "REAL-VERIFIED"

    bad = run("vite_build", collector.RunOutput(returncode=1))
    assert (bad["collected"], bad["passed"], bad["failed"]) == (1, 0, 1)
    assert collector.gating_failed(bad)

    clean = run("ruff_gate", collector.RunOutput(returncode=0, stdout=b"[]"))
    assert (clean["passed"], clean["failed"]) == (1, 0)
    assert "findings=0" in clean["conditions"]

    findings = run("ruff_gate", collector.RunOutput(returncode=1, stdout=json.dumps([{"code": "F401"}] * 2).encode()))
    assert (findings["passed"], findings["failed"], findings["errors"]) == (0, 1, 0)
    assert "findings=2" in findings["conditions"]
    # 2026-10-28 de-scope deviation: the lint clean-up plans are deferred, so findings in the gate are recorded
    # (failed 1, the findings count) but no longer make the run fail; the conditions text names the deviation
    assert findings["gating"] is False
    assert not collector.gating_failed(findings)
    assert "deviation" in findings["conditions"] and "2026-10-28" in findings["conditions"]
    assert "user decision 1" in findings["conditions"]

    # ruff failing to run, unparsable output or an exit status that contradicts the findings is an error
    for output in (
        collector.RunOutput(returncode=2, stdout=b"[]"),
        collector.RunOutput(returncode=0, stdout=b"not json"),
        collector.RunOutput(returncode=0, stdout=b'[{"code": "F401"}]'),
        collector.RunOutput(returncode=1, stdout=b"[]"),
    ):
        broken = run("ruff_gate", output)
        assert broken["errors"] == 1 and broken["collected"] == 0 and broken["honesty_level"] == "BLOCKED"

    # the backend ruleset count never gates, even with findings or when ruff cannot run
    ruleset = run("ruff_backend_ruleset", collector.RunOutput(returncode=1, stdout=RULESET_FINDINGS))
    assert ruleset["gating"] is False and "findings=3" in ruleset["conditions"]
    assert not collector.gating_failed(ruleset)
    assert not collector.gating_failed(run("ruff_backend_ruleset", collector.RunOutput(returncode=2)))


def test_ruff_gate_argv_matches_d17_with_exemption() -> None:
    engine = "src/ai/wsi_ai/generation/safety/engine.py"
    assert collector.RUFF_GATE_ARGV == (
        "python",
        "-m",
        "ruff",
        "check",
        "--isolated",
        "--select",
        "F,B",
        "--ignore",
        "B008",
        "--per-file-ignores",
        f"{engine}:F401",
        "--per-file-ignores",
        f"{engine}:F841",
        "src/ai/wsi_ai",
        "src/backend/app",
        "src/backend/scripts",
        "experiments",
    )
    argv = collector.RUFF_GATE_ARGV
    values = [argv[index + 1] for index, item in enumerate(argv) if item == "--per-file-ignores"]
    assert len(values) == 2
    for value in values:
        path, _, code = value.partition(":")
        assert path == engine
        assert code and "," not in code and ":" not in code and code.isalnum()  # exactly one rule code

    reason = collector.RUFF_GATE_EXEMPTION_REASON
    assert "RULESET_SHA256" in reason and "version_pins.json" in reason
    gate = suite_by_id("ruff_gate")
    assert gate.argv[: len(argv)] == argv and gate.cwd == "."
    assert not gate.gating  # recorded non-gating since the 2026-10-28 de-scope (the argv itself is unchanged)
    assert "exemption" in gate.conditions


def test_ruff_gate_argv_is_accepted_by_ruff() -> None:
    import subprocess

    argv = collector.RUFF_GATE_ARGV
    roots = ("src/ai/wsi_ai", "src/backend/app", "src/backend/scripts", "experiments")
    assert argv[-4:] == roots
    engine = "src/ai/wsi_ai/generation/safety/engine.py"
    probe = [sys.executable, *argv[1:-4], "--no-cache", engine]

    completed = subprocess.run(probe, cwd=REPO_ROOT, capture_output=True, text=True, timeout=120, check=False)

    assert completed.returncode == 0, completed.stdout + completed.stderr


# --------------------------------------------------------------------------- DOC-04 edges
def test_check_mode_detects_count_drift(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    outputs = {
        "backend": collector.RunOutput(returncode=0, report=GREEN_JUNIT),
        "vitest": collector.RunOutput(returncode=0, report=GREEN_VITEST),
    }
    suites = [suite_by_id("backend"), suite_by_id("vitest")]
    results = collector.run_suites(suites, canned_runner(outputs), repo_root=tmp_path, environ={})
    record = collector.build_record(results, machine=CANNED_MACHINE, commit=None, dirty=None, generated_at="2026-01-01T00:00:00Z")

    # equal counts pass, even when duration, commit, dirty and machine differ
    later = collector.build_record(
        [{**result, "duration_s": 99.0} for result in results],
        machine={**CANNED_MACHINE, "cpu": "Another CPU"},
        commit="0" * 40,
        dirty=True,
        generated_at="2027-01-01T00:00:00Z",
    )
    assert collector.check_record(record, later) == []

    def with_counts(changes: dict[str, dict[str, int]]) -> dict[str, object]:
        return {**record, "suites": [{**s, **changes.get(s["id"], {})} for s in record["suites"]]}

    assert collector.check_record(record, with_counts({"backend": {"passed": 2}})) == ["backend"]
    assert collector.check_record(record, with_counts({"vitest": {"collected": 5}})) == ["vitest"]
    both = with_counts({"backend": {"passed": 2}, "vitest": {"collected": 9}})
    assert collector.check_record(record, both) == ["backend", "vitest"]
    assert collector.check_record(record, {**record, "suites": record["suites"][:1]}) == ["vitest"]  # missing suite

    # a record that repeats a suite id, or is not test-counts/1, is refused
    with pytest.raises(ValueError):
        collector.check_record({**record, "suites": [record["suites"][0], record["suites"][0]]}, record)
    with pytest.raises(ValueError):
        collector.check_record({**record, "schema": "other/1"}, record)

    # the command line: re-runs only the recorded suites and exits 1 naming the drifted one
    path = collector.write_committed_json(tmp_path / "recorded.json", record)
    assert collector.main(["--repo-root", str(tmp_path), "--check", str(path)], runner=canned_runner(outputs), environ={}) == 0
    assert json.loads(capsys.readouterr().out)["drifted"] == []

    drifted = {
        **outputs,
        "vitest": collector.RunOutput(
            returncode=0,
            report=json.dumps({"numTotalTests": 5, "numPassedTests": 5, "numFailedTests": 0, "numPendingTests": 0, "success": True}).encode(),
        ),
    }
    assert collector.main(["--repo-root", str(tmp_path), "--check", str(path)], runner=canned_runner(drifted), environ={}) == 1
    error = json.loads(capsys.readouterr().err.strip().splitlines()[-1])
    assert error == {"error_code": "count_drift", "suites": ["vitest"]}

    assert collector.main(["--repo-root", str(tmp_path), "--check", str(tmp_path / "absent.json")], runner=canned_runner(outputs)) == 2


@pytest.mark.parametrize(
    ("suite_id", "output"),
    [
        ("backend", collector.RunOutput(returncode=0, report=None)),
        ("backend", collector.RunOutput(returncode=0, report=b"")),
        ("backend", collector.RunOutput(returncode=0, report=b"<testsuites><oops")),
        ("backend", collector.RunOutput(returncode=0, report=b'<testsuites><testsuite tests="0" errors="0" failures="0" skipped="0"/></testsuites>')),
        ("backend", collector.RunOutput(returncode=1, report=GREEN_JUNIT)),
        ("backend", collector.RunOutput(returncode=127, started=False)),
        ("experiments", collector.RunOutput(returncode=5, report=None)),
        ("vitest", collector.RunOutput(returncode=0, report=b"{}")),
        ("vitest", collector.RunOutput(returncode=1, report=None)),
        ("vitest", collector.RunOutput(returncode=0, report=json.dumps({"numTotalTests": 0, "numPassedTests": 0, "numFailedTests": 0, "numPendingTests": 0}).encode())),
        ("playwright", collector.RunOutput(returncode=0, report=b"")),
        ("playwright", collector.RunOutput(returncode=0, report=b'{"stats": {}}')),
        ("playwright", collector.RunOutput(returncode=0, report=json.dumps({"stats": {"expected": 0, "unexpected": 0}}).encode())),
    ],
)
def test_empty_or_missing_reporter_output_is_an_error(tmp_path: Path, suite_id: str, output: object) -> None:
    result = collector.run_suite(suite_by_id(suite_id), canned_runner({suite_id: output}), repo_root=tmp_path, environ={})

    assert result["errors"] >= 1
    assert result["collected"] == 0 or output == collector.RunOutput(returncode=1, report=GREEN_JUNIT)
    assert collector.gating_failed(result)
    assert result["honesty_level"] == "BLOCKED"
    assert result["conditions"]  # the reason is recorded


def test_missing_reporter_output_makes_the_run_fail(tmp_path: Path) -> None:
    outputs = green_outputs()
    outputs["backend"] = collector.RunOutput(returncode=0, report=None)

    code, out = run_main(tmp_path, outputs=outputs)

    assert code == 1  # the record is still written, with the error on the backend suite
    backend = next(suite for suite in json.loads(out.read_text(encoding="utf-8"))["suites"] if suite["id"] == "backend")
    assert backend["errors"] >= 1 and backend["collected"] == 0


EXPECTED_ORDER = (
    "wsi_ai",
    "backend",
    "experiments",
    "vitest",
    "tsc",
    "vite_build",
    "playwright",
    "ruff_gate",
    "ruff_backend_ruleset",
    "wsi_ai_ollama",
    "backend_ollama",
    "eval_env",
)


def test_suite_ids_unique_and_order_fixed(tmp_path: Path) -> None:
    ids = tuple(suite.id for suite in collector.SUITES)
    assert ids == EXPECTED_ORDER
    assert len(set(ids)) == len(ids)
    assert tuple(suite.id for suite in collector.selected_suites(False)) == EXPECTED_ORDER[:9]
    assert tuple(suite.id for suite in collector.selected_suites(True)) == EXPECTED_ORDER
    assert {suite.id for suite in collector.SUITES if suite.live} == {"wsi_ai_ollama", "backend_ollama", "eval_env"}
    assert [suite.id for suite in collector.SUITES if not suite.gating] == ["ruff_gate", "ruff_backend_ruleset"]

    skips = b"".join(
        b'<testcase name="t%d"><skipped message="%s"/></testcase>' % (index, reason)
        for index, reason in enumerate((b"zeta reason", b"alpha reason", b"alpha reason", b"middle reason"))
    )
    junit = b'<testsuites><testsuite errors="0" failures="0" skipped="4" tests="6"><testcase name="x"/><testcase name="y"/>' + skips + b"</testsuite></testsuites>"

    runs = []
    for name in ("first", "second"):
        (tmp_path / name).mkdir()
        code, out = run_main(tmp_path / name, "--with-live", outputs=green_outputs(junit))
        assert code == 0
        runs.append(json.loads(out.read_text(encoding="utf-8")))

    assert [suite["id"] for suite in runs[0]["suites"]] == list(EXPECTED_ORDER)

    def blocks(record: dict[str, object]) -> list[dict[str, object]]:
        return [{key: value for key, value in suite.items() if key != "duration_s"} for suite in record["suites"]]

    assert blocks(runs[0]) == blocks(runs[1])
    wsi_ai = runs[0]["suites"][0]
    assert list(wsi_ai["skip_reasons"]) == ["alpha reason", "middle reason", "zeta reason"]
    assert wsi_ai["skip_reasons"] == {"alpha reason": 2, "middle reason": 1, "zeta reason": 1}


# --------------------------------------------------------------------------- ports, live flag, exit codes, honesty
def test_playwright_ports_are_checked_before_the_suite_starts(tmp_path: Path) -> None:
    assert collector.PLAYWRIGHT_PORTS == (8000, 8001, 4173, 4174)
    assert suite_by_id("playwright").ports == collector.PLAYWRIGHT_PORTS

    def never(_request: object) -> object:
        raise AssertionError("Playwright must not start while a port is busy")

    busy = {8001, 4173}
    result = collector.run_suite(suite_by_id("playwright"), never, repo_root=tmp_path, environ={}, port_probe=lambda port: port in busy)

    assert result["errors"] == 1 and result["collected"] == 0 and collector.gating_failed(result)
    assert "port 8001 is busy" in result["conditions"] and "port 4173 is busy" in result["conditions"]
    assert "port 8000 is busy" not in result["conditions"] and "port 4174 is busy" not in result["conditions"]

    free = collector.run_suite(
        suite_by_id("playwright"),
        canned_runner({"playwright": collector.RunOutput(returncode=0, report=GREEN_PLAYWRIGHT)}),
        repo_root=tmp_path,
        environ={},
        port_probe=no_busy_port,
    )
    assert (free["collected"], free["passed"], free["errors"]) == (5, 5, 0)
    assert free["command"] == "PLAYWRIGHT_JSON_OUTPUT_NAME=$TMP/playwright.json npx playwright test --reporter=json"


def test_default_port_probe_connects_without_holding_a_port() -> None:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        assert collector.default_port_probe(port) is True
    assert collector.default_port_probe(port) is False


def test_with_live_adds_the_live_suites_and_exit_codes_follow_gating(tmp_path: Path) -> None:
    (tmp_path / "default").mkdir()
    default_code, default_out = run_main(tmp_path / "default")
    assert default_code == 0
    default_ids = [suite["id"] for suite in json.loads(default_out.read_text(encoding="utf-8"))["suites"]]
    assert default_ids == list(EXPECTED_ORDER[:9])

    (tmp_path / "live").mkdir()
    live_code, live_out = run_main(tmp_path / "live", "--with-live")
    live = {suite["id"]: suite for suite in json.loads(live_out.read_text(encoding="utf-8"))["suites"]}
    assert live_code == 0 and list(live) == list(EXPECTED_ORDER)
    assert live["wsi_ai_ollama"]["command"] == "python -m pytest -m ollama --junitxml=$TMP/wsi_ai_ollama.xml"
    assert live["eval_env"]["command"] == "python -m pytest tests/test_eval_nli_mdeberta.py --junitxml=$TMP/eval_env.xml"
    assert live["ruff_backend_ruleset"]["gating"] is False

    # the interpreter of the eval environment is used for eval_env only
    runner = canned_runner(green_outputs())
    collector.run_suites(collector.selected_suites(True), runner, repo_root=tmp_path, environ={}, port_probe=no_busy_port)
    interpreters = {request.suite_id: request.argv[0] for request in runner.seen}
    assert interpreters["eval_env"] == str(tmp_path / "experiments" / ".venv-eval" / "bin" / "python")
    assert interpreters["backend"] == sys.executable
    assert interpreters["vitest"] == "npx"

    # a failing gating suite exits 1; the same failure in the non-gating count does not
    (tmp_path / "failing").mkdir()
    failing = green_outputs()
    failing["vitest"] = collector.RunOutput(returncode=1, report=(FIXTURES / "vitest.json").read_bytes())
    assert run_main(tmp_path / "failing", outputs=failing)[0] == 1
    (tmp_path / "nongating").mkdir()
    nongating = green_outputs()
    nongating["ruff_backend_ruleset"] = collector.RunOutput(returncode=2)
    assert run_main(tmp_path / "nongating", outputs=nongating)[0] == 0


def test_honesty_levels_follow_skips_and_active_test_doubles(tmp_path: Path) -> None:
    def level(junit: bytes, environ: Mapping[str, str]) -> tuple[str, str]:
        output = collector.RunOutput(returncode=0, report=junit)
        result = collector.run_suite(suite_by_id("backend"), canned_runner({"backend": output}), repo_root=tmp_path, environ=environ)
        return result["honesty_level"], result["conditions"]

    assert level(GREEN_JUNIT, {}) == ("REAL-VERIFIED", "")
    skipped = b'<testsuite errors="0" failures="0" skipped="1" tests="2"><testcase name="a"/><testcase name="b"><skipped message="no real model"/></testcase></testsuite>'
    assert level(skipped, {})[0] == "SYNTHETIC-TESTED"
    honesty, conditions = level(GREEN_JUNIT, {"WSI_ALLOW_FAKE_LLM": "1", "WSI_LLM_PROVIDER": "fake"})
    assert honesty == "SYNTHETIC-TESTED"
    assert "WSI_ALLOW_FAKE_LLM" in conditions and "WSI_LLM_PROVIDER" in conditions and "fake" not in conditions.replace("FAKE", "")


def test_skips_without_a_reason_are_counted_as_unreported(tmp_path: Path) -> None:
    output = collector.RunOutput(returncode=0, report=(FIXTURES / "vitest.json").read_bytes())
    result = collector.run_suite(suite_by_id("vitest"), canned_runner({"vitest": output}), repo_root=tmp_path, environ={})
    assert result["skipped"] == 3
    assert result["skip_reasons"] == {collector.SKIP_REASON_UNREPORTED: 3}


# --------------------------------------------------------------------------- skip-reason normalisation and machine block
def test_skip_reasons_are_normalized_and_guard_clean(tmp_path: Path) -> None:
    import tempfile
    from xml.sax.saxutils import escape

    gdc = "0a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d"
    barcode = "TCGA-AB-1234"
    internal = "slide_0123456789abcdef"
    tail = "x" * 300
    messages = [
        f"needs the real corpus at {REPO_ROOT}/data/knowledge/raw/{gdc} and then {tail}",
        f"see {REPO_ROOT}/docs/guide.md for setup",
        f"scratch {Path(tempfile.gettempdir())}/p18/scan.txt missing",
        "library /opt/vendor/lib/engine.so missing",
        f"cohort {barcode} {internal} job_0123456789abcdef",
        "docs at https://example.org/guide are not available",
        "   spaced \t out \n reason   ",
    ]
    xml = (
        f'<testsuites><testsuite errors="0" failures="0" skipped="{len(messages)}" tests="{len(messages) + 1}">'
        + '<testcase name="ok"/>'
        + "".join(f'<testcase name="t{i}"><skipped message="{escape(text, {chr(34): "&quot;"})}"/></testcase>' for i, text in enumerate(messages))
        + "</testsuite></testsuites>"
    ).encode()

    result = collector.run_suite(
        suite_by_id("backend"),
        canned_runner({"backend": collector.RunOutput(returncode=0, report=xml)}),
        repo_root=REPO_ROOT,
        environ={},
    )

    reasons = result["skip_reasons"]
    assert sum(reasons.values()) == len(messages) and list(reasons) == sorted(reasons)
    assert all(len(key) <= collector.SKIP_REASON_MAX_CHARS for key in reasons)
    joined = "\n".join(reasons)
    for leaked in (str(REPO_ROOT), gdc, barcode, internal, "job_0123456789abcdef", "https://", "/opt/vendor", tail):
        assert leaked not in joined
    assert "see $REPO/docs/guide.md for setup" in reasons
    assert "scratch $TMP/p18/scan.txt missing" in reasons
    assert "library [path] missing" in reasons
    assert "cohort [id] [id] [id]" in reasons
    assert "docs at [url] are not available" in reasons
    assert "spaced out reason" in reasons
    long_key = next(key for key in reasons if key.startswith("needs the real corpus at"))
    assert len(long_key) == collector.SKIP_REASON_MAX_CHARS

    record = collector.build_record([result], machine=CANNED_MACHINE, commit=None, dirty=None, generated_at="2026-01-01T00:00:00Z")
    collector.write_committed_json(tmp_path / "test-counts.json", record)  # the committed-JSON guard accepts every key


def test_normalize_skip_reason_never_raises_on_leftover_absolute_paths() -> None:
    roots = collector.normalizing_roots(REPO_ROOT)
    assert collector.normalize_skip_reason(f"{REPO_ROOT}/a/b.py:3 and /usr/bin/python3 and /etc/x/y", roots) == "$REPO/a/b.py:3 and [path] and [path]"
    assert collector.normalize_skip_reason("", roots) == ""


def test_normalize_skip_reason_drops_artifact_file_extension_tokens() -> None:
    """18-30: the 18-03 hygiene scan (experiments spikelib) rejects a key with an artifact token such as ``.svs``, so no key keeps one."""
    roots = collector.normalizing_roots(REPO_ROOT)
    assert collector.normalize_skip_reason("No genuine .svs file in /usr/data/raw", roots) == "No genuine svs file in [path]"
    assert collector.normalize_skip_reason("needs a real .svs and encoder weights", roots) == "needs a real svs and encoder weights"
    artifact = re.compile(r"\.(?:svs|tif|tiff|csv|h5|pt|safetensors|part)(?![A-Za-z0-9_])", re.IGNORECASE)
    for text in ("cache.h5 and weights.pt and slide.TIFF missing", "partial .part file", "labels.csv absent", "plain text, no token"):
        assert not artifact.search(collector.normalize_skip_reason(text, roots)), text
    assert collector.normalize_skip_reason("plain text, no token", roots) == "plain text, no token"
    assert collector.normalize_skip_reason("see .gitignore and v1.0 notes", roots) == "see .gitignore and v1.0 notes"


def test_machine_info_has_hardware_names_only(tmp_path: Path) -> None:
    proc = tmp_path / "proc"
    proc.mkdir()
    (proc / "cpuinfo").write_text("processor\t: 0\nmodel name\t: Fake CPU  9000 @ 3.0GHz\n", encoding="utf-8")
    (proc / "meminfo").write_text("MemTotal:       16777216 kB\nMemFree: 1 kB\n", encoding="utf-8")
    release = tmp_path / "os-release"
    release.write_text('NAME="Fake"\nPRETTY_NAME="Fake OS 1.0"\n', encoding="utf-8")

    info = collector.machine_info(proc=proc, os_release=release, smi=lambda: "Fake GPU 3050, 595.91\n")
    assert list(info) == ["cpu", "ram_gib", "gpu", "driver", "os"]
    assert info["cpu"] == "Fake CPU 9000 @ 3.0GHz"
    assert info["ram_gib"] == 16.0
    assert (info["gpu"], info["driver"]) == ("Fake GPU 3050", "595.91")
    assert info["os"].startswith("Fake OS 1.0 (kernel ")

    without_gpu = collector.machine_info(proc=proc, os_release=release, smi=lambda: None)
    assert (without_gpu["gpu"], without_gpu["driver"]) == ("none", None)

    # the real host: no host or user name in the block, and the committed-JSON guard accepts it
    import getpass
    import socket

    real = collector.machine_info()
    text = json.dumps(real)
    for name in (socket.gethostname(), getpass.getuser()):
        if len(name) >= 4:
            assert name not in text
    collector.write_committed_json(
        tmp_path / "machine.json",
        collector.build_record([], machine=real, commit=None, dirty=None, generated_at="2026-01-01T00:00:00Z"),
    )
