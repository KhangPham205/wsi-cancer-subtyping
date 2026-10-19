"""Strict retrieval settings and the frozen retriever config (D-06, D-07).

Library settings are strict: an unknown ``WSI_RAG_*`` key is a
:exc:`~wsi_ai.retrieval.errors.ConfigError`.  Every ``WSI_*`` directory value
is ``expanduser()``-ed and must then be absolute; a relative value raises
Phase 5's :class:`~wsi_ai.runtime.paths.PathConfigError` and no directory
ever depends on the CWD (R-42, XR-08).

D-06 field/env table
--------------------
==============  =============================  ============================================
Field           Env                              Default
==============  =============================  ============================================
indexes_dir     ``WSI_INDEXES_DIR``              ``paths.rag_indexes_dir()``
knowledge_dir   ``WSI_KNOWLEDGE_DIR``            ``paths.knowledge_dir()``
pinned_index_id ``WSI_RAG_INDEX_ID``             unset (must match ``^idx_[0-9a-f]{16}$``)
ollama_host     ``WSI_OLLAMA_HOST``              ``http://127.0.0.1:11434`` (loopback only)
embed_timeout_s ``WSI_RAG_EMBED_TIMEOUT_S``      ``60``
==============  =============================  ============================================

``allow_synthetic_corpus`` reads ``WSI_ALLOW_SYNTHETIC_CORPUS`` from the given
environ only (``"1"`` enables); there is no keyword for it and no CLI flag
duplicates it (R-32).
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal

from wsi_ai.evidence_io import canonical_json_bytes
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN
from wsi_ai.retrieval.canonical import sha256_hex
from wsi_ai.retrieval.errors import ConfigError
from wsi_ai.runtime import paths
from wsi_ai.runtime.gpu_lease import DEFAULT_OLLAMA_HOST, GpuLeaseConfigError, resolve_ollama_host

INDEXES_DIR_ENV = "WSI_INDEXES_DIR"
KNOWLEDGE_DIR_ENV = "WSI_KNOWLEDGE_DIR"
INDEX_ID_ENV = "WSI_RAG_INDEX_ID"
OLLAMA_HOST_ENV = "WSI_OLLAMA_HOST"
EMBED_TIMEOUT_ENV = "WSI_RAG_EMBED_TIMEOUT_S"
SYNTHETIC_CORPUS_ENV = "WSI_ALLOW_SYNTHETIC_CORPUS"

RAG_PREFIX = "WSI_RAG_"
KNOWN_RAG_KEYS = frozenset({INDEX_ID_ENV, EMBED_TIMEOUT_ENV})

DEFAULT_EMBED_TIMEOUT_S = 60.0


def _timeout(value: str | float | None, var: str, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise ConfigError(f"{var} must be a positive number of seconds.", reason="invalid_value") from None
    if not math.isfinite(parsed) or parsed <= 0:
        raise ConfigError(f"{var} must be a positive number of seconds.", reason="invalid_value")
    return parsed


def _absolute_dir(value: str | os.PathLike[str], var: str) -> Path:
    """``expanduser()`` then absolute, else :exc:`PathConfigError` (R-42)."""
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise paths.PathConfigError(
            f"{var} must be an absolute path; unset it to use the repository default."
        )
    return path


def resolve_dir_flag(value: str | os.PathLike[str]) -> Path:
    """Resolve a CLI directory flag against the repository root (05 D-01 rule).

    ``'~'`` is expanded, an absolute value is kept as given, and a relative
    value is joined to :func:`wsi_ai.runtime.paths.repo_root` — never to the
    CWD.  Env values (``WSI_*``) and keyword directories refuse relatives
    instead; see :func:`_absolute_dir`.
    """
    expanded = Path(value).expanduser()
    if expanded.is_absolute():
        return expanded
    return paths.repo_root() / expanded


@dataclass(frozen=True)
class RetrievalSettings:
    """Where the index, knowledge and lock live plus the embed call budget."""

    indexes_dir: Path
    knowledge_dir: Path
    pinned_index_id: str | None
    ollama_host: str
    embed_timeout_s: float
    #: Read-only; holds only ``WSI_ALLOW_SYNTHETIC_CORPUS`` when it was set.
    environ: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}), repr=False)

    @classmethod
    def from_env(
        cls,
        environ: Mapping[str, str] | None = None,
        *,
        indexes_dir: str | os.PathLike[str] | None = None,
        knowledge_dir: str | os.PathLike[str] | None = None,
        ollama_host: str | None = None,
        embed_timeout_s: float | None = None,
    ) -> RetrievalSettings:
        """Settings from *environ* (default ``os.environ``); see D-06.

        The keyword directories (Phase 14's job-spec values) must be absolute
        too and override the env.  There is no keyword for the synthetic
        switch: it reads the given *environ* only.
        """
        env: Mapping[str, str] = os.environ if environ is None else environ
        unknown = sorted(k for k in env if k.startswith(RAG_PREFIX) and k not in KNOWN_RAG_KEYS)
        if unknown:
            raise ConfigError(f"Unknown setting {unknown[0]}.", reason="unknown_key")

        pinned = env.get(INDEX_ID_ENV) or None
        if pinned is not None and INDEX_ID_PATTERN.fullmatch(pinned) is None:
            raise ConfigError(f"{INDEX_ID_ENV} must match idx_<16 hex>.", reason="invalid_value")

        try:
            # The default is passed explicitly: resolve_ollama_host(None) would
            # read os.environ, which from_env(mapping) must never do.
            host = resolve_ollama_host(
                ollama_host
                if ollama_host is not None
                else (env.get(OLLAMA_HOST_ENV) or DEFAULT_OLLAMA_HOST)
            )
        except GpuLeaseConfigError:
            raise ConfigError(
                f"{OLLAMA_HOST_ENV} must be an http(s) loopback URL.", reason="non_loopback_host"
            ) from None

        captured = (
            {SYNTHETIC_CORPUS_ENV: env[SYNTHETIC_CORPUS_ENV]} if SYNTHETIC_CORPUS_ENV in env else {}
        )
        return cls(
            indexes_dir=(
                _absolute_dir(indexes_dir, "indexes_dir")
                if indexes_dir is not None
                else paths.rag_indexes_dir(env)
            ),
            knowledge_dir=(
                _absolute_dir(knowledge_dir, "knowledge_dir")
                if knowledge_dir is not None
                else paths.knowledge_dir(env)
            ),
            pinned_index_id=pinned,
            ollama_host=host,
            embed_timeout_s=_timeout(
                embed_timeout_s if embed_timeout_s is not None else env.get(EMBED_TIMEOUT_ENV),
                EMBED_TIMEOUT_ENV,
                DEFAULT_EMBED_TIMEOUT_S,
            ),
            environ=MappingProxyType(captured),
        )

    @property
    def allow_synthetic_corpus(self) -> bool:
        """Only the value ``"1"`` in the given environ enables the switch (R-32)."""
        return self.environ.get(SYNTHETIC_CORPUS_ENV) == "1"

    def opener_environ(self) -> dict[str, str]:
        """Exactly the one-key mapping, or ``{}``: what Phase 11's opener sees (D-06)."""
        if self.allow_synthetic_corpus:
            return {SYNTHETIC_CORPUS_ENV: "1"}
        return {}

    def dirs(self) -> dict[str, Path]:
        """The two directories, keyed as the CLI summaries print them."""
        return {"indexes_dir": self.indexes_dir, "knowledge_dir": self.knowledge_dir}

    def summary(self) -> dict[str, Any]:
        """A JSON-safe summary (paths are absolute strings, CLI summaries only)."""
        return {
            "paths": paths.resolved_paths_summary(**self.dirs()),
            "pinned_index_id": self.pinned_index_id,
            "ollama_host": self.ollama_host,
            "embed_timeout_s": self.embed_timeout_s,
            "allow_synthetic_corpus": self.allow_synthetic_corpus,
        }


@dataclass(frozen=True)
class RetrieverConfig:
    """The D-07 algorithm defaults; changing one bumps ``RETRIEVER_VERSION``."""

    mode: Literal["hybrid", "vector_only", "kg_only"] = "hybrid"
    k_vec: int = 20
    k_vec_overfetch: int = 5
    similarity_floor: float = 0.40
    rrf_k: int = 60
    w_question: float = 1.0
    w_kg: float = 0.7
    max_items: int = 6
    max_tokens_est: int = 1800
    per_source_cap: int = 3
    dedup_span_overlap: float = 0.5
    dedup_cosine: float = 0.95
    kg_terms_cap: int = 8
    max_facts: int = 16
    question_max_chars: int = 1000
    reranker: Literal["none"] = "none"

    @property
    def config_sha256(self) -> str:
        """sha256 over the canonical ``asdict`` bytes (D-07)."""
        return sha256_hex(canonical_json_bytes(asdict(self)))
