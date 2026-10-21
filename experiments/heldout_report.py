"""REPORT.md of a held-out run, rendered from its JSON, and the aggregates-only published copy (EVV-03; D-30..D-32).

::

    python experiments/heldout_report.py --run-dir <run id or run dir> [--paper-values PATH] [--publish]

The renderer reads only what the run already holds: ``run_manifest.json``, the ``test/*.json`` artifacts of
``evaluate_test.py`` (per file the LATEST rerun under ``test/rerun_<n>/``, the access-1 files stay on disk and are shown
next to it), the run's ``eval_protocol.yaml`` copy, the paper values (``--paper-values``, default
``experiments/configs/paper_reference_values.yaml``, resolved against the repository root, never the working directory) and
the Phase 9 ``stats/comparisons.json`` and ``stats/table5.json`` of the ablation run the plan names. Nothing is trained,
scored or fitted, no lock is touched, and the module imports no torch (tested): it must not import ``cv_common`` or
``analyze_cv``, which pull torch in, so the error shape and the atomic write are small local copies.

``REPORT.md`` is written into the run directory (14 sections, D-30). ``--publish`` additionally writes
``<repo root>/docs/vision-heldout-report.md`` (Phase 18 reads it): aggregates only, no slide id, patient key, inference id
or per-slide row, no path, no URL, and it must pass the FULL privacy scan (``scan_public_payload``,
``forbid_internal_ids=True``). It refuses a SYNTHETIC-TESTED run. Every text is checked against the D-30 banned phrases
(``wording.check_heldout_text``) before anything is written; a finding writes nothing.

Numbers are rounded only here, at render time, to 3 decimals with Python's format specification (round-half-even on the
binary value); the JSON keeps unrounded values. An undefined value reads ``undefined`` with its reason, never 0.

Exit codes follow the shared table of the Phase 16 CLIs (D-40):

====  ==============================================================================================================
exit  reason codes
====  ==============================================================================================================
0     ok
2     ``config_invalid``, ``run_dir_outside_runs``, ``synthetic_run_refused``
3     ``sanitisation_failed`` (a banned phrase or an identifier or path in a text), ``frozen_set_mismatch`` (a run file
      belongs to another subject)
4     ``no_recorded_access`` (the run holds no recorded access of the held-out test)
====  ==============================================================================================================

stdout ends with the line of :func:`wsi_ai.evaluation.test_lock.access_count_line` whenever an access is recorded.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from wsi_ai import privacy
from wsi_ai.evaluation import wording
from wsi_ai.evaluation.cv_analysis import SCAN_IDENTIFIER_KINDS
from wsi_ai.evaluation.test_lock import access_count_line
from wsi_ai.runtime.paths import (
    PathConfigError,
    PathLeakError,
    RunDirError,
    assert_no_absolute_paths,
    relative_to_repo,
    repo_root,
    resolve_run_dir,
)

PUBLISHED_REPORT_REL = "docs/vision-heldout-report.md"
REPORT_FILE = "REPORT.md"
DEFAULT_PAPER_VALUES = "experiments/configs/paper_reference_values.yaml"
PAPER_SCHEMA = "paper-reference-values/1.0"
PAPER_TABLES = ("table3", "table4", "table5", "per_class_auc", "per_class_auprc")
TRAINED = "TRAINED-ON-REAL"
RERUN_DIR = re.compile(r"^rerun_(\d+)$")

EXIT_OK, EXIT_CONFIG, EXIT_INTEGRITY, EXIT_TEST_REFUSED = 0, 2, 3, 4
#: reason code -> exit code (the subset of the D-40 table this CLI can raise).
REASON_EXIT: dict[str, int] = {
    "config_invalid": EXIT_CONFIG,
    "run_dir_outside_runs": EXIT_CONFIG,
    "synthetic_run_refused": EXIT_CONFIG,
    "sanitisation_failed": EXIT_INTEGRITY,
    "frozen_set_mismatch": EXIT_INTEGRITY,
    "no_recorded_access": EXIT_TEST_REFUSED,
}
#: The artifacts a completed run holds (D-28); each is read from access 1 and from the latest rerun.
JSON_FILES = (
    "metrics.json", "calibration.json", "strata.json", "comparisons.json", "cv_vs_test.json", "aux_metrics.json",
)
ATTENTION_FILE = "attention_checks.json"
#: The 14 sections of D-30, in order (the numbering is part of the report).
SECTION_TITLES = (
    "Header",
    "Held-out results, V0 to V5",
    "CV versus held-out test",
    "Descriptive comparisons",
    "Calibration",
    "Strata",
    "Attention checks and caveats",
    "Paper comparison (Tables 3 to 5, per-class AUC and AUPRC)",
    "Small-n statement",
    "Deviations and reruns",
    "Limitations",
    "Shortcut review",
    "Disclosure",
    "Provenance",
)


# --------------------------------------------------------------------------- errors
class ReportError(Exception):
    """A tabled failure: one JSON object on stderr ``{error, reason, message, exit_code}`` and ``code`` as the exit status."""

    def __init__(self, reason: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.reason = reason
        self.code = REASON_EXIT[reason]
        self.extra = extra

    def payload(self) -> dict[str, Any]:
        return {
            "error": self.reason, "reason": self.reason, "message": str(self), "exit_code": self.code, **self.extra,
        }


def _config_error(message: str) -> ReportError:
    return ReportError("config_invalid", message)


# --------------------------------------------------------------------------- reading
def _read_json(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _config_error(f"{what} is missing or not readable JSON.") from None


def _read_yaml(path: Path, what: str) -> Any:
    try:
        return yaml.safe_load(path.read_bytes())
    except (OSError, yaml.YAMLError):
        raise _config_error(f"{what} is missing or not readable YAML.") from None


@dataclass
class RunOutputs:
    """Everything the report reads, loaded once.

    ``latest[name]`` is the payload the report renders (the newest rerun that holds the file, else access 1);
    ``access1[name]`` is the file of the first access, never overwritten by a rerun (D-02); ``latest_n[name]`` is the rerun
    number of ``latest[name]`` (0 = access 1).
    """

    run_id: str
    manifest: dict[str, Any]
    latest: dict[str, dict[str, Any]]
    access1: dict[str, dict[str, Any]]
    latest_n: dict[str, int]
    access_record: dict[str, Any] | None
    protocol: dict[str, Any] | None
    phase9_comparisons: dict[str, Any] | None
    phase9_table5: dict[str, Any] | None
    phase9_reason: str | None
    rerun_numbers: tuple[int, ...]

    @property
    def trained(self) -> bool:
        """True only when the manifest and every rendered file say TRAINED-ON-REAL; anything else reads as synthetic."""
        levels = {self.manifest.get("honesty_level")} | {p.get("honesty_level") for p in self.latest.values()}
        return levels == {TRAINED}

    @property
    def access_count(self) -> int:
        return int(self.manifest["test_access_count"])

    @property
    def rerun_count(self) -> int:
        return len(self.manifest.get("reruns") or [])


def _rerun_numbers(test_dir: Path) -> tuple[int, ...]:
    found = []
    for entry in test_dir.iterdir() if test_dir.is_dir() else ():
        match = RERUN_DIR.fullmatch(entry.name)
        if match and entry.is_dir():
            found.append(int(match.group(1)))
    return tuple(sorted(found))


def _phase9_stats(manifest: Mapping[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None, str | None]:
    """The Phase 9 ``stats/comparisons.json`` and ``stats/table5.json`` of the ablation run the plan names (read only)."""
    run_id = (manifest.get("inputs") or {}).get("ablation_run_id")
    reason = "the Phase 9 stats of the ablation run are not available"
    if not isinstance(run_id, str):
        return None, None, reason
    try:
        directory = resolve_run_dir(run_id) / "stats"
        comparisons = json.loads((directory / "comparisons.json").read_text(encoding="utf-8"))
        table5 = json.loads((directory / "table5.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, PathConfigError):
        return None, None, reason
    if not isinstance(comparisons, dict) or not isinstance(table5, dict):
        return None, None, reason
    return comparisons, table5, None


def load_run_outputs(run_dir: Path) -> RunOutputs:
    """Read the run (read only): the latest rerun of each file, access 1 kept, and the Phase 9 stats.

    A run without a recorded access (no manifest, a count below 1, no ``test/metrics.json``) is exit 4
    ``no_recorded_access``; a missing or unreadable artifact is exit 2; an artifact of another subject is exit 3.
    """
    manifest_path = run_dir / "run_manifest.json"
    manifest: Any = None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        manifest = None
    count = manifest.get("test_access_count") if isinstance(manifest, dict) else None
    test_dir = run_dir / "test"
    if (
        not isinstance(count, int) or isinstance(count, bool) or count < 1
        or not (test_dir / "metrics.json").is_file()
    ):
        raise ReportError("no_recorded_access", "This run holds no recorded access of the held-out test; nothing to report.")
    assert isinstance(manifest, dict)
    reruns = _rerun_numbers(test_dir)
    latest: dict[str, dict[str, Any]] = {}
    access1: dict[str, dict[str, Any]] = {}
    latest_n: dict[str, int] = {}
    subject = manifest.get("subject_sha256")
    for name in (*JSON_FILES, ATTENTION_FILE):
        first_path = test_dir / name
        if not first_path.is_file():
            if name == ATTENTION_FILE:
                continue  # the attention stage has not run (or was not requested): the section says so
            raise _config_error(f"test/{name} is missing from the run.")
        first = _read_json(first_path, f"test/{name}")
        newest, newest_n = first, 0
        for n in reruns:
            candidate = test_dir / f"rerun_{n}" / name
            if candidate.is_file():
                newest, newest_n = _read_json(candidate, f"test/rerun_{n}/{name}"), n
        for payload in (first, newest):
            if not isinstance(payload, dict):
                raise _config_error(f"test/{name} is not a JSON object.")
            if subject is not None and payload.get("subject_sha256") not in (None, subject):
                raise ReportError("frozen_set_mismatch", f"test/{name} belongs to another frozen set than the run manifest.")
        access1[name], latest[name], latest_n[name] = first, newest, newest_n
    record_path = test_dir / "test_access.json"
    record = _read_json(record_path, "test/test_access.json") if record_path.is_file() else None
    protocol_path = run_dir / "eval_protocol.yaml"
    protocol = yaml.safe_load(protocol_path.read_bytes()) if protocol_path.is_file() else None
    comparisons9, table5, reason9 = _phase9_stats(manifest)
    return RunOutputs(
        run_id=str(manifest.get("run_id") or run_dir.name),
        manifest=manifest,
        latest=latest,
        access1=access1,
        latest_n=latest_n,
        access_record=record if isinstance(record, dict) else None,
        protocol=protocol if isinstance(protocol, dict) else None,
        phase9_comparisons=comparisons9,
        phase9_table5=table5,
        phase9_reason=reason9,
        rerun_numbers=reruns,
    )


def load_paper_values(path: Path) -> dict[str, Any]:
    """The paper values (D-31), validated: schema, the five tables, and every entry ``comparable: false`` with a page.

    An entry that claims to be comparable is refused (exit 2): the report never presents a paper value as comparable.
    """
    document = _read_yaml(path, "The paper values file")
    if not isinstance(document, dict) or document.get("schema") != PAPER_SCHEMA:
        raise _config_error(f"The paper values file must be a {PAPER_SCHEMA} mapping.")
    for table in PAPER_TABLES:
        entries = document.get(table)
        if not isinstance(entries, list) or not entries:
            raise _config_error(f"The paper values have no '{table}' entries.")
        for entry in entries:
            if not isinstance(entry, dict) or entry.get("comparable") is not False:
                raise _config_error(f"Every paper value must be marked comparable: false ('{table}').")
            if isinstance(entry.get("page"), bool) or not isinstance(entry.get("page"), int):
                raise _config_error(f"Every paper value needs its page ('{table}').")
    return document


# --------------------------------------------------------------------------- number and table helpers
def _finite(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def _num(value: Any, digits: int = 3) -> str:
    """A number at render time only: Python's format specification (round-half-even on the binary value), else ``undefined``."""
    number = _finite(value)
    return "undefined" if number is None else f"{number:.{digits}f}"


