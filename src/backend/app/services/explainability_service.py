"""Explainability service: attention summary, heatmap PNG and per-cell values (Phase 10, D-10..D-14).

The service is torch-free: it consumes the ``wsi_ai.visualization.heatmap`` library (numpy + Pillow) and the
``AnalysisService`` freshness decision. Every public method takes a ``FreshInference`` that the route obtained from
``AnalysisService.require_fresh_inference`` *before* any parameter handling, cache lookup or ETag comparison (D-08,
research Pitfall 19), so a stale, hidden or unknown inference is answered before anything else can reveal it.

Caching (D-10, D-12): renders and JSON bodies are immutable ``bytes`` kept in ``caches.rendered`` under
``(inference_id, kind, params, HEATMAP_RENDERER_VERSION)``; parsed attention and manifests live in small object LRUs.
Cache keys are built only from parameters that already passed validation, so a caller cannot grow a cache with
arbitrary keys (T-10-17-03). ``attention.h5`` and ``result.json`` are immutable per ``inference_id``; the slide file
is covered by the freshness check, so the ``hm1`` ETag is a pure function of ids, route, parameters and renderer
version.

Slide reads (overview thumbnails, patch images) go through ``SlideManager.lease_reader``: a dedicated OpenSlide handle
and lock per slide, never the tile handle's ``entry.lock`` (gap closure 10-33; the user's 10-30 decision supersedes
the D-15 and D-16 lock detail for these two reads only), so a cold read cannot delay tile serving.
"""

from __future__ import annotations

import gzip
import hashlib
import io
from collections.abc import Mapping
from typing import Any

import numpy as np
from PIL import Image

from app.core.config import Settings
from app.errors import HeatmapUnavailableError, InvalidHeatmapParamsError, PatchNotFoundError
from app.schemas.explainability import (
    CELLS_SCHEMA_VERSION,
    SUMMARY_SCHEMA_VERSION,
    AttentionCellsResponse,
    AttentionSummaryResponse,
)
from app.services.analysis_service import AnalysisService, FreshInference
from app.services.render_cache import ExplainCaches
from app.services.slide_manager import SlideManager
from wsi_ai.imaging.patch_extraction import read_patch
from wsi_ai.imaging.patch_manifest import PatchManifest, PatchManifestError, load_patch_manifest
from wsi_ai.imaging.tissue_detection import read_thumbnail
from wsi_ai.models.checkpoint import PROVENANCE_SYNTHETIC
from wsi_ai.visualization.heatmap import (
    HEATMAP_RENDERER_VERSION,
    AttentionData,
    HeatmapError,
    HeatmapGrid,
    bottom_k,
    cell_indices,
    check_alignment,
    compose_overview,
    concentration,
    contribution_values01,
    descending_rank,
    encode_png,
    grid_from_manifest,
    layer_values,
    legend,
    load_inference_attention,
    normalize,
    render_rgba,
    top_k,
    top_pct_mask,
)

#: How many patches ``contribution_top`` lists per class (D-13).
CONTRIBUTION_TOP_N = 4

#: ``norm`` reported (and used) for every contribution layer (D-07).
CONTRIBUTION_NORM = "symmetric_linear"

_CONTRIBUTION_PREFIX = "contribution:"

#: Opacity of the heatmap over the thumbnail in the overview (D-15).
OVERVIEW_ALPHA = 0.5

#: Server-side label drawn on the overview of a synthetic result (D-15, T-10-20-04).
SYNTHETIC_WATERMARK = "SYNTHETIC TEST FIXTURE"

#: The four thumbnail sizes the overview reads and serves (gap closure 10-33, WR-BE-04).
OVERVIEW_SIZE_BUCKETS = (256, 512, 1024, 2048)


def snap_overview_size(max_size: int) -> int:
    """The largest bucket of ``OVERVIEW_SIZE_BUCKETS`` not above ``max_size``.

    ``max_size`` is read as an upper bound on the served long side (how D-11's 256..2048 range is read), so a request
    never receives an image larger than it asked for. The route puts this post-snap value into the sorted ``hm1`` ETag
    params (how D-12 is read), so every request in one bucket gets byte-identical bodies and one validator, and a slide
    has at most four distinct thumbnail reads per version. A value outside ``[256, 2048]`` raises ``ValueError``
    (defence in depth; the route's ``Query(ge=256, le=2048)`` already answers 422).
    """
    if not OVERVIEW_SIZE_BUCKETS[0] <= int(max_size) <= OVERVIEW_SIZE_BUCKETS[-1]:
        raise ValueError(f"max_size must be within [{OVERVIEW_SIZE_BUCKETS[0]}, {OVERVIEW_SIZE_BUCKETS[-1]}]")
    return max(bucket for bucket in OVERVIEW_SIZE_BUCKETS if bucket <= int(max_size))


