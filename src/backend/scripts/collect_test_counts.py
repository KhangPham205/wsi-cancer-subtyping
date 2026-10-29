"""Test-count collector (Phase 18, D-47; DOC-04): suite counts come from reporter files, never from prose.

Runs the repository's suites one after the other, each with a machine-readable reporter, and writes the record
``docs/test-counts.json`` (schema ``test-counts/1``) through :func:`wsi_ai.committed_json.write_committed_json`:

* pytest with ``--junitxml`` for ``wsi_ai`` (``src/ai``, run alone), ``backend`` and ``experiments``;
* ``npx vitest run --reporter=json --outputFile`` and ``npx playwright test --reporter=json`` (its field names are
  assumption A2 of the research: a missing field is an error, never a zero);
* ``npx tsc --noEmit`` and ``npx vite build`` (status only), the ruff gate of D-17 (:data:`RUFF_GATE_ARGV`, with the
  user-approved engine.py exemption) and the non-gating backend-ruleset count (:data:`RUFF_RULESET_ARGV`);
* with ``--with-live``: ``pytest -m ollama`` in ``src/ai`` and ``src/backend`` (the marker is the gate, R-33) and the
  Phase 17 eval-env suite;
* nothing is read from console text: a suite whose reporter output is missing, empty or unparsable is recorded with
  ``errors >= 1`` and makes the run fail, and ``collected == 0`` is never reported as green.

``--check PATH`` re-runs the suites of an existing record and compares ``collected`` and ``passed`` per suite id exactly
(exit 1 naming the drifted suites); it is used after the final commit because at generation time the recorded commit is
the parent and ``dirty`` is true.

Exit codes: ``0`` every gating suite passed (or the check found no drift); ``1`` a gating suite failed or errored (or the
check found drift); ``2`` usage error, unreadable record or a refused payload.  The error line on stderr is JSON and
never echoes a path or report text.

Rules this module keeps:

* **Commands are recorded without host details.**  The interpreter is the bare word ``python``, the report file is
  ``$TMP/<name>`` and every ``cwd`` is relative to the repository root, so the committed record carries no absolute path.
* **Machine block**: cpu model, RAM, GPU name, driver and OS only; never a host or user name.
* **Skip reasons are normalised before they become a key** (:func:`normalize_skip_reason`): host roots become
  ``$REPO``/``$DATA_ROOT``/``$TMP``, leftover absolute paths ``[path]``, internal ids, TCGA barcodes and GDC UUIDs
  ``[id]``, whitespace collapses and the text is cut to 160 characters, so the committed-JSON guard never refuses a
  record late (D-05a, R-43).
* **Fixed order**: ``suites`` follow :data:`SUITES`; ``skip_reasons`` keys are sorted, so two runs with equal counts give
  identical suites blocks apart from ``duration_s`` (the record's ``generated_at`` and ``commit`` differ as well).

Torch-free: standard library plus ``wsi_ai.committed_json``, ``wsi_ai.privacy`` and ``wsi_ai.runtime.paths``.  The
repository root comes from ``--repo-root`` or ``wsi_ai.runtime.paths.repo_root()``, never from the current directory.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import re
import socket
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from wsi_ai.committed_json import (
    GitState,
    active_test_doubles,
    git_state,
    placeholderize,
    write_committed_json,
)
from wsi_ai.privacy import (
    GDC_UUID,
    PATH_LIKE,
    TCGA_BARCODE,
    URL_OR_DOI,
    scan_committed_json,
)
from wsi_ai.runtime import paths as runtime_paths

SCHEMA = "test-counts/1"
DEFAULT_OUT_RELATIVE = Path("docs") / "test-counts.json"
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

#: Placeholder inside :attr:`Suite.argv` and :attr:`Suite.env` that the runner replaces by the report file path.
REPORT_TOKEN = "{report}"

#: Longest skip reason kept as a ``skip_reasons`` key (D-05a).
SKIP_REASON_MAX_CHARS = 160

#: Key under which skips without a reason in the reporter output are counted.
SKIP_REASON_UNREPORTED = "reason not reported by the reporter"

#: Ports the Playwright globalSetup binds (two backends and two previews); all four must be free first (F-11).
PLAYWRIGHT_PORTS = (8000, 8001, 4173, 4174)

#: Reporters that count tests (a status suite is read from its exit status, a ruff suite from its findings).
_TEST_REPORTERS = frozenset({"junit", "vitest", "playwright"})

#: Honesty vocabulary entries this script assigns (a subset of ``wsi_ai.evaluation.run_manifest.HONESTY_LEVELS``).
HONESTY_REAL = "REAL-VERIFIED"
HONESTY_SYNTHETIC = "SYNTHETIC-TESTED"
HONESTY_BLOCKED = "BLOCKED"

#: Internal ids the repository mints (``wsi_ai.privacy.INTERNAL_ID`` plus the patient pseudonym and config ids).
_INTERNAL_ID = re.compile(
    r"(?<![A-Za-z0-9])(?:slide|pat|inf|feat|idx|rcfg|gcfg|job|ext)_[0-9a-f]{16}(?![A-Za-z0-9])"
)


class ReportError(ValueError):
    """A reporter output is missing, empty, unparsable or inconsistent; the message never echoes report text."""


@dataclass(frozen=True)
class Counts:
    """What one reporter output says about one suite run."""

    collected: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    skip_messages: tuple[str, ...] = ()
    note: str = ""
    info: str = ""


@dataclass(frozen=True)
class Suite:
    """One suite: where it runs, what it runs and how its outcome is read.

    ``argv[0]`` is the bare word ``python`` for a Python suite; the runner resolves it to the interpreter that
    runs this script (``interpreter="self"``).  ``REPORT_TOKEN`` in ``argv`` or ``env`` stands for the reporter file.
    """

    id: str
    cwd: str
    argv: tuple[str, ...]
    reporter: str
    gating: bool = True
    live: bool = False
    interpreter: str = "self"
    env: tuple[tuple[str, str], ...] = ()
    ports: tuple[int, ...] = ()
    conditions: str = ""

    @property
    def report_name(self) -> str | None:
        """File name of the reporter output, ``None`` for a suite that is read from its exit status."""
        extension = _REPORT_EXTENSIONS.get(self.reporter)
        return None if extension is None else f"{self.id}.{extension}"


_REPORT_EXTENSIONS = {"junit": "xml", "vitest": "json", "playwright": "json"}

#: Approved deviation, user decision 1 (user-approved 2026-10-21) to D-17: the D-17 lint gate command plus one
#: ``--per-file-ignores`` per rule code for ``generation/safety/engine.py``.  Ruff 0.16.8 rejects a comma-joined code
#: list after the colon (exit 2, "Expected <FilePattern>:<RuleCode> pattern"), so every ``PATH:CODE`` value is its own
#: string literal.  The tuple is the one gate command: DEV_GUIDE (18-25) and the lint plans (18-17, 18-18) quote it.
RUFF_GATE_ARGV: tuple[str, ...] = (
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
    "src/ai/wsi_ai/generation/safety/engine.py:F401",
    "--per-file-ignores",
    "src/ai/wsi_ai/generation/safety/engine.py:F841",
    "src/ai/wsi_ai",
    "src/backend/app",
    "src/backend/scripts",
    "experiments",
)

#: Why the gate exempts that one file (user decision 1, 2026-10-21): not editing it keeps every hash pin intact.
RUFF_GATE_EXEMPTION_REASON = (
    "generation/safety/engine.py holds one unused import (F401) and one unused exception name (F841); the file is "
    "hash-pinned through RULESET_SHA256 and tests/fixtures/generation/version_pins.json, so removing them would change "
    "the ruleset hash (and the ins_/ans_/gcfg_ identities derived from it). The exemption makes no semantic change, "
    "needs no U-7 version bump and keeps Phase 17's freeze closed."
)

#: The non-gating backend-ruleset count recorded next to the gate (D-17).
RUFF_RULESET_ARGV: tuple[str, ...] = (
    "python",
    "-m",
    "ruff",
    "check",
    "--isolated",
    "--select",
    "E,F,I,B,UP,W",
    "--ignore",
    "E501",
    "src/ai/wsi_ai",
    "src/backend/app",
    "src/backend/scripts",
    "experiments",
)

#: ``--output-format json`` is what the recorder adds to read the findings from machine output.
_RUFF_JSON = ("--output-format", "json")

#: Every suite in the fixed D-47 order: the default suites first, then the ``--with-live`` suites.
SUITES: tuple[Suite, ...] = (
    Suite(
        id="wsi_ai",
        cwd="src/ai",
        argv=("python", "-m", "pytest", f"--junitxml={REPORT_TOKEN}"),
        reporter="junit",
        conditions="run alone: load-sensitive timing tests",
    ),
    Suite(
        id="backend",
        cwd="src/backend",
        argv=("python", "-m", "pytest", f"--junitxml={REPORT_TOKEN}"),
        reporter="junit",
    ),
    Suite(
        id="experiments",
        cwd="experiments",
        argv=("python", "-m", "pytest", "tests", f"--junitxml={REPORT_TOKEN}"),
        reporter="junit",
    ),
    Suite(
        id="vitest",
        cwd="src/frontend",
        argv=("npx", "vitest", "run", "--reporter=json", f"--outputFile={REPORT_TOKEN}"),
        reporter="vitest",
    ),
    Suite(id="tsc", cwd="src/frontend", argv=("npx", "tsc", "--noEmit"), reporter="status"),
    Suite(id="vite_build", cwd="src/frontend", argv=("npx", "vite", "build"), reporter="status"),
    Suite(
        id="playwright",
        cwd="src/frontend",
        argv=("npx", "playwright", "test", "--reporter=json"),
        reporter="playwright",
        env=(("PLAYWRIGHT_JSON_OUTPUT_NAME", REPORT_TOKEN),),
        ports=PLAYWRIGHT_PORTS,
        conditions="needs the dist of vite_build; ports 8000, 8001, 4173 and 4174 must be free",
    ),
    Suite(
        id="ruff_gate",
        cwd=".",
        argv=(*RUFF_GATE_ARGV, *_RUFF_JSON),
        reporter="ruff",
        gating=False,
        conditions=(
            "D-17 gate with the user-approved engine.py exemption (user decision 1, 2026-10-21); recorded non-gating "
            "as a deviation (2026-10-28 de-scope: the lint clean-up plans 18-17/18-18/18-19/18-33 are deferred and the "
            "gate has findings), the findings count stays in the record"
        ),
    ),
    Suite(
        id="ruff_backend_ruleset",
        cwd=".",
        argv=(*RUFF_RULESET_ARGV, *_RUFF_JSON),
        reporter="ruff",
        gating=False,
        conditions="non-gating count with the backend rule set",
    ),
    Suite(
        id="wsi_ai_ollama",
        cwd="src/ai",
        argv=("python", "-m", "pytest", "-m", "ollama", f"--junitxml={REPORT_TOKEN}"),
        reporter="junit",
        live=True,
        conditions="needs a live local Ollama with the pinned model (R-33: the marker is the gate)",
    ),
    Suite(
        id="backend_ollama",
        cwd="src/backend",
        argv=("python", "-m", "pytest", "-m", "ollama", f"--junitxml={REPORT_TOKEN}"),
        reporter="junit",
        live=True,
        conditions="needs a live local Ollama with the pinned model (R-33: the marker is the gate)",
    ),
    Suite(
        id="eval_env",
        cwd="src/ai",
        argv=("python", "-m", "pytest", "tests/test_eval_nli_mdeberta.py", f"--junitxml={REPORT_TOKEN}"),
        reporter="junit",
        live=True,
        interpreter="eval",
        conditions="Phase 17 eval-env suite, run with the eval environment's interpreter",
    ),
)

#: Interpreter of the Phase 17 evaluation environment, relative to the repository root.
EVAL_PYTHON_RELATIVE = Path("experiments") / ".venv-eval" / "bin" / "python"


def selected_suites(with_live: bool) -> tuple[Suite, ...]:
    """The suites of a run: the default suites, plus the live ones with ``--with-live``."""
    return tuple(suite for suite in SUITES if with_live or not suite.live)


# --------------------------------------------------------------------------- reporter parsers
def _int_attribute(element: ET.Element, name: str) -> int:
    raw = element.get(name, "0")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ReportError(f"junit attribute {name!r} is not an integer") from exc
    if value < 0:
        raise ReportError(f"junit attribute {name!r} is negative")
    return value


def _skip_message(element: ET.Element) -> str:
    message = element.get("message")
    if message:
        return message
    lines = (element.text or "").strip().splitlines()
    return lines[0] if lines else ""


def parse_junit(xml_bytes: bytes) -> Counts:
    """Counts of a pytest ``--junitxml`` file (stdlib ElementTree; the file is generated locally, never downloaded).

    ``collected`` is the sum of ``tests`` over the top-level ``testsuite`` elements, ``passed`` is what remains after
    failures, errors and skips.  The ``message`` of every ``<skipped>`` element is kept raw in ``skip_messages``.
    Raises :class:`ReportError` for empty or unparsable input and for counts that do not add up.
    """
    if not xml_bytes or not xml_bytes.strip():
        raise ReportError("the junit report is empty")
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ReportError("the junit report is not well-formed XML") from exc
    suites = [root] if root.tag == "testsuite" else root.findall("testsuite")
    if not suites:
        raise ReportError("the junit report holds no testsuite element")
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    for suite in suites:
        for name in totals:
            totals[name] += _int_attribute(suite, name)
    passed = totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
    if passed < 0:
        raise ReportError("the junit counts are inconsistent (failures, errors and skips exceed tests)")
    return Counts(
        collected=totals["tests"],
        passed=passed,
        failed=totals["failures"],
        skipped=totals["skipped"],
        errors=totals["errors"],
        skip_messages=tuple(_skip_message(element) for element in root.iter("skipped")),
    )


def _json_document(raw: bytes | None, what: str) -> dict[str, object]:
    if raw is None:
        raise ReportError(f"the {what} reporter wrote no output")
    if not raw.strip():
        raise ReportError(f"the {what} report is empty")
    try:
        document = json.loads(raw)
    except ValueError as exc:
        raise ReportError(f"the {what} report is not valid JSON") from exc
    if not isinstance(document, dict):
        raise ReportError(f"the {what} report is not a JSON object")
    return document


def _count_field(document: Mapping[str, object], key: str) -> int | None:
    """A non-negative integer field, or ``None`` when it is missing or not an integer (booleans are not counts)."""
    value = document.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        return None
    return value


def parse_vitest_json(raw: bytes | None) -> Counts:
    """Counts of ``vitest run --reporter=json``: ``numTotalTests``, ``numPassedTests``, ``numFailedTests``, ``numPendingTests``.

    ``numTodoTests`` (optional) counts as skipped.  A missing required field raises :class:`ReportError`; a failed test
    file without a failed test (an import error) and ``success: false`` without any failure are errors.  vitest's JSON
    has no skip reasons, so they are counted as unreported.
    """
    document = _json_document(raw, "vitest")
    required = {key: _count_field(document, key) for key in ("numTotalTests", "numPassedTests", "numFailedTests", "numPendingTests")}
    missing = [key for key, value in required.items() if value is None]
    if missing:
        raise ReportError("the vitest report lacks " + ", ".join(missing))
    total, passed = int(required["numTotalTests"]), int(required["numPassedTests"])  # type: ignore[arg-type]
    failed, pending = int(required["numFailedTests"]), int(required["numPendingTests"])  # type: ignore[arg-type]
    skipped = pending + (_count_field(document, "numTodoTests") or 0)
    failed_files = _count_field(document, "numFailedTestSuites") or 0
    errors = failed_files if failed == 0 else 0
    if errors == 0 and failed == 0 and document.get("success") is False:
        errors = 1
    info = "" if passed + failed + skipped == total else f"counts do not add up: {passed + failed + skipped} of {total}"
    return Counts(collected=total, passed=passed, failed=failed, skipped=skipped, errors=errors, info=info)


def _playwright_skip_messages(document: Mapping[str, object]) -> tuple[str, ...]:
    """Descriptions of ``skip`` annotations of skipped tests; tolerant of any missing level."""
    messages: list[str] = []

    def walk(suites: object) -> None:
        if not isinstance(suites, list):
            return
        for suite in suites:
            if not isinstance(suite, dict):
                continue
            for spec in suite.get("specs") or []:
                for test in (spec.get("tests") or []) if isinstance(spec, dict) else []:
                    if not isinstance(test, dict) or test.get("status") != "skipped":
                        continue
                    for note in test.get("annotations") or []:
                        if isinstance(note, dict) and note.get("type") == "skip" and note.get("description"):
                            messages.append(str(note["description"]))
            walk(suite.get("suites"))

    walk(document.get("suites"))
    return tuple(messages)


def parse_playwright_json(raw: bytes | None) -> Counts:
    """Counts of ``playwright test --reporter=json`` (``stats.expected/unexpected/flaky/skipped``; assumption A2).

    ``expected`` and ``unexpected`` are required, ``flaky`` and ``skipped`` default to 0; a missing ``stats`` object or
    required field gives ``errors=1`` and ``collected=0`` with a note, never zeros-as-green.  ``unexpected`` and ``flaky``
    count as failed.  Every entry of the top-level ``errors`` list (a failed global setup) is an error.
    """
    document = _json_document(raw, "playwright")
    errors = document.get("errors")
    run_errors = len(errors) if isinstance(errors, list) else 0
    stats = document.get("stats")
    if not isinstance(stats, dict):
        return Counts(errors=max(run_errors, 1), note="the playwright report has no stats object")
    expected, unexpected = _count_field(stats, "expected"), _count_field(stats, "unexpected")
    if expected is None or unexpected is None:
        return Counts(errors=max(run_errors, 1), note="the playwright stats lack expected or unexpected")
    flaky, skipped = _count_field(stats, "flaky") or 0, _count_field(stats, "skipped") or 0
    return Counts(
        collected=expected + unexpected + flaky + skipped,
        passed=expected,
        failed=unexpected + flaky,
        skipped=skipped,
        errors=run_errors,
        skip_messages=_playwright_skip_messages(document),
    )


# --------------------------------------------------------------------------- skip-reason normalisation
def _swap_roots(text: str, roots: Mapping[str, Path]) -> str:
    """Replace each root by its placeholder (longest first) without raising on leftover absolute paths."""
    pairs: dict[str, str] = {}
    for placeholder, root in roots.items():
        for candidate in (Path(root), Path(root).resolve()):
            spelled = candidate.as_posix().rstrip("/")
            if spelled:
                pairs.setdefault(spelled, placeholder)
    if not pairs:
        return text
    mapping = dict(pairs)
    alternatives = "|".join(re.escape(root) for root in sorted(pairs, key=lambda item: (-len(item), item)))
    pattern = re.compile(rf"(?<![\w./\-])(?:{alternatives})(?![\w\-])")
    return pattern.sub(lambda match: mapping[match.group(0)], text)


#: Artifact file extension tokens the strictest committed-JSON scan (experiments spikelib, 18-03) rejects anywhere in a string;
#: ``wsi_ai.privacy.PATH_LIKE`` is anchored and lets a bare ``.svs`` through, so the extension loses its dot here.
_ARTIFACT_EXTENSION = re.compile(r"\.(?=(?:svs|tif|tiff|csv|h5|pt|safetensors|part)(?![A-Za-z0-9_]))", re.IGNORECASE)

_ABSOLUTE_TOKEN = re.compile(r"(?<![\w$./~\-])/(?!api/)[A-Za-z0-9._~@%+\-]+(?:/[A-Za-z0-9._~@%+\-]+)+/?")


def normalize_skip_reason(text: str, roots: Mapping[str, Path]) -> str:
    """The committed-record spelling of one skip message (D-05a, R-43).

    Host roots (*roots*: placeholder to absolute directory, e.g. ``$REPO``, ``$DATA_ROOT``, ``$TMP``) become their
    placeholders through :func:`wsi_ai.committed_json.placeholderize`; an absolute path that remains becomes ``[path]``
    instead of raising.  Internal ids, TCGA barcodes and GDC UUIDs become ``[id]``, URLs ``[url]`` and any other
    path-like token ``[path]``; the dot of an artifact extension token (``.svs``, ``.csv``, ...) is dropped; whitespace collapses and the result is cut to :data:`SKIP_REASON_MAX_CHARS` characters.
    """
    try:
        swapped = placeholderize(text, roots)
    except ValueError:
        swapped = _ABSOLUTE_TOKEN.sub("[path]", _swap_roots(text, roots))
    swapped = _INTERNAL_ID.sub("[id]", swapped)
    swapped = TCGA_BARCODE.sub("[id]", swapped)
    swapped = GDC_UUID.sub("[id]", swapped)
    swapped = URL_OR_DOI.sub("[url]", swapped)
    tokens = ["[path]" if PATH_LIKE.search(token) else token for token in swapped.split()]
    cleaned = " ".join(_ARTIFACT_EXTENSION.sub(" ", " ".join(tokens)).split())[:SKIP_REASON_MAX_CHARS]
    if scan_committed_json(cleaned):
        return "[redacted]"
    return cleaned


def normalizing_roots(repo_root: Path) -> dict[str, Path]:
    """The roots :func:`normalize_skip_reason` replaces for a run in *repo_root*."""
    return {"$REPO": repo_root, "$DATA_ROOT": repo_root / "data", "$TMP": Path(tempfile.gettempdir())}


# --------------------------------------------------------------------------- running a suite
@dataclass(frozen=True)
class RunRequest:
    """What a :data:`Runner` is asked to run: the resolved argv, the working directory, the environment and the report file."""

    suite_id: str
    argv: tuple[str, ...]
    cwd: Path
    env: Mapping[str, str]
    report_path: Path | None


@dataclass(frozen=True)
class RunOutput:
    """What a runner returns: the exit status, stdout and the bytes of the report file (``None`` when it was not written)."""

    returncode: int
    stdout: bytes = b""
    report: bytes | None = None
    started: bool = True


Runner = Callable[[RunRequest], RunOutput]


def subprocess_runner(request: RunRequest) -> RunOutput:
    """Run *request* as a subprocess (argv only, no shell) and read its report file afterwards."""
    try:
        completed = subprocess.run(
            list(request.argv),
            cwd=str(request.cwd),
            env=dict(request.env),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except OSError:
        return RunOutput(returncode=127, started=False)
    report: bytes | None = None
    if request.report_path is not None:
        try:
            report = request.report_path.read_bytes()
        except OSError:
            report = None
    return RunOutput(returncode=completed.returncode, stdout=completed.stdout, report=report)


def default_port_probe(port: int) -> bool:
    """True when something accepts connections on ``127.0.0.1:port``; a connect attempt, so no port is ever held."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