def _interval(ci: Any) -> str:
    if isinstance(ci, (str, bytes)) or not isinstance(ci, Sequence) or len(ci) != 2:
        return "[undefined]"
    low, high = _finite(ci[0]), _finite(ci[1])
    if low is None or high is None:
        return "[undefined]"
    return f"[{_num(low)}, {_num(high)}]"


def _leaf(entry: Any) -> str:
    """``value [ci]`` of a ``{value, ci95, reason}`` leaf, or ``undefined (reason)``: an undefined value is never 0."""
    if not isinstance(entry, Mapping):
        return "undefined"
    value = _finite(entry.get("value"))
    if value is None:
        reason = entry.get("reason")
        return f"undefined ({reason})" if reason else "undefined"
    ci = entry.get("ci95")
    return _num(value) if ci is None else f"{_num(value)} {_interval(ci)}"


def _value_only(entry: Any) -> str:
    if not isinstance(entry, Mapping):
        return "undefined"
    value = _finite(entry.get("value"))
    if value is None:
        reason = entry.get("reason")
        return f"undefined ({reason})" if reason else "undefined"
    return _num(value)


def _short(sha: Any, length: int = 12) -> str:
    return str(sha)[:length] if isinstance(sha, str) and sha else "undefined"


def _table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(row) + " |" for row in rows]
    return [*out, ""]


