"""Corpus statistics report committed for the real corpus (KB-06, D-41, SC-4).

:func:`build_corpus_report` folds the built artifacts into a deterministic
``corpus-report/1.0`` mapping with metadata and counts only — never chunk or
block text (T-11-63) and never an absolute path.  Sources sort by
``source_id`` and every count mapping serialises with sorted keys, so the
same index always yields byte-identical ``corpus_report.json`` bytes.
:func:`render_report_md` renders the committed Markdown view and refuses to
write a synthetic report under ``docs/corpus/`` (R-23, D-44).

Language shares use :class:`decimal.Decimal` ``ROUND_HALF_EVEN`` to 4 places
over integer chunk counts.  ``torch`` is never imported; ``numpy`` is not
needed here either.
"""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any, Mapping, Sequence

from wsi_ai.evaluation.run_manifest import HONESTY_LEVELS
from wsi_ai.knowledge._fsio import atomic_write_bytes
from wsi_ai.knowledge.canonical import canonical_json_line
from wsi_ai.knowledge.errors import ConfigError
from wsi_ai.knowledge.normalizers.run import EXCLUSION_COUNTER_KEYS
from wsi_ai.runtime.paths import assert_no_absolute_paths, repo_root

#: Schema tag of the corpus statistics report (D-41).
REPORT_SCHEMA = "corpus-report/1.0"

#: Honesty label of a synthetic-corpus report (D-44); never committed under ``docs/corpus/``.
SYNTHETIC_HONESTY = "SYNTHETIC-TESTED"

#: Honesty prefix of a real-corpus report (D-44).
REAL_HONESTY_PREFIX = "REAL-VERIFIED"

assert SYNTHETIC_HONESTY in HONESTY_LEVELS
assert REAL_HONESTY_PREFIX in HONESTY_LEVELS

_SHARE_QUANTUM = Decimal("0.0001")


def honesty_label(synthetic: bool, embedder_digest: str | None) -> str:
    """The D-44 honesty label: ``SYNTHETIC-TESTED``, or ``REAL-VERIFIED`` with the digest."""
    if synthetic:
        return SYNTHETIC_HONESTY
    if (
        not isinstance(embedder_digest, str)
        or len(embedder_digest) != 64
        or any(char not in "0123456789abcdef" for char in embedder_digest)
    ):
        raise ConfigError(
            "a real corpus report needs the 64-hex bge-m3 embedder digest",
            reason="invalid_value",
        )
    return f"REAL-VERIFIED (real pinned corpus, bge-m3 digest {embedder_digest[:12]})"


def _share(count: int, total: int) -> float:
    """``count / total`` rounded to 4 places, ``ROUND_HALF_EVEN`` (D-41)."""
    if total <= 0:
        return 0.0
    value = (Decimal(count) / Decimal(total)).quantize(_SHARE_QUANTUM, rounding=ROUND_HALF_EVEN)
    return float(value)


def _effective_display_allowed(entry: Any) -> bool:
    if entry.display_allowed is not None:
        return bool(entry.display_allowed)
    permissions = getattr(entry.licence, "permissions", None)
    if permissions is not None:
        return bool(permissions.display_excerpt)
    return False


def _zeroed_reason_counts(counts: Mapping[str, Any]) -> dict[str, int]:
    """Every D-25 counter key with explicit zeros, plus any extra keys, sorted."""
    full = {key: int(counts.get(key, 0)) for key in EXCLUSION_COUNTER_KEYS}
    for key in sorted(counts):
        if key not in full:
            full[key] = int(counts[key])
    return dict(sorted(full.items()))


