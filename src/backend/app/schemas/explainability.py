"""Pydantic schemas of the explainability endpoints (Phase 10, D-11, D-13, D-14, D-20, D-21).

``attention-summary/1`` and ``attention-cells/1`` mirror the CONTEXT payloads exactly. No model carries a filesystem
path: the slide, the inference and the patches are addressed by opaque ids and level-0 coordinates only. Every
response model forbids extra fields, so a stray internal key cannot leak into a body.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer

#: ``layer`` query parameter (D-11): the attention itself or one class's signed contribution.
LAYER_PATTERN = r"^(attention|contribution:[A-Za-z0-9_.\-]{1,64})$"

#: ``norm`` query parameter of the attention layer (D-11). Contribution layers always use ``symmetric_linear``.
HeatmapNorm = Literal["rank", "linear"]

TOP_PCT_VALUES: tuple[int, ...] = (100, 50, 20, 10)


def _check_top_pct(value: int) -> int:
    if value not in TOP_PCT_VALUES:
        raise ValueError("Input should be 100, 50, 20 or 10")
    return value


#: ``top_pct`` query parameter (D-11): the share of highest-attention cells drawn. A ``Literal[100, ...]`` would
#: reject the query string "10" (pydantic does not coerce str to a Literal int), so the value is parsed as an int
#: and then checked against the allowed set; a miss is FastAPI's default 422 body.
TopPct = Annotated[int, AfterValidator(_check_top_pct), Field(json_schema_extra={"enum": list(TOP_PCT_VALUES)})]

PATCH_IMAGE_SIZES: tuple[int, ...] = (128, 256)


def _check_patch_image_size(value: int) -> int:
    if value not in PATCH_IMAGE_SIZES:
        raise ValueError("Input should be 128 or 256")
    return value


#: ``size`` query parameter of the patch thumbnail route (D-16); an int plus a check for the same reason as ``TopPct``.
PatchImageSize = Annotated[
    int, AfterValidator(_check_patch_image_size), Field(json_schema_extra={"enum": list(PATCH_IMAGE_SIZES)})
]

SUMMARY_SCHEMA_VERSION = "attention-summary/1"
CELLS_SCHEMA_VERSION = "attention-cells/1"
MODEL_CARD_VIEW_SCHEMA_VERSION = "model-card-view/1"
ABOUT_DATA_SCHEMA_VERSION = "about-data/1"
SCREENING_SCHEMA_VERSION = "screening/1"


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


# --------------------------------------------------------------------------- model card view (D-20)
class ArchitectureView(_Strict):
    name: str | None = None
    description: str | None = None


class EncoderView(_Strict):
    encoder_id: str | None = None
    encoder_version: str | None = None
    license: str | None = None
    category: str | None = None
    note: str | None = None


class TaskView(_Strict):
    """The task block; ``class_display_names`` holds one ``{lang: text}`` entry per class name, never the card's
    string-valued ``vi_review`` sibling (research F3.1), which feeds ``vi_status`` instead."""

    task_id: str | None = None
    task_name: str | None = None
    class_names: list[str] = Field(default_factory=list)
    class_display_names: dict[str, dict[str, str]] = Field(default_factory=dict)
    vi_status: str | None = None
    scope_statement: dict[str, str | None] | None = None


class TrainingDataView(_Strict):
    """``n_patients`` is a per-class dict or a number and ``n_slides`` may be null on the real V0 card (research F3.4);
    the card's ``acknowledgement`` and ``attribution`` are deliberately absent (About data renders them, R-39)."""

    dataset: str | None = None
    source: str | None = None
    gdc_data_release: str | None = None
    label_source: str | None = None
    n_patients: dict[str, int] | int | None = None
    n_slides: int | None = None
    n_institutions: int | None = None


class HeldOutTestSummary(_Strict):
    """The top-level ``held_out_test`` card block, read with defaults; unknown keys are dropped (``HeldOutTestView``
    below extends this additively for the ``model-card/1.2`` block, 16-14)."""

    status: str = "not_yet_evaluated"
    text: str | None = None
    test_access_count: int = 0


