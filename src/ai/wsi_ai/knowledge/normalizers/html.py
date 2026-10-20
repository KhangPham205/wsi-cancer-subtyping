"""Profile-driven HTML normaliser: main selection, drops, tables (KB-03, D-22).

``parse_html(raw, entry)`` walks the selected main element in document order,
tracking ``h2``/``h3``/``h4`` into a path stack (``h1`` is the page title, never
a path level; text before the first ``h2`` uses ``PREAMBLE_SECTION``).  An
empty heading that carries only an anchor ``id`` takes its title from the
following ``<p>`` (NCI cgdp template; :func:`_promoted_title`), which is then
consumed.  It emits
heading/paragraph/list_item/table blocks through
:func:`~wsi_ai.text.normalize.clean_text`, removes the D-22 citation markers
and unwraps anchors (link text kept, hrefs dropped).

Excluded element types are classified and counted in ``ParseResult.dropped``
(feeding ``exclusions.json``): ``figure`` (``figure``/``picture`` containers),
``image`` (``img``), ``caption`` (``figcaption``, caption-class elements,
table ``caption`` and "Enlarge" links), ``navigation`` (``nav``,
``role="navigation"``, "On this page"/"In this section"/toc containers) and
``reference_list`` (lists under a References/Bibliography heading or carrying a
reference/citation class).  The profile structural drops (``header``,
``footer``, ``aside``, ``script``, ``style``, ``noscript``, ``form``) are
removed silently after the counted pass.  Tables render row by row with the
first header row as keys, split into blocks of :data:`TABLE_MAX_ROWS` data rows
by the pure helper :func:`render_table_rows`.

Per-source selectors stay UNVERIFIED until the 11-29 dry run on the pinned
file; the nav/reference heuristics above are the same kind of first
approximation and are tuned there too.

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

#: Max data rows per table block (D-22).
TABLE_MAX_ROWS = 12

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

#: Headings that mark a reference list (matched case-insensitively, D-22).
_REFERENCE_HEADINGS = frozenset(
    {"references", "reference", "bibliography", "citations", "citation"}
)
#: "Enlarge" figure links: the whole anchor is dropped and counted as caption.
_ENLARGE_RE = re.compile(r"^enlarge\b", re.IGNORECASE)


def _promoted_title(heading: object) -> tuple[str, object | None]:
    """Title promotion for anchor-only section headings (NCI cgdp template).

    Some NCI pages render each section as an empty ``h2`` carrying only the
    section anchor ``id`` (the "On This Page" nav links point at these ids)
    followed by a ``<p>`` holding the visible title text.  When *heading* has
    an empty text and a non-empty ``id`` and its next tag sibling is a ``<p>``
    with non-empty text, return ``(title, p_element)`` so the caller can use
    the paragraph as the heading and consume it; otherwise ``("", None)``.
    The ``id`` requirement keeps decorative empty headings from eating a real
    content paragraph.
    """
    get = getattr(heading, "get", None)
    if get is None or not str(get("id", "") or "").strip():
        return "", None
    sibling = heading.find_next_sibling()  # type: ignore[union-attr]
    if sibling is None or getattr(sibling, "name", None) != "p":
        return "", None
    title = clean_text(_remove_markers(sibling.get_text(" ")))
    if not title:
        return "", None
    return title, sibling


def _remove_markers(text: str) -> str:
    """Strip the D-22 citation and level-of-evidence markers from *text*."""
    return _LEVEL_OF_EVIDENCE_RE.sub("", _CITATION_RE.sub("", text))


def render_table_rows(header: list[str], rows: list[list[str]]) -> list[str]:
    """Render data rows as ``Header: value; …`` texts of ≤ ``TABLE_MAX_ROWS`` rows.

    Pure helper shared with the JATS normaliser (which imports this module but
    only calls this function, so no bs4 import happens there).  Each row maps
    the header keys to its cells and rows join with ``"; "`` (``clean_text``
    collapses newlines, so one block is a single line); the header repeats in
    every block.
    """
    rendered: list[str] = []
    for start in range(0, len(rows), TABLE_MAX_ROWS):
        rendered.append(
            "; ".join(
                "; ".join(f"{name}: {value}" for name, value in zip(header, row))
                for row in rows[start : start + TABLE_MAX_ROWS]
            )
        )
    return rendered


def parse_html(raw: bytes, entry: SourceEntry) -> ParseResult:
    """Parse HTML into heading/paragraph/list_item rows for *entry*'s profile."""
    from bs4 import BeautifulSoup, Comment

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
    # Group selectors try each alternative in order, so a page `<main>` wins
    # over its `<body>` ancestor (a single select_one would return the body).
    main = None
    try:
        for part in main_selector.split(","):
            part = part.strip()
            if not part:
                continue
            main = soup.select_one(part)
            if main is not None:
                break
    except Exception:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="bad_main_selector"
        ) from None
    if main is None:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="main_selector_no_match"
        )
    # h1 is the page title (the registry carries it), never a path level.
    for element in main.find_all("h1"):
        element.decompose()
    dropped: dict[str, int] = {}

    def count(key: str, amount: int = 1) -> None:
        dropped[key] = dropped.get(key, 0) + amount

    def classes(element: object) -> str:
        return " ".join(element.get("class", [])).lower()  # type: ignore[union-attr]

    # Counted drops first (each counted once, then decomposed).
    for element in main.find_all("a"):
        if _ENLARGE_RE.search(clean_text(element.get_text(" "))):
            count("caption")
            element.decompose()
    for element in main.find_all(["figcaption", "caption"]):
        count("caption")
        element.decompose()
    for element in main.find_all(
        lambda tag: tag.name not in ("figcaption", "caption")
        and "caption" in classes(tag)
    ):
        count("caption")
        element.decompose()
    for element in main.find_all("img"):
        count("image")
        element.decompose()
    for element in main.find_all(["figure", "picture"]):
        count("figure")
        element.decompose()
    for element in main.find_all(
        lambda tag: tag.name == "nav"
        or tag.get("role") == "navigation"
        or any(
            needle in classes(tag)
            for needle in ("on-this-page", "in-this-section", "toc", "table-of-contents")
        )
        or (tag.get("aria-label", "") or "").strip().lower()
        in ("on this page", "in this section", "contents")
    ):
        count("navigation")
        element.decompose()
    reference_lists: list[object] = []
    for element in main.find_all(["ol", "ul"]):
        cls = classes(element)
        ident = f"{element.get('id', '')} {element.get('role', '')}".lower()
        if (
            "reference" in cls
            or "citation" in cls
            or "bibliography" in cls
            or "reference" in ident
            or "citation" in ident
            or "bibliography" in ident
            or "doc-bibliography" in ident
        ):
            reference_lists.append(element)
            continue
        for sibling in element.previous_siblings:
            if isinstance(sibling, str):
                continue
            if getattr(sibling, "name", None) in ("h2", "h3", "h4"):
                if clean_text(sibling.get_text(" ")).lower() in _REFERENCE_HEADINGS:
                    reference_lists.append(element)
                break
            if getattr(sibling, "name", None) in ("ol", "ul"):
                break
    for element in reference_lists:
        count("reference_list")
        element.decompose()  # type: ignore[union-attr]
    # Anchors unwrap: link text is kept, hrefs never reach full_text.
    for element in main.find_all("a"):
        element.unwrap()
    # Silent structural drops run AFTER the counted pass, so a profile selector
    # like "nav" only removes what the navigation counter already classified.
    try:
        for selector in drop_selectors:
            for element in main.select(selector):
                element.decompose()
    except Exception:
        raise NormalizationError(
            "parse_error", reason="parse_error", detail="bad_drop_selector"
        ) from None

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

    def walk_table(table: object) -> None:
        for caption in table.find_all("caption"):  # type: ignore[union-attr]
            count("caption")
            caption.decompose()
        header: list[str] = []
        rows: list[list[str]] = []
        for row in table.find_all("tr"):  # type: ignore[union-attr]
            heads = [clean_text(cell.get_text(" ")) for cell in row.find_all("th")]
            cells = [clean_text(cell.get_text(" ")) for cell in row.find_all("td")]
            if heads and not header:
                header = [cell for cell in heads if cell]
                continue
            values = [cell for cell in (cells or heads) if cell]
            if values:
                rows.append(values)
        if header and rows:
            for text in render_table_rows(header, rows):
                emit("table", text)

    def walk(parent: object) -> None:
        pending: list[str] = []
        consumed: set[int] = set()

        def flush() -> None:
            if pending:
                emit("paragraph", " ".join(pending))
                pending.clear()

        for node in parent.children:  # type: ignore[union-attr]
            if id(node) in consumed:
                continue
            if isinstance(node, Comment):
                # Template markers (e.g. NCI's "BEGIN Page Content") are not
                # content: Comment subclasses str, so this must precede it.
                continue
            if isinstance(node, str):
                if node.strip():
                    pending.append(node.strip())
                continue
            name = getattr(node, "name", None)
            if name in _HEADING_LEVEL:
                flush()
                title = clean_text(_remove_markers(node.get_text(" ")))
                if not title:
                    title, paragraph = _promoted_title(node)
                    if paragraph is not None:
                        consumed.add(id(paragraph))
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
            elif name == "table":
                flush()
                walk_table(node)
            elif name in ("figure", "picture"):
                # Counted and decomposed in the pre-pass; nothing to walk.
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
    return ParseResult(blocks=blocks, dropped=dropped, stats={"parser": "bs4+lxml"})
