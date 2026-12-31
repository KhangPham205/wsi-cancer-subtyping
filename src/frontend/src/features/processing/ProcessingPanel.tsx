import { useState, useCallback, useEffect } from "react";
import { formatNumber, formatPercent, useLang, useT } from "../../i18n";
import type { Lang, TranslateFn } from "../../i18n";
import type {
  TissueMaskMetadata,
  PatchGridPreviewResponse,
  PatchExtractionResponse,
  PatchRecordSummary,
  ROISpec,
} from "../../services/api";
import {
  generateTissueMask,
  previewPatchGrid,
  extractPatches,
  getPatchPreviewUrl,
} from "../../services/api";

interface ProcessingPanelProps {
  slideId: string | null;
  slideMetadata: { mpp_x: number | null; mpp_y: number | null; width: number; height: number } | null;
  roi: ROISpec | null;
  onROIClear: () => void;
  interactionMode: "navigate" | "roi";
  onInteractionModeChange: (mode: "navigate" | "roi") => void;
  // Mask state (lifted to App for viewer overlay)
  maskMetadata: TissueMaskMetadata | null;
  onMaskGenerated: (mask: TissueMaskMetadata | null) => void;
  showOverlay: boolean;
  onShowOverlayChange: (show: boolean) => void;
  overlayOpacity: number;
  onOverlayOpacityChange: (opacity: number) => void;
  // Patch grid state
  patchGrid: PatchGridPreviewResponse | null;
  onPatchGridChange: (grid: PatchGridPreviewResponse | null) => void;
  showPatchGrid: boolean;
  onShowPatchGridChange: (show: boolean) => void;
  // Phase 3: notify the AI Analysis panel that a manifest was persisted.
  onExtractionSaved?: (extractionId: string) => void;
}

/** A probability-like fraction in the UI language; a value outside [0, 1] reads n/a instead of throwing (D-43). */
function fractionText(v: number, lang: Lang, t: TranslateFn): string {
  try {
    return formatPercent(v, lang, 1);
  } catch {
    return t("processing.na");
  }
}

