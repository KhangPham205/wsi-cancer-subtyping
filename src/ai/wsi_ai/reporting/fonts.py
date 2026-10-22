"""Vendored Noto font integrity plus data-URL ``@font-face`` CSS (Phase 15, D-49).

Worker-only module: stdlib only (``base64``, ``hashlib``, ``pathlib``), so it
is safe to import anywhere, but only the report renderer and its tests use it.

The five TTFs are vendored from the system package ``fonts-noto-core
20201225-2`` (OFL-1.1; see ``fonts/OFL.txt``) — never downloaded, never read
from a system path at runtime. :func:`verify_fonts` fails closed on any
mismatch: there is no system-font fallback, so a tampered or missing font
refuses the render instead of silently changing the PDF's glyphs (which the
RPT-03 ``pdffonts`` check would then reject).
"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "FONT_FILES",
    "MANIFEST_FILENAME",
    "OFL_FILENAME",
    "FontIntegrityError",
    "FontSet",
    "fonts_dir",
    "verify_fonts",
    "font_face_css",
]

#: Vendored files in manifest order (``fonts.sha256`` is the sha256sum format).
FONT_FILES: tuple[str, ...] = (
    "NotoSans-Regular.ttf",
    "NotoSans-Bold.ttf",
    "NotoSans-Italic.ttf",
    "NotoSans-BoldItalic.ttf",
    "NotoSansMono-Regular.ttf",
)

MANIFEST_FILENAME = "fonts.sha256"
OFL_FILENAME = "OFL.txt"

#: ``(family, weight, style)`` per vendored file, for the ``@font-face`` rules.
_FONT_FACES: dict[str, tuple[str, str, str]] = {
    "NotoSans-Regular.ttf": ("Noto Sans", "400", "normal"),
    "NotoSans-Bold.ttf": ("Noto Sans", "700", "normal"),
    "NotoSans-Italic.ttf": ("Noto Sans", "400", "italic"),
    "NotoSans-BoldItalic.ttf": ("Noto Sans", "700", "italic"),
    "NotoSansMono-Regular.ttf": ("Noto Sans Mono", "400", "normal"),
}


class FontIntegrityError(RuntimeError):
    """A vendored font is missing, unreadable or fails its manifest sha."""

    error_code: str = "report_font_integrity"


@dataclass(frozen=True)
class FontSet:
    """Verified vendored fonts: directory plus per-file and manifest shas."""

    directory: Path
    file_sha256: dict[str, str]
    manifest_sha256: str


def fonts_dir() -> Path:
    """The vendored ``fonts/`` directory next to this module."""
    return Path(__file__).resolve().parent / "fonts"


def _read_manifest(directory: Path) -> dict[str, str]:
    manifest = directory / MANIFEST_FILENAME
    try:
        text = manifest.read_text(encoding="utf-8")
    except OSError as exc:
        raise FontIntegrityError(f"font manifest {manifest} is unreadable.") from exc
    entries: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        digest, _, name = line.partition(" ")
        name = name.lstrip(" *")
        if len(digest) != 64 or not name:
            raise FontIntegrityError(f"font manifest {manifest} has a malformed line.")
        try:
            int(digest, 16)
        except ValueError as exc:
            raise FontIntegrityError(f"font manifest {manifest} has a malformed line.") from exc
        entries[name] = digest
    return entries


def verify_fonts(directory: Path | str | None = None) -> FontSet:
    """Verify every vendored font against ``fonts.sha256`` (fail-closed).

    Checks: the manifest lists exactly :data:`FONT_FILES`, every file exists
    and matches its full sha256, and ``OFL.txt`` carries the OFL-1.1 text.
    Raises :class:`FontIntegrityError` otherwise — never a system fallback.
    """
    fonts = Path(directory) if directory is not None else fonts_dir()
    expected = _read_manifest(fonts)
    if set(expected) != set(FONT_FILES):
        raise FontIntegrityError(
            "font manifest must list exactly the five vendored TTFs."
        )
    ofl = fonts / OFL_FILENAME
    try:
        ofl_text = ofl.read_text(encoding="utf-8", errors="strict")
    except OSError as exc:
        raise FontIntegrityError(f"font licence {ofl} is unreadable.") from exc
    if "SIL Open Font License" not in ofl_text:
        raise FontIntegrityError(f"font licence {ofl} is not the OFL-1.1 text.")
    file_sha256: dict[str, str] = {}
    for name in FONT_FILES:
        path = fonts / name
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise FontIntegrityError(f"vendored font {name} is unreadable.") from exc
        if digest != expected[name]:
            raise FontIntegrityError(f"vendored font {name} fails its manifest sha.")
        file_sha256[name] = digest
    manifest_sha256 = hashlib.sha256(
        (fonts / MANIFEST_FILENAME).read_bytes()
    ).hexdigest()
    return FontSet(directory=fonts, file_sha256=file_sha256, manifest_sha256=manifest_sha256)


def font_face_css(font_set: FontSet) -> str:
    """``@font-face`` rules embedding every verified font as a data URL.

    The CSS is passed to WeasyPrint as a separate ``CSS(string=…)`` document,
    so no font bytes ever travel through the Jinja template. Only the two
    vendored families appear — no ``local()`` and no generic stack, so the
    renderer cannot fall back to a system font.
    """
    rules: list[str] = []
    for name in FONT_FILES:
        family, weight, style = _FONT_FACES[name]
        raw = (font_set.directory / name).read_bytes()
        encoded = base64.b64encode(raw).decode("ascii")
        rules.append(
            "@font-face{"
            f"font-family:'{family}';"
            f"font-weight:{weight};font-style:{style};"
            f"src:url(data:font/ttf;base64,{encoded}) format('truetype');"
            "font-display:block;}"
        )
    return "\n".join(rules) + "\n"