PortProbe = Callable[[int], bool]


def command_text(suite: Suite) -> str:
    """The recorded command: environment prefix, bare ``python``, the report as ``$TMP/<name>``."""
    report = f"$TMP/{suite.report_name}" if suite.report_name else ""
    parts = [f"{key}={value.replace(REPORT_TOKEN, report)}" for key, value in suite.env]
    parts.extend(item.replace(REPORT_TOKEN, report) for item in suite.argv)
    return " ".join(parts)


def _resolve_request(suite: Suite, repo_root: Path, environ: Mapping[str, str], scratch: Path) -> RunRequest:
    report_path = scratch / suite.report_name if suite.report_name else None
    report = str(report_path) if report_path is not None else ""
    argv = [item.replace(REPORT_TOKEN, report) for item in suite.argv]
    if argv and argv[0] == "python":
        argv[0] = str(repo_root / EVAL_PYTHON_RELATIVE) if suite.interpreter == "eval" else sys.executable
    env = dict(environ)
    env.update({key: value.replace(REPORT_TOKEN, report) for key, value in suite.env})
    return RunRequest(
        suite_id=suite.id,
        argv=tuple(argv),
        cwd=repo_root / suite.cwd,
        env=env,
        report_path=report_path,
    )


def _check_test_counts(counts: Counts, output: RunOutput) -> Counts:
    """Nothing counted, or a non-zero exit status the report does not explain, is an error, never a silent pass."""
    if counts.collected == 0:
        return replace(counts, errors=max(counts.errors, 1), note=counts.note or "the suite collected no tests")
    if output.returncode != 0 and counts.failed + counts.errors == 0:
        return replace(counts, errors=1, note="the exit status is non-zero but the report records no failure")
    return counts


