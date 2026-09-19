import { useState } from "react";
import { SlideBrowser } from "./features/slide-browser/SlideBrowser";
import { useSlides } from "./features/slide-browser/useSlides";
import { WSIViewer } from "./features/wsi-viewer/WSIViewer";
import { MetadataPanel } from "./features/slide-metadata/MetadataPanel";
import { useSlideMetadata } from "./features/slide-metadata/useSlideMetadata";
import { StatusBar } from "./components/StatusBar";

export function App() {
  const { slides, loading, error, refresh } = useSlides();
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const { metadata, loading: metaLoading, error: metaError } = useSlideMetadata(selectedId);
  const [viewerError, setViewerError] = useState<string | null>(null);
  const [viewerZoom, setViewerZoom] = useState<number | null>(null);

  return (
    <div className="app">
      <header className="app__header">
        <h1>WSI Viewer</h1>
        <span className="app__subtitle">Phase 1 · OpenSlide + Deep Zoom</span>
      </header>

      <div className="app__body">
        <SlideBrowser
          slides={slides}
          loading={loading}
          error={error}
          selectedId={selectedId}
          onSelect={setSelectedId}
          onRefresh={refresh}
        />
        <main className="app__main">
          <WSIViewer slideId={selectedId} onError={setViewerError} onZoom={setViewerZoom} />
        </main>
        <MetadataPanel metadata={metadata} loading={metaLoading} error={metaError} />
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
