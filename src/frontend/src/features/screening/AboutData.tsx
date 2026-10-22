import { useState } from "react";
import { useT } from "../../i18n";
import { useAboutData } from "./useAboutData";

/**
 * The About-data section: the dataset acknowledgement and the GDC citation (D-57, R-39).
 *
 * Both strings come from `GET /api/about/data` and are rendered verbatim as plain text nodes with lang="en" in both UI languages,
 * never as markup and never as links (T-10-24-03). No copy of either string lives in the frontend. A failed load shows the catalogue
 * error and the next time the section is opened it fetches again.
 */
export function AboutData() {
  const t = useT();
  const [attempt, setAttempt] = useState(0);
  const { data, error, loading } = useAboutData(attempt);

  return (
    <details
      className="analysis-details about-data"
      data-testid="about-data"
      onToggle={(event) => {
        if (event.currentTarget.open && error) {
          setAttempt((previous) => previous + 1);
        }
      }}
    >
      <summary className="about-data__summary">{t("about.title")}</summary>
      {loading && (
        <p className="screening-caption muted" role="status" data-testid="about-data-loading">
          {t("about.loading")}
        </p>
      )}
      {!loading && error && (
        <p className="error about-data__error" role="alert" data-testid="about-data-error">
          {t("about.error")}
        </p>
      )}
      {data && (
        <div className="about-data__body">
          <h4 className="about-data__heading">{t("about.ack")}</h4>
          <p className="about-data__text" lang="en" data-testid="about-data-acknowledgement">
            {data.acknowledgement}
          </p>
          <h4 className="about-data__heading">{t("about.citation")}</h4>
          <p className="about-data__text" lang="en" data-testid="about-data-citation">
            {data.gdc_citation}
          </p>
        </div>
      )}
    </details>
  );
}
