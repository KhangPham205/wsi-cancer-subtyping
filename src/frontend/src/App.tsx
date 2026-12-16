import { useCallback, useMemo, useRef, useState } from "react";
import { SlideBrowser } from "./features/slide-browser/SlideBrowser";
import { useSlides } from "./features/slide-browser/useSlides";
import { WSIViewer } from "./features/wsi-viewer/WSIViewer";
import type { ViewerFocusRegion, ViewerHeatmap, ViewerHighlight } from "./features/wsi-viewer/WSIViewer";
import type { Level0Rect } from "./features/wsi-viewer/heatmapLayer";
import { MetadataPanel } from "./features/slide-metadata/MetadataPanel";
import { useSlideMetadata } from "./features/slide-metadata/useSlideMetadata";
import { ProcessingPanel } from "./features/processing/ProcessingPanel";
import { AnalysisPanel } from "./features/analysis/AnalysisPanel";
import { StatusBar } from "./components/StatusBar";
import { RIGHT_TAB_STORAGE_KEY, Tabs } from "./components/Tabs";
import { WorkflowStepper } from "./features/workflow/WorkflowStepper";
import type { WorkflowTabId } from "./features/workflow/WorkflowStepper";
import { ScreeningTab } from "./features/screening/ScreeningTab";
import { AssistantSection } from "./features/assistant/AssistantSection";
import { EvidenceDrawer } from "./features/assistant/EvidenceDrawer";
import { EvidenceDrawerProvider } from "./features/assistant/EvidenceDrawerContext";
import { safeStops } from "./features/screening/HeatmapControls";
import type { AnalysisSelection } from "./features/screening/screeningState";
import { useScreeningTabData } from "./features/screening/useScreeningTabData";
import { LanguageReviewNotice, LanguageToggle, safetyText, useT } from "./i18n";
import type { TissueMaskMetadata, PatchGridPreviewResponse, ROISpec } from "./services/api";

/**
 * The selection shown until AnalysisPanel reports one for the current slide. A stale one is never used, so no old result leaks:
 * both the reported slide id and the status payload's own slide_id must equal the selected slide (CR-FE-01).
 */
function emptySelection(slideId: string | null): AnalysisSelection {
  return {
    slideId,
    status: null,
    loadError: null,
    extraction: null,
    model: null,
    result: null,
    activeInferenceJob: null,
    featureCacheReady: false,
  };
}

