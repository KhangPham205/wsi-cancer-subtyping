"""Id patterns and content-addressed chunk/doc ids (D-27, R-17).

stdlib plus :mod:`wsi_ai.text.normalize`; API-safe.  Every id is
``<prefix>_`` + the first 16 lowercase hex digits of a sha256.

Joining uses the ASCII unit separator ``\\x1f`` between fields and the record
separator ``\\x1e`` between section-path parts, so ``["A/B"]`` and ``["A", "B"]``
never hash the same (D-03 item 6).  Text is NFC-normalised before hashing: the
NFC and NFD forms of one text get one chunk id.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence

from wsi_ai.text.normalize import nfc

#: ``chunks.jsonl`` chunk id (:func:`compute_chunk_id`).
CHUNK_ID_PATTERN = re.compile(r"^chk_[0-9a-f]{16}$")
#: Normalised document id (:func:`compute_doc_id`).
DOC_ID_PATTERN = re.compile(r"^doc_[0-9a-f]{16}$")
#: Embedding-vectors identity.
VECTORS_ID_PATTERN = re.compile(r"^vec_[0-9a-f]{16}$")
#: RAG index identity (the ``idx_<16hex>/`` directory name).
INDEX_ID_PATTERN = re.compile(r"^idx_[0-9a-f]{16}$")
#: Knowledge-graph version.
KG_VERSION_PATTERN = re.compile(r"^kg_[0-9a-f]{16}$")

#: A source sha256 as recorded in the registry pin: 64 lowercase hex digits.
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")

_FIELD_SEP = "\x1f"
_PATH_SEP = "\x1e"


def _short_sha(prefix: str, payload: str) -> str:
    return prefix + "_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def compute_chunk_id(source_id: str, section_path: Sequence[str], text: str, dup_index: int = 1) -> str:
    """``chk_`` + sha256(source_id ␟ "␞".join(section_path) ␟ nfc(text) [␟ "#dup_index"])[:16].

    *dup_index* counts identical ``(section_path, text)`` pairs within one source; the suffix is
    added only for ``dup_index > 1``, so the first occurrence has the plain form.
    """
    if dup_index < 1:
        raise ValueError(f"dup_index must be >= 1, got {dup_index}")
    parts = [source_id, _PATH_SEP.join(section_path), nfc(text)]
    if dup_index > 1:
        parts.append(f"#{dup_index}")
    return _short_sha("chk", _FIELD_SEP.join(parts))


def compute_doc_id(source_id: str, source_sha256: str) -> str:
    """``doc_`` + sha256(source_id + source_sha256)[:16] (CORPUS §6.2).

    The sha must be 64 lowercase hex digits; its fixed length makes the concatenation unambiguous.
    """
    if not _SHA256_HEX.fullmatch(source_sha256):  # fullmatch: ``$`` alone accepts a trailing "\n"
        raise ValueError("source_sha256 must be 64 lowercase hex digits")
    return _short_sha("doc", source_id + source_sha256)
