"""The committed systems summary ``systems_v1.json`` (Phase 17, 17-39; D-48, F-07, F-19, EVR-05).

``build_systems_v1(run_dir)`` compiles the P1-P9 headline numbers of one campaign run from its git-ignored
``<run>/systems/*.json`` files into one small document of schema ``systems-summary/1.0``; ``write_systems_v1`` writes it through
the privacy-gated writer (the pattern of ``heatmap_overhead.write_result``: ``scan_public_payload(result,
forbid_internal_ids=True)`` plus ``assert_committed_json_clean``, then a temporary file and ``os.replace``). Traces, repeats and
per-repeat stores stay in the run directory; the summary carries percentiles, the honesty level, the run id, the commit and, for
a scenario that was skipped, an explicit ``"not run"`` entry with its reason (P6 (b)/(c) without approval, the optional P9).
Nothing is invented: a scenario without a record is ``"not run"``.

``update_ledger_entries(ledger_path, measured)`` switches estimates-ledger entries (the Phase 17 owners ``report_latency_s`` and
``followup_latency_s``, plus any other E row Phase 17 measures) from ``derived`` to ``measured`` with a pointer into this file,
keeps every other entry unchanged and writes atomically (F-19). The real ledger is updated in 17-47 only.

Input files of ``<run>/systems/`` (all produced by 17-35, 17-36 and the P6/P7 scripts):

* ``{schema, scenarios: {<name>: systems-benchmark/1.0 record}}`` (``llm_latency`` p1/p2/p3/p9, ``retrieval_latency`` p8,
  ``report_e2e`` p4, ``gpu_arbitration`` p6*, ``evaluator_throughput`` p7): the scenario number is the digit after ``p`` in the
  scenario name; P6 parts are told apart by ``options.policy`` (``lease_unload``, ``llm_cpu_only``, ``none``) or by a trailing
  ``a``/``b``/``c`` of the name;
* ``tile_latency_<load>.json`` (``viewer-load/1.0``): P5, one part per load.

Standard library, ``resource_sampler`` and ``wsi_ai`` only. Run as ``systems_summary.py --run RUN [--output PATH]``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # the sibling modules of experiments/benchmarks are imported by name
    sys.path.insert(0, str(HERE))

import resource_sampler as rs
from wsi_ai.privacy import assert_committed_json_clean, scan_public_payload
from wsi_ai.runtime import paths

SUMMARY_SCHEMA = "systems-summary/1.0"
DEFAULT_OUTPUT = "experiments/benchmarks/systems_v1.json"
SCENARIO_IDS = ("P1", "P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9")
#: D-45 titles, for readers of the committed file only.
SCENARIO_TITLES = {
    "P1": "cold load",
    "P2": "warm insight",
    "P3": "warm follow-up",
    "P4": "report end to end",
    "P5": "tile latency under load",
    "P6": "GPU arbitration",
    "P7": "evaluator throughput",
    "P8": "retrieval latency",
    "P9": "num_thread sweep (optional)",
}
#: The P6 parts of D-47: (a) the shipped lease_unload policy, (b) llm_cpu_only (opt-in), (c) none (opt-in).
P6_PARTS = ("a", "b", "c")
_P6_POLICY = {"lease_unload": "a", "llm_cpu_only": "b", "none": "c"}
_P6_KEYWORDS = (("lease_unload", "a"), ("cpu", "b"), ("no_arb", "c"), ("noarb", "c"), ("unsafe", "c"))
_P_NUMBER = re.compile(r"^p([1-9])", re.IGNORECASE)
_P6_SUFFIX = re.compile(r"^p6[^a-z0-9]*([abc])(?:[^a-z]|$)", re.IGNORECASE)
NOT_RUN = "not run"
MEASURED = "measured"
VIEWER_SCHEMA = "viewer-load/1.0"
#: Honesty levels from weakest to strongest, for the one level of the whole file (a synthetic scenario makes it synthetic).
_HONESTY_RANK = ("BLOCKED", "IMPLEMENTED", "SYNTHETIC-TESTED", "REAL-VERIFIED", "TRAINED-ON-REAL")
_SYNTHETIC_LEVELS = frozenset({"BLOCKED", "IMPLEMENTED", "SYNTHETIC-TESTED"})
#: Statistics copied from a record summary (numbers only; never a repeat row or a free-text field).
_STAT_KEYS = ("n", "p50", "p95", "max")
_FLAT_EVALUATOR = {"nli": ("pairs_per_s", "peak_rss_mib"), "selene": ("items_per_s",)}


class SummaryError(ValueError):
    """The systems files cannot be compiled (unreadable JSON, two records for one scenario, a synthetic run)."""


# --------------------------------------------------------------------------- reading
def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise SummaryError(f"{path.name} cannot be read") from exc
    except json.JSONDecodeError as exc:
        raise SummaryError(f"{path.name} is not valid JSON") from exc


def _number(value: object) -> float | int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def _stats(block: Mapping[str, Any]) -> dict[str, Any]:
    stats: dict[str, Any] = {key: _number(block.get(key)) for key in _STAT_KEYS}
    if isinstance(block.get("unit"), str):
        stats["unit"] = block["unit"]
    return stats


def _unit_of(metric: str) -> str:
    """The unit of a metric name when the record does not say: rates read ``tok/s``, everything else is milliseconds."""
    return "tok/s" if "tok_per_s" in metric or metric.endswith("tok_s") else "ms"


def _record_headline(record: Mapping[str, Any]) -> dict[str, Any]:
    """The headline of one ``systems-benchmark/1.0`` record: its percentiles when measured, else a ``not run`` reason."""
    summary = record.get("summary")
    summary = summary if isinstance(summary, Mapping) else {}
    measured = record.get("status") != "not_run" and bool(_number(summary.get("n")))
    headline: dict[str, Any] = {
        "status": MEASURED if measured else NOT_RUN,
        "scenario": str(record.get("scenario") or ""),
        "honesty_level": record.get("honesty_level"),
        "run_id": record.get("run_id"),
        "commit": record.get("commit"),
        "measured_at": record.get("measured_at"),
    }
    if not measured:
        headline["reason"] = str(record.get("reason") or summary.get("reason") or NOT_RUN)
        return headline
    metric = str(summary.get("metric") or "primary")
    headline["metric"] = metric
    headline.update(_stats(summary))
    headline.setdefault("unit", _unit_of(metric))
    by_metric = summary.get("by_metric")
    if isinstance(by_metric, Mapping):
        headline["by_metric"] = {
            str(name): {**_stats(block), **({} if "unit" in block else {"unit": _unit_of(str(name))})}
            for name, block in sorted(by_metric.items())
            if isinstance(block, Mapping)
        }
    background = record.get("background")
    if isinstance(background, Mapping) and isinstance(background.get("background_load"), str):
        headline["background_load"] = background["background_load"]
    failed = record.get("failed_repeats")
    if isinstance(failed, int) and not isinstance(failed, bool):
        headline["failed_repeats"] = failed
    return headline


def _tile_block(block: object) -> tuple[float | int | None, float | int | None, int | None]:
    block = block if isinstance(block, Mapping) else {}
    failed = block.get("failed_tiles")
    count = failed.get("count") if isinstance(failed, Mapping) else None
    return _number(block.get("n")), _number(block.get("p95_ms")), count if isinstance(count, int) and not isinstance(count, bool) else None


def _viewer_headline(payload: Mapping[str, Any], *, run_id: str) -> dict[str, Any]:
    """The P5 headline of one ``viewer-load/1.0`` file: idle and busy tile p95, their ratio and the failed-tile gate."""
    idle_n, idle_p95, _ = _tile_block(payload.get("tile_latency_idle"))
    busy_n, busy_p95, busy_failed = _tile_block(payload.get("tile_latency_busy"))
    top = payload.get("failed_tiles")
    top_count = top.get("count") if isinstance(top, Mapping) else None
    failed = top_count if isinstance(top_count, int) and not isinstance(top_count, bool) else busy_failed
    measured = payload.get("status") == "ok" and idle_p95 is not None and busy_p95 is not None
    headline: dict[str, Any] = {
        "status": MEASURED if measured else NOT_RUN,
        "scenario": "p5",
        "honesty_level": payload.get("honesty_level"),
        "run_id": run_id,
        "commit": payload.get("commit"),
        "measured_at": payload.get("measured_at"),
    }
    if not measured:
        headline["reason"] = str(payload.get("reason") or "not measured")
        return headline
    headline.update(
        {
            "idle_n": idle_n,
            "idle_p95_ms": idle_p95,
            "busy_n": busy_n,
            "busy_p95_ms": busy_p95,
            "busy_over_idle_p95": round(busy_p95 / idle_p95, 3) if idle_p95 else None,
            "failed_tiles": failed,
        }
    )
    return headline


def _flat_evaluator_headline(payload: Mapping[str, Any], *, run_id: str) -> dict[str, Any] | None:
    """P7 when ``evaluator_throughput.json`` is a flat file ``{nli: {...}, selene: {...}, honesty_level}`` (numbers only)."""
    parts = {
        name: {key: _number(block.get(key)) for key in keys if _number(block.get(key)) is not None}
        for name, keys in _FLAT_EVALUATOR.items()
        if isinstance(block := payload.get(name), Mapping)
    }
    parts = {name: values for name, values in parts.items() if values}
    if not parts:
        return None
    return {
        "status": MEASURED,
        "scenario": "p7",
        "honesty_level": payload.get("honesty_level"),
        "run_id": run_id,
        "commit": payload.get("commit"),
        "measured_at": payload.get("measured_at"),
        **parts,
    }


def _scenario_number(name: str) -> str | None:
    match = _P_NUMBER.match(name.strip())
    return f"P{match.group(1)}" if match else None


def _p6_part(name: str, record: Mapping[str, Any]) -> str:
    options = record.get("options")
    policy = options.get("policy") if isinstance(options, Mapping) else None
    if isinstance(policy, str) and policy in _P6_POLICY:
        return _P6_POLICY[policy]
    suffix = _P6_SUFFIX.match(name.strip())
    if suffix:
        return suffix.group(1).lower()
    lowered = name.lower()
    for keyword, part in _P6_KEYWORDS:
        if keyword in lowered:
            return part
    return re.sub(r"[^a-z0-9_+-]", "_", lowered) or "a"


def _stem_scenario(stem: str) -> str | None:
    if stem.startswith("gpu_arbitration"):
        return "P6"
    return {"evaluator_throughput": "P7", "retrieval_latency": "P8", "report_e2e": "P4"}.get(stem)


def _collect(systems_dir: Path, run_id: str) -> tuple[dict[str, dict[str, dict[str, Any]]], list[str], list[str]]:
    """``{P: {part: headline}}`` plus the file stems that were used and the ones that were not recognised."""
    found: dict[str, dict[str, dict[str, Any]]] = {}
    used: list[str] = []
    skipped: list[str] = []

    def put(pid: str, part: str, headline: dict[str, Any], stem: str) -> None:
        slot = found.setdefault(pid, {})
        if part in slot:
            raise SummaryError(f"{stem}: a second record for {pid}{'' if not part else ' part ' + part}")
        slot[part] = headline
        if stem not in used:
            used.append(stem)

    for path in sorted(systems_dir.glob("*.json")) if systems_dir.is_dir() else []:
        stem, payload = path.stem, _read_json(path)
        if not isinstance(payload, Mapping):
            skipped.append(stem)
            continue
        if payload.get("schema") == VIEWER_SCHEMA:
            load = str(payload.get("load") or stem.removeprefix("tile_latency_") or stem)
            put("P5", load, _viewer_headline(payload, run_id=run_id), stem)
            continue
        scenarios = payload.get("scenarios")
        if isinstance(scenarios, Mapping):
            recognised = False
            for name in sorted(scenarios):
                record = scenarios[name]
                pid = _scenario_number(str(name)) or _stem_scenario(stem)
                if pid is None or not isinstance(record, Mapping):
                    continue
                recognised = True
                put(pid, _p6_part(str(name), record) if pid == "P6" else "", _record_headline(record), stem)
            if not recognised:
                skipped.append(stem)
            continue
        if payload.get("schema") == rs.SYSTEMS_SCHEMA:  # a single record in its own file
            pid = _scenario_number(str(payload.get("scenario") or "")) or _stem_scenario(stem)
            if pid is None:
                skipped.append(stem)
                continue
            put(pid, _p6_part(str(payload.get("scenario") or stem), payload) if pid == "P6" else "", _record_headline(payload), stem)
            continue
        flat = _flat_evaluator_headline(payload, run_id=run_id) if stem == "evaluator_throughput" else None
        if flat is not None:
            put("P7", "", flat, stem)
            continue
        skipped.append(stem)
    return found, used, skipped


# --------------------------------------------------------------------------- building
def _weakest(levels: Sequence[object]) -> str | None:
    known = [level for level in levels if level in _HONESTY_RANK]
    return min(known, key=_HONESTY_RANK.index) if known else None


def _not_run(reason: str) -> dict[str, Any]:
    return {"status": NOT_RUN, "reason": reason}


def _entry(pid: str, parts: Mapping[str, dict[str, Any]] | None) -> dict[str, Any]:
    """One scenario entry: the single headline, or ``parts`` (P5 loads, P6 a/b/c) with their own status."""
    title = SCENARIO_TITLES[pid]
    if pid == "P6":
        merged = {part: dict(parts[part]) if parts and part in parts else _not_run("not run (no record in the run)") for part in P6_PARTS}
        merged.update({part: dict(value) for part, value in (parts or {}).items() if part not in merged})
        parts = merged
    if not parts:
        return {"title": title, **_not_run("no systems record in the run")}
    if set(parts) == {""}:
        return {"title": title, **parts[""]}
    measured = [part for part in parts.values() if part.get("status") == MEASURED]
    entry: dict[str, Any] = {
        "title": title,
        "status": MEASURED if measured else NOT_RUN,
        "parts": {part: dict(value) for part, value in sorted(parts.items())},
    }
    level = _weakest([part.get("honesty_level") for part in measured])
    if level is not None:
        entry["honesty_level"] = level
    if not measured:
        entry["reason"] = "no part was measured"
    return entry


def build_systems_v1(run_dir: Path | str) -> dict[str, Any]:
    """The ``systems-summary/1.0`` document of one run directory (``systems/*.json`` in, headline numbers out)."""
    root = Path(run_dir)
    manifest_path = root / "run_manifest.json"
    manifest: Mapping[str, Any] = {}
    if manifest_path.is_file():
        loaded = _read_json(manifest_path)
        manifest = loaded if isinstance(loaded, Mapping) else {}
    run_id = str(manifest.get("run_id") or root.name)
    found, used, skipped = _collect(root / "systems", run_id)
    scenarios = {pid: _entry(pid, found.get(pid)) for pid in SCENARIO_IDS}

    headlines = [h for slot in found.values() for h in slot.values() if h.get("status") == MEASURED]
    git = manifest.get("git")
    commit = git.get("commit") if isinstance(git, Mapping) else None
    commit_text = str(commit)[:12] if isinstance(commit, str) and commit else next(
        (str(h["commit"]) for h in headlines if h.get("commit")), "unknown"
    )
    provenance = manifest.get("m1_provenance")
    return {
        "schema": SUMMARY_SCHEMA,
        "run_id": run_id,
        "commit": commit_text,
        "honesty_level": _weakest([h.get("honesty_level") for h in headlines]) or "IMPLEMENTED",
        "m1_provenance": provenance if isinstance(provenance, str) else None,
        "measured_scenarios": sum(1 for entry in scenarios.values() if entry["status"] == MEASURED),
        "not_run_scenarios": sum(1 for entry in scenarios.values() if entry["status"] != MEASURED),
        "scenarios": scenarios,
        "sources": sorted(used),
        "unrecognised_sources": sorted(skipped),
    }


# --------------------------------------------------------------------------- writing
def _is_synthetic(summary: Mapping[str, Any]) -> bool:
    for entry in (summary.get("scenarios") or {}).values():
        pieces = list((entry.get("parts") or {}).values()) or [entry]
        if any(piece.get("status") == MEASURED and piece.get("honesty_level") in _SYNTHETIC_LEVELS for piece in pieces):
            return True
    return False


def _atomic_write(output: Path, payload: Mapping[str, Any]) -> None:
    text = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=output.name + ".", suffix=".tmp", dir=str(output.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, output)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _scan_refusal(payload: Mapping[str, Any]) -> None:
    """Raise ``PrivacyRefusal`` (pointers and kinds only) when the payload is not fit for a committed file (R-43)."""
    findings = scan_public_payload(dict(payload), forbid_internal_ids=True)
    if findings:
        raise rs.PrivacyRefusal("refusing to write: " + ", ".join(f"{f.kind} at {f.pointer or '/'}" for f in findings))
    try:
        assert_committed_json_clean(dict(payload))
    except ValueError as err:
        raise rs.PrivacyRefusal(f"the committed-JSON scan refused the summary: {type(err).__name__}") from None


def write_systems_v1(summary: Mapping[str, Any], output: Path | str, *, allow_synthetic: bool = False) -> Path:
    """Write the summary atomically after the privacy scan; nothing is written when a check fails.

    A summary with a measured scenario below REAL-VERIFIED (a dry run, ``SYNTHETIC-TESTED``) is refused unless
    ``allow_synthetic`` is set (tests only): a dry run is never published as a result (D-50, T-17-39-02).
    """
    if summary.get("schema") != SUMMARY_SCHEMA:
        raise SummaryError(f"the summary must carry the schema {SUMMARY_SCHEMA}")
    if not allow_synthetic and _is_synthetic(summary):
        raise SummaryError("a measured scenario is SYNTHETIC-TESTED or below; a dry run is never committed as a result")
    _scan_refusal(summary)
    target = Path(output)
    _atomic_write(target, summary)
    return target


# --------------------------------------------------------------------------- estimates ledger (F-19)
LEDGER_SCHEMA = "estimates-ledger/1.0"
SYSTEMS_POINTER = re.compile(r"^experiments/benchmarks/systems_v1\.json#/.+$")
#: What a ``derived`` or ``deferred`` entry carries that a ``measured`` one does not (``test_estimates_ledger.py`` contract).
_STALE_ENTRY_KEYS = (
    "formula",
    "evidence_inputs",
    "derived_value",
    "derived_value_with_cold_load",
    "assumptions",
    "deferred_to",
    "blocked_reason",
)
_SUPERSEDED_KEYS = ("status", "derived_value", "derived_value_with_cold_load", "formula", "deferred_to")


def _ledger_repo(ledger: Path) -> Path:
    """The repository root of ``<repo>/experiments/benchmarks/estimates_ledger.json`` (the pointers resolve against it)."""
    resolved = ledger.resolve()
    if len(resolved.parents) < 3 or resolved.parent.name != "benchmarks" or resolved.parent.parent.name != "experiments":
        raise SummaryError("the ledger must be <repo>/experiments/benchmarks/estimates_ledger.json")
    return resolved.parents[2]


def _check_measurement(name: str, spec: Mapping[str, Any], repo: Path) -> tuple[float | int, str, str]:
    """Validate one ``{value, unit, artefact}`` against the file it points at; ``(value, unit, artefact)``."""
    sys.path.insert(0, str(HERE.parent / "spikes"))  # build_estimates_ledger and spikelib live next to the Phase 4 spikes
    try:
        import build_estimates_ledger as builder
        import spikelib
    finally:
        sys.path.remove(str(HERE.parent / "spikes"))
    value, unit, artefact = spec.get("value"), spec.get("unit"), spec.get("artefact")
    if _number(value) is None:
        raise SummaryError(f"{name}: the measured value must be a finite number")
    if not isinstance(unit, str) or not unit.strip():
        raise SummaryError(f"{name}: a measured entry needs its unit")
    if not isinstance(artefact, str) or SYSTEMS_POINTER.match(artefact) is None:
        raise SummaryError(f"{name}: the artefact must be a pointer into experiments/benchmarks/systems_v1.json")
    try:
        resolved = spikelib.resolve_evidence_pointer(artefact, repo=repo)
        level = builder.item_honesty(artefact, repo=repo)[0]
    except (ValueError, KeyError, IndexError, OSError):
        raise SummaryError(f"{name}: the artefact pointer does not resolve in systems_v1.json") from None
    if resolved != value:
        raise SummaryError(f"{name}: the value differs from the one the artefact pointer resolves to")
    if level != "REAL-VERIFIED":
        raise SummaryError(f"{name}: the pointed measurement is {level}, a ledger row switches to measured only on REAL-VERIFIED")
    return value, unit, artefact


def update_ledger_entries(
    ledger_path: Path | str, measured: Mapping[str, Mapping[str, Any]], *, repo: Path | str | None = None
) -> Path:
    """Switch ledger entries to ``measured`` with a pointer into ``systems_v1.json`` and write the ledger atomically (F-19).

    ``measured`` is ``{entry_id: {value, unit, artefact}}``; ``artefact`` is ``experiments/benchmarks/systems_v1.json#/<pointer>``
    and must resolve (against the ledger's repository, or ``repo``) to exactly ``value`` at a REAL-VERIFIED item, which is what
    ``test_estimates_ledger.py`` checks for a measured row. The entry keeps its id, planning value, quantity and source; the
    derived or deferred fields are replaced by ``evidence``/``measured_value``/``unit`` and a ``superseded_estimate`` block
    keeps what the row said before. Every other entry is written back unchanged, ``counts`` is recomputed, the whole file is
    scanned and an invalid request (unknown id, analytic row, bad pointer) changes nothing. The real ledger is updated in
    17-47 only; tests pass a tmp copy.
    """
    ledger = Path(ledger_path)
    root = Path(repo) if repo is not None else _ledger_repo(ledger)
    document = _read_json(ledger)
    if not isinstance(document, dict) or document.get("schema") != LEDGER_SCHEMA or not isinstance(document.get("entries"), list):
        raise SummaryError(f"the ledger is not an {LEDGER_SCHEMA} document")
    entries: list[dict[str, Any]] = document["entries"]
    by_id = {entry.get("id"): entry for entry in entries if isinstance(entry, dict)}
    checked: dict[str, tuple[float | int, str, str]] = {}
    for name in sorted(measured):
        entry = by_id.get(name)
        if entry is None:
            raise SummaryError(f"{name}: no such ledger entry")
        if entry.get("status") == "analytic":
            raise SummaryError(f"{name}: an analytic entry is a closed formula, not a measurement")
        checked[name] = _check_measurement(name, measured[name], root)

    updated: list[dict[str, Any]] = []
    for entry in entries:
        name = entry.get("id")
        if name not in checked:
            updated.append(entry)
            continue
        value, unit, artefact = checked[name]
        new = {key: item for key, item in entry.items() if key not in _STALE_ENTRY_KEYS}
        if entry.get("status") != MEASURED:
            new["superseded_estimate"] = {key: entry[key] for key in _SUPERSEDED_KEYS if key in entry}
        new.update(
            {"status": MEASURED, "honesty_level": "REAL-VERIFIED", "evidence": artefact, "measured_value": value, "unit": unit}
        )
        new["note"] = "measured end to end in Phase 17 (EVR-05); see superseded_estimate for the earlier planning derivation"
        updated.append(new)
    document["entries"] = updated
    counts: dict[str, int] = {}
    for entry in updated:
        counts[entry["status"]] = counts.get(entry["status"], 0) + 1
    document["counts"] = dict(sorted(counts.items()))
    _scan_refusal(document)
    _atomic_write(ledger, document)
    return ledger


# --------------------------------------------------------------------------- CLI
def _contained(path: Path) -> bool:
    resolved = path.resolve()
    tmp = Path(tempfile.gettempdir()).resolve()
    return resolved.is_relative_to(paths.repo_root().resolve()) or (resolved != tmp and resolved.is_relative_to(tmp))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run", required=True, metavar="RUN", help="the campaign run directory (a run id or a path below experiments/runs/)")
    parser.add_argument("--output", default=DEFAULT_OUTPUT, metavar="PATH", help="output JSON (default %(default)s, repository-relative)")
    parser.add_argument("--allow-synthetic", action="store_true", help="write a SYNTHETIC-TESTED summary (tests only)")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        run_dir = paths.resolve_run_dir(args.run)
        output = Path(args.output).expanduser()
        if not output.is_absolute():
            output = paths.repo_root() / output
        if not _contained(output):
            raise SummaryError("--output must lie inside the repository (or the system temp directory)")
        written = write_systems_v1(build_systems_v1(run_dir), output, allow_synthetic=args.allow_synthetic)
    except (SummaryError, rs.PrivacyRefusal, paths.PathConfigError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    print(f"wrote {paths.relative_to_repo(written) if _contained(written) else written.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
