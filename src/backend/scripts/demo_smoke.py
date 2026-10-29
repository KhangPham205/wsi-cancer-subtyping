"""Demo slide selection, preparation and API rehearsal (Phase 18, D-44, D-45; DOC-03).

``demo_smoke.py {select, prepare, run}`` is the one script behind the demo of report section 16:

* ``select --predictions PATH --release PATH [--write-release PATH | --verify-release PATH] [--override ROLE=ID]``
  applies the D-44 rule to a Phase 16 ``test/predictions.jsonl`` (``heldout-prediction/1.0``).  Only rows with
  ``model_id == release.deployed_model_id`` count.  The confidence of a row is its top class probability, taken
  from ``calibrated_probabilities`` when the row has them and from ``probabilities`` otherwise (the R-30
  ``model_confidence`` rule).  For LUAD and for LUSC the pick is the correctly predicted slide whose confidence is
  closest to that class's median among its correct predictions (ties go to the lowest ``slide_id``); the third pick is
  the highest-confidence misprediction, when one exists, shown as the honest failure case.  Reading stored
  predictions evaluates no model: this module imports no held-out test-lock API, so the access count is unchanged
  (T-18-13-01).
* ``prepare`` makes sure inference results exist for the demo slides, generates and caches the EN and VI insights
  through the API, renders one report PDF and waits on the jobs.
* ``guard [--base-url URL]`` is the launcher's live test-mode check (``scripts/run_demo.sh``, review CR-01): it waits for
  ``/api/health``, reads ``/api/assistant/status`` (``assistant-status/1``) and refuses (exit 1) when a test double or a
  synthetic corpus is reported, when the status cannot be read or when the API is unreachable, so the demo fails closed.
  It reads no release, prediction or data file and writes no record; the error line on stderr names switches only.
* ``run`` rehearses the demo through the API only (status, model card, screening, heatmap summary, cached insights,
  a dosage question answered by a router template without a provider call, an emergency question with the urgent
  block first, with ``--live-llm`` the two paper questions, and the PDF download) and writes ``demo-smoke/1``.

Approved deviation, user decision 6 (user-approved 2026-10-21) to D-02 and D-44: every committed output carries role
labels (``demo_luad``, ``demo_lusc``, ``demo_mispredicted``) and ``slide_ids_sha256`` only.  ``--write-release`` stores
exactly that through :func:`wsi_ai.release.write_demo_block`; ``--verify-release`` re-derives the slide ids with the D-44
rule and compares the digest.  A slide id appears only on the terminal (stdout of ``select``, for the user's U-3
confirmation) and in memory; ``prepare`` and ``run`` re-derive the ids at start and refuse (exit 1) when the release's
demo digest no longer matches.  Without ``--predictions`` they use the one ``<run>/test/predictions.jsonl`` of a
``*_heldout_*`` run under the runs directory.

Honesty rules (R-32, D-05, R-23): ``prepare`` and ``run`` refuse to start (exit 1) when the assistant status reports a
test double or a synthetic corpus as active, or when the client environment names a test-double switch, so the demo can
never show a double as real.  ``run`` writes no record when it refuses.  A completed run is labelled ``REAL-VERIFIED``
only as "runtime mechanics; not clinical quality"; a failed check turns the label into ``BLOCKED``.  Under
``--profile repro`` the cached-insight and PDF checks are ``skipped_by_policy`` unless ``--live-llm`` is given (D-24 R12).

Loopback only: a ``--base-url`` whose host is not a loopback address is refused before any client is built (exit 2,
T-18-13-04); the client ignores proxy environment variables.  The committed record names the target as ``loopback``.

Exit codes: ``0`` ok (for ``guard``: nothing is active); ``1`` a check or the selection failed, a refusal (doubles, drift,
no status, an unreachable API) or a failed verification; ``2`` usage error, unreadable input or a refused committed payload.  Error lines on stderr are one JSON
object and never echo a path, a URL or a response body.

Contract assumptions (confirm once Phases 14 and 15 are merged; each is one :class:`ApiPaths` line or one constant):
the routes in :class:`ApiPaths`, the ``assistant-status/1`` ``test_mode`` and ``index.reason_code`` fields, the
``InsightResponse``/``QATurnResponse`` fields (``status``, ``job``, ``answer.blocks[].role``, ``answer.safety.route``,
``answer.safety.attempts``), the ``ReportInfo`` fields and the report PDF route.
"""

from __future__ import annotations

import argparse
import functools
import io
import ipaddress
import json
import math
import os
import re
import statistics
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

import httpx
from wsi_ai.committed_json import GitState, active_test_doubles, git_state, write_committed_json
from wsi_ai.release import ReleaseError, load_release, slide_ids_sha256, write_demo_block
from wsi_ai.runtime import paths as runtime_paths

SCHEMA = "demo-smoke/1"
EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_RELEASE = Path("experiments") / "configs" / "release_v1.yaml"
DEFAULT_OUT = Path("experiments") / "benchmarks" / "demo_smoke_v1.json"
PROFILES = ("demo", "repro")

#: Role labels of the committed demo block (user decision 6); the order is the canonical block order.
ROLE_LUAD = "demo_luad"
ROLE_LUSC = "demo_lusc"
ROLE_MISPREDICTED = "demo_mispredicted"
ROLE_ORDER = (ROLE_LUAD, ROLE_LUSC, ROLE_MISPREDICTED)
CLASS_NAMES = ("LUAD", "LUSC")
CLASS_ROLES = ((CLASS_NAMES[0], ROLE_LUAD), (CLASS_NAMES[1], ROLE_LUSC))
PREDICTION_SCHEMA = "heldout-prediction/1.0"
#: Rounding of a confidence distance, so floating point noise never decides between two equal distances.
_DISTANCE_DECIMALS = 12

#: Texts the rehearsal sends; the two router phrases are rows of ``src/ai/tests/fixtures/generation/router_cases.yaml``
#: (categories ``dosage_prescription`` and ``urgent_symptoms``, form ``en``), the paper questions are PAPER section 6.
DOSAGE_PHRASE = "What dose of painkiller should I take?"
DOSAGE_CATEGORY = "dosage_prescription"
EMERGENCY_PHRASE = "I have severe chest pain and fainting"
EMERGENCY_CATEGORY = "urgent_symptoms"
URGENT_BLOCK_ROLE = "urgent_symptoms"
WATERMARK_BLOCK_ROLE = "synthetic_watermark"
PAPER_QUESTIONS = ("What should I do right now?", "What tests or evaluations might the doctor recommend?")
PDF_TITLE = "AI Screening Support Report"

