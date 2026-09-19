import { SlideSummary } from "../services/api";

interface StatusBarProps {
  selectedId: string | null;
  slides: SlideSummary[];
  viewerError: string | null;
  zoom: number | null;
}

export function StatusBar({ selectedId, slides, viewerError, zoom }: StatusBarProps) {
  const selected = slides.find((s) => s.slide_id === selectedId);
  return (
    <footer className="status-bar" data-testid="status-bar">
      <span>{selected ? `Slide: ${selected.display_name}` : "No slide selected"}</span>
      {zoom !== null && <span>Zoom: {zoom.toFixed(2)}×</span>}
      {viewerError && <span className="error">{viewerError}</span>}
    </footer>
  );
}