def _read_junit(suite: Suite, output: RunOutput) -> Counts:
    if output.report is None:
        raise ReportError("the junit reporter wrote no output")
    return parse_junit(output.report)


def _read_vitest(suite: Suite, output: RunOutput) -> Counts:
    return parse_vitest_json(output.report)


def _read_playwright(suite: Suite, output: RunOutput) -> Counts:
    return parse_playwright_json(output.report)


def _read_status(suite: Suite, output: RunOutput) -> Counts:
    """One check, read from the exit status only (tsc, vite build)."""
    if output.returncode == 0:
        return Counts(collected=1, passed=1)
    return Counts(collected=1, failed=1, info=f"exit status {output.returncode}")


def _read_ruff(suite: Suite, output: RunOutput) -> Counts:
    """One check, read from ruff's JSON findings; the exit status and the findings must agree."""
    if output.returncode not in (0, 1):
        raise ReportError(f"ruff exited with status {output.returncode}")
    try:
        findings = json.loads(output.stdout or b"")
    except ValueError as exc:
        raise ReportError("the ruff output is not valid JSON") from exc
    if not isinstance(findings, list):
        raise ReportError("the ruff output is not a JSON list")
    if (len(findings) == 0) != (output.returncode == 0):
        raise ReportError("the ruff exit status and its findings disagree")
    clean = not findings
    return Counts(collected=1, passed=int(clean), failed=int(not clean), info=f"findings={len(findings)}")


