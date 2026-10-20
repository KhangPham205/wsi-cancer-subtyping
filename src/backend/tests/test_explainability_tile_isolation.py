"""Gap closure 10-33: explainability reads never hold the lock tile serving takes (success criterion 2, XAI-03).

A cold overview thumbnail read or patch-image read is blocked inside the slide read while a Deep Zoom tile of the same
slide is requested; the tile must answer without waiting. Concurrent cold requests for one key must read the slide once
(WR-BE-04). Synthetic fixtures only.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

import app.services.explainability_service as explainability_service
from app.core.config import Settings
from tests.test_explainability_api import _overview_url, _patch_url, seeded_client


class _Gate:
    """Wraps a slide-read function: signals entry, then blocks until released (or a timeout)."""

    def __init__(self, original: Callable[..., Any]) -> None:
        self.original = original
        self.entered = threading.Event()
        self.release = threading.Event()
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            self.calls += 1
        self.entered.set()
        self.release.wait(timeout=15)
        return self.original(*args, **kwargs)


def _tile_url(slide_id: str) -> str:
    return f"/api/slides/{slide_id}/slide_files/0/0_0.jpeg"


def _run_blocked_read_then_tile(client, fixture, gate: _Gate, read_url: str) -> tuple[int, int]:
    """Start ``read_url`` (blocked in the slide read), fetch a tile meanwhile, release, return both statuses."""
    results: dict[str, int] = {}

    def read() -> None:
        results["read"] = client.get(read_url).status_code

    def tile() -> None:
        results["tile"] = client.get(_tile_url(fixture.slide_id)).status_code

    read_thread = threading.Thread(target=read, daemon=True)
    tile_thread = threading.Thread(target=tile, daemon=True)
    try:
        read_thread.start()
        assert gate.entered.wait(timeout=10), "the cold read never reached the slide read"
        tile_thread.start()
        tile_thread.join(timeout=5)
        assert not tile_thread.is_alive(), "the tile GET is still waiting while a cold read holds the slide"
        assert read_thread.is_alive(), "the cold read must still be blocked when the tile answers"
    finally:
        # Release and drain both threads before the app shuts down, so a failing run never reads a closed slide.
        gate.release.set()
        for thread in (read_thread, tile_thread):
            if thread.ident is not None:
                thread.join(timeout=30)
    assert not read_thread.is_alive()
    return results["tile"], results["read"]


def test_cold_overview_read_does_not_block_tiles(
    settings: Settings, wsi_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = _Gate(explainability_service.read_thumbnail)
    monkeypatch.setattr(explainability_service, "read_thumbnail", gate)
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        url = _overview_url(fixture.inference_id, variant="original", max_size=256)
        tile_status, read_status = _run_blocked_read_then_tile(client, fixture, gate, url)
    assert tile_status == 200
    assert read_status == 200


def test_cold_patch_read_does_not_block_tiles(
    settings: Settings, wsi_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = _Gate(explainability_service.read_patch)
    monkeypatch.setattr(explainability_service, "read_patch", gate)
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        tile_status, read_status = _run_blocked_read_then_tile(
            client, fixture, gate, _patch_url(fixture.inference_id, 3, size=128)
        )
    assert tile_status == 200
    assert read_status == 200


class _SlowCounter:
    """Counts calls and sleeps 0.2 s before delegating, so concurrent requests overlap the read."""

    def __init__(self, original: Callable[..., Any]) -> None:
        self.original = original
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            self.calls += 1
        time.sleep(0.2)
        return self.original(*args, **kwargs)


def _fetch_concurrently(client, url: str, n: int = 8) -> list[tuple[int, bytes, str | None]]:
    barrier = threading.Barrier(n)

    def fetch(_: int):
        barrier.wait(timeout=30)
        response = client.get(url)
        return response.status_code, response.content, response.headers.get("etag")

    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(fetch, range(n)))


def test_concurrent_cold_overview_reads_once(
    settings: Settings, wsi_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counter = _SlowCounter(explainability_service.read_thumbnail)
    monkeypatch.setattr(explainability_service, "read_thumbnail", counter)
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        results = _fetch_concurrently(client, _overview_url(fixture.inference_id, variant="original", max_size=512))
    assert counter.calls == 1
    assert {status for status, _, _ in results} == {200}
    assert len({body for _, body, _ in results}) == 1
    assert len({etag for _, _, etag in results}) == 1


def test_concurrent_cold_patch_reads_once(
    settings: Settings, wsi_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    counter = _SlowCounter(explainability_service.read_patch)
    monkeypatch.setattr(explainability_service, "read_patch", counter)
    with seeded_client(settings, wsi_path) as (client, fixture, _):
        results = _fetch_concurrently(client, _patch_url(fixture.inference_id, 5, size=128))
    assert counter.calls == 1
    assert {status for status, _, _ in results} == {200}
    assert len({body for _, body, _ in results}) == 1
    assert len({etag for _, _, etag in results}) == 1
