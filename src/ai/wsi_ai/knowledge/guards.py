"""Tree guards G1-G4: the last barrier keeping licensed text out of git (D-14).

* G1 ``forbidden_file_type``: no ``.html .htm .xml .pdf .doc .docx .rtf .epub``
  file anywhere under ``knowledge/``.
* G2 ``long_text_block``: every string scalar in ``*.yaml|*.yml|*.json|*.jsonl``
  outside ``firstparty/`` is at most :data:`MAX_TEXT_CHARS` characters.
* G3 ``long_quote``: in every ``*.md`` (including ``reviews/`` and
  ``firstparty/``) each ``>``-blockquote paragraph and each span in straight
  ``"…"`` or curly ``“…”`` quotes is at most :data:`MAX_TEXT_CHARS` characters.
  Prose in our own words is unrestricted.
* G4 ``firstparty_marker_missing`` / ``firstparty_unreferenced``: each
  ``firstparty/*.md`` starts with :data:`FIRSTPARTY_MARKER` and is referenced by
  a first-party source (``firstparty_files`` holds the ``repo_file`` values).

String length is ``len(nfc(s))``: Unicode code points of the NFC form, so exactly
300 passes, 301 is flagged, and an NFD spelling of 300 NFC code points passes.

Findings carry a pointer and a kind only — never the offending text — and the
result is de-duplicated and sorted (the :mod:`wsi_ai.privacy` convention).

Stdlib plus PyYAML and :mod:`wsi_ai.text.normalize` only; API-safe.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, NamedTuple

from wsi_ai.text.normalize import nfc

#: G1 suffixes (lower-cased comparison).
FORBIDDEN_SUFFIXES = frozenset(
    {".html", ".htm", ".xml", ".pdf", ".doc", ".docx", ".rtf", ".epub"}
)

#: G4 first line of every project-authored first-party file.
FIRSTPARTY_MARKER = "<!-- first-party: project-authored (MIT) -->"

#: G2/G3/glossary limit, counted in NFC code points.
MAX_TEXT_CHARS = 300

CODE_FORBIDDEN_FILE_TYPE = "forbidden_file_type"
CODE_LONG_TEXT_BLOCK = "long_text_block"
CODE_LONG_QUOTE = "long_quote"
CODE_FIRSTPARTY_MARKER_MISSING = "firstparty_marker_missing"
CODE_FIRSTPARTY_UNREFERENCED = "firstparty_unreferenced"

_YAML_SUFFIXES = frozenset({".yaml", ".yml"})
_JSON_SUFFIXES = frozenset({".json", ".jsonl"})

_STRAIGHT_QUOTE = re.compile(r'"([^"]+)"')
_CURLY_QUOTE = re.compile("\u201c([^\u201d]+)\u201d")


class GuardIssue(NamedTuple):
    """One guard finding: a ``code``, the repo-relative ``relpath``, a JSON-pointer
    ``key_path`` (or a ``/paragraph/<n>``/``/quote/<n>`` locator for Markdown) and
    the measured ``length``. Never carries the offending text."""

    code: str
    relpath: str
    key_path: str
    length: int


def _pointer_token(token: object) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def _is_under_firstparty(relpath: str) -> bool:
    return relpath == "firstparty" or relpath.startswith("firstparty/")


def _walk_scalars(node: Any, pointer: str, out: list[tuple[str, str]]) -> None:
    if isinstance(node, str):
        out.append((pointer, node))
    elif isinstance(node, dict):
        for key, value in node.items():
            _walk_scalars(value, f"{pointer}/{_pointer_token(key)}", out)
    elif isinstance(node, (list, tuple)):
        for index, value in enumerate(node):
            _walk_scalars(value, f"{pointer}/{index}", out)


def _check_text_length(text: str) -> int:
    return len(nfc(text))


def _scan_data_file(path: Path, relpath: str, out: list[GuardIssue]) -> None:
    suffix = path.suffix.lower()
    try:
        raw = path.read_bytes()
    except OSError:
        return
    if suffix in _YAML_SUFFIXES:
        try:
            from wsi_ai.knowledge._yaml import load_strict
        except ImportError:
            return
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return
        try:
            data = load_strict(text, origin=relpath)
        except Exception:
            return  # registry validation reports the YAML problem
        scalars: list[tuple[str, str]] = []
        _walk_scalars(data, "", scalars)
        for key_path, value in scalars:
            length = _check_text_length(value)
            if length > MAX_TEXT_CHARS:
                out.append(GuardIssue(CODE_LONG_TEXT_BLOCK, relpath, key_path or "/", length))
    elif suffix == ".json":
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return
        scalars = []
        _walk_scalars(data, "", scalars)
        for key_path, value in scalars:
            length = _check_text_length(value)
            if length > MAX_TEXT_CHARS:
                out.append(GuardIssue(CODE_LONG_TEXT_BLOCK, relpath, key_path or "/", length))
    elif suffix == ".jsonl":
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return
        for lineno, line in enumerate(text.splitlines()):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
            except ValueError:
                continue
            scalars = []
            _walk_scalars(data, f"/{lineno}", scalars)
            for key_path, value in scalars:
                length = _check_text_length(value)
                if length > MAX_TEXT_CHARS:
                    out.append(GuardIssue(CODE_LONG_TEXT_BLOCK, relpath, key_path, length))


def _is_blockquote_paragraph(paragraph: str) -> bool:
    lines = [ln for ln in paragraph.splitlines() if ln.strip()]
    return bool(lines) and all(ln.lstrip().startswith(">") for ln in lines)


def _blockquote_text(paragraph: str) -> str:
    parts = []
    for line in paragraph.splitlines():
        stripped = line.lstrip()
        if stripped.startswith(">"):
            parts.append(stripped[1:].lstrip())
        elif stripped:
            parts.append(stripped)
    return "\n".join(parts)


def _scan_markdown_file(path: Path, relpath: str, out: list[GuardIssue]) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    paragraphs = re.split(r"\n\s*\n", text)
    quote_index = 0
    for para_index, para in enumerate(paragraphs):
        if _is_blockquote_paragraph(para):
            length = _check_text_length(_blockquote_text(para))
            if length > MAX_TEXT_CHARS:
                out.append(
                    GuardIssue(CODE_LONG_QUOTE, relpath, f"/paragraph/{para_index}", length)
                )
    for match in _STRAIGHT_QUOTE.finditer(text):
        length = _check_text_length(match.group(1))
        if length > MAX_TEXT_CHARS:
            out.append(GuardIssue(CODE_LONG_QUOTE, relpath, f"/quote/{quote_index}", length))
            quote_index += 1
    for match in _CURLY_QUOTE.finditer(text):
        length = _check_text_length(match.group(1))
        if length > MAX_TEXT_CHARS:
            out.append(GuardIssue(CODE_LONG_QUOTE, relpath, f"/quote/{quote_index}", length))
            quote_index += 1


def scan_knowledge_tree(
    knowledge_dir: Path | str, *, firstparty_files: frozenset[str] = frozenset()
) -> list[GuardIssue]:
    """Every G1-G4 finding for the tree at *knowledge_dir*, sorted.

    *firstparty_files* holds the ``repo_file`` values of the first-party registry
    entries (empty when the registry does not load). Findings never contain the
    offending text.
    """
    root = Path(knowledge_dir)
    if not root.is_dir():
        return []
    issues: list[GuardIssue] = []
    try:
        all_files = sorted(p for p in root.rglob("*") if p.is_file())
    except OSError:
        return []
    for path in all_files:
        try:
            relpath = path.relative_to(root).as_posix()
        except ValueError:
            continue
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            issues.append(GuardIssue(CODE_FORBIDDEN_FILE_TYPE, relpath, "", 0))
    for path in all_files:
        try:
            relpath = path.relative_to(root).as_posix()
        except ValueError:
            continue
        suffix = path.suffix.lower()
        if suffix in _YAML_SUFFIXES or suffix in _JSON_SUFFIXES:
            if _is_under_firstparty(relpath):
                continue
            _scan_data_file(path, relpath, issues)
        elif suffix == ".md":
            _scan_markdown_file(path, relpath, issues)
    for path in all_files:
        try:
            relpath = path.relative_to(root).as_posix()
        except ValueError:
            continue
        if path.suffix.lower() != ".md" or not _is_under_firstparty(relpath):
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        first = lines[0].strip() if lines else ""
        if first != FIRSTPARTY_MARKER:
            issues.append(GuardIssue(CODE_FIRSTPARTY_MARKER_MISSING, relpath, "", 0))
        if relpath not in firstparty_files:
            issues.append(GuardIssue(CODE_FIRSTPARTY_UNREFERENCED, relpath, "", 0))
    return sorted(set(issues))
