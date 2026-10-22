"""Versioned-artifact pins: bump discipline for prompts, ruleset, router, texts, glossary (D-64).

``fixtures/generation/version_pins.json`` maps each version constant to the
sha256 of its defining sources.  A source change without a version bump in
the same commit fails; an unlisted new file under ``safety/`` fails, so the
fingerprint input set cannot drift silently.

Synthetic-honesty note: pins cover synthetic-fixture plumbing only
(``honesty_level: SYNTHETIC-TESTED`` in the JSON).  They assert nothing
about model quality, retrieval quality, runtime speed, or any performance
claim, and must never be cited as performance evidence.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "generation" / "version_pins.json"
GENERATION_ROOT = Path(__file__).parent.parent / "wsi_ai" / "generation"


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _pins() -> dict:
    return json.loads(FIXTURE.read_bytes())


def test_versioned_artifacts_pinned() -> None:
    """Pinned versions equal the module constants and shas match source bytes (D-64)."""
    from wsi_ai.generation.glossary import GLOSSARY_VERSION
    from wsi_ai.generation.prompt_builder import PROMPT_SET_SHA256, PROMPT_SET_VERSION
    from wsi_ai.generation.router import ROUTER_VERSION
    from wsi_ai.generation.safety.ruleset import (
        ROUTER_SHA256,
        RULESET_SHA256,
        RULESET_VERSION,
    )
    from wsi_ai.generation.safety_texts import TEXT_SET_VERSION

    pins = _pins()
    assert pins["honesty_level"] == "SYNTHETIC-TESTED"
    assert set(pins) >= {"prompts", "ruleset", "router", "texts", "glossary"}
    assert pins["prompts"]["version"] == PROMPT_SET_VERSION
    assert pins["prompts"]["sha256"] == PROMPT_SET_SHA256
    assert pins["ruleset"]["version"] == RULESET_VERSION
    assert pins["ruleset"]["sha256"] == RULESET_SHA256
    assert pins["router"]["version"] == ROUTER_VERSION
    assert pins["router"]["sha256"] == ROUTER_SHA256
    assert pins["texts"]["version"] == TEXT_SET_VERSION
    assert pins["glossary"]["version"] == GLOSSARY_VERSION

    for section in ("prompts", "ruleset", "router", "texts", "glossary"):
        for display, sha in sorted(pins[section]["files"].items()):
            path = _resolve(display)
            assert path.is_file(), display
            assert sha == _sha(path.read_bytes()), display


def test_texts_and_glossary_shas_match_loaders() -> None:
    """The texts/glossary aggregate shas equal the loader-reported shas (D-64)."""
    from wsi_ai.generation.glossary import load_glossary
    from wsi_ai.generation.safety_texts import load_text_set
    from wsi_ai.runtime.paths import repo_root

    pins = _pins()
    assert pins["texts"]["sha256"] == load_text_set().sha256
    assert pins["glossary"]["sha256"] == load_glossary(repo_root() / "knowledge").sha256


def test_safety_files_all_pinned() -> None:
    """Every file under safety/ is a ruleset pin input; unlisted files fail (D-64)."""
    from wsi_ai.generation.safety.ruleset import RULESET_FILES

    on_disk = sorted(
        path.name for path in (GENERATION_ROOT / "safety").glob("*.py") if path.name != "__pycache__"
    )
    pinned = sorted(relpath for package, relpath in RULESET_FILES if package == "wsi_ai.generation.safety")
    assert on_disk, "no safety/*.py files discovered"
    assert pinned == on_disk


def _resolve(display: str) -> Path:
    """Map a pin display path back to a filesystem path."""
    if display.startswith("wsi_ai/"):
        return Path(__file__).parent.parent / display
    if display.startswith("knowledge/"):
        from wsi_ai.runtime.paths import repo_root

        return repo_root() / display
    raise AssertionError(f"unresolvable pin path {display!r}.")


def test_pin_paths_resolve_to_repo_files() -> None:
    """Every pin files entry resolves inside the repo (no stale entries)."""
    pins = _pins()
    repo = Path(__file__).resolve().parents[3]
    for section in ("prompts", "ruleset", "router", "texts", "glossary"):
        for display in pins[section]["files"]:
            resolved = _resolve(display).resolve()
            assert str(resolved).startswith(str(repo.resolve())), display
