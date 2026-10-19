import { useLang, useT } from "./I18nProvider";
import { VI_REVIEW } from "./review";

/** Full-width strip under the header: shown only for Vietnamese while the VI text is not REVIEWED (D-44). */
export function LanguageReviewNotice() {
  const t = useT();
  const [lang] = useLang();
  if (lang !== "vi" || VI_REVIEW.status === "REVIEWED") {
    return null;
  }
  return (
    <div className="lang-review-notice" data-testid="lang-review-notice" role="note">
      {t("lang.review_notice")}
    </div>
  );
}