#: Reporter name to the function that turns a run into counts; raising :class:`ReportError` means "unreadable".
_READERS: dict[str, Callable[[Suite, RunOutput], Counts]] = {
    "junit": _read_junit,
    "vitest": _read_vitest,
    "playwright": _read_playwright,
    "status": _read_status,
    "ruff": _read_ruff,
}


def _count_run(suite: Suite, output: RunOutput) -> Counts:
    if not output.started:
        return Counts(errors=1, note="the command could not be started")
    try:
        counts = _READERS[suite.reporter](suite, output)
    except ReportError as exc:
        return Counts(errors=1, note=str(exc))
    return _check_test_counts(counts, output) if suite.reporter in _TEST_REPORTERS else counts


def _skip_reasons(counts: Counts, roots: Mapping[str, Path]) -> dict[str, int]:
    reasons: Counter[str] = Counter(normalize_skip_reason(message, roots) for message in counts.skip_messages)
    missing = counts.skipped - sum(reasons.values())
    if missing > 0:
        reasons[SKIP_REASON_UNREPORTED] += missing
    return dict(sorted(reasons.items()))


def _honesty_level(suite: Suite, counts: Counts, environ: Mapping[str, str]) -> tuple[str, list[str]]:
    """``(level, extra conditions)``: BLOCKED without a trustworthy count, SYNTHETIC-TESTED with a skip or a double, else REAL-VERIFIED."""
    if counts.collected == 0 or counts.note:
        return HONESTY_BLOCKED, []
    extra: list[str] = []
    doubles = active_test_doubles(environ) if suite.reporter in _TEST_REPORTERS else []
    if doubles:
        extra.append("test doubles active: " + ", ".join(doubles))
    if doubles or counts.skipped > 0:
        return HONESTY_SYNTHETIC, extra
    return HONESTY_REAL, extra


