"""Canonical ``evidence.json`` bytes plus the only reader and writer (D-34, R-50).

This module is the **only** code that reads or writes ``evidence.json``.  It
is stdlib only, imports nothing from :mod:`wsi_ai.retrieval`, and is
importable by Phase 13 (which may not import ``wsi_ai.retrieval``) and by
Phase 14.

Packs are stored in canonical array order — by ``input.intent`` (``summary``,
``next_steps``, ``follow_up``), which is also the order Phase 13 requests
them in.  :func:`evidence_json_bytes` rejects a duplicate intent, a pack
whose ``content_sha256`` does not recompute, and a pack whose inner arrays
break their D-33 order (``items`` by contiguous E-key, ``dropped`` by stage
then chunk id).  :func:`write_evidence_json` writes those exact bytes
atomically (sibling temp file plus ``os.replace``) and returns the sha256 of
exactly those bytes; :func:`read_evidence_json` checks the file sha (when an
expected value is given), the canonical order and every pack's content hash.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


#: The canonical ``evidence.json`` array order (D-34).
INTENT_ORDER: tuple[str, ...] = ("summary", "next_steps", "follow_up")

#: The D-33 dropped-stage order enforced on every pack's ``dropped`` array.
STAGE_ORDER: tuple[str, ...] = ("floor", "provenance", "dedup", "budget")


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


def sha256_hex(data: bytes) -> str:
    """Lowercase hex sha256 of *data* (stdlib; mirrors the retrieval helper)."""
    return hashlib.sha256(data).hexdigest()


def pack_content_sha256(pack: Mapping[str, Any]) -> str:
    """The content hash of one pack mapping (D-33, D-34).

    Computed over the pack without ``timings_ms`` and ``content_sha256``, so
    two packs that differ only in timings hash identically.
    """
    data = dict(pack)
    data.pop("timings_ms", None)
    data.pop("content_sha256", None)
    return sha256_hex(canonical_json_bytes(data))


def _check_inner_order(pack: Mapping[str, Any]) -> None:
    """Reject a pack whose inner arrays break their D-33 order (D-34)."""
    items = pack.get("items")
    if not isinstance(items, list):
        raise ValueError("a pack needs an items array.")
    expected = [f"E{position}" for position in range(1, len(items) + 1)]
    actual = [item.get("key") if isinstance(item, Mapping) else None for item in items]
    if actual != expected:
        raise ValueError("pack items are not in contiguous E-key order.")
    dropped = pack.get("dropped")
    if not isinstance(dropped, list):
        raise ValueError("a pack needs a dropped array.")
    order = {stage: position for position, stage in enumerate(STAGE_ORDER)}
    keys = []
    for drop in dropped:
        if not isinstance(drop, Mapping):
            raise ValueError("a pack dropped entry is not a mapping.")
        stage = drop.get("stage")
        chunk_id = drop.get("chunk_id")
        if stage not in order or not isinstance(chunk_id, str):
            raise ValueError("a pack dropped entry breaks the stage order.")
        keys.append((order[stage], chunk_id))
    if keys != sorted(keys):
        raise ValueError("pack dropped is not sorted by stage then chunk_id.")


def evidence_json_bytes(packs: Sequence[Mapping[str, Any]]) -> bytes:
    """The exact ``evidence.json`` file bytes for *packs* (D-34).

    The packs are stored in canonical intent order (``summary``,
    ``next_steps``, ``follow_up``).  Raises :exc:`ValueError` on a duplicate
    intent, on a pack whose ``content_sha256`` does not recompute through
    :func:`pack_content_sha256`, on a pack whose inner arrays break their
    D-33 order, and on a pack with an unknown intent.
    """
    ordered = sorted(
        packs,
        key=lambda pack: INTENT_ORDER.index(_pack_intent(pack)),
    )
    intents = [_pack_intent(pack) for pack in ordered]
    if len(set(intents)) != len(intents):
        raise ValueError("evidence.json holds at most one pack per intent.")
    for pack in ordered:
        if pack.get("content_sha256") != pack_content_sha256(pack):
            raise ValueError("a pack content_sha256 does not match its content.")
        _check_inner_order(pack)
    return canonical_json_bytes(list(ordered))


def _pack_intent(pack: Mapping[str, Any]) -> str:
    input_section = pack.get("input")
    intent = input_section.get("intent") if isinstance(input_section, Mapping) else None
    if intent not in INTENT_ORDER:
        raise ValueError(f"a pack carries an unknown intent {intent!r}.")
    return str(intent)


def write_evidence_json(path: str | os.PathLike[str], packs: Sequence[Mapping[str, Any]]) -> str:
    """Write *packs* to *path* atomically and return the file sha256 (D-34).

    The bytes are exactly :func:`evidence_json_bytes` (so the returned sha
    equals ``sha256(evidence_json_bytes(packs))``); the write goes through a
    sibling temp file plus ``os.replace``, leaving any previous file
    untouched on failure.
    """
    data = evidence_json_bytes(packs)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.tmp-{os.getpid()}-{secrets.token_hex(4)}")
    try:
        with open(tmp, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise
    try:
        fd = os.open(target.parent, os.O_RDONLY)
    except OSError:
        return sha256_hex(data)
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)
    return sha256_hex(data)


def read_evidence_json(
    path: str | os.PathLike[str], *, expected_sha256: str | None = None
) -> list[dict[str, Any]]:
    """Read and verify the ``evidence.json`` file at *path* (D-34).

    Checks the file sha256 when *expected_sha256* is given, the canonical
    array order, and every pack's ``content_sha256``; returns the packs in
    file order.  Raises :exc:`ValueError` on any violation.
    """
    raw = Path(path).read_bytes()
    if expected_sha256 is not None and sha256_hex(raw) != expected_sha256:
        raise ValueError("the evidence.json sha256 does not match the expected value.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("evidence.json is not valid JSON.") from None
    if not isinstance(data, list) or not data:
        raise ValueError("evidence.json must hold a non-empty pack array.")
    intents = [_pack_intent(pack) if isinstance(pack, Mapping) else None for pack in data]
    if any(intent not in INTENT_ORDER for intent in intents):
        raise ValueError("evidence.json holds a pack with an unknown intent.")
    ordered = sorted(range(len(data)), key=lambda pos: INTENT_ORDER.index(str(intents[pos])))
    if ordered != list(range(len(data))):
        raise ValueError("evidence.json packs are not in canonical intent order.")
    for pack in data:
        if not isinstance(pack, Mapping):
            raise ValueError("evidence.json holds a non-mapping pack.")
        if pack.get("content_sha256") != pack_content_sha256(pack):
            raise ValueError("a pack content_sha256 does not match its content.")
        _check_inner_order(pack)
    return [dict(pack) for pack in data if isinstance(pack, Mapping)]
