"""Screening-tab routes: the model card (Phase 10, plan 10-21, D-20; 10-23 adds the screening tests).

Every model directory lives in an isolated ``tmp_path`` (the shared ``settings`` fixture), seeded by
``write_synthetic_inference`` or by the trained-provenance helper below. The card bodies are plumbing checks on
synthetic fixtures and a V0-shaped card whose hashes, ids and numbers are placeholders; nothing here measures a model.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from wsi_ai.inference.synthetic_fixture import SyntheticInferenceFixture, write_synthetic_inference
from wsi_ai.privacy import scan_public_payload

from app.core.config import Settings
from app.main import create_app

HEX64 = re.compile(r"[0-9a-fA-F]{64}")


@contextmanager
def seeded_client(
    settings: Settings,
    wsi_path: Path,
    *,
    allow_synthetic: bool = True,
    **fixture_kwargs: Any,
) -> Iterator[tuple[TestClient, SyntheticInferenceFixture, Settings]]:
    """Seed one synthetic model for ``wsi_path`` and serve it from an app built on isolated settings."""
    effective = settings.model_copy(update={"allow_synthetic_models": allow_synthetic})
    fixture = write_synthetic_inference(
        slide_path=wsi_path,
        data_dir=effective.resolved_data_dir,
        processed_dir=effective.resolved_processed_dir,
        models_dir=effective.resolved_models_dir,
        **fixture_kwargs,
    )
    with TestClient(create_app(effective)) as client:
        yield client, fixture, effective


def _card_url(model_id: str) -> str:
    return f"/api/models/{model_id}/card"


# --------------------------------------------------------------------------- tracer
def test_card_projection_prefix_only_no_paths(settings: Settings, wsi_path: Path) -> None:
    with seeded_client(settings, wsi_path) as (client, fixture, _effective):
        response = client.get(_card_url(fixture.model_id))
        assert response.status_code == 200, response.text
        body = response.json()

        assert body["schema_version"] == "model-card-view/1"
        assert body["model_id"] == fixture.model_id
        assert body["honesty_level"] == "SYNTHETIC-TESTED"
        assert re.fullmatch(r"[0-9a-f]{12}", body["weights_sha256_prefix"])
        assert HEX64.search(response.text) is None
        assert scan_public_payload(body, url_fields=()) == []
        assert response.headers["Cache-Control"] == "private, no-cache"
        assert re.fullmatch(r'"mc1-[0-9a-f]{16}"', response.headers["ETag"])
