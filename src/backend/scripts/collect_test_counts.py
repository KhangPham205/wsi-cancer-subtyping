"""Test-count collector (Phase 18, D-47; DOC-04): suite counts come from reporter files, never from prose.

Runs the repository's suites one after the other, each with a machine-readable reporter, and writes the record
``docs/test-counts.json`` (schema ``test-counts/1``) through :func:`wsi_ai.committed_json.write_committed_json`:

* pytest with ``--junitxml`` for ``wsi_ai`` (``src/ai``, run alone), ``backend`` and ``experiments``;
* nothing is read from console text: a suite whose reporter output is missing, empty or unparsable is recorded with
  ``errors >= 1`` and makes the run fail, and ``collected == 0`` is never reported as green.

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
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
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
    conditions: str = ""

    @property
    def report_name(self) -> str | None:
        """File name of the reporter output, ``None`` for a suite that is read from its exit status."""
        extension = _REPORT_EXTENSIONS.get(self.reporter)
        return None if extension is None else f"{self.id}.{extension}"


_REPORT_EXTENSIONS = {"junit": "xml"}

#: Every suite in the fixed D-47 order.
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
)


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


_ABSOLUTE_TOKEN = re.compile(r"(?<![\w$./~\-])/(?!api/)[A-Za-z0-9._~@%+\-]+(?:/[A-Za-z0-9._~@%+\-]+)+/?")


def normalize_skip_reason(text: str, roots: Mapping[str, Path]) -> str:
    """The committed-record spelling of one skip message (D-05a, R-43).

    Host roots (*roots*: placeholder to absolute directory, e.g. ``$REPO``, ``$DATA_ROOT``, ``$TMP``) become their
    placeholders through :func:`wsi_ai.committed_json.placeholderize`; an absolute path that remains becomes ``[path]``
    instead of raising.  Internal ids, TCGA barcodes and GDC UUIDs become ``[id]``, URLs ``[url]`` and any other
    path-like token ``[path]``; whitespace collapses and the result is cut to :data:`SKIP_REASON_MAX_CHARS` characters.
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
    cleaned = " ".join(tokens)[:SKIP_REASON_MAX_CHARS]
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
        argv[0] = sys.executable
    env = dict(environ)
    env.update({key: value.replace(REPORT_TOKEN, report) for key, value in suite.env})
    return RunRequest(
        suite_id=suite.id,
        argv=tuple(argv),
        cwd=repo_root / suite.cwd,
        env=env,
        report_path=report_path,
    )


def _pytest_consistency(counts: Counts, output: RunOutput) -> Counts:
    """A non-zero exit status the report does not explain is an error, never a silent pass."""
    if counts.collected == 0:
        return Counts(errors=max(counts.errors, 1), note="the suite collected no tests")
    if output.returncode != 0 and counts.failed + counts.errors == 0:
        return Counts(
            collected=counts.collected,
            passed=counts.passed,
            skipped=counts.skipped,
            errors=1,
            skip_messages=counts.skip_messages,
            note="the exit status is non-zero but the report records no failure",
        )
    return counts


def _read_junit(suite: Suite, output: RunOutput) -> Counts:
    if output.report is None:
        raise ReportError("the reporter wrote no output")
    return _pytest_consistency(parse_junit(output.report), output)


#: Reporter name to the function that turns a run into counts; raising :class:`ReportError` means "unreadable".
_READERS: dict[str, Callable[[Suite, RunOutput], Counts]] = {"junit": _read_junit}


def _count_run(suite: Suite, output: RunOutput) -> Counts:
    if not output.started:
        return Counts(errors=1, note="the command could not be started")
    reader = _READERS[suite.reporter]
    try:
        return reader(suite, output)
    except ReportError as exc:
        return Counts(errors=1, note=str(exc))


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
    doubles = active_test_doubles(environ) if suite.reporter != "status" else []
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
) -> dict[str, object]:
    """Run *suite* through *runner* and return its ``suites[]`` entry of the record.

    *runner* is the seam tests use to inject canned outputs.  Whatever the runner returns, the entry never reports a
    suite green without a parsed count: missing, empty or unparsable reporter output gives ``errors >= 1``.
    """
    root = Path(repo_root) if repo_root is not None else runtime_paths.repo_root()
    env = dict(os.environ if environ is None else environ)
    started = time.monotonic()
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
    progress: Callable[[str], None] | None = None,
) -> list[dict[str, object]]:
    """Run *suites* one after the other, in the given order."""
    results = []
    for suite in suites:
        if progress is not None:
            progress(suite.id)
        results.append(run_suite(suite, runner, repo_root=repo_root, environ=environ))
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


# --------------------------------------------------------------------------- command line
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="collect_test_counts.py",
        description="Run the suites with machine-readable reporters and write the test-counts/1 record (D-47).",
    )
    parser.add_argument("--out", help="record to write (default docs/test-counts.json; relative paths resolve against the repo root)")
    parser.add_argument("--repo-root", help="absolute repository root (default: wsi_ai.runtime.paths.repo_root())")
    return parser


def _error(code: str, detail: str) -> int:
    print(json.dumps({"error_code": code, "detail": detail}), file=sys.stderr)
    return EXIT_USAGE


def _resolve(root: Path, value: str | None, default: Path) -> Path:
    path = Path(value) if value is not None else default
    return path if path.is_absolute() else root / path


def main(
    argv: Sequence[str] | None = None,
    *,
    runner: Runner = subprocess_runner,
    environ: Mapping[str, str] | None = None,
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
    out = _resolve(repo_root, args.out, DEFAULT_OUT_RELATIVE)
    results = run_suites(
        SUITES,
        runner,
        repo_root=repo_root,
        environ=environ,
        progress=lambda suite_id: print(f"running {suite_id}", file=sys.stderr, flush=True),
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
