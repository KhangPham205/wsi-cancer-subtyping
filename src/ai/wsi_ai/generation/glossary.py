"""Glossary ``gloss_v1`` wrapper over the Phase 11 file (D-24, D-25).

The file ``knowledge/glossary/nsclc_terms.en-vi.yaml`` (schema ``glossary/1.0``)
and its only model :class:`wsi_ai.knowledge.glossary.GlossaryFile` are owned by
Phase 11. This module wraps :func:`load_glossary_file` and converts the result
to the 13-01 :class:`~wsi_ai.generation.contracts.Glossary` type; it never
creates a second glossary or model. ``GLOSSARY_VERSION`` must equal the file's
version. The ``{{GLOSSARY_BLOCK}}`` holds sorted ``en → vi`` lines for VI
output and is empty for EN. Generation stays direct in the target language:
evidence and citations keep their source language (no EN pivot here).

stdlib plus pydantic-adjacent :mod:`wsi_ai.generation` and
:mod:`wsi_ai.knowledge` modules only; importing this module must not import
torch.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from wsi_ai.generation.contracts import Glossary, GlossaryTerm
from wsi_ai.knowledge.errors import RegistryError
from wsi_ai.knowledge.glossary import load_glossary_file

__all__ = [
    "GLOSSARY_RELATIVE_PATH",
    "GLOSSARY_VERSION",
    "MIN_TERMS",
    "GlossaryError",
    "glossary_block",
    "load_glossary",
]

#: The glossary version consumed by prompts (must equal the file version).
GLOSSARY_VERSION = "gloss_v1"

#: Minimum term count (D-24 regression guard against Phase 11 edits).
MIN_TERMS = 40

#: Location of the Phase 11 file under a knowledge dir.
GLOSSARY_RELATIVE_PATH = Path("glossary") / "nsclc_terms.en-vi.yaml"


class GlossaryError(ValueError):
    """The glossary file failed the generation-side guards (count/version)."""


def load_glossary(knowledge_dir: str | Path) -> Glossary:
    """Wrap the Phase 11 file loader and convert to the 13-01 type.

    Asserts ``GLOSSARY_VERSION`` equals the file version and that the file
    holds at least :data:`MIN_TERMS` terms (NFC, uniqueness and length are
    enforced by the Phase 11 loader). ``sha256`` covers the file bytes.
    """
    target = Path(knowledge_dir) / GLOSSARY_RELATIVE_PATH
    try:
        raw = target.read_bytes()
    except OSError as exc:
        raise GlossaryError(f"glossary file is not readable: {target}") from exc
    try:
        loaded = load_glossary_file(target)
    except RegistryError as exc:
        raise GlossaryError(f"glossary file is invalid: {exc}") from exc
    if loaded.glossary_version != GLOSSARY_VERSION:
        raise GlossaryError(
            f"glossary version {loaded.glossary_version!r} != {GLOSSARY_VERSION!r}"
        )
    if len(loaded.terms) < MIN_TERMS:
        raise GlossaryError(f"glossary holds {len(loaded.terms)} terms, need >= {MIN_TERMS}")
    terms = tuple(
        GlossaryTerm(
            id=term.id,
            en=term.en,
            vi=term.vi,
            en_variants=tuple(term.en_variants),
            vi_variants=tuple(term.vi_variants),
            kind=term.kind,
        )
        for term in loaded.terms
    )
    return Glossary(
        version=loaded.glossary_version,
        sha256=hashlib.sha256(raw).hexdigest(),
        terms=terms,
        review_status=loaded.review.status,
    )


def glossary_block(glossary: Glossary, language: str) -> str:
    """Sorted ``en → vi`` lines for VI output; empty for EN."""
    if language not in ("en", "vi"):
        raise GlossaryError(f"language must be 'en' or 'vi', got {language!r}")
    if language == "en":
        return ""
    lines = sorted((f"{term.en} → {term.vi}" for term in glossary.terms), key=str.casefold)
    return "\n".join(lines)
