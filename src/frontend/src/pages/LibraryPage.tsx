import { AppHeader } from "../components/AppHeader";
import { usePageHeading } from "../components/usePageHeading";
import { SlideBrowser } from "../features/slide-browser/SlideBrowser";
import { useSlides } from "../features/slide-browser/useSlides";
import { useT } from "../i18n";

/** `/`: choose a slide. */
export function LibraryPage() {
  const t = useT();
  const { slides, loading, error, refresh } = useSlides();
  const headingRef = usePageHeading(t("app.title"));
  return (
    <div className="app">
      <AppHeader>
        <span className="app__brand">{t("app.title")}</span>
      </AppHeader>
      <main className="page" data-testid="library-page">
        <div className="page__inner">
          <h1 ref={headingRef} tabIndex={-1}>
            {t("library.heading")}
          </h1>
          <p className="page__intro">{t("library.intro")}</p>
          <SlideBrowser slides={slides} loading={loading} error={error} onRefresh={refresh} />
        </div>
      </main>
    </div>
  );
}
