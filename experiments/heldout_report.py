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
from wsi_ai.evaluation.cv_analysis import MODEL_SELECTION_LABEL, SCAN_IDENTIFIER_KINDS
from wsi_ai.evaluation.heldout import HELD_OUT_COMPARISON_NOTE
from wsi_ai.evaluation.test_lock import access_count_line, recorded_access_count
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
PUBLISHED_NOTE = (
    "Published copy: aggregates only. It holds no slide, patient or inference identifier, no per-slide row and no file path; "
    "the full report stays with the run."
)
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

#: Smallest stratum level whose numbers the published copy shows: a smaller level would be a per-slide row.
PUBLISHED_MIN_STRATUM_N = 5
SOFTWARE_SHOWN = ("python", "numpy", "scipy", "torch", "timm")
#: The four D-26 caveats of the attention checks (the run's own ``caveats`` list is rendered when present).
ATTENTION_CAVEATS = (
    "attention is not explanation (Jain & Wallace 2019)",
    "association, not localisation",
    "TCGA DX slides have no region annotations, so no localisation accuracy is claimed",
    "the top-k gallery is not pathologist-reviewed",
)
#: The one-line deviation from 16-CONTEXT D-23/D-24 (the two amendments of 2026-10-19; the user decided them at plan-phase).
RNG_DEVIATION = (
    "Randomisation and deletion use the Phase 10 library RNG (cumulative cascade stages seeded seed + stage index; "
    "deletion baseline default_rng((seed, q)) shared across slides), not the per-draw scheme first written in "
    "16-CONTEXT D-23/D-24 (user decision 2026-10-19)"
)
#: PAPER.md §8 and R-24 (16-CONTEXT "Deviations"); the texts avoid every D-30 banned phrase.
PAPER_DEVIATIONS = (
    ("P1", (
        "The task is whole-slide multiple-instance learning (two frozen ImageNet encoders fused per patch inside the ABMIL "
        "instance encoder), not the paper's 2-D CT image classifier."
    )),
    ("P2", (
        "The learning rate comes from the pre-registered pilot G (grid 1e-4 and 5e-4 on V0, repeat 0) and is shared by every "
        "variant; the optimiser, learning-rate and batch-size grid of Table 3 is not reproduced."
    )),
    ("P3", (
        "A real held-out test (site-disjoint, one lock keyed by the test membership, every access and rerun counted and "
        "disclosed) replaces the paper's conflation of \"test\" and validation; CV scores here are model-selection estimates."
    )),
    ("P4", (
        "Folds and the test are grouped by institution and patient with leakage checks, unlike the paper's image-level 5-fold "
        "CV; there is one DX slide per patient, so slides are patients."
    )),
    ("P5", (
        "No image augmentation: class-weighted loss and seeded instance subsampling on frozen features."
    )),
    ("P6", (
        "Attention checks (parameter randomisation, deletion against random removal, fold and seed stability) replace "
        "Grad-CAM; attention is an association, not a localisation."
    )),
    ("R-24", (
        "Test comparisons are descriptive (paired cluster bootstrap and exact McNemar), claims stay with the Phase 9 "
        "corrected CV test and no paired DeLong is used. " + wording.R24_CONFOUND_NOTE
    )),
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
    lock_count: int | None = None

    @property
    def trained(self) -> bool:
        """True only when the manifest and every rendered file say TRAINED-ON-REAL; anything else reads as synthetic."""
        levels = {self.manifest.get("honesty_level")} | {p.get("honesty_level") for p in self.latest.values()}
        return levels == {TRAINED}

    @property
    def access_count(self) -> int:
        """The larger of the run manifest's count and the lock's (WR-01): the manifest of a run is stale after a counted
        second access in another run directory, and a report must never say fewer accesses than the lock holds."""
        return max(int(self.manifest["test_access_count"]), self.lock_count or 0)

    @property
    def own_access_index(self) -> int:
        """The access this run itself is (its manifest's count), which is below ``access_count`` after a later access."""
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


def _completed_result_reruns(test_dir: Path, reruns: Sequence[int]) -> tuple[int, ...]:
    """The reruns whose result files were published completely: ``metrics.json`` is moved last (``publish_outputs``), so a
    rerun directory without it is an unfinished publish and none of its files may be read (WR-02)."""
    return tuple(n for n in reruns if (test_dir / f"rerun_{n}" / "metrics.json").is_file())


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
    completed = _completed_result_reruns(test_dir, reruns)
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
        # the result files come from ONE completed evaluation; the attention file is a single atomic file of its own
        for n in reruns if name == ATTENTION_FILE else completed:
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
        lock_count=recorded_access_count(manifest),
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


def _cell(value: Any) -> str:
    """Free text in a table cell: no pipe and no line break."""
    return " ".join(str(value).replace("|", "/").split())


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


def _by_variant(ctx: _Ctx, name: str) -> dict[str, dict[str, Any]]:
    """``{variant: member entry}`` of a file whose ``members`` are keyed by member id (calibration, strata)."""
    members = ctx.out.latest[name].get("members") or {}
    result = {}
    for variant, entry in ctx.frozen():
        member = members.get(entry.get("member_id"))
        if isinstance(member, Mapping):
            result[variant] = dict(member)
    return result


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
    frozen = ctx.frozen()
    lines += _table(
        ["Variant", "Registered", "ROC-AUC [95 % CI]", "Balanced acc. [95 % CI]", "Accuracy [95 % CI]", "Macro-F1 [95 % CI]"],
        [_metric_row(v, e, bool(e.get("deployed"))) for v, e in frozen],
    )
    classes = list(metrics.get("class_names") or [])
    rows = []
    for variant, entry in frozen:
        for name in classes:
            block = (entry.get("per_class") or {}).get(name) or {}
            recall = block.get("recall") or {}
            wilson = recall.get("wilson95")
            rows.append([
                variant, name, str(int(block.get("support") or 0)),
                f"{_leaf(recall)}; Wilson {_interval(wilson)}" if wilson is not None else _leaf(recall),
                _leaf(block.get("precision")), _leaf(block.get("f1")), _leaf((entry.get("pr_auc") or {}).get(name)),
            ])
    lines += ["Per-class results:", ""]
    lines += _table(["Variant", "Class", "Support", "Recall [95 % CI]", "Precision [95 % CI]", "F1 [95 % CI]", "PR-AUC [95 % CI]"], rows)

    first_metrics = ctx.out.access1["metrics.json"]
    latest_n = ctx.out.latest_n["metrics.json"]
    member_id = metrics.get("deployed_member_id")
    if latest_n > 0 and member_id:
        a = (first_metrics.get("members", {}).get(member_id) or {}).get("roc_auc")
        b = (metrics.get("members", {}).get(member_id) or {}).get("roc_auc")
        lines += [
            f"Deployed variant ROC-AUC: access 1 {_leaf(a)}; latest recompute (rerun {latest_n}) {_leaf(b)}.",
            "The table above shows the latest recompute; the access-1 files stay on disk unchanged (D-02).",
            "",
        ]
    elif ctx.out.rerun_count:
        lines += ["No rerun recomputed the held-out table: it is the access-1 result.", ""]

    _variant, deployed = ctx.deployed()
    if deployed is not None:
        confusion = deployed.get("confusion_matrix") or {}
        matrix = confusion.get("matrix") or []
        names = list(confusion.get("class_names") or classes)
        if matrix:
            lines += [f"Confusion matrix of the deployed variant ({confusion.get('axes')}):", ""]
            lines += _table(
                ["True \\ predicted", *names], [[name, *[str(int(v)) for v in row]] for name, row in zip(names, matrix, strict=False)]
            )
    lines += _selective_lines(metrics.get("selective_prediction"))
    lines += _aux_lines(ctx)
    return lines


def _selective_lines(selective: Any) -> list[str]:
    lines = ["Selective prediction (deployed variant):", ""]
    if not isinstance(selective, Mapping) or not selective.get("bands"):
        reason = selective.get("reason") if isinstance(selective, Mapping) else None
        return [
            *lines,
            f"No bands are reported ({reason or 'no bands defined'}): none is derived from these slides.",
            "",
        ]
    rows = [
        [
            str(b.get("label")), _num(b.get("min")), str(b.get("n")), _num(b.get("coverage")),
            f"{_num(b.get('accuracy'))} {_interval(b.get('wilson95'))}",
            f"{_num(b.get('accuracy_at_or_above'))} {_interval(b.get('wilson95_at_or_above'))}",
        ]
        for b in selective["bands"]
    ]
    lines += _table(
        ["Band", "Minimum confidence", "Slides", "Coverage", "Accuracy in band [Wilson 95 %]", "Accuracy at or above [Wilson 95 %]"],
        rows,
    )
    return [*lines, f"{selective.get('note')}", ""]


def _aux_lines(ctx: _Ctx) -> list[str]:
    members = ctx.out.latest["aux_metrics.json"].get("members") or {}
    groups: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
    for entry in members.values():
        if isinstance(entry, Mapping):
            groups.setdefault((str(entry.get("role")), str(entry.get("variant_id"))), []).append(entry)
    if not groups:
        return []

    def spread(entries: Sequence[Mapping[str, Any]], key: str) -> str:
        values = sorted(v for e in entries if (v := _finite((e.get(key) or {}).get("value"))) is not None)
        if not values:
            return "undefined"
        middle = values[len(values) // 2] if len(values) % 2 else (values[len(values) // 2 - 1] + values[len(values) // 2]) / 2
        return f"{_num(values[0])} / {_num(middle)} / {_num(values[-1])}"

    rows = [
        [role, variant, str(len(entries)), spread(entries, "roc_auc"), spread(entries, "accuracy")]
        for (role, variant), entries in sorted(groups.items(), key=lambda item: (item[0][0], _variant_order(item[0][1])))
    ]
    label = next(iter(members.values())).get("label")
    return [
        f"Auxiliary models (fold and seed refits; {label}):",
        "",
        *_table(["Role", "Variant", "Models", "ROC-AUC min / median / max", "Accuracy min / median / max"], rows),
    ]


def _section_cv_vs_test(ctx: _Ctx) -> list[str]:
    payload = ctx.out.latest["cv_vs_test.json"]
    variants = payload.get("variants") or {}
    rows, delta_label = [], None
    for variant in sorted(variants, key=_variant_order):
        entry = variants[variant]
        cv = (entry.get("cv") or {}).get("roc_auc") or {}
        mean, sd = _finite(cv.get("mean")), _finite(cv.get("sd"))
        cv_text = f"{_num(mean)} ± {_num(sd)} {_interval(cv.get('ci95_corrected'))}" if mean is not None else (
            f"undefined ({cv.get('reason')})" if cv.get("reason") else "undefined"
        )
        delta = entry.get("delta_cv_minus_test") or {}
        delta_label = delta.get("label") or delta_label
        rows.append([
            f"{variant} (deployed)" if entry.get("deployed") else variant,
            cv_text,
            _leaf((entry.get("test") or {}).get("roc_auc")),
            _value_only(delta),
        ])
    return [
        f"CV values: {MODEL_SELECTION_LABEL}.",
        f"Test values: {ctx.label()}.",
        "",
        *_table(
            ["Variant", "CV ROC-AUC mean ± SD [corrected 95 % CI]", "Held-out ROC-AUC [95 % CI]", "CV minus test"], rows
        ),
        f"CV minus test is {delta_label or 'descriptive'}.",
        "",
    ]


def _section_comparisons(ctx: _Ctx) -> list[str]:
    payload = ctx.out.latest["comparisons.json"]
    pairs = [p for p in payload.get("pairs") or [] if isinstance(p, Mapping)]
    lines = [
        (
            "Descriptive paired comparisons on the held-out test (paired patient-cluster bootstrap and the exact McNemar "
            f"test on the discordant pairs; multiplicity: {payload.get('multiplicity')}). {HELD_OUT_COMPARISON_NOTE}"
        ),
        "",
    ]
    rows = []
    for pair in pairs:
        mcnemar = pair.get("mcnemar") or {}
        p_exact = _finite(mcnemar.get("p_exact"))
        test = f"p = {_num(p_exact)}" if p_exact is not None else f"p undefined ({mcnemar.get('reason')})"
        rows.append([
            str(pair.get("id")), f"{pair.get('a')} − {pair.get('b')}", _leaf(pair.get("delta_auc")),
            _leaf(pair.get("delta_accuracy")), f"b = {mcnemar.get('b')}, c = {mcnemar.get('c')}; {test}",
        ])
    lines += _table(["ID", "Comparison (a − b)", "ΔAUC [95 % CI]", "ΔAccuracy [95 % CI]", "Exact McNemar"], rows)
    for pair in pairs:
        text = str((pair.get("wording") or {}).get("text") or "undefined")
        involves_v0 = "V0" in (pair.get("a"), pair.get("b"))
        if involves_v0 and wording.R24_CONFOUND_NOTE not in text:
            text = f"{text} {wording.R24_CONFOUND_NOTE}"
        lines += [f"- {pair.get('id')} ({pair.get('a')} − {pair.get('b')}): {text}"]
        confirmatory = pair.get("cv_confirmatory_wording")
        if confirmatory:
            lines += [f"  - Phase 9 CV, confirmatory wording: {confirmatory}"]
    floor = next((p.get("min_discordant_one_direction_for_p05") for p in pairs), None)
    comparator = payload.get("h2_comparator") or {}
    lines += [""]
    if floor is not None:
        lines += [f"The exact McNemar test needs at least {floor} discordant slides in one direction to reach p < 0.05.", ""]
    if comparator.get("variant"):
        lines += [f"H2 comparator: {comparator['variant']} ({comparator.get('rule')}); it is never re-chosen on the test.", ""]
    return lines


def _section_calibration(ctx: _Ctx) -> list[str]:
    members = _by_variant(ctx, "calibration.json")
    sample = next(iter(members.values()), {})
    lines = [
        f"{sample.get('headline_note')}. {sample.get('calibration_note')}.",
        "",
    ]
    rows = []
    for variant, member in members.items():
        brier, nll = member.get("brier") or {}, member.get("nll") or {}
        em5, ew10 = member.get("ece_em5") or {}, member.get("ece_ew10") or {}
        rows.append([
            variant, _num(member.get("temperature")), _leaf(brier.get("before_t")), _leaf(brier.get("after_t")),
            f"{_value_only(nll.get('before_t'))} / {_value_only(nll.get('after_t'))}",
            f"{_value_only(em5.get('before_t'))} / {_value_only(em5.get('after_t'))}",
            f"{_value_only(ew10.get('before_t'))} / {_value_only(ew10.get('after_t'))}",
        ])
    lines += _table(
        [
            "Variant", "T", "Brier before T [95 % CI]", "Brier after T [95 % CI]", "NLL before / after",
            "ECE (5 equal-mass bins) before / after", "ECE (10 equal-width bins) before / after",
        ],
        rows,
    )
    lines += ["The intervals of NLL and ECE are in the calibration file of the run.", ""]
    return lines


def _section_strata(ctx: _Ctx) -> list[str]:
    members = _by_variant(ctx, "strata.json")
    deployed_variant, _entry = ctx.deployed()
    lines = []
    for variant in dict.fromkeys([deployed_variant or "", "V0"]):
        member = members.get(variant)
        if not member:
            continue
        role = " (deployed)" if variant == deployed_variant else " (baseline)"
        lines += [f"### {variant}{role}", "", f"{member.get('label')}.", ""]
        rows = []
        for field, block in (member.get("strata") or {}).items():
            note = " (single level)" if block.get("single_level") else ""
            for level, stats in (block.get("levels") or {}).items():
                n = int(stats.get("n") or 0)
                shown_n = str(n)
                shown_counts = ", ".join(f"{k} {v}" for k, v in (stats.get("class_counts") or {}).items())
                if ctx.published and n < PUBLISHED_MIN_STRATUM_N:
                    # WR-03: a level of one slide would print that slide's label, 2-4 slides bound it; size and counts go too
                    shown_n, shown_counts = f"< {PUBLISHED_MIN_STRATUM_N}", "suppressed"
                    cells = [f"suppressed (n < {PUBLISHED_MIN_STRATUM_N})"] * 3
                else:
                    auc = _num(stats.get("roc_auc")) if _finite(stats.get("roc_auc")) is not None else (
                        f"undefined ({stats.get('roc_auc_reason')})" if stats.get("roc_auc_reason") else "undefined"
                    )
                    cells = [
                        f"{_num(stats.get('accuracy'))} {_interval(stats.get('accuracy_wilson95'))}",
                        _num(stats.get("brier")), auc,
                    ]
                rows.append([f"{field}{note}", str(level), shown_n, shown_counts, *cells])
        lines += _table(["Stratum", "Level", "n", "Class counts", "Accuracy [Wilson 95 %]", "Brier", "ROC-AUC"], rows)
    if ctx.published:
        lines += [
            f"Levels with fewer than {PUBLISHED_MIN_STRATUM_N} slides show neither their size nor their class counts: "
            "a smaller level would be a per-slide row.",
            "",
        ]
    return lines


def _stage_rows(stages: Sequence[Mapping[str, Any]], levels: Mapping[str, str]) -> list[list[str]]:
    by_stage = {stage: level for level, stage in levels.items()}
    rows = []
    for entry in stages:
        stage = str(entry.get("stage"))
        name = f"{by_stage[stage]} ({stage})" if stage in by_stage else stage
        mean = _finite(entry.get("mean"))
        rows.append([
            name, _num(entry.get("median")),
            f"{_num(mean)} {_interval(entry.get('ci95'))}" if mean is not None else (
                f"undefined ({entry.get('reason')})" if entry.get("reason") else "undefined"
            ),
            _num(entry.get("median_abs_rho")), _num(entry.get("mean_jaccard")), str(entry.get("n_slides")),
        ])
    return rows


def _pair_cell(block: Any, key: str) -> str:
    entry = (block or {}).get(key) or {}
    mean = _finite(entry.get("mean"))
    if mean is None:
        return f"undefined ({entry.get('reason')})" if entry.get("reason") else "undefined"
    return f"{_num(entry.get('median'))} / {_num(mean)} {_interval(entry.get('ci95'))}"


def _section_attention(ctx: _Ctx) -> list[str]:
    payload = ctx.out.latest.get(ATTENTION_FILE)
    if payload is None:
        return ["Attention checks were not run for this run (the attention stage has produced no file).", ""]
    number = ctx.out.latest_n[ATTENTION_FILE]
    source = (
        "attention checks of access 1"
        if number == 0
        else f"attention checks recomputed (rerun {number}) under the same access; the access-1 file is kept"
    )
    lines = [
        f"- Source: {source}.",
        f"- Label: {ctx.label()}.",
        f"- {payload.get('rng_scheme')}",
        "",
    ]
    randomisation = payload.get("randomisation") or {}
    by_variant = randomisation.get("by_variant") or {}
    variants = [v for v in payload.get("variants") or sorted(by_variant, key=_variant_order) if v in by_variant]
    lines += ["### Parameter randomisation", ""]
    for variant in variants:
        block = by_variant[variant]
        lines += [f"{variant}: {block.get('n_recipes')} frozen recipes (cumulative stages, seeds {block.get('seeds')}).", ""]
        lines += _table(
            ["Stage", "Median rho", "Mean rho [95 % CI of the mean]", "Median abs. rho", "Mean top-10 % Jaccard", "Slides"],
            _stage_rows(block.get("stages") or [], randomisation.get("levels") or {}),
        )
        flag = block.get("flag") or {}
        verdict = flag.get("insensitive_to_parameters")
        reason = f" ({flag.get('reason')})" if flag.get("reason") else ""
        shown = verdict if verdict is not None else "undefined"
        lines += [f"Flag (a flag, not a gate): {flag.get('rule')}; insensitive_to_parameters = {shown}{reason}.", ""]
    deletion = payload.get("deletion") or {}
    lines += [
        "### Deletion",
        "",
        f"Reading: {deletion.get('wording')}. Score: {deletion.get('score')}; random draws: {deletion.get('n_random')}.",
        "",
    ]
    for variant, block in (deletion.get("by_variant") or {}).items():
        rows = [
            [
                f"{q.get('q')} %", _num(q.get("mean_drop_top")), _num(q.get("mean_drop_random")),
                _leaf({"value": q.get("mean_diff"), "ci95": q.get("ci95"), "reason": q.get("reason")}),
                _num(q.get("flip_rate_top")), _num(q.get("flip_rate_random")),
            ]
            for q in block.get("per_q") or []
        ]
        lines += [f"{variant}:", ""]
        lines += _table(
            ["Removed", "Mean drop (top-attended)", "Mean drop (random)", "Mean d [95 % CI]", "Flip rate (top)", "Flip rate (random)"], rows
        )
    stability = payload.get("stability") or {}
    lines += ["### Stability", "", f"Top-k fraction for the Jaccard overlap: {_num(stability.get('topk_fraction'))}.", ""]
    rows = []
    for variant, block in (stability.get("fold") or {}).items():
        for pairing in ("within_repeat", "frozen_vs_fold"):
            part = block.get(pairing) or {}
            rows.append([
                f"{variant} fold, {pairing.replace('_', ' ')}", str(part.get("n_models")), str(part.get("pairs_per_slide")),
                _pair_cell(part, "rho"), _pair_cell(part, "jaccard"),
            ])
    seed = stability.get("seed")
    if isinstance(seed, Mapping):
        rows.append([
            f"{seed.get('variant')} seed", str(len(seed.get("models") or [])), str(seed.get("pairs_per_slide")),
            _pair_cell(seed, "rho"), _pair_cell(seed, "jaccard"),
        ])
    lines += _table(["Pairing", "Models", "Pairs per slide", "rho: median / mean [95 % CI]", "Jaccard: median / mean [95 % CI]"], rows)
    if not isinstance(seed, Mapping):
        lines += [f"Seed stability: {stability.get('seed_reason') or 'not run'}.", ""]
    gate = payload.get("channel_gate_summary") or {}
    for variant, block in (gate.get("by_variant") or {}).items():
        lines += [f"### Channel gate ({variant})", "", f"{gate.get('label')}.", ""]
        names = list(block.get("branches") or [])
        rows = [
            [str(name), _num(mean), _num(weighted)]
            for name, mean, weighted in zip(names, block.get("mean_gate") or [], block.get("attention_weighted_gate") or [], strict=False)
        ]
        lines += _table(["Branch", "Mean gate", "Attention-weighted mean gate"], rows)
    lines += ["### Caveats", ""]
    lines += [f"- {caveat}" for caveat in payload.get("caveats") or ATTENTION_CAVEATS]
    return [*lines, ""]


# --------------------------------------------------------------------------- section 8: the paper (D-31, D-32)
def _source(*pages: Any) -> str:
    return f"{' and '.join(f'p. {p}' for p in pages)}, not comparable"


def _our_cv(ctx: _Ctx, variant: str) -> Mapping[str, Any] | None:
    table5 = ctx.out.phase9_table5
    rows = {str(r.get("variant")): r for r in (table5 or {}).get("rows") or [] if isinstance(r, Mapping)}
    return rows.get(variant)


def _cv_cell(ctx: _Ctx, variant: str) -> str:
    row = _our_cv(ctx, variant)
    if row is None:
        return f"undefined ({ctx.out.phase9_reason or 'no CV row for ' + variant})"
    auc, accuracy = row.get("roc_auc") or {}, row.get("accuracy") or {}
    return f"ROC-AUC {_num(auc.get('mean'))} ± {_num(auc.get('sd'))}; accuracy {_num(accuracy.get('mean'))}"


def _test_cell(ctx: _Ctx, variant: str) -> str:
    entry = dict(ctx.frozen()).get(variant)
    if entry is None:
        return "undefined (no frozen member)"
    return f"ROC-AUC {_leaf(entry.get('roc_auc'))}; accuracy {_leaf(entry.get('accuracy'))}"


def _phase9_row(ctx: _Ctx, a: str, b: str) -> Mapping[str, Any] | None:
    for item in (ctx.out.phase9_comparisons or {}).get("comparisons") or []:
        if isinstance(item, Mapping) and (item.get("a"), item.get("b")) == (a, b):
            return item
    return None


def _our_cv_statistic(ctx: _Ctx, a: str, b: str) -> str:
    item = _phase9_row(ctx, a, b)
    if item is None:
        return f"not computed: {a} versus {b} is not in the pre-registered family H1 to H3"
    delta = _finite(item.get("mean_delta"))
    t_value = _finite(item.get("t"))
    return (
        f"{item.get('id')} {a} vs {b}: mean Δ {f'{delta:+.3f}' if delta is not None else 'undefined'} "
        f"{_interval(item.get('ci95'))}, corrected t = {_num(t_value)} (df {item.get('df')}), "
        f"Holm p = {_num(item.get('p_holm'))}, d_z = {_num(item.get('d_z'))}"
    )


def _our_test_statistic(ctx: _Ctx, a: str, b: str) -> str:
    for pair in ctx.out.latest["comparisons.json"].get("pairs") or []:
        if isinstance(pair, Mapping) and (pair.get("a"), pair.get("b")) == (a, b):
            return f"{pair.get('id')} {a} − {b}: ΔAUC {_leaf(pair.get('delta_auc'))} (descriptive)"
    return f"not computed: {a} − {b} is not a pair of the plan"


def _pilot_g_lines(ctx: _Ctx) -> list[str]:
    protocol = ctx.out.protocol or {}
    selection = protocol.get("lr_selection") or {}
    shared = protocol.get("shared_hparams") or {}
    if not selection or not shared:
        return ["Our counterpart: undefined (the run holds no copy of the evaluation protocol).", ""]
    grid = ", ".join(f"{float(v):g}" for v in selection.get("grid") or [])
    rate = shared.get("learning_rate")
    return [
        (
            f"Our counterpart is the Phase 7 pilot G (model-selection, not test): learning-rate grid {{{grid}}} on "
            f"{selection.get('variant')}, repeat {selection.get('repeat')}, metric {selection.get('metric')}; chosen learning "
            f"rate {float(rate):g} ({shared.get('selected_by')}), shared by every variant; one bag per optimiser step "
            "replaces a batch size."
            if isinstance(rate, (int, float))
            else "Our counterpart: undefined (the protocol copy records no learning rate)."
        ),
        "",
    ]


def _section_paper(ctx: _Ctx) -> list[str]:
    paper = ctx.paper
    table3, table4, table5 = paper["table3"], paper["table4"], paper["table5"]
    sample = table3[0]
    lines = [
        (
            f"Every paper value below is a result for the modality \"{sample['modality']}\" under this protocol: "
            f"{sample['protocol_note']}. "
            "None is comparable with these whole-slide, 2-class results; each row names its page and is marked not comparable."
        ),
        "",
        f"Config note (Tables 3 and 4): {sample['config_note']}.",
        "",
        f"Our CV values carry the label: {MODEL_SELECTION_LABEL}. Our test values carry the label: {ctx.label()}.",
        "Our accuracies and AUCs are fractions between 0 and 1; the paper's are percentages (Tables 3 to 5) or fractions (AUC, AUPRC).",
        "",
        "### Table 3: paper train and \"test\" accuracy per optimiser, learning rate and batch size",
        "",
        "The paper's \"test\" column is its CV validation figure: model-selection, not test (PAPER.md P3).",
        "",
    ]
    lines += _table(
        ["Model", "Optimiser", "Learning rate", "Batch size", "Train acc. (%)", "\"Test\" acc. (%)", "Source"],
        [
            [
                str(e["model"]), str(e["optimizer"]), f"{e['learning_rate']:g}", str(e["batch_size"]),
                f"{e['train_accuracy']:.2f}", f"{e['test_accuracy']:.2f}", _source(e["page"]),
            ]
            for e in table3
        ],
    )
    lines += _pilot_g_lines(ctx)

    ours = {"ResNet50": "V0", "ConvNeXt-Tiny": "V1", "Swin Transformer": "V2"}
    labels = {"ConvNeXt-Tiny": "V1 (ours ConvNeXtV2-T)"}
    proposed = table4[0]
    lines += ["### Table 4: paper CV accuracy against our CV and held-out test values", ""]
    rows = []
    for entry in table4:
        variant = ours.get(entry["model"])
        paper_cell = f"{entry['cv_accuracy_mean']:.2f} ± {entry['cv_accuracy_sd']:.2f}"
        if variant is None:
            rows.append([entry["model"], "not reproduced", paper_cell, "not reproduced", "not reproduced", _source(entry["page"])])
        else:
            rows.append([
                entry["model"], labels.get(entry["model"], variant), paper_cell, _cv_cell(ctx, variant), _test_cell(ctx, variant),
                _source(entry["page"]),
            ])
    rows.append([
        "AGDPF-Net (proposed)", "V4", f"{proposed['proposed_cv_accuracy_mean']:.2f} ± {proposed['proposed_cv_accuracy_sd']:.2f}",
        _cv_cell(ctx, "V4"), _test_cell(ctx, "V4"), _source(proposed["page"]),
    ])
    lines += _table(
        ["Paper row", "Our variant", "Paper CV acc. (%) ± SD", "Our CV (Phase 9; model-selection)", "Our test [95 % CI]", "Source"], rows
    )
    lines += ["Paper statistics next to ours (the paper compares AGDPF-Net with each row):", ""]
    rows = []
    for entry in table4:
        variant = ours.get(entry["model"])
        if variant is None:
            ours_cv, ours_test = "not reproduced", "not reproduced"
        else:
            ours_cv, ours_test = _our_cv_statistic(ctx, "V4", variant), _our_test_statistic(ctx, "V4", variant)
        rows.append([
            f"AGDPF-Net vs {entry['model']}",
            f"{entry['delta']:.2f} [{entry['ci95'][0]:.2f}, {entry['ci95'][1]:.2f}]",
            f"{entry['welch_p']:g}", f"{entry['holm_p']:g}", f"{entry['cohens_d']:.2f}",
            ours_cv, ours_test, _source(entry["page"]),
        ])
    lines += _table(
        [
            "Paper comparison", "Paper Δ (pp) [95 % CI]", "Paper Welch p", "Paper Holm p", "Paper d",
            "Our CV statistic (Phase 9, corrected t and Holm)", "Our test ΔAUC (descriptive)", "Source",
        ],
        rows,
    )

    lines += ["### Table 5: paper ablation next to ours", ""]
    mapping = ("V1", "V2", "V3", "V4")
    rows = []
    for entry, variant in zip(table5, mapping, strict=True):
        cv = _our_cv(ctx, variant)
        cv_cell = (
            f"{_num((cv.get('accuracy') or {}).get('mean'))} / {_num((cv.get('macro_f1') or {}).get('mean'))} / "
            f"{_num((cv.get('roc_auc') or {}).get('mean'))}"
            if cv is not None
            else f"undefined ({ctx.out.phase9_reason})"
        )
        metrics = dict(ctx.frozen()).get(variant) or {}
        test_cell = f"{_leaf(metrics.get('accuracy'))} / {_leaf(metrics.get('macro_f1'))} / {_leaf(metrics.get('roc_auc'))}"
        rows.append([
            f"{entry['model']} ({entry['components']})", variant, f"{entry['accuracy']:.2f} / {entry['f1']:.2f}", cv_cell, test_cell,
            _source(entry["page"]),
        ])
    cv5 = _our_cv(ctx, "V5")
    metrics5 = dict(ctx.frozen()).get("V5") or {}
    rows.append([
        "V5 control (parameter-matched residual MLP; no paper row)", "V5", "no paper row",
        (
            f"{_num((cv5.get('accuracy') or {}).get('mean'))} / {_num((cv5.get('macro_f1') or {}).get('mean'))} / "
            f"{_num((cv5.get('roc_auc') or {}).get('mean'))}"
            if cv5 is not None
            else f"undefined ({ctx.out.phase9_reason})"
        ),
        f"{_leaf(metrics5.get('accuracy'))} / {_leaf(metrics5.get('macro_f1'))} / {_leaf(metrics5.get('roc_auc'))}",
        "ours only; no paper row",
    ])
    lines += _table(
        [
            "Paper row", "Our variant", "Paper acc. / F1 (%)", "Our CV acc. / macro-F1 / ROC-AUC (Phase 9; model-selection)",
            "Our test acc. / macro-F1 / ROC-AUC [95 % CI]", "Source",
        ],
        rows,
    )

    lines += [
        "### Per-class AUC and AUPRC",
        "",
        (
            "The paper's classes are one-versus-rest on 4 CT classes; ours is the deployed variant V4 on LUAD versus LUSC "
            "(binary ROC-AUC with LUSC positive, PR-AUC per class)."
        ),
        "",
    ]
    counterpart = {"Adenocarcinoma": "LUAD", "Squamous cell carcinoma": "LUSC"}
    deployed_variant, deployed = ctx.deployed()
    deployed = deployed or {}
    rows = []
    for auc_entry, auprc_entry in zip(paper["per_class_auc"], paper["per_class_auprc"], strict=True):
        name = auc_entry["class"]
        ours_class = counterpart.get(name)
        rows.append([
            name, f"{auc_entry['auc']:.4f}", f"{auprc_entry['auprc']:.4f}",
            ours_class or "no counterpart (2-class task)",
            _leaf(deployed.get("roc_auc")) if ours_class else "no counterpart",
            _leaf((deployed.get("pr_auc") or {}).get(ours_class)) if ours_class else "no counterpart",
            _source(auc_entry["page"], auprc_entry["page"]),
        ])
    lines += _table(
        ["Paper class", "Paper AUC", "Paper AUPRC", "Our class", f"Our binary ROC-AUC ({deployed_variant or 'deployed'}) [95 % CI]", "Our PR-AUC [95 % CI]", "Source"],
        rows,
    )
    return lines


# --------------------------------------------------------------------------- sections 9 to 14
def _section_small_n(ctx: _Ctx) -> list[str]:
    _variant, deployed = ctx.deployed()
    deployed = deployed or {}
    accuracy = deployed.get("accuracy") or {}
    classes = ", ".join(
        f"{name} {int((block or {}).get('support', 0))}" for name, block in (deployed.get("per_class") or {}).items()
    )
    floor = next(
        (p.get("min_discordant_one_direction_for_p05") for p in ctx.out.latest["comparisons.json"].get("pairs") or []), None
    )
    return [
        "The test cannot rank variants.",
        "",
        (
            f"- This run has {ctx.n_patients} test patients ({classes or 'class counts undefined'}). The deployed variant's accuracy has "
            f"a Wilson 95 % interval of {_interval(accuracy.get('wilson95'))} and its ROC-AUC a bootstrap 95 % interval of "
            f"{_interval((deployed.get('roc_auc') or {}).get('ci95'))}: these widths are what the data allow."
        ),
        (
            "- Planning values for 30 test patients, 15 per class (EVALUATION §3.8, DATASET §7.2; a-priori, not measured from "
            "these data): the Wilson accuracy interval is about ±11 to ±13 percentage points (27 of 30 correct gives "
            "[0.744, 0.965]); the ROC-AUC half-width is about ±0.117 at an AUC of 0.90 (Hanley-McNeil); the smallest "
            "detectable paired ΔAUC is about 0.149."
        ),
        (
            f"- The exact McNemar test needs at least {floor if floor is not None else 'undefined'} discordant slides in one "
            "direction to reach p < 0.05."
        ),
        (
            "- Every comparison here is descriptive: differences between variants are not ranked, and claims about variants "
            "stay with the Phase 9 corrected CV tests (section 4)."
        ),
        "",
    ]


def _section_deviations(ctx: _Ctx) -> list[str]:
    out = ctx.out
    lines = ["Deviations from the paper (PAPER.md §8) and the design choices of R-24:", ""]
    lines += [f"- {ident}: {text}" for ident, text in PAPER_DEVIATIONS]
    lines += ["", "Amendment of D-23 and D-24:", "", f"- {RNG_DEVIATION}.", ""]
    deviations = [d for d in out.manifest.get("deviations") or [] if isinstance(d, Mapping)]
    if deviations:
        lines += ["Run-level deviations recorded in the run manifest:", ""]
        lines += [f"- {d.get('kind')} ({d.get('decision')}): {d.get('message')}" for d in deviations]
        lines += [""]
    if out.own_access_index > 1:
        record = out.access_record or {}
        lines += [
            f"This run is test access {out.own_access_index}; the reason recorded for it: {record.get('reason') or 'undefined'}.",
            "",
        ]
    reruns = [r for r in out.manifest.get("reruns") or [] if isinstance(r, Mapping)]
    lines += ["Reruns (each recomputed under the same access):", ""]
    if not reruns:
        return [*lines, "None: the held-out files are those of access 1.", ""]
    rows = []
    for entry in reruns:
        files = entry.get("files_changed") or []
        shown = f"{len(files)} file(s)" if ctx.published else (", ".join(str(f) for f in files) or "none")
        rows.append([
            str(entry.get("n")), str(entry.get("stage")), _cell(entry.get("reason")), _short(entry.get("code_commit")),
            _cell(shown), str(entry.get("created_at")),
        ])
    lines += _table(["n", "Stage", "Reason", "Code commit", "Files changed", "Created"], rows)
    return lines


def _section_limitations(ctx: _Ctx) -> list[str]:
    items = [
        "TCGA-NSCLC is a research cohort, not a clinical screening population; the model is not clinically validated.",
        "Only FFPE diagnostic slides are used.",
        "The encoders are ImageNet-trained backbones, not pathology foundation models.",
        "There is no external test set: the held-out test is site-disjoint inside TCGA-NSCLC.",
        "Site and scanner effects may remain in the features; the strata tables are descriptive only.",
        f"The held-out test has {ctx.n_patients} patients: every interval is wide and the test cannot rank variants.",
        (
            "Attention weights are an association with the prediction, not an explanation of it; there is no gallery review "
            "(the top-k patch gallery is not reviewed by a pathologist) and no localisation accuracy (TCGA DX slides carry no "
            "region annotations)."
        ),
        (
            "The temperature comes from pooled out-of-fold logits of the CV fold models and is applied to the refit model as an "
            "approximation; it was never fitted on the test."
        ),
        (
            "V1, V3, V4 and V5 use ConvNeXtV2 features (CC-BY-NC-4.0): the non-commercial restriction propagates to every "
            "checkpoint trained on them."
        ),
        "The paper values are 2-D CT, 4-class numbers; none is comparable with these whole-slide, 2-class results.",
    ]
    if ctx.synthetic:
        items.append("This run is a synthetic fixture: nothing in it is a performance claim.")
    return [*[f"- {item}" for item in items], ""]


def _section_shortcut(ctx: _Ctx) -> list[str]:
    payload = ctx.out.latest["cv_vs_test.json"]
    variants = payload.get("variants") or {}
    triggered = [v for v in sorted(variants, key=_variant_order) if (variants[v] or {}).get("shortcut_review_required")]
    threshold = next((e.get("shortcut_roc_auc_threshold") for e in variants.values() if isinstance(e, Mapping)), None)
    limit = f"{threshold:g}" if _finite(threshold) is not None else "the threshold"
    if not payload.get("shortcut_review_required") and not triggered:
        return [
            f"Not triggered: the deployed variant's held-out ROC-AUC is not above {limit}.",
            "",
        ]
    names = ", ".join(triggered) or "the deployed variant"
    return [
        (
            f"Shortcut review required: the held-out ROC-AUC of {names} is above {limit}. Before this result is relied on, "
            "check that the model does not read the scanner, the magnification or the site instead of the tissue; the strata "
            "tables of section 6 are the starting point."
        ),
        "",
    ]


def _section_disclosure(ctx: _Ctx) -> list[str]:
    out = ctx.out
    manifest = out.manifest
    peeks = [p for p in manifest.get("prior_test_inferences") or [] if isinstance(p, Mapping)]
    lines = [
        f"- {wording.held_out_access_line(out.access_count, out.rerun_count)}.",
        (
            "- The deployed variant was fixed by the pre-registered protocol before the test; no threshold, temperature or "
            "hyper-parameter was chosen or fitted on the test slides."
        ),
    ]
    seed = manifest.get("seed_refits") or {}
    if seed.get("skipped") or manifest.get("evv02_partial"):
        lines += ["- Seed stability was not run (seed refits skipped); fold stability only."]
    if not peeks:
        lines += ["- Prior peeks (D-04): none; no result of a trained model on a test slide existed before this run."]
        return [*lines, ""]
    per_model: dict[str, int] = {}
    for peek in peeks:
        per_model[str(peek.get("model_id"))] = per_model.get(str(peek.get("model_id")), 0) + 1
    lines += [
        (
            f"- Prior peeks (D-04): {len(peeks)} result(s) of trained models on test slides existed before this run; the run "
            "was not blocked, but they cannot be undone."
        ),
        "",
    ]
    lines += _table(["Model", "Results on test slides"], [[m, str(n)] for m, n in sorted(per_model.items())])
    if not ctx.published:
        lines += _table(
            ["Inference", "Model", "Created"],
            [[str(p.get("inference_id")), str(p.get("model_id")), str(p.get("created_at"))] for p in peeks],
        )
    return lines


def _section_provenance(ctx: _Ctx) -> list[str]:
    out = ctx.out
    manifest = out.manifest
    git = manifest.get("git") if isinstance(manifest.get("git"), Mapping) else {}
    freeze = manifest.get("freeze") if isinstance(manifest.get("freeze"), Mapping) else {}
    software = manifest.get("software") if isinstance(manifest.get("software"), Mapping) else {}
    boot = ctx.metrics.get("bootstrap") or {}
    lines = [
        (
            "This report is rendered from the JSON files of the run, the paper values file and the Phase 9 stats; the JSON keeps "
            "the unrounded values and every number here is rounded to 3 decimals at render time only."
        ),
        "",
        f"- Code commit: {_short(git.get('commit'))}{' (dirty working tree)' if git.get('dirty') else ''}",
        f"- Plan sha256: {_short(manifest.get('plan_sha256'))}",
        f"- Evaluation protocol sha256: {_short(manifest.get('eval_protocol_sha256'))}",
        f"- CV split sha256: {_short(manifest.get('cv_split_sha256'))}",
        f"- Test set sha256: {_short(freeze.get('test_set_sha256') or (manifest.get('split') or {}).get('test_set_sha256'))}",
        f"- Frozen set sha256: {_short(manifest.get('frozen_set_sha256'))}",
        f"- Access subject sha256: {_short(manifest.get('subject_sha256'))}",
        (
            f"- Members: {freeze.get('n_frozen')} frozen, {freeze.get('n_fold')} fold, {freeze.get('n_seed')} seed; "
            f"bootstrap B = {boot.get('B')}, seed {boot.get('seed')}"
        ),
        f"- Device: {manifest.get('device')}; torch threads: {manifest.get('torch_threads')}",
        f"- Software: {', '.join(f'{k} {v}' for k, v in sorted(software.items()) if k in SOFTWARE_SHOWN) or 'undefined'}",
    ]
    if not ctx.published:
        lines += [f"- Lock file sha256 after the last access: {manifest.get('lock_file_sha256_after') or 'undefined'}"]
        outputs = (manifest.get("run") or {}).get("outputs") or {}
        if outputs:
            lines += ["", "Run files (sha256 prefixes of the access-1 outputs):", ""]
            lines += _table(["File", "sha256"], [[f"test/{name}", _short(sha)] for name, sha in sorted(outputs.items())])
    return [*lines, ""]


SECTION_BUILDERS = (
    "_section_header", "_section_results", "_section_cv_vs_test", "_section_comparisons", "_section_calibration",
    "_section_strata", "_section_attention", "_section_paper", "_section_small_n", "_section_deviations",
    "_section_limitations", "_section_shortcut", "_section_disclosure", "_section_provenance",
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
    if published:
        lines += [PUBLISHED_NOTE, ""]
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


def _scan_published_text(text: str) -> None:
    """The FULL privacy scan of the published copy, internal ids included (RESEARCH C7); a finding writes nothing (exit 3).

    The report is scanned as one string under a fixed key, so a finding names only its kind and a fixed pointer, never the
    text. URLs are refused too: the TCGA acknowledgement and citation are cited by constant name, never retyped.
    """
    findings = privacy.scan_public_payload({"body": text}, forbid_internal_ids=True)
    if findings:
        kinds = sorted({f.kind for f in findings})
        raise ReportError(
            "sanitisation_failed",
            f"The published copy would carry {', '.join(kinds)} ({len(findings)} finding(s)); nothing was written.",
        )


def _run(args: argparse.Namespace) -> tuple[int, int | None]:
    run_dir = resolve_run_dir(args.run_dir)
    paper = load_paper_values(_resolve_paper_values(args.paper_values))
    outputs = load_run_outputs(run_dir)
    if args.publish and not outputs.trained:
        raise ReportError(
            "synthetic_run_refused",
            "A SYNTHETIC-TESTED run is never published: its numbers are a pipeline check, not performance.",
        )
    # everything is rendered and scanned before anything is written: a finding in any text writes no file at all
    report = render_report(outputs, paper)
    _scan_run_text(report)
    published = None
    if args.publish:
        published = render_report(outputs, paper, published=True)
        _scan_published_text(published)
    report_path = run_dir / REPORT_FILE
    _atomic_write_text(report_path, report)
    published_path = None
    if published is not None:
        published_path = repo_root() / PUBLISHED_REPORT_REL
        _atomic_write_text(published_path, published)
    print(json.dumps({
        "run_id": outputs.run_id,
        "honesty_level": outputs.manifest.get("honesty_level"),
        "test_access_count": outputs.access_count,
        "rerun_count": outputs.rerun_count,
        "sections": len(SECTION_TITLES),
        "report": str(report_path.resolve()),
        "published": None if published_path is None else str(published_path.resolve()),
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
    ap.add_argument(
        "--publish", action="store_true",
        help=f"also write the aggregates-only copy {PUBLISHED_REPORT_REL} under the repository root (refuses a synthetic run)",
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
