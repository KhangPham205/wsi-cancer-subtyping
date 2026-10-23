"""Vendored-font integrity gate (Phase 15, D-49).

``verify_fonts`` must accept the vendored set, refuse a tampered copy, and
require the OFL text — with no system-font fallback anywhere.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from wsi_ai.reporting import fonts as fonts_mod
from wsi_ai.reporting.fonts import (
    FONT_FILES,
    FontIntegrityError,
    font_face_css,
    verify_fonts,
)

#: sha256 prefixes re-checked 2026-09-29 (15-CONTEXT D-49); the full digests
#: live in ``fonts.sha256`` and are asserted byte-for-byte below.
EXPECTED_PREFIXES = (
    "89c3c497",
    "e83493c9",
    "5d7618dd",
    "4315b26e",
    "6b692c4b",
)

EXPECTED_TOTAL_BYTES = 2603336


def test_manifest_matches_vendored_files() -> None:
    font_set = verify_fonts()
    assert tuple(font_set.file_sha256) == FONT_FILES
    for name, prefix in zip(FONT_FILES, EXPECTED_PREFIXES):
        assert font_set.file_sha256[name].startswith(prefix), name
    total = sum((font_set.directory / name).stat().st_size for name in FONT_FILES)
    assert total == EXPECTED_TOTAL_BYTES
    manifest_lines = (font_set.directory / "fonts.sha256").read_text(encoding="utf-8").splitlines()
    assert len([line for line in manifest_lines if line.strip()]) == len(FONT_FILES)
    for line, name in zip(manifest_lines, FONT_FILES):
        digest, _, listed = line.partition(" ")
        assert digest == font_set.file_sha256[name]
        assert listed.lstrip(" *") == name


def test_tampered_copy_refused(tmp_path: Path) -> None:
    clone = tmp_path / "fonts"
    shutil.copytree(fonts_mod.fonts_dir(), clone)
    target = clone / FONT_FILES[0]
    raw = bytearray(target.read_bytes())
    raw[100] ^= 0xFF
    target.write_bytes(bytes(raw))
    with pytest.raises(FontIntegrityError):
        verify_fonts(clone)


def test_missing_file_refused(tmp_path: Path) -> None:
    clone = tmp_path / "fonts"
    shutil.copytree(fonts_mod.fonts_dir(), clone)
    (clone / FONT_FILES[-1]).unlink()
    with pytest.raises(FontIntegrityError):
        verify_fonts(clone)


def test_ofl_present() -> None:
    ofl = fonts_mod.fonts_dir() / "OFL.txt"
    assert ofl.is_file()
    assert "SIL Open Font License" in ofl.read_text(encoding="utf-8")


def test_font_face_css_embeds_data_urls_only() -> None:
    css = font_face_css(verify_fonts())
    assert css.count("@font-face") == len(FONT_FILES)
    assert "data:font/ttf;base64," in css
    assert "local(" not in css
    assert "/usr/share" not in css
