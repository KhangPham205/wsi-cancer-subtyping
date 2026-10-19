/**
 * EN message catalogue, the source of truth (D-41). Flat dotted keys; `{name}` marks an interpolation variable.
 *
 * Variable naming rule (UI-SPEC E-1): never name a variable after a forbidden term (stage, severity, risk); the prediction step is `{step}`.
 * Safety texts (banner, scope, confidence label and so on) are NOT here: they come from the backend by key (D-45).
 */
export const en = {
  // Tabs and language
  "tabs.processing": "Processing",
  "tabs.analysis": "AI Analysis",
  "tabs.screening": "Screening",
  "tabs.aria_label": "Right panel sections",
  "lang.label": "Language",
  "lang.review_notice":
    "Vietnamese text is a draft and has not been reviewed by a medical translator (UNVERIFIED).",
  "i18n.unverified": "UNVERIFIED",
  "i18n.unverified_title": "Vietnamese text not yet reviewed by a medical translator.",

  // App header and status bar (the strings that existed before Phase 10; EN is byte-identical to them, D-42)
  "app.title": "WSI Viewer",
  "app.subtitle": "Phase 3 · Tissue, Patches & AI Analysis",
  "status.no_slide": "No slide selected",
  "status.slide": "Slide: {name}",
  "status.zoom": "Zoom: {zoom}×",

  // Slide browser and metadata panel
  "slides.title": "Slides",
  "slides.refresh_title": "Refresh slide list",
  "slides.refresh_aria": "Refresh",
  "slides.loading": "Loading slides…",
  // {path} is rendered as <code> by the component (the token is split out, never interpolated into HTML).
  "slides.empty": "No slides found. Place .svs files in {path} and restart the backend.",
  "metadata.title": "Metadata",
  "metadata.loading": "Loading metadata…",
  "metadata.select": "Select a slide to inspect.",
  "metadata.slide": "Slide",
  "metadata.width": "Width",
  "metadata.height": "Height",
  "metadata.native_levels": "Native levels",
  "metadata.mpp_x": "MPP X",
  "metadata.mpp_y": "MPP Y",
  "metadata.objective_power": "Objective power",
  "metadata.vendor": "Vendor",
  "metadata.file_size": "File size",
  "metadata.px": "{value} px",
  "metadata.pyramid": "Pyramid levels ({count})",
  "metadata.col_level": "L",
  "metadata.col_dimensions": "Dimensions",
  "metadata.col_downsample": "Downsample",

  // Viewer
  "viewer.grid_dense_hint": "zoom in to see all patches",
  "viewer.heatmap_rotated": "Heatmap hidden while the view is rotated",
  "viewer.heatmap_size_mismatch": "Heatmap size does not match the patch grid; not drawn",
  "viewer.tooltip.attention": "Rank {rank} of {n} · attention {value}",
  "viewer.tooltip.contribution": "Rank {rank} of {n} · contribution {value}",

  // Screening tab
  "screening.predicted_subtype": "Model-predicted subtype",
  "screening.class_list": "Model output classes",
  "screening.select_slide": "Select a slide",
  "screening.loading": "Loading screening…",
  "screening.load_error":
    "Could not load analysis status ({code}). Reload the page or check that the backend is running.",
  "screening.no_patch_data":
    "No saved patch data for this slide. Create patches in Processing, then run a prediction in AI Analysis.",
  "screening.no_inference": "No prediction yet. Run one in the AI Analysis tab.",
  "screening.extract_first": "Extract features first, in the AI Analysis tab.",
  "screening.stale": "Result is stale — re-run processing and prediction",
  "screening.inference_queued": "Prediction queued · {step}",
  "screening.inference_running": "Prediction running · {step}",
  // The EN UI shows the backend model_unavailable_message verbatim (D-36); this value is the documented fallback.
  "screening.no_model": "Model unavailable — training/checkpoint required.",
  "screening.card_missing": "No model card registered — performance unknown",
  "screening.card_invalid": "Model card could not be validated — performance unknown.",
  "screening.honesty_unknown": "UNKNOWN — no model card",
  "screening.honesty_meaning.trained":
    "Trained on real labelled slides. Not evidence of clinical performance.",
  "screening.honesty_meaning.synthetic": "Built from synthetic test data. Outputs carry no meaning.",
  "screening.honesty_meaning.unknown":
    "No model card is registered, so how this model was trained is unknown.",
  "screening.tag.calibrated": "calibrated",
  "screening.tag.calibrated_t": "temperature-calibrated (T = {t})",
  "screening.tag.uncalibrated": "uncalibrated softmax",
  "screening.raw_softmax": "Raw softmax",
  "screening.calibration_note": "Calibration note",
  "screening.error":
    "Screening result could not be loaded ({code}). Try again; if it keeps failing, check the backend log.",
  "screening.texts_unavailable": "Safety texts could not be loaded — screening output hidden.",
  "screening.texts_unavailable_hint": "Reload the page; if it persists, check the backend log.",

  // Heatmap
  "heatmap.title": "Attention heatmap",
  "heatmap.toggle": "Show heatmap on slide",
  "heatmap.layer": "Layer",
  "heatmap.layer.attention": "Attention",
  "heatmap.layer.contribution": "Contribution to {class}",
  "heatmap.norm": "Scale",
  "heatmap.norm.rank": "Rank (relative)",
  "heatmap.norm.linear": "Linear",
  "heatmap.norm_fixed_hint": "Contribution layers always use a fixed symmetric scale.",
  "heatmap.opacity": "Opacity",
  "heatmap.top_pct": "Show top",
  "heatmap.outlines": "Outline top patches",
  "heatmap.legend.low": "Lower",
  "heatmap.legend.high": "Higher",
  "heatmap.legend.pos": "Supports {class}",
  "heatmap.legend.neg": "Supports the other class",
  "heatmap.legend.neg_multiclass": "Supports other classes",
  "heatmap.legend.norm_rank": "Rank within this slide",
  "heatmap.legend.norm_linear": "Linear scale",
  "heatmap.legend.norm_symmetric": "Symmetric linear scale",
  "heatmap.stats":
    "Effective patches {n_eff} of {n} · the top 10% of patches hold {mass} of attention",
  "heatmap.near_uniform":
    "Attention is nearly uniform on this slide, so the map separates regions only weakly. This is a display heuristic, not a validated test.",
  "heatmap.unavailable": "Heatmap unavailable ({reason})",
  "heatmap.reason.attention_missing": "no attention data was saved for this prediction",
  "heatmap.reason.attention_invalid": "the saved attention data failed validation",
  "heatmap.reason.manifest_missing": "the patch manifest is missing",
  "heatmap.reason.manifest_mismatch": "attention does not match the patch manifest",
  "heatmap.reason.grid_misaligned": "patch positions do not form a regular grid",
  "heatmap.reason.no_class_contribution": "this result has no per-class contribution layer",
  "heatmap.loading": "Loading heatmap…",
  "heatmap.image_error": "Heatmap image could not be loaded. Switch the heatmap off and on to retry.",

  // Patch gallery
  "gallery.title": "Most attended patches",
  "gallery.least": "Least attended patches",
  "gallery.least_overlap_note":
    "This slide has few patches, so some tiles here can also appear in the most attended list.",
  "gallery.tile_alt": "Patch rank {rank} of {n}",
  "gallery.rank_pct": "top {pct}",
  "gallery.coords": "x {x}, y {y}",
  "gallery.supports_tab": "Most {class}-supporting",
  "gallery.show_in_viewer": "Show in viewer",
  "gallery.image_unavailable": "Patch image unavailable",

  // Slide overview
  "overview.original": "Original",
  "overview.heatmap": "Heatmap",
  "overview.alt.original": "Slide overview",
  "overview.alt.heatmap": "Slide overview with attention heatmap",
  "overview.unavailable": "Overview unavailable",

  // Model card
  "modelcard.title": "Model card",
  "modelcard.card_statement": "Model card statement",
  "modelcard.license_nc": "Non-commercial licence: CC-BY-NC-4.0",
  "modelcard.na": "n/a",
  "modelcard.loading": "Loading model card…",
  "modelcard.metrics.name": "Metric",
  "modelcard.metrics.value": "Value",
  "modelcard.ci95": "95% CI",
  "modelcard.held_out.not_evaluated": "not yet evaluated",
  "modelcard.held_out.evaluated": "evaluated",
  "modelcard.row.version": "Version",
  "modelcard.row.architecture": "Architecture",
  "modelcard.row.encoders": "Encoders",
  "modelcard.row.training_data": "Training data",
  "modelcard.row.patients": "Patients",
  "modelcard.row.slides": "Slides",
  "modelcard.row.institutions": "Institutions",
  "modelcard.row.cv_roc_auc": "CV ROC-AUC",
  "modelcard.row.held_out_test": "Held-out test",
  "modelcard.row.calibration": "Calibration",
  "modelcard.row.limitations": "Limitations",
  "modelcard.row.protocol": "Protocol",
  "modelcard.row.provenance": "Provenance",
  "modelcard.row.weights_sha": "Weights SHA-256 (first 12)",
  "modelcard.row.label_source": "Label source",

  // About data
  "about.title": "About data",
  "about.ack": "Acknowledgement",
  "about.citation": "Citation",
  "about.loading": "Loading…",
  "about.error": "About-data text could not be loaded. Reload to retry.",

  // Backend error codes (problem first, then what to do next)
  "error.unknown": "Something went wrong ({code}). Try again.",
  "error.inference_not_found":
    "No saved prediction was found for this slide. Run a prediction in the AI Analysis tab.",
  "error.slide_not_found": "This slide was not found. Reload the slide list and select it again.",
  "error.model_unavailable": "Model unavailable — training/checkpoint required.",
  "error.patch_not_found":
    "That patch was not found in the saved patch data. Re-run processing for this slide.",
  "error.stale_inference": "Result is stale — re-run processing and prediction",
  "error.heatmap_unavailable":
    "The heatmap could not be built for this prediction. Re-run the prediction in the AI Analysis tab.",
  "error.invalid_heatmap_params":
    "Those heatmap settings are not valid. Reset the heatmap controls and try again.",
  "error.model_card_not_found": "No model card registered — performance unknown",
  "error.model_card_invalid": "Model card could not be validated — performance unknown.",
  "error.invalid_id": "That identifier is not valid. Reload the page and select the slide again.",
} as const;

export type MessageKey = keyof typeof en;
