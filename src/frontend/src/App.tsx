import { Route, Routes, useParams } from "react-router-dom";
import { UploadProvider } from "./features/upload/UploadProvider";
import { LibraryPage } from "./pages/LibraryPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SlideWorkspace } from "./pages/SlideWorkspace";
import { LIBRARY_PATH, WORKSPACE_ROUTE, parseView } from "./routes";

function WorkspaceRoute() {
  const params = useParams();
  const { slideId } = params;
  const target = parseView(params.view, params.section);
  if (!slideId || target === null) return <NotFoundPage kind="page" />;
  // Keyed by slide: every piece of per-slide state is discarded when the slide changes, so nothing can leak across slides.
  return <SlideWorkspace key={slideId} slideId={slideId} view={target.view} section={target.section} />;
}

/** The routes. The router itself is provided by main.tsx (or by a test). */
export function App() {
  return (
    <UploadProvider>
      <Routes>
        <Route path={LIBRARY_PATH} element={<LibraryPage />} />
        <Route path={WORKSPACE_ROUTE} element={<WorkspaceRoute />} />
        <Route path="*" element={<NotFoundPage kind="page" />} />
      </Routes>
    </UploadProvider>
  );
}
