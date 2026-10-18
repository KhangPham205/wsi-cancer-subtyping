"""D-07: ``wsi_ai.text.normalize`` -- shared EN/VI text normalisation and alias keys (R-31).

Invisible and look-alike characters are written as ``\\u`` escapes so the cases stay
readable and survive editors that strip them.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from wsi_ai.text import normalize
from wsi_ai.text.normalize import alias_key, clean_text, unify_hyphens

AI_ROOT = Path(__file__).resolve().parents[1]


# --------------------------------------------------------------------------- tracer (Task 1)
@pytest.mark.parametrize("raw", ["TTF-1", "TTF1", "TTF 1", "(TTF-1)", "TTF‑1"])
def test_alias_key_ttf1_pd_l1_subset(raw: str) -> None:
    assert alias_key(raw) == "ttf1"
    assert alias_key("PD-L1") == alias_key("PDL1") == "pdl1"


@pytest.mark.parametrize("char", ["​", "‮", "⁦", "﻿", "­", "\u0085", "\u0001"])
def test_strip_invisible_bidi_controls(char: str) -> None:
    assert normalize.strip_invisible(f"PD{char}L1") == "PDL1"
    assert normalize.strip_invisible("a\nb\tc\rd") == "a b c d"


def test_unify_hyphens_keeps_em_dash() -> None:
    assert unify_hyphens("a‐b‑c‒d–e−f") == "a-b-c-d-e-f"
    assert unify_hyphens("a—b") == "a—b"


def test_clean_text_preserves_case() -> None:
    assert clean_text("  PD‑L1​  TPS ") == "PD-L1 TPS"
    assert clean_text("a 　b") == "a b"


def test_module_is_stdlib_only() -> None:
    env = {k: v for k, v in os.environ.items() if not k.startswith("WSI_")}
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(AI_ROOT) + (os.pathsep + existing if existing else "")
    code = (
        "import sys; before = set(sys.modules); "
        "import wsi_ai.text.normalize; "
        "new = {m.split('.')[0] for m in set(sys.modules) - before}; "
        "extra = sorted(n for n in new if n not in sys.stdlib_module_names and n != 'wsi_ai'); "
        "assert not extra, f'non-stdlib imports: {extra}'"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=120, check=False
    )
    assert result.returncode == 0, result.stderr[-2000:]