def _variant_order(variant: str) -> tuple[int, str]:
    digits = re.sub(r"\D", "", variant)
    return (int(digits) if digits else 10**6, variant)


# --------------------------------------------------------------------------- rendering context
@dataclass
class _Ctx:
    out: RunOutputs
    paper: Mapping[str, Any]
    published: bool

    @property
    def synthetic(self) -> bool:
        return not self.out.trained

    @property
    def metrics(self) -> dict[str, Any]:
        return self.out.latest["metrics.json"]

    @property
    def n_patients(self) -> int:
        return int(self.metrics.get("n_patients") or 0)

    @property
    def n_institutions(self) -> int:
        return int(self.metrics.get("n_institutions") or 0)

    def label(self) -> str:
        """The honesty label of every number: the held-out label from the counts, or the synthetic banner (D-01)."""
        if self.synthetic:
            return wording.SYNTHETIC_FIXTURE_BANNER
        return wording.held_out_label(self.n_patients, self.n_institutions, self.out.access_count)

    def frozen(self) -> list[tuple[str, dict[str, Any]]]:
        """``[(variant, metrics entry)]`` of the frozen members in variant order."""
        members = self.metrics.get("members") or {}
        entries = [(str(m.get("variant_id") or key), m) for key, m in members.items() if isinstance(m, Mapping)]
        return sorted(entries, key=lambda item: _variant_order(item[0]))

    def deployed(self) -> tuple[str | None, dict[str, Any] | None]:
        member_id = self.metrics.get("deployed_member_id")
        for variant, entry in self.frozen():
            if entry.get("member_id") == member_id:
                return variant, entry
        return None, None


