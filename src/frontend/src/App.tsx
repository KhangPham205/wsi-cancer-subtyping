import { Route, Routes, useParams } from "react-router-dom";
import { LibraryPage } from "./pages/LibraryPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SlideWorkspace } from "./pages/SlideWorkspace";
import { LIBRARY_PATH, WORKSPACE_ROUTE, viewFromSegment } from "./routes";

function WorkspaceRoute() {
  const { slideId, view: segment } = useParams();
  const view = viewFromSegment(segment);
  if (!slideId || view === null) return <NotFoundPage kind="page" />;
  // Keyed by slide: every piece of per-slide state is discarded when the slide changes, so nothing can leak across slides.
  return <SlideWorkspace key={slideId} slideId={slideId} view={view} />;
}

/** The routes. The router itself is provided by main.tsx (or by a test). */
export function App() {
  return (
    <Routes>
      <Route path={LIBRARY_PATH} element={<LibraryPage />} />
      <Route path={WORKSPACE_ROUTE} element={<WorkspaceRoute />} />
      <Route path="*" element={<NotFoundPage kind="page" />} />
    </Routes>
  );
}
