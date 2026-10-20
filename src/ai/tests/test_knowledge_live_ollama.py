"""Opt-in live Ollama checks for the pinned bge-m3 embedder (KB-05, R-33; 11-26 Task 3).

Marked ``ollama``: deselected by default, run with ``-m ollama``.  The live
host comes from ``WSI_LIVE_OLLAMA_HOST`` (default ``http://127.0.0.1:11434``)
because conftest points ``WSI_OLLAMA_HOST`` at the dead port.  Every test
skips with a stated reason when the live host is unreachable or no activated
index exists — never passes vacuously.
"""

from __future__ import annotations

import os

import pytest

pytestmark = pytest.mark.ollama

LIVE_HOST_ENV = "WSI_LIVE_OLLAMA_HOST"
DEFAULT_LIVE_HOST = "http://127.0.0.1:11434"

PINNED_EMBEDDER_KEY = "ollama:bge-m3:567m"

#: Synthetic passages for the single-vs-batch check: never medical guidance.
PASSAGES = [
    f"SYNTHETIC TEST TEXT — not medical guidance: lung passage {index} "
    "with stained tissue, nuclei and stroma under the microscope."
    for index in range(16)
]


def _live_host() -> str:
    return os.environ.get(LIVE_HOST_ENV, DEFAULT_LIVE_HOST)


def _pinned_embedder(host: str):
    from wsi_ai.knowledge.embedders import make_embedder

    return make_embedder(
        PINNED_EMBEDDER_KEY, host=host, timeout_s=120, device="cpu", environ={}
    )


def test_bge_m3_digest_matches_pin() -> None:
    """The live Ollama serves the digest-pinned bge-m3 build (R-33)."""
    from wsi_ai.knowledge.embedders import EMBEDDER_SPECS
    from wsi_ai.knowledge.errors import EmbedderUnavailableError

    host = _live_host()
    try:
        status = _pinned_embedder(host).verify()
    except EmbedderUnavailableError as exc:
        pytest.skip(f"live Ollama at {host} unreachable: {exc.reason}")
    assert status.digest == EMBEDDER_SPECS[PINNED_EMBEDDER_KEY].digest


def test_single_vs_batch_cosine_ge_0_999() -> None:
    """One passage embedded alone matches the batched embedding (cosine >= 0.999)."""
    import numpy as np

    from wsi_ai.knowledge.errors import EmbedderUnavailableError

    host = _live_host()
    embedder = _pinned_embedder(host)
    try:
        singles = np.stack(
            [embedder.embed_documents([passage]).vectors[0] for passage in PASSAGES]
        )
        batched = embedder.embed_documents(PASSAGES).vectors
    except EmbedderUnavailableError as exc:
        pytest.skip(f"live Ollama at {host} unreachable: {exc.reason}")
    assert singles.shape == batched.shape == (len(PASSAGES), singles.shape[1])
    denom = np.linalg.norm(singles, axis=1) * np.linalg.norm(batched, axis=1)
    cosines = (singles * batched).sum(axis=1) / denom
    assert bool((cosines >= 0.999).all()), cosines.min()


def test_active_index_opens_with_pinned_embedder() -> None:
    """The activated index opens with the pinned embedder, digest-verified (R-33)."""
    from wsi_ai.knowledge.errors import EmbedderUnavailableError
    from wsi_ai.knowledge.index_files import ACTIVE_FILE
    from wsi_ai.knowledge.index_store import open_verified_index
    from wsi_ai.knowledge.settings import KnowledgeSettings

    host = _live_host()
    settings = KnowledgeSettings.from_env()
    if not (settings.indexes_dir / ACTIVE_FILE).is_file():
        pytest.skip(f"no {ACTIVE_FILE} in {settings.indexes_dir}")
    try:
        opened = open_verified_index(
            settings.indexes_dir,
            None,
            knowledge_dir=settings.knowledge_dir,
            pinned_index_id=settings.pinned_index_id,
            embedder=_pinned_embedder(host),
        )
    except EmbedderUnavailableError as exc:
        pytest.skip(f"live Ollama at {host} unreachable: {exc.reason}")
    assert opened.embedder_verified is True
    assert opened.manifest.embedder.get("key") == PINNED_EMBEDDER_KEY