export function App() {
  const t = useT();
  const { slides, loading, error, refresh } = useSlides();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const { metadata, loading: metaLoading, error: metaError } = useSlideMetadata(selectedId);
  const [viewerError, setViewerError] = useState<string | null>(null);
  const [viewerZoom, setViewerZoom] = useState<number | null>(null);

  // Phase 2 state.
  const [interactionMode, setInteractionMode] = useState<"navigate" | "roi">("navigate");
  const [roi, setRoi] = useState<ROISpec | null>(null);
  const [maskMetadata, setMaskMetadata] = useState<TissueMaskMetadata | null>(null);
  const [showOverlay, setShowOverlay] = useState(true);
  const [overlayOpacity, setOverlayOpacity] = useState(0.4);
  const [patchGrid, setPatchGrid] = useState<PatchGridPreviewResponse | null>(null);
  const [showPatchGrid, setShowPatchGrid] = useState(false);

  // Phase 3: bump to make the AI Analysis panel reload after Phase 2 persists patches.
  const [analysisRefreshKey, setAnalysisRefreshKey] = useState(0);

  // Phase 10 (D-33, D-34): the AnalysisPanel selection is lifted here once; the Screening tab and the viewer's heatmap layer
  // both read it, so there is no second polling loop. The gallery's "Show in viewer" request is a region plus a nonce.
  const [reportedSelection, setReportedSelection] = useState<AnalysisSelection | null>(null);
  const [focusRegion, setFocusRegion] = useState<ViewerFocusRegion | null>(null);
  const focusNonceRef = useRef(0);
  const selection = useMemo(
    () =>
      reportedSelection !== null &&
      reportedSelection.slideId === selectedId &&
      (reportedSelection.status === null || reportedSelection.status.slide_id === selectedId)
        ? reportedSelection
        : emptySelection(selectedId),
    [reportedSelection, selectedId],
  );
  const screeningData = useScreeningTabData(selection);
  const { view: screeningView, texts: safetyTexts, summary: attentionSummary, heatmap: heatmapController } = screeningData;

  const handleShowInViewer = useCallback((rect: Level0Rect) => {
    focusNonceRef.current += 1;
    setFocusRegion({ ...rect, nonce: focusNonceRef.current });
  }, []);

  // The heatmap is drawn only for a fresh, ready, shown result whose PNG is decoded and only together with its caption (R-19, D-28):
  // without the heatmap_caption safety text nothing is passed, so a heatmap can never appear without its caption.
  const heatmapCaption = safetyText(safetyTexts, "heatmap_caption");
  const heatmapImage = heatmapController.image;
  const viewerHeatmap: ViewerHeatmap | null = useMemo(() => {
    if (
      !heatmapController.state.enabled ||
      heatmapImage === null ||
      screeningView.state !== "ready" ||
      screeningView.heatmap !== "shown" ||
      attentionSummary === null ||
      heatmapCaption === null ||
      heatmapCaption.length === 0
    ) {
      return null;
    }
    const contribution = heatmapController.state.layer !== "attention";
    const legend = contribution ? attentionSummary.legend.contribution : attentionSummary.legend.attention;
    return {
      image: heatmapImage,
      grid: attentionSummary.grid,
      opacity: heatmapController.state.opacity,
      caption: heatmapCaption,
      synthetic: screeningView.synthetic,
      legend: safeStops(legend),
      syntheticLabel: safetyText(safetyTexts, "synthetic_watermark") ?? undefined,
    };
  }, [heatmapController.state, heatmapImage, screeningView, attentionSummary, heatmapCaption, safetyTexts]);

  // Outlines: with a drawn heatmap all of them (the focused one emphasised); without one only the patch the gallery sent to the
  // viewer, so the user can see where "Show in viewer" went (D-31).
  const heatmapHighlights = heatmapController.highlights;
  const viewerHighlights: ViewerHighlight[] = useMemo(() => {
    if (screeningView.state !== "ready") {
      return [];
    }
    const shown = viewerHeatmap !== null ? heatmapHighlights : heatmapHighlights.filter((h) => h.focused);
    return shown.map((h) => ({
      rank: h.rank,
      x: h.rect.x,
      y: h.rect.y,
      w: h.rect.width,
      h: h.rect.height,
      focused: h.focused,
    }));
  }, [screeningView.state, viewerHeatmap, heatmapHighlights]);

  // 20E-01 U3: the workflow stepper above the right-panel tabs (driven by the lifted selection,
  // no new polling). A step click sends a tab request with a fresh nonce; Tabs stays uncontrolled.
  const [tabRequest, setTabRequest] = useState<{ id: string; nonce: number } | null>(null);
  const goToTab = useCallback((id: WorkflowTabId) => {
    setTabRequest((prev) => ({ id, nonce: (prev?.nonce ?? 0) + 1 }));
  }, []);
  const tissueDone =
    maskMetadata !== null || (selection.status?.patch_extractions.length ?? 0) > 0;

  // Clear processing state on slide change.
  const handleSlideSelect = (id: string | null) => {
    setSelectedId(id);
    setFocusRegion(null);
    setRoi(null);
    setMaskMetadata(null);
    setPatchGrid(null);
    setInteractionMode("navigate");
  };

  const slideMetaForProcessing = metadata
    ? { mpp_x: metadata.mpp_x, mpp_y: metadata.mpp_y, width: metadata.width, height: metadata.height }
    : null;

  const overlayUrl = maskMetadata && showOverlay && selectedId
    ? `/api/slides/${encodeURIComponent(selectedId)}/tissue-mask/${encodeURIComponent(maskMetadata.mask_id)}/overlay`
    : null;

  return (
    <div className="app">
      <header className="app__header">
        <h1>{t("app.title")}</h1>
        <span className="app__subtitle">{t("app.subtitle")}</span>
        <LanguageToggle />
      </header>
      <LanguageReviewNotice />

      <div className="app__body">
        <EvidenceDrawerProvider>
        <SlideBrowser
          slides={slides}
          loading={loading}
          error={error}
          selectedId={selectedId}
          onSelect={handleSlideSelect}
          onRefresh={refresh}
        />
        <main className="app__main">
          <WSIViewer
            slideId={selectedId}
            onError={setViewerError}
            onZoom={setViewerZoom}
            tissueOverlayUrl={overlayUrl}
            overlayOpacity={overlayOpacity}
            interactionMode={interactionMode}
            onROISelect={setRoi}
            roi={roi}
            patchGrid={patchGrid?.patches ?? null}
            showPatchGrid={showPatchGrid}
            heatmap={viewerHeatmap}
            highlights={viewerHighlights}
            focusRegion={focusRegion}
            heatmapTooltip={heatmapController.tooltip}
          />
          <EvidenceDrawer />
        </main>
        <div className="app__right">
          <WorkflowStepper
            selection={selection}
            tissueDone={tissueDone}
            reviewState={screeningView.state}
            onGo={goToTab}
          />
          <Tabs
            storageKey={RIGHT_TAB_STORAGE_KEY}
            defaultId="processing"
            ariaLabel={t("tabs.aria_label")}
            selectRequest={tabRequest}
            tabs={[
              {
                id: "processing",
                label: t("tabs.processing"),
                panel: (
                  <>
                    <ProcessingPanel
                      slideId={selectedId}
                      slideMetadata={slideMetaForProcessing}
                      roi={roi}
                      onROIClear={() => setRoi(null)}
                      interactionMode={interactionMode}
                      onInteractionModeChange={setInteractionMode}
                      maskMetadata={maskMetadata}
                      onMaskGenerated={setMaskMetadata}
                      showOverlay={showOverlay}
                      onShowOverlayChange={setShowOverlay}
                      overlayOpacity={overlayOpacity}
                      onOverlayOpacityChange={setOverlayOpacity}
                      patchGrid={patchGrid}
                      onPatchGridChange={setPatchGrid}
                      showPatchGrid={showPatchGrid}
                      onShowPatchGridChange={setShowPatchGrid}
                      onExtractionSaved={() => setAnalysisRefreshKey((k) => k + 1)}
                    />
                    <MetadataPanel metadata={metadata} loading={metaLoading} error={metaError} />
                  </>
                ),
              },
              {
                id: "analysis",
                label: t("tabs.analysis"),
                panel: (
                  <AnalysisPanel
                    slideId={selectedId}
                    refreshKey={analysisRefreshKey}
                    onSelectionChange={setReportedSelection}
                  />
                ),
              },
              {
                id: "screening",
                label: t("tabs.screening"),
                panel: (
                  <ScreeningTab
                    selection={selection}
                    data={screeningData}
                    onShowInViewer={handleShowInViewer}
                    assistantSlot={
                      <AssistantSection
                        inferenceId={selection.result?.inference_id ?? null}
                        slideId={selectedId}
                        screening={screeningData.screening}
                        modelAvailable={selection.model?.status === "available"}
                      />
                    }
                  />
                ),
              },
            ]}
          />
        </div>
        </EvidenceDrawerProvider>
      </div>

      <StatusBar
        selectedId={selectedId}
        slides={slides}
        viewerError={viewerError}
        zoom={viewerZoom}
      />
    </div>
  );
}