def run_suite(
    suite: Suite,
    runner: Runner = subprocess_runner,
    *,
    repo_root: Path | None = None,
    environ: Mapping[str, str] | None = None,
    port_probe: PortProbe = default_port_probe,
) -> dict[str, object]:
    """Run *suite* through *runner* and return its ``suites[]`` entry of the record.

    *runner* is the seam tests use to inject canned outputs.  Whatever the runner returns, the entry never reports a
    suite green without a parsed count: missing, empty or unparsable reporter output gives ``errors >= 1``.  A suite
    that needs ports (Playwright, F-11) is not started while one of them is busy; the entry names the busy ports.
    """
    root = Path(repo_root) if repo_root is not None else runtime_paths.repo_root()
    env = dict(os.environ if environ is None else environ)
    started = time.monotonic()
    busy = [port for port in suite.ports if port_probe(port)]
    if busy:
        counts = Counts(errors=1, note="the suite was not started: " + ", ".join(f"port {port} is busy" for port in busy))
    else:
        with tempfile.TemporaryDirectory(prefix="collect-test-counts-") as scratch:
            output = runner(_resolve_request(suite, root, env, Path(scratch)))
        counts = _count_run(suite, output)
    duration = round(time.monotonic() - started, 3)
    level, extra = _honesty_level(suite, counts, env)
    conditions = "; ".join(item for item in (suite.conditions, counts.info, counts.note, *extra) if item)
    return {
        "id": suite.id,
        "command": command_text(suite),
        "cwd": suite.cwd,
        "collected": counts.collected,
        "passed": counts.passed,
        "failed": counts.failed,
        "skipped": counts.skipped,
        "errors": counts.errors,
        "skip_reasons": _skip_reasons(counts, normalizing_roots(root)),
        "duration_s": duration,
        "conditions": conditions,
        "gating": suite.gating,
        "honesty_level": level,
    }