#: JPEG quality of every image this service encodes (patch thumbnails, overviews; D-15, D-16).
JPEG_QUALITY = 85


def _encode_jpeg(image: Image.Image) -> bytes:
    """Deterministic JPEG bytes (quality 85, RGB) of ``image``."""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return buffer.getvalue()


def _unavailable(exc: HeatmapError) -> HeatmapUnavailableError:
    return HeatmapUnavailableError(exc.reason)


def accepts_gzip(accept_encoding: str | None) -> bool:
    """True when an ``Accept-Encoding`` header allows ``gzip`` (an explicit ``q=0`` forbids it)."""
    if not accept_encoding:
        return False
    for part in accept_encoding.split(","):
        name, _, params = part.strip().partition(";")
        if name.strip().lower() != "gzip":
            continue
        quality = 1.0
        for param in params.split(";"):
            key, _, value = param.strip().partition("=")
            if key.strip().lower() == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        return quality > 0.0
    return False


class ExplainabilityService:
    """Attention summary, heatmap PNG and per-cell arrays of a fresh stored inference."""

    def __init__(
        self,
        settings: Settings,
        analysis_service: AnalysisService,
        manager: SlideManager,
        caches: ExplainCaches,
    ) -> None:
        self.settings = settings
        self.analysis = analysis_service
        self.manager = manager
        self.caches = caches

    # ------------------------------------------------------------------ loading
    def _manifest(self, fresh: FreshInference) -> PatchManifest:
        key = (fresh.slide_id, fresh.manifest_dir.name, str(fresh.result.get("slide_version")))
        cached = self.caches.manifests.get(key)
        if cached is not None:
            return cached
        try:
            manifest = load_patch_manifest(fresh.manifest_dir)
        except PatchManifestError as exc:
            raise HeatmapUnavailableError("manifest_missing") from exc
        self.caches.manifests.put(key, manifest)
        return manifest

    def _attention(self, fresh: FreshInference) -> AttentionData:
        inference_id = fresh.inference_dir.name
        cached = self.caches.attention.get(inference_id)
        if cached is not None:
            return cached
        try:
            att = load_inference_attention(self.analysis.processed_dir, fresh.slide_id, inference_id)
        except HeatmapError as exc:
            raise _unavailable(exc) from exc
        self.caches.attention.put(inference_id, att)
        return att

    def load_validated(self, fresh: FreshInference) -> tuple[AttentionData, PatchManifest, HeatmapGrid]:
        """Attention, manifest and grid of ``fresh``, aligned row for row (D-06, D-10).

        Any ``HeatmapError`` (missing or invalid attention, manifest mismatch, misaligned grid) becomes a 409
        ``heatmap_unavailable`` carrying the reason.
        """
        manifest = self._manifest(fresh)
        att = self._attention(fresh)
        try:
            check_alignment(att, manifest)
            grid = grid_from_manifest(manifest)
        except HeatmapError as exc:
            raise _unavailable(exc) from exc
        return att, manifest, grid

    # ------------------------------------------------------------------ validation and keys
    def validate_layer(self, att: AttentionData, layer: str, norm: str) -> tuple[str, str]:
        """Check ``layer`` against the stored attention and return ``(layer, effective_norm)`` (D-09, D-11).

        A contribution layer on a result without ``class_contribution`` is a 409 ``heatmap_unavailable``
        (``no_class_contribution``); a class that is not one of the result's ``class_names`` is a 422
        ``invalid_heatmap_params``. Contribution layers always use the ``symmetric_linear`` scale.
        """
        if layer == "attention":
            return layer, norm
        if not layer.startswith(_CONTRIBUTION_PREFIX):
            raise InvalidHeatmapParamsError("Unknown layer.")
        if att.class_contribution is None:
            raise HeatmapUnavailableError("no_class_contribution")
        class_name = layer[len(_CONTRIBUTION_PREFIX) :]
        if not class_name or class_name not in (att.class_names or []):
            raise InvalidHeatmapParamsError("Unknown class for the contribution layer.")
        return layer, CONTRIBUTION_NORM

    @staticmethod
    def etag(inference_id: str, route: str, params: Mapping[str, Any]) -> str:
        """``"hm1-" + sha256(inference_id|route|sorted params|renderer version)[:16]`` (D-12), quoted."""
        canonical = "&".join(f"{key}={params[key]}" for key in sorted(params))
        digest = hashlib.sha256(
            f"{inference_id}|{route}|{canonical}|{HEATMAP_RENDERER_VERSION}".encode()
        ).hexdigest()
        return f'"hm1-{digest[:16]}"'

    def _key(self, fresh: FreshInference, kind: str, params: tuple[Any, ...]) -> tuple[Any, ...]:
        return (fresh.inference_dir.name, kind, params, HEATMAP_RENDERER_VERSION)

    # ------------------------------------------------------------------ summary
    def _rank_entry(
        self,
        manifest: PatchManifest,
        att: AttentionData,
        index: int,
        rank: int,
    ) -> dict[str, Any]:
        n = int(att.attention.shape[0])
        return {
            "rank": int(rank),
            "patch_index": int(index),
            "patch_id": manifest.patch_ids[index],
            "x_level0": int(manifest.x_level0[index]),
            "y_level0": int(manifest.y_level0[index]),
            "width_level0": int(manifest.width_level0[index]),
            "height_level0": int(manifest.height_level0[index]),
            "attention": float(att.attention[index]),
            "rank_pct": 100.0 * int(rank) / n,
        }

    def summary(self, fresh: FreshInference, k: int, bottom: int) -> AttentionSummaryResponse:
        """The ``attention-summary/1`` payload (D-13); ``patch_id`` comes from the manifest, paths never appear."""
        att, manifest, grid = self.load_validated(fresh)
        values = att.attention
        n = int(values.shape[0])
        try:
            stats = concentration(values)
            ranks = descending_rank(values)
            top = top_k(values, k)
            low = bottom_k(values, bottom)
            has_contribution = att.class_contribution is not None
            class_names = list(att.class_names or [])
            contribution_top: dict[str, list[dict[str, Any]]] | None = None
            if has_contribution:
                contribution_top = {}
                for class_name in class_names:
                    layer_vals, _ = layer_values(att, _CONTRIBUTION_PREFIX + class_name)
                    best = top_k(layer_vals, CONTRIBUTION_TOP_N)
                    contribution_top[class_name] = [
                        self._rank_entry(manifest, att, int(i), position + 1) for position, i in enumerate(best)
                    ]
        except HeatmapError as exc:
            raise _unavailable(exc) from exc
        except ValueError as exc:
            raise HeatmapUnavailableError("attention_invalid") from exc

        layers = ["attention"] + ([_CONTRIBUTION_PREFIX + name for name in class_names] if has_contribution else [])
        attention_legend = {**legend("viridis"), "norm": "rank"}
        contribution_legend = {**legend("puor"), "norm": CONTRIBUTION_NORM} if has_contribution else None
        return AttentionSummaryResponse.model_validate(
            {
                "schema_version": SUMMARY_SCHEMA_VERSION,
                "inference_id": fresh.inference_dir.name,
                "slide_id": fresh.slide_id,
                "pipeline_version": fresh.result.get("pipeline_version"),
                "patch_count": n,
                "grid": grid.to_dict(),
                "layers": layers,
                "has_class_contribution": has_contribution,
                "stats": stats,
                "top_k": [self._rank_entry(manifest, att, int(i), int(ranks[i])) for i in top],
                "bottom_k": [self._rank_entry(manifest, att, int(i), int(ranks[i])) for i in low],
                "contribution_top": contribution_top,
                "legend": {"attention": attention_legend, "contribution": contribution_legend},
                "renderer_version": HEATMAP_RENDERER_VERSION,
                "synthetic": fresh.result.get("model_provenance") == PROVENANCE_SYNTHETIC,
            }
        )

    def summary_json(self, fresh: FreshInference, k: int, bottom: int) -> bytes:
        """Deterministic JSON bytes of :meth:`summary`, cached by ``(inference, k, bottom)``."""
        key = self._key(fresh, "summary", (k, bottom))
        cached = self.caches.rendered.get(key)
        if cached is not None:
            return cached
        body = self.summary(fresh, k, bottom).model_dump_json().encode("utf-8")
        self.caches.rendered.put(key, body)
        return body

    # ------------------------------------------------------------------ heatmap png
    def _heatmap_rgba(self, fresh: FreshInference, layer: str, norm: str, top_pct: int) -> tuple[np.ndarray, HeatmapGrid]:
        """The ``rows x cols x 4`` RGBA cell image of one validated layer and its grid (D-06, D-07, D-11)."""
        att, _manifest, grid = self.load_validated(fresh)
        try:
            values, kind = layer_values(att, layer)
            if kind == "attention":
                values01 = normalize(values, norm)  # type: ignore[arg-type]
                cmap = "viridis"
            else:
                values01 = contribution_values01(values)
                cmap = "puor"
            mask = top_pct_mask(descending_rank(values), float(top_pct))
            cells = cell_indices(grid, att.x_level0, att.y_level0)
            rgba = render_rgba(grid, cells, values01, mask, cmap)  # type: ignore[arg-type]
        except HeatmapError as exc:
            raise _unavailable(exc) from exc
        except ValueError as exc:
            raise HeatmapUnavailableError("attention_invalid") from exc
        return rgba, grid

    def heatmap_png(self, fresh: FreshInference, layer: str, norm: str, top_pct: int) -> bytes:
        """The ``cols x rows`` RGBA PNG of one validated layer (D-06, D-07, D-11), cached after validation.

        ``layer`` and ``norm`` must be the output of :meth:`validate_layer`; the cache key is built from them.
        """
        key = self._key(fresh, "png", (layer, norm, int(top_pct)))
        cached = self.caches.rendered.get(key)
        if cached is not None:
            return cached
        rgba, _grid = self._heatmap_rgba(fresh, layer, norm, top_pct)
        try:
            body = encode_png(rgba)
        except HeatmapError as exc:
            raise _unavailable(exc) from exc
        except ValueError as exc:
            raise HeatmapUnavailableError("attention_invalid") from exc
        self.caches.rendered.put(key, body)
        return body

    # ------------------------------------------------------------------ cells
    def cells(self, fresh: FreshInference, layer: str) -> tuple[bytes, bytes]:
        """``attention-cells/1`` as ``(raw_json, gzip_json)`` (D-14), both cached.

        The gzip body is compressed once with a fixed level and ``mtime=0`` so it is deterministic, and is cached
        next to the raw body (research: ~40 ms of API CPU per compression otherwise). ``layer`` must be the
        output of :meth:`validate_layer`.
        """
        raw_key = self._key(fresh, "cells", (layer, "raw"))
        gzip_key = self._key(fresh, "cells", (layer, "gzip"))
        raw = self.caches.rendered.get(raw_key)
        compressed = self.caches.rendered.get(gzip_key)
        if raw is not None and compressed is not None:
            return raw, compressed

        att, _manifest, grid = self.load_validated(fresh)
        try:
            values, _kind = layer_values(att, layer)
            cell = cell_indices(grid, att.x_level0, att.y_level0)
            rank = descending_rank(values)
        except HeatmapError as exc:
            raise _unavailable(exc) from exc
        except ValueError as exc:
            raise HeatmapUnavailableError("attention_invalid") from exc
        payload = AttentionCellsResponse(
            schema_version=CELLS_SCHEMA_VERSION,
            layer=layer,
            n=int(values.shape[0]),
            cols=grid.cols,
            rows=grid.rows,
            cell=[int(c) for c in cell],
            rank=[int(r) for r in rank],
            value=[float(f"{float(v):.6g}") for v in np.asarray(values)],
        )
        raw = payload.model_dump_json().encode("utf-8")
        compressed = gzip.compress(raw, compresslevel=6, mtime=0)
        self.caches.rendered.put(raw_key, raw)
        self.caches.rendered.put(gzip_key, compressed)
        return raw, compressed

    # ------------------------------------------------------------------ patch thumbnails
    def validate_patch_index(self, fresh: FreshInference, patch_index: int) -> PatchManifest:
        """The validated manifest of ``fresh``; ``patch_index`` outside ``[0, N)`` is a 404 ``patch_not_found``.

        The bound comes from the persisted manifest, so it never depends on in-memory preview state (D-16, T-10-20-01).
        """
        _att, manifest, _grid = self.load_validated(fresh)
        if not 0 <= int(patch_index) < manifest.patch_count:
            raise PatchNotFoundError("Patch not found for this inference.")
        return manifest

    def patch_image(self, fresh: FreshInference, patch_index: int, size: int) -> bytes:
        """JPEG q85 thumbnail of one manifest patch, read from the persisted manifest (D-16, fixes F4).

        The patch is read through ``manager.lease_reader(slide_id)`` and the reader handle's own lock (gap closure
        10-33, superseding the D-16 detail "under ``manager.lease`` + ``entry.lock``" per the user's 10-30 decision),
        so tile serving never queues behind it. The rendered cache is re-checked after the reader lock is taken and
        filled before it is released, so concurrent cold requests for one ``(patch_index, size)`` read the slide
        once. The image is downsized with LANCZOS only when it is larger than ``size``. Nothing here depends on the
        in-memory ``/preview`` cache, so it works on a freshly started app.
        """
        manifest = self.validate_patch_index(fresh, patch_index)
        key = self._key(fresh, "patch", (int(patch_index), int(size)))
        cached = self.caches.rendered.get(key)
        if cached is not None:
            return cached
        record = manifest.patch_record(int(patch_index))
        config = manifest.read_config()
        with self.manager.lease_reader(fresh.slide_id) as reader:
            with reader.lock:
                cached = self.caches.rendered.get(key)
                if cached is not None:
                    return cached
                image = read_patch(reader.osr, record, config)
                if image.width > size or image.height > size:
                    image = image.resize((size, size), Image.LANCZOS)
                body = _encode_jpeg(image)
                self.caches.rendered.put(key, body)
        return body

    # ------------------------------------------------------------------ overview
    def _thumbnail(self, fresh: FreshInference, max_size: int) -> np.ndarray:
        """Read-only RGB thumbnail of the slide, cached by ``(slide_id, slide_version, max_size)`` (D-15).

        A miss reads the slide through ``manager.lease_reader(slide_id)`` and the reader handle's own lock (gap
        closure 10-33, superseding the D-15 detail "under ``manager.lease`` + ``entry.lock``" per the user's 10-30
        decision): the explainability handle is separate from the tile handle, so tiles never queue behind this read.
        The cache is re-checked after the reader lock is taken and filled before it is released, so concurrent cold
        requests for one key read the slide once (WR-BE-04).
        """
        key = (fresh.slide_id, str(fresh.result.get("slide_version")), int(max_size))
        cached = self.caches.thumbnails.get(key)
        if cached is not None:
            return cached
        with self.manager.lease_reader(fresh.slide_id) as reader:
            with reader.lock:
                cached = self.caches.thumbnails.get(key)
                if cached is not None:
                    return cached
                thumb = read_thumbnail(reader.osr, int(max_size))
                thumb.setflags(write=False)
                self.caches.thumbnails.put(key, thumb)
        return thumb

    def overview(
        self,
        fresh: FreshInference,
        variant: str,
        max_size: int,
        layer: str,
        norm: str,
        top_pct: int,
    ) -> bytes:
        """JPEG q85 overview: the slide thumbnail (``original``) or the thumbnail with the heatmap blended in (D-15).

        ``heatmap`` composites the same cell image ``heatmap.png`` serves for ``(layer, norm, top_pct)`` at alpha 0.5
        and, for a synthetic result, draws the ``SYNTHETIC TEST FIXTURE`` watermark server-side (T-10-20-04). The
        ``original`` variant ignores ``layer``, ``norm`` and ``top_pct`` and is cached without them. ``layer`` and
        ``norm`` must be the output of :meth:`validate_layer` for the heatmap variant. ``max_size`` must be a bucket
        (the output of :func:`snap_overview_size`; the route snaps it), so the cache holds at most four sizes per
        slide version.
        """
        if variant == "original":
            params: tuple[Any, ...] = (variant, int(max_size))
        else:
            params = (variant, int(max_size), layer, norm, int(top_pct))
        key = self._key(fresh, "overview", params)
        cached = self.caches.rendered.get(key)
        if cached is not None:
            return cached

        thumb = self._thumbnail(fresh, max_size)
        if variant == "original":
            body = _encode_jpeg(Image.fromarray(thumb))
        else:
            rgba, grid = self._heatmap_rgba(fresh, layer, norm, top_pct)
            synthetic = fresh.result.get("model_provenance") == PROVENANCE_SYNTHETIC
            try:
                composed = compose_overview(
                    Image.fromarray(thumb),
                    (grid.level0_width, grid.level0_height),
                    grid,
                    rgba,
                    alpha=OVERVIEW_ALPHA,
                    watermark=SYNTHETIC_WATERMARK if synthetic else None,
                )
            except ValueError as exc:
                raise HeatmapUnavailableError("attention_invalid") from exc
            body = _encode_jpeg(composed)
        self.caches.rendered.put(key, body)
        return body
