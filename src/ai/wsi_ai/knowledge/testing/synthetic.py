"""Packaged synthetic corpus: tiny raw specs for normaliser tests (KB-03, D-42).

Every text starts with :data:`SYNTHETIC_TEXT_PREFIX`, so synthetic fixtures can
never be mistaken for medical guidance or quoted as evidence.  Raw specs live
under ``testing/corpus/raw_specs/<source_id>/`` — never under the corpus's
``knowledge/`` dir (RESEARCH Pitfall 17).  Licensed text must only ever live
under git-ignored ``data/``; this corpus is project-authored.

Grown in 11-14, 11-15 and 11-23 (builders, PDF/DOCX generators, failure
matrix); this plan ships only the directory pointer and the prefix.

stdlib only.
"""

from __future__ import annotations

from pathlib import Path

#: Package-data directory of the synthetic corpus specs.
SYNTHETIC_CORPUS_DIR = Path(__file__).parent / "corpus"

#: Required start of every synthetic text: never real guidance, never quotable.
SYNTHETIC_TEXT_PREFIX = "SYNTHETIC TEST TEXT — not medical guidance"
