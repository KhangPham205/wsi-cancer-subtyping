"""Locked generation versions plus short fingerprints (D-51, GEN-04).

:data:`GENERATION_VERSIONS` holds the eight locked version strings; every
string is read from its owner module, so a bump in one place is a bump
everywhere.  :func:`version_fingerprints` returns the lru-cached
``name@sha12`` short form over the D-33 file sets (ruleset, router), the
prompt-set sha, both safety-text files, and the glossary file — for the
Phase 14 status route and for replay comparison.  Identity pins
(``identity.py``) and the audit drift check (``replay.py``) use the full
hashes, never these display shorts.

Only stdlib plus the D-02 allowlisted leaf modules; importing this module
must not import torch, and it never imports ``wsi_ai.retrieval``.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from wsi_ai.generation.answer_contract import ANSWER_SCHEMA_VERSION
from wsi_ai.generation.glossary import GLOSSARY_VERSION, load_glossary
from wsi_ai.generation.prompt_builder import PROMPT_SET_SHA256, PROMPT_SET_VERSION
from wsi_ai.generation.router import ROUTER_VERSION
from wsi_ai.generation.safety.ruleset import RULESET_SHA256, RULESET_VERSION, ROUTER_SHA256
from wsi_ai.generation.safety_texts import TEXT_SET_VERSION, load_text_set
from wsi_ai.generation import GENERATION_PIPELINE_VERSION
from wsi_ai.runtime import paths

__all__ = [
    "FINGERPRINTED_NAMES",
    "GENERATION_VERSIONS",
    "default_knowledge_dir",
    "version_fingerprints",
]

#: The eight locked version strings (D-51).  Each value equals its owner's
#: constant: ``generation`` is the package pipeline version, ``prompts`` the
#: prompt-set version, ``ruleset``/``router`` the D-33 versions, ``glossary``
#: the glossary version, ``texts`` the text-set version, ``answer_schema``
#: the contract version, ``grounded_input`` the grounded-input contract tag.
GENERATION_VERSIONS: dict[str, str] = {
    "generation": GENERATION_PIPELINE_VERSION,
    "prompts": PROMPT_SET_VERSION,
    "ruleset": RULESET_VERSION,
    "router": ROUTER_VERSION,
    "glossary": GLOSSARY_VERSION,
    "texts": TEXT_SET_VERSION,
    "answer_schema": ANSWER_SCHEMA_VERSION,
    "grounded_input": "grounded_input/1",
}

#: Names with file-backed fingerprints (the display/status subset of D-51).
FINGERPRINTED_NAMES: tuple[str, ...] = ("ruleset", "router", "prompts", "texts", "glossary")


def default_knowledge_dir() -> Path:
    """The repo knowledge dir holding the glossary file (never the CWD)."""
    return paths.repo_root() / "knowledge"


def _short(version: str, sha_hex: str) -> str:
    return f"{version}@{sha_hex[:12]}"


@lru_cache(maxsize=8)
def version_fingerprints(knowledge_dir: str | Path | None = None) -> dict[str, str]:
    """``{name: version@sha12}`` over the D-51 file sets (lru-cached).

    Inputs: ``ruleset``/``router`` are the D-33 behaviour digests,
    ``prompts`` is ``PROMPT_SET_SHA256``, ``texts`` is the both-file text-set
    sha, and ``glossary`` is the glossary file sha.  *knowledge_dir*
    defaults to the repo knowledge dir; it is part of the cache key, so
    tests pointing at fixture dirs never collide with production.
    """
    resolved = Path(knowledge_dir) if knowledge_dir is not None else default_knowledge_dir()
    texts = load_text_set()
    glossary = load_glossary(resolved)
    return {
        "ruleset": _short(RULESET_VERSION, RULESET_SHA256),
        "router": _short(ROUTER_VERSION, ROUTER_SHA256),
        "prompts": _short(PROMPT_SET_VERSION, PROMPT_SET_SHA256),
        "texts": _short(TEXT_SET_VERSION, texts.sha256),
        "glossary": _short(GLOSSARY_VERSION, glossary.sha256),
    }
