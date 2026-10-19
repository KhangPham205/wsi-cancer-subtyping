"""About data endpoint (Phase 10, plan 10-21, D-57, R-39).

The acknowledgement and the GDC citation are served from the single Phase 6 constants; the test compares the body
with those constants, so a copied or edited string cannot pass. The route needs no model, slide or inference.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from wsi_ai.datasets.tcga_nsclc import GDC_CITATION, TCGA_ACKNOWLEDGEMENT
from wsi_ai.privacy import scan_public_payload

from app.core.config import Settings
from app.main import create_app
from app.schemas.explainability import AboutDataResponse


def test_about_data_equals_constants_and_passes_privacy_scan(settings: Settings) -> None:
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/about/data")

        assert response.status_code == 200, response.text
        body = response.json()
        assert body == {
            "schema_version": "about-data/1",
            "acknowledgement": TCGA_ACKNOWLEDGEMENT,
            "gdc_citation": GDC_CITATION,
        }
        assert response.headers["Cache-Control"] == "private, no-cache"
        assert "etag" not in response.headers
        assert scan_public_payload(body, url_fields=("acknowledgement", "gdc_citation")) == []

        with pytest.raises(ValidationError):
            AboutDataResponse(**body, unexpected="x")
