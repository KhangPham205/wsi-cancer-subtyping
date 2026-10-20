import { formatNumber, useLang, useT } from "../i18n";
import { SlideSummary } from "../services/api";

interface StatusBarProps {
  selectedId: string | null;
  slides: SlideSummary[];
  viewerError: string | null;
  zoom: number | null;
}

export function StatusBar({ selectedId, slides, viewerError, zoom }: StatusBarProps) {
  const t = useT();
  const [lang] = useLang();
  const selected = slides.find((s) => s.slide_id === selectedId);
  return (
    <footer className="status-bar" data-testid="status-bar">
      <span>{selected ? t("status.slide", { name: selected.display_name }) : t("status.no_slide")}</span>
      {zoom !== null && (
        <span>{t("status.zoom", { zoom: formatNumber(zoom, lang, { fractionDigits: 2 }) })}</span>
      )}
      {viewerError && <span className="error">{viewerError}</span>}
    </footer>
  );
}
