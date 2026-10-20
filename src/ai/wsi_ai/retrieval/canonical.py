"""Canonical bytes, rounding and identity formats for retrieval (D-09, D-34).

Re-exports :func:`wsi_ai.evidence_io.canonical_json_bytes` (the D-09 byte
encoding) with the rounding helpers every hash input applies first: cosine
and fused scores round to 6 dp, confidence to 4 dp.  Hashes are bare 64-hex
sha256.

No new ID prefix: the ``idx_``/``vec_``/``chk_``/``doc_``/``kg_`` prefixes
come from Phase 11 (R-17).
"""

from __future__ import annotations

import hashlib

from wsi_ai.evidence_io import canonical_json_bytes

__all__ = [
    "canonical_json_bytes",
    "sha256_hex",
    "round_score_6dp",
    "round_confidence_4dp",
    "embedding_model_id",
    "retrieval_signature",
]


def sha256_hex(data: bytes) -> str:
    """Lowercase hex sha256 of *data*."""
    return hashlib.sha256(data).hexdigest()


def round_score_6dp(value: float) -> float:
    """Round a cosine or fused score to 6 dp before serialisation (D-09)."""
    return round(float(value), 6)


def round_confidence_4dp(value: float) -> float:
    """Round a confidence value to 4 dp before serialisation (D-09)."""
    return round(float(value), 4)


def embedding_model_id(provider: str, model: str, digest: str) -> str:
    """``{provider}:{model}@sha256:{digest}`` (D-09)."""
    return f"{provider}:{model}@sha256:{digest}"


def retrieval_signature(
    qf_version: str, retriever_version: str, templates_sha256: str, config_sha256: str
) -> str:
    """``{qf}|{retriever}|tpl:{12}|cfg:{12}`` (D-09).

    Phase 13 folds this into ``ins_``/``ans_`` so cached insights never
    survive a retriever change.
    """
    return (
        f"{qf_version}|{retriever_version}"
        f"|tpl:{templates_sha256[:12]}|cfg:{config_sha256[:12]}"
    )
