import { formatNumber, useLang, useT } from "../i18n";

interface StatusBarProps {
  slideName: string | null;
  viewerError: string | null;
  zoom: number | null;
}

export function StatusBar({ slideName, viewerError, zoom }: StatusBarProps) {
  const t = useT();
  const [lang] = useLang();
  return (
    <footer className="status-bar" data-testid="status-bar">
      <span>{slideName !== null ? t("status.slide", { name: slideName }) : t("status.no_slide")}</span>
      {zoom !== null && (
        <span>{t("status.zoom", { zoom: formatNumber(zoom, lang, { fractionDigits: 2 }) })}</span>
      )}
      {viewerError && <span className="error">{viewerError}</span>}
    </footer>
  );
}
