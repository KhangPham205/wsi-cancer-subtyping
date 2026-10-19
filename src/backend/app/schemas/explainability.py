"""Pydantic schemas of the explainability endpoints (Phase 10, D-11, D-13, D-14).

``attention-summary/1`` and ``attention-cells/1`` mirror the CONTEXT payloads exactly. No model carries a filesystem
path: the slide, the inference and the patches are addressed by opaque ids and level-0 coordinates only. Every
response model forbids extra fields, so a stray internal key cannot leak into a body.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

#: ``layer`` query parameter (D-11): the attention itself or one class's signed contribution.
LAYER_PATTERN = r"^(attention|contribution:[A-Za-z0-9_.\-]{1,64})$"

#: ``norm`` query parameter of the attention layer (D-11). Contribution layers always use ``symmetric_linear``.
HeatmapNorm = Literal["rank", "linear"]

#: ``top_pct`` query parameter (D-11): the share of highest-attention cells drawn.
TopPct = Literal[100, 50, 20, 10]

SUMMARY_SCHEMA_VERSION = "attention-summary/1"
CELLS_SCHEMA_VERSION = "attention-cells/1"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GridView(_Strict):
    origin_x: int
    origin_y: int
    cell_w: int
    cell_h: int
    cols: int
    rows: int
    level0_width: int
    level0_height: int
    footprint_w: int
    footprint_h: int
    overlap: bool


class ConcentrationView(_Strict):
    n: int
    effective_patches: float
    effective_fraction: float
    top10_mass: float
    max_attention: float
    uniform_attention: float
    near_uniform: bool


class PatchRankView(_Strict):
    """One ranked patch (D-13 ``top_k``, ``bottom_k``, ``contribution_top``).

    ``rank`` is 1-based and descending (1 = highest) within the layer the list belongs to, and
    ``rank_pct = 100 * rank / N``. ``attention`` is always the patch's attention weight.
    """

    rank: int
    patch_index: int
    patch_id: str
    x_level0: int
    y_level0: int
    width_level0: int
    height_level0: int
    attention: float
    rank_pct: float


class LegendView(_Strict):
    cmap: Literal["viridis", "puor"]
    stops: list[str]
    norm: Literal["rank", "symmetric_linear"]


class LegendsView(_Strict):
    attention: LegendView
    contribution: LegendView | None


class AttentionSummaryResponse(_Strict):
    schema_version: Literal["attention-summary/1"]
    inference_id: str
    slide_id: str
    pipeline_version: str | None
    patch_count: int
    grid: GridView
    layers: list[str]
    has_class_contribution: bool
    stats: ConcentrationView
    top_k: list[PatchRankView]
    bottom_k: list[PatchRankView]
    contribution_top: dict[str, list[PatchRankView]] | None
    legend: LegendsView
    renderer_version: str
    synthetic: bool


class AttentionCellsResponse(_Strict):
    """Per-cell arrays in manifest-row order, so the array index is the ``patch_index`` (D-14)."""

    schema_version: Literal["attention-cells/1"]
    layer: str
    n: int
    cols: int
    rows: int
    cell: list[int]
    rank: list[int]
    value: list[float]
