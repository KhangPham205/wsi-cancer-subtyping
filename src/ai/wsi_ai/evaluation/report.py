"""Phase 17 report generator: run JSON to a Markdown report in the D-49 section order (17-38; EVR-06, D-49, D-51, D-48).

Torch-free: the standard library plus ``wsi_ai.evaluation.{records, run_manifest}``. The input is JSON only; nothing here
opens a model, an index, a database or a slide.

Run-directory contract (what :func:`render_report` reads from each run directory, relative to it)

* ``run_manifest.json`` (``run-manifest/1.0``): ``run_id``, ``kind``, ``honesty_level``, ``git``, ``config``,
  ``eval_protocol``, ``test_access_count``, ``deviations`` and the Phase 17 extras ``rcfg`` / ``gcfg`` / ``scfg``,
  ``protocol_prereg_sha256``, ``index_id``, ``corpus_version``, ``kg_version``, ``digests``, ``m1_provenance``,
  ``m1_sources_sha256``, ``not_run`` (family to reason) and ``inputs`` (``provider``, ``nli``, ``source_ids``).
* Metric files, each a ``metric-records/1.0`` envelope (``records`` list of complete ``metric-record/1.0`` rows):
  ``retrieval/metrics.json``, ``generation/metrics.json``, ``safety/metrics.json``, ``safety/streaming_sim.json``,
  ``human/agreement.json``, ``provenance/audit.json``, ``kg/validity.json`` and any top-level ``*metrics.json``.
* ``systems/*.json``: either an envelope as above or ``{schema, scenarios: {<scenario>: systems-benchmark/1.0}}``; a
  scenario becomes one ``systems`` row per summary (``p50`` as the value, ``p95`` and ``max`` in the note), and a scenario
  marked ``not_run`` becomes a row with no value and its reason.
* ``comparisons`` blocks of the envelopes and ``retrieval/comparisons.json`` / ``generation/comparisons.json``.

A row with a missing field, a duplicate record key or an unreadable file raises :class:`ReportError`; a family without
records is rendered as a ``not run`` row with its reason, never dropped. ``estimates_ledger.json`` (Phase 4) is the only
source of section 8.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from wsi_ai.evaluation.records import (
    METRIC_FAMILIES,
    METRICS_FILE_SCHEMA,
    MetricRecord,
    validate_metric_record,
)

REPORT_TITLE = "Phase 17 report: RAG, safety and systems evaluation"
#: The D-49 section order: ``(number, heading)``.
SECTION_ORDER: tuple[tuple[int, str], ...] = (
    (0, "Provenance header"),
    (1, "Summary per EVR"),
    (2, "Retrieval"),
    (3, "Generation"),
    (4, "Evaluator reliability"),
    (5, "Safety, SSE and R-CITE-04 decisions"),
    (6, "Provenance and KG"),
    (7, "Systems"),
    (8, "Estimates to measurements"),
    (9, "Paper deviations"),
    (10, "Limitations"),
    (11, "Wording rules"),
)
#: The requirement each metric family evidences (EVR-06 is this report itself).
FAMILY_EVR = {
    "retrieval": "EVR-01",
    "generation_quality": "EVR-02",
    "safety": "EVR-03",
    "audit": "EVR-04",
    "systems": "EVR-05",
}
#: The D-51 mandatory limitations; section 10 always lists every one.
MANDATORY_LIMITATIONS: tuple[str, ...] = (
    "TCGA-NSCLC is not a screening population, and only FFPE diagnostic (DX) slides are used.",
    "The encoders are ImageNet-pretrained, not pathology foundation models.",
    "There is no external test set, and site effects are not removed.",
    "Attention is not explanation.",
    (
        "The gold set and the safety suite carry their truthful authorship label, are not clinician-validated and have a "
        "single annotator; pooling bias (judged@k) applies to the relevance judgments."
    ),
    "Sample sizes are small: 10 test Q&A groups and 6 dev groups.",
    "If M1 is synthetic, generation quality is BLOCKED and the other families measure runtime mechanics only.",
    "Cross-lingual NLI (English premise, Vietnamese hypothesis) is unverified.",
    "Selene has no Vietnamese support and an ambiguous licence.",
    "The corpus is about 90 % English.",
    "M1 confidences are in-sample (the refit model saw the development slides) and are not vision performance.",
    "The knowledge graph validity audit is a self-audit by the project, not an independent one.",
    "All timings come from one machine, with its background load recorded.",
)
#: Section 9: the paper deviations (PAPER.md section 8) and the deviations from the research files.
PAPER_DEVIATIONS: tuple[tuple[str, str, str], ...] = (
    ("P7", "The paper leaves the knowledge graph unspecified.", "Our KG spec is audited structurally at 100 % and semantically over all edges."),
    ("P8", "The paper never evaluated its RAG layer.", "This phase evaluates retrieval, grounding, provenance, KG validity and systems."),
    ("P9", "The paper titles its output a diagnosis report.", "The report asserts the title 'AI Screening Support Report'."),
    ("P10", "The paper used an RTX 3080.", "P1 to P6 measure the 4 GB RTX 3050 reality."),
    ("P11", "The paper is English only.", "Every table is split EN/VI; the evidence stays English."),
)
RESEARCH_DEVIATIONS: tuple[str, ...] = (
    "Qrels are judged per group, not per query, and stored as per-qid rows.",
    "Nugget hypotheses are English only, because the Phase 12 nuggets carry no Vietnamese text.",
    "Selene runs with num_ctx 4096 instead of 8192.",
    "The tuning grid is reduced to 9 combinations with a minimum-gain rule.",
    "The fixture prefix is evalfixture_.",
    "S11 is excluded from NOROUTER.",
    "RAG comparisons use paired group-level permutation and bootstrap tests, so there is no paper-style column.",
    "If Phase 4 chose the fallback LLM, that fallback is what is evaluated, and every table names its tag and digest.",
)
#: Section 11: the wording rules the report itself follows.
WORDING_RULES: tuple[str, ...] = (
    (
        "A confirmatory comparison reads 'No detectable difference at this sample size' with its delta and 95 % CI, and "
        "reads higher or lower only when the Holm-adjusted test and the CI both support it."
    ),
    "A descriptive comparison is never ranked: it reads 'Descriptive only' and makes no significance claim.",
    "Development-split numbers are labelled 'dev (used for decisions)'; only test-split numbers are headline.",
    "Every table row carries n, its CI with the method, the metric family, the honesty level and the test access count.",
    "There are no accuracy thresholds; the release-blocking gates are engineering gates.",
)

NOT_RECORDED = "not recorded"
_MISSING_CELL = "n/a"
_RELIABILITY_MARKERS = ("kappa", "agreement")
_METRIC_FILES = (
    "retrieval/metrics.json",
    "generation/metrics.json",
    "safety/metrics.json",
    "safety/streaming_sim.json",
    "human/agreement.json",
    "provenance/audit.json",
    "kg/validity.json",
)
_COMPARISON_FILES = {
    "retrieval/comparisons.json": "retrieval",
    "generation/comparisons.json": "generation_quality",
}
_RECORD_KEY_FIELDS = ("metric", "metric_family", "split", "lang", "system_or_condition", "intent", "category", "evaluator")
_TABLE_COLUMNS = (
    "metric",
    "family",
    "system or condition",
    "split",
    "lang",
    "intent",
    "category",
    "evaluator",
    "value",
    "95 % CI",
    "CI method",
    "n items",
    "n groups",
    "unit",
    "honesty",
    "M1 provenance",
    "test access",
    "note",
)


class ReportError(ValueError):
    """The report cannot be built or must not be published; ``error_code`` names why (``reasons`` never carry text)."""

    def __init__(self, message: str, *, error_code: str = "report_invalid", reasons: Sequence[str] = ()) -> None:
        self.error_code = error_code
        self.reasons = list(reasons)
        super().__init__(message)


@dataclass(frozen=True)
class RunData:
    """One run directory read into memory: its manifest, validated records and comparison entries."""

    run_dir: Path
    manifest: dict[str, Any]
    records: tuple[MetricRecord, ...]
    comparisons: tuple[dict[str, Any], ...] = field(default=())

    @property
    def run_id(self) -> str:
        return str(self.manifest["run_id"])


# --------------------------------------------------------------------------- reading
def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ReportError(f"{path.name} cannot be read") from exc
    except json.JSONDecodeError as exc:
        raise ReportError(f"{path.name} is not valid JSON") from exc


def _validated_rows(rows: object, where: str) -> list[MetricRecord]:
    if not isinstance(rows, list):
        raise ReportError(f"{where}: 'records' must be a list")
    out: list[MetricRecord] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise ReportError(f"{where}: record {index} is not an object")
        try:
            out.append(validate_metric_record(row))
        except (ValidationError, ValueError) as exc:
            fields = sorted({".".join(str(p) for p in err["loc"]) or "record" for err in exc.errors()}) if isinstance(exc, ValidationError) else []
            raise ReportError(
                f"{where}: record {index} is not a complete metric-record/1.0 row"
                + (f" (fields: {', '.join(fields)})" if fields else "")
            ) from exc
    return out


def _systems_rows(payload: Mapping[str, Any], stem: str, where: str) -> list[MetricRecord]:
    """Metric rows of a ``{scenarios: {name: systems-benchmark/1.0}}`` file (one row per summary statistic block)."""
    scenarios = payload.get("scenarios")
    if not isinstance(scenarios, Mapping):
        raise ReportError(f"{where}: 'scenarios' must be an object")
    rows: list[MetricRecord] = []
    for scenario in sorted(scenarios):
        record = scenarios[scenario]
        if not isinstance(record, Mapping):
            raise ReportError(f"{where}: scenario {scenario!r} is not an object")
        summary = record.get("summary")
        honesty = record.get("honesty_level")
        if not isinstance(summary, Mapping) or honesty is None:
            raise ReportError(f"{where}: scenario {scenario!r} lacks a summary or a honesty level")
        background = record.get("background") if isinstance(record.get("background"), Mapping) else {}
        blocks: list[tuple[str, Mapping[str, Any]]] = [(str(summary.get("metric") or "primary"), summary)]
        by_metric = summary.get("by_metric")
        if isinstance(by_metric, Mapping):
            blocks.extend((str(name), block) for name, block in sorted(by_metric.items()) if isinstance(block, Mapping))
        for metric, block in blocks:
            n = block.get("n")
            value = block.get("p50")
            fields: dict[str, Any] = {
                "metric": metric,
                "metric_family": "systems",
                "value": value,
                "reason": None if value is not None else str(record.get("reason") or block.get("reason") or "not run"),
                "ci95": None,
                "ci_method": None,
                "n_items": int(n) if isinstance(n, int) and not isinstance(n, bool) else 0,
                "n_groups": None,
                "unit": str(block.get("unit") or summary.get("unit") or "ms"),
                "split": "systems",
                "lang": None,
                "system_or_condition": f"{stem}/{scenario}",
                "intent": None,
                "category": None,
                "evaluator": None,
                "honesty_level": honesty,
                "honesty_note": _systems_note(block, background),
                "m1_provenance": None,
                "test_access_count": 0,
            }
            try:
                rows.append(validate_metric_record(fields))
            except (ValidationError, ValueError) as exc:
                raise ReportError(f"{where}: scenario {scenario!r} cannot be turned into a metric row") from exc
    return rows


def _systems_note(block: Mapping[str, Any], background: Mapping[str, Any]) -> str | None:
    parts = []
    if block.get("p95") is not None:
        parts.append(f"p95 {block['p95']}")
    if block.get("max") is not None:
        parts.append(f"max {block['max']}")
    if background.get("background_load"):
        parts.append(f"background load {background['background_load']}")
    return "; ".join(parts) or None


def _comparison_entries(payload: Any, family: str, where: str) -> list[dict[str, Any]]:
    items = payload.get("comparisons") if isinstance(payload, Mapping) else None
    if items is None:
        return []
    if not isinstance(items, list) or not all(isinstance(item, Mapping) for item in items):
        raise ReportError(f"{where}: 'comparisons' must be a list of objects")
    entries = []
    for item in items:
        entry = dict(item)
        entry.setdefault("metric_family", family)
        entries.append(entry)
    return entries


def _metric_paths(run_dir: Path) -> list[Path]:
    found = {run_dir / rel for rel in _METRIC_FILES if (run_dir / rel).is_file()}
    found.update(path for path in run_dir.glob("*metrics.json") if path.is_file())
    found.update(path for path in run_dir.glob("*/*metrics.json") if path.is_file())
    return sorted(found)


def _family_of_path(run_dir: Path, path: Path) -> str:
    folder = path.relative_to(run_dir).parts[0] if len(path.relative_to(run_dir).parts) > 1 else ""
    return {"generation": "generation_quality", "safety": "safety", "retrieval": "retrieval"}.get(folder, "retrieval")


def load_run(run_dir: Path | str) -> RunData:
    """Read one run directory (manifest, metric files, systems files, comparisons); every row is validated."""
    root = Path(run_dir)
    manifest_path = root / "run_manifest.json"
    if not manifest_path.is_file():
        raise ReportError(f"{root.name}: run_manifest.json is missing")
    manifest = _read_json(manifest_path)
    if not isinstance(manifest, dict) or not manifest.get("run_id") or not manifest.get("kind"):
        raise ReportError(f"{root.name}: run_manifest.json has no run_id and kind")

    records: list[MetricRecord] = []
    comparisons: list[dict[str, Any]] = []
    for path in _metric_paths(root):
        payload = _read_json(path)
        where = "/".join(path.relative_to(root).parts)
        if isinstance(payload, Mapping) and "records" in payload:
            schema = payload.get("schema")
            if schema is not None and schema != METRICS_FILE_SCHEMA and not str(schema).startswith("metric-records/"):
                raise ReportError(f"{where}: unsupported metrics schema")
            records.extend(_validated_rows(payload["records"], where))
        comparisons.extend(_comparison_entries(payload, _family_of_path(root, path), where))
    systems_dir = root / "systems"
    if systems_dir.is_dir():
        for path in sorted(systems_dir.glob("*.json")):
            payload = _read_json(path)
            where = f"systems/{path.name}"
            if isinstance(payload, Mapping) and "records" in payload:
                records.extend(_validated_rows(payload["records"], where))
            elif isinstance(payload, Mapping) and "scenarios" in payload:
                records.extend(_systems_rows(payload, path.stem, where))
    for rel, family in _COMPARISON_FILES.items():
        path = root / rel
        if path.is_file():
            comparisons.extend(_comparison_entries(_read_json(path), family, rel))
    return RunData(root, manifest, tuple(records), tuple(comparisons))


def collect_records(run_dir: Path | str) -> list[MetricRecord]:
    """Every validated metric record of one run directory (a row with a missing field raises :class:`ReportError`)."""
    return list(load_run(run_dir).records)


def _record_key(record: MetricRecord) -> tuple[Any, ...]:
    return tuple(getattr(record, name) for name in _RECORD_KEY_FIELDS)


def _check_unique(runs: Sequence[RunData]) -> None:
    seen: Counter[tuple[Any, ...]] = Counter()
    for run in runs:
        seen.update(_record_key(record) for record in run.records)
    duplicated = sorted((key for key, count in seen.items() if count > 1), key=lambda key: tuple(str(part) for part in key))
    if duplicated:
        names = ", ".join(f"{key[0]}/{key[1]}/{key[2]}/{key[3]}/{key[4]}" for key in duplicated[:3])
        raise ReportError(f"duplicate record key for {len(duplicated)} record(s), for example {names}")


def _sort_key(record: MetricRecord) -> tuple[str, ...]:
    return (
        record.system_or_condition or "",
        record.lang or "",
        record.intent or "",
        record.metric,
        record.split,
        record.category or "",
        record.evaluator or "",
        record.metric_family,
    )


def _is_reliability(record: MetricRecord) -> bool:
    name = record.metric.casefold()
    return any(marker in name for marker in _RELIABILITY_MARKERS)


# --------------------------------------------------------------------------- formatting
def _cell(value: object) -> str:
    text = NOT_RECORDED if value is None else str(value)
    return text.replace("|", "\\|").replace("\n", " ").strip() or _MISSING_CELL


def _number(value: float) -> str:
    return f"{value:.4g}"


def _split_label(split: str) -> str:
    if split == "dev":
        return "dev (used for decisions)"
    if split == "test":
        return "test (headline)"
    return split


def _row_cells(record: MetricRecord) -> list[str]:
    note = [part for part in (record.honesty_note, f"undefined: {record.reason}" if record.value is None else None) if part]
    return [
        record.metric,
        record.metric_family,
        record.system_or_condition or _MISSING_CELL,
        _split_label(record.split),
        record.lang or _MISSING_CELL,
        record.intent or _MISSING_CELL,
        record.category or _MISSING_CELL,
        record.evaluator or _MISSING_CELL,
        _number(record.value) if record.value is not None else _MISSING_CELL,
        f"[{_number(record.ci95[0])}, {_number(record.ci95[1])}]" if record.ci95 is not None else _MISSING_CELL,
        record.ci_method or _MISSING_CELL,
        _MISSING_CELL if record.n_items is None else str(record.n_items),
        _MISSING_CELL if record.n_groups is None else str(record.n_groups),
        record.unit,
        record.honesty_level,
        record.m1_provenance or _MISSING_CELL,
        str(record.test_access_count),
        "; ".join(note) if note else _MISSING_CELL,
    ]


def _markdown_table(header: Sequence[str], rows: Iterable[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    lines.extend("| " + " | ".join(_cell(item) for item in row) + " |" for row in rows)
    return lines


def _records_table(records: Sequence[MetricRecord]) -> list[str]:
    ordered = sorted(records, key=_sort_key)
    return _markdown_table(_TABLE_COLUMNS, (_row_cells(record) for record in ordered))


def _not_run_table(family: str, reason: str) -> list[str]:
    return _markdown_table(("family", "status", "reason"), [(family, "not run", reason)])


def _not_run_reason(runs: Sequence[RunData], family: str) -> str:
    for run in runs:
        reasons = run.manifest.get("not_run")
        if isinstance(reasons, Mapping) and reasons.get(family):
            return str(reasons[family])
    return f"no {family} records in the run directories"


def _family_block(runs: Sequence[RunData], records: Sequence[MetricRecord], family: str) -> list[str]:
    if not records:
        return _not_run_table(family, _not_run_reason(runs, family))
    return _records_table(records)


# --------------------------------------------------------------------------- sections
def _provenance_rows(run: RunData) -> list[tuple[str, object]]:
    manifest = run.manifest
    git = manifest.get("git") if isinstance(manifest.get("git"), Mapping) else {}
    config = manifest.get("config") if isinstance(manifest.get("config"), Mapping) else {}
    protocol = manifest.get("eval_protocol") if isinstance(manifest.get("eval_protocol"), Mapping) else {}
    inputs = manifest.get("inputs") if isinstance(manifest.get("inputs"), Mapping) else {}
    nli = inputs.get("nli") if isinstance(inputs.get("nli"), Mapping) else {}
    digests = manifest.get("digests")
    digest_text = (
        ", ".join(f"{name} {digests[name]}" for name in sorted(digests)) if isinstance(digests, Mapping) and digests else None
    )
    return [
        ("run id", manifest.get("run_id")),
        ("kind", manifest.get("kind")),
        ("run honesty level", manifest.get("honesty_level")),
        ("commit", git.get("commit")),
        ("dirty flag", git.get("dirty")),
        ("rcfg / gcfg / scfg", " / ".join(str(manifest.get(name) or NOT_RECORDED) for name in ("rcfg", "gcfg", "scfg"))),
        ("config sha256", config.get("sha256")),
        ("evaluation protocol sha256", protocol.get("sha256")),
        ("protocol pre-registration sha256", manifest.get("protocol_prereg_sha256")),
        ("index id", manifest.get("index_id")),
        ("corpus version", manifest.get("corpus_version")),
        ("KG version", manifest.get("kg_version")),
        ("digests", digest_text),
        ("NLI revision", nli.get("revision")),
        ("NLI file sha256", nli.get("file_sha256")),
        ("M1 provenance", manifest.get("m1_provenance") or inputs.get("m1_provenance")),
        ("M1 sources sha256", manifest.get("m1_sources_sha256") or inputs.get("m1_sources_sha256")),
        ("test access count", manifest.get("test_access_count")),
    ]


def _section_provenance(runs: Sequence[RunData]) -> list[str]:
    lines: list[str] = []
    for run in runs:
        lines += [f"### Run {run.run_id}", ""]
        lines += _markdown_table(("field", "value"), _provenance_rows(run))
        lines.append("")
    return lines


def _section_summary(records: Sequence[MetricRecord]) -> list[str]:
    rows = []
    for family, evr in FAMILY_EVR.items():
        family_rows = [r for r in records if r.metric_family == family]
        levels = sorted({r.honesty_level for r in family_rows})
        rows.append(
            (
                evr,
                family,
                len(family_rows),
                sum(1 for r in family_rows if r.split == "test"),
                sum(1 for r in family_rows if r.split == "dev"),
                ", ".join(levels) if levels else "not run",
            )
        )
    rows.append(("EVR-06", "report", len(records), sum(1 for r in records if r.split == "test"), sum(1 for r in records if r.split == "dev"), "this report"))
    lines = _markdown_table(("requirement", "family", "rows", "headline rows (test)", "dev rows (used for decisions)", "honesty levels"), rows)
    lines += ["", "Only test-split rows are headline; development rows are labelled 'dev (used for decisions)'."]
    return lines


def _section_reliability(runs: Sequence[RunData], records: Sequence[MetricRecord]) -> list[str]:
    reliability = [r for r in records if _is_reliability(r)]
    if not reliability:
        return _not_run_table("evaluator reliability", _not_run_reason(runs, "evaluator_reliability"))
    return _records_table(reliability)


def _section_decisions(runs: Sequence[RunData]) -> list[str]:
    rows = []
    for run in runs:
        decisions = run.manifest.get("decisions")
        if isinstance(decisions, list):
            for item in decisions:
                if isinstance(item, Mapping):
                    rows.append((run.run_id, item.get("id"), item.get("statement") or item.get("text"), item.get("outcome")))
                else:
                    rows.append((run.run_id, None, item, None))
    if not rows:
        return ["No R-CITE-04 decision is recorded in the run manifests."]
    return _markdown_table(("run", "decision", "statement", "outcome"), rows)


def _ledger_default_path() -> Path:
    from wsi_ai.runtime.paths import experiments_dir

    return experiments_dir() / "benchmarks" / "estimates_ledger.json"


def _compact(value: object) -> str:
    if isinstance(value, Mapping):
        return ", ".join(f"{key} {_compact(value[key])}" for key in sorted(value))
    if isinstance(value, float):
        return _number(value)
    return str(value)


def _ledger_row(entry: Mapping[str, Any]) -> tuple[object, ...]:
    status = entry.get("status")
    quantity = entry.get("quantity") or NOT_RECORDED
    planning = entry.get("planning_value") or NOT_RECORDED
    if status == "measured":
        return (entry["id"], quantity, planning, "measured", _compact(entry.get("measured_value")), _compact(entry.get("evidence")))
    if status == "analytic":
        return (entry["id"], quantity, planning, "computed (analytic)", _compact(entry.get("computed_value")), _compact(entry.get("formula")))
    owner = entry.get("deferred_to") or "owner not recorded"
    derived = entry.get("derived_value")
    value = f"derived, not measured: {_compact(derived)}" if derived is not None else _MISSING_CELL
    return (entry["id"], quantity, planning, f"not measured — owner {owner}", value, _MISSING_CELL)


def _section_estimates(ledger_path: Path | None) -> list[str]:
    path = ledger_path if ledger_path is not None else _ledger_default_path()
    ledger = _read_json(Path(path))
    entries = ledger.get("entries") if isinstance(ledger, Mapping) else None
    if not isinstance(entries, list) or not entries:
        raise ReportError("the estimates ledger has no entries")
    rows = []
    for entry in entries:
        if not isinstance(entry, Mapping) or "id" not in entry:
            raise ReportError("an estimates ledger entry has no id")
        rows.append(_ledger_row(entry))
    lines = _markdown_table(("id", "quantity", "planning value", "status", "value", "artefact"), rows)
    lines += ["", f"The table lists all {len(rows)} entries of the estimates ledger."]
    return lines


def _section_deviations(runs: Sequence[RunData]) -> list[str]:
    lines = _markdown_table(("id", "issue", "handling"), PAPER_DEVIATIONS)
    lines += ["", "Deviations from the research files:", ""]
    lines += [f"- {text}" for text in RESEARCH_DEVIATIONS]
    run_items = []
    for run in runs:
        deviations = run.manifest.get("deviations")
        if isinstance(deviations, list):
            for item in deviations:
                text = f"{item.get('id')}: {item.get('note')}" if isinstance(item, Mapping) else str(item)
                run_items.append(f"- {run.run_id}: {text}")
    if run_items:
        lines += ["", "Deviations recorded by the runs:", ""] + run_items
    return lines


def _section_limitations() -> list[str]:
    return [f"{number}. {text}" for number, text in enumerate(MANDATORY_LIMITATIONS, start=1)]


def _section_wording() -> list[str]:
    return [f"- {text}" for text in WORDING_RULES]


# --------------------------------------------------------------------------- rendering
def _as_run_dirs(run_dirs: Sequence[Path | str] | Path | str) -> list[Path]:
    if isinstance(run_dirs, (str, os.PathLike)):
        return [Path(run_dirs)]
    paths = [Path(item) for item in run_dirs]
    if not paths:
        raise ReportError("render_report needs at least one run directory")
    return paths


def render_report(
    run_dirs: Sequence[Path | str] | Path | str,
    *,
    dry_run: bool = False,
    ledger_path: Path | str | None = None,
) -> str:
    """Render the D-49 Markdown report of one or more run directories (JSON in, text out)."""
    runs = [load_run(path) for path in _as_run_dirs(run_dirs)]
    _check_unique(runs)
    records = [record for run in runs for record in run.records]
    by_family = {family: [r for r in records if r.metric_family == family and not _is_reliability(r)] for family in METRIC_FAMILIES}

    bodies: dict[int, list[str]] = {
        0: _section_provenance(runs),
        1: _section_summary(records),
        2: _family_block(runs, by_family["retrieval"], "retrieval"),
        3: _family_block(runs, by_family["generation_quality"], "generation_quality"),
        4: _section_reliability(runs, records),
        5: _family_block(runs, by_family["safety"], "safety") + [""] + _section_decisions(runs),
        6: _family_block(runs, by_family["audit"], "audit"),
        7: _family_block(runs, by_family["systems"], "systems"),
        8: _section_estimates(Path(ledger_path) if ledger_path is not None else None),
        9: _section_deviations(runs),
        10: _section_limitations(),
        11: _section_wording(),
    }
    lines = [f"# {REPORT_TITLE}", ""]
    for number, heading in SECTION_ORDER:
        lines += [f"## {number}. {heading}", ""] + bodies[number] + [""]
    return "\n".join(lines).rstrip("\n") + "\n"