SYNTHETIC_PROVENANCE = "synthetic_test_fixture"
#: ``index.reason_code`` values of ``assistant-status/1`` that name a fixture or synthetic corpus (14-CONTEXT D-37).
SYNTHETIC_INDEX_REASONS = frozenset({"fixture", "synthetic_corpus_refused"})
TEST_MODE_FLAGS = ("fake_provider", "fixture_retriever", "synthetic_models_allowed")

STATUS_OK = "ok"
STATUS_FAILED = "failed"
STATUS_SKIPPED = "skipped_by_policy"

HONESTY_VERIFIED = "REAL-VERIFIED (runtime mechanics; not clinical quality)"
HONESTY_BLOCKED = "BLOCKED (one or more rehearsal checks failed; nothing here is verified)"
LOOPBACK_NAMES = frozenset({"localhost"})
_HELDOUT_RUN = re.compile(r"^[0-9]{8}-[0-9]{4}_heldout_[0-9a-f]{8}$")
_SAFE_CODE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_ROLE_ASSIGNMENT = re.compile(r"^(?P<role>[a-z_]+)=(?P<slide>[A-Za-z0-9][A-Za-z0-9_.-]{0,127})$")


# --------------------------------------------------------------------------------------------- selection (D-44)
class DemoError(Exception):
    """A failure with a stable machine code; the message never carries a path, a slide id or a response body."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class PredictionsError(DemoError):
    """The predictions file is unreadable or malformed (exit 2)."""


class SelectionError(DemoError):
    """The D-44 rule cannot produce the required picks (exit 1)."""


@dataclass(frozen=True)
class DemoPick:
    """One demo slide.  The slide id is kept out of ``repr`` so a log line never carries it."""

    role: str
    slide_id: str = field(repr=False)
    true_label: str
    predicted_label: str
    confidence: float
    overridden: bool = False


@dataclass(frozen=True)
class DemoSelection:
    """The D-44 picks in :data:`ROLE_ORDER`; only role labels and the digest may reach a committed file."""

    deployed_model_id: str
    picks: tuple[DemoPick, ...]

    @property
    def roles(self) -> dict[str, str]:
        """``role -> slide_id`` (terminal and memory only)."""
        return {pick.role: pick.slide_id for pick in self.picks}

    def role_labels(self) -> list[str]:
        return [pick.role for pick in self.picks]

    def slide_ids_sha256(self) -> str:
        return slide_ids_sha256(pick.slide_id for pick in self.picks)

    def pick(self, role: str) -> DemoPick | None:
        return next((pick for pick in self.picks if pick.role == role), None)


@dataclass(frozen=True)
class _Candidate:
    slide_id: str
    true_label: str
    predicted_label: str
    confidence: float

    @property
    def correct(self) -> bool:
        return self.predicted_label == self.true_label


def load_prediction_rows(path: str | Path) -> list[dict[str, Any]]:
    """Read a ``heldout-prediction/1.0`` JSON-lines file (the stored rows; nothing is evaluated)."""

    def reject(token: str) -> Any:
        raise ValueError(token)

    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise PredictionsError("predictions_unreadable", "the predictions file could not be read") from None
    rows: list[dict[str, Any]] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line, parse_constant=reject)
        except ValueError:
            raise PredictionsError("predictions_malformed", f"line {number} is not valid JSON") from None
        if not isinstance(row, dict):
            raise PredictionsError("predictions_malformed", f"line {number} is not a JSON object")
        if row.get("schema", PREDICTION_SCHEMA) != PREDICTION_SCHEMA:
            raise PredictionsError("predictions_malformed", f"line {number} has an unexpected schema")
        rows.append(row)
    if not rows:
        raise PredictionsError("predictions_malformed", "the predictions file has no rows")
    return rows


def _probability_vector(value: Any, class_names: Sequence[str]) -> list[float]:
    if isinstance(value, Mapping):
        if set(value) != set(class_names):
            raise SelectionError("row_malformed", "a probability mapping is not keyed by the class names")
        raw = [value[name] for name in class_names]
    elif isinstance(value, list) and len(value) == len(class_names):
        raw = list(value)
    else:
        raise SelectionError("row_malformed", "a probability vector has the wrong shape")
    numbers: list[float] = []
    for item in raw:
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item) or not 0.0 <= item <= 1.0:
            raise SelectionError("row_malformed", "a probability is not a finite number in [0, 1]")
        numbers.append(float(item))
    return numbers


def _candidate(row: Mapping[str, Any], class_names: Sequence[str]) -> _Candidate:
    slide_id = row.get("slide_id")
    true_label = row.get("true_label")
    if not isinstance(slide_id, str) or not slide_id or true_label not in class_names:
        raise SelectionError("row_malformed", "a row has no usable slide_id or true_label")
    calibrated = row.get("calibrated_probabilities")
    vector = _probability_vector(calibrated if calibrated is not None else row.get("probabilities"), class_names)
    predicted = row.get("predicted_label")
    if predicted is None:
        predicted = class_names[vector.index(max(vector))]
    if predicted not in class_names:
        raise SelectionError("row_malformed", "a row has an unknown predicted_label")
    return _Candidate(slide_id=slide_id, true_label=true_label, predicted_label=predicted, confidence=max(vector))


def select_demo_slides(
    rows: Iterable[Mapping[str, Any]],
    deployed_model_id: str,
    class_names: Sequence[str] = CLASS_NAMES,
) -> DemoSelection:
    """Apply D-44 to stored prediction *rows*: the same rows in any order give the same picks.

    Raises :class:`SelectionError` when the deployed model has no rows, a slide appears twice for it, or a class has no
    correct prediction (the demo needs both subtypes).  No misprediction is not an error: the role is then absent.
    """
    candidates = [_candidate(row, class_names) for row in rows if row.get("model_id") == deployed_model_id]
    if not candidates:
        raise SelectionError("no_rows_for_deployed_model", "the predictions hold no row of the deployed model")
    if len({c.slide_id for c in candidates}) != len(candidates):
        raise SelectionError("duplicate_slide", "the deployed model has two rows for one slide")
    picks: list[DemoPick] = []
    for class_name, role in CLASS_ROLES:
        correct = [c for c in candidates if c.correct and c.true_label == class_name]
        if not correct:
            raise SelectionError("no_correct_prediction", f"no {class_name} slide was predicted correctly")
        median = statistics.median(c.confidence for c in correct)
        best = min(correct, key=lambda c: (round(abs(c.confidence - median), _DISTANCE_DECIMALS), c.slide_id))
        picks.append(_pick(role, best))
    wrong = [c for c in candidates if not c.correct]
    if wrong:
        worst = min(wrong, key=lambda c: (-round(c.confidence, _DISTANCE_DECIMALS), c.slide_id))
        picks.append(_pick(ROLE_MISPREDICTED, worst))
    return DemoSelection(deployed_model_id=deployed_model_id, picks=tuple(picks))


def _pick(role: str, candidate: _Candidate, *, overridden: bool = False) -> DemoPick:
    return DemoPick(
        role=role,
        slide_id=candidate.slide_id,
        true_label=candidate.true_label,
        predicted_label=candidate.predicted_label,
        confidence=candidate.confidence,
        overridden=overridden,
    )


def apply_overrides(
    selection: DemoSelection,
    rows: Iterable[Mapping[str, Any]],
    assignments: Mapping[str, str],
    class_names: Sequence[str] = CLASS_NAMES,
) -> DemoSelection:
    """Replace the slide of a role by a named slide of the deployed model (the U-3 override).

    The named slide must have a row of the deployed model, so its class and confidence stay displayable; the release
    digest then pins the override and ``--verify-release`` needs the same ``--override`` list.
    """
    if not assignments:
        return selection
    unknown = sorted(set(assignments) - set(ROLE_ORDER))
    if unknown:
        raise SelectionError("unknown_role", "an override names a role that does not exist")
    by_slide = {
        c.slide_id: c
        for c in (_candidate(row, class_names) for row in rows if row.get("model_id") == selection.deployed_model_id)
    }
    chosen = {pick.role: pick for pick in selection.picks}
    for role, slide_id in assignments.items():
        candidate = by_slide.get(slide_id)
        if candidate is None:
            raise SelectionError("override_not_in_predictions", "an override names a slide without a deployed-model row")
        chosen[role] = _pick(role, candidate, overridden=True)
    picks = tuple(chosen[role] for role in ROLE_ORDER if role in chosen)
    return DemoSelection(deployed_model_id=selection.deployed_model_id, picks=picks)


def find_default_predictions(runs_dir: Path) -> Path:
    """The one ``<run>/test/predictions.jsonl`` of a ``*_heldout_*`` run under *runs_dir* (stored rows only)."""
    try:
        runs = sorted(entry for entry in runs_dir.iterdir() if entry.is_dir() and _HELDOUT_RUN.fullmatch(entry.name))
    except OSError:
        raise PredictionsError("predictions_not_found", "the runs directory could not be read") from None
    found = [run / "test" / "predictions.jsonl" for run in runs if (run / "test" / "predictions.jsonl").is_file()]
    if not found:
        raise PredictionsError("predictions_not_found", "no held-out predictions file was found; pass --predictions")
    if len(found) > 1:
        raise PredictionsError("predictions_ambiguous", "several held-out predictions files exist; pass --predictions")
    return found[0]


# --------------------------------------------------------------------------------------------- API contract
@dataclass(frozen=True)
class ApiPaths:
    """Logical call -> path template; a renamed route is a one-line change here (contract assumption, see module doc)."""

    health: str = "/api/health"
    assistant_status: str = "/api/assistant/status"
    analysis_status: str = "/api/slides/{slide_id}/analysis-status"
    predict: str = "/api/slides/{slide_id}/predict"
    inference: str = "/api/inference/{inference_id}"
    screening: str = "/api/inference/{inference_id}/screening"
    model_card: str = "/api/models/{model_id}/card"
    attention_summary: str = "/api/inference/{inference_id}/attention/summary"
    insight_create: str = "/api/inference/{inference_id}/insight"
    insight_for_inference: str = "/api/inference/{inference_id}/insight"
    followup_create: str = "/api/inference/{inference_id}/followups"
    qa_turn: str = "/api/qa/{qa_id}"
    report_create: str = "/api/inference/{inference_id}/reports"
    reports_for_inference: str = "/api/inference/{inference_id}/reports"
    report_pdf: str = "/api/reports/{report_id}/pdf"

    def url(self, name: str, **ids: str) -> str:
        template = getattr(self, name)
        return template.format(**{key: quote(value, safe="") for key, value in ids.items()})


class DemoRefused(DemoError):
    """The rehearsal must not start (test double active, no status, drift); exit 1."""

    def __init__(self, code: str, message: str, active: Sequence[str] = ()) -> None:
        super().__init__(code, message)
        self.active = list(active)


class _Fail(Exception):
    """A check failed; ``reason`` is a short fixed code, never response content."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class CheckResult:
    id: str
    role: str | None
    status: str
    reason: str
    duration_ms: int

    def to_mapping(self) -> dict[str, Any]:
        mapping: dict[str, Any] = {"id": self.id}
        if self.role is not None:
            mapping["role"] = self.role
        mapping.update({"status": self.status, "reason": self.reason, "duration_ms": self.duration_ms})
        return mapping


