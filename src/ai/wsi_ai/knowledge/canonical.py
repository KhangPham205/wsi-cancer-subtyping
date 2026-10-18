"""Canonical JSON bytes for every Phase 11 hash and file (D-36, KB-05).

stdlib only; API-safe.

Equality of hashed data is defined on these bytes: keys sorted, no whitespace,
non-ASCII written as UTF-8 (never ``\\uXXXX``), NaN and infinity refused.  The
bytes are not Unicode-normalised here; callers that hash text apply NFC first
(:func:`wsi_ai.knowledge.ids.compute_chunk_id`).

Unlike Phase 6 ``wsi_ai.datasets.cohort_io.canonical_json_bytes``,
:func:`canonical_json_bytes` has NO trailing newline: hash inputs never carry
one.  Files and JSONL lines use :func:`canonical_json_line`.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json_bytes(obj: Any) -> bytes:
    """``json.dumps(ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)`` in UTF-8.

    No trailing newline.  NaN and infinity raise ``ValueError``: they have no canonical JSON form.
    """
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return text.encode("utf-8")


def canonical_json_line(obj: Any) -> bytes:
    """:func:`canonical_json_bytes` plus exactly one ``b"\\n"`` (one JSONL line or a whole file)."""
    return canonical_json_bytes(obj) + b"\n"


def sha256_hex(data: bytes) -> str:
    """Lowercase hex sha256 of *data*."""
    return hashlib.sha256(data).hexdigest()
