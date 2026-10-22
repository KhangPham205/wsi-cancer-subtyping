"""Data-only fetcher checks (Phase 15, D-50, T-15-06).

Covers: ``file:`` plus ``http:`` plus relative URLs refused with a
query-free message, ``data:`` URLs served through WeasyPrint's default
handling. The refusal paths never touch WeasyPrint.
"""

from __future__ import annotations

import pytest

from wsi_ai.reporting.fetcher import make_url_fetcher
from wsi_ai.workers.errors import ReportAssetRefusedError


def test_file_http_and_relative_urls_refused() -> None:
    fetch = make_url_fetcher()
    for url in (
        "file:///etc/passwd",
        "file:///etc/passwd?query=1",
        "http://example.com/image.png",
        "https://example.com/image.png",
        "relative/image.png",
        "",
    ):
        with pytest.raises(ReportAssetRefusedError) as caught:
            fetch(url)
        assert caught.value.error_code == "report_asset_refused"
        assert "etc/passwd" not in str(caught.value)
        assert "example.com" not in str(caught.value)


def test_data_url_served() -> None:
    fetch = make_url_fetcher()
    response = fetch("data:text/plain,hello-report")
    try:
        assert response.read() == b"hello-report"
    finally:
        response.close()


def test_fetcher_is_a_plain_callable() -> None:
    assert callable(make_url_fetcher())
