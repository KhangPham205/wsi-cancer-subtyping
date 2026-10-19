import { useState } from "react";
import { SlideBrowser } from "./features/slide-browser/SlideBrowser";
import { useSlides } from "./features/slide-browser/useSlides";
import { WSIViewer } from "./features/wsi-viewer/WSIViewer";
import { MetadataPanel } from "./features/slide-metadata/MetadataPanel";
import { useSlideMetadata } from "./features/slide-metadata/useSlideMetadata";
import { ProcessingPanel } from "./features/processing/ProcessingPanel";
import { AnalysisPanel } from "./features/analysis/AnalysisPanel";
import { StatusBar } from "./components/StatusBar";
import { RIGHT_TAB_STORAGE_KEY, Tabs } from "./components/Tabs";
import { LanguageReviewNotice, LanguageToggle, useT } from "./i18n";
import type { TissueMaskMetadata, PatchGridPreviewResponse, ROISpec } from "./services/api";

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

  // Clear processing state on slide change.
  const handleSlideSelect = (id: string | null) => {
    setSelectedId(id);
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
        <h1>WSI Viewer</h1>
        <span className="app__subtitle">Phase 3 · Tissue, Patches &amp; AI Analysis</span>
        <LanguageToggle />
      </header>
      <LanguageReviewNotice />

      <div className="app__body">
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
          />
        </main>
        <div className="app__right">
          <Tabs
            storageKey={RIGHT_TAB_STORAGE_KEY}
            defaultId="processing"
            ariaLabel={t("tabs.aria_label")}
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
                panel: <AnalysisPanel slideId={selectedId} refreshKey={analysisRefreshKey} />,
              },
            ]}
          />
        </div>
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
