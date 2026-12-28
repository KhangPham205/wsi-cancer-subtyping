import { useCallback, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { WSIViewer } from "../features/wsi-viewer/WSIViewer";
import type { ViewerFocusRegion, ViewerHeatmap, ViewerHighlight } from "../features/wsi-viewer/WSIViewer";
import type { Level0Rect } from "../features/wsi-viewer/heatmapLayer";
import { MetadataPanel } from "../features/slide-metadata/MetadataPanel";
import { useSlideMetadata } from "../features/slide-metadata/useSlideMetadata";
import { ProcessingPanel } from "../features/processing/ProcessingPanel";
import { AnalyzeCard } from "../features/analysis/AnalyzeCard";
import { AnalysisPanel } from "../features/analysis/AnalysisPanel";
import { StatusBar } from "../components/StatusBar";
import { AppHeader } from "../components/AppHeader";
import { Tabs } from "../components/Tabs";
import { usePageHeading } from "../components/usePageHeading";
import { WorkflowStepper } from "../features/workflow/WorkflowStepper";
import { ScreeningTab } from "../features/screening/ScreeningTab";
import { AssistantProvider, AssistantSection, ReportSection } from "../features/assistant/AssistantSection";
import { EvidenceDrawer } from "../features/assistant/EvidenceDrawer";
import { EvidenceDrawerProvider } from "../features/assistant/EvidenceDrawerContext";
import { safeStops } from "../features/screening/HeatmapControls";
import type { AnalysisSelection } from "../features/screening/screeningState";
import { useScreeningTabData } from "../features/screening/useScreeningTabData";
import { safetyText, useT } from "../i18n";
import { LIBRARY_PATH, MODEL_PARAM, slidePath } from "../routes";
import type { ResultSection, WorkspaceView } from "../routes";
import { NotFoundPage } from "./NotFoundPage";
import type { TissueMaskMetadata, PatchGridPreviewResponse, ROISpec } from "../services/api";

/**
 * The selection shown until AnalysisPanel reports one for the current slide. A stale one is never used, so no old result leaks:
 * both the reported slide id and the status payload's own slide_id must equal the selected slide (CR-FE-01).
 */
function emptySelection(slideId: string): AnalysisSelection {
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

/** `/slides/:slideId/:view?`: one slide. Mounted with `key={slideId}`, so all state below belongs to that slide. */
export function SlideWorkspace({ slideId, view, section }: { slideId: string; view: WorkspaceView; section: ResultSection }) {
  const t = useT();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const { metadata, loading: metaLoading, error: metaError, notFound } = useSlideMetadata(slideId);
  const slideName = metadata?.display_name ?? null;
  const headingRef = usePageHeading(slideName === null ? t("app.title") : `${slideName} — ${t("app.title")}`);

  // The view and the chosen model live in the URL, so a reload, Back/Forward and a pasted link restore them.
  const goToView = useCallback(
    (next: string) => navigate({ pathname: slidePath(slideId, next as WorkspaceView), search: searchParams.toString() }),
    [navigate, slideId, searchParams],
  );
  const goToSection = useCallback(
    (next: ResultSection) =>
      navigate({ pathname: slidePath(slideId, "screening", next), search: searchParams.toString() }),
    [navigate, slideId, searchParams],
  );
  const urlModelId = searchParams.get(MODEL_PARAM);
  const handleModelChange = useCallback(
    (modelId: string) =>
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        next.set(MODEL_PARAM, modelId);
        return next;
      }),
    [setSearchParams],
  );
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

  // Bump to make the analysis status load again after new patches, a started job or a cancelled one.
  const [analysisRefreshKey, setAnalysisRefreshKey] = useState(0);
  const refreshAnalysis = useCallback(() => setAnalysisRefreshKey((k) => k + 1), []);

  // Phase 10 (D-33, D-34): the AnalysisPanel selection is lifted here once; the Screening tab and the viewer's heatmap layer
  // both read it, so there is no second polling loop. The gallery's "Show in viewer" request is a region plus a nonce.
  const [reportedSelection, setReportedSelection] = useState<AnalysisSelection | null>(null);
  const [focusRegion, setFocusRegion] = useState<ViewerFocusRegion | null>(null);
  const focusNonceRef = useRef(0);
  const selection = useMemo(
    () =>
      reportedSelection !== null &&
      reportedSelection.slideId === slideId &&
      (reportedSelection.status === null || reportedSelection.status.slide_id === slideId)
        ? reportedSelection
        : emptySelection(slideId),
    [reportedSelection, slideId],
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

  const tissueDone =
    maskMetadata !== null || (selection.status?.patch_extractions.length ?? 0) > 0;

  // A link can name a model this server does not have. Another model's result is then shown, so say which one was asked for.
  const linkedModelMissing =
    urlModelId !== null &&
    selection.status !== null &&
    !selection.status.models.some((m) => m.status === "available" && m.model_id === urlModelId);

  const slideMetaForProcessing = metadata
    ? { mpp_x: metadata.mpp_x, mpp_y: metadata.mpp_y, width: metadata.width, height: metadata.height }
    : null;

  const overlayUrl = maskMetadata && showOverlay
    ? `/api/slides/${encodeURIComponent(slideId)}/tissue-mask/${encodeURIComponent(maskMetadata.mask_id)}/overlay`
    : null;

  if (notFound) return <NotFoundPage kind="slide" />;

  return (
    <div className="app">
      <AppHeader>
        <Link className="app__back" to={LIBRARY_PATH} data-testid="back-to-library">
          {t("workspace.all_slides")}
        </Link>
        <h1 ref={headingRef} tabIndex={-1} data-testid="slide-heading">
          {slideName ?? (metaError ? slideId : t("workspace.opening"))}
        </h1>
        {metadata?.cohort_partition === "development" && (
          <span className="slide-item__cohort" data-testid="slide-dev-cohort">
            {t("slides.dev_cohort")}
          </span>
        )}
      </AppHeader>

      <div className="app__body">
        <EvidenceDrawerProvider>
        <AssistantProvider
          inferenceId={selection.result?.inference_id ?? null}
          slideId={slideId}
          screening={screeningData.screening}
          modelAvailable={selection.model?.status === "available"}
        >
        <main className="app__main">
          <WSIViewer
            slideId={slideId}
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
          {linkedModelMissing && (
            <p className="link-notice" role="status" data-testid="linked-model-missing">
              {t("workspace.model_missing", { model: urlModelId ?? "" })}
            </p>
          )}
          <Tabs
            defaultId="processing"
            activeId={view}
            onSelect={goToView}
            ariaLabel={t("tabs.aria_label")}
            tabs={[
              {
                id: "processing",
                label: t("tabs.processing"),
                panel: (
                  <div className="analyze-panel">
                    <AnalyzeCard
                      slideId={slideId}
                      selection={selection}
                      onModelChange={handleModelChange}
                      onJobsChanged={refreshAnalysis}
                      onViewResult={() => goToView("screening")}
                    />
                    <MetadataPanel metadata={metadata} loading={metaLoading} error={metaError} />
                  </div>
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
                    section={section}
                    onSection={goToSection}
                    onAnalyze={() => goToView("processing")}
                    assistantSlot={<AssistantSection />}
                    reportSlot={<ReportSection visible={view === "screening" && section === "report"} />}
                  />
                ),
              },
              {
                id: "analysis",
                label: t("tabs.analysis"),
                panel: (
                  <>
                    <WorkflowStepper
                      selection={selection}
                      tissueDone={tissueDone}
                      reviewState={screeningView.state}
                      onGo={goToView}
                    />
                    <ProcessingPanel
                      slideId={slideId}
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
                      onExtractionSaved={refreshAnalysis}
                    />
                    <AnalysisPanel
                      slideId={slideId}
                      refreshKey={analysisRefreshKey}
                      modelId={urlModelId}
                      onModelChange={handleModelChange}
                      onSelectionChange={setReportedSelection}
                    />
                  </>
                ),
              },
            ]}
          />
        </div>
        </AssistantProvider>
        </EvidenceDrawerProvider>
      </div>

      <StatusBar
        slideName={slideName}
        viewerError={viewerError}
        zoom={viewerZoom}
      />
    </div>
  );
}