# --------------------------------------------------------------------------- sections
def _section_header(ctx: _Ctx) -> list[str]:
    out = ctx.out
    manifest = out.manifest
    git = manifest.get("git") if isinstance(manifest.get("git"), Mapping) else {}
    commit = _short(git.get("commit"))
    tree = "dirty working tree" if git.get("dirty") else "clean working tree"
    _variant, deployed = ctx.deployed()
    reference = deployed or (ctx.frozen()[0][1] if ctx.frozen() else {})
    classes = ", ".join(
        f"{name} {int((block or {}).get('support', 0))}" for name, block in (reference.get("per_class") or {}).items()
    )
    lock_sha = manifest.get("lock_file_sha256_after") or (out.access_record or {}).get("lock_file_sha256_after")
    lines = [
        f"- Run: {out.run_id}",
        f"- Commit: {commit} ({tree})",
        f"- Honesty level: {manifest.get('honesty_level')}",
        f"- Access: {wording.held_out_access_line(out.access_count, out.rerun_count)}",
        f"- Lock file sha256 after the access: {_short(lock_sha) if ctx.published else (lock_sha or 'undefined')}",
        (
            f"- Test set: {ctx.n_patients} patients, {int(reference.get('n_slides') or 0)} slides, "
            f"{ctx.n_institutions} institutions"
        ),
        f"- Class counts: {classes or 'undefined'}",
        f"- Label of every number below: {ctx.label()}",
        "",
    ]
    return lines


def _metric_row(variant: str, entry: Mapping[str, Any], deployed: bool) -> list[str]:
    accuracy = entry.get("accuracy") or {}
    wilson = accuracy.get("wilson95")
    return [
        f"{variant} (deployed)" if deployed else variant,
        "yes" if entry.get("registered") else "no",
        _leaf(entry.get("roc_auc")),
        _leaf(entry.get("balanced_accuracy")),
        f"{_leaf(accuracy)}; Wilson {_interval(wilson)}" if wilson is not None else _leaf(accuracy),
        _leaf(entry.get("macro_f1")),
    ]


def _section_results(ctx: _Ctx) -> list[str]:
    metrics = ctx.metrics
    boot = metrics.get("bootstrap") or {}
    lines = [
        f"{ctx.label()}.",
        "",
        (
            f"Every interval is a patient-cluster stratified bootstrap (B = {boot.get('B')}, seed {boot.get('seed')}, "
            f"{boot.get('ci')}), shared by every member; accuracy also carries its Wilson 95 % interval."
        ),
        "",
    ]
    rows = [_metric_row(v, e, bool(e.get("deployed"))) for v, e in ctx.frozen()]
    lines += _table(
        ["Variant", "Registered", "ROC-AUC [95 % CI]", "Balanced acc. [95 % CI]", "Accuracy [95 % CI]", "Macro-F1 [95 % CI]"],
        rows,
    )
    return lines


