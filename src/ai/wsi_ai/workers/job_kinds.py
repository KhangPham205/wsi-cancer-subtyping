"""Torch-free job-kind registry with lanes and priorities (D-04).

Five kinds: the two Phase 3 batch kinds on the ``gpu`` lane plus the two
assistant kinds (``gpu`` lane, higher priority) and the Phase 15 ``report_pdf``
kind (``cpu`` lane; its runner lands in Phase 15).  ``analysis_worker`` keeps
re-exporting ``JOB_FEATURE_EXTRACTION``, ``JOB_INFERENCE`` and ``JOB_TYPES``
for compatibility; :mod:`analysis_service` moves to this module in Task 3.

Stdlib only: the API process may import this module (D-03).
"""

from __future__ import annotations

from dataclasses import dataclass

from wsi_ai.workers.errors import UnknownJobKindError

#: Slide id for jobs that are not bound to one slide (reserved; no kind uses
#: it yet, but ``validate_scope`` and its tests ship now).
GLOBAL_SLIDE_ID = "global"

#: The two dispatcher lanes; each runs at most one job.
LANES = ("gpu", "cpu")

#: Priorities at or above this value yield to / pre-empt batch work.
YIELD_MIN_PRIORITY = 10

JOB_FEATURE_EXTRACTION = "feature_extraction"
JOB_INFERENCE = "inference"
JOB_INSIGHT_REPORT = "insight_report"
JOB_INSIGHT_FOLLOWUP = "insight_followup"
JOB_REPORT_PDF = "report_pdf"


@dataclass(frozen=True)
class JobKind:
    """One registered workload: lane, priority, scope, lease and runner."""

    name: str
    lane: str
    priority: int
    scope: str  # "slide" | "global"
    holds_gpu_lease: bool
    unloads_ollama: bool
    torch_free: bool
    runner: str  # "module:function"


JOB_KINDS: dict[str, JobKind] = {
    JOB_FEATURE_EXTRACTION: JobKind(
        JOB_FEATURE_EXTRACTION, "gpu", 0, "slide", True, True, False,
        "wsi_ai.workers.analysis_worker:run_feature_extraction_job",
    ),
    JOB_INFERENCE: JobKind(
        JOB_INFERENCE, "gpu", 0, "slide", True, True, False,
        "wsi_ai.workers.analysis_worker:run_inference_job",
    ),
    JOB_INSIGHT_REPORT: JobKind(
        JOB_INSIGHT_REPORT, "gpu", 10, "slide", True, False, True,
        "wsi_ai.workers.assistant_jobs:run_insight_report_job",
    ),
    JOB_INSIGHT_FOLLOWUP: JobKind(
        JOB_INSIGHT_FOLLOWUP, "gpu", 20, "slide", True, False, True,
        "wsi_ai.workers.assistant_jobs:run_insight_followup_job",
    ),
    JOB_REPORT_PDF: JobKind(
        JOB_REPORT_PDF, "cpu", 10, "slide", False, False, True,
        "wsi_ai.reporting.job:run_report_pdf_job",
    ),
}

#: Every registered kind name (replaces the two-kind tuple for new callers).
JOB_TYPES = tuple(JOB_KINDS)


def get_job_kind(name: str) -> JobKind:
    """The registered kind, or raise :class:`UnknownJobKindError`."""
    try:
        return JOB_KINDS[name]
    except KeyError:
        raise UnknownJobKindError(f"Unknown job kind '{name}'.") from None


def kinds_for_lane(lane: str) -> tuple[str, ...]:
    """Registered kind names dispatched on ``lane`` (request order)."""
    return tuple(name for name, kind in JOB_KINDS.items() if kind.lane == lane)


def lane_of(job_type: str) -> str:
    """The lane for ``job_type``; unknown types are conservative (``gpu``)."""
    kind = JOB_KINDS.get(job_type)
    return kind.lane if kind is not None else "gpu"


def validate_scope(kind: JobKind, slide_id: str) -> None:
    """Enforce ``scope "global" <=> slide_id == GLOBAL_SLIDE_ID``.

    A ``slide``-scoped kind refuses the global sentinel and a
    ``global``-scoped kind accepts only the sentinel.
    """
    if kind.scope == "global":
        if slide_id != GLOBAL_SLIDE_ID:
            raise ValueError(
                f"Job kind '{kind.name}' is global-scoped and needs the global slide id."
            )
    elif slide_id == GLOBAL_SLIDE_ID:
        raise ValueError(f"Job kind '{kind.name}' is slide-scoped and needs a slide id.")
