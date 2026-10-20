"""XXE-safe JATS helpers shared by the fetcher and the JATS normaliser.

lxml is imported lazily inside the functions, so this module imports cleanly
without the ``rag-build`` extra.  The parser follows RESEARCH Pattern 4: entity
expansion off, network off, DTD loading off, huge trees refused, comments
dropped — an ``efetch`` response names an external DTD on every call, and that
reference must never trigger a network or file read.  stdlib plus lxml (lazy).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from wsi_ai.knowledge.errors import FetchError

if TYPE_CHECKING:  # pragma: no cover
    from lxml import etree

#: NISO Access and License Indicators namespace of ``ali:license_ref``.
ALI_NS = "http://www.niso.org/schemas/ali/1.0/"
#: XLink namespace of ``license/@href``.
XLINK_NS = "http://www.w3.org/1999/xlink"


def _parser() -> Any:
    """The Pattern 4 parser, built fresh so no global holds lxml objects."""
    from lxml import etree

    return etree.XMLParser(
        resolve_entities=False, no_network=True, load_dtd=False, huge_tree=False,
        remove_comments=True
    )


def parse_jats_article(raw: bytes) -> Any:
    """Return the ``<article>`` element of a JATS response.

    Accepts a bare ``<article>`` root or one wrapped in ``<pmc-articleset>``
    (what ``efetch`` returns).  Anything else — unparsable bytes, no article —
    raises ``FetchError("not_jats")``.  Messages name the condition, never data.
    """
    from lxml import etree

    try:
        root = etree.fromstring(raw, parser=_parser())
    except (etree.XMLSyntaxError, ValueError):
        raise FetchError("response is not a JATS article", reason="not_jats") from None
    if root.tag == "article":
        return root
    article = root.find("article")
    if article is None:
        raise FetchError("response is not a JATS article", reason="not_jats")
    return article


def jats_pmcids(article: Any) -> list[str]:
    """The ``pmcid`` article-ids of *article* (``article-id`` with ``pub-id-type``)."""
    found = []
    for element in article.iter("article-id"):
        if element.get("pub-id-type") != "pmcid":
            continue
        text = (element.text or "").strip()
        if text:
            found.append(text)
    return found


def jats_licence_urls(article: Any) -> list[str]:
    """Licence URLs from ``ali:license_ref`` and ``license/@xlink:href`` (Pattern 4).

    Five of six probed corpus articles carry the licence only in
    ``ali:license_ref``, so that source is read first; both are normalised
    (``http`` to ``https``, trailing slash dropped), de-duplicated and sorted.
    """
    urls = []
    for element in article.iter(f"{{{ALI_NS}}}license_ref"):
        text = (element.text or "").strip()
        if text:
            urls.append(text)
    for element in article.iter("license"):
        href = (element.get(f"{{{XLINK_NS}}}href") or "").strip()
        if href:
            urls.append(href)
    return sorted({url.rstrip("/").replace("http://", "https://") for url in urls})
