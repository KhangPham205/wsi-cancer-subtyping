"""Format normalisers: each parser emits :class:`RawBlock` rows (KB-03).

``run.py`` (11-16) orchestrates: parse → :mod:`sections` decide → dosage and
quarantine screening → :func:`model.assemble_doc` → atomic write.  Heavy
third-party parsers (bs4, lxml, pypdf) are imported lazily inside the parser
functions only, never at module top level, so the API process never pays for
them (D-01).
"""

from __future__ import annotations