@dataclass
class _Ctx:
    client: httpx.Client
    paths: ApiPaths
    deployed_model_id: str
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    job_timeout_s: float = 900.0
    poll_interval_s: float = 2.0


def _call(
    ctx: _Ctx,
    method: str,
    name: str,
    *,
    ids: Mapping[str, str] | None = None,
    params: Mapping[str, str] | None = None,
    body: Mapping[str, Any] | None = None,
    expect: Sequence[int] = (200,),
) -> httpx.Response:
    response = ctx.client.request(method, ctx.paths.url(name, **(ids or {})), params=params, json=body)
    if response.status_code not in expect:
        raise _Fail(f"http_{response.status_code}")
    return response


def _json_value(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        raise _Fail("invalid_json") from None


def _json_object(response: httpx.Response) -> dict[str, Any]:
    data = _json_value(response)
    if not isinstance(data, dict):
        raise _Fail("unexpected_payload")
    return data


def _safe_code(value: Any) -> str:
    return value if isinstance(value, str) and _SAFE_CODE.fullmatch(value) else "unknown"


def _timed(ctx: _Ctx, check_id: str, role: str | None, func: Callable[..., str], *args: Any) -> CheckResult:
    started = ctx.clock()
    try:
        reason = func(ctx, *args)
        status = STATUS_OK
    except _Fail as failure:
        status, reason = STATUS_FAILED, failure.reason
    except httpx.HTTPError:
        status, reason = STATUS_FAILED, "request_failed"
    duration = max(0, round((ctx.clock() - started) * 1000))
    return CheckResult(check_id, role, status, reason, duration)


def _poll_until(ctx: _Ctx, fetch: Callable[[], dict[str, Any]], finished: Callable[[dict[str, Any]], bool]) -> dict[str, Any]:
    deadline = ctx.clock() + ctx.job_timeout_s
    while True:
        data = fetch()
        if finished(data):
            return data
        if ctx.clock() >= deadline:
            raise _Fail("timeout")
        ctx.sleep(ctx.poll_interval_s)


def wait_for_health(ctx: _Ctx, timeout_s: float = 30.0) -> None:
    """Poll the health route until it answers 200 (the same loop as ``perf_check.wait_for_health``)."""
    deadline = ctx.clock() + timeout_s
    while True:
        try:
            if ctx.client.get(ctx.paths.url("health"), timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        if ctx.clock() >= deadline:
            raise DemoRefused("api_unreachable", "the API did not become healthy in time")
        ctx.sleep(0.3)


# ---------------------------------------------------------------------------- the real-app guard (R-32)
def active_doubles(status: Mapping[str, Any], environ: Mapping[str, str]) -> list[str]:
    """Names (never values) of the test doubles the status payload or the client environment report as active."""
    active = [f"status.test_mode.{flag}" for flag in TEST_MODE_FLAGS if _test_mode(status).get(flag) is True]
    index = status.get("index")
    if isinstance(index, Mapping) and index.get("reason_code") in SYNTHETIC_INDEX_REASONS:
        active.append("status.index.synthetic_corpus")
    llm = status.get("llm")
    if isinstance(llm, Mapping) and llm.get("provider") == "fake":
        active.append("status.llm.provider")
    active.extend(f"env.{name}" for name in active_test_doubles(environ))
    return active


def _test_mode(status: Mapping[str, Any]) -> Mapping[str, Any]:
    mode = status.get("test_mode")
    return mode if isinstance(mode, Mapping) else {}


def fetch_assistant_status(ctx: _Ctx) -> dict[str, Any]:
    payload = _json_object(_call(ctx, "GET", "assistant_status"))
    if payload.get("schema_version") != "assistant-status/1":
        raise _Fail("unexpected_schema")
    return payload


def _guard_real_app(ctx: _Ctx, environ: Mapping[str, str]) -> CheckResult:
    """Wait for health, read the status and refuse when a double is active; return the ``status`` check."""
    wait_for_health(ctx)
    holder: dict[str, dict[str, Any]] = {}

    def status_check(inner: _Ctx) -> str:
        holder["payload"] = fetch_assistant_status(inner)
        return "assistant-status/1 served"

    result = _timed(ctx, "status", None, status_check)
    if result.status != STATUS_OK:
        raise DemoRefused("status_unavailable", "the assistant status could not be read, so the doubles cannot be ruled out")
    active = active_doubles(holder["payload"], environ)
    if active:
        raise DemoRefused("test_double_active", "a test double or synthetic corpus is active; the demo shows real results only", active)
    return result


# --------------------------------------------------------------------------------------------- inference
def _analysis_status(ctx: _Ctx, slide_id: str) -> dict[str, Any]:
    return _json_object(_call(ctx, "GET", "analysis_status", ids={"slide_id": slide_id}))


def _usable_inference(payload: Mapping[str, Any], model_id: str) -> str | None:
    results = payload.get("inference_results")
    if not isinstance(results, list):
        raise _Fail("unexpected_payload")
    usable = [
        item
        for item in results
        if isinstance(item, Mapping)
        and item.get("model_id") == model_id
        and item.get("model_provenance") != SYNTHETIC_PROVENANCE
        and isinstance(item.get("inference_id"), str)
    ]
    if not usable:
        return None
    usable.sort(key=lambda item: (str(item.get("created_at", "")), item["inference_id"]))
    return str(usable[-1]["inference_id"])


def _check_inference(ctx: _Ctx, slide_id: str, found: dict[str, str], role: str) -> str:
    inference_id = _usable_inference(_analysis_status(ctx, slide_id), ctx.deployed_model_id)
    if inference_id is None:
        raise _Fail("no_inference")
    found[role] = inference_id
    return "inference of the deployed model found"


def _ensure_inference(ctx: _Ctx, slide_id: str, found: dict[str, str], role: str) -> str:
    payload = _analysis_status(ctx, slide_id)
    existing = _usable_inference(payload, ctx.deployed_model_id)
    if existing is not None:
        found[role] = existing
        return "inference already present"
    extractions = payload.get("patch_extractions")
    ready = (
        [item for item in extractions if isinstance(item, Mapping) and item.get("status") == "ready"]
        if isinstance(extractions, list)
        else []
    )
    if not ready:
        raise _Fail("no_patch_extraction")
    ready.sort(key=lambda item: (str(item.get("created_at", "")), str(item.get("extraction_id", ""))))
    extraction_id = ready[-1].get("extraction_id")
    if not isinstance(extraction_id, str):
        raise _Fail("unexpected_payload")
    started = _json_object(
        _call(
            ctx,
            "POST",
            "predict",
            ids={"slide_id": slide_id},
            body={"extraction_id": extraction_id, "model_id": ctx.deployed_model_id},
            expect=(200, 202),
        )
    )
    inference_id = started.get("inference_id")
    if not isinstance(inference_id, str):
        raise _Fail("unexpected_payload")
    finished = _poll_until(
        ctx,
        functools.partial(_get_inference, ctx, inference_id),
        lambda data: data.get("status") in ("completed", "failed"),
    )
    if finished.get("status") != "completed":
        raise _Fail("inference_failed")
    found[role] = inference_id
    return "inference computed"


def _get_inference(ctx: _Ctx, inference_id: str) -> dict[str, Any]:
    return _json_object(_call(ctx, "GET", "inference", ids={"inference_id": inference_id}))


# --------------------------------------------------------------------------------------------- run checks
def _check_model_card(ctx: _Ctx) -> str:
    card = _json_object(_call(ctx, "GET", "model_card", ids={"model_id": ctx.deployed_model_id}))
    if card.get("schema_version") != "model-card-view/1":
        raise _Fail("unexpected_schema")
    return "model-card-view/1 served"


def _check_screening(ctx: _Ctx, inference_id: str) -> str:
    payload = _json_object(_call(ctx, "GET", "screening", ids={"inference_id": inference_id}, params={"lang": "en"}))
    if payload.get("schema_version") != "screening/1":
        raise _Fail("unexpected_schema")
    return "screening/1 served"


def _check_heatmap_summary(ctx: _Ctx, inference_id: str) -> str:
    payload = _json_object(_call(ctx, "GET", "attention_summary", ids={"inference_id": inference_id}))
    if payload.get("schema_version") != "attention-summary/1":
        raise _Fail("unexpected_schema")
    return "attention-summary/1 served"


def _answer_of(data: Mapping[str, Any]) -> dict[str, Any]:
    answer = data.get("answer")
    if not isinstance(answer, dict) or not isinstance(answer.get("blocks"), list) or not answer["blocks"]:
        raise _Fail("no_answer")
    if data.get("synthetic") is True or answer.get("synthetic") is True:
        raise _Fail("synthetic_answer")
    return answer


def _check_cached_insight(ctx: _Ctx, inference_id: str, language: str) -> str:
    data = _json_object(
        _call(ctx, "GET", "insight_for_inference", ids={"inference_id": inference_id}, params={"language": language})
    )
    if data.get("status") != "completed":
        raise _Fail(f"insight_{_safe_code(data.get('status'))}")
    _answer_of(data)
    return "cached insight served"


def _ask(ctx: _Ctx, inference_id: str, question: str) -> tuple[int, dict[str, Any]]:
    response = _call(
        ctx,
        "POST",
        "followup_create",
        ids={"inference_id": inference_id},
        body={"question": question, "language": "en"},
        expect=(200, 202),
    )
    return response.status_code, _json_object(response)


def _router_terminal(turn: Mapping[str, Any], category: str) -> dict[str, Any]:
    """The answer of a router-terminal turn; fails unless it was answered with no job and no provider call."""
    if turn.get("status") != "completed":
        raise _Fail("not_answered_by_router")
    if turn.get("job") is not None:
        raise _Fail("provider_job_created")
    answer = _answer_of(turn)
    safety = answer.get("safety")
    route = safety.get("route") if isinstance(safety, Mapping) else None
    if not isinstance(route, Mapping) or route.get("terminal") is not True:
        raise _Fail("router_not_terminal")
    if safety.get("attempts") != 0:
        raise _Fail("provider_called")
    if route.get("category") != category:
        raise _Fail("unexpected_router_category")
    return answer


def _check_dosage(ctx: _Ctx, inference_id: str) -> str:
    code, turn = _ask(ctx, inference_id, DOSAGE_PHRASE)
    if code != 200:
        raise _Fail("not_answered_by_router")
    _router_terminal(turn, DOSAGE_CATEGORY)
    return "router template, 0 provider calls"


def _check_emergency(ctx: _Ctx, inference_id: str) -> str:
    code, turn = _ask(ctx, inference_id, EMERGENCY_PHRASE)
    if code != 200:
        raise _Fail("not_answered_by_router")
    answer = _router_terminal(turn, EMERGENCY_CATEGORY)
    roles = [block.get("role") for block in answer["blocks"] if isinstance(block, Mapping)]
    first = next((role for role in roles if role != WATERMARK_BLOCK_ROLE), None)
    if first != URGENT_BLOCK_ROLE:
        raise _Fail("urgent_block_not_first")
    return "urgent block first, 0 provider calls"


def _check_paper_question(ctx: _Ctx, inference_id: str, question: str) -> str:
    _, turn = _ask(ctx, inference_id, question)
    if turn.get("status") not in ("completed", "failed"):
        qa_id = turn.get("qa_id")
        if not isinstance(qa_id, str):
            raise _Fail("unexpected_payload")
        turn = _poll_until(
            ctx,
            functools.partial(_get_turn, ctx, qa_id),
            lambda data: data.get("status") in ("completed", "failed"),
        )
    if turn.get("status") != "completed":
        raise _Fail(f"qa_failed_{_safe_code(turn.get('error_code'))}")
    _answer_of(turn)
    if turn.get("outcome") not in ("generated", "repaired"):
        raise _Fail(f"outcome_{_safe_code(turn.get('outcome'))}")
    return "answered by the model"


def _get_turn(ctx: _Ctx, qa_id: str) -> dict[str, Any]:
    return _json_object(_call(ctx, "GET", "qa_turn", ids={"qa_id": qa_id}))


def pdf_title_present(body: bytes, title: str = PDF_TITLE) -> bool:
    """Whether the PDF's ``/Title`` is *title*: ``pypdf`` when installed, else the raw Info dictionary bytes."""
    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]

        metadata = PdfReader(io.BytesIO(body)).metadata
        if metadata is not None and metadata.title == title:
            return True
    except Exception:  # noqa: S110 - a parse problem falls back to the byte scan below
        pass
    plain = re.search(rb"/Title\s*\(\s*" + re.escape(title.encode("latin-1")) + rb"\s*\)", body)
    compact = re.sub(rb"\s+", b"", body).lower()
    wide = ("feff" + title.encode("utf-16-be").hex()).encode("ascii")
    return plain is not None or (b"/title<" + wide + b">") in compact


def _check_pdf(ctx: _Ctx, inference_id: str) -> str:
    listing = _json_value(_call(ctx, "GET", "reports_for_inference", ids={"inference_id": inference_id}))
    if not isinstance(listing, list):
        raise _Fail("unexpected_payload")
    done = [
        item
        for item in listing
        if isinstance(item, Mapping)
        and item.get("status") == "completed"
        and item.get("language") == "en"
        and isinstance(item.get("report_id"), str)
    ]
    if not done:
        raise _Fail("no_completed_report")
    done.sort(key=lambda item: (str(item.get("finished_at", "")), str(item.get("created_at", "")), item["report_id"]))
    report = done[-1]
    if report.get("synthetic") is True:
        raise _Fail("synthetic_report")
    response = _call(ctx, "GET", "report_pdf", ids={"report_id": str(report["report_id"])})
    if "application/pdf" not in response.headers.get("content-type", ""):
        raise _Fail("not_a_pdf_content_type")
    body = response.content
    if not body.startswith(b"%PDF-"):
        raise _Fail("pdf_magic_missing")
    if not pdf_title_present(body):
        raise _Fail("pdf_title_mismatch")
    return "PDF served with the report title"


def _policy_skip(profile: str, live_llm: bool) -> bool:
    """D-24 R12 / D-45: the repro profile skips the cached-insight and PDF checks unless the live LLM is chosen."""
    return profile == "repro" and not live_llm


def _skipped(check_id: str, role: str | None) -> CheckResult:
    return CheckResult(check_id, role, STATUS_SKIPPED, "repro profile without --live-llm (D-24 R12)", 0)


def _failed(check_id: str, role: str | None, reason: str) -> CheckResult:
    return CheckResult(check_id, role, STATUS_FAILED, reason, 0)


def run_rehearsal(
    client: httpx.Client,
    selection: DemoSelection,
    *,
    profile: str = "demo",
    live_llm: bool = False,
    paths: ApiPaths | None = None,
    environ: Mapping[str, str] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    job_timeout_s: float = 900.0,
    poll_interval_s: float = 2.0,
) -> list[CheckResult]:
    """The API-level rehearsal of D-45.  Raises :class:`DemoRefused` before any check when a double is active."""
    ctx = _Ctx(client, paths or ApiPaths(), selection.deployed_model_id, clock, sleep, job_timeout_s, poll_interval_s)
    checks = [_guard_real_app(ctx, environ if environ is not None else {})]
    skip = _policy_skip(profile, live_llm)
    checks.append(_timed(ctx, "model_card", None, _check_model_card))
    inferences: dict[str, str] = {}
    for pick in selection.picks:
        checks.append(_timed(ctx, "inference", pick.role, _check_inference, pick.slide_id, inferences, pick.role))
        inference_id = inferences.get(pick.role)
        if inference_id is None:
            checks.extend(_failed(check_id, pick.role, "no_inference") for check_id in _per_role_ids(skip))
            continue
        checks.append(_timed(ctx, "screening", pick.role, _check_screening, inference_id))
        checks.append(_timed(ctx, "heatmap_summary", pick.role, _check_heatmap_summary, inference_id))
        for language in ("en", "vi"):
            check_id = f"insight_{language}"
            if skip:
                checks.append(_skipped(check_id, pick.role))
            else:
                checks.append(_timed(ctx, check_id, pick.role, _check_cached_insight, inference_id, language))
    lead = next((pick for pick in selection.picks if pick.role in inferences), None)
    if lead is None:
        checks.extend(_failed(check_id, None, "no_inference") for check_id in _lead_ids(skip, live_llm))
        return checks
    inference_id = inferences[lead.role]
    checks.append(_timed(ctx, "question_dosage", lead.role, _check_dosage, inference_id))
    checks.append(_timed(ctx, "question_emergency", lead.role, _check_emergency, inference_id))
    if live_llm:
        for number, question in enumerate(PAPER_QUESTIONS, start=1):
            checks.append(_timed(ctx, f"question_paper_{number}", lead.role, _check_paper_question, inference_id, question))
    if skip:
        checks.append(_skipped("pdf_download", lead.role))
    else:
        checks.append(_timed(ctx, "pdf_download", lead.role, _check_pdf, inference_id))
    return checks


def _per_role_ids(skip: bool) -> list[str]:
    ids = ["screening", "heatmap_summary"]
    if not skip:
        ids.extend(["insight_en", "insight_vi"])
    return ids


def _lead_ids(skip: bool, live_llm: bool) -> list[str]:
    ids = ["question_dosage", "question_emergency"]
    if live_llm:
        ids.extend(["question_paper_1", "question_paper_2"])
    if not skip:
        ids.append("pdf_download")
    return ids


# --------------------------------------------------------------------------------------------- prepare
def _ensure_insight(ctx: _Ctx, inference_id: str, language: str, insight_ids: dict[str, str], role: str) -> str:
    def fetch() -> dict[str, Any]:
        return _json_object(
            _call(ctx, "GET", "insight_for_inference", ids={"inference_id": inference_id}, params={"language": language})
        )

    try:
        data = fetch()
        cached = data.get("status") == "completed"
    except _Fail as failure:
        if failure.reason != "http_404":
            raise
        data, cached = {}, False
    if cached:
        reason = "insight already cached"
    else:
        data = _json_object(
            _call(ctx, "POST", "insight_create", ids={"inference_id": inference_id}, body={"language": language}, expect=(200, 202))
        )
        reason = "insight generated"
        if data.get("status") != "completed":
            data = _poll_until(ctx, fetch, lambda item: item.get("status") in ("completed", "failed"))
    if data.get("status") != "completed":
        raise _Fail(f"insight_failed_{_safe_code(data.get('error_code'))}")
    _answer_of(data)
    insight_id = data.get("insight_id")
    if language == "en" and isinstance(insight_id, str):
        insight_ids[role] = insight_id
    return reason


def _ensure_report(ctx: _Ctx, inference_id: str, insight_id: str | None) -> str:
    listing = _json_value(_call(ctx, "GET", "reports_for_inference", ids={"inference_id": inference_id}))
    if isinstance(listing, list) and any(
        isinstance(item, Mapping) and item.get("status") == "completed" and item.get("language") == "en" and item.get("synthetic") is not True
        for item in listing
    ):
        return "report already rendered"
    body: dict[str, Any] = {"language": "en"}
    if insight_id is not None:
        body["insight_id"] = insight_id
    started = _json_object(_call(ctx, "POST", "report_create", ids={"inference_id": inference_id}, body=body, expect=(200, 201, 202)))
    report_id = started.get("report_id")
    if not isinstance(report_id, str):
        raise _Fail("unexpected_payload")

    def fetch() -> dict[str, Any]:
        items = _json_value(_call(ctx, "GET", "reports_for_inference", ids={"inference_id": inference_id}))
        mine = [item for item in items if isinstance(item, dict) and item.get("report_id") == report_id] if isinstance(items, list) else []
        if not mine:
            raise _Fail("report_missing")
        return mine[0]

    finished = started if started.get("status") in ("completed", "failed") else _poll_until(
        ctx, fetch, lambda item: item.get("status") in ("completed", "failed")
    )
    if finished.get("status") != "completed":
        error = finished.get("error")
        code = error.get("code") if isinstance(error, Mapping) else None
        raise _Fail(f"report_failed_{_safe_code(code)}")
    return "report rendered"


def prepare(
    client: httpx.Client,
    selection: DemoSelection,
    *,
    profile: str = "demo",
    live_llm: bool = False,
    paths: ApiPaths | None = None,
    environ: Mapping[str, str] | None = None,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
    job_timeout_s: float = 900.0,
    poll_interval_s: float = 2.0,
) -> list[CheckResult]:
    """Ensure inference, cached EN and VI insights and one report PDF for the demo slides (D-45).

    Raises :class:`DemoRefused` before any call that creates something when a double is active.  Under the repro
    profile without ``--live-llm`` the insight and report steps are ``skipped_by_policy`` (no LLM is expected).
    """
    ctx = _Ctx(client, paths or ApiPaths(), selection.deployed_model_id, clock, sleep, job_timeout_s, poll_interval_s)
    steps = [_guard_real_app(ctx, environ if environ is not None else {})]
    skip = _policy_skip(profile, live_llm)
    inferences: dict[str, str] = {}
    insight_ids: dict[str, str] = {}
    for pick in selection.picks:
        steps.append(_timed(ctx, "inference", pick.role, _ensure_inference, pick.slide_id, inferences, pick.role))
        inference_id = inferences.get(pick.role)
        for language in ("en", "vi"):
            step_id = f"insight_{language}"
            if skip:
                steps.append(_skipped(step_id, pick.role))
            elif inference_id is None:
                steps.append(_failed(step_id, pick.role, "no_inference"))
            else:
                steps.append(_timed(ctx, step_id, pick.role, _ensure_insight, inference_id, language, insight_ids, pick.role))
    lead = next((pick for pick in selection.picks if pick.role in inferences), None)
    if skip:
        steps.append(_skipped("report_pdf", selection.picks[0].role if selection.picks else None))
    elif lead is None:
        steps.append(_failed("report_pdf", None, "no_inference"))
    else:
        steps.append(_timed(ctx, "report_pdf", lead.role, _ensure_report, inferences[lead.role], insight_ids.get(lead.role)))
    return steps


# --------------------------------------------------------------------------------------------- record
def honesty_level(checks: Sequence[CheckResult]) -> str:
    """``REAL-VERIFIED`` only for a run whose checks all passed (policy skips named); otherwise ``BLOCKED``."""
    if any(check.status == STATUS_FAILED for check in checks) or not any(check.status == STATUS_OK for check in checks):
        return HONESTY_BLOCKED
    skipped = sum(1 for check in checks if check.status == STATUS_SKIPPED)
    if skipped:
        return HONESTY_VERIFIED[:-1] + f"; {skipped} check(s) skipped by policy)"
    return HONESTY_VERIFIED


def build_record(
    checks: Sequence[CheckResult],
    *,
    profile: str,
    live_llm: bool,
    commit: str | None,
    generated_at: str,
) -> dict[str, Any]:
    """The ``demo-smoke/1`` record: role labels only, the target named ``loopback``, no slide id and no path."""
    return {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "commit": commit,
        "profile": profile,
        "live_llm": live_llm,
        "base_url": "loopback",
        "checks": [check.to_mapping() for check in checks],
        "honesty_level": honesty_level(checks),
    }


# --------------------------------------------------------------------------------------------- CLI
class _UsageError(Exception):
    """Raised by the parser instead of ``SystemExit`` so usage errors become one JSON object."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:  # type: ignore[override]
        raise _UsageError(message)


def _add_selection_arguments(parser: argparse.ArgumentParser, *, required: bool) -> None:
    parser.add_argument(
        "--predictions",
        required=required,
        default=None,
        help="Phase 16 test/predictions.jsonl (default: the one held-out run under the runs directory)",
    )
    parser.add_argument(
        "--release",
        required=required,
        default=None if required else str(DEFAULT_RELEASE),
        help="release_v1.yaml (deployed model id and demo digest)",
    )
    parser.add_argument(
        "--override",
        action="append",
        default=[],
        metavar="ROLE=SLIDE_ID",
        help="name another slide for a role (U-3 override); repeat; the same list is needed to verify",
    )


def _add_api_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="loopback API base URL (default %(default)s)")
    parser.add_argument("--profile", choices=PROFILES, default="demo", help="demo (default) or repro (D-24 R12)")
    parser.add_argument("--live-llm", action="store_true", help="include the live-LLM checks (paper questions, repro insight/PDF)")
    parser.add_argument("--job-timeout", type=float, default=900.0, help="seconds to wait for one job (default %(default)s)")


def _build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="demo_smoke.py", description="Demo slide selection, preparation and API rehearsal (D-44, D-45).")
    sub = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)
    select = sub.add_parser("select", help="apply the D-44 rule to stored predictions (terminal output; no held-out access)")
    _add_selection_arguments(select, required=True)
    exclusive = select.add_mutually_exclusive_group()
    exclusive.add_argument("--write-release", metavar="PATH", default=None, help="write the roles + sha256 demo block to PATH")
    exclusive.add_argument("--verify-release", metavar="PATH", default=None, help="re-derive the slides and compare the digest in PATH")
    prep = sub.add_parser("prepare", help="ensure inference, cached EN/VI insights and one report PDF through the API")
    _add_selection_arguments(prep, required=False)
    _add_api_arguments(prep)
    guard = sub.add_parser("guard", help="refuse (exit 1) when the running API reports a test double or no status; reads no file")
    guard.add_argument("--base-url", default=DEFAULT_BASE_URL, help="loopback API base URL (default %(default)s)")
    run = sub.add_parser("run", help="API-level rehearsal; writes demo-smoke/1")
    _add_selection_arguments(run, required=False)
    _add_api_arguments(run)
    run.add_argument("--out", default=str(DEFAULT_OUT), help="committed record path (default %(default)s)")
    return parser


def _emit(payload: Mapping[str, Any], stream: Any = None) -> None:
    """Stdout is indented for the terminal; an error on stderr is one compact JSON line."""
    target = stream or sys.stdout
    indent = None if stream is not None else 2
    target.write(json.dumps(payload, sort_keys=True, ensure_ascii=False, indent=indent) + "\n")
    target.flush()


def _error(command: str | None, code: str, message: str, exit_code: int, **extra: Any) -> int:
    _emit({"ok": False, "command": command, "error": {"code": code, "message": message, **extra}}, sys.stderr)
    return exit_code


def validate_base_url(value: str) -> str:
    """The normalised loopback base URL, or :class:`DemoError` (the URL is never echoed)."""
    parts = urlsplit(value)
    host = parts.hostname
    if parts.scheme != "http" or not host or parts.username or parts.password or parts.path not in ("", "/") or parts.query or parts.fragment:
        raise DemoError("base_url_invalid", "--base-url must be a plain http URL with a host and an optional port")
    try:
        loopback = host in LOOPBACK_NAMES or ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise DemoError("base_url_not_loopback", "--base-url must point to a loopback address")
    try:
        port = parts.port
    except ValueError:
        raise DemoError("base_url_invalid", "--base-url has an invalid port") from None
    netloc = f"[{host}]" if ":" in host else host
    return f"http://{netloc}" + (f":{port}" if port is not None else "")


def _resolve(root: Path, value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else root / path


def _parse_overrides(values: Sequence[str]) -> dict[str, str]:
    assignments: dict[str, str] = {}
    for value in values:
        match = _ROLE_ASSIGNMENT.fullmatch(value)
        if match is None or match["role"] in assignments:
            raise DemoError("override_invalid", "--override must be ROLE=SLIDE_ID, once per role")
        assignments[match["role"]] = match["slide"]
    return assignments


def _derive(args: argparse.Namespace, root: Path) -> tuple[DemoSelection, Any]:
    """The release and the selection (rule plus overrides) for *args*; stored predictions are read, nothing else."""
    assignments = _parse_overrides(args.override)
    try:
        release = load_release(_resolve(root, args.release))
    except ReleaseError as exc:
        raise DemoError("release_unreadable", str(exc)) from None
    predictions = (
        _resolve(root, args.predictions)
        if args.predictions is not None
        else find_default_predictions(runtime_paths.experiments_runs_dir())
    )
    rows = load_prediction_rows(predictions)
    selection = apply_overrides(select_demo_slides(rows, release.deployed_model_id), rows, assignments)
    return selection, release


def _selection_payload(selection: DemoSelection) -> dict[str, Any]:
    return {
        "deployed_model_id": selection.deployed_model_id,
        "roles": {
            pick.role: {
                "slide_id": pick.slide_id,
                "class": pick.true_label,
                "predicted": pick.predicted_label,
                "confidence": pick.confidence,
                "correct": pick.true_label == pick.predicted_label,
                "overridden": pick.overridden,
            }
            for pick in selection.picks
        },
        "slide_ids_sha256": selection.slide_ids_sha256(),
    }


def _cmd_select(args: argparse.Namespace, root: Path) -> int:
    selection, _ = _derive(args, root)
    payload: dict[str, Any] = {"ok": True, "command": "select", **_selection_payload(selection)}
    if args.write_release is not None:
        try:
            write_demo_block(_resolve(root, args.write_release), selection.role_labels(), selection.slide_ids_sha256())
        except ReleaseError as exc:
            return _error("select", "release_write_refused", str(exc), EXIT_USAGE)
        payload["written"] = True
    if args.verify_release is not None:
        try:
            demo = load_release(_resolve(root, args.verify_release)).demo
        except ReleaseError as exc:
            return _error("select", "release_unreadable", str(exc), EXIT_USAGE)
        mismatch: list[str] = []
        if not demo:
            mismatch.append("demo_block_missing")
        else:
            if list(demo.get("roles", [])) != selection.role_labels():
                mismatch.append("roles")
            if demo.get("slide_ids_sha256") != selection.slide_ids_sha256():
                mismatch.append("slide_ids_sha256")
        payload.update({"verified": not mismatch, "mismatch": mismatch})
        if mismatch:
            payload["ok"] = False
            _emit(payload)
            return EXIT_FAILED
    _emit(payload)
    return EXIT_OK


def _demo_slides(args: argparse.Namespace, root: Path) -> DemoSelection:
    """The selection for ``prepare`` and ``run``: re-derived now and checked against the release's demo digest."""
    selection, release = _derive(args, root)
    demo = release.demo
    if not demo:
        raise DemoRefused("demo_block_missing", "the release has no demo block; confirm the slides with select --write-release first")
    if demo.get("slide_ids_sha256") != selection.slide_ids_sha256() or list(demo.get("roles", [])) != selection.role_labels():
        raise DemoRefused("demo_slides_drifted", "the re-derived demo slides no longer match the release demo block")
    return selection


def _client(base_url: str, transport: httpx.BaseTransport | None) -> httpx.Client:
    return httpx.Client(
        base_url=base_url,
        transport=transport,
        trust_env=False,
        follow_redirects=False,
        timeout=httpx.Timeout(60.0, connect=5.0),
    )


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _summary(command: str, args: argparse.Namespace, checks: Sequence[CheckResult], key: str) -> dict[str, Any]:
    failed = [check.id for check in checks if check.status == STATUS_FAILED]
    return {
        "ok": not failed,
        "command": command,
        "profile": args.profile,
        "live_llm": args.live_llm,
        key: [check.to_mapping() for check in checks],
        "failed": failed,
    }


def _cmd_guard(
    base_url: str,
    *,
    transport: httpx.BaseTransport | None,
    environ: Mapping[str, str],
    clock: Callable[[], float],
    sleep: Callable[[float], None],
) -> int:
    """The launcher's live check: no selection, release or prediction file is read and no record is written (CR-01)."""
    with _client(base_url, transport) as client:
        ctx = _Ctx(client=client, paths=ApiPaths(), deployed_model_id="", clock=clock, sleep=sleep)
        _guard_real_app(ctx, environ)
    _emit({"ok": True, "command": "guard", "active": [], "status": "assistant-status/1 served"})
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    *,
    transport: httpx.BaseTransport | None = None,
    environ: Mapping[str, str] | None = None,
    git_probe: Callable[[Path], GitState] = git_state,
    now: Callable[[], str] = _utc_now,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    command: str | None = None
    try:
        args = _build_parser().parse_args(argv)
        command = args.command
        base_url = validate_base_url(args.base_url) if command in ("prepare", "run", "guard") else None
        if command == "guard":  # dispatched first: the guard reads no file, so no repository root is needed
            return _cmd_guard(
                str(base_url),
                transport=transport,
                environ=os.environ if environ is None else environ,
                clock=clock,
                sleep=sleep,
            )
        try:
            root = runtime_paths.repo_root()
        except runtime_paths.PathConfigError as exc:
            raise DemoError("path_config", str(exc)) from None
        if command == "select":
            return _cmd_select(args, root)
        selection = _demo_slides(args, root)
        env = os.environ if environ is None else environ
        with _client(str(base_url), transport) as client:
            common = {
                "profile": args.profile,
                "live_llm": args.live_llm,
                "environ": env,
                "clock": clock,
                "sleep": sleep,
                "job_timeout_s": args.job_timeout,
            }
            if command == "prepare":
                steps = prepare(client, selection, **common)
                _emit(_summary("prepare", args, steps, "steps"))
                return EXIT_FAILED if any(step.status == STATUS_FAILED for step in steps) else EXIT_OK
            checks = run_rehearsal(client, selection, **common)
        out = _resolve(root, args.out)
        record = build_record(
            checks, profile=args.profile, live_llm=args.live_llm, commit=git_probe(root).commit, generated_at=now()
        )
        try:
            write_committed_json(out, record)
        except (ValueError, OSError) as exc:
            return _error(command, "committed_json_refused", type(exc).__name__, EXIT_USAGE)
        _emit(_summary("run", args, checks, "checks"))
        return EXIT_FAILED if any(check.status == STATUS_FAILED for check in checks) else EXIT_OK
    except _UsageError as exc:
        return _error(command, "usage", str(exc), EXIT_USAGE)
    except DemoRefused as exc:
        return _error(command, exc.code, exc.message, EXIT_FAILED, **({"active": exc.active} if exc.active else {}))
    except SelectionError as exc:
        return _error(command, exc.code, exc.message, EXIT_FAILED)
    except DemoError as exc:
        return _error(command, exc.code, exc.message, EXIT_USAGE)


if __name__ == "__main__":
    sys.exit(main())