class HeldOutMetricEntry(_Strict):
    """One flattened held-out metric (16 D-35, UI-SPEC "Typed data contract"). ``value`` and ``ci95`` are always present:
    ``value`` is a finite number or null, ``ci95`` two finite numbers or null (an undefined metric states a ``reason``)."""

    value: float | None = None
    ci95: list[float] | None = None
    ci_method: str | None = None
    reason: str | None = None
    n_patients: int | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_optionals(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """``value`` and ``ci95`` are always sent; ``ci_method``, ``reason`` and ``n_patients`` only when the card leaf had them."""
        data = handler(self)
        return {key: value for key, value in data.items() if key in ("value", "ci95") or key in self.model_fields_set}


class HeldOutTestView(HeldOutTestSummary):
    """``HeldOutTestSummary`` extended additively for the ``model-card/1.2`` evaluated block (16 D-35, RESEARCH C1
    option (a)): the named optional fields below plus the flattened metric entries ``roc_auc``, ``balanced_accuracy``,
    ``accuracy``, ``accuracy_wilson``, ``macro_f1``, ``pr_auc_<CLASS>`` and ``<metric>_{before,after}_t`` (the
    per-class and per-calibration keys are open, so extra keys are allowed, like the UI type's index signature).

    The projection (``screening_service._held_out``) sets only what the card block carries and drops every other key, so
    a not-yet-evaluated card still serialises to ``status``, ``text`` and ``test_access_count`` alone: a field that was
    not set is left out of the body rather than sent as a null placeholder.
    """

    model_config = ConfigDict(extra="allow")

    label: str | None = None
    rerun_count: int | None = None
    evaluated_at: str | None = None
    test_run_id: str | None = None
    subject_sha256_prefix: str | None = None
    lock_file_sha256_after_prefix: str | None = None
    member_weights_sha256_prefix: str | None = None
    n_patients: int | None = None
    n_slides: int | None = None
    n_institutions: int | None = None
    class_counts: dict[str, int] | None = None
    calibration_note: str | None = None
    comparison_note: str | None = None
    small_n_note: str | None = None
    shortcut_review: dict[str, Any] | None = None
    attention_checks: dict[str, Any] | None = None
    attention_checks_reason: str | None = None
    roc_auc: HeldOutMetricEntry | None = None
    balanced_accuracy: HeldOutMetricEntry | None = None
    accuracy: HeldOutMetricEntry | None = None
    accuracy_wilson: HeldOutMetricEntry | None = None
    macro_f1: HeldOutMetricEntry | None = None
    brier_before_t: HeldOutMetricEntry | None = None
    brier_after_t: HeldOutMetricEntry | None = None
    nll_before_t: HeldOutMetricEntry | None = None
    nll_after_t: HeldOutMetricEntry | None = None
    ece_em5_before_t: HeldOutMetricEntry | None = None
    ece_em5_after_t: HeldOutMetricEntry | None = None
    ece_ew10_before_t: HeldOutMetricEntry | None = None
    ece_ew10_after_t: HeldOutMetricEntry | None = None

    @model_serializer(mode="wrap")
    def _omit_unset_fields(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        keep = self.model_fields_set | set(HeldOutTestSummary.model_fields)
        declared = type(self).model_fields
        return {key: value for key, value in data.items() if key in keep or key not in declared}


class MetricsView(_Strict):
    cv: dict[str, Any] | None = None
    held_out_test: HeldOutTestView


class CvEstimateView(_Strict):
    """``cv_estimate`` of the card (research F3.5): the CV model-selection estimate, never a held-out result."""

    metric: str | None = None
    mean: float | None = None
    ci95: list[float] | None = None
    label: str | None = None


class ProvenanceView(_Strict):
    git_commit: str | None = None
    git_dirty: bool | None = None
    cv_run_id: str | None = None
    refit_run_id: str | None = None
    task_config_sha256: str | None = None


class ModelCardView(_Strict):
    """``model-card-view/1``: an explicit projection of the D-20 card fields. Unknown card keys are ignored, the raw
    file is never served and no 64-hex digest appears (weights are a 12-character prefix, D-20, D-38)."""

    schema_version: Literal["model-card-view/1"]
    model_id: str
    model_version: str | None = None
    created_at: str | None = None
    weights_sha256_prefix: str | None = None
    variant: str | None = None
    architecture: ArchitectureView
    encoders: list[EncoderView] = Field(default_factory=list)
    task: TaskView
    training_data: TrainingDataView | None = None
    protocol: dict[str, Any] | None = None
    metrics: MetricsView
    cv_estimate: CvEstimateView | None = None
    calibration: dict[str, Any] | None = None
    bias_checks: dict[str, Any] | None = None
    honesty_level: str | None = None
    honesty_note: str | None = None
    limitations: list[str] = Field(default_factory=list)
    provenance: ProvenanceView | None = None


class AboutDataResponse(_Strict):
    """``about-data/1`` (D-57, R-39): the TCGA acknowledgement and the GDC citation, verbatim from the Phase 6 constants."""

    schema_version: Literal["about-data/1"]
    acknowledgement: str
    gdc_citation: str


# --------------------------------------------------------------------------- screening (D-21)
class ScreeningCalibrationView(_Strict):
    """The result's ``calibration`` echo (a model fact); present only when the confidence is calibrated (R-30)."""

    method: str | None = None
    temperature: float | None = None
    source: str | None = None


class ScreeningPredictionView(_Strict):
    """The predicted subtype and its *model confidence* (D-22): never a probability of disease, severity or stage.

    ``confidence_kind`` and ``raw_probabilities`` are decided by ``model_confidence()`` alone; ``band`` is null unless
    the model card defines thresholds (R-30).
    """

    predicted_class: str
    class_names: list[str]
    class_display_names: dict[str, str]
    class_display_unverified: bool
    confidence: dict[str, float]
    predicted_confidence: float
    confidence_kind: Literal["calibrated", "uncalibrated"]
    raw_probabilities: dict[str, float] | None
    calibration: ScreeningCalibrationView | None
    band: Literal["low", "moderate", "high"] | None


class ScreeningEncoderView(_Strict):
    encoder_id: str | None = None
    license: str | None = None
    note: str | None = None


class ScreeningCvRocAucView(_Strict):
    """``cv_estimate`` of the card: the CV model-selection estimate, never a held-out result."""

    mean: float | None = None
    ci95: list[float] | None = None
    label: str | None = None


class ScreeningCardSummary(_Strict):
    """The card facts the Screening tab shows; ``calibration_method`` is a card fact, never a derived flag (R-30)."""

    model_version: str | None = None
    architecture_description: str | None = None
    encoders: list[ScreeningEncoderView]
    held_out_test_text: str | None
    cv_roc_auc: ScreeningCvRocAucView | None
    calibration_method: str | None


class ScreeningCardBlock(_Strict):
    """``available`` false carries the error code as ``reason`` (``model_card_not_found``, ``model_card_invalid`` or
    ``model_unavailable``) and no summary; a missing or broken card never fails the screening response."""

    available: bool
    reason: str | None
    summary: ScreeningCardSummary | None


class ScreeningHeatmapBlock(_Strict):
    """Heatmap availability; ``reason`` is a ``HeatmapError`` reason when ``available`` is false."""

    available: bool
    reason: str | None
    has_class_contribution: bool
    layers: list[str]
    patch_count: int | None


class ScreeningResponse(_Strict):
    schema_version: Literal["screening/1"]
    inference_id: str
    slide_id: str
    model_id: str | None
    language: Literal["en", "vi"]
    synthetic: bool
    honesty_level: str | None
    prediction: ScreeningPredictionView
    scope_text: str
    scope_source: str
    texts_version: str
    texts_sha256: str
    model_card: ScreeningCardBlock
    heatmap: ScreeningHeatmapBlock
    pipeline_version: str | None
    disclaimer: str | None