def run_suites(
    suites: Sequence[Suite],
    runner: Runner = subprocess_runner,
    *,
    repo_root: Path | None = None,
    environ: Mapping[str, str] | None = None,
    port_probe: PortProbe = default_port_probe,
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, object]]:
    """Run *suites* one after the other, in the given order."""
    results = []
    for suite in suites:
        if progress is not None:
            progress(suite.id)
        results.append(run_suite(suite, runner, repo_root=repo_root, environ=environ, port_probe=port_probe))
    return results


def gating_failed(result: Mapping[str, object]) -> bool:
    """True when a gating suite failed, errored or counted nothing."""
    if not result["gating"]:
        return False
    return int(result["failed"]) > 0 or int(result["errors"]) > 0 or int(result["collected"]) == 0  # type: ignore[call-overload]


# --------------------------------------------------------------------------- machine and record
def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _clean(text: str) -> str:
    return " ".join("".join(ch if ch.isprintable() else " " for ch in text).split())


def _nvidia_smi() -> str | None:
    try:
        completed = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,driver_version", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def machine_info(
    *,
    proc: Path = Path("/proc"),
    os_release: Path = Path("/etc/os-release"),
    smi: Callable[[], str | None] = _nvidia_smi,
) -> dict[str, object]:
    """``{cpu, ram_gib, gpu, driver, os}``: hardware and OS names only, never a host or user name."""
    cpu = next(
        (line.split(":", 1)[1] for line in _read_text(proc / "cpuinfo").splitlines() if line.startswith("model name")),
        platform.processor(),
    )
    ram_gib: float | None = None
    for line in _read_text(proc / "meminfo").splitlines():
        match = re.match(r"MemTotal:\s+(\d+)\s*kB", line)
        if match:
            ram_gib = round(int(match.group(1)) / (1024 * 1024), 1)
            break
    gpu, driver = "none", None
    smi_text = smi()
    first = (smi_text or "").strip().splitlines()
    if first:
        name, _, version = first[0].partition(",")
        gpu, driver = _clean(name) or "none", _clean(version) or None
    pretty = next(
        (line.split("=", 1)[1].strip().strip('"') for line in _read_text(os_release).splitlines() if line.startswith("PRETTY_NAME=")),
        platform.system(),
    )
    return {
        "cpu": _clean(cpu) or "unknown",
        "ram_gib": ram_gib,
        "gpu": gpu,
        "driver": driver,
        "os": _clean(f"{pretty} (kernel {platform.release()})"),
    }


