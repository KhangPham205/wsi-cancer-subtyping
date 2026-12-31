import { Link } from "react-router-dom";
import { AppHeader } from "../components/AppHeader";
import { usePageHeading } from "../components/usePageHeading";
import { useT } from "../i18n";
import { LIBRARY_PATH } from "../routes";

/** An unknown address, or a slide this server does not have. */
export function NotFoundPage({ kind }: { kind: "page" | "slide" }) {
  const t = useT();
  const heading = t(kind === "slide" ? "not_found.slide" : "not_found.page");
  const headingRef = usePageHeading(`${heading} — ${t("app.title")}`);
  return (
    <div className="app">
      <AppHeader>
        <Link className="app__brand" to={LIBRARY_PATH}>
          {t("app.title")}
        </Link>
      </AppHeader>
      <main className="page" data-testid={`not-found-${kind}`}>
        <div className="page__inner">
          <h1 ref={headingRef} tabIndex={-1}>
            {heading}
          </h1>
          <p className="page__intro">{t(kind === "slide" ? "not_found.slide_help" : "not_found.page_help")}</p>
          <Link to={LIBRARY_PATH}>{t("not_found.to_library")}</Link>
        </div>
      </main>
    </div>
  );
}
