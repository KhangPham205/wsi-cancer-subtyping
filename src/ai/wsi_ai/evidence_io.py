"""Canonical ``evidence.json`` bytes, owned by Phase 12 (D-34, R-50).

This module is the **only** code that reads or writes ``evidence.json``.  It
is stdlib only, imports nothing from :mod:`wsi_ai.retrieval`, and is
importable by Phase 13 (which may not import ``wsi_ai.retrieval``) and by
Phase 14.

This plan ships the canonical part only (``canonical_json_bytes`` in the
D-09 encoding); the reader and writer come with the pack work.
"""

from __future__ import annotations

import json
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    """The D-09 byte encoding: sorted keys, no whitespace, UTF-8, no ``\\\\uXXXX``.

    No trailing newline.  NaN and infinity raise ``ValueError``: they have no
    canonical JSON form.  Byte-identical to Phase 11's
    :func:`wsi_ai.knowledge.canonical.canonical_json_bytes` by construction
    (same ``json.dumps`` arguments); this module duplicates the call instead
    of importing it so it stays stdlib-only.
    """
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8")
