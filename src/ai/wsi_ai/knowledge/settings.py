"""Knowledge settings from ``WSI_*`` (D-05).

stdlib plus ``wsi_ai.runtime`` and ``wsi_ai.knowledge`` modules only; API-safe.

The three directories come from :mod:`wsi_ai.runtime.paths` called with the same
mapping, so a relative ``WSI_KNOWLEDGE_DIR`` / ``WSI_KNOWLEDGE_DATA_DIR`` /
``WSI_INDEXES_DIR`` raises Phase 5's :class:`~wsi_ai.runtime.paths.PathConfigError`
and no directory ever depends on the CWD.  Library settings are strict: an unknown
``WSI_KB_*`` key is a :class:`~wsi_ai.knowledge.errors.ConfigError`.  The NCBI
values are user-provided and never appear in ``repr`` or in :meth:`summary`.
"""

from __future__ import annotations

import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from wsi_ai.knowledge.errors import ConfigError
from wsi_ai.knowledge.ids import INDEX_ID_PATTERN
from wsi_ai.runtime import paths
from wsi_ai.runtime.gpu_lease import DEFAULT_OLLAMA_HOST, GpuLeaseConfigError, resolve_ollama_host

KB_PREFIX = "WSI_KB_"
EMBED_TIMEOUT_ENV = "WSI_KB_EMBED_TIMEOUT_S"
HTTP_TIMEOUT_ENV = "WSI_KB_HTTP_TIMEOUT_S"
KNOWN_KB_KEYS = frozenset({EMBED_TIMEOUT_ENV, HTTP_TIMEOUT_ENV})

INDEX_ID_ENV = "WSI_RAG_INDEX_ID"
OLLAMA_HOST_ENV = "WSI_OLLAMA_HOST"
SYNTHETIC_CORPUS_ENV = "WSI_ALLOW_SYNTHETIC_CORPUS"

DEFAULT_EMBED_TIMEOUT_S = 120.0
DEFAULT_HTTP_TIMEOUT_S = 30.0


def _timeout(environ: Mapping[str, str], var: str, default: float) -> float:
    raw = environ.get(var)
    if raw is None or raw == "":
        return default
    try:
        value = float(raw)
    except ValueError:
        raise ConfigError(
            f"{var} must be a positive number of seconds.", reason="invalid_value"
        ) from None
    if not math.isfinite(value) or value <= 0:
        raise ConfigError(f"{var} must be a positive number of seconds.", reason="invalid_value")
    return value


def _optional(environ: Mapping[str, str], var: str) -> str | None:
    value = environ.get(var)
    return value if value else None


def resolve_dir_flag(value: str | os.PathLike[str]) -> Path:
    """Resolve a CLI directory flag against the repository root (D-05 CLI-argument rule).

    ``'~'`` is expanded, an absolute value is kept as given, and a relative value is
    joined to :func:`wsi_ai.runtime.paths.repo_root` — never to the CWD — so the CLI
    runs identically from any working directory.  This is deliberately distinct from
    env values (``WSI_*``), where a relative value is refused with ``PathConfigError``.
    """
    expanded = Path(value).expanduser()
    if expanded.is_absolute():
        return expanded
    return paths.repo_root() / expanded


@dataclass(frozen=True)
class KnowledgeSettings:
    knowledge_dir: Path
    knowledge_data_dir: Path
    indexes_dir: Path
    pinned_index_id: str | None
    ollama_host: str
    embed_timeout_s: float
    http_timeout_s: float
    ncbi_tool: str | None = field(default=None, repr=False)
    ncbi_email: str | None = field(default=None, repr=False)
    ncbi_api_key: str | None = field(default=None, repr=False)
    #: Read-only; holds only ``WSI_ALLOW_SYNTHETIC_CORPUS`` when it was set.
    environ: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}), repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> KnowledgeSettings:
        """Settings from *environ* (default ``os.environ``); see D-05 for the table."""
        env: Mapping[str, str] = os.environ if environ is None else environ
        unknown = sorted(k for k in env if k.startswith(KB_PREFIX) and k not in KNOWN_KB_KEYS)
        if unknown:
            raise ConfigError(f"Unknown setting {unknown[0]}.", reason="unknown_key")

        pinned = _optional(env, INDEX_ID_ENV)
        if pinned is not None and INDEX_ID_PATTERN.fullmatch(pinned) is None:
            raise ConfigError(f"{INDEX_ID_ENV} must match idx_<16 hex>.", reason="invalid_value")

        try:
            # The default is passed explicitly: resolve_ollama_host(None) would read os.environ.
            host = resolve_ollama_host(env.get(OLLAMA_HOST_ENV) or DEFAULT_OLLAMA_HOST)
        except GpuLeaseConfigError:
            raise ConfigError(
                f"{OLLAMA_HOST_ENV} must be an http(s) loopback URL.", reason="non_loopback_host"
            ) from None

        captured = (
            {SYNTHETIC_CORPUS_ENV: env[SYNTHETIC_CORPUS_ENV]} if SYNTHETIC_CORPUS_ENV in env else {}
        )
        return cls(
            knowledge_dir=paths.knowledge_dir(env),
            knowledge_data_dir=paths.knowledge_data_dir(env),
            indexes_dir=paths.rag_indexes_dir(env),
            pinned_index_id=pinned,
            ollama_host=host,
            embed_timeout_s=_timeout(env, EMBED_TIMEOUT_ENV, DEFAULT_EMBED_TIMEOUT_S),
            http_timeout_s=_timeout(env, HTTP_TIMEOUT_ENV, DEFAULT_HTTP_TIMEOUT_S),
            ncbi_tool=_optional(env, "WSI_NCBI_TOOL"),
            ncbi_email=_optional(env, "WSI_NCBI_EMAIL"),
            ncbi_api_key=_optional(env, "WSI_NCBI_API_KEY"),
            environ=MappingProxyType(captured),
        )

    @property
    def allow_synthetic_corpus(self) -> bool:
        """Only the value ``"1"`` enables the synthetic corpus (D-13)."""
        return self.environ.get(SYNTHETIC_CORPUS_ENV) == "1"

    def dirs(self) -> dict[str, Path]:
        """The three directories, keyed as the CLI summaries print them."""
        return {
            "knowledge_dir": self.knowledge_dir,
            "knowledge_data_dir": self.knowledge_data_dir,
            "indexes_dir": self.indexes_dir,
        }

    def summary(self) -> dict[str, Any]:
        """A JSON-safe summary; the NCBI values appear only as ``ncbi_configured``."""
        return {
            "paths": paths.resolved_paths_summary(**self.dirs()),
            "pinned_index_id": self.pinned_index_id,
            "ollama_host": self.ollama_host,
            "embed_timeout_s": self.embed_timeout_s,
            "http_timeout_s": self.http_timeout_s,
            "ncbi_configured": self.ncbi_email is not None,
            "allow_synthetic_corpus": self.allow_synthetic_corpus,
        }
