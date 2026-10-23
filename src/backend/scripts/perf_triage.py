"""Budget aggregator over every earlier measurement (Phase 18, D-06, D-07; DOC-01).

Reads the committed measurement artefacts named in :data:`SOURCES`, compares each value with its budget from
:data:`BUDGETS` (B1..B11 of D-07, verbatim) and writes ``experiments/benchmarks/bottlenecks_v1.json``
(schema ``bottlenecks/1``) through :func:`wsi_ai.committed_json.write_committed_json`.

Rules this module keeps:

* **Never an estimate.** A missing artefact, an unresolvable JSON pointer or an unreadable honesty label gives
  ``status: not_measured`` with ``value: null`` and the owner phase (D-01).  A value measured with partial route
  coverage that is still within budget is also ``not_measured``; the partial figure stays in its own artefact.
* **One pointer resolver and one honesty vocabulary.** Pointers go through ``committed_json.resolve_pointer``
  (RFC 6901) and labels through ``committed_json.honesty_tokens``; a mixed label (e.g. ``"SYNTHETIC-TESTED content;
  REAL-VERIFIED runtime"``) is recorded as its lowest level (D-05, F-9).
* **System measurements only.** Every row is a latency, throughput, memory or share measurement of the system; none
  is model performance (R-23).  The payload says so in ``scope``.
* **Row pointers are URI fragments** (``#/entries/cmu1/...``, RFC 6901 section 6): the bare ``/a/b`` form is
  rejected by the committed-JSON scan as an absolute path.

Torch-free: standard library plus ``wsi_ai.committed_json`` and ``wsi_ai.runtime.paths``.  The repository root comes
from ``--repo-root`` or ``wsi_ai.runtime.paths.repo_root()``, never from the current directory (R-25).

Exit codes: ``0`` written; ``2`` malformed input (an artefact that is not a JSON object, a non-numeric value at a
pointer, a refused payload, or a usage error).  The error line on stderr is JSON ``{"error_code": ..., "detail": ...}``
and never echoes a path or artefact text.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from wsi_ai.committed_json import (
    PointerError,
    git_state,
    honesty_tokens,
    resolve_pointer,
    write_committed_json,
)
from wsi_ai.runtime import paths as runtime_paths

SCHEMA = "bottlenecks/1"
DEFAULT_OUT_RELATIVE = Path("experiments") / "benchmarks" / "bottlenecks_v1.json"
EXIT_OK = 0
EXIT_MALFORMED = 2

STATUS_WITHIN = "within_budget"
STATUS_OVER = "over_budget"
STATUS_NOT_MEASURED = "not_measured"

VERDICT_FIX = "fix"
VERDICT_ACCEPT = "accept"
VERDICT_DEFER = "defer"
VERDICT_NA = "n/a"

#: The label of a row nobody measured: the repository's "could not be verified" level.
NOT_MEASURED_HONESTY = "BLOCKED"

#: ``rank`` for "mixed label = the lower level"; BLOCKED is the weakest claim.
_HONESTY_RANK = {"BLOCKED": 0, "IMPLEMENTED": 1, "SYNTHETIC-TESTED": 2, "REAL-VERIFIED": 3, "TRAINED-ON-REAL": 4}

SCOPE_STATEMENT = (
    "System measurements only (latency, throughput, memory, shares of wall time); none of these rows is model "
    "performance. Budgets are triage thresholds, not guarantees."
)

#: D-11 pre-analysed candidates by budget id; an over-budget row gets verdict ``fix`` only when one maps to it.
#: D-10 (at most 3 fixes, each non-semantic and verified) still decides whether the fix is kept.
D11_CANDIDATES: Mapping[str, str] = {
    "B4": "PF-5 (memoise or throttle the heatmap hover and redraw path)",
    "B6": "PF-4 (cap raster images given to WeasyPrint at 1600 px)",
    "B10": "PF-2 (-X importtime audit of the torch-free job spawn)",
}

_OWNER_17 = "Phase 17"
_OWNER_18 = "Phase 18 (18-22)"


class MalformedInput(ValueError):
    """An artefact or a value does not have the shape the triage needs; the message never carries artefact text."""


@dataclass(frozen=True)
class Source:
    """One measured number: ``(id, path, json_pointer, unit, owner_phase)`` plus optional extractor fields.

    ``json_pointer`` is one RFC 6901 pointer or a tuple of them (the row value is the maximum, right for upper-bound
    budgets such as the frame time at DPR 1 and DPR 2).  ``honesty_pointer`` is the per-source honesty extractor: the
    artefact root by default, a per-entry label for ``heatmap_overhead.json`` (``/entries/cmu1``) and scenario labels
    for the Phase 17 summary.  ``complete_pointer`` names a boolean that is false when only some routes or scenarios
    were measured.  ``kind`` is ``"number"`` or ``"bool"``.
    """

    id: str
    path: str
    json_pointer: str | tuple[str, ...]
    unit: str
    owner_phase: str
    honesty_pointer: str = "/honesty_level"
    n_pointer: str | None = None
    complete_pointer: str | None = None
    kind: str = "number"
    note: str = ""

    @property
    def pointers(self) -> tuple[str, ...]:
        return (self.json_pointer,) if isinstance(self.json_pointer, str) else tuple(self.json_pointer)


@dataclass(frozen=True)
class Budget:
    """One row of the table: a D-07 budget (``rule`` set) or an informational row (``rule`` is ``None``).

    ``inputs`` maps a role to source ids in priority order (the first that resolves wins); the role ``value`` is the
    row's value, the other roles are companions the rule may need (failed requests, idle p95, hangs).  Pointers into
    artefacts that later plans write (``systems_v1.json``, ``api_latency_v1.json``, ``report_render.json``,
    ``inference_e2e_v1.json``) are the producers' contract; the owners' SUMMARY files confirm the names and a pointer that
    does not resolve is a ``not_measured`` row, never a guess.
    """

    id: str
    area: str
    metric: str
    unit: str
    budget: str | None
    budget_source: str
    inputs: Mapping[str, tuple[str, ...]]
    rule: Callable[[Mapping[str, float]], bool] | None = None


# --------------------------------------------------------------------------- the SOURCES table
SOURCES: tuple[Source, ...] = (
    Source(
        "heatmap_overhead.cmu1_idle_tile_p95", "experiments/benchmarks/heatmap_overhead.json",
        "/entries/cmu1/tile_latency_idle/p95_ms", "ms", "Phase 10",
        honesty_pointer="/entries/cmu1/honesty_level", n_pointer="/entries/cmu1/tile_latency_idle/n",
    ),
    Source("systems.p6.extraction_tile_p95", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P6/extraction_tiles/p95_ms", "ms", _OWNER_17,
           honesty_pointer="/scenarios/P6/honesty_level", n_pointer="/scenarios/P6/extraction_tiles/n"),
    Source("systems.p6.extraction_tile_failed", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P6/extraction_tiles/failed", "requests", _OWNER_17,
           honesty_pointer="/scenarios/P6/honesty_level"),
    Source("systems.p5.llm_tile_p95", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P5/tiles_during_llm/p95_ms", "ms", _OWNER_17,
           honesty_pointer="/scenarios/P5/honesty_level", n_pointer="/scenarios/P5/tiles_during_llm/n"),
    Source("systems.p5.llm_tile_failed", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P5/tiles_during_llm/failed", "requests", _OWNER_17,
           honesty_pointer="/scenarios/P5/honesty_level"),
    Source("systems.p5.idle_tile_p95", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P5/tiles_idle/p95_ms", "ms", _OWNER_17,
           honesty_pointer="/scenarios/P5/honesty_level"),
    Source(
        "heatmap_frame_time.dense_frame_p95", "experiments/benchmarks/heatmap_frame_time.json",
        ("/per_dpr/0/heatmap_on/frames/p95", "/per_dpr/1/heatmap_on/frames/p95"), "ms", "Phase 10",
        n_pointer="/per_dpr/0/heatmap_on/frames/n",
        note="30k-cell synthetic dense fixture by definition of B4; worst of DPR 1 and 2",
    ),
    Source("api_latency.b5_p95", "experiments/benchmarks/api_latency_v1.json", "/summary/B5/p95_ms_max", "ms",
           _OWNER_18, n_pointer="/repeats", complete_pointer="/summary/B5/complete"),
    Source("report_render.render_ms_max", "experiments/benchmarks/report_render.json", "/summary/render_ms_max",
           "ms", "Phase 15", honesty_pointer="/summary/honesty_level", n_pointer="/summary/runs"),
    Source(
        "weasyprint_vi.render_5p", "experiments/benchmarks/weasyprint_vi.json", "/results/render/render_ms_5p", "ms",
        "Phase 4",
        note="Phase 4 SPK-05 spike (WeasyPrint 5-page render), not the Phase 15 report path",
    ),
    Source("systems.p6a.oom_crashes", "experiments/benchmarks/systems_v1.json", "/scenarios/P6a/oom_crashes",
           "crashes", _OWNER_17, honesty_pointer="/scenarios/P6a/honesty_level"),
    Source("systems.p6a.hangs", "experiments/benchmarks/systems_v1.json", "/scenarios/P6a/hangs", "hangs",
           _OWNER_17, honesty_pointer="/scenarios/P6a/honesty_level"),
    Source("systems.p4.report_non_llm_share", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P4/report/non_llm_share_pct", "%", _OWNER_17, honesty_pointer="/scenarios/P4/honesty_level",
           n_pointer="/scenarios/P4/report/n"),
    Source("systems.p4.followup_non_llm_share", "experiments/benchmarks/systems_v1.json",
           "/scenarios/P4/followup/non_llm_share_pct", "%", _OWNER_17,
           honesty_pointer="/scenarios/P4/honesty_level", n_pointer="/scenarios/P4/followup/n"),
    Source("inference_e2e.spawn_load_share", "experiments/benchmarks/inference_e2e_v1.json",
           "/summary/spawn_load_share_pct", "%", _OWNER_18, n_pointer="/summary/jobs"),
    Source("api_latency.b11_p95", "experiments/benchmarks/api_latency_v1.json", "/summary/B11/p95_ms", "ms",
           _OWNER_18, n_pointer="/repeats", complete_pointer="/summary/B11/complete"),
    # informational rows, no budget
    Source("llm_runtime.decode_tok_s", "experiments/benchmarks/llm_runtime.json",
           "/results/runs/ctx8192/summary/decode_tok_s_median", "tok/s", "Phase 4"),
    Source("llm_runtime.ttft_s", "experiments/benchmarks/llm_runtime.json",
           "/results/runs/ctx8192/summary/ttft_s_median", "s", "Phase 4"),
    Source("embedder_runtime.warm_query_p95", "experiments/benchmarks/embedder_runtime.json",
           "/results/warm_cpu/p95_ms", "ms", "Phase 4", n_pointer="/results/warm_cpu/n"),
    Source("qdrant_memory.rss_delta", "experiments/benchmarks/qdrant_memory.json", "/results/extra/rss_delta_mb",
           "MB", "Phase 4", n_pointer="/results/extra/n_points"),
    Source("tcga_resnet_pilot.read_wait_share", "experiments/benchmarks/tcga_resnet_pilot.json",
           "/aggregate/read_wait_share/median", "share", "Phase 8"),
    Source("gpu_lease_live.passed", "experiments/benchmarks/gpu_lease_live.json", "/passed", "bool", "Phase 5",
           kind="bool"),
)


# --------------------------------------------------------------------------- budgets (D-07, verbatim)
def _le(limit: float) -> Callable[[Mapping[str, float]], bool]:
    return lambda values: values["value"] <= limit


def _lt(limit: float) -> Callable[[Mapping[str, float]], bool]:
    return lambda values: values["value"] < limit


def _b2(values: Mapping[str, float]) -> bool:
    return values["value"] <= 22.0 and values["failed"] == 0


def _b3(values: Mapping[str, float]) -> bool:
    return values["failed"] == 0 and values["value"] <= 2.0 * values["idle_p95"]


def _b7(values: Mapping[str, float]) -> bool:
    return values["value"] == 0 and values["hangs"] == 0


BUDGETS: tuple[Budget, ...] = (
    Budget("B1", "viewer tiles", "Tile p95, idle, real slide", "ms", "<= 14.3 ms (1.25 x 11.4)",
           'XAI-03 "unchanged"; Phase 3 section 12', {"value": ("heatmap_overhead.cmu1_idle_tile_p95",)}, _le(14.3)),
    Budget("B2", "viewer tiles", "Tile p95 during feature extraction", "ms", "<= 22.0 ms (1.25 x 17.6) and 0 failures",
           "ADR-21", {"value": ("systems.p6.extraction_tile_p95",), "failed": ("systems.p6.extraction_tile_failed",)},
           _b2),
    Budget("B3", "viewer tiles", "Tiles during LLM generation (P5)", "ms",
           "0 failed requests; p95 <= 2 x measured idle p95", "EVALUATION section 8 eng. 7; Phase 18 rule",
           {"value": ("systems.p5.llm_tile_p95",), "failed": ("systems.p5.llm_tile_failed",),
            "idle_p95": ("systems.p5.idle_tile_p95",)}, _b3),
    Budget("B4", "heatmap overlay", "Heatmap pan/zoom p95 frame (30k synthetic patches)", "ms", "< 16 ms", "XAI-03",
           {"value": ("heatmap_frame_time.dense_frame_p95",)}, _lt(16.0)),
    Budget("B5", "API reads",
           "Torch-free API reads (assistant status cached, screening, model card, insight GET, evidence chunk, "
           "router-terminal answer), worst route p95", "ms", "p95 <= 20 ms", "GENERATION section 4.2",
           {"value": ("api_latency.b5_p95",)}, _le(20.0)),
    Budget("B6", "PDF report", "PDF render, 5 pages", "ms", "<= 5 s", "REPORT-UI UI-3; Phase 15 D-63",
           {"value": ("report_render.render_ms_max", "weasyprint_vi.render_5p")}, _le(5000.0)),
    Budget("B7", "GPU arbitration", "GPU arbitration P6(a): OOM crashes and hangs", "crashes",
           "0 OOM crashes, 0 hangs; contention surfaces as an error code", "EVALUATION section 8 eng. 7",
           {"value": ("systems.p6a.oom_crashes",), "hangs": ("systems.p6a.hangs",)}, _b7),
    Budget("B8", "report e2e", "Non-LLM share of report e2e wall time (P4), excluding waiting_gpu", "%",
           "<= 20% of wall time, excluding waiting_gpu", "Phase 18 rule",
           {"value": ("systems.p4.report_non_llm_share",)}, _le(20.0)),
    Budget("B9", "follow-up e2e", "Non-LLM share of follow-up e2e wall time (P4), excluding waiting_gpu", "%",
           "<= 20% of wall time, excluding waiting_gpu", "Phase 18 rule",
           {"value": ("systems.p4.followup_non_llm_share",)}, _le(20.0)),
    Budget("B10", "vision predict", "Vision predict job with cached features: spawn + model load share of job wall time",
           "%", "spawn + model load <= 50% of job wall time", "Phase 18 rule",
           {"value": ("inference_e2e.spawn_load_share",)}, _le(50.0)),
    Budget("B11", "API reads", "GET /api/slides on the real cohort layout", "ms", "p95 <= 50 ms", "Phase 18 rule",
           {"value": ("api_latency.b11_p95",)}, _le(50.0)),
    # informational, no budget (hardware-bound; the < 2 tok/s fallback rule belongs to Phase 4, R-15)
    Budget("I1", "LLM", "LLM decode tok/s (warm, num_ctx 8192)", "tok/s", None, "none: hardware-bound",
           {"value": ("llm_runtime.decode_tok_s",)}),
    Budget("I2", "LLM", "LLM time to first token (warm, num_ctx 8192)", "s", None, "none: hardware-bound",
           {"value": ("llm_runtime.ttft_s",)}),
    Budget("I3", "embedder", "Embedder runtime, warm single-query p95 on CPU", "ms", None, "none: informational",
           {"value": ("embedder_runtime.warm_query_p95",)}),
    Budget("I4", "vector store", "Qdrant in-memory RSS growth (5000 points)", "MB", None, "none: informational",
           {"value": ("qdrant_memory.rss_delta",)}),
    Budget("I5", "feature extraction", "ResNet pilot read-wait share (median over pilot slides)", "share", None,
           "none: informational", {"value": ("tcga_resnet_pilot.read_wait_share",)}),
    Budget("I6", "GPU arbitration", "GPU lease live check passed (Phase 5 scenarios)", "bool", None,
           "none: informational", {"value": ("gpu_lease_live.passed",)}),
)


# --------------------------------------------------------------------------- reading artefacts
class _Artefacts:
    """Loads each artefact once; ``None`` for an absent file, :class:`MalformedInput` for an unreadable one."""

    def __init__(self, repo_root: Path) -> None:
        self._root = Path(repo_root)
        self._cache: dict[str, object | None] = {}

    def load(self, relative: str) -> object | None:
        if relative in self._cache:
            return self._cache[relative]
        rel = Path(relative)
        if rel.is_absolute() or ".." in rel.parts:
            raise MalformedInput("a source path must be relative to the repository root")
        path = self._root / rel
        if not path.is_file():
            self._cache[relative] = None
            return None
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise MalformedInput(f"artefact is not readable JSON ({type(exc).__name__})") from exc
        if not isinstance(doc, dict):
            raise MalformedInput("artefact root is not a JSON object")
        self._cache[relative] = doc
        return doc


@dataclass
class _Resolved:
    source: Source
    value: float | bool
    n: int | None
    honesty: str
    complete: bool | None


@dataclass
class _Gap:
    source: Source
    why: str


def lowest_honesty(label: str) -> str:
    """The lowest honesty level named in *label* (a mixed label is its weakest part; F-9)."""
    return min(honesty_tokens(label), key=lambda token: _HONESTY_RANK.get(token, 0))


def _number(value: object, kind: str) -> float | bool:
    if kind == "bool":
        if isinstance(value, bool):
            return value
        raise MalformedInput("a boolean was expected at a source pointer")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MalformedInput("a number was expected at a source pointer")
    return value


def _resolve(source: Source, artefacts: _Artefacts) -> _Resolved | _Gap:
    doc = artefacts.load(source.path)
    if doc is None:
        return _Gap(source, "artefact absent")
    try:
        values = [_number(resolve_pointer(doc, pointer), source.kind) for pointer in source.pointers]
    except PointerError:
        return _Gap(source, "pointer unresolvable")
    value = max(values) if source.kind == "number" else values[0]
    try:
        label = resolve_pointer(doc, source.honesty_pointer)
        honesty = lowest_honesty(label) if isinstance(label, str) else None
    except (PointerError, ValueError):
        honesty = None
    if honesty is None:
        return _Gap(source, "honesty label unresolvable")
    n: int | None = None
    if source.n_pointer is not None:
        try:
            raw_n = resolve_pointer(doc, source.n_pointer)
            n = raw_n if isinstance(raw_n, int) and not isinstance(raw_n, bool) else None
        except PointerError:
            n = None
    complete: bool | None = None
    if source.complete_pointer is not None:
        try:
            raw_complete = resolve_pointer(doc, source.complete_pointer)
            complete = raw_complete if isinstance(raw_complete, bool) else None
        except PointerError:
            complete = None
    return _Resolved(source, value, n, honesty, complete)


def _pick(source_ids: Sequence[str], table: Mapping[str, Source], artefacts: _Artefacts) -> tuple[_Resolved | None, list[_Gap]]:
    gaps: list[_Gap] = []
    for source_id in source_ids:
        outcome = _resolve(table[source_id], artefacts)
        if isinstance(outcome, _Resolved):
            return outcome, gaps
        gaps.append(outcome)
    return None, gaps


# --------------------------------------------------------------------------- triage
def _fragment(source: Source) -> str:
    return " ".join("#" + pointer for pointer in source.pointers)


def _gap_reason(gaps: Sequence[_Gap]) -> str:
    distinct = list(dict.fromkeys(f"{gap.why} ({gap.source.path})" for gap in gaps))
    return "not measured: " + "; ".join(distinct)


def _row(budget: Budget, primary: Source, *, value: float | bool | None, n: int | None, status: str, verdict: str,
         reason: str, honesty: str, owner: str) -> dict[str, object]:
    if isinstance(value, float):
        value = round(value, 4)
    return {
        "id": budget.id,
        "area": budget.area,
        "metric": budget.metric,
        "value": value,
        "unit": budget.unit,
        "n": n,
        "source": primary.path,
        "pointer": _fragment(primary),
        "budget": budget.budget,
        "budget_source": budget.budget_source,
        "status": status,
        "verdict": verdict,
        "reason": reason,
        "owner_phase": owner,
        "honesty_level": honesty,
    }


def _triage_one(budget: Budget, table: Mapping[str, Source], artefacts: _Artefacts) -> dict[str, object]:
    primary_ids = budget.inputs["value"]
    primary_source = table[primary_ids[0]]
    resolved: dict[str, _Resolved] = {}
    gaps: list[_Gap] = []
    for role, ids in budget.inputs.items():
        picked, role_gaps = _pick(ids, table, artefacts)
        if picked is None:
            gaps.extend(role_gaps)
        else:
            resolved[role] = picked
    if len(resolved) != len(budget.inputs):
        return _row(budget, primary_source, value=None, n=None, status=STATUS_NOT_MEASURED, verdict=VERDICT_NA,
                    reason=_gap_reason(gaps), honesty=NOT_MEASURED_HONESTY, owner=primary_source.owner_phase)

    value_input = resolved["value"]
    source = value_input.source
    honesty = lowest_honesty(" ".join(item.honesty for item in resolved.values()))
    notes = [source.note] if source.note else []
    if source is not primary_source:
        notes.append(f"fallback source used; the primary source ({primary_source.path}) is absent or unresolvable")
    companions = [f"{role}={item.value:g}" for role, item in resolved.items() if role != "value"]
    if companions:
        notes.append(", ".join(companions))

    if budget.rule is None:
        reason = "; ".join(["informational, no budget", *notes])
        return _row(budget, source, value=value_input.value, n=value_input.n, status=STATUS_WITHIN, verdict=VERDICT_NA,
                    reason=reason, honesty=honesty, owner=source.owner_phase)

    numeric = {role: float(item.value) for role, item in resolved.items()}
    within = budget.rule(numeric)
    incomplete = [item.source.id for item in resolved.values() if item.complete is False]
    if within and incomplete:
        reason = "; ".join(["not measured: coverage is partial (some routes or scenarios were not measured), so "
                            "the within-budget figure is not claimed", *notes])
        return _row(budget, source, value=None, n=None, status=STATUS_NOT_MEASURED, verdict=VERDICT_NA, reason=reason,
                    honesty=NOT_MEASURED_HONESTY, owner=source.owner_phase)
    if within:
        reason = "; ".join(["within budget", *notes])
        return _row(budget, source, value=value_input.value, n=value_input.n, status=STATUS_WITHIN,
                    verdict=VERDICT_ACCEPT, reason=reason, honesty=honesty, owner=source.owner_phase)
    if incomplete:
        notes.append("coverage is partial; the measured routes alone are already over budget")
    candidate = D11_CANDIDATES.get(budget.id)
    if candidate is not None:
        verdict = VERDICT_FIX
        reason = "; ".join([f"over budget; D-11 candidate {candidate} maps to this row (D-10 selection decides)", *notes])
    else:
        verdict = VERDICT_DEFER
        reason = "; ".join(["over budget; no D-11 candidate maps to this row, so a written recommendation only (D-10)",
                            *notes])
    return _row(budget, source, value=value_input.value, n=value_input.n, status=STATUS_OVER, verdict=verdict,
                reason=reason, honesty=honesty, owner=source.owner_phase)


def triage(
    repo_root: str | Path,
    sources: Sequence[Source] = SOURCES,
    budgets: Sequence[Budget] = BUDGETS,
) -> list[dict[str, object]]:
    """One row per budget (B1..B11 then the informational rows), in table order; raises :class:`MalformedInput`."""
    table = {source.id: source for source in sources}
    for budget in budgets:
        for ids in budget.inputs.values():
            for source_id in ids:
                if source_id not in table:
                    raise MalformedInput("a budget names a source that is not in the SOURCES table")
    artefacts = _Artefacts(Path(repo_root))
    return [_triage_one(budget, table, artefacts) for budget in budgets]


def build_payload(repo_root: Path, rows: list[dict[str, object]]) -> dict[str, object]:
    state = git_state(repo_root)
    return {
        "schema": SCHEMA,
        "schema_version": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": state.commit,
        "dirty": state.dirty,
        "scope": SCOPE_STATEMENT,
        "rows": rows,
    }


# --------------------------------------------------------------------------- CLI
def _error(code: str, detail: str) -> int:
    print(json.dumps({"error_code": code, "detail": detail}), file=sys.stderr)
    return EXIT_MALFORMED


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=None,
                        help="output JSON (default experiments/benchmarks/bottlenecks_v1.json under the repo root)")
    parser.add_argument("--repo-root", type=Path, default=None,
                        help="repository root holding experiments/benchmarks (default wsi_ai.runtime.paths.repo_root())")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        repo_root = Path(args.repo_root) if args.repo_root is not None else runtime_paths.repo_root()
        if not repo_root.is_absolute():
            return _error("repo_root_not_absolute", "--repo-root must be an absolute path")
        out = Path(args.out) if args.out is not None else repo_root / DEFAULT_OUT_RELATIVE
        rows = triage(repo_root)
    except MalformedInput as exc:
        return _error("malformed_input", str(exc))
    except runtime_paths.PathConfigError as exc:
        return _error("path_config", str(exc))
    try:
        write_committed_json(out, build_payload(repo_root, rows))
    except (ValueError, OSError) as exc:
        return _error("committed_json_refused", type(exc).__name__)
    counts: dict[str, int] = {}
    for row in rows:
        counts[str(row["status"])] = counts.get(str(row["status"]), 0) + 1
    print(json.dumps({"rows": len(rows), "status_counts": counts}))
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