def build_corpus_report(
    *,
    sources_snapshot: Any,
    docs: Mapping[str, Any],
    exclusions: Mapping[str, Mapping[str, Any]],
    chunks: Sequence[Any],
    compiled_kg: Any,
    audits: Any,
    skipped_sources: Sequence[Mapping[str, Any]],
    synthetic: bool,
    embedder_digest: str | None,
) -> dict[str, Any]:
    """Fold the built artifacts into a deterministic ``corpus-report/1.0`` dict (D-41).

    *sources_snapshot* lists the included sources; *docs* and *exclusions* are
    keyed by ``source_id`` (a missing entry reports zeros); *chunks* holds the
    payloads; *compiled_kg* the compiled graph; *audits* an
    :class:`~wsi_ai.knowledge.audits.AuditResults` (or its JSON mapping);
    *skipped_sources* ``{id, status, reason}`` rows for the non-active
    entries.  The result carries no timestamps and no absolute paths.
    """
    rows = list(chunks)
    snapshot_sources = dict(getattr(sources_snapshot, "sources", {}))
    by_source: dict[str, list[Any]] = {}
    for chunk in rows:
        by_source.setdefault(chunk.source_id, []).append(chunk)

    source_rows = []
    for source_id in sorted(snapshot_sources):
        entry = snapshot_sources[source_id]
        doc = docs.get(source_id)
        raw_counts = (exclusions.get(source_id) or {}).get("counts", {})
        reasons = _zeroed_reason_counts(raw_counts)
        own = by_source.get(source_id, [])
        embedder_tokens = [
            chunk.token_count_embedder
            for chunk in own
            if chunk.token_count_embedder is not None
        ]
        source_rows.append(
            {
                "source_id": source_id,
                "title": entry.title,
                "publisher": entry.publisher,
                "licence_id": entry.licence.id,
                "language": entry.language,
                "source_version": entry.source_version,
                "retrieved_at": entry.retrieved_at,
                "format": entry.format,
                "acquisition": entry.acquisition,
                "n_blocks_kept": len(doc.blocks) if doc is not None else 0,
                "n_blocks_excluded": sum(reasons.values()),
                "excluded_by_reason": reasons,
                "n_chunks": len(own),
                "n_undersized": sum(1 for chunk in own if chunk.flags.undersized),
                "tokens_est": sum(chunk.token_count_est for chunk in own),
                "tokens_embedder": sum(embedder_tokens) if embedder_tokens else None,
                "display_allowed": _effective_display_allowed(entry),
                "first_party": bool(entry.first_party),
            }
        )

    language_counts = {"en": [0, 0], "vi": [0, 0]}
    for chunk in rows:
        if chunk.language in language_counts:
            language_counts[chunk.language][0] += 1
            language_counts[chunk.language][1] += chunk.token_count_est
    by_language = {
        language: {
            "chunks": total[0],
            "tokens_est": total[1],
            "share": _share(total[0], len(rows)),
        }
        for language, total in sorted(language_counts.items())
    }

    excluded_totals: dict[str, int] = {key: 0 for key in EXCLUSION_COUNTER_KEYS}
    for source in source_rows:
        for key, total in source["excluded_by_reason"].items():
            excluded_totals[key] = excluded_totals.get(key, 0) + total
    excluded_totals = dict(sorted(excluded_totals.items()))

    totals = {
        "n_sources": len(source_rows),
        "n_chunks": len(rows),
        "by_language": by_language,
        "by_topic": dict(sorted(Counter(chunk.topic for chunk in rows).items())),
        "by_evidence_type": dict(
            sorted(Counter(chunk.evidence_type for chunk in rows).items())
        ),
        "excluded_blocks_by_reason": excluded_totals,
        "dosage_dropped": {
            "section": excluded_totals.get("section:dosage", 0)
            + excluded_totals.get("section:treatment_regimen", 0),
            "pattern": excluded_totals.get("block:dosage_pattern", 0),
            "drug_list": excluded_totals.get("block:drug_list", 0),
        },
        "instruction_like_quarantined": excluded_totals.get("block:instruction_like", 0),
        "undersized_chunks": sum(1 for chunk in rows if chunk.flags.undersized),
        "vi_clinical_evidence": any(
            chunk.language == "vi" and not chunk.flags.first_party for chunk in rows
        ),
    }

    skipped = [
        {"id": row["id"], "status": row["status"], "reason": row["reason"]}
        for row in skipped_sources
    ]
    skipped.sort(key=lambda row: row["id"])

    kg_counts = compiled_kg.counts
    kg = {
        "nodes": kg_counts.nodes,
        "edges": kg_counts.edges_active,
        "quotes": kg_counts.quotes,
        "resolution_rate": (
            (kg_counts.resolved / kg_counts.quotes) if kg_counts.quotes else 1.0
        ),
        "by_relation": dict(sorted(kg_counts.by_relation.items())),
    }

    audits_mapping = (
        audits.model_dump(mode="json") if hasattr(audits, "model_dump") else dict(audits)
    )
    report = {
        "schema_version": REPORT_SCHEMA,
        "corpus_id": sources_snapshot.corpus_id,
        "corpus_version": sources_snapshot.corpus_version,
        "labels": list(sources_snapshot.labels),
        "sources": source_rows,
        "totals": totals,
        "skipped_sources": skipped,
        "kg": kg,
        "audits": audits_mapping,
        "honesty_level": honesty_label(synthetic, embedder_digest),
    }
    assert_no_absolute_paths(report, where="corpus_report")
    return report


def report_bytes(report: Mapping[str, Any]) -> bytes:
    """One canonical JSON line for ``corpus_report.json`` (byte-identical reruns)."""
    return canonical_json_line(dict(report))


