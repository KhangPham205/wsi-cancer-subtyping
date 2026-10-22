"""Answer-cache seam: exact-identity protocol plus the memory implementation (D-52).

A cached answer is reused only when the stored identity JSON equals the
request components exactly — any versioned-input change (rules, retriever,
prompts, model, options, synthetic flag, question) is a mismatch, logged
as ``cache_identity_mismatch``, and served as a miss.  ``put`` carries the
canonical evidence sha (``sha256(evidence_json_bytes(packs))``, D-15): a
persistent cache must write an ``evidence.json`` whose bytes hash to
exactly this value and refuse otherwise.  Phase 14 owns that file-backed
cache over ``assistant_store`` and ``data/processed/<slide_id>/insights/``;
Phase 13 writes no answer files, and this module performs no file I/O.

Only stdlib plus pydantic-adjacent :mod:`wsi_ai.generation` modules;
importing this module must not import torch.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.generation.answer_contract import AnswerContract
from wsi_ai.generation.identity import IdentityComponents

__all__ = [
    "AnswerCache",
    "MemoryAnswerCache",
]

_LOGGER = logging.getLogger(__name__)


@runtime_checkable
class AnswerCache(Protocol):
    """Exact-equality answer cache (D-52)."""

    def get(self, answer_id: str, components: IdentityComponents) -> AnswerContract | None:
        """The cached answer, or None on id miss or component mismatch."""
        ...  # pragma: no cover

    def put(
        self,
        answer_id: str,
        components: IdentityComponents,
        answer: AnswerContract,
        evidence_packs: Sequence[Mapping[str, Any]],
        *,
        evidence_sha256: str,
    ) -> None:
        """Store *answer* under *answer_id* with its identity and evidence sha."""
        ...  # pragma: no cover


@dataclass
class _Row:
    components_bytes: bytes
    answer: AnswerContract
    evidence_packs: tuple[dict[str, Any], ...]
    evidence_sha256: str


class MemoryAnswerCache:
    """Process-local :class:`AnswerCache` for tests (D-52).

    Persistence stays a Phase 14 owner: this implementation keeps rows in
    memory only, keyed by answer id with the canonical identity bytes beside
    each answer.
    """

    def __init__(self) -> None:
        self._rows: dict[str, _Row] = {}

    def __len__(self) -> int:
        return len(self._rows)

    def get(self, answer_id: str, components: IdentityComponents) -> AnswerContract | None:
        """Hit only on exact component equality; mismatches log and miss (D-52)."""
        row = self._rows.get(answer_id)
        if row is None:
            return None
        if row.components_bytes != canonical_json_bytes(components.to_dict()):
            _LOGGER.info("cache_identity_mismatch answer_id=%s", answer_id)
            return None
        return row.answer

    def put(
        self,
        answer_id: str,
        components: IdentityComponents,
        answer: AnswerContract,
        evidence_packs: Sequence[Mapping[str, Any]],
        *,
        evidence_sha256: str,
    ) -> None:
        """Store *answer* with the canonical identity bytes and evidence sha."""
        if not isinstance(evidence_sha256, str) or not evidence_sha256:
            raise ValueError("evidence_sha256 must be a non-empty hex string.")
        self._rows[answer_id] = _Row(
            components_bytes=canonical_json_bytes(components.to_dict()),
            answer=answer,
            evidence_packs=tuple(dict(pack) for pack in evidence_packs),
            evidence_sha256=evidence_sha256,
        )
