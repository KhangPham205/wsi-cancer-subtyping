import { Link } from "react-router-dom";
import { formatNumber, useLang, useT } from "../../i18n";
import type { Lang } from "../../i18n";
import { slidePath } from "../../routes";
import { SlideSummary } from "../../services/api";

interface SlideBrowserProps {
  slides: SlideSummary[];
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
}

const PATH_TOKEN = "{path}";

export function SlideBrowser({
  slides,
  loading,
  error,
  onRefresh,
}: SlideBrowserProps) {
  const t = useT();
  const [lang] = useLang();
  // The empty-state sentence carries the data folder as a {path} token that is rendered as <code> (never as HTML).
  const [emptyBefore, emptyAfter = ""] = t("slides.empty").split(PATH_TOKEN);
  return (
    <section className="slide-browser" data-testid="slide-browser">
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
              {s.status === "ready" ? (
                <Link className="slide-item" to={slidePath(s.slide_id)}>
                  <SlideRow slide={s} lang={lang} />
                </Link>
              ) : (
                <div className="slide-item slide-item--unavailable">
                  <SlideRow slide={s} lang={lang} />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function SlideRow({ slide, lang }: { slide: SlideSummary; lang: Lang }) {
  const t = useT();
  return (
    <>
      <span className="slide-item__name">{slide.display_name}</span>
      {slide.cohort_partition === "development" && (
        <span className="slide-item__cohort" data-testid={`slides-dev-cohort-${slide.slide_id}`}>
          {t("slides.dev_cohort")}
        </span>
      )}
      <span className="slide-item__meta">
        {formatBytes(slide.file_size_bytes, lang)} · {slide.status}
      </span>
    </>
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
