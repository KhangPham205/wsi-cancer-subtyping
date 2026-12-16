import { formatNumber, useLang, useT } from "../../i18n";
import type { Lang } from "../../i18n";
import { SlideSummary } from "../../services/api";

interface SlideBrowserProps {
  slides: SlideSummary[];
  loading: boolean;
  error: string | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  onRefresh: () => void;
}

const PATH_TOKEN = "{path}";

export function SlideBrowser({
  slides,
  loading,
  error,
  selectedId,
  onSelect,
  onRefresh,
}: SlideBrowserProps) {
  const t = useT();
  const [lang] = useLang();
  // The empty-state sentence carries the data folder as a {path} token that is rendered as <code> (never as HTML).
  const [emptyBefore, emptyAfter = ""] = t("slides.empty").split(PATH_TOKEN);
  return (
    <aside className="slide-browser" data-testid="slide-browser">
      <header className="slide-browser__head">
        <h2>{t("slides.title")}</h2>
        <button
          className="icon-btn"
          onClick={onRefresh}
          disabled={loading}
          title={t("slides.refresh_title")}
          aria-label={t("slides.refresh_aria")}
        >
          ⟳
        </button>
      </header>

      {loading && <p className="muted" data-testid="slides-loading">{t("slides.loading")}</p>}
      {error && <p className="error" data-testid="slides-error">{error}</p>}
      {!loading && !error && slides.length === 0 && (
        <p className="muted" data-testid="slides-empty">
          {emptyBefore}<code>data/raw/</code>{emptyAfter}
        </p>
      )}
      {!loading && !error && slides.length > 0 && (
        <ul className="slide-browser__list" data-testid="slides-list">
          {slides.map((s) => (
            <li key={s.slide_id}>
              <button
                className={
                  "slide-item" + (s.slide_id === selectedId ? " slide-item--selected" : "")
                }
                onClick={() => onSelect(s.slide_id)}
                disabled={s.status !== "ready"}
                aria-current={s.slide_id === selectedId ? "true" : undefined}
              >
                <span className="slide-item__name">{s.display_name}</span>
                <span className="slide-item__meta">
                  {formatBytes(s.file_size_bytes, lang)} · {s.status}
                </span>
                {s.cohort_partition === "development" && (
                  <span className="slide-item__cohort" data-testid={`slides-dev-cohort-${s.slide_id}`}>
                    {t("slides.dev_cohort")}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
    </aside>
  );
}

/** Human-readable size. EN output is unchanged from before the i18n migration (no thousands separator); VI uses its decimal comma. */
export function formatBytes(n: number, lang: Lang = "en"): string {
  if (n < 1024) return `${n} B`;
  const fixed = (value: number, fractionDigits: number) =>
    formatNumber(value, lang, { fractionDigits, grouping: false });
  if (n < 1024 * 1024) return `${fixed(n / 1024, 1)} KB`;
  if (n < 1024 * 1024 * 1024) return `${fixed(n / 1024 / 1024, 1)} MB`;
  return `${fixed(n / 1024 / 1024 / 1024, 2)} GB`;
}