def _section_pending(ctx: _Ctx) -> list[str]:
    return ["This section is rendered by a later step of plan 16-22.", ""]


SECTION_BUILDERS = (
    "_section_header", "_section_results", "_section_pending", "_section_pending", "_section_pending",
    "_section_pending", "_section_pending", "_section_pending", "_section_pending", "_section_pending",
    "_section_pending", "_section_pending", "_section_pending", "_section_pending",
)


# --------------------------------------------------------------------------- the report
def _banned_phrase(text: str) -> str | None:
    for pattern in wording.HELD_OUT_BANNED_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(0).strip() or pattern.pattern
    return None


def render_report(outputs: RunOutputs, paper_values: Mapping[str, Any], *, published: bool = False) -> str:
    """REPORT.md of a held-out run, generated from the JSON the run holds (D-30), 14 sections in order.

    A SYNTHETIC-TESTED run starts with :data:`wording.SYNTHETIC_FIXTURE_BANNER` and never carries the held-out label. The
    final text is checked with :func:`wording.check_heldout_text`; a banned phrase raises :class:`ReportError`
    ``sanitisation_failed`` naming it. ``published=True`` renders the aggregates-only copy of ``--publish``.
    """
    ctx = _Ctx(outputs, paper_values, published)
    lines: list[str] = []
    if ctx.synthetic:
        lines += [wording.SYNTHETIC_FIXTURE_BANNER, ""]
    lines += ["# Held-out evaluation report", ""]
    for number, (title, builder) in enumerate(zip(SECTION_TITLES, SECTION_BUILDERS, strict=True), start=1):
        lines += [f"## {number}. {title}", "", *globals()[builder](ctx)]
    text = "\n".join(lines).rstrip("\n") + "\n"
    try:
        wording.check_heldout_text(text)
    except ValueError:
        raise ReportError(
            "sanitisation_failed", f"The report text matches the banned phrase {_banned_phrase(text)!r}; nothing was written."
        ) from None
    return text


# --------------------------------------------------------------------------- CLI
def _atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _resolve_paper_values(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else repo_root() / path


def _scan_run_text(text: str) -> None:
    """The run-directory profile for REPORT.md: no barcode, no GDC UUID and no absolute path (RESEARCH C7)."""
    payload = {"body": text}
    findings = [f for f in privacy.scan_public_payload(payload) if f.kind in SCAN_IDENTIFIER_KINDS]
    if findings:
        kinds = sorted({f.kind for f in findings})
        raise ReportError("sanitisation_failed", f"REPORT.md would carry an identifier ({', '.join(kinds)}).")
    try:
        assert_no_absolute_paths(payload, where="REPORT.md")
    except PathLeakError:
        raise ReportError("sanitisation_failed", "REPORT.md would carry an absolute path.") from None


def _run(args: argparse.Namespace) -> tuple[int, int | None]:
    run_dir = resolve_run_dir(args.run_dir)
    paper = load_paper_values(_resolve_paper_values(args.paper_values))
    outputs = load_run_outputs(run_dir)
    report = render_report(outputs, paper)
    _scan_run_text(report)
    report_path = run_dir / REPORT_FILE
    _atomic_write_text(report_path, report)
    print(json.dumps({
        "run_id": outputs.run_id,
        "honesty_level": outputs.manifest.get("honesty_level"),
        "test_access_count": outputs.access_count,
        "rerun_count": outputs.rerun_count,
        "sections": len(SECTION_TITLES),
        "report": str(report_path.resolve()),
        "run_dir": relative_to_repo(run_dir),
    }, indent=2))
    return EXIT_OK, outputs.access_count


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run-dir", required=True, metavar="RUN", help="a run id or a direct child of the experiments runs dir")
    ap.add_argument(
        "--paper-values", default=DEFAULT_PAPER_VALUES, metavar="PATH",
        help="the transcribed paper values (default: %(default)s; a relative path resolves against the repository root)",
    )
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    count: int | None = None
    try:
        code, count = _run(args)
    except ReportError as exc:
        print(json.dumps(exc.payload()), file=sys.stderr)
        return exc.code
    except RunDirError as exc:
        error = ReportError("run_dir_outside_runs", str(exc))
        print(json.dumps(error.payload()), file=sys.stderr)
        return error.code
    except PathConfigError as exc:
        error = ReportError("config_invalid", str(exc))
        print(json.dumps(error.payload()), file=sys.stderr)
        return error.code
    if count is not None:
        print(access_count_line(count))
    return code


if __name__ == "__main__":
    sys.exit(main())
