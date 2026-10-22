"""Digest-pinned LLM spec table (D-06).

``LLM_SPECS`` is a code-reviewed pin, never an env value: a weakened pin would
admit the wrong model (T-13-02).  A fallback entry is added only if the Phase 4
ADR chose it, with the digest measured then (R-15).

stdlib only; importing this module must not import torch.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LLMSpec:
    """One approved model build."""

    tag: str
    digest: str
    model_blob_sha256: str
    size_bytes: int
    licence: str
    min_ollama_version: str
    native_context: int


#: v1 pin: qwen2.5:7b-instruct-q4_K_M (GENERATION §2.1, code-reviewed digests).
#: The ``min_ollama_version`` floor (0.5.0) is kept as pinned even though the
#: SPK-01 measured server in ``experiments/benchmarks/llm_runtime.json``
#: reports 0.32.4 (Pitfall P-1): the check is never silently lowered.  The
#: reconciled floor plus the measured version are recorded in 13-01-SUMMARY.md
#: for the ADR-46 note in 13-08.
LLM_SPECS: dict[str, LLMSpec] = {
    "qwen2.5:7b-instruct-q4_K_M": LLMSpec(
        tag="qwen2.5:7b-instruct-q4_K_M",
        digest="845dbda0ea48ed749caafd9e6037047aa19acfcfd82e704d7ca97d631a0b697e",
        model_blob_sha256="2bada8a7450677000f678be90653b85d364de7db25eb5ea54136ada5f3933730",
        size_bytes=4683073952,
        licence="Apache-2.0",
        min_ollama_version="0.5.0",
        native_context=32768,
    ),
}


def normalise_digest(digest: str | None) -> str | None:
    """Strip an optional ``sha256:`` prefix and lowercase; ``None`` stays ``None``."""
    if digest is None:
        return None
    text = str(digest).strip().lower()
    if text.startswith("sha256:"):
        text = text[len("sha256:") :]
    return text


def digest_matches(installed: str | None, pinned: str) -> bool:
    """True when the installed digest equals the pin after normalisation."""
    if installed is None:
        return False
    return normalise_digest(installed) == normalise_digest(pinned)