def build_record(
    results: Sequence[Mapping[str, object]],
    *,
    machine: Mapping[str, object],
    commit: str | None,
    dirty: bool | None,
    generated_at: str,
) -> dict[str, object]:
    """The ``test-counts/1`` record; ``suites`` keep the order of *results*."""
    return {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "commit": commit,
        "dirty": dirty,
        "machine": dict(machine),
        "suites": [dict(result) for result in results],
    }


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- check mode
def _count_map(record: Mapping[str, object]) -> dict[str, tuple[int, int]]:
    """``suite id -> (collected, passed)`` of a record; ids must be unique and both counts integers."""
    suites = record.get("suites")
    if record.get("schema") != SCHEMA or not isinstance(suites, list):
        raise ValueError(f"not a {SCHEMA} record")
    counts: dict[str, tuple[int, int]] = {}
    for entry in suites:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            raise ValueError("a suite entry has no string id")
        suite_id = entry["id"]
        if suite_id in counts:
            raise ValueError("suite ids are not unique")
        collected, passed = entry.get("collected"), entry.get("passed")
        if isinstance(collected, bool) or isinstance(passed, bool) or not isinstance(collected, int) or not isinstance(passed, int):
            raise ValueError("a suite entry lacks integer collected and passed counts")
        counts[suite_id] = (collected, passed)
    return counts


