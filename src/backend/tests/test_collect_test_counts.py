"""The test-count collector ``scripts/collect_test_counts.py`` (Phase 18, D-47; DOC-04).

Every test injects canned reporter output through the ``runner`` seam; no suite is run.  The reporter fixtures under
``tests/fixtures/test_counts/`` are small and carry no absolute path, user name, slide id or TCGA barcode.
"""

from __future__ import annotations

import importlib.util
import json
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
