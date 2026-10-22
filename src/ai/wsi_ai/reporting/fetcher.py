"""``data:``-only URL fetcher for the report renderer (Phase 15, D-50).

Worker-only. The refusal paths raise before touching WeasyPrint, so this
module imports without it; the ``data:`` branch delegates to WeasyPrint's
default handling lazily. Any other scheme — ``file:``, ``http(s):`` or a
relative URL — raises :class:`ReportAssetRefusedError` whose message carries
only the scheme, never the URL query.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from wsi_ai.workers.errors import ReportAssetRefusedError

__all__ = ["make_url_fetcher"]


def make_url_fetcher() -> Callable[[str], Any]:
    """A WeasyPrint ``url_fetcher`` serving ``data:`` URLs only (D-50)."""

    def fetch(url: str) -> Any:
        scheme = urlsplit(url).scheme.lower() if isinstance(url, str) else ""
        if scheme != "data":
            raise ReportAssetRefusedError(
                f"report assets use data: URLs only (got scheme {scheme or '<relative>'!r})."
            )
        from weasyprint.urls import URLFetcher

        return URLFetcher()(url)

    return fetch
