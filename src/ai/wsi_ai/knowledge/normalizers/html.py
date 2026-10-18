"""Profile-driven HTML normaliser: main selection, h2-h4 paths, lists (KB-03, D-22).

``parse_html(raw, entry)`` walks the selected main element in document order,
tracking ``h2``/``h3``/``h4`` into a path stack (``h1`` is the page title, never
a path level; text before the first ``h2`` uses ``PREAMBLE_SECTION``).  It emits
heading/paragraph/list_item blocks through
:func:`~wsi_ai.text.normalize.clean_text`, removes the D-22 citation markers,
unwraps anchors (link text kept, hrefs dropped) and silently drops the profile
structural elements (``nav``, ``header``, ``footer``, ``aside``, ``script``,
``style``, ``noscript``, ``form``).

Figure/table/reference counting lands in Task 2 (``render_table_rows`` and the
``dropped`` block-type counts); here those elements contribute no blocks.
Per-source selectors stay UNVERIFIED until the 11-29 dry run on the pinned
file.

bs4/lxml are imported lazily inside :func:`parse_html` only, never at module
top level, so the API process never pays for them (D-01).
"""

from __future__ import annotations

import re

from wsi_ai.knowledge.errors import NormalizationError
from wsi_ai.knowledge.normalizers.model import PREAMBLE_SECTION, ParseResult, RawBlock
from wsi_ai.knowledge.registry import SourceEntry
from wsi_ai.text.normalize import clean_text

#: Per-profile ``(main_selector, drop_selectors)`` defaults (D-22, RETRIEVAL S4:
#: UNVERIFIED until the 11-29 dry run on the pinned file).
PROFILE_DEFAULTS: dict[str, tuple[str, tuple[str, ...]]] = {
    "cancer_gov": (
        "main",
        ("header", "footer", "nav", "aside", "script", "style", "noscript", "form"),
    ),
    "cdc_gov": (
        "main",
        ("header", "footer", "nav", "aside", "script", "style", "noscript", "form"),
    ),
    "nhs_uk": (
        "main",
        ("header", "footer", "nav", "aside", "script", "style", "noscript", "form"),
    ),
    "ncbi_bookshelf": (
        "div.document",
        ("header", "footer", "nav", "aside", "script", "style", "noscript", "form"),
    ),
    "generic": (
        "main, article, body",
        ("header", "footer", "nav", "aside", "script", "style", "noscript", "form"),
    ),
}

#: Bracketed citation markers: ``[1]``, ``[2, 3]``, ``[4-6]`` / ``[4–6]`` (D-22).
_CITATION_RE = re.compile(r"\[\s*\d+(?:\s*[,–-]\s*\d+)*\s*\]")
#: ``[Level of evidence …]`` markers (D-22).
_LEVEL_OF_EVIDENCE_RE = re.compile(r"\[Level of evidence[^\]]*\]")

#: Containers walked transparently (their children decide the blocks).
_TRANSPARENT = frozenset(
    {"div", "section", "article", "main", "body", "blockquote", "span", "header"}
)
#: Inline elements whose text joins the surrounding paragraph.
_INLINE = frozenset(
    {"span", "strong", "em", "b", "i", "u", "sup", "sub", "small", "code", "mark", "abbr"}
)
_HEADING_LEVEL = {"h2": 2, "h3": 3, "h4": 4}


def _remove_markers(text: str) -> str:
    """Strip the D-22 citation and level-of-evidence markers from *text*."""
    return _LEVEL_OF_EVIDENCE_RE.sub("", _CITATION_RE.sub("", text))


def parse_html(raw: bytes, entry: SourceEntry) -> ParseResult:
    """Parse HTML into heading/paragraph/list_item rows for *entry*'s profile."""
    from bs4 import BeautifulSoup

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="not_utf8"
        ) from None
    profile = entry.html.profile if entry.html is not None else "generic"
    defaults = PROFILE_DEFAULTS.get(profile)
    if defaults is None:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="unknown_profile"
        )
    main_selector = (
        entry.html.main_selector
        if entry.html is not None and entry.html.main_selector is not None
        else defaults[0]
    )
    drop_selectors = list(defaults[1])
    if entry.html is not None:
        drop_selectors.extend(entry.html.drop_selectors)
    soup = BeautifulSoup(text, "lxml")
    try:
        main = soup.select_one(main_selector)
    except Exception:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="bad_main_selector"
        ) from None
    if main is None:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="main_selector_no_match"
        )
    try:
        for selector in drop_selectors:
            for element in main.select(selector):
                element.decompose()
    except Exception:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="bad_drop_selector"
        ) from None
    # h1 is the page title (the registry carries it), never a path level.
    for element in main.find_all("h1"):
        element.decompose()
    # Anchors unwrap: link text is kept, hrefs never reach full_text.
    for element in main.find_all("a"):
        element.unwrap()

    blocks: list[RawBlock] = []
    stack: list[str] = []

    def path() -> tuple[str, ...]:
        return tuple(stack) if stack else (PREAMBLE_SECTION,)

    def emit(block_type: str, content: str) -> None:
        cleaned = clean_text(_remove_markers(content))
        if cleaned:
            blocks.append(RawBlock(path(), block_type, cleaned))

    def li_text(item: object) -> str:
        for sub in item.find_all(["ul", "ol"]):  # type: ignore[union-attr]
            sub.decompose()
        return item.get_text(" ")  # type: ignore[union-attr]

    def walk_list(list_element: object) -> None:
        for item in list_element.find_all("li", recursive=False):  # type: ignore[union-attr]
            emit("list_item", li_text(item))
            for sub in item.find_all(["ul", "ol"], recursive=False):  # type: ignore[union-attr]
                walk_list(sub)

    def walk(parent: object) -> None:
        pending: list[str] = []

        def flush() -> None:
            if pending:
                emit("paragraph", " ".join(pending))
                pending.clear()

        for node in parent.children:  # type: ignore[union-attr]
            if isinstance(node, str):
                if node.strip():
                    pending.append(node.strip())
                continue
            name = getattr(node, "name", None)
            if name in _HEADING_LEVEL:
                flush()
                title = clean_text(_remove_markers(node.get_text(" ")))
                if not title:
                    continue
                level = _HEADING_LEVEL[name]
                stack[:] = stack[: level - 2] + [title]
                blocks.append(RawBlock(tuple(stack), "heading", title))
            elif name in ("h5", "h6"):
                flush()
                emit("paragraph", node.get_text(" "))
            elif name == "p":
                flush()
                emit("paragraph", node.get_text(" "))
            elif name in ("ul", "ol"):
                flush()
                walk_list(node)
            elif name in ("table", "figure", "picture"):
                # Task 2 renders tables and counts figure/table/reference drops.
                flush()
                continue
            elif name in _INLINE:
                if node.get_text(" ").strip():
                    pending.append(node.get_text(" "))
            else:
                # Transparent container (div/section/…) or unknown tag: recurse.
                flush()
                walk(node)
        flush()

    walk(main)
    return ParseResult(blocks=blocks, dropped={}, stats={"parser": "bs4+lxml"})