export function ProcessingPanel({
  slideId,
  slideMetadata,
  roi,
  onROIClear,
  interactionMode,
  onInteractionModeChange,
  maskMetadata,
  onMaskGenerated,
  showOverlay,
  onShowOverlayChange,
  overlayOpacity,
  onOverlayOpacityChange,
  patchGrid,
  onPatchGridChange,
  showPatchGrid,
  onShowPatchGridChange,
  onExtractionSaved,
}: ProcessingPanelProps) {
  const t = useT();
  const [lang] = useLang();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [extractionResult, setExtractionResult] = useState<PatchExtractionResponse | null>(null);
  const [selectedPatch, setSelectedPatch] = useState<PatchRecordSummary | null>(null);

  // Clear state on slide change.
  useEffect(() => {
    onMaskGenerated(null);
    onPatchGridChange(null);
    setExtractionResult(null);
    setSelectedPatch(null);
    setError(null);
  }, [slideId]);

  // ---- tissue detection ----
  const handleRunTissueDetection = useCallback(async () => {
    if (!slideId) return;
    setBusy(true);
    setError(null);
    try {
      const mask = await generateTissueMask(slideId);
      onMaskGenerated(mask);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("processing.tissue.failed"));
    } finally {
      setBusy(false);
    }
  }, [slideId, onMaskGenerated, t]);

  // ---- patch grid preview ----
  const handlePreviewGrid = useCallback(async () => {
    if (!slideId) return;
    setBusy(true);
    setError(null);
    try {
      const hasMpp = slideMetadata?.mpp_x != null && slideMetadata?.mpp_y != null;
      const response = await previewPatchGrid(slideId, {
        extraction: hasMpp
          ? { resolution_mode: "target_mpp", target_mpp_x: 0.5, target_mpp_y: 0.5, min_tissue_fraction: 0.1 }
          : { resolution_mode: "native_level", native_level: 0, min_tissue_fraction: 0.1 },
        roi: roi ?? undefined,
        tissue_mask_id: maskMetadata?.mask_id ?? undefined,
      });
      onPatchGridChange(response);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("processing.patch.preview_failed"));
    } finally {
      setBusy(false);
    }
  }, [slideId, slideMetadata, roi, maskMetadata, onPatchGridChange, t]);

  // ---- persistent extraction ----
  const handleExtract = useCallback(async () => {
    if (!slideId) return;
    setBusy(true);
    setError(null);
    try {
      const hasMpp = slideMetadata?.mpp_x != null && slideMetadata?.mpp_y != null;
      const result = await extractPatches(slideId, {
        extraction: hasMpp
          ? { resolution_mode: "target_mpp", target_mpp_x: 0.5, target_mpp_y: 0.5, min_tissue_fraction: 0.1 }
          : { resolution_mode: "native_level", native_level: 0, min_tissue_fraction: 0.1 },
        roi: roi ?? undefined,
        tissue_mask_id: maskMetadata?.mask_id ?? undefined,
      });
      setExtractionResult(result);
      onExtractionSaved?.(result.extraction_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : t("processing.patch.extract_failed"));
    } finally {
      setBusy(false);
    }
  }, [slideId, slideMetadata, roi, maskMetadata, onExtractionSaved, t]);

  const hasMpp = slideMetadata?.mpp_x != null && slideMetadata?.mpp_y != null;

  return (
    <div className="processing-panel" data-testid="processing-panel">
      <h2>{t("processing.title")}</h2>

      {error && <div className="error" data-testid="processing-error">{error}</div>}

      {/* ---- Tissue Detection ---- */}
      <section className="processing-section">
        <h3>{t("processing.tissue.title")}</h3>
        <button
          onClick={handleRunTissueDetection}
          disabled={!slideId || busy}
          className="processing-btn"
          data-testid="run-tissue-detection"
        >
          {busy ? t("processing.running") : t("processing.tissue.run")}
        </button>

        {maskMetadata && (
          <div className="processing-info" data-testid="tissue-mask-info">
            <div className="processing-stat">
              <span className="muted">{t("processing.tissue.fraction")}</span>{" "}
              <span data-testid="tissue-fraction">{fractionText(maskMetadata.tissue_fraction, lang, t)}</span>
            </div>
            <div className="processing-stat">
              <span className="muted">{t("processing.tissue.mask_size")}</span> {maskMetadata.mask_width}×{maskMetadata.mask_height}
            </div>
            <div className="processing-stat">
              <span className="muted">{t("processing.tissue.algorithm")}</span> {maskMetadata.algorithm_name} v{maskMetadata.algorithm_version}
            </div>
            <label className="processing-label">
              <input
                type="checkbox"
                checked={showOverlay}
                onChange={(e) => onShowOverlayChange(e.target.checked)}
                data-testid="show-overlay"
              />
              {t("processing.tissue.show_overlay")}
            </label>
            {showOverlay && (
              <label className="processing-label">
                {t("processing.tissue.opacity", {
                  value: formatNumber(overlayOpacity, lang, { fractionDigits: 2, grouping: false }),
                })}
                <input
                  type="range"
                  min="0"
                  max="1"
                  step="0.05"
                  value={overlayOpacity}
                  onChange={(e) => onOverlayOpacityChange(parseFloat(e.target.value))}
                  data-testid="overlay-opacity"
                />
              </label>
            )}
          </div>
        )}
      </section>

      {/* ---- ROI Selection ---- */}
      <section className="processing-section">
        <h3>{t("processing.roi.title")}</h3>
        <div className="processing-mode-toggle">
          <button
            className={interactionMode === "navigate" ? "processing-btn processing-btn--active" : "processing-btn"}
            onClick={() => onInteractionModeChange("navigate")}
            data-testid="mode-navigate"
          >
            {t("processing.roi.navigate")}
          </button>
          <button
            className={interactionMode === "roi" ? "processing-btn processing-btn--active" : "processing-btn"}
            onClick={() => onInteractionModeChange("roi")}
            data-testid="mode-roi"
          >
            {t("processing.roi.select")}
          </button>
        </div>
        {roi ? (
          <div className="processing-info" data-testid="roi-info">
            <div className="processing-stat">
              <span className="muted">x:</span> {roi.x} <span className="muted">y:</span> {roi.y}
            </div>
            <div className="processing-stat">
              <span className="muted">w:</span> {roi.width} <span className="muted">h:</span> {roi.height}
            </div>
            <button onClick={onROIClear} className="processing-btn" data-testid="clear-roi">
              {t("processing.roi.clear")}
            </button>
          </div>
        ) : (
          <div className="muted">{t("processing.roi.none")}</div>
        )}
      </section>

      {/* ---- Patch Extraction ---- */}
      <section className="processing-section">
        <h3>{t("processing.patch.title")}</h3>
        <div className="processing-info">
          <div className="processing-stat">
            <span className="muted">{t("processing.patch.resolution")}</span>{" "}
            {hasMpp
              ? t("processing.patch.resolution_mpp", { mpp: String(slideMetadata?.mpp_x) })
              : t("processing.patch.resolution_native")}
          </div>
          <div className="processing-stat">
            <span className="muted">{t("processing.patch.output")}</span>{" "}
            {t("processing.patch.output_value", { w: 256, h: 256 })}
          </div>
          {!hasMpp && (
            <div className="muted" data-testid="mpp-warning">
              {t("processing.patch.no_mpp")}
            </div>
          )}
        </div>
        <button
          onClick={handlePreviewGrid}
          disabled={!slideId || busy}
          className="processing-btn"
          data-testid="preview-grid"
        >
          {t("processing.patch.preview_grid")}
        </button>
        <button
          onClick={handleExtract}
          disabled={!slideId || busy}
          className="processing-btn"
          data-testid="extract-patches"
        >
          {t("processing.patch.extract")}
        </button>

        {patchGrid && (
          <div className="processing-info" data-testid="patch-grid-info">
            <div className="processing-stat">
              <span className="muted">{t("processing.patch.candidates")}</span> {patchGrid.total_candidates}
            </div>
            <div className="processing-stat">
              <span className="muted">{t("processing.patch.accepted")}</span>{" "}
              <span data-testid="accepted-count">{patchGrid.accepted_count}</span>
            </div>
            <div className="processing-stat">
              <span className="muted">{t("processing.patch.rejected")}</span> {patchGrid.rejected_count}
            </div>
            {patchGrid.truncated && <div className="muted">{t("processing.patch.truncated")}</div>}
            <label className="processing-label">
              <input
                type="checkbox"
                checked={showPatchGrid}
                onChange={(e) => onShowPatchGridChange(e.target.checked)}
                data-testid="show-patch-grid"
              />
              {t("processing.patch.show_grid")}
            </label>
          </div>
        )}

        {extractionResult && (
          <div className="processing-info" data-testid="extraction-result">
            <div className="processing-stat">
              <span className="muted">{t("processing.patch.saved")}</span>{" "}
              {t("processing.patch.saved_count", { count: extractionResult.patch_count })}
            </div>
            <div className="processing-stat">
              <code>{extractionResult.extraction_id}</code>
            </div>
          </div>
        )}
      </section>

      {/* ---- Patch Preview ---- */}
      {patchGrid && patchGrid.patches.length > 0 && (
        <section className="processing-section">
          <h3>{t("processing.preview.title")}</h3>
          <div className="patch-preview-list">
            {patchGrid.patches.slice(0, 20).map((p) => (
              <button
                key={p.patch_id}
                className={selectedPatch?.patch_id === p.patch_id ? "patch-thumb--selected" : "patch-thumb"}
                onClick={() => setSelectedPatch(p)}
                data-testid={`patch-thumb-${p.patch_id}`}
              >
                {p.patch_id}
              </button>
            ))}
          </div>
          {selectedPatch && slideId && patchGrid && (
            <div className="patch-preview" data-testid="patch-preview">
              <img
                src={getPatchPreviewUrl(slideId, patchGrid.extraction_id, selectedPatch.patch_id)}
                alt={t("processing.preview.alt", { id: selectedPatch.patch_id })}
                className="patch-preview__img"
              />
              <div className="processing-info">
                <div className="processing-stat">
                  <span className="muted">{t("processing.preview.position")}</span> ({selectedPatch.x_level0}, {selectedPatch.y_level0})
                </div>
                <div className="processing-stat">
                  <span className="muted">{t("processing.preview.footprint")}</span>{" "}
                  {t("processing.preview.footprint_value", { w: selectedPatch.width_level0, h: selectedPatch.height_level0 })}
                </div>
                <div className="processing-stat">
                  <span className="muted">{t("processing.patch.output")}</span>{" "}
                  {t("processing.patch.output_value", { w: selectedPatch.output_width, h: selectedPatch.output_height })}
                </div>
                <div className="processing-stat">
                  <span className="muted">{t("processing.preview.tissue")}</span>{" "}
                  {fractionText(selectedPatch.estimated_tissue_fraction, lang, t)}
                </div>
                <div className="processing-stat">
                  <span className="muted">{t("processing.preview.native_level")}</span> {selectedPatch.native_level}
                </div>
                {selectedPatch.target_mpp_x == null && (
                  <div className="muted" data-testid="patch-native-fallback">
                    {t("processing.preview.native_fallback")}
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
