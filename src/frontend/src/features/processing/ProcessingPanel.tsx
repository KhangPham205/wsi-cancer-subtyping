import { useState, useCallback, useEffect } from "react";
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
      setError(e instanceof Error ? e.message : "Tissue detection failed.");
    } finally {
      setBusy(false);
    }
  }, [slideId, onMaskGenerated]);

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
      setError(e instanceof Error ? e.message : "Grid preview failed.");
    } finally {
      setBusy(false);
    }
  }, [slideId, slideMetadata, roi, maskMetadata, onPatchGridChange]);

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
      setError(e instanceof Error ? e.message : "Extraction failed.");
    } finally {
      setBusy(false);
    }
  }, [slideId, slideMetadata, roi, maskMetadata, onExtractionSaved]);

  const hasMpp = slideMetadata?.mpp_x != null && slideMetadata?.mpp_y != null;

  return (
    <div className="processing-panel" data-testid="processing-panel">
      <h2>Image Processing</h2>

      {error && <div className="error" data-testid="processing-error">{error}</div>}

      {/* ---- Tissue Detection ---- */}
      <section className="processing-section">
        <h3>Tissue Detection</h3>
        <button
          onClick={handleRunTissueDetection}
          disabled={!slideId || busy}
          className="processing-btn"
          data-testid="run-tissue-detection"
        >
          {busy ? "Running…" : "Run Tissue Detection"}
        </button>

        {maskMetadata && (
          <div className="processing-info" data-testid="tissue-mask-info">
            <div className="processing-stat">
              <span className="muted">Tissue fraction:</span>{" "}
              <span data-testid="tissue-fraction">{(maskMetadata.tissue_fraction * 100).toFixed(1)}%</span>
            </div>
            <div className="processing-stat">
              <span className="muted">Mask size:</span> {maskMetadata.mask_width}×{maskMetadata.mask_height}
            </div>
            <div className="processing-stat">
              <span className="muted">Algorithm:</span> {maskMetadata.algorithm_name} v{maskMetadata.algorithm_version}
            </div>
            <label className="processing-label">
              <input
                type="checkbox"
                checked={showOverlay}
                onChange={(e) => onShowOverlayChange(e.target.checked)}
                data-testid="show-overlay"
              />
              Show overlay
            </label>
            {showOverlay && (
              <label className="processing-label">
                Opacity: {overlayOpacity.toFixed(2)}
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
        <h3>ROI Selection</h3>
        <div className="processing-mode-toggle">
          <button
            className={interactionMode === "navigate" ? "processing-btn--active" : "processing-btn"}
            onClick={() => onInteractionModeChange("navigate")}
            data-testid="mode-navigate"
          >
            Navigate
          </button>
          <button
            className={interactionMode === "roi" ? "processing-btn--active" : "processing-btn"}
            onClick={() => onInteractionModeChange("roi")}
            data-testid="mode-roi"
          >
            Select ROI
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
              Clear ROI
            </button>
          </div>
        ) : (
          <div className="muted">No ROI selected. Switch to ROI mode and drag.</div>
        )}
      </section>

      {/* ---- Patch Extraction ---- */}
      <section className="processing-section">
        <h3>Patch Extraction</h3>
        <div className="processing-info">
          <div className="processing-stat">
            <span className="muted">Resolution:</span>{" "}
            {hasMpp ? `target MPP (slide: ${slideMetadata?.mpp_x} µm/px)` : "native level 0 (no MPP)"}
          </div>
          <div className="processing-stat">
            <span className="muted">Output:</span> 256×256 px
          </div>
          {!hasMpp && (
            <div className="muted" data-testid="mpp-warning">
              No MPP metadata — using native-level fallback.
            </div>
          )}
        </div>
        <button
          onClick={handlePreviewGrid}
          disabled={!slideId || busy}
          className="processing-btn"
          data-testid="preview-grid"
        >
          Preview Grid
        </button>
        <button
          onClick={handleExtract}
          disabled={!slideId || busy}
          className="processing-btn"
          data-testid="extract-patches"
        >
          Extract & Save
        </button>

        {patchGrid && (
          <div className="processing-info" data-testid="patch-grid-info">
            <div className="processing-stat">
              <span className="muted">Candidates:</span> {patchGrid.total_candidates}
            </div>
            <div className="processing-stat">
              <span className="muted">Accepted:</span>{" "}
              <span data-testid="accepted-count">{patchGrid.accepted_count}</span>
            </div>
            <div className="processing-stat">
              <span className="muted">Rejected:</span> {patchGrid.rejected_count}
            </div>
            {patchGrid.truncated && <div className="muted">⚠ Grid truncated in response.</div>}
            <label className="processing-label">
              <input
                type="checkbox"
                checked={showPatchGrid}
                onChange={(e) => onShowPatchGridChange(e.target.checked)}
                data-testid="show-patch-grid"
              />
              Show patch grid
            </label>
          </div>
        )}

        {extractionResult && (
          <div className="processing-info" data-testid="extraction-result">
            <div className="processing-stat">
              <span className="muted">Saved:</span> {extractionResult.patch_count} patches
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
          <h3>Patch Preview</h3>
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
                alt={`Patch ${selectedPatch.patch_id}`}
                className="patch-preview__img"
              />
              <div className="processing-info">
                <div className="processing-stat">
                  <span className="muted">Position:</span> ({selectedPatch.x_level0}, {selectedPatch.y_level0})
                </div>
                <div className="processing-stat">
                  <span className="muted">Footprint:</span> {selectedPatch.width_level0}×{selectedPatch.height_level0} lvl0
                </div>
                <div className="processing-stat">
                  <span className="muted">Output:</span> {selectedPatch.output_width}×{selectedPatch.output_height} px
                </div>
                <div className="processing-stat">
                  <span className="muted">Tissue:</span> {(selectedPatch.estimated_tissue_fraction * 100).toFixed(1)}%
                </div>
                <div className="processing-stat">
                  <span className="muted">Native level:</span> {selectedPatch.native_level}
                </div>
                {selectedPatch.target_mpp_x == null && (
                  <div className="muted" data-testid="patch-native-fallback">
                    Native-level fallback (no target MPP)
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