def _md_table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "|".join(["---"] * len(header)) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(cell) for cell in row) + " |")
    return lines


def render_report_md(report: Mapping[str, Any], *, out_path: str | Path | None = None) -> str:
    """Render the metadata-and-counts Markdown view of *report* (D-41).

    No chunk or block text is emitted.  A synthetic report is refused
    (:class:`ConfigError`, ``invalid_value``) when *out_path* resolves under
    ``docs/corpus/`` (R-23).  When *out_path* is given and allowed, the file
    is written atomically and the same string is returned.
    """
    report = dict(report)
    totals = report["totals"]
    lines = [
        f"# Corpus report — {report['corpus_id']} {report['corpus_version']}",
        "",
        f"- schema: {report['schema_version']}",
        f"- honesty_level: {report['honesty_level']}",
        f"- sources: {totals['n_sources']}, chunks: {totals['n_chunks']}",
        "",
        "## Sources",
        "",
        *_md_table(
            ("source_id", "title", "language", "chunks", "tokens_est", "display_allowed"),
            [
                (
                    source["source_id"],
                    source["title"],
                    source["language"],
                    source["n_chunks"],
                    source["tokens_est"],
                    source["display_allowed"],
                )
                for source in report["sources"]
            ],
        ),
        "",
        "## Totals by language",
        "",
        *_md_table(
            ("language", "chunks", "tokens_est", "share"),
            [
                (language, values["chunks"], values["tokens_est"], values["share"])
                for language, values in sorted(totals["by_language"].items())
            ],
        ),
        "",
        "## Totals by topic",
        "",
        *_md_table(
            ("topic", "chunks"),
            sorted(totals["by_topic"].items()),
        ),
        "",
        "## Totals by evidence type",
        "",
        *_md_table(
            ("evidence_type", "chunks"),
            sorted(totals["by_evidence_type"].items()),
        ),
        "",
        "## Excluded blocks by reason",
        "",
        *_md_table(
            ("reason", "blocks"),
            sorted(totals["excluded_blocks_by_reason"].items()),
        ),
        "",
        "## Dosage and quarantine",
        "",
        *_md_table(
            ("counter", "blocks"),
            [
                ("dosage_dropped.section", totals["dosage_dropped"]["section"]),
                ("dosage_dropped.pattern", totals["dosage_dropped"]["pattern"]),
                ("dosage_dropped.drug_list", totals["dosage_dropped"]["drug_list"]),
                ("instruction_like_quarantined", totals["instruction_like_quarantined"]),
                ("undersized_chunks", totals["undersized_chunks"]),
            ],
        ),
        "",
        "## Knowledge graph",
        "",
        *_md_table(
            ("counter", "value"),
            [
                ("nodes", report["kg"]["nodes"]),
                ("edges", report["kg"]["edges"]),
                ("quotes", report["kg"]["quotes"]),
                ("resolution_rate", report["kg"]["resolution_rate"]),
                *[
                    (f"relation:{relation}", total)
                    for relation, total in sorted(report["kg"]["by_relation"].items())
                ],
            ],
        ),
        "",
        "## Audits",
        "",
        *_md_table(
            ("audit", "value"),
            [
                ("dosage_chunks", report["audits"]["dosage_chunks"]),
                ("instruction_like_chunks", report["audits"]["instruction_like_chunks"]),
                ("registry_errors", report["audits"]["registry_errors"]),
                ("coverage_gaps", report["audits"]["coverage_gaps"]),
                ("kg_resolution.rate", report["audits"]["kg_resolution"]["rate"]),
                ("reembed.n", report["audits"]["reembed"]["n"]),
                ("reembed.min_cosine", report["audits"]["reembed"]["min_cosine"]),
                ("reembed.passed", report["audits"]["reembed"]["passed"]),
                (
                    "nli_budget_warnings",
                    len(report["audits"]["nli_budget_warnings"]),
                ),
            ],
        ),
        "",
        "## Honesty",
        "",
        f"- {report['honesty_level']}",
        "",
    ]
    markdown = "\n".join(lines)
    if out_path is not None:
        target = Path(out_path)
        if not target.is_absolute():
            target = repo_root() / target
        corpus_root = repo_root() / "docs" / "corpus"
        inside = target == corpus_root or target.resolve().is_relative_to(
            corpus_root.resolve()
        )
        if inside and report.get("honesty_level") == SYNTHETIC_HONESTY:
            raise ConfigError(
                "synthetic corpus reports must not be rendered under docs/corpus/",
                reason="invalid_value",
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(target, markdown.encode("utf-8"))
    return markdown