def check_record(recorded: Mapping[str, object], fresh: Mapping[str, object]) -> list[str]:
    """Ids of the suites whose ``collected`` or ``passed`` differ between two records (D-47 ``--check``).

    The comparison is per suite id and exact: equal counts pass, any difference names the suite, and a suite present
    in only one record counts as drift.  ``duration_s``, ``commit``, ``dirty`` and the machine block never matter.
    Raises :class:`ValueError` for a record that is not ``test-counts/1`` or repeats a suite id.
    """
    before, after = _count_map(recorded), _count_map(fresh)
    order = [*before, *(suite_id for suite_id in after if suite_id not in before)]
    return [suite_id for suite_id in order if before.get(suite_id) != after.get(suite_id)]


# --------------------------------------------------------------------------- command line
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="collect_test_counts.py",
        description="Run the suites with machine-readable reporters and write the test-counts/1 record (D-47).",
    )
    parser.add_argument("--with-live", action="store_true", help="also run pytest -m ollama (src/ai, src/backend) and the eval-env suite")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--out", help="record to write (default docs/test-counts.json; relative paths resolve against the repo root)")
    target.add_argument("--check", metavar="PATH", help="re-run the suites of this record and compare collected and passed per suite")
    parser.add_argument("--repo-root", help="absolute repository root (default: wsi_ai.runtime.paths.repo_root())")
    return parser


def _error(code: str, detail: str) -> int:
    print(json.dumps({"error_code": code, "detail": detail}), file=sys.stderr)
    return EXIT_USAGE


def _resolve(root: Path, value: str | None, default: Path) -> Path:
    path = Path(value) if value is not None else default
    return path if path.is_absolute() else root / path


def _announce(suite_id: str) -> None:
    print(f"running {suite_id}", file=sys.stderr, flush=True)


def _check(
    path: Path,
    runner: Runner,
    repo_root: Path,
    environ: Mapping[str, str] | None,
    port_probe: PortProbe,
) -> int:
    try:
        recorded = json.loads(path.read_text(encoding="utf-8"))
        ids = list(_count_map(recorded))
    except (OSError, ValueError) as exc:
        return _error("record_unreadable", type(exc).__name__)
    known = {suite.id for suite in SUITES}
    if any(suite_id not in known for suite_id in ids):
        return _error("record_unknown_suite", "the record names a suite this script does not know")
    suites = tuple(suite for suite in SUITES if suite.id in set(ids))
    results = run_suites(suites, runner, repo_root=repo_root, environ=environ, port_probe=port_probe, progress=_announce)
    fresh = build_record(results, machine={}, commit=None, dirty=None, generated_at=_now())
    drifted = check_record(recorded, fresh)
    if drifted:
        print(json.dumps({"error_code": "count_drift", "suites": drifted}), file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps({"checked": len(ids), "drifted": []}))
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: Runner = subprocess_runner,
    environ: Mapping[str, str] | None = None,
    port_probe: PortProbe = default_port_probe,
    git_probe: Callable[[Path], GitState] = git_state,
    machine: Mapping[str, object] | None = None,
) -> int:
    args = build_parser().parse_args(argv)
    try:
        repo_root = Path(args.repo_root) if args.repo_root is not None else runtime_paths.repo_root()
    except runtime_paths.PathConfigError as exc:
        return _error("path_config", str(exc))
    if not repo_root.is_absolute():
        return _error("repo_root_not_absolute", "--repo-root must be an absolute path")
    if args.check is not None:
        return _check(_resolve(repo_root, args.check, DEFAULT_OUT_RELATIVE), runner, repo_root, environ, port_probe)
    out = _resolve(repo_root, args.out, DEFAULT_OUT_RELATIVE)
    results = run_suites(
        selected_suites(args.with_live),
        runner,
        repo_root=repo_root,
        environ=environ,
        port_probe=port_probe,
        progress=_announce,
    )
    state = git_probe(repo_root)
    record = build_record(
        results,
        machine=machine if machine is not None else machine_info(),
        commit=state.commit,
        dirty=state.dirty,
        generated_at=_now(),
    )
    try:
        write_committed_json(out, record)
    except (ValueError, OSError) as exc:
        return _error("committed_json_refused", type(exc).__name__)
    for result in results:
        print(
            f"{result['id']}: collected={result['collected']} passed={result['passed']} failed={result['failed']} "
            f"skipped={result['skipped']} errors={result['errors']}"
        )
    return EXIT_FAILED if any(gating_failed(result) for result in results) else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
