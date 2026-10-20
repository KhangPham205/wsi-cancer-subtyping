"""Screened normalisation run: verify → parse → decide → screen → doc + exclusions (KB-03).

One source runs through all three screening layers available before indexing:

* **layer 1 (sections):** the curator ``sections`` / ``excluded_sections`` rules
  (:mod:`wsi_ai.knowledge.normalizers.sections`) decide every block;
* **layer 2 (blocks):** every decided block is screened with
  :func:`wsi_ai.knowledge.dosage.scan_dosage` then
  :func:`wsi_ai.knowledge.quarantine.scan_instruction_like`;
* **layer 3 (index):** the post-build re-scan audit (11-22), out of scope here.

:func:`normalize_source` verifies the pinned raw sha (first matching raw dir),
parses with the entry format's parser, decides every block, screens it, assembles
the :class:`~wsi_ai.knowledge.normalizers.model.NormalizedDoc` and writes
``doc.json`` + ``exclusions.json`` atomically.  A second run with an unchanged
``(source_sha256, normalizer_version, textnorm_version, rules_fingerprint)``
reuses the stored doc after verifying ``full_text_sha256`` and leaves both
files byte- and mtime-identical (D-21 reuse rule).

``exclusions.json`` (``exclusions/1.0``) never stores block text: only lengths,
hashes and ≤ 40-character match snippets (D-25).  Dropped texts live only in
the in-memory :attr:`NormalizeResult.excluded_texts`, the source of D-32's
``in_excluded_block`` hint when the KG compile runs in the same process.

Screening precedence: every block gets a section decision (usage tracking and
the heading tree stay complete), but when a section-excluded block *also* hits
a layer-2 screen, the block reason wins the record — a dose paragraph under an
excluded "Treatment" section is counted ``block:dosage_pattern``, not hidden
inside ``section:treatment_regimen``.  Defence in depth (D-24) demands the most
safety-relevant cause stay visible to curators.

stdlib plus the Phase 11 foundation only; parsers import bs4/lxml/pypdf lazily
inside their functions, so this module stays API-safe.  It never imports
:mod:`wsi_ai.knowledge.fetch` (the D-43 import boundary); raw verification
re-implements the read-only first-match-wins walk of ``fetch.verify_pins``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from wsi_ai.knowledge._fsio import atomic_write_bytes, ensure_within
from wsi_ai.knowledge.canonical import canonical_json_bytes, canonical_json_line, sha256_hex
from wsi_ai.knowledge.dosage import DOSAGE_RULES_VERSION, scan_dosage
from wsi_ai.knowledge.errors import (
    NormalizationError,
    RawIntegrityError,
    RegistryError,
    RegistryIssue,
    run_cli,
)
from wsi_ai.knowledge.normalizers import docx as docx_mod
from wsi_ai.knowledge.normalizers import glossary_json as glossary_mod
from wsi_ai.knowledge.normalizers import html as html_mod
from wsi_ai.knowledge.normalizers import jats as jats_mod
from wsi_ai.knowledge.normalizers import markdown as markdown_mod
from wsi_ai.knowledge.normalizers import pdf as pdf_mod
from wsi_ai.knowledge.normalizers.glossary_json import term_overrides
from wsi_ai.knowledge.normalizers.model import (
    NORMALIZER_VERSION,
    NormalizedDoc,
    assemble_doc,
    write_normalized_doc,
)
from wsi_ai.knowledge.normalizers.sections import PATH_JOINER, RuleUsage, decide, finish
from wsi_ai.knowledge.quarantine import QUARANTINE_RULES_VERSION, scan_instruction_like
from wsi_ai.knowledge.registry import EXCLUDE_REASONS, Registry, SourceEntry, synthetic_corpus_allowed
from wsi_ai.knowledge.settings import KnowledgeSettings, resolve_dir_flag
from wsi_ai.text.normalize import TEXTNORM_VERSION, clean_text

#: Schema tag stored on every exclusions file (D-25).
EXCLUSIONS_SCHEMA = "exclusions/1.0"

#: Parsers keyed by registry format (D-22).  Markdown is style-less and takes
#: only the raw bytes; every other parser takes ``(raw, entry)``.
PARSERS: dict[str, Any] = {
    "html": html_mod.parse_html,
    "jats_xml": jats_mod.parse_jats,
    "json_api": glossary_mod.parse_glossary_bundle,
    "pdf": pdf_mod.parse_pdf,
    "docx": docx_mod.parse_docx,
    "markdown": markdown_mod.parse_markdown,
}

_SECTION_KEYS = tuple(f"section:{reason}" for reason in EXCLUDE_REASONS)
_BLOCK_TYPE_KEYS = tuple(
    f"block_type:{name}" for name in ("figure", "image", "caption", "reference_list", "navigation")
)
_BLOCK_KEYS = (
    "block:dosage_pattern",
    "block:drug_list",
    "block:instruction_like",
    "block:empty_after_cleaning",
)

#: Every D-25 counter key; ``counts`` always contains each of these (zero when
#: nothing was dropped) plus any parser-specific ``block_type:<key>`` extras
#: (``fig``, ``back``, ``repeated_line``, ``page_number``), serialised sorted.
EXCLUSION_COUNTER_KEYS: tuple[str, ...] = tuple(sorted(_SECTION_KEYS + _BLOCK_TYPE_KEYS + _BLOCK_KEYS))


def rules_fingerprint(entry: SourceEntry) -> str:
    """The reuse key of *entry*'s screening rules (D-21).

    ``sha256`` of the canonical JSON of the entry's ``sections``,
    ``excluded_sections``, ``excluded_block_types``, ``unknown_heading_policy``,
    ``html``, ``heading_rules`` and ``api`` plus :data:`DOSAGE_RULES_VERSION`
    and :data:`QUARANTINE_RULES_VERSION`: any curator rule change or screening
    version bump re-normalises instead of reusing a stale doc.
    """
    payload = {
        "api": entry.api.model_dump(mode="json") if entry.api is not None else None,
        "dosage_rules_version": DOSAGE_RULES_VERSION,
        "excluded_block_types": list(entry.excluded_block_types),
        "excluded_sections": [rule.model_dump(mode="json") for rule in entry.excluded_sections],
        "heading_rules": (
            [rule.model_dump(mode="json") for rule in entry.heading_rules]
            if entry.heading_rules is not None
            else None
        ),
        "html": entry.html.model_dump(mode="json") if entry.html is not None else None,
        "quarantine_rules_version": QUARANTINE_RULES_VERSION,
        "sections": (
            [rule.model_dump(mode="json") for rule in entry.sections]
            if entry.sections is not None
            else None
        ),
        "unknown_heading_policy": entry.unknown_heading_policy,
    }
    return sha256_hex(canonical_json_bytes(payload))


@dataclass(frozen=True)
class NormalizeResult:
    """The outcome of :func:`normalize_source` (D-21..D-25).

    *excluded_texts* maps original block positions to dropped texts in memory
    only — it is never serialised, and it is empty for a reused doc.
    *unmatched_includes* holds ``sections/<index>`` details collected in
    dry-run mode instead of raising ``rule_unmatched``.
    *doc* is ``None`` only in dry-run mode when no non-heading row was kept
    (every block unknown, excluded or screened): the report (counts, heading
    tree, unmatched includes) still answers the curator, while the wet path
    keeps raising ``empty_document``.
    """

    doc: NormalizedDoc | None
    exclusions: dict[str, Any] = field(default_factory=dict)
    reused: bool = False
    warnings: tuple[str, ...] = ()
    heading_tree: tuple[dict[str, Any], ...] = ()
    excluded_texts: tuple[tuple[tuple[str, ...], str], ...] = ()
    unmatched_includes: tuple[str, ...] = ()


def write_exclusions(normalized_root: Path | str, exclusions: Mapping[str, Any]) -> Path:
    """Write one ``exclusions.json`` atomically; return its path.

    The payload is one canonical JSON line (sorted keys), written through a
    sibling temp file + ``os.replace``, so an interrupted run leaves the
    previous file or a complete new file, never a half-written one.
    """
    root = Path(normalized_root)
    version_dir = root / str(exclusions["source_id"]) / str(exclusions["source_version"])
    target = ensure_within(root, version_dir / "exclusions.json")
    atomic_write_bytes(target, canonical_json_line(dict(exclusions)))
    return target


def _locate_raw(raw_dirs: Sequence[Path | str], source_id: str, pin: Any) -> Path | None:
    """The first ``<root>/<source_id>/<source_version>/<raw_file>`` that exists."""
    for root in raw_dirs:
        base = Path(root)
        candidate = ensure_within(base, base / source_id / pin.source_version / pin.raw_file)
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _try_reuse(
    normalized_root: Path,
    source_id: str,
    source_version: str,
    source_sha256: str,
    fingerprint: str,
) -> NormalizeResult | None:
    """The stored doc when the reuse key matches, else ``None`` (re-normalise).

    Reuse needs ``(source_sha256, normalizer_version, textnorm_version,
    rules_fingerprint)`` to match *and* ``full_text_sha256`` to verify; any
    corrupt or mismatched file re-normalises instead of failing.
    """
    version_dir = normalized_root / source_id / source_version
    doc_path = version_dir / "doc.json"
    exclusions_path = version_dir / "exclusions.json"
    if not doc_path.is_file() or not exclusions_path.is_file():
        return None
    try:
        doc = NormalizedDoc.model_validate(json.loads(doc_path.read_bytes().decode("utf-8")))
    except (ValueError, UnicodeDecodeError):
        return None
    if doc.full_text_sha256 != sha256_hex(doc.full_text.encode("utf-8")):
        return None
    if (
        doc.source_sha256 != source_sha256
        or doc.normalizer_version != NORMALIZER_VERSION
        or doc.textnorm_version != TEXTNORM_VERSION
        or doc.rules_fingerprint != fingerprint
    ):
        return None
    try:
        exclusions = json.loads(exclusions_path.read_bytes().decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(exclusions, dict):
        return None
    if (
        exclusions.get("source_sha256") != source_sha256
        or exclusions.get("normalizer_version") != NORMALIZER_VERSION
        or exclusions.get("rules_fingerprint") != fingerprint
    ):
        return None
    return NormalizeResult(doc=doc, exclusions=exclusions, reused=True)


def normalize_source(
    registry: Registry,
    source_id: str,
    *,
    raw_dirs: Sequence[Path | str],
    normalized_dir: Path | str,
    dry_run: bool = False,
) -> NormalizeResult:
    """Verify, parse, decide, screen and store one source (D-21..D-25).

    The pinned raw sha is verified first (first matching raw dir wins;
    :class:`RawIntegrityError` ``raw_missing`` / ``raw_sha_mismatch`` with the
    source in the detail).  In dry-run mode unknown headings are collected
    instead of raising and nothing is written.
    """
    entry = registry.get(source_id)
    if entry is None:
        raise RegistryError([RegistryIssue("lock_invalid", None, f"/pins/{source_id}")])
    pin = registry.pin(source_id)
    if pin is None:
        raise RawIntegrityError(
            f"pinned raw for {source_id} is missing", reason="raw_missing", detail=source_id
        )
    if entry.source_version is None or entry.title is None or entry.language is None:
        raise RegistryError([RegistryIssue("field_missing", source_id, "/sources/content")])
    target = _locate_raw(raw_dirs, source_id, pin)
    if target is None:
        raise RawIntegrityError(
            f"pinned raw for {source_id} is missing", reason="raw_missing", detail=source_id
        )
    with open(target, "rb") as handle:
        raw = handle.read()
    if sha256_hex(raw) != pin.sha256:
        raise RawIntegrityError(
            f"pinned raw for {source_id} changed", reason="raw_sha_mismatch", detail=source_id
        )
    source_sha256 = pin.sha256
    fingerprint = rules_fingerprint(entry)
    norm_root = Path(normalized_dir)

    if not dry_run:
        reused = _try_reuse(norm_root, source_id, pin.source_version, source_sha256, fingerprint)
        if reused is not None:
            return reused

    result = _normalize_bytes(
        entry,
        raw,
        source_id=source_id,
        source_version=pin.source_version,
        source_sha256=source_sha256,
        fingerprint=fingerprint,
        dry_run=dry_run,
    )
    if dry_run:
        return result
    assert result.doc is not None  # wet path raises empty_document, never None
    write_normalized_doc(norm_root, result.doc, result.exclusions)
    return result


def _normalize_bytes(
    entry: SourceEntry,
    raw: bytes,
    *,
    source_id: str,
    source_version: str,
    source_sha256: str,
    fingerprint: str,
    dry_run: bool,
) -> NormalizeResult:
    """Parse, decide, screen and assemble one source from in-memory *raw* (no I/O).

    The shared core of :func:`normalize_source` and :func:`normalize_raw_bytes`:
    unknown headings are collected instead of raising only in dry-run mode, and
    nothing is read or written here (no raw lookup, no reuse, no store).
    """
    parser = PARSERS.get(entry.format or "")
    if parser is None:
        raise NormalizationError(
            f"unsupported format for {source_id}", reason="unsupported_format", detail=source_id
        )
    if entry.format == "markdown":
        parsed = parser(raw)
    else:
        parsed = parser(raw, entry)

    counts: dict[str, int] = {key: 0 for key in EXCLUSION_COUNTER_KEYS}
    for key, amount in parsed.dropped.items():
        counts[f"block_type:{key}"] = counts.get(f"block_type:{key}", 0) + int(amount)
    overrides = term_overrides(entry) if entry.format == "json_api" else {}

    usage = RuleUsage()
    items: list[dict[str, Any]] = []
    excluded: list[tuple[tuple[str, ...], str]] = []
    kept: list[tuple[Any, str, tuple[str, ...]]] = []
    tree: dict[tuple[str, ...], dict[str, Any]] = {}
    unknown_headings: list[str] = []

    def mark(path: tuple[str, ...], decision: str) -> None:
        node = tree.get(path)
        if node is None:
            tree[path] = {"section_path": list(path), "decision": decision}
        elif decision == "unknown":
            node["decision"] = "unknown"

    def drop(
        position: int,
        path: tuple[str, ...],
        block_type: str,
        reason: str,
        matched: str,
        text: str,
    ) -> None:
        counts[reason] = counts.get(reason, 0) + 1
        items.append(
            {
                "section_path": list(path),
                "block_type": block_type,
                "reason": reason,
                "matched": matched[:40],
                "chars": len(text),
                "text_sha256": sha256_hex(text.encode("utf-8")),
                "_pos": position,
            }
        )
        excluded.append((path, text))

    for position, block in enumerate(parsed.blocks):
        path = tuple(block.section_path)
        try:
            decision = decide(entry, list(path))
        except NormalizationError as exc:
            if exc.reason == "unknown_heading" and dry_run:
                joined = PATH_JOINER.join(clean_text(part) for part in path)
                if joined not in unknown_headings:
                    unknown_headings.append(joined)
                mark(path, "unknown")
                continue
            raise
        usage.record(decision)
        if decision.kind == "exclude":
            mark(path, "exclude")
            section_reason = f"section:{decision.reason}"
        else:
            mark(path, "include")
            section_reason = ""
        if block.block_type == "term" and overrides:
            term_key = clean_text(path[1]) if len(path) > 1 else clean_text(block.text)
            override = overrides.get(term_key)
            if override is None:
                if dry_run:
                    joined = PATH_JOINER.join(clean_text(part) for part in path)
                    if joined not in unknown_headings:
                        unknown_headings.append(joined)
                    mark(path, "unknown")
                    continue
                raise NormalizationError(
                    "unknown term", reason="unknown_heading", detail=PATH_JOINER.join(path)
                )
            topic, labels = override
        else:
            topic = decision.topic or "overview"
            labels = tuple(decision.applicable_labels or ())
        text = clean_text(block.text)
        if not text:
            drop(position, path, block.block_type, "block:empty_after_cleaning", "", "")
            continue
        hit = scan_dosage(text)
        if hit is not None:
            drop(position, path, block.block_type, f"block:{hit.kind}", hit.matched, text)
            continue
        quarantined = scan_instruction_like(text)
        if quarantined is not None:
            drop(position, path, block.block_type, "block:instruction_like", quarantined, text)
            continue
        if section_reason:
            drop(position, path, block.block_type, section_reason, "", text)
            continue
        kept.append((block, topic, labels))

    if dry_run:
        warnings = tuple(
            f"excluded_sections/{index} matched no block"
            for index in range(len(entry.excluded_sections))
            if index not in usage.used_excludes
        )
        unmatched = tuple(
            f"sections/{index} matched no block"
            for index in range(len(entry.sections or ()))
            if index not in usage.used_includes
        )
    else:
        warnings = tuple(finish(entry, usage))
        unmatched = ()

    profile = entry.html.profile if entry.html is not None else None
    try:
        doc = assemble_doc(
            source_id=source_id,
            source_version=source_version,
            source_sha256=source_sha256,
            format=str(entry.format),
            profile=profile,
            rules_fingerprint=fingerprint,
            language=str(entry.language),
            title=str(entry.title),
            kept=kept,
            stats=dict(parsed.stats),
        )
    except NormalizationError as exc:
        # Dry-run exists to show the curator what the rules do: when nothing
        # was kept (every block unknown, excluded or screened) there is no doc
        # to assemble, but the counts/heading tree below still answer.  The
        # wet path keeps raising so an empty corpus can never be written.
        if not dry_run or exc.reason != "empty_document":
            raise
        doc = None
    ordered = sorted(items, key=lambda item: item["_pos"])
    exclusions: dict[str, Any] = {
        "schema_version": EXCLUSIONS_SCHEMA,
        "source_id": source_id,
        "source_version": source_version,
        "source_sha256": source_sha256,
        "normalizer_version": NORMALIZER_VERSION,
        "rules_fingerprint": fingerprint,
        "counts": dict(counts),
        "items": [{k: v for k, v in item.items() if k != "_pos"} for item in ordered],
    }
    heading_tree = tuple(tree[key] for key in tree)
    result = NormalizeResult(
        doc=doc,
        exclusions=exclusions,
        reused=False,
        warnings=warnings,
        heading_tree=heading_tree,
        excluded_texts=tuple(excluded),
        unmatched_includes=unmatched,
    )
    return result


def normalize_raw_bytes(
    entry: SourceEntry, raw: bytes, *, source_sha256: str
) -> NormalizeResult:
    """Normalise in-memory *raw* without touching disk (the ``diff`` primitive).

    The dry-run path of :func:`normalize_source` on the given bytes, labelled
    with *source_sha256*: unknown headings and unmatched includes are collected,
    never raised, and nothing is read, reused, verified or written.
    """
    if entry.source_version is None:
        raise RegistryError(
            [RegistryIssue("field_missing", entry.source_id, "/sources/source_version")]
        )
    return _normalize_bytes(
        entry,
        raw,
        source_id=entry.source_id,
        source_version=entry.source_version,
        source_sha256=source_sha256,
        fingerprint=rules_fingerprint(entry),
        dry_run=True,
    )


def normalize_all_active(
    registry: Registry,
    *,
    raw_dirs: Sequence[Path | str],
    normalized_dir: Path | str,
    dry_run: bool = False,
) -> list[NormalizeResult]:
    """Normalise every active source in ``source_id`` order (D-21..D-25).

    Stops at the first integrity failure with the source named in the error
    detail, so a failing pin or heading names its source instead of failing
    silently mid-corpus.
    """
    results: list[NormalizeResult] = []
    for entry in sorted(registry.active(), key=lambda item: item.source_id):
        try:
            results.append(
                normalize_source(
                    registry,
                    entry.source_id,
                    raw_dirs=raw_dirs,
                    normalized_dir=normalized_dir,
                    dry_run=dry_run,
                )
            )
        except (RawIntegrityError, NormalizationError) as exc:
            detail = exc.detail or ""
            if entry.source_id not in detail:
                detail = f"{entry.source_id}:{detail}" if detail else entry.source_id
                raise type(exc)(str(exc), reason=exc.reason, detail=detail) from exc
            raise
    return results


def _source_row(source_id: str, result: NormalizeResult) -> dict[str, Any]:
    """One CLI ``sources[]`` row: counts plus the dry-run heading tree."""
    return {
        "source_id": source_id,
        "counts": dict(result.exclusions.get("counts", {})),
        "unknown_headings": sorted(
            PATH_JOINER.join(node["section_path"])
            for node in result.heading_tree
            if node["decision"] == "unknown"
        ),
        "unmatched_includes": list(result.unmatched_includes),
        "heading_tree": list(result.heading_tree),
        "reused": result.reused,
        "warnings": list(result.warnings),
    }


def add_normalize_flags(parser: argparse.ArgumentParser) -> argparse.ArgumentParser:
    """Attach the ``normalize`` flags to *parser* (shared by both entry points)."""
    single = parser.add_mutually_exclusive_group(required=True)
    single.add_argument("--source-id", default=None, help="registry source_id to normalise")
    single.add_argument(
        "--all-active",
        action="store_true",
        help="normalise every active source in source_id order",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="parse and decide without writing; print counts and the heading tree",
    )
    parser.add_argument(
        "--knowledge-dir",
        default=None,
        help="knowledge directory; relative resolves against the repo root, never the CWD (D-05)",
    )
    parser.add_argument(
        "--raw-dir",
        action="append",
        default=None,
        help="raw root to read (repeatable, first match wins; default knowledge_data_dir/raw)",
    )
    parser.add_argument(
        "--normalized-dir",
        default=None,
        help="normalised root to write (default knowledge_data_dir/normalized)",
    )
    return parser


def build_parser() -> argparse.ArgumentParser:
    """The ``normalize`` parser: one pinned source per run (D-25, D-06)."""
    return add_normalize_flags(
        argparse.ArgumentParser(
            prog="python -m wsi_ai.knowledge.cli normalize",
            description=__doc__,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
    )


def normalize_from_namespace(args: argparse.Namespace) -> dict[str, Any]:
    """Run the normalize command from parsed flags; return the payload mapping."""
    from wsi_ai.knowledge import registry as registry_mod

    settings = KnowledgeSettings.from_env()
    if args.knowledge_dir is not None:
        knowledge_dir = resolve_dir_flag(args.knowledge_dir)
    else:
        knowledge_dir = settings.knowledge_dir
    if args.raw_dir:
        raw_dirs = [resolve_dir_flag(value) for value in args.raw_dir]
    else:
        raw_dirs = [settings.knowledge_data_dir / "raw"]
    if args.normalized_dir is not None:
        normalized_dir = resolve_dir_flag(args.normalized_dir)
    else:
        normalized_dir = settings.knowledge_data_dir / "normalized"
    loaded = registry_mod.load_registry(
        knowledge_dir, allow_fixtures=synthetic_corpus_allowed(settings.environ)
    )
    if bool(args.all_active):
        ids = [entry.source_id for entry in sorted(loaded.active(), key=lambda e: e.source_id)]
        results = normalize_all_active(
            loaded, raw_dirs=raw_dirs, normalized_dir=normalized_dir, dry_run=bool(args.dry_run)
        )
        rows = [_source_row(source_id, result) for source_id, result in zip(ids, results)]
    else:
        result = normalize_source(
            loaded,
            args.source_id,
            raw_dirs=raw_dirs,
            normalized_dir=normalized_dir,
            dry_run=bool(args.dry_run),
        )
        rows = [_source_row(args.source_id, result)]
    return {
        "paths": {
            "knowledge_dir": knowledge_dir,
            "normalized_dir": normalized_dir,
            "raw_dir": raw_dirs[0],
        },
        "raw_dirs": [str(path) for path in raw_dirs],
        "sources": rows,
    }


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point: normalise one pinned source through ``errors.run_cli``.

    The registry loads with ``allow_fixtures = synthetic_corpus_allowed`` (the
    only switch, D-13): without ``WSI_ALLOW_SYNTHETIC_CORPUS=1`` a fixture tree
    exits 2 with ``registry_invalid`` (``fixture_in_production``).
    """

    def body() -> dict[str, Any]:
        return normalize_from_namespace(build_parser().parse_args(argv))

    return run_cli("normalize", body)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
